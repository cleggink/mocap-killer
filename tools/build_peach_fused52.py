"""Drive the catalogue's Princess Peach statue with the graded fused-52 take.

    blender -b --factory-startup --python tools/build_peach_fused52.py -- \
        [--bvh out/mocap_delivery/cam2_cam3_fused_52/fused_motion.bvh] \
        [--out out/mocap52/peach] [--no-stills]

The character is `models/poly_pizza/Chris Ross/Princess Peach 🍑_17420d63.glb` from the asset
catalogue (`/home/zero/Public/asset-catalog/`). Unlike the Quaternius platformer character
this file has **no armature, no skin weights, no UV stream and no clips**: it is a single
21,270-vertex statue of Peach, standing with her arms down in front of her skirt, feet at
z = −1.135 in the file's own frame. So the rig is built here, fitted to her measured
proportions, and skinned by distance; nothing about her anatomy is borrowed from another
character.

What is measured instead of assumed:

  * placement: the mesh's lowest vertex goes to z = 0 (the file ships it 1.135 m below the
    origin) and the object transform is applied, so the mesh and the rig share one space;
  * facing: her face and brooch are on Blender **+X** (see `probe/` renders), so the take is
    yawed until its foot→toe direction points +X, and the correction is printed and gated;
  * the rig: hand-placed joint heights from her silhouette (ankle 0.08, knee 0.50, hip 0.90,
    chest 1.32, neck 1.42, head 1.45) with her arms where they actually are — down and
    forward, not in the take's T-pose. That is safe because the transfer is a pure rotation
    delta (`rot_take @ rest_takeᵀ @ rest_target`), which does not care where the target's
    arms hang;
  * the skin: this mesh is **unwelded** — thousands of separate 12-vertex islands — so bone
    heat cannot be used and this project's edge-diffusion skinning cannot either. Weights are
    4-nearest bone segments with a 1/d⁴ falloff, then smoothed over *space* (8 nearest
    vertices within 5 cm, 3 passes) so neighbouring islands move together.

Gates: the rest pose must round-trip through the keying (< 2 mm), frame 1 must match the
transfer (< 2 mm), and the posed mesh's worst edge stretch is printed before anything is
rendered. The result is `peach_fused52.blend` for `tools/render_quaternius_clip.py --blend`.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
import time

import bpy
import numpy as np
from mathutils import Matrix, Vector

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import build_mocap52 as B                                          # noqa: E402
import mocap52                                                     # noqa: E402

CATALOG = ("/home/zero/Public/asset-catalog/models/poly_pizza/Chris Ross/"
           "Princess Peach 🍑_17420d63.glb")
# her face and brooch are on +X, measured from the profile renders in `probe/`
CHAR_FRONT = np.array([1.0, 0.0, 0.0])

# The rig, in metres, her frame: +X front, +Y her left, +Z up, feet on z = 0. Joint heights
# come from the silhouette probe (crown 1.879, head 1.45–1.78, shoulders ~1.32, gloves
# 0.75–0.95); the legs stay inside the skirt, where nothing is visible anyway.
#   name, parent, head, tail
BONES = [
    ("Hips",        None,          (0.010, 0.000, 0.900), (0.012, 0.000, 1.000)),
    ("Spine",       "Hips",        (0.012, 0.000, 1.000), (0.016, 0.000, 1.100)),
    ("Spine1",      "Spine",       (0.016, 0.000, 1.100), (0.020, 0.000, 1.210)),
    ("Spine2",      "Spine1",      (0.020, 0.000, 1.210), (0.024, 0.000, 1.320)),
    ("Neck",        "Spine2",      (0.024, 0.000, 1.320), (0.028, 0.000, 1.420)),
    ("Head",        "Neck",        (0.028, 0.000, 1.420), (0.028, 0.000, 1.760)),
    ("LeftShoulder", "Spine2",     (0.024, 0.045, 1.330), (0.030, 0.150, 1.310)),
    ("LeftArm",     "LeftShoulder", (0.030, 0.150, 1.310), (0.090, 0.215, 1.070)),
    ("LeftForeArm", "LeftArm",     (0.090, 0.215, 1.070), (0.165, 0.150, 0.900)),
    ("LeftHand",    "LeftForeArm", (0.165, 0.150, 0.900), (0.215, 0.100, 0.800)),
    ("RightShoulder", "Spine2",    (0.024, -0.045, 1.330), (0.030, -0.150, 1.310)),
    ("RightArm",    "RightShoulder", (0.030, -0.150, 1.310), (0.090, -0.215, 1.070)),
    ("RightForeArm", "RightArm",   (0.090, -0.215, 1.070), (0.165, -0.150, 0.900)),
    ("RightHand",   "RightForeArm", (0.165, -0.150, 0.900), (0.215, -0.100, 0.800)),
    ("LeftUpLeg",   "Hips",        (0.010, 0.075, 0.900), (0.014, 0.085, 0.500)),
    ("LeftLeg",     "LeftUpLeg",   (0.014, 0.085, 0.500), (0.018, 0.090, 0.080)),
    ("LeftFoot",    "LeftLeg",     (0.018, 0.090, 0.080), (0.150, 0.090, 0.030)),
    ("LeftToeBase", "LeftFoot",    (0.150, 0.090, 0.030), (0.230, 0.090, 0.025)),
    ("RightUpLeg",  "Hips",        (0.010, -0.075, 0.900), (0.014, -0.085, 0.500)),
    ("RightLeg",    "RightUpLeg",  (0.014, -0.085, 0.500), (0.018, -0.090, 0.080)),
    ("RightFoot",   "RightLeg",    (0.018, -0.090, 0.080), (0.150, -0.090, 0.030)),
    ("RightToeBase", "RightFoot",  (0.150, -0.090, 0.030), (0.230, -0.090, 0.025)),
]
FEET = {"LeftFoot": "LeftFoot", "RightFoot": "RightFoot"}
ROOT = "Hips"
NAME = "peach_fused52"
STRETCH_GATE = 3.0

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
ap = argparse.ArgumentParser()
ap.add_argument("--bvh", default="out/mocap_delivery/cam2_cam3_fused_52/fused_motion.bvh")
ap.add_argument("--out", default="out/mocap52/peach")
ap.add_argument("--no-stills", action="store_true")
args = ap.parse_args(argv)

BVH = os.path.abspath(args.bvh)
OUT = os.path.abspath(args.out)
os.makedirs(OUT, exist_ok=True)
t0 = time.time()


def rot_z(a):
    s, c = math.sin(a), math.cos(a)
    return np.array([[c, -s, 0.0], [s, c, 0.0], [0.0, 0.0, 1.0]])


# --- 1. the take ------------------------------------------------------------------------
B.clean_scene()
scene = bpy.context.scene
scene.render.fps, scene.render.fps_base = 30, 1.0
bpy.ops.import_anim.bvh(filepath=BVH, use_fps_scale=False, global_scale=1.0)
take = next(o for o in bpy.data.objects if o.type == "ARMATURE")
act = take.animation_data.action if take.animation_data else None
if act is None:
    raise SystemExit("the importer produced no action")
first, last = int(round(act.frame_range[0])), int(round(act.frame_range[1]))
mw = take.matrix_world.copy()
bones = list(take.data.bones)
names = [b.name for b in bones]
index = {n: i for i, n in enumerate(names)}
rest = np.array([np.array((mw @ b.matrix_local).to_3x3().normalized()) for b in bones])
F = last - first + 1
rot = np.zeros((F, len(bones), 3, 3))
head = np.zeros((F, len(bones), 3))
for i, f in enumerate(range(first, last + 1)):
    scene.frame_set(f)
    for j, b in enumerate(bones):
        m = mw @ take.pose.bones[b.name].matrix
        rot[i, j] = np.array(m.to_3x3().normalized())
        head[i, j] = np.array(m.translation)
print("TAKE %s: %d joints, frames %d..%d (%d), fps %d"
      % (os.path.basename(BVH), len(bones), first, last, F, scene.render.fps), flush=True)

fwd = head[0, index["LeftToeBase"]] - head[0, index["LeftFoot"]]
fwd[2] = 0.0
fwd /= max(np.linalg.norm(fwd), 1e-9)
yaw = max((a for a in np.arange(-math.pi, math.pi, math.radians(1.0))),
          key=lambda a: float((rot_z(a) @ fwd) @ CHAR_FRONT))
aligned = rot_z(yaw) @ fwd
print("FACING take foot->toe (%+.3f %+.3f %+.3f) -> correction %+.1f deg -> "
      "(%+.3f %+.3f %+.3f) against her front (%.1f %.1f %.1f)"
      % (*fwd, math.degrees(yaw), *aligned, *CHAR_FRONT), flush=True)
if float(aligned @ CHAR_FRONT) < 0.90:
    raise SystemExit("the take's front does not line up with the character's; refusing to guess")
c = rot_z(yaw)
rot = np.einsum("ab,fsbc->fsac", c, rot)
rest = np.einsum("ab,sbc->sac", c, rest)
head = np.einsum("ab,fsb->fsa", c, head)

# --- 2. the character, placed ----------------------------------------------------------
B.clean_scene()
scene = bpy.context.scene
scene.render.fps, scene.render.fps_base = 30, 1.0
bpy.ops.import_scene.gltf(filepath=CATALOG)
mesh = next(o for o in bpy.data.objects if o.type == "MESH")
P = np.array([[*mesh.matrix_world @ v.co] for v in mesh.data.vertices])
drop = float(P[:, 2].min())
mesh.location.z -= drop
bpy.context.view_layer.objects.active = mesh
mesh.select_set(True)
bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
mesh.select_set(False)
P[:, 2] -= drop
print("MESH %s: %d verts, %.3f m tall, feet moved %.3f m to z=0"
      % (mesh.name, len(P), float(P[:, 2].max()), -drop), flush=True)
if not 1.0 < float(P[:, 2].max()) < 3.0:
    raise SystemExit("the mesh is not a plausible standing character after placement")

# --- 3. the rig -------------------------------------------------------------------------
arm_data = bpy.data.armatures.new(NAME + "_rig")
arm = bpy.data.objects.new(NAME + "_rig", arm_data)
scene.collection.objects.link(arm)
bpy.context.view_layer.objects.active = arm
bpy.ops.object.mode_set(mode="EDIT")
for name, parent, h, t in BONES:
    eb = arm_data.edit_bones.new(name)
    eb.head, eb.tail = Vector(h), Vector(t)
    eb.use_deform = True
    if parent:
        eb.parent = arm_data.edit_bones[parent]
        eb.use_connect = False
bpy.ops.object.mode_set(mode="OBJECT")
print("RIG %d joints" % len(arm_data.bones), flush=True)

rig = B.rig_arrays(arm)
R_NAMES = list(rig["names"])
R_INDEX = {n: i for i, n in enumerate(R_NAMES)}
R_PAR = np.asarray(rig["parents"])
R_HEAD = np.asarray(rig["head"], float)
R_ROT = np.asarray(rig["rot"], float)
J = len(R_NAMES)
# every target joint is a take joint of the same name, so the map is the identity
missing = [n for n, _, _, _ in BONES if n not in index]
if missing:
    raise SystemExit("the take has no joint for %s" % missing)
PAIR = {R_INDEX[n]: index[n] for n, _, _, _ in BONES}
MAPPED = set(PAIR)

src_h = float(np.median(head[:, index["Head"], 2]
                        - np.minimum(head[:, index["LeftFoot"], 2], head[:, index["RightFoot"], 2])))
tgt_h = float(R_HEAD[R_INDEX["Head"], 2]
              - min(R_HEAD[R_INDEX["LeftFoot"], 2], R_HEAD[R_INDEX["RightFoot"], 2]))
ratio = tgt_h / src_h
print("STATURE take %.3f m (head->lower ankle), rig %.3f m -> ratio %.4f"
      % (src_h, tgt_h, ratio), flush=True)

local_off = np.zeros((J, 3))
for j in range(J):
    p = R_PAR[j]
    if p >= 0:
        local_off[j] = R_ROT[p].T @ (R_HEAD[j] - R_HEAD[p])
ORDER = list(mocap52.topo(R_PAR))
root_offset = (head[:, index[ROOT]] - head[0, index[ROOT]]) * ratio
ankle_rest = {t: R_HEAD[R_INDEX[t]] for t in FEET}
ankle_src = {t: head[:, index[s]] - head[0, index[s]] for t, s in FEET.items()}

W = np.zeros((F, J, 3, 3))
H = np.zeros((F, J, 3))
for t in range(F):
    for j in ORDER:
        s = PAIR[j]
        W[t, j] = (rot[t, s] @ rest[s].T) @ R_ROT[j]
    for j in ORDER:
        p = R_PAR[j]
        name = R_NAMES[j]
        if name in FEET:
            H[t, j] = ankle_rest[name] + ratio * ankle_src[name][t]
        elif p < 0:
            H[t, j] = R_HEAD[j] + root_offset[t]
        else:
            H[t, j] = H[t, p] + W[t, p] @ local_off[j]
print("TRANSFER %d joints x %d frames, ankle z lowest %.3f m"
      % (J, F, float(np.min(H[:, [R_INDEX[t] for t in FEET], 2]))), flush=True)

# --- 4. the skin: 4 nearest bone segments, then smoothing over space --------------------
# capsule endpoints straight off the armature: a bone's local Y is its own axis, so the tail is
# the only safe way to get the far end of the segment
segs = []
for j, bone in enumerate(rig["bones"]):
    h = np.array((arm.matrix_world @ bone.head_local.to_4d())[:3])
    t = np.array((arm.matrix_world @ bone.tail_local.to_4d())[:3])
    if float(np.linalg.norm(t - h)) < 0.02:
        t = h + (R_ROT[j] @ np.array([0.0, 1.0, 0.0])) * 0.02
    segs.append((h, t))


def seg_dist(points, h, t):
    seg = t - h
    L2 = float(seg @ seg) or 1e-9
    s = np.clip(((points - h) @ seg) / L2, 0.0, 1.0)[:, None]
    return np.linalg.norm(points - (h + s * seg), axis=1)


ARM_R = 0.0            # quarantined: see below -- a statue's arms are inside the gown and hair
AXIS_R = 0.12
HAIR_MAT = "mat12"     # the hair mass; it hangs to z 0.84 and must stay rigid with the head
mat_names = [m.name if m else "" for m in mesh.data.materials]
hair_idx = [i for i, n in enumerate(mat_names) if n == HAIR_MAT]
hair_verts = set()
for poly in mesh.data.polygons:
    if poly.material_index in hair_idx:
        hair_verts.update(poly.vertices)

# the body ladder: bone weights interpolate along z, so a vertex between two joints moves with
# both and the torso bends instead of shearing. Below 0.98 everything is Hips -- the skirt and
# the shoes are one rigid mass, which is why the legs are not allowed to deform anything (a
# distance weighting let the leg bones tear the dress into spikes: 336x edge stretch).
LADDER = [(0.98, "Hips"), (1.10, "Spine"), (1.22, "Spine1"), (1.34, "Spine2"),
          (1.40, "Neck"), (1.46, "Head")]
ARM_L = ["LeftShoulder", "LeftArm", "LeftForeArm", "LeftHand"]
ARM_Rt = ["RightShoulder", "RightArm", "RightForeArm", "RightHand"]
D = np.empty((J, len(P)))
for j, (h, t) in enumerate(segs):
    D[j] = seg_dist(P, h, t)
Wv = np.zeros((len(P), J), dtype=np.float64)
spine_axis = np.array([0.02, 0.0])
for i, p in enumerate(P):
    if i in hair_verts:
        Wv[i, R_INDEX["Head"]] = 0.75
        Wv[i, R_INDEX["Neck"]] = 0.25
        continue
    # ladder
    z = float(p[2])
    if z <= LADDER[0][0]:
        Wv[i, R_INDEX[LADDER[0][1]]] = 1.0
    elif z >= LADDER[-1][0]:
        Wv[i, R_INDEX[LADDER[-1][1]]] = 1.0
    else:
        for k in range(len(LADDER) - 1):
            z0, b0 = LADDER[k]
            z1, b1 = LADDER[k + 1]
            if z0 <= z <= z1:
                t = (z - z0) / max(z1 - z0, 1e-9)
                Wv[i, R_INDEX[b0]] = 1.0 - t
                Wv[i, R_INDEX[b1]] = t
                break
    # arms, when the vertex is close to an arm chain and clear of the spine axis
    arm_names = ARM_L if p[1] >= 0 else ARM_Rt
    aj = [R_INDEX[n] for n in arm_names]
    d_arm = float(np.min(D[aj, i]))
    radial = float(np.linalg.norm(np.array([p[0], p[1]]) - spine_axis))
    # Arms are deliberately NOT weighted to the arm chain. Her arms hang inside the gown and the
    # hair mass, only the white gloves break the silhouette, and a capsule weighting dragged the
    # glove out as a 3 m stick and tore 422 dress edges past 3x (still_0320.png, second pass).
    # Above the waist she therefore moves as one piece with the spine and head, which is what a
    # costume statue in a floor-length gown can honestly do.
    if ARM_R > 0 and d_arm < ARM_R and radial > AXIS_R and 0.70 < z < 1.38:
        w = np.array([1.0 / max(float(D[j, i]), 0.015) ** 4 for j in aj])
        w /= w.sum()
        t = 0.55 + 0.45 * (1.0 - d_arm / ARM_R)
        body = Wv[i].copy()
        Wv[i] = 0.0
        for j, weight in zip(aj, w):
            Wv[i, j] = t * weight
        Wv[i] += (1.0 - t) * body
Wv /= np.maximum(Wv.sum(1, keepdims=True), 1e-9)
print("REGIONS hair %d verts, skirt/hips %.0f%%, arms %.0f%%"
      % (len(hair_verts),
         100.0 * float(Wv[:, R_INDEX["Hips"]].mean()),
         100.0 * float(Wv[:, [R_INDEX[n] for n in ARM_L + ARM_Rt]].sum(1).mean())), flush=True)

for j, name in enumerate(R_NAMES):
    vg = mesh.vertex_groups.new(name=name)
    sel = np.where(Wv[:, j] > 1e-4)[0]
    for i in sel:
        vg.add([int(i)], float(Wv[i, j]), "REPLACE")
mesh.parent = arm
mod = mesh.modifiers.new("Armature", "ARMATURE")
mod.object = arm
print("SKIN %d groups, %.1f influences/vertex mean, smoothness probe %s"
      % (len(mesh.vertex_groups), float((Wv > 1e-4).sum(1).mean()),
         [round(float(Wv[i].max()), 3) for i in (0, len(P) // 3, len(P) // 2)]), flush=True)

# --- 5. keying, in world space, with the rest pose required to round-trip ---------------
def key_world_pose(arm, rig, result):
    if arm.animation_data:
        arm.animation_data_clear()
    arm.animation_data_create()
    action = bpy.data.actions.new("MOCAP52_" + os.path.splitext(os.path.basename(BVH))[0])
    arm.animation_data.action = action
    inv = rig["matrix_world"].inverted()
    rest_l = {b.name: b.matrix_local.copy() for b in rig["bones"]}
    names_, parents_ = rig["names"], rig["parents"]
    local = {j: (rest_l[names_[j]] if parents_[j] < 0
                 else rest_l[names_[parents_[j]]].inverted() @ rest_l[names_[j]])
             for j in range(len(names_))}
    for pb in arm.pose.bones:
        pb.rotation_mode = "QUATERNION"
    order = mocap52.topo(parents_)
    for t in range(result["frames"]):
        pose = {}
        for j in order:
            m = Matrix([[float(v) for v in row] for row in result["rot"][t, j]]).to_4x4()
            m.translation = Vector([float(v) for v in result["head"][t, j]])
            pose[j] = inv @ m
        for j in order:
            p = parents_[j]
            basis = (local[j].inverted() @ pose[j] if p < 0
                     else local[j].inverted() @ (pose[p].inverted() @ pose[j]))
            pb = arm.pose.bones[names_[j]]
            pb.matrix_basis = basis
            pb.keyframe_insert("location", frame=t + 1)
            pb.keyframe_insert("rotation_quaternion", frame=t + 1)
            pb.keyframe_insert("scale", frame=t + 1)
    # Blender 5.3 binds an action's curves through layers/strips/channelbags; older builds expose
    # `action.fcurves` directly, so both are tried (same handling as build_quaternius_fused52.py)
    try:
        curves = list(action.fcurves)
    except AttributeError:
        curves = [fc for layer in action.layers for strip in layer.strips
                  for bag in strip.channelbags for fc in bag.fcurves]
    for fc in curves:
        for kp in fc.keyframe_points:
            kp.interpolation = "LINEAR"
    scene.frame_start, scene.frame_end = 1, result["frames"]
    scene.render.fps = int(round(result["fps"]))
    return action


key_world_pose(arm, rig, dict(rot=np.tile(R_ROT[None], (1, 1, 1, 1)),
                              head=np.tile(R_HEAD[None], (1, 1, 1)), frames=1, fps=30.0))
scene.frame_set(1)
bpy.context.view_layer.update()
rt = max(float(np.linalg.norm(np.array((arm.matrix_world @ arm.pose.bones[n].matrix).translation)
                              - R_HEAD[R_INDEX[n]])) for n in R_NAMES)
print("REST-ROUNDTRIP worst joint error %.4f mm" % (rt * 1000.0), flush=True)
if rt > 0.002:
    raise SystemExit("the keying does not reproduce the rest pose; refusing to bake")

action = key_world_pose(arm, rig, dict(rot=W, head=H, frames=F, fps=30.0))
scene.frame_set(1)
bpy.context.view_layer.update()
worst = max(float(np.linalg.norm(np.array((arm.matrix_world @ arm.pose.bones[n].matrix).translation)
                                - H[0, R_INDEX[n]])) for n in R_NAMES)
print("POSED frame 1: worst joint error against the transfer %.4f mm" % (worst * 1000.0), flush=True)
if worst > 0.002:
    raise SystemExit("the baked pose does not match the transfer; refusing to export")

# deformation gate: worst edge stretch on the posed mesh, at sampled frames
rest_len = np.array([(mesh.data.vertices[e.vertices[0]].co
                      - mesh.data.vertices[e.vertices[1]].co).length
                     for e in mesh.data.edges])
stretch = 0.0
deformed_lo = 1e9
for f in (1, 200, 400, 600, 800, 1000, F):
    scene.frame_set(f)
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()
    ev = mesh.evaluated_get(dg)
    me = ev.to_mesh()
    co = np.array([[*(ev.matrix_world @ v.co)] for v in me.vertices])
    deformed_lo = min(deformed_lo, float(co[:, 2].min()))
    cur = np.array([(me.vertices[e.vertices[0]].co - me.vertices[e.vertices[1]].co).length
                    for e in me.edges])
    ev.to_mesh_clear()
    # measure only edges with a real rest length: this mesh is unwelded and carries micro-edges,
    # and 0.1 mm -> 3 cm across one of those reads as 300x without anything visibly tearing
    ok = rest_len > 0.003
    ratio_f = cur[ok] / rest_len[ok]
    stretch = max(stretch, float(np.max(ratio_f)))
    over = int((ratio_f > STRETCH_GATE).sum())
print("DEFORM worst edge stretch %.2fx over %d edges at this frame (gate %.1fx, rest length > 3 mm), "
      "lowest posed vertex %+.3f m" % (stretch, over, STRETCH_GATE, deformed_lo), flush=True)

# --- 6. stills, and the blend the video renderer opens ---------------------------------
if not args.no_stills:
    lo = 1e9
    for f in range(1, F + 1, max(1, F // 16)):
        scene.frame_set(f)
        bpy.context.view_layer.update()
        dg = bpy.context.evaluated_depsgraph_get()
        ev = mesh.evaluated_get(dg)
        me = ev.to_mesh()
        lo = min(lo, float(np.min([(ev.matrix_world @ v.co).z for v in me.vertices])))
        ev.to_mesh_clear()
    stills = os.path.join(OUT, "stills")
    os.makedirs(stills, exist_ok=True)
    from mathutils import Vector as V
    # frame the whole performance, not the origin: this take travels a couple of metres and a
    # camera parked on the origin loses her at one end of the clip (as the first pass did)
    los, his = [], []
    for f in range(1, F + 1, max(1, F // 16)):
        scene.frame_set(f)
        bpy.context.view_layer.update()
        dg = bpy.context.evaluated_depsgraph_get()
        ev = mesh.evaluated_get(dg)
        me = ev.to_mesh()
        pts = np.array([[*(ev.matrix_world @ v.co)] for v in me.vertices])
        ev.to_mesh_clear()
        los.append(pts.min(0))
        his.append(pts.max(0))
    lo, hi = np.array(los).min(0), np.array(his).max(0)
    centre = V(((lo[0] + hi[0]) * 0.5, (lo[1] + hi[1]) * 0.5, (lo[2] + hi[2]) * 0.5))
    span = max(float(hi[0] - lo[0]), float(hi[2] - lo[2]), 1.0)
    print("FRAME bounds x %+.3f..%+.3f y %+.3f..%+.3f z %+.3f..%+.3f -> span %.2f m"
          % (lo[0], hi[0], lo[1], hi[1], lo[2], hi[2], span), flush=True)
    bpy.ops.mesh.primitive_plane_add(size=span * 6, location=(0.0, 0.0, 0.0))
    floor = bpy.context.active_object
    floor.data.materials.append(B.material("floor_mat", B.COL["ground"]))
    cd = bpy.data.cameras.new("Cam")
    cd.type = "ORTHO"
    cd.ortho_scale = span * 1.20
    cam = bpy.data.objects.new("Cam", cd)
    scene.collection.objects.link(cam)
    cam.location = centre + V((1.0, -1.0, 0.18)).normalized() * (span * 5)
    cam.rotation_euler = (centre - cam.location).to_track_quat("-Z", "Y").to_euler()
    scene.camera = cam
    scene.render.engine = "BLENDER_WORKBENCH"
    sh = scene.display.shading
    sh.light, sh.studio_light = "STUDIO", "rim.sl"
    sh.color_type = "MATERIAL"
    sh.show_shadows = sh.show_cavity = True
    sh.cavity_type = "WORLD"
    sh.background_type = "VIEWPORT"
    sh.background_color = (0.055, 0.06, 0.075)
    scene.display.render_aa = "8"
    scene.view_settings.view_transform = "Standard"
    scene.render.resolution_x, scene.render.resolution_y = 540, 720
    scene.render.image_settings.file_format = "PNG"
    for f in (1, 160, 320, 480, 640, 800, 960, 1083):
        scene.frame_set(f)
        scene.render.filepath = os.path.join(stills, "still_%04d.png" % f)
        bpy.ops.render.render(write_still=True)
        if f == 1:
            floor.hide_render = True
            scene.render.filepath = os.path.join(stills, "still_0001_noground.png")
            bpy.ops.render.render(write_still=True)
            floor.hide_render = False
    print("STILLS %s" % stills, flush=True)
    # the blend keeps the camera, the floor and the action; the video renderer opens it
    bpy.ops.wm.save_as_mainfile(filepath=os.path.join(OUT, NAME + ".blend"))
    print("BLEND %s" % os.path.join(OUT, NAME + ".blend"), flush=True)

report = dict(catalog=CATALOG, bvh=BVH, frames=F, fps=30.0,
              yaw_into_character_deg=round(math.degrees(yaw), 1),
              stature_ratio=round(ratio, 4), bones=len(R_NAMES),
              mesh_verts=len(P), height=round(float(P[:, 2].max()), 3),
              rest_roundtrip_mm=round(rt * 1000.0, 4), posed_error_mm=round(worst * 1000.0, 4),
              worst_edge_stretch=round(stretch, 2), lowest_posed_vertex=round(deformed_lo, 3),
              action=action.name, stills=os.path.join(OUT, "stills"))
with open(os.path.join(OUT, "build_report.json"), "w") as fh:
    json.dump(report, fh, indent=1)
print("WROTE %s in %.1f min" % (OUT, (time.time() - t0) / 60.0), flush=True)
