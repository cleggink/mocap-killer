#!/usr/bin/env python3
"""Quality's rev-4 audit of the 24 Nov dropkick take, derived from the bytes.

Rev 4 changes rotations only, on 57 rows, and claims four things: the plants come
from the footage, the soles are held by the legs, f110's left leg is re-fitted, and
nothing vertical moved. This tool re-measures each of them without using the
engineer's own instruments:

  * bytes       row/column diff rev 3 -> rev 4, channel names, HIERARCHY identity
  * kinematics  apex / standing / rise / root step / lowest joint and foot
  * sole        the contact anchor expressed in the nearest foot joint's own frame
                on the solved take, carried through each file's world rotations;
                slide on the app's 120-frame contact set, on the 42-frame footage
                plant set, and per pair, so a max cannot hide behind a median
  * plants      the footage test itself, reproduced from exmr_keypoints.pt: run
                windowed-median ankle speed and net drift, in metres, using each
                frame's own camera depth
  * f110        left knee / ankle / toe against kp 13 / 15 / (17,18), absolute and
                hips-relative, rev 3 vs rev 4, plus the window's neighbours
  * boundary    per-frame sole speed around every run edge, to catch a blend that
                pops on its last frame
  * stills      overlay count, index hash, and where the rendered skeleton moved

Self-check before any new number is admissible: on rev 3 with the 120-frame
contact set this must print the published 117 pairs / 0.389 median / 2.084 p90 /
8.139 max and the sole row -0.0073 .. +0.0107, median -0.0001.

    _rgbmocap/runtime/bin/python tools/qa_rev4_audit.py --out out/qa_1124/rev4_audit.json
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path

import numpy as np

PROJECT = Path("/home/zero/Public/Project_mocap-killer")
TAKE = PROJECT / ("_rgbmocap/_fresh_1124/exmr/exmr/people/"
                  "01180702102c4ad586e0c89772dfe9d4/person_0002/"
                  "takes/000000000_000000163")
REV3 = Path("/tmp/mocap_archive_1124_rev3/motion_fix_rev3.bvh")
REV4 = PROJECT / "out/fresh_mocap_1124/motion_fix.bvh"
PRIOR_CANDIDATE = Path("/tmp/passB/motion_pose.bvh")   # rev 3's input (rev 2 +
                                                       # vertical solve)
GRADED = ["Hips", "Spine", "Spine1", "Spine2", "Neck", "Head",
          "LeftShoulder", "LeftArm", "LeftForeArm", "LeftHand",
          "RightShoulder", "RightArm", "RightForeArm", "RightHand",
          "LeftUpLeg", "LeftLeg", "LeftFoot", "LeftToeBase",
          "RightUpLeg", "RightLeg", "RightFoot", "RightToeBase"]
FEET = ("LeftFoot", "RightFoot", "LeftToeBase", "RightToeBase")
SOLE_ATTACH = ("LeftFoot", "LeftToeBase", "RightFoot", "RightToeBase")
# the take's own keypoint layout, from pose_refit.py's PAIRS
KP = {"Hips": (11, 12), "LeftUpLeg": (11,), "RightUpLeg": (12,),
      "LeftLeg": (13,), "RightLeg": (14,), "LeftFoot": (15,), "RightFoot": (16,),
      "LeftToeBase": (17, 18), "RightToeBase": (20, 21)}
AXIS = {"X": 0, "Y": 1, "Z": 2}


# ---------------------------------------------------------------- BVH
def parse_bvh(path: Path):
    """HIERARCHY + rows, with each row's tokens kept as bytes for the byte diff."""
    joints, stack, ft, n, rows, raw = [], [], None, None, [], []
    text = path.read_text(encoding="utf-8", errors="replace")
    mode = "h"
    for line in text.splitlines():
        s = line.strip()
        if not s:
            continue
        if mode == "h":
            if s == "MOTION":
                mode = "m"
                continue
            if s.startswith("HIERARCHY"):
                continue
            if s.startswith("ROOT") or s.startswith("JOINT"):
                name = s.split()[1]
                parent = next((j for j in reversed(stack) if isinstance(j, int)), None)
                joints.append({"name": name, "parent": parent, "offset": np.zeros(3),
                               "channels": []})
                stack.append(len(joints) - 1)
                continue
            if s == "End Site":
                stack.append(None)
                continue
            if s == "{":
                continue
            if s == "}":
                if stack:
                    stack.pop()
                continue
            if s.startswith("OFFSET"):
                ji = next((j for j in reversed(stack) if isinstance(j, int)), None)
                if ji is not None:
                    joints[ji]["offset"] = np.array([float(v) for v in s.split()[1:4]])
                continue
            if s.startswith("CHANNELS"):
                ji = next((j for j in reversed(stack) if isinstance(j, int)), None)
                if ji is not None:
                    joints[ji]["channels"] = s.split()[2:]
                continue
            continue
        if s.startswith("Frames:"):
            n = int(s.split(":")[1])
            continue
        if s.startswith("Frame Time:"):
            ft = float(s.split(":")[1])
            continue
        rows.append([float(v) for v in s.split()])
        raw.append(s)
    return joints, ft, n, np.asarray(rows), raw


