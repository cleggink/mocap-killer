"""The BVH step itself: source BVH retargeted onto the catalogue character *in Blender*,
skin visible, rendered as a movie.

    blender -b --factory-startup --python tools/render_bvh_step.py -- \
        [--bvh PATH] [--out out/mocap52/bvh_step]

This is the stage `tools/build_mocap52.py` renders as a skeleton sheet, with the mannequin
left visible (`mesh.hide_render = False` was the sheet's choice, not the transfer's) and the
per-frame pose baked to keyframes so the saved `.blend` plays in the viewport by itself.

Nothing here reads the delivered GLB: the mesh is the catalogue character and the motion is
`mocap52.transfer()`'s output, i.e. exactly what the GLB was exported from.
"""

import os
import sys

import bpy
from mathutils import Vector

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__))))
import build_mocap52 as B                                         # noqa: E402
import mocap52                                                    # noqa: E402

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
BVH = argv[argv.index("--bvh") + 1] if "--bvh" in argv else B.BVH
OUT = argv[argv.index("--out") + 1] if "--out" in argv else "out/mocap52/bvh_step"
BLEND = os.path.join(OUT, "block_bvh_step_skinned.blend")

B.clean_scene()
take = mocap52.read_bvh(BVH)
print("SOURCE %s: %d joints, %d frames @ %.3f fps"
      % (os.path.basename(BVH), len(take["names"]), take["rows"].shape[0], take["fps"]),
      flush=True)

arm, mesh = B.load_rig(B.CATALOG)
mesh.hide_render = False
mesh.hide_viewport = False
rig = B.rig_arrays(arm)
result = mocap52.transfer(take, rig, roll=1.0, verbose=True)
result["bvh"] = BVH
action = B.apply_pose(arm, rig, result)
print("BAKED action=%s frames 1..%d  rig %d joints  mesh %s (%d verts)"
      % (action.name, result["frames"], len(rig["names"]), mesh.name,
         len(mesh.data.vertices)), flush=True)

scene = bpy.context.scene
scene.frame_start, scene.frame_end = 1, result["frames"]
scene.render.fps = 30

bpy.ops.mesh.primitive_plane_add(size=6.0, location=(0.0, 0.0, 0.0))
floor = bpy.context.active_object
floor.name = "floor"
floor.data.materials.append(B.material("floor_mat", B.COL["ground"]))

# camera on +Y, the side tools/check_facing.py measures as this character's front
target = Vector((0.0, 0.0, 0.80))
cam_data = bpy.data.cameras.new("TakeCam")
cam_data.lens = 55.0
cam = bpy.data.objects.new("TakeCam", cam_data)
scene.collection.objects.link(cam)
cam.location = Vector((0.85, 3.15, 1.20))
cam.rotation_euler = (target - cam.location).to_track_quat("-Z", "Y").to_euler()
scene.camera = cam

scene.render.engine = "BLENDER_WORKBENCH"
sh = scene.display.shading
sh.light, sh.studio_light = "STUDIO", "rim.sl"
sh.color_type = "MATERIAL"
sh.show_shadows = True
sh.show_cavity = True
sh.cavity_type = "WORLD"
sh.background_type = "VIEWPORT"
sh.background_color = (0.055, 0.06, 0.075)
scene.display.render_aa = "8"
scene.view_settings.view_transform = "Standard"
scene.render.resolution_x, scene.render.resolution_y = 720, 900
scene.render.image_settings.file_format = "PNG"
scene.render.filepath = os.path.join(OUT, "frames", "f_")

os.makedirs(OUT, exist_ok=True)
bpy.ops.wm.save_as_mainfile(filepath=os.path.abspath(BLEND))
print("BLEND %s" % os.path.abspath(BLEND), flush=True)
bpy.ops.render.render(animation=True)
print("RENDERED %d frames to %s" % (result["frames"], scene.render.filepath), flush=True)
