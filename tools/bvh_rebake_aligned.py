"""Rebake the BVH onto the character in the *BVH-import frame*, so an overlay matches.

    blender -b --factory-startup --python tools/bvh_rebake_aligned.py -- \
        [--bvh PATH] [--out out/mocap52/fbx_review] [--align import|character]

Why this file exists. A fresh Blender import of the BVH (`axis_forward="-Z", axis_up="Y"`)
and the character rig handed over earlier disagree by a half turn: the rig is in the
catalogue's frame (front +Y, `.L` on -X) and the importer's skeleton is the same body
turned 180 deg about Z (front -Y, `.L` on +X). Laid on top of each other that reads as
"mirrored on x and y", because a half turn negates both horizontal axes -- but it is a
rotation, not a reflection, and the audit (`tools/audit_mirror.py`) measures det +1 on
every file.

`--align import` (default) bakes the rig and mesh turned into the importer's frame, so a
fresh BVH import can be dropped on top and coincide without anyone rotating anything.
`--align character` is the catalogue/O3DE convention (front +Y) and is what the earlier
`bvh_to_fbx_blender.py` produced.

The proportions are not touched by either: `mocap52.transfer` aims each of the character's
bones along the source's direction and poses the character's own skeleton, so limb lengths
are the character's, not Mixamo's. The stature ratio (0.988 here) only scales the root's
travel. The run prints the length ratios that produce the "taller and wider" look.

The check at the end imports the *exported FBX* and a fresh BVH side by side and fits a
rotation between them, frame by frame: an aligned pair fits ~0 deg, a half-turned pair fits
180 deg. That is the claim being tested, not an impression of a render.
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


def opt(flag, default):
    return argv[argv.index(flag) + 1] if flag in argv else default


BVH = opt("--bvh", B.BVH)
OUT = opt("--out", "out/mocap52/fbx_review")
ALIGN = opt("--align", "import")
BLEND = os.path.join(OUT, "block_character_baked_aligned.blend")
FBX = os.path.join(OUT, "block_character_baked_aligned.fbx")
STILLS = [1, 30, 60, 90, 104]

B.clean_scene()
scene = bpy.context.scene
scene.render.fps, scene.render.fps_base = 30, 1.0

take = mocap52.read_bvh(BVH)
arm, mesh = B.load_rig(B.CATALOG)
mesh.hide_render = False
mesh.hide_viewport = False
rig = B.rig_arrays(arm)

result = mocap52.transfer(take, rig, roll=1.0, verbose=True)
result["bvh"] = BVH
action = B.apply_pose(arm, rig, result)
scene.frame_start, scene.frame_end = 1, result["frames"]
scene.render.fps = 30
print("BAKED action=%s frames 1..%d  %d joints  mesh %s (%d verts)"
      % (action.name, result["frames"], len(rig["names"]), mesh.name,
         len(mesh.data.vertices)), flush=True)

# --- 2) why the character looks bigger: its own proportions ---------------------------
src_names, src_parents = take["names"], take["parents"]
src_child = {j: [k for k in range(len(src_parents)) if src_parents[k] == j] for j in
             range(len(src_parents))}


def src_len(j):
    kids = src_child[j]
    return float(np.linalg.norm(take["offsets"][kids[0]])) if kids else 0.0


# a bone's length is its head to its *first child's* head -- measuring to its parent
# instead reports the joint's offset, which is what the first version of this table did
# (and made the thigh look 0.10 m long)
rig_kids = {j: [k for k in range(len(rig["parents"])) if rig["parents"][k] == j]
            for j in range(len(rig["names"]))}
rig_len = {}
for j, name in enumerate(rig["names"]):
    kids = rig_kids[j]
    if kids:
        rig_len[name] = float(np.linalg.norm(rig["head"][kids[0]] - rig["head"][j]))

print("\nPROPORTIONS  the rig's bone lengths over the source's, same joints")
rows = []
for name in ("DEF-thigh.L", "DEF-shin.L", "DEF-foot.L", "DEF-upper_arm.L", "DEF-forearm.L",
             "DEF-hand.L", "DEF-spine.001", "DEF-spine.002", "DEF-neck"):
    s = src_len(src_names.index(mocap52.TARGET_TO_SOURCE[name]))
    if s > 1e-6 and name in rig_len:
        rows.append((name, s, rig_len[name], rig_len[name] / s))
        print("  %-16s source %.3f m  rig %.3f m  ratio %.3f"
              % (name, s, rig_len[name], rig_len[name] / s), flush=True)


def span(names):
    i, k = (rig["names"].index(n) for n in names)
    return float(np.linalg.norm(rig["head"][i] - rig["head"][k]))


rot_s, head_s, tail_s = mocap52.fk(take)
rot_w, head_w, tail_w = mocap52.to_world(rot_s, head_s, tail_s)
s_shoulder = float(np.linalg.norm(head_w[0, src_names.index("LeftArm")]
                                 - head_w[0, src_names.index("RightArm")]))
s_hip = float(np.linalg.norm(head_w[0, src_names.index("LeftUpLeg")]
                             - head_w[0, src_names.index("RightUpLeg")]))
s_height = float(head_w[0, src_names.index("Head"), 2]
                 - min(head_w[0, src_names.index("LeftFoot"), 2],
                       head_w[0, src_names.index("RightFoot"), 2]))
r_height = float(rig["head"][rig["names"].index("DEF-head"), 2]
                 - min(rig["head"][rig["names"].index("DEF-foot.L"), 2],
                       rig["head"][rig["names"].index("DEF-foot.R"), 2]))
print("  %-16s source %.3f m  rig %.3f m  ratio %.3f"
      % ("shoulder width", s_shoulder, span(("DEF-upper_arm.L", "DEF-upper_arm.R")),
         span(("DEF-upper_arm.L", "DEF-upper_arm.R")) / s_shoulder))
print("  %-16s source %.3f m  rig %.3f m  ratio %.3f"
      % ("hip width", s_hip, span(("DEF-thigh.L", "DEF-thigh.R")),
         span(("DEF-thigh.L", "DEF-thigh.R")) / s_hip))
print("  %-16s source %.3f m  rig %.3f m  ratio %.3f  (root travel scaled by this)"
      % ("head-to-ankle", s_height, r_height, result["ratio"]), flush=True)

# --- 1) put the bake in the importer's frame -----------------------------------------
if ALIGN == "import":
    rz = Matrix.Rotation(math.pi, 4, "Z")
    arm.matrix_world = rz @ arm.matrix_world
    bpy.context.view_layer.update()
    bpy.ops.object.select_all(action="DESELECT")
    arm.select_set(True)
    mesh.select_set(True)
    bpy.context.view_layer.objects.active = arm
    bpy.ops.object.transform_apply(location=False, rotation=True, scale=False)
    print("ALIGNED to the Blender BVH import frame: rig+mesh turned 180 deg about Z "
          "(det of the applied matrix %+.4f) -- same rotation, not a reflection"
          % rz.to_3x3().determinant(), flush=True)
elif ALIGN == "character":
    print("ALIGNED to the catalogue frame (front +Y), unchanged", flush=True)
else:
    raise SystemExit("--align must be import or character")

# --- scene furniture ------------------------------------------------------------------
os.makedirs(OUT, exist_ok=True)
bpy.ops.mesh.primitive_plane_add(size=6.0, location=(0.0, 0.0, 0.0))
floor = bpy.context.active_object
floor.name = "floor"
floor.data.materials.append(B.material("floor_mat", B.COL["ground"]))

target = Vector((0.0, 0.0, 0.80))
cam_data = bpy.data.cameras.new("TakeCam")
cam_data.lens = 55.0
cam = bpy.data.objects.new("TakeCam", cam_data)
scene.collection.objects.link(cam)
# the character's front decides where the camera goes, not a constant
front = -1.0 if ALIGN == "import" else 1.0
cam.location = Vector((0.85 * front, 3.15 * front, 1.20))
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
scene.render.resolution_x, scene.render.resolution_y = 640, 800
scene.render.image_settings.file_format = "PNG"

bpy.ops.object.select_all(action="DESELECT")
arm.select_set(True)
mesh.select_set(True)
bpy.context.view_layer.objects.active = arm
bpy.ops.export_scene.fbx(
    filepath=os.path.abspath(FBX), use_selection=True,
    object_types={"ARMATURE", "MESH"}, apply_scale_options="FBX_SCALE_ALL",
    axis_forward="-Z", axis_up="Y", bake_anim=True, bake_anim_use_all_actions=False,
    bake_anim_use_nla_strips=False, bake_anim_force_startend_keying=True,
    add_leaf_bones=False, use_mesh_modifiers=False, mesh_smooth_type="FACE",
    path_mode="AUTO", embed_textures=False)
print("EXPORTED %s (%d bytes)" % (os.path.abspath(FBX), os.path.getsize(FBX)), flush=True)

os.makedirs(os.path.join(OUT, "stills"), exist_ok=True)
for frame in STILLS:
    scene.frame_set(frame)
    scene.render.filepath = os.path.join(OUT, "stills", "f_%03d.png" % frame)
    bpy.ops.render.render(write_still=True)
scene.frame_set(1)

# --- the reference skeleton, in the scene, so the overlay can be checked by eye --------
bool_before = set(bpy.data.objects)
bpy.ops.import_anim.bvh(filepath=BVH, use_fps_scale=False, rotate_mode="NATIVE",
                        axis_forward="-Z", axis_up="Y")
ref = next(o for o in bpy.data.objects if o not in bool_before and o.type == "ARMATURE")
ref.name = "BVH_reference"
ref.hide_viewport = True
ref.hide_render = True
for child in ref.children:
    child.hide_viewport = True
print("REFERENCE BVH in the file as %r, hidden (tick it in the outliner to overlay)"
      % ref.name, flush=True)

bpy.ops.wm.save_as_mainfile(filepath=os.path.abspath(BLEND))
print("BLEND %s (%d bytes)" % (os.path.abspath(BLEND), os.path.getsize(BLEND)), flush=True)

# ... and the two angles the eye checks first: wrist and elbow, rig against source.
# Proportions move positions but not these, so a bend that disagrees is a pose error.
def posed_dir(armature, name):
    pb = armature.pose.bones.get(name)
    if pb is None:
        return None
    mw = armature.matrix_world
    return np.array(mw @ pb.tail) - np.array(mw @ pb.head)


def bend(u, v):
    if u is None or v is None:
        return float("nan")
    return math.degrees(math.acos(max(-1.0, min(1.0,
                                            (u / np.linalg.norm(u)) @ (v / np.linalg.norm(v))))))


report = dict(bvh=os.path.abspath(BVH), blend=os.path.abspath(BLEND), fbx=os.path.abspath(FBX),
              align=ALIGN,
              rig_joints=len(rig["names"]), mesh_verts=len(mesh.data.vertices),
              frames=result["frames"], fps=30, action=action.name,
              stature_ratio=result["ratio"],
              length_ratios={n: r for n, _, _, r in rows},
              shoulder_width_ratio=span(("DEF-upper_arm.L", "DEF-upper_arm.R")) / s_shoulder,
              hip_width_ratio=span(("DEF-thigh.L", "DEF-thigh.R")) / s_hip)

# --- check: fit a rotation between the exported FBX and a fresh BVH import ------------
B.clean_scene()
scene = bpy.context.scene
scene.render.fps, scene.render.fps_base = 30, 1.0
bpy.ops.import_scene.fbx(filepath=os.path.abspath(FBX))
fbx_arm = next(o for o in bpy.data.objects if o.type == "ARMATURE")
bpy.ops.import_anim.bvh(filepath=BVH, use_fps_scale=False, rotate_mode="NATIVE",
                        axis_forward="-Z", axis_up="Y")
ref_arm = next(o for o in bpy.data.objects if o.type == "ARMATURE" and o is not fbx_arm)
pairs = [(n, mocap52.TARGET_TO_SOURCE[n]) for n in rig["names"] if n in
         mocap52.TARGET_TO_SOURCE]


def sample(armature, frame, names):
    scene.frame_set(frame)
    mw = armature.matrix_world.copy()
    out = {}
    for n in names:
        pb = armature.pose.bones.get(n)
        if pb is not None:
            out[n] = np.array(mw @ pb.head)
    return out


print("\nOVERLAY FIT  exported FBX vs a fresh BVH import, hips-aligned, per frame")
angles, scales, resid = [], [], []
for frame in (1, 30, 60, 90, 104):
    a = sample(fbx_arm, frame, [n for n, _ in pairs])
    b = sample(ref_arm, frame, [s for _, s in pairs])
    p = np.array([a[n] for n, _ in pairs])
    q = np.array([b[s] for _, s in pairs])
    p = p - p[0]
    q = q - q[0]
    h = q.T @ p
    u, sv, vt = np.linalg.svd(h)
    d = np.sign(np.linalg.det(vt.T @ u.T))
    r = vt.T @ np.diag([1.0, 1.0, d]) @ u.T
    scale = float(sv.sum() / max((q ** 2).sum(), 1e-9))
    fitted = (r @ q.T).T * math.sqrt(scale)
    ang = math.degrees(math.acos(max(-1.0, min(1.0, (np.trace(r) - 1.0) / 2.0))))
    err = float(np.sqrt(((fitted - p) ** 2).sum(1).mean()))
    angles.append(ang)
    scales.append(math.sqrt(scale))
    resid.append(err)
    print("  frame %3d: fitted rotation %.1f deg  scale %.3f  residual %.3f m"
          % (frame, ang, math.sqrt(scale), err), flush=True)
print("  => rotation between the bake and the import: %.1f deg mean (0 = same frame, "
      "180 = half turn)" % float(np.mean(angles)), flush=True)

# directions are the honest comparison: positions differ with proportions, directions do
# not move when the two skeletons are in the same frame and playing the same take
dirs = []
limb = [n for n in ("DEF-thigh.L", "DEF-thigh.R", "DEF-shin.L", "DEF-shin.R",
                    "DEF-upper_arm.L", "DEF-upper_arm.R", "DEF-forearm.L", "DEF-forearm.R",
                    "DEF-spine.002", "DEF-neck", "DEF-head")]
for frame in (1, 30, 60, 90, 104):
    errs = []
    for n in limb:
        s = mocap52.TARGET_TO_SOURCE[n]
        scene.frame_set(frame)
        pa = fbx_arm.pose.bones.get(n)
        pb = ref_arm.pose.bones.get(s)
        if pa is None or pb is None:
            continue
        da = np.array(fbx_arm.matrix_world @ pa.tail) - np.array(fbx_arm.matrix_world @ pa.head)
        db = np.array(ref_arm.matrix_world @ pb.tail) - np.array(ref_arm.matrix_world @ pb.head)
        c = float(np.clip((da / np.linalg.norm(da)) @ (db / np.linalg.norm(db)), -1.0, 1.0))
        errs.append(math.degrees(math.acos(c)))
    dirs.append(float(np.mean(errs)))
    print("  frame %3d: %d limb bones differ by %.1f deg mean, %.1f max"
          % (frame, len(errs), float(np.mean(errs)), float(np.max(errs))), flush=True)
print("  => bone directions agree to %.1f deg: same performance, same frame; what is left "
      "is the character's own proportions" % float(np.mean(dirs)), flush=True)

# the bends the eye checks first -- wrist, elbow, neck -- rig against the same source.
# Proportions move joint positions but never these angles, so a bend that disagrees is a
# pose error rather than a size difference.
FINGERS = {"LeftHand": ("LeftHandIndex1", "LeftHandMiddle1", "LeftHandRing1",
                        "LeftHandPinky1", "LeftHandThumb1"),
           "RightHand": ("RightHandIndex1", "RightHandMiddle1", "RightHandRing1",
                         "RightHandPinky1", "RightHandThumb1")}
print("\nCHAIN ANGLES  exported FBX vs a fresh BVH import, same frames")
chain = dict(wrist_deg=[], elbow_deg=[], neck_head_deg=[])
for frame in (1, 30, 60, 90, 104):
    scene.frame_set(frame)
    wrists, elbows = [], []
    for side, src_hand, src_fore, src_arm in (
            ("L", "LeftHand", "LeftForeArm", "LeftArm"),
            ("R", "RightHand", "RightForeArm", "RightArm")):
        tgt_hand, tgt_fore, tgt_arm = ("DEF-hand." + side, "DEF-forearm." + side,
                                       "DEF-upper_arm." + side)
        hand_rig = posed_dir(fbx_arm, tgt_hand)
        fore_rig = posed_dir(fbx_arm, tgt_fore)
        # the source's palm comes from the imported skeleton's own finger roots: the
        # imported hand bone itself points at the thumb, 51.6 deg off the palm
        h = np.array(ref_arm.matrix_world @ ref_arm.pose.bones[src_hand].head)
        palm = np.mean([np.array(ref_arm.matrix_world @ ref_arm.pose.bones[f].head)
                        for f in FINGERS[src_hand]], axis=0) - h
        wrists.append(abs(bend(hand_rig, fore_rig) - bend(palm, posed_dir(ref_arm, src_fore))))
        elbows.append(abs(bend(fore_rig, posed_dir(fbx_arm, tgt_arm))
                           - bend(posed_dir(ref_arm, src_fore), posed_dir(ref_arm, src_arm))))
    neck = abs(bend(posed_dir(fbx_arm, "DEF-head"), posed_dir(fbx_arm, "DEF-neck"))
               - bend(posed_dir(ref_arm, "Head"), posed_dir(ref_arm, "Neck")))
    chain["wrist_deg"].append(float(np.mean(wrists)))
    chain["elbow_deg"].append(float(np.mean(elbows)))
    chain["neck_head_deg"].append(float(neck))
    print("  frame %3d: wrist %.1f deg, elbow %.1f deg, neck-head %.1f deg from the source"
          % (frame, np.mean(wrists), np.mean(elbows), neck), flush=True)
report["chain_deg"] = {k: float(np.mean(v)) for k, v in chain.items()}

report["overlay_fit"] = dict(rotation_deg_mean=float(np.mean(angles)),
                             scale_mean=float(np.mean(scales)),
                             residual_m_mean=float(np.mean(resid)),
                             direction_deg_mean=float(np.mean(dirs)),
                             frames=list((1, 30, 60, 90, 104)))
with open(os.path.join(OUT, "report.json"), "w") as fh:
    json.dump(report, fh, indent=1)
print("DONE", flush=True)
