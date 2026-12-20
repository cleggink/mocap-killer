#!/usr/bin/env python3
"""Solve a take's body scale through a pinhole camera, where it is not free to vanish.

G10's camera is one 2x4 affine map fitted across the take, and the body-scale table in
`reprojection_refine.py` scaled the whole take about a single median pivot. Those two
together are exactly degenerate: scaling every point about one fixed centre is a linear
map, and a free linear camera absorbs it to rounding error. The measurement was correct
and could not have shown anything else — but it also was not a measurement of body
scale, because a character is not scaled about a fixed point in the world.

A body whose bone lengths change is scaled about *its own root in each frame*: the hips
stay where the solver put them and the limbs get shorter. One camera cannot absorb that,
because the offset the scaling introduces would have to be different for every frame.

This tool scores that change where the intrinsics are fixed, so a scale cannot be hidden
by a zoom: it projects through the tracker's K (`tracking.npz`), fits a pinhole camera to
the take, and reports the residual as a function of one uniform bone-length scale.

    .venv-pose/bin/python tools/perspective_scale.py \
        --fbx  out/stage_runs/refine_flow163/after/flow163_refine.fbx \
        --tracking _rgbmocap/.linux-spike/flow163/flowhmr/tracking.npz \
        --pose out/stage_runs/flow163_pose.json --label flow163 \
        --out-bvh out/stage_runs/scale_flow163/flow163_solved.bvh \
        --json out/stage_runs/refine_flow163/perspective_scale.json

Two curves are reported, because they answer different questions:

    camera fixed   the pinhole fitted on the unscaled take and then held. Its slope is how
                   sensitive this take is to its own size, and its minimum is the solve.
    camera refit   the same fit repeated at every scale. Whatever curvature survives is the
                   part no camera can absorb, i.e. what actually identifies the scale.

Scale is not independent of focal: with K fixed, scaling a thin body at one depth looks
almost exactly like changing fx. What breaks that is the body moving in depth over the
take, so the depth range is measured and reported next to the answer, and the interval of
scale that stays within a pixel of the optimum is given rather than a single number.

Scaling every limb offset about the root also lifts a foot below the root by
`(1 - scale) * root_height`; on the clip001 takes that is centimetres of float. The written
BVH is therefore anchored by default (`--anchor contact`): `tools/floor_anchor.py`'s
contact-aware offsets put planted frames at +1 mm and interpolate the flight between them.
`--anchor none` keeps the old floating output; `--anchor all` is the literal every-frame
subtraction, which flattens a jump and is for comparison only. The result is recorded under
`written.anchor` in the JSON.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from acceptance_gate import BODY_JOINTS, FOOT_JOINTS, foot_heights, parse_bvh  # noqa: E402
from floor_anchor import anchor_offsets  # noqa: E402
from foot_slide import up_axis  # noqa: E402
from reprojection_refine import (as_arrays, evaluate, landmark_rows,  # noqa: E402
                                 rig_positions, rewrite_bvh)


# ------------------------------------------------------------------ pinhole camera

def rodrigues(rvec):
    """Rotation matrix from a rotation vector."""
    theta = float(np.linalg.norm(rvec))
    if theta < 1e-12:
        return np.eye(3)
    axis = rvec / theta
    cross = np.array([[0.0, -axis[2], axis[1]],
                      [axis[2], 0.0, -axis[0]],
                      [-axis[1], axis[0], 0.0]])
    return np.eye(3) + np.sin(theta) * cross + (1.0 - np.cos(theta)) * (cross @ cross)


def project(points, intrinsics, rvec, tvec):
    """Pixel coordinates of world points, or None when a point falls behind the lens."""
    camera = points @ rodrigues(rvec).T + tvec
    depth = camera[:, 2]
    if not np.all(depth > 1e-3):
        return None
    return (camera[:, :2] / depth[:, None]) @ np.asarray(intrinsics, float)[:2, :2].T \
        + np.asarray(intrinsics, float)[:2, 2]


MIN_UV_SPREAD_PX = 5.0     # a body spanning less than this on screen identifies no scale

# How far a start may put the camera, as a multiple of the body's own span. A performer is
# framed a few body lengths away (3.0 on these clips), so 16 is generous; the point of the
# ceiling is the orthographic limit, where the body projects to a point and every scale fits
# equally well.
MAX_START_SPAN = 16.0

# The residual bowl is flat: on the clamped flow163 take it moves 0.012 px per 0.001 of scale,
# so every scale in a 0.014-wide interval is within a *tenth of a pixel* of the best. That is
# the interval the fit identifies, and the report gives it rather than a third decimal the
# data does not support. A band wider than MAX_FLAT_WIDTH (5% of scale) means the take does
# not constrain its own size at all and no scale may be written from it.
FLAT_PX = 0.1
MAX_FLAT_WIDTH = 0.05
SCALE_WRITE_DIGITS = 3     # what the fit supports; also keeps 1e-9 jitter out of the bytes


def start_pose(points, uv, intrinsics):
    """A rough pose to start the solve from: upright, no spin, body at its apparent size.

    The depth is the apparent-size estimate the rest of the project uses (`fx * size /
    pixels`), capped at `MAX_START_SPAN` body lengths. The cap matters because the estimate
    is a ratio: when the landmark spread is small it explodes (a cloud that barely moves
    gives 1.5e12 m), and a start that far away is a basin Levenberg-Marquardt cannot leave -
    the gradient in depth falls off as ~1/z^2, the projection is orthographic, the residual
    goes flat in scale and the "best" scale lands on an end of the search. That is the
    316 km outcome.

    On these takes the cap is inert: the estimate is 6.5 m for a 4.5 m cloud, i.e. 1.4 body
    lengths, so the recorded fits reproduce to the last digit.
    """
    centre3 = points.mean(axis=0)
    spread3 = float(np.linalg.norm(points - centre3, axis=1).mean())
    spread2 = float(np.linalg.norm(uv - uv.mean(axis=0), axis=1).mean())
    estimate = float(intrinsics[0, 0]) * spread3 / max(spread2, 1e-9)
    span = max(body_span_m(points), 0.3)
    depth = min(max(estimate, 0.1 * span), MAX_START_SPAN * span)
    # World +Z is up and the image's +V is down, so the camera starts a quarter turn
    # about X from the world frame; the translation puts the body's centre on the axis.
    rotation = np.array([np.pi / 2.0, 0.0, 0.0])
    return np.r_[rotation, np.array([0.0, 0.0, depth]) - rodrigues(rotation) @ centre3]


def start_pose_scan(points, uv, intrinsics):
    """Extra starts for a pose fit that came out degenerate: several depths, aimed at the body.

    Each candidate aims the body's centre at the *landmarks'* centre rather than the
    principal point, and is refined a few iterations before scoring. It is a local scan on
    purpose: seeds at hundreds of kilometres reproduce the flat-residual optimum instead of
    escaping it, which is how the 316 km camera is made.
    """
    centre3, centre2 = points.mean(axis=0), uv.mean(axis=0)
    span = max(body_span_m(points), 0.3)
    rotation_vector = np.array([np.pi / 2.0, 0.0, 0.0])
    rotation = rodrigues(rotation_vector)
    fx, fy = float(intrinsics[0, 0]), float(intrinsics[1, 1])
    cx, cy = float(intrinsics[0, 2]), float(intrinsics[1, 2])
    best, best_cost = None, float("inf")
    for multiple in (0.5, 1.0, 2.0, 4.0, 8.0, 16.0):
        depth = span * multiple
        aim = np.array([(centre2[0] - cx) / fx * depth, (centre2[1] - cy) / fy * depth, depth])
        params = refine(points, uv, intrinsics,
                        np.r_[rotation_vector, aim - rotation @ centre3],
                        iterations=25)
        error = offsets(points, uv, intrinsics, params)
        if error is None:
            continue
        cost = float(np.median(np.linalg.norm(error, axis=1)))
        if cost < best_cost:
            best, best_cost = params, cost
    return best


def fit_pose_robust(points, uv, intrinsics):
    """`fit_pose` from the apparent-size start, retried from the scan if that went nowhere.

    The primary path is unchanged so recorded fits reproduce; the scan is only paid for when
    the primary fit lands the camera further than `MAX_START_SPAN` body lengths away, which
    is the signature of a start that never left its basin.
    """
    span = max(body_span_m(points), 0.3)
    params = fit_pose(points, uv, intrinsics, start_pose(points, uv, intrinsics))
    depth = float(np.median((points @ rodrigues(params[:3]).T + params[3:])[:, 2]))
    if 0.0 < depth <= MAX_START_SPAN * span:
        return params
    alternative = start_pose_scan(points, uv, intrinsics)
    if alternative is None:
        return params
    alternative = fit_pose(points, uv, intrinsics, alternative)
    # A camera past the cap is not an estimate, even when its orthographic residual is
    # lower: returning it is how a 316 km fit gets reported. Prefer the aimed scan; if
    # that also ends past the cap, `scaling_verdict` still refuses it downstream.
    return alternative


def offsets(points, uv, intrinsics, params):
    """Per-observation pixel error, or None when the pose puts the body behind the lens."""
    projected = project(points, intrinsics, params[:3], params[3:])
    if projected is None:
        return None
    return projected - uv


def refine(points, uv, intrinsics, start, iterations=80):
    """Levenberg-Marquardt over the six pose parameters, with the intrinsics held fixed.

    The Jacobian is numeric: six parameters, and one projection per perturbation, is less
    code than deriving and maintaining the analytic chain for a rotation vector, and the
    fit converged to the same place either way (checked by comparing every reported
    residual before and after this function was simplified).
    """
    step_size = 1e-6
    params = np.array(start, float)
    error = offsets(points, uv, intrinsics, params)
    if error is None:
        return params
    residual = error.ravel()
    cost = float(residual @ residual)
    damping = 1e-3
    for _ in range(iterations):
        jacobian = np.empty((len(residual), 6))
        for column in range(6):
            step = np.zeros(6)
            step[column] = step_size
            plus = offsets(points, uv, intrinsics, params + step)
            minus = offsets(points, uv, intrinsics, params - step)
            if plus is None or minus is None:
                return params
            jacobian[:, column] = ((plus - minus) / (2.0 * step[column])).ravel()
        normal = jacobian.T @ jacobian + damping * np.eye(6)
        try:
            delta = np.linalg.solve(normal, -(jacobian.T @ residual))
        except np.linalg.LinAlgError:
            return params
        trial = params + delta
        moved = offsets(points, uv, intrinsics, trial)
        if moved is None:
            damping *= 10.0
            continue
        moved_residual = moved.ravel()
        moved_cost = float(moved_residual @ moved_residual)
        if moved_cost < cost:
            params, residual, cost = trial, moved_residual, moved_cost
            damping = max(damping * 0.3, 1e-9)
            if np.linalg.norm(delta) < 1e-10:
                break
        else:
            damping *= 10.0
            if damping > 1e9:
                break
    return params


def fit_pose(points, uv, intrinsics, start, rounds=3):
    """Robust pose fit: trim past 3x the median error and refit, as the gate's fit does."""
    keep = np.ones(len(points), dtype=bool)
    params = np.array(start, float)
    for _ in range(rounds):
        params = refine(points[keep], uv[keep], intrinsics, params)
        error = offsets(points, uv, intrinsics, params)
        if error is None:
            break
        distance = np.linalg.norm(error, axis=1)
        keep = distance <= 3.0 * max(float(np.median(distance)), 1.0)
        if keep.sum() < max(12, 0.3 * len(points)):
            keep[:] = True
            break
    return params


