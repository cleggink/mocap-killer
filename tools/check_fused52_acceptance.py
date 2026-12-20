"""Measure the rig's own acceptance rows on the DELIVERED GLB, not on an intermediate.

    blender -b --factory-startup --python tools/check_fused52_acceptance.py -- \
        [--glb out/mocap52/fused52/cam2_cam3_fused_52.glb] [--step 10] \
        [--out out/mocap52/fused52/acceptance.json]

`docs/RIGGING_PLAN.md` §"Acceptance the rig holds itself to" asks for four things with a
number and an artefact path. `tools/check_stretch.py` answers row 1 for a `.blend`; this does
the same measurement on the engine file itself, so the row is about what O3DE loads:

  row 1  worst deformed edge / its rest length, over the clip           gate 2.0x
  row 2  worst per-bone world rotation step between frames              gate 90 deg/frame
         measured twice: at the --step stride (divided by the span) and on every frame,
         because a stride average smooths a one-frame pop over ten frames (QA_REPORT 47.2)
  row 5  does the clip return to its start, for a graph set to loop?      gate: wrap <= the
         clip's own worst consecutive-frame joint displacement
  row 3  lowest skinned vertex per frame, world z                       gate |z| <= 0.03 m
         in standing frames, and it is a contact, so the minimum over the clip is what
         matters; the swing foot lifting is expected and is not a failure.

Rest lengths come from the mesh's own bind-pose vertex data (`mesh.data`), never from frame
1 of the action, because frame 1 is already posed.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import sys

import bpy
import numpy as np

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
ap = argparse.ArgumentParser()
ap.add_argument("--glb", default="out/mocap52/fused52/cam2_cam3_fused_52.glb")
ap.add_argument("--step", type=int, default=10)
ap.add_argument("--out", default="out/mocap52/fused52/acceptance.json")
ap.add_argument("--animgraph",
                default="/home/zero/O3DE/Projects/Test/Assets/Characters/Mocap52/fused52.animgraph",
                help="read the motion node's loop flag from the graph that plays this clip")
A = ap.parse_args(argv)

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.render.fps = 30
bpy.ops.import_scene.gltf(filepath=os.path.abspath(A.glb))
arm = next(o for o in bpy.data.objects if o.type == "ARMATURE")
meshes = [o for o in bpy.data.objects if o.type == "MESH"]
for m in meshes:
    print("MESH_OBJECT %r data %r verts %d parent %r"
          % (m.name, m.data.name, len(m.data.vertices),
             m.parent.name if m.parent else None), flush=True)
# the character is the skinned mesh with the most vertices; the rig's helper geometry
# (joint spheres, arrows) imports beside it and a 42-vertex icosphere is not a body
skinned = [m for m in meshes if m.parent is arm] or meshes
mesh = max(skinned, key=lambda m: len(m.data.vertices))
print("IMPORTED armature %r bones %d, mesh %r verts %d"
      % (arm.name, len(arm.data.bones), mesh.name, len(mesh.data.vertices)), flush=True)

act = arm.animation_data.action if arm.animation_data else None
first, last = (int(round(act.frame_range[0])), int(round(act.frame_range[1]))) if act else (1, 1)
print("ACTION %r frames %d..%d" % (act.name if act else None, first, last), flush=True)

rest = np.empty(len(mesh.data.vertices) * 3, dtype=np.float64)
mesh.data.vertices.foreach_get("co", rest)
rest = rest.reshape(-1, 3)
edges = np.empty(len(mesh.data.edges) * 2, dtype=np.int32)
mesh.data.edges.foreach_get("vertices", edges)
edges = edges.reshape(-1, 2)
rest_len = np.linalg.norm(rest[edges[:, 0]] - rest[edges[:, 1]], axis=1)
# A ratio means nothing on a seam edge: the plan already records this trap for the Thanos gate
# (`check_stretch.py` read every edge with no floor, so sub-millimetre edges produced 77.05x and
# dominated a gate that was really about visible tearing). Ratios are therefore scored on edges
# whose rest length is at least 1 cm, and the absolute change in millimetres is reported beside
# the ratio so a 4x on a 0.2 mm edge cannot pass for a tear.
keep = rest_len >= 0.01
edges, rest_len = edges[keep], rest_len[keep]
print("EDGES %d measured with rest >= 10 mm (%d shorter, skipped)"
      % (len(edges), int((~keep).sum())), flush=True)

frames = list(range(first, last + 1, A.step))
if frames[-1] != last:
    frames.append(last)

bones = list(arm.data.bones)
names = [b.name for b in bones]
rots, lows, worst_edge = {}, [], (0.0, None, None)
stretch_by_frame = {}
for f in frames:
    scene.frame_set(f)
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()
    ev = mesh.evaluated_get(dg)
    me = ev.to_mesh()
    co = np.empty(len(me.vertices) * 3, dtype=np.float64)
    me.vertices.foreach_get("co", co)
    ev.to_mesh_clear()
    world = np.array(ev.matrix_world, dtype=np.float64)
    pts = co.reshape(-1, 3) @ world[:3, :3].T + world[:3, 3]
    lows.append(float(pts[:, 2].min()))
    length = np.linalg.norm(pts[edges[:, 0]] - pts[edges[:, 1]], axis=1)
    ratio = length / rest_len
    i = int(np.argmax(ratio))
    stretch_by_frame[f] = float(ratio[i])
    if ratio[i] > worst_edge[0]:
        worst_edge = (float(ratio[i]), f, i, float(rest_len[i]), float(length[i]))
    rots[f] = np.array([np.array((arm.matrix_world @ arm.pose.bones[b.name].matrix).to_3x3()
                                 .normalized()) for b in bones])

steps = []
for a, b in zip(frames, frames[1:]):
    span = b - a
    for j, bone in enumerate(bones):
        d = np.trace(rots[a][j].T @ rots[b][j])
        ang = math.degrees(math.acos(float(np.clip((d - 1.0) / 2.0, -1.0, 1.0)))) / span
        steps.append((ang, bone.name, a, b))
steps.sort(reverse=True)

# Row 2 is a per-frame gate. The stride above divides a step by the frames it spans, so a
# one-frame pop reads as 1/10 of itself; measure the same thing frame by frame as well, and
# quote the margin from that number. Translations come along for the loop row at no cost.
frames_all = list(range(first, last + 1))
mats_all, pos_all = [], []
for f in frames_all:
    scene.frame_set(f)
    bpy.context.view_layer.update()
    mats_all.append([np.array((arm.matrix_world @ arm.pose.bones[b.name].matrix)
                               .to_3x3().normalized()) for b in bones])
    pos_all.append([np.array((arm.matrix_world @ arm.pose.bones[b.name].matrix).translation)
                    for b in bones])
mats_all = np.array(mats_all)
pos_all = np.array(pos_all)

steps_all = []
for i in range(len(frames_all) - 1):
    for j, bone in enumerate(bones):
        d = float(np.trace(mats_all[i][j].T @ mats_all[i + 1][j]))
        ang = math.degrees(math.acos(float(np.clip((d - 1.0) / 2.0, -1.0, 1.0))))
        steps_all.append((ang, bone.name, frames_all[i + 1]))
steps_all.sort(reverse=True)
angle_all = np.array([s[0] for s in steps_all])

# Row 5: a looping motion node over a clip that does not end where it starts is a hard cut at
# every wrap. The gate is the clip's own motion scale: a wrap no larger than the worst ordinary
# frame-to-frame displacement is not a visible cut, anything above it is.
disp = np.linalg.norm(pos_all[1:] - pos_all[:-1], axis=2) * 1000.0
normal_mm = float(disp.max())
wrap_mm = np.linalg.norm(pos_all[-1] - pos_all[0], axis=1) * 1000.0
iwrap = int(np.argmax(wrap_mm))
core = {n: round(float(wrap_mm[names.index(n)]), 1)
        for n in ("DEF-hips", "DEF-spine.003", "DEF-head", "DEF-foot.L", "DEF-foot.R",
                  "DEF-hand.L", "DEF-hand.R") if n in names}
loops = None
if A.animgraph and os.path.exists(A.animgraph):
    with open(A.animgraph) as fh:
        m = re.search(r'field="loop" value="(true|false)"', fh.read())
    loops = (m.group(1) == "true") if m else None
wrap_within_scale = float(wrap_mm[iwrap]) <= normal_mm
loop_ok = (loops is False) or wrap_within_scale

low = np.array(lows)
row1 = dict(gate=2.0, measured=round(worst_edge[0], 3), frame=worst_edge[1],
            edge=int(worst_edge[2]), rest_mm=round(worst_edge[3] * 1000.0, 2),
            deformed_mm=round(worst_edge[4] * 1000.0, 2),
            change_mm=round((worst_edge[4] - worst_edge[3]) * 1000.0, 2),
            rest_floor_mm=10.0)
row2 = dict(gate=90.0, measured=round(steps[0][0], 2), bone=steps[0][1],
            between=[steps[0][2], steps[0][3]], method="every %dth frame, divided by the span" % A.step)
row2_all = dict(gate=90.0, measured=round(steps_all[0][0], 2), bone=steps_all[0][1],
                frame=steps_all[0][2], method="every frame",
                bone_frames=int(angle_all.size), over_20=int((angle_all > 20.0).sum()),
                over_45=int((angle_all > 45.0).sum()))
row5 = dict(loop_setting=loops, graph=A.animgraph if os.path.exists(A.animgraph) else None,
            wrap_max_mm=round(float(wrap_mm[iwrap]), 1), wrap_bone=names[iwrap],
            wrap_frames=[first, last], core_mm=core, gate_mm=round(normal_mm, 1),
            wrap_within_clip_scale=wrap_within_scale,
            verdict="PASS" if loop_ok else "FAIL")
row3 = dict(gate=0.03, lowest_z_min=round(float(low.min()), 4),
            lowest_z_max=round(float(low.max()), 4),
            frames_off_floor=int((np.abs(low) > 0.03).sum()), frames=len(frames))
over = {str(f): round(r, 3) for f, r in stretch_by_frame.items() if r > row1["gate"]}
off_floor = {str(f): round(float(z), 4) for f, z in zip(frames, lows)
             if abs(float(z)) > row3["gate"]}
out = dict(glb=os.path.abspath(A.glb), frames=len(frames), step=A.step,
           range=[first, last], edge_count=int(len(edges)),
           row1_stretch=row1, row2_joint_step=row2, row2_joint_step_allframes=row2_all,
           row3_floor=row3, row5_loop=row5,
           row1_frames_over_gate=over, row3_frames_off_floor=off_floor,
           top_steps=[[round(s[0], 2), s[1], s[2]] for s in steps[:5]],
           top_steps_allframes=[[round(s[0], 2), s[1], s[2]] for s in steps_all[:8]],
           stretch_per_frame={str(f): round(r, 3) for f, r in stretch_by_frame.items()},
           floor_per_frame={str(f): round(float(z), 4) for f, z in zip(frames, lows)})
os.makedirs(os.path.dirname(os.path.abspath(A.out)), exist_ok=True)
with open(A.out, "w") as fh:
    json.dump(out, fh, indent=1)
print("ROW1 stretch max %.3fx at frame %s on a %.2f mm edge -> %.2f mm (+%.2f mm) (gate %.1fx) -> %s"
      % (row1["measured"], row1["frame"], row1["rest_mm"], row1["deformed_mm"],
         row1["change_mm"], row1["gate"],
         "PASS" if row1["measured"] <= row1["gate"] else "FAIL"), flush=True)
print("ROW2 joint step max %.2f deg/frame on %s (gate %.1f) -> %s"
      % (row2["measured"], row2["bone"], row2["gate"],
         "PASS" if row2["measured"] <= row2["gate"] else "FAIL"), flush=True)
print("ROW2 per frame max %.2f deg/frame on %s at f%d (gate %.1f); %d of %d bone-frames "
      "over 20 deg, %d over 45 deg -> %s"
      % (row2_all["measured"], row2_all["bone"], row2_all["frame"], row2_all["gate"],
         row2_all["over_20"], row2_all["bone_frames"], row2_all["over_45"],
         "PASS" if row2_all["measured"] <= row2_all["gate"] else "FAIL"), flush=True)
print("ROW5 loop graph loop=%s, f%d->f%d wrap max %.1f mm on %s (gate %.1f mm, the clip's own "
      "worst frame-to-frame displacement) -> %s; core %s"
      % (loops, first, last, row5["wrap_max_mm"], names[iwrap], row5["gate_mm"],
         row5["verdict"], core), flush=True)
print("ROW3 floor lowest z %.4f..%.4f m, %d/%d frames off floor (gate %.2f) -> %s"
      % (row3["lowest_z_min"], row3["lowest_z_max"], row3["frames_off_floor"],
         row3["frames"], row3["gate"],
         "PASS" if row3["frames_off_floor"] == 0 else "FAIL"), flush=True)
print("ROW1 frames over gate: %s" % (over if over else "none"), flush=True)
print("ROW3 frames off floor: %s" % (off_floor if off_floor else "none"), flush=True)
print("WROTE %s" % os.path.abspath(A.out), flush=True)
