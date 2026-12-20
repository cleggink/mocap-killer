"""Drive the catalogue's Quaternius platformer character with the graded fused-52 take.

    blender -b --factory-startup --python tools/build_quaternius_fused52.py -- \
        [--bvh out/mocap_delivery/cam2_cam3_fused_52/fused_motion.bvh] \
        [--out out/mocap52/fused52_quaternius] [--no-render]

The character is `models/poly_pizza/Quaternius/Animated Platformer Character_906e29d9.glb`
from the asset catalogue (`/home/zero/Public/asset-catalog/`): one armature, four skinned
meshes (Body, Arms, Head, Ears), 18 stock clips, and an unparented `Icosphere` prop that is
not part of the character and is dropped here.

Its rig is not the `DEF-*` rig, and it is not a plain FK skeleton either:

  * the leg chain stops at the knee -- `LowerLeg.L/R` are zero-length joints, so the shin is
    a skin stretch between the knee and the foot;
  * the feet are separate bones parented to `Root`, sitting on the floor (`z` 0.022 m),
    i.e. they are IK-style ground handles, not children of the shins;
  * the arms have no hand joint of their own beyond `Fist.L/R`, and there is no toe.

So the transfer is `bake_fused52.py`'s rest-delta model (`W = delta_source @ rest_target`,
heads by forward kinematics with `stature_ratio` applied to the root's travel), with the two
feet keyed directly to the source's ankle positions -- the same thing the character's own
clips do, and the only way a rig with no shin joint can plant a foot.

What decides the numbers instead of a guess:

  * facing: the rest renders (`rest_front.png`, `rest_side.png`) put this character's face on
    Blender **-Y** (glTF +Z), while the take's own corrected frame is toes +Y, so the take is
    yawed 180 deg into the character's frame and the correction is printed;
  * scale: stature ratio from head joint to the lower ankle on both, as the rest of this
    project measures it, never the toe;
  * the result: limb directions against the source's own anatomical tips, plus the pelvis and
    chest axes, printed and gated before anything is exported.

The GLB is what goes to O3DE: one action, 1083 frames at 30 fps (36.07 s), no loop.
"""

from __future__ import annotations

import argparse
import hashlib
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

CATALOG = ("/home/zero/Public/asset-catalog/models/poly_pizza/Quaternius/"
           "Animated Platformer Character_906e29d9.glb")
# the character's own front, measured from the rest renders: the face looks down Blender -Y
# (glTF +Z). `rest_front.png` is a camera on -Y looking at +Y and shows the face.
CHAR_FRONT = np.array([0.0, -1.0, 0.0])

# source joint -> this rig's joint. The spine is compressed by one: the target has no
# equivalent of the take's fourth spine joint (Spine1) between Abdomen and Torso.
MAP = {
    "Hips": "Body",
    "Spine": "Hips",
    "Spine1": "Abdomen",
    "Spine2": "Torso",
    "Neck": "Neck",
    "Head": "Head",
    "LeftShoulder": "Shoulder.L", "LeftArm": "UpperArm.L",
    "LeftForeArm": "LowerArm.L", "LeftHand": "Fist.L",
    "RightShoulder": "Shoulder.R", "RightArm": "UpperArm.R",
    "RightForeArm": "LowerArm.R", "RightHand": "Fist.R",
    "LeftUpLeg": "UpperLeg.L", "LeftLeg": "LowerLeg.L",
    "RightUpLeg": "UpperLeg.R", "RightLeg": "LowerLeg.R",
    "LeftFoot": "Foot.L", "RightFoot": "Foot.R",
}
# bones that carry the pelvis' travel: everything hangs off Body (legs included), while the
# two feet are parented to Root and are keyed to the floor independently.
ROOT_TARGET = "Body"
FEET = {"Foot.L": "LeftFoot", "Foot.R": "RightFoot"}
# (target joint, target child, the take's joint, the take's child): one entry per bone whose
# direction can be compared on both skeletons
CHAINS = [
    ("UpperLeg.L", "LowerLeg.L", "LeftUpLeg", "LeftLeg"),
    ("UpperLeg.R", "LowerLeg.R", "RightUpLeg", "RightLeg"),
    ("UpperArm.L", "LowerArm.L", "LeftArm", "LeftForeArm"),
    ("UpperArm.R", "LowerArm.R", "RightArm", "RightForeArm"),
    ("LowerArm.L", "Fist.L", "LeftForeArm", "LeftHand"),
    ("LowerArm.R", "Fist.R", "RightForeArm", "RightHand"),
    ("Abdomen", "Torso", "Spine1", "Spine2"),
    ("Torso", "Neck", "Spine2", "Neck"),
    ("Neck", "Head", "Neck", "Head"),
]
DROPS = {"Icosphere"}

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
ap = argparse.ArgumentParser()
ap.add_argument("--bvh", default="out/mocap_delivery/cam2_cam3_fused_52/fused_motion.bvh")
ap.add_argument("--out", default="out/mocap52/fused52_quaternius")
ap.add_argument("--no-render", action="store_true")
args = ap.parse_args(argv)

