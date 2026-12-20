"""Forward-kinematics probe for the Tekken 3 BVH banks, without Blender in the way.

    python3 tools/probe_tekken_fk.py [BANK/file.bvh ...]

Parses the hierarchy and the motion block directly, runs FK on the file's own channel order,
and prints per frame: ankle/hip/head positions, the leg axis and how straight each leg is. Used
to decide the take's own world frame (which axis is up, which way it faces) and which frame is a
sane reference pose -- the BVH's bind pose is *not* a standing pose, so it cannot be the
reference for a rest-delta transfer.
"""

from __future__ import annotations

import math
import os
import sys

import numpy as np

TAKE_DIR = "/home/zero/Public/asset-catalog/Tekken/Tekken 3"


def parse(path):
    joints, frames, channels = [], [], []
    stack, order = [], []

    def add(name, parent):
        joints.append(dict(name=name, parent=parent))
        return len(joints) - 1

    with open(path) as fh:
        lines = [ln.rstrip("\n") for ln in fh]
    i = 0
    end_of_hier = None
    while i < len(lines):
        ln = lines[i].strip()
        if ln.startswith(("ROOT", "JOINT")):
            name = ln.split()[1]
            parent = order[-1] if order else -1
            j = add(name, parent)
            order.append(j)
        elif ln == "}":
            if order:
                order.pop()
        elif ln.startswith("End Site"):
            # an End Site has its own braces; skip to their close
            while i < len(lines) and lines[i].strip() != "{":
                i += 1
            depth = 0
            while i < len(lines):
                if lines[i].strip() == "{":
                    depth += 1
                elif lines[i].strip() == "}":
                    depth -= 1
                    if depth == 0:
                        break
                i += 1
        elif ln.startswith("OFFSET"):
            joints[len(joints) - 1]["offset"] = np.array([float(v) for v in ln.split()[1:4]])
        elif ln.startswith("CHANNELS"):
            parts = ln.split()[1:]
            n = int(parts[0])
            joints[len(joints) - 1]["channels"] = parts[1:1 + n]
        elif ln.startswith("MOTION"):
            end_of_hier = i
            break
        i += 1
    assert end_of_hier is not None
    n = int(lines[end_of_hier + 1].split()[-1])
    rate = float(lines[end_of_hier + 2].split()[-1])
    data = np.array([[float(v) for v in ln.split()]
                     for ln in lines[end_of_hier + 3:end_of_hier + 3 + n]])
    return joints, data, rate


def rotmat(axis, deg):
    a = math.radians(deg)
    c, s = math.cos(a), math.sin(a)
    if axis == "X":
        return np.array([[1, 0, 0], [0, c, -s], [0, s, c]])
    if axis == "Y":
        return np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]])
    return np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]])


def fk(joints, row):
    """World matrices for one motion row. Returns (rotations, positions)."""
    pos, rot = [], []
    k = 0
    for idx, j in enumerate(joints):
        ch = j.get("channels", [])
        t = np.zeros(3)
        R = np.eye(3)
        vals = row[k:k + len(ch)]
        k += len(ch)
        for name, v in zip(ch, vals):
            axis, kind = name[0], name[1:]
            if "rotation" in name:
                R = R @ rotmat(axis, v)
            else:
                t[{"X": 0, "Y": 1, "Z": 2}[axis]] = v
        parent = j["parent"]
        p = np.zeros(3) if parent < 0 else pos[parent]
        Rp = np.eye(3) if parent < 0 else rot[parent]
        pos.append(p + Rp @ (j.get("offset", np.zeros(3)) + t))
        rot.append(Rp @ R)
    names = [j["name"] for j in joints]
    return {n: rot[i] for i, n in enumerate(names)}, {n: pos[i] for i, n in enumerate(names)}


def report(path, rows=(0,)):
    joints, data, rate = parse(path)
    print("== %s: %d joints, %d frames @ %g fps, %d channels/row"
          % (os.path.basename(path), len(joints), len(data), rate, data.shape[1]), flush=True)
    for f in rows:
        rot, pos = fk(joints, data[f])
        p = lambda n: pos[n]
        legL, legR = p("foot_l") - p("thigh_l"), p("foot_r") - p("thigh_r")
        hips = 0.5 * (p("thigh_l") + p("thigh_r"))
        ank = 0.5 * (p("foot_l") + p("foot_r"))
        sho = 0.5 * (p("upperarm_l") + p("upperarm_r"))
        print(" f%-4d hips %s ankles %s head %s" % (f, np.round(hips, 0), np.round(ank, 0),
                                                    np.round(p("head"), 0)), flush=True)
        print("      legL %5.0f dir (%+.2f %+.2f %+.2f) | legR %5.0f dir (%+.2f %+.2f %+.2f)"
              % (np.linalg.norm(legL), *(legL / np.linalg.norm(legL)),
                 np.linalg.norm(legR), *(legR / np.linalg.norm(legR))), flush=True)
        print("      hips-ankle %s | hips-shoulder %s | shoulder span %.0f | knee bend L %s"
              % (np.round(hips - ank, 0), np.round(hips - sho, 0),
                 np.linalg.norm(p("upperarm_l") - p("upperarm_r")),
                 np.round(p("shin_l") - 0.5 * (p("thigh_l") + p("foot_l")), 0)), flush=True)
    return joints, data


