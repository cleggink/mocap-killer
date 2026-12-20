"""Bake every Mixamo combat BVH onto the base character and render a review video each.

    blender -b --factory-startup --python tools/bake_combat_review.py -- \
        [--dir /home/zero/Public/asset-catalog/Motion/Combat_Vol2/Mixamo] \
        [--out out/mocap52/combat_review] [--limit N] [--only NAME] \
        [--width 480] [--height 640]

One Blender process for the whole batch: the rig is rebuilt per clip (the cleanest
state), but startup, the character import and the render settings are paid once.
Each clip follows the approved pipeline exactly:

  * `mocap52.transfer(roll=1.0, twist_base=True)` -- the transfer the approved take used;
  * `build_mocap52.apply_pose` keys the rig on the same frame the approved bake used
    (the constraint bake in `bvh_bake_action.py` differs from this by <0.02 deg, and it
    costs a second armature and an NLA bake per clip);
  * the same `--align import` frame change, now with the `--flip-z` half turn that made
    the take stand upright in O3DE (180 deg about Z, then 180 deg about X; det +1);
  * Workbench render, one MP4 per clip, clip name and frame stamped into the picture.

The camera frames the clip from the character's own bounding box over sampled frames,
so a punch, a kick and a death that ends on the floor all stay in shot.

Report: `report.json` in `--out`, one row per clip (frames, fps, seconds, video path) plus
the batch totals, so a failed clip is named rather than silently missing.
"""

from __future__ import annotations

import argparse
import glob
import json
import math
import os
import shutil
import subprocess
import sys
import time
import traceback

import bpy
import numpy as np
from mathutils import Matrix, Vector

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import build_mocap52 as B                                          # noqa: E402
import mocap52                                                     # noqa: E402

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
ap = argparse.ArgumentParser()
ap.add_argument("--dir", default=os.path.dirname(B.BVH))
ap.add_argument("--out", default="out/mocap52/combat_review")
ap.add_argument("--limit", type=int, default=0)
ap.add_argument("--only", default="")
ap.add_argument("--names", default="", help="comma-separated exact clip names to re-render")
ap.add_argument("--width", type=int, default=480)
ap.add_argument("--height", type=int, default=640)
args = ap.parse_args(argv)

CLIPS = sorted(glob.glob(os.path.join(args.dir, "*.bvh")))
if args.only:
    CLIPS = [c for c in CLIPS if args.only.lower() in os.path.basename(c).lower()]
RERENDER = bool(args.names)
if RERENDER:
    wanted = {n.strip() for n in args.names.split(",") if n.strip()}
    CLIPS = [c for c in CLIPS if os.path.splitext(os.path.basename(c))[0] in wanted]
    if not CLIPS:
        raise SystemExit("no clip matched --names")
if args.limit:
    CLIPS = CLIPS[:args.limit]
if not CLIPS:
    raise SystemExit("no BVH under %r" % (args.dir,))
os.makedirs(args.out, exist_ok=True)
print("BATCH %d clips from %s -> %s" % (len(CLIPS), args.dir, args.out), flush=True)


