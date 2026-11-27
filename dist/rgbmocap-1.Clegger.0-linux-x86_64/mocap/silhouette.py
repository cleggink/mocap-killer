"""Crop boxes built from the performer's silhouette, not from the detector box.

The detector hands the estimators a box around the *torso it recognised*, and both
ExMR and FlowHMR enlarge whatever box they are given by 1.25 and cut to it. When the
performer crouches or kicks, the tracked box stays on the torso and the shank leaves
the model's input: on the `flow163` take the delivered crop covers 54-73% of the
performer's height and, at the strike frame, misses the knee by 2 px, the ankle by
110 px and the toe by 151 px (`docs/FLEXION_DIAGNOSIS.md`).

A silhouette is the honest crop. Two sources are accepted, in this order:

* masks — one image per frame (or one per track), white where the person is;
* landmarks — a pose sidecar's per-track joint positions, which bound the same body.

The returned box is the silhouette's bounding box with a small pad. The 1.25 that the
estimators apply is *not* pre-applied here: this returns the box the performance
occupies, so the model's own padding lands outside it.

Nothing here guesses. A frame with neither a mask nor a landmark for the track keeps
the detector box it came with, and `fit_boxes` reports how many frames that was, so a
take can say whether its crop was actually rebuilt.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

import numpy as np

# 5 % of the silhouette box, then the estimators enlarge by 1.25. Measuring
# containment on the re-solved take showed 0.02 still keeps every leg landmark
# inside that rectangle (12.9 px margin), so this is tunable by environment
# while the default stays at the value the delivered take was cut with.
DEFAULT_PAD = float(os.environ.get("RGB_MOCAP_CROP_PAD", "0.05"))
MIN_VISIBILITY = 0.30
# A mask covering less than this fraction of the frame is not a person.
MIN_MASK_AREA = 0.004
# `pose_extract.py --masks` names its files `fNNNN_pP.png`.
FRAME_NUMBER = re.compile(r"f(\d+)")


def mask_box(mask: np.ndarray):
    """Bounding box [x0, y0, x1, y1] of the mask's foreground, or None."""
    if mask is None or mask.size == 0:
        return None
    if mask.ndim == 3:
        mask = mask.max(axis=2)
    foreground = mask > 0
    if foreground.sum() < MIN_MASK_AREA * mask.size:
        return None
    rows = np.flatnonzero(foreground.any(axis=1))
    cols = np.flatnonzero(foreground.any(axis=0))
    return [float(cols[0]), float(rows[0]), float(cols[-1] + 1), float(rows[-1] + 1)]


def landmark_box(landmarks, width: float, height: float):
    """Bounding box of the visible landmarks, or None."""
    points = []
    for landmark in landmarks or []:
        if float(landmark.get("visibility", 1.0)) < MIN_VISIBILITY:
            continue
        points.append((float(landmark["x"]) * width, float(landmark["y"]) * height))
    if len(points) < 4:
        return None
    xs, ys = zip(*points)
    return [min(xs), min(ys), max(xs), max(ys)]


def padded(box, pad: float, width: float, height: float):
    """Pad a box by `pad` of its own size, clipped to the frame."""
    x0, y0, x1, y1 = box
    grow_x = (x1 - x0) * pad
    grow_y = (y1 - y0) * pad
    return [max(0.0, x0 - grow_x), max(0.0, y0 - grow_y),
            min(float(width), x1 + grow_x), min(float(height), y1 + grow_y)]


def fit_boxes(boxes, sources, width: float, height: float, pad: float = DEFAULT_PAD):
    """Replace each detector box with the silhouette box where a source exists.

    `boxes` is (frames, 4) in xyxy pixels; `sources[i]` is either an [x0,y0,x1,y1]
    silhouette extent or None. Returns (new_boxes, report).
    """
    boxes = np.asarray(boxes, dtype=np.float32).reshape(-1, 4).copy()
    used, kept, growth = 0, 0, []
    for index, source in enumerate(sources):
        if source is None:
            kept += 1
            continue
        target = padded([float(v) for v in source], pad, width, height)
        if target[2] - target[0] < 8 or target[3] - target[1] < 8:
            kept += 1
            continue
        before = float((boxes[index][2] - boxes[index][0])
                       * (boxes[index][3] - boxes[index][1]))
        after = (target[2] - target[0]) * (target[3] - target[1])
        boxes[index] = np.array(target, dtype=np.float32)
        used += 1
        if before > 0:
            growth.append(after / before)
    report = {
        "frames": int(len(boxes)),
        "rebuilt": used,
        "kept_detector_box": kept,
        "pad": pad,
        "median_area_growth": round(float(np.median(growth)), 3) if growth else None,
        "frame_size": [int(width), int(height)],
    }
    return boxes, report


