"""Build the 52-joint rig from the catalog motion, prove it frame by frame, export it.

The previous build drove the catalog rig with a swing-only transfer: the limbs followed
the source but the vertical bones (pelvis, spine, neck, head) kept their bind roll, so
the trunk read as turned round while the limbs read as on backwards. This build copies
the source's full world rotation per joint (see mocap52.py) and then *shows* the result:
a contact sheet with the source skeleton on the left and the new rig on the right, same
camera, same XYZ compass, one cell per frame.

    blender -b --factory-startup --python tools/build_mocap52.py -- \
        --bvh .../Block.bvh --out out/mocap52 [--frames 1,26,52 | --all] [--export GLB]

Every frame is rendered from the same orthographic camera, so a bone pointing the wrong
way cannot hide. Nothing is written into the O3DE project unless `--export` names a path
there.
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
import mocap52  # noqa: E402

CATALOG = "/home/zero/O3DE/Projects/Test/Assets/Characters/Base Character/catalog_rig.glb"
BVH = "/home/zero/Public/asset-catalog/Motion/Combat_Vol2/Mixamo/Block.bvh"
# the catalog rig's hand/bone tips that are also draggable handles: 13 leaves + the four
# trunk bones whose roll the transfer has to get right (52 + 17 = 69 handles).
TRUNK_HANDLES = ("DEF-hips", "DEF-spine.001", "DEF-spine.002", "DEF-spine.003")

# the camera looks from +Y (the character's front), so world +X lands on screen left:
# the source sits at +X to read on the left, the driven rig at -X on the right.
SRC_X, TGT_X = 0.74, -0.74
COL = {
    "src_bone": (0.78, 0.46, 0.12, 1.0), "src_joint": (1.00, 0.78, 0.28, 1.0),
    "src_tip": (1.00, 0.42, 0.06, 1.0),
    "tgt_bone": (0.08, 0.46, 0.60, 1.0), "tgt_joint": (0.42, 0.92, 1.00, 1.0),
    "tgt_handle": (1.00, 1.00, 1.00, 1.0),
    "ground": (0.16, 0.18, 0.21, 1.0),
    "x": (0.90, 0.18, 0.18, 1.0), "y": (0.20, 0.80, 0.30, 1.0), "z": (0.22, 0.42, 0.95, 1.0),
}


def args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    out = {"bvh": BVH, "catalog": CATALOG, "out": "out/mocap52", "frames": None,
           "export": None, "cell": (520, 500), "text": True, "cam": None, "only": None}
    if "--bvh" in argv:
        out["bvh"] = argv[argv.index("--bvh") + 1]
    if "--out" in argv:
        out["out"] = argv[argv.index("--out") + 1]
    if "--export" in argv:
        out["export"] = argv[argv.index("--export") + 1]
    if "--frames" in argv:
        out["frames"] = [int(v) for v in argv[argv.index("--frames") + 1].split(",")]
    if "--cam" in argv:
        out["cam"] = tuple(float(v) for v in argv[argv.index("--cam") + 1].split(","))
    if "--cell" in argv:
        out["cell"] = tuple(int(v) for v in argv[argv.index("--cell") + 1].split(","))
    if "--only" in argv:
        out["only"] = argv[argv.index("--only") + 1]
    return out


def clean_scene():
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)


def material(name, rgba):
    mat = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    mat.diffuse_color = rgba
    mat.use_nodes = False
    return mat


def load_rig(catalog):
    """Import the catalog character and reduce its 53 joints to the 52 anatomical ones."""
    bpy.ops.import_scene.gltf(filepath=catalog)
    arm = next(o for o in bpy.data.objects if o.type == "ARMATURE")
    mesh = next(o for o in bpy.data.objects if o.type == "MESH" and o.parent is arm)
    for obj in list(bpy.data.objects):
        if obj not in (arm, mesh):
            bpy.data.objects.remove(obj, do_unlink=True)
    arm.name = "Mocap52Rig"

    # The catalogue rig is authored in 1/100 units under a 100x object scale, and its
    # swapped-axis rotation lives on the object too. Blender's viewport does not care, but
    # the glTF exporter writes raw F-curves: keyframes authored in metres against rest bones
    # in 1/100 units export as a ~100x disagreement between each joint's animation and its
    # bind, which is exactly the crumple O3DE showed. Bake the object transform into the
    # data first so every number written to the file (rest and animated) is in metres.
    bpy.ops.object.select_all(action="DESELECT")
    for obj in (arm, mesh):
        obj.select_set(True)
    bpy.context.view_layer.objects.active = arm
    bpy.ops.object.transform_apply(location=False, rotation=True, scale=True)
    print("NORMALISED rig scale %s, mesh scale %s, hips bone %.4f m, mesh height %.3f m"
          % (tuple(round(v, 3) for v in arm.matrix_world.to_scale()),
             tuple(round(v, 3) for v in mesh.matrix_world.to_scale()),
             arm.data.bones["DEF-hips"].length,
             max((mesh.matrix_world @ v.co).z for v in mesh.data.vertices)
             - min((mesh.matrix_world @ v.co).z for v in mesh.data.vertices)), flush=True)

    bpy.context.view_layer.objects.active = arm
    bpy.ops.object.mode_set(mode="EDIT")
    root = arm.data.edit_bones.get("root")
    if root is not None:
        hips = arm.data.edit_bones["DEF-hips"]
        hips.parent = None
        hips.use_connect = False
        for child in arm.data.edit_bones:
            if child.parent is root:
                child.parent = None
        arm.data.edit_bones.remove(root)
    bpy.ops.object.mode_set(mode="OBJECT")
    if len(arm.data.bones) != 52:
        raise SystemExit("expected 52 joints, rig has %d" % len(arm.data.bones))
    group = mesh.vertex_groups.get("root")
    if group is not None:
        mesh.vertex_groups.remove(group)
    return arm, mesh


def rig_arrays(arm):
    """Rest joint positions and rest world rotations, in world metres."""
    mw = arm.matrix_world.copy()
    rot = mw.to_quaternion().to_matrix()
    names, parents = [], []
    index = {b.name: i for i, b in enumerate(arm.data.bones)}
    ordered = list(arm.data.bones)
    for b in ordered:
        names.append(b.name)
        parents.append(index[b.parent.name] if b.parent else -1)
    head = np.array([(np.array(mw) @ np.array(b.head_local.to_4d()))[:3] for b in ordered])
    rest = np.array([np.array(rot) @ np.array(b.matrix_local.to_3x3().normalized())
                     for b in ordered])
    return dict(names=names, parents=parents, head=head, rot=rest, bones=ordered,
                matrix_world=mw, rot_world=np.array(rot))


def apply_pose(arm, rig, result):
    """Key the rig so each bone's world rotation is the transferred one."""
    if arm.animation_data:
        arm.animation_data_clear()
    arm.animation_data_create()
    action = bpy.data.actions.new("MOCAP52_" + os.path.splitext(os.path.basename(result["bvh"]))[0])
    arm.animation_data.action = action
    inv = rig["matrix_world"].inverted()
    rest = {b.name: b.matrix_local.copy() for b in rig["bones"]}
    parents = rig["parents"]
    names = rig["names"]
    for pb in arm.pose.bones:
        pb.rotation_mode = "QUATERNION"
    order = mocap52.topo(parents)
    for t in range(result["frames"]):
        pose = {}
        for j in order:
            m = Matrix([list(row) + [0.0] for row in result["rot"][t, j]] + [[0.0, 0.0, 0.0, 1.0]])
            m.translation = Vector(result["head"][t, j])
            pose[j] = inv @ m
        for j in order:
            name = names[j]
            p = parents[j]
            basis = ((rest[name] if p < 0 else rest[names[p]].inverted() @ rest[name]).inverted()
                     @ (pose[j] if p < 0 else pose[p].inverted() @ pose[j]))
            pb = arm.pose.bones[name]
            pb.rotation_quaternion = basis.to_quaternion()
            pb.location = basis.to_translation()
            pb.keyframe_insert("rotation_quaternion", frame=t + 1)
            pb.keyframe_insert("location", frame=t + 1)
    for fc in action.fcurves if hasattr(action, "fcurves") else []:
        for kp in fc.keyframe_points:
            kp.interpolation = "LINEAR"
    try:
        for layer in action.layers:
            for strip in layer.strips:
                for bag in strip.channelbags:
                    for fc in bag.fcurves:
                        for kp in fc.keyframe_points:
                            kp.interpolation = "LINEAR"
    except Exception:
        pass
    scene = bpy.context.scene
    scene.frame_start, scene.frame_end = 1, result["frames"]
    scene.render.fps = int(round(result["fps"]))
    return action


