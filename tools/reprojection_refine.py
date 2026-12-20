#!/usr/bin/env python3
"""Move a take's body onto the footage's landmarks, frame by frame.

The acceptance gate scores a take by projecting every mapped joint through one affine
camera fitted across the whole clip and comparing it with the MediaPipe landmark of the
same joint (G10). That residual has two parts: how far the whole body sits from the
performer in a given frame, and how well its *shape* matches. This tool removes the
first part and measures what is left, using the gate's own instrument — it imports
`affine_camera`, `BODY_JOINTS` and `VISIBILITY_MIN` from `tools/acceptance_gate.py`
rather than re-deriving a camera of its own.

    .venv-pose/bin/python tools/reprojection_refine.py \
        --bvh  out/stage_runs/refine_flow163/before/flow163_refine.bvh \
        --fbx  out/stage_runs/refine_flow163/before/flow163_refine.fbx \
        --pose out/stage_runs/flow163_pose.json \
        --out  out/stage_runs/refine_flow163/after/flow163_refine.bvh \
        --json out/stage_runs/refine_flow163/refine.json

What is refined
    translation   one 3-vector per frame. Projected through an affine camera, a rigid
                  translation has two visible directions and one that the camera cannot
                  see, so the per-frame step is solved by minimum-norm least squares
                  against the camera fitted to the *unrefined* take: it lands the joints
                  on their landmarks without deliberately moving the body along the view
                  axis. The depth that does move is measured and reported against the
                  0.19 m the silhouette measurement leaves open (r = 0.881,
                  docs/QA_REPORT.md 2026-11-20), so the pass cannot quietly spend it.
    clamp         the step is bounded in two parts, because they mean different things.
                  In the image plane it may slide up to `MAX_SHIFT_M` (0.20 m). Vertically
                  it is a whole-body lift, so it is bounded on that axis alone and by the
                  take's own floor: the cap is the take's toe clearance (how far its lowest
                  foot joint stands above Y=0 at its closest frame) and a frame may only
                  descend by the room it has above that same height. A fixed 1 cm cap was
                  measured first: clip001 ended clearing the floor by 6 mm, 63 % of the
                  only floor it had, and 142 of 163 flow163 frames sat on the cap - the
                  number, not the take, was setting the correction.
    body scale    not refined here. A single uniform scale about one pivot is absorbed
                  exactly by a free camera, so this tool has nothing to say about it; a
                  body whose bone lengths change is scaled about its own root in every
                  frame, and that is `tools/perspective_scale.py`.
    smoothing     one fixed stiffness (`STIFFNESS`), in units of one observation's two
                  image rows. It used to be picked from a five-point sweep; the sweep chose
                  this value on the take whose correction stands, and on the other it found
                  no setting inside its own step budget and fell back to the smoothest --
                  a fallback for a take the pass now declines anyway. The measured sweep,
                  and why 10 is the value on both takes, is in docs/QA_REPORT.md.

Why per frame and not per joint
    The per-frame step is a rigid motion of the whole body, so bone lengths and joint
    angles are untouched: G10's knee-curve and limb-ratio rows cannot improve from this
    pass, and the report says so rather than implying a pose fix. What can move is the
    reprojection median/p90, which is where a constant placement offset - D13's floating
    body, the solver's take-wide offset - shows up.

The output BVH differs from the input only in the root's position channels; every
rotation token is copied verbatim.

When the pass declines to write
    A correction is only worth a take if the instrument can see it. The tool scores the
    fixed-camera residual before and after, gives the gain a frame-level bootstrap
    interval, and measures what the correction costs in root travel. If that interval
    includes zero, the gain is inside the landmark noise and no BVH is written -- on
    flow163 the pass buys 0.71 px (95% CI -1.2 to 2.5 px) for 11.3 mm/frame of extra
    travel, which is not distinguishable from the wander the landmarks already have, while
    on clip001 it buys 6.79 px (95% CI 5.4 to 8.3) for no extra travel at all.
    `--apply-anyway` writes it regardless.
    A decline also removes whatever BVH an earlier run left at `--out`, because that path is
    the tool's own output and a stale take there reads, to the next stage, exactly like one
    this run produced. The printed line and the JSON (`declined`, `stale_output_removed`)
    name the file and its sha256, so a removed take can be traced if it was not expected.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from acceptance_gate import (BODY_JOINTS, BLENDER_JOINTS3D, TRAVEL_MAX_PEAK_SPEED,  # noqa: E402
                             VISIBILITY_MIN, affine_camera, blender_json, foot_heights,
                             parse_bvh, sha256)

STIFFNESS = 10.0          # smoothing weight, in units of one observation's two image rows
MAX_SHIFT_M = 0.20        # 2x the depth headroom the silhouette measurement leaves open


def rig_positions(fbx: Path, fps: float) -> tuple:
    """(bones, joints[frames, bones, 3]) straight from the gate's own Blender script."""
    result, error = blender_json(BLENDER_JOINTS3D, [fbx, fps])
    if result is None:
        raise SystemExit("could not read %s: %s" % (fbx, error))
    if result.get("error"):
        raise SystemExit("%s: %s" % (fbx, result["error"]))
    return result["bones"], np.asarray(result["frames"], dtype=float)