def sources_from_masks(masks, frames: int, track=None):
    """One silhouette extent per frame from a directory of mask images.

    `pose_extract.py --masks` writes `fNNNN_pP.png`: the frame number is in the name and
    the person is the suffix, so a track selects its own masks and each mask is read at
    its own frame - never positionally, which would pair a mask with the wrong frame
    whenever a track starts late. A frame with no file for the track keeps its detector
    box, and a directory holding several people without a `track` is refused: each of
    those would silently crop someone else.
    """
    import cv2

    by_frame: dict[int, list[Path]] = {}
    for path in Path(masks).glob("*.png"):
        if track is not None and not path.stem.endswith(f"_p{track}"):
            continue
        found = FRAME_NUMBER.search(path.stem)
        if found is not None:
            by_frame.setdefault(int(found.group(1)), []).append(path)
    if track is None and any(len(paths) > 1 for paths in by_frame.values()):
        return [None] * frames
    return [mask_box(cv2.imread(str(by_frame[index][0]), cv2.IMREAD_GRAYSCALE))
            if index in by_frame else None for index in range(frames)]


def sources_from_pose(pose, frames: int, track, width: float, height: float):
    """One silhouette extent per frame from a pose sidecar's landmarks."""
    # Pose sidecars in this repository are written either as {"frames": [...]} or as
    # the frame list itself; accept both.
    people = pose if isinstance(pose, list) else (pose.get("frames") or pose.get("people") or [])
    result = []
    for index in range(frames):
        entry = people[index] if index < len(people) else None
        candidates = entry.get("people") if isinstance(entry, dict) else entry
        person = next((c for c in candidates or []
                       if track is None or c.get("track") == track), None)
        result.append(None if person is None else
                      landmark_box(person.get("landmarks"), width, height))
    return result


def find_source(project):
    """Where this project's silhouette comes from, or None when it has none."""
    project = Path(project)
    for name in ("masks", "silhouette_masks"):
        candidate = project / name
        if candidate.is_dir() and any(candidate.glob("*.png")):
            return ("masks", candidate)
    pose = project / "pose.json"
    if pose.is_file():
        return ("pose", pose)
    return None


def source_identity(project):
    """Stat of this project's silhouette source, for stage receipts.

    A stage that cuts its crop from the silhouette must not be reused when the
    silhouette changes, and without this the crop is invisible to the cached
    identity (the source is not one of the files a stage lists as an input).
    """
    found = find_source(project)
    if found is None:
        return "detector box"
    kind, path = found
    if kind == "masks":
        masks = sorted(Path(path).glob("*.png"))
        return {"kind": kind, "count": len(masks),
                "bytes": sum(p.stat().st_size for p in masks),
                "newest_ns": max(p.stat().st_mtime_ns for p in masks)}
    state = Path(path).stat()
    return {"kind": kind, "bytes": state.st_size, "mtime_ns": state.st_mtime_ns}


def project_boxes(project, track=None, pad: float = DEFAULT_PAD):
    """Boxes for a take: silhouette-derived when the project has a source.

    Reads `tracking.npz`, rebuilds every box the silhouette covers, and writes the
    report to `silhouette_crop.json` beside it so the run records whether its crop
    came from the detector or from the performer. Without a source the detector boxes
    are returned unchanged - that is the case the delivered take was in, and it is
    recorded rather than silently treated as a success.
    """
    project = Path(project)
    with np.load(project / "tracking.npz") as data:
        boxes = data["boxes"].copy()
        K = np.asarray(data["K"]).reshape(-1, 3)
    width, height = float(K[0, 2] * 2), float(K[1, 2] * 2)
    found = find_source(project)
    if found is None:
        report = {"source": "detector box (no mask or pose sidecar in this project)",
                  "rebuilt": 0, "frames": int(len(boxes))}
    else:
        kind, path = found
        if kind == "masks":
            sources = sources_from_masks(path, len(boxes), track)
        else:
            pose = json.loads(Path(path).read_text(encoding="utf-8"))
            sources = sources_from_pose(pose, len(boxes), track, width, height)
        boxes, report = fit_boxes(boxes, sources, width, height, pad)
        report["source"] = f"{kind}:{path}"
    (project / "silhouette_crop.json").write_text(
        json.dumps(report, indent=2, default=float) + "\n", encoding="utf-8")
    return boxes