NAME = "quaternius_fused52"
BVH = os.path.abspath(args.bvh)
OUT = os.path.abspath(args.out)
os.makedirs(OUT, exist_ok=True)
t0 = time.time()


def rot_z(a):
    s, c = math.sin(a), math.cos(a)
    return np.array([[c, -s, 0.0], [s, c, 0.0], [0.0, 0.0, 1.0]])


# --- 1. the take, through Blender's importer, in the character's frame -------------------
B.clean_scene()
scene = bpy.context.scene
scene.render.fps, scene.render.fps_base = 30, 1.0
bpy.ops.import_anim.bvh(filepath=BVH, use_fps_scale=False, global_scale=1.0)
take_arm = next(o for o in bpy.data.objects if o.type == "ARMATURE")
act = take_arm.animation_data.action if take_arm.animation_data else None
if act is None:
    raise SystemExit("the importer produced no action")
first, last = int(round(act.frame_range[0])), int(round(act.frame_range[1]))
mw = take_arm.matrix_world.copy()
bones = list(take_arm.data.bones)
names = [b.name for b in bones]
index = {n: i for i, n in enumerate(names)}
parents = np.array([index[b.parent.name] if b.parent else -1 for b in bones])
rest = np.array([np.array((mw @ b.matrix_local).to_3x3().normalized()) for b in bones])
F = last - first + 1
rot = np.zeros((F, len(bones), 3, 3))
head = np.zeros((F, len(bones), 3))
for i, f in enumerate(range(first, last + 1)):
    scene.frame_set(f)
    for j, b in enumerate(bones):
        m = mw @ take_arm.pose.bones[b.name].matrix
        rot[i, j] = np.array(m.to_3x3().normalized())
        head[i, j] = np.array(m.translation)
print("TAKE %s: %d joints, frames %d..%d (%d), fps %d"
      % (os.path.basename(BVH), len(bones), first, last, F, scene.render.fps), flush=True)

fwd = head[0, index["LeftToeBase"]] - head[0, index["LeftFoot"]]
fwd[2] = 0.0
fwd /= max(np.linalg.norm(fwd), 1e-9)
yaw = max((0.0, math.pi), key=lambda a: float((rot_z(a) @ fwd) @ CHAR_FRONT))
aligned = rot_z(yaw) @ fwd
print("FACING take foot->toe (%+.3f %+.3f %+.3f) -> correction %+.1f deg -> "
      "(%+.3f %+.3f %+.3f) against the character's front (%.1f %.1f %.1f)"
      % (*fwd, math.degrees(yaw), *aligned, *CHAR_FRONT), flush=True)
if float(aligned @ CHAR_FRONT) < 0.90:
    raise SystemExit("the take's front does not line up with the character's; refusing to guess")
c = rot_z(yaw)
rot = np.einsum("ab,fsbc->fsac", c, rot)
rest = np.einsum("ab,sbc->sac", c, rest)
head = np.einsum("ab,fsb->fsa", c, head)

