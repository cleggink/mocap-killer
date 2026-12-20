"""Render the delivered Quaternius GLB's own clip to a video.

    blender -b --factory-startup --python tools/render_quaternius_clip.py -- \
        [--glb out/mocap52/fused52_quaternius/quaternius_fused52.glb] \
        [--out out/mocap52/fused52_quaternius/quaternius_fused52.mp4] [--stills]

The subject is the **exported GLB**, not the Blender scene that produced it: the file is imported
again, its single action drives the skeleton, and the frames come off the deformed meshes. So the
video cannot show motion the delivered file does not contain.

Framing is measured, not guessed: the meshes' bounds are sampled across the clip and the orthographic
camera is centred on their midpoint, because this take carries its own root travel and a camera parked
on the origin clips the character at one end of the 36 s. `--stills` renders three frames and stops,
to look before paying for 1,083.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys

import bpy
import numpy as np
from mathutils import Vector

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import build_mocap52 as B                                          # noqa: E402

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
ap = argparse.ArgumentParser()
ap.add_argument("--glb", default="out/mocap52/fused52_quaternius/quaternius_fused52.glb",
                help="a GLB to import (its own action drives the clip)")
ap.add_argument("--blend", default=None,
                help="instead of --glb: a blend whose scene already holds the keyed action "
                     "(tools/build_peach_fused52.py writes one)")
ap.add_argument("--out", default="out/mocap52/fused52_quaternius/quaternius_fused52.mp4")
ap.add_argument("--label", default=None,
                help="stamp text; defaults to '<file> — fused52 take'")
ap.add_argument("--width", type=int, default=540)
ap.add_argument("--height", type=int, default=720)
ap.add_argument("--stills", action="store_true")
ap.add_argument("--still-frames", default=None,
                help="comma-separated frames to render as stills and stop (the default --stills "
                     "renders only the first, middle and last frame)")
ap.add_argument("--fps", type=float, default=30.0,
                help="scene and video rate; must match the clip's own rate (set before import)")
ap.add_argument("--texture", action="store_true",
                help="shade with the material's base-colour texture instead of its flat colour")
ap.add_argument("--captions", default=None,
                help="JSON {\"clips\": [{\"start\": 1, \"end\": 60, \"text\": ...}]}; 1-based "
                     "frame ranges drawn onto the encoded video")
args = ap.parse_args(argv)

GLB = os.path.abspath(args.glb)
OUT = os.path.abspath(args.out)
os.makedirs(os.path.dirname(OUT), exist_ok=True)

B.clean_scene()
scene = bpy.context.scene
# fps BEFORE the import: Blender's glTF importer converts the clip's seconds to frames at the scene
# rate, so importing at the default 24 turns a 1,083-frame/36.1 s clip into 866 frames
scene.render.fps, scene.render.fps_base = int(round(args.fps)), 1.0
if args.blend:
    bpy.ops.wm.open_mainfile(filepath=os.path.abspath(args.blend))
    scene = bpy.context.scene
    if abs(scene.render.fps - args.fps) > 1e-6:
        raise SystemExit("the blend is %.1f fps, not %.1f" % (scene.render.fps, args.fps))
    # the blend arrives with its own camera and ground for the stills; this renderer builds both,
    # and two coincident floor planes z-fight into a shimmering line
    for ob in [o for o in bpy.data.objects
               if o.type in {"CAMERA"} or o.name.startswith("floor")]:
        bpy.data.objects.remove(ob, do_unlink=True)
else:
    bpy.ops.import_scene.gltf(filepath=GLB)
arm = next(o for o in bpy.data.objects if o.type == "ARMATURE")
# only the character: the delivered GLB also carries an unparented 42-vert `Icosphere` (1 m radius at
# the origin, no material) left over from the catalogue scene. It is not the character and must not
# set the framing or appear in the video; the stray node itself is reported, not silently fixed here.
meshes = [o for o in bpy.data.objects if o.type == "MESH" and o.parent is arm]
stray = [o.name for o in bpy.data.objects
         if o.type == "MESH" and o not in meshes]
if stray:
    print("SKIPPED non-character meshes: %s" % ", ".join(stray), flush=True)
act = arm.animation_data.action if arm.animation_data else None
if act is None:
    raise SystemExit("no action on the armature; nothing to render")
first, last = (int(round(act.frame_range[0])), int(round(act.frame_range[1])))
scene.frame_start, scene.frame_end = first, last
SOURCE = os.path.basename(args.blend) if args.blend else os.path.basename(GLB)
print("CLIP %s: action %r, frames %d..%d (%d), %d fps"
      % (SOURCE, act.name, first, last, last - first + 1, scene.render.fps), flush=True)

# --- framing from the clip's own deformed bounds ---------------------------------------
los, his = [], []
for f in range(first, last + 1, max(1, (last - first) // 24)):
    scene.frame_set(f)
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()
    for m in meshes:
        ev = m.evaluated_get(dg)
        me = ev.to_mesh()
        pts = np.array([[*(ev.matrix_world @ v.co)] for v in me.vertices])
        ev.to_mesh_clear()
        if len(pts):
            los.append(pts.min(0))
            his.append(pts.max(0))
lo, hi = np.array(los).min(0), np.array(his).max(0)
centre = Vector(((lo[0] + hi[0]) * 0.5, (lo[1] + hi[1]) * 0.5, (lo[2] + hi[2]) * 0.5))
span = max(float(hi[0] - lo[0]), float(hi[2] - lo[2]), 1.0)
print("BOUNDS x %+.3f..%+.3f y %+.3f..%+.3f z %+.3f..%+.3f -> centre (%.2f %.2f %.2f), span %.2f m"
      % (lo[0], hi[0], lo[1], hi[1], lo[2], hi[2], *centre, span), flush=True)

bpy.ops.mesh.primitive_plane_add(size=max(8.0, span * 5.0), location=(0.0, 0.0, 0.0))
floor = bpy.context.active_object
floor.name = "floor"
if not floor.data.materials:
    floor.data.materials.append(B.material("floor_mat", B.COL["ground"]))

cam_data = bpy.data.cameras.new("ClipCam")
cam_data.type = "ORTHO"
cam_data.ortho_scale = span * 1.25
cam = bpy.data.objects.new("ClipCam", cam_data)
scene.collection.objects.link(cam)
cam.location = centre + Vector((0.35, -1.0, 0.10)).normalized() * (span * 7.0)
cam.rotation_euler = (centre - cam.location).to_track_quat("-Z", "Y").to_euler()
scene.camera = cam

scene.render.engine = "BLENDER_WORKBENCH"
sh = scene.display.shading
sh.light, sh.studio_light = "STUDIO", "rim.sl"
sh.color_type = "TEXTURE" if args.texture else "MATERIAL"
sh.show_shadows = sh.show_cavity = True
sh.cavity_type = "WORLD"
sh.background_type = "VIEWPORT"
sh.background_color = (0.055, 0.06, 0.075)
scene.display.render_aa = "8"
scene.view_settings.view_transform = "Standard"
r = scene.render
r.resolution_x, r.resolution_y = args.width, args.height
r.resolution_percentage = 100
r.image_settings.file_format = "PNG"
r.image_settings.color_mode = "RGB"
r.use_stamp = True
r.use_stamp_note = True
r.stamp_note_text = args.label or "%s — fused52 take" % os.path.splitext(os.path.basename(
    args.blend or GLB))[0]
r.use_stamp_frame = True
r.use_stamp_date = r.use_stamp_time = r.use_stamp_render_time = False
r.use_stamp_scene = r.use_stamp_camera = r.use_stamp_filename = False
r.use_stamp_lens = r.use_stamp_marker = r.use_stamp_memory = False
r.use_stamp_hostname = False
r.stamp_font_size = 18
r.stamp_foreground = (1.0, 1.0, 1.0, 1.0)
r.stamp_background = (0.0, 0.0, 0.0, 0.6)

if args.stills or args.still_frames:
    stills = os.path.join(os.path.dirname(OUT), "video_stills")
    os.makedirs(stills, exist_ok=True)
    frames_wanted = ([int(v) for v in args.still_frames.split(",") if v.strip()]
                     if args.still_frames else [first, (first + last) // 2, last])
    for f in frames_wanted:
        scene.frame_set(f)
        r.filepath = os.path.join(stills, "check_%04d.png" % f)
        bpy.ops.render.render(write_still=True)
    print("STILLS %s -> %s" % (stills, frames_wanted), flush=True)
    raise SystemExit(0)

frames = os.path.join(os.path.dirname(OUT), "video_frames")
os.makedirs(frames, exist_ok=True)
r.filepath = os.path.join(frames, "f_")
scene.frame_set(first)
bpy.ops.render.render(animation=True)
cmd = ["ffmpeg", "-y", "-loglevel", "error", "-framerate", "%g" % args.fps,
       "-i", os.path.join(frames, "f_%04d.png")]
if args.captions:
    data = json.load(open(args.captions))
    font = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
    parts = []
    for c in data.get("clips", []):
        text = (str(c["text"]).replace("\\", "").replace(":", "\\:")
                .replace("'", "").replace("%", "\\%"))
        # the caption frames are 1-based; the encoded stream's first frame is n = 0
        parts.append("drawtext=fontfile=%s:text='%s':x=28:y=h-58:fontsize=24:fontcolor=white"
                     ":box=1:boxcolor=black@0.55:boxborderw=8:enable='between(n,%d,%d)'"
                     % (font, text, int(c["start"]) - 1, int(c["end"]) - 1))
    if parts:
        cmd += ["-vf", ",".join(parts)]
cmd += ["-c:v", "libx264", "-preset", "medium", "-crf", "20",
        "-pix_fmt", "yuv420p", "-movflags", "+faststart", OUT]
subprocess.run(cmd, check=True)
shutil.rmtree(frames, ignore_errors=True)
print("VIDEO %s (%d frames, %.2f s, %d bytes)"
      % (OUT, last - first + 1, (last - first + 1) / args.fps, os.path.getsize(OUT)), flush=True)
