"""Score a candidate *source* video for mocap suitability before it is adopted.

Reports three things the delivered source failed on:
  * camera: median/p95 frame-to-frame global shift (static camera ~0 px) and cuts,
  * ambiguity: how many people MediaPipe finds per frame,
  * dropkicks: windows where the torso is horizontal and both feet are off the floor.

Usage:
  .venv-pose/bin/python tools/source_candidate_scan.py media/dropkick_source.webm \
      --model models_cache/pose_landmarker_heavy.task --out out/source_scan.json
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

import cv2
import mediapipe as mp
import numpy as np
from mediapipe.tasks.python import BaseOptions
from mediapipe.tasks.python import vision

HIP_L, HIP_R, SH_L, SH_R = 23, 24, 11, 12
ANK_L, ANK_R = 27, 28


def staticness(cap, stride=1, max_samples=400):
    """Global shift between consecutive sampled frames via phase correlation."""
    ok, prev = cap.read()
    if not ok:
        return None
    prev = cv2.cvtColor(prev, cv2.COLOR_BGR2GRAY).astype(np.float32)
    shifts, residuals, cuts, total = [], [], 0, 0
    idx = 0
    while True:
        ok, bgr = cap.read()
        if not ok:
            break
        idx += 1
        if idx % stride:
            continue
        cur = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY).astype(np.float32)
        if cur.shape != prev.shape:
            cuts += 1
            prev = cur
            continue
        win = cv2.createHanningWindow((cur.shape[1], cur.shape[0]), cv2.CV_32F)
        (dx, dy), response = cv2.phaseCorrelate(prev, cur, win)
        shifted = np.roll(prev, (int(round(dy)), int(round(dx))), axis=(0, 1))
        residual = float(np.mean(np.abs(shifted - cur)))
        shifts.append((abs(dx), abs(dy), math.hypot(dx, dy)))
        residuals.append(residual)
        if math.hypot(dx, dy) > 25 or residual > 40:
            cuts += 1
        prev = cur
        total += 1
        if total >= max_samples:
            break
    arr = np.array(shifts) if shifts else np.zeros((1, 3))
    res = np.array(residuals) if residuals else np.zeros(1)
    return {
        "samples": int(len(shifts)),
        "median_shift_px": [round(float(arr[:, 0].mean()), 3), round(float(arr[:, 1].mean()), 3)],
        "median_step_px": round(float(np.median(arr[:, 2])), 3),
        "p95_step_px": round(float(np.percentile(arr[:, 2], 95)), 3),
        "max_step_px": round(float(arr[:, 2].max()), 3),
        "median_residual": round(float(np.median(res)), 2),
        "cut_like_events": int(cuts),
        "static": bool(np.median(arr[:, 2]) < 1.0 and np.percentile(arr[:, 2], 95) < 3.0),
    }


def analyse_clip(path, model, stride=2, num_poses=3, width=0):
    cap = cv2.VideoCapture(str(path))
    if not cap.isOpened():
        raise SystemExit(f"cannot open {path}")
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    w, h = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))

    options = vision.PoseLandmarkerOptions(
        base_options=BaseOptions(model_asset_path=str(model)),
        running_mode=vision.RunningMode.VIDEO,
        num_poses=num_poses,
        min_pose_detection_confidence=0.3,
        min_pose_presence_confidence=0.3,
        min_tracking_confidence=0.3,
        output_segmentation_masks=False,
    )
    tracker = vision.PoseLandmarker.create_from_options(options)

    rows, index = [], 0
    try:
        while True:
            ok, bgr = cap.read()
            if not ok:
                break
            if index % stride:
                index += 1
                continue
            if width and bgr.shape[1] > width:
                scale = width / bgr.shape[1]
                bgr = cv2.resize(bgr, (width, int(round(bgr.shape[0] * scale))),
                                 interpolation=cv2.INTER_AREA)
            rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
            image = mp.Image(image_format=mp.ImageFormat.SRGB, data=np.ascontiguousarray(rgb))
            result = tracker.detect_for_video(image, int(round(index * 1000.0 / fps)))
            poses = result.pose_landmarks or []
            people = len(poses)
            best = None
            for norm in poses:
                p = [(l.x, l.y, getattr(l, "visibility", 0.0) or 0.0) for l in norm]
                vis = sum(x[2] for x in p) / len(p)
                hip = ((p[HIP_L][0] + p[HIP_R][0]) / 2, (p[HIP_L][1] + p[HIP_R][1]) / 2)
                sh = ((p[SH_L][0] + p[SH_R][0]) / 2, (p[SH_L][1] + p[SH_R][1]) / 2)
                dx, dy = sh[0] - hip[0], sh[1] - hip[1]
                torso = math.degrees(math.atan2(abs(dx), abs(dy))) if (dx or dy) else 0.0
                ankle_y = (p[ANK_L][1] + p[ANK_R][1]) / 2
                rec = {"vis": round(vis, 3), "torso": round(torso, 1),
                       "ankle_y": round(ankle_y, 4), "hip_y": round(hip[1], 4),
                       "hip_x": round(hip[0], 4),
                       "height": round(abs(ankle_y - hip[1]), 4)}
                if best is None or rec["vis"] > best["vis"]:
                    best = rec
            rows.append({"frame": index, "t": round(index / fps, 3),
                         "people": people, "pose": best})
            index += 1
    finally:
        tracker.close()
        cap.release()

    good = [r for r in rows if r["pose"] and r["pose"]["vis"] > 0.5]
    ground = float(np.percentile([r["pose"]["ankle_y"] for r in good], 85)) if good else 1.0
    for r in good:
        r["feet_clear"] = round(ground - r["pose"]["ankle_y"], 4)

    # Dropkick window: torso past 45 deg and both feet clearly off the floor.
    hits = [r for r in good if r["pose"]["torso"] > 45 and r["feet_clear"] > 0.10]
    windows, cur = [], []
    max_gap = max(2, int(round(0.2 * fps / stride)))
    for r in hits:
        if cur and r["frame"] - cur[-1]["frame"] > max_gap * stride:
            windows.append(cur)
            cur = []
        cur.append(r)
    if cur:
        windows.append(cur)
    windows = [w for w in windows if len(w) >= 3]
    out_windows = []
    for w in windows:
        peak = max(w, key=lambda r: r["pose"]["torso"])
        out_windows.append({
            "start_s": w[0]["t"], "end_s": w[-1]["t"],
            "peak_s": peak["t"], "peak_torso_deg": peak["pose"]["torso"],
            "peak_feet_clear": peak["feet_clear"],
            "frames": len(w),
        })

    people_hist = {}
    for r in rows:
        people_hist[r["people"]] = people_hist.get(r["people"], 0) + 1

    cap = cv2.VideoCapture(str(path))
    cam = staticness(cap, stride=max(1, stride))
    cap.release()
    return {
        "clip": str(path), "fps": round(fps, 3), "size": [w, h],
        "duration_s": round(len(rows) * stride / fps, 2),
        "camera": cam,
        "people_per_frame": dict(sorted(people_hist.items())),
        "single_person_frac": round(people_hist.get(1, 0) / max(1, sum(people_hist.values())), 3),
        "detected_frac": round(len(good) / max(1, len(rows)), 3),
        "dropkick_windows": out_windows,
        "frames": rows,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("clip", type=Path)
    ap.add_argument("--model", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--stride", type=int, default=2)
    ap.add_argument("--num-poses", type=int, default=3)
    ap.add_argument("--width", type=int, default=0, help="downscale frames to this width before pose")
    args = ap.parse_args()
    doc = analyse_clip(args.clip, args.model, args.stride, args.num_poses, args.width)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(doc), encoding="utf-8")
    cam = doc["camera"] or {}
    print(f"{Path(doc['clip']).name}  {doc['size'][0]}x{doc['size'][1]} @ {doc['fps']} fps  "
          f"{doc['duration_s']} s")
    print(f"  camera: static={cam.get('static')}  median step {cam.get('median_step_px')} px  "
          f"p95 {cam.get('p95_step_px')} px  max {cam.get('max_step_px')} px  "
          f"cuts {cam.get('cut_like_events')}")
    print(f"  people/frame: {doc['people_per_frame']}  single-person {doc['single_person_frac']}")
    print(f"  pose detected on {doc['detected_frac']} of frames")
    if not doc["dropkick_windows"]:
        print("  no dropkick-shaped window found")
    for w in doc["dropkick_windows"]:
        print(f"  DROPKICK? {w['start_s']:6.2f}-{w['end_s']:6.2f} s  peak {w['peak_s']:6.2f} s "
              f"torso {w['peak_torso_deg']:.0f} deg  feet {w['peak_feet_clear']*doc['size'][1]:.0f} px up "
              f"({w['frames']} samples)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
