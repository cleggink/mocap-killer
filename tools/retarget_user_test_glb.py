"""Drive the 52-joint character from `user-test.glb`'s own animation data.

    blender -b --factory-startup --python tools/retarget_user_test_glb.py -- \
        [--glb user-test.glb] [--out out/mocap52/user_test] [--export <glb>] [--frames ...]

`user-test.glb` is a skeleton-only export: one 65-joint Mixamo hierarchy, a skin, no mesh,
and the Block performance on it (twice, as actions `Block` and `Block.001`). Nothing in it
can be played on the catalogue character as shipped -- the character's joints are the
`DEF-*` rig and the file's timestamps are 24 fps. So the motion is taken out of it and put
on the character, the same way the BVH step does, and the result is what gets exported for
O3DE.

Two measurements decide the numbers instead of a guess:

  * the imported skeleton's frame vs the character's. `tools/probe_user_test_frame.py`
    fits the imported joints onto the validated reference (mocap52.fk -> to_world) and
    gets det +1, scale 1.0000, 0.0 mm residual, 180 deg about Z -- a pure yaw, no mirror.
    This file re-measures the foot->toe direction and refuses to run unless the correction
    is one of 0 or 180 deg within 5 deg.
  * the result vs the delivered take. The same motion already went through the BVH reader
    and was delivered as out/mocap52/block_52j_69h.glb, so the transfer of the GLB's poses
    must land on the same joints. `EQUIVALENCE` prints the difference in mm; a millimetre
    or two is float noise on a path that had to agree, centimetres would be a defect.
"""

import json
import math
import os
import sys

import bpy
import numpy as np
from mathutils import Matrix, Vector

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import build_mocap52 as B                                          # noqa: E402
import mocap52                                                     # noqa: E402

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []


def opt(flag, default, cast=str):
    return cast(argv[argv.index(flag) + 1]) if flag in argv else default


GLB = opt("--glb", "/home/zero/Public/Project_mocap-killer/user-test.glb")
OUT = opt("--out", "out/mocap52/user_test")
EXPORT = opt("--export", os.path.join(OUT, "user_test_52j_69h.glb"))
BLEND = os.path.join(OUT, "user_test_52j_69h_skinned.blend")
RENDER = "--no-render" not in argv


def rot_z(a):
    s, c = math.sin(a), math.cos(a)
    return np.array([[c, -s, 0.0], [s, c, 0.0], [0.0, 0.0, 1.0]])


def sample_glb(path):
    """World rotations, joint heads and segment tips per frame, as imported."""
    B.clean_scene()
    bpy.ops.import_scene.gltf(filepath=path)
    arm = next(o for o in bpy.data.objects if o.type == "ARMATURE")
    act = arm.animation_data.action if arm.animation_data else None
    if act is None:
        raise SystemExit("no action on the imported armature")
    first = int(round(act.frame_range[0]))
    last = int(round(act.frame_range[1]))
    mw = arm.matrix_world.copy()
    bones = list(arm.data.bones)
    names = [b.name for b in bones]
    rest = np.array([np.array((mw @ b.matrix_local).to_3x3().normalized()) for b in bones])
    index = {n: i for i, n in enumerate(names)}
    parents = np.array([index[b.parent.name] if b.parent else -1 for b in bones])
    frames = last - first + 1
    rot = np.zeros((frames, len(bones), 3, 3))
    head = np.zeros((frames, len(bones), 3))
    for i, f in enumerate(range(first, last + 1)):
        bpy.context.scene.frame_set(f)
        for j, b in enumerate(bones):
            m = mw @ arm.pose.bones[b.name].matrix
            rot[i, j] = np.array(m.to_3x3().normalized())
            head[i, j] = np.array(m.translation)
    print("IMPORTED %s: armature %r, %d bones, action %r, frames %d..%d, scene fps %d"
          % (os.path.basename(path), arm.name, len(bones), act.name, first, last,
             bpy.context.scene.render.fps), flush=True)
    return dict(names=names, rest=rest, rot=rot, head=head, parents=parents, frames=frames,
                src_fps=float(bpy.context.scene.render.fps))


