"""Export the rig + mesh with exactly one animation stack.

The retarget imports the take to read its skeleton and removes the imported
objects, but Blender keeps the take's actions in `bpy.data.actions`. The FBX
exporter's default (`bake_anim_use_all_actions=True`) writes every action as its
own animation stack, and O3DE's motion builder then picked a take action rather
than the baked clip: the actor played a pose from the raw take with its root
motion and orientation. This removes every action except the rig's active one and
exports with that action alone.

    blender -b out/thanos_dropkick_source_take.blend --python tools/export_clean_fbx.py -- \
        --out out/thanos_dropkick_source_take_o3de.fbx
"""

import argparse
import sys

import bpy


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--rig", default="ThanosRig52")
    ap.add_argument("--mesh", default="ThanosBody")
    ap.add_argument("--shift", type=int, default=-1,
                    help="shift the baked keys by this many frames before export. Blender's "
                         "FBX importer reads frame N back at N+1, so a take exported without "
                         "the shift is one frame late against its own blend (and against the "
                         "BVH it came from)")
    return ap.parse_args(argv)


def main():
    args = parse_args()
    rig = bpy.data.objects[args.rig]
    mesh = bpy.data.objects[args.mesh]
    active = rig.animation_data.action if rig.animation_data else None
    removed = []
    for action in list(bpy.data.actions):
        if action is not active:
            removed.append(action.name)
            bpy.data.actions.remove(action)
    print("ACTIVE", active.name if active else None)
    print("REMOVED", removed)

    if active and args.shift:
        curves = list(getattr(active, "fcurves", []))
        for layer in getattr(active, "layers", []):
            for strip in layer.strips:
                for bag in getattr(strip, "channelbags", []):
                    curves.extend(bag.fcurves)
        for curve in curves:
            for key in curve.keyframe_points:
                key.co.x += args.shift
                key.handle_left.x += args.shift
                key.handle_right.x += args.shift
            curve.update()
        scene = bpy.context.scene
        scene.frame_start += args.shift
        scene.frame_end += args.shift
        print("SHIFTED", args.shift, "range", scene.frame_start, scene.frame_end)

    bpy.ops.object.select_all(action="DESELECT")
    rig.select_set(True)
    mesh.select_set(True)
    bpy.context.view_layer.objects.active = rig
    bpy.ops.export_scene.fbx(
        filepath=args.out, use_selection=True,
        apply_scale_options="FBX_SCALE_NONE",
        bake_anim=True, bake_anim_use_all_bones=True,
        bake_anim_use_nla_strips=False, bake_anim_use_all_actions=False,
        bake_anim_force_startend_keying=True, add_leaf_bones=False,
        mesh_smooth_type="FACE", path_mode="COPY", embed_textures=True,
        object_types={"ARMATURE", "MESH"})
    print("EXPORT_OK", args.out)


main()
