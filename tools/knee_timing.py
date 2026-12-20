#!/usr/bin/env python3
"""Compare the exported knee with the footage's, on the image plane.

Two measurements, both free of metric scale, focal length and MediaPipe's own 3D
lift:

curve    The exported knee angle and the 2D angle MediaPipe measures at the same
         three landmarks, frame by frame, with the lag that best aligns them. A
         take whose motion is a few frames early reads as a lost degree of
         extension otherwise, and a curve shows a range compression that one frame
         cannot.

affine   The export's own skeleton is projected onto the footage with a single
         affine camera fitted across the whole take (the same 2x4 fit G10 uses).
         An affine camera absorbs scale, so this needs no world scale and no
         focal; and it compares *apparent* 2D angles with *apparent* 2D angles, so
         no second 3D lift is involved. What it tests is whether the export's leg
         geometry can produce the limb lengths and knee the footage actually
         shows: if the exported 3D knee is bent out of plane, its projection is
         correspondingly bent less, and the image's measured lengths must agree
         with the projected ones. A limb that reprojects short or long is geometry
         the footage cannot support.

    .venv-pose/bin/python tools/knee_timing.py \\
        --rig out/mocap_delivery/exmr_dropkick.fbx --fps 30 \\
        --pose out/stage_runs/flow163_pose.json --track 0 --side left \\
        --json out/stage_runs/knee_timing_delivered.json
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import acceptance_gate as gate  # noqa: E402  (the gate owns the Blender reader)


def load_rig(rig: Path, fps: float):
    """Joint centres for every frame, from the same reader G10 uses."""
    result, error = gate.blender_json(gate.BLENDER_JOINTS3D, [str(rig), fps])
    if result is None:
        raise SystemExit(f"skeleton positions blocked: {error}")
    if result.get("error"):
        raise SystemExit(f"{rig.name}: {result['error']}")
    index = {name: i for i, name in enumerate(result["bones"])}
    frames = np.asarray(result["frames"], dtype=float)
    return index, frames


def side_bones(side):
    return (("LeftUpLeg", "LeftLeg", "LeftFoot") if side == "left"
            else ("RightUpLeg", "RightLeg", "RightFoot"))


def side_landmarks(side):
    return (23, 25, 27) if side == "left" else (24, 26, 28)


def knee_curve(frames, index, side):
    bones = side_bones(side)
    missing = [name for name in bones if name not in index]
    if missing:
        raise SystemExit(f"the rig has no {', '.join(missing)}")
    return np.array([gate.joint_angle(frames[f, index[bones[0]]],
                                      frames[f, index[bones[1]]],
                                      frames[f, index[bones[2]]])
                     for f in range(len(frames))])


def landmark_series(pose, track, fps, total):
    """2D landmark positions per rig frame, NaN where the person is not visible."""
    hip, knee, ankle = side_landmarks("left")
    toe = 31
    width, height = float(pose["width"]), float(pose["height"])
    pose_fps = float(pose.get("fps") or 30.0)
    series = {name: np.full((total, 2), np.nan) for name in gate.BODY_JOINTS}
    leg = {name: np.full((total, 2), np.nan) for name in ("hip", "knee", "ankle", "toe")}
    for f in range(total):
        index = min(len(pose["frames"]) - 1, int(round(f / fps * pose_fps)))
        person = next((p for p in (pose["frames"][index].get("people") or [])
                       if p.get("track") == track), None)
        if not person:
            continue
        landmarks = person["landmarks"]

        def point(i):
            return np.array([landmarks[i]["x"] * width, landmarks[i]["y"] * height])

        def visible(i):
            return landmarks[i].get("visibility", 0.0) >= gate.VISIBILITY_MIN

        for name, ids in gate.BODY_JOINTS.items():
            if all(visible(i) for i in ids):
                series[name][f] = np.mean([point(i) for i in ids], axis=0)
        for name, i in (("hip", hip), ("knee", knee), ("ankle", ankle), ("toe", toe)):
            if visible(i):
                leg[name][f] = point(i)
    return series, leg


def affine_fit(frames, index, series):
    """One camera for the take, fitted to the joints both sides share."""
    triples, twos, keys = [], [], []
    for name, points in series.items():
        if name not in index:
            continue
        for f in range(len(frames)):
            if np.isfinite(points[f]).all():
                triples.append(frames[f, index[name]])
                twos.append(points[f])
                keys.append((f, name))
    if len(triples) < 60:
        return None
    params, projected = gate.affine_camera(np.asarray(triples), np.asarray(twos))
    placed = {}
    for (f, name), xy in zip(keys, projected):
        placed.setdefault(f, {})[name] = xy
    return placed, np.asarray(twos)


def contact_frame(leg, total):
    """The frame where the toe is furthest from the hips, as G10 defines contact."""
    best = None
    for f in range(total):
        if np.isfinite(leg["hip"][f]).all() and np.isfinite(leg["toe"][f]).all():
            reach = float(np.linalg.norm(leg["toe"][f] - leg["hip"][f]))
            if best is None or reach > best[0]:
                best = (reach, f)
    return None if best is None else best[1]


def apparent_test(frames, index, series, leg, side):
    """Scale-free: project the export's skeleton and compare with the footage."""
    bones = side_bones(side)
    if any(name not in index for name in bones):
        return None
    fitted = affine_fit(frames, index, series)
    if fitted is None:
        return None
    placed, image_points = fitted
    rows = []
    for f in range(len(frames)):
        if f not in placed:
            continue
        try:
            pelvis, thigh, shin = (placed[f][bones[0]], placed[f][bones[1]],
                                   placed[f][bones[2]])
        except KeyError:
            continue
        if not (np.isfinite(leg["hip"][f]).all() and np.isfinite(leg["knee"][f]).all()
                and np.isfinite(leg["ankle"][f]).all()):
            continue
        hip, knee, ankle = leg["hip"][f], leg["knee"][f], leg["ankle"][f]
        projected_thigh = float(np.linalg.norm(thigh - pelvis))
        projected_shin = float(np.linalg.norm(shin - thigh))
        image_thigh = float(np.linalg.norm(knee - hip))
        image_shin = float(np.linalg.norm(ankle - knee))
        if image_thigh < 5 or image_shin < 5:
            continue
        rows.append({
            "frame": f + 1,
            "apparent_knee_deg": round(gate.joint_angle(pelvis, thigh, shin), 1),
            "image_knee_deg": round(gate.joint_angle(hip, knee, ankle), 1),
            "thigh_px": round(projected_thigh, 1),
            "image_thigh_px": round(image_thigh, 1),
            "shin_px": round(projected_shin, 1),
            "image_shin_px": round(image_shin, 1),
            "thigh_ratio": round(projected_thigh / image_thigh, 3),
            "shin_ratio": round(projected_shin / image_shin, 3),
        })
    if not rows:
        return None
    knee_gap = np.array([r["apparent_knee_deg"] - r["image_knee_deg"] for r in rows])
    thigh_ratio = np.array([r["thigh_ratio"] for r in rows])
    shin_ratio = np.array([r["shin_ratio"] for r in rows])
    residual = []
    for name, xy in series.items():
        for f, value in enumerate(xy):
            if np.isfinite(value).all() and f in placed and name in placed[f]:
                residual.append(float(np.linalg.norm(placed[f][name] - value)))
    return {
        "frames": len(rows),
        "knee_gap_median_deg": round(float(np.median(knee_gap)), 1),
        "knee_gap_rms_deg": round(float(np.sqrt(np.mean(knee_gap ** 2))), 1),
        "knee_gap_p90_abs_deg": round(float(np.percentile(np.abs(knee_gap), 90)), 1),
        "thigh_length_ratio_median": round(float(np.median(thigh_ratio)), 3),
        "shin_length_ratio_median": round(float(np.median(shin_ratio)), 3),
        "thigh_length_ratio_p10_p90": [round(float(np.percentile(thigh_ratio, 10)), 3),
                                       round(float(np.percentile(thigh_ratio, 90)), 3)],
        "shin_length_ratio_p10_p90": [round(float(np.percentile(shin_ratio, 10)), 3),
                                      round(float(np.percentile(shin_ratio, 90)), 3)],
        "reprojection_median_px": round(float(np.median(residual)), 1),
        "reprojection_p90_px": round(float(np.percentile(residual, 90)), 1),
        "rows": rows,
    }