def score(points, uv, intrinsics, params):
    """(median px, p90 px) of the reprojection under one fixed pose."""
    error = offsets(points, uv, intrinsics, params)
    if error is None:
        return float("inf"), float("inf")
    distance = np.linalg.norm(error, axis=1)
    return float(np.median(distance)), float(np.percentile(distance, 90))


# ------------------------------------------------------------------------- scaling

def scaled(points, roots, scale):
    """Bone lengths x scale, each frame about its own root: the trajectory is untouched."""
    return roots + scale * (points - roots)


def solve_scale(measure, low, high, cells=15, tolerance=1e-5):
    """Grid to bracket, then golden section inside the best cell (the curve need not be convex)."""
    grid = np.linspace(low, high, cells)
    values = [measure(s) for s in grid]
    best = int(np.argmin(values))
    if best == 0 or best == len(grid) - 1:
        return float(grid[best]), grid, values
    a, b = float(grid[best - 1]), float(grid[best + 1])
    ratio = (np.sqrt(5.0) - 1.0) / 2.0
    c, d = b - ratio * (b - a), a + ratio * (b - a)
    fc, fd = measure(c), measure(d)
    while b - a > tolerance:                # golden section contracts by 0.618 each pass
        if fc < fd:
            b, d, fd = d, c, fc
            c = b - ratio * (b - a)
            fc = measure(c)
        else:
            a, c, fc = c, d, fd
            d = a + ratio * (b - a)
            fd = measure(d)
    return float((a + b) / 2.0), grid, values


