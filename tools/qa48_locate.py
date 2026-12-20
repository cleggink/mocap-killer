"""Find where the deformation failure is: which vertices, which bones, which part.

    blender -b --factory-startup --python /tmp/qa48_locate.py -- --glb PATH --out /tmp/qa48_locate.json

For the worst frames of the delivered clip, lists the top stretched edges scored the way the plan
scores them (rest >= 10 mm), with each endpoint's dominant vertex group so a seam between two
parts can be told from a stretch inside one part. Also dumps the world position of the worst edge
so a render can be framed on it.
"""

from __future__ import annotations

import argparse
import json
import os
import sys

import bpy
import numpy as np

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
ap = argparse.ArgumentParser()
ap.add_argument("--glb", default="out/mocap52/fused52/cam2_cam3_fused_52.glb")
ap.add_argument("--frames", default="221,211,231,971")
ap.add_argument("--out", default="/tmp/qa48_locate.json")
A = ap.parse_args(argv)

bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.context.scene.render.fps = 30
bpy.ops.import_scene.gltf(filepath=os.path.abspath(A.glb))
arm = next(o for o in bpy.data.objects if o.type == "ARMATURE")
meshes = [o for o in bpy.data.objects if o.type == "MESH"]
body = max(meshes, key=lambda m: len(m.data.vertices))
me = body.data
print("MESH %r verts %d edges %d" % (body.name, len(me.vertices), len(me.edges)), flush=True)

rest = np.array([v.co[:] for v in me.vertices], dtype=np.float64)
ed = np.array([e.vertices[:] for e in me.edges], dtype=np.int32)
rest_len = np.linalg.norm(rest[ed[:, 0]] - rest[ed[:, 1]], axis=1)
keep = rest_len >= 0.01
print("edges %d, with rest >= 10 mm: %d" % (len(ed), int(keep.sum())), flush=True)

groups = [g.name for g in body.vertex_groups]


def dominant(vi):
    v = me.vertices[vi]
    if not v.groups:
        return None, 0.0
    g = max(v.groups, key=lambda x: x.weight)
    return groups[g.group] if g.group < len(groups) else str(g.group), float(g.weight)


out = {}
for f in [int(x) for x in A.frames.split(",")]:
    bpy.context.scene.frame_set(f)
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()
    ev = body.evaluated_get(dg)
    tmp = ev.to_mesh()
    co = np.empty(len(tmp.vertices) * 3, dtype=np.float64)
    tmp.vertices.foreach_get("co", co)
    ev.to_mesh_clear()
    co = co.reshape(-1, 3)
    mw = np.array(ev.matrix_world, dtype=np.float64)
    pts = co @ mw[:3, :3].T + mw[:3, 3]
    ln = np.linalg.norm(pts[ed[:, 0]] - pts[ed[:, 1]], axis=1)
    ratio = np.where(keep, ln / np.maximum(rest_len, 1e-9), 0.0)
    order = np.argsort(-ratio)[:8]
    rows = []
    print("FRAME %d" % f, flush=True)
    for i in order:
        a, b = int(ed[i, 0]), int(ed[i, 1])
        ga, wa = dominant(a)
        gb, wb = dominant(b)
        rows.append(dict(edge=int(i), ratio=round(float(ratio[i]), 3),
                         rest_mm=round(float(rest_len[i]) * 1000, 3),
                         now_mm=round(float(ln[i]) * 1000, 3),
                         v=[a, b], group=[ga, gb], weight=[round(wa, 2), round(wb, 2)],
                         pos=[[round(float(x), 4) for x in pts[a]], [round(float(x), 4) for x in pts[b]]]))
        print("  edge %-6d %5.2fx  %6.2f -> %6.2f mm  v%d[%s %.2f] v%d[%s %.2f]  %s"
              % (i, ratio[i], rest_len[i] * 1000, ln[i] * 1000, a, ga, wa, b, gb, wb,
                 np.round(pts[a], 3).tolist()), flush=True)
    out[str(f)] = rows

with open(A.out, "w") as fh:
    json.dump(out, fh, indent=1)
print("WROTE", os.path.abspath(A.out), flush=True)
