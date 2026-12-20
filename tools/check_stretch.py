"""Measure per-edge skin stretch over the clip to find distorted frames.

A limb that renders as a stretched sheet is an edge whose deformed length is many
times its rest length: the vertices are weighted to bones that have moved apart.
Reporting the worst edge ratio per frame turns "it looks broken" into a frame list.

    blender -b out/thanos_rigged.blend --python tools/check_stretch.py -- \
        [--step 2] [--top 12]
"""

import argparse
import sys

import bpy
import numpy as np


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--step", type=int, default=2)
    ap.add_argument("--top", type=int, default=12)
    return ap.parse_args(argv)


def mesh_arrays(obj):
    mesh = obj.data
    verts = np.empty(len(mesh.vertices) * 3, dtype=np.float32)
    mesh.vertices.foreach_get("co", verts)
    edges = np.empty(len(mesh.edges) * 2, dtype=np.int32)
    mesh.edges.foreach_get("vertices", edges)
    return verts.reshape(-1, 3), edges.reshape(-1, 2)


def evaluated_verts(obj, deps):
    ev = obj.evaluated_get(deps)
    mesh = ev.to_mesh()
    arr = np.empty(len(mesh.vertices) * 3, dtype=np.float32)
    mesh.vertices.foreach_get("co", arr)
    ev.to_mesh_clear()
    return arr.reshape(-1, 3)


def main():
    args = parse_args()
    scene = bpy.context.scene
    parts = [o for o in scene.objects if o.type == "MESH"]

    rest = {}
    for obj in parts:
        verts, edges = mesh_arrays(obj)
        a, b = verts[edges[:, 0]], verts[edges[:, 1]]
        rest[obj.name] = (obj, edges, np.linalg.norm(a - b, axis=1) + 1e-9)

    frames = list(range(scene.frame_start, scene.frame_end + 1, args.step))
    rows = []
    for frame in frames:
        scene.frame_set(frame)
        deps = bpy.context.evaluated_depsgraph_get()
        worst_ratio, worst_part, worst_count = 1.0, "-", 0
        for name, (obj, edges, rest_len) in rest.items():
            co = evaluated_verts(obj, deps)
            a, b = co[edges[:, 0]], co[edges[:, 1]]
            ratio = np.linalg.norm(a - b, axis=1) / rest_len
            if ratio.size and ratio.max() > worst_ratio:
                worst_ratio = float(ratio.max())
                worst_part = name
                worst_count = int((ratio > 3.0).sum())
        rows.append((worst_ratio, frame, worst_part, worst_count))

    rows.sort(reverse=True)
    print("FRAMES", len(frames), " PARTS", len(parts))
    print("RATIO  FRAME  PART  EDGES_OVER_3X")
    for ratio, frame, part, count in rows[:args.top]:
        print("%.2f  %4d  %s  %d" % (ratio, frame, part, count))
    over = [r for r in rows if r[0] > 3.0]
    print("FRAMES_OVER_3X", len(over), sorted(r[1] for r in over))


main()
