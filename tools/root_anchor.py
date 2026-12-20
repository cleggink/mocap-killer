#!/usr/bin/env python3
"""Measure D11 on a take: what its placement does, and what anchoring would do.

    ./runtime_exmr/bin/python ../tools/root_anchor.py \
        --project out/stage_runs/user_test_before_anchor \
        --json out/stage_runs/root_anchor_user_test.json

`--project` holds `exmr_results.pt` and the `scene_camera.json` the take is delivered
with, so the anchoring here goes through the same transform and the same solver
(`mocap/root_anchor.offsets`) the placement stage uses: the numbers printed are the
delivered geometry, not a camera-space approximation of it. Prints the image-plane
error between the pelvis and the tracked hip, and the drift numbers
`tools/root_drift.py` reports, before and after.

Exit 0 anchored and reported; exit 2 nothing to anchor from (no camera, or fewer than
five frames with a tracked hip).
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "_rgbmocap"))
from mocap import root_anchor  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--project", required=True, type=Path,
                        help="directory holding exmr_results.pt and scene_camera.json")
    parser.add_argument("--pose", type=Path, default=None)
    parser.add_argument("--track", default=None)
    parser.add_argument("--smooth", type=int, default=root_anchor.SMOOTH_FRAMES,
                        help="median width of the placement correction, in frames")
    parser.add_argument("--json", type=Path, default=None)
    parser.add_argument("--out-npz", type=Path, default=None)
    args = parser.parse_args()

    import torch

    camera = root_anchor.load_world_to_camera(args.project)
    if camera is None:
        print(f"no scene_camera.json in {args.project}: run the scene camera stage first",
              file=sys.stderr)
        return 2

    results = torch.load(args.project / "exmr_results.pt",
                         map_location="cpu", weights_only=False, mmap=True)
    joints = np.asarray(results["joints_global"])
    if joints.ndim == 4:
        joints = joints[0]
    boxes = results.get("bbx_xyxy")
    if isinstance(boxes, np.ndarray) and boxes.ndim == 3:
        boxes = boxes[0]
    pose = json.loads(args.pose.read_text(encoding="utf-8")) if args.pose else None
    track = int(args.track) if args.track is not None else None

    target_x, source = root_anchor.hip_pixels(args.project, pose, len(joints), boxes, track)
    offset, report = root_anchor.offsets(joints, target_x,
                                         np.asarray(results["K_fullimg"]).reshape(-1, 3),
                                         camera, smooth=args.smooth)
    if not report.get("applied"):
        print(json.dumps(report, indent=2))
        print("nothing was anchored", file=sys.stderr)
        return 2

    moved = joints + offset[:, None, :]
    contact = results.get("foot_contact")
    report["hip_source"] = source
    report["drift_before"] = root_anchor.drift(joints[:, 0], contact)
    report["drift_after"] = root_anchor.drift(moved[:, 0], contact)

    print(f"hip source: {source}, applied on {report['applied']}/{report['frames']} frames "
          f"(median {report['smooth_frames']}-frame filter)")
    print(f"pelvis vs tracked hip: {report['image_error_before_rms_px']} px RMS before, "
          f"{report['image_error_after_rms_px']} px after")
    print(f"root correction: median {report['corrected_median_m']} m, "
          f"max {report['corrected_max_m']} m")
    for label in ("drift_before", "drift_after"):
        print(f"  {label}: " + ", ".join(f"{k} {v}" for k, v in report[label].items()))

    if args.json is not None:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    if args.out_npz is not None:
        args.out_npz.parent.mkdir(parents=True, exist_ok=True)
        np.savez_compressed(args.out_npz, joints_global=moved.astype(np.float32))
        print(f"wrote {args.out_npz}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
