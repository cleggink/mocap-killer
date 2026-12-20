"""Extract per-frame pose landmarks from a video with MediaPipe Pose Landmarker.

Writes a JSON sidecar with normalized image landmarks and world landmarks
(meters, origin between the hips) for up to --num-poses people, plus a stable
per-person track id so a single performer can be animated without identity
switches.

Usage:
  .venv-pose/bin/python tools/pose_extract.py media/dropkick_source.webm \
      --model models_cache/pose_landmarker_heavy.task --out out/dropkick_pose.json
"""
from __future__ import annotations

import argparse
import json
import math
import time
from pathlib import Path

import cv2
import mediapipe as mp
import numpy as np
from mediapipe.tasks.python import BaseOptions
from mediapipe.tasks.python import vision

LANDMARK_NAMES = [
    "nose", "left_eye_inner", "left_eye", "left_eye_outer", "right_eye_inner",
    "right_eye", "right_eye_outer", "left_ear", "right_ear", "mouth_left",
    "mouth_right", "left_shoulder", "right_shoulder", "left_elbow", "right_elbow",
    "left_wrist", "right_wrist", "left_pinky", "right_pinky", "left_index",
    "right_index", "left_thumb", "right_thumb", "left_hip", "right_hip",
    "left_knee", "right_knee", "left_ankle", "right_ankle", "left_heel",
    "right_heel", "left_foot_index", "right_foot_index",
]


def hip_center(landmarks):
    lh, rh = landmarks[23], landmarks[24]
    return ((lh["x"] + rh["x"]) / 2.0, (lh["y"] + rh["y"]) / 2.0)


def mean_visibility(landmarks):
    return sum(l["visibility"] for l in landmarks) / len(landmarks)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("video", type=Path)
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--num-poses", type=int, default=3)
    parser.add_argument("--max-frames", type=int, default=0)
    parser.add_argument("--masks", type=Path, default=None,
                        help="write per-frame person masks (fNNNN_pP.png) for tight cropping")
    args = parser.parse_args()

    cap = cv2.VideoCapture(str(args.video))
    if not cap.isOpened():
        raise SystemExit(f"cannot open {args.video}")
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))

    options = vision.PoseLandmarkerOptions(
        base_options=BaseOptions(model_asset_path=str(args.model)),
        running_mode=vision.RunningMode.VIDEO,
        num_poses=args.num_poses,
        min_pose_detection_confidence=0.3,
        min_pose_presence_confidence=0.3,
        min_tracking_confidence=0.3,
        output_segmentation_masks=bool(args.masks),
    )
    tracker = vision.PoseLandmarker.create_from_options(options)

    frames = []
    tracks: dict[int, tuple[float, float]] = {}
    next_track = 0
    index = 0
    started = time.time()
    try:
        while True:
            ok, bgr = cap.read()
            if not ok:
                break
            if args.max_frames and index >= args.max_frames:
                break
            rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
            image = mp.Image(image_format=mp.ImageFormat.SRGB, data=np.ascontiguousarray(rgb))
            result = tracker.detect_for_video(image, int(round(index * 1000.0 / fps)))

            people = []
            for pose_idx, (norm, world) in enumerate(
                zip(result.pose_landmarks or [], result.pose_world_landmarks or [])
            ):
                norm_list = [
                    {
                        "name": LANDMARK_NAMES[i],
                        "x": float(p.x), "y": float(p.y), "z": float(p.z),
                        "visibility": float(getattr(p, "visibility", 0.0) or 0.0),
                        "presence": float(getattr(p, "presence", 0.0) or 0.0),
                    }
                    for i, p in enumerate(norm)
                ]
                world_list = [
                    {"name": LANDMARK_NAMES[i], "x": float(p.x), "y": float(p.y), "z": float(p.z)}
                    for i, p in enumerate(world)
                ]
                cx, cy = hip_center(norm_list)
                # Nearest-neighbour association against previous frame hip centers.
                best_id, best_dist = None, 1e9
                for tid, (px, py) in tracks.items():
                    d = math.hypot(cx - px, cy - py)
                    if d < best_dist:
                        best_id, best_dist = tid, d
                if best_id is None or best_dist > 0.35:
                    best_id = next_track
                    next_track += 1
                tracks[best_id] = (cx, cy)
                people.append({
                    "track": best_id,
                    "solver_index": pose_idx,
                    "visibility_mean": mean_visibility(norm_list),
                    "hip_image": [cx, cy],
                    "landmarks": norm_list,
                    "world": world_list,
                })
            if args.masks and result.segmentation_masks:
                args.masks.mkdir(parents=True, exist_ok=True)
                for pose_idx, mask in enumerate(result.segmentation_masks):
                    array = mask.numpy_view()
                    if array.ndim == 3:
                        array = array[:, :, 0]
                    if array.dtype != np.uint8:
                        array = (np.clip(array, 0.0, 1.0) * 255).astype(np.uint8)
                    cv2.imwrite(str(args.masks / ("f%04d_p%d.png" % (index, pose_idx))), array)
            frames.append({"index": index, "time": index / fps, "people": people})
            index += 1
    finally:
        tracker.close()
        cap.release()

    doc = {
        "source": str(args.video),
        "fps": fps,
        "width": width,
        "height": height,
        "frame_count": len(frames),
        "extractor": f"mediapipe {mp.__version__} pose_landmarker ({args.model.name})",
        "elapsed_s": round(time.time() - started, 2),
        "landmarks": LANDMARK_NAMES,
        "frames": frames,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(doc), encoding="utf-8")
    print(f"frames={len(frames)} fps={fps} size={width}x{height} -> {args.out}")
    track_ids = sorted({p["track"] for f in frames for p in f["people"]})
    for tid in track_ids:
        seen = [f for f in frames if any(p["track"] == tid for p in f["people"])]
        vis = [p["visibility_mean"] for f in seen for p in f["people"] if p["track"] == tid]
        print(f"  track {tid}: {len(seen)} frames, mean visibility {sum(vis)/max(1,len(vis)):.2f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
