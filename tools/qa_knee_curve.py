#!/usr/bin/env python3
"""Independent knee-extension curve and channel diff for a BVH take.

Quality-side checker: own BVH parser and forward kinematics, no gate code and no
Blender.  Extension is 180 deg minus the angle between the thigh
(parent -> knee joint) and the shin (knee -> ankle), so a straight leg is 180
and the gate's "knee angle" convention is reproduced.

  .venv-pose/bin/python tools/qa_knee_curve.py TAKE.bvh [--side left]
  .venv-pose/bin/python tools/qa_knee_curve.py TAKE.bvh --compare BASE.bvh

--compare prints every channel whose value differs between the two files, with
the frames and the before/after values, which is how a claimed "only channel X
on frames N-M changed" edit is verified.
"""
from __future__ import annotations

import argparse
import math
import re
import sys

import numpy as np

TOKEN = re.compile(r"(ROOT|JOINT)\s+(\S+)|End\s+Site|CHANNELS\s+(\d+)\s+([^\r\n]+)|\{|\}|\n")


def parse(path):
    text = open(path, "r", errors="replace").read()
    hierarchy, motion = text.split("MOTION", 1)

    joints, parents, channels = [], {}, {}
    stack = []
    for m in TOKEN.finditer(hierarchy):
        tok = m.group(0)
        if m.group(1):
            name = m.group(2)
            joints.append(name)
            parents[name] = stack[-1] if stack else None
            channels[name] = []
            stack.append(name)
        elif tok.startswith("End"):
            stack.append("#site")
        elif m.group(3):
            if stack and stack[-1] != "#site":
                channels[stack[-1]] = m.group(4).split()
        elif tok == "}":
            stack.pop()

    offsets = {}
    stack = []
    for line in hierarchy.splitlines():
        t = line.strip()
        m = re.match(r"(ROOT|JOINT)\s+(\S+)", t)
        if m:
            stack.append(m.group(2))
            continue
        if t.startswith("End Site"):
            stack.append("#site")
            continue
        if t.startswith("OFFSET") and stack and stack[-1] != "#site" and stack[-1] not in offsets:
            offsets[stack[-1]] = np.array([float(v) for v in t.split()[1:4]])
        if t == "}":
            stack.pop()

    lines = [ln for ln in motion.splitlines() if ln.strip()]
    frames = int(re.search(r"Frames:\s*(\d+)", lines[0]).group(1))
    frame_time = float(re.search(r"Frame Time:\s*([0-9.eE+-]+)", lines[1]).group(1))
    data = np.array([[float(v) for v in ln.split()] for ln in lines[2:2 + frames]])

    index, k = {}, 0
    for j in joints:
        index[j] = slice(k, k + len(channels[j]))
        k += len(channels[j])
    return joints, parents, channels, offsets, index, data, frame_time


def rot(axis, degrees):
    a = math.radians(degrees)
    c, s = math.cos(a), math.sin(a)
    if axis[0] == "X":
        return np.array([[1, 0, 0], [0, c, -s], [0, s, c]])
    if axis[0] == "Y":
        return np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]])
    return np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]])


def forward(model, row):
    joints, parents, channels, offsets, index, _, _ = model
    world = {}
    for j in joints:
        R = np.eye(3)
        t = offsets.get(j, np.zeros(3)).copy()
        for name, value in zip(channels[j], row[index[j]]):
            if name.endswith("rotation"):
                R = R @ rot(name, value)
            else:
                t["XYZ".index(name[0])] = value
        M = np.block([[R, t[:, None]], [np.zeros(3), 1.0]])
        world[j] = M if parents[j] is None else world[parents[j]] @ M
    return {j: world[j][:3, 3] for j in joints}


def joint_names(side):
    """Humanoid52 naming: UpLeg = thigh, Leg = shin, Foot = ankle."""
    cap = side.capitalize()
    up, shin, foot = (f"{cap}UpLeg", f"{cap}Leg", f"{cap}Foot")
    if side == "left":
        return "LeftUpLeg", "LeftLeg", "LeftFoot"
    return up, shin, foot


