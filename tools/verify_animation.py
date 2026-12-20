"""Verify that a rigged deliverable really animates: bones move, mesh deforms, keys cover the range.

Complements tools/blender_probe.py (static geometry) with a temporal check, because a
silent T-pose or a rigid-body shuffle still produces a valid .blend/.fbx.

Run:
  blender -b out/thanos_rigged.blend --python tools/verify_animation.py -- \
      --source blend --path out/thanos_rigged.blend --json out/verify_blend.json
  blender -b --factory-startup --python tools/verify_animation.py -- \
      --source fbx   --path out/mocap_delivery/flowhmr_dropkick.fbx   --json out/verify_fbx.json

Exit code is 1 when a gate fails, so it can be used as CI or a pre-handover check.
"""
from __future__ import annotations

import argparse
import json
import math
import sys

import bpy
from mathutils import Vector

# Gate thresholds: deliberately loose, they catch "nothing happened", not polish.
MIN_BONE_DEG = 5.0        # at least one bone must rotate more than this
MIN_MESH_RMS_MM = 1.0     # skinning must move vertices
MIN_ROOT_MM = 1.0         # root translation must be non-zero when claimed
MAX_STEP_DEG = 120.0      # a bigger single-frame rotation is a flip, not a movement


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", choices=("blend", "fbx"), default="blend")
    parser.add_argument("--path", required=True)
    parser.add_argument("--json")
    parser.add_argument("--frames", type=int, default=3, help="sampled frames for deformation")
    return parser.parse_args(argv)


def fcurves_of(action):
    """Blender 5 moved fcurves into slotted channelbags; older versions keep action.fcurves."""
    curves = list(getattr(action, "fcurves", []) or [])
    for layer in getattr(action, "layers", []):
        for strip in layer.strips:
            for slot in getattr(action, "slots", []):
                bag = strip.channelbag(slot) if hasattr(strip, "channelbag") else None
                if bag is not None:
                    curves.extend(bag.fcurves)
    return curves


def quat_angle(a, b):
    dot = min(1.0, abs(sum(x * y for x, y in zip(a, b))))
    return math.degrees(2.0 * math.acos(dot))


