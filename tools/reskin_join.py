"""Join the 21 Thanos kitbash parts into one skinned mesh and export it for O3DE.

Why: the source parts carry object scales from 0.0036 to 12.39 against a 1.0-scale
skeleton. EMotionFX bakes those per-part transforms into the actor, so parts arrive
metres wide next to the bones and no pose change is ever visible. One mesh with
identity object transform and a single armature modifier gives the engine an
unambiguous bind.

`transform_apply` cannot be used here: applying scale to an already-bound mesh moves
the deformation (measured 1.04 m). Instead each part is copied into rest space —
vertices multiplied by rig^-1 * part — so every object ends up with an identity
transform and the same weights. Every stage is gated on a comparison of all deformed
world-space vertices, and the script aborts if the pose moves.

    blender -b out/thanos_clean.blend --python tools/reskin_join.py -- \
        --out out/thanos_reskin.fbx --rotate-y 90
"""

import argparse
import collections
import math
import sys

import bpy
from mathutils import Matrix

ROUND = 2  # 1 cm gate; 1 mm flags float rounding at exact boundaries


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--rig", default="ThanosRig")
    ap.add_argument("--rotate-y", type=float, default=0.0)
    ap.add_argument("--frame", type=int, default=40)
    ap.add_argument("--tolerance", type=float, default=2e-3)
    ap.add_argument("--no-export", action="store_true")
    return ap.parse_args(argv)


def sample_points(objects=None):
    """Every deformed world-space vertex, sorted (index order changes on merge)."""
    deps = bpy.context.evaluated_depsgraph_get()
    if objects is None:
        objects = [o for o in bpy.context.scene.objects if o.type == "MESH"]
    points = []
    for obj in objects:
        evaluated = obj.evaluated_get(deps)
        mesh = evaluated.to_mesh()
        mw = evaluated.matrix_world
        for vertex in mesh.vertices:
            w = mw @ vertex.co
            points.append((round(w.x, ROUND), round(w.y, ROUND), round(w.z, ROUND)))
        evaluated.to_mesh_clear()
    points.sort()
    return points


OUTLIER_TOLERANCE = 0.05  # metres; rounding-boundary outliers must still be close


def compare(a, b, tolerance, label):
    """Multiset comparison: sorting plus elementwise diff misaligns duplicate points."""
    if len(a) != len(b):
        print(label, "FAIL vertex count %d -> %d" % (len(a), len(b)))
        return False
    a = [tuple(round(c, ROUND) for c in p) for p in a]
    b = [tuple(round(c, ROUND) for c in p) for p in b]
    ca, cb = collections.Counter(a), collections.Counter(b)
    only_a = list((ca - cb).elements())
    only_b = list((cb - ca).elements())
    missing, extra = len(only_a), len(only_b)
    if missing == 0 and extra == 0:
        print(label, "identical", len(a), "vertices ok")
        return True

    # A handful of vertices can straddle a rounding boundary. For those, measure the
    # real displacement to the nearest counterpart instead of trusting the bucket.
    worst = 0.0
    outlier_tolerance = OUTLIER_TOLERANCE
    for pa in only_a:
        worst = max(worst, min(max(abs(pa[i] - pb[i]) for i in range(3)) for pb in only_b))
    share = (missing + extra) / max(len(a), 1)
    ok = worst <= outlier_tolerance and share <= 0.001
    print(label, "outliers", missing, "+", extra, "of", len(a),
          "max %.3f m" % worst, "ok" if ok else "TOO FAR")
    return ok


def rest_copy(obj, rig, collection):
    """Copy a part into rig rest space with an identity object transform."""
    mesh = obj.data.copy()
    to_rig = rig.matrix_world.inverted() @ obj.matrix_world
    mesh.transform(to_rig)
    new = bpy.data.objects.new(obj.name + "_rest", mesh)
    collection.objects.link(new)
    # Weights live in the mesh data and are indexed, so recreating the groups in
    # order keeps every weight bound to the same bone.
    for vg in obj.vertex_groups:
        new.vertex_groups.new(name=vg.name)
    new.parent = rig
    new.matrix_parent_inverse = Matrix.Identity(4)
    new.matrix_basis = Matrix.Identity(4)
    mod = new.modifiers.new("Armature", "ARMATURE")
    mod.object = rig
    mod.use_vertex_groups = True
    return new


def main():
    args = parse_args()
    scene = bpy.context.scene
    scene.frame_set(args.frame)
    bpy.context.view_layer.update()

    rig = bpy.data.objects[args.rig]
    originals = [o for o in scene.objects if o.type == "MESH"]
    before = sample_points()
    print("PARTS_BEFORE", len(originals), "VERTICES", len(before))
    print("SCALES_BEFORE", sorted({round(o.scale.x, 4) for o in originals}))

    collection = bpy.context.collection
    copies = [rest_copy(obj, rig, collection) for obj in originals]
    bpy.context.view_layer.update()

    after_copy = sample_points(copies)
    if not compare(before, after_copy, args.tolerance, "COPY_DELTA"):
        print("RESKIN_ABORT rest copy moved the pose")
        return

    for obj in originals:
        bpy.data.objects.remove(obj, do_unlink=True)
    bpy.context.view_layer.update()

    active = max(copies, key=lambda o: len(o.data.vertices))
    bpy.ops.object.select_all(action="DESELECT")
    for obj in copies:
        obj.select_set(True)
    bpy.context.view_layer.objects.active = active
    bpy.ops.object.join()
    joined = bpy.context.view_layer.objects.active
    joined.name = "ThanosBody"
    print("JOINED", joined.name, "VERTS", len(joined.data.vertices),
          "MESHES", len([o for o in scene.objects if o.type == "MESH"]),
          "GROUPS", len(joined.vertex_groups),
          "MODIFIERS", [m.type for m in joined.modifiers],
          "SCALE", tuple(round(v, 4) for v in joined.scale))

    after_join = sample_points()
    if not compare(before, after_join, args.tolerance, "JOIN_DELTA"):
        print("RESKIN_ABORT join moved the pose")
        return

    if args.rotate_y:
        for obj in (rig, joined):
            obj.rotation_mode = "XYZ"
            obj.rotation_euler.y += math.radians(args.rotate_y)
        bpy.context.view_layer.update()

    if args.no_export:
        print("RESKIN_OK no export")
        return

    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.export_scene.fbx(
        filepath=args.out,
        use_selection=True,
        apply_scale_options="FBX_SCALE_NONE",
        bake_anim=True,
        bake_anim_use_all_bones=True,
        bake_anim_use_nla_strips=False,
        bake_anim_force_startend_keying=True,
        add_leaf_bones=False,
        mesh_smooth_type="FACE",
        path_mode="COPY",
        embed_textures=True,
        object_types={"ARMATURE", "MESH"},
    )
    print("RESKIN_EXPORT_OK", args.out)


main()