def stats(path):
    joints, data, rate = parse(path)
    ups, fronts, straight, spans = [], [], [], []
    for f in range(0, len(data)):
        rot, pos = fk(joints, data[f])
        p = lambda n: pos[n]
        hips = 0.5 * (p("thigh_l") + p("thigh_r"))
        ank = 0.5 * (p("foot_l") + p("foot_r"))
        v = hips - ank
        ups.append(v / np.linalg.norm(v))
        for side in ("l", "r"):
            leg = p("foot_" + side) - p("thigh_" + side)
            straight.append(np.linalg.norm(leg))
            kn = p("shin_" + side) - 0.5 * (p("thigh_" + side) + p("foot_" + side))
            fronts.append(kn / max(np.linalg.norm(kn), 1e-9))
        spans.append(np.linalg.norm(p("upperarm_l") - p("upperarm_r")))
    ups, fronts, spans = np.array(ups), np.array(fronts), np.array(spans)
    um = ups.mean(0) / np.linalg.norm(ups.mean(0))
    fm = fronts.mean(0) / np.linalg.norm(fronts.mean(0))
    # the frame of frame 0 only
    rot, pos = fk(joints, data[0])
    p = lambda n: pos[n]
    u0 = (0.5 * (p("thigh_l") + p("thigh_r")) - 0.5 * (p("foot_l") + p("foot_r")))
    u0 = u0 / np.linalg.norm(u0)
    print("%-40s frames %3d  leg len %.0f..%.0f (straight 1059)  shoulder span %.0f..%.0f\n"
          "    up(mean over clip) (%+.2f %+.2f %+.2f)  up(frame0) (%+.2f %+.2f %+.2f)\n"
          "    knee-front(mean)  (%+.2f %+.2f %+.2f)"
          % (os.path.basename(path), len(data), min(straight), max(straight),
             spans.min(), spans.max(), *um, *u0, *fm), flush=True)


if __name__ == "__main__":
    todo = sys.argv[1:] or ["BRYAN/slot24_mv000_stance_150f.bvh"]
    for t in todo:
        path = t if os.path.isabs(t) else os.path.join(TAKE_DIR, t)
        stats(path)
        report(path, rows=(0, len(parse(path)[1]) // 2, len(parse(path)[1]) - 1))
        print("", flush=True)


def screen(bank):
    """Fraction of frames in which the take's own body is upright (up = -Z from frame 0)."""
    import glob
    rows = []
    for path in sorted(glob.glob(os.path.join(TAKE_DIR, bank, "*.bvh"))):
        joints, data, rate = parse(path)
        upd, straight, ext = [], [], []
        for f in range(len(data)):
            rot, pos = fk(joints, data[f])
            p = lambda n: pos[n]
            hips = 0.5 * (p("thigh_l") + p("thigh_r"))
            ank = 0.5 * (p("foot_l") + p("foot_r"))
            v = hips - ank
            n = np.linalg.norm(v)
            upd.append(float(-v[1]) / max(n, 1e-9))         # the file's vertical is Y (Y down)
            for side in ("l", "r"):
                leg = p("foot_" + side) - p("thigh_" + side)
                straight.append(np.linalg.norm(leg) / 1059.0)
        upd = np.array(upd)
        rows.append(dict(file=os.path.basename(path), frames=len(data),
                         upright=round(float(np.mean(upd > 0.7)), 3),
                         up_median=round(float(np.median(upd)), 3),
                         leg=round(float(np.mean(straight)), 3)))
    return rows


if __name__ == "__main__" and os.environ.get("TEKKEN_SCREEN"):
    import json
    out = {}
    for bank in ("BRYAN", "_SHARED"):
        rows = screen(bank)
        rows.sort(key=lambda r: (-r["upright"], -r["frames"]))
        out[bank] = rows
        print("== %s: %d clips, %d with >=90%% upright frames"
              % (bank, len(rows), sum(1 for r in rows if r["upright"] >= 0.9)), flush=True)
        for r in rows[:22]:
            print("  %-38s %3df upright %.2f up_med %+.2f leg %.2f"
                  % (r["file"], r["frames"], r["upright"], r["up_median"], r["leg"]), flush=True)
    json.dump(out, open("out/tekken/screen.json", "w"), indent=1)
