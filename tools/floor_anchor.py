#!/usr/bin/env python3
"""Put a solved take's planted feet on the floor, after the scale stages.

`perspective_scale` scales a body about its own root in each frame, and the reprojection
solve moves the root in the image plane; neither makes the skeleton *stand* anywhere. What
is left over is a vertical offset that the gate reads as float or penetration (G14) and
`foot_slide` reads as a contact height that drifts over the clip.

The anchor measures, per frame, the lowest of the four foot joints, and removes it - but
only on the frames where a foot is actually on the ground. **A literal per-frame anchor is
wrong for any take with flight**: measured on clip001, the feet rise to 1.691 m during the
kick, so subtracting the lowest foot from *every* frame drags the body to the ground
through the jump (root step 1.342 m between two frames, G5 from 29.85 m/s to much worse).
The airborne frames therefore keep their own arc, and the correction is interpolated
between the planted frames around them, which is what "the feet are on the floor" means
physically.

    .venv-pose/bin/python tools/floor_anchor.py \\
        --bvh out/stage_runs/refine_clip001/after_derived/clip001_refine.bvh \\
        --out out/stage_runs/floor_anchor/clip001_anchored.bvh \\
        --json out/stage_runs/floor_anchor/clip001_anchored.json --label clip001

Units come from the take: clearance is measured in metres and written back in the unit the
file declares (every ExMR `initial_motion.bvh` in this checkout is centimetres). Only the
root's three position channels are touched, through the same `rewrite_bvh` the reprojection
pass uses, so channel order and digit counts survive.

`--mode all` applies the literal every-frame version, for comparison only.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from acceptance_gate import foot_heights  # noqa: E402
from reprojection_refine import rewrite_bvh  # noqa: E402

PLANTED_M = 0.05    # a foot this close to the take's lowest point is standing on the floor
ANCHOR_EPS_M = 0.001  # land 1 mm high: the root channel is written to 6 decimals and
                      # G14 counts a joint at -1e-5 m as "through the floor"


def anchor_offsets(toe_y: np.ndarray, mode: str) -> tuple:
    """Per-frame vertical offset (metres) that puts the planted feet on Y=0."""
    if mode == "all":
        return ANCHOR_EPS_M - toe_y, np.ones(len(toe_y), dtype=bool)
    planted = toe_y <= toe_y.min() + PLANTED_M
    if not planted.any():                    # no frame near the floor: nothing to stand on
        return np.zeros(len(toe_y)), planted
    offsets = np.zeros(len(toe_y))
    frames = np.flatnonzero(planted)
    offsets[frames] = ANCHOR_EPS_M - toe_y[frames]
    # Airborne frames keep their arc: interpolate the correction between the planted
    # frames either side, and hold the end values beyond the first and last plant.
    offsets[:frames[0]] = offsets[frames[0]]
    offsets[frames[-1] + 1:] = offsets[frames[-1]]
    gaps = np.flatnonzero(~planted)
    if len(gaps):
        offsets[gaps] = np.interp(gaps, frames, offsets[frames])
    return offsets, planted


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--bvh", required=True, type=Path, help="solved take to anchor")
    ap.add_argument("--out", required=True, type=Path, help="anchored BVH to write")
    ap.add_argument("--json", type=Path, default=None)
    ap.add_argument("--label", default="")
    ap.add_argument("--mode", choices=("contact", "all"), default="contact",
                    help="contact: planted frames to Y=0, flight interpolated (default); "
                         "all: subtract the lowest foot on every frame")
    args = ap.parse_args()

    feet, toe_y, _, _, units = foot_heights(args.bvh)
    if toe_y is None:
        raise SystemExit("%s has no foot or toe joint (%s), so it has no floor to sit on"
                         % (args.bvh.name, ", ".join(feet) or "none found"))
    toe_y = np.asarray(toe_y, dtype=float)
    offsets_m, planted = anchor_offsets(toe_y, args.mode)
    # The clearance is in metres; the root channels are in the file's own unit.
    scale = 100.0 if units == "cm" else 1.0
    offsets = np.zeros((len(toe_y), 3))
    offsets[:, 1] = offsets_m * scale

    written = rewrite_bvh(args.bvh, args.out, offsets)

    # Re-read the written file rather than trusting the arithmetic: the anchor is correct
    # only if the file the gate will score now stands on Y=0.
    _, anchored, _, _, units_after = foot_heights(args.out)
    anchored = np.asarray(anchored, dtype=float)
    step = float(np.abs(np.diff(anchored)).max()) if len(anchored) > 1 else 0.0
    result = {
        "label": args.label or args.bvh.stem,
        "bvh": str(args.bvh),
        "out": str(args.out),
        "mode": args.mode,
        "frames": int(len(toe_y)),
        "planted_frames": int(planted.sum()),
        "units": units,
        "before": {"min_m": round(float(toe_y.min()), 4),
                   "max_m": round(float(toe_y.max()), 4),
                   "span_m": round(float(toe_y.max() - toe_y.min()), 4)},
        "after": {"min_m": round(float(anchored.min()), 4),
                  "max_m": round(float(anchored.max()), 4),
                  "planted_max_m": round(float(anchored[planted].max()), 4),
                  "step_max_m": round(step, 4)},
        "offset_m": {"mean": round(float(np.abs(offsets_m).mean()), 4),
                     "max": round(float(np.abs(offsets_m).max()), 4),
                     "at_frame": int(np.argmax(np.abs(offsets_m))) + 1,
                     "step_max_m": round(float(np.abs(np.diff(offsets_m)).max()), 4)
                     if len(offsets_m) > 1 else 0.0},
        "root_rewrite": written,
        "units_after": units_after,
    }

    print("%s (%s): %d frames, %d planted; lowest foot %.3f..%.3f m -> %.4f..%.4f m"
          % (result["label"], args.mode, result["frames"], result["planted_frames"],
             toe_y.min(), toe_y.max(), anchored.min(), anchored.max()))
    print("  planted frames now at %.4f m; moved %.1f mm mean, %.1f mm max, %.1f mm/frame"
          % (result["after"]["planted_max_m"], 1000 * result["offset_m"]["mean"],
             1000 * result["offset_m"]["max"], 1000 * result["offset_m"]["step_max_m"]))
    print("  wrote %s (%d channel values changed)" % (args.out,
                                                      written.get("values_changed", 0)))
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
        print("  report: %s" % args.json)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