def anchor_bvh(path: Path, mode: str) -> dict:
    """Put the scaled take's planted feet on Y=0, in place.

    `scale_bvh_offsets` shrinks the limb offsets about the root, so a foot below the root
    rises by `(1 - scale) * root_height`; on the clip001 takes that is centimetres of
    float. The anchor is the same contact-aware stage as `tools/floor_anchor.py`: planted
    frames (within 5 cm of the take's own lowest foot) go to +1 mm, and the flight between
    them keeps its arc with the correction interpolated. A literal `all` every-frame
    anchor is available for comparison, but it drags the body through the kick.
    """
    _, toe_y, _, _, units = foot_heights(path)
    if toe_y is None:
        raise SystemExit("%s has no foot or toe joint, so it has no floor to sit on" % path.name)
    toe_y = np.asarray(toe_y, dtype=float)
    offsets_m, planted = anchor_offsets(toe_y, mode)
    unit = 100.0 if units == "cm" else 1.0
    offsets = np.zeros((len(toe_y), 3))
    offsets[:, 1] = offsets_m * unit
    written = rewrite_bvh(path, path, offsets)
    _, anchored, _, _, units_after = foot_heights(path)
    anchored = np.asarray(anchored, dtype=float)
    step = float(np.abs(np.diff(anchored)).max()) if len(anchored) > 1 else 0.0
    return {
        "mode": mode,
        "frames": int(len(toe_y)),
        "planted_frames": int(planted.sum()),
        "units": units,
        "before": {"min_m": round(float(toe_y.min()), 4),
                   "max_m": round(float(toe_y.max()), 4)},
        "after": {"min_m": round(float(anchored.min()), 4),
                  "max_m": round(float(anchored.max()), 4),
                  "planted_max_m": round(float(anchored[planted].max()), 4),
                  "step_max_m": round(step, 4)},
        "offset_m": {"mean": round(float(np.abs(offsets_m).mean()), 4),
                     "max": round(float(np.abs(offsets_m).max()), 4),
                     "step_max_m": round(float(np.abs(np.diff(offsets_m)).max()), 4)
                     if len(offsets_m) > 1 else 0.0},
        "root_rewrite": written,
        "units_after": units_after,
    }