def landmark_rows(rig_frames, index, pose, fps):
    """Every (frame, joint, u, v) the gate would compare, for each tracked person."""
    total = len(rig_frames)
    pose_frames = pose.get("frames") or []
    if not pose_frames:
        raise SystemExit("the pose sidecar holds no frames")
    pose_fps = float(pose.get("fps") or 0.0) or 30.0
    width = float(pose.get("width") or 1280.0)
    height = float(pose.get("height") or 720.0)
    mapping = [min(len(pose_frames) - 1, int(round(f / fps * pose_fps)))
               for f in range(total)]
    people = {}
    for f, s in enumerate(mapping):
        for person in pose_frames[s].get("people") or []:
            people.setdefault(person.get("track"), []).append((f, person))

    candidates = []
    for track, entries in people.items():
        rows, body = [], {}
        for f, person in entries:
            landmarks = person["landmarks"]
            visible = [lm["y"] * height for lm in landmarks
                       if lm.get("visibility", 0.0) >= VISIBILITY_MIN]
            if len(visible) >= 6:
                body[f] = max(visible) - min(visible)
            for name, ids in BODY_JOINTS.items():
                if any(landmarks[i].get("visibility", 0.0) < VISIBILITY_MIN for i in ids):
                    continue
                rows.append((f, index[name],
                             float(np.mean([landmarks[i]["x"] for i in ids]) * width),
                             float(np.mean([landmarks[i]["y"] for i in ids]) * height)))
        # Same sufficiency test as the gate, so the same person is chosen.
        if len(rows) < 60 or len(entries) < 0.15 * total:
            continue
        candidates.append({"track": track, "rows": rows, "body": body,
                           "entries": len(entries)})
    if not candidates:
        raise SystemExit("no tracked person overlaps enough of the take to compare")
    return candidates, (width, height)


def as_arrays(candidate):
    rows = candidate["rows"]
    return (np.array([r[0] for r in rows]), np.array([r[1] for r in rows]),
            np.array([[r[2], r[3]] for r in rows], dtype=float))


def evaluate(points, frames, joints, uv, body):
    """The gate's reprojection residual for a set of 3D joint positions."""
    triples = points[frames, joints]
    params, projected = affine_camera(triples, uv)
    # The gate falls back to the take's median on-screen height for a frame whose
    # landmarks are too sparse to measure one.
    fallback = float(np.median(list(body.values()))) if body else 600.0
    error = np.linalg.norm(projected - uv, axis=1)
    relative = np.array([e / max(body.get(f, fallback), 1.0) for e, f in zip(error, frames)])
    return {"params": np.asarray(params, dtype=float).reshape(2, 4), "error": error,
            "median_px": float(np.median(error)),
            "p90_px": float(np.percentile(error, 90)),
            "median_fraction": float(np.median(relative)),
            "p90_fraction": float(np.percentile(relative, 90))}


