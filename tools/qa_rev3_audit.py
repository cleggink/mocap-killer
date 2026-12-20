#!/usr/bin/env python3
"""Grade rev 3 of the 24 Nov take (sha c5d00a09...) without trusting its reports.

rev 3 claims two things: the contact target is now the *sole* (per frame, from
the take's own `corrected_initial_contacts.npz`), and f105-f131 legs are
re-posed to the take's keypoints, rotations only.

This script tests both from the bytes:

  columns   a full column map from the HIERARCHY (joint + channel per token), so
            "changed the root Y and 24 leg rotation columns" is checked by name,
            not by count.
  sole      the sole is derived in the foot's own frame: on the solved take the
            app's anchor point is expressed as a constant offset from the
            nearest foot joint's world rotation, that offset is checked for
            rigidity across 112 planted frames, and it is then applied to rev 3's
            rotations.  This does not use `anchor + delta`, so a re-posed foot
            cannot hide behind it.
  rows      the refit's own per-frame columns are re-derived: delta, hip_after,
            low_after, gap, sole_after.
  ink       every projected joint of rev 3 sampled for drawn ink on its own
            source frame, per joint, with the same 5 px rule as §21.

    .venv-pose/bin/python tools/qa_rev3_audit.py --out out/qa_1124/rev3_audit.json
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
from qa_take_overlay import parse_bvh  # noqa: E402

TAKE = PROJECT / ("_rgbmocap/_fresh_1124/exmr/exmr/people/"
                  "01180702102c4ad586e0c89772dfe9d4/person_0002/takes/"
                  "000000000_000000163")
REV2 = Path("/tmp/mocap_archive_1123/motion_fix_rev2.bvh")
GRADED = ["Hips", "Spine", "Spine1", "Spine2", "Neck", "Head",
          "LeftShoulder", "LeftArm", "LeftForeArm", "LeftHand",
          "RightShoulder", "RightArm", "RightForeArm", "RightHand",
          "LeftUpLeg", "LeftLeg", "LeftFoot", "LeftToeBase",
          "RightUpLeg", "RightLeg", "RightFoot", "RightToeBase"]
FEET = ("LeftFoot", "RightFoot", "LeftToeBase", "RightToeBase")
SOLE_ATTACH = ("LeftFoot", "LeftToeBase", "RightFoot", "RightToeBase")


def rot(axis: int, deg: float) -> np.ndarray:
    a = math.radians(deg)
    c, s = math.cos(a), math.sin(a)
    if axis == 0:
        return np.array([[1, 0, 0], [0, c, -s], [0, s, c]])
    if axis == 1:
        return np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]])
    return np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]])


AXIS = {"X": 0, "Y": 1, "Z": 2}


def column_map(joints):
    """token index -> (joint name, channel). Same per-frame ordering as fk()."""
    out, i = [], 0
    for j in joints:
        for ch in j.channels:
            out.append((j.name, ch))
            i += 1
    return out


def fk_rot(joints, data):
    """World head positions and world rotations per joint (root offset zeroed)."""
    n = data.shape[0]
    index = {id(j): i for i, j in enumerate(joints)}
    pos = {j.name: np.zeros((n, 3)) for j in joints}
    R = {j.name: np.zeros((n, 3, 3)) for j in joints}
    cursor = []
    c = 0
    for j in joints:
        cursor.append(c)
        c += len(j.channels)
    for fi in range(n):
        row = data[fi]
        loc_R, loc_t = {}, {}
        for ji, j in enumerate(joints):
            rr, tt = np.eye(3), j.offset.copy()
            if ji == 0:
                tt = np.zeros(3)          # exporter writes absolute root position
            k = cursor[ji]
            for ch in j.channels:
                v = row[k]
                k += 1
                if ch.endswith("position"):
                    tt[AXIS[ch[0]]] += v
                else:
                    rr = rr @ rot(AXIS[ch[0]], v)
            loc_R[ji], loc_t[ji] = rr, tt
        for ji, j in enumerate(joints):
            if j.parent is None:
                R[j.name][fi] = loc_R[ji]
                pos[j.name][fi] = loc_t[ji]
            else:
                pj = index[id(j.parent)]
                R[j.name][fi] = R[j.parent.name][fi] @ loc_R[ji]
                pos[j.name][fi] = pos[j.parent.name][fi] + R[j.parent.name][fi] @ loc_t[ji]
    return pos, R


def read_rows(path: Path):
    joints, ft, n, data = parse_bvh(path)
    return joints, ft, n, data


def byte_diff(colmap, rows_a, rows_b):
    changed = {}
    rows_changed = []
    for fi, (ra, rb) in enumerate(zip(rows_a, rows_b)):
        if ra == rb:
            continue
        ta, tb = ra.split(), rb.split()
        rows_changed.append(fi + 1)
        for i, (x, y) in enumerate(zip(ta, tb)):
            if x != y:
                changed[i] = changed.get(i, 0) + 1
    named = {}
    for i, count in changed.items():
        name, ch = colmap[i]
        named[f"{name}.{ch}"] = count
    return rows_changed, named


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True, type=Path)
    a = ap.parse_args()

    js, fts, n, ds = read_rows(TAKE / "motion.bvh")          # solved take
    jr, ftr, nr, dr = read_rows(REV2)                        # rev 2
    jn, ftn, nn, dn = read_rows(TAKE / "motion_fix.bvh")     # rev 3
    jp, ftp, np_, dp = read_rows(Path("/tmp/passB/motion_pose.bvh"))  # pose pass output
    assert n == nr == nn == np_ == 163
    colmap = column_map(js)
    assert column_map(jr) == colmap == column_map(jn) == column_map(jp)

    # raw text is the honest comparison: compare the files' own row lines
    ta_lines = (TAKE / "motion.bvh").read_text().splitlines()
    tn_lines = (TAKE / "motion_fix.bvh").read_text().splitlines()
    tr_lines = REV2.read_text().splitlines()
    tp_lines = Path("/tmp/passB/motion_pose.bvh").read_text().splitlines()
    i0 = ta_lines.index("MOTION") + 3
    a_sol, a_rev2, a_rev3 = ta_lines[i0:], tr_lines[i0:], tn_lines[i0:]
    a_pose = tp_lines[tp_lines.index("MOTION") + 3:]
    rows_sol3, cols_sol3 = byte_diff(colmap, a_sol, a_rev3)
    rows_rev2_3, cols_rev2_3 = byte_diff(colmap, a_rev2, a_rev3)
    rows_pose3, cols_pose3 = byte_diff(colmap, a_pose, a_rev3)
    rows_sol_pii, cols_sol_pose = byte_diff(colmap, a_sol, a_pose)

    # ---------------- kinematics of all three
    w_sol, R_sol = fk_rot(js, ds)
    w_r2, R_r2 = fk_rot(jr, dr)
    w_r3, R_r3 = fk_rot(jn, dn)
    fps = 1.0 / fts

    def kin(w):
        hip = w["Hips"][:, 1]
        low = np.array([min(w[j][f][1] for j in GRADED) for f in range(n)])
        foot = np.array([min(w[j][f][1] for j in FEET) for f in range(n)])
        step = np.abs(np.diff(hip))
        acc = (hip[:-2] - 2 * hip[1:-1] + hip[2:]) * fps ** 2
        return {
            "apex": round(float(hip.max()), 4), "apex_frame": int(hip.argmax()) + 1,
            "standing_f001": round(float(hip[0]), 4),
            "rise": round(float(hip.max() - hip[0]), 4),
            "step_max": round(float(step.max()), 4),
            "step_max_at": "f%d->f%d" % (int(step.argmax()) + 1, int(step.argmax()) + 2),
            "step_median": round(float(np.median(step)), 4),
            "accel_g": round(float(np.abs(acc).max() / 9.81), 2),
            "accel_at": "f%d" % (int(np.abs(acc).argmax()) + 2),
            "low_min": round(float(low.min()), 4), "low_min_frame": int(low.argmin()) + 1,
            "low_median": round(float(np.median(low)), 4),
            "low_below_1cm": [int(i) + 1 for i in np.flatnonzero(low < -0.01)],
            "low_below_2cm": [int(i) + 1 for i in np.flatnonzero(low < -0.02)],
            "foot_min": round(float(foot.min()), 4),
            "foot_median": round(float(np.median(foot)), 4),
            "hip": hip, "low": low, "foot": foot,
        }

    k_sol, k_r2, k_r3 = kin(w_sol), kin(w_r2), kin(w_r3)
    delta_root = w_r3["Hips"][:, 1] - w_sol["Hips"][:, 1]
    delta_rev2 = w_r2["Hips"][:, 1] - w_sol["Hips"][:, 1]

    # ---------------- sole row, derived in the foot's own frame
    con = np.load(TAKE / "corrected_initial_contacts.npz")
    anchor = np.asarray(con["anchor_trajectory"], dtype=np.float64)   # (163,2,3)
    wts = np.asarray(con["support_weights"], dtype=np.float64)        # (163,2)
    # The anchor is a point on the sole.  Express it in the frame of the foot joint it
    # is nearest to *on its own frame*, and carry that offset with rev 3's rotation.
    # Per-frame, not pooled: which foot supports changes with the step, so a pooled
    # offset per joint mixes two feet's anchors (0.115 m spread) and means nothing.
    attach_index = np.zeros((n, 2), dtype=int)
    off_sol = np.zeros((n, 2, 3))
    for f in range(n):
        for k in range(2):
            p = anchor[f, k]
            best = min(SOLE_ATTACH, key=lambda j: np.linalg.norm(w_sol[j][f] - p))
            attach_index[f, k] = SOLE_ATTACH.index(best)
            off_sol[f, k] = R_sol[best][f].T @ (p - w_sol[best][f])
    # rigidity check: on frames where that anchor is on the mat (y = 0 in the solved
    # take) the offset in the foot's own frame must be constant, else "the sole" is
    # not one point on one bone and the derivation is not admissible.
    anchor_zero = np.abs(anchor[:, :, 1]) < 1e-6
    rigidity = {}
    for ii, j in enumerate(SOLE_ATTACH):
        idxs = [(f, k) for f in range(n) for k in range(2)
                if attach_index[f, k] == ii and anchor_zero[f, k]]
        if not idxs:
            rigidity[j] = {"n_planted": 0}
            continue
        arr = np.asarray([off_sol[f, k] for f, k in idxs])
        med = np.median(arr, 0)
        rigidity[j] = {"n_planted": int(len(arr)),
                       "offset_mm": [round(float(v) * 1000, 1) for v in med],
                       "spread_p95_m": round(float(np.percentile(
                           np.linalg.norm(arr - med, axis=1), 95)), 4)}

    def sole_world(pose, Rpose, attach, offs):
        out = np.zeros((n, 2, 3))
        for f in range(n):
            for k in range(2):
                j = SOLE_ATTACH[attach[f, k]]
                out[f, k] = pose[j][f] + Rpose[j][f] @ offs[f, k]
        return out

    sole3 = sole_world(w_r3, R_r3, attach_index, off_sol)
    sole2 = sole_world(w_r2, R_r2, attach_index, off_sol)
    sole_sol = sole_world(w_sol, R_sol, attach_index, off_sol)
    sole3_low = sole3[:, :, 1].min(axis=1)
    sole2_low = sole2[:, :, 1].min(axis=1)
    sole_sol_low = sole_sol[:, :, 1].min(axis=1)

    rep = json.loads((PROJECT / "out/fresh_mocap_1124/vertical_refit.json").read_text())
    rr = rep["rows"]
    sole_rep = np.array([np.nan if r["sole_after"] is None else r["sole_after"] for r in rr])
    anchor_rep = np.array([np.nan if r["sole_anchor"] is None else r["sole_anchor"] for r in rr])
    contact = np.array([r["contact"] for r in rr]) & ~np.isnan(sole_rep)
    gap_rep = np.array([r["gap"] for r in rr])
    hip_rep = np.array([r["hip_after"] for r in rr])
    low_rep = np.array([r["low_after"] for r in rr])
    del_rep = np.array([r["delta"] for r in rr])
    low_before_rep = np.array([r["low_before"] for r in rr])

    # gap as the refit defines it: low_before - anchor, re-derived on the pose pass
    w_pose, _ = fk_rot(jp, dp)
    low_pose = np.array([min(w_pose[j][f][1] for j in FEET) for f in range(n)])
    gap_mine = low_pose - np.nan_to_num(anchor_rep)

    # independent sole on their contact set: rigid body? check sole == anchor + delta
    sole_minus_anchor_delta = sole3_low - (anchor_rep + delta_root)

    # ---------------- their rows reproduce
    hb_rep = np.array([r["hip_before"] for r in rr])
    rows_rep = {
        "delta_max_abs_m_vs_solved": round(float(np.abs(del_rep - delta_root).max()), 6),
        "delta_max_abs_m_vs_own_hip_before": round(float(np.abs(del_rep - (hip_rep - hb_rep)).max()), 6),
        "hip_before_minus_solved_hip_max_m": round(float(np.abs(hb_rep - w_sol["Hips"][:, 1]).max()), 4),
        "hip_before_at_f104": round(float(hb_rep[103]), 4),
        "solved_hip_at_f104": round(float(w_sol["Hips"][103, 1]), 4),
        "hip_after_max_abs_m": round(float(np.abs(hip_rep - w_r3["Hips"][:, 1]).max()), 6),
        "low_after_max_abs_m": round(float(np.abs(low_rep - k_r3["foot"]).max()), 6),
        "low_before_max_abs_m": round(float(np.abs(low_before_rep - low_pose).max()), 6),
        "gap_max_abs_m": round(float(np.abs(gap_rep - gap_mine).max()), 6),
        "sole_after_max_abs_m": round(float(np.nanmax(np.abs(sole_rep - (anchor_rep + delta_root)))), 6),
        "contact_frames": int(contact.sum()),
        "contact_frames_list_head": [int(i) + 1 for i in np.flatnonzero(contact)][:6],
        "contact_frames_list_tail": [int(i) + 1 for i in np.flatnonzero(contact)][-6:],
        "anchor_exactly_zero_frames": int(np.nansum(np.abs(anchor_rep) < 1e-9)),
        "anchor_nonzero_frames": [int(i) + 1 for i in np.flatnonzero(np.abs(anchor_rep) >= 1e-9)],
    }

    # ---------------- fk_vs_take_joints, their note 4
    ref = np.asarray(np.load(TAKE / "corrected_initial_joints.npz")["joints"])
    order = ["Hips", "LeftUpLeg", "RightUpLeg", "Spine", "LeftLeg", "RightLeg",
             "Spine1", "LeftFoot", "RightFoot", "Spine2", "LeftToeBase",
             "RightToeBase", "Neck", "LeftShoulder", "RightShoulder", "Head",
             "LeftArm", "RightArm", "LeftForeArm", "RightForeArm", "LeftHand",
             "RightHand"]
    mine3 = np.stack([w_r3[j] for j in order], axis=1)
    resid = np.abs(mine3 - ref)
    shift = np.zeros_like(mine3)
    shift[:, :, 1] = delta_root[:, None]
    resid_after_delta = np.abs((mine3 - ref) - shift)
    resid_rot_only = np.abs((mine3 - ref) - (mine3 - np.stack([w_pose[j] for j in order], axis=1)))
    toekey = ("LeftToeBase", "RightToeBase")
    keep = [i for i, name in enumerate(order) if name not in toekey]
    resid_after_delta_no_toe = np.abs(((mine3 - ref) - shift)[:, keep, :])

    # ---------------- camera / boxes / index.json
    cam = json.loads((TAKE / "scene_camera.json").read_text())
    K = np.asarray(cam["K"], dtype=np.float64)
    w2c = np.asarray(cam["world_to_camera"], dtype=np.float64)[:3, :4]
    boxes = np.asarray(np.load(TAKE / "tracking.npz", allow_pickle=True)["boxes"], dtype=np.float64)

    def project(pts):
        pts = np.atleast_2d(pts)
        c = (w2c[:, :3] @ pts.T).T + w2c[:, 3]
        uv = (K @ c.T).T
        return uv[:, :2] / uv[:, 2:3]

    ins = np.zeros(n, dtype=int)
    for f in range(n):
        uv = project(np.stack([w_r3[j][f] for j in GRADED]))
        x0, y0, x1, y1 = boxes[f]
        ins[f] = int(((uv[:, 0] >= x0) & (uv[:, 0] <= x1) &
                      (uv[:, 1] >= y0) & (uv[:, 1] <= y1)).sum())

    idx = json.loads((PROJECT / "out/fresh_mocap_1124/overlay/index.json").read_text())
    irows = idx["rows"]
    ins_idx = np.array([r["inside"] for r in irows])
    low_idx = np.array([r["low"] for r in irows])
    tilt_idx = np.array([r["tilt"] for r in irows])

    def tilt(w):
        out = np.zeros(n)
        for f in range(n):
            t = w["Neck"][f] - w["Hips"][f]
            out[f] = math.degrees(math.acos(max(-1.0, min(1.0, t[1] / np.linalg.norm(t)))))
        return out
    tilt3 = tilt(w_r3)

    # ---------------- shape on the take's own keypoints, with the refit's own map
    # (`pose_refit.py` PAIRS) and its own alignment: hips-relative, per joint,
    # |(uv - hip_uv) - (kp - hip_kp)|, skipped below 0.30 mean confidence.  This is
    # their reference reproduced, not mine; my MediaPipe row is a separate tool.
    import torch
    kp = torch.load(str(TAKE / "exmr_keypoints.pt"), map_location="cpu", weights_only=False)
    kp = np.asarray(kp.detach().cpu() if hasattr(kp, "detach") else kp, dtype=np.float64)
    KP = {"Hips": (11, 12), "LeftUpLeg": (11,), "RightUpLeg": (12,),
          "LeftLeg": (13,), "RightLeg": (14,), "LeftFoot": (15,), "RightFoot": (16,),
          "LeftToeBase": (17, 18), "RightToeBase": (20, 21),
          "LeftArm": (5,), "RightArm": (6,), "LeftForeArm": (7,), "RightForeArm": (8,),
          "LeftHand": (9,), "RightHand": (10,)}
    used = list(KP)

    def kp_point(f, ks):
        return (np.array([float(np.mean([kp[f, k, 0] for k in ks])),
                          float(np.mean([kp[f, k, 1] for k in ks]))]),
                float(np.mean([kp[f, k, 2] for k in ks])))

    def aligned_err(w):
        per = {j: np.full(n, np.nan) for j in used}
        frame_mean = np.full(n, np.nan)
        for f in range(n):
            hip_uv = project(w["Hips"][f])[0]
            hip_kp, _ = kp_point(f, KP["Hips"])
            vals = []
            for j in used:
                pt, conf = kp_point(f, KP[j])
                if conf < 0.30:
                    continue
                uv = project(w[j][f])[0]
                e = float(np.hypot(*((uv - hip_uv) - (pt - hip_kp))))
                per[j][f] = e
                vals.append(e)
            if vals:
                frame_mean[f] = float(np.mean(vals))
        return frame_mean, per

    fe3, per3 = aligned_err(w_r3)
    fe2, per2 = aligned_err(w_r2)
    ok = ~np.isnan(fe3) & ~np.isnan(fe2)
    changed = np.zeros(n, dtype=bool)
    changed[105:131] = True          # f106..f131

    # ---------------- ink test, per joint
    import cv2
    cap = cv2.VideoCapture(str(TAKE / "input.mp4"))
    ink3 = np.zeros((n, 22), dtype=int)
    ink2 = np.zeros((n, 22), dtype=int)
    bgfrac = np.zeros(n)
    for f in range(n):
        okf, base = cap.read()
        if not okf:
            break
        img = cv2.imread(str(PROJECT / f"out/fresh_mocap_1124/overlay/f{f + 1:03d}.png"))
        if img is None or img.shape != base.shape:
            continue
        diff = np.abs(img.astype(np.int16) - base.astype(np.int16)).max(axis=2)
        body = diff[:650]
        bgfrac[f] = float((body < 12).mean())
        uv3 = project(np.stack([w_r3[j][f] for j in GRADED]))
        uv2 = project(np.stack([w_r2[j][f] for j in GRADED]))
        for idx_j, uv in ((ink3, uv3), (ink2, uv2)):
            for k, (u, v) in enumerate(uv):
                ui, vi = int(round(u)), int(round(v))
                if vi < 0 or vi >= 650 or ui < 5 or ui >= body.shape[1] - 5:
                    continue
                if (body[vi - 5:vi + 6, ui - 5:ui + 6] > 40).any():
                    idx_j[f, k] += 1
    cap.release()
    per_frame3 = ink3.sum(1)
    per_frame2 = ink2.sum(1)

    # ---------------- identity of the MediaPipe detection they cite
    pose = json.loads((PROJECT / "out/fresh_mocap_1124/dropkick_pose.json").read_text())
    pw, ph, pfps = float(pose["width"]), float(pose["height"]), float(pose["fps"])
    ident = {}
    for fn in [95, 101, 102, 110, 120, 121, 122, 124]:
        f = fn - 1
        x0, y0, x1, y1 = boxes[f]
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        src = min(int(round(f * fts * pfps)), len(pose["frames"]) - 1)
        ppl = pose["frames"][src].get("people") or []
        out = []
        for p in ppl:
            lm = p["landmarks"]
            hx = (lm[23]["x"] + lm[24]["x"]) / 2 * pw
            hy = (lm[23]["y"] + lm[24]["y"]) / 2 * ph
            out.append((round(math.hypot(hx - cx, hy - cy), 1),
                        round(float(np.mean([lm[i].get("visibility", 1) for i in (23, 24)])), 2)))
        ident[fn] = {"detections": len(ppl), "hip_to_box_centre_px": [o[0] for o in out],
                     "hip_visibility": [o[1] for o in out]}

    # ---------------- planted-foot slide, measured on the sole (the row that renders).
    # The old joint-height test finds no planted frame now: the joint sits 0.08 m above
    # the sole by construction, which is the whole point of the change.
    def sole_slide(sole, attach, mask):
        vals = []
        for f in range(1, n):
            if not (mask[f] and mask[f - 1]):
                continue
            k = int(np.argmin(sole[f, :, 1]))
            j = attach[f, k]
            same = [k2 for k2 in range(2) if attach[f - 1, k2] == j]
            if not same:
                continue
            d = sole[f, k] - sole[f - 1, same[0]]
            vals.append((f, SOLE_ATTACH[j], float(math.hypot(d[0], d[2])) * fps))
        if not vals:
            return {}
        v = np.array([x[2] for x in vals])
        worst = max(vals, key=lambda x: x[2])
        return {"samples": len(vals), "median_m_s": round(float(np.median(v)), 3),
                "p90_m_s": round(float(np.percentile(v, 90)), 3),
                "max_m_s": round(float(v.max()), 3),
                "worst": "f%d->f%d %s %.2f" % (worst[0], worst[0] + 1, worst[1], worst[2])}

    # ---------------- hip vs the observation the refit fitted
    obs = np.array([r["obs"] for r in rr])
    hip_minus_obs = w_r3["Hips"][:, 1] - obs

    out = {
        "frames": n,
        "frame_time": fts,
        "bytes": {
            "rev3_vs_solved": {"rows_changed": len(rows_sol3),
                               "rows_changed_list_head": rows_sol3[:6],
                               "columns": cols_sol3},
            "rev3_vs_rev2": {"rows_changed": len(rows_rev2_3),
                             "rows_changed_list": rows_rev2_3,
                             "columns": cols_rev2_3},
            "pose_vs_rev3": {"rows_changed": len(rows_pose3), "columns": cols_pose3},
            "solved_vs_pose": {"rows_changed": len(rows_sol_pii), "columns": cols_sol_pose},
        },
        "kinematics": {"solved": {k: v for k, v in k_sol.items() if not isinstance(v, np.ndarray)},
                       "rev2": {k: v for k, v in k_r2.items() if not isinstance(v, np.ndarray)},
                       "rev3": {k: v for k, v in k_r3.items() if not isinstance(v, np.ndarray)}},
        "root_delta": {"rev3_max": round(float(np.abs(delta_root).max()), 4),
                       "rev3_median": round(float(np.median(np.abs(delta_root))), 4),
                       "rev2_max": round(float(np.abs(delta_rev2).max()), 4),
                       "rev3_minus_rev2_max": round(float(np.abs(delta_root - delta_rev2).max()), 4)},
        "sole": {
            "attach_rigidity": rigidity,
            "planted_contact_frames": int(contact.sum()),
            "rev3_on_contact": {"min": round(float(sole3_low[contact].min()), 4),
                                "median": round(float(np.median(sole3_low[contact])), 4),
                                "max": round(float(sole3_low[contact].max()), 4),
                                "below_minus_2cm": int((sole3_low[contact] < -0.02).sum()),
                                "below_zero": int((sole3_low[contact] < 0).sum())},
            "rev2_on_contact": {"min": round(float(sole2_low[contact].min()), 4),
                                "median": round(float(np.median(sole2_low[contact])), 4),
                                "max": round(float(sole2_low[contact].max()), 4),
                                "below_minus_2cm": int((sole2_low[contact] < -0.02).sum()),
                                "below_zero": int((sole2_low[contact] < 0).sum())},
            "solved_on_contact": {"min": round(float(sole_sol_low[contact].min()), 4),
                                  "median": round(float(np.median(sole_sol_low[contact])), 4),
                                  "max": round(float(sole_sol_low[contact].max()), 4)},
            "sole_minus_anchor_plus_delta_max_m": round(float(np.abs(sole_minus_anchor_delta).max()), 5),
            "derivation_check_solved_sole_vs_anchor_max_m": round(float(np.abs(sole_sol - anchor).max()), 6),
            "anchor_plus_delta_on_contact": {
                "min": round(float((anchor_rep + delta_root)[contact].min()), 4),
                "median": round(float(np.median((anchor_rep + delta_root)[contact])), 4),
                "max": round(float((anchor_rep + delta_root)[contact].max()), 4)},
            "all_frames_below_minus_2cm": int((sole3_low < -0.02).sum()),
        },
        "report_rows_reproduced": rows_rep,
        "fk_vs_take_joints": {
            "max_abs_m": round(float(resid.max()), 4),
            "after_removing_delta_m": round(float(resid_after_delta.max()), 4),
            "after_removing_delta_excl_toes_m": round(float(resid_after_delta_no_toe.max()), 4),
            "rot_only_max_m": round(float(resid_rot_only.max()), 4),
        },
        "overlay_index_reproduced": {
            "inside_frames_differing": int((ins != ins_idx).sum()),
            "inside_max_abs": int(np.abs(ins - ins_idx).max()),
            "low_max_abs_m": round(float(np.abs(k_r3["low"] - low_idx).max()), 5),
            "tilt_max_abs_deg": round(float(np.abs(tilt3 - tilt_idx).max()), 3),
            "index_sha": idx.get("bvh_sha256"), "index_bvh": idx.get("bvh"),
            "rows": len(irows),
        },
        "in_box": {"all_inside": int((ins == 22).sum()), "mean": round(float(ins.mean()), 2),
                   "min": int(ins.min()),
                   "min_frames": [int(i) + 1 for i in np.flatnonzero(ins == ins.min())]},
        "shape_take_keypoints_aligned": {
            "all_valid_frames": int(ok.sum()),
            "rev2": {"median": round(float(np.nanmedian(fe2)), 2),
                     "mean": round(float(np.nanmean(fe2)), 2),
                     "p90": round(float(np.nanpercentile(fe2, 90)), 2)},
            "rev3": {"median": round(float(np.nanmedian(fe3)), 2),
                     "mean": round(float(np.nanmean(fe3)), 2),
                     "p90": round(float(np.nanpercentile(fe3, 90)), 2)},
            "changed_frames": {"rev2_mean": round(float(np.nanmean(fe2[changed])), 2),
                               "rev3_mean": round(float(np.nanmean(fe3[changed])), 2),
                               "rev2_median": round(float(np.nanmedian(fe2[changed])), 2),
                               "rev3_median": round(float(np.nanmedian(fe3[changed])), 2)},
            "named_frames": {str(f): {"rev2": None if np.isnan(fe2[f - 1]) else round(float(fe2[f - 1]), 1),
                                      "rev3": None if np.isnan(fe3[f - 1]) else round(float(fe3[f - 1]), 1)}
                             for f in (105, 106, 110, 118, 119, 120, 121, 122, 123, 124, 125, 131)},
            "worse_than_rev2_by_5px": [int(i) + 1 for i in np.flatnonzero(ok & (fe3 > fe2 + 5))],
            "better_by_5px": [int(i) + 1 for i in np.flatnonzero(ok & (fe3 < fe2 - 5))],
        },
        "ink": {
            "background_identical_fraction": {"median": round(float(np.median(bgfrac)), 4),
                                               "min": round(float(bgfrac.min()), 4)},
            "rev3": {"median": float(np.median(per_frame3)), "min": int(per_frame3.min()),
                     "frames_all22": int((per_frame3 == 22).sum()),
                     "frames_under18": [int(i) + 1 for i in np.flatnonzero(per_frame3 < 18)]},
            "rev2": {"median": float(np.median(per_frame2)), "min": int(per_frame2.min()),
                     "frames_all22": int((per_frame2 == 22).sum())},
            "rev3_misses_by_joint": {GRADED[k]: int((ink3[:, k] == 0).sum()) for k in range(22)},
            "per_joint_frames": {"f101": {GRADED[k]: int(ink3[100, k]) for k in range(22) if ink3[100, k] == 0},
                                 "f102": {GRADED[k]: int(ink3[101, k]) for k in range(22) if ink3[101, k] == 0},
                                 "f110": {GRADED[k]: int(ink3[109, k]) for k in range(22) if ink3[109, k] == 0},
                                 "f121": {GRADED[k]: int(ink3[120, k]) for k in range(22) if ink3[120, k] == 0},
                                 "f124": {GRADED[k]: int(ink3[123, k]) for k in range(22) if ink3[123, k] == 0}},
        },
        "mediapipe_identity": ident,
        "foot_slide_sole": {"rev2": sole_slide(sole2, attach_index, contact),
                            "rev3": sole_slide(sole3, attach_index, contact)},
        "hip_vs_obs": {"planted_median_m": round(float(np.median(hip_minus_obs[contact])), 4),
                       "planted_min_m": round(float(hip_minus_obs[contact].min()), 4),
                       "planted_max_m": round(float(hip_minus_obs[contact].max()), 4),
                       "all_median_m": round(float(np.median(hip_minus_obs)), 4)},
        "rows": [{"frame": f + 1, "hip": round(float(k_r3["hip"][f]), 4),
                  "low": round(float(k_r3["low"][f]), 4),
                  "sole": round(float(sole3_low[f]), 4),
                  "contact": bool(contact[f]), "inside": int(ins[f]),
                  "ink3": int(per_frame3[f]), "ink2": int(per_frame2[f]),
                  "err3": None if np.isnan(fe3[f]) else round(float(fe3[f]), 1),
                  "err2": None if np.isnan(fe2[f]) else round(float(fe2[f]), 1)}
                 for f in range(n)],
    }
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(out, indent=1))
    print(json.dumps({k: v for k, v in out.items() if k != "rows"}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
