"""Re-import a delivered FBX into a clean scene and render it, to separate export from import.

The take looks correct inside its own .blend and deformed inside O3DE. The .blend proves
nothing about the file, because Blender's viewport is reading the same scene state that
produced the export. This script throws that state away: factory settings, import the FBX,
and render it from an auto-framed camera. If the figure is correct here, the FBX is
self-consistent and the deformation is introduced by the engine's import; if it balloons
the same way, the export is at fault.

    blender -b --factory-startup --python tools/fbx_roundtrip.py -- \
        --fbx out/mocap52/fbx_bake_twbase/block_character_baked_action.fbx \
        --out /tmp/roundtrip --frames 2,31,61,91,105
"""

from __future__ import annotations

import argparse
import math
import os
import sys

import bpy
from mathutils import Vector

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
ap = argparse.ArgumentParser()
ap.add_argument("--fbx", required=True)
ap.add_argument("--out", default="/tmp/roundtrip")
ap.add_argument("--frames", default="2,31,61,91,105")
ap.add_argument("--width", type=int, default=640)
ap.add_argument("--height", type=int, default=800)
args = ap.parse_args(argv)

out_dir = os.path.abspath(args.out)
os.makedirs(out_dir, exist_ok=True)

bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.fbx(filepath=os.path.abspath(args.fbx))

arm = next((o for o in bpy.data.objects if o.type == "ARMATURE"), None)
mesh = next((o for o in bpy.data.objects if o.type == "MESH"), None)
if arm is None or mesh is None:
    raise SystemExit("no armature/mesh in %s" % (args.fbx,))

action = arm.animation_data.action if arm.animation_data else None
print("IMPORTED armature=%r bones=%d mesh=%r verts=%d action=%r range=%s"
      % (arm.name, len(arm.data.bones), mesh.name, len(mesh.data.vertices),
         action.name if action else None, tuple(action.frame_range) if action else None))
print("ARM_SCALE", tuple(round(v, 6) for v in arm.scale),
      "MESH_SCALE", tuple(round(v, 6) for v in mesh.scale))
print("MODIFIERS", [(m.type, getattr(m, "use_deform_preserve_volume", None)) for m in mesh.modifiers])

scene = bpy.context.scene
scene.render.engine = "BLENDER_EEVEE"
scene.render.resolution_x = args.width
scene.render.resolution_y = args.height
scene.render.film_transparent = False

# floor so contact reads
bpy.ops.mesh.primitive_plane_add(size=8.0, location=(0.0, 0.0, 0.0))
floor = bpy.context.object
floor.name = "floor"
mat = bpy.data.materials.new("floor_mat")
mat.diffuse_color = (0.22, 0.22, 0.24, 1.0)
floor.data.materials.append(mat)

cam_data = bpy.data.cameras.new("Cam")
cam = bpy.data.objects.new("Cam", cam_data)
scene.collection.objects.link(cam)
scene.camera = cam

light_data = bpy.data.lights.new("Key", type="SUN")
light_data.energy = 4.0
light = bpy.data.objects.new("Key", light_data)
light.rotation_euler = (math.radians(55), 0.0, math.radians(30))
scene.collection.objects.link(light)

world = bpy.data.worlds.new("W")
world.use_nodes = True
world.node_tree.nodes["Background"].inputs[0].default_value = (0.35, 0.37, 0.4, 1.0)
scene.world = world


def bounds():
    deps = bpy.context.evaluated_depsgraph_get()
    lo = Vector((1e9, 1e9, 1e9))
    hi = Vector((-1e9, -1e9, -1e9))
    for ob in (mesh, ):
        ev = ob.evaluated_get(deps)
        me = ev.to_mesh()
        for v in me.vertices:
            w = ev.matrix_world @ v.co
            for i in range(3):
                lo[i] = min(lo[i], w[i])
                hi[i] = max(hi[i], w[i])
        ev.to_mesh_clear()
    return lo, hi


for frame in [int(f) for f in args.frames.split(",")]:
    scene.frame_set(frame)
    bpy.context.view_layer.update()
    lo, hi = bounds()
    centre = (lo + hi) * 0.5
    height = max(hi.z - lo.z, 1e-3)
    dist = height * 2.6
    cam.location = (centre.x, centre.y - dist, centre.z + height * 0.12)
    direction = centre - cam.location
    cam.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
    cam_data.lens = 50.0
    scene.render.filepath = os.path.join(out_dir, "f_%03d.png" % frame)
    bpy.ops.render.render(write_still=True)
    print("STILL f_%03d bbox_z %.3f..%.3f height %.3f size %.2fx%.2f"
          % (frame, lo.z, hi.z, height, hi.x - lo.x, hi.y - lo.y))