def _rot(axis: int, deg: float) -> np.ndarray:
    t = math.radians(deg)
    c, s = math.cos(t), math.sin(t)
    if axis == 0:
        return np.array([[1, 0, 0], [0, c, -s], [0, s, c]])
    if axis == 1:
        return np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]])
    return np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]])


def fk(joints, data):
    """World head positions and world rotations, root position offset zeroed."""
    n = data.shape[0]
    cursor, c = [], 0
    for j in joints:
        cursor.append(c)
        c += len(j["channels"])
    pos = {j["name"]: np.zeros((n, 3)) for j in joints}
    R = {j["name"]: np.zeros((n, 3, 3)) for j in joints}
    for fi in range(n):
        row = data[fi]
        locR, locT = [], []
        for ji, j in enumerate(joints):
            rr, tt = np.eye(3), j["offset"].copy()
            if ji == 0:
                tt = np.zeros(3)
            k = cursor[ji]
            for ch in j["channels"]:
                v = row[k]
                k += 1
                if ch.endswith("position"):
                    tt[AXIS[ch[0]]] += v
                else:
                    rr = rr @ _rot(AXIS[ch[0]], v)
            locR.append(rr)
            locT.append(tt)
        for ji, j in enumerate(joints):
            if j["parent"] is None:
                R[j["name"]][fi] = locR[ji]
                pos[j["name"]][fi] = locT[ji]
            else:
                p = joints[j["parent"]]["name"]
                R[j["name"]][fi] = R[p][fi] @ locR[ji]
                pos[j["name"]][fi] = pos[p][fi] + R[p][fi] @ locT[ji]
    return pos, R


def channel_names(joints):
    out = []
    for j in joints:
        for ch in j["channels"]:
            out.append(f"{j['name']}.{ch}")
    return out


# ---------------------------------------------------------------- camera
class Cam:
    def __init__(self):
        cam = json.loads((TAKE / "scene_camera.json").read_text())
        self.K = np.asarray(cam["K"], dtype=np.float64)
        self.w2c = np.asarray(cam["world_to_camera"], dtype=np.float64)[:3, :4]
        self.f = float(self.K[0, 0])
        self.boxes = np.asarray(np.load(TAKE / "tracking.npz",
                                        allow_pickle=True)["boxes"], dtype=np.float64)

    def project(self, p):
        c = (self.w2c[:, :3] @ np.atleast_2d(p).T).T + self.w2c[:, 3]
        uv = (self.K @ c.T).T
        return uv[:, :2] / uv[:, 2:3], c[:, 2]


# ---------------------------------------------------------------- sole
def sole_offsets(pos_solved, R_solved, anchor, n):
    """Anchor as a constant offset in the frame of the foot joint nearest to it."""
    attach = np.zeros((n, 2), dtype=int)
    off = np.zeros((n, 2, 3))
    for f in range(n):
        for k in range(2):
            p = anchor[f, k]
            best = min(SOLE_ATTACH, key=lambda j: np.linalg.norm(pos_solved[j][f] - p))
            attach[f, k] = SOLE_ATTACH.index(best)
            off[f, k] = R_solved[best][f].T @ (p - pos_solved[best][f])
    return attach, off


def sole_world(pos, R, attach, off, n):
    out = np.zeros((n, 2, 3))
    for f in range(n):
        for k in range(2):
            j = SOLE_ATTACH[attach[f, k]]
            out[f, k] = pos[j][f] + R[j][f] @ off[f, k]
    return out