def scale_bvh_offsets(path_in: Path, path_out: Path, scale: float) -> dict:
    """Every OFFSET but the root's multiplied by `scale`; channels and rotations untouched."""
    text = path_in.read_text()
    if "MOTION" not in text:
        raise SystemExit("%s has no MOTION block" % path_in.name)
    head, body = text.split("MOTION", 1)
    lines = head.splitlines(keepends=True)
    on_root, changed = False, 0
    for index, line in enumerate(lines):
        parts = line.split()
        if not parts:
            continue
        first = parts[0].upper()
        if first in ("ROOT", "JOINT"):
            on_root = first == "ROOT"
            continue
        if first != "OFFSET" or on_root:
            continue
        tokens = []
        for token in parts[1:4]:
            digits = len(token.split(".")[1]) if "." in token else 6
            tokens.append(("%." + str(digits) + "f") % (float(token) * scale))
        ending = line[len(line.rstrip("\r\n")):]
        lines[index] = " ".join([parts[0]] + tokens) + ending
        changed += 1
    path_out.parent.mkdir(parents=True, exist_ok=True)
    path_out.write_text("".join(lines) + "MOTION" + body)
    return {"offsets_scaled": changed, "scale": scale}


# ---------------------------------------------------------------------------- main

def choose_person(rig_frames, index, pose, fps):
    """The person G10 would score: the one whose affine reprojection fraction is lowest."""
    candidates, (width, height) = landmark_rows(rig_frames, index, pose, fps)
    best = None
    for candidate in candidates:
        frames, joints, uv = as_arrays(candidate)
        result = evaluate(rig_frames, frames, joints, uv, candidate["body"])
        if best is None or result["median_fraction"] < best[0]:
            best = (result["median_fraction"], candidate, frames, joints, uv)
    if best is None:
        raise SystemExit("no tracked person overlaps the take")
    return best[1:]


