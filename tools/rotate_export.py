"""Export an upright FBX for O3DE by rotating the rig before export.

O3DE's FBX import of this asset arrives with the character's up axis along world
+X (lying on its back). This rotates the armature about a chosen axis by a chosen
angle in the source scene, then exports with the same options the build uses, so
the engine receives an upright skeleton and mesh.

    blender -b out/thanos_rigged.blend --python tools/rotate_export.py -- \
        --out out/thanos_rot_y-90.fbx --axis y --deg -90
"""

import argparse
import math
import sys

import bpy


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--axis", choices=("x", "y", "z"), default="y")
    ap.add_argument("--deg", type=float, required=True)
    ap.add_argument("--rig", default="ThanosRig")
    ap.add_argument("--apply", action="store_true",
                    help="apply the rotation to mesh + armature data so the skin binding stays consistent")
    return ap.parse_args(argv)


def main():
    args = parse_args()
    rig = bpy.data.objects[args.rig]
    targets = [o for o in bpy.context.scene.objects if o.type in {"ARMATURE", "MESH"}]
    for obj in targets:
        setattr(obj.rotation_euler, args.axis, math.radians(args.deg))
    bpy.context.view_layer.update()

    if args.apply:
        bpy.ops.object.select_all(action="DESELECT")
        for obj in targets:
            obj.select_set(True)
        bpy.context.view_layer.objects.active = rig
        bpy.ops.object.transform_apply(location=False, rotation=True, scale=True)
        bpy.context.view_layer.update()

    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.export_scene.fbx(
        filepath=args.out,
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
    print("ROT_EXPORT_OK", args.out, "axis=%s deg=%s" % (args.axis, args.deg))


main()
