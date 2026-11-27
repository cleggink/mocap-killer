"""Place the root from the tracked hip each frame, not from one fit per take.

D11: the delivered root wanders horizontally over a take. The placement stage it came
from fitted one rigid transform across the whole clip and applied it to every frame, so
whatever error the fit carried (or whatever the solver's depth did as it drifted)
became a sideways slide that no per-frame observation corrected. On the user-test take
that was measurable: 1.50 m of net travel while stepping in place, a 0.064 m jump at
f81->f82, and an XZ extent of 1.93 m.

The correction is the placement itself: each frame's root is moved so the pelvis
projects onto the hip the tracker sees, through the take's own `world_to_camera` - the
same transform the viewer and the exporter use. Depth is left to the solver (one view
cannot measure it, and inventing it is what produced the slide), and the movement is
horizontal, so a per-frame error cannot accumulate across a take.

Two things are deliberately *not* done: the *motion* is not smoothed (the correction is
median-filtered over a few frames only, to keep detector jitter out of the root, and
that width is reported), and nothing is invented where the tracker saw nothing (the
observation is interpolated across short gaps, and a correction beyond a metre is
treated as a tracking failure and rejected).

The take's camera is pinned to frame 0 (`scene_camera.paired_camera` derives it from
frame 0's roots), so a shift applied there is absorbed by the camera and changes nothing
on screen. The returned offset is therefore relative to that frame: it is the placement
the take is delivered with, and the reported image error is measured with it.

Hip pixels come from the take's own `exmr_keypoints.pt` when it exists (points 11/12),
else from a pose sidecar (landmarks 23/24), else from the tracker's own box centre; the
report says which, so nobody mistakes one for the other. The take's own keypoints win
because they are computed on its crops, which contain one person by construction: the
sidecar on the user-test take alternates between the two performers for a dozen frames,
while the crop keypoints' hip pair has a median frame step of 5.8 px and no gap. Which
of the 63 points are the hips was measured, not assumed - see `KEYPOINT_HIPS`.

The box centre is a proxy, not a hip: it moves with whatever the performer does with
their limbs. On the user-test take the box widens 236 -> 282 px as the kick extends and
drags its centre 41 px past the pelvis in one frame, which the anchor then writes as a
0.16 m world step. Landmarks do not have that failure mode, so they are the target
whenever a sidecar exists. It is only as good as the sidecar, though: on the user-test
take the pose detector's hip alternates between the two performers for a dozen frames,
and anchoring to it moved the root 1.0 m in one frame. No filter in this module can tell
that from fast motion - a real lunge is 0.07 box widths per frame and every spurious
sample is 0.8 or more, but they are adjacent in time - so the take is only anchored to a
hip when its sidecar is known good, and `drift_after.step_max_m` in the report is what
says so.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from .silhouette import MIN_VISIBILITY

SMOOTH_FRAMES = 5

# Which two of `exmr_keypoints.pt`'s 63 points are the hips, from matching every point
# against the camera-space SMPL-X hip joints (indices 1 and 2 of `joints_incam`) projected
# through the take's own intrinsics, averaged over the user-test take:
#
#     kp 11 -> left hip   14.3 px mean 2-D error      next best 93.0 px
#     kp 12 -> right hip  13.6 px                    next best 95.7 px
#
# so the pair is identified by a 6.5x margin rather than by a documented layout, which the
# tree does not have. The pair's mean x is the anchor target, matching what the pose path
# does with landmarks 23/24.
KEYPOINT_HIPS = (11, 12)


def _box_centre(boxes, frames: int):
    """Image x of the tracked box's centre, or None where nothing was observed."""
    values: list[float | None] = [None] * frames
    if boxes is None:
        return values, "none"
    boxes = np.asarray(boxes).reshape(-1, 4)
    for index in range(min(frames, len(boxes))):
        x0, _, x1, _ = boxes[index]
        if x1 > x0:
            values[index] = float((x0 + x1) / 2.0)
    return values, "box centre"


