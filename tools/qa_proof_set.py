#!/usr/bin/env python3
"""Render a take's 163-still proof set, one PNG per frame, with its own index.

The proof set in `out/fresh_mocap_1124/overlay/` was rendered from rev 6 and its
`index.json` still names `769af6cd…`; this tool exists so a re-graded take can be
rendered with the sha it was graded at, into its own directory, without touching
Engineering's record. Frame N is source time (N-1)/30 s and video frame N-1 of the
take's own `input.mp4` (163 frames at 30 fps, 1280x720).

Unlike `qa_take_overlay.py`, which only writes the index, this also draws: the
tracked box, the 22 graded joints and the bones between them, so a still can be
read without the number beside it being taken on trust.

    .venv-pose/bin/python tools/qa_proof_set.py --take <take dir> \\
        --bvh <take dir>/motion_fix.bvh --outdir out/qa_1124/proof_rev7
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from qa_take_overlay import fk, parse_bvh, project  # noqa: E402

GRADED = ["Hips", "Spine", "Spine1", "Spine2", "Neck", "Head",
          "LeftShoulder", "LeftArm", "LeftForeArm", "LeftHand",
          "RightShoulder", "RightArm", "RightForeArm", "RightHand",
          "LeftUpLeg", "LeftLeg", "LeftFoot", "LeftToeBase",
          "RightUpLeg", "RightLeg", "RightFoot", "RightToeBase"]
BONES = [("Hips", "Spine"), ("Spine", "Spine1"), ("Spine1", "Spine2"), ("Spine2", "Neck"),
         ("Neck", "Head"), ("Spine2", "LeftShoulder"), ("LeftShoulder", "LeftArm"),
         ("LeftArm", "LeftForeArm"), ("LeftForeArm", "LeftHand"),
         ("Spine2", "RightShoulder"), ("RightShoulder", "RightArm"),
         ("RightArm", "RightForeArm"), ("RightForeArm", "RightHand"),
         ("Hips", "LeftUpLeg"), ("LeftUpLeg", "LeftLeg"), ("LeftLeg", "LeftFoot"),
         ("LeftFoot", "LeftToeBase"), ("Hips", "RightUpLeg"),
         ("RightUpLeg", "RightLeg"), ("RightLeg", "RightFoot"),
         ("RightFoot", "RightToeBase")]
LEFT = {"LeftShoulder", "LeftArm", "LeftForeArm", "LeftHand",
        "LeftUpLeg", "LeftLeg", "LeftFoot", "LeftToeBase"}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--take", required=True, type=Path)
    ap.add_argument("--bvh", type=Path, help="defaults to <take>/motion.bvh")
    ap.add_argument("--outdir", required=True, type=Path)
    ap.add_argument("--width", type=int, default=0, help="0 keeps the source size")
    a = ap.parse_args()

    bvh = a.bvh or a.take / "motion.bvh"
    joints, frame_time, n_frames, data = parse_bvh(bvh)
    joints[0].offset = np.zeros(3)          # exporter writes absolute root positions
    world = fk(joints, data)

    cam = json.loads((a.take / "scene_camera.json").read_text(encoding="utf-8"))
    K = np.asarray(cam["K"], dtype=np.float64)
    w2c = np.asarray(cam["world_to_camera"], dtype=np.float64)[:3, :4]
    track = np.load(a.take / "tracking.npz", allow_pickle=True)
    boxes = np.asarray(track["boxes"], dtype=np.float64)

    a.outdir.mkdir(parents=True, exist_ok=True)
    cap = cv2.VideoCapture(str(a.take / "input.mp4"))
    if not cap.isOpened():
        raise SystemExit("cannot open input.mp4")
    rows, written = [], 0
    for f in range(n_frames):
        ok, frame = cap.read()
        if not ok:
            break
        pts = np.stack([world[j][f] for j in GRADED], axis=0)
        uv = project(pts, K, w2c)
        px = {j: uv[i] for i, j in enumerate(GRADED)}
        box = boxes[f][:4] if boxes.ndim == 2 else boxes[f, 0, :4]
        x1, y1, x2, y2 = [float(v) for v in box]
        cv2.rectangle(frame, (int(x1), int(y1)), (int(x2), int(y2)), (60, 60, 220), 2)
        for p, q in BONES:
            col = (70, 190, 120) if p in LEFT else (200, 140, 70)
            cv2.line(frame, tuple(np.int32(px[p])), tuple(np.int32(px[q])), col, 3, cv2.LINE_AA)
        for j in GRADED:
            cv2.circle(frame, tuple(np.int32(px[j])), 4, (40, 220, 255), -1, cv2.LINE_AA)
        inside = int(sum(1 for j in GRADED if x1 <= px[j][0] <= x2 and y1 <= px[j][1] <= y2))
        cv2.putText(frame, "f%03d  t=%.3f s  inside %d/22  %s" %
                    (f + 1, f / 30.0, inside, bvh.name),
                    (10, 26), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (250, 250, 250), 2, cv2.LINE_AA)
        if a.width:
            h = int(round(frame.shape[0] * a.width / frame.shape[1]))
            frame = cv2.resize(frame, (a.width, h), interpolation=cv2.INTER_AREA)
        target = a.outdir / ("f%03d.png" % (f + 1))
        cv2.imwrite(str(target), frame)
        rows.append({"frame": f + 1, "t": round(f / 30.0, 4), "file": target.name,
                     "inside": inside, "box": [round(v, 1) for v in (x1, y1, x2, y2)]})
        written += 1
    cap.release()

    index = {
        "take": str(a.take),
        "bvh": bvh.name,
        "bvh_sha256": hashlib.sha256(bvh.read_bytes()).hexdigest(),
        "bvh_bytes": bvh.stat().st_size,
        "source": str(a.take / "input.mp4"),
        "source_frames": n_frames,
        "rendered": written,
        "fps": round(1.0 / frame_time, 4),
        "joints_drawn": len(GRADED),
        "inside_box": {"all_inside": sum(1 for r in rows if r["inside"] == len(GRADED)),
                       "any_outside": sum(1 for r in rows if r["inside"] < len(GRADED)),
                       "mean": round(float(np.mean([r["inside"] for r in rows])), 2),
                       "min": int(min(r["inside"] for r in rows)),
                       "worst_frames": sorted(rows, key=lambda r: r["inside"])[:3]},
        "rows": rows,
    }
    (a.outdir / "index.json").write_text(json.dumps(index, indent=1) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in index.items() if k != "rows"}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
