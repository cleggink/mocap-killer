#!/usr/bin/env python3
"""Rebuild a take's crop boxes from the performer's silhouette, and measure it.

The estimators cut their input from the tracked box enlarged by 1.25. When the box comes
from a detector, a crouch or a kick leaves the limb outside that rectangle and the model
is asked to pose a leg it was never shown (D30). This tool recomputes the boxes from a
silhouette source and reports, per frame, whether the strike leg's landmarks fall inside
the rectangle the model actually cuts.

    .venv-pose/bin/python tools/silhouette_boxes.py \
        --npz _rgbmocap/.linux-spike/flow163/flowhmr/tracking.npz \
        --pose out/stage_runs/flow163_pose.json --track 0 \
        --out out/stage_runs/tracking_flow163_silhouette.npz \
        --json out/stage_runs/silhouette_flow163.json

    # masks work the same way and take precedence
    .venv-pose/bin/python tools/silhouette_boxes.py \
        --npz _rgbmocap/.linux-spike/clip001/exmr/tracking.npz \
        --masks out/stage_runs/clip001_masks --track 1 \
        --out out/stage_runs/clip001_tight_silhouette.npz

`--out` is a *new* npz; the input is never rewritten, so the before and after crops can
both be measured. Containment uses the same 1.25 the estimators apply, so a green result
means the model's input rectangle holds the joint - not that the box was merely bigger.
It needs `--pose`, because the landmarks are the measurement; with only masks the boxes
are rebuilt and the containment columns are left out rather than reported as zero.

Exit codes: 0 rebuilt, 2 nothing to rebuild from or no frame had a silhouette.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "_rgbmocap"))
from mocap import silhouette  # noqa: E402

ENLARGE = 1.25  # what ExMR and FlowHMR apply to whatever box they are given
STRIKE_LEG = (("knee", 25), ("ankle", 27), ("toe", 31))


def model_crop(box):
    """The rectangle the estimators cut, from an xyxy box: centre, 1.25x size."""
    x0, y0, x1, y1 = box
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    half_w, half_h = (x1 - x0) * ENLARGE / 2, (y1 - y0) * ENLARGE / 2
    return cx - half_w, cy - half_h, cx + half_w, cy + half_h


def margins(box, width, height, landmarks):
    """Distance from each visible strike-leg landmark to the crop edge, in px."""
    crop = model_crop(box)
    measured = {}
    for name, index in STRIKE_LEG:
        point = landmarks[index]
        if float(point.get("visibility", 0.0)) < 0.3:
            continue
        x, y = float(point["x"]) * width, float(point["y"]) * height
        measured[name] = round(min(x - crop[0], crop[2] - x, y - crop[1], crop[3] - y), 1)
    return measured


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--npz", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--json", type=Path, default=None)
    parser.add_argument("--masks", type=Path, default=None)
    parser.add_argument("--pose", type=Path, default=None)
    parser.add_argument("--track", default=None)
    parser.add_argument("--pad", type=float, default=silhouette.DEFAULT_PAD)
    args = parser.parse_args()
    track = int(args.track) if args.track is not None else None

    with np.load(args.npz) as data:
        boxes = data["boxes"].copy()
        K = np.asarray(data["K"]).reshape(-1, 3)
        stored = {key: data[key] for key in data.files}
    width, height = float(K[0, 2] * 2), float(K[1, 2] * 2)

    people = None
    if args.pose is not None:
        pose = json.loads(args.pose.read_text(encoding="utf-8"))
        people = pose if isinstance(pose, list) else (pose.get("frames") or pose.get("people") or [])

    if args.masks is not None:
        sources = silhouette.sources_from_masks(args.masks, len(boxes), track)
        source = f"masks:{args.masks}"
    elif people is not None:
        sources = silhouette.sources_from_pose(people, len(boxes), track, width, height)
        source = f"pose:{args.pose}"
    else:
        print("no --masks or --pose: nothing to rebuild from", file=sys.stderr)
        return 2

    new_boxes, report = silhouette.fit_boxes(boxes, sources, width, height, args.pad)
    if report["rebuilt"] == 0:
        print("no frame had a silhouette: nothing written", file=sys.stderr)
        return 2

    before = after = None
    if people is not None:
        before, after = [], []
        for index, entry in enumerate(people[:len(boxes)]):
            candidates = entry.get("people") if isinstance(entry, dict) else entry
            person = next((p for p in candidates or []
                           if track is None or p.get("track") == track), None)
            if person is None:
                continue
            before.append(margins(boxes[index], width, height, person["landmarks"]))
            after.append(margins(new_boxes[index], width, height, person["landmarks"]))

    def outside(rows):
        return sum(1 for row in rows if any(value < 0 for value in row.values()))

    def worst(rows):
        values = [value for row in rows for value in row.values()]
        return None if not values else round(min(values), 1)

    report.update({"npz": str(args.npz), "out": str(args.out), "source": source,
                   "track": track, "enlarge": ENLARGE})
    if before is not None:
        report.update({
            "before": {"frames_with_a_leg_landmark_outside": outside(before),
                       "frames": len(before)},
            "after": {"frames_with_a_leg_landmark_outside": outside(after),
                      "frames": len(after)},
            "worst_before_px": worst(before),
            "worst_after_px": worst(after),
        })

    args.out.parent.mkdir(parents=True, exist_ok=True)
    payload = dict(stored)
    payload["boxes"] = new_boxes.astype(np.float32)
    payload["silhouette_source"] = np.array(source)
    np.savez_compressed(args.out, **payload)
    if args.json is not None:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(report, indent=2, default=float) + "\n",
                             encoding="utf-8")

    print(f"rebuilt {report['rebuilt']}/{report['frames']} boxes from {source} "
          f"(median area x{report['median_area_growth']})")
    if before is None:
        print("no --pose: containment of the leg landmarks was not measured")
    else:
        print(f"leg landmark outside the {ENLARGE}x crop: "
              f"{report['before']['frames_with_a_leg_landmark_outside']}/{len(before)} before, "
              f"{report['after']['frames_with_a_leg_landmark_outside']}/{len(after)} after")
        print(f"worst margin: {report['worst_before_px']} px before, "
              f"{report['worst_after_px']} px after")
    print(f"wrote {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
