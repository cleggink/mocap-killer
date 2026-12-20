#!/usr/bin/env python3
"""Ask a second pose model what it sees at the strike.

G10 says the solved body's knee is at 117 deg where MediaPipe's world landmarks say
158 deg. That is one model disagreeing with one solver, and both could be wrong. This
compares two independent pose models on the same pixels, from the same crops:

    ViTPose-H (the COCO-17 head GVHMR uses, `features --phase pose`)   vs
    MediaPipe pose landmarks (heavy model, the one the gate scores against)

ViTPose ran on the clip's own tracked crops (`features --phase pose`); this compares the two
models on the same pixels, so it is a model comparison, not a tracking one. Joint positions
are compared in pixels (no alignment: both are in the same image frame) and, more usefully
for the bent-knee question, the 2D hip-knee-ankle angle from each model is reported per
frame - an angle that needs no camera at all.

    _rgbmocap/runtime/bin/python tools/pose_crosscheck.py \
        --keypoints _rgbmocap/.linux-spike/refcheck/gvhmr/gvhmr_keypoints.pt \
        --pose out/stage_runs/clip001_pose.json \
        --strike 80 --window 60-140 --json out/stage_runs/pose_crosscheck_clip001.json

Reading it: a small median distance (a few px) means the two models agree on where the
body is and the G10 knee disagreement is a 3D-from-2D problem, not a 2D disagreement.
A large one means one of them is on the wrong person or mislocalising the joint, and the
gate's reference itself is suspect.
"""

from __future__ import annotations

import argparse
import json
import sys

import numpy as np

# COCO-17 index -> MediaPipe pose landmark index (33). Eyes and ears are included but
# reported separately: both models are weakest there and they are irrelevant to a kick.
COCO_TO_MEDIAPIPE = {
    0: 0, 1: 2, 2: 5, 3: 7, 4: 8,
    5: 11, 6: 12, 7: 13, 8: 14, 9: 15, 10: 16,
    11: 23, 12: 24, 13: 25, 14: 26, 15: 27, 16: 28,
}
COCO_NAMES = ["nose", "l_eye", "r_eye", "l_ear", "r_ear", "l_shoulder", "r_shoulder",
              "l_elbow", "r_elbow", "l_wrist", "r_wrist", "l_hip", "r_hip",
              "l_knee", "r_knee", "l_ankle", "r_ankle"]
FACE_NAMES = set(COCO_NAMES[:5])  # eyes and ears: both models are weakest there and they are
                                 # irrelevant to a kick, so the body distances leave them out
LEFT_KNEE = (11, 13, 15)   # l_hip, l_knee, l_ankle
RIGHT_KNEE = (12, 14, 16)  # r_hip, r_knee, r_ankle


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


def planar_angle(a, b, c):
    first, second = a - b, c - b
    cosine = first @ second / max(float(np.linalg.norm(first) * np.linalg.norm(second)), 1e-9)
    return float(np.degrees(np.arccos(max(-1.0, min(1.0, cosine)))))


