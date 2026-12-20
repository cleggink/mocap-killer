#!/usr/bin/env python3
"""Attribute a strike-knee error to the crop, the camera, or the 3D lift.

G10 reports that the exported knee at the contact frame sits 28-36 deg more bent
than the footage shows. Three stages could lose that extension, and they leave
different fingerprints, so each is measured on its own here:

    crop        The engine does not see the frame: it sees the tracked box grown
                to 192:256 (mocap/engines.py -> utils/bbox.expand_bbx_xyxy_to_ratio).
                If the striking ankle or toe falls outside that rectangle, the
                leg's end was never in the model's input and a bent knee is the
                only answer the model could give. Measured as the pixel margin
                from the foot landmarks to the crop edge, per frame.
    perspective Both projects were solved with fx = hypot(w, h) = 1468.6 px, which
                is a pinhole default, not a measurement (`mocap/flow_camera.py`).
                Measured by fitting a pinhole camera to MediaPipe's own world
                landmarks against its image landmarks: the fx that best explains
                the footage. A take whose best-fit fx is far from 1468.6 is a take
                whose depth was computed under the wrong lens.
    lift        Deliberately not measured here. An earlier version bounded the
                bone tilts from each bone's longest projection in the take; that
                bound put MediaPipe's own world angle outside its own range and is
                withdrawn. The export's geometry is tested instead by
                `tools/knee_timing.py`, which reprojects the skeleton through one
                affine camera fitted to the footage and compares the apparent knee
                and the projected limb lengths with the image's.

Usage
-----
    .venv-pose/bin/python tools/flexion_attribution.py \\
        --pose out/stage_runs/flow163_pose.json \\
        --tracking _rgbmocap/.linux-spike/flow163/flowhmr/tracking.npz \\
        --exported-knee 117.3 --json out/stage_runs/flexion_flow163.json

`--exported-knee` takes the angle G10 measured (or pass `--gate` to read it, with the
contact frame and side, from the gate's JSON). Angles are interior at the knee, so
180 deg is a straight leg. Whether that 3D angle agrees with the footage is not this
tool's question — see `tools/knee_timing.py --rig` for the scale-free test.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import cv2
import numpy as np

VISIBILITY_MIN = 0.5
# ExMR (exmr/preprocessing/body_features.py) and SAM3D-body (flow_fast_sam.py's
# estimator.transform) both compose GetBBoxCenterScale() -> TopdownAffine(), so the
# model's input is the tracked box scaled by 1.25 on each axis, keeping the box's own
# aspect and stretched to the network's square input. HTD-Refine's pva stage differs
# (it grows the box to 192:256); that one is reported for reference only.
CROP_PADDING = 1.25
HTD_RATIO = (192, 256)
PIPELINE_FOCAL = None            # filled from the tracking K when present
FOCAL_GRID = np.geomspace(180.0, 6000.0, 90)


def knee_angle(a, b, c):
    """Interior angle at `b`, degrees (180 = straight)."""
    v1 = np.asarray(a, dtype=float) - np.asarray(b, dtype=float)
    v2 = np.asarray(c, dtype=float) - np.asarray(b, dtype=float)
    cosine = v1 @ v2 / max(float(np.linalg.norm(v1) * np.linalg.norm(v2)), 1e-9)
    return float(np.degrees(np.arccos(max(-1.0, min(1.0, cosine)))))


def expand_to_ratio(box, ratio=HTD_RATIO):
    """HTD-Refine's crop: the box grown to 192:256, same centre."""
    x0, y0, x1, y1 = box
    cx, cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
    width, height = max(x1 - x0, 1e-6), max(y1 - y0, 1e-6)
    target = ratio[0] / ratio[1]
    if height / width < target:
        height = width / target
    else:
        width = height * target
    return np.array([cx - width / 2, cy - height / 2, cx + width / 2, cy + height / 2])


def pipeline_crop(box, padding=CROP_PADDING):
    """The crop ExMR and FlowHMR actually cut: the tracked box times `padding`."""
    x0, y0, x1, y1 = box
    cx, cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
    width, height = (x1 - x0) * padding, (y1 - y0) * padding
    return np.array([cx - width / 2, cy - height / 2, cx + width / 2, cy + height / 2])


