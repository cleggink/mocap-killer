#!/usr/bin/env python3
"""Write a measurement's provenance bundle, and say whether the measurement is stale.

Every number this repository reports is a function of files that later change. The
re-track on 2026-11-20 replaced `tracking.npz` under a documented "22/151 frames" that
can no longer be reproduced, and the only surviving copy of the older take is a backup
directory. That is the failure this tool prevents: a measurement carries the hashes of
its inputs, so a reader can tell whether it still describes the take in front of them.

    .venv-pose/bin/python tools/provenance.py \
        --project _rgbmocap/.linux-spike/flow163/flowhmr \
        --out out/stage_runs/provenance_flow163.json

It also audits the stage receipts it finds: each one records the `crop` and `focal`
identity it was computed under, so a receipt whose recorded identity differs from the
project's current one is reported as STALE rather than left to be discovered later.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "_rgbmocap"))

INPUTS = ("input.mp4", "tracking.npz", "calibration.json", "pose.json", "project.json",
          "flow_camera.npz", "flow_placement.json", "flow_tokens.pt", "hmr4d_results.pt",
          "motion.bvh", "export.json", "exmr_keypoints.pt", "exmr_results.pt",
          "exmr_placement.json", "silhouette_crop.json", "flow_world.json")


def digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def bundle(project: Path) -> dict:
    files = {}
    for name in INPUTS:
        path = project / name
        if path.is_file():
            files[name] = {"bytes": path.stat().st_size, "sha256": digest(path)}
    receipts = {}
    for path in sorted(project.glob("*receipt.json")):
        try:
            receipts[path.name] = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
    return {"project": str(project), "inputs": files, "receipts": receipts}


def current_identities(project: Path) -> dict:
    """The crop and focal identity the project would use right now."""
    from mocap.calibration import source_identity as focal_identity
    from mocap.silhouette import source_identity as crop_identity
    return {"focal": focal_identity(project), "crop": crop_identity(project)}


def fields(identity: dict) -> dict:
    """Everything a receipt's identity records, from either layout.

    `flow_*` receipts nest their inputs (`identity.inputs.focal`) while `exmr` keeps
    `crop`/`focal` at the top of the identity.
    """
    recorded = dict(identity.get("inputs") or {})
    for key in ("crop", "focal"):
        if key in identity:
            recorded[key] = identity[key]
    return recorded


def producers(recorded: dict) -> dict:
    """Which receipt wrote each output file, by basename."""
    writers = {}
    for name, value in sorted(recorded.items()):
        outputs = value.get("outputs") if isinstance(value, dict) else None
        if not isinstance(outputs, dict):
            continue
        for path in outputs:
            writers.setdefault(Path(str(path)).name, name)
    return writers


def recorded_value(recorded: dict, writers: dict, start: str, key: str):
    """The value `key` had for this take, and the stage that recorded it.

    A stage that does not record the field itself still inherits it: every input it
    hashes was written by some stage, and if that stage recorded `focal` or `crop`
    then the value is the upstream one. `flowhmr` reads `flow_tokens.pt` and
    `flow_camera.npz`, so it inherits crop and focal from `flow_features` and
    `flow_camera` without naming either. The links are followed breadth first, so the
    nearest writer wins and a cycle cannot spin.
    """
    queue, seen = [start], {start}
    while queue:
        current = queue.pop(0)
        identity = recorded[current].get("identity") or {}
        available = fields(identity)
        if key in available:
            return available[key], identity.get("stage") or current
        for input_name in sorted(available):
            writer = writers.get(Path(str(input_name)).name)
            if writer is not None and writer not in seen:
                seen.add(writer)
                queue.append(writer)
    return None, None


def audit(recorded: dict, now: dict, writers: dict) -> list[dict]:
    """Which receipts disagree with the project, and where each value came from.

    A value found in the receipt itself is direct; one found by following its inputs to
    the stage that wrote them is `inherited`. Only a value that actually differs from
    the project is `stale`, so a functionally current receipt is not reported stale for
    a field it inherits.
    """
    rows = []
    for name, value in sorted(recorded.items()):
        identity = value.get("identity") if isinstance(value, dict) else None
        if not isinstance(identity, dict):
            continue
        stale, inherited, missing = [], {}, []
        for key, wanted in now.items():
            found, source = recorded_value(recorded, writers, name, key)
            if found is None:
                missing.append(key)
                continue
            if found != wanted:
                stale.append(key)
            if source != (identity.get("stage") or name):
                inherited[key] = source
        rows.append({"receipt": name, "stage": identity.get("stage"), "stale": stale,
                     "not_recorded": missing, "inherited": inherited,
                     "checked": [k for k in now if k not in missing]})
    return rows


def rerun_plan(recorded: dict, rows: list[dict], writers: dict) -> list[dict]:
    """Which stages a stale receipt forces to re-run, in dependency order.

    Re-running a stale stage rewrites files its consumers hash, so they are re-run too
    even when their own identity still matches: a `flow_features` recomputed on a new
    crop makes `flowhmr`'s inherited crop stale, and its tokens differ as well. The
    order is a topological sort of "who writes the file I read", built from the receipts
    themselves - nothing is hard-coded, so a new stage orders itself.
    """
    stale = {row["receipt"]: row for row in rows if row["stale"]}
    if not stale:
        return []
    nodes = [row["receipt"] for row in rows]
    stages = {node: recorded[node]["identity"].get("stage") or node for node in nodes}
    upstream = {}
    for node in nodes:
        inputs = {Path(str(name)).name for name in fields(recorded[node]["identity"])}
        upstream[node] = {writers[name] for name in inputs if writers.get(name) in nodes}

    order, done = [], set()
    while len(order) < len(nodes):
        ready = [node for node in nodes if node not in done and upstream[node] <= done]
        if not ready:                 # a receipt listing its own output: order the rest
            ready = [node for node in nodes if node not in done]
        order += ready
        done.update(ready)

    forced, plan = set(stale), []
    for node in order:
        blockers = sorted(upstream[node] & forced)
        if node not in stale and not blockers:
            continue
        forced.add(node)
        reason = ("re-run after %s" % ", ".join(stages[blocker] for blocker in blockers)
                  if blockers else "stale on %s" % ",".join(stale[node]["stale"]))
        plan.append({"stage": stages[node], "receipt": node, "reason": reason})
    return plan


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--project", required=True, type=Path)
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args()
    project = args.project.expanduser().resolve()
    if not project.is_dir():
        print("project does not exist: %s" % project, file=sys.stderr)
        return 2

    data = bundle(project)
    data["identities_now"] = current_identities(project)
    writers = producers(data["receipts"])
    data["audit"] = audit(data["receipts"], data["identities_now"], writers)
    data["rerun"] = rerun_plan(data["receipts"], data["audit"], writers)
    stale = [row for row in data["audit"] if row["stale"]]

    print("project: %s" % project)
    print("inputs hashed: %d" % len(data["inputs"]))
    for name, info in sorted(data["inputs"].items()):
        print("  %-24s %9d B  %s" % (name, info["bytes"], info["sha256"][:16]))
    print("")
    print("current identities: focal=%s crop=%s"
          % (data["identities_now"]["focal"], json.dumps(data["identities_now"]["crop"], default=str)))
    if not data["audit"]:
        print("no stage receipt with a recorded identity: nothing to audit")
    for row in data["audit"]:
        parts = []
        if row["stale"]:
            parts.append(",".join(row["stale"]))
        if row["not_recorded"]:
            parts.append("not recorded: %s" % ",".join(row["not_recorded"]))
        if row["inherited"]:
            parts.append(", ".join("%s via %s" % item
                                   for item in sorted(row["inherited"].items())))
        # Three states, because two are not enough: a receipt that records neither
        # field proves nothing, and calling it `fresh` reads like a pass. That is how
        # the delivery drifted unnoticed once already.
        if row["stale"]:
            state = "STALE"
        elif not row.get("checked", True):
            state = "UNCHECKED"
        else:
            state = "fresh"
        print("%-28s %-9s %s" % (row["receipt"], state,
                                 "; ".join(parts) or "crop and focal match"))
    if stale:
        print("")
        print("%d receipt(s) were computed under a different crop or focal than the "
              "project has now: re-run those stages before quoting their numbers." % len(stale))
    if data["rerun"]:
        print("")
        print("re-run, in this order:")
        for step in data["rerun"]:
            print("  %-16s %-30s %s" % (step["stage"], step["receipt"], step["reason"]))
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(data, indent=2, default=str), encoding="utf-8")
        print("report: %s" % args.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
