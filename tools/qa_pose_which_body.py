#!/usr/bin/env python3
"""Draw MediaPipe's detections (and the solver's skeleton) on one still.

Used to answer a single question per frame: which body is each MediaPipe
detection, and is the solved skeleton on the performer? The still already has
the box and the skeleton; this adds MediaPipe's 33 landmarks for every detection,
each in its own colour, labelled with the detection index and its hip pixel.

    tools/qa_pose_which_body.py --take <dir> --pose <json> --stills <dir> \
        --frames 1,51,95,121,163 --outdir out/qa_1124/which
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from qa_take_frames import GRADED, fk, parse_bvh, project  # noqa: E402

COLOURS = [(60, 60, 255), (255, 120, 60), (60, 255, 200), (200, 60, 255)]
EDGES = [(0, 1), (1, 2), (2, 3), (3, 7), (0, 4), (4, 5), (5, 6), (6, 8),
         (9, 10), (11, 12), (11, 13), (13, 15), (12, 14), (14, 16),
         (23, 24), (23, 25), (25, 27), (27, 29), (29, 31), (24, 26), (26, 28),
         (28, 30), (30, 32), (11, 23), (12, 24)]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--take", required=True, type=Path)
    ap.add_argument("--pose", required=True, type=Path)
    ap.add_argument("--stills", required=True, type=Path)
    ap.add_argument("--frames", default="1,51,95,121,163")
    ap.add_argument("--outdir", required=True, type=Path)
    a = ap.parse_args()
    a.outdir.mkdir(parents=True, exist_ok=True)

    joints, ft, n, data = parse_bvh(a.take / "motion.bvh")
    joints[0].offset = np.zeros(3)
    world = fk(joints, data)
    cam = json.loads((a.take / "scene_camera.json").read_text())
    K = np.asarray(cam["K"], dtype=np.float64)
    w2c = np.asarray(cam["world_to_camera"], dtype=np.float64)[:3, :4]
    boxes = np.asarray(np.load(a.take / "tracking.npz", allow_pickle=True)["boxes"], dtype=np.float64)
    pose = json.loads(a.pose.read_text())
    pw, ph, fps = float(pose["width"]), float(pose["height"]), float(pose["fps"])

    report = []
    for f_txt in a.frames.split(","):
        fi = int(f_txt) - 1
        img = cv2.imread(str(a.stills / f"f{fi + 1:03d}.png"))
        src = min(int(round(fi * ft * fps)), len(pose["frames"]) - 1)
        people = pose["frames"][src].get("people") or []
        uv = project(np.stack([world[nm][fi] for nm in GRADED]), K, w2c)
        x0, y0, x1, y1 = boxes[fi]
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        rows = []
        for k, p in enumerate(people):
            col = COLOURS[k % len(COLOURS)]
            lm = p["landmarks"]
            pts = [(int(l["x"] * pw), int(l["y"] * ph)) for l in lm]
            for i, j in EDGES:
                cv2.line(img, pts[i], pts[j], (0, 0, 0), 5, cv2.LINE_AA)
                cv2.line(img, pts[i], pts[j], col, 2, cv2.LINE_AA)
            for i in (23, 24, 11, 12, 27, 28):
                cv2.circle(img, pts[i], 5, col, -1, cv2.LINE_AA)
            hip = ((pts[23][0] + pts[24][0]) // 2, (pts[23][1] + pts[24][1]) // 2)
            d = float(np.hypot(hip[0] - cx, hip[1] - cy))
            cv2.putText(img, f"mp{k} hip{hip} {d:.0f}px", (pts[0][0] - 40, max(70, pts[0][1] - 12)),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 0, 0), 4, cv2.LINE_AA)
            cv2.putText(img, f"mp{k} hip{hip} {d:.0f}px", (pts[0][0] - 40, max(70, pts[0][1] - 12)),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.6, col, 1, cv2.LINE_AA)
            cv2.circle(img, hip, 7, (255, 255, 255), -1, cv2.LINE_AA)
            rows.append({"det": k, "hip_px": hip, "dist_to_box_centre_px": round(d, 1)})
        # solver hips, for comparison
        cv2.drawMarker(img, (int(uv[0, 0]), int(uv[0, 1])), (0, 255, 255), cv2.MARKER_CROSS, 26, 3)
        cv2.putText(img, f"f{fi + 1:03d}  solver hips {(int(uv[0, 0]), int(uv[0, 1]))}  "
                         f"box cx {int(cx)},{int(cy)}  mp dets {len(people)}",
                    (12, 690), cv2.FONT_HERSHEY_SIMPLEX, 0.62, (0, 0, 0), 5, cv2.LINE_AA)
        cv2.putText(img, f"f{fi + 1:03d}  solver hips {(int(uv[0, 0]), int(uv[0, 1]))}  "
                         f"box cx {int(cx)},{int(cy)}  mp dets {len(people)}",
                    (12, 690), cv2.FONT_HERSHEY_SIMPLEX, 0.62, (0, 255, 255), 1, cv2.LINE_AA)
        cv2.imwrite(str(a.outdir / f"which_f{fi + 1:03d}.jpg"), img, [cv2.IMWRITE_JPEG_QUALITY, 88])
        report.append({"frame": fi + 1, "src_frame": src, "detections": rows,
                       "solver_hips_px": [round(float(uv[0, 0]), 1), round(float(uv[0, 1]), 1)],
                       "box_centre": [round(float(cx), 1), round(float(cy), 1)]})
    print(json.dumps(report, indent=1))
    (a.outdir / "which.json").write_text(json.dumps(report, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