def image_point(landmark, width, height):
    return np.array([landmark["x"] * width, landmark["y"] * height])


def choose_person(frame, track=None):
    people = frame.get("people") or []
    if track is not None:
        return next((p for p in people if p.get("track") == track), None)
    return people[0] if people else None


def contact_frame(frames, width, height, track=None):
    """The frame where a toe is furthest from the hips, as G10 defines contact."""
    best = None
    for index, frame in enumerate(frames):
        person = choose_person(frame, track)
        if not person:
            continue
        landmarks = person["landmarks"]
        if any(landmarks[i].get("visibility", 0.0) < VISIBILITY_MIN
               for i in (23, 24, 31, 32)):
            continue
        hip = (image_point(landmarks[23], width, height)
               + image_point(landmarks[24], width, height)) / 2.0
        for side, tip in (("left", 31), ("right", 32)):
            reach = float(np.linalg.norm(image_point(landmarks[tip], width, height) - hip))
            if best is None or reach > best[0]:
                best = (reach, index, side)
    return None if best is None else (best[1], best[2])


def fit_focal(frames, width, height, track=None, stride=1, candidates=(1468.6, 2720.7, 436.2)):
    """Can this footage decide the focal at all, and if so, which one?

    A pinhole fit to one person's own 3D landmarks is nearly degenerate: fx and
    distance trade against each other, so a flat RMS curve is the honest result
    and a sharp minimum is the only case worth quoting. `identifiable` says which
    one happened; the candidate focals are the three numbers in play (the
    pipeline default, VGGT's estimate on the pan take, and the vanishing-point
    metrology median).
    """
    object_points, image_points = [], []
    for frame in frames[::stride]:
        person = choose_person(frame, track)
        if not person or not person.get("world"):
            continue
        for landmark, world in zip(person["landmarks"], person["world"]):
            if landmark.get("visibility", 0.0) < VISIBILITY_MIN:
                continue
            object_points.append([world["x"], world["y"], world["z"]])
            image_points.append([landmark["x"] * width, landmark["y"] * height])
    if len(object_points) < 60:
        return None
    object_points = np.asarray(object_points, np.float64)
    image_points = np.asarray(image_points, np.float64)
    # Centre the pixels: a solver on 0..1280 with a 4000 px focal is badly scaled.
    offset = np.array([width / 2.0, height / 2.0])
    centred = image_points - offset

    def rms_for(focal):
        k = np.array([[focal, 0, 0], [0, focal, 0], [0, 0, 1]], np.float64)
        for flag in (cv2.SOLVEPNP_SQPNP, cv2.SOLVEPNP_EPNP, cv2.SOLVEPNP_ITERATIVE):
            try:
                ok, rvec, tvec = cv2.solvePnP(object_points, centred, k, None, flags=flag)
            except cv2.error:
                continue
            if not ok:
                continue
            projected, _ = cv2.projectPoints(object_points, rvec, tvec, k, None)
            error = np.linalg.norm(projected.reshape(-1, 2) - centred, axis=1)
            return float(np.sqrt(np.mean(error ** 2)))
        return None

    grid = [(rms_for(float(focal)), float(focal)) for focal in FOCAL_GRID]
    grid = [(rms, focal) for rms, focal in grid if rms is not None]
    if not grid:
        return None
    rms, focal = min(grid)
    # A person seen from one side is nearly planar, so a pinhole fit trades focal
    # against distance almost freely. When even the best fit reprojects badly the
    # fitted number is noise, and saying so is the measurement.
    best_candidate = {c: rms_for(c) for c in candidates}
    degenerate = rms > 20.0
    return {"best_fx": None if degenerate else round(focal, 1),
            "rms_px_at_best": round(rms, 2),
            "degenerate": bool(degenerate),
            "at_candidates": {str(c): (None if value is None else round(float(value), 2))
                              for c, value in best_candidate.items()},
            "points": len(object_points)}