def shared_meshes():
    bpy.ops.mesh.primitive_cylinder_add(vertices=10, radius=1.0, depth=1.0, location=(0, 0, -5))
    cyl = bpy.context.object
    cyl_mesh = cyl.data
    bpy.data.objects.remove(cyl, do_unlink=True)
    bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=2, radius=1.0, location=(0, 0, -5))
    sph = bpy.context.object
    sph_mesh = sph.data
    bpy.data.objects.remove(sph, do_unlink=True)
    return cyl_mesh, sph_mesh


class Figure:
    """A skeleton drawn as sticks and joint markers that follow the per-frame arrays."""

    def __init__(self, tag, names, parents, head, tail, cyl_mesh, sph_mesh,
                 handle_ids=(), bone_rgba=None, joint_rgba=None, handle_rgba=None,
                 offset=(0.0, 0.0, 0.0), radius=1.0):
        # materials live on mesh data, so each figure needs its own copy or the second
        # figure would silently inherit the first one's colour
        cyl_mesh = cyl_mesh.copy()
        sph_mesh = sph_mesh.copy()
        self.names, self.parents = names, parents
        self.head, self.tail = head, tail
        self.offset = Vector(offset)
        self.bone_objs, self.joint_objs, self.handle_objs = [], [], []
        bone_mat = material(tag + "_bone", bone_rgba)
        joint_mat = material(tag + "_joint", joint_rgba)
        handle_mat = material(tag + "_handle", handle_rgba)
        self.handles = set(handle_ids)
        for j in range(len(names)):
            obj = bpy.data.objects.new("%s_bone_%03d" % (tag, j), cyl_mesh)
            obj.matrix_world = Matrix.Identity(4)
            bpy.context.scene.collection.objects.link(obj)
            obj.data.materials.append(bone_mat)
            self.bone_objs.append(obj)
            obj = bpy.data.objects.new("%s_joint_%03d" % (tag, j), sph_mesh)
            bpy.context.scene.collection.objects.link(obj)
            obj.data.materials.append(joint_mat)
            self.joint_objs.append(obj)
            if j in self.handles:
                obj = bpy.data.objects.new("%s_handle_%03d" % (tag, j), sph_mesh)
                bpy.context.scene.collection.objects.link(obj)
                obj.data.materials.append(handle_mat)
                self.handle_objs.append((j, obj))
        self.bone_radius = radius * 0.011
        self.joint_radius = radius * 0.024
        self.handle_radius = radius * 0.014

    def update(self, t):
        up = Vector((0.0, 0.0, 1.0))
        for j, obj in enumerate(self.bone_objs):
            a = Vector(self.head[t, j]) + self.offset
            b = Vector(self.tail[t, j]) + self.offset
            d = b - a
            length = max(d.length, 1e-6)
            obj.matrix_world = (Matrix.Translation((a + b) * 0.5)
                                @ up.rotation_difference(d).to_matrix().to_4x4()
                                @ Matrix.Diagonal((self.bone_radius, self.bone_radius,
                                                   length, 1.0)))
            self.joint_objs[j].matrix_world = (Matrix.Translation(a)
                                               @ Matrix.Diagonal((self.joint_radius,
                                                                  self.joint_radius,
                                                                  self.joint_radius, 1.0)))
        for j, obj in self.handle_objs:
            obj.matrix_world = (Matrix.Translation(Vector(self.tail[t, j]) + self.offset)
                                @ Matrix.Diagonal((self.handle_radius, self.handle_radius,
                                                   self.handle_radius, 1.0)))