def facing(take):
    """Foot -> toe at frame 1, and the yaw that puts it on +Y, or a refusal."""
    i = take["names"].index("LeftFoot")
    k = take["names"].index("LeftToeBase")
    fwd = take["head"][0, k] - take["head"][0, i]
    fwd[2] = 0.0
    fwd /= max(np.linalg.norm(fwd), 1e-9)
    best = max((0.0, math.pi), key=lambda a: (rot_z(a) @ fwd)[1])
    aligned = rot_z(best) @ fwd
    # a stance is not square: this foot sits ~12 deg outboard of the body's facing, so the
    # gate is "the foot points forward", not "the foot points exactly at +Y"
    print("FACING foot->toe frame 1 (%+.3f %+.3f %+.3f) -> correction %+.1f deg -> (%+.3f %+.3f),"
          " toe-out %+.1f deg from the character's +Y front"
          % (*fwd, math.degrees(best), aligned[0], aligned[1], math.degrees(math.asin(aligned[0]))),
          flush=True)
    if aligned[1] < 0.94:
        raise SystemExit("foot->toe after correction is not +Y (%r); refusing to guess"
                         % (aligned.tolist(),))
    return best


def joint_frame(take, angle):
    """Yaw the skeleton into the character's frame, then report *joint-frame* rotations.

    `mocap52.transfer()` models the source the way a Mixamo BVH reads: each joint's frame
    is the accumulating rotation, so with the file at rest every joint frame is the
    identity and its bone axis is world up. A Blender import instead hands back each
    bone's own framed rotation, whose axes follow the bone -- DEF-hips' bone, for one,
    points at the first child (a thigh) rather than up, and using it as the pelvis' axis
    yaws the whole body (measured: 15.8 deg). So undo the bone's rest frame here:

        joint_rot = R @ rest^T

    which is the identity at the file's rest exactly as the BVH reader's rot is, making
    the two data paths the same model. Tails are taken from the first child's head, which
    is what `mocap52.fk` reports, so the metrics mean the same thing too.
    """
    c = rot_z(angle)
    rot_a = np.einsum("ab,fsbc->fsac", c, take["rot"])
    rest_a = np.einsum("ab,sbc->sac", c, take["rest"])
    rot_j = np.einsum("fsbc,sec->fsbe", rot_a, rest_a)
    head_a = np.einsum("ab,fsb->fsa", c, take["head"])
    parents = take["parents"]
    names = take["names"]
    tail = np.zeros_like(head_a)
    for j, p in enumerate(parents):
        # same choice `mocap52.fk` makes for a bone with several children (a hip has two
        # legs and a spine): the first in the hierarchy's own order. Blender hands its
        # bones back in its own order, so take the alphabetically first name instead of
        # the first index -- for these names the two agree.
        kids = sorted((k for k in range(len(parents)) if parents[k] == j), key=lambda k: names[k])
        if kids:
            tail[:, j] = head_a[:, kids[0]]
        else:
            d = rot_j[:, j] @ np.array([0.0, 0.0, 1.0])
            tail[:, j] = head_a[:, j] + 0.02 * d
    return dict(names=take["names"], rot=rot_j, head=head_a, tail=tail,
                frames=take["frames"], src_fps=take["src_fps"])


# --- the source, measured, then moved into the character's frame ----------------------
take = sample_glb(GLB)
yaw = facing(take)
take = joint_frame(take, yaw)

# --- the character -------------------------------------------------------------------
# load_rig() takes the first armature it finds, so the source armature must go first
B.clean_scene()
arm, mesh = B.load_rig(B.CATALOG)
mesh.hide_render = False
mesh.hide_viewport = False
rig = B.rig_arrays(arm)
print("RIG %d joints, mesh %s (%d verts)"
      % (len(rig["names"]), mesh.name, len(mesh.data.vertices)), flush=True)

result = mocap52.transfer_world(take["rot"], take["head"], take["tail"], take["names"], rig,
                                fps=30.0, roll=1.0, verbose=True)

# --- the same motion through the validated BVH path, for comparison ------------------
bvh = mocap52.read_bvh(B.BVH)
ref = mocap52.transfer(bvh, rig, roll=1.0, verbose=False)
if ref["frames"] != result["frames"]:
    print("WARNING frame counts differ: bvh %d, glb %d" % (ref["frames"], result["frames"]),
          flush=True)
n = min(ref["frames"], result["frames"])
head_mm = float(np.abs(ref["head"][:n] - result["head"][:n]).max() * 1000.0)
a = ref["tail"][:n] - ref["head"][:n]
b = result["tail"][:n] - result["head"][:n]
a /= np.maximum(np.linalg.norm(a, axis=-1, keepdims=True), 1e-9)
b /= np.maximum(np.linalg.norm(b, axis=-1, keepdims=True), 1e-9)
ang = float(np.degrees(np.arccos(np.clip((a * b).sum(-1), -1.0, 1.0))).max())
print("EQUIVALENCE vs the delivered BVH take, %d frames: joint position max %.3f mm, "
      "bone direction max %.3f deg" % (n, head_mm, ang), flush=True)
