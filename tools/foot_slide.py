#!/usr/bin/env python3
"""Measure foot slide on a take and on a root-corrected copy of the same take.

`tools/reprojection_refine.py` changes one thing: the root's translation, per frame.
Every joint rides that translation rigidly, so a foot that is supposed to be planted
slides by whatever horizontal motion the pass adds while it is planted, and lifts by
whatever vertical motion it adds. That cost was never measured. This tool measures it on
the two FBX renders of one take (before/after):

    .venv-pose/bin/python tools/foot_slide.py \
        --before out/stage_runs/refine_flow163/before/flow163_refine.fbx \
        --after  out/stage_runs/refine_flow163/after/flow163_refine.fbx \
        --fps 30 --label flow163 --json out/stage_runs/refine_flow163/foot_slide.json

Definitions
    on floor   a frame in which the foot joint is within CONTACT_BAND of that foot's own
               floor. The floor is the 5th percentile of its height over the take, so a
               single bad frame cannot define it, and the band is a fixed 3 cm rather
               than a tuneable fraction of the motion.
    slide      horizontal path length walked between consecutive on-floor frames, summed
               over contact runs (runs of >= 3 on-floor frames).
    quiet      an on-floor frame where the *before* take moved that foot less than
               STILL_STEP: the frames where the solved take genuinely held the foot. The
               correction's effect is read off these frames, and it cannot choose them.
    lift       |vertical step| between consecutive on-floor frames.
    clearance  how low the ball of each foot (the toe joint, ~6 cm under the ankle)
               comes to the floor at Y=0, and how many frames put it through the floor.

Both variants are measured over the same frames, chosen on the before take, so the
comparison cannot be flattered by the correction moving its own feet out of the band.

Rigidity is checked, not assumed: every joint's per-frame displacement is compared with
the root's and the largest disagreement is reported. If the pass were not a pure
translation, the before/after difference would not be attributable to it.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from reprojection_refine import rig_positions  # noqa: E402

CONTACT_BAND_M = 0.03
STILL_STEP_M = 0.02         # "the solved take held this foot" to within 2 cm in a frame
DRAG_STEP_M = 0.02          # a held foot moving 2 cm in one frame has been dragged
MIN_RUN = 3                 # frames; shorter stays are a step-through, not a plant
FEET = ("LeftFoot", "RightFoot")
TOES = ("LeftToeBase", "RightToeBase")   # ~6 cm below the ankle: the ground clearance
SPINE = ("Hips", "Head")


def up_axis(bones, frames) -> int:
    """The world axis the rig stands along, taken from its own hips-to-head direction."""
    index = {name: i for i, name in enumerate(bones)}
    for name in SPINE:
        if name not in index:
            raise SystemExit("no %s joint to orient the rig by" % name)
    span = (frames[:, index[SPINE[1]]] - frames[:, index[SPINE[0]]]).mean(axis=0)
    axis = int(np.argmax(np.abs(span)))
    share = abs(float(span[axis])) / max(float(np.linalg.norm(span)), 1e-9)
    if share < 0.7:
        raise SystemExit("the rig does not stand along one axis (hips-head span is %.0f%% "
                         "along axis %d)" % (100 * share, axis))
    return axis


def planar(points, axis):
    """(frames, 2) positions on the floor plane."""
    return np.delete(points, axis, axis=-1)


def contact(heights, band=CONTACT_BAND_M) -> tuple:
    """(on-floor mask, floor) for one foot's vertical series."""
    floor = float(np.percentile(heights, 5))
    return heights <= floor + band, floor


def runs_of(mask) -> list:
    runs, start = [], None
    for i, flag in enumerate(mask):
        if flag and start is None:
            start = i
        elif not flag and start is not None:
            runs.append((start, i - 1))
            start = None
    if start is not None:
        runs.append((start, len(mask) - 1))
    return [run for run in runs if run[1] - run[0] + 1 >= MIN_RUN]


def steps_along(points, indices):
    """Horizontal step between each consecutive pair of frames."""
    return np.array([float(np.linalg.norm(points[i] - points[i - 1])) for i in indices])


def stats(steps, lifts) -> dict:
    """What one variant did on the contact frames: how far, and how it rose."""
    if not len(steps):
        return {}
    return {
        "slide_path_m": round(float(steps.sum()), 4),
        "step_mm_mean": round(1000 * float(steps.mean()), 2),
        "lift_mm_mean": round(1000 * float(lifts.mean()), 2),
    }


