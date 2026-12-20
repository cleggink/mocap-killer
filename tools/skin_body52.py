#!/usr/bin/env python3
"""Skin the clean single-mesh Thanos to the fitted 52-bone rig, and prove it binds.

The mesh is one 113,632-vertex shell, so the per-part tricks the older rig needed do
not apply here. Weights come from distance to each bone segment (four nearest, inverse
power falloff) and are then diffused along the mesh's own edges, which turns the seam
between two bones into a gradient instead of a tear. The result is gated by posing the
rig hard (elbows 75 degrees, knees 60) and measuring how far every edge stretches:
anything over 2x means a vertex is weighted to a bone that has moved away, which is
what "the arm is a sheet" looks like numerically.

    blender -b out/thanos_rigged.blend --python tools/skin_body52.py -- \
        --blend out/thanos_skinned.blend --report out/skin_report.json
"""

import argparse
import json
import sys

import bpy
import numpy as np
from mathutils import Matrix

STRETCH_GATE = 2.0


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--blend", default="out/thanos_skinned.blend")
    ap.add_argument("--report", default="out/skin_report.json")
    ap.add_argument("--rig", default="ThanosRig52")
    ap.add_argument("--mesh", default="ThanosBody")
    ap.add_argument("--bones", type=int, default=4)
    ap.add_argument("--power", type=float, default=4.0)
    ap.add_argument("--smoothing", type=int, default=6)
    ap.add_argument("--mode", choices=("distance", "auto"), default="distance",
                    help="auto: Blender bone-heat weights; distance: segment falloff")
    ap.add_argument("--chain-levels", type=int, default=3,
                    help="a vertex may only use bones this many links from its nearest "
                         "bone's chain (0 disables). Without it the hanging hands sit "
                         "next to the thighs and pick up RightUpLeg weight")
    ap.add_argument("--weld-mm", type=float, default=2.0,
                    help="average weights across edges shorter than this, so duplicated "
                         "seam vertices deform together")
    return ap.parse_args(argv)


def segment_distances(points, heads, tails):
    out = np.empty((len(heads), len(points)), dtype=np.float32)
    for i, (h, t) in enumerate(zip(heads, tails)):
        seg = t - h
        seg_len2 = float(seg @ seg) or 1e-9
        rel = points - h
        s = np.clip((rel @ seg) / seg_len2, 0.0, 1.0)[:, None]
        out[i] = np.linalg.norm(points - (h + s * seg), axis=1)
    return out


def diffuse(weights, edges, iterations):
    """Average each vertex's weights with its neighbours', a few times."""
    a, b = edges[:, 0], edges[:, 1]
    for _ in range(iterations):
        acc = np.zeros_like(weights)
        np.add.at(acc, a, weights[b])
        np.add.at(acc, b, weights[a])
        degree = np.zeros(len(weights), dtype=np.float32)
        np.add.at(degree, a, 1.0)
        np.add.at(degree, b, 1.0)
        degree[degree == 0] = 1.0
        weights = 0.5 * weights + 0.5 * (acc / degree[:, None])
    return weights


def chain_limits(weights, nearest, bones, levels):
    """Zero influences from bones outside the nearest bone's own chain.

    Distance alone puts the thigh on the hand: the mesh stands with the hands beside
    the hips, so a 0.5 m hand vertex can be nearer RightUpLeg than the spine. 5% of a
    thigh on a hand vertex is invisible in a still and a 30x edge ratio in motion.
    """
    if levels <= 0:
        return weights
    index = {b.name: i for i, b in enumerate(bones)}
    allowed = np.zeros((len(bones), len(bones)), dtype=bool)
    for i, bone in enumerate(bones):
        chain = {i}
        node, depth = bone.parent, 0
        while node is not None and depth < levels:
            chain.add(index[node.name])
            node, depth = node.parent, depth + 1
        for child in bone.children:
            chain.add(index[child.name])
        allowed[i, list(chain)] = True
    mask = allowed[nearest]
    kept = weights * mask
    empty = kept.sum(axis=1) <= 0.0
    kept[empty] = weights[empty]          # never leave a vertex unweighted
    return kept


def weld_short_edges(weights, verts, edges, max_len, rounds=4):
    """Average weights across near-coincident seam edges.

    The joined kitbash keeps duplicate vertices at every part seam, some 0.1-0.5 mm
    apart. Two weights 5% apart on a 0.5 mm edge is a 30x ratio the moment the arm
    moves, so the seam is welded before the weights are written.
    """
    if max_len <= 0.0:
        return weights
    rest = np.linalg.norm(verts[edges[:, 0]] - verts[edges[:, 1]], axis=1)
    short = edges[rest < max_len]
    if len(short) == 0:
        return weights
    a, b = short[:, 0], short[:, 1]
    for _ in range(rounds):
        updated = weights.copy()
        updated[a] = 0.5 * (weights[a] + weights[b])
        updated[b] = 0.5 * (weights[b] + weights[a])
        weights = updated
    return weights


