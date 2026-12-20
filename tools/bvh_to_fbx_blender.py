"""BVH -> the catalogue character, baked, in Blender, exported as FBX. Stop there.

    blender -b --factory-startup --python tools/bvh_to_fbx_blender.py -- \
        [--bvh PATH] [--out out/mocap52/fbx_step] [--stills 1,30,60,90]

This is the conversion only: no O3DE project is touched, no asset is handed to the editor.
The deliverable is a scene a person can open and scrub -- character mesh, its 52-joint rig,
and one baked action -- plus the same thing as an FBX.

Why FBX and not the raw BVH: O3DE's EMotionFX plays a motion on an actor whose skeleton it
was built for. The BVH's 65 Mixamo joints are not that skeleton, so handing the BVH over
leaves the engine to reconcile two different rest orientations on every joint, which is how
a chest ends up facing inward and limbs twist on their own axes. Baking the motion onto the
character's own joints in Blender removes that question before anything reaches the engine.

Two details that are easy to get wrong and are checked in the output:

  * the scene fps is set to 30 *before* the bake. Blender's default 24 retimes the take and
    stretches 3.43 s of motion over 4.29 s (the same trap recorded for the dropkick FBX).
  * the FBX bake follows the *scene* frame range, not the action's. 104 frames is 3.47 s;
    left alone, Blender writes 250 frames and holds the last pose for five idle seconds.

The round-trip check at the end re-imports the FBX into a fresh scene and prints the bone
count, frame range and duration it actually carries, so "it exported" is not the claim.
"""

import json
import os
import sys

import bpy

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import build_mocap52 as B                                          # noqa: E402
import mocap52                                                     # noqa: E402

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []


def opt(flag, default):
    return argv[argv.index(flag) + 1] if flag in argv else default


BVH = opt("--bvh", B.BVH)
OUT = opt("--out", "out/mocap52/fbx_step")
BLEND = os.path.join(OUT, "block_character_baked.blend")
FBX = os.path.join(OUT, "block_character_baked.fbx")
STILLS = [int(v) for v in opt("--stills", "1,30,60,90,104").split(",")]

B.clean_scene()
scene = bpy.context.scene
# before the bake, not after: the action's keys and the scene's playback rate are read by
# the FBX writer, and a 24 fps scene writes a 24 fps take
scene.render.fps, scene.render.fps_base = 30, 1.0

take = mocap52.read_bvh(BVH)
print("SOURCE %s: %d joints, %d frames @ %.2f fps"
      % (os.path.basename(BVH), len(take["names"]), take["rows"].shape[0], take["fps"]),
      flush=True)

arm, mesh = B.load_rig(B.CATALOG)
mesh.hide_render = False
mesh.hide_viewport = False
rig = B.rig_arrays(arm)

result = mocap52.transfer(take, rig, roll=1.0, verbose=True)
result["bvh"] = BVH
action = B.apply_pose(arm, rig, result)
scene.frame_start, scene.frame_end = 1, result["frames"]
scene.render.fps = 30

print("BAKED action=%s  frames 1..%d  fps %d  %.3f s  rig %d joints  mesh %s (%d verts)"
      % (action.name, result["frames"], scene.render.fps,
         result["frames"] / float(scene.render.fps), len(rig["names"]), mesh.name,
         len(mesh.data.vertices)), flush=True)

# --- what a person opens: the character on a floor, framed, at frame 1 -----------------
os.makedirs(OUT, exist_ok=True)
bpy.ops.mesh.primitive_plane_add(size=6.0, location=(0.0, 0.0, 0.0))
floor = bpy.context.active_object
floor.name = "floor"
floor.data.materials.append(B.material("floor_mat", B.COL["ground"]))

# A camera in the file so F12 renders without setup. +Y is this character's front
# (tools/check_facing.py), so the camera sits there, slightly off-axis and above.
from mathutils import Vector                                          # noqa: E402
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
scene.render.resolution_x, scene.render.resolution_y = 640, 800
scene.render.image_settings.file_format = "PNG"
scene.frame_set(1)

# --- export: the settings the project's working FBX uses -------------------------------
bpy.ops.object.select_all(action="DESELECT")
arm.select_set(True)
mesh.select_set(True)
bpy.context.view_layer.objects.active = arm
bpy.ops.export_scene.fbx(
    filepath=os.path.abspath(FBX),
    use_selection=True,
    object_types={"ARMATURE", "MESH"},
    apply_scale_options="FBX_SCALE_ALL",
    axis_forward="-Z",
    axis_up="Y",
    bake_anim=True,
    bake_anim_use_all_actions=False,
    bake_anim_use_nla_strips=False,
    bake_anim_force_startend_keying=True,
    add_leaf_bones=False,
    use_mesh_modifiers=False,
    mesh_smooth_type="FACE",
    path_mode="AUTO",
    embed_textures=False,
)
print("EXPORTED %s (%d bytes)" % (os.path.abspath(FBX), os.path.getsize(FBX)), flush=True)

bpy.ops.wm.save_as_mainfile(filepath=os.path.abspath(BLEND))
print("BLEND %s (%d bytes)" % (os.path.abspath(BLEND), os.path.getsize(BLEND)), flush=True)

# stills for a quick look without opening the file
os.makedirs(os.path.join(OUT, "stills"), exist_ok=True)
for frame in STILLS:
    if 1 <= frame <= result["frames"]:
        scene.frame_set(frame)
        scene.render.filepath = os.path.join(OUT, "stills", "f_%03d.png" % frame)
        bpy.ops.render.render(write_still=True)
print("STILLS", STILLS, flush=True)
scene.frame_set(1)

report = dict(bvh=os.path.abspath(BVH), blend=os.path.abspath(BLEND), fbx=os.path.abspath(FBX),
              rig_joints=len(rig["names"]), mesh_verts=len(mesh.data.vertices),
              frames=result["frames"], fps=scene.render.fps,
              seconds=result["frames"] / float(scene.render.fps),
              action=action.name, metrics=result["metrics"])
with open(os.path.join(OUT, "report.json"), "w") as fh:
    json.dump(report, fh, indent=1)

# --- proof: what the FBX itself carries ------------------------------------------------
B.clean_scene()
scene = bpy.context.scene
scene.render.fps, scene.render.fps_base = 30, 1.0
bpy.ops.import_scene.fbx(filepath=os.path.abspath(FBX))
fbx_arm = next((o for o in bpy.data.objects if o.type == "ARMATURE"), None)
fbx_meshes = [o for o in bpy.data.objects if o.type == "MESH"]
act = fbx_arm.animation_data.action if fbx_arm and fbx_arm.animation_data else None
if fbx_arm is None:
    raise SystemExit("the exported FBX re-imported without an armature")
first, last = (int(round(v)) for v in act.frame_range) if act else (0, 0)
print("REIMPORT fbx: armature %r  bones %d  meshes %s  action %r  frames %d..%d  "
      "%.3f s at %d fps  armature scale %s"
      % (fbx_arm.name, len(fbx_arm.data.bones), [(m.name, len(m.data.vertices)) for m in fbx_meshes],
         act.name if act else None, first, last,
         (last - first + 1) / float(scene.render.fps), scene.render.fps,
         tuple(round(v, 4) for v in fbx_arm.matrix_world.to_scale())), flush=True)
print("DONE", flush=True)
