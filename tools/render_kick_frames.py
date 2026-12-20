#!/usr/bin/env python3
"""Render chosen frames of the baked dropkick clip into one contact sheet.

Uses the camera, lights and world already in out/thanos_dropkick.blend (they come
from tools/present_asset.py), so what is shown is the delivered scene.

    blender -b out/thanos_dropkick.blend --python tools/render_kick_frames.py -- \
        --frames 1,40,80,95,105,114 --out media/dropkick_frames.png
"""

import argparse
import sys

import bpy


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--frames", default="1,40,80,95,105,114")
    ap.add_argument("--out", default="media/dropkick_frames.png")
    ap.add_argument("--width", type=int, default=430)
    ap.add_argument("--height", type=int, default=560)
    ap.add_argument("--camera", default="RigCam")
    ap.add_argument("--rig", default="ThanosRig52")
    return ap.parse_args(argv)


def main():
    args = parse_args()
    scene = bpy.context.scene
    scene.render.engine = "BLENDER_EEVEE"
    scene.render.resolution_x = args.width
    scene.render.resolution_y = args.height
    scene.render.film_transparent = False

    camera = bpy.data.objects.get(args.camera)
    if camera is None:
        camera = next(o for o in bpy.data.objects if o.type == "CAMERA")
    scene.camera = camera
    rig = bpy.data.objects[args.rig]

    frames = [int(f) for f in args.frames.split(",")]
    paths = []
    for frame in frames:
        scene.frame_set(frame)
        hips = rig.matrix_world @ rig.pose.bones["Hips"].head
        camera.location.z = max(0.55, hips.z + 0.05)
        path = "/tmp/kick_frame_%03d.png" % frame
        scene.render.filepath = path
        bpy.ops.render.render(write_still=True)
        paths.append(path)
        print("RENDERED f%d hips_z=%.3f -> %s" % (frame, hips.z, path))

    images = [bpy.data.images.load(p) for p in paths]
    width = sum(img.size[0] for img in images)
    height = max(img.size[1] for img in images)
    canvas = bpy.data.images.new("KickSheet", width, height, alpha=False)
    pixels = [0.0] * (width * height * 4)
    x = 0
    for img in images:
        px = list(img.pixels)
        w, h = img.size
        for y in range(h):
            src = y * w * 4
            dst = (y * width + x) * 4
            pixels[dst:dst + w * 4] = px[src:src + w * 4]
        x += w
    canvas.pixels = pixels
    canvas.filepath_raw = args.out
    canvas.file_format = "PNG"
    canvas.save()
    print("SHEET %s %dx%d frames=%s" % (args.out, width, height, frames))
    return 0


if __name__ == "__main__":
    sys.exit(main())
