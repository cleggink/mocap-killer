"""Where do the roll figures come from: the catalogue rig, the BVH import, or the bake?

    blender -b out/mocap52/fbx_step/block_character_baked.blend --python tools/audit_roll_origin.py

`tools/audit_roll.py` shows every left/right pair's rest rolls differing by mirror + 180 deg,
and the hand bones reading ~50 deg off the source. Both need an origin before either can be
called a defect, so the same measurement is repeated on the three files that could own it:

  1. the baked rig            (the deliverable),
  2. `catalog_rig.glb`        (the character as supplied),
  3. a fresh BVH import       (what Blender's importer makes of the source),

plus, for the hands only, a second opinion on the source side: the direction to the *palm*
(mean of the five finger roots) instead of to the first finger, because on the source side
"first child" is a finger root while on the rig side the hand bone runs down the palm.
"""

import os
import sys

import bpy
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import build_mocap52 as B                                          # noqa: E402
import mocap52                                                     # noqa: E402

PAIRS = (("DEF-thigh.L", "DEF-thigh.R"), ("DEF-shin.L", "DEF-shin.R"),
         ("DEF-foot.L", "DEF-foot.R"), ("DEF-upper_arm.L", "DEF-upper_arm.R"),
         ("DEF-forearm.L", "DEF-forearm.R"), ("DEF-hand.L", "DEF-hand.R"),
         ("DEF-shoulder.L", "DEF-shoulder.R"), ("DEF-f_index.01.L", "DEF-f_index.01.R"))
MIRROR = np.array([-1.0, 1.0, 1.0])


def rest_frames(arm):
    mw = arm.matrix_world.copy()
    out = {}
    for b in arm.data.bones:
        m = np.array((mw @ b.matrix_local).to_3x3().normalized())
        out[b.name] = m
    return out


def mirrored_roll_table(tag, frames):
    print("  %s" % tag)
    for a, b in PAIRS:
        if a not in frames or b not in frames:
            continue
        xa = frames[a][:, 0] / np.linalg.norm(frames[a][:, 0])
        xb = frames[b][:, 0] / np.linalg.norm(frames[b][:, 0])
        # a mirrored bone frame is left-handed, so the mirror carries a sign flip on X
        d = np.degrees(np.arccos(np.clip(-(xa * MIRROR) @ xb, -1.0, 1.0)))
        print("    %-18s %-18s  X_L (%+.2f %+.2f %+.2f)  X_R (%+.2f %+.2f %+.2f)  "
              "mirrored diff %5.1f deg" % (a, b, *xa, *xb, d), flush=True)


print("=" * 78)
print("1) THE BAKED RIG (this file)")
arm = next(o for o in bpy.data.objects if o.type == "ARMATURE")
baked_rest = rest_frames(arm)
mirrored_roll_table("baked rig rest frames", baked_rest)

# hands: rig bone axis against two different definitions of the source's hand axis
take = mocap52.read_bvh(B.BVH)
rot, head, tail = mocap52.fk(take)
rot_w, head_w, tail_w = mocap52.to_world(rot, head, tail)
sidx = {n: i for i, n in enumerate(take["names"])}
scene = bpy.context.scene


def angle(u, v):
    return float(np.degrees(np.arccos(np.clip((u / np.linalg.norm(u)) @ (v / np.linalg.norm(v)),
                                              -1.0, 1.0))))


print("\n2) THE HANDS: which source axis is the hand bone supposed to follow?")
for side, src, fingers in (
        ("L", "LeftHand", ("LeftHandIndex1", "LeftHandMiddle1", "LeftHandRing1",
                           "LeftHandPinky1", "LeftHandThumb1")),
        ("R", "RightHand", ("RightHandIndex1", "RightHandMiddle1", "RightHandRing1",
                            "RightHandPinky1", "RightHandThumb1"))):
    name = "DEF-hand." + side
    h = head_w[0, sidx[src]]
    palm = np.mean([head_w[0, sidx[f]] for f in fingers], axis=0) - h
    first = head_w[0, sidx[fingers[0]]] - h
    pb = arm.pose.bones.get(name)
    if pb is None:
        continue
    scene.frame_set(scene.frame_start)
    rig_axis = np.array(pb.tail) - np.array(pb.head)
    print("  %-14s vs source palm (mean of 5 roots) %5.1f deg   vs first root (%s) %5.1f deg"
          % (name, angle(rig_axis, palm), fingers[0], angle(rig_axis, first)), flush=True)

print("\n3) CATALOG_RIG.GLB (the character as supplied)")
B.clean_scene()
bpy.ops.import_scene.gltf(filepath=B.CATALOG)
cat = next(o for o in bpy.data.objects if o.type == "ARMATURE")
mirrored_roll_table("catalogue rest frames", rest_frames(cat))

print("\n4) A FRESH BVH IMPORT (Blender's own importer)")
B.clean_scene()
bpy.ops.import_anim.bvh(filepath=B.BVH, use_fps_scale=False, rotate_mode="NATIVE",
                        axis_forward="-Z", axis_up="Y")
bvh_arm = next(o for o in bpy.data.objects if o.type == "ARMATURE")
pairs = (("LeftUpLeg", "RightUpLeg"), ("LeftLeg", "RightLeg"), ("LeftArm", "RightArm"),
         ("LeftForeArm", "RightForeArm"), ("LeftHand", "RightHand"))
fr = rest_frames(bvh_arm)
print("  bvh import rest frames")
for a, b in pairs:
    xa = fr[a][:, 0] / np.linalg.norm(fr[a][:, 0])
    xb = fr[b][:, 0] / np.linalg.norm(fr[b][:, 0])
    print("    %-14s %-14s  X_L (%+.2f %+.2f %+.2f)  X_R (%+.2f %+.2f %+.2f)  "
          "mirrored diff %5.1f deg"
          % (a, b, *xa, *xb, np.degrees(np.arccos(np.clip(-(xa * MIRROR) @ xb, -1.0, 1.0)))),
          flush=True)
print("=" * 78)
print("DONE", flush=True)
