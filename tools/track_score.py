#!/usr/bin/env python3
"""Score a `track` output against the people it was supposed to be following.

Iterating on `engines.track` blind is how D16 happened: every variant reports
`observed: 163/163` and looks fine in numbers, while the box sits on the wrong
performer. This turns that into a number.

MediaPipe pose extraction on the same footage gives one bounding box per detected
person per frame (from the landmarks, so it is a joint box rather than a
silhouette box - comparable between frames and between candidates, which is what
matters here). Each tracked box is assigned to whichever person it overlaps most,
and the report says:

    identity sequence   which person the box is on, frame by frame
    switches            how many times that person changes, and where
    unobserved          frames the stage itself marked as not seen
    overlap             median IoU with the assigned person's joint box
    plausibility        box height / width distribution

    .venv-pose/bin/python tools/track_score.py \
        --npz _rgbmocap/.linux-spike/flow163/flowhmr/tracking.npz \
        --pose out/stage_runs/flow163_pose.json --json out/qa_visual_review/track_score.json

A tracking run is *good* when the identity sequence is one person from the first
to the last frame, `unobserved` is 0, and overlap is steady. Anything else is a
regression to be measured against the previous run, not argued about.
"""

from __future__ import annotations

import argparse
import json
import sys

import numpy as np


def landmark_box(person, width, height):
    xs = [lm["x"] * width for lm in person["landmarks"]]
    ys = [lm["y"] * height for lm in person["landmarks"]]
    return np.array([min(xs), min(ys), max(xs), max(ys)], dtype=float)


def iou(a, b):
    tl = np.maximum(a[:2], b[:2])
    br = np.minimum(a[2:], b[2:])
    inter = np.maximum(br - tl, 0).prod()
    area = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return float(inter / max(area, 1e-6))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--npz", required=True)
    ap.add_argument("--pose", default="/tmp/source_pose.json",
                    help="MediaPipe pose JSON for the same footage (pose_extract.py)")
    ap.add_argument("--fps", type=float, default=30.0, help="fps of the tracked project")
    ap.add_argument("--min-hold", type=int, default=3,
                    help="identity changes shorter than this are counted as noise")
    ap.add_argument("--label", default="")
    ap.add_argument("--json", default=None)
    args = ap.parse_args()

    data = np.load(args.npz)
    boxes = np.asarray(data["boxes"], dtype=float)
    observed = np.asarray(data["observed"]) if "observed" in data.files else np.ones(len(boxes), bool)
    pose = json.load(open(args.pose))
    src = pose["frames"]
    src_fps = float(pose.get("fps", 50.0))

    rows = []
    for f, box in enumerate(boxes):
        s = min(len(src) - 1, int(round(f / args.fps * src_fps)))
        people = src[s].get("people") or []
        best, best_iou, best_track = None, 0.0, None
        for person in people:
            pb = landmark_box(person, 1280.0, 720.0)
            overlap = iou(box, pb)
            if overlap > best_iou:
                best, best_iou, best_track = pb, overlap, person.get("track")
        rows.append({"frame": f + 1, "t_s": round(f / args.fps, 3),
                     "observed": bool(observed[f]),
                     "x1": round(box[0]), "y1": round(box[1]),
                     "x2": round(box[2]), "y2": round(box[3]),
                     "w": round(box[2] - box[0]), "h": round(box[3] - box[1]),
                     "track": best_track, "iou": round(best_iou, 3)})

    # collapse to runs, then ignore very short runs (landmark dropouts, not switches)
    runs, current = [], None
    for row in rows:
        if current is None or row["track"] != current["track"]:
            if current is not None:
                runs.append(current)
            current = {"track": row["track"], "start": row["frame"], "end": row["frame"],
                       "frames": 1}
        else:
            current["end"] = row["frame"]
            current["frames"] += 1
    if current:
        runs.append(current)
    significant = [r for r in runs if r["frames"] >= args.min_hold]
    # merge adjacent runs that agree once short interruptions are dropped
    merged = []
    for run in significant:
        if merged and merged[-1]["track"] == run["track"]:
            merged[-1]["end"] = run["end"]
            merged[-1]["frames"] += run["frames"]
        else:
            merged.append(dict(run))

    matched = [r["iou"] for r in rows if r["observed"] and r["track"] is not None]
    heights = [r["h"] for r in rows if r["observed"]]
    report = {
        "npz": args.npz, "label": args.label, "frames": len(rows),
        "observed": int(sum(r["observed"] for r in rows)),
        "unobserved_frames": [r["frame"] for r in rows if not r["observed"]],
        "identity_runs": merged,
        "identity_switches": max(0, len(merged) - 1),
        "overlap_median": round(float(np.median(matched)), 3) if matched else None,
        "overlap_p10": round(float(np.percentile(matched, 10)), 3) if matched else None,
        "height_median_px": int(np.median(heights)) if heights else None,
        "height_min_px": int(min(heights)) if heights else None,
        "rows": rows,
    }

    print("== %s" % (args.label or args.npz))
    print("frames %d, observed %d, unobserved %d" % (
        report["frames"], report["observed"], len(report["unobserved_frames"])))
    print("identity runs (>= %d frames):" % args.min_hold)
    for run in merged:
        print("   f%-4d..f%-4d  %4d frames  person %s" % (
            run["start"], run["end"], run["frames"], run["track"]))
    print("identity switches: %d" % report["identity_switches"])
    print("overlap with the assigned person: median %.3f, p10 %.3f" % (
        report["overlap_median"] or 0.0, report["overlap_p10"] or 0.0))
    print("box height px: median %s, min %s" % (
        report["height_median_px"], report["height_min_px"]))
    if report["unobserved_frames"]:
        spans, start = [], report["unobserved_frames"][0]
        end = start
        for f in report["unobserved_frames"][1:]:
            if f != end + 1:
                spans.append((start, end))
                start = f
            end = f
        spans.append((start, end))
        print("unobserved spans: %s" % ", ".join("f%d-f%d" % s for s in spans))

    if args.json:
        json.dump(report, open(args.json, "w"), indent=1)
        print("WROTE %s" % args.json)
    return 0


if __name__ == "__main__":
    sys.exit(main())
