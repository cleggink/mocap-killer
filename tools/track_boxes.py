#!/usr/bin/env python3
"""Show what the `track` stage was actually looking at.

`tracking.npz` holds one bounding box per frame. Drawing those boxes back onto the
footage is the only way to tell "the solver got the pose wrong" apart from "the
solver was fed the wrong person", and the second is invisible in any exported
motion file.

    .venv-pose/bin/python tools/track_boxes.py \
        --npz _rgbmocap/.linux-spike/flow163/flowhmr/tracking.npz \
        --video media/dropkick_source.webm \
        --out media/qa_visual_review/track_boxes_overlay.png \
        --json out/qa_visual_review/track_boxes.json

Prints a per-frame table (box, centre, size) and writes a contact sheet of the
boxes drawn on the source frames, plus one track-state transition per jump in the
box centre so a re-acquisition cannot hide between two sampled frames.

Exit status: 0 always unless an input is missing - this is an inspection, not a
gate. A box that is not on a performer is a finding for a human to name, and the
sheet is where they name it.
"""

from __future__ import annotations

import argparse
import json
import os
import sys

import cv2
import numpy as np


def load_boxes(path):
    data = np.load(path, allow_pickle=True)
    boxes = np.asarray(data["boxes"], dtype=float)
    observed = np.asarray(data["observed"]) if "observed" in data.files else None
    return boxes, observed


def transitions(boxes, min_jump=150.0):
    """Frames where the box centre moves further than `min_jump` pixels."""
    centres = (boxes[:, :2] + boxes[:, 2:4]) / 2.0
    out = []
    for f in range(1, len(boxes)):
        jump = float(np.hypot(*(centres[f] - centres[f - 1])))
        if jump >= min_jump:
            out.append({"frame": f + 1, "jump_px": round(jump, 1),
                        "from": [round(v) for v in boxes[f - 1]],
                        "to": [round(v) for v in boxes[f]]})
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--npz", default="_rgbmocap/.linux-spike/flow163/flowhmr/tracking.npz")
    ap.add_argument("--video", default="media/dropkick_source.webm")
    ap.add_argument("--fps", type=float, default=30.0, help="fps of the tracked project")
    ap.add_argument("--fps-src", type=float, default=50.0, help="fps of the footage")
    ap.add_argument("--frames", default="1,33,45,55,61,65,69,73,97,105,121,133,141,149,157,163")
    ap.add_argument("--cols", type=int, default=4)
    ap.add_argument("--out", default=None, help="contact sheet PNG")
    ap.add_argument("--json", default=None, help="per-frame box dump")
    ap.add_argument("--every", type=int, default=0, help="print every Nth frame (0 = sampled)")
    args = ap.parse_args()

    boxes, observed = load_boxes(args.npz)
    n = len(boxes)
    print("boxes: %d frames from %s" % (n, args.npz))
    if observed is not None:
        print("observed: %d/%d" % (int(observed.sum()), n))

    table = []
    for f in range(n):
        x1, y1, x2, y2 = boxes[f]
        table.append({"frame": f + 1, "t_s": round(f / args.fps, 3),
                      "x1": round(x1), "y1": round(y1), "x2": round(x2), "y2": round(y2),
                      "cx": round((x1 + x2) / 2), "cy": round((y1 + y2) / 2),
                      "w": round(x2 - x1), "h": round(y2 - y1),
                      "observed": bool(observed[f]) if observed is not None else True})

    print("\n f    t(s)    x1    y1    x2    y2    cx    cy    w    h")
    step = args.every or max(1, n // 40)
    for row in table[::step]:
        print("%3d %7.2f %5d %5d %5d %5d %5d %5d %4d %4d"
              % (row["frame"], row["t_s"], row["x1"], row["y1"], row["x2"], row["y2"],
                 row["cx"], row["cy"], row["w"], row["h"]))

    jumps = transitions(boxes)
    if jumps:
        print("\nidentity-scale jumps (centre moves >= 150 px in one frame):")
        for j in jumps:
            print("  f%d -> f%d  %.0f px  %s -> %s"
                  % (j["frame"] - 1, j["frame"], j["jump_px"], j["from"], j["to"]))
    else:
        print("\nno box-centre jump >= 150 px")

    if args.json:
        os.makedirs(os.path.dirname(args.json) or ".", exist_ok=True)
        json.dump({"npz": args.npz, "frames": n, "rows": table, "jumps": jumps},
                  open(args.json, "w"), indent=1)
        print("WROTE %s" % args.json)

    if not args.out:
        return 0

    picks = [int(v) for v in args.frames.split(",") if v.strip()]
    picks = [p for p in picks if 1 <= p <= n]
    cap = cv2.VideoCapture(args.video)
    if not cap.isOpened():
        print("cannot open %s - table only" % args.video, file=sys.stderr)
        return 2
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) or 0
    cw, ch, gap, label_h = 400, 225, 4, 22
    cols = args.cols
    rows = (len(picks) + cols - 1) // cols
    grid = np.full((rows * (ch + label_h + gap), cols * (cw + gap), 3), 12, np.uint8)
    scale = cw / 1280.0
    for i, f in enumerate(picks):
        idx = f - 1
        src_idx = min(total - 1, int(round(idx / args.fps * args.fps_src))) if total else 0
        cap.set(cv2.CAP_PROP_POS_FRAMES, src_idx)
        ok, frame = cap.read()
        if not ok:
            continue
        frame = cv2.resize(frame, (cw, ch), interpolation=cv2.INTER_AREA)
        x1, y1, x2, y2 = [v * scale for v in boxes[idx]]
        cv2.rectangle(frame, (int(x1), int(y1)), (int(x2), int(y2)), (60, 60, 255), 2)
        cv2.putText(frame, "box w%d h%d"
                    % (round((x2 - x1) / scale), round((y2 - y1) / scale)),
                    (6, 14), cv2.FONT_HERSHEY_SIMPLEX, 0.42, (60, 60, 255), 1, cv2.LINE_AA)
        r, c = divmod(i, cols)
        oy, ox = r * (ch + label_h + gap), c * (cw + gap)
        grid[oy:oy + ch, ox:ox + cw] = frame
        cv2.putText(grid, "f%d  t=%.2fs" % (f, idx / args.fps), (ox + 6, oy + ch + 15),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.44, (220, 220, 220), 1, cv2.LINE_AA)
    cap.release()
    os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)
    cv2.imwrite(args.out, grid)
    print("WROTE %s (%dx%d)" % (args.out, grid.shape[1], grid.shape[0]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