def compass(tag, origin, length=0.26):
    cyl_mesh, _ = shared_meshes()
    bpy.ops.mesh.primitive_cone_add(vertices=10, radius1=0.022, radius2=0.0, depth=0.07,
                                    location=(0, 0, 0))
    cone_mesh = bpy.context.object.data
    bpy.data.objects.remove(bpy.context.object, do_unlink=True)
    for axis, vec, key in (("X", Vector((1, 0, 0)), "x"), ("Y", Vector((0, 1, 0)), "y"),
                           ("Z", Vector((0, 0, 1)), "z")):
        mat = material(tag + "_axis_" + axis, COL[key])
        # per-axis mesh copies: material slots belong to mesh data, so the shared arrow
        # mesh would paint all three axes with the first colour it was given
        obj = bpy.data.objects.new("%s_axis_%s" % (tag, axis), cyl_mesh.copy())
        bpy.context.scene.collection.objects.link(obj)
        obj.data.materials.clear()
        obj.data.materials.append(mat)
        obj.matrix_world = (Matrix.Translation(Vector(origin) + vec * length * 0.5)
                            @ Vector((0, 0, 1)).rotation_difference(vec).to_matrix().to_4x4()
                            @ Matrix.Diagonal((0.008, 0.008, length * 0.92, 1.0)))
        cone = bpy.data.objects.new("%s_cone_%s" % (tag, axis), cone_mesh.copy())
        bpy.context.scene.collection.objects.link(cone)
        cone.data.materials.clear()
        cone.data.materials.append(mat)
        cone.matrix_world = (Matrix.Translation(Vector(origin) + vec * (length + 0.02))
                             @ Vector((0, 0, 1)).rotation_difference(vec).to_matrix().to_4x4())
        txt = bpy.data.curves.new("%s_lab_%s" % (tag, axis), type="FONT")
        txt.body = axis
        txt.size = 0.075
        txt.align_x = "CENTER"
        txt.align_y = "CENTER"
        label = bpy.data.objects.new("%s_label_%s" % (tag, axis), txt)
        bpy.context.scene.collection.objects.link(label)
        label.data.materials.append(material(tag + "_label_" + axis, COL[key]))
        label.location = Vector(origin) + vec * (length + 0.12)