def project(rig, frames, joints, camera):
    """The gate's projection of a rig's mapped joints, under one *given* camera."""
    return rig[frames, joints] @ camera[:, :3].T + camera[:, 3]


def solve_shift(points, frames, joints, uv, camera, stiffness, max_shift, vertical,
                lift_up, lift_down):
    """The whole take's per-frame step in one penalised least-squares solve.

        min  sum_f sum_i ||M d_f - r_i||^2  +  k sum_f ||d_f - d_(f+1)||^2

    The first term is the gate's own projection, with `M` the camera fitted to the
    *unrefined* take and held fixed. Holding it fixed matters: refitting it inside the
    loop lets the camera zoom out as the frames slide outward, which buys a smaller
    residual with a correction larger than the error it removes.

    The second term is what makes the answer physical. A placement error is low
    frequency (a take-wide offset, a drift as the performer walks); the landmarks are
    noisy to a few pixels, and an unpenalised per-frame fit turns that noise into root
    jitter and foot slide. k = 0 is the raw frame-independent solve.

    Solved once, not iterated: the projection is affine in the position, so these normal
    equations are the exact minimum. Iterating a smoothed step re-applied the smoother to
    its own output and made the residual worse (30.2 -> 33.8 px measured), which is how
    this ended up as one solve.

    The clamp is applied in two parts, because the two parts mean different things. In the
    image plane a step slides the character across the frame, and `max_shift` is headroom
    the projection can justify. Vertically the same step is a whole-body lift: a centimetre
    of it lowers every foot by a centimetre, and the exported take leaves the standing toe
    1.6 cm above the floor, so a 20 cm vertical cap there is 20 cm of floor gone - measured
    as 3.6 cm of toe through it on clip001 and 4.0 cm on flow163. The vertical component is
    therefore clamped separately, at `lift_up` and `lift_down`, after the take-wide
    translation is removed so the bound applies to the offsets that are actually written.
    `lift_up` is the take's own toe clearance in metres and `lift_down[f]` the room frame f
    has before its foot would drop below the height the take rests at, so neither bound is
    a constant.
    """
    linear, offset = camera[:, :3], camera[:, 3]
    # Only frames that actually carry landmarks are unknowns. A frame with no landmarks
    # has no data term, so it would be an unconstrained direction (and, through the
    # penalty, an amplifier: measured 196 of 274 clip001 frames clamped before this was
    # restricted). Those frames keep the solver's own placement.
    counts = np.array([int((frames == f).sum()) for f in range(len(points))])
    observed = [f for f in range(len(points)) if counts[f] >= 3]
    if not observed:                     # no frame with 3 landmarks: nothing to solve
        return np.zeros((len(points), 3)), 0, 0
    index = {f: i for i, f in enumerate(observed)}
    count_known = len(observed)
    design = np.zeros((3 * count_known, 3 * count_known))
    rhs = np.zeros(3 * count_known)
    for f in observed:
        selected = frames == f
        current = points[f, joints[selected]]
        residual = uv[selected] - (current @ linear.T + offset)
        block = slice(3 * index[f], 3 * index[f] + 3)
        design[block, block] += int(selected.sum()) * (linear.T @ linear)
        rhs[block] += linear.T @ residual.sum(axis=0)
    # The projection cannot see one direction (the view axis), so on its own it leaves
    # depth undetermined. A unit ridge *along that direction only* pins it to zero: the
    # step stays as the solver placed the body in depth, which is the measurement the
    # silhouette test validated. A plain ridge would also bias the visible directions.
    null = np.linalg.svd(linear)[2][-1]
    prior = np.outer(null, null)
    for i in range(count_known):
        design[3 * i:3 * i + 3, 3 * i:3 * i + 3] += prior
    if stiffness > 0 and count_known > 2:
        difference = (np.eye(count_known) - np.eye(count_known, k=1))[:-1]
        # The data term is in px^2 and the step in metres, so a bare lambda is meaningless:
        # it has to be expressed in the same units as the projection, i.e. one unit of
        # stiffness costs as much as one observation's two image rows.
        weight = float(np.mean([counts[f] for f in observed])) * float(np.trace(
            linear.T @ linear)) / 2.0
        design += stiffness * weight * np.kron(difference.T @ difference, np.eye(3))
    solved = np.linalg.solve(design, rhs).reshape(count_known, 3)
    lengths = np.linalg.norm(solved, axis=1)
    clamped = int((lengths > max_shift).sum())
    # Multiplying by 1 is exact, so the in-budget frames take the same path as the rest.
    solved *= np.minimum(1.0, max_shift / np.maximum(lengths, 1e-9))[:, None]
    # A shift applied to every frame alike is a translation of the take, which the
    # fitted camera absorbs and which would move the character off the floor it was
    # placed on. Keep only the frame-varying part, measured over the frames that move.
    solved -= solved.mean(axis=0)
    # Vertical last, on its own axis, so the bound holds for the offsets that get written.
    lift = solved @ vertical
    down = np.asarray(lift_down, dtype=float)[observed]
    bounded = np.clip(lift, -down, lift_up)       # per frame: its own room below, lift_up above
    lifted = int((bounded != lift).sum())
    solved += (bounded - lift)[:, None] * vertical[None, :]
    steps = np.zeros((len(points), 3))
    for f, row in zip(observed, solved):
        steps[f] = row
    return steps, clamped, lifted


