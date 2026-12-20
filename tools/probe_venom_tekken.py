"""Measure the Venom rig and the Tekken BRYAN BVH before writing the retarget.

    blender -b --factory-startup --python tools/probe_venom_tekken.py

Prints, for the character: armature world scale, joint count, the rest head of every joint the
retarget will drive, the mesh bounds and the meshes' material/UV state. For the take: the BVH's
joint names, frame count, and frame-1 world positions of the joints whose directions decide the
facing (ankles, knees, hips, head), so the front is measured instead of assumed.
"""

from __future__ import annotations

import os
import sys

import bpy
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import build_mocap52 as B                                          # noqa: E402

VENOM = "/home/zero/Public/asset-catalog/models/marvel/venom-1-venom-marvel-rivals.glb"
BVH = ("/home/zero/Public/asset-catalog/Tekken/Tekken 3/BRYAN/"
       "slot24_mv000_stance_150f.bvh")
KEYS = ["root_261", "pelvis_251", "spine_03_166", "spine_04_159", "spine_05_153",
        "neck_01_137", "head_127", "clavicle_l_49", "upperarm_l_43", "lowerarm_l_33",
        "hand_l_24", "clavicle_r_99", "upperarm_r_93", "lowerarm_r_83", "hand_r_74",
        "thigh_l_205", "calf_l_195", "foot_l_193", "ball_l_188",
        "thigh_r_240", "calf_r_230", "foot_r_228", "ball_r_223"]

print("BLENDER %s" % bpy.app.version_string, flush=True)

# --- the character ----------------------------------------------------------------------
B.clean_scene()
scene = bpy.context.scene
scene.render.fps, scene.render.fps_base = 60, 1.0
bpy.ops.import_scene.gltf(filepath=VENOM)
arms = [o for o in bpy.data.objects if o.type == "ARMATURE"]
meshes = [o for o in bpy.data.objects if o.type == "MESH"]
print("IMPORTED %d armatures %s, %d meshes %s"
      % (len(arms), [(a.name, tuple(round(v, 4) for v in a.matrix_world.to_scale()),
                      tuple(round(v, 2) for v in a.matrix_world.translation)) for a in arms],
         len(meshes), [(m.name, len(m.data.vertices), len(m.data.uv_layers),
                        [s.material.name if s.material else None for s in m.material_slots])
                       for m in meshes]), flush=True)
arm = arms[0]
bones = list(arm.data.bones)
print("RIG %d joints, root(s) %s" % (len(bones), [b.name for b in bones if not b.parent]), flush=True)
mw = arm.matrix_world
lo, hi = None, None
for m in meshes:
    if m.parent is not arm:
        print("STRAY mesh %r (parent %r)" % (m.name, m.parent.name if m.parent else None), flush=True)
    pts = np.array([[*(m.matrix_world @ v.co)] for v in m.data.vertices])
    lo = pts.min(0) if lo is None else np.minimum(lo, pts.min(0))
    hi = pts.max(0) if hi is None else np.maximum(hi, pts.max(0))
print("MESH bounds x %+.3f..%+.3f y %+.3f..%+.3f z %+.3f..%+.3f"
      % (lo[0], hi[0], lo[1], hi[1], lo[2], hi[2]), flush=True)

pose = {}
for n in KEYS:
    b = arm.data.bones.get(n)
    if b is None:
        print("MISSING joint %r" % n, flush=True)
        continue
    h = (mw @ b.matrix_local).translation
    pose[n] = np.array(h)
    print("  %-16s head (%+.4f %+.4f %+.4f) parent %s"
          % (n, h.x, h.y, h.z, b.parent.name if b.parent else None), flush=True)

if "foot_l_193" in pose and "ball_l_188" in pose:
    f = pose["ball_l_188"] - pose["foot_l_193"]
    print("FRONT (rest) ankle->ball (%+.3f %+.3f %+.3f)" % tuple(f), flush=True)
if "head_127" in pose:
    print("STATURE head z %.4f, ankle z %.4f"
          % (pose["head_127"][2], min(pose["foot_l_193"][2], pose["foot_r_228"][2])), flush=True)
print("ACTIONS %s" % [a.name for a in bpy.data.actions], flush=True)

# --- the take ---------------------------------------------------------------------------
B.clean_scene()
scene = bpy.context.scene
scene.render.fps, scene.render.fps_base = 60, 1.0
bpy.ops.import_anim.bvh(filepath=BVH, use_fps_scale=False, global_scale=1.0)
take = next(o for o in bpy.data.objects if o.type == "ARMATURE")
act = take.animation_data.action if take.animation_data else None
print("TAKE %d joints %s, action %r frames %s, world scale %s"
      % (len(take.data.bones), [b.name for b in take.data.bones], act.name if act else None,
         tuple(act.frame_range) if act else None,
         tuple(round(v, 5) for v in take.matrix_world.to_scale())), flush=True)
first, last = int(round(act.frame_range[0])), int(round(act.frame_range[1]))
print("TAKE world matrix %s" % ([[round(v, 3) for v in r] for r in take.matrix_world],), flush=True)

track = {}
for f in (first, first + (last - first) // 2, last):
    scene.frame_set(f)
    bpy.context.view_layer.update()
    p = {b.name: np.array((take.matrix_world @ take.pose.bones[b.name].matrix).translation)
         for b in take.data.bones}
    track[f] = p
    print("FRAME %d" % f, flush=True)
    for n in ("root", "pelvis", "chest", "head", "thigh_r", "shin_r", "foot_r",
              "thigh_l", "shin_l", "foot_l", "upperarm_l", "hand_l"):
        print("  %-10s (%+.2f %+.2f %+.2f)" % (n, *p[n]), flush=True)
    # the front, measured from the knee bend: in a bent stance the knee sits in front of the
    # hip->ankle line, and both legs must agree before the number means anything
    for side in ("l", "r"):
        hip, knee, ank = p["thigh_" + side], p["shin_" + side], p["foot_" + side]
        v = knee - 0.5 * (hip + ank)
        v[2] = 0.0
        v = v / max(np.linalg.norm(v), 1e-9)
        print("  KNEE-FRONT %s (%+.3f %+.3f %+.3f)" % (side, *v), flush=True)

a, b_ = track[first], track[last]
print("TAKE rest->last head travel (%+.2f %+.2f %+.2f)"
      % tuple(b_["head"] - a["head"]), flush=True)
print("TAKE ankle z at first %.2f lowest %.2f"
      % (min(a["foot_l"][2], a["foot_r"][2]), min(min(p["foot_l"][2], p["foot_r"][2])
                                                   for p in track.values())), flush=True)
