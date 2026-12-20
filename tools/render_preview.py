"""Render preview stills / a movie from the built .blend.

Usage: blender -b out/thanos_rigged.blend --python tools/render_preview.py -- \
          --stills 1,45,90,140,190,240 --movie out/preview.mp4
"""
import argparse
import math
import os
import sys

import bpy
from mathutils import Vector

ROOT = "/home/zero/Public/Project_mocap-killer"
argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
parser = argparse.ArgumentParser()
parser.add_argument("--stills", default="")
parser.add_argument("--movie", default="")
parser.add_argument("--outdir", default=f"{ROOT}/media/anim_frames")
parser.add_argument("--width", type=int, default=640)
parser.add_argument("--height", type=int, default=800)
parser.add_argument("--percent", type=int, default=100)
parser.add_argument("--follow", action="store_true", help="close-up camera that tracks the hips")
args = parser.parse_args(argv)

os.makedirs(args.outdir, exist_ok=True)
scene = bpy.context.scene

# Collapse any leftover mesh-level animation so the rig drives everything.
for obj in bpy.data.objects:
    if obj.type == "MESH" and obj.animation_data:
        obj.animation_data_clear()

# Floor
if "QAFloor" not in bpy.data.objects:
    bpy.ops.mesh.primitive_plane_add(size=14, location=(0, 0, 0))
    floor = bpy.context.active_object
    floor.name = "QAFloor"
    mat = bpy.data.materials.new("FloorMat")
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (0.18, 0.18, 0.2, 1)
    bsdf.inputs["Roughness"].default_value = 0.75
    floor.data.materials.append(mat)

# Lights
if "QASun" not in bpy.data.objects:
    sun = bpy.data.objects.new("QASun", bpy.data.lights.new("QASun", type="SUN"))
    sun.data.energy = 3.0
    sun.rotation_euler = (math.radians(55), 0, math.radians(35))
    scene.collection.objects.link(sun)
    key = bpy.data.objects.new("QAKey", bpy.data.lights.new("QAKey", type="AREA"))
    key.data.energy = 400
    key.data.size = 4
    key.location = (-2.5, -3.0, 3.0)
    key.rotation_euler = (math.radians(55), 0, math.radians(-35))
    scene.collection.objects.link(key)

world = bpy.data.worlds.get("QAWorld") or bpy.data.worlds.new("QAWorld")
scene.world = world
world.use_nodes = True
world.node_tree.nodes["Background"].inputs[0].default_value = (0.05, 0.06, 0.09, 1)
world.node_tree.nodes["Background"].inputs[1].default_value = 1.0

# Camera: 3/4 front view, framed on the animated bounds.
rig = bpy.data.objects["ThanosRig"]
cam = bpy.data.objects.get("QACam")
if cam is None:
    cam_data = bpy.data.cameras.new("QACam")
    cam_data.lens = 50
    cam = bpy.data.objects.new("QACam", cam_data)
    scene.collection.objects.link(cam)
scene.camera = cam

# Root motion range over the whole clip (frame-by-frame evaluation).
dep = bpy.context.evaluated_depsgraph_get()
minv = Vector((1e9, 1e9, 1e9))
maxv = Vector((-1e9, -1e9, -1e9))
for frame in range(scene.frame_start, scene.frame_end + 1, 4):
    scene.frame_set(frame)
    dep.update()
    for name in ("Hips",):
        m = rig.matrix_world @ rig.pose.bones[name].matrix
        p = m.translation
        minv = Vector((min(minv[i], p[i]) for i in range(3)))
        maxv = Vector((max(maxv[i], p[i]) for i in range(3)))
center = (minv + maxv) / 2
span = max((maxv - minv).x, 1.2)
cam.location = center + Vector((-span * 1.35 - 1.2, -span * 1.9 - 1.6, 0.35))
target = center + Vector((0, 0, 0.1))
cam.rotation_euler = (target - cam.location).to_track_quat("-Z", "Y").to_euler()

scene.render.engine = "BLENDER_EEVEE"
scene.render.resolution_x = args.width
scene.render.resolution_y = args.height
scene.render.resolution_percentage = args.percent
scene.render.image_settings.file_format = "PNG"
try:
    scene.eevee.taa_render_samples = 16
except Exception:
    pass

def place_follow_camera(frame: int):
    scene.frame_set(frame)
    dep.update()
    hips = rig.matrix_world @ rig.pose.bones["Hips"].matrix.translation
    cam.location = hips + Vector((-1.35, -2.35, 0.55))
    cam.rotation_euler = ((hips + Vector((0, 0, 0.12))) - cam.location).to_track_quat("-Z", "Y").to_euler()


if args.stills:
    for token in args.stills.split(","):
        frame = int(token)
        if args.follow:
            place_follow_camera(frame)
        else:
            scene.frame_set(frame)
        scene.render.filepath = os.path.join(args.outdir, f"still_{frame:04d}.png")
        bpy.ops.render.render(write_still=True)
        print("STILL", frame)

if args.movie:
    scene.render.image_settings.file_format = "PNG"
    if args.follow:
        # Track the hips with a smoothed camera so the character fills the frame.
        target = None
        for frame in range(scene.frame_start, scene.frame_end + 1):
            scene.frame_set(frame)
            dep.update()
            hips = rig.matrix_world @ rig.pose.bones["Hips"].matrix.translation
            target = hips.copy() if target is None else target.lerp(hips, 0.10)
            cam.location = target + Vector((-1.45, -2.55, 0.45))
            cam.rotation_euler = ((target + Vector((0, 0, 0.1))) - cam.location).to_track_quat("-Z", "Y").to_euler()
            scene.render.filepath = os.path.join(args.outdir, f"seq_{frame:04d}.png")
            bpy.ops.render.render(write_still=True)
    else:
        scene.render.filepath = os.path.join(args.outdir, "seq_")
        bpy.ops.render.render(animation=True)
    print("SEQUENCE_DONE", args.outdir)
