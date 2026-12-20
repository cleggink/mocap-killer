"""Render the Tekken BVH's own poses as a stick figure, with no retarget in the way.

    blender -b --factory-startup --python tools/render_tekken_stick.py -- \
        --bvh "BRYAN/slot24_mv2800_attack_090f.bvh" --frames 1,15,30,45,60,75 \
        --out out/tekken/stick

A sphere at every joint and a thin cylinder for every bone, sized by anatomy, in the take's own
world frame. This is the question "is this animation sane?" answered from the file rather than
from a transfer: the same numbers the retarget consumes, drawn.
"""

from __future__ import annotations

import argparse
import math
import os
import sys

import bpy
import numpy as np
from mathutils import Vector

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import build_mocap52 as B                                          # noqa: E402

TAKE_DIR = "/home/zero/Public/asset-catalog/Tekken/Tekken 3"
RADIUS = dict(root=0.06, pelvis=0.07, chest=0.07, head=0.085,
              shoulder_r=0.04, shoulder_l=0.04, upperarm_r=0.035, upperarm_l=0.035,
              forearm_r=0.03, forearm_l=0.03, hand_r=0.035, hand_l=0.035,
              thigh_r=0.045, thigh_l=0.045, shin_r=0.035, shin_l=0.035,
              foot_r=0.04, foot_l=0.04)
BONES = [("root", "chest"), ("root", "pelvis"), ("chest", "head"),
         ("chest", "shoulder_r"), ("shoulder_r", "upperarm_r"),
         ("upperarm_r", "forearm_r"), ("forearm_r", "hand_r"),
         ("chest", "shoulder_l"), ("shoulder_l", "upperarm_l"),
         ("upperarm_l", "forearm_l"), ("forearm_l", "hand_l"),
         ("pelvis", "thigh_r"), ("thigh_r", "shin_r"), ("shin_r", "foot_r"),
         ("pelvis", "thigh_l"), ("thigh_l", "shin_l"), ("shin_l", "foot_l")]

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
ap = argparse.ArgumentParser()
ap.add_argument("--bvh", required=True)
ap.add_argument("--frames", default="1")
ap.add_argument("--out", default="out/tekken/stick")
ap.add_argument("--width", type=int, default=360)
ap.add_argument("--height", type=int, default=460)
args = ap.parse_args(argv)
BVH = args.bvh if os.path.isabs(args.bvh) else os.path.join(TAKE_DIR, args.bvh)
OUT = os.path.abspath(args.out)
os.makedirs(OUT, exist_ok=True)

B.clean_scene()
scene = bpy.context.scene
scene.render.fps, scene.render.fps_base = 60, 1.0
bpy.ops.import_anim.bvh(filepath=BVH, use_fps_scale=False, global_scale=1.0)
arm = next(o for o in bpy.data.objects if o.type == "ARMATURE")

# spheres, one per joint, and a cylinder per bone
spheres = {}
for name in RADIUS:
    bpy.ops.mesh.primitive_uv_sphere_add(radius=RADIUS[name], segments=12, ring_count=8,
                                         location=(0, 0, 0))
    ob = bpy.context.active_object
    ob.name = "j_" + name
    ob.data.materials.append(B.material("joint", (0.90, 0.55, 0.15, 1.0)))
    spheres[name] = ob
rods = []
for a, b in BONES:
    bpy.ops.mesh.primitive_cylinder_add(radius=0.017, depth=1.0, vertices=8, location=(0, 0, 0))
    ob = bpy.context.active_object
    ob.name = "b_%s_%s" % (a, b)
    ob.data.materials.append(B.material("bone", (0.85, 0.85, 0.88, 1.0)))
    rods.append((a, b, ob))

# the whole figure is 1,059 units tall; this is a presentation, so metres
bpy.ops.mesh.primitive_plane_add(size=40.0, location=(0, 0, 0))
floor = bpy.context.active_object
floor.name = "floor"
floor.data.materials.append(B.material("floor_mat", B.COL["ground"]))

cam_data = bpy.data.cameras.new("StickCam")
cam_data.type = "ORTHO"
cam_data.ortho_scale = 2.6
cam = bpy.data.objects.new("StickCam", cam_data)
scene.collection.objects.link(cam)
cam.location = Vector((0.55, -1.0, 0.12)).normalized() * 14.0
cam.rotation_euler = (Vector((0, 0, 1.0)) - cam.location).to_track_quat("-Z", "Y").to_euler()
scene.camera = cam

scene.render.engine = "BLENDER_WORKBENCH"
sh = scene.display.shading
sh.light, sh.studio_light = "STUDIO", "rim.sl"
sh.color_type = "MATERIAL"
sh.show_shadows = sh.show_cavity = True
sh.cavity_type = "WORLD"
sh.background_type = "VIEWPORT"
sh.background_color = (0.055, 0.06, 0.075)
scene.display.render_aa = "8"
scene.view_settings.view_transform = "Standard"
r = scene.render
r.resolution_x, r.resolution_y = args.width, args.height
r.image_settings.file_format = "PNG"
r.image_settings.color_mode = "RGB"
r.use_stamp = True
r.use_stamp_note = True
r.stamp_note_text = os.path.basename(BVH)
r.use_stamp_frame = True
r.use_stamp_date = r.use_stamp_time = r.use_stamp_render_time = False
r.use_stamp_scene = r.use_stamp_camera = r.use_stamp_filename = False
r.use_stamp_lens = r.use_stamp_marker = r.use_stamp_memory = r.use_stamp_hostname = False
r.stamp_font_size = 16
r.stamp_background = (0.0, 0.0, 0.0, 0.6)

SCALE = 1059.0 / 1.8          # the take's units per metre, from its own stature


def joints_in_blender(frame):
    """Joint positions for one frame, in metres, Y-down flipped to Z-up."""
    scene.frame_set(frame)
    bpy.context.view_layer.update()
    p = {b.name: np.array((arm.matrix_world @ arm.pose.bones[b.name].matrix).translation) / SCALE
         for b in arm.data.bones}
    return {k: np.array([v[0], -v[2], -v[1]]) for k, v in p.items()}


# The take's root sits ~1.8 m above its own ankles in these files, so the figure has to be
# placed, not just drawn: frame 1's ankles go to z = 0 and its hips to x = y = 0.
_first = joints_in_blender(1)
_ank = 0.5 * (_first["foot_l"] + _first["foot_r"])
_hip = 0.5 * (_first["thigh_l"] + _first["thigh_r"])
OFFSET = np.array([_hip[0], _hip[1], _ank[2]])
print("PLACED on frame 1: offset %s (m)" % np.round(OFFSET, 3).tolist(), flush=True)

for f in [int(v) for v in args.frames.split(",") if v.strip()]:
    scene.frame_set(f)
    bpy.context.view_layer.update()
    p = joints_in_blender(f)
    p = {k: v - OFFSET for k, v in p.items()}
    for name, ob in spheres.items():
        ob.location = Vector(p[name])
    for a, b, ob in rods:
        va, vb = p[a], p[b]
        d = vb - va
        n = np.linalg.norm(d)
        ob.location = Vector((va + vb) * 0.5)
        ob.scale = (1.0, 1.0, max(n, 1e-4))
        if n > 1e-6:
            ob.rotation_mode = "QUATERNION"
            ob.rotation_quaternion = Vector(d / n).to_track_quat("Z", "Y")
    r.filepath = os.path.join(OUT, "stick_%04d.png" % f)
    bpy.ops.render.render(write_still=True)
    print("STICK frame %d -> %s" % (f, r.filepath), flush=True)