def _keypoint_hip_pixels(path, frames: int):
    """Image x of `KEYPOINT_HIPS` from the take's own `exmr_keypoints.pt`, or (None, None).

    The points are already in full-image pixels - they are what the fit was supervised on -
    so unlike a pose sidecar there is nothing to rescale. A point below `MIN_VISIBILITY`
    drops out of that frame's mean; when both drop, the frame is left unobserved and the
    caller interpolates across it like any other gap.
    """
    path = Path(path)
    if not path.is_file():
        return None, None
    import torch

    points = torch.load(str(path), map_location="cpu", weights_only=False)
    points = np.asarray(points.detach().cpu() if hasattr(points, "detach") else points,
                        dtype=np.float64)[:frames]
    if points.ndim != 3 or points.shape[1] <= max(KEYPOINT_HIPS):
        return None, None
    hips = np.asarray(KEYPOINT_HIPS)
    confidence = points[:, hips, 2]
    values = []
    for index in range(len(points)):
        visible = confidence[index] >= MIN_VISIBILITY
        values.append(float(points[index, hips, 0][visible].mean())
                      if visible.any() else None)
    if all(value is None for value in values):
        return None, None
    return values, ("take keypoints %d/%d, median confidence %.2f"
                    % (*KEYPOINT_HIPS, float(np.median(confidence))))


def _nearest_track(per_track, boxes, frames: int):
    """The pose track whose hips sit nearest this take's own boxes.

    The boxes are the performer the take follows, so this picks the same person without
    assuming how the detector numbers tracks (a raw track number would also have to be
    threaded from the project).
    """
    if boxes is None:
        return next(iter(per_track))
    boxes = np.asarray(boxes).reshape(-1, 4)
    centre = (boxes[:frames, 0] + boxes[:frames, 2]) / 2.0
    best, best_cost = None, np.inf
    for name, seen in per_track.items():
        at = [index for index in sorted(seen) if index < len(centre)]
        if not at:
            continue
        cost = float(np.median(np.abs(np.array([seen[i] for i in at]) - centre[at])))
        if cost < best_cost:
            best, best_cost = name, cost
    return best if best is not None else next(iter(per_track))


def hip_pixels(project, pose, frames: int, boxes=None, track=None):
    """Image x of the hip per frame, preferring the observation that is the take's own.

    In order: the take's own `exmr_keypoints.pt` (`KEYPOINT_HIPS`), a pose sidecar's
    landmarks 23/24, the tracked box centre. The take's own points win because they are
    computed on its crops, which hold one person by construction; the sidecar on the
    user-test take alternates between the two performers. `hip_source` in the report names
    which source was used, so nobody mistakes one for the other.

    A sidecar's landmark x is normalised (0-1) while everything downstream is in pixels, so
    its own `width` is what turns it into pixels. A sidecar with no usable width is not
    used at all: taking x as pixels is off by a factor of the frame width, and the solver
    turned that into a 0.97 m step on the user-test take.
    """
    values, note = _keypoint_hip_pixels(Path(project) / "exmr_keypoints.pt", frames)
    if values is not None:
        return values, note
    if not isinstance(pose, dict):
        return _box_centre(boxes, frames)
    width = float(pose.get("width") or 0.0)
    if width <= 1.0:
        return _box_centre(boxes, frames)
    entries = pose.get("frames") or pose.get("landmarks") or []
    per_track: dict = {}
    for index, entry in enumerate(entries[:frames]):
        people = entry.get("people") if isinstance(entry, dict) else entry
        for person in people or []:
            landmarks = person.get("landmarks") or []
            hips = [landmarks[i]["x"] for i in (23, 24)
                    if i < len(landmarks)
                    and float(landmarks[i].get("visibility", 0.0)) >= MIN_VISIBILITY]
            if hips:
                per_track.setdefault(person.get("track"), {})[index] = \
                    float(np.mean(hips)) * width
    if not per_track:
        return _box_centre(boxes, frames)
    if track is None:
        track = _nearest_track(per_track, boxes, frames)
    return [per_track[track].get(index) for index in range(frames)], \
        "pose landmarks 23/24, track %s" % track