def body_span_m(points) -> float:
    """Longest side of the joint cloud's box, in metres: how big the body is, as fitted."""
    return float(np.linalg.norm(points.max(axis=0) - points.min(axis=0)))


def scaling_verdict(distance, span, best, low, high, tolerance=1e-3):
    """Why this take cannot be scaled, or None when the fit is a usable estimate.

    Two outcomes are not estimates and must not be written as one:

    * **The camera leaves the room.** Anything past 100 body lengths is not a framing of a
      performer under this K. `start_pose` initialises depth from the apparent-size relation
      `fx * spread3 / spread2`, and Levenberg-Marquardt's gradient in depth falls off as
      ~1/z^2, so a take whose joint cloud is in the wrong unit (centimetres read as metres,
      a re-export at 100x, a BVH whose root carries a six-figure offset) starts hundreds of
      kilometres away and stays there. At that distance the projection is orthographic: the
      residual is flat in scale and every "best" is the search boundary.
    * **The optimum is on the edge of the search.** A monotone residual means the take does
      not constrain its own scale between `low` and `high`, so there is nothing to report.
    """
    if span > 0 and distance > 100.0 * span:
        return ("camera %.3g m from a body %.2f m across (%.0fx its own size): the pose fit "
                "is stuck at the depth its apparent-size start implies, not fitted"
                % (distance, span, distance / span))
    if best <= low + tolerance or best >= high - tolerance:
        return ("best scale %.4f lies on the %.2f..%.2f search boundary: the residual is "
                "monotone over the range, so this take gives no interior scale to report"
                % (best, low, high))
    return None


def scale_curve(measure, low, high, samples=601):
    """The residual as a function of scale, evaluated once for every band read off it."""
    scales = np.linspace(low, high, samples)
    return scales, np.array([measure(float(s)) for s in scales])


def flat_band(curve, best_median, delta=FLAT_PX):
    """The scales whose residual is within `delta` of the best: the interval that is identified.

    The argmin of this bowl is deterministic (golden section from a fixed grid, five runs give
    the same value to seven decimals) but it is not *meaningful* to the third decimal: the
    level crossing is a property of the curve at a fixed tolerance, the minimum is a property
    of float rounding inside it.
    """
    scales, values = curve
    inside = scales[np.isfinite(values) & (values - best_median <= delta)]
    return (float(inside[0]), float(inside[-1])) if inside.size else None