def frame_from(mesh, arm, frames):
    """World bounding box of the skinned mesh over sampled frames, robust to outliers.

    A single frame where the armature evaluates before the action lands puts a handful of
    vertices in the hundreds of metres, and taking the plain min/max over the clip then frames
    the whole video from that ghost (measured: 118 m span on a 1.8 m character). Per-frame
    boxes are collected first and the 10th/90th percentiles across frames are used instead, so
    the body fills the shot and a genuinely wild frame flies out of view rather than shrinking
    the subject.
    """
    scene = bpy.context.scene
    step = max(1, len(frames) // 16)
    los, his = [], []
    for f in frames[::step]:
        scene.frame_set(f)
        bpy.context.view_layer.update()
        dg = bpy.context.evaluated_depsgraph_get()
        ev = mesh.evaluated_get(dg)
        mw = mesh.matrix_world
        verts = ev.data.vertices
        pts = np.array([[*(mw @ verts[i].co)] for i in range(0, len(verts), 7)])
        los.append(pts.min(0))
        his.append(pts.max(0))
    los, his = np.array(los), np.array(his)
    return (Vector(np.percentile(los, 10, axis=0)),
            Vector(np.percentile(his, 90, axis=0)))


rows = []
failed = []
t0 = time.time()
for n, bvh in enumerate(CLIPS, 1):
    name = os.path.splitext(os.path.basename(bvh))[0]
    clip_start = time.time()
    try:
        B.clean_scene()
        scene = bpy.context.scene
        take = mocap52.read_bvh(bvh)
        fps = round(take["fps"])
        if abs(take["fps"] - fps) > 0.5:
            fps = take["fps"]
        scene.render.fps = int(round(fps))
        scene.render.fps_base = 1.0

        arm, mesh = B.load_rig(B.CATALOG)
        mesh.hide_render = False
        rig = B.rig_arrays(arm)
        result = mocap52.transfer(take, rig, roll=1.0, twist_base=True, verbose=False)
        result["bvh"] = bvh                 # apply_pose names the action from this

        # The transfer scales root *travel* by the stature ratio (target height / source
        # height at frame 1). A clip that opens crouched, lying or mid-turn gets a ratio of 5
        # to 65, and a 1.8 m character then slides five to a hundred metres across the floor
        # -- the pose is right, it just leaves the shot. Clamping only the travel keeps the
        # body exactly as transferred; 0.5-2.0 covers every clip that starts standing
        # (Block measures 0.995) and stops the outliers.
        root = int(np.flatnonzero(np.asarray(rig["parents"]) < 0)[0])
        ratio = float(result["ratio"])
        clamped = min(max(ratio, 0.5), 2.0)
        if clamped != ratio:
            k = clamped / ratio
            travel = result["head"][:, root] - result["head"][0, root]
            result["head"] = result["head"] + (k - 1.0) * travel[:, None, :]
            if "tail" in result:
                result["tail"] = result["tail"] + (k - 1.0) * travel[:, None, :]
            print("  ratio %.3f clamped to %.3f (root travel rescaled)" % (ratio, clamped),
                  flush=True)
            result["ratio"] = clamped
        action = B.apply_pose(arm, rig, result)
        scene.frame_start, scene.frame_end = 1, result["frames"]

        # --- framing from the clip itself ------------------------------------------------
        frames = list(range(1, result["frames"] + 1))
        lo, hi = frame_from(mesh, arm, frames)
        centre = (lo + hi) * 0.5
        size = hi - lo
        span = max(size.x, size.y, size.z, 0.5)
        cam_data = bpy.data.cameras.new("ReviewCam")
        cam_data.type = "ORTHO"
        cam_data.ortho_scale = span * 1.35
        cam = bpy.data.objects.new("ReviewCam", cam_data)
        scene.collection.objects.link(cam)
        # the take plays in the BVH-import frame, where the character's front faces +Y
        direction = Vector((-0.45, 1.0, 0.18)).normalized()
        cam.location = centre + direction * (span * 4.0)
        cam.rotation_euler = (centre - cam.location).to_track_quat("-Z", "Y").to_euler()
        scene.camera = cam

        bpy.ops.mesh.primitive_plane_add(size=max(6.0, span * 6.0), location=(0.0, 0.0, lo.z - 0.005))
        floor = bpy.context.active_object
        floor.name = "floor"
        floor.data.materials.append(B.material("floor_mat", B.COL["ground"]))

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
        scene.render.resolution_x, scene.render.resolution_y = args.width, args.height
        scene.render.resolution_percentage = 100
        scene.render.film_transparent = False

        # clip name and frame burned into every frame, so a review cannot be mis-filed
        r = scene.render
        r.use_stamp = True
        r.use_stamp_note = True
        r.stamp_note_text = name
        r.use_stamp_frame = True
        r.use_stamp_date = r.use_stamp_time = r.use_stamp_render_time = False
        r.use_stamp_scene = r.use_stamp_camera = r.use_stamp_filename = False
        r.use_stamp_lens = r.use_stamp_marker = r.use_stamp_memory = False
        r.use_stamp_hostname = False
        r.stamp_font_size = 20
        r.stamp_foreground = (1.0, 1.0, 1.0, 1.0)
        r.stamp_background = (0.0, 0.0, 0.0, 0.6)

        clip_dir = os.path.join(args.out, name)
        frame_dir = os.path.join(clip_dir, "frames")
        os.makedirs(frame_dir, exist_ok=True)
        video = os.path.join(clip_dir, name + ".mp4")
        # this Blender build has no FFMPEG writer (only still formats), so the clip is
        # rendered as a PNG sequence and encoded by the system ffmpeg
        r.image_settings.file_format = "PNG"
        r.image_settings.color_mode = "RGB"
        r.image_settings.compression = 15
        r.filepath = os.path.join(frame_dir, "f_")
        scene.frame_set(1)
        bpy.ops.render.render(animation=True)

        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-framerate", str(fps),
                        "-i", os.path.join(frame_dir, "f_%04d.png"),
                        "-c:v", "libx264", "-preset", "medium", "-crf", "20",
                        "-pix_fmt", "yuv420p", "-movflags", "+faststart", video], check=True)
        shutil.rmtree(frame_dir, ignore_errors=True)

        # --- the engine asset: the approved frame change, applied after the video ----------
        # Half turn about Z (the BVH-import frame), then 180 deg about X, which is what makes
        # the GLB stand upright through O3DE's glTF axis conversion. Blender's own frame is
        # the one the take looks right in -- the extra half turn compensates the engine, so a
        # review video has to be rendered before it, or every clip plays upside down.
        placed = Matrix.Rotation(math.pi, 4, "X") @ Matrix.Rotation(math.pi, 4, "Z")
        arm.matrix_world = placed @ arm.matrix_world
        bpy.context.view_layer.update()
        bpy.ops.object.select_all(action="DESELECT")
        arm.select_set(True)
        mesh.select_set(True)
        bpy.context.view_layer.objects.active = arm
        bpy.ops.object.transform_apply(location=False, rotation=True, scale=False)

        for other in [a for a in bpy.data.actions if a is not action]:
            other.use_fake_user = False
            bpy.data.actions.remove(other)
        glb = os.path.join(clip_dir, name + ".glb")
        bpy.ops.export_scene.gltf(
            filepath=glb, export_format="GLB", use_selection=True, export_apply=False,
            export_yup=True, export_animations=True, export_animation_mode="ACTIONS",
            export_nla_strips=False, export_frame_range=False,
            export_anim_single_armature=True, export_skins=True, export_def_bones=False,
            export_optimize_animation_size=False,
            export_optimize_animation_keep_anim_armature=True,
            export_force_sampling=True, export_morph=False)

        size_bytes = os.path.getsize(video) if os.path.exists(video) else 0
        if size_bytes < 2000:
            raise RuntimeError("video missing or tiny (%d bytes)" % size_bytes)
        rows.append(dict(clip=name, frames=result["frames"], fps=fps,
                         seconds=round(result["frames"] / float(fps), 3),
                         video=os.path.abspath(video), bytes=size_bytes,
                         glb=os.path.abspath(glb),
                         glb_bytes=os.path.getsize(glb) if os.path.exists(glb) else 0,
                         span_m=round(span, 3),
                         seconds_wall=round(time.time() - clip_start, 1)))
        print("[%3d/%3d] OK %-34s %3d frames @ %s fps  %.1fs  %d B"
              % (n, len(CLIPS), name, result["frames"], fps,
                 time.time() - clip_start, size_bytes), flush=True)
    except Exception as exc:                                        # keep the batch alive
        failed.append(dict(clip=name, error="%s: %s" % (type(exc).__name__, exc),
                           trace=traceback.format_exc().splitlines()[-3:]))
        print("[%3d/%3d] FAIL %-34s %s: %s" % (n, len(CLIPS), name, type(exc).__name__, exc),
              flush=True)

    report_path = os.path.join(args.out, "report.json")
    if RERENDER and os.path.exists(report_path):
        # a partial re-render must not drop the rest of the batch from the report
        previous = json.load(open(report_path))
        merged = {r["clip"]: r for r in previous.get("clips", [])}
        for r in rows:
            merged[r["clip"]] = r
        payload = dict(clips=[merged[k] for k in sorted(merged)], failed=failed,
                       total=previous.get("total", len(merged)), done=len(merged),
                       elapsed_s=round(time.time() - t0, 1), rerendered=sorted(merged and wanted))
    else:
        payload = dict(clips=rows, failed=failed, total=len(CLIPS),
                       done=len(rows), elapsed_s=round(time.time() - t0, 1))
    with open(report_path, "w") as fh:
        json.dump(payload, fh, indent=1)

print("DONE %d/%d clips in %.1f min, %d failed"
      % (len(rows), len(CLIPS), (time.time() - t0) / 60.0, len(failed)), flush=True)
for f in failed:
    print("  FAILED %s: %s" % (f["clip"], f["error"]), flush=True)