def improvement(rig_before, rig_after, frames, joints, uv, camera, resamples=2000,
                seed=11) -> dict:
    """Fixed-camera gain in px, its bootstrap interval, and the decision that interval makes.

    The camera is the one the solve ran under, held fixed, so the gain cannot be bought by
    a refit. The decision is one comparison - the interval's lower bound clears zero - and
    it is returned here rather than recomputed by the caller, because the interval is the
    only thing the decision may read. The resampling unit is the frame: the joints within
    one frame move together and the landmarks are wrong together, so resampling
    observations would report a precision the data does not have.
    """
    before = np.linalg.norm(project(rig_before, frames, joints, camera) - uv, axis=1)
    after = np.linalg.norm(project(rig_after, frames, joints, camera) - uv, axis=1)
    gain = float(np.median(before) - np.median(after))
    unique = np.unique(frames)
    rng = np.random.default_rng(seed)
    draws = []
    for _ in range(resamples):
        mask = np.isin(frames, rng.choice(unique, size=len(unique), replace=True))
        draws.append(float(np.median(before[mask]) - np.median(after[mask])))
    low, high = np.percentile(draws, [2.5, 97.5])
    return {"gain_px": gain, "ci95_px": [float(low), float(high)],
            "frames": int(len(unique)), "resamples": int(resamples),
            # The whole decision, taken from the interval and nothing else.
            "worth_applying": bool(low > 0.0)}


def decision_reason(gain, delta_travel):
    """The sentence the report prints for the interval's decision.

    Shared with the fixture so the declined wording is asserted, not copied. The
    negative-gain case takes the same sentence as a zero-gain one: a gain that does
    not clear zero is inside the noise, whether it is positive or negative.
    """
    if gain["worth_applying"]:
        return ("%.2f px gain, 95%% CI [%.2f, %.2f] clears noise; root travel %+.1f "
                "mm/frame" % (gain["gain_px"], gain["ci95_px"][0],
                              gain["ci95_px"][1], delta_travel))
    return ("%.2f px gain is inside landmark noise (95%% CI [%.2f, %.2f] includes "
            "zero) and costs %+.1f mm/frame of root travel"
            % (gain["gain_px"], gain["ci95_px"][0], gain["ci95_px"][1],
               delta_travel))