# --- 2. the character -------------------------------------------------------------------
B.clean_scene()
scene = bpy.context.scene
scene.render.fps, scene.render.fps_base = 30, 1.0
bpy.ops.import_scene.gltf(filepath=CATALOG)
arm = next(o for o in bpy.data.objects if o.type == "ARMATURE")
meshes = [o for o in bpy.data.objects if o.type == "MESH" and o.name not in DROPS]
for name in sorted(DROPS):
    obj = bpy.data.objects.get(name)
    if obj is not None:
        bpy.data.objects.remove(obj, do_unlink=True)
        print("DROPPED %r (not part of the character)" % (name,), flush=True)
arm.animation_data_clear()
for pb in arm.pose.bones:
    pb.rotation_mode = "QUATERNION"
    pb.location = (0.0, 0.0, 0.0)
    pb.rotation_quaternion = (1.0, 0.0, 0.0, 0.0)
    pb.scale = (1.0, 1.0, 1.0)
bpy.context.view_layer.update()
for a in list(bpy.data.actions):
    bpy.data.actions.remove(a)

# The catalogue meshes ship without UV streams, and O3DE's material requires them: the editor
# logged `[Warning] (Mesh) - Mesh does not have all the required input streams. Missing 'UV0'`
# (and 'UV1') twelve times and drew the actor as a bare selection outline with no surface. The
# materials are flat colours, so zeroed UV sets are enough to satisfy the streams.
for m in meshes:
    for name in ("UVMap", "UV1"):
        if name not in m.data.uv_layers:
            m.data.uv_layers.new(name=name)
print("UV layers %s" % [(m.name, [l.name for l in m.data.uv_layers]) for m in meshes], flush=True)

# The character ships with an object scale of 100 and a -90 deg X rotation on the armature
# (the catalogue exports it that way). Left in place, any pose matrix built in world metres and
# pulled into armature space through `matrix_world.inverted()` carries a 0.01 bone scale, so the
# skin collapses into spikes (measured: thin streaks 3 m above the head, feet 0.5 m off the
# rig). Applying the scale puts the rig and the four meshes in the same unit space as the DEF
# rig; applying the rotation too leaves an identity root node in the GLB, which is what the
# working Fused52 export has -- with the catalogue's -90 deg root node kept, the O3DE actor was
# built lying on its back (media/o3de_quaternius/play/s03.png, 27 Nov 02:5x).
bpy.ops.object.select_all(action="DESELECT")
arm.select_set(True)
for m in meshes:
    m.select_set(True)
bpy.context.view_layer.objects.active = arm
bpy.ops.object.transform_apply(location=False, rotation=True, scale=True)
print("APPLIED transform: armature world scale now %s, meshes %s"
      % ([round(v, 3) for v in arm.matrix_world.to_scale()],
         [round(v, 3) for v in meshes[0].matrix_world.to_scale()]), flush=True)

rig = B.rig_arrays(arm)
R_NAMES = list(rig["names"])
R_PAR = np.asarray(rig["parents"])
R_HEAD = np.asarray(rig["head"], float)
R_ROT = np.asarray(rig["rot"], float)
J = len(R_NAMES)
R_INDEX = {n: i for i, n in enumerate(R_NAMES)}
KIDS = [[k for k in range(J) if R_PAR[k] == j] for j in range(J)]
print("RIG %d joints, meshes %s" % (J, [(m.name, len(m.data.vertices)) for m in meshes]), flush=True)

missing = [s for s, t in MAP.items() if t not in R_INDEX]
if missing:
    raise SystemExit("target joints missing: %s (have %s)" % (missing, R_NAMES))
if len(MAP) < 20:
    raise SystemExit("only %d joints mapped" % len(MAP))

PAIR = {R_INDEX[t]: index[s] for s, t in MAP.items()}
MAPPED = set(PAIR)

