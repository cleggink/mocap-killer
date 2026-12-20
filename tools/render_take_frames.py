#!/usr/bin/env python3
"""Render one still per frame of a retargeted take, from a fixed 3/4 camera.

The camera does not follow the character: a fixed frame makes consecutive stills
comparable, which is what a frame-by-frame fidelity read needs. The scene is
framed once on the clip's hips envelope, so nothing leaves the picture.

    blender -b out/fresh_mocap_1123/thanos_fresh.blend \
        --python tools/render_take_frames.py -- \
        --outdir out/fresh_mocap_1123/stills --width 480 --height 600
"""

import argparse
import json
import math
import os
import sys

import bpy
from mathutils import Vector


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--outdir", required=True)
    ap.add_argument("--prefix", default="f")
    ap.add_argument("--rig", default="ThanosRig52")
    ap.add_argument("--width", type=int, default=480)
    ap.add_argument("--height", type=int, default=600)
    ap.add_argument("--samples", type=int, default=32)
    ap.add_argument("--margin", type=float, default=1.35)
    ap.add_argument("--start", type=int, default=None)
    ap.add_argument("--end", type=int, default=None)
    ap.add_argument("--bounds-start", type=int, default=None,
                    help="first frame used for framing (default: scene start)")
    ap.add_argument("--bounds-end", type=int, default=None,
                    help="last frame used for framing (default: scene end)")
    ap.add_argument("--save-camera", default=None,
                    help="write the framing (centre, span, lens, position) used, so a\n                    second take can be rendered from the identical camera")
    ap.add_argument("--load-camera", default=None,
                    help="reuse a framing written by --save-camera instead of measuring")
    ap.add_argument("--check-only", action="store_true",
                    help="measure the projection without writing any still, so a set\n                    already on disk can be checked against its own framing")
    ap.add_argument("--clip-report", default=None,
                    help="write each rendered frame's projected silhouette box, so\n                    \"nothing is clipped\" is a number per frame rather than an\n                    assertion about the framing pass")
    return ap.parse_args(argv)


def engine():
    """Blender renames EEVEE between releases; take the one this build has."""
    items = bpy.types.RenderSettings.bl_rna.properties["engine"].enum_items.keys()
    for name in ("BLENDER_EEVEE_NEXT", "BLENDER_EEVEE"):
        if name in items:
            return name
    raise SystemExit("no EEVEE engine in this Blender: %s" % list(items))