def main() -> int:
    args = parse_args()
    if args.source == "fbx":
        for obj in list(bpy.data.objects):
            bpy.data.objects.remove(obj, do_unlink=True)
        bpy.ops.import_scene.fbx(filepath=args.path)
        if not any(o.type == "ARMATURE" for o in bpy.data.objects):
            bpy.ops.object.select_all(action="SELECT")
            bpy.ops.import_scene.fbx(filepath=args.path) if hasattr(bpy.ops.import_scene, "fbx") else None

    scene = bpy.context.scene
    rigs = [o for o in bpy.data.objects if o.type == "ARMATURE"]
    meshes = [o for o in bpy.data.objects if o.type == "MESH"]
    result: dict = {
        "path": args.path,
        "source": args.source,
        "blender": bpy.app.version_string,
        "armatures": [r.name for r in rigs],
        "meshes": len(meshes),
        "scene_range": [scene.frame_start, scene.frame_end],
        "fps": scene.render.fps,
        "gates": {},
        "failures": [],
    }
    if not rigs:
        result["failures"].append("no armature in file")
        result["gates"]["rig"] = False
        return finish(result, args)

    rig = rigs[0]
    result["bones"] = len(rig.data.bones)
    action = rig.animation_data.action if rig.animation_data else None
    result["action"] = action.name if action else None
    if action is None:
        result["failures"].append("armature has no action")
        result["gates"]["action"] = False
        return finish(result, args)

    curves = fcurves_of(action)
    result["fcurves"] = len(curves)
    result["action_range"] = [round(v, 1) for v in action.frame_range]

    # Per-bone rotation range from the keyframes themselves.
    per_bone: dict[str, float] = {}
    root_loc_range = 0.0
    for bone in rig.pose.bones:
        path = f'pose.bones["{bone.name}"].rotation_quaternion'
        quats = [fc for fc in curves if fc.data_path == path]
        if quats:
            quats.sort(key=lambda fc: fc.array_index)
            keys = quats[0].keyframe_points
            first = tuple(fc.keyframe_points[0].co[1] for fc in quats)
            span = max(
                (quat_angle(first, tuple(fc.keyframe_points[i].co[1] for fc in quats))
                 for i in range(len(keys))),
                default=0.0,
            )
            per_bone[bone.name] = round(span, 2)
        loc_path = f'pose.bones["{bone.name}"].location'
        locs = [fc for fc in curves if fc.data_path == loc_path]
        if locs:
            spans = [max(p.co[1] for p in fc.keyframe_points) - min(p.co[1] for p in fc.keyframe_points)
                     for fc in locs]
            root_loc_range = max(root_loc_range, max(spans, default=0.0))

    # Frame-to-frame pops: a half-turn between adjacent keys is a convention flip, not motion.
    worst_step = {"bone": None, "deg": 0.0, "frame": None}
    for bone in rig.pose.bones:
        path = f'pose.bones["{bone.name}"].rotation_quaternion'
        quats = sorted((fc for fc in curves if fc.data_path == path), key=lambda fc: fc.array_index)
        if len(quats) != 4:
            continue
        count = min(len(fc.keyframe_points) for fc in quats)
        for i in range(1, count):
            prev = tuple(fc.keyframe_points[i - 1].co[1] for fc in quats)
            cur = tuple(fc.keyframe_points[i].co[1] for fc in quats)
            step = quat_angle(prev, cur)
            if step > worst_step["deg"]:
                worst_step = {"bone": bone.name, "deg": round(step, 2),
                              "frame": int(quats[0].keyframe_points[i].co[0])}

    moving = {k: v for k, v in per_bone.items() if v >= MIN_BONE_DEG}
    result["bones_rotating_deg"] = dict(sorted(per_bone.items(), key=lambda kv: -kv[1]))
    result["bones_rotating_count"] = len(moving)
    result["root_location_range_m"] = round(root_loc_range, 4)
    result["max_step_deg"] = worst_step
    result["gates"]["bones_rotate"] = len(moving) >= 1
    result["gates"]["root_translates"] = root_loc_range * 1000.0 >= MIN_ROOT_MM
    result["gates"]["no_pose_pops"] = worst_step["deg"] < MAX_STEP_DEG
    if worst_step["deg"] >= MAX_STEP_DEG:
        result["failures"].append(
            f"{worst_step['bone']} jumps {worst_step['deg']:.1f} deg at frame {worst_step['frame']}"
            " (rotation-convention flip or a lost track)")
    if not moving:
        result["failures"].append(f"no bone rotates more than {MIN_BONE_DEG} deg")
    if result["gates"]["root_translates"] is False:
        result["failures"].append(
            f"root translation range {root_loc_range*1000:.2f} mm (< {MIN_ROOT_MM} mm): animation is in place")

    # Deformation: evaluate the dependency graph at sampled frames and measure vertex travel.
    depsgraph = bpy.context.evaluated_depsgraph_get()
    skinned = [m for m in meshes if any(mod.type == "ARMATURE" for mod in m.modifiers)]
    result["skinned_meshes"] = len(skinned)
    if not skinned:
        result["failures"].append("no mesh has an armature modifier")
        result["gates"]["skin_deforms"] = False
        return finish(result, args)

    start, end = int(scene.frame_start), int(scene.frame_end)
    samples = sorted({start, (start + end) // 2, end})
    probe = max(skinned, key=lambda m: len(m.data.vertices))
    per_frame = {}
    baseline = None
    rms_max = 0.0
    for frame in samples:
        scene.frame_set(frame)
        evaluated = probe.evaluated_get(depsgraph)
        mesh = evaluated.to_mesh()
        coords = [evaluated.matrix_world @ v.co for v in mesh.vertices]
        step = max(1, len(coords) // 4000)
        reduced = coords[::step]
        per_frame[frame] = len(reduced)
        if baseline is None:
            baseline = reduced
        else:
            deltas = [(a - b).length * 1000.0 for a, b in zip(reduced, baseline)]
            rms = math.sqrt(sum(d * d for d in deltas) / len(deltas))
            rms_max = max(rms_max, rms)
        evaluated.to_mesh_clear()
    result["probe_mesh"] = probe.name
    result["probe_vertices"] = len(probe.data.vertices)
    result["deform_rms_mm"] = round(rms_max, 2)
    result["gates"]["skin_deforms"] = rms_max >= MIN_MESH_RMS_MM
    if rms_max < MIN_MESH_RMS_MM:
        result["failures"].append(f"mesh deforms only {rms_max:.2f} mm (< {MIN_MESH_RMS_MM} mm)")

    # Keyframe coverage: gaps mean popped/held frames in the middle of the clip.
    keyed = sorted({int(p.co[0]) for fc in curves for p in fc.keyframe_points})
    if keyed:
        covered = keyed[-1] - keyed[0] + 1
        result["keyframes"] = len(keyed)
        result["keyframe_span"] = [keyed[0], keyed[-1]]
        result["keyframe_gaps"] = covered - len(keyed)
        result["gates"]["keyframes_contiguous"] = result["keyframe_gaps"] == 0
        if result["keyframe_gaps"]:
            result["failures"].append(
                f"{result['keyframe_gaps']} missing frames inside [{keyed[0]}, {keyed[-1]}]")

    return finish(result, args)


def finish(result: dict, args) -> int:
    result["ok"] = all(result["gates"].values()) and not result["failures"]
    if args.json:
        with open(args.json, "w", encoding="utf-8") as handle:
            json.dump(result, handle, indent=2)
    print("VERIFY_JSON:" + json.dumps(result))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