def load_keypoints(path):
    import torch
    return np.asarray(torch.load(path, map_location="cpu",
                                 weights_only=False).detach().cpu().numpy(), dtype=float)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--keypoints", required=True)
    ap.add_argument("--pose", required=True)
    ap.add_argument("--fps", type=float, default=30.0, help="fps of the tracked project")
    ap.add_argument("--strike", type=int, default=None, help="frame to quote in full (1-based)")
    ap.add_argument("--window", default=None, help="e.g. 70-140, defaults to every frame")
    ap.add_argument("--json", default=None)
    args = ap.parse_args()

    keypoints = load_keypoints(args.keypoints)
    pose = json.load(open(args.pose))
    width, height = float(pose["width"]), float(pose["height"])
    src = pose["frames"]
    src_fps = float(pose.get("fps", 50.0))

    if args.window:
        first, last = (int(v) for v in args.window.split("-"))
    else:
        first, last = 1, len(keypoints)
    frames = [f for f in range(first, last + 1) if 1 <= f <= len(keypoints)]

    rows, per_joint = [], {name: [] for name in COCO_NAMES}
    for frame in frames:
        index = min(len(src) - 1, int(round((frame - 1) / args.fps * src_fps)))
        people = src[index].get("people") or []
        vitpose = keypoints[frame - 1][:, :2]
        # Match on ViTPose's own box, not the tracked box: during contact the tracked box
        # is a union of both men, and choosing a person by that would compare the man in
        # the crop with his opponent. The question here is whether the two models see the
        # same body, so the body has to be ViTPose's.
        vitpose_box = np.concatenate([vitpose.min(0), vitpose.max(0)])
        best, best_iou, best_track = None, 0.0, None
        for person in people:
            overlap = iou(vitpose_box, landmark_box(person, width, height))
            if overlap > best_iou:
                best, best_iou, best_track = person, overlap, person.get("track")
        if best is None:
            continue
        mediapipe = np.array([[lm["x"] * width, lm["y"] * height] for lm in best["landmarks"]],
                             dtype=float)
        distances = {}
        for coco, mp_index in COCO_TO_MEDIAPIPE.items():
            distance = float(np.linalg.norm(vitpose[coco] - mediapipe[mp_index]))
            distances[COCO_NAMES[coco]] = distance
            per_joint[COCO_NAMES[coco]].append(distance)
        body = [v for name, v in distances.items() if name not in FACE_NAMES]
        row = {"frame": frame, "person": best_track, "box_iou": round(best_iou, 3),
               "median_px": round(float(np.median(body)), 1),
               "max_px": round(float(np.max(body)), 1),
               "per_joint_px": {k: round(v, 1) for k, v in distances.items()},
               "left_knee_vitpose": round(planar_angle(vitpose[LEFT_KNEE[0]], vitpose[LEFT_KNEE[1]],
                                                        vitpose[LEFT_KNEE[2]]), 1),
               "left_knee_mediapipe": round(planar_angle(mediapipe[LEFT_KNEE[0]],
                                                         mediapipe[LEFT_KNEE[1]],
                                                         mediapipe[LEFT_KNEE[2]]), 1),
               "right_knee_vitpose": round(planar_angle(vitpose[RIGHT_KNEE[0]],
                                                        vitpose[RIGHT_KNEE[1]],
                                                        vitpose[RIGHT_KNEE[2]]), 1),
               "right_knee_mediapipe": round(planar_angle(mediapipe[RIGHT_KNEE[0]],
                                                          mediapipe[RIGHT_KNEE[1]],
                                                          mediapipe[RIGHT_KNEE[2]]), 1)}
        rows.append(row)

    if not rows:
        raise SystemExit("no frame had a person to compare against")
    print("== %d frames compared (f%d-f%d)" % (len(rows), rows[0]["frame"], rows[-1]["frame"]))
    # Frames where ViTPose and MediaPipe are demonstrably on the same man: their boxes
    # agree. The rest are frames where one model lost the performer, and mixing them into
    # the median would report a person mismatch as a pose disagreement.
    matched = [row for row in rows if row["box_iou"] >= 0.5]
    if not matched:
        print("no frame had both models on the same man: nothing to compare")
        return 1
    medians = sorted(row["median_px"] for row in matched)
    knee_gap = [abs(row["left_knee_vitpose"] - row["left_knee_mediapipe"]) for row in matched]
    worst = sorted((k, float(np.median(v))) for k, v in per_joint.items() if v)[::-1][:5]
    report = {
        "keypoints": args.keypoints, "pose": args.pose,
        "frames": len(rows), "window": [rows[0]["frame"], rows[-1]["frame"]],
        "frames_both_on_the_same_man": len(matched),
        "distance_px": {"median": round(float(np.median(medians)), 1),
                        "p90": round(float(np.percentile(medians, 90)), 1),
                        "max": round(float(np.max(medians)), 1)},
        "per_joint_median_px": {k: round(float(np.median(v)), 1)
                                for k, v in per_joint.items() if v},
        "left_knee_gap_deg": {"median": round(float(np.median(knee_gap)), 1),
                              "p90": round(float(np.percentile(knee_gap, 90)), 1)},
        "rows": rows,
    }

    print("both models on the same man in %d of %d frames (box IoU >= 0.5)"
          % (len(matched), len(rows)))
    print("keypoint distance: median %.1f px, p90 %.1f px, max %.1f px"
          % (report["distance_px"]["median"], report["distance_px"]["p90"],
             report["distance_px"]["max"]))
    print("worst joints (median px): %s" % ", ".join("%s %.1f" % (k, v) for k, v in worst))
    print("left knee 2D angle, ViTPose vs MediaPipe: median gap %.1f deg, p90 %.1f deg"
          % (report["left_knee_gap_deg"]["median"], report["left_knee_gap_deg"]["p90"]))
    if args.strike:
        hit = [row for row in rows if row["frame"] == args.strike]
        if hit:
            row = hit[0]
            print("strike f%d: left knee ViTPose %.1f deg, MediaPipe %.1f deg"
                  % (row["frame"], row["left_knee_vitpose"], row["left_knee_mediapipe"]))
            print("            median joint distance %.1f px on person %s (box IoU %.2f)"
                  % (row["median_px"], row["person"], row["box_iou"]))
    for side in ("left", "right"):
        key = "%s_knee_%s"
        bent_v = min(matched, key=lambda r: r[key % (side, "vitpose")])
        bent_m = min(matched, key=lambda r: r[key % (side, "mediapipe")])
        print("%-5s knee minimum: ViTPose %.1f deg at f%d, MediaPipe %.1f deg at f%d"
              % (side, bent_v[key % (side, "vitpose")], bent_v["frame"],
                 bent_m[key % (side, "mediapipe")], bent_m["frame"]))
    if args.json:
        json.dump(report, open(args.json, "w"), indent=1)
        print("WROTE %s" % args.json)
    return 0


if __name__ == "__main__":
    sys.exit(main())
