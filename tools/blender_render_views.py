"""Render orthographic turnaround views of the Thanos glTF for inspection."""
import bpy
import math
import os
from mathutils import Vector

OUT = "/home/zero/Public/Project_mocap-killer/media/model_views"
os.makedirs(OUT, exist_ok=True)

for obj in list(bpy.data.objects):
    bpy.data.objects.remove(obj, do_unlink=True)

bpy.ops.import_scene.gltf(
    filepath="/home/zero/O3DE/Projects/Test/Assets/Characters/Thanos/thanos.gltf"
)

mins = Vector((1e9, 1e9, 1e9))
maxs = Vector((-1e9, -1e9, -1e9))
for obj in bpy.data.objects:
    if obj.type != "MESH":
        continue
    for corner in obj.bound_box:
        world = obj.matrix_world @ Vector(corner)
        mins = Vector((min(mins[i], world[i]) for i in range(3)))
        maxs = Vector((max(maxs[i], world[i]) for i in range(3)))
center = (mins + maxs) / 2
size = maxs - mins

scene = bpy.context.scene
scene.render.engine = "BLENDER_WORKBENCH"
scene.render.resolution_x = 512
scene.render.resolution_y = 640
scene.render.film_transparent = False
scene.display.shading.light = "STUDIO"
scene.display.shading.color_type = "MATERIAL"
scene.display.shading.show_cavity = True

cam_data = bpy.data.cameras.new("Cam")
cam_data.type = "ORTHO"
cam_data.ortho_scale = max(size.x, size.z) * 1.15
cam = bpy.data.objects.new("Cam", cam_data)
scene.collection.objects.link(cam)
scene.camera = cam

distance = max(size) * 3
views = {
    "front": (0.0, -distance, 0.0),
    "back": (0.0, distance, 0.0),
    "left": (-distance, 0.0, 0.0),
    "right": (distance, 0.0, 0.0),
    "three_quarter": (-distance * 0.7, -distance * 0.7, size.z * 0.5),
}

for name, offset in views.items():
    cam.location = center + Vector(offset)
    direction = center - cam.location
    cam.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
    scene.render.filepath = os.path.join(OUT, f"{name}.png")
    bpy.ops.render.render(write_still=True)
    print("rendered", name)
