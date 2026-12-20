"""Render ONE pipeline stage as a stick skeleton, with the same camera and scale for all.

    blender -b --factory-startup --python tools/trace_stage.py -- \
        --stage glb --input out/mocap52/block_52j_69h.glb --frames 1,26,52,78 \
        --out out/trace/S3_glb

Stages
    src   the source BVH, via the project's own FK (mocap52.py)     65 joints
    glb   any scene file Blender can import: armature pose -> world   (GLB/FBX)
    blend the builder's own scene (same as `glb` but from the .blend if given)

Every stage is drawn the same way: 8-sided bone cylinders, joint spheres, an XYZ compass
at the feet, orthographic camera from the character's front at a fixed ortho scale, so two
cells from two stages are the same picture if the skeleton is the same shape.
"""

import sys

import bpy
import numpy as np
from mathutils import Matrix, Vector

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []


def opt(name, default=None):
    if name in argv:
        return argv[argv.index(name) + 1]
    return default


STAGE = opt("--stage", "glb")
INPUT = opt("--input")
FRAMES = [int(v) for v in opt("--frames", "1,26,52,78").split(",")]
OUT = opt("--out", "out/trace/cell")
CELL = tuple(int(v) for v in opt("--cell", "620,600").split(","))
ORTHO = float(opt("--ortho", "2.30"))
COMPASS = opt("--compass", "yes") == "yes"

COL_BONE = (0.10, 0.55, 0.85, 1.0)
COL_JOINT = (1.00, 0.80, 0.25, 1.0)
COL_AXIS = {"x": (0.90, 0.15, 0.12, 1.0), "y": (0.15, 0.75, 0.20, 1.0),
            "z": (0.20, 0.35, 0.95, 1.0)}


def clean():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def material(name, rgba):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = False          # workbench reads the viewport colour
    mat.diffuse_color = rgba
    return mat


def bone_mesh():
    bpy.ops.mesh.primitive_cylinder_add(vertices=8, radius=0.011, depth=1.0)
    data = bpy.context.object.data
    bpy.data.objects.remove(bpy.context.object, do_unlink=True)
    return data


def joint_mesh():
    bpy.ops.mesh.primitive_uv_sphere_add(segments=8, ring_count=6, radius=0.022)
    data = bpy.context.object.data
    bpy.data.objects.remove(bpy.context.object, do_unlink=True)
    return data


def axes_mesh():
    bpy.ops.mesh.primitive_cone_add(vertices=8, radius1=0.018, radius2=0.0, depth=0.06)
    data = bpy.context.object.data
    bpy.data.objects.remove(bpy.context.object, do_unlink=True)
    return data


def draw_skeleton(heads, tails, parents, cyl, sph, tag):
    for i in range(len(heads)):
        h, t = Vector(heads[i]), Vector(tails[i])
        d = t - h
        length = d.length
        if length < 1e-5:
            continue
        obj = bpy.data.objects.new("%s_bone_%d" % (tag, i), cyl.copy())
        bpy.context.scene.collection.objects.link(obj)
        obj.data.materials.clear()
        obj.data.materials.append(material("%s_bone_mat_%d" % (tag, i), COL_BONE))
        obj.matrix_world = (Matrix.Translation((h + t) * 0.5)
                            @ Vector((0, 0, 1)).rotation_difference(d.normalized()).to_matrix().to_4x4()
                            @ Matrix.Diagonal((1.0, 1.0, length, 1.0)))
    for i in range(len(heads)):
        obj = bpy.data.objects.new("%s_joint_%d" % (tag, i), sph.copy())
        bpy.context.scene.collection.objects.link(obj)
        obj.data.materials.clear()
        obj.data.materials.append(material("%s_joint_mat_%d" % (tag, i), COL_JOINT))
        obj.matrix_world = Matrix.Translation(Vector(heads[i]))


def draw_compass(origin, length=0.26, cone=None):
    for name, vec in (("x", Vector((1, 0, 0))), ("y", Vector((0, 1, 0))), ("z", Vector((0, 0, 1)))):
        obj = bpy.data.objects.new("axis_%s" % name, cone.copy())
        bpy.context.scene.collection.objects.link(obj)
        obj.data.materials.clear()
        obj.data.materials.append(material("axis_mat_%s" % name, COL_AXIS[name]))
        obj.matrix_world = (Matrix.Translation(Vector(origin) + vec * (length + 0.03))
                            @ Vector((0, 0, 1)).rotation_difference(vec).to_matrix().to_4x4())


