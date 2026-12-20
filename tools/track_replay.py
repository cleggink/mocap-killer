#!/usr/bin/env python3
"""Re-run the `track` state machine from a detector dump, without a GPU.

`track` decides the followed box from the detector's candidates, their appearance vectors
and one policy. Those inputs are slow to produce (86 s on clip001) and were never
recoverable afterwards, so every policy experiment cost a full GPU pass and produced one
number. With `RGB_MOCAP_TRACK_DUMP` set, the stage records every candidate box and
appearance vector; this tool feeds that dump back through `mocap.engines.follow` - the
same state machine the live stage runs - so a policy can be scored in milliseconds and
compared frame by frame with the tracking that was actually delivered.

    # record once, on a copy of the project
    cd _rgbmocap && RGB_MOCAP_TRACK_DUMP=track_dump.npz ./runtime_exmr/bin/python \\
        -m mocap.worker_progress track --project "$PWD/.linux-spike/x/exmr" --force

    # then replay, and sweep a parameter
    .venv-pose/bin/python tools/track_replay.py \\
        --dump _rgbmocap/.linux-spike/trackdump/exmr/track_dump.npz \\
        --baseline _rgbmocap/.linux-spike/trackdump/exmr/tracking.npz
    .venv-pose/bin/python tools/track_replay.py --dump … --set radius=0.45

Exit status: 0 when the replay reproduces the dump's own decisions (with no `--set`), 1
when it does not - a mismatch means the dump and `follow` disagree, and every policy
sweep over that dump is then measuring something other than the delivered stage.

The dump also carries the boxes of the track this stage replaced: when it is written,
`engines.track()` copies the `tracking.npz` it is about to overwrite into the dump as
`take_boxes` / `take_observed`, with `take_source` naming that file, its sha256 and mtime.
With no `--baseline`, that recorded track is what the replay is compared against, so a sweep
is scored against the boxes the take was actually solved on. `--baseline` still takes an
explicit `tracking.npz`, and is then labelled as such rather than assumed to be the delivery.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "_rgbmocap"))

from mocap.engines import DEFAULT_POLICY, follow  # noqa: E402


def load(path: Path):
    data = np.load(path, allow_pickle=False)
    boxes, offsets = data["boxes"], data["offsets"]
    embeddings = data["embeddings"]
    frames = []
    for i in range(len(offsets) - 1):
        start, end = int(offsets[i]), int(offsets[i + 1])
        frames.append((boxes[start:end].astype(np.float32),
                       embeddings[start:end].astype(np.float32) if embeddings.size
                       else np.zeros((0, 0), np.float32)))
    return frames, int(data["width"]), int(data["height"]), data


def spans(frames: list[int]) -> list[tuple[int, int]]:
    out = []
    for frame in frames:
        if out and frame == out[-1][1] + 1:
            out[-1] = (out[-1][0], frame)
        else:
            out.append((frame, frame))
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dump", required=True, type=Path)
    ap.add_argument("--set", action="append", default=[], metavar="KEY=VALUE",
                    help="override one policy value, e.g. --set radius=0.5")
    ap.add_argument("--baseline", type=Path, default=None,
                    help="an explicit tracking.npz to compare against; by default the "
                         "take's own boxes recorded in the dump are used")
    ap.add_argument("--json", type=Path, default=None)
    args = ap.parse_args()

    frames, width, height, data = load(args.dump)
    policy = dict(DEFAULT_POLICY)
    for item in args.set:
        key, _, value = item.partition("=")
        if key not in DEFAULT_POLICY:
            raise SystemExit("unknown policy key %r; known: %s"
                             % (key, ", ".join(sorted(DEFAULT_POLICY))))
        policy[key] = float(value)
    overridden = bool(args.set)

    def source(index):
        boxes, embeddings = frames[index]

        def appearance(indices, embeddings=embeddings):
            if not embeddings.size:
                raise RuntimeError("frame %d has no appearance vectors in the dump" % (index + 1))
            return embeddings[indices]

        return boxes, appearance

    box_array, observed, picked = follow(source, width, height, len(frames), policy=policy)

    runs: list[dict] = []
    for frame, value in enumerate(picked):
        if runs and runs[-1]["candidate"] == int(value):
            runs[-1]["end"] = frame + 1
            runs[-1]["frames"] += 1
        else:
            runs.append({"candidate": int(value), "start": frame + 1, "end": frame + 1, "frames": 1})
    reported = [r for r in runs if r["frames"] >= 3]

    report = {
        "dump": str(args.dump), "policy": policy, "overridden": overridden,
        "frames": len(frames), "candidates": int(data["offsets"][-1]),
        "observed": int(observed.sum()),
        "unobserved": [i + 1 for i, value in enumerate(observed) if not value],
        "runs_ge_3": reported,
        "switches_ge_3": max(0, len(reported) - 1),
    }
    print("== replay %s" % args.dump.name)
    print("frames %d, candidates %d, observed %d" % (len(frames), report["candidates"],
                                                     report["observed"]))
    if report["unobserved"]:
        print("unobserved spans: %s"
              % ", ".join("f%d-f%d" % s for s in spans(report["unobserved"])))
    for run in reported:
        print("   f%-4d..f%-4d  %4d frames  candidate %d"
              % (run["start"], run["end"], run["frames"], run["candidate"]))

    status = 0
    if not overridden:
        dumped_picked = np.asarray(data["picked"], dtype=int)
        same = bool(len(dumped_picked) == len(picked) and (dumped_picked == picked).all())
        report["reproduced_dump_picks"] = same
        print("reproduces the dump's own picks: %s" % ("yes" if same else "NO"))
        if not same:
            differing = np.flatnonzero(dumped_picked != picked) + 1
            print("   frames where they differ: %s" % differing[:20].tolist())
            status = 1
    def compare(label: str, kind: str, boxes, provenance=None):
        reference = np.asarray(boxes, dtype=float)
        if len(reference) != len(box_array):
            print("%s has %d frames, replay %d - not comparable"
                  % (label, len(reference), len(box_array)))
            report["baseline_comparable"] = False
            return
        delta = np.abs(reference - box_array).max(1)
        moved = [int(i + 1) for i in np.flatnonzero(delta > 0.5)]
        report.update({"baseline_kind": kind, "baseline": label,
                       "baseline_comparable": True,
                       "baseline_moved_frames": moved,
                       "baseline_max_delta_px": round(float(np.nanmax(delta)), 1)})
        if provenance:
            report["baseline_source"] = provenance
        print("vs %s: %d of %d frame(s) differ by > 0.5 px, max %.1f px%s"
              % (label, len(moved), len(reference), float(np.nanmax(delta)),
                 (" (%s)" % ", ".join("f%d" % f for f in moved[:12])) if moved else ""))

    if args.baseline:
        compare("explicit baseline %s" % args.baseline.name, "file",
                np.load(args.baseline)["boxes"], str(args.baseline))
    elif "take_boxes" in data.files:
        provenance = {}
        if "take_source" in data.files:
            try:
                provenance = json.loads(str(data["take_source"]))
            except json.JSONDecodeError:
                provenance = {}
        print("dump was recorded over %s (sha256 %s, %s)"
              % (provenance.get("path", "an unnamed tracking.npz"),
                 str(provenance.get("sha256", ""))[:12], provenance.get("mtime", "unknown")))
        compare("the take's own boxes", "take", data["take_boxes"], provenance)
    elif not args.set:
        print("no take boxes in this dump: it predates the `take_boxes` field, so there is "
              "nothing to score the replay against")

    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(report, indent=2, default=str) + "\n")
        print("WROTE %s" % args.json)
    return status


if __name__ == "__main__":
    raise SystemExit(main())
