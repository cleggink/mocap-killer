"""Quality's own re-measure of rows 1-3 on the delivered GLB.

    blender -b --factory-startup --python /tmp/qa46_accept.py -- --glb PATH --step 10 --out PATH

Deliberately written from scratch rather than calling tools/check_fused52_acceptance.py, so
the two numbers are independent: this reads bind-pose rest lengths from mesh.data, samples the
same frames, and reports BOTH the all-edge ratio and the rest>=10 mm ratio, so the effect of
the plan's seam floor is measured instead of accepted. Joint step is read from the bone's
local channel quaternion as well as from the world matrix.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import sys

import bpy
import numpy as np

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
ap = argparse.ArgumentParser()
ap.add_argument("--glb", default="out/mocap52/fused52/cam2_cam3_fused_52.glb")
ap.add_argument("--step", type=int, default=10)
ap.add_argument("--out", default="/tmp/qa46_accept.json")
A = ap.parse_args(argv)

bpy.ops.wm.read_factory_settings(use_empty=True)
sc = bpy.context.scene
sc.render.fps = 30
bpy.ops.import_scene.gltf(filepath=os.path.abspath(A.glb))

arms = [o for o in bpy.data.objects if o.type == "ARMATURE"]
meshes = [o for o in bpy.data.objects if o.type == "MESH"]
print("OBJECTS arms=%s meshes=%s" % ([a.name for a in arms],
                                     [(m.name, len(m.data.vertices), m.parent.name if m.parent else None)
                                      for m in meshes]), flush=True)
arm = arms[0]
body = max(meshes, key=lambda m: len(m.data.vertices))
me = body.data
rest = np.array([v.co[:] for v in me.vertices], dtype=np.float64)
ed = np.array([e.vertices[:] for e in me.edges], dtype=np.int32)
rest_len = np.linalg.norm(rest[ed[:, 0]] - rest[ed[:, 1]], axis=1)
print("MESH %r verts=%d edges=%d bones=%d" % (body.name, len(rest), len(ed), len(arm.data.bones)),
      flush=True)

act = arm.animation_data.action if arm.animation_data else None
if act is None:
    raise SystemExit("no action on the imported armature")
f0, f1 = int(round(act.frame_range[0])), int(round(act.frame_range[1]))
frames = list(range(f0, f1 + 1, A.step))
if frames[-1] != f1:
    frames.append(f1)
print("ACTION %r %d..%d sampling %d frames" % (act.name, f0, f1, len(frames)), flush=True)

bones = list(arm.data.bones)
rows = []
for f in frames:
    sc.frame_set(f)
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
    ratio = ln / np.maximum(rest_len, 1e-9)
    # world-space bone rotations, and the bone's own channel quaternion
    world_q = {}
    local_q = {}
    for b in bones:
        m = arm.matrix_world @ arm.pose.bones[b.name].matrix
        world_q[b.name] = m.to_quaternion()
        local_q[b.name] = arm.pose.bones[b.name].rotation_quaternion.copy()
    rows.append(dict(f=f, pts=pts, ratio=ratio, ln=ln, world_q=world_q, local_q=local_q))
    print("f%-5d lowest_z=%+.4f  max_ratio_all=%.4f  max_ratio_ge10mm=%.4f"
          % (f, pts[:, 2].min(), ratio.max(), ratio[rest_len >= 0.01].max()), flush=True)


def angdiff(q1, q2):
    d = abs(float(np.clip(q1.dot(q2), -1.0, 1.0)))
    return 2.0 * math.degrees(math.acos(d))


# row 1
all_edges = max((r["ratio"].max(), r["f"], int(np.argmax(r["ratio"]))) for r in rows)
ge = [rest_len >= 0.01]
flat = rest_len >= 0.01
best = (0.0, None, None)
for r in rows:
    i = int(np.argmax(np.where(flat, r["ratio"], 0.0)))
    if r["ratio"][i] > best[0]:
        best = (float(r["ratio"][i]), r["f"], i)
frames_over_floor = {str(r["f"]): round(float(np.where(flat, r["ratio"], 0.0).max()), 3)
                     for r in rows if np.where(flat, r["ratio"], 0.0).max() > 2.0}
frames_over_all = {str(r["f"]): round(float(r["ratio"].max()), 3)
                   for r in rows if r["ratio"].max() > 2.0}

# row 2, both readings
step_world, step_local = [], []
for a, b in zip(rows, rows[1:]):
    span = b["f"] - a["f"]
    for name in [x.name for x in bones]:
        step_world.append((angdiff(a["world_q"][name], b["world_q"][name]) / span, name, a["f"], b["f"]))
        step_local.append((angdiff(a["local_q"][name], b["local_q"][name]) / span, name, a["f"], b["f"]))
step_world.sort(reverse=True)
step_local.sort(reverse=True)

# row 3
lows = [(r["f"], float(r["pts"][:, 2].min())) for r in rows]
off = {str(f): round(z, 4) for f, z in lows if abs(z) > 0.03}

res = dict(
    glb=os.path.abspath(A.glb), frames=len(frames), range=[f0, f1], step=A.step,
    verts=int(len(rest)), edges_all=int(len(ed)),
    edges_ge_10mm=int(flat.sum()),
    row1_all_edges=dict(max_ratio=round(all_edges[0], 3), frame=all_edges[1],
                        rest_mm=round(float(rest_len[all_edges[2]]) * 1000, 3),
                        deformed_mm=round(float(rows[[r["f"] for r in rows].index(all_edges[1])]
                                                 ["ln"][all_edges[2]]) * 1000, 3),
                        frames_over_gate=len(frames_over_all)),
    row1_ge_10mm=dict(max_ratio=round(best[0], 3), frame=best[1],
                      rest_mm=round(float(rest_len[best[2]]) * 1000, 3),
                      deformed_mm=round(float(rows[[r["f"] for r in rows].index(best[1])]["ln"][best[2]]) * 1000, 3),
                      frames_over_gate=len(frames_over_floor)),
    row1_frames_over_gate_ge10mm=frames_over_floor,
    row2_world=dict(max_deg_per_frame=round(step_world[0][0], 2), bone=step_world[0][1],
                    between=[step_world[0][2], step_world[0][3]]),
    row2_local=dict(max_deg_per_frame=round(step_local[0][0], 2), bone=step_local[0][1],
                    between=[step_local[0][2], step_local[0][3]]),
    row2_top=[[round(s[0], 2), s[1]] for s in step_world[:5]],
    row3=dict(lowest_z_min=round(min(z for _, z in lows), 4),
              lowest_z_max=round(max(z for _, z in lows), 4),
              frames_off_floor=len(off), gate=0.03),
    row3_frames_off_floor=off,
    row3_lowest_per_frame={str(f): round(z, 4) for f, z in lows},
)
with open(A.out, "w") as fh:
    json.dump(res, fh, indent=1)
print(json.dumps({k: res[k] for k in ("row1_all_edges", "row1_ge_10mm", "row2_world", "row2_local",
                                      "row3", "row3_frames_off_floor")}, indent=1), flush=True)
print("WROTE", os.path.abspath(A.out), flush=True)
