#!/usr/bin/env python3
"""Measure a GLB's skeleton in glTF space: is the figure standing up, and which way does it face?

    python3 tools/glb_skeleton_check.py [--glb PATH] [--joints DEF-hips,DEF-head]

No Blender, no engine: this reads the file's own node tree and accessor bounds, which is the
only place a wrong axis change can hide. The root node carries no transform when a flip has
been baked into the bone data (that is how the 26 Nov build shipped upside down), so the check
composes node world transforms from the TRS/matrix fields and prints joint origins in metres.

`block_52j_69h.glb` is the working reference -- `DEF-hips` world y +0.903, `DEF-head` +1.555,
`DEF-toe.L` +0.002, mesh POSITION bbox y -0.013 .. +1.816. Facing is read as the mean
(foot -> toe) vector projected on glTF's ground plane, so it needs no convention beyond the
catalogue's own: toes point forward.

Exit status is 1 when the named spine joints are not upright, so a bake can gate on it.
"""

from __future__ import annotations

import argparse
import json
import math
import struct
import sys

AP = argparse.ArgumentParser()
AP.add_argument("--glb", default="out/mocap52/fused52/cam2_cam3_fused_52.glb")
AP.add_argument("--joints", default="DEF-hips,DEF-head,DEF-toe.L,DEF-foot.L")
AP.add_argument("--expect-upright", action="store_true",
                help="exit 1 unless DEF-hips and DEF-head are positive in y")
A = AP.parse_args()

with open(A.glb, "rb") as fh:
    blob = fh.read()
magic, version, total = struct.unpack_from("<III", blob, 0)
if magic != 0x46546C67:
    raise SystemExit("%s is not a GLB" % A.glb)
off, J, BIN = 12, None, b""
while off < total:
    clen, ctype = struct.unpack_from("<II", blob, off)
    data = blob[off + 8: off + 8 + clen]
    if ctype == 0x4E4F534A:
        J = json.loads(data.decode("utf-8"))
    elif ctype == 0x004E4942:
        BIN = data
    off += 8 + clen + (-clen % 4)
if J is None:
    raise SystemExit("no JSON chunk")


def mat_mul(a, b):
    return [[sum(a[i][k] * b[k][j] for k in range(4)) for j in range(4)] for i in range(4)]


def compose(node):
    if "matrix" in node:                                  # column-major
        m = node["matrix"]
        return [[m[c * 4 + r] for c in range(4)] for r in range(4)]
    t = node.get("translation", [0.0, 0.0, 0.0])
    q = node.get("rotation", [0.0, 0.0, 0.0, 1.0])
    s = node.get("scale", [1.0, 1.0, 1.0])
    x, y, z, w = q
    r = [[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
         [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
         [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]]
    return [[r[i][0] * s[0], r[i][1] * s[1], r[i][2] * s[2], t[i]] for i in range(3)] + \
           [[0.0, 0.0, 0.0, 1.0]]


NODES = J.get("nodes", [])
PARENT = {}
for i, n in enumerate(NODES):
    for c in n.get("children", []):
        PARENT[c] = i
WORLD = {}


def world(i):
    if i not in WORLD:
        local = compose(NODES[i])
        WORLD[i] = AUC = local if i not in PARENT else mat_mul(world(PARENT[i]), local)
        WORLD[i] = AUC
    return WORLD[i]


print("FILE %s  %d nodes  %d meshes  %d animations  %.1f MB"
      % (A.glb, len(NODES), len(J.get("meshes", [])), len(J.get("animations", [])),
         len(blob) / 1e6))
for root in J.get("scenes", [{}])[0].get("nodes", []):
    n = NODES[root]
    print("ROOT node %r translation %s rotation %s scale %s matrix %s"
          % (n.get("name"), n.get("translation"), n.get("rotation"), n.get("scale"),
             "present" if "matrix" in n else "none"))

by_name = {}
for i, n in enumerate(NODES):
    if n.get("name"):
        by_name.setdefault(n["name"], i)

asked = [s.strip() for s in A.joints.split(",") if s.strip()]
origins = {}
for name in asked:
    i = by_name.get(name)
    if i is None:
        print("MISSING joint %r" % name)
        continue
    m = world(i)
    origins[name] = (m[0][3], m[1][3], m[2][3])
    print("JOINT %-12s world (%+.3f %+.3f %+.3f)" % (name, *origins[name]))

toes, feet = [], []
for side in ("L", "R"):
    f, t = by_name.get("DEF-foot." + side), by_name.get("DEF-toe." + side)
    if f is not None and t is not None:
        a, b = world(f), world(t)
        feet.append((b[0][3] - a[0][3], b[1][3] - a[1][3], b[2][3] - a[2][3]))
if feet:
    v = [sum(p[k] for p in feet) / len(feet) for k in range(3)]
    flat = math.hypot(v[0], v[2])
    print("FACING toe-foot %s  |xz| %.3f  atan2(x,z) %+.1f deg  (%s)"
          % (tuple(round(c, 3) for c in v), flat, math.degrees(math.atan2(v[0], v[2])),
             "+Z" if v[2] > 0 else "-Z"))

for i, n in enumerate(NODES):
    if "mesh" not in n:
        continue
    for prim in J["meshes"][n["mesh"]]["primitives"]:
        acc = J["accessors"][prim["attributes"]["POSITION"]]
        lo, hi = acc.get("min"), acc.get("max")
        if lo and hi:
            print("MESH node %r POSITION bbox x %+.3f..%+.3f  y %+.3f..%+.3f  z %+.3f..%+.3f"
                  % (n.get("name"), lo[0], hi[0], lo[1], hi[1], lo[2], hi[2]))
        break

if A.expect_upright:
    hips, head = origins.get("DEF-hips"), origins.get("DEF-head")
    bad = [n for n, p in (("DEF-hips", hips), ("DEF-head", head)) if p is None or p[1] <= 0.0]
    if bad:
        print("NOT UPRIGHT: %s" % ", ".join(bad))
        sys.exit(1)
    print("UPRIGHT ok")
