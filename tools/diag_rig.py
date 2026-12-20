"""Numeric diagnostics for the built rig: bone positions, scales, evaluated mesh bounds."""
import json

import bpy
from mathutils import Vector

rig = bpy.data.objects["ThanosRig"]
scene = bpy.context.scene
out = {"frames": {}, "rest": {}, "mesh_extent": {}}

for bone in rig.data.bones:
    out["rest"][bone.name] = {
        "head": [round(v, 4) for v in bone.head_local],
        "tail": [round(v, 4) for v in bone.tail_local],
        "length": round(bone.length, 4),
    }

dep = bpy.context.evaluated_depsgraph_get()


def measured_extent():
    mins = Vector((1e9, 1e9, 1e9))
    maxs = Vector((-1e9, -1e9, -1e9))
    for obj in bpy.data.objects:
        if obj.type != "MESH":
            continue
        ev = obj.evaluated_get(dep)
        mesh = ev.to_mesh()
        mw = ev.matrix_world
        for vert in mesh.vertices:
            p = mw @ vert.co
            mins = Vector((min(mins[i], p[i]) for i in range(3)))
            maxs = Vector((max(maxs[i], p[i]) for i in range(3)))
        ev.to_mesh_clear()
    return [round(v, 3) for v in mins], [round(v, 3) for v in maxs]


for frame in (1, 60, 110, 150, 200):
    scene.frame_set(frame)
    dep.update()
    bones = {}
    for name in ("Hips", "Spine2", "Neck", "Head", "LeftArm", "LeftForeArm", "LeftHand",
                 "RightArm", "LeftUpLeg", "LeftLeg", "LeftFoot", "RightFoot"):
        pbone = rig.pose.bones[name]
        bones[name] = {
            "head": [round(v, 3) for v in (rig.matrix_world @ pbone.head)],
            "tail": [round(v, 3) for v in (rig.matrix_world @ pbone.tail)],
            "scale": [round(v, 3) for v in pbone.scale],
        }
    lo, hi = measured_extent()
    out["frames"][frame] = {"bones": bones, "mesh_min": lo, "mesh_max": hi,
                            "mesh_height": round(hi[2] - lo[2], 3)}

print("DIAG_JSON:" + json.dumps(out))