def foot_report(height_b, points_b, height_a, points_a, runs) -> dict:
    """Both variants on one foot, over the before take's contact runs.

    `quiet_before` is the frames the solved take held still. They are chosen on the before
    variant, so the correction cannot pick the frames its effect is read off, and a foot
    it drags out of a plant shows up as `after_drag_frames` rather than as a slide average.
    """
    indices = [i for first, last in runs for i in range(first + 1, last + 1)]
    steps_b = steps_along(points_b, indices)
    steps_a = steps_along(points_a, indices)
    lifts_b = np.array([abs(float(height_b[i] - height_b[i - 1])) for i in indices])
    lifts_a = np.array([abs(float(height_a[i] - height_a[i - 1])) for i in indices])
    quiet = steps_b <= STILL_STEP_M
    report = {
        "before": stats(steps_b, lifts_b),
        "after": stats(steps_a, lifts_a),
        "quiet_before": {
            "frames": int(quiet.sum()),
            "before_mm_mean": round(1000 * float(steps_b[quiet].mean()), 2) if quiet.any() else 0.0,
            "after_mm_mean": round(1000 * float(steps_a[quiet].mean()), 2) if quiet.any() else 0.0,
            "after_drag_frames": int((steps_a[quiet] > DRAG_STEP_M).sum()),
            "lift_after_mm_mean": round(1000 * float(lifts_a[quiet].mean()), 2)
                                  if quiet.any() else 0.0,
        },
    }
    if report["before"] and report["after"]:
        report["delta"] = {"step_mm": round(report["after"]["step_mm_mean"]
                                             - report["before"]["step_mm_mean"], 2)}
    return report


def compare(before, after, axis) -> dict:
    """Per-foot before/after over the before take's contact frames, and the correction."""
    bones = before[0]
    index = {name: i for i, name in enumerate(bones)}
    for name in FEET:
        if name not in index:
            raise SystemExit("no %s joint" % name)
    b_frames, a_frames = before[1], after[1]
    if len(b_frames) != len(a_frames):
        raise SystemExit("the two renders differ in length (%d vs %d frames)"
                         % (len(b_frames), len(a_frames)))

    # The correction as a rigid offset per frame, and as the motion it *adds* between
    # frames - the offset is what moves the body away from the solved take, the step is
    # what a planted foot is dragged by. Both are checked to be the root's alone.
    offset = a_frames - b_frames
    root = index[SPINE[0]]
    spread = float(np.abs(offset - offset[:, root:root + 1]).max())
    step = np.diff(offset, axis=0)
    added_h = np.r_[0.0, np.linalg.norm(planar(step[:, root], axis), axis=-1)]
    added_v = np.r_[0.0, np.abs(step[:, root, axis])]
    offset_h = np.linalg.norm(planar(offset[:, root], axis), axis=-1)
    offset_v = np.abs(offset[:, root, axis])
    on_floor_any = np.zeros(len(b_frames), dtype=bool)

    feet = {}
    for name in FEET:
        height_b = b_frames[:, index[name], axis]
        height_a = a_frames[:, index[name], axis]
        mask, floor_b = contact(height_b)
        mask_a, floor_a = contact(height_a)
        on_floor_any |= mask
        feet[name] = {
            "floor_m": round(floor_b, 4),
            "after_floor_m": round(floor_a, 4),
            "on_floor_frames": int(mask.sum()),
            "after_on_floor_frames": int(mask_a.sum()),
            "after_lowest_m": round(float(height_a.min()), 4),
            "before_lowest_m": round(float(height_b.min()), 4),
        }
        feet[name].update(foot_report(
            height_b, planar(b_frames[:, index[name]], axis),
            height_a, planar(a_frames[:, index[name]], axis), runs_of(mask)))

    return {
        "frames": int(len(b_frames)),
        "up_axis": "xyz"[axis],
        "bones": len(bones),
        "correction": {
            "rigid_max_deviation_mm": round(1000 * spread, 3),
            "offset_m_max": round(float(offset_h.max()), 4),
            "offset_vertical_m_max": round(float(offset_v.max()), 4),
            "step_mm_mean": round(1000 * float(added_h[1:].mean()), 2),
            "vertical_step_mm_mean": round(1000 * float(added_v[1:].mean()), 2),
            "vertical_step_mm_max": round(1000 * float(added_v.max()), 2),
            "step_mm_mean_on_floor": round(1000 * float(added_h[on_floor_any].mean()), 2)
                                     if on_floor_any.any() else 0.0,
            "share_of_step_on_floor": round(
                float(added_h[on_floor_any].sum()) / max(float(added_h.sum()), 1e-9), 3),
        },
        "clearance": clearance(b_frames, a_frames, index, axis),
        "feet": feet,
    }


