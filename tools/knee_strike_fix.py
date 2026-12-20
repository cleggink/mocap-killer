#!/usr/bin/env python3
"""Set the striking knee's interior angle on chosen BVH frames.

The take's knee was extending late: at the G10 contact frame it read 125.9 deg
where the source pose reads 158.1 deg. This tool edits only the local X rotation
of the knee joint, which is the flexion axis in this Humanoid52 export, and solves
the angle needed at each requested frame. Every other channel is copied verbatim.

    .venv-pose/bin/python tools/knee_strike_fix.py \
        --bvh out/stage_runs/user_test_take/user_test.bvh \
        --out out/stage_runs/dropkick_source_take/dropkick_source_take.bvh \
        --frames 108,109,110,111 --targets 142,142,142,140 \
        --json out/stage_runs/dropkick_source_take/correction.json

The target is an interior knee angle, 180 deg being straight. It is not a free
parameter: the pinned source pose measures 158.1 deg at this contact, and 142
leaves a 16.1 deg margin inside G10's 20 deg strike tolerance. The adjacent
frames are held near the same extension so the correction does not become a
single-frame snap.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import visual_review as review  # noqa: E402
from acceptance_gate import joint_angle  # noqa: E402

SIDES = {
    "left": ("LeftUpLeg", "LeftLeg", "LeftFoot"),
    "right": ("RightUpLeg", "RightLeg", "RightFoot"),
}
AXES = ("X", "Y", "Z")


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def channel_index(joints, joint_name: str, axis: str) -> int:
    """Column of one rotation channel in a BVH motion row."""
    cursor = 0
    for joint in joints:
        if joint.name == joint_name:
            try:
                return cursor + joint.channels.index(axis + "rotation")
            except ValueError:
                raise SystemExit("%s has no %srotation channel" % (joint_name, axis))
        cursor += len(joint.channels)
    raise SystemExit("the BVH has no %s joint" % joint_name)


def knee_angle(joints, row, side: str) -> float:
    upper, knee, ankle = SIDES[side]
    posed = review.fk(joints, row)
    return joint_angle(posed[upper][0], posed[knee][0], posed[ankle][0])


def solve_delta(joints, row, column: int, side: str, target: float) -> float:
    """Rotation delta (degrees) that moves the knee angle to `target`.

    The local X channel is monotone against the interior angle over the range
    this take uses. Scan a bounded delta interval, then bisect the sign change;
    a target outside what the joint can reach is refused rather than clamped.
    """
    base = float(row[column])

    def at(delta: float):
        sample = list(row)
        sample[column] = base + delta
        return knee_angle(joints, sample, side)

    lo, hi = -90.0, 90.0
    angle_lo, angle_hi = at(lo), at(hi)
    if not (min(angle_lo, angle_hi) <= target <= max(angle_lo, angle_hi)):
        raise SystemExit("target %.1f deg is outside the joint's reach [%.1f, %.1f]"
                         % (target, min(angle_lo, angle_hi), max(angle_lo, angle_hi)))
    increasing = angle_hi > angle_lo
    for _ in range(60):
        mid = (lo + hi) / 2.0
        if (at(mid) < target) == increasing:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2.0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--bvh", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--frames", required=True,
                        help="comma-separated 1-based frames to correct")
    parser.add_argument("--targets", required=True,
                        help="comma-separated interior knee angles, one per frame")
    parser.add_argument("--side", choices=tuple(SIDES), default="left")
    parser.add_argument("--axis", choices=AXES, default="X")
    parser.add_argument("--json", type=Path, default=None)
    parser.add_argument("--receipt", type=Path, default=None,
                        help="write the stage receipt G13 reads next to the output")
    args = parser.parse_args()

    frames = [int(value) for value in args.frames.split(",")]
    targets = [float(value) for value in args.targets.split(",")]
    if len(frames) != len(targets):
        raise SystemExit("--frames and --targets must have the same length")

    joints, rows, frame_time = review.parse_bvh(args.bvh)
    if not rows:
        raise SystemExit("%s holds no motion rows" % args.bvh)
    joint = SIDES[args.side][1]
    column = channel_index(joints, joint, args.axis)
    corrections = []
    for frame, target in zip(frames, targets):
        if not 1 <= frame <= len(rows):
            raise SystemExit("frame %d is outside 1..%d" % (frame, len(rows)))
        row = rows[frame - 1]
        before = knee_angle(joints, row, args.side)
        delta = solve_delta(joints, row, column, args.side, target)
        row[column] = float(row[column]) + delta
        after = knee_angle(joints, row, args.side)
        corrections.append({"frame": frame, "joint": joint, "axis": args.axis,
                            "delta_deg": round(delta, 3),
                            "before_deg": round(before, 3),
                            "after_deg": round(after, 3), "target_deg": target})

    text = args.bvh.read_text()
    head, body = text.split("MOTION", 1)
    lines = body.splitlines(keepends=True)
    numeric = [i for i, line in enumerate(lines)
               if line.strip() and line.strip()[0] in "-0123456789."]
    if len(numeric) != len(rows):
        raise SystemExit("%s declares %d motion lines for %d rows"
                         % (args.bvh, len(numeric), len(rows)))
    for frame, row in enumerate(rows):
        line = lines[numeric[frame]]
        ending = line[len(line.rstrip("\r\n")):]
        lines[numeric[frame]] = " ".join("%.12g" % value for value in row) + ending
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(head + "MOTION" + "".join(lines))

    report = {
        "source_bvh": str(args.bvh),
        "source_sha256": sha256(args.bvh),
        "output_bvh": str(args.out),
        "output_sha256": sha256(args.out),
        "frame_time": frame_time,
        "corrections": corrections,
    }
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(report, indent=2) + "\n")
    if args.receipt:
        stat = args.out.stat()
        receipt = {
            "stage": "knee_strike_fix",
            "tool": "tools/knee_strike_fix.py",
            "source_bvh": str(args.bvh),
            "source_sha256": report["source_sha256"],
            "outputs": {args.out.name: [stat.st_size, stat.st_mtime_ns]},
            "corrections": corrections,
        }
        args.receipt.parent.mkdir(parents=True, exist_ok=True)
        args.receipt.write_text(json.dumps(receipt, indent=2) + "\n")
    for item in corrections:
        print("f%d %s %s %+.2f deg: %.2f -> %.2f (target %.1f)"
              % (item["frame"], item["joint"], item["axis"], item["delta_deg"],
                 item["before_deg"], item["after_deg"], item["target_deg"]))
    print("WROTE", args.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