def identification_verdict(band, tolerance=MAX_FLAT_WIDTH):
    """None when the band pins a usable scale, else why it does not.

    A band wider than the tolerance is the scale-stage form of the camera-verdict cases: the
    take constrains body size only to a range, so writing any single scale inside it would be
    reporting a measurement that was never made.
    """
    if band is None:
        return ("no scale in the search keeps the residual within %.2f px of the best"
                % FLAT_PX)
    width = band[1] - band[0]
    if width > tolerance:
        return ("the residual is flat to %.2f px over %.3f-%.3f, %.0f%% of scale: this take "
                "identifies body size only to that interval"
                % (FLAT_PX, band[0], band[1], 100.0 * width / ((band[0] + band[1]) / 2.0)))
    return None


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--fbx", required=True, type=Path, help="the take's FBX (joint positions)")
    ap.add_argument("--tracking", required=True, type=Path,
                    help="tracking.npz, for the tracker's K")
    ap.add_argument("--pose", required=True, type=Path, help="MediaPipe landmarks")
    ap.add_argument("--bvh", type=Path, default=None,
                    help="the take's BVH, to write a scaled copy")
    ap.add_argument("--out-bvh", type=Path, default=None)
    ap.add_argument("--label", default="")
    ap.add_argument("--fps", type=float, default=30.0)
    ap.add_argument("--scale-grid", default="0.90,0.94,0.97,1.00,1.03,1.06,1.10")
    ap.add_argument("--search", default="0.85,1.15", help="low,high of the scale search")
    ap.add_argument("--apply-scale", type=float, default=None,
                    help="scale to write into the BVH; default is the camera-fixed solve. "
                         "The free-pose optimum is the less biased estimate, since a camera "
                         "fitted at s=1 already absorbed part of the size error")
    ap.add_argument("--anchor", choices=("none", "contact", "all"), default="contact",
                    help="after writing the scaled BVH, put planted feet on Y=0 (contact, "
                         "default), subtract the lowest foot on every frame (all, for "
                         "comparison only), or leave the scaled BVH floating (none)")
    ap.add_argument("--json", type=Path, default=None)
    args = ap.parse_args()

    bones, rig_frames = rig_positions(args.fbx.resolve(), args.fps)
    index = {name: i for i, name in enumerate(bones)}
    missing = sorted(name for name in BODY_JOINTS if name not in index)
    if missing:
        raise SystemExit("%s has no %s" % (args.fbx.name, ", ".join(missing)))
    intrinsics = np.load(args.tracking, allow_pickle=False)["K"].astype(float)
    pose = json.loads(args.pose.read_text())
    candidate, frames, joints, uv = choose_person(rig_frames, index, pose, args.fps)
    # A landmark cloud that barely moves on screen carries no scale: every camera that puts
    # the body at one point fits it equally, which is how a fit ends up hundreds of
    # kilometres away with a flat residual. Say so instead of fitting one.
    spread2 = float(np.linalg.norm(uv - uv.mean(axis=0), axis=1).mean())
    if spread2 < MIN_UV_SPREAD_PX:
        raise SystemExit("%s: track %s gives %d landmarks spread over %.2f px, below the "
                         "%.0f px a body has to span for a camera (and a scale) to be "
                         "identified - check that the pose sidecar is the one for this clip"
                         % (args.fbx.name, candidate["track"], len(uv), spread2,
                            MIN_UV_SPREAD_PX))

    points = rig_frames[frames, joints]
    roots = rig_frames[frames, index["Hips"]]
    worker_height = np.array([candidate["body"].get(f, np.nan) for f in frames], dtype=float)

    # One pinhole pose for the take, then hold the intrinsics fixed for good.
    fixed = fit_pose_robust(points, uv, intrinsics)
    median_one, p90_one = score(points, uv, intrinsics, fixed)
    if not np.isfinite(median_one):
        raise SystemExit("the pinhole fit put the body behind the lens; K and the take "
                         "are probably not in the same frame")

    def measure(scale, params=None):
        return score(scaled(points, roots, scale), uv, intrinsics,
                     fixed if params is None else params)[0]

    low, high = (float(v) for v in args.search.split(","))
    best_scale, grid, values = solve_scale(measure, low, high)
    best_median, best_p90 = score(scaled(points, roots, best_scale), uv, intrinsics, fixed)

    # The same sweep with the camera refit at every scale: what survives a free pose.
    refit_rows = []
    for scale in [float(v) for v in args.scale_grid.split(",") if v.strip()]:
        moved = scaled(points, roots, scale)
        params = fit_pose(moved, uv, intrinsics, fixed)
        median, p90 = score(moved, uv, intrinsics, params)
        refit_rows.append({"scale": scale, "median_px": round(median, 2),
                           "p90_px": round(p90, 2),
                           # If the free pose pays for a bigger body by backing off, this is
                           # where the scale/depth trade shows up as a number.
                           "depth_m": round(float(np.median(
                               (moved @ rodrigues(params[:3]).T + params[3:])[:, 2])), 3)})
    free_median = min(row["median_px"] for row in refit_rows)
    free_scale = min(refit_rows, key=lambda row: row["median_px"])["scale"]
    free_within_1px = (round(min(row["scale"] for row in refit_rows
                                 if row["median_px"] <= free_median + 1.0), 3),
                       round(max(row["scale"] for row in refit_rows
                                 if row["median_px"] <= free_median + 1.0), 3))

    # How far the scale can move before the residual is a tenth of a pixel worse, and one, and
    # five. The tenth is the fit's own uncertainty: the written scale must sit inside it.
    curve = scale_curve(measure, low, high)

    def crossing(delta):
        found = flat_band(curve, best_median, delta)
        return (round(found[0], 3), round(found[1], 3)) if found else None

    band = flat_band(curve, best_median)
    band_width = None if band is None else round(band[1] - band[0], 4)

    camera = project(points, intrinsics, fixed[:3], fixed[3:])
    depth = (points @ rodrigues(fixed[:3]).T + fixed[3:])[:, 2]

    # The body as the solve sees it, to say what the scale means in metres. Both figures
    # are joint-to-joint spans: the Head joint sits below the crown and the toe joint above
    # the sole, so neither is a floor-to-crown stature. `head_to_toe_m` is what this report
    # used to call "stature" - 0.2 m shorter than the SMPL figure the handoff quotes for
    # the same body, which read as a contradiction. `head_over_lowest_foot_m` is the
    # quantity `tools/verify_motion_heights.py` scores takes with (Head joint above the
    # lowest foot), so that is the one comparable to the project's other height readings.
    # Both figures are spans of the rig, so scaling by s multiplies them: take the medians
    # once and multiply, rather than re-measuring the same take at every scale.
    head, toe = index["Head"], index["LeftToeBase"]
    up = up_axis(bones, rig_frames)
    # BODY_JOINTS was checked above, so every FOOT_JOINTS name is present.
    ground = np.min(rig_frames[:, [index[name] for name in FOOT_JOINTS], up], axis=1)
    to_toe = float(np.median(np.linalg.norm(rig_frames[:, head] - rig_frames[:, toe], axis=1)))
    over_foot = float(np.median(rig_frames[:, head, up] - ground))
    report = {
        "label": args.label or args.fbx.stem,
        "fbx": str(args.fbx), "tracking": str(args.tracking), "pose": str(args.pose),
        # The invocation values a rerun needs that the result fields do not carry; the
        # output path is `written.bvh`, not repeated here.
        "params": {"fps": args.fps, "scale_grid": args.scale_grid, "search": args.search,
                   "apply_scale": args.apply_scale},
        "frames": int(len(rig_frames)), "person": candidate["track"],
        "intrinsics": {"fx": round(float(intrinsics[0, 0]), 2),
                       "fy": round(float(intrinsics[1, 1]), 2),
                       "cx": round(float(intrinsics[0, 2]), 2),
                       "cy": round(float(intrinsics[1, 2]), 2)},
        "camera": {"rotation_vector": [round(float(v), 5) for v in fixed[:3]],
                   "translation_m": [round(float(v), 4) for v in fixed[3:]],
                   "median_px_at_scale_1": round(median_one, 2),
                   "p90_px_at_scale_1": round(p90_one, 2),
                   "depth_m": {"min": round(float(depth.min()), 3),
                               "median": round(float(np.median(depth)), 3),
                               "max": round(float(depth.max()), 3)}},
        "scale_solve": {
            "best": round(best_scale, 4),
            "median_px": round(best_median, 2), "p90_px": round(best_p90, 2),
            "gain_px": round(median_one - best_median, 2),
            "flat_band_0.1px": None if band is None else [round(band[0], 3), round(band[1], 3)],
            "flat_width": band_width,
            "within_1px": crossing(1.0), "within_5px": crossing(5.0),
            "body_m": {"at_scale_1": {"head_to_toe_m": round(to_toe, 4),
                                      "head_over_lowest_foot_m": round(over_foot, 4)},
                       "at_best": {"head_to_toe_m": round(to_toe * best_scale, 4),
                                   "head_over_lowest_foot_m": round(over_foot * best_scale, 4)}},
            "fixed_camera_curve": [{"scale": round(float(s), 3), "median_px": round(float(v), 2)}
                                   for s, v in zip(grid, values)],
        },
        "camera_refit": {"best_scale": free_scale, "median_px": free_median,
                         "within_1px": free_within_1px, "rows": refit_rows,
                         "note": "a free pose takes back most of the slope; the part it "
                                 "cannot is what identifies the scale"},
        "projected_median_px": round(float(np.median(
            np.linalg.norm(camera - uv, axis=1))), 2),
        "height_fraction": {"median": round(float(np.median(
            np.linalg.norm(camera - uv, axis=1) / worker_height)), 4)},
    }
    # A fit that is not an estimate is reported as such: no BVH is written and the exit
    # code says so, because a scaled take built from a 316 km camera is worse than none.
    span = body_span_m(points)
    verdict = scaling_verdict(float(np.median(depth)), span, best_scale, low, high)
    if verdict is None:
        verdict = identification_verdict(band)
    if verdict:
        report["degenerate"] = verdict
        report["written"] = None
        if args.json:
            args.json.parent.mkdir(parents=True, exist_ok=True)
            args.json.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
            print("  report: %s" % args.json)
        print("%s: %d frames, pinhole median %.1f px, best scale %.3f at %.0f..%.0f, "
              "camera %.3g m from a %.2f m body"
              % (report["label"], report["frames"], median_one, best_scale, low, high,
                 float(np.median(depth)), span))
        print("  CANNOT SCALE: %s" % verdict)
        return 2

    # Three decimals, not seventeen: anything finer is inside the flat band, so the bytes would
    # record float noise rather than a measurement. An explicit --apply-scale is used as given.
    applied_scale = (round(best_scale, SCALE_WRITE_DIGITS) if args.apply_scale is None
                     else args.apply_scale)
    if args.bvh and args.out_bvh:
        report["written"] = scale_bvh_offsets(args.bvh, args.out_bvh, applied_scale)
        report["written"]["bvh"] = str(args.out_bvh)
        if args.anchor != "none":
            report["written"]["anchor"] = anchor_bvh(args.out_bvh, args.anchor)

    print("%s: %d frames, K fx %.1f, depth %.2f-%.2f m, pinhole median %.1f px "
          "(G10's affine: %.1f px)"
          % (report["label"], report["frames"], report["intrinsics"]["fx"],
             report["camera"]["depth_m"]["min"], report["camera"]["depth_m"]["max"],
             median_one, round(evaluate(rig_frames, frames, joints, uv,
                                        candidate["body"])["median_px"], 1)))
    print("  camera fixed: %s"
          % ", ".join("%.2f:%.1f" % (s, v) for s, v in zip(grid, values)))
    if band:
        print("  flat to %.2f px over %.3f-%.3f (%.3f of scale, %.1f%% of it): the take "
              "identifies size to that interval, so the written scale is %.3f"
              % (FLAT_PX, band[0], band[1], band[1] - band[0],
                 100.0 * (band[1] - band[0]) / best_scale, applied_scale))
    print("  best scale %.3f -> %.1f px (%.1f px better); within 1 px: %s; within 5 px: %s"
          % (best_scale, best_median, median_one - best_median,
             report["scale_solve"]["within_1px"], report["scale_solve"]["within_5px"]))
    print("  camera refit: %s" % ", ".join(
        "%.2f:%.1f(%.1fm)" % (row["scale"], row["median_px"], row["depth_m"])
        for row in refit_rows))
    print("  free-pose best %.3f -> %.1f px; within 1 px of it: %s"
          % (free_scale, free_median, free_within_1px))
    sizes = report["scale_solve"]["body_m"]
    print("  head-to-toe span %.3f -> %.3f m (Head joint to LeftToeBase, not stature);"
          " head over lowest foot %.3f -> %.3f m"
          % (sizes["at_scale_1"]["head_to_toe_m"], sizes["at_best"]["head_to_toe_m"],
             sizes["at_scale_1"]["head_over_lowest_foot_m"],
             sizes["at_best"]["head_over_lowest_foot_m"]))
    if "written" in report:
        print("  wrote %s (%d offsets x %.3f)"
              % (args.out_bvh, report["written"]["offsets_scaled"], applied_scale))
        anchor = report["written"].get("anchor")
        if anchor:
            print("  floor anchor (%s): %d/%d planted, lowest foot %.4f -> %.4f m,"
                  " %.1f mm mean / %.1f mm max, %.1f mm/frame"
                  % (anchor["mode"], anchor["planted_frames"], anchor["frames"],
                     anchor["before"]["min_m"], anchor["after"]["min_m"],
                     1000 * anchor["offset_m"]["mean"], 1000 * anchor["offset_m"]["max"],
                     1000 * anchor["offset_m"]["step_max_m"]))
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        print("  report: %s" % args.json)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