def knee_curve(model, side):
    hip, shin, foot = joint_names(side)
    out = []
    for f in range(len(model[5])):
        p = forward(model, model[5][f])
        a = p[shin] - p[hip]
        b = p[foot] - p[shin]
        cos = a @ b / (np.linalg.norm(a) * np.linalg.norm(b))
        out.append(180.0 - math.degrees(math.acos(max(-1.0, min(1.0, cos)))))
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("bvh")
    ap.add_argument("--side", default="left", choices=["left", "right"])
    ap.add_argument("--compare", help="base BVH; print every channel that differs")
    ap.add_argument("--around", type=int, nargs=2, default=(1, 0),
                    help="frame range to print, e.g. --around 104 116")
    ap.add_argument("--pose", help="pose sidecar JSON; print the footage's own 3D knee curve")
    ap.add_argument("--pose-window", type=float, nargs=2, default=(3.40, 3.80),
                    help="seconds of footage to print with --pose")
    args = ap.parse_args(argv)

    take = parse(args.bvh)
    curve = knee_curve(take, args.side)
    peak = max(range(len(curve)), key=lambda f: curve[f])
    print("%s  %d frames @ %.3f fps, %d joints"
          % (args.bvh, len(curve), 1.0 / take[6], len(take[0])))
    print("%s knee extension: peak %.2f deg at frame %d" % (args.side, curve[peak], peak + 1))

    lo, hi = args.around
    if hi > lo:
        print(" frame   ext_deg   d_ext/frame")
        for f in range(max(lo, 1), min(hi, len(curve) + 1)):
            print("%6d   %7.2f   %+7.2f" % (f, curve[f - 1], curve[f - 1] - curve[f - 2] if f > 1 else 0.0))

    if args.pose:
        import json
        pose = json.load(open(args.pose))
        names = [lm["name"] for lm in pose["frames"][next(i for i, f in enumerate(pose["frames"]) if f["people"])]["people"][0]["landmarks"]]
        idx = {n: i for i, n in enumerate(names)}
        hip, shin, foot = joint_names(args.side)
        lm_names = {"left": ("left_hip", "left_knee", "left_ankle"),
                    "right": ("right_hip", "right_knee", "right_ankle")}[args.side]
        ref, prev = [], None
        print("footage knee extension (%s, %.1f fps):" % (args.pose, pose.get("fps", 0)))
        for f in pose["frames"]:
            if not f["people"]:
                ref.append(None)
                continue
            w = f["people"][0]["world"]
            a = np.array([w[idx[lm_names[0]]][k] for k in "xyz"])
            b = np.array([w[idx[lm_names[1]]][k] for k in "xyz"])
            c = np.array([w[idx[lm_names[2]]][k] for k in "xyz"])
            u, v = b - a, c - b
            cos = u @ v / (np.linalg.norm(u) * np.linalg.norm(v))
            ref.append(180.0 - math.degrees(math.acos(max(-1.0, min(1.0, cos)))))
            if args.pose_window[0] <= f["time"] <= args.pose_window[1]:
                d = ref[-1] - prev if prev is not None else float("nan")
                print("  t=%.3f  %6.2f  %+7.2f" % (f["time"], ref[-1], d))
            prev = ref[-1]
        valid = [v for v in ref if v is not None]
        print("  peak %.2f over the clip; %d frame(s) with no person" % (max(valid), ref.count(None)))

    if args.compare:
        base = parse(args.compare)
        if base[0] != take[0] or base[5].shape != take[5].shape:
            print("compare: hierarchy or frame count differs - not the same skeleton", file=sys.stderr)
            return 1
        names = [(j, c) for j in take[0] for c in take[2][j]]
        delta = np.abs(take[5] - base[5])
        changed = 0
        print("compare against %s: %d channels, %d frames" % (args.compare, len(names), len(delta)))
        for c, (joint, chan) in enumerate(names):
            peak_delta = delta[:, c].max()
            if peak_delta > 1e-4:
                changed += 1
                frames = list(np.where(delta[:, c] > 1e-4)[0] + 1)
                print("  %s.%s  frames %d-%d (%d)  max %.3f  before %s  after %s"
                      % (joint, chan, frames[0], frames[-1], len(frames), peak_delta,
                         np.round(base[5][np.array(frames) - 1, c], 3).tolist(),
                         np.round(take[5][np.array(frames) - 1, c], 3).tolist()))
        print("  %d channel(s) differ, %d identical" % (changed, len(names) - changed))
    return 0


if __name__ == "__main__":
    sys.exit(main())