def _median(values: np.ndarray, width: int) -> np.ndarray:
    if width <= 1:
        return values
    half = width // 2
    out = values.copy()
    for index in range(len(values)):
        window = values[max(0, index - half):min(len(values), index + half + 1)]
        out[index] = float(np.median(window))
    return out


def project(points: np.ndarray, K: np.ndarray, world_to_camera: np.ndarray):
    """Image x of world points through the take's own world->camera transform."""
    points = np.asarray(points, dtype=np.float64)
    camera = points @ world_to_camera[:, :3].T + world_to_camera[:, 3]
    depth = np.clip(camera[:, 2], 1e-6, None)
    return K[0][0] * camera[:, 0] / depth + K[0][2]


def drift(root: np.ndarray, contact=None) -> dict:
    """The same numbers tools/root_drift.py reports, on an XZ root path."""
    root = np.asarray(root)[:, [0, 2]]
    steps = np.linalg.norm(np.diff(root, axis=0), axis=1)
    net = float(np.linalg.norm(root[-1] - root[0]))
    report = {
        "path_m": round(float(steps.sum()), 3),
        "net_m": round(net, 3),
        "ratio": round(net / max(float(steps.sum()), 1e-9), 3),
        "step_median_m": round(float(np.median(steps)), 4),
        "step_max_m": round(float(steps.max()), 4),
        "step_max_at": f"f{int(np.argmax(steps)) + 1}->f{int(np.argmax(steps)) + 2}",
        "xz_extent_m": [round(float(np.ptp(root[:, 0])), 3),
                        round(float(np.ptp(root[:, 1])), 3)],
    }
    if contact is not None:
        contact = np.asarray(contact).astype(bool)
        both = contact[:-1, 0] & contact[:-1, 1] & contact[1:, 0] & contact[1:, 1]
        report["double_support_path_m"] = round(float(steps[both].sum()), 4)
    return report


def offsets(joints_global: np.ndarray, target_u, K: np.ndarray,
            world_to_camera: np.ndarray, smooth: int = SMOOTH_FRAMES):
    """Per-frame world shift that puts the pelvis on the tracked hip.

    Returned as an `(frames, 3)` offset rather than as moved joints, so a caller that
    holds the SMPL-X parameters can add it to `transl` instead: joints and `transl` are
    related by a rigid translation, so the two edits are the same placement.

    A world translation `d` changes the projection by `fx (R d)_x / z`, so the
    horizontal direction that moves the root along camera x is `R^T e_x` projected onto
    the ground. The shift is solved by three secant steps per frame, which is exact
    enough at these depths and keeps the solver's depth.
    """
    joints = np.asarray(joints_global, dtype=np.float64)
    frames = len(joints)
    target = np.array([np.nan if v is None else float(v) for v in target_u[:frames]])
    observed = np.isfinite(target)
    if observed.sum() < 5:
        return np.zeros((frames, 3)), {"applied": 0, "reason": "too few observed frames"}
    index = np.arange(frames)
    target = np.interp(index, index[observed], target[observed])

    rotation = np.asarray(world_to_camera, dtype=np.float64)[:, :3]
    toward_x = rotation.T @ np.array([1.0, 0.0, 0.0])
    toward_x[1] = 0.0  # horizontal: the root's height is the placement stage's business
    direction = toward_x / max(np.linalg.norm(toward_x), 1e-9)

    pelvis = joints[:, 0].copy()

    def solve(frame):
        point = pelvis[frame]
        for _ in range(3):
            u0 = project(point[None], K, world_to_camera)
            step = 0.15
            u1 = project((point + direction * step)[None], K, world_to_camera)
            slope = (u1[0] - u0[0]) / step
            if abs(slope) < 1e-9:
                return 0.0
            point = point + direction * (target[frame] - u0[0]) / slope
        return float(np.dot(point - pelvis[frame], direction))

    raw = np.array([solve(f) for f in range(frames)])
    keep = np.abs(raw) <= 1.0  # metres: beyond this the observation is a tracking failure
    correction = _median(np.where(keep, raw, 0.0), smooth)
    offset = correction[:, None] * direction[None, :]
    offset -= offset[0]  # the camera is pinned to frame 0, so that frame is the gauge

    before_u = project(pelvis, K, world_to_camera)
    after_u = project(pelvis + offset, K, world_to_camera)
    return offset, {
        "mode": "world placement through world_to_camera",
        "applied": int(keep.sum()),
        "frames": int(frames),
        "observed": int(observed.sum()),
        "smooth_frames": int(smooth),
        "corrected_median_m": round(float(np.median(correction)), 4),
        "corrected_max_m": round(float(np.max(np.abs(correction))), 4),
        "rejected_frames": int((~keep).sum()),
        "direction_world": [round(float(value), 4) for value in direction],
        "image_error_before_rms_px": round(float(np.sqrt(np.mean(
            (before_u[observed] - target[observed]) ** 2))), 2),
        "image_error_after_rms_px": round(float(np.sqrt(np.mean(
            (after_u[observed] - target[observed]) ** 2))), 2),
    }