def clearance(b_frames, a_frames, index, axis) -> dict:
    """How close the ball of each foot comes to the floor (BVH Y=0) in each variant."""
    out = {}
    for name in TOES:
        if name not in index:
            continue
        before = b_frames[:, index[name], axis]
        after = a_frames[:, index[name], axis]
        out[name] = {
            "lowest_m_before": round(float(before.min()), 4),
            "lowest_m_after": round(float(after.min()), 4),
            "below_floor_frames_before": int((before < 0).sum()),
            "below_floor_frames_after": int((after < 0).sum()),
            "within_2cm_frames_before": int((before < 0.02).sum()),
            "within_2cm_frames_after": int((after < 0.02).sum()),
        }
    return out


def reading(result) -> str:
    """One line: what the correction did to the feet it should have left alone."""
    parts = []
    for name, foot in result["feet"].items():
        quiet = foot.get("quiet_before") or {}
        if not quiet.get("frames"):
            parts.append("%s: no held frames" % name)
            continue
        parts.append("%s held %d frames %.1f -> %.1f mm/frame (%d now dragging)"
                     % (name, quiet["frames"], quiet["before_mm_mean"],
                        quiet["after_mm_mean"], quiet["after_drag_frames"]))
    return ("%s; correction adds %.1f mm/frame of root motion on floor frames (%.0f%% of "
            "its motion, offset peaks at %.1f cm)" % (
                "; ".join(parts), result["correction"]["step_mm_mean_on_floor"],
                100 * result["correction"]["share_of_step_on_floor"],
                100 * result["correction"]["offset_m_max"]))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--before", required=True, type=Path, help="FBX of the take as solved")
    ap.add_argument("--after", required=True, type=Path, help="FBX of the corrected take")
    ap.add_argument("--fps", type=float, default=30.0)
    ap.add_argument("--label", default="")
    ap.add_argument("--json", type=Path)
    args = ap.parse_args()

    before = rig_positions(args.before, args.fps)
    after = rig_positions(args.after, args.fps)
    axis = up_axis(*before)
    result = {
        "label": args.label or args.before.stem,
        "before": str(args.before),
        "after": str(args.after),
        "fps": args.fps,
    }
    result.update(compare(before, after, axis))

    print("%s: %d frames, %s-up rig, contact band %.0f cm, run >= %d frames, held <= %.0f mm"
          % (result["label"], result["frames"], "xyz"[axis].upper(),
             100 * CONTACT_BAND_M, MIN_RUN, 1000 * STILL_STEP_M))
    for name, foot in result["feet"].items():
        if not foot.get("before"):
            print("  %-10s never on the floor for a run" % name)
            continue
        b, a = foot["before"], foot["after"]
        quiet = foot["quiet_before"]
        print("  %-10s floor %.3f -> %.3f m, lowest %.3f -> %.3f m, on floor %d -> %d frames"
              % (name, foot["floor_m"], foot["after_floor_m"], foot["before_lowest_m"],
                 foot["after_lowest_m"], foot["on_floor_frames"], foot["after_on_floor_frames"]))
        print("             on floor      %5.1f -> %5.1f mm/frame   path %5.3f -> %5.3f m"
              "   lift %4.1f -> %4.1f mm/frame"
              % (b["step_mm_mean"], a["step_mm_mean"], b["slide_path_m"], a["slide_path_m"],
                 b["lift_mm_mean"], a["lift_mm_mean"]))
        print("             held (<=%.0fmm) %5.1f -> %5.1f mm/frame on %d frames,"
              " %d/%d now dragging, lift %4.1f mm"
              % (1000 * STILL_STEP_M, quiet["before_mm_mean"], quiet["after_mm_mean"],
                 quiet["frames"], quiet["after_drag_frames"], quiet["frames"],
                 quiet["lift_after_mm_mean"]))
    for name, toe in result["clearance"].items():
        print("  %-10s lowest %6.3f -> %6.3f m from the floor (Y=0); on the floor"
              " (<2 cm) %d -> %d frames, through it %d -> %d"
              % (name, toe["lowest_m_before"], toe["lowest_m_after"],
                 toe["within_2cm_frames_before"], toe["within_2cm_frames_after"],
                 toe["below_floor_frames_before"], toe["below_floor_frames_after"]))
    corr = result["correction"]
    print("  correction: rigid to %.3f mm; offset peaks %.1f cm (vertical %.1f cm); adds"
          " %.1f mm/frame (vertical %.1f, peak %.1f) overall, %.1f on floor frames"
          " (%.0f%% of its motion)"
          % (corr["rigid_max_deviation_mm"], 100 * corr["offset_m_max"],
             100 * corr["offset_vertical_m_max"], corr["step_mm_mean"],
             corr["vertical_step_mm_mean"], corr["vertical_step_mm_max"],
             corr["step_mm_mean_on_floor"], 100 * corr["share_of_step_on_floor"]))
    print("  reading: %s" % reading(result))
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n",
                             encoding="utf-8")
        print("  report: %s" % args.json)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
