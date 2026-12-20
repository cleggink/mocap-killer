"""Solve skin weights per vertex from bone-segment distance (rest pose).

Blender's bone-heat solver produces no influences on this kitbash (21 overlapping
shells), and the original analytic assignment weighted whole parts to bones, which
tears the boots (edges stretched 15x). This computes, for every vertex, its distance
to each deform bone segment and blends the few nearest with an inverse-power falloff,
so neighbouring vertices cannot end up on far-apart bones.

    blender -b out/thanos_rigged.blend --python tools/skin_nearest.py -- \
        --blend out/thanos_skin.blend --fbx out/thanos_skin.fbx --power 3 --bones 3
"""

import argparse
import sys

import bpy
import numpy as np
from mathutils import Matrix


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--blend", required=True)
    ap.add_argument("--fbx", required=True)
    ap.add_argument("--rig", default="ThanosRig")
    ap.add_argument("--bones", type=int, default=3, help="bones influencing each vertex")
    ap.add_argument("--power", type=float, default=3.0, help="falloff exponent")
    ap.add_argument("--rotate-y", type=float, default=90.0)
    ap.add_argument("--no-export", action="store_true")
    return ap.parse_args(argv)


def merge_parts(rig, collection):
    originals = [o for o in bpy.context.scene.objects if o.type == "MESH"]
    copies = []
    for obj in originals:
        mesh = obj.data.copy()
        mesh.transform(rig.matrix_world.inverted() @ obj.matrix_world)
        new = bpy.data.objects.new(obj.name + "_rest", mesh)
        collection.objects.link(new)
        new.parent = rig
        new.matrix_parent_inverse = Matrix.Identity(4)
        new.matrix_basis = Matrix.Identity(4)
        copies.append(new)
    for obj in originals:
        bpy.data.objects.remove(obj, do_unlink=True)

    active = max(copies, key=lambda o: len(o.data.vertices))
    bpy.ops.object.select_all(action="DESELECT")
    for obj in copies:
        obj.select_set(True)
    bpy.context.view_layer.objects.active = active
    bpy.ops.object.join()
    joined = bpy.context.view_layer.objects.active
    joined.name = "ThanosBody"
    return joined


def segment_distances(points, heads, tails):
    """Distance from every point to every bone segment. Returns (bones, points)."""
    out = np.empty((len(heads), len(points)), dtype=np.float32)
    for i, (h, t) in enumerate(zip(heads, tails)):
        seg = t - h
        seg_len2 = float(seg @ seg) or 1e-9
        rel = points - h
        s = np.clip((rel @ seg) / seg_len2, 0.0, 1.0)[:, None]
        closest = h + s * seg
        out[i] = np.linalg.norm(points - closest, axis=1)
    return out


def main():
    args = parse_args()
    rig = bpy.data.objects[args.rig]
    joined = merge_parts(rig, bpy.context.collection)

    for vg in list(joined.vertex_groups):
        joined.vertex_groups.remove(vg)
    for mod in list(joined.modifiers):
        joined.modifiers.remove(mod)

    deform = [b for b in rig.data.bones if b.use_deform]
    heads = np.array([np.array(b.head_local) for b in deform], dtype=np.float32)
    tails = np.array([np.array(b.tail_local) for b in deform], dtype=np.float32)

    verts = np.empty(len(joined.data.vertices) * 3, dtype=np.float32)
    joined.data.vertices.foreach_get("co", verts)
    verts = verts.reshape(-1, 3)

    dist = segment_distances(verts, heads, tails)          # (bones, verts)
    keep = min(args.bones, len(deform))
    nearest = np.argpartition(dist, keep - 1, axis=0)[:keep]  # (keep, verts)

    groups = [joined.vertex_groups.new(name=b.name) for b in deform]
    # VertexGroup.add takes one weight for all indices, so assignments are per vertex;
    # weights are normalised to sum to 1 before they are written.
    for vertex in range(verts.shape[0]):
        bones = nearest[:, vertex]
        d = dist[bones, vertex]
        w = 1.0 / np.power(d + 1e-4, args.power)
        w = w / w.sum()
        for k in range(keep):
            groups[int(bones[k])].add([vertex], float(w[k]), "REPLACE")

    mod = joined.modifiers.new("Armature", "ARMATURE")
    mod.object = rig
    joined.parent = rig

    print("SKIN_MESH", joined.name, "VERTS", len(verts), "BONES", len(deform))
    weighted = sum(1 for v in joined.data.vertices if v.groups)
    print("SKIN_WEIGHTED", weighted, "of", len(joined.data.vertices))
    sums = [sum(g.weight for g in v.groups) for v in joined.data.vertices[:2000]]
    print("SKIN_WEIGHT_SUM", round(min(sums), 4), round(max(sums), 4))

    import math
    if args.rotate_y:
        for obj in (rig, joined):
            obj.rotation_mode = "XYZ"
            obj.rotation_euler.y += math.radians(args.rotate_y)
        bpy.context.view_layer.update()

    bpy.ops.wm.save_as_mainfile(filepath=args.blend)
    print("SKIN_BLEND", args.blend)

    if args.no_export:
        return

    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.export_scene.fbx(
        filepath=args.fbx, use_selection=True, apply_scale_options="FBX_SCALE_NONE",
        bake_anim=True, bake_anim_use_all_bones=True, bake_anim_use_nla_strips=False,
        bake_anim_force_startend_keying=True, add_leaf_bones=False,
        mesh_smooth_type="FACE", path_mode="COPY", embed_textures=True,
        object_types={"ARMATURE", "MESH"})
    print("SKIN_FBX", args.fbx)


main()
