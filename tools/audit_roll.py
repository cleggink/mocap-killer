"""Audit the rig's rolls, bone directions and -- the one that matters -- continuity.

    blender -b out/mocap52/fbx_bake/block_character_baked_action.blend \
        --python tools/audit_roll.py [--top 12]

Three separate measurements, and only the third one has ever caught a real defect:

  REST ROLLS     left and right rest frames compared through a proper mirror (a mirrored
                 bone frame is left-handed, so the comparison negates X as well; forgetting
                 that made every correctly mirrored pair read 180 deg).
  DIRECTIONS     the rig's bone axis against the source's physical bone axis (the vector to
                 its first child) and against `d = w_s @ (0,0,1)`, the direction the transfer
                 aims at. Where the two differ, Mixamo's first child is off the bone: the
                 hand's is the thumb (51.6 deg off the palm), the head's is the crown marker
                 (25.8 deg off the column). Those are conventions, not joint errors.
  CONTINUITY     the rotation each bone makes between two consecutive frames, next to how
                 far its direction moves over the same step. A bone that turns 60 deg while
                 its direction moves 2 deg is spinning about its own axis in one frame: a pop
                 in playback that every per-frame check misses. This section is why the
                 previous bake's twist decomposition was replaced (91 steps over 25 deg,
                 worst 138.9 deg); on a correct bake, rotation and direction move together.

The twist-about-the-column angle this script used to print has been removed: it was extracted
with a minimal swing from the rest axis, which is *singular* when a bone points opposite that
axis, so the instrument reported several hundred degrees of "drift" on a bake that was fine.
"""

import os
import sys

import bpy
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import build_mocap52 as B                                          # noqa: E402
import mocap52                                                     # noqa: E402

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
TOP = int(argv[argv.index("--top") + 1]) if "--top" in argv else 12
# a step whose rotation exceeds its direction change by this much is a spin in place
SPIN_MARGIN = 15.0
STEP_LIMIT = 25.0

scene = bpy.context.scene
# the review files also carry the hidden BVH reference armature, so pick the rig by a
# bone name rather than taking whichever armature the scene lists first
arm = next(o for o in bpy.data.objects
           if o.type == "ARMATURE" and "DEF-thigh.L" in o.data.bones)
mw = arm.matrix_world.copy()
bones = list(arm.data.bones)
names = [b.name for b in bones]

rest_head = {b.name: np.array(mw @ b.head_local) for b in bones}
rest_rot = {b.name: np.array((mw @ b.matrix_local).to_3x3().normalized()) for b in bones}

# The review files are baked in the BVH *import* frame -- rig and mesh turned 180 deg about
# Z, so a fresh BVH import overlays with nothing rotated by hand. The source arrays here are
# in the character frame (front +Y), so that half turn has to be undone before comparing or
# every direction reads 180 deg out; it is a rotation (det +1), not a mirror.
FLIP = np.eye(3)
if rest_head["DEF-thigh.L"][0] > 0.0:
    FLIP = np.array([[-1.0, 0.0, 0.0], [0.0, -1.0, 0.0], [0.0, 0.0, 1.0]])
    rest_rot = {n: FLIP @ r for n, r in rest_rot.items()}
    print("FRAME  rig sits in the BVH-import frame (.L on +X); turned 180 deg about Z for "
          "the comparison", flush=True)

take = mocap52.read_bvh(B.BVH)
rot, head, tail = mocap52.fk(take)
rot_w, head_w, tail_w = mocap52.to_world(rot, head, tail)
src_idx = {n: i for i, n in enumerate(take["names"])}
src_kids = {j: [k for k in range(len(take["parents"])) if take["parents"][k] == j]
            for j in range(len(take["parents"]))}

frames = int(take["rows"].shape[0])
assert scene.frame_end - scene.frame_start + 1 >= frames

# --- rest rolls, left against right ----------------------------------------------------
print("REST ROLLS  (the bone's X axis, which is what a roll rotates about the bone)")
for a, b in (("DEF-thigh.L", "DEF-thigh.R"), ("DEF-shin.L", "DEF-shin.R"),
             ("DEF-foot.L", "DEF-foot.R"), ("DEF-upper_arm.L", "DEF-upper_arm.R"),
             ("DEF-forearm.L", "DEF-forearm.R"), ("DEF-hand.L", "DEF-hand.R"),
             ("DEF-shoulder.L", "DEF-shoulder.R")):
    xa = rest_rot[a][:, 0] / np.linalg.norm(rest_rot[a][:, 0])
    xb = rest_rot[b][:, 0] / np.linalg.norm(rest_rot[b][:, 0])
    mirror = np.array([-1.0, 1.0, 1.0])
    ang = np.degrees(np.arccos(np.clip(-(xa * mirror) @ xb, -1.0, 1.0)))
    print("  %-16s x(%+.2f %+.2f %+.2f)   %-16s x(%+.2f %+.2f %+.2f)   mirrored diff %5.1f deg"
          % (a, *xa, b, *xb, ang))