def main():
    args = parse_args()
    scene = bpy.context.scene
    rig = bpy.data.objects[args.rig]

    if "QASun" not in bpy.data.objects:
        sun = bpy.data.objects.new("QASun", bpy.data.lights.new("QASun", type="SUN"))
        sun.data.energy = 3.0
        sun.rotation_euler = (math.radians(55), 0, math.radians(35))
        scene.collection.objects.link(sun)
        key = bpy.data.objects.new("QAKey", bpy.data.lights.new("QAKey", type="AREA"))
        key.data.energy = 400
        key.data.size = 4
        key.location = (-2.5, -3.0, 3.0)
        key.rotation_euler = (math.radians(55), 0, math.radians(-35))
        scene.collection.objects.link(key)

    world = bpy.data.worlds.get("QAWorld") or bpy.data.worlds.new("QAWorld")
    scene.world = world
    world.use_nodes = True
    world.node_tree.nodes["Background"].inputs[0].default_value = (0.05, 0.06, 0.09, 1)
    world.node_tree.nodes["Background"].inputs[1].default_value = 1.0

    if "QAFloor" not in bpy.data.objects:
        bpy.ops.mesh.primitive_plane_add(size=14, location=(0, 0, 0))
        floor = bpy.context.active_object
        floor.name = "QAFloor"
        mat = bpy.data.materials.new("FloorMat")
        mat.use_nodes = True
        bsdf = mat.node_tree.nodes.get("Principled BSDF")
        bsdf.inputs["Base Color"].default_value = (0.18, 0.18, 0.2, 1)
        bsdf.inputs["Roughness"].default_value = 0.75
        floor.data.materials.append(mat)
        bpy.context.view_layer.objects.active = rig

    start = args.start if args.start is not None else scene.frame_start
    end = args.end if args.end is not None else scene.frame_end

    # Frame on the deformed mesh, not the hips: the hips envelope says nothing
    # about how much room the outstretched limbs need.
    mesh = None
    for obj in bpy.data.objects:
        if obj.type == "MESH" and obj.name.startswith("ThanosBody"):
            mesh = obj
            break
    dep = bpy.context.evaluated_depsgraph_get()

    loaded = None
    if args.load_camera:
        with open(args.load_camera) as handle:
            loaded = json.load(handle)
        center = Vector(loaded["centre"])
        span = float(loaded["span"])
    else:
        low = Vector((1e9, 1e9, 1e9))
        high = Vector((-1e9, -1e9, -1e9))
        bounds_start = args.bounds_start if args.bounds_start is not None else scene.frame_start
        bounds_end = args.bounds_end if args.bounds_end is not None else scene.frame_end
        for frame in range(int(bounds_start), int(bounds_end) + 1, 4):
            scene.frame_set(frame)
            dep.update()
            if mesh is None:
                p = rig.matrix_world @ rig.pose.bones["Hips"].matrix.translation
                points = [(p.x, p.y, p.z)]
            else:
                evaluated = mesh.evaluated_get(dep)
                temporary = evaluated.to_mesh()
                matrix = evaluated.matrix_world
                points = [matrix @ v.co for v in temporary.vertices]
                evaluated.to_mesh_clear()
            for p in points:
                low = Vector((min(low[i], p[i]) for i in range(3)))
                high = Vector((max(high[i], p[i]) for i in range(3)))
        center = (low + high) / 2
        span = max(high.x - low.x, high.z - low.z, 0.6)

    cam = bpy.data.objects.get("QACam")
    if cam is None:
        data = bpy.data.cameras.new("QACam")
        data.lens = 50
        cam = bpy.data.objects.new("QACam", data)
        scene.collection.objects.link(cam)
    scene.camera = cam
    if loaded is not None:
        cam.data.lens = float(loaded["lens"])
        cam.location = Vector(loaded["location"])
        cam.rotation_euler = tuple(loaded["rotation_euler"])
        print("FRAME reusing camera %s (span %.2f m, lens %.1f)"
              % (args.load_camera, span, cam.data.lens), flush=True)
    else:
        needed = span * args.margin
        vertical_fov = 2.0 * math.atan(18.0 / cam.data.lens)
        distance = needed / (2.0 * math.tan(vertical_fov / 2.0))
        direction = Vector((-0.42, -1.0, 0.16)).normalized()
        cam.location = center + direction * distance
        cam.rotation_euler = (center - cam.location).to_track_quat("-Z", "Y").to_euler()
        print("FRAME bounds %.2f..%.2f m, span %.2f, camera %.2f m away"
              % (low.z, high.z, span, distance), flush=True)

    if args.save_camera:
        bounds_start = args.bounds_start if args.bounds_start is not None else scene.frame_start
        bounds_end = args.bounds_end if args.bounds_end is not None else scene.frame_end
        with open(args.save_camera, "w") as handle:
            json.dump({"centre": list(center), "span": span, "lens": cam.data.lens,
                       "location": list(cam.location),
                       "rotation_euler": list(cam.rotation_euler),
                       "bounds": [int(bounds_start), int(bounds_end)],
                       "margin": args.margin}, handle, indent=2)
        print("CAMERA_SAVED %s" % args.save_camera, flush=True)

    scene.render.engine = engine()
    scene.render.resolution_x = args.width
    scene.render.resolution_y = args.height
    scene.render.resolution_percentage = 100
    scene.render.film_transparent = False
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    try:
        scene.eevee.taa_render_samples = args.samples
    except Exception:
        pass
    for attribute, value in (("use_gtao", True), ("use_raytracing", True),
                             ("use_shadows", True)):
        try:
            setattr(scene.eevee, attribute, value)
        except Exception:
            pass

    os.makedirs(args.outdir, exist_ok=True)
    frames = []
    extents = []
    if args.clip_report:
        from bpy_extras.object_utils import world_to_camera_view
    for frame in range(int(start), int(end) + 1):
        scene.frame_set(frame)
        path = os.path.join(args.outdir, "%s%03d.png" % (args.prefix, frame))
        if not args.check_only:
            scene.render.filepath = path
            bpy.ops.render.render(write_still=True)
        frames.append(frame)
        if args.clip_report and mesh is not None:
            # Every deformed vertex, projected: the silhouette box in normalised
            # camera coordinates. x,y outside [0,1] means the picture clips it.
            dep.update()
            evaluated = mesh.evaluated_get(dep)
            temporary = evaluated.to_mesh()
            matrix = evaluated.matrix_world
            us = []
            vs = []
            for vertex in temporary.vertices:
                projected = world_to_camera_view(scene, cam, matrix @ vertex.co)
                us.append(projected.x)
                vs.append(projected.y)
            evaluated.to_mesh_clear()
            extents.append({"frame": frame, "x": [round(min(us), 4), round(max(us), 4)],
                            "y": [round(min(vs), 4), round(max(vs), 4)],
                            "clear": bool(min(us) > 0.0 and max(us) < 1.0
                                          and min(vs) > 0.0 and max(vs) < 1.0)})
        if frame % 20 == 0:
            print("STILL %d -> %s" % (frame, path), flush=True)

    index = {"rig": args.rig, "frames": frames, "width": args.width,
             "height": args.height,
             "camera": "fixed 3/4, framed on the deformed mesh envelope of the whole clip",
             "engine": scene.render.engine, "outdir": args.outdir}
    with open(os.path.join(args.outdir, "index.json"), "w") as handle:
        json.dump(index, handle, indent=2)
    if args.clip_report:
        clipped = [item["frame"] for item in extents if not item["clear"]]
        with open(args.clip_report, "w") as handle:
            json.dump({"camera": str(args.load_camera or args.save_camera or "measured here"),
                       "resolution": [args.width, args.height],
                       "frames": extents,
                       "clipped_frames": clipped}, handle, indent=2)
        print("CLIP_REPORT %s clipped=%s" % (args.clip_report, clipped), flush=True)
    print("STILLS_DONE %d frames -> %s" % (len(frames), args.outdir))
    return 0


if __name__ == "__main__":
    sys.exit(main())