def pose_test(rig, mesh, bones_and_angles):
    """Rotate a few bones, measure edge stretch, then restore the rest pose."""
    for name, degrees in bones_and_angles:
        bone = rig.pose.bones[name]
        bone.rotation_mode = "XYZ"
        bone.rotation_euler.x += np.radians(degrees)
    bpy.context.view_layer.update()

    depsgraph = bpy.context.evaluated_depsgraph_get()
    evaluated = mesh.evaluated_get(depsgraph)
    deformed = evaluated.to_mesh()
    coords = np.empty(len(deformed.vertices) * 3, dtype=np.float32)
    deformed.vertices.foreach_get("co", coords)
    coords = coords.reshape(-1, 3)
    evaluated.to_mesh_clear()

    rest = np.empty(len(mesh.data.vertices) * 3, dtype=np.float32)
    mesh.data.vertices.foreach_get("co", rest)
    rest = rest.reshape(-1, 3)

    edges = np.empty(len(mesh.data.edges) * 2, dtype=np.int32)
    mesh.data.edges.foreach_get("vertices", edges)
    edges = edges.reshape(-1, 2)

    rest_len = np.linalg.norm(rest[edges[:, 0]] - rest[edges[:, 1]], axis=1)
    posed_len = np.linalg.norm(coords[edges[:, 0]] - coords[edges[:, 1]], axis=1)
    valid = rest_len > 1e-5
    ratio = posed_len[valid] / rest_len[valid]

    for name, degrees in bones_and_angles:
        rig.pose.bones[name].rotation_euler.x -= np.radians(degrees)
    bpy.context.view_layer.update()

    displacement = np.linalg.norm(coords - rest, axis=1)
    return {
        "max_ratio": round(float(ratio.max()), 3),
        "p999_ratio": round(float(np.quantile(ratio, 0.999)), 3),
        "edges_over_gate": int((ratio > STRETCH_GATE).sum()),
        "edges": int(valid.sum()),
        # a rig with no weights deforms nothing and scores a perfect 1.00 on stretch;
        # this is what tells the two apart
        "max_displacement_mm": round(float(displacement.max()) * 1000, 2),
        "moved_vertices": int((displacement > 0.001).sum()),
    }