# stature ratio from head joint to the lower ankle on both skeletons
src_h = float(np.median(head[:, index["Head"], 2]
                        - np.minimum(head[:, index["LeftFoot"], 2],
                                     head[:, index["RightFoot"], 2])))
tgt_h = float(R_HEAD[R_INDEX["Head"], 2]
              - min(R_HEAD[R_INDEX["Foot.L"], 2], R_HEAD[R_INDEX["Foot.R"], 2]))
ratio = tgt_h / src_h
print("STATURE take %.3f m (head-ankle), character %.3f m -> ratio %.4f"
      % (src_h, tgt_h, ratio), flush=True)

local_off = np.zeros((J, 3))
for j in range(J):
    p = R_PAR[j]
    if p >= 0:
        local_off[j] = R_ROT[p].T @ (R_HEAD[j] - R_HEAD[p])

ORDER = list(mocap52.topo(R_PAR))
src_root = index["Hips"]
root_offset = (head[:, src_root] - head[0, src_root]) * ratio
ankle_rest = {t: R_HEAD[R_INDEX[t]] for t in FEET}
ankle_src = {t: head[:, index[s]] - head[0, index[s]] for t, s in FEET.items()}

W = np.zeros((F, J, 3, 3))
H = np.zeros((F, J, 3))
for t in range(F):
    for j in ORDER:
        if j in MAPPED:
            s = PAIR[j]
            W[t, j] = (rot[t, s] @ rest[s].T) @ R_ROT[j]
        else:
            p = R_PAR[j]
            # unmapped joints (Root, pole targets, ears, leaf ends) keep their rest relation
            # to the parent and inherit its motion
            W[t, j] = R_ROT[j] if p < 0 else W[t, p] @ (R_ROT[p].T @ R_ROT[j])
    for j in ORDER:
        p = R_PAR[j]
        name = R_NAMES[j]
        if name in FEET:
            H[t, j] = ankle_rest[name] + ratio * ankle_src[name][t]
        elif p < 0:
            H[t, j] = R_HEAD[j] if name != ROOT_TARGET else R_HEAD[j] + root_offset[t]
        elif name == ROOT_TARGET:
            H[t, j] = R_HEAD[j] + root_offset[t]
        else:
            H[t, j] = H[t, p] + W[t, p] @ local_off[j]

# --- 3. the result, measured against the source ----------------------------------------
def ang(a, b):
    a = a / max(np.linalg.norm(a), 1e-9)
    b = b / max(np.linalg.norm(b), 1e-9)
    return math.degrees(math.acos(float(np.clip(a @ b, -1.0, 1.0))))


errs, pelvis, chest = [], [], []
for t in range(0, F, 2):
    for tj, tchild, sj, schild in CHAINS:
        a = H[t, R_INDEX[tchild]] - H[t, R_INDEX[tj]]
        b = head[t, index[schild]] - head[t, index[sj]]
        errs.append(ang(a, b))
    a = H[t, R_INDEX["UpperLeg.L"]] - H[t, R_INDEX["UpperLeg.R"]]
    b = head[t, index["LeftUpLeg"]] - head[t, index["RightUpLeg"]]
    a[2] = b[2] = 0.0
    pelvis.append(ang(a, b))
    a = H[t, R_INDEX["UpperArm.L"]] - H[t, R_INDEX["UpperArm.R"]]
    b = head[t, index["LeftArm"]] - head[t, index["RightArm"]]
    a[2] = b[2] = 0.0
    chest.append(ang(a, b))
metrics = dict(direction_mean_all_deg=round(float(np.mean(errs)), 2),
               direction_max_deg=round(float(np.max(errs)), 2),
               pelvis_axis_deg=[round(float(np.mean(pelvis)), 2), round(float(np.max(pelvis)), 2)],
               chest_axis_deg=[round(float(np.mean(chest)), 2), round(float(np.max(chest)), 2)])