def crop_containment(frames, boxes, index, side, width, height, track=None, window=3):
    """Margin from the striking foot to the crop edge, plus the window's worst."""
    hip_id, knee_id, ankle_id, toe_id = ((23, 25, 27, 31) if side == "left"
                                         else (24, 26, 28, 32))
    rows = []
    for offset in range(-window, window + 1):
        frame_index = index + offset
        if not (0 <= frame_index < len(frames) and frame_index < len(boxes)):
            continue
        person = choose_person(frames[frame_index], track)
        if not person:
            continue
        crop = pipeline_crop(boxes[frame_index])
        landmarks = person["landmarks"]
        margins = {}
        for name, joint in (("knee", knee_id), ("ankle", ankle_id), ("toe", toe_id)):
            if landmarks[joint].get("visibility", 0.0) < VISIBILITY_MIN:
                margins[name] = None
                continue
            x, y = image_point(landmarks[joint], width, height)
            margins[name] = round(float(min(x - crop[0], crop[2] - x,
                                            y - crop[1], crop[3] - y)), 1)
        box = boxes[frame_index]
        rows.append({"frame": frame_index + 1,
                     "box": [round(float(v), 1) for v in box],
                     "htd_crop": [round(float(v), 1) for v in expand_to_ratio(box)],
                     "crop": [round(float(v), 1) for v in crop],
                     "margins_px": margins,
                     "visible": {name: (None if margins[name] is None
                                        else margins[name] >= 0)
                                 for name in margins}})
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--pose", required=True, type=Path)
    parser.add_argument("--tracking", required=True, type=Path,
                        help="tracking.npz, for the boxes the crop is cut from")
    parser.add_argument("--exported-knee", type=float,
                        help="the export's knee angle at contact, degrees (from G10)")
    parser.add_argument("--gate", type=Path,
                        help="an acceptance_gate JSON: takes G10's track, frame, side "
                             "and knee from it instead of re-deriving contact")
    parser.add_argument("--video", type=Path,
                        help="the take's footage, for --dump-crops")
    parser.add_argument("--dump-crops", type=Path,
                        help="write the engine's crops for the window to this .mp4, so "
                             "MediaPipe can be re-run on exactly what the lift saw")
    parser.add_argument("--crop-pose", type=Path,
                        help="pose sidecar extracted from --dump-crops; the knee it reads "
                             "is the one the lift was working from")
    parser.add_argument("--track", type=int, help="MediaPipe track of the performer")
    parser.add_argument("--window", type=int, default=3,
                        help="frames either side of contact to check the crop in")
    parser.add_argument("--json", type=Path, help="write the evidence here")
    args = parser.parse_args()

    pose = json.loads(args.pose.read_text())
    frames = pose.get("frames") or []
    if not frames:
        raise SystemExit(f"{args.pose} holds no frames")
    width = float(pose.get("width") or 1280.0)
    height = float(pose.get("height") or 720.0)

    with np.load(args.tracking, allow_pickle=False) as data:
        boxes = np.asarray(data["boxes"], dtype=float)
        k = np.asarray(data["K"], dtype=float) if "K" in data.files else None
    if len(boxes) != len(frames):
        print(f"WARNING: {len(boxes)} boxes for {len(frames)} pose frames: the crop "
              f"check is limited to the overlap", file=sys.stderr)

    track, gate_knee, gate_world = args.track, args.exported_knee, None
    if args.gate:
        gate = json.loads(args.gate.read_text())
        evidence = next((c.get("evidence", {}) for c in gate.get("checks", [])
                         if c.get("check") == "G10"), {})
        if not evidence:
            raise SystemExit(f"{args.gate} has no G10 evidence")
        track = evidence.get("chosen_track") if track is None else track
        gate_knee = evidence.get("strike_knee_deg") if gate_knee is None else gate_knee
        gate_world = evidence.get("observed_knee_deg")
        located = (int(evidence["contact_frame"]) - 1, evidence["striking_side"])
    else:
        located = contact_frame(frames, width, height, track)
    if located is None:
        raise SystemExit("no frame has a visible toe and both hips")
    index, side = located
    args.track, args.exported_knee = track, gate_knee
    person = choose_person(frames[index], args.track)
    landmarks = person["landmarks"]
    hip_id, knee_id, ankle_id = (23, 25, 27) if side == "left" else (24, 26, 28)
    image_knee = knee_angle(image_point(landmarks[hip_id], width, height),
                            image_point(landmarks[knee_id], width, height),
                            image_point(landmarks[ankle_id], width, height))
    world_knee = None
    if person.get("world") and all(i < len(person["world"]) for i in
                                   (hip_id, knee_id, ankle_id)):
        point = lambda i: (person["world"][i]["x"], person["world"][i]["y"],
                           person["world"][i]["z"])
        world_knee = knee_angle(point(hip_id), point(knee_id), point(ankle_id))

    pipeline_fx = float(k[0, 0]) if k is not None else float(np.hypot(width, height))
    focal = fit_focal(frames, width, height, args.track)
    crops = crop_containment(frames, boxes, index, side, width, height, args.track,
                             args.window)

    print(f"== {args.pose.name}: track {person.get('track')}, contact f{index + 1}, "
          f"{side} leg")
    print(f"  image knee (2D, pixels)          {image_knee:6.1f} deg")
    print(f"  MediaPipe world knee (3D)        "
          f"{'n/a' if world_knee is None else f'{world_knee:6.1f} deg'}"
          + ("" if gate_world is None else f"  (gate: {gate_world:.1f})"))
    if args.exported_knee is not None:
        print(f"  export knee (3D, G10)            {args.exported_knee:6.1f} deg")
    print(f"  pipeline focal                   {pipeline_fx:6.1f} px")
    if focal:
        if focal["degenerate"]:
            print(f"  focal: NOT measurable here - the best pinhole fit still misses by "
                  f"{focal['rms_px_at_best']:.0f} px ({focal['points']} landmarks); RMS at "
                  f"1468.6 / 2720.7 / 436.2 px = "
                  f"{focal['at_candidates']['1468.6']} / "
                  f"{focal['at_candidates']['2720.7']} / "
                  f"{focal['at_candidates']['436.2']} px, so one subject cannot pin fx "
                  f"(tools/calibrate_focal.py needs a checkerboard clip)")
        else:
            print(f"  focal fit: {focal['best_fx']:.0f} px, RMS {focal['rms_px_at_best']:.1f} px "
                  f"(RMS at candidates {focal['at_candidates']})")
    outside = [row for row in crops
               if any(value is False for value in row["visible"].values())]
    # The stage only loses the contact itself when the contact frame is clipped; a
    # neighbouring frame matters for the motion around the strike, not for this one.
    contact_row = next((row for row in crops if row["frame"] == index + 1), None)
    contact_lost = bool(contact_row and any(value is False
                                            for value in contact_row["visible"].values()))
    boxes_in_window = [row["box"] for row in crops]
    if boxes_in_window and person:
        body_top = min(lm["y"] for lm in person["landmarks"]
                       if lm.get("visibility", 0.0) >= VISIBILITY_MIN) * height
        body_bottom = max(lm["y"] for lm in person["landmarks"]
                          if lm.get("visibility", 0.0) >= VISIBILITY_MIN) * height
        body_px = max(body_bottom - body_top, 1.0)
        print(f"  tracked box vs the performer: "
              + ", ".join(f"f{row['frame']} {row['box'][3] - row['box'][1]:.0f} px "
                          f"({(row['box'][3] - row['box'][1]) / body_px * 100:.0f}% of "
                          f"{body_px:.0f} px)" for row in crops))
    print(f"  crop (box x {CROP_PADDING}, the ExMR/FlowHMR input): {len(outside)}/"
          f"{len(crops)} frames in f{index + 1 - args.window}-f{index + 1 + args.window} "
          f"lose a leg landmark" + (" (contact frame included)" if contact_lost else ""))
    for row in crops:
        missing = [name for name, value in row["visible"].items() if value is False]
        print(f"    f{row['frame']:4d} crop {row['crop']} margins "
              + ", ".join(f"{name} {('n/a' if value is None else f'{value:+.0f}')}"
                          for name, value in row["margins_px"].items())
              + (f"  OUTSIDE: {', '.join(missing)}" if missing else ""))

    verdict = []
    if contact_lost:
        verdict.append("crop")
    if (focal and not focal["degenerate"]
            and (focal["best_fx"] / pipeline_fx > 1.5
                 or focal["best_fx"] / pipeline_fx < 0.67)):
        verdict.append("perspective")
    print("  stages that can explain it: " + (", ".join(verdict) if verdict else "none"))

    if args.dump_crops:
        if not args.video:
            raise SystemExit("--dump-crops needs --video")
        capture = cv2.VideoCapture(str(args.video))
        if not capture.isOpened():
            raise SystemExit(f"cannot open {args.video}")
        # The crop rectangle changes size frame to frame, and a VideoWriter cannot;
        # one canvas is the tightest box that holds every crop, black elsewhere.
        sizes = [(int(round(row["crop"][2] - row["crop"][0])),
                  int(round(row["crop"][3] - row["crop"][1]))) for row in crops]
        if not sizes:
            raise SystemExit("--dump-crops found no frames in the window")
        canvas_w = max(2, max(w for w, _ in sizes))
        canvas_h = max(2, max(h for _, h in sizes))
        writer = cv2.VideoWriter(str(args.dump_crops),
                                 cv2.VideoWriter_fourcc(*"mp4v"), 30.0,
                                 (canvas_w, canvas_h))
        if not writer.isOpened():
            raise SystemExit(f"cannot write {args.dump_crops} (no mp4v encoder?)")
        dumped = []
        for row in crops:
            capture.set(cv2.CAP_PROP_POS_FRAMES, row["frame"] - 1)
            ok, image = capture.read()
            if not ok:
                print(f"  crop dump: cannot read f{row['frame']}", file=sys.stderr)
                continue
            x0, y0, x1, y1 = row["crop"]
            left, top = int(round(x0)), int(round(y0))
            w, h = max(2, int(round(x1 - x0))), max(2, int(round(y1 - y0)))
            # Same transform the engine applies: off-frame area is black, not clipped away.
            matrix = np.array([[1, 0, -left], [0, 1, -top]], np.float32)
            patch = cv2.warpAffine(image, matrix, (w, h), flags=cv2.INTER_LINEAR)
            canvas = np.zeros((canvas_h, canvas_w, 3), np.uint8)
            canvas[:h, :w] = patch
            writer.write(canvas)
            dumped.append({"crop_frame": len(dumped), "source_frame": row["frame"],
                           "rect": [left, top, left + w, top + h]})
        if writer is not None:
            writer.release()
        capture.release()
        meta = args.dump_crops.with_suffix(".json")
        meta.write_text(json.dumps(dumped, indent=2) + "\n")
        print(f"  wrote {len(dumped)} crop(s) to {args.dump_crops} (frame map in {meta.name})")

    if args.crop_pose:
        crop_pose = json.loads(args.crop_pose.read_text())
        mapping = json.loads(args.dump_crops.with_suffix(".json").read_text()) \
            if args.dump_crops else []
        contact_position = next((m["crop_frame"] for m in mapping
                                 if m["source_frame"] == index + 1), None)
        if contact_position is None:
            print("  crop pose: the contact frame is not in the dumped window",
                  file=sys.stderr)
        else:
            frame = crop_pose["frames"][contact_position]
            people = frame.get("people") or []
            person = max(people, key=lambda p: p.get("visibility_mean", 0.0)) if people \
                else None
            if person is None:
                print("  crop pose: MediaPipe found nobody in the contact crop")
            else:
                lm = person["landmarks"]
                cw, ch = float(crop_pose.get("width") or 1.0), float(crop_pose.get("height") or 1.0)
                a, b, c = (image_point(lm[i], cw, ch) for i in (hip_id, knee_id, ankle_id))
                print(f"  knee read from the crop         {knee_angle(a, b, c):6.1f} deg "
                      f"(vs {image_knee:.1f} full frame) - this is what the lift saw")

    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps({
            "pose": str(args.pose), "tracking": str(args.tracking),
            "track": person.get("track"), "contact_frame": index + 1, "side": side,
            "image_knee_deg": round(image_knee, 1),
            "world_knee_deg": None if world_knee is None else round(world_knee, 1),
            "exported_knee_deg": args.exported_knee,
            "pipeline_fx": round(pipeline_fx, 1), "focal": focal,
            "crop": crops,
            "stages": verdict,
        }, indent=2) + "\n")
        print(f"  wrote {args.json}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
