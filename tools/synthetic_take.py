"""Render a synthetic take whose skeleton is known exactly.

Ground truth is the only thing body tracking has never had. Every accuracy number in this
project is measured against MediaPipe, which is itself a monocular estimator and fails
exactly at the contact frame the takes are judged on. This script closes that gap: it takes
a delivered BVH, builds a visible mannequin driven *by that BVH*, films it with a known
camera, and writes the joint positions per frame - so the exact motion that was rendered is
also the answer key.

The mannequin is a wooden artist's figure: one cylinder per body segment and a sphere at
each joint, rigid parts keyframed from the BVH's own bone heads. No skinning, so nothing
about the render depends on a retarget that could itself be wrong.

    blender -b --factory-startup --python tools/synthetic_take.py -- \
        --bvh out/mocap_delivery_clip001/exmr_dropkick001.bvh --start 60 --end 120 \
        --out-frames out/stage_runs/synth_frames --out-truth out/stage_runs/synth_truth.json \
        --out-camera out/stage_runs/synth_camera.json
    ffmpeg -y -framerate 30 -i out/stage_runs/synth_frames/f%04d.png \
        -c:v libx264 -pix_fmt yuv420p out/stage_runs/synth_take.mp4

Writes, per frame, every bone head in world space (`truth.json`, same schema as the gate's
joint dump) plus the camera's K, R, t, so a box can be computed without guessing.
"""

import argparse
import json
import math
import os
import sys

import bpy
from mathutils import Vector

# The segments worth drawing; the rest of the 52-bone rig is fingers and toes, which at
# this distance would be sub-pixel and cost render time for nothing.
SEGMENTS = [
    ("Hips", "Spine1", 0.115),            # pelvis block
    ("Spine1", "Spine2", 0.105),
    ("Spine2", "Neck", 0.085),
    ("Neck", "Head", 0.055),
    ("LeftUpLeg", "LeftLeg", 0.075),
    ("LeftLeg", "LeftFoot", 0.060),
    ("LeftFoot", "LeftToeBase", 0.030),
    ("RightUpLeg", "RightLeg", 0.075),
    ("RightLeg", "RightFoot", 0.060),
    ("RightFoot", "RightToeBase", 0.030),
    ("LeftArm", "LeftForeArm", 0.050),
    ("LeftForeArm", "LeftHand", 0.040),
    ("RightArm", "RightForeArm", 0.050),
    ("RightForeArm", "RightHand", 0.040),
    ("LeftShoulder", "LeftArm", 0.055),
    ("RightShoulder", "RightArm", 0.055),
]

JOINTS = ["Head", "Neck", "Spine2", "Hips", "LeftUpLeg", "LeftLeg", "LeftFoot",
          "RightUpLeg", "RightLeg", "RightFoot", "LeftArm", "LeftForeArm", "LeftHand",
          "RightArm", "RightForeArm", "RightHand", "LeftToeBase", "RightToeBase"]
# Every bone the mannequin is built from, plus the spine chain, so the truth file covers
# everything a comparison needs without assuming which joints a solver reports.
WANT = list(dict.fromkeys(
    [name for parent, child, _ in SEGMENTS for name in (parent, child)]
    + JOINTS))


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--bvh", required=True)
    ap.add_argument("--start", type=int, default=1)
    ap.add_argument("--end", type=int, default=0)
    ap.add_argument("--fps", type=float, default=30.0)
    ap.add_argument("--width", type=int, default=1280)
    ap.add_argument("--height", type=int, default=720)
    ap.add_argument("--lens-mm", type=float, default=41.28)
    ap.add_argument("--sensor-mm", type=float, default=36.0)
    ap.add_argument("--fill", type=float, default=0.62,
                    help="fraction of the frame height the whole sequence should span")
    ap.add_argument("--samples", type=int, default=24)
    ap.add_argument("--out-frames", required=True)
    ap.add_argument("--out-truth", required=True)
    ap.add_argument("--out-camera", required=True)
    return ap.parse_args(argv)


def import_bvh(path, fps):
    scene = bpy.context.scene
    scene.render.fps = int(round(fps))
    scene.render.fps_base = 1.0
    bpy.ops.import_anim.bvh(filepath=path, global_scale=1.0, frame_start=1,
                            use_fps_scale=False, update_scene_fps=False)
    arms = [o for o in bpy.data.objects if o.type == "ARMATURE"]
    if len(arms) != 1:
        raise SystemExit("expected one armature from %s, found %d" % (path, len(arms)))
    return arms[0]


