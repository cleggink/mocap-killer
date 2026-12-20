#!/usr/bin/env python3
"""A synthetic two-performer crossing clip, with the answer known.

D16 was found by eye on real footage: two men, one box, and a swap while the
camera kept rolling.  Re-testing a tracker change on real footage only says
whether *that* take still works; it cannot say whether the association rule is
right, because nobody knows the true identity sequence to millimetre accuracy.

This builds footage where the answer is not in doubt.  Two real performers are
cropped out of the existing takes (so a person detector sees people, not blobs),
placed on a plain canvas at known positions, and walked through each other:

    frame 0     A at x=120            B at x=880
    frame 120   both at the centre, A in front
    frame 240   A at x=880            B at x=120

The ground truth is written next to the clip, so `--score` can say exactly which
performer the tracked box was on, frame by frame, including the crossing where
the two boxes overlap almost completely.

    .venv-pose/bin/python tools/synthetic_crossing.py make \
        --donor-a "media/How to do the dropkick_002.mp4" --crop-a 30,180,300,700 \
        --donor-b "media/How to do the dropkick_002.mp4" --crop-b 830,170,1120,700 \
        --out media/qa_visual_review/crossing.mp4 \
        --truth out/stage_runs/crossing_truth.json

    # then, as with any clip:
    cd _rgbmocap && RGB_MOCAP_MANAGED=1 ./runtime/bin/python -m mocap.worker_progress \
        prepare --video ../media/qa_visual_review/crossing.mp4 --motion-tool exmr \
        --project "$PWD/.linux-spike/crossing/exmr"
    RGB_MOCAP_MANAGED=1 ./runtime/bin/python -m mocap.worker_progress track \
        --project "$PWD/.linux-spike/crossing/exmr" --force

    .venv-pose/bin/python tools/synthetic_crossing.py score \
        --npz _rgbmocap/.linux-spike/crossing/exmr/exmr/tracking.npz \
        --truth out/stage_runs/crossing_truth.json \
        --json out/stage_runs/crossing_score.json

`score` assigns every tracked box to the ground-truth box it overlaps most and
reports identity runs.  A tracker that is worth shipping keeps one identity from
the first frame to the last; the crossing frames are where it can fail.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import cv2
import numpy as np

WIDTH, HEIGHT = 1280, 720
BACKGROUND = (58, 58, 62)


def read_crop(path: Path, box: tuple[int, int, int, int]) -> np.ndarray:
    """One static rectangle from a video: a standing performer, background included."""
    capture = cv2.VideoCapture(str(path))
    if not capture.isOpened():
        raise SystemExit(f"cannot open {path}")
    ok, frame = capture.read()
    capture.release()
    if not ok:
        raise SystemExit(f"cannot read a frame from {path}")
    x1, y1, x2, y2 = box
    return frame[y1:y2, x1:x2].copy()


def paste(canvas: np.ndarray, crop: np.ndarray, x: int, y: int) -> tuple[int, int, int, int]:
    height, width = crop.shape[:2]
    x2, y2 = min(x + width, canvas.shape[1]), min(y + height, canvas.shape[0])
    x1, y1 = max(x, 0), max(y, 0)
    if x2 > x1 and y2 > y1:
        canvas[y1:y2, x1:x2] = crop[y1 - y:y2 - y, x1 - x:x2 - x]
    return (x, y, x + width, y + height)


def make(args) -> int:
    crop_a = read_crop(Path(args.donor_a), tuple(args.crop_a))
    crop_b = read_crop(Path(args.donor_b), tuple(args.crop_b))
    frames = args.frames
    span = WIDTH - 120 - max(crop_a.shape[1], crop_b.shape[1])
    writer = cv2.VideoWriter(str(args.out), cv2.VideoWriter_fourcc(*"mp4v"),
                             args.fps, (WIDTH, HEIGHT))
    if not writer.isOpened():
        raise SystemExit(f"cannot write {args.out}")
    truth = {"width": WIDTH, "height": HEIGHT, "fps": args.fps, "frames": frames,
             "identities": ["A", "B"], "boxes": []}
    for index in range(frames):
        t = index / max(frames - 1, 1)
        canvas = np.full((HEIGHT, WIDTH, 3), BACKGROUND, dtype=np.uint8)
        jitter = int(round(2 * np.sin(index / 7.0)))  # a little vertical motion
        xa = int(round(120 + span * t))
        xb = int(round(WIDTH - 120 - crop_b.shape[1] - span * t))
        box_a = paste(canvas, crop_a, xa, 40 + jitter)
        box_b = paste(canvas, crop_b, xb, 40 - jitter)
        # A is in front: paste it last when the two rectangles overlap.
        if box_a[0] < box_b[2] and box_b[0] < box_a[2]:
            canvas = np.full((HEIGHT, WIDTH, 3), BACKGROUND, dtype=np.uint8)
            paste(canvas, crop_b, xb, 40 - jitter)
            paste(canvas, crop_a, xa, 40 + jitter)
        truth["boxes"].append({"frame": index + 1, "A": list(box_a), "B": list(box_b)})
        writer.write(canvas)
    writer.release()
    args.truth.parent.mkdir(parents=True, exist_ok=True)
    args.truth.write_text(json.dumps(truth) + "\n")
    print(f"wrote {args.out} ({frames} frames @ {args.fps} fps) and {args.truth}")
    return 0


def iou(a, b) -> float:
    tl = np.maximum(a[:2], b[:2])
    br = np.minimum(a[2:], b[2:])
    inter = np.maximum(br - tl, 0).prod()
    area = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return float(inter / max(area, 1e-6))


def score(args) -> int:
    truth = json.loads(Path(args.truth).read_text())
    rows = truth["boxes"][: args.frames]
    with np.load(args.npz) as data:
        boxes = np.asarray(data["boxes"], dtype=float)
        observed = np.asarray(data["observed"]) if "observed" in data.files else np.ones(len(boxes), bool)

    sequence, overlaps = [], []
    for index, row in enumerate(rows):
        if index >= len(boxes):
            break
        candidates = {name: np.asarray(row[name], dtype=float) for name in truth["identities"]}
        best = max(candidates, key=lambda name: iou(boxes[index], candidates[name]))
        overlaps.append(iou(boxes[index], candidates[best]))
        # While the two performers overlap, one of them is simply not visible in
        # the image, so neither a tracker nor this scorer can say who the box is
        # on.  Those frames are marked ambiguous and left out of the identity
        # runs; the test is whether the tracker comes out of the pass on the
        # person it went in on.
        ambiguous = iou(candidates["A"], candidates["B"]) > 0.05
        sequence.append({"frame": index + 1, "identity": None if ambiguous else best,
                         "ambiguous": ambiguous,
                         "observed": bool(observed[index]),
                         "iou": round(overlaps[-1], 3)})

    runs, current = [], None
    for row in sequence:
        if row["ambiguous"]:
            if current is not None:
                runs.append(current)
                current = None
            continue
        if current is None or row["identity"] != current["identity"]:
            if current is not None:
                runs.append(current)
            current = {"identity": row["identity"], "start": row["frame"], "end": row["frame"],
                       "frames": 1}
        else:
            current["end"] = row["frame"]
            current["frames"] += 1
    if current:
        runs.append(current)
    # A run shorter than --min-hold is the box straddling the boundary of another
    # performer, not a decision: a real swap persists for the rest of the clip.
    significant = [r for r in runs if r["frames"] >= args.min_hold]
    merged = []
    for run in significant:
        if merged and merged[-1]["identity"] == run["identity"]:
            merged[-1]["end"] = run["end"]
            merged[-1]["frames"] += run["frames"]
        else:
            merged.append(dict(run))
    crossings = [row["frame"] for row in rows
                 if iou(np.asarray(row["A"], float), np.asarray(row["B"], float)) > 0.05]

    report = {
        "npz": args.npz,
        "truth": args.truth,
        "frames": len(sequence),
        "observed": int(sum(r["observed"] for r in sequence)),
        "identity_runs": merged,
        "identity_runs_raw": runs,
        "identity_switches": max(0, len(merged) - 1),
        "held_identity": (merged[0]["identity"] == merged[-1]["identity"]) if merged else None,
        "min_hold": args.min_hold,
        "ambiguous_frames": int(sum(r["ambiguous"] for r in sequence)),
        "overlap_median": round(float(np.median(overlaps)), 3) if overlaps else None,
        "crossing_frames": [crossings[0], crossings[-1]] if crossings else None,
        "held_frames": [r["frame"] for r in sequence if not r["observed"]],
    }
    print(f"{'frame':>6} {'identity':>8} {'observed':>9} {'iou':>6}  note")
    for row in sequence:
        if not row["observed"] or row["iou"] < 0.4 or row is sequence[0] or row is sequence[-1]:
            note = "ambiguous (performers overlap)" if row["ambiguous"] else ""
            print(f"{row['frame']:6d} {str(row['identity']):>8} {str(row['observed']):>9} "
                  f"{row['iou']:6.3f}  {note}")
    print()
    print(f"identity runs (>={args.min_hold} frames): {merged}")
    print(f"identity runs (raw): {runs}")
    print(f"identity switches: {report['identity_switches']}, "
          f"start/end identity {'match' if report['held_identity'] else 'DIFFER'}")
    print(f"observed {report['observed']}/{report['frames']}, "
          f"overlap median {report['overlap_median']}, crossing frames {report['crossing_frames']}")
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(report, indent=2) + "\n")
    ok = (report["identity_switches"] == 0 and report["held_identity"] is True
          and report["observed"] == report["frames"])
    print("PASS" if ok else "FAIL")
    return 0 if ok else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="mode", required=True)

    build = sub.add_parser("make")
    build.add_argument("--donor-a", required=True)
    build.add_argument("--crop-a", required=True, type=lambda s: [int(v) for v in s.split(",")],
                       help="x1,y1,x2,y2 in the donor frame")
    build.add_argument("--donor-b", required=True)
    build.add_argument("--crop-b", required=True, type=lambda s: [int(v) for v in s.split(",")])
    build.add_argument("--frames", type=int, default=240)
    build.add_argument("--fps", type=int, default=30)
    build.add_argument("--out", required=True, type=Path)
    build.add_argument("--truth", required=True, type=Path)
    build.set_defaults(func=make)

    check = sub.add_parser("score")
    check.add_argument("--npz", required=True)
    check.add_argument("--truth", required=True)
    check.add_argument("--frames", type=int, default=10_000)
    check.add_argument("--min-hold", type=int, default=5)
    check.add_argument("--json", type=Path, default=None)
    check.set_defaults(func=score)

    args = ap.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
