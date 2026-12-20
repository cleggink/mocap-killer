#!/usr/bin/env python3
"""Sweep the assumed focal, re-solving the camera for each value, and score the residual.

The take's focal is `hypot(width, height)` unless a checkerboard has been filmed. The
footage itself was shown to be unmeasurable by vanishing points and by PnP on pose world
landmarks, so the remaining test is self-consistency: if the exported 3D body is right,
some camera pose must project it onto the observed landmarks, and that pose exists over a
narrower range of `fx` than a wrong body does.

The take transform is solved per frame (`cv2.solvePnP`, free 6-dof pose) precisely so a
missing or mis-signed world-to-camera convention cannot masquerade as a focal error. What
this still cannot do is separate a focal change from the body moving closer: a scaled
projection is absorbed by a scaled translation, and if the residual falls monotonically
toward the edge of the sweep the tool says so instead of reporting a minimum.

    .venv-pose/bin/python tools/focal_check.py \
        --project _rgbmocap/.linux-spike/flow163/flowhmr \
        --pose out/stage_runs/flow163_pose.json --track 0 \
        --json out/stage_runs/focal_sweep_flow163.json
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

import numpy as np

# SMPL 22-joint indices with one unambiguous MediaPipe counterpart.
JOINTS = {"L hip": (1, 23), "R hip": (2, 24), "L knee": (4, 25), "R knee": (5, 26),
          "L ankle": (6, 27), "R ankle": (7, 28), "L shoulder": (13, 11),
          "R shoulder": (14, 12), "L elbow": (15, 13), "R elbow": (16, 14),
          "L wrist": (17, 15), "R wrist": (18, 16)}


def landmarks(pose_path: Path, frames: int, track):
    pose = json.loads(pose_path.read_text(encoding="utf-8"))
    people = pose if isinstance(pose, list) else (pose.get("frames") or pose.get("people") or [])
    out = []
    for index in range(frames):
        entry = people[index] if index < len(people) else None
        candidates = (entry.get("people") if isinstance(entry, dict) else entry) or []
        chosen = next((p for p in candidates if track is None or p.get("track") == track), None)
        out.append(chosen.get("landmarks") if chosen else None)
    return out


def score(joints, poses, fx, width, height, cx, cy):
    """Median per-frame reprojection error after solving the camera pose at this fx."""
    import cv2

    K = np.array([[fx, 0.0, cx], [0.0, fx, cy], [0.0, 0.0, 1.0]])
    errors, solved = [], 0
    for frame, lms in enumerate(poses):
        if lms is None:
            continue
        object_points, image_points = [], []
        for joint, landmark in JOINTS.values():
            point = lms[landmark]
            if float(point.get("visibility", 0)) < 0.5:
                continue
            object_points.append(joints[frame, joint])
            image_points.append([float(point["x"]) * width, float(point["y"]) * height])
        if len(object_points) < 6:
            continue
        ok, rotation, translation = cv2.solvePnP(
            np.asarray(object_points, np.float64), np.asarray(image_points, np.float64),
            K, None, flags=cv2.SOLVEPNP_EPNP)
        if not ok:
            continue
        ok, rotation, translation = cv2.solvePnP(
            np.asarray(object_points, np.float64), np.asarray(image_points, np.float64),
            K, None, rvec=rotation, tvec=translation, useExtrinsicGuess=True,
            flags=cv2.SOLVEPNP_ITERATIVE)
        if not ok:
            continue
        projected, _ = cv2.projectPoints(np.asarray(object_points, np.float64),
                                         rotation, translation, K, None)
        residual = np.linalg.norm(projected.reshape(-1, 2)
                                 - np.asarray(image_points, np.float64), axis=1)
        errors.append(float(np.median(residual)))
        solved += 1
    if not errors:
        return None, 0
    return float(np.median(errors)), solved


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--project", required=True, type=Path)
    parser.add_argument("--pose", required=True, type=Path)
    parser.add_argument("--track", default=None)
    parser.add_argument("--joints", default="initial_joints.npz")
    parser.add_argument("--camera", default="flow_camera.npz")
    parser.add_argument("--low", type=float, default=900.0)
    parser.add_argument("--high", type=float, default=2600.0)
    parser.add_argument("--steps", type=int, default=18)
    parser.add_argument("--json", type=Path, default=None)
    args = parser.parse_args()

    project = args.project.expanduser().resolve()
    track = int(args.track) if args.track is not None else None
    with np.load(project / args.joints) as data:
        joints = np.asarray(data["joints"], dtype=np.float64)
    with np.load(project / args.camera) as data:
        K = np.asarray(data["K"]).reshape(-1, 3)
        image = np.asarray(data["image_size_hw"], dtype=float).reshape(-1)
    height, width = float(image[0]), float(image[1])       # image_size_hw is (h, w)
    cx, cy = float(K[0, 2]), float(K[1, 2])
    poses = landmarks(args.pose, len(joints), track)
    default = float(math.hypot(width, height))

    curve = []
    for fx in np.linspace(args.low, args.high, args.steps):
        median, frames = score(joints, poses, float(fx), width, height, cx, cy)
        curve.append({"fx": round(float(fx), 1),
                      "median_px": None if median is None else round(median, 2),
                      "frames": frames})
    usable = [p for p in curve if p["median_px"] is not None]
    if not usable:
        print("no frame produced a PnP solution: nothing to score", file=sys.stderr)
        return 2
    best = min(usable, key=lambda p: p["median_px"])
    nearest = min(usable, key=lambda p: abs(p["fx"] - default))
    at_default, _ = score(joints, poses, default, width, height, cx, cy)
    interior = best is not usable[0] and best is not usable[-1]
    spread = (max(p["median_px"] for p in usable) - best["median_px"]) / max(best["median_px"], 1e-6)
    flat = spread < 0.05

    print("take: %s  (%dx%d, %d frames)" % (project, width, height, len(joints)))
    print("pose: %s  track %s  (per-frame PnP, free camera pose)"
          % (args.pose, "any" if track is None else track))
    print("")
    print("%8s %12s %6s" % ("fx", "median px", "frames"))
    for point in curve:
        if point["median_px"] is None:
            continue
        print("%8.1f %12.2f %6d%s" % (point["fx"], point["median_px"], point["frames"],
                                      "  <- default" if point is nearest else ""))
    print("")
    print("default fx %.1f -> %.2f px" % (default, at_default))
    print("best     fx %.1f -> %.2f px  (%.1f%% better than the default)"
          % (best["fx"], best["median_px"],
             100 * (at_default - best["median_px"]) / at_default))
    print("")
    if flat:
        print("FLAT: the residual spans only %.1f%% across fx %.0f-%.0f, so no focal is"
              % (100 * spread, args.low, args.high))
        print("preferred. A free per-frame camera pose absorbs the projection scale, which")
        print("is the same degeneracy as a distance change: this clip cannot identify its")
        print("focal. The %.0f px minimum is noise; a filmed calibration target is the" % best["fx"])
        print("only measurement.")
    elif interior:
        print("INTERIOR MINIMUM: the sweep prefers fx %.0f over the %.0f default.%s"
              % (best["fx"], default,
                 " Report it as consistency, not truth: without a filmed target the"
                 " absolute scale is still unverified." if abs(best["fx"] / default - 1) > 0.1 else ""))
    else:
        print("DEGENERATE: the minimum is at the edge of the sweep (fx %.0f). A focal"
              % best["fx"])
        print("change and a distance change are not separable from this clip: the residual")
        print("keeps falling as fx shrinks because the body can be re-posed further away.")
        print("This sweep therefore cannot settle the focal; a filmed calibration target")
        print("remains the only measurement. Do not quote %.0f px as a focal." % best["fx"])

    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps({
            "project": str(project), "pose": str(args.pose), "track": track,
            "image_size": [width, height], "frames": int(len(joints)),
            "default_fx": round(default, 2), "default_median_px": round(at_default, 2),
            "best": best, "interior_minimum": interior, "flat": flat,
            "residual_spread_fraction": round(spread, 4), "curve": curve,
            "caveat": "per-frame free camera pose; a focal change is confounded with distance",
        }, indent=2), encoding="utf-8")
        print("report: %s" % args.json)
    return 0


if __name__ == "__main__":
    sys.exit(main())