def root_travel(rig, hips) -> dict:
    """Per-frame root displacement, the quantity G5 rejects a take on."""
    length = np.linalg.norm(np.diff(rig[:, hips], axis=0), axis=1)
    if not len(length):
        return {"mean_mm": 0.0, "max_mm": 0.0}
    return {"mean_mm": 1000 * float(length.mean()), "max_mm": 1000 * float(length.max())}


def root_to_world(root_rows, hips):
    """Fit world = root @ R + c from the BVH's own root channels.

    A BVH is authored in world axes, but the axis order and signs are the exporter's
    choice (Y-up here, Z-up in some DCCs). Solving the map from the data means this pass
    never has to assume one, and `residual` proves the assumption held.
    """
    design = np.c_[root_rows, np.ones(len(root_rows))]
    params, *_ = np.linalg.lstsq(design, hips, rcond=None)
    residual = float(np.abs(design @ params - hips).max())
    return params[:3], residual


AXES = ("xposition", "yposition", "zposition")


def clear_stale_output(path: Path):
    """Remove a take an earlier run left at `path`; returns what was removed, or None.

    Deleting is the point: the file is the tool's own output path, and a decline that left it
    in place is indistinguishable, to the next stage, from a take this run produced.
    """
    if not path.is_file():
        return None
    record = {"path": str(path), "bytes": int(path.stat().st_size), "sha256": sha256(path)}
    path.unlink()
    return record


