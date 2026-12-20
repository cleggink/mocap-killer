#!/usr/bin/env python3
"""Run one stage twice from scratch and diff the two outputs bit for bit.

Every number in the reports is only worth a comparison if the stage that made it
is reproducible.  Re-running a stage and comparing arrays is the cheapest way to
know, and it catches the expensive-to-find class of bug where a random seed, a
hash-ordered dict or a global RNG consumed by another module changes a take.

    .venv-pose/bin/python tools/determinism.py --stage track \
        --project _rgbmocap/.linux-spike/clip001/exmr --runs 2

    _rgbmocap/runtime_exmr/bin/python tools/determinism.py --stage flow_features \
        --project _rgbmocap/.linux-spike/flow163/flowhmr --runs 2

The stage is executed exactly as the app executes it.  Track/ExMR stages run
``mocap.worker_progress`` directly; the flow stages go through ``worker_boot.py``,
which resolves the profile, validates the pins and puts the ``runtime_flow/``
``--target`` overlay on ``sys.path`` -- without it ``braceexpand`` and
``torchdiffeq`` are missing and the stage dies at its first upstream import.

    cd _rgbmocap && RGB_MOCAP_MANAGED=1 ./runtime/bin/python worker_boot.py \
        <stage> --project <project> --force

Outputs per stage:

    track          tracking.npz               boxes, observed, K, scores
    exmr           exmr_results.pt           every tensor
    flow_features  flow_tokens.pt, flow_placement.json [, flow_hand_boxes.npy]
    flowhmr        hmr4d_results.pt, flow_prediction.pt, flow_world.json
    flow_export    motion.bvh, initial_motion.bvh, joints, rig, mixamo
    export         motion.bvh

An entry may be a glob and a leading ``?`` marks an output that only exists in
some configurations -- the hand boxes need HaMeR.  The rig artifacts are stamped
with a fresh ``uuid4`` generation token on every export, so a glob entry is
compared by pattern (its role, not its filename); otherwise each run would look
like it had deleted the other's files.  An optional output missing from every run
is skipped instead of failing; a run that stops writing one it used to write is
still a difference.

Sidecar JSON (``flow_world.json``, ``*_mixamo.json``) records ``[bytes, mtime_ns]``
provenance for its inputs, and an mtime always moves when a stage rewrites a file.
Those pairs are dropped, the rest of the payload is compared as canonical JSON, and
the file's own byte digest is not held against it -- so a moved count, a moved string
or a moved measurement all still show up. The generation token is normalised first:
the mixamo report names its own artefacts, and those names change on every run. A
JSON with no stat pair is compared as bytes like any other file.

A run is deterministic when every array is bit-identical (``np.array_equal``);
the report also carries the max absolute difference so a near-miss (MAD 1e-7)
is distinguishable from an identity change (MAD 0.3 m).  Exit code is 0 only
when every compared array is exactly equal.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
APP = ROOT / "_rgbmocap"

# One entry per stage: declared outputs, the runtime folder holding the launcher
# interpreter, and whether it is launched through worker_boot.py. The flow stages need
# worker_boot: it activates the profile and puts the runtime_flow/ overlay on sys.path,
# without which torchdiffeq is missing. The others run mocap.worker_progress directly.
# One table rather than three keeps a new stage from being registered for some of the
# facts and silently launched the wrong way.
STAGES = {
    "track": (("tracking.npz",), "runtime", False),
    "exmr": (("exmr_results.pt",), "runtime_exmr", False),
    "export": (("motion.bvh",), "runtime_exmr", False),
    "flow_features": (("flow_tokens.pt", "flow_placement.json", "?flow_hand_boxes.npy"),
                      "runtime", True),
    "flowhmr": (("hmr4d_results.pt", "flow_prediction.pt", "flow_world.json"),
                "runtime", True),
    "flow_export": (("motion.bvh", "initial_motion.bvh", "initial_flow-*-reference.npy",
                     "initial_flow-*-rig-joints.npy", "initial_flow-*-rig.npy",
                     "initial_joints.npz", "initial_mixamo.json"),
                    "runtime", True),
}


def outputs_for(stage: str) -> list:
    """(pattern, optional, is_glob) for every declared output of a stage."""
    declared = []
    for raw in STAGES[stage][0]:
        optional = raw.startswith("?")
        entry = raw[1:] if optional else raw
        declared.append((entry, optional, any(ch in entry for ch in "*?[")))
    return declared


def is_file_stat(value) -> bool:
    """An ``[bytes, mtime_ns]`` provenance pair rather than a measurement."""
    return (isinstance(value, (list, tuple)) and len(value) == 2
            and all(isinstance(item, int) and not isinstance(item, bool) for item in value)
            and value[1] > 10 ** 17)


DROPPED = object()

# `initial_mixamo.json` records its own artefact filenames, which carry the same fresh
# generation token as the files themselves: a filename, not a measurement.
GENERATION = re.compile(r"initial_flow-[0-9a-f]{8,}")


def prune_file_stats(value) -> tuple:
    """Drop every ``[bytes, mtime_ns]`` pair; (payload, whether any was dropped)."""
    if is_file_stat(value):
        return DROPPED, True
    if isinstance(value, (dict, list)):
        pruned, dropped = type(value)(), False
        items = value.items() if isinstance(value, dict) else enumerate(value)
        for key, item in items:
            kept, gone = prune_file_stats(item)
            dropped = dropped or gone
            if kept is not DROPPED:
                if isinstance(value, dict):
                    pruned[key] = kept
                else:
                    pruned.append(kept)
        return pruned, dropped
    return value, False


def tensors_in(payload, prefix: str = "") -> dict:
    """Every tensor in a torch payload, whatever the shape of the containers."""
    out = {}

    def visit(name: str, value) -> None:
        if hasattr(value, "detach"):
            out[name or "tensor"] = value.detach().cpu().numpy()
        elif isinstance(value, dict):
            for key, item in value.items():
                visit(f"{name}.{key}" if name else str(key), item)
        elif isinstance(value, (list, tuple)) and value and all(hasattr(v, "detach") for v in value):
            for index, item in enumerate(value):
                visit(f"{name}[{index}]", item)

    visit(prefix, payload)
    return out


def arrays_for(path: Path) -> tuple:
    """Every comparable array in a stage output, and whether byte identity applies."""
    import numpy as np

    out = {}
    suffix = path.suffix.lower()
    if suffix == ".npz":
        with np.load(path, allow_pickle=False) as data:
            for key in data.files:
                out[key] = np.asarray(data[key])
    elif suffix == ".npy":
        out["array"] = np.load(path, allow_pickle=False, mmap_mode="r")
    elif suffix == ".pt":
        try:
            import torch
        except ModuleNotFoundError as error:
            raise SystemExit(
                "reading a .pt output needs torch: run this tool with the stage's own "
                "interpreter, e.g. ./runtime_exmr/bin/python ../tools/determinism.py ...") from error

        out.update(tensors_in(torch.load(path, map_location="cpu", weights_only=False, mmap=True)))
    elif suffix == ".json":
        # A stage writes this atomically, so unreadable JSON is a defect to raise, not
        # a file to fall back to a byte comparison on.
        payload = json.loads(path.read_text(encoding="utf-8"))
        pruned, dropped = prune_file_stats(payload)
        if dropped:
            # The file's own bytes move with every rewrite, so what is compared is the
            # payload with those pairs and the generation token removed - every
            # measurement and every other string.
            text = GENERATION.sub("initial_flow-<token>", json.dumps(pruned, sort_keys=True))
            out["payload"] = np.asarray([text])
        return out, dropped
    return out, False


def digest(path: Path) -> dict:
    data = path.read_bytes()
    return {"bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def stage_command(stage: str, project: Path, python: Path) -> list:
    """The app's own launch line for a stage."""
    args = [stage, "--project", str(project), "--force"]
    if STAGES[stage][2]:
        return [str(python), "-I", "-X", "utf8", str(APP / "worker_boot.py"), *args]
    return [str(python), "-m", "mocap.worker_progress", *args]


