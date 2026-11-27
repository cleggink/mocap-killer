"""Reproject a take's 3D skeleton onto its own source video, frame by frame.

The take stores everything needed to answer "does this look like the footage?"
without opening the GUI: the video the stage consumed, the take's intrinsics,
the take's world->camera transform, and the world joints it exported. Projecting
the joints through those is not a new estimate - it is the same transform the
viewer and the exporter use - so a mismatch here is a real defect, not a drawing
style.

Two things are drawn on every frame on purpose:

* the exported skeleton, so the limb positions can be compared with the image;
* the tracker's box, because the most common failure on this footage is not the
  body model but the detector handing the stage the wrong body (a box that
  collapses onto the floor during a kick).

`up_deg` is measured from the joints themselves (pelvis -> neck against world
+Y), never from Euler channels: a BVH channel order is a convention, a joint
position is evidence. A take whose neck sits below its pelvis on a frame the
performer is standing is inverted, whatever the channels say.

Usage:
    python tools/fidelity_overlay.py --take <take dir> --out sheet.png
    python tools/fidelity_overlay.py --take <take dir> --frames 96,112,128,144
    python tools/fidelity_overlay.py --project <project dir>        # newest take
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np

# SMPL-X body-22 parents; the same topology `joints.npz` stores.
PARENTS = (-1, 0, 0, 0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 9, 9, 12, 13, 14, 16, 17, 18, 19)
# Long bones worth showing when the frame is small: torso, arms, legs, feet.
BONES = ((0, 3), (3, 6), (6, 9), (9, 12), (12, 15), (9, 13), (13, 16), (16, 18),
         (18, 20), (9, 14), (14, 17), (17, 19), (19, 21), (0, 1), (1, 4), (4, 7),
         (7, 10), (0, 2), (2, 5), (5, 8), (8, 11))


def _load_joints(take: Path) -> tuple[np.ndarray, str]:
    for name in ("corrected_initial_joints.npz", "initial_joints.npz"):
        path = take / name
        if path.is_file():
            with np.load(path, allow_pickle=False) as data:
                return np.asarray(data["joints"], dtype=np.float64), name
    raise SystemExit("No joints.npz in " + str(take))


def _load_camera(take: Path, src: dict) -> tuple[np.ndarray, np.ndarray, str]:
    import torch

    k = torch.load(str(take / "camera.pt"), map_location="cpu", weights_only=False)["K"]
    K = np.asarray(k.detach().cpu() if hasattr(k, "detach") else k, dtype=np.float64)
    for name in ("scene_camera.json", "exmr_anchor.json"):
        path = take / name
        if not path.is_file():
            continue
        matrix = json.loads(path.read_text(encoding="utf-8")).get("world_to_camera")
        if matrix is not None:
            return K, np.asarray(matrix, dtype=np.float64)[:3, :4], name
    if "world_to_camera" in src:
        return K, np.asarray(src["world_to_camera"], dtype=np.float64)[:3, :4], "sources"
    raise SystemExit("No world_to_camera in " + str(take))


def _project(points: np.ndarray, K: np.ndarray, w2c: np.ndarray) -> np.ndarray:
    camera = points @ w2c[:, :3].T + w2c[:, 3]
    depth = np.clip(camera[:, 2], 1e-6, None)
    u = K[0, 0] * camera[:, 0] / depth + K[0, 2]
    v = K[1, 1] * camera[:, 1] / depth + K[1, 2]
    return np.stack((u, v), axis=1)


def _tilt_deg(points: np.ndarray) -> np.ndarray:
    """Torso tilt from world up, measured on joints: > 90 deg means inverted."""
    torso = points[:, 12] - points[:, 0]
    norm = np.linalg.norm(torso, axis=1)
    cos = np.divide(torso[:, 1], norm, out=np.ones_like(norm), where=norm > 1e-9)
    return np.degrees(np.arccos(np.clip(cos, -1.0, 1.0)))


def _boxes(take: Path) -> np.ndarray | None:
    path = take / "tracking.npz"
    if not path.is_file():
        return None
    with np.load(path, allow_pickle=False) as data:
        return np.asarray(data["boxes"], dtype=np.float64) if "boxes" in data else None


def _draw(frame, uv, box, tilt, index):
    import cv2

    for a, b in BONES:
        if np.isfinite(uv[[a, b]]).all():
            cv2.line(frame, tuple(np.round(uv[a]).astype(int)),
                     tuple(np.round(uv[b]).astype(int)), (60, 255, 60), 2, cv2.LINE_AA)
    for point in uv:
        if np.isfinite(point).all():
            cv2.circle(frame, tuple(np.round(point).astype(int)), 3, (30, 200, 255), -1, cv2.LINE_AA)
    if box is not None and np.isfinite(box).all():
        x0, y0, x1, y1 = np.round(box).astype(int)
        cv2.rectangle(frame, (x0, y0), (x1, y1), (255, 120, 40), 2)
    colour = (60, 60, 255) if tilt > 90 else (240, 240, 240)
    cv2.putText(frame, f"f{index + 1}  torso {tilt:.0f}deg" + ("  INVERTED" if tilt > 90 else ""),
                (10, 26), cv2.FONT_HERSHEY_SIMPLEX, 0.7, colour, 2, cv2.LINE_AA)
    return frame


def render(take: Path, out: Path, report: Path, frames: list[int], cell=(480, 270)) -> dict:
    import cv2

    joints, joints_name = _load_joints(take)
    source_path = take / "sources.json"
    source = json.loads(source_path.read_text(encoding="utf-8")) if source_path.is_file() else {}
    K, w2c, camera_name = _load_camera(take, source)
    boxes = _boxes(take)
    tilt = _tilt_deg(joints)

    video_path = take / "input.mp4"
    if not video_path.is_file():
        raise SystemExit("No input.mp4 in " + str(take))
    video = cv2.VideoCapture(str(video_path))
    total = int(video.get(cv2.CAP_PROP_FRAME_COUNT))
    width, height = int(video.get(3)), int(video.get(4))
    if not total:
        raise SystemExit("Unreadable " + str(video_path))

    if not frames:
        frames = list(range(0, len(joints), max(1, len(joints) // 12)))
    frames = [f for f in frames if 0 <= f < len(joints) and f < total]

    columns = min(4, max(1, len(frames)))
    rows = (len(frames) + columns - 1) // columns
    sheet = np.zeros((rows * cell[1], columns * cell[0], 3), dtype=np.uint8)
    errors = []
    for slot, index in enumerate(frames):
        video.set(cv2.CAP_PROP_POS_FRAMES, index)
        ok, image = video.read()
        if not ok:
            continue
        uv = _project(joints[index], K, w2c)
        hips = uv[[1, 2]].mean(axis=0)
        if boxes is not None and index < len(boxes) and np.isfinite(boxes[index]).all():
            centre = np.array([(boxes[index][0] + boxes[index][2]) / 2.0,
                               (boxes[index][1] + boxes[index][3]) / 2.0])
            errors.append(float(np.linalg.norm(hips - centre)))
        image = _draw(image, uv, None if boxes is None or index >= len(boxes) else boxes[index],
                      tilt[index], index)
        image = cv2.resize(image, cell, interpolation=cv2.INTER_AREA)
        row, column = divmod(slot, columns)
        sheet[row * cell[1]:(row + 1) * cell[1], column * cell[0]:(column + 1) * cell[0]] = image
    video.release()

    out.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(out), sheet)
    summary = {
        "take": str(take),
        "joints": joints_name,
        "camera": camera_name,
        "video": str(video_path),
        "video_frames": total,
        "frames": len(joints),
        "drawn": frames,
        "torso_tilt_deg": {
            "min": round(float(tilt.min()), 2),
            "max": round(float(tilt.max()), 2),
            "median": round(float(np.median(tilt)), 2),
            "inverted_frames": [int(i) + 1 for i in np.flatnonzero(tilt > 90)],
        },
        "hip_vs_box_centre_px": {
            "median": round(float(np.median(errors)), 2) if errors else None,
            "max": round(float(np.max(errors)), 2) if errors else None,
        },
        "sheet": str(out),
    }
    if report:
        report.parent.mkdir(parents=True, exist_ok=True)
        report.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return summary


def newest_take(project: Path) -> Path:
    candidates = sorted(project.rglob("corrected_initial.pt"), key=lambda p: p.stat().st_mtime)
    if not candidates:
        raise SystemExit("No finished take under " + str(project))
    return candidates[-1].parent


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--take", type=Path)
    group.add_argument("--project", type=Path)
    parser.add_argument("--frames", help="comma separated, zero based")
    parser.add_argument("--from", dest="start", type=int)
    parser.add_argument("--to", dest="end", type=int)
    parser.add_argument("--step", type=int, default=8)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()

    take = Path(args.take).resolve() if args.take else newest_take(Path(args.project).resolve())
    if args.frames:
        frames = [int(value) for value in args.frames.split(",") if value.strip()]
    elif args.start is not None:
        frames = list(range(args.start - 1, (args.end or args.start + 32) - 1, max(1, args.step)))
    else:
        frames = []
    summary = render(take, args.out, args.report, frames)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
