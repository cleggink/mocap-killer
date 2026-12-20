#!/usr/bin/env python3
"""Does the solver's depth follow the performer's apparent size?

Placement has to take depth from the solver, and the take-wide residual of 12.29 px
root anchoring is the price of that. The image *does* carry a depth measurement of its
own: a person of known statute seen at depth z covers `fx * H / z` pixels, so
`z = fx * H / h_observed`. This tool compares that estimate with the depth the solver
chose, per frame, and reports how much of the solver's depth motion is explained by the
performer's apparent size.

It is an instrument, not a stage: it does not write a project, and it says nothing about
absolute scale when `fx` is the `hypot` default - a wrong focal scales every estimate by
the same factor, so only the *variation* is being tested here.

    .venv-pose/bin/python tools/silhouette_depth.py \
        --project _rgbmocap/.linux-spike/flow163/flowhmr \
        --pose out/stage_runs/flow163_pose.json --track 0 \
        --json out/stage_runs/silhouette_depth_flow163.json
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

import numpy as np

# Pose landmarks used for the observed height: eyes/nose to ankle, the same span the
# model's own stature covers. Visibility threshold keeps a turned head out of it.
TOP = (0, 2, 5, 7, 8)     # nose, eyes, ears
BOTTOM = (27, 28, 29, 30, 31, 32)


def observed_height(pose_path, frames, track):
    pose = json.loads(Path(pose_path).read_text(encoding="utf-8"))
    people = pose if isinstance(pose, list) else (pose.get("frames") or pose.get("people") or [])
    heights = np.full(frames, np.nan)
    for index in range(frames):
        entry = people[index] if index < len(people) else None
        candidates = (entry.get("people") if isinstance(entry, dict) else entry) or []
        person = next((p for p in candidates if track is None or p.get("track") == track), None)
        if not person:
            continue
        landmarks = person.get("landmarks") or []
        top = [landmarks[i] for i in TOP if i < len(landmarks)
               and float(landmarks[i].get("visibility", 0)) >= 0.5]
        bottom = [landmarks[i] for i in BOTTOM if i < len(landmarks)
                  and float(landmarks[i].get("visibility", 0)) >= 0.5]
        if top and bottom:
            heights[index] = (max(float(p["y"]) for p in bottom)
                              - min(float(p["y"]) for p in top))
    return heights


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--project", required=True, type=Path)
    parser.add_argument("--pose", required=True, type=Path)
    parser.add_argument("--track", default=None)
    parser.add_argument("--joints", default="initial_joints.npz")
    parser.add_argument("--stature", type=float, default=1.70,
                        help="performer height in metres (ExMR measured 1.70-1.74)")
    parser.add_argument("--json", type=Path, default=None)
    args = parser.parse_args()

    project = args.project.expanduser().resolve()
    track = int(args.track) if args.track is not None else None
    with np.load(project / args.joints) as data:
        joints = np.asarray(data["joints"], dtype=np.float64)
    depth = joints[:, 0, 2]
    with np.load(project / "flow_camera.npz") as data:
        K = np.asarray(data["K"]).reshape(-1, 3)
        image = np.asarray(data["image_size_hw"], dtype=float).reshape(-1)
    fx = float(K[0, 0])
    height_px = float(image[0])          # image_size_hw is (height, width)
    fraction = observed_height(args.pose, len(joints), track)
    # A performer seen at less than a quarter of the frame height gives a noisy
    # estimate (a landmark flickers and the implied depth doubles), so those frames
    # are excluded rather than allowed to dominate the span.
    used = (np.isfinite(fraction) & np.isfinite(depth)
            & (fraction > 0.25) & (fraction < 1.0) & (depth > 0.1))
    if used.sum() < 10:
        print("only %d frames have both a pose height and a depth: nothing to compare"
              % int(used.sum()), file=sys.stderr)
        return 2

    # `fraction` is normalised image height, so the observed height is fraction * height.
    measured = fx * args.stature / (fraction * height_px)          # z from apparent size
    measured, solver = measured[used], depth[used]
    # One robust pass: a single baggy-trouser frame should not set the statistics.
    ratio = np.log(measured / solver)
    centre = float(np.median(ratio))
    spread = float(np.median(np.abs(ratio - centre))) or 1e-6
    keep = np.abs(ratio - centre) <= 3 * spread
    measured, solver = measured[keep], solver[keep]
    scale = float(np.median(measured / solver))
    residual = measured / scale - solver
    solver_span = float(np.percentile(solver, 95) - np.percentile(solver, 5))
    measured_span = float(np.percentile(measured / scale, 95)
                          - np.percentile(measured / scale, 5))
    correlation = float(np.corrcoef(np.log(measured), np.log(solver))[0, 1])
    drift_ratio = (float(np.std(residual)) / solver_span) if solver_span > 1e-6 else float("inf")

    print("take: %s  (%d frames, %d measured, %d after the robust pass)"
          % (project, len(joints), int(used.sum()), int(keep.sum())))
    print("fx used: %.1f px   stature: %.2f m" % (fx, args.stature))
    print("")
    print("solver depth      median %.2f m, 5-95%% span %.2f m" % (float(np.median(solver)), solver_span))
    print("apparent-size z   median %.2f m after a x%.3f global scale" % (
        float(np.median(measured / scale)), scale))
    print("                  5-95%% span %.2f m" % measured_span)
    print("log-log correlation %.3f" % correlation)
    print("unexplained depth: std %.3f m = %s of the solver's own span"
          % (float(np.std(residual)),
             "n/a" if drift_ratio == float("inf") else "%.0f%%" % (100 * drift_ratio)))
    verdict = ("depth follows apparent size" if correlation > 0.8 and drift_ratio < 0.5
               else "depth does not follow apparent size; a size-derived depth is a candidate")
    print("verdict: %s" % verdict)

    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps({
            "project": str(project), "frames": int(len(joints)), "usable": int(used.sum()),
            "fx": round(fx, 2), "stature_m": args.stature,
            "measured_frames": int(keep.sum()),
            "solver_depth_median_m": round(float(np.median(solver)), 3),
            "solver_depth_span_m": round(solver_span, 3),
            "apparent_depth_median_m": round(float(np.median(measured / scale)), 3),
            "apparent_depth_span_m": round(measured_span, 3),
            "global_scale": round(scale, 4),
            "log_correlation": round(correlation, 4),
            "unexplained_std_m": round(float(np.std(residual)), 4),
            "unexplained_fraction_of_span": round(drift_ratio, 4),
            "verdict": verdict,
            "caveat": "fx is the assumed focal, so only the variation is measured",
        }, indent=2), encoding="utf-8")
        print("report: %s" % args.json)
    return 0


if __name__ == "__main__":
    sys.exit(main())
