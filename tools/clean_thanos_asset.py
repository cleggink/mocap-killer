#!/usr/bin/env python3
"""Turn the Thanos kitbash glTF into one clean, rig-ready mesh.

The source is 21 mesh objects with no armature and object scales from 0.004 to
12.392, so nothing can be measured or skinned reliably against it. This step:

  1. drops stray primitives (default-named, <= 8 verts) and reports them. None are
     expected in the shipped asset - an earlier reading of "22 parts plus a Cube at
     +-1 m" was Blender's startup cube left in the scene by the inspection script,
     which is why this step starts from an empty file and reports what it drops,
  2. bakes every part's rotation, scale and location into its vertices, so each
     object ends up with an identity transform,
  3. joins the parts into a single mesh at the origin,
  4. proves nothing moved: world bounds of the *retained* parts must be identical
     before and after, to 1 mm.

Nothing is skinned here; binding is the next step, and the earlier session's
lesson is that a bake done after binding moves the deformation (measured 1.04 m).
Doing it on an unbound mesh is safe and keeps the check meaningful.

    blender -b --factory-startup --python tools/clean_thanos_asset.py -- \
        --input /home/zero/O3DE/Projects/Test/Assets/Characters/Thanos/thanos.gltf \
        --blend out/thanos_clean.blend --report out/clean_asset.json
"""

import argparse
import json
import math
import sys

import bpy
from mathutils import Vector

STRAY_NAMES = {"cube", "sphere", "plane", "icosphere", "cylinder", "cone", "uvsphere"}
STRAY_MAX_VERTS = 8


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", required=True)
    ap.add_argument("--blend", required=True)
    ap.add_argument("--report", default=None)
    ap.add_argument("--name", default="ThanosBody")
    ap.add_argument("--tolerance", type=float, default=1e-3, help="bounds gate, metres")
    return ap.parse_args(argv)


def world_bounds(objects):
    """Min/max over real world-space vertices, not bounding boxes.

    Bound boxes are cached AABBs and are too coarse to gate a transform bake on;
    the whole point of the check is that no vertex moves.
    """
    mn, mx = [1e9] * 3, [-1e9] * 3
    deps = bpy.context.evaluated_depsgraph_get()
    for obj in objects:
        ev = obj.evaluated_get(deps)
        mesh = ev.to_mesh()
        mw = ev.matrix_world
        for vertex in mesh.vertices:
            w = mw @ vertex.co
            for i in range(3):
                mn[i] = min(mn[i], w[i])
                mx[i] = max(mx[i], w[i])
        ev.to_mesh_clear()
    return mn, mx


def bake_world_into_data(obj):
    """Fold matrix_world into the vertices, leaving an identity transform.

    `transform_apply` only bakes the object's local matrix, and the glTF importer
    parents parts under empties, so it drifted 57 mm here. This is exact: bake the
    full world matrix, then clear the parent and reset the transform.
    """
    if obj.data.users > 1:
        obj.data = obj.data.copy()
    obj.data.transform(obj.matrix_world)
    obj.parent = None
    obj.matrix_parent_inverse.identity()
    obj.matrix_basis.identity()
    obj.matrix_world.identity()


def is_stray(obj):
    name = obj.name.split(".")[0].lower()
    return name in STRAY_NAMES and len(obj.data.vertices) <= STRAY_MAX_VERTS


def main():
    args = parse_args()
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=args.input)

    meshes = [o for o in bpy.context.scene.objects if o.type == "MESH"]
    strays = [o for o in meshes if is_stray(o)]
    keep = [o for o in meshes if o not in strays]
    if not keep:
        print("CLEAN FAIL: nothing left after removing strays")
        return 1

    before = world_bounds(keep)
    before_counts = {"objects": len(keep), "vertices": sum(len(o.data.vertices) for o in keep),
                     "polygons": sum(len(o.data.polygons) for o in keep)}
    materials = sorted({ms.material.name for o in keep for ms in o.material_slots if ms.material})
    uv_layers = sorted({uv.name for o in keep for uv in o.data.uv_layers})

    for obj in strays:
        print("STRAY %-24s verts=%d  removed" % (obj.name, len(obj.data.vertices)))
        bpy.data.objects.remove(obj, do_unlink=True)

    # Bake transform into vertices. Safe here: nothing is bound to an armature yet.
    for obj in keep:
        bake_world_into_data(obj)
    bpy.context.view_layer.update()

    after_bake = world_bounds(keep)
    drift = max(abs(after_bake[i][j] - before[i][j]) for i in range(2) for j in range(3))
    if drift > args.tolerance:
        print("CLEAN FAIL: baking moved geometry by %.4f m (limit %.4f)" % (drift, args.tolerance))
        return 1

    bpy.ops.object.select_all(action="DESELECT")
    for obj in keep:
        obj.select_set(True)
    bpy.context.view_layer.objects.active = keep[0]
    bpy.ops.object.join()
    body = bpy.context.view_layer.objects.active
    body.name = args.name
    body.data.name = args.name

    after = world_bounds([body])
    drift = max(abs(after[i][j] - before[i][j]) for i in range(2) for j in range(3))
    if drift > args.tolerance:
        print("CLEAN FAIL: join moved geometry by %.4f m (limit %.4f)" % (drift, args.tolerance))
        return 1

    coords = [0.0] * (len(body.data.vertices) * 3)
    body.data.vertices.foreach_get("co", coords)
    nonfinite = sum(1 for v in coords if not math.isfinite(v))
    if nonfinite:
        print("CLEAN FAIL: %d non-finite vertex coordinates" % nonfinite)
        return 1

    transform = [round(v, 6) for row in body.matrix_world for v in row]
    identity = [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1]
    if transform != identity:
        print("CLEAN FAIL: joined object transform is not identity: %s" % transform)
        return 1

    height = after[1][2] - after[0][2]
    report = {
        "input": args.input,
        "strays_removed": [o.name for o in strays],
        "objects_in": before_counts["objects"],
        "objects_out": 1,
        "vertices_in": before_counts["vertices"],
        "vertices_out": len(body.data.vertices),
        "polygons_out": len(body.data.polygons),
        "materials": materials,
        "uv_layers": uv_layers,
        "bounds_before": [[round(v, 4) for v in before[0]], [round(v, 4) for v in before[1]]],
        "bounds_after": [[round(v, 4) for v in after[0]], [round(v, 4) for v in after[1]]],
        "bounds_drift_m": round(drift, 6),
        "nonfinite_vertices": nonfinite,
        "object_transform_identity": True,
        "height_m": round(height, 4),
    }

    bpy.ops.wm.save_as_mainfile(filepath=args.blend)
    if args.report:
        with open(args.report, "w") as fh:
            json.dump(report, fh, indent=2)

    print("CLEAN OK  objects %d -> 1  vertices %d -> %d  polys %d" % (
        before_counts["objects"], before_counts["vertices"], len(body.data.vertices),
        len(body.data.polygons)))
    print("  bounds %s .. %s  (drift %.6f m, height %.3f m)" % (
        [round(v, 3) for v in after[0]], [round(v, 3) for v in after[1]], drift, height))
    print("  materials %d, uv layers %s, strays removed %d" % (
        len(materials), uv_layers, len(strays)))
    print("  saved %s" % args.blend)
    return 0


if __name__ == "__main__":
    sys.exit(main())