def bone_positions(arm, names):
    world = arm.matrix_world
    return {name: (world @ arm.pose.bones[name].head).copy()
            for name in names if name in arm.pose.bones}


def add_segment(name, radius, material):
    bpy.ops.mesh.primitive_cylinder_add(vertices=16, radius=radius, depth=1.0)
    obj = bpy.context.object
    obj.name = "seg_" + name
    obj.data.materials.append(material)
    return obj


def add_joint(name, radius, material):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=16, ring_count=8, radius=radius)
    obj = bpy.context.object
    obj.name = "joint_" + name
    obj.data.materials.append(material)
    return obj


def main():
    args = parse_args()
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    arm = import_bvh(args.bvh, args.fps)
    action = arm.animation_data.action if arm.animation_data else None
    if action is None:
        raise SystemExit("the BVH imported without an action")
    lo, hi = (int(round(v)) for v in action.frame_range)
    start = max(lo, args.start)
    end = min(hi, args.end) if args.end else hi
    if end - start + 1 < 10:
        raise SystemExit("need at least 10 frames, got %d" % (end - start + 1))

    scene.render.fps = int(round(args.fps))
    scene.render.fps_base = 1.0

    # Collect the truth first: it gives the camera search the exact joint positions.
    truth_frames, source_frames = [], []
    for frame in range(start, end + 1):
        scene.frame_set(frame)
        positions = bone_positions(arm, WANT)
        missing = [name for name in WANT if name not in positions]
        if missing:
            raise SystemExit("BVH has no %s" % ", ".join(missing))
        truth_frames.append({name: [round(v, 5) for v in positions[name]] for name in WANT})
        source_frames.append(frame)

    focal = args.lens_mm / args.sensor_mm * args.width
    # The delivered motion drifts several metres horizontally (D11), so fitting the whole
    # sequence puts the camera far enough back to make the body unreadable. Fit the body
    # instead, then keep the longest run whose joints all stay inside the frame: a solver
    # needs a readable performer more than it needs the whole take.
    centroids = [Vector((sum(f[n][0] for n in f) / len(f),
                         sum(f[n][1] for n in f) / len(f),
                         sum(f[n][2] for n in f) / len(f))) for f in truth_frames]
    centre = sum(centroids, Vector()) / len(centroids)
    body_span = max(max(abs(f[a][1] - f[b][1]) for a in WANT for b in WANT) for f in truth_frames)
    body_span = max(body_span, 0.8)
    base = focal * body_span / (args.fill * args.height)

    best = None
    for shrink in [1.0 - 0.05 * step for step in range(17)]:
        distance = base * shrink
        eye = Vector((centre.x, centre.y - distance * 0.96, centre.z + body_span * 0.10))
        forward = (centre - eye).normalized()
        right = forward.cross(Vector((0.0, 0.0, 1.0))).normalized()
        up = right.cross(forward).normalized()
        inside = []
        for frame in truth_frames:
            ok = True
            for name, point in frame.items():
                relative = Vector(point) - eye
                depth = relative.dot(forward)
                if depth <= 0.5:
                    ok = False
                    break
                u = args.width / 2.0 + focal * relative.dot(right) / depth
                v = args.height / 2.0 - focal * relative.dot(up) / depth
                if not (18.0 <= u <= args.width - 18.0 and 18.0 <= v <= args.height - 18.0):
                    ok = False
                    break
            inside.append(ok)
        run, current = [], []
        for index, ok in enumerate(inside):
            if ok:
                current.append(index)
                if len(current) > len(run):
                    run = list(current)
            else:
                current = []
        if len(run) >= 25:
            best = (shrink, distance, eye, forward, run)
            break
    if best is None:
        raise SystemExit("could not frame at least 25 frames with the whole body visible")
    shrink, distance, eye, forward, run = best

    truth_frames = [truth_frames[index] for index in run]
    source_frames = [source_frames[index] for index in run]
    count = len(run)
    scene.frame_start, scene.frame_end = 1, count

    camera_data = bpy.data.cameras.new("SynthCam")
    camera_data.lens = args.lens_mm
    camera_data.sensor_width = args.sensor_mm
    camera_data.sensor_fit = "HORIZONTAL"
    camera = bpy.data.objects.new("SynthCam", camera_data)
    scene.collection.objects.link(camera)
    camera.location = eye
    camera.rotation_euler = (centre - eye).to_track_quat("-Z", "Y").to_euler()
    scene.camera = camera

    # Materials, lights, world.
    wood = bpy.data.materials.new("Mannequin")
    wood.use_nodes = True
    principled = wood.node_tree.nodes.get("Principled BSDF")
    if principled:
        principled.inputs["Base Color"].default_value = (0.62, 0.47, 0.33, 1.0)
        principled.inputs["Roughness"].default_value = 0.65
    world = bpy.data.worlds.new("SynthWorld")
    scene.world = world
    world.use_nodes = True
    world.node_tree.nodes["Background"].inputs[0].default_value = (0.22, 0.24, 0.27, 1.0)
    world.node_tree.nodes["Background"].inputs[1].default_value = 0.8
    for name, offset in (("Key", (0.6, -0.9, 0.5)), ("Fill", (-0.7, -0.5, 0.2))):
        light_data = bpy.data.lights.new(name, type="AREA")
        light_data.energy = 900 if name == "Key" else 300
        light_data.size = 2.0
        light = bpy.data.objects.new(name, light_data)
        scene.collection.objects.link(light)
        light.location = centre + Vector(offset) * body_span * 2.2
        light.rotation_euler = (centre - light.location).to_track_quat("-Z", "Y").to_euler()

    # One rigid object per segment, keyframed between the truth joint positions.
    parts = {}
    for parent, child, radius in SEGMENTS:
        parts[(parent, child)] = add_segment("%s_%s" % (parent, child), radius, wood)
    joint_radius = {"Head": 0.115, "Hips": 0.100}
    for name in JOINTS:
        parts[(name, None)] = add_joint(name, joint_radius.get(name, 0.060), wood)

    for index, frame in enumerate(range(count)):
        target = index + 1
        scene.frame_set(source_frames[index])
        positions = truth_frames[index]
        as_vectors = {name: Vector(value) for name, value in positions.items()}
        for (parent, child), obj in parts.items():
            if child is None:
                obj.location = as_vectors[parent]
                obj.keyframe_insert("location", frame=target)
                continue
            start_point = as_vectors[parent]
            end_point = as_vectors[child]
            axis = end_point - start_point
            length = max(axis.length, 1e-4)
            obj.location = (start_point + end_point) / 2.0
            obj.rotation_mode = "QUATERNION"
            obj.rotation_quaternion = axis.to_track_quat("Z", "Y")
            obj.scale = (1.0, 1.0, length)
            obj.keyframe_insert("location", frame=target)
            obj.keyframe_insert("rotation_quaternion", frame=target)
            obj.keyframe_insert("scale", frame=target)

    engines = [item.identifier for item in
               bpy.types.RenderSettings.bl_rna.properties["engine"].enum_items]
    scene.render.engine = ("BLENDER_EEVEE_NEXT" if "BLENDER_EEVEE_NEXT" in engines
                           else "BLENDER_EEVEE")
    scene.render.resolution_x = args.width
    scene.render.resolution_y = args.height
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.film_transparent = False
    if hasattr(scene, "eevee") and hasattr(scene.eevee, "taa_render_samples"):
        scene.eevee.taa_render_samples = args.samples
    os.makedirs(args.out_frames, exist_ok=True)

    for index in range(count):
        scene.frame_set(index + 1)
        scene.render.filepath = os.path.join(args.out_frames, "f%04d" % (index + 1))
        bpy.ops.render.render(write_still=True)

    matrix = camera.matrix_world
    rotation = matrix.to_3x3()
    translation = matrix.translation
    bpy.ops.wm.save_as_mainfile(filepath=os.path.join(args.out_frames, "synth_scene.blend"))
    json.dump({
        "source_bvh": os.path.abspath(args.bvh), "source_start": start, "source_end": end,
        "kept_source_frames": source_frames, "frames": count, "fps": args.fps,
        "width": args.width, "height": args.height,
        "focal_px": focal, "cx": args.width / 2.0, "cy": args.height / 2.0,
        "lens_mm": args.lens_mm, "sensor_mm": args.sensor_mm,
        "camera_distance_m": round(distance, 3),
        "camera_rotation": [list(row) for row in rotation],
        "camera_translation": list(translation),
        "bones": WANT, "truth": truth_frames,
    }, open(args.out_truth, "w"), indent=1)
    json.dump({"focal_px": focal, "cx": args.width / 2.0, "cy": args.height / 2.0,
               "width": args.width, "height": args.height,
               "rotation": [list(row) for row in rotation],
               "translation": list(translation),
               "source_frames": source_frames, "frames": count}, open(args.out_camera, "w"),
              indent=1)
    print("WROTE %s (%d frames, source %d-%d, distance %.2f m)"
          % (args.out_frames, count, source_frames[0], source_frames[-1], distance))


if __name__ == "__main__":
    main()
