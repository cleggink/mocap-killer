"""Render one lit, coloured MP4 per retargeted clip.

O3DE tears the skin for every clip we converted into it (see the "engine video"
section of docs/RIGGING_PLAN.md), so the clip videos are rendered from the same
rig the O3DE actor was built from. Workbench with material colours and studio
lighting keeps it fast enough to render all 99 clips in one pass.

    blender -b --factory-startup --python tools/render_clip_mp4.py -- OUTDIR
"""

import math
import os
import shutil
import subprocess
import sys

import bpy

BLEND = "/home/zero/Public/Project_mocap-killer/out/mixamo_review/base_character_mixamo.blend"
outdir = sys.argv[-1]
os.makedirs(outdir, exist_ok=True)

bpy.ops.wm.open_mainfile(filepath=BLEND)

scene = bpy.context.scene
arm = next(o for o in bpy.data.objects if o.type == "ARMATURE")

scene.render.engine = "BLENDER_WORKBENCH"
shading = scene.display.shading
shading.light = "STUDIO"
shading.color_type = "MATERIAL"
shading.show_shadows = True
scene.display.render_aa = "5"
scene.render.resolution_x = 384
scene.render.resolution_y = 512
scene.render.resolution_percentage = 100
scene.render.image_settings.file_format = "PNG"
scene.render.fps = 12
scene.frame_step = 2
shading.background_type = "VIEWPORT"
shading.background_color = (0.09, 0.10, 0.12)
scene.view_settings.view_transform = "Standard"

# a three-quarter camera that frames a 1.8 m figure from the front
cam_data = bpy.data.cameras.get("ClipCam") or bpy.data.cameras.new("ClipCam")
cam = bpy.data.objects.get("ClipCam")
if cam is None:
    cam = bpy.data.objects.new("ClipCam", cam_data)
    scene.collection.objects.link(cam)
cam_data.lens = 55
cam.location = (2.6, -4.2, 1.55)
cam.rotation_euler = (math.radians(84.0), 0.0, math.radians(31.7))
scene.camera = cam

lights = []
for name, energy, angle, rot in (
        ("KeyLight", 3.0, math.radians(8), (math.radians(55), 0.0, math.radians(35))),
        ("FillLight", 1.2, math.radians(20), (math.radians(70), 0.0, math.radians(-60)))):
    data = bpy.data.lights.get(name) or bpy.data.lights.new(name, type="SUN")
    data.energy = energy
    data.angle = angle
    obj = bpy.data.objects.get(name)
    if obj is None:
        obj = bpy.data.objects.new(name, data)
        scene.collection.objects.link(obj)
    obj.rotation_euler = rot
    lights.append(obj)

# a coloured ground so the clip is not a floating figure on black
if "ClipGround" not in bpy.data.objects:
    mesh = bpy.data.meshes.new("ClipGround")
    mesh.from_pydata([(-6, -6, 0), (6, -6, 0), (6, 6, 0), (-6, 6, 0)], [], [(0, 1, 2, 3)])
    mesh.update()
    ground = bpy.data.objects.new("ClipGround", mesh)
    mat = bpy.data.materials.new("ClipGroundMat")
    mat.diffuse_color = (0.22, 0.25, 0.30, 1.0)
    ground.data.materials.append(mat)
    scene.collection.objects.link(ground)

def channelbags(action):
    bags = []
    for layer in getattr(action, "layers", []):
        for strip in getattr(layer, "strips", []):
            bags.extend(getattr(strip, "channelbags", []))
    return bags


def action_range(action):
    """Keyframe extent of the action itself.

    `action.frame_range` collapses to (1, 1) for actions whose slot is not the
    one Blender considers active, which silently rendered single-frame clips.
    """
    keys = []
    if hasattr(action, "fcurves") and len(action.fcurves):
        for fc in action.fcurves:
            keys.extend(kp.co[0] for kp in fc.keyframe_points)
    else:
        for bag in channelbags(action):
            for fc in bag.fcurves:
                keys.extend(kp.co[0] for kp in fc.keyframe_points)
    if not keys:
        return 1, 1
    return int(min(keys)), int(max(keys))


arm.animation_data_create()
names = sorted(a.name for a in bpy.data.actions)
print("CLIPS", len(names), flush=True)

for i, name in enumerate(names, 1):
    if os.path.exists(os.path.join(outdir, name + ".mp4")) and \
            os.path.getsize(os.path.join(outdir, name + ".mp4")) > 20000:
        print("SKIP %d/%d %s" % (i, len(names), name), flush=True)
        continue
    action = bpy.data.actions[name]
    arm.animation_data.action = action
    try:
        if action.slots:
            arm.animation_data.action_slot = action.slots[0]
    except AttributeError:
        pass
    start, end = action_range(action)
    scene.frame_start, scene.frame_end = start, end
    frames_dir = os.path.join(outdir, "_frames", name)
    shutil.rmtree(frames_dir, ignore_errors=True)
    os.makedirs(frames_dir)
    scene.render.filepath = os.path.join(frames_dir, "f_")
    bpy.ops.render.render(animation=True)
    mp4 = os.path.join(outdir, name + ".mp4")
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-framerate", "12",
                    "-i", os.path.join(frames_dir, "f_%04d.png"),
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "20", mp4],
                   check=False)
    shutil.rmtree(frames_dir, ignore_errors=True)
    print("RENDERED %d/%d %s frames=%d-%d" % (i, len(names), name, start, end), flush=True)

print("DONE", flush=True)
