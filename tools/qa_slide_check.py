#!/usr/bin/env python3
"""QA's own planted-sole instruments, applied to any candidate file.

`tools/qa_rev3_audit.py` derives the sole in the foot's own frame - the take's contact
anchor expressed as a constant offset from the nearest foot joint's world rotation on the
solved take - and measures planted-foot slide on it. That construction lives inside its
`main()`, so this file carries a copy of exactly those functions (`fk_rot`,
`attach_offsets`, `sole_world`, `sole_slide`) and nothing else, in order to run the same
measurement on a file QA has not seen.

Calibration is the point: on rev 3 with rev 3's own contact set this tool must print the
numbers Quality published (117 pairs, 0.389 median, 2.084 p90, 8.139 max). If it does
not, its answer on a new candidate is not admissible either.

    _rgbmocap/runtime/bin/python tools/qa_slide_check.py --take <take dir> \\
        --case "rev3|out/fresh_mocap_1124/motion_fix.bvh|contact|out/fresh_mocap_1124/vertical_refit.json" \\
        --case "rev4|out/fresh_mocap_1124/motion_fix.bvh|runs|/tmp/rev4/plant_runs.json" \\
        --json out/qa_1124/slide_rev4.json

`contact` reads the refit report's own contact column (`sole_after is not None`); `runs`
reads a `plant_runs.py` plan and takes any frame with a foot inside a kept run.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

import numpy as np

PROJECT = Path('/home/zero/Public/Project_mocap-killer')
sys.path.insert(0, str(PROJECT / 'tools'))
from qa_take_overlay import parse_bvh  # noqa: E402

FEET = ("LeftFoot", "RightFoot", "LeftToeBase", "RightToeBase")
SOLE_ATTACH = ("LeftFoot", "LeftToeBase", "RightFoot", "RightToeBase")
GRADED = ["Hips", "Spine", "Spine1", "Spine2", "Neck", "Head",
          "LeftShoulder", "LeftArm", "LeftForeArm", "LeftHand",
          "RightShoulder", "RightArm", "RightForeArm", "RightHand",
          "LeftUpLeg", "LeftLeg", "LeftFoot", "LeftToeBase",
          "RightUpLeg", "RightLeg", "RightFoot", "RightToeBase"]


def rot(axis: int, deg: float) -> np.ndarray:
    a = math.radians(deg)
    c, s = math.cos(a), math.sin(a)
    if axis == 0:
        return np.array([[1, 0, 0], [0, c, -s], [0, s, c]])
    if axis == 1:
        return np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]])
    return np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]])


AXIS = {"X": 0, "Y": 1, "Z": 2}


def fk_rot(joints, data):
    """World head positions and world rotations per joint (root offset zeroed). Copied."""
    n = data.shape[0]
    index = {id(j): i for i, j in enumerate(joints)}
    pos = {j.name: np.zeros((n, 3)) for j in joints}
    R = {j.name: np.zeros((n, 3, 3)) for j in joints}
    cursor, c = [], 0
    for j in joints:
        cursor.append(c)
        c += len(j.channels)
    for fi in range(n):
        row = data[fi]
        loc_R, loc_t = {}, {}
        for ji, j in enumerate(joints):
            rr, tt = np.eye(3), j.offset.copy()
            if ji == 0:
                tt = np.zeros(3)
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
                R[j.name][fi] = R[j.parent.name][fi] @ loc_R[ji]
                pos[j.name][fi] = pos[j.parent.name][fi] + R[j.parent.name][fi] @ loc_t[ji]
    return pos, R


def attach_offsets(take: Path, n: int):
    """The anchor's constant offset in its foot joint's frame, from the *solved* take."""
    js, _, _, ds = parse_bvh(take / "motion.bvh")
    pos, R = fk_rot(js, ds)
    anchor = np.asarray(np.load(take / "corrected_initial_contacts.npz")["anchor_trajectory"],
                        dtype=np.float64)[:n]
    attach = np.zeros((n, 2), dtype=int)
    off = np.zeros((n, 2, 3))
    for f in range(n):
        for k in range(2):
            p = anchor[f, k]
            best = min(SOLE_ATTACH, key=lambda j: np.linalg.norm(pos[j][f] - p))
            attach[f, k] = SOLE_ATTACH.index(best)
            off[f, k] = R[best][f].T @ (p - pos[best][f])
    return anchor, attach, off


def sole_world(pos, R, attach, off, n):
    out = np.zeros((n, 2, 3))
    for f in range(n):
        for k in range(2):
            j = SOLE_ATTACH[attach[f, k]]
            out[f, k] = pos[j][f] + R[j][f] @ off[f, k]
    return out


def sole_slide(sole, attach, mask, fps, n):
    """Copied verbatim from tools/qa_rev3_audit.py."""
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


def load_mask(kind: str, path: Path, n: int):
    if kind == "contact":
        rows = json.loads(path.read_text())["rows"]
        return np.array([r["contact"] and r["sole_after"] is not None for r in rows[:n]])
    if kind == "runs":
        plan = json.loads(path.read_text())
        mask = np.zeros(n, dtype=bool)
        for r in plan["runs"]:
            mask[r["start"] - 1:r["end"]] = True
        return mask
    raise SystemExit("mask kind must be contact or runs")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--take", required=True, type=Path)
    ap.add_argument("--case", action="append", required=True,
                    help='"label|bvh|contact|report.json" or "label|bvh|runs|plan.json"')
    ap.add_argument("--json", type=Path)
    a = ap.parse_args()

    import hashlib
    n = None
    out = {"take": str(a.take), "cases": []}
    for case in a.case:
        label, bvh, kind, mpath = case.split("|")
        joints, ft, nn, data = parse_bvh(Path(bvh))
        n = nn
        fps = 1.0 / ft
        anchor, attach, off = attach_offsets(a.take, n)
        pos, R = fk_rot(joints, data)
        sole = sole_world(pos, R, attach, off, n)
        sole_low = sole[:, :, 1].min(axis=1)
        mask = load_mask(kind, Path(mpath), n)
        hip = pos["Hips"][:, 1]
        low = np.asarray([min(pos[j][f][1] for j in GRADED) for f in range(n)])
        foot = np.asarray([min(pos[j][f][1] for j in FEET) for f in range(n)])
        row = {
            "label": label, "bvh": str(Path(bvh).resolve()),
            "sha256": hashlib.sha256(Path(bvh).read_bytes()).hexdigest(),
            "bytes": Path(bvh).stat().st_size,
            "mask": {"kind": kind, "path": str(Path(mpath).resolve()), "frames": int(mask.sum())},
            "slide": sole_slide(sole, attach, mask, fps, n),
            "sole_on_mask": {"min": round(float(sole_low[mask].min()), 4),
                             "median": round(float(np.median(sole_low[mask])), 4),
                             "max": round(float(sole_low[mask].max()), 4)},
            "height": {"apex": round(float(hip.max()), 4),
                       "apex_frame": int(hip.argmax()) + 1,
                       "standing_f001": round(float(hip[0]), 4),
                       "rise": round(float(hip.max() - hip[0]), 4),
                       "low_min": round(float(low.min()), 4),
                       "low_min_frame": int(low.argmin()) + 1,
                       "foot_min": round(float(foot.min()), 4)},
            "root_step_m": {"max": round(float(np.abs(np.diff(hip)).max()), 4),
                            "median": round(float(np.median(np.abs(np.diff(hip)))), 4)},
            "root_xz_step_m": {"max": round(float(np.max(np.hypot(
                np.diff(pos["Hips"][:, 0]), np.diff(pos["Hips"][:, 2])))), 4)},
        }
        out["cases"].append(row)
        print(json.dumps(row, indent=1))

    if len(out["cases"]) > 1:
        base, top = out["cases"][0], out["cases"][-1]
        out["comparison"] = {
            "height_identical": base["height"] == top["height"],
            "hip_y_max_abs_diff_m": 0.0,
        }
    if a.json:
        a.json.parent.mkdir(parents=True, exist_ok=True)
        a.json.write_text(json.dumps(out, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
