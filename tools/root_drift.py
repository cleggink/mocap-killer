#!/usr/bin/env python3
"""D11: horizontal (XZ) root drift on a static-camera take.

D11 says the delivered root wanders sideways over a take.  Nothing measured it:
the acceptance gate looks at vertical placement, the track score at image boxes,
and the yaw check at orientation.  This reports the horizontal path as three
numbers that are hard to confuse:

    path      sum of per-frame horizontal steps (how much motion there is)
    net       straight-line displacement from first to last frame
    ratio     net / path  (1.0 = monotonic travel, ~0 = back-and-forth jitter)

plus the per-frame steps themselves, the largest one, and how much horizontal
travel happens on frames where *both* feet are in contact -- a rooted body
should contribute almost nothing there, so that block is the actual drift
signal rather than ordinary stepping.

    ./runtime_exmr/bin/python ../tools/root_drift.py \
        --project .linux-spike/clip001/exmr --json ../out/stage_runs/clip001_drift.json
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

import numpy as np


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--project", required=True, type=Path)
    ap.add_argument("--fps", type=float, default=30.0)
    ap.add_argument("--window", nargs=2, type=int, default=None, metavar=("FIRST", "LAST"))
    ap.add_argument("--json", type=Path, default=None)
    args = ap.parse_args()

    import torch

    result = torch.load(Path(args.project) / "exmr_results.pt",
                        map_location="cpu", weights_only=False, mmap=True)
    joints = result["joints_global"].numpy()
    contact = result["foot_contact"].numpy().astype(bool)
    root = joints[:, 0][:, [0, 2]]
    steps = np.linalg.norm(np.diff(root, axis=0), axis=1)

    both = contact[:-1, 0] & contact[:-1, 1] & contact[1:, 0] & contact[1:, 1]
    rooted_steps = steps[both]

    first, last = 1, len(root)
    if args.window:
        first, last = max(1, args.window[0]), min(len(root), args.window[1])
    sel = steps[first - 1:last - 1]
    window_net = float(np.linalg.norm(root[last - 1] - root[first - 1]))

    report = {
        "project": str(args.project),
        "frames": int(len(root)),
        "seconds": round(len(root) / args.fps, 2),
        "path_m": round(float(steps.sum()), 3),
        "net_m": round(float(np.linalg.norm(root[-1] - root[0])), 3),
        "ratio": round(float(np.linalg.norm(root[-1] - root[0]) / max(steps.sum(), 1e-9)), 3),
        "step_median_m": round(float(np.median(steps)), 4),
        "step_p95_m": round(float(np.percentile(steps, 95)), 4),
        "step_max_m": round(float(steps.max()), 4),
        "step_max_at": f"f{int(np.argmax(steps)) + 1}->f{int(np.argmax(steps)) + 2}",
        "double_support_frames": int(both.sum()),
        "double_support_path_m": round(float(rooted_steps.sum()), 4),
        "double_support_rate_mps": round(
            float(rooted_steps.sum() / max(len(rooted_steps) / args.fps, 1e-9)), 4),
        "window": [int(first), int(last)] if args.window else None,
        "window_max_step_m": round(float(sel.max()), 4) if len(sel) else None,
        "window_net_m": round(window_net, 4),
        "xz_extent_m": [round(float(np.ptp(root[:, 0])), 3), round(float(np.ptp(root[:, 1])), 3)],
    }
    for key, value in report.items():
        print(f"{key:26s} {value}")
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(report, indent=2) + "\n")
    return 0 if math.isfinite(report["path_m"]) else 1


if __name__ == "__main__":
    raise SystemExit(main())