def run_stage(stage: str, project: Path, python: Path, log: Path) -> dict:
    started = time.monotonic()
    env = dict(os.environ, RGB_MOCAP_MANAGED="1")
    with log.open("w", encoding="utf-8") as handle:
        proc = subprocess.run(
            stage_command(stage, project, python),
            cwd=APP, env=env, stdout=handle, stderr=subprocess.STDOUT)
    return {"exit": proc.returncode, "seconds": round(time.monotonic() - started, 1),
            "log": str(log)}


def snapshot(project: Path, stage: str) -> tuple:
    """{name: digest+arrays or None} and the names declared optional."""
    files, optional_names = {}, set()
    for entry, optional, pattern in outputs_for(stage):
        paths = sorted(project.glob(entry)) if pattern else [project / entry]
        for path in paths:
            # Keyed by the declared entry: for a glob that is its pattern, because the
            # filename carries a per-run generation token that is not part of the numbers.
            if optional:
                optional_names.add(entry)
            if not path.exists():
                files[entry] = None
                continue
            arrays, provenance = arrays_for(path)
            files[entry] = {"file": path.name, "digest": digest(path), "arrays": arrays,
                            "provenance": provenance}
    return files, optional_names


def compare(snapshots: list) -> tuple:
    """Diff every declared output of the first run against the others.

    The keys come from `snapshot`, so a glob output is already keyed by its pattern
    rather than by the filename a run happened to generate. A declared-optional output
    that no run wrote is skipped; one that a later run stops writing is still a
    difference. A file recording `[bytes, mtime_ns]` provenance is compared by its
    numbers only, because an mtime always moves when the stage rewrites its input.
    """
    import numpy as np

    reference, optional = snapshots[0]["files"], snapshots[0]["optional"]
    names = sorted({name for snap in snapshots for name in snap["files"]})
    diffs, equal = [], True
    for name in names:
        ref = reference.get(name)
        if ref is None:
            if name in optional and all(s["files"].get(name) is None for s in snapshots):
                continue
            diffs.append({"file": name, "missing": True})
            equal = False
            continue
        for other in snapshots[1:]:
            cur = other["files"].get(name)
            if cur is None:
                diffs.append({"file": name, "run": other["run"], "missing": True})
                equal = False
                continue
            # A file that stamps an input mtime can never be byte-identical after a
            # rewrite, so only its measurements are compared. Whether it does is a
            # property of the output, not of a particular run.
            stamps = ref["provenance"]
            per_key = {}
            for key in sorted(set(ref["arrays"]) | set(cur["arrays"])):
                a, b = ref["arrays"].get(key), cur["arrays"].get(key)
                if a is None or b is None:
                    per_key[key] = {"missing": True}
                elif a.shape != b.shape:
                    per_key[key] = {"shape": [list(a.shape), list(b.shape)]}
                elif not np.array_equal(a, b):
                    per_key[key] = {"differing": int((a != b).sum())}
                    if a.dtype.kind in "fiub":
                        per_key[key]["max_abs_diff"] = float(
                            np.max(np.abs(a.astype(np.float64) - b.astype(np.float64))))
                else:
                    continue
                equal = False
            entry = {"file": name, "run": other["run"],
                     "same_sha256": None if stamps else cur["digest"] == ref["digest"],
                     "differences": per_key}
            if ref["file"] != name:
                entry["as"] = {"1": ref["file"], str(other["run"]): cur["file"]}
            if stamps:
                entry["ignored"] = "file stats (bytes, mtime_ns)"
            diffs.append(entry)
    return diffs, equal


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--stage", required=True, choices=sorted(STAGES))
    ap.add_argument("--project", required=True, type=Path)
    ap.add_argument("--python", default=None,
                    help="interpreter for the stage (default: the stage's runtime)")
    ap.add_argument("--runs", type=int, default=2)
    ap.add_argument("--json", type=Path, default=None)
    args = ap.parse_args()

    project = args.project.resolve()
    # Never resolve the interpreter: a venv's bin/python is a symlink to the base
    # CPython, and running that target skips the venv entirely (no numpy, no torch).
    python = (Path(os.path.abspath(args.python)) if args.python
              else APP / STAGES[args.stage][1] / "bin" / "python")
    log_dir = ROOT / "out" / "stage_runs"
    log_dir.mkdir(parents=True, exist_ok=True)

    snapshots = []
    for i in range(args.runs):
        info = run_stage(args.stage, project, python, log_dir / f"determinism_{args.stage}_{i + 1}.log")
        if info["exit"] != 0:
            print(f"run {i + 1} FAILED: exit {info['exit']} (see {info['log']})")
            return 2
        files, optional_names = snapshot(project, args.stage)
        snapshots.append({"run": i + 1, **info, "files": files,
                          "optional": optional_names})

    diffs, equal = compare(snapshots)

    report = {
        "stage": args.stage,
        "project": str(project),
        "python": str(python),
        "runs": [{k: v for k, v in s.items() if k not in ("files", "optional")} for s in snapshots],
        "deterministic": equal,
        "compared": {s["run"]: {name: f["file"] for name, f in s["files"].items() if f is not None}
                     for s in snapshots},
        "digests": [{"run": s["run"],
                     "files": {n: (f["digest"] if f else None) for n, f in s["files"].items()}}
                    for s in snapshots],
        "diffs": diffs,
    }
    print(json.dumps(report, indent=2, default=str))
    out = args.json or log_dir / f"determinism_{args.stage}.json"
    out.write_text(json.dumps(report, indent=2, default=str) + "\n")
    print(f"\n{'DETERMINISTIC' if equal else 'NOT DETERMINISTIC'} -> {out}")
    return 0 if equal else 1


if __name__ == "__main__":
    raise SystemExit(main())
