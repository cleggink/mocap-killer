#!/usr/bin/env python3
"""Yaw and rotation steps measured as geodesic angles, not Euler channels.

The old check read ``global_orient`` (axis-angle) into a forward vector and
subtracted consecutive yaw angles.  Around +/-180 deg that comparison flips by
construction: it reports a ~176 deg "step" for a body that barely moved, and it
cannot tell a spin from a wrap.  This tool measures the step where it actually
lives, on SO(3):

    d_i = angle( R_i^T R_{i+1} ) = acos((trace(R_i^T R_{i+1}) - 1) / 2)

That is the smallest rotation taking frame i to frame i+1, so it has no branch
cut and no channel ordering assumption.  The yaw component is separated the same
way, by projecting the relative rotation onto the world vertical:

    yaw_i = atan2( F_x, F_z ),  F = R_i @ [0, 0, 1]      (wrapped difference)

and reported next to the geodesic number so a large geodesic step can be
attributed to a turn (yaw) or to a roll/pitch flip (everything else).

    ./runtime_exmr/bin/python ../tools/yaw_geodesic.py \
        --project .linux-spike/clip001/exmr --window 100 160 \
        --json ../out/stage_runs/clip001_yaw.json

Reads: ``exmr_results.pt`` -> ``smplx_global['global_orient']`` (n, 3).
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np


def rotmat(axis_angle: np.ndarray) -> np.ndarray:
    """Rodrigues, vectorised over frames. (n,3) -> (n,3,3)."""
    a = np.asarray(axis_angle, dtype=np.float64)
    theta = np.linalg.norm(a, axis=1, keepdims=True)
    axis = a / np.maximum(theta, 1e-12)
    x, y, z = axis[:, 0], axis[:, 1], axis[:, 2]
    c, s = np.cos(theta[:, 0]), np.sin(theta[:, 0])
    one = 1.0 - c
    r = np.empty((len(a), 3, 3), dtype=np.float64)
    r[:, 0, 0] = c + one * x * x
    r[:, 0, 1] = one * x * y - s * z
    r[:, 0, 2] = one * x * z + s * y
    r[:, 1, 0] = one * x * y + s * z
    r[:, 1, 1] = c + one * y * y
    r[:, 1, 2] = one * y * z - s * x
    r[:, 2, 0] = one * x * z - s * y
    r[:, 2, 1] = one * y * z + s * x
    r[:, 2, 2] = c + one * z * z
    return r


def geodesic_steps(rot: np.ndarray) -> np.ndarray:
    """Smallest rotation between consecutive frames, in degrees (length n-1)."""
    rel = np.einsum("fji,fjk->fik", rot[:-1], rot[1:])
    trace = np.clip((np.trace(rel, axis1=1, axis2=2) - 1.0) / 2.0, -1.0, 1.0)
    return np.degrees(np.arccos(trace))


def forward_yaw(rot: np.ndarray) -> np.ndarray:
    forward = rot @ np.array([0.0, 0.0, 1.0])
    return np.degrees(np.arctan2(forward[:, 0], forward[:, 2]))


def wrap(step: np.ndarray) -> np.ndarray:
    return np.abs((step + 180.0) % 360.0 - 180.0)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--project", required=True, type=Path)
    ap.add_argument("--window", nargs=2, type=int, default=None,
                    metavar=("FIRST", "LAST"), help="1-based inclusive frame window")
    ap.add_argument("--component", default="global_orient",
                    help="key inside smplx_global (default global_orient)")
    ap.add_argument("--json", type=Path, default=None)
    ap.add_argument("--label", default="")
    args = ap.parse_args()

    import torch

    result = torch.load(Path(args.project) / "exmr_results.pt",
                        map_location="cpu", weights_only=False, mmap=True)
    orient = result["smplx_global"][args.component].numpy()
    rot = rotmat(orient)
    geo = geodesic_steps(rot)
    yaw = wrap(np.diff(forward_yaw(rot)))

    first, last = 1, len(orient)
    if args.window:
        first, last = args.window
        first = max(1, first)
        last = min(len(orient), last)
    idx = np.arange(first, last)  # step i is frame i -> i+1
    window = geo[idx - 1]
    window_yaw = yaw[idx - 1]
    worst = int(idx[int(np.argmax(window))])
    worst_yaw = int(idx[int(np.argmax(window_yaw))])
    whole = int(np.argmax(geo)) + 1
    report = {
        "project": str(args.project),
        "label": args.label,
        "frames": int(len(orient)),
        "component": args.component,
        "window": [int(first), int(last)],
        "window_geodesic_max_deg": round(float(window.max()), 2),
        "window_geodesic_at": f"f{worst}->f{worst + 1}",
        "window_geodesic_median_deg": round(float(np.median(window)), 2),
        "window_yaw_max_deg": round(float(window_yaw.max()), 2),
        "window_yaw_at": f"f{worst_yaw}->f{worst_yaw + 1}",
        "window_yaw_median_deg": round(float(np.median(window_yaw)), 2),
        "take_geodesic_max_deg": round(float(geo.max()), 2),
        "take_geodesic_at": f"f{whole}->f{whole + 1}",
        "take_yaw_max_deg": round(float(yaw.max()), 2),
        "over_60_deg_window": int((window > 60).sum()),
        "over_60_deg_take": int((geo > 60).sum()),
    }
    print(f"{'frame':>6} {'geodesic':>9} {'yaw':>7}")
    for f, g, y in zip(idx, window, window_yaw):
        if g >= 25.0 or y >= 25.0:
            print(f"{f:6d} {g:9.1f} {y:7.1f}")
    print()
    for key, value in report.items():
        print(f"{key:28s} {value}")
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(report, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
