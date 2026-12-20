"""Diagnose two things the retarget depends on: baking the character's object transform, and
which axis is the Tekken take's own up.

    blender -b --factory-startup --python tools/probe_venom_frame.py
"""

from __future__ import annotations

import os
import sys

import bpy
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import build_mocap52 as B                                          # noqa: E402

VENOM = ("/home/zero/Public/asset-catalog/models/marvel/"
         "venom-1-venom-marvel-rivals.glb")
BVH = ("/home/zero/Public/asset-catalog/Tekken/Tekken 3/BRYAN/"
       "slot24_mv000_stance_150f.bvh")

# --- 1. the character's object transform --------------------------------------------------
B.clean_scene()
bpy.ops.import_scene.gltf(filepath=VENOM)
arm = next(o for o in bpy.data.objects if o.type == "ARMATURE")
meshes = [o for o in bpy.data.objects if o.type == "MESH" and o.name != "Icosphere"]
print("OBJECTS %s" % [(o.name, o.type, o.parent.name if o.parent else None,
                       o.parent_type if o.parent else None) for o in bpy.data.objects], flush=True)
print("ARM matrix_world\n%s" % (np.round(np.array(arm.matrix_world), 4),), flush=True)
for m in meshes:
    print("MESH %r parent_type %s matrix_world\n%s"
          % (m.name, m.parent_type, np.round(np.array(m.matrix_world), 4)), flush=True)

bpy.ops.object.select_all(action="DESELECT")
for o in [arm] + meshes:
    o.select_set(True)
bpy.context.view_layer.objects.active = arm
print("SELECTED %s" % [o.name for o in bpy.context.selected_objects], flush=True)
res = bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
print("transform_apply -> %s; arm scale now %s"
      % (res, [round(v, 4) for v in arm.matrix_world.to_scale()]), flush=True)
print("ARM matrix_world after\n%s" % (np.round(np.array(arm.matrix_world), 4),), flush=True)

# what the data-level route would do instead
M = np.array(arm.matrix_world)
print("data-level: bone pelvis head_local %s"
      % ([round(v, 4) for v in arm.data.bones["pelvis_251"].head_local],
         ), flush=True)

# --- 2. the take's own axes ---------------------------------------------------------------
B.clean_scene()
scene = bpy.context.scene
scene.render.fps, scene.render.fps_base = 60, 1.0
bpy.ops.import_anim.bvh(filepath=BVH, use_fps_scale=False, global_scale=1.0)
take = next(o for o in bpy.data.objects if o.type == "ARMATURE")
act = take.animation_data.action
first, last = int(round(act.frame_range[0])), int(round(act.frame_range[1]))
print("\nTAKE frames %d..%d, armature matrix_world identity %s"
      % (first, last, np.allclose(np.array(take.matrix_world), np.eye(4))), flush=True)


def vec(p, a, b):
    return p[b] - p[a]


for f in (first, 1 + (last - 1) // 4, 1 + (last - 1) // 2, 1 + 3 * (last - 1) // 4, last):
    scene.frame_set(f)
    bpy.context.view_layer.update()
    p = {b.name: np.array((take.matrix_world @ take.pose.bones[b.name].matrix).translation)
         for b in take.data.bones}
    R = {b.name: np.array((take.matrix_world @ take.pose.bones[b.name].matrix).to_3x3().normalized())
         for b in take.data.bones}
    legL, legR = vec(p, "thigh_l", "foot_l"), vec(p, "thigh_r", "foot_r")
    hips = 0.5 * (p["thigh_l"] + p["thigh_r"])
    ank = 0.5 * (p["foot_l"] + p["foot_r"])
    sho = 0.5 * (p["upperarm_l"] + p["upperarm_r"])
    print("f%-4d root X axis (%+.3f %+.3f %+.3f) | legL %.0f (%.2f %.2f %.2f) "
          "| legR %.0f (%.2f %.2f %.2f) | hips-ank %s | hips-shoulder %s | shoulder span %.0f"
          % (f, *R["root"][:, 0], np.linalg.norm(legL), *(legL / np.linalg.norm(legL)),
             np.linalg.norm(legR), *(legR / np.linalg.norm(legR)),
             np.round(hips - ank, 0), np.round(hips - sho, 0),
             np.linalg.norm(p["upperarm_l"] - p["upperarm_r"])), flush=True)

# every frame: how straight each leg is, and the root's own axes
straight, rootx, hipank = [], [], []
for f in range(first, last + 1):
    scene.frame_set(f)
    bpy.context.view_layer.update()
    p = {b.name: np.array((take.matrix_world @ take.pose.bones[b.name].matrix).translation)
         for b in take.data.bones}
    R = np.array((take.matrix_world @ take.pose.bones["root"].matrix).to_3x3().normalized())
    for side in ("l", "r"):
        v = vec(p, "thigh_" + side, "foot_" + side)
        straight.append(np.linalg.norm(v))
        hipank.append(v / np.linalg.norm(v))
    rootx.append(R[:, 0])
straight = np.array(straight)
rootx = np.array(rootx)
print("\nLEG length over the clip: min %.0f median %.0f max %.0f (straight = %.0f)"
      % (straight.min(), np.median(straight), straight.max(),
         448.0 + 448.0 + 163.0), flush=True)
u = rootx.mean(0)
u = u / np.linalg.norm(u)
print("ROOT X mean axis (%+.3f %+.3f %+.3f)" % tuple(u), flush=True)
print("ROOT X spread: min dot with its mean %+.3f" % float((rootx @ u).min()), flush=True)
ha = np.array(hipank)
ha = ha / np.linalg.norm(ha, axis=1)[:, None]
print("HIP-ANKLE mean (%+.3f %+.3f %+.3f), dot with root X %+.3f"
      % (*ha.mean(0) / np.linalg.norm(ha.mean(0)), float((ha.mean(0) / np.linalg.norm(ha.mean(0))) @ u)),
      flush=True)
best = np.argsort(straight)[-10:]
print("straightest legs (%.0f..%.0f): mean hip-ankle (%+.3f %+.3f %+.3f)"
      % (straight[best].min(), straight[best].max(), *ha[best].mean(0)
         / np.linalg.norm(ha[best].mean(0))), flush=True)
