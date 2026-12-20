#!/usr/bin/env python3
"""Turn a folder of play-mode captures into a labelled strip, and measure whether they move.

    .venv-pose/bin/python tools/o3de_capture_strip.py \
        --dir media/o3de_fused52/play_upright --out media/o3de_fused52/play_upright_strip.png

Two things a still cannot answer: whether the pose advances at all, and whether it is still
advancing at the end. So the strip prints, per cell gap, the mean |diff| in 0..255 and the
count of pixels changed by more than 8 levels -- a frozen actor reads 0.00 and a few hundred
pixels of overlay digits, a playing clip reads 0.3-2.0 and tens of thousands.

PPM (Atom's `CaptureScreenshot`) and PNG both load through OpenCV.
"""

from __future__ import annotations

import argparse
import glob
import os

import cv2
import numpy as np

AP = argparse.ArgumentParser()
AP.add_argument("--dir", required=True)
AP.add_argument("--out", required=True)
AP.add_argument("--cols", type=int, default=7)
AP.add_argument("--cell", type=int, default=300)
AP.add_argument("--crop", default="", help="x0,y0,x1,y1 in source pixels, default the whole frame")
A = AP.parse_args()

files = sorted(glob.glob(os.path.join(A.dir, "*.ppm")) + glob.glob(os.path.join(A.dir, "*.png")))
if not files:
    raise SystemExit("no captures in %s" % A.dir)

frames = []
for path in files:
    img = cv2.imread(path, cv2.IMREAD_COLOR)
    if img is None:
        raise SystemExit("cannot read %s" % path)
    if A.crop:
        x0, y0, x1, y1 = (int(v) for v in A.crop.split(","))
        img = img[y0:y1, x0:x1]
    frames.append(img)

h, w = frames[0].shape[:2]
print("STRIP %d frames, %dx%d, %.1f s at 3 s spacing"
      % (len(frames), w, h, 3.0 * (len(frames) - 1)))

cells = []
for i, (path, img) in enumerate(zip(files, frames)):
    if i:
        prev = cv2.resize(frames[i - 1], (w, h)).astype(np.int16)
        cur = img.astype(np.int16)
        d = np.abs(cur - prev)
        print("DIFF %-28s mean %.4f  changed>8 %d"
              % (os.path.basename(path), float(d.mean()), int((d.max(axis=2) > 8).sum())))
    small = cv2.resize(img, (A.cell, int(round(A.cell * h / float(w)))))
    cv2.rectangle(small, (0, small.shape[0] - 22), (95, small.shape[0]), (24, 24, 28), -1)
    cv2.putText(small, os.path.splitext(os.path.basename(path))[0][:12],
                (5, small.shape[0] - 6), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (255, 255, 255), 1,
                cv2.LINE_AA)
    cells.append(small)

ch, cw = cells[0].shape[:2]
rows = []
for start in range(0, len(cells), A.cols):
    row = cells[start:start + A.cols]
    while len(row) < A.cols:
        row.append(np.full_like(cells[0], 18))
    rows.append(np.hstack([np.hstack([c, np.full((ch, 4, 3), 18, np.uint8)]) for c in row]))
strip = np.vstack([np.vstack([r, np.full((4, r.shape[1], 3), 18, np.uint8)]) for r in rows])
cv2.imwrite(A.out, strip)
print("WROTE %s  %dx%d  %d bytes" % (A.out, strip.shape[1], strip.shape[0],
                                     os.path.getsize(A.out)))