# --- per frame: directions and the step size ------------------------------------------
pose_rot = {}
for frame in range(scene.frame_start, scene.frame_start + frames):
    scene.frame_set(frame)
    pose_rot[frame] = {n: FLIP @ np.array((mw @ arm.pose.bones[n].matrix).to_3x3().normalized())
                       for n in names}

dirs_bone, dirs_model, steps = {}, {}, []
for name in names:
    src = mocap52.TARGET_TO_SOURCE.get(name)
    if src is None or src not in src_idx:
        continue
    s = src_idx[src]
    d_bone, d_model = [], []
    for i, frame in enumerate(range(scene.frame_start, scene.frame_start + frames)):
        r_rig = pose_rot[frame][name]
        dir_rig = r_rig[:, 1]
        if src_kids[s]:
            dir_src = head_w[i, src_kids[s][0]] - head_w[i, s]
        else:
            dir_src = tail_w[i, s] - head_w[i, s]
        dir_src = dir_src / max(np.linalg.norm(dir_src), 1e-9)
        d = rot_w[i, s] @ np.array([0.0, 0.0, 1.0])
        d = d / max(np.linalg.norm(d), 1e-9)
        d_bone.append(np.degrees(np.arccos(np.clip(dir_rig @ dir_src, -1.0, 1.0))))
        d_model.append(np.degrees(np.arccos(np.clip(dir_rig @ d, -1.0, 1.0))))
    dirs_bone[name] = float(np.mean(d_bone))
    dirs_model[name] = float(np.mean(d_model))
    prev = None
    for i, frame in enumerate(range(scene.frame_start, scene.frame_start + frames)):
        cur = pose_rot[frame][name]
        if prev is not None:
            turn = np.degrees(np.arccos(np.clip((np.trace(prev.T @ cur) - 1.0) / 2.0, -1.0, 1.0)))
            ddir = np.degrees(np.arccos(np.clip(float(prev[:, 1] @ cur[:, 1]), -1.0, 1.0)))
            steps.append((float(turn), float(ddir), name, i + 1))
        prev = cur

print("\nDIRECTIONS  (mean over the clip, per bone)")
print("  %-18s %-18s %10s %8s" % ("rig bone", "source joint", "dir/bone", "dir/d"))
for name in sorted(dirs_bone, key=lambda n: -dirs_model[n])[:TOP]:
    print("  %-18s %-18s %10.1f %8.2f"
          % (name, mocap52.TARGET_TO_SOURCE[name], dirs_bone[name], dirs_model[name]))

steps.sort(reverse=True)
spins = [s for s in steps if s[0] > STEP_LIMIT and s[0] - s[1] > SPIN_MARGIN]
print("\nCONTINUITY  (consecutive frames: how far the bone turns vs how far its direction moves)")
for turn, ddir, name, frame in steps[:TOP]:
    print("  %-18s frame %3d->%3d   turns %6.1f deg   direction %5.1f deg%s"
          % (name, frame - 1, frame, turn, ddir,
             "   <-- SPIN IN PLACE" if turn - ddir > SPIN_MARGIN else ""))

print("\nSUMMARY")
print("  joints mapped                  %d" % len(dirs_model))
print("  dir vs the source bone         mean %.2f deg, worst %.1f deg (%s)"
      % (float(np.mean(list(dirs_bone.values()))), max(dirs_bone.values()),
         max(dirs_bone, key=dirs_bone.get)))
print("  dir vs the aimed axis d        mean %.3f deg, worst %.2f deg"
      % (float(np.mean(list(dirs_model.values()))), max(dirs_model.values())))
print("  steps over %.0f deg             %d" % (STEP_LIMIT, len([s for s in steps
                                                               if s[0] > STEP_LIMIT])))
print("  spins in place (rot >> dir)    %d %s"
      % (len(spins), [(n, f, round(t, 1)) for t, _, n, f in spins[:6]]))
print("DONE", flush=True)
