"""Strip the skin: the baked take as bones only, saved for review and rendered as stills.

    blender -b out/mocap52/fbx_step/block_character_baked.blend \
        --python tools/render_bones_only.py -- [--out out/mocap52/fbx_step]

Two different things come out of the same run, because a review needs both:

  * `block_character_bones.blend` -- the saved scene with the character mesh hidden and the
    armature drawn in front in octahedral view, so the window shows only bones and the
    timeline still scrubs the same baked action.
  * `stills_bones/f_*.png` and `strip_bones.png` -- an armature is not a renderable object,
    so these are sticks built from the rig's own per-frame bone heads and tails: what the
    action actually does, independent of any skin weights.

Every frame is read from the baked action in the file it is handed, not recomputed from the
BVH, so what the stills show is what the saved scene plays.
"""

import os
import sys

import bpy
import numpy as np
from mathutils import Vector

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import build_mocap52 as B                                          # noqa: E402

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
OUT = argv[argv.index("--out") + 1] if "--out" in argv else "out/mocap52/fbx_step"
STILLS = [1, 30, 60, 90, 104]

scene = bpy.context.scene
arm = next(o for o in bpy.data.objects if o.type == "ARMATURE")
mesh = next(o for o in bpy.data.objects if o.type == "MESH" and o.parent is arm)
action = arm.animation_data.action if arm.animation_data else None
if action is None:
    raise SystemExit("the armature carries no action")

bones = list(arm.data.bones)
index = {b.name: i for i, b in enumerate(bones)}
names = [b.name for b in bones]
parents = [index[b.parent.name] if b.parent else -1 for b in bones]
frames = scene.frame_end - scene.frame_start + 1
print("SCENE %s: action %r  frames %d..%d @ %d fps  %d bones  mesh %s (%d verts)"
      % (os.path.basename(bpy.data.filepath), action.name, scene.frame_start, scene.frame_end,
         scene.render.fps, len(bones), mesh.name, len(mesh.data.vertices)), flush=True)

# --- per-frame bone heads and tails, in world space ------------------------------------
head = np.zeros((frames, len(bones), 3))
tail = np.zeros((frames, len(bones), 3))
mw = arm.matrix_world.copy()
for i, frame in enumerate(range(scene.frame_start, scene.frame_end + 1)):
    scene.frame_set(frame)
    for j, b in enumerate(bones):
        pb = arm.pose.bones[b.name]
        head[i, j] = np.array(mw @ pb.head)
        tail[i, j] = np.array(mw @ pb.tail)
reach = float(np.abs(head[..., 2]).max())
print("POSED frame 1 hips (%.3f %.3f %.3f), head (%.3f %.3f %.3f); max |z| over the take %.3f m"
      % (*head[0, index["DEF-hips"]], *head[0, index["DEF-head"]], reach), flush=True)

# --- interactive: the saved scene, mesh hidden, bones in front -------------------------
mesh.hide_render = True
mesh.hide_viewport = True
arm.show_in_front = True
arm.data.display_type = "OCTAHEDRAL"
arm.data.show_axes = False
arm.data.show_names = False
for pb in arm.pose.bones:
    pb.bone.show_wire = False
scene.frame_set(scene.frame_start)

# --- stills: sticks built from those arrays -------------------------------------------
cyl_mesh, sph_mesh = B.shared_meshes()
figure = B.Figure("bones", names, parents, head, tail, cyl_mesh, sph_mesh,
                  bone_rgba=(0.95, 0.72, 0.20, 1.0), joint_rgba=(1.0, 0.95, 0.80, 1.0),
                  handle_rgba=(1.0, 1.0, 1.0, 1.0), radius=1.0)
B.banner("bones only  %d joints  %d frames @ %d fps" % (len(bones), frames, scene.render.fps),
         (0.0, 0.0, 2.0), 0.075, (1.0, 0.85, 0.45, 1.0), "ban_bones")

target = Vector((0.0, 0.0, 0.85))
cam_data = bpy.data.cameras.new("BonesCam")
cam_data.lens = 55.0
cam = bpy.data.objects.new("BonesCam", cam_data)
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

outdir = os.path.join(OUT, "stills_bones")
os.makedirs(outdir, exist_ok=True)
for frame in STILLS:
    if scene.frame_start <= frame <= scene.frame_end:
        figure.update(frame - scene.frame_start)
        scene.render.filepath = os.path.join(outdir, "f_%03d.png" % frame)
        bpy.ops.render.render(write_still=True)
        print("STILL", frame, flush=True)

# --- save the review scene without the render-only sticks -----------------------------
for obj in list(bpy.data.objects):
    if obj.name.startswith(("bones_", "ban_", "BonesCam")):
        bpy.data.objects.remove(obj, do_unlink=True)
scene.camera = None
scene.frame_set(scene.frame_start)
blend = os.path.join(OUT, "block_character_bones.blend")
bpy.ops.wm.save_as_mainfile(filepath=os.path.abspath(blend))
print("BLEND %s (%d bytes)" % (os.path.abspath(blend), os.path.getsize(blend)), flush=True)
print("LEFT IN SCENE", sorted(o.name for o in bpy.data.objects), flush=True)
print("DONE", flush=True)