def image_knee_curve(pose, track, side, fps):
    hip_id, knee_id, ankle_id = side_landmarks(side)
    width, height = float(pose["width"]), float(pose["height"])
    pose_fps = float(pose.get("fps") or 30.0)
    mapping = [min(len(pose["frames"]) - 1, int(round(f / fps * pose_fps)))
               for f in range(int(round(len(pose["frames"]) * fps / pose_fps)))]
    curve = np.full(len(mapping), np.nan)
    for f, index in enumerate(mapping):
        person = next((p for p in (pose["frames"][index].get("people") or [])
                       if p.get("track") == track), None)
        if not person:
            continue
        landmarks = person["landmarks"]
        if any(landmarks[i].get("visibility", 0.0) < gate.VISIBILITY_MIN
               for i in (hip_id, knee_id, ankle_id)):
            continue
        points = [np.array([landmarks[i]["x"] * width, landmarks[i]["y"] * height])
                  for i in (hip_id, knee_id, ankle_id)]
        curve[f] = gate.joint_angle(points[0], points[1], points[2])
    return curve


def best_lag(exported, image, window):
    """Shift the export against the image; the lag with the least RMS error."""
    best = None
    for lag in range(-window, window + 1):
        pairs = [(f, f + lag) for f in range(len(exported))
                 if 0 <= f + lag < len(image)
                 and np.isfinite(exported[f]) and np.isfinite(image[f + lag])]
        if len(pairs) < 5:
            continue
        a = np.array([exported[f] for f, _ in pairs])
        b = np.array([image[g] for _, g in pairs])
        error = float(np.sqrt(np.mean((a - b) ** 2)))
        if best is None or error < best[1]:
            best = (lag, error, len(pairs))
    return best


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--rig", required=True, type=Path, help="the exported .fbx")
    parser.add_argument("--fps", type=float, default=30.0)
    parser.add_argument("--pose", required=True, type=Path)
    parser.add_argument("--track", type=int, default=0)
    parser.add_argument("--side", default="left", choices=("left", "right"))
    parser.add_argument("--window", type=int, default=12,
                        help="largest lag to test, in frames")
    parser.add_argument("--json", type=Path)
    args = parser.parse_args()

    pose = json.loads(args.pose.read_text())
    index, frames = load_rig(args.rig, args.fps)
    exported = knee_curve(frames, index, args.side)
    image = image_knee_curve(pose, args.track, args.side, args.fps)
    if len(image) != len(exported):
        print(f"WARNING: {len(image)} footage frames vs {len(exported)} exported; "
              f"the tail is ignored", file=sys.stderr)
        length = min(len(image), len(exported))
        image, exported = image[:length], exported[:length]

    found = best_lag(exported, image, args.window)
    if found is None:
        raise SystemExit("no frame has both an exported and an observed knee")
    lag, error, pairs = found
    zero = float(np.sqrt(np.nanmean((exported - image) ** 2)))
    print(f"== {args.rig.name} vs {args.pose.name}, {args.side} knee, {len(exported)} frames")
    print(f"  export: peak {np.nanmax(exported):.1f} deg at f{int(np.nanargmax(exported)) + 1}, "
          f"minimum {np.nanmin(exported):.1f} deg")
    print(f"  footage: peak {np.nanmax(image):.1f} deg at f{int(np.nanargmax(image)) + 1}, "
          f"minimum {np.nanmin(image):.1f} deg")
    print(f"  RMS difference at zero lag      {zero:6.1f} deg")
    print(f"  RMS difference at best lag      {error:6.1f} deg at lag {lag:+d} frame(s) "
          f"({'export runs late' if lag > 0 else 'export runs early' if lag < 0 else 'aligned'}), "
          f"{pairs} frames compared")
    export_strike = int(np.nanargmax(exported))
    image_strike = int(np.nanargmax(image))
    print(f"  peak offset: export f{export_strike + 1} vs footage f{image_strike + 1} "
          f"= {export_strike - image_strike:+d} frame(s)")

    series, leg = landmark_series(pose, args.track, args.fps, len(frames))
    apparent = apparent_test(frames, index, series, leg, args.side)
    contact = contact_frame(leg, len(frames))
    if apparent:
        print(f"  affine reprojection: {apparent['frames']} frames, "
              f"{apparent['reprojection_median_px']:.1f} px median "
              f"({apparent['reprojection_p90_px']:.1f} px p90)")
        print(f"  apparent knee (export projected) vs footage: median gap "
              f"{apparent['knee_gap_median_deg']:+.1f} deg, RMS "
              f"{apparent['knee_gap_rms_deg']:.1f}, |p90| {apparent['knee_gap_p90_abs_deg']:.1f}")
        print(f"  bone lengths, projected / measured: thigh "
              f"{apparent['thigh_length_ratio_median']:.2f} "
              f"(p10-p90 {apparent['thigh_length_ratio_p10_p90']}), shin "
              f"{apparent['shin_length_ratio_median']:.2f} "
              f"(p10-p90 {apparent['shin_length_ratio_p10_p90']})")
        if contact is not None:
            row = next((r for r in apparent["rows"] if r["frame"] == contact + 1), None)
            if row:
                print(f"  contact f{contact + 1}: apparent knee {row['apparent_knee_deg']:.1f} "
                      f"vs footage {row['image_knee_deg']:.1f} "
                      f"({row['apparent_knee_deg'] - row['image_knee_deg']:+.1f}); thigh "
                      f"{row['thigh_px']:.0f}/{row['image_thigh_px']:.0f} px, shin "
                      f"{row['shin_px']:.0f}/{row['image_shin_px']:.0f} px")

    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps({
            "rig": str(args.rig), "pose": str(args.pose), "side": args.side,
            "frames": int(len(exported)),
            "export_peak_deg": round(float(np.nanmax(exported)), 1),
            "export_peak_frame": export_strike + 1,
            "image_peak_deg": round(float(np.nanmax(image)), 1),
            "image_peak_frame": image_strike + 1,
            "peak_offset_frames": export_strike - image_strike,
            "rms_zero_lag_deg": round(zero, 2),
            "rms_best_lag_deg": round(error, 2), "best_lag_frames": lag,
            "contact_frame": None if contact is None else contact + 1,
            "apparent": {k: v for k, v in (apparent or {}).items() if k != "rows"},
            "apparent_contact": next((r for r in (apparent or {}).get("rows", [])
                                      if contact is not None and r["frame"] == contact + 1),
                                     None),
            "apparent_rows": (apparent or {}).get("rows", []),
            "export_curve": [None if not np.isfinite(v) else round(float(v), 1)
                             for v in exported],
            "image_curve": [None if not np.isfinite(v) else round(float(v), 1)
                            for v in image],
        }, indent=2) + "\n")
        print(f"  wrote {args.json}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