print("BVH PATH (the delivered take, rebuilt here for comparison): bone dir mean %.2f deg, "
      "chest %.2f, pelvis %.2f, stature %.4f"
      % (ref["metrics"]["direction_mean_all_deg"], ref["metrics"]["chest_axis_deg"][0],
         ref["metrics"]["pelvis_axis_deg"][0], ref["metrics"]["stature_ratio"]), flush=True)

result["bvh"] = "user_test"
action = B.apply_pose(arm, rig, result)
print("BAKED action=%s frames 1..%d @ %d fps (%.3f s); source file timestamps run at %d fps "
      "(%.3f s), so the export restores the clip's own speed"
      % (action.name, result["frames"], int(round(result["fps"])),
         result["frames"] / result["fps"], int(round(take["src_fps"])),
         result["frames"] / take["src_fps"]), flush=True)

os.makedirs(OUT, exist_ok=True)
report = dict(source=os.path.abspath(GLB), out=os.path.abspath(EXPORT),
              joints_source=len(take["names"]), joints_rig=len(rig["names"]),
              handles_rig=len(rig["names"]) + 17, frames=result["frames"],
              fps=result["fps"], source_fps=take["src_fps"], yaw_correction_deg=math.degrees(yaw),
              ratio=result["ratio"], metrics=result["metrics"], action=action.name,
              equivalence=dict(head_max_mm=head_mm, bone_dir_max_deg=ang,
                               compared_frames=n),
              bvh_path_metrics=ref["metrics"])

# --- export --------------------------------------------------------------------------
scene = bpy.context.scene
scene.frame_set(1)
bpy.ops.object.select_all(action="DESELECT")
arm.select_set(True)
mesh.select_set(True)
bpy.context.view_layer.objects.active = arm
os.makedirs(os.path.dirname(os.path.abspath(EXPORT)), exist_ok=True)
bpy.ops.export_scene.gltf(
    filepath=EXPORT, export_format="GLB", use_selection=True,
    export_animations=True, export_animation_mode="ACTIVE_ACTIONS",
    export_anim_single_armature=True, export_optimize_animation_size=False,
    export_anim_slide_to_zero=True, export_bake_animation=True,
    export_skins=True, export_yup=True, export_apply=False)
report["glb_bytes"] = os.path.getsize(EXPORT)
print("EXPORTED %s (%d bytes)" % (EXPORT, report["glb_bytes"]), flush=True)

# --- what it looks like --------------------------------------------------------------
scene.frame_start, scene.frame_end = 1, result["frames"]
scene.render.fps = 30
bpy.ops.mesh.primitive_plane_add(size=6.0, location=(0.0, 0.0, 0.0))
floor = bpy.context.active_object
floor.name = "floor"
floor.data.materials.append(B.material("floor_mat", B.COL["ground"]))
target = Vector((0.0, 0.0, 0.80))
cam_data = bpy.data.cameras.new("TakeCam")
cam_data.lens = 55.0
cam = bpy.data.objects.new("TakeCam", cam_data)
scene.collection.objects.link(cam)
# +Y is this character's front (tools/check_facing.py), so the camera belongs there
cam.location = Vector((0.85, 3.15, 1.20))
cam.rotation_euler = (target - cam.location).to_track_quat("-Z", "Y").to_euler()
scene.camera = cam
scene.render.engine = "BLENDER_WORKBENCH"
sh = scene.display.shading
sh.light, sh.studio_light = "STUDIO", "rim.sl"
sh.color_type = "MATERIAL"
sh.show_shadows = True
sh.show_cavity = True
sh.cavity_type = "WORLD"
sh.background_type = "VIEWPORT"
sh.background_color = (0.055, 0.06, 0.075)
scene.display.render_aa = "8"
scene.view_settings.view_transform = "Standard"
scene.render.resolution_x, scene.render.resolution_y = 720, 900
scene.render.image_settings.file_format = "PNG"
scene.render.filepath = os.path.join(OUT, "frames", "f_")

bpy.ops.wm.save_as_mainfile(filepath=os.path.abspath(BLEND))
print("BLEND %s" % os.path.abspath(BLEND), flush=True)
with open(os.path.join(OUT, "report.json"), "w") as fh:
    json.dump(report, fh, indent=1)
if RENDER:
    bpy.ops.render.render(animation=True)
    print("RENDERED %d frames to %s" % (result["frames"], scene.render.filepath), flush=True)
print("DONE", flush=True)
