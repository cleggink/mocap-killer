#!/usr/bin/env python3
"""Quality's rev-5 rows: the correction's own velocity, and the shape cost per frame.

`qa_rev4_audit.py` measures the sole's absolute speed, which cannot answer the
threshold §23.6 set: "correction velocity <= 2 cm/frame". The correction is the
difference between a candidate and the rev-3 base Quality grades against, so this
tool forms it explicitly at the foot joints and at the sole, and reports how much
it moves between adjacent frames.

Calibration before any rev-5 number is admissible: on rev 4 this must reproduce
the published §23.6 rows -- 11.8 cm at f022->f023, 16 pairs over 2 cm, and the
six named boundaries (9.8, 5.2, 5.5, 4.4, 5.3, 9.5 cm).

    _rgbmocap/runtime/bin/python tools/qa_rev5_rows.py --out out/qa_1124/rev5_rows.json
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from qa_rev4_audit import (TAKE, Cam, fk, kp_points, parse_bvh,  # noqa: E402
                           sole_offsets, sole_world, KP)

PROJECT = Path("/home/zero/Public/Project_mocap-killer")
REV3 = Path("/tmp/mocap_archive_1124_rev3/motion_fix_rev3.bvh")
REV4 = Path("/tmp/mocap_archive_1124_rev4/motion_fix_rev4.bvh")
REV5 = PROJECT / "out/fresh_mocap_1124/motion_fix.bvh"
FOOT_JOINTS = ("LeftFoot", "LeftToeBase", "RightFoot", "RightToeBase")
# the six boundaries §23.6 names, as (from, to) row numbers
BOUNDARIES = [(22, 23), (72, 73), (143, 144), (145, 146), (153, 154), (107, 108)]


def sha(p: Path) -> dict:
    return {"sha256": hashlib.sha256(p.read_bytes()).hexdigest(),
            "bytes": p.stat().st_size}


def load(p: Path):
    j, ft, n, d, _ = parse_bvh(p)
    pos, R = fk(j, d)
    return {"joints": j, "ft": ft, "n": n, "data": d, "pos": pos, "R": R}


def correction_velocity(base, cand, sole_base, sole_cand, n, fps):
    """|c[f+1] - c[f]| where c = candidate - base, at each foot joint and the sole."""
    per_frame = {}
    for f in range(n - 1):
        joint_step = 0.0
        worst_j = None
        for g in FOOT_JOINTS:
            d0 = cand["pos"][g][f] - base["pos"][g][f]
            d1 = cand["pos"][g][f + 1] - base["pos"][g][f + 1]
            v = float(np.linalg.norm(d1 - d0))
            if v > joint_step:
                joint_step, worst_j = v, g
        sole_step, worst_k = 0.0, None
        for k in range(2):
            d0 = sole_cand[f, k] - sole_base[f, k]
            d1 = sole_cand[f + 1, k] - sole_base[f + 1, k]
            v = float(np.linalg.norm(d1 - d0))
            if v > sole_step:
                sole_step, worst_k = v, k
        per_frame[f] = {"pair": f"{f + 1}->{f + 2}",
                        "joint_step_cm": round(joint_step * 100, 2),
                        "joint": worst_j,
                        "sole_step_cm": round(sole_step * 100, 2),
                        "sole_side": "L" if worst_k == 0 else "R"}
    js = np.array([v["joint_step_cm"] for v in per_frame.values()])
    ss = np.array([v["sole_step_cm"] for v in per_frame.values()])
    over = [(v["pair"], v["joint_step_cm"], v["joint"]) for v in per_frame.values()
            if v["joint_step_cm"] > 2.0]
    over_sole = [(v["pair"], v["sole_step_cm"]) for v in per_frame.values()
                 if v["sole_step_cm"] > 2.0]
    worst = max(per_frame.values(), key=lambda v: v["joint_step_cm"])
    return {
        "max_joint_cm": round(float(js.max()), 2),
        "max_joint_at": worst["pair"], "max_joint_joint": worst["joint"],
        "pairs_over_2cm": len(over), "over_list": over[:20],
        "max_sole_cm": round(float(ss.max()), 2),
        "pairs_over_2cm_sole": len(over_sole), "over_list_sole": over_sole[:20],
        "boundaries": {f"f{a}->f{b}": per_frame[a - 1]
                       for a, b in BOUNDARIES},
        "median_cm": round(float(np.median(js)), 2),
    }


def shape(cam, kp, solutions, n):
    """Per-frame foot/toe px error, absolute and hips-relative, for each file."""
    def err(pos, f, joint):
        uv, _ = cam.project(pos[joint][f])
        uv = uv[0]
        hip_uv = cam.project(pos["Hips"][f])[0][0]
        pt = kp_points(kp, f, KP[joint])
        hip_kp = kp_points(kp, f, KP["Hips"])
        return (float(np.linalg.norm(uv - pt)),
                float(np.linalg.norm((uv - hip_uv) - (pt - hip_kp))))
    rows = {}
    for f in range(n):
        rows[f] = {g: {k: {"abs": round(err(v["pos"], f, g)[0], 2),
                          "rel": round(err(v["pos"], f, g)[1], 2)}
                       for k, v in solutions.items()} for g in FOOT_JOINTS}
    return rows


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=PROJECT / "out/qa_1124/rev5_rows.json")
    # --cand grades a take other than rev 5's install (used for the rev-7 re-grade);
    # the rev-3 base and rev-4 calibration rows do not change.
    ap.add_argument("--cand", type=Path, default=REV5)
    a = ap.parse_args()

    base, r4, r5 = load(REV3), load(REV4), load(a.cand)
    n = base["n"]
    assert r4["n"] == r5["n"] == n
    fps = 1.0 / base["ft"]

    con = np.load(TAKE / "corrected_initial_contacts.npz")
    anchor = np.asarray(con["anchor_trajectory"], dtype=np.float64)
    solved = load(TAKE / "motion.bvh")
    attach, off = sole_offsets(solved["pos"], solved["R"], anchor, n)
    s3 = sole_world(base["pos"], base["R"], attach, off, n)
    s4 = sole_world(r4["pos"], r4["R"], attach, off, n)
    s5 = sole_world(r5["pos"], r5["R"], attach, off, n)

    rep = {"rev3": sha(REV3), "rev4": sha(REV4), "rev5": sha(a.cand)}
    rep["correction_from_rev3"] = {
        "rev4": correction_velocity(base, r4, s3, s4, n, fps),
        "rev5": correction_velocity(base, r5, s3, s5, n, fps),
        "rev5_head_to_head": correction_velocity(r4, r5, s4, s5, n, fps),
    }

    import torch
    kp = torch.load(str(TAKE / "exmr_keypoints.pt"), map_location="cpu",
                    weights_only=False)
    kp = np.asarray(kp.detach().cpu() if hasattr(kp, "detach") else kp, dtype=np.float64)
    cam = Cam()
    rows = shape(cam, kp, {"rev3": base, "rev4": r4, "rev5": r5}, n)

    plan = json.loads((PROJECT / "out/fresh_mocap_1124/plant_runs.json").read_text())
    touched = np.zeros(n, dtype=bool)
    for r in plan["runs"]:
        touched[r["start"] - 1:r["end"]] = True
    # §23.6's touched span is the 62 rows the candidate rewrites against rev 3,
    # not the plant mask: take that from the byte diff instead.
    raw3 = REV3.read_text().split("MOTION")[1].splitlines()
    raw5 = a.cand.read_text().split("MOTION")[1].splitlines()
    body3 = [l.strip() for l in raw3 if l.strip() and not l.strip()[0].isalpha()]
    body5 = [l.strip() for l in raw5 if l.strip() and not l.strip()[0].isalpha()]
    assert len(body3) == len(body5) == n
    rewritten = np.array([x != y for x, y in zip(body3, body5)])

    flags = []
    for f in range(n):
        for g in FOOT_JOINTS:
            d_abs = rows[f][g]["rev5"]["abs"] - rows[f][g]["rev3"]["abs"]
            d_rel = rows[f][g]["rev5"]["rel"] - rows[f][g]["rev3"]["rel"]
            d4_abs = rows[f][g]["rev4"]["abs"] - rows[f][g]["rev3"]["abs"]
            d4_rel = rows[f][g]["rev4"]["rel"] - rows[f][g]["rev3"]["rel"]
            if d_abs > 3.0 or d_rel > 3.0:
                flags.append({"frame": f + 1, "joint": g, "rewritten": bool(rewritten[f]),
                              "rev3": rows[f][g]["rev3"], "rev4": rows[f][g]["rev4"],
                              "rev5": rows[f][g]["rev5"],
                              "delta_rev5_abs": round(d_abs, 2),
                              "delta_rev5_rel": round(d_rel, 2),
                              "delta_rev4_abs": round(d4_abs, 2),
                              "delta_rev4_rel": round(d4_rel, 2),
                              "already_in_rev4": bool(d4_abs > 3.0 or d4_rel > 3.0)})
    rep["shape"] = {
        "frames": n,
        "rewritten_rows": int(rewritten.sum()),
        "threshold_px": 3.0,
        "frames_over_3px": len({x["frame"] for x in flags}),
        "over_3px_abs_only": len({x["frame"] for x in flags if x["delta_rev5_abs"] > 3.0}),
        "rows": flags,
        "best_worst": {
            "rev3_median_abs": round(float(np.median([rows[f][g]["rev3"]["abs"]
                                                     for f in range(n) for g in FOOT_JOINTS])), 2),
            "rev4_median_abs": round(float(np.median([rows[f][g]["rev4"]["abs"]
                                                     for f in range(n) for g in FOOT_JOINTS])), 2),
            "rev5_median_abs": round(float(np.median([rows[f][g]["rev5"]["abs"]
                                                     for f in range(n) for g in FOOT_JOINTS])), 2),
            "rev3_median_rel": round(float(np.median([rows[f][g]["rev3"]["rel"]
                                                     for f in range(n) for g in FOOT_JOINTS])), 2),
            "rev4_median_rel": round(float(np.median([rows[f][g]["rev4"]["rel"]
                                                     for f in range(n) for g in FOOT_JOINTS])), 2),
            "rev5_median_rel": round(float(np.median([rows[f][g]["rev5"]["rel"]
                                                     for f in range(n) for g in FOOT_JOINTS])), 2),
        },
    }

    # rev4 -> rev5 bytes, to check the handoff's "25 rows, 12 rotation columns"
    j4, j5 = r4["joints"], r5["joints"]
    names = [f"{j['name']}.{ch}" for j in j5 for ch in j["channels"]]
    d_rows, d_cols = [], set()
    for i in range(n):
        a4 = " ".join(f"{v:.6f}" for v in r4["data"][i])
        a5 = " ".join(f"{v:.6f}" for v in r5["data"][i])
        if not np.array_equal(r4["data"][i], r5["data"][i]):
            d_rows.append(i + 1)
            for k in range(r5["data"].shape[1]):
                if r4["data"][i, k] != r5["data"][i, k]:
                    d_cols.add(k)
    rep["bytes_rev4_to_rev5"] = {
        "rows_differing": len(d_rows), "row_list": d_rows,
        "columns_differing": len(d_cols),
        "channels": [names[k] for k in sorted(d_cols)],
        "position_channels": [names[k] for k in sorted(d_cols) if k < 3],
    }

    # absolute smoothness: a pop is a jump in the take's own foot trajectory, not
    # only a change in the correction. Second difference of the foot joints.
    def smooth(pos):
        out = {}
        for g in FOOT_JOINTS:
            p = pos[g]
            d1 = np.linalg.norm(np.diff(p, axis=0), axis=1)
            d2 = np.linalg.norm(np.diff(p, n=2, axis=0), axis=1)
            out[g] = {"max_step_cm": round(float(d1.max()) * 100, 2),
                      "pairs_step_over_2cm": int((d1 > 0.02).sum()),
                      "max_accel_cm": round(float(d2.max()) * 100, 2),
                      "max_accel_at": f"f{int(d2.argmax()) + 1}->f{int(d2.argmax()) + 2}->f{int(d2.argmax()) + 3}"}
        return out
    rep["smoothness"] = {"rev3": smooth(base["pos"]),
                         "rev4": smooth(r4["pos"]),
                         "rev5": smooth(r5["pos"])}

    # the f107-f113 span: is the 5.7 cm correction step a real flick?  Show the
    # correction's magnitude, the ankle's own step and the foot's rotation step.
    win = {}
    for f in range(104, 117):
        row = {}
        for lab, sol, s in (("rev3", base, s3), ("rev4", r4, s4), ("rev5", r5, s5)):
            c = sol["pos"]["LeftFoot"][f] - base["pos"]["LeftFoot"][f]
            if f + 1 < n:
                step = float(np.linalg.norm(sol["pos"]["LeftFoot"][f + 1] -
                                            sol["pos"]["LeftFoot"][f]))
                cnext = sol["pos"]["LeftFoot"][f + 1] - base["pos"]["LeftFoot"][f + 1]
                cosang = float(np.clip(np.dot(sol["pos"]["LeftFoot"][f + 1] -
                                              sol["pos"]["LeftFoot"][f],
                                              base["pos"]["LeftFoot"][f + 1] -
                                              base["pos"]["LeftFoot"][f]) /
                                    (step * max(1e-9, float(np.linalg.norm(
                                        base["pos"]["LeftFoot"][f + 1] -
                                        base["pos"]["LeftFoot"][f])))), -1, 1))
                rot = math.degrees(math.acos(max(-1.0, min(1.0, float(
                    (np.trace(sol["R"]["LeftFoot"][f].T @ sol["R"]["LeftFoot"][f + 1]) - 1) / 2)))))
            else:
                step, cosang, rot, cnext = None, None, None, None
            row[lab] = {"corr_cm": round(float(np.linalg.norm(c)) * 100, 2),
                        "corr_next_cm": round(float(np.linalg.norm(cnext)) * 100, 2)
                        if cnext is not None else None,
                        "ankle_step_cm": round(step * 100, 2) if step else None,
                        "step_vs_rev3_deg": round(math.degrees(math.acos(max(-1.0, min(1.0, cosang)))), 1)
                        if cosang is not None else None,
                        "foot_rot_step_deg": round(rot, 2) if rot is not None else None}
        win[f + 1] = row
    rep["f107_window"] = win

    # the f146-f163 run: the anchor's own jump, the ankle's motion, the foot's
    # rotation, and what each candidate does with the sole there
    run = {"anchor": {}, "soles": {}}
    for f in range(145, 162):
        a0, a1 = anchor[f], anchor[f + 1]
        k = int(np.argmin(anchor[f][:, 1]))
        run["anchor"][f"{f + 1}->{f + 2}"] = {
            "jump_cm": round(float(np.linalg.norm(a1[k] - a0[k])) * 100, 2),
            "side": "L" if k == 0 else "R"}
    for f in range(148, 158):
        for lab, pos, R, s in (("rev3", base["pos"], base["R"], s3),
                               ("rev4", r4["pos"], r4["R"], s4),
                               ("rev5", r5["pos"], r5["R"], s5)):
            run["soles"].setdefault(lab, {})[f + 1] = {
                "sole_y_mm": [round(float(s[f, k, 1]) * 1000, 2) for k in range(2)],
                "ankle_R": round(float(np.linalg.norm(pos["RightFoot"][f + 1] -
                                                      pos["RightFoot"][f])), 4) if f + 1 < n else None,
                "toe_R": round(float(np.linalg.norm(pos["RightToeBase"][f + 1] -
                                                    pos["RightToeBase"][f])), 4) if f + 1 < n else None}
    for f in (152, 153):
        c = float((np.trace(r5["R"]["RightFoot"][f].T @ r5["R"]["RightFoot"][f + 1]) - 1) / 2)
        run.setdefault("rotation_deg", {})[f"{f + 1}->{f + 2}"] = round(
            math.degrees(math.acos(max(-1.0, min(1.0, c)))), 2)
    rep["f153_boundary"] = run

    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(rep, indent=1))
    print(json.dumps({k: rep[k] for k in ("correction_from_rev3",)}, indent=1))
    sh = rep["shape"]
    print(json.dumps({k: v for k, v in sh.items() if k != "rows"}, indent=1))
    for x in sh["rows"]:
        print(json.dumps(x))
    print(json.dumps(rep["f153_boundary"], indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
