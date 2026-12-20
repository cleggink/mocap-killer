#!/usr/bin/env python3
"""Independent check of a BVH's root orientation/translation steps.

Deliberately shares no code with tools/acceptance_gate.py or tools/visual_review.py:
it parses the HIERARCHY channel order itself and builds the rotation matrix from the
three root channels. Used by QA to confirm or refute a G4/G5 reading on a candidate take.

  python3 tools/qa_bvh_roundcheck.py FILE.bvh [--root Hips] [--top 8]
"""
import argparse
import math
import sys

import numpy as np


def parse(path):
    with open(path, "r", errors="replace") as fh:
        lines = [ln.strip() for ln in fh]

    root_name = None
    channels = None
    motion_at = None
    for i, ln in enumerate(lines):
        if ln.startswith("ROOT "):
            root_name = ln.split()[1]
        if ln.startswith("CHANNELS") and channels is None:
            parts = ln.split()
            channels = parts[2:]
        if ln.startswith("MOTION"):
            motion_at = i
            break
    if channels is None or motion_at is None:
        raise SystemExit(f"{path}: no root channels or MOTION block")

    frames = None
    frame_time = None
    values = []
    for ln in lines[motion_at:]:
        if ln.startswith("Frames:"):
            frames = int(ln.split(":")[1])
        elif ln.startswith("Frame Time:"):
            frame_time = float(ln.split(":")[1])
        elif ln and ln[0] in "-0123456789.":
            values.append([float(x) for x in ln.split()])
    data = np.asarray(values, dtype=np.float64)
    if frames is not None and data.shape[0] != frames:
        print(f"WARNING: header says {frames} frames, parsed {data.shape[0]}", file=sys.stderr)
    return root_name, channels, data, frame_time


def rot(axis, deg):
    a = math.radians(deg)
    c, s = math.cos(a), math.sin(a)
    if axis == "X":
        return np.array([[1, 0, 0], [0, c, -s], [0, s, c]])
    if axis == "Y":
        return np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]])
    return np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("bvh")
    ap.add_argument("--root", default=None)
    ap.add_argument("--top", type=int, default=8)
    args = ap.parse_args()

    name, channels, data, ft = parse(args.bvh)
    root = args.root or name
    print(f"{args.bvh}")
    print(f"root={root} channels={channels} frames={data.shape[0]} frame_time={ft}")

    pos_idx = [i for i, c in enumerate(channels) if c.endswith("position")]
    rot_idx = [(i, c[0].upper()) for i, c in enumerate(channels) if c.endswith("rotation")]

    mats = []
    for row in data:
        m = np.eye(3)
        # BVH applies channels in the order listed, each about the parent-frame axis.
        for i, axis in rot_idx:
            m = m @ rot(axis, row[i])
        mats.append(m)

    steps = []
    for f in range(1, len(mats)):
        rel = mats[f - 1].T @ mats[f]
        cosang = (np.trace(rel) - 1.0) / 2.0
        ang = math.degrees(math.acos(max(-1.0, min(1.0, cosang))))
        steps.append((ang, f + 1))
    steps.sort(reverse=True)

    if pos_idx:
        pos = data[:, pos_idx]
        # BVH position channels are already the joint's offset from its parent origin.
        d = np.linalg.norm(np.diff(pos, axis=0), axis=1)
        print(f"translation: mean {d.mean():.4f} max {d.max():.4f} (units of the file) "
              f"at frame {int(d.argmax()) + 2}")
        print(f"position range: {pos.min(axis=0)} .. {pos.max(axis=0)}")
        order = np.argsort(d)[::-1][: args.top]
        print("largest translation steps: " +
              ", ".join(f"f{int(i) + 1}->f{int(i) + 2} {d[i]:.4f}" for i in order))

    print(f"rotation geodesic: max {steps[0][0]:.2f} deg; per-frame p50 "
          f"{np.median([s[0] for s in steps]):.2f} p99 {np.percentile([s[0] for s in steps], 99):.2f}")
    print("largest rotation steps: " +
          ", ".join(f"f{f - 1}->f{f} {a:.2f}deg" for a, f in steps[: args.top]))


if __name__ == "__main__":
    main()
