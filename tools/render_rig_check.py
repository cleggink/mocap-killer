#!/usr/bin/env python3
"""Render a visual check of the fitted rig against the mesh.

Numbers say the joints are inside the body; this says whether they are in the right
places. Each bone is drawn as a stick with a ball at its head, on its own dark
background, and the body is rendered from the same two cameras, so the two images
can be compared side by side.

    blender -b out/thanos_rigged.blend --python tools/render_rig_check.py -- \
        --out media/rig_fit_check.png --size 700
"""

import argparse
import math
import sys

import bpy
from mathutils import Vector


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="media/rig_fit_check.png")
    ap.add_argument("--size", type=int, default=700)
    return ap.parse_args(argv)


def cameras(arm_min, arm_max):
    centre = (arm_min + arm_max) / 2.0
    height = max(arm_max.z - arm_min.z, 0.3)
    made = []
    for name, offset in (("RigFront", Vector((0.0, -2.4, 0.0))),
                         ("RigSide", Vector((2.4, 0.0, 0.0)))):
        cam_data = bpy.data.cameras.new(name)
        cam = bpy.data.objects.new(name, cam_data)
        bpy.context.scene.collection.objects.link(cam)
        cam.location = centre + offset + Vector((0.0, 0.0, 0.05))
        direction = centre - cam.location
        cam.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
        cam_data.lens = 50.0
        cam_data.clip_end = 100.0
        made.append(cam)
    # frame the character: pull the camera back in proportion to its height
    dist = 1.55 * height + 0.6
    for cam in made:
        offset_dir = Vector((cam.location.x - centre.x, cam.location.y - centre.y, 0.0))
        cam.location = centre + offset_dir.normalized() * dist
        cam.location.z = centre.z + 0.02
        cam.rotation_euler = (centre - cam.location).to_track_quat("-Z", "Y").to_euler()
    return made


def build_skeleton_geometry(arm, material):
    """Bone sticks and joint balls, so the rig can be rendered in the viewport sense."""
    pieces = []
    for bone in arm.data.bones:
        head = arm.matrix_world @ bone.head_local
        tail = arm.matrix_world @ bone.tail_local
        axis = tail - head
        length = axis.length
        if length < 1e-4:
            continue
        bpy.ops.mesh.primitive_cylinder_add(vertices=8, radius=0.0055, depth=length,
                                            location=(head + tail) / 2.0)
        stick = bpy.context.object
        stick.rotation_euler = axis.to_track_quat("Z", "Y").to_euler()
        pieces.append(stick)

        bpy.ops.mesh.primitive_uv_sphere_add(segments=12, ring_count=8, radius=0.0105,
                                             location=head)
        ball = bpy.context.object
        pieces.append(ball)

    holder = bpy.data.objects.new("RigCheckSkeleton", bpy.data.meshes.new("RigCheckSkeleton"))
    bpy.context.scene.collection.objects.link(holder)
    for piece in pieces:
        piece.select_set(True)
        piece.data.materials.clear()
        piece.data.materials.append(material)
    bpy.context.view_layer.objects.active = pieces[0]
    bpy.ops.object.join()
    joined = bpy.context.object
    joined.name = "RigCheckSkeleton"
    bpy.data.objects.remove(holder, do_unlink=True)
    return joined


def main():
    args = parse_args()
    scene = bpy.context.scene
    arm = next(o for o in bpy.data.objects if o.type == "ARMATURE")
    body = next(o for o in bpy.data.objects if o.type == "MESH" and o.parent == arm)

    arm_min = Vector((1e9, 1e9, 1e9))
    arm_max = Vector((-1e9, -1e9, -1e9))
    for bone in arm.data.bones:
        for p in (arm.matrix_world @ bone.head_local, arm.matrix_world @ bone.tail_local):
            for i in range(3):
                arm_min[i] = min(arm_min[i], p[i])
                arm_max[i] = max(arm_max[i], p[i])

    scene.render.engine = "BLENDER_EEVEE"
    scene.render.resolution_x = args.size
    scene.render.resolution_y = int(args.size * 1.35)
    scene.render.film_transparent = True

    glow = bpy.data.materials.new("RigCheckGlow")
    glow.use_nodes = True
    emission = glow.node_tree.nodes["Principled BSDF"]
    emission.inputs["Base Color"].default_value = (1.0, 0.45, 0.1, 1.0)
    emission.inputs["Emission Color"].default_value = (1.0, 0.45, 0.1, 1.0)
    emission.inputs["Emission Strength"].default_value = 2.5

    skeleton = build_skeleton_geometry(arm, glow)
    cams = cameras(arm_min, arm_max)

    world = scene.world or bpy.data.worlds.new("RigCheckWorld")
    scene.world = world
    world.use_nodes = True
    world.node_tree.nodes["Background"].inputs[0].default_value = (0.02, 0.02, 0.025, 1.0)
    world.node_tree.nodes["Background"].inputs[1].default_value = 1.0

    renders = []
    for cam in cams:
        scene.camera = cam
        skeleton.hide_render = False
        body.hide_render = True
        path = "/tmp/rigcheck_skel_%s.png" % cam.name
        scene.render.filepath = path
        bpy.ops.render.render(write_still=True)
        renders.append(path)

        skeleton.hide_render = True
        body.hide_render = False
        path = "/tmp/rigcheck_body_%s.png" % cam.name
        scene.render.filepath = path
        bpy.ops.render.render(write_still=True)
        renders.append(path)

    print("RENDERED %s" % " ".join(renders))

    # composite the four panels side by side
    images = [bpy.data.images.load(p) for p in renders]
    width = sum(img.size[0] for img in images)
    height = max(img.size[1] for img in images)
    canvas = bpy.data.images.new("RigCheckComposite", width, height, alpha=True)
    pixels = [0.0] * (width * height * 4)
    x_offset = 0
    for img in images:
        px = list(img.pixels)
        w, h = img.size
        for y in range(h):
            src = y * w * 4
            dst = (y * width + x_offset) * 4
            pixels[dst:dst + w * 4] = px[src:src + w * 4]
        x_offset += w
    canvas.pixels = pixels
    canvas.filepath_raw = args.out
    canvas.file_format = "PNG"
    canvas.save()
    print("SAVED %s (%dx%d)" % (args.out, width, height))
    return 0


if __name__ == "__main__":
    sys.exit(main())
