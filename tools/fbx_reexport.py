"""Re-export the animation FBX from a built .blend with explicit axis settings.

The default Blender pair (axis_forward='-Z', axis_up='Y') is what O3DE 26.05
wants for an EMotionFX actor whose DCC data faces -Y with Z up; it is also what
build_animation.py and retarget_take.py write. `--up z` adds a rotation instead
of removing one (measured: the same 1.141 m extent lands on Y), so it is only
useful as a negative control, never as a fix for a mis-oriented actor.

This writes one animation stack: every action except the rig's active one is
removed first. Without that, the exporter's default
(`bake_anim_use_all_actions=True`) writes each leftover BVH-import action as its
own stack, O3DE takes the first one, and the actor plays the raw take instead of
the baked clip (QA Q-02).

    blender -b out/thanos_dropkick.blend --python tools/fbx_reexport.py -- \
        --out out/thanos_dropkick.fbx --up y
"""

import argparse
import sys

import bpy


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--up", choices=("z", "y"), default=("y"))
    ap.add_argument("--rig", default=None, help="armature to keep (default: first armature)")
    ap.add_argument("--bake-space", action="store_true",
                    help="bake the axis conversion into node transforms (bake_space_transform)")
    return ap.parse_args(argv)


def main():
    args = parse_args()
    axis = (("Y", "Z") if args.up == "z" else ("-Z", "Y"))

    rig = bpy.data.objects[args.rig] if args.rig else next(
        (o for o in bpy.data.objects if o.type == "ARMATURE"), None)
    if rig is None:
        raise SystemExit("no armature to export")
    active = rig.animation_data.action if rig.animation_data else None
    if active is None:
        raise SystemExit("%s has no active action" % rig.name)
    removed = []
    for action in list(bpy.data.actions):
        if action is not active:
            removed.append(action.name)
            bpy.data.actions.remove(action)
    print("ACTIVE", active.name, "frames", tuple(round(float(x), 1) for x in active.frame_range))
    print("REMOVED", removed)

    bpy.ops.object.select_all(action="DESELECT")
    for obj in bpy.data.objects:
        if obj.type in {"ARMATURE", "MESH"}:
            obj.select_set(True)
    bpy.context.view_layer.objects.active = rig
    bpy.ops.export_scene.fbx(
        filepath=args.out,
        use_selection=True,
        apply_scale_options="FBX_SCALE_NONE",
        axis_forward=axis[0],
        axis_up=axis[1],
        bake_space_transform=args.bake_space,
        bake_anim=True,
        bake_anim_use_all_bones=True,
        bake_anim_use_nla_strips=False,
        # Names the take `<rig>|<action>`, which is what the O3DE motion set binds to;
        # safe only because every other action is removed above, so one stack is written.
        bake_anim_use_all_actions=True,
        bake_anim_force_startend_keying=True,
        add_leaf_bones=False,
        mesh_smooth_type="FACE",
        path_mode="COPY",
        embed_textures=True,
        object_types={"ARMATURE", "MESH"},
    )
    print("REEXPORT_OK", args.out, "axis_forward=%s axis_up=%s" % axis, "actions=1")


main()
