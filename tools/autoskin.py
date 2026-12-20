"""Rebind Thanos with Blender's automatic (heat) weights, saving a new .blend.

The delivered rig assigned weights analytically per part, and the result tears:
`tools/check_stretch.py` reports edges stretched 15x on `Boot_R_baked` in every
single frame of the clip. Automatic weights solve the bone influence per vertex
instead of trusting a distance heuristic, which is what this script does.

Pipeline: merge the 21 kitbash parts into one mesh in rig rest space (identity
object transform, so EMotionFX gets an unambiguous bind), then rebind with
ARMATURE_AUTO, save out/thanos_autoskin.blend and export the FBX rotated upright.

    blender -b out/thanos_rigged.blend --python tools/autoskin.py -- \
        --blend out/thanos_autoskin.blend --fbx out/thanos_autoskin.fbx
"""

import argparse
import math
import sys

import bpy
from mathutils import Matrix


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--blend", required=True)
    ap.add_argument("--fbx", required=True)
    ap.add_argument("--rig", default="ThanosRig")
    ap.add_argument("--rotate-y", type=float, default=90.0)
    ap.add_argument("--no-export", action="store_true")
    return ap.parse_args(argv)


def rest_copy(obj, rig, collection):
    mesh = obj.data.copy()
    mesh.transform(rig.matrix_world.inverted() @ obj.matrix_world)
    new = bpy.data.objects.new(obj.name + "_rest", mesh)
    collection.objects.link(new)
    for vg in obj.vertex_groups:
        new.vertex_groups.new(name=vg.name)
    new.parent = rig
    new.matrix_parent_inverse = Matrix.Identity(4)
    new.matrix_basis = Matrix.Identity(4)
    mod = new.modifiers.new("Armature", "ARMATURE")
    mod.object = rig
    return new


def main():
    args = parse_args()
    rig = bpy.data.objects[args.rig]
    collection = bpy.context.collection
    originals = [o for o in bpy.context.scene.objects if o.type == "MESH"]

    copies = [rest_copy(obj, rig, collection) for obj in originals]
    for obj in originals:
        bpy.data.objects.remove(obj, do_unlink=True)

    active = max(copies, key=lambda o: len(o.data.vertices))
    bpy.ops.object.select_all(action="DESELECT")
    for obj in copies:
        obj.select_set(True)
    bpy.context.view_layer.objects.active = active
    bpy.ops.object.join()
    joined = bpy.context.view_layer.objects.active
    joined.name = "ThanosBody"

    # Automatic weights: drop the analytic groups and let Blender solve influences.
    for vg in list(joined.vertex_groups):
        joined.vertex_groups.remove(vg)
    for mod in list(joined.modifiers):
        joined.modifiers.remove(mod)
    joined.parent = None

    bpy.ops.object.select_all(action="DESELECT")
    joined.select_set(True)
    rig.select_set(True)
    bpy.context.view_layer.objects.active = rig
    bpy.ops.object.parent_set(type="ARMATURE_AUTO")
    bpy.context.view_layer.update()

    print("AUTOSKIN_MESH", joined.name, "VERTS", len(joined.data.vertices),
          "GROUPS", len(joined.vertex_groups),
          "MODIFIERS", [(m.type, getattr(m.object, "name", None)) for m in joined.modifiers])
    weighted = sum(1 for v in joined.data.vertices if v.groups)
    print("AUTOSKIN_WEIGHTED", weighted, "of", len(joined.data.vertices))

    if args.rotate_y:
        for obj in (rig, joined):
            obj.rotation_mode = "XYZ"
            obj.rotation_euler.y += math.radians(args.rotate_y)
        bpy.context.view_layer.update()

    bpy.ops.wm.save_as_mainfile(filepath=args.blend)
    print("AUTOSKIN_BLEND", args.blend)

    if args.no_export:
        return

    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.export_scene.fbx(
        filepath=args.fbx,
        use_selection=True,
        apply_scale_options="FBX_SCALE_NONE",
        bake_anim=True,
        bake_anim_use_all_bones=True,
        bake_anim_use_nla_strips=False,
        bake_anim_force_startend_keying=True,
        add_leaf_bones=False,
        mesh_smooth_type="FACE",
        path_mode="COPY",
        embed_textures=True,
        object_types={"ARMATURE", "MESH"},
    )
    print("AUTOSKIN_FBX", args.fbx)


main()