def banner(text, location, size, rgba, tag):
    curve = bpy.data.curves.new(tag, type="FONT")
    curve.body = text
    curve.size = size
    curve.align_x = "CENTER"
    curve.align_y = "CENTER"
    obj = bpy.data.objects.new(tag, curve)
    bpy.context.scene.collection.objects.link(obj)
    obj.data.materials.append(material(tag + "_mat", rgba))
    obj.location = location
    return obj


def look_camera(scene, target, direction, ortho_scale):
    data = bpy.data.cameras.new("SheetCam")
    data.type = "ORTHO"
    data.ortho_scale = ortho_scale
    cam = bpy.data.objects.new("SheetCam", data)
    scene.collection.objects.link(cam)
    d = Vector(direction).normalized()
    cam.location = Vector(target) + d * 8.0
    cam.rotation_euler = (-d).to_track_quat("-Z", "Y").to_euler()
    scene.camera = cam
    return cam


def main():
    opt = args()
    clean_scene()
    take = mocap52.read_bvh(opt["bvh"])
    print("SOURCE %s: %d joints, %d frames @ %.3f fps"
          % (os.path.basename(opt["bvh"]), len(take["names"]), take["rows"].shape[0],
             take["fps"]), flush=True)
    rot_s, head_s, tail_s = mocap52.fk(take)
    rot_w, head_w, tail_w = mocap52.to_world(rot_s, head_s, tail_s)

    arm, mesh = load_rig(opt["catalog"])
    mesh.hide_render = True          # the sheet is a skeleton sheet: bones, not skin
    rig = rig_arrays(arm)
    print("RIG %d joints; handles %d" % (len(rig["names"]),
                                         len(rig["names"]) + 13 + len(TRUNK_HANDLES)), flush=True)

    result = mocap52.transfer(take, rig, roll=1.0, verbose=True)
    result["bvh"] = opt["bvh"]
    action = apply_pose(arm, rig, result)

    cyl_mesh, sph_mesh = shared_meshes()
    src_figure = Figure("src", take["names"], take["parents"], head_w, tail_w,
                        cyl_mesh, sph_mesh, bone_rgba=COL["src_bone"],
                        joint_rgba=COL["src_joint"], handle_rgba=COL["src_tip"],
                        offset=(SRC_X, 0.0, 0.0), radius=1.0)
    handle_ids = [i for i, n in enumerate(rig["names"])
                  if n in TRUNK_HANDLES or not any(rig["parents"][k] == i
                                                   for k in range(len(rig["names"])))]
    if len(handle_ids) != 17:
        print("WARNING: %d handle tips, expected 17" % len(handle_ids), flush=True)
    tgt_figure = Figure("tgt", rig["names"], rig["parents"], result["head"], result["tail"],
                        cyl_mesh, sph_mesh, handle_ids=handle_ids, bone_rgba=COL["tgt_bone"],
                        joint_rgba=COL["tgt_joint"], handle_rgba=COL["tgt_handle"],
                        offset=(TGT_X, 0.0, 0.0), radius=1.0)

    ground = bpy.data.meshes.new("ground")
    # a floor pad rather than a 6 m plane: the shallow camera would otherwise print a
    # horizon line across every cell of the sheet
    ground.from_pydata([(-2.30, -1.05, 0), (2.30, -1.05, 0), (2.30, 1.55, 0), (-2.30, 1.55, 0)],
                       [], [(0, 1, 2, 3)])
    ground.update()
    gnd = bpy.data.objects.new("ground", ground)
    gnd.data.materials.append(material("ground_mat", COL["ground"]))
    bpy.context.scene.collection.objects.link(gnd)

    compass("src", (float(head_w[0][:, 0].max() + SRC_X + 0.26), 0.22, 0.005), 0.24)
    compass("tgt", (float(result["head"][0][:, 0].min() + TGT_X - 0.26), 0.22, 0.005), 0.24)
    banner("BEFORE  source BVH  %d joints" % len(take["names"]), (SRC_X, 0.0, 1.90), 0.065,
           COL["src_joint"], "ban_src")
    banner("AFTER  my rig  %d joints / %d handles" % (len(rig["names"]),
                                                      len(rig["names"]) + 17),
           (TGT_X, 0.0, 1.90), 0.065, COL["tgt_joint"], "ban_tgt")

    scene = bpy.context.scene
    scene.render.engine = "BLENDER_WORKBENCH"
    shading = scene.display.shading
    shading.light = "STUDIO"
    shading.studio_light = "rim.sl"
    shading.color_type = "MATERIAL"
    shading.show_shadows = True
    shading.show_cavity = True
    shading.background_type = "VIEWPORT"
    shading.background_color = (0.07, 0.08, 0.10)
    scene.display.render_aa = "8"
    scene.view_settings.view_transform = "Standard"
    scene.render.resolution_x, scene.render.resolution_y = opt["cell"]
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.film_transparent = False
    # frame what the two skeletons actually occupy over the whole clip
    src_pts = np.concatenate([head_w.reshape(-1, 3), tail_w.reshape(-1, 3)]) + [SRC_X, 0, 0]
    tgt_pts = np.concatenate([result["head"].reshape(-1, 3), result["tail"].reshape(-1, 3)])
    tgt_pts = tgt_pts + [TGT_X, 0, 0]
    pts = np.concatenate([src_pts, tgt_pts])
    lo, hi = pts.min(0), pts.max(0)
    # room for each figure's compass, which hangs 0.56 m outside its own joints
    lo = lo - np.array([0.62, 0.0, 0.0])
    hi = hi + np.array([0.62, 0.0, 0.0])
    width = (hi[0] - lo[0]) * 1.04
    height = (hi[2] - lo[2]) * 1.04
    aspect = opt["cell"][1] / float(opt["cell"][0])
    look_camera(scene, (float((lo[0] + hi[0]) * 0.5), 0.0, float((lo[2] + hi[2]) * 0.49)),
                opt["cam"] or (0.24, 0.96, 0.06), max(height, width * aspect))
    if opt["only"] == "tgt":
        src_figure.offset = Vector((0.0, -30.0, 0.0))
        for obj in bpy.data.objects:
            if obj.name.startswith("src_"):
                obj.hide_render = True
    cam = scene.camera
    for obj in bpy.data.objects:
        if obj.type == "FONT":
            obj.rotation_euler = cam.rotation_euler

    outdir = os.path.join(opt["out"], "cells")
    os.makedirs(outdir, exist_ok=True)
    frames = opt["frames"] or list(range(1, result["frames"] + 1))
    for frame in frames:
        scene.frame_set(frame)
        src_figure.update(frame - 1)
        tgt_figure.update(frame - 1)
        scene.render.filepath = os.path.join(outdir, "cell_%03d.png" % frame)
        bpy.ops.render.render(write_still=True)
        if frame % 20 == 0:
            print("rendered %d / %d" % (frame, result["frames"]), flush=True)

    report = dict(source=opt["bvh"], joints_source=len(take["names"]),
                  joints_rig=len(rig["names"]), handles_rig=len(rig["names"]) + 17,
                  frames=result["frames"], fps=take["fps"], ratio=result["ratio"],
                  metrics=result["metrics"], action=action.name)
    with open(os.path.join(opt["out"], "build_report.json"), "w") as fh:
        json.dump(report, fh, indent=1)

    if opt["export"]:
        scene.frame_set(1)
        bpy.ops.object.select_all(action="DESELECT")
        arm.select_set(True)
        mesh.select_set(True)
        bpy.context.view_layer.objects.active = arm
        os.makedirs(os.path.dirname(os.path.abspath(opt["export"])), exist_ok=True)
        bpy.ops.export_scene.gltf(
            filepath=opt["export"], export_format="GLB", use_selection=True,
            export_animations=True, export_animation_mode="ACTIVE_ACTIONS",
            export_anim_single_armature=True, export_optimize_animation_size=False,
            export_anim_slide_to_zero=True, export_bake_animation=True,
            export_skins=True, export_yup=True, export_apply=False)
        print("EXPORTED %s (%d bytes)" % (opt["export"], os.path.getsize(opt["export"])),
              flush=True)
    print("DONE", flush=True)


# guarded so the retarget helpers can be imported by another stage (tools/render_bvh_step.py)
# without re-running the sheet build; running this file as a script is unchanged.
if __name__ == "__main__":
    main()