def slide_pairs(sole, attach, mask, fps, n):
    """The published slide row: the lower sole on each pair, same attach joint on
    the frame before, horizontal travel only (a foot sliding on the mat)."""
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
        vals.append((f, SOLE_ATTACH[j], float(math.hypot(d[0], d[2])) * fps,
                     float(np.linalg.norm(d))))
    if not vals:
        return {}
    v = np.array([x[2] for x in vals])
    worst = max(vals, key=lambda x: x[2])
    return {"samples": int(v.size),
            "median_m_s": round(float(np.median(v)), 3),
            "p90_m_s": round(float(np.percentile(v, 90)), 3),
            "max_m_s": round(float(v.max()), 3),
            "worst": "f%d->f%d %s %.2f" % (worst[0], worst[0] + 1, worst[1], worst[2]),
            "frames_over_0p1": int((v > 0.1).sum()),
            "frames_over_1p0": int((v > 1.0).sum())}


# ---------------------------------------------------------------- keypoints
def kp_points(kp, f, ks):
    return np.array([float(np.mean([kp[f, k, 0] for k in ks])),
                     float(np.mean([kp[f, k, 1] for k in ks]))])


def planted_sole_y(pos, sole, attach, mask, n):
    """Sole height of the foot the plan says is planted, frame by frame."""
    out = []
    for f in range(n):
        if not mask[f]:
            continue
        k = int(np.argmin(sole[f, :, 1]))
        out.append(float(sole[f, k, 1]))
    if not out:
        return {}
    o = np.asarray(out)
    return {"frames": int(o.size), "min": round(float(o.min()), 4),
            "median": round(float(np.median(o)), 4), "max": round(float(o.max()), 4),
            "below_1cm": int((o < -0.01).sum())}


def run_speeds(kp, cam, pos, run, fps):
    """Ankle speed per frame in metres, using that frame's own camera depth."""
    foot_kp = 15 if run["foot"] == "left" else 16
    foot_joint = "LeftFoot" if run["foot"] == "left" else "RightFoot"
    out = []
    for f in range(1, kp.shape[0]):
        _, z = cam.project(pos[foot_joint][f])
        m_per_px = float(z[0]) / cam.f
        d = float(np.linalg.norm(kp[f, foot_kp, :2] - kp[f - 1, foot_kp, :2]))
        out.append(d * m_per_px)
    out = np.asarray(out)                       # out[i] = speed between i+1, i+2
    return out


def windowed_median(v, i, half=2):
    lo, hi = max(0, i - half), min(len(v), i + half + 1)
    return float(np.median(v[lo:hi]))


