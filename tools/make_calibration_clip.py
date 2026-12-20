#!/usr/bin/env python3
"""A calibration clip whose focal length is known exactly, and the check for it.

`tools/calibrate_focal.py` turns a filmed checkerboard into intrinsics, but
nothing has ever verified that it recovers the number it should: on real footage
there is no reference, so a plausible-looking calibration could be off by 20%.
This renders a checkerboard through a pinhole camera with a chosen focal, saves
it as a clip, and prints the focal that the calibration tool must find.

The board is projected, not warped by hand:

    X (board, metres) -> camera, R|t -> x = fx * X_c/X_cz + cx

so the ground truth is exact and the only error in the result is calibration
error.  Distortion is zero, which is also the right test: `calibrate_focal.py`
returns a distorted model, and its `fx` should still land on the truth.

    .venv-pose/bin/python tools/make_calibration_clip.py \
        --out media/qa_visual_review/calibration_synth.mp4 \
        --truth out/stage_runs/calibration_truth.json --focal 1100

    .venv-pose/bin/python tools/calibrate_focal.py \
        --input media/qa_visual_review/calibration_synth.mp4 \
        --cols 8 --rows 6 --square 0.040 \
        --out out/stage_runs/calibration_synth.json

    .venv-pose/bin/python tools/make_calibration_clip.py \
        --check out/stage_runs/calibration_synth.json \
        --truth out/stage_runs/calibration_truth.json

`--check` fails (exit 1) when the recovered focal is off by more than
`--tolerance` percent (default 5%).  A synthetic clip cannot replace a filmed
board for real footage; it can prove the estimator is unbiased and that its
reported RMS is meaningful.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import cv2
import numpy as np

SQUARES = (9, 7)  # 9 x 7 squares -> 8 x 6 inner corners


def board_pattern(square_px: int = 80, squares: tuple[int, int] = SQUARES) -> np.ndarray:
    cols, rows = squares
    image = np.full((rows * square_px, cols * square_px), 235, np.uint8)
    for row in range(rows):
        for col in range(cols):
            if (row + col) % 2 == 0:
                image[row * square_px:(row + 1) * square_px,
                      col * square_px:(col + 1) * square_px] = 20
    return image


def inner_corners(square: float, squares: tuple[int, int] = SQUARES) -> np.ndarray:
    cols, rows = squares
    xs, ys = np.meshgrid(np.arange(1, cols) * square, np.arange(1, rows) * square)
    return np.stack([xs.ravel(), ys.ravel(), np.zeros(xs.size)], axis=1)


def render(args) -> int:
    width, height = 1280, 720
    fx = fy = float(args.focal)
    cx, cy = width / 2.0, height / 2.0
    k = np.array([[fx, 0, cx], [0, fy, cy], [0, 0, 1]], float)

    corners = inner_corners(args.square)
    pattern = board_pattern(squares=SQUARES)
    board_h, board_w = pattern.shape
    ppm = board_w / (SQUARES[0] * args.square)  # pattern pixels per metre

    rng = np.random.default_rng(args.seed)
    writer = cv2.VideoWriter(str(args.out), cv2.VideoWriter_fourcc(*"mp4v"),
                             args.fps, (width, height))
    if not writer.isOpened():
        raise SystemExit(f"cannot write {args.out}")

    views = 0
    for index in range(args.frames):
        # Board roughly facing the camera, tilted within +/-35 deg, 0.45-0.75 m away.
        rotvec = np.radians(rng.uniform(-35, 35, size=3))
        rot, _ = cv2.Rodrigues(rotvec)
        depth = rng.uniform(0.45, 0.75)
        centre = np.array([rng.uniform(-0.10, 0.10), rng.uniform(-0.07, 0.07), depth])
        board_centre = np.array([SQUARES[0] * args.square / 2, SQUARES[1] * args.square / 2, 0.0])
        translation = centre - rot @ board_centre
        projected, _ = cv2.projectPoints(np.array([[0, 0, 0], [SQUARES[0] * args.square, 0, 0],
                                                   [0, SQUARES[1] * args.square, 0],
                                                   [SQUARES[0] * args.square, SQUARES[1] * args.square, 0]],
                                                  float), rotvec, translation, k, None)
        projected = projected.reshape(-1, 2)
        if projected.min() < 5 or projected.max() > max(width, height) - 5:
            continue
        # Board-corner (0,0) is the top-left; map pattern pixels so the board is upright.
        source = np.array([[0, 0], [board_w, 0], [0, board_h], [board_w, board_h]], np.float32)
        homography = cv2.getPerspectiveTransform(source, projected.astype(np.float32))
        frame = cv2.warpPerspective(pattern, homography, (width, height),
                                    flags=cv2.INTER_LINEAR,
                                    borderMode=cv2.BORDER_CONSTANT, borderValue=(120, 120, 120))
        # A little sensor noise so the corner finder is not looking at a perfect image.
        frame = np.clip(frame.astype(np.int16) + rng.normal(0, 1.5, frame.shape), 0, 255).astype(np.uint8)
        writer.write(cv2.cvtColor(frame, cv2.COLOR_GRAY2BGR))
        views += 1
    writer.release()

    truth = {"width": width, "height": height, "fps": args.fps, "frames": views,
             "focal": fx, "focal_y": fy, "cx": cx, "cy": cy,
             "squares": list(SQUARES), "square_m": args.square,
             "inner_corners": [SQUARES[0] - 1, SQUARES[1] - 1],
             "distortion": [0.0, 0.0, 0.0, 0.0, 0.0], "seed": args.seed}
    args.truth.parent.mkdir(parents=True, exist_ok=True)
    args.truth.write_text(json.dumps(truth, indent=2) + "\n")
    print(f"wrote {args.out}: {views}/{args.frames} usable views, true fx={fx:.1f} "
          f"(default assumption hypot(w,h)={np.hypot(width, height):.1f})")
    return 0


def check(args) -> int:
    truth = json.loads(Path(args.truth).read_text())
    result = json.loads(Path(args.check).read_text())
    fx = float((result.get("K") or result.get("camera_matrix"))[0][0])
    expected = float(truth["focal"])
    error = 100.0 * abs(fx - expected) / expected
    report = {"calibration": str(args.check), "truth": str(args.truth),
              "fx": round(fx, 2), "truth_fx": expected, "error_pct": round(error, 2),
              "rms_px": result.get("rms_reprojection_px", result.get("rms_px")),
              "views": result.get("views", {}).get("used") if isinstance(result.get("views"), dict) else result.get("views"),
              "pass": error <= args.tolerance}
    print(json.dumps(report, indent=2))
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(report, indent=2) + "\n")
    return 0 if report["pass"] else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=None)
    ap.add_argument("--truth", required=True, type=Path)
    ap.add_argument("--focal", type=float, default=1100.0)
    ap.add_argument("--square", type=float, default=0.040)
    ap.add_argument("--frames", type=int, default=40)
    ap.add_argument("--fps", type=int, default=30)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--check", type=Path, default=None,
                    help="calibration JSON to compare against the truth file")
    ap.add_argument("--tolerance", type=float, default=5.0, help="percent")
    ap.add_argument("--json", type=Path, default=None)
    args = ap.parse_args()
    if args.check:
        return check(args)
    if not args.out:
        ap.error("--out is required unless --check is given")
    return render(args)


if __name__ == "__main__":
    raise SystemExit(main())
