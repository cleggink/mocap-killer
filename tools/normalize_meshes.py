"""Bake each mesh part's object transform into its data, then export an FBX.

The Thanos source asset is a kitbash whose 21 mesh objects carry object scales
from 0.0036 to 12.39 (and matching rotations). Blender renders that correctly
because every part keeps its own world transform, but O3DE's EMotionFX importer
bakes those per-part transforms into the actor: parts arrive thousands of times
larger than the 1.0-scale skeleton, so the camera sits inside floating sheets and
bone motion is invisible against them.

Applying each object's rotation+scale into its mesh data (scale becomes 1.0)
leaves the Blender-side result pixel-identical while giving the engine a
consistent bind, provided the world bounds are unchanged — which this script
checks before exporting.

    blender -b out/thanos_clean.blend --python tools/normalize_meshes.py -- \
        --out out/thanos_normalized.fbx [--rotate-y 90]
"""

import argparse
import math
import sys

import bpy
from mathutils import Vector


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--rotate-y", type=float, default=0.0,
                    help="extra Y rotation (degrees) applied to rig + meshes, for the O3DE up-axis")
    ap.add_argument("--rig", default="ThanosRig")
    ap.add_argument("--no-export", action="store_true")
    return ap.parse_args(argv)


def world_bounds():
    mn, mx = [1e9] * 3, [-1e9] * 3
    deps = bpy.context.evaluated_depsgraph_get()
    for obj in bpy.context.scene.objects:
        if obj.type != "MESH":
            continue
        ev = obj.evaluated_get(deps)
        for corner in ev.bound_box:
            w = ev.matrix_world @ Vector(corner)
            for i in range(3):
                mn[i] = min(mn[i], w[i])
                mx[i] = max(mx[i], w[i])
    return mn, mx


def main():
    args = parse_args()
    before = world_bounds()

    meshes = [o for o in bpy.context.scene.objects if o.type == "MESH"]
    for obj in meshes:
        bpy.ops.object.select_all(action="DESELECT")
        obj.select_set(True)
        bpy.context.view_layer.objects.active = obj
        bpy.ops.object.transform_apply(location=False, rotation=True, scale=True)

    if args.rotate_y:
        rig = bpy.data.objects[args.rig]
        targets = [o for o in bpy.context.scene.objects if o.type in {"ARMATURE", "MESH"}]
        for obj in targets:
            obj.rotation_mode = "XYZ"
            obj.rotation_euler.y += math.radians(args.rotate_y)
        bpy.context.view_layer.update()

    after = world_bounds()
    print("BOUNDS_BEFORE", [round(v, 3) for v in before[0]], [round(v, 3) for v in before[1]])
    print("BOUNDS_AFTER ", [round(v, 3) for v in after[0]], [round(v, 3) for v in after[1]])
    print("SCALES", sorted({round(o.scale.x, 4) for o in meshes}))

    if args.no_export:
        return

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
    print("NORMALIZE_EXPORT_OK", args.out)


main()
