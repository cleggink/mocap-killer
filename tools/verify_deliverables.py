"""Verify the animation deliverables: .blend integrity and .fbx round-trip.

Run twice:
  blender -b out/thanos_rigged.blend --python tools/verify_deliverables.py
  blender -b --factory-startup --python tools/verify_deliverables.py -- --fbx out/mocap_delivery/flowhmr_dropkick.fbx
"""
from __future__ import annotations

import json
import math
import sys

import bpy


def all_fcurves(act):
    curves = []
    legacy = getattr(act, "fcurves", None)
    if legacy is not None:
        curves.extend(legacy)
    for layer in getattr(act, "layers", []):
        for strip in layer.strips:
            for slot in getattr(act, "slots", []):
                if hasattr(strip, "channelbag"):
                    cb = strip.channelbag(slot)
                    if cb is not None:
                        curves.extend(cb.fcurves)
    return curves

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
fbx = None
if "--fbx" in argv:
    fbx = argv[argv.index("--fbx") + 1]

report: dict = {"mode": "fbx" if fbx else "blend", "checks": {}, "failures": []}


def check(name, condition, detail=None):
    report["checks"][name] = {"pass": bool(condition), "detail": detail}
    if not condition:
        report["failures"].append(name)


if fbx:
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    bpy.ops.import_scene.fbx(filepath=fbx)

armatures = [o for o in bpy.data.objects if o.type == "ARMATURE"]
meshes = [o for o in bpy.data.objects if o.type == "MESH"]
check("armature_present", len(armatures) == 1, [o.name for o in armatures])
rig = armatures[0] if armatures else None
check("bone_count", rig is not None and len(rig.data.bones) == 22,
      len(rig.data.bones) if rig else None)
check("mesh_parts", len(meshes) >= 20, len(meshes))
skinned = [o for o in meshes if any(m.type == "ARMATURE" for m in o.modifiers)]
check("skinned_meshes", len(skinned) == len(meshes), {"skinned": len(skinned), "total": len(meshes)})
action = rig.animation_data.action if rig and rig.animation_data else None
check("action_present", action is not None, action.name if action else None)
if action:
    curves = []
    legacy = getattr(action, "fcurves", None)
    if legacy is not None:
        curves.extend(legacy)
    for layer in getattr(action, "layers", []):
        for strip in layer.strips:
            for slot in getattr(action, "slots", []):
                if hasattr(strip, "channelbag"):
                    cb = strip.channelbag(slot)
                    if cb is not None:
                        curves.extend(cb.fcurves)
    dur = (action.frame_range[1] - action.frame_range[0]) / bpy.context.scene.render.fps
    report["frame_range"] = [round(v, 2) for v in action.frame_range]
    report["fps"] = bpy.context.scene.render.fps
    report["duration_s"] = round(dur, 3)
    report["fcurves"] = len(curves)
    bad = 0
    for fc in curves:
        for kp in fc.keyframe_points:
            if not all(math.isfinite(v) for v in (kp.co[0], kp.co[1])):
                bad += 1
    check("no_nan_keys", bad == 0, bad)
    check("duration_matches_source", abs(dur - 5.42) < 0.2, round(dur, 3))
    bones = {fc.data_path.split('"')[1] for fc in curves if 'pose.bones["' in fc.data_path}
    check("all_22_bones_animated", len(bones) == 22, len(bones))
if not fbx:
    rig = bpy.data.objects.get("ThanosRig")
    check("rig_present", rig is not None)
    check("bone_count", rig is not None and len(rig.data.bones) == 22,
          len(rig.data.bones) if rig else None)
    meshes = [o for o in bpy.data.objects if o.type == "MESH"]
    check("mesh_parts", len(meshes) == 21, len(meshes))
    mods = [o for o in meshes if any(m.type == "ARMATURE" and m.object == rig for m in o.modifiers)]
    check("all_meshes_skinned", len(mods) == len(meshes), {"skinned": len(mods), "total": len(meshes)})
    unweighted = 0
    for obj in meshes:
        idx = {vg.index for vg in obj.vertex_groups}
        for v in obj.data.vertices:
            if not any(g.group in idx for g in v.groups):
                unweighted += 1
    check("no_unweighted_vertices", unweighted == 0, unweighted)
    action = rig.animation_data.action if rig and rig.animation_data else None
    check("action_present", action is not None, action.name if action else None)

    # Keyframe contiguity: every integer frame in the range must be keyed, or the
    # exporter has to interpolate across a lost track.
    keyed_frames = set()
    for fc in (all_fcurves(action) if action else []):
        if "rotation_quaternion" in fc.data_path:
            keyed_frames.update(round(kp.co[0]) for kp in fc.keyframe_points)
    expected = set(range(int(action.frame_range[0]), int(action.frame_range[1]) + 1))
    missing = sorted(expected - keyed_frames)
    report["missing_key_frames"] = missing[:40]
    check("keyframes_contiguous", not missing, len(missing))

    # Motion continuity: per-frame rotation jumps reveal quaternion flips or
    # a switched tracking identity.
    dep0 = bpy.context.evaluated_depsgraph_get()
    prev = None
    worst = (0.0, "", 0)
    for frame in range(int(action.frame_range[0]), int(action.frame_range[1]) + 1):
        bpy.context.scene.frame_set(frame)
        dep0.update()
        current = {b.name: b.matrix.to_quaternion() for b in rig.pose.bones}
        if prev is not None:
            for name, quat in current.items():
                # Sign-invariant angular delta: q and -q are the same rotation, so
                # measure 2*acos(|dot|) instead of the wrapped .angle.
                dot = min(1.0, abs(prev[name].normalized().dot(quat.normalized())))
                delta = math.degrees(2.0 * math.acos(dot))
                if delta > worst[0]:
                    worst = (delta, name, frame)
        prev = current
    report["max_frame_rotation_deg"] = {"deg": round(worst[0], 1), "bone": worst[1], "frame": worst[2]}
    check("no_pose_pops", worst[0] < 45.0, f"{worst[1]} {worst[0]:.1f} deg at frame {worst[2]}")

    dep = bpy.context.evaluated_depsgraph_get()
    feet = []
    for frame in range(bpy.context.scene.frame_start, bpy.context.scene.frame_end + 1, 2):
        bpy.context.scene.frame_set(frame)
        dep.update()
        feet.append(min((rig.matrix_world @ rig.pose.bones[b].tail).z
                        for b in ("LeftToeBase", "RightToeBase")))
    feet_sorted = sorted(feet)
    p5, p95 = feet_sorted[len(feet_sorted) // 20], feet_sorted[-len(feet_sorted) // 20]
    report["foot_z"] = {"min": round(min(feet), 3), "p5": round(p5, 3), "max": round(max(feet), 3)}
    check("feet_on_ground", abs(p5) < 0.06, round(p5, 3))
    check("feet_lift_for_jump", max(feet) > 0.25, round(max(feet), 3))

print("VERIFY_JSON:" + json.dumps(report))