# ---------------------------------------------------------------- main
def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=PROJECT / "out/qa_1124/rev4_audit.json")
    a = ap.parse_args()

    js, fts, n, ds, raw_sol = parse_bvh(TAKE / "motion.bvh")
    j3, ft3, n3, d3, raw3 = parse_bvh(REV3)
    j4, ft4, n4, d4, raw4 = parse_bvh(REV4)
    assert n == n3 == n4 == 163 and ft3 == ft4 == fts
    names = channel_names(j4)
    assert channel_names(js) == names == channel_names(j3)
    fps = 1.0 / ft4
    rep = {"rev4": {"sha256": hashlib.sha256(REV4.read_bytes()).hexdigest(),
                    "bytes": REV4.stat().st_size},
           "rev3": {"sha256": hashlib.sha256(REV3.read_bytes()).hexdigest(),
                    "bytes": REV3.stat().st_size},
           "take_copy_identical": (REV4.read_bytes() == (TAKE / "motion_fix.bvh").read_bytes())}

    # ---- bytes
    diff_rows, diff_cols = [], set()
    for i, (x, y) in enumerate(zip(raw3, raw4), 1):
        if x != y:
            diff_rows.append(i)
            for k, (p, q) in enumerate(zip(x.split(), y.split())):
                if p != q:
                    diff_cols.add(k)
    rep["bytes"] = {
        "hierarchy_identical": REV3.read_text().split("MOTION")[0]
                              == REV4.read_text().split("MOTION")[0],
        "rows_differing": len(diff_rows), "row_list": diff_rows,
        "columns_differing": len(diff_cols),
        "channel_names_changed": [names[k] for k in sorted(diff_cols)],
        "root_position_columns_touched": [names[k] for k in sorted(diff_cols) if k < 3],
        "row_runs": [],
    }
    if diff_rows:
        start = prev = diff_rows[0]
        for r in diff_rows[1:]:
            if r != prev + 1:
                rep["bytes"]["row_runs"].append([start, prev])
                start = r
            prev = r
        rep["bytes"]["row_runs"].append([start, prev])

    # ---- kinematics
    pos_sol, R_sol = fk(js, ds)
    pos3, R3 = fk(j3, d3)
    pos4, R4 = fk(j4, d4)

    def kin(pos):
        hip = pos["Hips"][:, 1]
        low = np.array([min(pos[j][f][1] for j in GRADED) for f in range(n)])
        foot = np.array([min(pos[j][f][1] for j in FEET) for f in range(n)])
        step = np.abs(np.diff(hip))
        return {"apex": round(float(hip.max()), 4), "apex_frame": int(hip.argmax()) + 1,
                "standing_f001": round(float(hip[0]), 4),
                "rise": round(float(hip.max() - hip[0]), 4),
                "root_step_max": round(float(step.max()), 4),
                "root_step_median": round(float(np.median(step)), 4),
                "low_min": round(float(low.min()), 4),
                "low_min_frame": int(low.argmin()) + 1,
                "foot_min": round(float(foot.min()), 4),
                "foot_min_frame": int(foot.argmin()) + 1}
    rep["kinematics"] = {"solved": kin(pos_sol), "rev3": kin(pos3), "rev4": kin(pos4)}
    rep["root_position_identical"] = bool(np.array_equal(pos3["Hips"], pos4["Hips"]))
    rep["hip_world_max_diff_m"] = float(np.abs(pos3["Hips"] - pos4["Hips"]).max())

    # ---- sole
    con = np.load(TAKE / "corrected_initial_contacts.npz")
    anchor = np.asarray(con["anchor_trajectory"], dtype=np.float64)
    refit = json.loads((PROJECT / "out/fresh_mocap_1124/vertical_refit.json").read_text())
    rows = refit["rows"]
    contact = np.array([bool(r["contact"]) and r.get("sole_after") is not None
                        for r in rows])
    plan = json.loads((PROJECT / "out/fresh_mocap_1124/plant_runs.json").read_text())
    plants = np.zeros(n, dtype=bool)
    for r in plan["runs"]:
        plants[r["start"] - 1:r["end"]] = True
    attach, off = sole_offsets(pos_sol, R_sol, anchor, n)
    sole3 = sole_world(pos3, R3, attach, off, n)
    sole4 = sole_world(pos4, R4, attach, off, n)
    sole_sol = sole_world(pos_sol, R_sol, attach, off, n)
    sole_low3 = sole3[:, :, 1].min(axis=1)
    sole_low4 = sole4[:, :, 1].min(axis=1)
    rep["sole"] = {
        "contact_frames": int(contact.sum()),
        "plant_frames": int(plants.sum()),
        "plant_list": [int(i) + 1 for i in np.flatnonzero(plants)],
        "rev3_contact_slide": slide_pairs(sole3, attach, contact, fps, n),
        "rev4_contact_slide": slide_pairs(sole4, attach, contact, fps, n),
        "rev3_plant_slide": slide_pairs(sole3, attach, plants, fps, n),
        "rev4_plant_slide": slide_pairs(sole4, attach, plants, fps, n),
        "rev3_contact_sole_y": {"min": round(float(sole_low3[contact].min()), 4),
                                "median": round(float(np.median(sole_low3[contact])), 4),
                                "max": round(float(sole_low3[contact].max()), 4)},
        "rev4_contact_sole_y": {"min": round(float(sole_low4[contact].min()), 4),
                                "median": round(float(np.median(sole_low4[contact])), 4),
                                "max": round(float(sole_low4[contact].max()), 4)},
        "rev4_plant_sole_y": {"min": round(float(sole_low4[plants].min()), 4),
                              "median": round(float(np.median(sole_low4[plants])), 4),
                              "max": round(float(sole_low4[plants].max()), 4)},
        "rev4_sole_y_min_all": {"value": round(float(sole_low4.min()), 4),
                                "frame": int(sole_low4.argmin()) + 1},
        "rev4_sole_penetration_frames": [
            [int(i) + 1, round(float(sole_low4[i]), 4)]
            for i in np.flatnonzero(sole_low4 < -0.004)],
        "planted_foot_sole_y": planted_sole_y(pos4, sole4, attach, plants, n),
        "rev3_planted_foot_sole_y": planted_sole_y(pos3, sole3, attach, plants, n),
    }
    # how far the sole moved on the frames the footage says are not plants
    moved = ~plants & contact
    rep["sole"]["rev4_frames_moved_up_to"] = {
        "n": int(moved.sum()),
        "sole_change_max_m": round(float(np.abs(sole_low4 - sole_low3)[moved].max()), 4)
        if moved.any() else None,
    }

    # ---- plants reproduced from the footage
    import torch
    kp = torch.load(str(TAKE / "exmr_keypoints.pt"), map_location="cpu", weights_only=False)
    kp = np.asarray(kp.detach().cpu() if hasattr(kp, "detach") else kp, dtype=np.float64)
    cam = Cam()
    rep["plants"] = {"runs": [], "candidates": []}
    for r in plan["candidate_runs"]:
        sp = run_speeds(kp, cam, pos_sol, r, fps)
        stills = [windowed_median(sp, i) for i in range(r["start"] - 1, r["end"] - 1)]
        drift_frames = max(1, r["end"] - r["start"])
        _, z0 = cam.project(pos_sol["LeftFoot" if r["foot"] == "left" else "RightFoot"]
                            [r["start"] - 1])
        k0 = 15 if r["foot"] == "left" else 16
        net = float(np.linalg.norm(kp[r["end"] - 1, k0, :2] - kp[r["start"] - 1, k0, :2]))
        drift = net * float(z0[0]) / cam.f / drift_frames
        row = {"foot": r["foot"], "start": r["start"], "end": r["end"],
               "mine_still": round(float(np.median(stills)), 4),
               "mine_still_p75": round(float(np.percentile(stills, 75)), 4),
               "mine_still_p90": round(float(np.percentile(stills, 90)), 4),
               "mine_still_max": round(float(np.max(stills)), 4),
               "mine_drift": round(drift, 4),
               "their_still": r["footage_still_median_m_per_frame"],
               "their_drift": r["footage_drift_m_per_frame"],
               "their_verdict": "kept" if "rejected" not in r else r["rejected"],
               "kept": "rejected" not in r}
        rep["plants"]["candidates"].append(row)
    rep["plants"]["kept_runs"] = [{"foot": r["foot"], "start": r["start"], "end": r["end"]}
                                  for r in plan["runs"]]

    # ---- footage vs take speed on the app's contact pairs
    cmp_rows = []
    for f in range(n - 1):
        if not (contact[f] and contact[f + 1]):
            continue
        k = int(attach[f, 0]) // 2
        kp_i = 15 if k == 0 else 16
        _, z = cam.project(pos_sol["LeftFoot" if k == 0 else "RightFoot"][f])
        m_per_px = float(z[0]) / cam.f
        foot_px = float(np.linalg.norm(kp[f + 1, kp_i, :2] - kp[f, kp_i, :2]))
        sole_m = float(np.linalg.norm(sole4[f + 1, k] - sole4[f, k]))
        cmp_rows.append({"pair": f"{f + 1}->{f + 2}", "foot": "L" if k == 0 else "R",
                         "footage_m": foot_px * m_per_px, "sole_m": sole_m,
                         "sole3_m": float(np.linalg.norm(sole3[f + 1, k] - sole3[f, k]))})
    fo = np.array([r["footage_m"] for r in cmp_rows])
    so = np.array([r["sole_m"] for r in cmp_rows])
    s3 = np.array([r["sole3_m"] for r in cmp_rows])
    rep["contact_pairs"] = {
        "n": len(cmp_rows),
        "footage_over_1cm": int((fo > 0.01).sum()),
        "footage_median_cm": round(float(np.median(fo)) * 100, 2),
        "sole4_median_cm": round(float(np.median(so)) * 100, 2),
        "sole3_median_cm": round(float(np.median(s3)) * 100, 2),
        "pairs_agreeing_within_1cm": int((np.abs(fo - so) <= 0.01).sum()),
        "sole4_slower_than_footage": int((so < fo).sum()),
        "worst_footage": sorted(cmp_rows, key=lambda r: -r["footage_m"])[:3],
        "worst_sole4": sorted(cmp_rows, key=lambda r: -r["sole_m"])[:3],
    }

    # ---- f110 and its window
    def px_err(pos, f, joint):
        uv, _ = cam.project(pos[joint][f])
        uv = uv[0]
        hip_uv = cam.project(pos["Hips"][f])[0][0]
        hip_kp = kp_points(kp, f, KP["Hips"])
        pt = kp_points(kp, f, KP[joint])
        return {"absolute": round(float(np.linalg.norm(uv - pt)), 2),
                "hips_relative": round(float(np.linalg.norm((uv - hip_uv) - (pt - hip_kp))), 2),
                "conf": round(float(np.mean([kp[f, k, 2] for k in KP[joint]])), 2)}

    f110 = {}
    for f in (106, 107, 108, 109, 110, 111, 112, 113, 114):
        f110[str(f)] = {j: {"rev3": px_err(pos3, f - 1, j), "rev4": px_err(pos4, f - 1, j)}
                        for j in ("LeftUpLeg", "LeftLeg", "LeftFoot", "LeftToeBase",
                                  "RightLeg", "RightFoot")}
    rep["f110"] = f110

    # ---- boundary pops: sole speed and max joint angular change per frame
    def ang_deg(Ra, Rb):
        c = (np.trace(Ra.T @ Rb) - 1) / 2
        return math.degrees(math.acos(max(-1.0, min(1.0, c))))
    ang = np.zeros(n - 1)
    for f in range(n - 1):
        ang[f] = max(ang_deg(R3[g][f], R4[g][f]) for g in GRADED)
    sole_speed4 = np.array([float(np.linalg.norm(sole4[f + 1] - sole4[f], axis=1).max())
                            for f in range(n - 1)])
    sole_speed3 = np.array([float(np.linalg.norm(sole3[f + 1] - sole3[f], axis=1).max())
                            for f in range(n - 1)])
    edges = []
    for r in plan["runs"]:
        for tag, f in (("in", r["start"] - 1), ("out", r["end"] - 1)):
            lo, hi = max(0, f - 3), min(n - 1, f + 4)
            edges.append({"run": f"{r['foot']} {r['start']}-{r['end']}", "edge": tag,
                          "frame": f + 1,
                          "rev3_speed": [round(float(v), 4) for v in sole_speed3[lo:hi]],
                          "rev4_speed": [round(float(v), 4) for v in sole_speed4[lo:hi]],
                          "rev4_joint_deg": [round(float(v), 2) for v in ang[lo:hi]]})
    rep["boundaries"] = {"window": "frames rows are (f)->(f+1)", "edges": edges,
                         "rev4_joint_change_max_deg": round(float(ang.max()), 2),
                         "rev4_joint_change_max_at": f"f{int(ang.argmax()) + 1}->f{int(ang.argmax()) + 2}",
                         "rev3_joint_change_max_deg": 0.0}

    # ---- stills
    ov = PROJECT / "out/fresh_mocap_1124/overlay"
    idx = json.loads((ov / "index.json").read_text())
    pngs = sorted(p.name for p in ov.glob("*.png"))
    rep["stills"] = {"count": len(pngs),
                     "first": pngs[0] if pngs else None,
                     "last": pngs[-1] if pngs else None,
                     "index_bvh_sha256": idx.get("bvh_sha256"),
                     "index_rows": len(idx.get("rows", [])),
                     "index_inside_mean": idx.get("joints_inside_box", {}).get("mean"),
                     "index_tilt_median": idx.get("torso_tilt_deg", {}).get("median"),
                     "mtime_newest": max((p.stat().st_mtime for p in ov.glob("*.png")),
                                         default=None)}

    # MediaPipe aligned error is measured by tools/qa_landmark_identity.py, the
    # instrument that produced the published 17.74; not duplicated here.

    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(rep, indent=1))
    print(json.dumps({k: v for k, v in rep.items()
                      if k in ("rev4", "bytes", "kinematics", "sole", "contact_pairs",
                               "stills")}, indent=1))
    print("plants:", json.dumps(rep["plants"]["candidates"], indent=1)[:4000])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
