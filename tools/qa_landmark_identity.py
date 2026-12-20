#!/usr/bin/env python3
"""MediaPipe landmark comparison with the performer identified per frame.

The pose sidecar's `track` field is a per-detection index inside one video frame,
not a persistent identity: two different men can both appear as `track 0`, and the
first detection can be either of them. Selecting `track == 0` therefore compares
the solved skeleton with whichever body MediaPipe listed first.

This tool selects the performer by the *tracked box* - the one anchor that is
independent of both the solver and MediaPipe - i.e. the detection whose hip
midpoint sits nearest the box centre, and then measures projected-joint error
against that body. It reports how often that is not detection 0, so a number that
was computed with `track == 0` can be judged.

    tools/qa_landmark_identity.py --take <dir> --pose <json> --out <json>
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

import numpy as np

PAIRS = [("Hips", 23, 24), ("LeftUpLeg", 23, None), ("RightUpLeg", 24, None),
         ("LeftLeg", 25, None), ("RightLeg", 26, None),
         ("LeftFoot", 27, None), ("RightFoot", 28, None),
         ("LeftToeBase", 31, None), ("RightToeBase", 32, None),
         ("LeftArm", 11, None), ("RightArm", 12, None),
         ("LeftForeArm", 13, None), ("RightForeArm", 14, None),
         ("LeftHand", 15, None), ("RightHand", 16, None)]

GRADED = ["Hips", "Spine", "Spine1", "Spine2", "Neck", "Head",
          "LeftShoulder", "LeftArm", "LeftForeArm", "LeftHand",
          "RightShoulder", "RightArm", "RightForeArm", "RightHand",
          "LeftUpLeg", "LeftLeg", "LeftFoot", "LeftToeBase",
          "RightUpLeg", "RightLeg", "RightFoot", "RightToeBase"]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--take", required=True, type=Path)
    ap.add_argument("--bvh", type=Path, help="defaults to <take>/motion.bvh")
    ap.add_argument("--pose", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    a = ap.parse_args()

    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from qa_take_frames import fk, parse_bvh, project  # noqa: E402

    joints, frame_time, n_frames, data = parse_bvh(a.bvh or a.take / "motion.bvh")
    joints[0].offset = np.zeros(3)
    world = fk(joints, data)
    cam = json.loads((a.take / "scene_camera.json").read_text(encoding="utf-8"))
    K = np.asarray(cam["K"], dtype=np.float64)
    w2c = np.asarray(cam["world_to_camera"], dtype=np.float64)[:3, :4]
    boxes = np.asarray(np.load(a.take / "tracking.npz", allow_pickle=True)["boxes"], dtype=np.float64)

    pose = json.loads(a.pose.read_text(encoding="utf-8"))
    pw, ph = float(pose["width"]), float(pose["height"])
    fps = float(pose["fps"])
    pframes = pose["frames"]

    def detect(frame_i):
        t = frame_i * frame_time
        src = min(int(round(t * fps)), len(pframes) - 1)
        people = pframes[src].get("people") or []
        out = []
        for p in people:
            hip = p.get("hip_image")
            if hip is None:
                lm = p["landmarks"]
                hip = [(lm[23]["x"] + lm[24]["x"]) / 2 * pw, (lm[23]["y"] + lm[24]["y"]) / 2 * ph]
            else:
                # hip_image is normalized to the frame, not pixels
                hip = [float(hip[0]) * pw, float(hip[1]) * ph]
            out.append((p, hip))
        return out

    per_frame = []
    agree0 = 0
    for fi in range(n_frames):
        x0, y0, x1, y1 = boxes[fi]
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        hy = project(world["Hips"][fi][None, :], K, w2c)[0]
        cands = detect(fi)
        if not cands:
            per_frame.append({"frame": fi + 1, "detections": 0})
            continue
        # choose the detection whose hip is nearest the box centre
        best = min(range(len(cands)), key=lambda k: math.hypot(cands[k][1][0] - cx, cands[k][1][1] - cy))
        p, hip = cands[best]
        lm = p["landmarks"]
        kept = []
        for name, ia, ib in PAIRS:
            la = lm[ia]
            vis = la.get("visibility", 1.0)
            if ib is not None:
                vis = min(vis, lm[ib].get("visibility", 1.0))
            if vis < 0.3:
                continue
            x, y = la["x"] * pw, la["y"] * ph
            if ib is not None:
                x, y = (x + lm[ib]["x"] * pw) / 2, (y + lm[ib]["y"] * ph) / 2
            kept.append((name, world[name][fi], (x, y)))
        if not kept:
            per_frame.append({"frame": fi + 1, "detections": len(cands)})
            continue
        uv = project(np.stack([k[1] for k in kept]), K, w2c)
        ref = np.asarray([k[2] for k in kept], dtype=np.float64)
        d = np.hypot(uv[:, 0] - ref[:, 0], uv[:, 1] - ref[:, 1])
        duv, dref = uv - uv.mean(0), ref - ref.mean(0)
        da = np.hypot(duv[:, 0] - dref[:, 0], duv[:, 1] - dref[:, 1])
        if best == 0:
            agree0 += 1
        per_frame.append({"frame": fi + 1, "detections": len(cands), "chosen": best,
                          "hip_to_chosen_mp": round(float(math.hypot(hip[0] - hy[0], hip[1] - hy[1])), 2),
                          "hip_to_box_centre": round(float(math.hypot(hip[0] - cx, hip[1] - cy)), 2),
                          "pairs": len(kept),
                          "mean_px": round(float(d.mean()), 2),
                          "median_px": round(float(np.median(d)), 2),
                          "max_px": round(float(d.max()), 2),
                          "aligned_mean_px": round(float(da.mean()), 2),
                          "aligned_median_px": round(float(np.median(da)), 2),
                          "worst_joint": kept[int(d.argmax())][0],
                          "box": [round(float(v), 1) for v in (x0, y0, x1, y1)]})
    ok = [r for r in per_frame if r.get("mean_px") is not None]
    m = np.array([r["mean_px"] for r in ok])
    al = np.array([r["aligned_mean_px"] for r in ok])
    out = {
        "frames_compared": len(ok),
        "detection_index_zero_was_performer": agree0,
        "note": "chosen = MediaPipe detection nearest the tracked box centre",
        "mean_px": {"median": round(float(np.median(m)), 2), "p90": round(float(np.percentile(m, 90)), 2),
                    "max": round(float(m.max()), 2),
                    "max_frame": int(ok[int(m.argmax())]["frame"])},
        "aligned_mean_px": {"median": round(float(np.median(al)), 2),
                            "p90": round(float(np.percentile(al, 90)), 2),
                            "max": round(float(al.max()), 2),
                            "max_frame": int(ok[int(al.argmax())]["frame"])},
        "rows": per_frame,
    }
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(out, indent=1), encoding="utf-8")
    print(json.dumps({k: v for k, v in out.items() if k != "rows"}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