def load_stage():
    """(heads, tails, parents) in metres, world space, for every frame asked for."""
    if STAGE == "src":
        sys.path.insert(0, "tools")
        import mocap52
        take = mocap52.read_bvh(INPUT)
        rot_s, head_s, tail_s = mocap52.fk(take)
        rot_w, head_w, tail_w = mocap52.to_world(rot_s, head_s, tail_s)
        names = take["names"]
        parents = [take["parents"][names.index(n)] if take["parents"][names.index(n)] is not None else -1
                   for n in names]
        return {f: (head_w[f - 1], tail_w[f - 1]) for f in FRAMES}, parents, names

    ext = INPUT.lower().rsplit(".", 1)[-1]
    if ext == "bvh":
        # Blender's own BVH importer: the independent reference the project's reader is
        # checked against (tools/check_bvh_fk.py does the numeric version of this)
        bpy.context.scene.render.fps = 30
        bpy.ops.import_anim.bvh(filepath=INPUT, use_fps_scale=False,
                                rotate_mode="NATIVE", axis_forward="-Z", axis_up="Y")
    elif ext in ("glb", "gltf"):
        bpy.ops.import_scene.gltf(filepath=INPUT)
    elif ext == "fbx":
        bpy.context.scene.render.fps = 30
        bpy.ops.import_scene.fbx(filepath=INPUT)
    elif ext == "blend":
        bpy.ops.wm.open_mainfile(filepath=INPUT)
    else:
        raise SystemExit("unsupported input %s" % INPUT)

    arm = next(o for o in bpy.data.objects if o.type == "ARMATURE")
    # stray meshes the catalogue scene carries do not belong in a skeleton render
    for obj in list(bpy.data.objects):
        if obj.type == "MESH":
            bpy.data.objects.remove(obj, do_unlink=True)

    bones = arm.pose.bones
    names = [b.name for b in arm.data.bones]
    # parent index per bone, in the same order as `names`
    index = {n: i for i, n in enumerate(names)}
    parents = [index.get(arm.data.bones[n].parent.name, -1) if arm.data.bones[n].parent else -1
               for n in names]
    out = {}
    for f in FRAMES:
        bpy.context.scene.frame_set(f)
        bpy.context.view_layer.update()
        heads = [(arm.matrix_world @ bones[n].head) for n in names]
        tails = [(arm.matrix_world @ bones[n].tail) for n in names]
        out[f] = (np.array([tuple(v) for v in heads]), np.array([tuple(v) for v in tails]))
    return out, parents, names


def main():
    clean()
    scene = bpy.context.scene
    data, parents, names = load_stage()
    print("STAGE %s joints %d frames %s" % (STAGE, len(names), FRAMES), flush=True)
    if STAGE != "src":
        print("ARMATURE_SCALE %s" % (tuple(round(v, 4) for v in
                                          next(o for o in bpy.data.objects if o.type == "ARMATURE").matrix_world.to_scale()),))

    cyl, sph, cone = bone_mesh(), joint_mesh(), axes_mesh()
    # the figure is rebuilt each frame: one draw call per bone/joint
    collection = bpy.context.scene.collection

    scene.render.engine = "BLENDER_WORKBENCH"
    shading = scene.display.shading
    shading.light = "STUDIO"
    shading.studio_light = "rim.sl"
    shading.color_type = "MATERIAL"
    shading.show_shadows = True
    shading.show_cavity = False
    shading.background_type = "VIEWPORT"
    shading.background_color = (0.07, 0.08, 0.10)
    scene.display.render_aa = "8"
    scene.view_settings.view_transform = "Standard"
    scene.render.resolution_x, scene.render.resolution_y = CELL
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"

    cam_data = bpy.data.cameras.new("TraceCam")
    cam_data.type = "ORTHO"
    cam_data.ortho_scale = ORTHO
    cam = bpy.data.objects.new("TraceCam", cam_data)
    collection.objects.link(cam)
    cam_dir = tuple(float(v) for v in opt("--cam", "0.24,0.96,0.06").split(","))
    d = Vector(cam_dir).normalized()
    cam.location = Vector((0.0, 0.0, 0.92)) + d * 8.0
    cam.rotation_euler = (-d).to_track_quat("-Z", "Y").to_euler()
    scene.camera = cam

    if COMPASS:
        draw_compass((-0.72, 0.30, 0.0), cone=cone)

    import os
    os.makedirs(OUT, exist_ok=True)
    for f in FRAMES:
        for obj in [o for o in bpy.data.objects if o.name.startswith(("fig_", "axis_"))]:
            if obj.name.startswith("fig_"):
                bpy.data.objects.remove(obj, do_unlink=True)
        heads, tails = data[f]
        draw_skeleton(heads, tails, parents, cyl, sph, "fig")
        scene.render.filepath = os.path.join(OUT, "%03d.png" % f)
        bpy.ops.render.render(write_still=True)
        print("RENDERED %s" % scene.render.filepath, flush=True)


main()