def rewrite_bvh(path_in: Path, path_out: Path, offsets: np.ndarray) -> dict:
    """Add a world-space offset per frame to the root's position channels, nothing else."""
    text = path_in.read_text()
    if "MOTION" not in text:
        raise SystemExit("%s has no MOTION block" % path_in.name)
    head, body = text.split("MOTION", 1)
    lines = body.splitlines(keepends=True)

    channels = []
    for line in head.splitlines():
        parts = line.replace('"', " ").split()
        if parts and parts[0].upper() == "CHANNELS":
            channels = [p.lower() for p in parts[2:]]
            break
    # The root's three position channels, in the order the file declares them: the root's
    # world vector is those tokens and the rows below are added to them in that order.
    positions = [i for i, name in enumerate(channels) if name in AXES]
    if len(positions) != 3:
        raise SystemExit("%s has no XYZ position channels on the root" % path_in.name)

    # Skip the Frames/Frame Time header, then one numeric line per frame.
    numeric = [i for i, line in enumerate(lines)
               if line.strip() and line.strip()[0] in "-0123456789."]
    # Channel tokens are whitespace-separated; re-emit one space between them.
    if len(numeric) < len(offsets):
        raise SystemExit("%s declares %d motion lines for %d offsets"
                         % (path_in.name, len(numeric), len(offsets)))
    changed = 0
    for f in range(len(offsets)):
        index = numeric[f]
        line = lines[index]
        ending = line[len(line.rstrip("\r\n")):]
        tokens = line.rstrip("\r\n").split()
        for axis, position in enumerate(positions):
            token = tokens[position]
            digits = len(token.split(".")[1]) if "." in token else 6
            value = float(token) + float(offsets[f, axis])
            if abs(value - float(token)) > 0.0:
                changed += 1
            tokens[position] = ("%." + str(digits) + "f") % value
        lines[index] = " ".join(tokens) + ending
    path_out.parent.mkdir(parents=True, exist_ok=True)
    path_out.write_text("MOTION".join([head, "".join(lines)]))
    return {"channels": channels, "position_columns": positions, "values_changed": changed}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bvh", required=True, type=Path, help="take to refine")
    ap.add_argument("--fbx", required=True, type=Path,
                    help="the same take as FBX, for the gate's joint positions")
    ap.add_argument("--pose", required=True, type=Path, help="MediaPipe landmarks")
    ap.add_argument("--out", required=True, type=Path, help="refined BVH to write")
    ap.add_argument("--json", type=Path, default=None)
    ap.add_argument("--fps", type=float, default=30.0)
    ap.add_argument("--stiffness", type=float, default=STIFFNESS,
                    help="smoothness prior on the per-frame step, in units of one "
                         "observation's two image rows; 0 disables it (default %(default)s)")
    ap.add_argument("--max-shift-m", type=float, default=MAX_SHIFT_M,
                    help="cap on one frame's horizontal step, in the image plane "
                         "(default %(default)s m)")
    ap.add_argument("--max-lift-m", type=float, default=None,
                    help="extra ceiling on the vertical step, in metres; the bound itself "
                         "is derived from the take's own toe clearance (default none)")
    ap.add_argument("--apply-anyway", action="store_true",
                    help="write the BVH even when the gain is inside landmark noise")
    ap.add_argument("--noise-bootstrap", type=int, default=2000,
                    help="frame-level resamples for the gain's interval (default 2000)")
    ap.add_argument("--expected-median", type=float, default=None,
                    help="the G10 median_px already measured for this take, to prove "
                         "this tool reproduces the gate rather than a lookalike")
    args = ap.parse_args()

    bones, rig_frames = rig_positions(args.fbx.resolve(), args.fps)
    index = {name: i for i, name in enumerate(bones)}
    missing = sorted(name for name in BODY_JOINTS if name not in index)
    if missing:
        raise SystemExit("%s has no %s" % (args.fbx.name, ", ".join(missing)))
    pose = json.loads(args.pose.read_text())
    candidates, (width, height) = landmark_rows(rig_frames, index, pose, args.fps)

    scored = []
    for candidate in candidates:
        frames, joints, uv = as_arrays(candidate)
        result = evaluate(rig_frames, frames, joints, uv, candidate["body"])
        scored.append((result["median_fraction"], candidate, frames, joints, uv, result))
    scored.sort(key=lambda item: item[0])
    _, chosen, frames, joints, uv, before = scored[0]
    points = rig_frames.copy()

    # ---- per-frame translation ------------------------------------------------
    # The gate's own camera fit of the unrefined take, held fixed for the solve and for
    # scoring, so neither can buy a residual the footage does not support.
    camera = before["params"]
    # The BVH's own root track gives its axes, and `root_to_world` maps them onto the rig:
    # the mapped +Y is the floor normal the vertical clamp uses. The clearance below needs
    # the joint hierarchy, so G14's reader parses the file a second time.
    bvh = parse_bvh(args.bvh)
    channels = [name.lower() for name in bvh["channels"]]
    axis_positions = [i for i, name in enumerate(channels) if name in AXES]
    root_rows = np.asarray(bvh["rows"])[:, axis_positions]
    mapping, map_residual = root_to_world(root_rows, rig_frames[:, index["Hips"]])
    # A few centimetres of residual is the bone-head convention (the FBX Hips head is not
    # bit-equal to the BVH root joint), not a wrong file: a wrong take is off by metres.
    if map_residual > 0.05:
        raise SystemExit("the BVH root and the FBX hips differ by %.3f m under one linear "
                         "map; is %s the FBX of %s?"
                         % (map_residual, args.fbx.name, args.bvh.name))
    vertical = mapping[1] / np.linalg.norm(mapping[1])
    # The floor is the take's own: its lowest foot joint over the clip is how far a standing
    # toe sits above Y=0. A correction may rise by at most that, and may descend by only the
    # room a frame has above the same height, so it can neither float the take nor press a
    # foot through the floor it already stands on.
    _, toe_y, _, _, _ = foot_heights(args.bvh)
    if toe_y is None:
        raise SystemExit("%s has no foot or toe joint, so the vertical bound this tool "
                         "derives from its floor clearance does not exist" % args.bvh.name)
    clearance = float(toe_y.min())
    if clearance <= 0.002:
        raise SystemExit("%s stands %.4f m from the floor (or through it); there is no "
                         "clearance for a vertical correction to spend"
                         % (args.bvh.name, clearance))
    lift_up = clearance if args.max_lift_m is None else min(args.max_lift_m, clearance)
    down_room = np.minimum(toe_y - clearance, lift_up)   # the min frame has exactly 0
    applied, clamped_total, lifted_total = solve_shift(
        rig_frames, frames, joints, uv, camera, args.stiffness, args.max_shift_m,
        vertical, lift_up, down_room)
    lift = applied @ vertical
    applied_lengths = np.linalg.norm(applied, axis=1)
    points = rig_frames + applied[:, None, :]
    after = evaluate(points, frames, joints, uv, chosen["body"])
    # What the gate will reject the take on, checked here rather than searched for.
    # landmark_rows needs 60 observations at 12 a frame, so the take is never one frame.
    step_max = float(np.linalg.norm(np.diff(applied, axis=0), axis=1).max())
    gate_step = TRAVEL_MAX_PEAK_SPEED / args.fps   # G5's single-interval peak, per frame
    if step_max > gate_step:
        raise SystemExit("the correction moves the root %.3f m in one frame, past the "
                         "%.2f m/frame G5 allows at %.0f fps (%.1f m/s); raise --stiffness"
                         % (step_max, gate_step, args.fps, TRAVEL_MAX_PEAK_SPEED))

    # ---- is the pass worth a take -----------------------------------------------
    # What it buys, under the camera the solve used, with the interval the landmark noise
    # allows; and what it costs in root travel, which G5 judges.
    gain = improvement(rig_frames, points, frames, joints, uv, camera, args.noise_bootstrap)
    hips = index["Hips"]
    travel_before, travel_after = root_travel(rig_frames, hips), root_travel(points, hips)
    worthwhile = gain["worth_applying"]
    delta_travel = travel_after["mean_mm"] - travel_before["mean_mm"]
    reason = decision_reason(gain, delta_travel)
    decision = {
        "fixed_camera_gain_px": round(gain["gain_px"], 2),
        "ci95_px": [round(gain["ci95_px"][0], 2), round(gain["ci95_px"][1], 2)],
        "frames": gain["frames"], "resamples": gain["resamples"],
        "root_travel": {"before_mean_mm": round(travel_before["mean_mm"], 1),
                        "after_mean_mm": round(travel_after["mean_mm"], 1),
                        "delta_mean_mm": round(delta_travel, 1),
                        "before_max_mm": round(travel_before["max_mm"], 1),
                        "after_max_mm": round(travel_after["max_mm"], 1)},
        "worth_applying": worthwhile,
        "reason": reason,
    }
    write = worthwhile or args.apply_anyway
    # A declined pass must not leave a take at --out that this run did not produce: the next
    # stage would read it as if it had. --out is this tool's own output (it is overwritten
    # whenever the pass accepts), so a decline removes whatever is sitting there and records
    # what it removed; nothing downstream can then pick up a take the tool refused to write.
    stale = None if write else clear_stale_output(args.out)

    # ---- put the shift into the BVH -------------------------------------------
    # What matters for the write is the *direction* map, and a rigid translation of the
    # armature carries over exactly whatever that residual is.
    # world = root @ mapping, so a world step becomes a root step through the inverse.
    offsets = applied @ np.linalg.pinv(mapping)
    written = rewrite_bvh(args.bvh, args.out, offsets) if write else None
    # The direction the fitted camera cannot see is the shift's depth component. The solve
    # leaves it at zero by construction (the ridge pins exactly that direction), but what is
    # written is not the solve: the vertical bound is applied along the BVH's own up axis,
    # which is not the camera's null direction, so clamping there is not depth-neutral.
    # Measured on the take this pass accepts: 0.0 m for clip001's unclamped solve, 0.0445 m
    # with the derived vertical bound, 0.0471 m with the old 1 cm cap. flow163 reads
    # 0.0176 m unclamped and 0.0161 m bounded, so the clamp is not the only source there -
    # the figure is measured every run rather than inferred from the solve's property.
    null = np.linalg.svd(camera[:, :3])[2][-1]
    depth_change = float(np.abs(applied @ null).max())

    cross_check = None
    if args.expected_median is not None:
        measured = round(before["median_px"], 1)
        delta = abs(measured - args.expected_median)
        cross_check = {"gate_median_px": args.expected_median, "tool_median_px": measured,
                       "delta_px": round(delta, 2), "reproduced": delta <= 0.2}

    report = {
        "bvh": str(args.bvh), "fbx": str(args.fbx), "pose": str(args.pose),
        "out": str(args.out), "fps": args.fps,
        "person": {"track": chosen["track"], "observations": int(len(frames)),
                   "frames_covered": int(len(chosen["body"])),
                   "rejected_persons": [c["track"] for _, c, *_ in scored[1:]]},
        "landmarks": {"width": width, "height": height},
        "reprojection": {
            "before": {"median_px": round(before["median_px"], 1),
                       "p90_px": round(before["p90_px"], 1),
                       "median_fraction": round(before["median_fraction"], 4),
                       "p90_fraction": round(before["p90_fraction"], 4)},
            "after": {"median_px": round(after["median_px"], 1),
                      "p90_px": round(after["p90_px"], 1),
                      "median_fraction": round(after["median_fraction"], 4),
                      "p90_fraction": round(after["p90_fraction"], 4)},
        },
        "stiffness": args.stiffness,
        "translation": {
            "max_shift_m": args.max_shift_m,
            "vertical_bound": {
                "take_clearance_m": round(clearance, 4),
                "up_m": round(lift_up, 4),
                "frames_with_down_room": int((down_room > 0).sum()),
                "frames": int(len(down_room))},
            "clamped_frame_steps": clamped_total,
            "clamped_vertical_steps": lifted_total,
            "per_frame_m": {"mean": round(float(applied_lengths.mean()), 4),
                            "max": round(float(applied_lengths.max()), 4),
                            "at_frame": int(applied_lengths.argmax()) + 1},
            "vertical_m": {"mean": round(float(lift.mean()), 4),
                           "min": round(float(lift.min()), 4),
                           "max": round(float(lift.max()), 4)},
            "step_max_m": round(step_max, 4),
            "depth_change_m": round(depth_change, 4),
        },
        "decision": decision,
        "bvh_rewrite": written,
        "declined": not write,
        "stale_output_removed": stale,
        "root_map": {"residual_m": round(float(map_residual), 4),
                     "matrix": [[round(float(v), 6) for v in row] for row in mapping]},
        "cross_check": cross_check,
    }
    print(json.dumps(report, indent=2))
    out = args.json or args.out.with_suffix(".json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2) + "\n")
    print("\nvertical bound: take clearance %.4f m (up %.4f m; down room on %d/%d frames)"
          % (clearance, lift_up, int((down_room > 1e-6).sum()), len(down_room)))
    print("\nbefore %.1f px (%.1f%%) -> after %.1f px (%.1f%%); depth moved %.4f m"
          % (report["reprojection"]["before"]["median_px"],
             report["reprojection"]["before"]["median_fraction"] * 100,
             report["reprojection"]["after"]["median_px"],
             report["reprojection"]["after"]["median_fraction"] * 100,
             depth_change))
    if write:
        print("%s: %s; wrote %s" % ("WORTH APPLYING" if worthwhile else "APPLIED ANYWAY",
                                    decision["reason"], args.out))
    else:
        print("NOT WORTH APPLYING: %s; no BVH written (--apply-anyway forces it)"
              % decision["reason"])
        if stale:
            print("  REMOVED %s (sha256 %s, %d bytes): it was left there by an earlier run "
                  "and was NOT produced by this one"
                  % (stale["path"], stale["sha256"][:16], stale["bytes"]))
        else:
            print("  %s does not exist, so nothing downstream can read a stale take"
                  % args.out)
    if cross_check and not cross_check["reproduced"]:
        print("WARNING: the gate measured %.1f px for this take, this tool %.1f px"
              % (cross_check["gate_median_px"], cross_check["tool_median_px"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
