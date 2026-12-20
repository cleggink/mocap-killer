"""Which way does each stage face? Toe direction, in the XY plane, per stage.

    blender -b --factory-startup --python tools/check_facing.py -- [--glb PATH]

Facing is measured as (foot -> toe) averaged over both feet: toes point forwards by
construction, so this needs no convention. Reported for the catalogue rest pose, the
source BVH through mocap52's own reader (before and after SRC_TO_WORLD), the delivered
GLB, and Blender's own BVH importer.
"""

import math
import sys

import bpy
import numpy as np

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
GLB = argv[argv.index("--glb") + 1] if "--glb" in argv else "out/mocap52/block_52j_69h.glb"
BVH = "/home/zero/Public/asset-catalog/Motion/Combat_Vol2/Mixamo/Block.bvh"
sys.path.insert(0, "tools")
import mocap52                                                        # noqa: E402


def report(label, points, foot_toe_pairs):
    vecs = []
    for foot, toe in foot_toe_pairs:
        if foot in points and toe in points:
            vecs.append(np.asarray(points[toe]) - np.asarray(points[foot]))
    v = np.mean(vecs, axis=0)
    flat = v[:2] if label.startswith("src") else v[[0, 1]]
    ang = math.degrees(math.atan2(flat[1], flat[0]))
    print("FACING %-22s v=%s  |xy| %.3f  angle_in_xy %6.1f deg  (%s)"
          % (label, np.round(v, 3).tolist(), float(np.linalg.norm(flat)), ang,
             "towards -Y" if flat[1] < 0 else "towards +Y"))


# 1. the catalogue character's own rest pose: this is the target's definition of "front"
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath="/home/zero/O3DE/Projects/Test/Assets/Characters/Base Character/catalog_rig.glb")
arm = next(o for o in bpy.data.objects if o.type == "ARMATURE")
rest = {b.name: tuple(arm.matrix_world @ b.head_local) for b in arm.data.bones}
rest.update({b.name + "_tail": tuple(arm.matrix_world @ b.tail_local) for b in arm.data.bones})
report("catalog rest", rest, [("DEF-foot.L", "DEF-toe.L"), ("DEF-foot.R", "DEF-toe.R")])

# 2. the source BVH, read by this project, in BVH space and after SRC_TO_WORLD
take = mocap52.read_bvh(BVH)
rot, head, tail = mocap52.fk(take)
names = take["names"]
bvh_pts = {n: tuple(head[0, i]) for i, n in enumerate(names)}
report("src bvh space", bvh_pts, [("LeftFoot", "LeftToeBase"), ("RightFoot", "RightToeBase")])
rotw, headw, tailw = mocap52.to_world(rot, head, tail)
world_pts = {n: tuple(headw[0, i]) for i, n in enumerate(names)}
report("src after SRC_TO_WORLD", world_pts, [("LeftFoot", "LeftToeBase"), ("RightFoot", "RightToeBase")])

# 3. the delivered GLB, frame 1
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.context.scene.render.fps = 30
bpy.ops.import_scene.gltf(filepath=GLB)
arm = next(o for o in bpy.data.objects if o.type == "ARMATURE")
bpy.context.scene.frame_set(1)
bpy.context.view_layer.update()
pts = {b.name: tuple(arm.matrix_world @ b.head) for b in arm.pose.bones}
report("delivered GLB f1", pts, [("DEF-foot.L", "DEF-toe.L"), ("DEF-foot.R", "DEF-toe.R")])

# 4. Blender's own BVH importer, frame 1
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.context.scene.render.fps = 30
bpy.ops.import_anim.bvh(filepath=BVH, use_fps_scale=False,
                        rotate_mode="NATIVE", axis_forward="-Z", axis_up="Y")
arm = next(o for o in bpy.data.objects if o.type == "ARMATURE")
bpy.context.scene.frame_set(1)
bpy.context.view_layer.update()
pts = {b.name: tuple(arm.matrix_world @ b.head) for b in arm.pose.bones}
report("blender import f1", pts, [("LeftFoot", "LeftToeBase"), ("RightFoot", "RightToeBase")])
