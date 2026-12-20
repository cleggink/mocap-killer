"""Render the delivered GLB's skinned mesh from both sides, with the data's own front arrow.

    blender -b --factory-startup --python tools/render_facing_mesh.py -- \
        [--glb PATH] [--frames 1,30] [--out out/facing]

The catalogue character's rest pose puts its toes on +Y, so +Y is the front by definition
(tools/check_facing.py prints the same measurement for every stage). A camera at +Y
therefore looks the character in the face. This renders one column per camera side so a
"which way is it facing" question can be answered by looking, not by argument.
"""

import os
import sys

import bpy
import numpy as np
from mathutils import Vector

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
GLB = argv[argv.index("--glb") + 1] if "--glb" in argv else "out/mocap52/block_52j_69h.glb"
OUT = argv[argv.index("--out") + 1] if "--out" in argv else "out/facing"
FRAMES = [int(v) for v in (argv[argv.index("--frames") + 1] if "--frames" in argv else "1,30").split(",")]

bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.context.scene.render.fps = 30
bpy.ops.import_scene.gltf(filepath=GLB)
arm = next(o for o in bpy.data.objects if o.type == "ARMATURE")
mesh = next(o for o in bpy.data.objects if o.type == "MESH" and o.name == "Mannequin")
for obj in list(bpy.data.objects):
    if obj.type == "MESH" and obj is not mesh:
        bpy.data.objects.remove(obj, do_unlink=True)

scene = bpy.context.scene
scene.render.engine = "BLENDER_WORKBENCH"
sh = scene.display.shading
sh.light, sh.studio_light = "STUDIO", "rim.sl"
sh.color_type = "MATERIAL"
sh.show_shadows = True
sh.background_type = "VIEWPORT"
sh.background_color = (0.07, 0.08, 0.10)
scene.display.render_aa = "8"
scene.view_settings.view_transform = "Standard"
scene.render.resolution_x, scene.render.resolution_y = 520, 620
scene.render.image_settings.file_format = "PNG"

cam_data = bpy.data.cameras.new("Cam")
cam_data.type = "ORTHO"
cam_data.ortho_scale = 2.25
cam = bpy.data.objects.new("Cam", cam_data)
scene.collection.objects.link(cam)
scene.camera = cam

# front arrow: toes point +Y in this character's own space, so the arrow is drawn from the
# pelvis along the measured toe direction, on the floor beside the figure
bpy.context.scene.frame_set(FRAMES[0])
bpy.context.view_layer.update()
pts = {b.name: (arm.matrix_world @ b.head) for b in arm.pose.bones}
toes = np.mean([np.asarray(pts["DEF-toe.L"]) - np.asarray(pts["DEF-foot.L"]),
                np.asarray(pts["DEF-toe.R"]) - np.asarray(pts["DEF-foot.R"])], axis=0)
front = Vector((toes[0], toes[1], 0.0)).normalized()
print("FRONT_VECTOR %s  faces %s" % (tuple(round(v, 3) for v in front),
                                     "+Y (correct)" if front.y > 0 else "-Y (backwards)"))

# The two views are one 180 deg turn about the vertical axis through the figure, so the
# offset negates in *both* x and y. Negating y alone leaves the camera on the same x side and
# returns a mirrored three-quarter view, not the opposite side.
os.makedirs(OUT, exist_ok=True)
target = Vector((0.0, 0.0, 0.95))
for label, sign in (("front_view_from_+Y", +1.0), ("back_view_from_-Y", -1.0)):
    cam.location = target + Vector((0.35, 6.0, 0.0)) * sign
    cam.rotation_euler = (target - cam.location).to_track_quat("-Z", "Y").to_euler()
    for f in FRAMES:
        scene.frame_set(f)
        scene.render.filepath = os.path.join(OUT, "%s_f%03d.png" % (label, f))
        bpy.ops.render.render(write_still=True)
        print("RENDERED", scene.render.filepath, flush=True)
