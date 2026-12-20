#!/usr/bin/env python3
"""Recover a camera's true focal length from one checkerboard clip.

The app has no measured intrinsics for its footage: `mocap/flow_camera.py`,
`mocap/engines.py` and `mocap/person_tracking.py` all assume
``fx = hypot(width, height)``, which is a pinhole default rather than a
measurement. This tool replaces that assumption with a number, using ordinary
pinhole calibration (Zhang) on a checkerboard filmed with the same camera, lens,
zoom and resolution as the footage to be processed.

Usage
-----
    .venv-pose/bin/python tools/calibrate_focal.py \\
        --input media/qa_visual_review/calibration_synth.mp4 \\
        --cols 8 --rows 6 --square 0.040 \\
        --out out/calibration.json

`--input` takes a video or a directory of frames. `--cols/--rows` are **inner**
corners (a board with 9x7 squares has 8x6 inner corners); omit them and the tool
tries the common sizes and reports which one it found. `--square` is the physical
square size in metres and only sets the metric scale of the translation, not the
focal - but pass it, because the JSON is also used for sanity checks.

Compare against what the pipeline would have assumed:

    .venv-pose/bin/python tools/calibrate_focal.py --input media/qa_visual_review/calibration_synth.mp4 \\
        --cols 8 --rows 6 --out out/calibration.json \\
        --compare-vggt _rgbmocap/.linux-spike/pan163/flowhmr/flow_camera.npz

Exit codes: 0 success, 2 no board seen, 3 too few usable views, 4 calibration
failed. Nothing is written unless a calibration succeeds.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import cv2
import numpy as np

CANDIDATE_BOARDS = [(8, 6), (9, 6), (7, 5), (6, 9), (11, 8), (10, 7), (4, 3)]
MIN_VIEWS = 8
GOOD_RMS_PX = 1.0
SUSPECT_RMS_PX = 2.0


def iter_frames(path: Path):
    """Yield (index, BGR frame) from a video file or a directory of images."""
    if path.is_dir():
        names = sorted(p for p in path.iterdir()
                       if p.suffix.lower() in {'.png', '.jpg', '.jpeg', '.bmp', '.tif', '.tiff'})
        for index, name in enumerate(names):
            image = cv2.imread(str(name), cv2.IMREAD_COLOR)
            if image is not None:
                yield index, image
        return
    capture = cv2.VideoCapture(str(path))
    if not capture.isOpened():
        raise SystemExit(f'cannot open {path}')
    index = 0
    try:
        while True:
            ok, frame = capture.read()
            if not ok:
                break
            yield index, frame
            index += 1
    finally:
        capture.release()


def gray_frames(path: Path, limit=None, stride=1):
    """Stream greyscale frames; `limit` keeps memory bounded for long clips."""
    taken = 0
    for index, frame in iter_frames(path):
        if stride > 1 and index % stride:
            continue
        yield index, cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        taken += 1
        if limit is not None and taken >= limit:
            return


def video_frame_count(path: Path):
    """Frame count for stride selection; None when it cannot be known cheaply."""
    if path.is_dir():
        return len([p for p in path.iterdir()
                    if p.suffix.lower() in {'.png', '.jpg', '.jpeg', '.bmp', '.tif', '.tiff'}])
    capture = cv2.VideoCapture(str(path))
    try:
        count = int(capture.get(cv2.CAP_PROP_FRAME_COUNT)) if capture.isOpened() else 0
    finally:
        capture.release()
    return count if count > 0 else None


def probe_hits(gray, board):
    """Full-resolution, non-exhaustive probe.

    It must not downscale: at half size a fine 9x6 grid is unreadable while the
    coarse 4x3 sub-pattern inside it still is, which is exactly how the first
    version mis-identified a real board.
    """
    try:
        found, _ = cv2.findChessboardCornersSB(gray, board, flags=0)
        return bool(found)
    except cv2.error:
        return False


def find_corners(gray, board):
    """SB detector first, classic refinement as fallback."""
    flags = 0
    for name in ('CALIB_CB_EXHAUSTIVE', 'CALIB_CB_ACCURACY', 'CALIB_CB_NORMALIZE_IMAGE'):
        flags |= getattr(cv2, name, 0)
    try:
        found, corners = cv2.findChessboardCornersSB(gray, board, flags=flags)
        if found:
            return corners.reshape(-1, 2).astype(np.float32), 'sb'
    except cv2.error:
        pass
    found, corners = cv2.findChessboardCorners(
        gray, board, flags=cv2.CALIB_CB_ADAPTIVE_THRESH | cv2.CALIB_CB_NORMALIZE_IMAGE)
    if not found:
        return None, None
    corners = cv2.cornerSubPix(
        gray, corners.astype(np.float32), (11, 11), (-1, -1),
        (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 40, 1e-3))
    return corners.reshape(-1, 2).astype(np.float32), 'classic'


def detect(board, frames, wanted):
    """Collect up to `wanted` views whose corners were found."""
    views, scanned, detector = [], 0, None
    for index, gray in frames:
        scanned += 1
        corners, how = find_corners(gray, board)
        if corners is None:
            continue
        detector = detector or how
        views.append((index, corners, gray.shape[::-1]))
        if len(views) >= wanted:
            break
    return views, scanned, detector


def object_points(board, square):
    cols, rows = board
    grid = np.zeros((rows * cols, 3), np.float32)
    grid[:, :2] = np.mgrid[0:cols, 0:rows].T.reshape(-1, 2) * square
    return grid


def choose_board(path):
    """Largest board first, largest that fits: a small board always fits inside a big one."""
    total = video_frame_count(path)
    stride = max(1, (total or 30) // 6)
    sample = [gray for _, gray in gray_frames(path, limit=6, stride=stride)]
    if not sample:
        return None
    need = max(1, len(sample) // 3)   # the board need not be visible in every probe frame
    for board in sorted(CANDIDATE_BOARDS, key=lambda size: size[0] * size[1], reverse=True):
        hits = sum(1 for gray in sample if probe_hits(gray, board))
        print(f'  board {board[0]}x{board[1]} inner corners: {hits}/{len(sample)} probed frames')
        if hits >= need:
            return board      # sorted largest-first, so the first hit is the real board
    return None


def compare_vggt(path: Path, measured_fx: float, size):
    """Median fx from a flow_camera.npz, rescaled to the calibration resolution."""
    try:
        with np.load(path, allow_pickle=False) as data:
            fx = float(np.median(data['K'][:, 0, 0]))
            width = int(data['image_size_hw'][1])
    except Exception as error:  # noqa: BLE001 - reported, not raised
        return {'error': f'{path}: {error}'}
    scaled = fx * (size[0] / width)
    return {'file': str(path), 'fx_at_own_size': round(fx, 1),
            'own_width': width, 'fx_at_calibration_size': round(scaled, 1),
            'measured_over_vggt': round(measured_fx / scaled, 3)}


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--input', required=True, type=Path, help='video or frame directory')
    parser.add_argument('--cols', type=int, help='inner corners across (auto-detected if omitted)')
    parser.add_argument('--rows', type=int, help='inner corners down')
    parser.add_argument('--square', type=float, default=0.04, help='square size in metres')
    parser.add_argument('--max-views', type=int, default=40)
    parser.add_argument('--stride', type=int,
                        help='scan every Nth frame (default: spread the views over the whole '
                             'clip, because the first detections are often one face-on cluster '
                             'and that leaves the focal poorly conditioned)')
    parser.add_argument('--out', type=Path, default=Path('out/calibration.json'))
    parser.add_argument('--target-resolution', help='WxH of the footage to be processed, '
                                                    'so fx can be rescaled to it')
    parser.add_argument('--compare-vggt', type=Path, help='flow_camera.npz to compare against')
    args = parser.parse_args()

    if not args.input.exists():
        raise SystemExit(f'no such input: {args.input}')

    if args.cols and args.rows:
        board = (args.cols, args.rows)
        print(f'looking for a {board[0]}x{board[1]} inner-corner board...')
    else:
        print('no board size given; trying the common sizes...')
        board = choose_board(args.input)
        if board is None:
            raise SystemExit(2)
        print(f'using {board[0]}x{board[1]} inner corners')

    if args.stride:
        stride = max(1, args.stride)
    else:
        total = video_frame_count(args.input)
        stride = max(1, total // (args.max_views * 6)) if total else 1
    print(f'scanning every {stride} frame')
    views, scanned, detector = detect(board, gray_frames(args.input, stride=stride),
                                      args.max_views)
    print(f'detected {len(views)} views in {scanned} frames ({detector} detector)')
    if not views:
        print('no checkerboard found: shoot the board larger in frame, in focus, well lit',
              file=sys.stderr)
        raise SystemExit(2)
    if len(views) < MIN_VIEWS:
        print(f'only {len(views)} views; need at least {MIN_VIEWS} with varied angles '
              f'and distances', file=sys.stderr)
        raise SystemExit(3)

    size = views[0][2]
    if any(view[2] != size for view in views):
        print(f'frames have mixed sizes ({size} vs others); calibrate from a single '
              f'resolution', file=sys.stderr)
        raise SystemExit(4)

    grid = object_points(board, args.square)
    object_points_list = [grid.copy() for _ in views]
    image_points_list = [view[1].reshape(-1, 1, 2) for view in views]

    print(f'calibrating on {len(views)} views at {size[0]}x{size[1]}...')
    try:
        rms, matrix, distortion, _, _ = cv2.calibrateCamera(
            object_points_list, image_points_list, size, None, None)
    except cv2.error as error:
        print(f'calibrateCamera failed: {error}', file=sys.stderr)
        raise SystemExit(4)

    fx, fy = float(matrix[0, 0]), float(matrix[1, 1])
    cx, cy = float(matrix[0, 2]), float(matrix[1, 2])
    if not 0.85 <= fy / fx <= 1.15:
        print(f'fx {fx:.0f} and fy {fy:.0f} disagree: a square-pixel camera cannot do that, '
              f'so the board size is probably wrong. Pass --cols/--rows explicitly.',
              file=sys.stderr)
        raise SystemExit(4)
    fov_w = 2 * np.degrees(np.arctan(size[0] / (2 * fx)))
    fov_h = 2 * np.degrees(np.arctan(size[1] / (2 * fy)))

    per_view = []
    for points, corners in zip(object_points_list, image_points_list):
        projected, _ = cv2.projectPoints(points, np.zeros(3), np.zeros(3), matrix, distortion)
        error = float(np.sqrt(np.mean(np.sum((projected - corners) ** 2, axis=2))))
        per_view.append(round(error, 3))

    warnings = []
    if rms > SUSPECT_RMS_PX:
        warnings.append(f'reprojection RMS {rms:.2f} px is high: motion blur, focus, or a '
                        f'warped/curved board')
    centres = np.array([view[1].mean(axis=0) for view in views])
    spread = centres.std(axis=0)
    if spread.min() < 0.08 * min(size):
        warnings.append('views are clustered in one part of the frame: spread the board '
                        'across the full image for a stable cx/cy')
    scales = np.array([np.linalg.norm(view[1][-1] - view[1][0]) for view in views])
    if scales.max() / max(scales.min(), 1e-6) < 1.5:
        warnings.append('board distance barely changed: vary distance to separate focal '
                        'from perspective')
    if fx < 200 or fx > 20 * max(size):
        warnings.append(f'focal {fx:.0f} px is implausible for {size[0]}x{size[1]}')

    result = {
        'input': str(args.input),
        'board': {'cols': board[0], 'rows': board[1], 'square_m': args.square},
        'views': {'used': len(views), 'frames_scanned': scanned, 'detector': detector,
                  'first_frames': [view[0] for view in views[:10]]},
        'image_size': [int(size[0]), int(size[1])],
        'K': [[round(fx, 2), 0.0, round(cx, 2)], [0.0, round(fy, 2), round(cy, 2)],
              [0.0, 0.0, 1.0]],
        'distortion': [round(float(value), 6) for value in distortion.ravel()],
        'rms_reprojection_px': round(float(rms), 4),
        'per_view_rms_px': per_view,
        'fov_w_deg': round(float(fov_w), 3),
        'fov_h_deg': round(float(fov_h), 3),
        'focal_over_hypot': round(fx / float(np.hypot(*size)), 4),
        'warnings': warnings,
    }
    if args.target_resolution:
        try:
            width = float(args.target_resolution.lower().split('x')[0])
        except Exception:  # noqa: BLE001
            raise SystemExit('--target-resolution must look like 1280x720')
        scale = width / size[0]
        result['at_target_resolution'] = {
            'size': args.target_resolution,
            'fx': round(fx * scale, 1), 'fy': round(fy * scale, 1),
            'cx': round(cx * scale, 1), 'cy': round(cy * scale, 1),
            'assumes': 'same lens, focus and zoom, uniform scaling only - no crop or digital zoom',
        }
    if args.compare_vggt:
        result['compare_vggt'] = compare_vggt(args.compare_vggt, fx, size)

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, indent=2) + '\n')

    print(f"\nfx {fx:.1f}  fy {fy:.1f}  cx {cx:.1f}  cy {cy:.1f}  ({size[0]}x{size[1]})")
    print(f'fov_w {fov_w:.1f} deg, fov_h {fov_h:.1f} deg, RMS {rms:.2f} px over '
          f'{len(views)} views')
    print(f'fx / hypot(w,h) = {result["focal_over_hypot"]:.3f} '
          f'(the pipeline would have assumed {np.hypot(*size):.0f} px)')
    if 'compare_vggt' in result and 'error' not in result['compare_vggt']:
        comparison = result['compare_vggt']
        print(f'VGGT on the reference project: {comparison["fx_at_own_size"]:.0f} px; '
              f'measured/VGGT = {comparison["measured_over_vggt"]:.3f}')
    for warning in warnings:
        print(f'WARNING: {warning}')
    print(f'\nwrote {args.out}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
