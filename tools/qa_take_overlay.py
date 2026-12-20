#!/usr/bin/env python3
"""Grade one take against its own source video, without trusting the exporter.

Independent of the app's `fidelity_overlay`: this parses the delivered **BVH**,
runs its own forward kinematics from the channel values, and projects the
resulting joint positions with the take's own `scene_camera.json` (K and
world_to_camera). That way the number reported is a property of the bytes being
graded, not of the tensor the solver happened to leave in the project.

Rows, per frame:

  torso      angle of (Neck head - Hips head) from world +Y. > 90 deg = inverted.
  in_box     how many of the 22 tracked joints land inside the tracked box.
  hip_px     distance from the projected Hips head to the box centre.
  span       projected skeleton bbox as a fraction of the box (w, h).
  floor      lowest joint height (m) - a grounded take sits at ~0.

    tools/qa_take_overlay.py --take <take dir> --out out/qa/take.json

`--take` is the directory holding `motion.bvh`, `scene_camera.json` and
`tracking.npz`. Nothing is written into the project.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

import numpy as np

# BVH channel token -> axis index
AXIS = {"X": 0, "Y": 1, "Z": 2}


def _rot(axis: int, deg: float) -> np.ndarray:
    t = math.radians(deg)
    c, s = math.cos(t), math.sin(t)
    if axis == 0:
        return np.array([[1, 0, 0], [0, c, -s], [0, s, c]])
    if axis == 1:
        return np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]])
    return np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]])


class Joint:
    __slots__ = ("name", "offset", "channels", "parent")

    def __init__(self, name, parent):
        self.name = name
        self.parent = parent
        self.offset = np.zeros(3)
        self.channels: list[str] = []


def parse_bvh(path: Path):
    joints: list[Joint] = []
    stack: list[Joint | None] = []
    frame_time = None
    n_frames = None
    rows: list[list[float]] = []

    with path.open("r", encoding="utf-8", errors="replace") as fh:
        mode = "hierarchy"
        for raw in fh:
            line = raw.strip()
            if not line:
                continue
            if mode == "hierarchy":
                if line == "MOTION":
                    mode = "motion"
                    continue
                if line.startswith("HIERARCHY"):
                    continue
                if line.startswith("ROOT") or line.startswith("JOINT"):
                    name = line.split()[1]
                    parent = next((j for j in reversed(stack) if j is not None), None)
                    joint = Joint(name, parent)
                    joints.append(joint)
                    stack.append(joint)
                    continue
                if line == "End Site":
                    stack.append(None)
                    continue
                if line == "{":
                    continue
                if line == "}":
                    if stack:
                        stack.pop()
                    continue
                if line.startswith("OFFSET"):
                    joint = next((j for j in reversed(stack) if j is not None), None)
                    if joint is not None:
                        joint.offset = np.array([float(v) for v in line.split()[1:4]])
                    continue
                if line.startswith("CHANNELS"):
                    joint = next((j for j in reversed(stack) if j is not None), None)
                    if joint is not None:
                        joint.channels = line.split()[2:]
                    continue
                continue
            if line.startswith("Frames:"):
                n_frames = int(line.split(":")[1])
                continue
            if line.startswith("Frame Time:"):
                frame_time = float(line.split(":")[1])
                continue
            rows.append([float(v) for v in line.split()])

    if frame_time is None or n_frames is None:
        raise SystemExit("not a BVH motion block: " + str(path))
    data = np.asarray(rows, dtype=np.float64)
    if data.shape[0] != n_frames:
        raise SystemExit(f"frame count mismatch: header {n_frames}, rows {data.shape[0]}")
    return joints, frame_time, n_frames, data


def fk(joints: list[Joint], data: np.ndarray) -> dict[str, np.ndarray]:
    """World-space head position of every joint, one (F,3) array per name."""
    out: dict[str, np.ndarray] = {}
    frames = data.shape[0]
    slot = 0
    index = {id(j): i for i, j in enumerate(joints)}
    local: list[tuple[np.ndarray, np.ndarray]] = []  # (R, t) per joint, per frame

    for fi in range(frames):
        row = data[fi]
        rot: dict[int, np.ndarray] = {}
        pos: dict[int, np.ndarray] = {}
        for ji, joint in enumerate(joints):
            R = np.eye(3)
            t = joint.offset.copy()
            cursor = sum(len(j.channels) for j in joints[:ji])
            for token in joint.channels:
                v = row[cursor]
                cursor += 1
                if token.endswith("position"):
                    t[AXIS[token[0]]] += v
                else:
                    R = R @ _rot(AXIS[token[0]], v)
            rot[ji] = R
            pos[ji] = t
        world_R: dict[int, np.ndarray] = {}
        world_t: dict[int, np.ndarray] = {}
        for ji, joint in enumerate(joints):
            if joint.parent is None:
                world_R[ji] = rot[ji]
                world_t[ji] = pos[ji]
            else:
                pj = index[id(joint.parent)]
                world_R[ji] = world_R[pj] @ rot[ji]
                world_t[ji] = world_t[pj] + world_R[pj] @ pos[ji]
            out.setdefault(joint.name, np.zeros((frames, 3)))[fi] = world_t[ji]
        slot += 1
    return out


def project(points: np.ndarray, K: np.ndarray, w2c: np.ndarray) -> np.ndarray:
    cam = points @ w2c[:, :3].T + w2c[:, 3]
    depth = cam[:, 2]
    safe = np.where(np.abs(depth) < 1e-6, 1e-6, depth)
    u = K[0, 0] * cam[:, 0] / safe + K[0, 2]
    v = K[1, 1] * cam[:, 1] / safe + K[1, 2]
    return np.stack((u, v), axis=1)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--take", required=True, type=Path)
    ap.add_argument("--bvh", type=Path, help="defaults to <take>/motion.bvh")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--pose", type=Path,
                    help="pose_extract json; adds projected-joint vs MediaPipe landmark error")
    args = ap.parse_args()

    bvh = args.bvh or args.take / "motion.bvh"
    joints, frame_time, n_frames, data = parse_bvh(bvh)
    # This exporter writes the root's position channels as ABSOLUTE world
    # positions; the ROOT OFFSET in the HIERARCHY is rest-pose decoration only.
    # Adding it (a normal BVH reading) lifts the whole clip by 1.0043 m here.
    joints[0].offset = np.zeros(3)
    world = fk(joints, data)
    fk_check = {}
    joints_npz = args.take / "corrected_initial_joints.npz"
    if joints_npz.is_file():
        ref = np.asarray(np.load(joints_npz, allow_pickle=False)["joints"], dtype=np.float64)
        order = ["Hips", "LeftUpLeg", "RightUpLeg", "Spine", "LeftLeg", "RightLeg",
                 "Spine1", "LeftFoot", "RightFoot", "Spine2", "LeftToeBase",
                 "RightToeBase", "Neck", "LeftShoulder", "RightShoulder", "Head",
                 "LeftArm", "RightArm", "LeftForeArm", "RightForeArm", "LeftHand",
                 "RightHand"]
        mine = np.stack([world[n][: ref.shape[0]] for n in order], axis=1)
        fk_check = {"file": joints_npz.name,
                    "max_abs_diff_m": round(float(np.abs(mine - ref).max()), 6)}

    cam = json.loads((args.take / "scene_camera.json").read_text(encoding="utf-8"))
    K = np.asarray(cam["K"], dtype=np.float64)
    w2c = np.asarray(cam["world_to_camera"], dtype=np.float64)[:3, :4]

    track = np.load(args.take / "tracking.npz", allow_pickle=True)
    boxes = np.asarray(track["boxes"], dtype=np.float64)

    # The 22 artist-facing joints of this skeleton (52 joints total: fingers/toes
    # add 30). Names are what the export block itself lists.
    graded = ["Hips", "Spine", "Spine1", "Spine2", "Neck", "Head",
              "LeftShoulder", "LeftArm", "LeftForeArm", "LeftHand",
              "RightShoulder", "RightArm", "RightForeArm", "RightHand",
              "LeftUpLeg", "LeftLeg", "LeftFoot", "LeftToeBase",
              "RightUpLeg", "RightLeg", "RightFoot", "RightToeBase"]
    missing = [n for n in graded if n not in world]
    if missing:
        raise SystemExit("missing joints in BVH: " + ", ".join(missing))

    frames = min(n_frames, boxes.shape[0])
    hip = world["Hips"][:frames]
    torso = world["Neck"][:frames] - hip
    norm = np.linalg.norm(torso, axis=1)
    cos = np.divide(torso[:, 1], norm, out=np.ones_like(norm), where=norm > 1e-9)
    tilt = np.degrees(np.arccos(np.clip(cos, -1.0, 1.0)))

    rows = []
    low = np.zeros(frames)
    for fi in range(frames):
        pts = np.stack([world[n][fi] for n in graded])
        uv = project(pts, K, w2c)
        low[fi] = pts[:, 1].min()
        x0, y0, x1, y1 = boxes[fi]
        inside = (uv[:, 0] >= x0) & (uv[:, 0] <= x1) & (uv[:, 1] >= y0) & (uv[:, 1] <= y1)
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        rows.append({
            "frame": fi + 1,
            "tilt": float(tilt[fi]),
            "inside": int(inside.sum()),
            "n": len(graded),
            "outside": [graded[i] for i in range(len(graded)) if not inside[i]],
            "hip_px": float(math.hypot(uv[0, 0] - cx, uv[0, 1] - cy)),
            "box": [float(x0), float(y0), float(x1), float(y1)],
            "span_w": float((uv[:, 0].max() - uv[:, 0].min()) / max(x1 - x0, 1e-6)),
            "span_h": float((uv[:, 1].max() - uv[:, 1].min()) / max(y1 - y0, 1e-6)),
            "low": float(low[fi]),
            "root_y": float(hip[fi, 1]),
        })

    # Independent silhouette row: project the BVH joints into the source frame and
    # compare them with the MediaPipe landmarks of the same subject/frame. The
    # landmark set is a separate extraction (tools/pose_extract.py), so this does
    # not inherit any of the solver's own joint definitions.
    pose_report: dict = {}
    if args.pose and args.pose.is_file():
        pose = json.loads(args.pose.read_text(encoding="utf-8"))
        pw, ph = float(pose.get("width", 1280)), float(pose.get("height", 720))
        src_fps = float(pose.get("fps", 50.0))
        try:
            proj_cfg = json.loads((args.take / "project.json").read_text(encoding="utf-8"))
            times = proj_cfg.get("original_times") or None
        except FileNotFoundError:
            times = None
        if not times:
            times = [i * frame_time for i in range(frames)]
        pairs = [  # (BVH bone head, MediaPipe landmark, second landmark for a midpoint)
            ("Hips", 23, 24), ("LeftUpLeg", 23, None), ("RightUpLeg", 24, None),
            ("LeftLeg", 25, None), ("RightLeg", 26, None),
            ("LeftFoot", 27, None), ("RightFoot", 28, None),
            ("LeftToeBase", 31, None), ("RightToeBase", 32, None),
            ("LeftArm", 11, None), ("RightArm", 12, None),
            ("LeftForeArm", 13, None), ("RightForeArm", 14, None),
            ("LeftHand", 15, None), ("RightHand", 16, None),
        ]
        errs: dict[str, list[float]] = {n: [] for n, _, _ in pairs}
        per_frame: list[tuple[int, float, float]] = []
        for fi in range(frames):
            src = min(int(round(times[fi] * src_fps)), len(pose["frames"]) - 1)
            people = pose["frames"][src].get("people") or []
            if not people:
                continue
            person = next((p for p in people if p.get("track") == 0), people[0])
            lm = person["landmarks"]
            kept = []
            for name, a, b in pairs:
                la = lm[a]
                lb = lm[b] if b is not None else None
                vis = la.get("visibility", 1.0)
                if lb is not None:
                    vis = min(vis, lb.get("visibility", 1.0))
                if vis < 0.3:
                    continue
                x, y = la["x"] * pw, la["y"] * ph
                if lb is not None:
                    x, y = (x + lb["x"] * pw) / 2, (y + lb["y"] * ph) / 2
                kept.append((name, world[name][fi], (x, y)))
            if not kept:
                continue
            uv = project(np.stack([k[1] for k in kept]), K, w2c)
            refv = np.asarray([k[2] for k in kept], dtype=np.float64)
            dist = np.hypot(uv[:, 0] - refv[:, 0], uv[:, 1] - refv[:, 1])
            # Same comparison with the frame's 2D centroid removed: this is the
            # limb-shape term, and it is what a global placement/camera offset
            # cannot inflate. The raw term keeps that offset in the number.
            duv, dref = uv - uv.mean(0), refv - refv.mean(0)
            dist_al = np.hypot(duv[:, 0] - dref[:, 0], duv[:, 1] - dref[:, 1])
            for (name, _, _), e, ea in zip(kept, dist, dist_al):
                errs[name].append((float(e), float(ea)))
            per_frame.append((fi + 1, float(dist.mean()), float(np.median(dist)),
                              float(dist_al.mean()), float(np.median(dist_al))))
        box_h = np.array([r["box"][3] - r["box"][1] for r in rows])
        mean_px = np.array([p[1] for p in per_frame])
        align_px = np.array([p[3] for p in per_frame])
        rel = mean_px / box_h[[p[0] - 1 for p in per_frame]]
        pose_report = {
            "pose": str(args.pose),
            "frames_compared": len(per_frame),
            "mean_joint_error_px": {
                "median": round(float(np.median(mean_px)), 2),
                "p90": round(float(np.percentile(mean_px, 90)), 2),
                "max": round(float(mean_px.max()), 2),
                "max_frame": int(per_frame[int(mean_px.argmax())][0]),
            },
            "translation_aligned_error_px": {
                "median": round(float(np.median(align_px)), 2),
                "p90": round(float(np.percentile(align_px, 90)), 2),
                "max": round(float(align_px.max()), 2),
                "max_frame": int(per_frame[int(align_px.argmax())][0]),
            },
            "error_over_box_height": {
                "median": round(float(np.median(rel)), 3),
                "max": round(float(rel.max()), 3),
            },
            "per_joint_median_px": {n: round(float(np.median([e for e, _ in v])), 2)
                                    for n, v in errs.items() if v},
            "per_joint_aligned_median_px": {n: round(float(np.median([e for _, e in v])), 2)
                                            for n, v in errs.items() if v},
            "worst_frames": [{"frame": p[0], "mean_px": round(p[1], 2)}
                             for p in sorted(per_frame, key=lambda p: -p[1])[:8]],
        }

    hip_px = np.array([r["hip_px"] for r in rows])
    inside = np.array([r["inside"] for r in rows])
    complete = inside == len(graded)
    some_out = inside < len(graded)
    summary = {
        "bvh": str(bvh),
        "frames": frames,
        "frame_time": frame_time,
        "fps": round(1.0 / frame_time, 4),
        "joints_in_bvh": len(joints),
        "graded_joints": len(graded),
        "fk_vs_take_joints": fk_check,
        "torso_tilt_deg": {
            "min": round(float(tilt.min()), 2),
            "median": round(float(np.median(tilt)), 2),
            "max": round(float(tilt.max()), 2),
            "inverted_frames": [int(i + 1) for i in np.where(tilt > 90)[0]],
        },
        "joints_inside_box": {
            "frames_all_inside": int(complete.sum()),
            "frames_any_outside": int(some_out.sum()),
            "mean_inside": round(float(inside.mean()), 2),
            "worst": sorted(
                ({"frame": r["frame"], "inside": r["inside"], "outside": r["outside"]}
                 for r in rows), key=lambda r: r["inside"])[:8],
        },
        "hip_vs_box_centre_px": {
            "median": round(float(np.median(hip_px)), 2),
            "max": round(float(hip_px.max()), 2),
            "max_frame": int(np.argmax(hip_px) + 1),
        },
        "span_vs_box": {
            "width_median": round(float(np.median([r["span_w"] for r in rows])), 2),
            "width_max": round(float(np.max([r["span_w"] for r in rows])), 2),
            "height_median": round(float(np.median([r["span_h"] for r in rows])), 2),
            "height_max": round(float(np.max([r["span_h"] for r in rows])), 2),
        },
        "root_height_m": [round(float(hip[:, 1].min()), 3), round(float(hip[:, 1].max()), 3)],
        "lowest_joint_m": {
            "min": round(float(low.min()), 3),
            "median": round(float(np.median(low)), 3),
            "frames_below_minus_2cm": [int(i + 1) for i in np.where(low < -0.02)[0]],
            "frames_above_5cm": [] if (low > 0.05).all() else [int(i + 1) for i in np.where(low > 0.05)[0]][:20],
        },
        "landmark_error": pose_report,
        "rows": rows,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(summary, indent=1), encoding="utf-8")

    print(json.dumps({k: v for k, v in summary.items() if k != "rows"}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
