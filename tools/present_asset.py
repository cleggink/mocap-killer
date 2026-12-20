#!/usr/bin/env python3
"""Give a cleaned character blend a camera, lights and a world so it opens lit.

Reported symptom: "the clean Thanos blend is a white model". Diagnosis: the
materials and textures were never lost - all 17 slots are used and the 34 images
are packed at full resolution, and a lit render reproduces the source asset
pixel-for-pixel. What was missing was presentation: the file had no camera, no
lights and no world, so F12 renders with no illumination and the viewport opens in
solid shading.

This adds a three-point rig, a framing camera, a dark world and EEVEE, sets the
viewport to material shading in every saved screen, then saves. It is additive: it
never touches meshes or materials, and it is safe to re-run.

    blender -b out/thanos_clean.blend --python tools/present_asset.py -- \
        --blend out/thanos_clean.blend --render media/thanos_clean_preview.png
"""

import argparse
import math
import sys

import bpy
from mathutils import Vector


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--blend", default=None, help="save back to this file")
    ap.add_argument("--render", default=None, help="render a preview here")
    ap.add_argument("--width", type=int, default=760)
    ap.add_argument("--height", type=int, default=980)
    return ap.parse_args(argv)


def body_bounds():
    mn, mx = [1e9] * 3, [-1e9] * 3
    for obj in bpy.context.scene.objects:
        if obj.type != "MESH":
            continue
        for vertex in obj.data.vertices:
            w = obj.matrix_world @ vertex.co
            for i in range(3):
                mn[i] = min(mn[i], w[i])
                mx[i] = max(mx[i], w[i])
    return Vector(mn), Vector(mx)


def clear_previous():
    for obj in list(bpy.context.scene.objects):
        if obj.type in {"CAMERA", "LIGHT"} or obj.name.startswith("RigLight"):
            bpy.data.objects.remove(obj, do_unlink=True)


def main():
    args = parse_args()
    scene = bpy.context.scene
    clear_previous()
    mn, mx = body_bounds()
    centre = (mn + mx) / 2.0
    height = mx.z - mn.z

    cam_data = bpy.data.cameras.new("RigCam")
    cam = bpy.data.objects.new("RigCam", cam_data)
    scene.collection.objects.link(cam)
    cam_data.lens = 60
    distance = height * 2.5
    cam.location = (centre.x, centre.y - distance, centre.z + height * 0.12)
    cam.rotation_euler = (math.radians(87), 0, 0)
    scene.camera = cam

    key = ("KeyLight", (2.2, -2.6, 3.2), 900, 2.5)
    fill = ("FillLight", (-2.6, -1.8, 2.0), 320, 2.5)
    rim = ("RimLight", (0.4, 2.8, 2.6), 500, 1.8)
    for name, offset, energy, size in (key, fill, rim):
        light = bpy.data.lights.new(name, "AREA")
        light.energy = energy
        light.size = size
        obj = bpy.data.objects.new(name, light)
        scene.collection.objects.link(obj)
        obj.location = Vector(offset) * max(height, 1.0)
        obj.rotation_euler = (math.radians(60), 0, math.radians(35))

    world = bpy.data.worlds.get("RigWorld") or bpy.data.worlds.new("RigWorld")
    world.use_nodes = True
    world.node_tree.nodes["Background"].inputs[0].default_value = (0.045, 0.05, 0.065, 1.0)
    world.node_tree.nodes["Background"].inputs[1].default_value = 1.0
    scene.world = world

    engines = {e.identifier for e in
               bpy.types.RenderSettings.bl_rna.properties["engine"].enum_items}
    scene.render.engine = ("BLENDER_EEVEE_NEXT" if "BLENDER_EEVEE_NEXT" in engines
                           else "BLENDER_EEVEE")
    scene.render.resolution_x, scene.render.resolution_y = args.width, args.height
    scene.render.film_transparent = False
    if hasattr(scene, "eevee") and hasattr(scene.eevee, "taa_render_samples"):
        scene.eevee.taa_render_samples = 64

    # Open the file in material shading rather than solid, in every saved screen.
    screens = 0
    for screen in bpy.data.screens:
        for area in screen.areas:
            for space in area.spaces:
                if space.type == "VIEW_3D":
                    try:
                        space.shading.type = "MATERIAL"
                        screens += 1
                    except (AttributeError, TypeError):
                        pass

    if args.render:
        scene.render.filepath = args.render
        bpy.ops.render.render(write_still=True)
        print("RENDERED %s" % args.render)

    if args.blend:
        bpy.ops.wm.save_as_mainfile(filepath=args.blend)
        print("SAVED %s" % args.blend)

    print("PRESENT camera=%s lights=%d world=%s engine=%s view3d_spaces=%d" % (
        cam.name,
        len([o for o in scene.objects if o.type == "LIGHT"]),
        world.name, scene.render.engine, screens))
    return 0


if __name__ == "__main__":
    sys.exit(main())
