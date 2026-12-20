#!/usr/bin/env python3
"""Quality's independent re-measurement of a take's BVH against its own camera.

Written from the BVH text and the take's `corrected_initial_joints.npz`, not
from the app's overlay code, so that a number here is a property of the bytes.

Tests run, in order:

  convention  forward kinematics with the ROOT OFFSET added vs left out, both
              compared against the take's own joint positions. Whichever matches
              is the exporter's convention; the other is a metre off.
  per frame   torso tilt, graded joints inside the tracked box, hip vs box
              centre, projected span vs box, lowest joint and its name.
  contact     lowest joint over time: standing frames outside the strike tell us
              what "planted" is for this skeleton.

    tools/qa_take_frames.py --take <take dir> --out out/qa/take_frames.json
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

import numpy as np

AXIS = {"X": 0, "Y": 1, "Z": 2}

GRADED = ["Hips", "Spine", "Spine1", "Spine2", "Neck", "Head",
          "LeftShoulder", "LeftArm", "LeftForeArm", "LeftHand",
          "RightShoulder", "RightArm", "RightForeArm", "RightHand",
          "LeftUpLeg", "LeftLeg", "LeftFoot", "LeftToeBase",
          "RightUpLeg", "RightLeg", "RightFoot", "RightToeBase"]

ORDER = ["Hips", "LeftUpLeg", "RightUpLeg", "Spine", "LeftLeg", "RightLeg",
         "Spine1", "LeftFoot", "RightFoot", "Spine2", "LeftToeBase",
         "RightToeBase", "Neck", "LeftShoulder", "RightShoulder", "Head",
         "LeftArm", "RightArm", "LeftForeArm", "RightForeArm", "LeftHand",
         "RightHand"]


def _rot(axis: int, deg: float) -> np.ndarray:
    t = math.radians(deg)
    c, s = math.cos(t), math.sin(t)
    if axis == 0:
        return np.array([[1.0, 0.0, 0.0], [0.0, c, -s], [0.0, s, c]])
    if axis == 1:
        return np.array([[c, 0.0, s], [0.0, 1.0, 0.0], [-s, 0.0, c]])
    return np.array([[c, -s, 0.0], [s, c, 0.0], [0.0, 0.0, 1.0]])


class J:
    __slots__ = ("name", "offset", "channels", "parent")

    def __init__(self, name, parent):
        self.name = name
        self.parent = parent
        self.offset = np.zeros(3)
        self.channels: list[str] = []


def parse_bvh(path: Path):
    joints: list[J] = []
    stack: list = []
    n_frames = None
    frame_time = None
    rows: list[list[float]] = []
    mode = "hierarchy"
    for raw in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw.strip()
        if not line:
            continue
        if mode == "hierarchy":
            if line == "MOTION":
                mode = "motion"
                continue
            if line.startswith(("ROOT", "JOINT")):
                j = J(line.split()[1], next((x for x in reversed(stack) if x is not None), None))
                joints.append(j)
                stack.append(j)
                continue
            if line == "End Site":
                stack.append(None)
                continue
            if line == "{":
                continue
            if line == "}":
                if stack:
                    stack.pop()
                continue
            if line.startswith("OFFSET"):
                cur = next((x for x in reversed(stack) if x is not None), None)
                if cur is not None:
                    cur.offset = np.array([float(v) for v in line.split()[1:4]])
                continue
            if line.startswith("CHANNELS"):
                cur = next((x for x in reversed(stack) if x is not None), None)
                if cur is not None:
                    cur.channels = line.split()[2:]
                continue
            continue
        if line.startswith("Frames:"):
            n_frames = int(line.split(":")[1])
            continue
        if line.startswith("Frame Time:"):
            frame_time = float(line.split(":")[1])
            continue
        rows.append([float(v) for v in line.split()])
    data = np.asarray(rows, dtype=np.float64)
    assert n_frames == data.shape[0], (n_frames, data.shape)
    return joints, frame_time, n_frames, data


def fk(joints: list[J], data: np.ndarray):
    index = {id(j): i for i, j in enumerate(joints)}
    starts = []
    cursor = 0
    for j in joints:
        starts.append(cursor)
        cursor += len(j.channels)
    frames = data.shape[0]
    out = {j.name: np.zeros((frames, 3)) for j in joints}
    for fi in range(frames):
        row = data[fi]
        wr, wt = {}, {}
        for ji, j in enumerate(joints):
            R = np.eye(3)
            t = j.offset.copy()
            c = starts[ji]
            for tok in j.channels:
                v = row[c]
                c += 1
                if tok.endswith("position"):
                    t[AXIS[tok[0]]] += v
                else:
                    R = R @ _rot(AXIS[tok[0]], v)
            if j.parent is None:
                wr[ji], wt[ji] = R, t
            else:
                p = index[id(j.parent)]
                wr[ji] = wr[p] @ R
                wt[ji] = wt[p] + wr[p] @ t
            out[j.name][fi] = wt[ji]
    return out


def project(pts: np.ndarray, K: np.ndarray, w2c: np.ndarray) -> np.ndarray:
    cam = pts @ w2c[:, :3].T + w2c[:, 3]
    d = cam[:, 2]
    d = np.where(np.abs(d) < 1e-6, 1e-6, d)
    return np.stack((K[0, 0] * cam[:, 0] / d + K[0, 2],
                     K[1, 1] * cam[:, 1] / d + K[1, 2]), axis=1)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--take", required=True, type=Path)
    ap.add_argument("--bvh", type=Path, help="defaults to <take>/motion.bvh")
    ap.add_argument("--out", required=True, type=Path)
    a = ap.parse_args()

    joints, frame_time, n_frames, data = parse_bvh(a.bvh or a.take / "motion.bvh")
    root_offset = joints[0].offset.copy()

    ref = np.asarray(np.load(a.take / "corrected_initial_joints.npz", allow_pickle=False)["joints"],
                     dtype=np.float64)
    # ref is (F, 22, 3) in ORDER; joints npz has no finger joints.
    conv = {}
    for label, off in (("root_offset_added", root_offset), ("root_offset_zeroed", np.zeros(3))):
        joints[0].offset = off.copy()
        world = fk(joints, data)
        mine = np.stack([world[n][: ref.shape[0]] for n in ORDER], axis=1)
        conv[label] = {
            "max_abs_diff_m": round(float(np.abs(mine - ref).max()), 6),
            "root_y_f001": round(float(world["Hips"][0, 1]), 4),
            "lowest_joint_f001": round(float(min(world[n][0, 1] for n in GRADED)), 4),
        }
    best = min(conv, key=lambda k: conv[k]["max_abs_diff_m"])
    joints[0].offset = root_offset if best == "root_offset_added" else np.zeros(3)
    world = fk(joints, data)

    cam = json.loads((a.take / "scene_camera.json").read_text(encoding="utf-8"))
    K = np.asarray(cam["K"], dtype=np.float64)
    w2c = np.asarray(cam["world_to_camera"], dtype=np.float64)[:3, :4]
    track = np.load(a.take / "tracking.npz", allow_pickle=True)
    boxes = np.asarray(track["boxes"], dtype=np.float64)
    observed = np.asarray(track["observed"], dtype=bool)
    frames = min(n_frames, boxes.shape[0])

    hip = world["Hips"][:frames]
    torso = world["Neck"][:frames] - hip
    nrm = np.linalg.norm(torso, axis=1)
    cos = np.divide(torso[:, 1], nrm, out=np.ones_like(nrm), where=nrm > 1e-9)
    tilt = np.degrees(np.arccos(np.clip(cos, -1.0, 1.0)))

    rows = []
    for fi in range(frames):
        names = [n for n in GRADED]
        pts = np.stack([world[n][fi] for n in names])
        uv = project(pts, K, w2c)
        x0, y0, x1, y1 = boxes[fi]
        inside = (uv[:, 0] >= x0) & (uv[:, 0] <= x1) & (uv[:, 1] >= y0) & (uv[:, 1] <= y1)
        lows = pts[:, 1]
        lo = int(np.argmin(lows))
        rows.append({
            "frame": fi + 1,
            "observed": bool(observed[fi]),
            "tilt": round(float(tilt[fi]), 2),
            "inside": int(inside.sum()),
            "outside": [names[i] for i in range(len(names)) if not inside[i]],
            "box": [round(float(v), 1) for v in boxes[fi]],
            "box_w": round(float(x1 - x0), 1),
            "box_h": round(float(y1 - y0), 1),
            "span_w": round(float(uv[:, 0].max() - uv[:, 0].min()), 1),
            "span_h": round(float(uv[:, 1].max() - uv[:, 1].min()), 1),
            "skel_cx": round(float(uv[:, 0].mean()), 1),
            "box_cx": round(float((x0 + x1) / 2), 1),
            "skel_y0": round(float(uv[:, 1].min()), 1),
            "skel_y1": round(float(uv[:, 1].max()), 1),
            "low": round(float(lows[lo]), 4),
            "low_joint": names[lo],
            "hip_y_m": round(float(hip[fi, 1]), 4),
            "hip_px": [round(float(uv[0, 0]), 1), round(float(uv[0, 1]), 1)],
        })

    low = np.array([r["low"] for r in rows])
    ins = np.array([r["inside"] for r in rows])
    spanw = np.array([r["span_w"] for r in rows])
    boxw = np.array([r["box_w"] for r in rows])
    spanh = np.array([r["span_h"] for r in rows])
    boxh = np.array([r["box_h"] for r in rows])

    def seg(lo, hi):
        s = slice(lo - 1, hi)
        return {
            "frames": [lo, hi],
            "inside_min": int(ins[s].min()),
            "inside_mean": round(float(ins[s].mean()), 2),
            "low_median": round(float(np.median(low[s])), 4),
            "low_min": round(float(low[s].min()), 4),
            "span_w_over_box_w_median": round(float(np.median(spanw[s] / boxw[s])), 2),
            "span_h_over_box_h_median": round(float(np.median(spanh[s] / boxh[s])), 2),
            "tilt_max": round(float(tilt[s].max()), 2),
        }

    out = {
        "take": str(a.take),
        "bvh_sha256_note": "recorded by the grader, not by this tool",
        "frames": frames,
        "fps": round(1.0 / frame_time, 4),
        "convention": {"root_offset_in_bvh": [round(float(v), 4) for v in root_offset],
                       "tested": conv, "used": best},
        "torso_tilt_deg": {"min": round(float(tilt.min()), 2),
                           "median": round(float(np.median(tilt)), 2),
                           "max": round(float(tilt.max()), 2),
                           "inverted_frames": [int(i + 1) for i in np.where(tilt > 90)[0]]},
        "joints_inside_box": {"all_inside": int((ins == 22).sum()),
                              "any_outside": int((ins < 22).sum()),
                              "mean": round(float(ins.mean()), 2),
                              "min": int(ins.min()),
                              "min_frames": [int(i + 1) for i in np.where(ins == ins.min())[0]],
                              "histogram": {str(k): int((ins == k).sum()) for k in range(0, 23) if (ins == k).any()}},
        "lowest_joint_m": {"min": round(float(low.min()), 3),
                           "median": round(float(np.median(low)), 3),
                           "max": round(float(low.max()), 3),
                           "frames_below_zero": [int(i + 1) for i in np.where(low < 0)[0]],
                           "frames_below_minus_2cm": [int(i + 1) for i in np.where(low < -0.02)[0]]},
        "segments": {"standing_start": seg(1, 60), "windup": seg(61, 98),
                     "strike_flight": seg(99, 131), "landing_settle": seg(132, 163)},
        "rows": rows,
    }
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(out, indent=1), encoding="utf-8")
    print(json.dumps({k: v for k, v in out.items() if k != "rows"}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