def main():
    args = parse_args()
    rig = bpy.data.objects[args.rig]
    mesh = bpy.data.objects[args.mesh]

    for group in list(mesh.vertex_groups):
        mesh.vertex_groups.remove(group)
    for modifier in list(mesh.modifiers):
        mesh.modifiers.remove(modifier)

    deform = [b for b in rig.data.bones if b.use_deform]
    heads = np.array([tuple(b.head_local) for b in deform], dtype=np.float32)
    tails = np.array([tuple(b.tail_local) for b in deform], dtype=np.float32)

    verts = np.empty(len(mesh.data.vertices) * 3, dtype=np.float32)
    mesh.data.vertices.foreach_get("co", verts)
    verts = verts.reshape(-1, 3)
    if mesh.matrix_world != Matrix.Identity(4):
        # weights are solved in armature space, so bring the vertices there first
        inv = np.array(rig.matrix_world.inverted() @ mesh.matrix_world)
        verts = verts @ inv[:3, :3].T + inv[:3, 3]

    if args.mode == "auto":
        bpy.ops.object.select_all(action="DESELECT")
        mesh.select_set(True)
        rig.select_set(True)
        bpy.context.view_layer.objects.active = rig
        bpy.ops.object.parent_set(type="ARMATURE_AUTO")
        groups = [g.name for g in mesh.vertex_groups if g.name in {b.name for b in deform}]
        print("AUTO_WEIGHTS groups=%d" % len(groups))
        empty = sum(1 for v in mesh.data.vertices if not v.groups)
        print("AUTO_WEIGHTS unweighted=%d" % empty)
        report = {"rig": rig.name, "mesh": mesh.name, "vertices": int(len(verts)),
                  "bones": len(deform), "mode": "auto", "groups": len(groups),
                  "unweighted_vertices": empty, "stretch_gate": STRETCH_GATE}
        report["pose_tests"] = {
            "elbows_75": pose_test(rig, mesh, [("LeftForeArm", 75.0), ("RightForeArm", 75.0)]),
            "knees_60": pose_test(rig, mesh, [("LeftLeg", 60.0), ("RightLeg", 60.0)]),
            "shoulders_60": pose_test(rig, mesh, [("LeftArm", 60.0), ("RightArm", 60.0)]),
        }
        report["passed"] = all(t["max_ratio"] <= STRETCH_GATE and t["moved_vertices"] > 1000
                          for t in report["pose_tests"].values())
        bpy.ops.wm.save_as_mainfile(filepath=args.blend)
        with open(args.report, "w") as fh:
            json.dump(report, fh, indent=2)
        for name, test in report["pose_tests"].items():
            print("  %-14s max_ratio=%.2f p999=%.2f over_gate=%d moved=%d max_disp=%.1fmm" % (
                name, test["max_ratio"], test["p999_ratio"], test["edges_over_gate"],
                test["moved_vertices"], test["max_displacement_mm"]))
        print("  PASSED %s -> %s" % (report["passed"], args.blend))
        return 0 if report["passed"] else 1

    dist = segment_distances(verts, heads, tails)
    keep = min(args.bones, len(deform))
    nearest = np.argpartition(dist, keep - 1, axis=0)[:keep]

    # assign per bone first (bones x verts, matching the distance matrix), then
    # transpose: everything downstream works per vertex across the bone columns
    weights = np.zeros_like(dist, dtype=np.float32)
    rows = np.arange(len(verts))[None, :]
    d = dist[nearest, rows]
    w = 1.0 / np.power(d + 1e-3, args.power)
    w /= w.sum(axis=0, keepdims=True)
    weights[nearest, rows] = w
    weights = np.ascontiguousarray(weights.T)

    edges = np.empty(len(mesh.data.edges) * 2, dtype=np.int32)
    mesh.data.edges.foreach_get("vertices", edges)
    edges = edges.reshape(-1, 2)
    weights = diffuse(weights, edges, args.smoothing)

    # keep the strongest influences only, then normalise again
    if keep < weights.shape[1]:
        cutoff = np.partition(weights, -keep, axis=1)[:, -keep][:, None]
        weights[weights < cutoff] = 0.0
    sums = weights.sum(axis=1, keepdims=True)
    sums[sums == 0] = 1.0
    weights /= sums

    # cross-limb leaks, then seam welding; both are needed (see helpers)
    weights = chain_limits(weights, np.argmin(dist, axis=0), deform, args.chain_levels)
    weights = weld_short_edges(weights, verts, edges, args.weld_mm / 1000.0)
    if keep < weights.shape[1]:
        cutoff = np.partition(weights, -keep, axis=1)[:, -keep][:, None]
        weights[weights < cutoff] = 0.0
    sums = weights.sum(axis=1, keepdims=True)
    sums[sums == 0] = 1.0
    weights /= sums

    groups = [mesh.vertex_groups.new(name=b.name) for b in deform]
    for bone_index, group in enumerate(groups):
        column = weights[:, bone_index]
        for vertex in np.nonzero(column > 1e-4)[0]:
            group.add([int(vertex)], float(column[vertex]), "REPLACE")

    modifier = mesh.modifiers.new("Armature", "ARMATURE")
    modifier.object = rig
    mesh.parent = rig
    mesh.matrix_parent_inverse = rig.matrix_world.inverted()

    influences = (weights > 1e-4).sum(axis=1)
    report = {
        "rig": rig.name,
        "mesh": mesh.name,
        "vertices": int(len(verts)),
        "bones": len(deform),
        "influences_max": int(influences.max()),
        "influences_mean": round(float(influences.mean()), 2),
        "weight_sum_range": [round(float(sums.min()), 4), round(float(sums.max()), 4)],
        "unweighted_vertices": int((sums.ravel() <= 0.0).sum()),
        "smoothing_iterations": args.smoothing,
        "chain_levels": args.chain_levels,
        "weld_mm": args.weld_mm,
        "stretch_gate": STRETCH_GATE,
    }
    report["pose_tests"] = {
        "elbows_75": pose_test(rig, mesh, [("LeftForeArm", 75.0), ("RightForeArm", 75.0)]),
        "knees_60": pose_test(rig, mesh, [("LeftLeg", 60.0), ("RightLeg", 60.0)]),
        "shoulders_60": pose_test(rig, mesh, [("LeftArm", 60.0), ("RightArm", 60.0)]),
    }
    report["passed"] = all(t["max_ratio"] <= STRETCH_GATE and t["moved_vertices"] > 1000
                          for t in report["pose_tests"].values())

    bpy.ops.wm.save_as_mainfile(filepath=args.blend)
    with open(args.report, "w") as fh:
        json.dump(report, fh, indent=2)

    print("SKIN vertices=%d bones=%d influences_mean=%.2f unweighted=%d" % (
        report["vertices"], report["bones"], report["influences_mean"],
        report["unweighted_vertices"]))
    for name, test in report["pose_tests"].items():
        print("  %-14s max_ratio=%.2f p999=%.2f over_gate=%d moved=%d max_disp=%.1fmm" % (
            name, test["max_ratio"], test["p999_ratio"], test["edges_over_gate"],
            test["moved_vertices"], test["max_displacement_mm"]))
    print("  PASSED %s -> %s" % (report["passed"], args.blend))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