print("TRANSFER mapped %d/%d joints, %d frames, ratio %.4f: limb direction %.2f deg mean / "
      "%.2f max, pelvis %.2f/%.2f, chest %.2f/%.2f"
      % (len(MAPPED), J, F, ratio, metrics["direction_mean_all_deg"],
         metrics["direction_max_deg"], *metrics["pelvis_axis_deg"], *metrics["chest_axis_deg"]),
      flush=True)
if metrics["direction_mean_all_deg"] > 15.0 or metrics["pelvis_axis_deg"][0] > 12.0:
    raise SystemExit("transfer is not credible (see TRANSFER above); nothing written")

result = dict(rot=W, head=H, frames=F, fps=30.0, ratio=ratio, metrics=metrics,
              bvh=os.path.splitext(os.path.basename(BVH))[0])

# `build_mocap52.apply_pose` assumes the armature object's world matrix is the identity, as
# the DEF rig's is. This character's armature carries the catalogue's scale of 100, so that
# function keyed a pose 100x the rest -- measured `POSED Body world (0.214 -15.489 72.210)`
# against a wanted (0.001 -0.155 0.720), and the deformed meshes came out 338 m tall. So the
# pose is keyed here, in world space, through the armature's own world inverse, and the rest
# pose is required to round-trip before any frame is written.

def key_world_pose(arm, rig, result):
    if arm.animation_data:
        arm.animation_data_clear()
    arm.animation_data_create()
    action = bpy.data.actions.new("MOCAP52_" + os.path.splitext(os.path.basename(BVH))[0])
    arm.animation_data.action = action
    inv = rig["matrix_world"].inverted()
    rest = {b.name: b.matrix_local.copy() for b in rig["bones"]}
    names, parents = rig["names"], rig["parents"]
    local = {j: (rest[names[j]] if parents[j] < 0
                 else rest[names[parents[j]]].inverted() @ rest[names[j]]) for j in range(len(names))}
    for pb in arm.pose.bones:
        pb.rotation_mode = "QUATERNION"
    order = mocap52.topo(parents)
    for t in range(result["frames"]):
        pose = {}
        for j in order:
            m = Matrix([[float(v) for v in row] for row in result["rot"][t, j]]).to_4x4()
            m.translation = Vector([float(v) for v in result["head"][t, j]])
            pose[j] = inv @ m
        for j in order:
            p = parents[j]
            basis = (local[j].inverted() @ pose[j] if p < 0
                     else local[j].inverted() @ (pose[p].inverted() @ pose[j]))
            pb = arm.pose.bones[names[j]]
            pb.matrix_basis = basis
            pb.keyframe_insert("location", frame=t + 1)
            pb.keyframe_insert("rotation_quaternion", frame=t + 1)
            pb.keyframe_insert("scale", frame=t + 1)
    try:
        for fc in action.fcurves:
            for kp in fc.keyframe_points:
                kp.interpolation = "LINEAR"
    except Exception:
        for layer in action.layers:
            for strip in layer.strips:
                for bag in strip.channelbags:
                    for fc in bag.fcurves:
                        for kp in fc.keyframe_points:
                            kp.interpolation = "LINEAR"
    scene.frame_start, scene.frame_end = 1, result["frames"]
    scene.render.fps = int(round(result["fps"]))
    return action


# rest round-trip: the keying must reproduce the rig's own rest pose before it is trusted
key_world_pose(arm, rig, dict(rot=np.tile(R_ROT[None], (1, 1, 1, 1)), head=np.tile(R_HEAD[None], (1, 1, 1)),
                              frames=1, fps=30.0, bvh="rest_probe"))
scene.frame_set(1)
bpy.context.view_layer.update()
roundtrip = 0.0
for n in R_NAMES:
    got = arm.matrix_world @ arm.pose.bones[n].matrix
    roundtrip = max(roundtrip, float(np.linalg.norm(np.array(got.translation) - R_HEAD[R_INDEX[n]])))
print("REST-ROUNDTRIP worst joint error %.4f mm" % (roundtrip * 1000.0), flush=True)
if roundtrip > 0.002:
    raise SystemExit("the keying does not reproduce the rest pose; refusing to bake")

