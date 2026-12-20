#!/usr/bin/env python3
"""Keep the character's feet on the floor by clamping the root height per frame.

The take's vertical placement is the weakest part of the delivery (D13/D14), and after
retargeting the mesh dips as much as 63 mm below z=0 while the performer is standing.
This measures the lowest deformed vertex on every frame and lifts the root by exactly
the overshoot, keying the corrected height. Lifting the root moves the whole body, so
one pass is enough; the report records the worst dip before and after.

    blender -b out/thanos_dropkick.blend --python tools/floor_clamp.py -- \
        --blend out/thanos_dropkick.blend --fbx out/thanos_dropkick.fbx \
        --report out/floor_report.json
"""

import argparse
import json
import sys

import bpy
import numpy as np
from mathutils import Vector


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--rig", default="ThanosRig52")
    ap.add_argument("--mesh", default="ThanosBody")
    ap.add_argument("--root-bone", default="Hips")
    ap.add_argument("--blend", default=None)
    ap.add_argument("--fbx", default=None)
    ap.add_argument("--report", default="out/floor_report.json")
    ap.add_argument("--tolerance", type=float, default=0.002)
    ap.add_argument("--passes", type=int, default=3)
    return ap.parse_args(argv)


def lowest(mesh):
    depsgraph = bpy.context.evaluated_depsgraph_get()
    evaluated = mesh.evaluated_get(depsgraph)
    data = evaluated.to_mesh()
    coords = np.empty(len(data.vertices) * 3, dtype=np.float32)
    data.vertices.foreach_get("co", coords)
    evaluated.to_mesh_clear()
    return float(coords.reshape(-1, 3)[:, 2].min())


def main():
    args = parse_args()
    scene = bpy.context.scene
    rig = bpy.data.objects[args.rig]
    mesh = bpy.data.objects[args.mesh]
    root = rig.pose.bones[args.root_bone]

    before, after, lifts = {}, {}, {}
    # the Hips bone's local axes are not world axes, so a world-up lift maps onto
    # several local components; key all three or the lift is only partially applied
    basis_inv = rig.data.bones[args.root_bone].matrix_local.to_3x3().inverted()
    for frame in range(scene.frame_start, scene.frame_end + 1):
        scene.frame_set(frame)
        before[frame] = round(lowest(mesh), 4)

    # second pass: keyed heights change the curve between frames, so re-measure the
    # whole clip and top up until no frame dips below the floor
    all_lifts = {}
    for _ in range(args.passes):
        lifts = {}
        for frame in range(scene.frame_start, scene.frame_end + 1):
            scene.frame_set(frame)
            bpy.context.view_layer.update()
            low = lowest(mesh)
            if low < -args.tolerance:
                lift = -low
                root.location += basis_inv @ Vector((0.0, 0.0, lift))
                root.keyframe_insert("location", frame=frame, group=args.root_bone)
                lifts[frame] = round(lift, 4)
                all_lifts.setdefault(frame, []).append(round(lift, 4))
        if not lifts:
            break

    for frame in range(scene.frame_start, scene.frame_end + 1):
        scene.frame_set(frame)
        bpy.context.view_layer.update()
        after[frame] = round(lowest(mesh), 4)

    if args.blend:
        bpy.ops.wm.save_as_mainfile(filepath=args.blend)

    if args.fbx:
        bpy.ops.object.select_all(action="DESELECT")
        rig.select_set(True)
        mesh.select_set(True)
        bpy.context.view_layer.objects.active = rig
        bpy.ops.export_scene.fbx(
            filepath=args.fbx, use_selection=True, apply_scale_options="FBX_SCALE_NONE",
            bake_anim=True, bake_anim_use_all_bones=True, bake_anim_use_nla_strips=False,
            bake_anim_use_all_actions=False,
            bake_anim_force_startend_keying=True, add_leaf_bones=False,
            mesh_smooth_type="FACE", path_mode="COPY", embed_textures=True,
            object_types={"ARMATURE", "MESH"})

    report = {
        "frames": [scene.frame_start, scene.frame_end],
        "min_z_before": min(before.values()),
        "min_z_after": min(after.values()),
        "frames_lifted": len(all_lifts),
        "max_lift_m": max(max(v) for v in all_lifts.values()) if all_lifts else 0.0,
        "worst_after": sorted(after.items(), key=lambda kv: kv[1])[:5],
        "worst_before": sorted(before.items(), key=lambda kv: kv[1])[:5],
        "lifts": {str(k): round(sum(v), 4) for k, v in all_lifts.items()},
    }
    with open(args.report, "w") as fh:
        json.dump(report, fh, indent=2)

    print("FLOOR min_z_before=%.4f min_z_after=%.4f frames_lifted=%d max_lift=%.4f" % (
        report["min_z_before"], report["min_z_after"], report["frames_lifted"],
        report["max_lift_m"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
