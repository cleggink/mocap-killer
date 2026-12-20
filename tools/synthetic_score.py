#!/usr/bin/env python3
"""Score a solved take against the motion that was rendered, not against a pose model.

`tools/synthetic_take.py` films a mannequin driven by a known BVH and writes the joint
positions per frame. Running the real solver on that footage gives the one number this
project has never had: how far the exported body is from the truth, with no MediaPipe and
no camera estimate in the way.

    .venv-pose/bin/python tools/synthetic_score.py \
        --truth out/stage_runs/synth_truth.json --motion out/stage_runs/synth/exmr_synth.fbx \
        --json out/stage_runs/synth_score.json

Two measurements, both camera-free once the export is loaded as bone positions:

    joint error   every shared joint is compared with the truth after one similarity
                  transform for the whole take (the solver's world origin, scale and
                  orientation are arbitrary by construction), reported in millimetres
    joint angles  hip-knee-ankle, hip-ankle-toe and shoulder-elbow-wrist per frame, which
                  need no alignment at all and are what a "bent knee" defect is measured in

A BVH is read through Blender (`--motion` may be a .bvh or an .fbx) with the gate's own
joint dump, so the numbers here and G10's see the same skeleton.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from acceptance_gate import BLENDER_JOINTS3D, blender_json  # noqa: E402

TRIPLETS = {
    "left_knee": ("LeftUpLeg", "LeftLeg", "LeftFoot"),
    "right_knee": ("RightUpLeg", "RightLeg", "RightFoot"),
    "left_ankle": ("LeftLeg", "LeftFoot", "LeftToeBase"),
    "right_ankle": ("RightLeg", "RightFoot", "RightToeBase"),
    "left_elbow": ("LeftArm", "LeftForeArm", "LeftHand"),
    "right_elbow": ("RightArm", "RightForeArm", "RightHand"),
}


def angle(a, b, c):
    first, second = a - b, c - b
    cosine = first @ second / max(float(np.linalg.norm(first) * np.linalg.norm(second)), 1e-9)
    return float(np.degrees(np.arccos(max(-1.0, min(1.0, cosine)))))


def similarity_fit(source, target):
    """One uniform scale, rotation and translation taking source onto target."""
    source_mean = source.mean(0)
    target_mean = target.mean(0)
    shifted_source = source - source_mean
    shifted_target = target - target_mean
    u, _, vt = np.linalg.svd(shifted_source.T @ shifted_target)
    rotation = u @ vt
    if np.linalg.det(rotation) < 0:
        u[:, -1] *= -1
        rotation = u @ vt
    scale = float((shifted_target * (shifted_source @ rotation)).sum()
                  / max((shifted_source ** 2).sum(), 1e-9))
    return scale, rotation, target_mean - scale * (rotation @ source_mean)


def load_export(path: Path, fps: float):
    if path.suffix.lower() not in (".bvh", ".fbx"):
        raise SystemExit("expected a .bvh or .fbx, got %s" % path.suffix)
    result, err = blender_json(BLENDER_JOINTS3D, [path, fps])
    if result is None:
        raise SystemExit("Blender could not read %s: %s" % (path, err))
    if result.get("error"):
        raise SystemExit("%s: %s" % (path, result["error"]))
    bones = result["bones"]
    index = {name: i for i, name in enumerate(bones)}
    return np.asarray(result["frames"], dtype=float), index


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--truth", required=True, type=Path)
    ap.add_argument("--motion", required=True, type=Path)
    ap.add_argument("--fps", type=float, default=30.0)
    ap.add_argument("--json", type=Path, default=None)
    args = ap.parse_args()

    truth = json.loads(args.truth.read_text())
    frames = truth["truth"]
    export, index = load_export(args.motion, args.fps)
    usable = [name for name in frames[0] if name in index]
    if not usable:
        raise SystemExit("%s shares none of its %d bones with the truth"
                         % (args.motion.name, len(index)))
    export_array = np.array([[export[f, index[name]] for name in usable]
                             for f in range(min(len(export), len(frames)))], dtype=float)
    truth_array = np.array([[frame[name] for name in usable] for frame in frames[:len(export_array)]],
                           dtype=float)

    scale, rotation, offset = similarity_fit(truth_array.reshape(-1, 3),
                                             export_array.reshape(-1, 3))
    aligned = truth_array.reshape(-1, 3) @ (scale * rotation).T + offset
    error = np.linalg.norm(aligned - export_array.reshape(-1, 3), axis=1) * 1000.0
    per_joint = {name: float(np.median(error[i::len(usable)]))
                 for i, name in enumerate(usable)}

    rows = {}
    for label, (first, middle, last) in TRIPLETS.items():
        if not all(name in index for name in (first, middle, last)):
            continue
        truth_angle = np.array([angle(np.array(frame[first]), np.array(frame[middle]),
                                      np.array(frame[last])) for frame in frames])
        export_angle = np.array([angle(export[f, index[first]], export[f, index[middle]],
                                       export[f, index[last]])
                                 for f in range(len(export_array))])
        difference = export_angle - truth_angle
        rows[label] = {
            "truth_median_deg": round(float(np.median(truth_angle)), 1),
            "export_median_deg": round(float(np.median(export_angle)), 1),
            "error_median_deg": round(float(np.median(np.abs(difference))), 1),
            "error_p90_deg": round(float(np.percentile(np.abs(difference), 90)), 1),
            "error_max_deg": round(float(np.max(np.abs(difference))), 1),
            "max_truth_deg": round(float(truth_angle.max()), 1),
            "max_export_deg": round(float(export_angle.max()), 1),
            "peak_frame": int(np.argmax(truth_angle)) + 1,
            "series": [round(float(v), 1) for v in difference],
            "truth_series": [round(float(v), 1) for v in truth_angle],
            "export_series": [round(float(v), 1) for v in export_angle],
        }

    report = {
        "truth": str(args.truth), "motion": str(args.motion),
        "frames_compared": int(len(export_array)),
        "joints_compared": len(usable),
        "similarity_fit": {"scale": round(scale, 4),
                           "rotation_det": round(float(np.linalg.det(rotation)), 4)},
        "joint_error_mm": {"median": round(float(np.median(error)), 1),
                           "p90": round(float(np.percentile(error, 90)), 1),
                           "max": round(float(np.max(error)), 1),
                           "per_joint_median": {k: round(v, 1) for k, v in per_joint.items()}},
        "joint_angles": rows,
    }

    print("== %s vs %s" % (args.motion.name, args.truth.name))
    print("%d frames, %d joints, similarity scale %.3f" % (len(export_array), len(usable), scale))
    print("joint error: median %.1f mm, p90 %.1f mm, max %.1f mm"
          % (report["joint_error_mm"]["median"], report["joint_error_mm"]["p90"],
             report["joint_error_mm"]["max"]))
    worst = sorted(per_joint.items(), key=lambda kv: -kv[1])[:5]
    print("worst joints (median mm): %s"
          % ", ".join("%s %.0f" % (k, v) for k, v in worst))
    for label, row in rows.items():
        print("  %-12s truth %.0f-%0.0f deg, export %.0f-%0.0f deg, error median %.1f p90 %.1f max %.1f"
              % (label, min(row["truth_series"]), max(row["truth_series"]),
                 min(row["export_series"]), max(row["export_series"]),
                 row["error_median_deg"], row["error_p90_deg"], row["error_max_deg"]))
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(report, indent=2) + "\n")
        print("WROTE %s" % args.json)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
