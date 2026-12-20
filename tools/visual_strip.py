#!/usr/bin/env python3
"""Frame-by-frame contact sheets for visual QA of a delivered BVH.

`visual_review.py` answers "does this one moment match the footage". This answers
"does this *sequence*" - a grid of consecutive frames, drawn small enough to read
as a flipbook, identical framing so the eye can compare shapes.

    .venv-pose/bin/python tools/visual_strip.py \
        --bvh out/mocap_delivery/flowhmr_dropkick.bvh --video media/dropkick_source.webm \
        --from 94 --to 130 --step 3 --out out/qa_visual/flowhmr_kick_grid.png

Two PNGs are written: `<out>_source.png` (the footage, one cell per frame) and
`<out>_pose.png` (the delivered skeleton in the same order, side view, yaw
removed). Read them side by side - cell (row, col) is the same instant in both.
"""

from __future__ import annotations

import argparse
import os
import sys

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from visual_review import (  # noqa: E402
    HEADER_H, PANEL_H, PANEL_W, draw_body, frame_stats, label, make_views,
    new_panel, parse_bvh,
)

CELL_W, CELL_H = 400, 300


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bvh", required=True)
    ap.add_argument("--video", default="media/dropkick_source.webm")
    ap.add_argument("--from", dest="lo", type=int, required=True, help="first frame, 1-based")
    ap.add_argument("--to", dest="hi", type=int, required=True, help="last frame, 1-based")
    ap.add_argument("--step", type=int, default=1)
    ap.add_argument("--cols", type=int, default=4)
    ap.add_argument("--fps-src", type=float, default=50.0)
    ap.add_argument("--height", type=float, default=2.35)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    joints, rows, frame_time = parse_bvh(args.bvh)
    fps = 1.0 / frame_time
    stats = frame_stats(joints, rows)
    picks = [f - 1 for f in range(args.lo, args.hi + 1, args.step) if 1 <= f <= len(rows)]

    cap = cv2.VideoCapture(args.video)
    if not cap.isOpened():
        raise SystemExit("cannot open %s" % args.video)
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) or 0
    sources = {}
    for idx in picks:
        src_idx = min(total - 1, int(round((idx / fps) * args.fps_src))) if total else 0
        if src_idx not in sources:
            cap.set(cv2.CAP_PROP_POS_FRAMES, src_idx)
            ok, frame = cap.read()
            if ok:
                sources[src_idx] = cv2.resize(frame, (CELL_W, int(CELL_W * 9 / 16)),
                                              interpolation=cv2.INTER_AREA)
    cap.release()

    cols = args.cols
    nrows = (len(picks) + cols - 1) // cols
    gap = 4
    src_grid = np.full((nrows * (CELL_H + gap), cols * (CELL_W + gap), 3), 12, np.uint8)
    pose_grid = np.full_like(src_grid, 12)

    for i, idx in enumerate(picks):
        r, c = divmod(i, cols)
        oy, ox = r * (CELL_H + gap), c * (CELL_W + gap)
        src_idx = min(total - 1, int(round((idx / fps) * args.fps_src))) if total else 0
        frame = sources.get(src_idx)
        if frame is not None:
            src_grid[oy:oy + frame.shape[0], ox:ox + CELL_W] = frame
            label(src_grid, "src f%d  t=%.2fs" % (src_idx, idx / fps),
                  (ox + 8, oy + 20), 0.46, (235, 235, 235))

        pose = stats["poses"][idx]
        yaw_rel = stats["yaw"][idx] - stats["yaw"][0]
        panel = new_panel()
        front_proj, side_proj, s, base = make_views(pose, height_m=args.height, yaw_deg=yaw_rel)
        cv2.line(panel, (0, base), (CELL_W, base), (110, 110, 110), 1)
        # panels are PANEL_W wide; the grid cell is CELL_W - draw in place
        draw_body(panel, pose, joints, side_proj, s)
        pose_grid[oy:oy + PANEL_H, ox:ox + PANEL_W] = panel
        label(pose_grid, "f%d  t=%.2fs" % (idx + 1, idx / fps),
              (ox + 8, oy + 20), 0.46, (235, 235, 235))
        label(pose_grid, "hips %.2f  low foot %.2f  yaw %+.0f"
              % (stats["root_y"][idx], stats["foot_y"][idx], yaw_rel),
              (ox + 8, oy + PANEL_H - 8), 0.4, (150, 210, 150))

    base_out = args.out.rsplit(".", 1)[0]
    cv2.imwrite(base_out + "_source.png", src_grid)
    cv2.imwrite(base_out + "_pose.png", pose_grid)
    print("frames %d..%d step %d -> %d cells" % (args.lo, args.hi, args.step, len(picks)))
    print("WROTE %s_source.png (%dx%d)" % (base_out, src_grid.shape[1], src_grid.shape[0]))
    print("WROTE %s_pose.png (%dx%d)" % (base_out, pose_grid.shape[1], pose_grid.shape[0]))


if __name__ == "__main__":
    sys.exit(main())
