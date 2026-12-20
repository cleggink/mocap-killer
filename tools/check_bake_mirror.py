"""Is the baked character mirrored? Measure the handedness of what was actually saved.

    blender -b out/mocap52/fbx_step/block_character_baked.blend \
        --python tools/check_bake_mirror.py

A mirror is not a rotation: it flips the sign of one axis, inverts the object's matrix
determinant, and swaps chirality (the `.L` bones would land on +X or the toes would swing
backwards through the body). So this reads the saved action and prints, per frame:

  * the object determinant of the armature and the mesh (a mirror shows as -1),
  * which side of the body the `.L` bones are on, in rest and posed,
  * the foot -> toe direction (this character's front is +Y; a backward body points -Y),
  * hips -> head, which must be +Z,
  * and the difference between the saved keyframes and the transfer's own arrays, so the
    bake is checked against the numbers it came from rather than against itself.
"""

import os
import sys

import bpy
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import build_mocap52 as B                                          # noqa: E402
import mocap52                                                     # noqa: E402

scene = bpy.context.scene
arm = next(o for o in bpy.data.objects if o.type == "ARMATURE")
mesh = next(o for o in bpy.data.objects if o.type == "MESH" and o.parent is arm)
mw = arm.matrix_world.copy()

print("OBJECTS")
print("  armature %r matrix_world det %+.4f scale %s"
      % (arm.name, mw.to_3x3().determinant(), tuple(round(v, 4) for v in mw.to_scale())))
print("  mesh     %r matrix_world det %+.4f scale %s"
      % (mesh.name, mesh.matrix_world.to_3x3().determinant(),
         tuple(round(v, 4) for v in mesh.matrix_world.to_scale())))

bones = list(arm.data.bones)
names = [b.name for b in bones]
index = {n: i for i, n in enumerate(names)}
rest = {b.name: np.array(mw @ b.head_local) for b in bones}
frames = scene.frame_end - scene.frame_start + 1

print("\nREST")
for pair in (("DEF-thigh.L", "DEF-thigh.R"), ("DEF-shoulder.L", "DEF-shoulder.R"),
             ("DEF-foot.L", "DEF-foot.R")):
    l, r = rest[pair[0]], rest[pair[1]]
    print("  %-16s x %+.3f   %-16s x %+.3f   -> L is on %sX"
          % (pair[0], l[0], pair[1], r[0], "-" if l[0] < 0 else "+"))

rows = []
for frame in range(scene.frame_start, scene.frame_end + 1):
    scene.frame_set(frame)
    h = {b.name: np.array(mw @ arm.pose.bones[b.name].head) for b in bones}
    t = {b.name: np.array(mw @ arm.pose.bones[b.name].tail) for b in bones}
    toe_l = t["DEF-toe.L"] - h["DEF-foot.L"]
    toe_r = t["DEF-toe.R"] - h["DEF-foot.R"]
    up = h["DEF-head"] - h["DEF-hips"]
    rows.append((frame, h["DEF-thigh.L"][0], h["DEF-thigh.R"][0],
                 toe_l[1], toe_r[1], up[2]))

arr = np.array(rows)
print("\nPOSED over %d frames" % len(rows))
print("  thigh.L x  min %+.3f max %+.3f   (left on -X expected)" % (arr[:, 1].min(), arr[:, 1].max()))
print("  thigh.R x  min %+.3f max %+.3f   (right on +X expected)" % (arr[:, 2].min(), arr[:, 2].max()))
print("  toe.L  +Y  min %+.3f max %+.3f   (front on +Y expected)" % (arr[:, 3].min(), arr[:, 3].max()))
print("  toe.R  +Y  min %+.3f max %+.3f" % (arr[:, 4].min(), arr[:, 4].max()))
print("  hips->head Z min %+.3f max %+.3f  (upright expected)" % (arr[:, 5].min(), arr[:, 5].max()))
for f in (1, 30, 60, 90, 104):
    r = arr[arr[:, 0] == f][0]
    print("    frame %3d: thigh.L %+.3f thigh.R %+.3f toe.L +Y %+.3f hips->head Z %+.3f"
          % (r[0], r[1], r[2], r[3], r[5]))

# --- the saved keys against the transfer that produced them ---------------------------
rig = B.rig_arrays(arm)
take = mocap52.read_bvh(B.BVH)
result = mocap52.transfer(take, rig, roll=1.0, verbose=False)
n = min(result["frames"], frames)
dh, dd = 0.0, 0.0
for i, frame in enumerate(range(scene.frame_start, scene.frame_start + n)):
    scene.frame_set(frame)
    for j, name in enumerate(names):
        pb = arm.pose.bones[name]
        h = np.array(mw @ pb.head)
        t = np.array(mw @ pb.tail)
        dh = max(dh, float(np.linalg.norm(h - result["head"][i, j])))
        a = t - h
        b = result["tail"][i, j] - result["head"][i, j]
        c = float(np.clip((a / max(np.linalg.norm(a), 1e-9)) @ (b / max(np.linalg.norm(b), 1e-9)),
                          -1.0, 1.0))
        dd = max(dd, float(np.degrees(np.arccos(c))))
print("\nBAKED vs TRANSFER (the arrays the keyframes came from)")
print("  joint position max %.3f mm | bone direction max %.3f deg over %d frames"
      % (dh * 1000.0, dd, n))
print("DONE", flush=True)