action = key_world_pose(arm, rig, result)
scene.frame_set(1)
bpy.context.view_layer.update()
worst = 0.0
for n in R_NAMES:
    got = arm.matrix_world @ arm.pose.bones[n].matrix
    worst = max(worst, float(np.linalg.norm(np.array(got.translation) - H[0, R_INDEX[n]])))
print("POSED frame 1: worst joint error against the transfer %.4f mm" % (worst * 1000.0), flush=True)
if worst > 0.002:
    raise SystemExit("the baked pose does not match the transfer; refusing to export")

# feet, on the floor and in the air, measured on the posed skeleton
lo_z = float(np.min(H[:, R_INDEX["Foot.L"], 2]))
hi_z = float(np.max(np.minimum(H[:, R_INDEX["Foot.L"], 2], H[:, R_INDEX["Foot.R"], 2])))
print("FEET ankle z: lowest %.3f m (rest %.3f), highest planted %.3f m"
      % (lo_z, float(ankle_rest["Foot.L"][2]), hi_z), flush=True)

# --- 4. stills and video, in Blender's frame -------------------------------------------
def deformed_bounds():
    """Where the posed meshes actually are, sampled across the clip."""
    los, his = [], []
    step = max(1, F // 16)
    for f in range(1, F + 1, step):
        scene.frame_set(f)
        bpy.context.view_layer.update()
        dg = bpy.context.evaluated_depsgraph_get()
        for m in meshes:
            ev = m.evaluated_get(dg)
            me = ev.to_mesh()
            pts = np.array([[*(ev.matrix_world @ v.co)] for v in me.vertices])
            ev.to_mesh_clear()
            los.append(pts.min(0))
            his.append(pts.max(0))
    los, his = np.array(los), np.array(his)
    lo, hi = los.min(0), his.max(0)
    print("DEFORMED bounds x %+.3f..%+.3f y %+.3f..%+.3f z %+.3f..%+.3f"
          % (lo[0], hi[0], lo[1], hi[1], lo[2], hi[2]), flush=True)
    return lo, hi


def setup_camera():
    scene = bpy.context.scene
    lo, hi = deformed_bounds()
    # the take travels a little (the performer shuffles), so the frame follows the whole
    # measured path rather than the origin; framing on the origin clipped the figure at one
    # end of the clip
    centre = Vector(((lo[0] + hi[0]) * 0.5, (lo[1] + hi[1]) * 0.5, (lo[2] + hi[2]) * 0.5))
    span = max(float(hi[0] - lo[0]), float(hi[2] - lo[2]), 1.0)
    bpy.ops.mesh.primitive_plane_add(size=max(6.0, span * 6.0), location=(0.0, 0.0, 0.0))
    floor = bpy.context.active_object
    floor.name = "floor"
    floor.data.materials.append(B.material("floor_mat", B.COL["ground"]))
    cam_data = bpy.data.cameras.new("ReviewCam")
    cam_data.type = "ORTHO"
    cam_data.ortho_scale = span * 1.35
    cam = bpy.data.objects.new("ReviewCam", cam_data)
    scene.collection.objects.link(cam)
    direction = Vector((0.55, -1.0, 0.16)).normalized()
    cam.location = centre + direction * (span * 6.0)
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
    r = scene.render
    r.resolution_percentage = 100
    r.image_settings.file_format = "PNG"
    r.image_settings.color_mode = "RGB"
    r.use_stamp = True
    r.use_stamp_note = True
    r.stamp_note_text = NAME
    r.use_stamp_frame = True
    r.use_stamp_date = r.use_stamp_time = r.use_stamp_render_time = False
    r.use_stamp_scene = r.use_stamp_camera = r.use_stamp_filename = False
    r.use_stamp_lens = r.use_stamp_marker = r.use_stamp_memory = False
    r.use_stamp_hostname = False
    r.stamp_font_size = 18
    r.stamp_foreground = (1.0, 1.0, 1.0, 1.0)
    r.stamp_background = (0.0, 0.0, 0.0, 0.6)


if not args.no_render:
    setup_camera()
    scene.render.resolution_x, scene.render.resolution_y = 480, 640
    stills = os.path.join(OUT, "stills")
    os.makedirs(stills, exist_ok=True)
    for f in (1, 160, 320, 480, 640, 800, 960, 1083):
        scene.frame_set(f)
        scene.render.filepath = os.path.join(stills, "still_%04d.png" % f)
        bpy.ops.render.render(write_still=True)
    print("STILLS %s" % stills, flush=True)

# --- 5. export for O3DE ----------------------------------------------------------------
scene = bpy.context.scene
scene.frame_set(1)
bpy.context.view_layer.update()
bpy.ops.object.select_all(action="DESELECT")
arm.select_set(True)
for m in meshes:
    m.select_set(True)
bpy.context.view_layer.objects.active = arm
for other in [a for a in bpy.data.actions if a is not action]:
    other.use_fake_user = False
    bpy.data.actions.remove(other)
action.name = "MOCAP52_fused_motion"
glb = os.path.join(OUT, NAME + ".glb")
bpy.ops.export_scene.gltf(
    filepath=glb, export_format="GLB", use_selection=True, export_apply=False,
    export_yup=True, export_animations=True, export_animation_mode="ACTIONS",
    export_nla_strips=False, export_frame_range=False,
    export_anim_single_armature=True, export_skins=True, export_def_bones=False,
    export_optimize_animation_size=False,
    export_optimize_animation_keep_anim_armature=True,
    export_force_sampling=True, export_morph=False)

report = dict(source_catalog=CATALOG, bvh=BVH,
              bvh_sha256=hashlib.sha256(open(BVH, "rb").read()).hexdigest(),
              glb=glb, glb_bytes=os.path.getsize(glb),
              single_clip_frames=F, fps=30.0, seconds=round(F / 30.0, 3),
              yaw_into_character_deg=round(math.degrees(yaw), 1),
              stature_ratio=round(ratio, 5), metrics=metrics,
              mapped=sorted(MAP.items()), dropped=sorted(DROPS),
              feet_ankle_z=dict(lowest=round(lo_z, 3), highest=round(hi_z, 3),
                                rest=round(float(ankle_rest["Foot.L"][2]), 3)),
              action=action.name)
with open(os.path.join(OUT, "build_report.json"), "w") as fh:
    json.dump(report, fh, indent=1)

# the file itself: one clip, that length, these meshes
import struct
blob = open(glb, "rb").read()
off, Js, = 12, None
while off < len(blob):
    clen, ctype = struct.unpack_from("<II", blob, off)
    if ctype == 0x4E4F534A:
        Js = json.loads(blob[off + 8:off + 8 + clen].decode("utf-8"))
    off += 8 + clen + (-clen % 4)
anims = Js.get("animations", [])
dur = 0.0
for a in anims:
    for s in a["samplers"]:
        acc = Js["accessors"][s["input"]]
        dur = max(dur, float(acc.get("max", [0.0])[0]))
print("GLB %s: %d meshes %s, %d animations (%s), longest %.3f s, %d bytes"
      % (os.path.basename(glb), len(Js.get("meshes", [])),
         [m.get("name") for m in Js.get("meshes", [])], len(anims),
         [a.get("name") for a in anims], dur, len(blob)), flush=True)
report["glb_animations"] = [a.get("name") for a in anims]
report["glb_duration_s"] = round(dur, 3)
report["glb_meshes"] = [m.get("name") for m in Js.get("meshes", [])]
with open(os.path.join(OUT, "build_report.json"), "w") as fh:
    json.dump(report, fh, indent=1)

if len(anims) != 1 or abs(dur - F / 30.0) > 0.05:
    raise SystemExit("the exported GLB is not one %d-frame clip (see GLB line)" % F)
print("WROTE %s in %.1f min" % (OUT, (time.time() - t0) / 60.0), flush=True)
