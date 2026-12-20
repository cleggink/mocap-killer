"""Guided per-part skin: each shell is weighted only among its own bones.

Rejected approaches: bone-heat automatic weights solve 0 influences on this
kitbash; free nearest-bone blending lets a gauntlet vertex pick up the hips
(measured 169x stretch); the original analytic weights tear the boots (15x).

This keeps the part structure that made the original workable and fixes its
weakness: inside a part, every vertex is assigned to its nearest bone *among that
part's own bones*, then the weight field is diffused along the part's own mesh
edges. Influence can never jump to a bone the part was not bound to, and the seam
between two bones becomes a gradient instead of a tear.

    blender -b out/thanos_rigged.blend --python tools/skin_guided.py -- \
        --blend out/thanos_guided.blend --fbx out/thanos_guided.fbx --iterations 12
"""

import argparse
import math
import sys

import bpy
import numpy as np


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--blend", required=True)
    ap.add_argument("--fbx", required=True)
    ap.add_argument("--rig", default="ThanosRig")
    ap.add_argument("--iterations", type=int, default=12)
    ap.add_argument("--max-influences", type=int, default=4)
    ap.add_argument("--rotate-y", type=float, default=0.0)
    ap.add_argument("--no-export", action="store_true")
    return ap.parse_args(argv)


def segment_distance(points, head, tail):
    seg = tail - head
    seg_len2 = float(seg @ seg) or 1e-9
    s = np.clip(((points - head) @ seg) / seg_len2, 0.0, 1.0)[:, None]
    return np.linalg.norm(points - (head + s * seg), axis=1)


def skin_part(obj, rig, iterations, max_influences):
    """Weight one shell among the bones it was already bound to, smoothing on its edges."""
    allowed = [vg.name for vg in obj.vertex_groups if vg.name in rig.data.bones]
    if not allowed:
        allowed = [b.name for b in rig.data.bones if b.use_deform]

    n = len(obj.data.vertices)
    co = np.empty(n * 3, dtype=np.float32)
    obj.data.vertices.foreach_get("co", co)
    co = co.reshape(-1, 3)
    world = np.array(obj.matrix_world, dtype=np.float32)
    co = co @ world[:3, :3].T + world[:3, 3]

    # Bones are stored in armature-local space; the vertices above are in world
    # space. The rig carries a -90 deg X rotation, so comparing the two directly
    # assigns every vertex to a bone 90 deg away.
    rig_world = np.array(rig.matrix_world, dtype=np.float32)

    def to_world(point):
        return (rig_world @ np.array([*point, 1.0], dtype=np.float32))[:3]

    dist = np.stack([
        segment_distance(co,
                         to_world(rig.data.bones[name].head_local),
                         to_world(rig.data.bones[name].tail_local))
        for name in allowed])
    nearest = np.argmin(dist, axis=0)

    weights = np.zeros((n, len(allowed)), dtype=np.float32)
    weights[np.arange(n), nearest] = 1.0

    edges = np.empty(len(obj.data.edges) * 2, dtype=np.int32)
    obj.data.edges.foreach_get("vertices", edges)
    edges = edges.reshape(-1, 2)
    e0, e1 = edges[:, 0], edges[:, 1]
    deg = np.zeros(n, dtype=np.float32)
    np.add.at(deg, e0, 1.0)
    np.add.at(deg, e1, 1.0)
    deg[deg == 0] = 1.0

    for _ in range(iterations):
        acc = np.zeros_like(weights)
        np.add.at(acc, e0, weights[e1])
        np.add.at(acc, e1, weights[e0])
        weights = 0.5 * weights + 0.5 * (acc / deg[:, None])
        weights /= weights.sum(axis=1, keepdims=True)

    if max_influences < weights.shape[1]:
        cut = np.partition(-weights, max_influences - 1, axis=1)[:, max_influences - 1]
        weights[weights < -cut[:, None]] = 0.0
        weights /= weights.sum(axis=1, keepdims=True)

    for vg in list(obj.vertex_groups):
        obj.vertex_groups.remove(vg)
    for bone_index, name in enumerate(allowed):
        group = obj.vertex_groups.new(name=name)
        column = weights[:, bone_index]
        for vertex in np.nonzero(column > 1e-4)[0]:
            group.add([int(vertex)], float(column[vertex]), "REPLACE")

    return len(allowed), float(weights.sum(axis=1).min()), float(weights.sum(axis=1).max())


def main():
    args = parse_args()
    rig = bpy.data.objects[args.rig]
    parts = [o for o in bpy.context.scene.objects if o.type == "MESH"]

    for obj in parts:
        bones, lo, hi = skin_part(obj, rig, args.iterations, args.max_influences)
        print("PART_SKIN", obj.name, "BONES", bones, "SUM", round(lo, 3), round(hi, 3))

    # Merge into one object with identity transform in rig space.
    collection = bpy.context.collection
    copies = []
    for obj in parts:
        mesh = obj.data.copy()
        mesh.transform(rig.matrix_world.inverted() @ obj.matrix_world)
        new = bpy.data.objects.new(obj.name + "_rest", mesh)
        collection.objects.link(new)
        for vg in obj.vertex_groups:
            new.vertex_groups.new(name=vg.name)  # weights travel inside the mesh data
        new.parent = rig
        new.matrix_parent_inverse = rig.matrix_world.inverted()
        new.matrix_basis = rig.matrix_world
        mod = new.modifiers.new("Armature", "ARMATURE")
        mod.object = rig
        copies.append(new)

    for obj in parts:
        bpy.data.objects.remove(obj, do_unlink=True)

    active = max(copies, key=lambda o: len(o.data.vertices))
    bpy.ops.object.select_all(action="DESELECT")
    for obj in copies:
        obj.select_set(True)
    bpy.context.view_layer.objects.active = active
    bpy.ops.object.join()
    joined = bpy.context.view_layer.objects.active
    joined.name = "ThanosBody"
    print("GUIDED_MESH", joined.name, "VERTS", len(joined.data.vertices),
          "GROUPS", len(joined.vertex_groups),
          "MODIFIERS", [m.type for m in joined.modifiers])

    if args.rotate_y:
        rig.rotation_mode = "XYZ"
        rig.rotation_euler.y += math.radians(args.rotate_y)
        bpy.context.view_layer.update()

    bpy.ops.wm.save_as_mainfile(filepath=args.blend)
    print("GUIDED_BLEND", args.blend)

    if args.no_export:
        return

    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.export_scene.fbx(
        filepath=args.fbx, use_selection=True, apply_scale_options="FBX_SCALE_NONE",
        bake_anim=True, bake_anim_use_all_bones=True, bake_anim_use_nla_strips=False,
        bake_anim_force_startend_keying=True, add_leaf_bones=False,
        mesh_smooth_type="FACE", path_mode="COPY", embed_textures=True,
        object_types={"ARMATURE", "MESH"})
    print("GUIDED_FBX", args.fbx)


main()