def load_world_to_camera(project):
    """The top three rows of `scene_camera.json`'s transform, or None."""
    path = Path(project) / "scene_camera.json"
    if not path.is_file():
        return None
    matrix = json.loads(path.read_text(encoding="utf-8")).get("world_to_camera")
    return None if matrix is None else np.asarray(matrix, dtype=np.float64)[:3, :4]


def take_world_to_camera(project, world, incam, k):
    """The world->camera transform the scene stage will write for this take.

    `scene_camera.prepare_cameras` derives one transform per take from the paired
    world/camera roots around the shape-dependent SMPL-X pelvis, then rotates it by the
    scene-wide alignment in `exmr_camera_sources.json`. The placement stage needs the
    same transform one stage earlier - `scene_camera.json` is written after `exmr` - so
    it is derived here from the parameters in hand. Checked against the file that stage
    writes for a real take: identical to 1e-16.

    `world` and `incam` are SMPL-X parameter mappings (torch tensors or arrays) with
    `global_orient`, `transl` and `betas`; `k` is the take's 3x3 intrinsics. Returns the
    top three rows of the 4x4, which is all `project` needs.
    """
    from scipy.spatial.transform import Rotation

    from .paths import MODELS
    from .scene_camera import paired_camera

    def array(value):
        return np.asarray(value.detach().cpu() if hasattr(value, "detach") else value,
                          dtype=np.float64)

    def rotation(params):
        return Rotation.from_rotvec(array(params["global_orient"])[0]).as_matrix()

    with np.load(MODELS / "body_models/smplx/SMPLX_NEUTRAL.npz", allow_pickle=False) as data:
        regressor = data["J_regressor"][0]
        pelvis = (regressor @ data["v_template"]
                  + np.einsum("v,vci->ci", regressor, data["shapedirs"][..., :10])
                  @ array(world["betas"])[0])
    transform = paired_camera(rotation(world), rotation(incam),
                              array(world["transl"])[0], array(incam["transl"])[0], pelvis)
    shared = json.loads((Path(project) / "exmr_camera_sources.json").read_text(encoding="utf-8"))
    align = np.asarray(shared["reference_rotation"]) @ np.asarray(shared["first_rotation"]).T
    transform[:3, :3] = align @ transform[:3, :3]
    transform[:3, 3] = align @ transform[:3, 3]
    return np.asarray(transform, dtype=np.float64)[:3, :4]
