#!/usr/bin/env python3
"""Compare two BVH takes on the numbers that matter: root path and root rotation.

ExMR and FlowHMR are two reconstructions of the same footage, so the honest
comparison is not "does it look right" but "where do the two disagree, and by
how much". This reads both files directly (channels come from the file, so an
export with a different order still parses) and reports, per take:

    frames / fps / joints
    root Y span          vertical travel of the Hips
    root XZ path / net   ground travel, and how much of it is net displacement
    step mean / max      per-frame root translation
    rotation max/median  geodesic angle of the per-frame Hips rotation

and then the pair: per-frame root distance (mean/max), per-frame rotation
difference (mean/max), and the frame where each is worst. Everything is measured
on the delivered files, so it applies to what would ship, not to an intermediate.

    .venv-pose/bin/python tools/bvh_compare.py \
        --a out/mocap_delivery_clip001/exmr_dropkick001.bvh --label-a exmr \
        --b _rgbmocap/.linux-spike/clip001flow/flowhmr/motion.bvh --label-b flowhmr \
        --json out/stage_runs/clip001_bvh_compare.json

Exit code 0 when both files parse and share frame count/fps; 2 otherwise.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np


def euler_matrix(order: str, values: np.ndarray) -> np.ndarray:
    """Compose the root's rotation from its channel order (row-vector free, R = R1 @ R2 @ ...)."""
    def rx(t):
        c, s = np.cos(t), np.sin(t)
        return np.array([[1, 0, 0], [0, c, -s], [0, s, c]])

    def ry(t):
        c, s = np.cos(t), np.sin(t)
        return np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]])

    def rz(t):
        c, s = np.cos(t), np.sin(t)
        return np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]])

    table = {"X": rx, "Y": ry, "Z": rz}
    matrix = np.eye(3)
    for axis, angle in zip(order, values):
        matrix = matrix @ table[axis](angle)
    return matrix


def read_bvh(path: Path) -> dict:
    lines = path.read_text(encoding="ascii", errors="replace").splitlines()
    joints = sum(1 for line in lines if line.strip().startswith(("ROOT ", "JOINT ")))
    motion = next(i for i, line in enumerate(lines) if line.strip().startswith("MOTION")) + 1
    frames = int(lines[motion].split(":")[1])
    frame_time = float(lines[motion + 1].split(":")[1])
    channels = next(line for line in lines if line.strip().startswith("CHANNELS")).split()[2:]
    rows = np.array([np.fromstring(lines[motion + 2 + i], sep=" ") for i in range(frames)])
    if len(channels) != 6:
        raise SystemExit(f"{path}: expected six root channels, found {channels}")
    position = rows[:, :3]
    rotations = []
    # BVH rotation channels are degrees; the matrices need radians.
    for row in rows:
        rotations.append(euler_matrix("".join(c[0] for c in channels[3:]), np.radians(row[3:6])))
    return {"path": str(path), "frames": frames, "fps": round(1.0 / frame_time, 3),
            "joints": joints, "position": position, "rotation": np.array(rotations)}


def geodesic(rot: np.ndarray) -> np.ndarray:
    rel = np.einsum("fji,fjk->fik", rot[:-1], rot[1:])
    return np.degrees(np.arccos(np.clip((np.trace(rel, axis1=1, axis2=2) - 1) / 2, -1, 1)))


def summarise(take: dict) -> dict:
    root = take["position"]
    xz = root[:, [0, 2]]
    steps = np.linalg.norm(np.diff(root, axis=0), axis=1)
    rot = geodesic(take["rotation"])
    return {
        "path": str(take["path"]), "frames": take["frames"], "fps": take["fps"],
        "joints": take["joints"],
        "root_y": [round(float(root[:, 1].min()), 3), round(float(root[:, 1].max()), 3)],
        "xz_path_m": round(float(np.linalg.norm(np.diff(xz, axis=0), axis=1).sum()), 3),
        "xz_net_m": round(float(np.linalg.norm(xz[-1] - xz[0])), 3),
        "step_mean_mm": round(float(steps.mean() * 1000), 1),
        "step_max_mm": round(float(steps.max() * 1000), 1),
        "step_max_at": f"f{int(np.argmax(steps)) + 1}->f{int(np.argmax(steps)) + 2}",
        "rotation_max_deg": round(float(rot.max()), 1),
        "rotation_max_at": f"f{int(np.argmax(rot)) + 1}->f{int(np.argmax(rot)) + 2}",
        "rotation_median_deg": round(float(np.median(rot)), 2),
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--a", required=True, type=Path)
    ap.add_argument("--b", required=True, type=Path)
    ap.add_argument("--label-a", default="a")
    ap.add_argument("--label-b", default="b")
    ap.add_argument("--json", type=Path, default=None)
    args = ap.parse_args()

    a = read_bvh(args.a)
    b = read_bvh(args.b)
    if a["frames"] != b["frames"] or abs(a["fps"] - b["fps"]) > 1e-3:
        print(f"frame grids differ: {a['frames']}@{a['fps']} vs {b['frames']}@{b['fps']}")
        return 2

    sa, sb = summarise(a), summarise(b)
    # Each take places its root in its own world origin, so a raw difference
    # measures the two origins, not the motion. Align on frame 1 and compare the
    # trajectories; the XZ endpoint figure below is what accumulates if they drift
    # apart.
    a0 = a["position"] - a["position"][0]
    b0 = b["position"] - b["position"][0]
    pos = np.linalg.norm(a0 - b0, axis=1)
    rotdiff = np.degrees(np.arccos(np.clip(
        (np.einsum("fij,fij->f", a["rotation"], b["rotation"]) - 1) / 2, -1, 1)))
    report = {
        args.label_a: sa, args.label_b: sb,
        "pair": {
            "aligned": "both roots shifted to their frame-1 position",
            "origin_offset_mm": round(float(np.linalg.norm(b["position"][0] - a["position"][0]) * 1000), 1),
            "xz_endpoint_difference_mm": round(float(np.linalg.norm(
                (b0[-1] - a0[-1])[[0, 2]]) * 1000), 1),
            "root_distance_mean_mm": round(float(pos.mean() * 1000), 1),
            "root_distance_max_mm": round(float(pos.max() * 1000), 1),
            "root_distance_max_at": f"f{int(np.argmax(pos)) + 1}",
            "root_y_offset_mm": round(float((b0[:, 1] - a0[:, 1]).mean() * 1000), 1),
            "rotation_difference_mean_deg": round(float(rotdiff.mean()), 1),
            "rotation_difference_max_deg": round(float(rotdiff.max()), 1),
            "rotation_difference_max_at": f"f{int(np.argmax(rotdiff)) + 1}",
        },
    }
    for label, summary in ((args.label_a, sa), (args.label_b, sb)):
        print(f"== {label}: {Path(summary['path']).name}")
        for key in ("frames", "fps", "joints", "root_y", "xz_path_m", "xz_net_m",
                    "step_mean_mm", "step_max_mm", "step_max_at",
                    "rotation_max_deg", "rotation_max_at", "rotation_median_deg"):
            print(f"   {key:22s} {summary[key]}")
    print("== pair")
    for key, value in report["pair"].items():
        print(f"   {key:26s} {value}")
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(report, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
