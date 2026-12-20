#!/usr/bin/env python3
"""Audit a vertical refit of a take without trusting the refining tool.

Revision 2 of the 24 Nov take claims one thing changed: the root's Y position
channel, 163 values. This script tests that claim from the bytes and then grades
the result with the same independent kinematics the §20 grade used.

  bytes     hierarchy identical, motion block identical token for token except
            one column; how many values changed, and which column.
  kinematics  own FK of both files: apex, standing hip, per-frame steps, peak
            vertical acceleration, lowest graded joint, lowest foot joint,
            airborne frames. Not read from the refit's report.
  provenance  the observation the refit was fitted to (`exmr_keypoints.pt`) is
            re-read here: coordinate space, whether the hip keypoints land on the
            performer MediaPipe sees for that frame, and the per-frame offset it
            implies - compared with the report's own `obs` column.
  stills    each still diffed against its own source frame: the drawn overlay is
            everything that differs, so every projected joint of the *fixed* BVH
            must have drawn ink on it, and the *solved* BVH's joints must not.
  slide     planted-foot horizontal speed, now that there is a plant to measure.

    .venv-pose/bin/python tools/qa_refit_audit.py --out out/qa_1124/refit_audit.json
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

import numpy as np

PROJECT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT / "tools"))
from qa_take_overlay import fk, parse_bvh, project  # noqa: E402

TAKE = PROJECT / ("_rgbmocap/_fresh_1124/exmr/exmr/people/"
                  "01180702102c4ad586e0c89772dfe9d4/person_0002/takes/"
                  "000000000_000000163")
GRADED = ["Hips", "Spine", "Spine1", "Spine2", "Neck", "Head",
          "LeftShoulder", "LeftArm", "LeftForeArm", "LeftHand",
          "RightShoulder", "RightArm", "RightForeArm", "RightHand",
          "LeftUpLeg", "LeftLeg", "LeftFoot", "LeftToeBase",
          "RightUpLeg", "RightLeg", "RightFoot", "RightToeBase"]
FEET = ("LeftFoot", "RightFoot", "LeftToeBase", "RightToeBase")

GROUPS = {"hips": ((11, 12), ("LeftUpLeg", "RightUpLeg")),
          "knees": ((13, 14), ("LeftLeg", "RightLeg")),
          "ankles": ((15, 16), ("LeftFoot", "RightFoot")),
          "shoulders": ((5, 6), ("LeftArm", "RightArm")),
          "nose": ((0,), ("Head",))}
MIN_CONF = 0.30


def world_of(path: Path):
    joints, frame_time, n, data = parse_bvh(path)
    joints[0].offset = np.zeros(3)          # exporter writes absolute root position
    return fk(joints, data), frame_time, n


def byte_audit(old: Path, new: Path):
    a = old.read_text(encoding="utf-8").splitlines()
    b = new.read_text(encoding="utf-8").splitlines()
    ia, ib = a.index("MOTION"), b.index("MOTION")
    hierarchy_identical = a[: ia + 1] == b[: ib + 1]
    # header (Frames:, Frame Time:) then one row per frame
    head_a, head_b = a[ia + 1: ia + 3], b[ib + 1: ib + 3]
    rows_a, rows_b = a[ia + 3:], b[ib + 3:]
    changed_cols: dict[int, int] = {}
    changed_rows = 0
    length_mismatch = []
    for fi, (ra, rb) in enumerate(zip(rows_a, rows_b)):
        ta, tb = ra.split(), rb.split()
        if len(ta) != len(tb):
            length_mismatch.append(fi + 1)
            continue
        diffs = [i for i, (x, y) in enumerate(zip(ta, tb)) if x != y]
        if diffs:
            changed_rows += 1
        for i in diffs:
            changed_cols[i] = changed_cols.get(i, 0) + 1
    max_delta = 0.0
    per_row_delta = []
    for ra, rb in zip(rows_a, rows_b):
        ta, tb = ra.split(), rb.split()
        if len(ta) < 2:
            continue
        d = abs(float(tb[1]) - float(ta[1]))
        per_row_delta.append(d)
        max_delta = max(max_delta, d)
    return {
        "lines": [len(a), len(b)],
        "hierarchy_and_motion_header_identical": bool(hierarchy_identical and head_a == head_b),
        "rows": [len(rows_a), len(rows_b)],
        "rows_changed": changed_rows,
        "columns_changed": {str(k): v for k, v in sorted(changed_cols.items())},
        "row_length_mismatch": length_mismatch,
        "max_root_y_delta_m": round(max_delta, 6),
        "root_y_delta_median_m": round(float(np.median(per_row_delta)), 6),
        "header_a": head_a, "header_b": head_b,
    }


def kinematics(world, n, fps):
    hip = world["Hips"][:, 1]
    low = np.array([min(world[j][f][1] for j in GRADED) for f in range(n)])
    foot = np.array([min(world[j][f][1] for j in FEET) for f in range(n)])
    step = np.abs(np.diff(hip))
    acc = (hip[:-2] - 2.0 * hip[1:-1] + hip[2:]) * (fps ** 2)
    return {
        "hip_min": round(float(hip.min()), 4),
        "hip_max": round(float(hip.max()), 4),
        "hip_max_frame": int(hip.argmax()) + 1,
        "hip_standing_f001": round(float(hip[0]), 4),
        "rise_above_standing": round(float(hip.max() - hip[0]), 4),
        "step_max": round(float(step.max()), 4),
        "step_max_at": "f%d->f%d" % (int(step.argmax()) + 1, int(step.argmax()) + 2),
        "step_median": round(float(np.median(step)), 4),
        "step_p95": round(float(np.percentile(step, 95)), 4),
        "step_top5": sorted(
            ({"pair": "f%d->f%d" % (i + 1, i + 2), "m": round(float(step[i]), 4)}
             for i in range(len(step))), key=lambda r: -r["m"])[:5],
        "vertical_accel_max_g": round(float(np.abs(acc).max() / 9.81), 2),
        "vertical_accel_max_at": "f%d" % (int(np.abs(acc).argmax()) + 2),
        "lowest_joint_min": round(float(low.min()), 4),
        "lowest_joint_min_frame": int(low.argmin()) + 1,
        "lowest_joint_median": round(float(np.median(low)), 4),
        "lowest_joint_frames_below_minus_1cm": [int(i) + 1 for i in np.flatnonzero(low < -0.01)],
        "lowest_joint_frames_below_minus_2cm": [int(i) + 1 for i in np.flatnonzero(low < -0.02)],
        "lowest_joint_frames_above_5cm": [int(i) + 1 for i in np.flatnonzero(low > 0.05)],
        "lowest_foot_min": round(float(foot.min()), 4),
        "lowest_foot_median": round(float(np.median(foot)), 4),
        "airborne_frames_foot_over_5cm": [int(i) + 1 for i in np.flatnonzero(foot > 0.05)],
        "low": low, "foot": foot, "hip": hip,
    }


def foot_slide(world, foot_low, n, fps, thresh=0.03):
    """Horizontal speed of the foot that is lowest, on frames that foot is planted."""
    out = []
    for f in range(1, n):
        if foot_low[f] > thresh or foot_low[f - 1] > thresh:
            continue
        j = min(FEET, key=lambda k: world[k][f][1])
        d = world[j][f][:3] - world[j][f - 1][:3]
        out.append((f, j, float(math.hypot(d[0], d[2])) * fps))
    if not out:
        return {}
    v = np.array([o[2] for o in out])
    worst = max(out, key=lambda o: o[2])
    return {"frames": len(out), "median_m_s": round(float(np.median(v)), 3),
            "p90_m_s": round(float(np.percentile(v, 90)), 3),
            "max_m_s": round(float(v.max()), 3),
            "worst": "f%d->f%d %s %.2f m/s" % (worst[0], worst[0] + 1, worst[1], worst[2])}


def offset_observations(world, kp, K, w2c, n):
    out = {name: np.full(n, np.nan) for name in GROUPS}
    for f in range(n):
        for name, (keys, joints) in GROUPS.items():
            vals = []
            for k, joint in zip(keys, joints):
                if kp[f, k, 2] < MIN_CONF:
                    continue
                p = world[joint][f]
                uv = project(p[None, :], K, w2c)[0]
                up = project((p + np.array([0.0, 1.0, 0.0]))[None, :], K, w2c)[0]
                dvdy = float(up[1] - uv[1])
                if abs(dvdy) < 1e-6:
                    continue
                vals.append((kp[f, k, 1] - uv[1]) / dvdy)
            if vals:
                out[name][f] = float(np.median(vals))
    return out


def keypoint_audit(take: Path, world_old, n, K, w2c, boxes, pose_path, report_rows):
    import torch
    kp = torch.load(str(take / "exmr_keypoints.pt"), map_location="cpu", weights_only=False)
    kp = np.asarray(kp.detach().cpu() if hasattr(kp, "detach") else kp, dtype=np.float64)
    x = kp[:, :, 0]
    y = kp[:, :, 1]
    c = kp[:, :, 2]
    seen = c >= MIN_CONF
    hip_kp = np.stack([(kp[:, 11, 0] + kp[:, 12, 0]) / 2, (kp[:, 11, 1] + kp[:, 12, 1]) / 2], 1)
    hip_c = np.minimum(kp[:, 11, 2], kp[:, 12, 2])

    # MediaPipe's performer for each frame, chosen by the tracked box (20.6)
    pose = json.loads(Path(pose_path).read_text(encoding="utf-8"))
    pw, ph, fps = float(pose["width"]), float(pose["height"]), float(pose["fps"])
    agree = []
    for fi in range(n):
        x0, y0, x1, y1 = boxes[fi]
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        src = min(int(round(fi / 30.0 * fps)), len(pose["frames"]) - 1)
        people = pose["frames"][src].get("people") or []
        if not people or hip_c[fi] < MIN_CONF:
            continue
        best = None
        for p in people:
            lm = p["landmarks"]
            hx = (lm[23]["x"] + lm[24]["x"]) / 2 * pw
            hy = (lm[23]["y"] + lm[24]["y"]) / 2 * ph
            d = math.hypot(hx - cx, hy - cy)
            if best is None or d < best[0]:
                best = (d, hx, hy)
        d = math.hypot(hip_kp[fi, 0] - best[1], hip_kp[fi, 1] - best[2])
        agree.append((fi + 1, d))
    ad = np.array([a[1] for a in agree])

    obs = offset_observations(world_old, kp, K, w2c, n)
    hip_before = world_old["Hips"][:, 1]
    y_obs = hip_before + obs["hips"]
    rep = np.array([r["obs"] if r["obs"] is not None else np.nan for r in report_rows])
    resid = np.abs(y_obs - rep)
    return {
        "shape": list(kp.shape),
        "x_range": [round(float(x[seen].min()), 2), round(float(x[seen].max()), 2)],
        "y_range": [round(float(y[seen].min()), 2), round(float(y[seen].max()), 2)],
        "conf_range": [round(float(c[seen].min()), 3), round(float(c[seen].max()), 3)],
        "frames_with_hip_keypoints": int((hip_c >= MIN_CONF).sum()),
        "hip_keypoint_vs_mediapipe_px": {
            "frames": len(agree),
            "median": round(float(np.median(ad)), 2),
            "p90": round(float(np.percentile(ad, 90)), 2),
            "max": round(float(ad.max()), 2),
            "over_60px": [f for f, d in agree if d > 60][:12],
        },
        "report_obs_reproduced_max_abs_m": round(float(np.nanmax(resid)), 4),
        "report_obs_reproduced_frames_over_1mm": int((resid > 0.001).sum()),
        "obs_range_m": [round(float(np.nanmin(y_obs)), 4), round(float(np.nanmax(y_obs)), 4)],
    }


def still_audit(stills: Path, video: Path, world_new, world_old, n, K, w2c):
    import cv2
    cap = cv2.VideoCapture(str(video))
    if not cap.isOpened():
        raise SystemExit(f"cannot open {video}")
    new_hits, old_hits = [], []
    bg = []
    per_frame = []
    for fi in range(n):
        ok, base = cap.read()
        if not ok:
            break
        img = cv2.imread(str(stills / f"f{fi + 1:03d}.png"))
        if img is None or img.shape != base.shape:
            per_frame.append({"frame": fi + 1, "error": "missing or size mismatch"})
            new_hits.append(0)
            old_hits.append(0)
            continue
        diff = np.abs(img.astype(np.int16) - base.astype(np.int16)).max(axis=2)
        body = diff[:650]                      # exclude the text bar
        bg.append(float((body < 12).mean()))
        uvn = project(np.stack([world_new[j][fi] for j in GRADED]), K, w2c)
        uvo = project(np.stack([world_old[j][fi] for j in GRADED]), K, w2c)

        def hits(uv):
            k = 0
            for u, v in uv:
                ui, vi = int(round(u)), int(round(v))
                if vi < 0 or vi >= 650 or ui < 5 or ui >= body.shape[1] - 5:
                    continue
                if (body[vi - 5:vi + 6, ui - 5:ui + 6] > 40).any():
                    k += 1
            return k

        hn, ho = hits(uvn), hits(uvo)
        new_hits.append(hn)
        old_hits.append(ho)
        per_frame.append({"frame": fi + 1, "new": hn, "old": ho,
                          "shift_px": round(float(np.median(uvn[:, 1] - uvo[:, 1])), 1)})
    cap.release()
    nh, oh = np.array(new_hits), np.array(old_hits)
    return {
        "frames": len(per_frame),
        "background_identical_fraction_median": round(float(np.median(bg)), 4),
        "joints_with_ink": {
            "fixed_bvh": {"median": float(np.median(nh)), "min": int(nh.min()),
                          "frames_all22": int((nh == 22).sum()),
                          "frames_under18": [int(i) + 1 for i in np.flatnonzero(nh < 18)]},
            "solved_bvh": {"median": float(np.median(oh)), "min": int(oh.min()),
                           "frames_all22": int((oh == 22).sum())},
        },
        "median_vertical_shift_px": round(float(np.median([p.get("shift_px", 0) for p in per_frame])), 1),
        "worst_new_frames": sorted(per_frame, key=lambda p: p.get("new", 99))[:8],
        "rows": per_frame,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--take", type=Path, default=TAKE)
    ap.add_argument("--stills", type=Path, default=PROJECT / "out/fresh_mocap_1124/overlay")
    ap.add_argument("--pose", type=Path, default=PROJECT / "out/fresh_mocap_1124/dropkick_pose.json")
    ap.add_argument("--report", type=Path,
                    default=PROJECT / "out/fresh_mocap_1124/vertical_refit.json")
    ap.add_argument("--out", required=True, type=Path)
    a = ap.parse_args()

    take = a.take
    old_p, new_p = take / "motion.bvh", take / "motion_fix.bvh"
    w_old, frame_time, n = world_of(old_p)
    w_new, ft2, n2 = world_of(new_p)
    fps = 1.0 / frame_time
    assert n == n2, (n, n2)

    cam = json.loads((take / "scene_camera.json").read_text(encoding="utf-8"))
    K = np.asarray(cam["K"], dtype=np.float64)
    w2c = np.asarray(cam["world_to_camera"], dtype=np.float64)[:3, :4]
    boxes = np.asarray(np.load(take / "tracking.npz", allow_pickle=True)["boxes"], dtype=np.float64)

    kin_old = kinematics(w_old, n, fps)
    kin_new = kinematics(w_new, n, fps)

    # refit's own rows, re-derived from the bytes
    rep = json.loads(a.report.read_text(encoding="utf-8"))
    rep_rows = rep["rows"]
    hip_rep = np.array([r["hip_after"] for r in rep_rows])
    low_rep = np.array([r["low_after"] for r in rep_rows])
    delta_rep = np.array([r["delta"] for r in rep_rows])
    delta_mine = kin_new["hip"] - kin_old["hip"]
    # their fk_vs_take_joints claim: 0.515 m largest delta + 0.094 m toe convention
    ref = np.asarray(np.load(take / "corrected_initial_joints.npz", allow_pickle=False)["joints"])
    order = ["Hips", "LeftUpLeg", "RightUpLeg", "Spine", "LeftLeg", "RightLeg",
             "Spine1", "LeftFoot", "RightFoot", "Spine2", "LeftToeBase",
             "RightToeBase", "Neck", "LeftShoulder", "RightShoulder", "Head",
             "LeftArm", "RightArm", "LeftForeArm", "RightForeArm", "LeftHand",
             "RightHand"]
    mine = np.stack([w_new[j][: ref.shape[0]] for j in order], axis=1)
    resid_fix = np.abs(mine - ref)
    shift = np.zeros_like(mine)
    shift[:, :, 1] = delta_mine[: ref.shape[0], None]
    resid_minus_delta = np.abs((mine - ref) - shift)

    # still overlay index.json, re-derived
    idx = json.loads((a.stills / "index.json").read_text(encoding="utf-8"))
    irows = idx["rows"]
    ins_mine = np.zeros(n, dtype=int)
    tilt_mine = np.zeros(n)
    low_mine = np.zeros(n)
    for fi in range(n):
        pts = np.stack([w_new[j][fi] for j in GRADED])
        uv = project(pts, K, w2c)
        x0, y0, x1, y1 = boxes[fi]
        ins_mine[fi] = int(((uv[:, 0] >= x0) & (uv[:, 0] <= x1) &
                            (uv[:, 1] >= y0) & (uv[:, 1] <= y1)).sum())
        t_ = w_new["Neck"][fi] - w_new["Hips"][fi]
        tilt_mine[fi] = math.degrees(math.acos(max(-1.0, min(1.0, t_[1] / np.linalg.norm(t_)))))
        low_mine[fi] = float(pts[:, 1].min())
    ins_idx = np.array([r["inside"] for r in irows])
    tilt_idx = np.array([r["tilt"] for r in irows])
    low_idx = np.array([r["low"] for r in irows])

    boxes_all = np.stack([[r["box"][0], r["box"][1], r["box"][2], r["box"][3]] for r in irows])

    out = {
        "take": str(take),
        "frames": n, "fps": round(fps, 4),
        "bytes": byte_audit(old_p, new_p),
        "solved_take": {k: v for k, v in kin_old.items() if not isinstance(v, np.ndarray)},
        "refit_take": {k: v for k, v in kin_new.items() if not isinstance(v, np.ndarray)},
        "refit_report_reproduced": {
            "hip_after_max_abs_m": round(float(np.abs(hip_rep - kin_new["hip"]).max()), 5),
            "low_after_max_abs_m": round(float(np.abs(low_rep - kin_new["foot"]).max()), 5),
            "delta_max_abs_m": round(float(np.abs(delta_rep - delta_mine).max()), 5),
            "hip_before_max_abs_m": round(float(np.abs(
                np.array([r["hip_before"] for r in rep_rows]) - kin_old["hip"]).max()), 5),
        },
        "fk_vs_take_joints": {
            "claimed_m": 0.555,
            "max_abs_diff_m": round(float(resid_fix.max()), 6),
            "max_abs_diff_after_removing_delta_m": round(float(resid_minus_delta.max()), 6),
            "note": "residual must be exactly the per-frame delta plus the tip conventions",
        },
        "overlay_index_reproduced": {
            "inside_frames_differing": int((ins_mine != ins_idx).sum()),
            "inside_max_abs": int(np.abs(ins_mine - ins_idx).max()),
            "tilt_max_abs": round(float(np.abs(tilt_mine - tilt_idx).max()), 3),
            "low_max_abs_m": round(float(np.abs(low_mine - low_idx).max()), 5),
            "box_max_abs_px": round(float(np.abs(boxes_all - boxes).max()), 3),
            "index_bvh": idx.get("bvh"), "index_sha": idx.get("bvh_sha256"),
            "index_rendered": idx.get("rendered"), "index_size": idx.get("size"),
        },
        "inside_after": {"all_inside": int((ins_mine == 22).sum()),
                         "mean": round(float(ins_mine.mean()), 2),
                         "min": int(ins_mine.min()),
                         "min_frames": [int(i) + 1 for i in np.flatnonzero(ins_mine == ins_mine.min())][:12],
                         "any_outside": int((ins_mine < 22).sum())},
        "foot_slide_solved": foot_slide(w_old, kin_old["foot"], n, fps),
        "foot_slide_refit": foot_slide(w_new, kin_new["foot"], n, fps),
    }

    out["keypoints"] = keypoint_audit(take, w_old, n, K, w2c, boxes, a.pose, rep_rows)
    out["stills"] = still_audit(a.stills, take / "input.mp4", w_new, w_old, n, K, w2c)

    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(out, indent=1), encoding="utf-8")
    slim = {k: v for k, v in out.items() if not isinstance(v, dict) or k not in ("stills",)}
    print(json.dumps(slim, indent=1))
    print(json.dumps({k: v for k, v in out["stills"].items() if k != "rows"}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
