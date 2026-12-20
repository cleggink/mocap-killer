#!/usr/bin/env python3
"""Measure a delivered motion inside Blender, i.e. the way a rigger receives it.

My own BVH reader is one implementation; the importer in Blender is another, and
the FBX is what a game rig actually consumes. This dumps per-frame world-space
joint heights from Blender for a .bvh or .fbx, so the two can be compared and so
the "hips 0.56 m / stature 1.1 m" style readings are confirmed by a second tool.

    blender -b --factory-startup --python tools/verify_motion_heights.py -- \
        out/mocap_delivery/flowhmr_dropkick.fbx 30 out/qa_visual/flowhmr_fbx_heights.json

Blender is Z-up: the reported `z` is height, `y` is depth. The script prints a
compact table and writes every frame to the JSON path.
"""

import json
import math
import sys

import bpy

argv = sys.argv[sys.argv.index("--") + 1:]
src, fps, out_path = argv[0], float(argv[1]), argv[2]

scene = bpy.context.scene
scene.render.fps = int(round(fps))
scene.render.fps_base = 1.0

if src.lower().endswith(".fbx"):
    bpy.ops.import_scene.fbx(filepath=src)
else:
    bpy.ops.import_anim.bvh(filepath=src, global_scale=1.0)

arms = [o for o in bpy.data.objects if o.type == "ARMATURE"]
if not arms:
    raise SystemExit("no armature imported from %s" % src)
arm = arms[0]

bones = arm.data.bones
lo, hi = 1, 1
if arm.animation_data and arm.animation_data.action:
    a, b = arm.animation_data.action.frame_range
    lo, hi = int(round(float(a))), int(round(float(b)))
else:
    hi = 100

want = {}
for name in ("Hips", "Head", "Neck", "LeftFoot", "RightFoot",
             "LeftToeBase", "RightToeBase", "LeftHand", "RightHand"):
    if name in arm.pose.bones:
        want[name] = arm.pose.bones[name]
missing = [n for n in ("Hips", "Head", "LeftFoot", "RightFoot") if n not in want]

rows = []
for f in range(lo, hi + 1):
    scene.frame_set(f)
    heights = {}
    for name, pb in want.items():
        world = arm.matrix_world @ pb.head
        heights[name] = [round(v, 4) for v in (world.x, world.y, world.z)]
    feet = [heights[n][2] for n in ("LeftFoot", "RightFoot") if n in heights]
    toes = [heights[n][2] for n in ("LeftToeBase", "RightToeBase") if n in heights]
    lowest = min(feet + toes) if (feet or toes) else float("nan")
    rows.append({
        "frame": f,
        "hips_z": heights["Hips"][2],
        "head_z": heights["Head"][2],
        "lowest_foot_z": round(lowest, 4),
        "stature_m": round(heights["Head"][2] - lowest, 4),
        "joints": heights,
    })

hips = [r["hips_z"] for r in rows]
stature = [r["stature_m"] for r in rows]
low = [r["lowest_foot_z"] for r in rows]
summary = {
    "source": src,
    "armature": arm.name,
    "bones": len(bones),
    "scene_fps": scene.render.fps,
    "frames": [lo, hi],
    "frame_count": len(rows),
    "missing_bones": missing,
    "hips_z_range": [round(min(hips), 4), round(max(hips), 4)],
    "lowest_foot_z_range": [round(min(low), 4), round(max(low), 4)],
    "stature_range": [round(min(stature), 4), round(max(stature), 4)],
    "rows": rows,
}
json.dump(summary, open(out_path, "w"), indent=1)

print("@@SRC %s" % src)
print("@@BONES %d  frames %d-%d @ %d fps  missing=%s"
      % (len(bones), lo, hi, scene.render.fps, missing))
print("@@HIPS %.3f .. %.3f m" % (min(hips), max(hips)))
print("@@LOWFOOT %.3f .. %.3f m" % (min(low), max(low)))
print("@@STATURE %.3f .. %.3f m" % (min(stature), max(stature)))
print("@@WRITTEN %s" % out_path)
print("frame  hips_z  head_z  lowfoot  stature")
step = max(1, len(rows) // 20)
for r in rows[::step]:
    print("%5d  %6.3f  %6.3f  %7.3f  %7.3f"
          % (r["frame"], r["hips_z"], r["head_z"], r["lowest_foot_z"], r["stature_m"]))
