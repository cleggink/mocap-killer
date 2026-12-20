#!/usr/bin/env python3
"""Quality-side anatomy of a failing deformation frame.

Rigging's `stretch_clip.json` says max ratio 3.92 against a 2.0 gate and a
82.4 mm gap against 25 mm, but not *which* edges fail.  This script names them:
for each requested frame it lists every visible edge over either gate with its
rest length, its dominant bone on each end, whether the two ends are driven by
different bones (a cross-joint bridge) or the same bone (a torn seam), and
counts by bone pair.  It also prints the left-knee extension curve of the baked
armature with the same 180-minus-angle convention as tools/qa_knee_curve.py, so
the clip's strike can be compared with the take and the footage.

    blender -b out/thanos_dropkick.blend --python tools/qa_deform_edges.py -- \
        --frames 25,73 --json out/qa_deform_edges.json
"""

import argparse
import json
import math
import sys

import bpy
import numpy as np
from mathutils import Vector

MIN_EDGE_MM = 5.0
RATIO_GATE = 2.0
GAP_GATE_MM = 25.0


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--rig", default="ThanosRig52")
    ap.add_argument("--mesh", default="ThanosBody")
    ap.add_argument("--frames", default="25,73", help="comma separated frames to dissect")
    ap.add_argument("--top", type=int, default=12)
    ap.add_argument("--json", default="")
    return ap.parse_args(argv)


def dominant_groups(mesh):
    groups = [g.name for g in mesh.vertex_groups]
    owner = np.full(len(mesh.data.vertices), -1, dtype=np.int32)
    weight = np.zeros(len(mesh.data.vertices), dtype=np.float32)
    for v in mesh.data.vertices:
        best, best_w = -1, -1.0
        for g in v.groups:
            if g.weight > best_w:
                best, best_w = g.group, g.weight
        owner[v.index] = best
        weight[v.index] = best_w
    return groups, owner, weight


def evaluate(mesh):
    depsgraph = bpy.context.evaluated_depsgraph_get()
    evaluated = mesh.evaluated_get(depsgraph)
    data = evaluated.to_mesh()
    coords = np.empty(len(data.vertices) * 3, dtype=np.float32)
    data.vertices.foreach_get("co", coords)
    evaluated.to_mesh_clear()
    return coords.reshape(-1, 3)


def knee_curve(rig):
    """180 minus the angle between thigh and shin; straight leg = 180."""
    out = []
    scene = bpy.context.scene
    chain = ("LeftUpLeg", "LeftLeg", "LeftFoot")
    for f in range(scene.frame_start, scene.frame_end + 1):
        scene.frame_set(f)
        bpy.context.view_layer.update()
        head = {b: rig.matrix_world @ rig.pose.bones[b].head for b in chain}
        tail = {b: rig.matrix_world @ rig.pose.bones[b].tail for b in chain}
        a = head["LeftLeg"] - head["LeftUpLeg"]
        b = tail["LeftLeg"] - head["LeftLeg"]
        cos = a.dot(b) / (a.length * b.length)
        out.append(180.0 - math.degrees(math.acos(max(-1.0, min(1.0, cos)))))
    return out


def main():
    args = parse_args()
    mesh = bpy.data.objects[args.mesh]
    rig = bpy.data.objects[args.rig]

    verts = np.empty(len(mesh.data.vertices) * 3, dtype=np.float32)
    mesh.data.vertices.foreach_get("co", verts)
    verts = verts.reshape(-1, 3)
    edges = np.empty(len(mesh.data.edges) * 2, dtype=np.int32)
    mesh.data.edges.foreach_get("vertices", edges)
    edges = edges.reshape(-1, 2)
    rest = np.linalg.norm(verts[edges[:, 0]] - verts[edges[:, 1]], axis=1)
    visible = rest >= MIN_EDGE_MM / 1000.0
    groups, owner, weight = dominant_groups(mesh)

    report = {
        "mesh": mesh.name, "rig": rig.name,
        "edges": int(len(rest)), "visible_edges": int(visible.sum()),
        "ratio_gate": RATIO_GATE, "gap_gate_mm": GAP_GATE_MM,
        "rest_len_mm": {
            "median": round(float(np.median(rest)) * 1000, 3),
            "p99": round(float(np.quantile(rest, 0.99)) * 1000, 3),
            "max": round(float(rest.max()) * 1000, 3),
        },
        "frames": {},
    }

    scene = bpy.context.scene
    for frame in [int(x) for x in args.frames.split(",")]:
        scene.frame_set(frame)
        bpy.context.view_layer.update()
        coords = evaluate(mesh)
        posed = np.linalg.norm(coords[edges[:, 0]] - coords[edges[:, 1]], axis=1)
        ratio = posed / np.maximum(rest, 1e-9)
        gap = np.abs(posed - rest) * 1000.0
        bad = np.where(visible & ((ratio > RATIO_GATE) | (gap > GAP_GATE_MM)))[0]
        a, b = owner[edges[bad, 0]], owner[edges[bad, 1]]
        pairs = {}
        for i, (ga, gb) in zip(bad, zip(a, b)):
            key = "%s|%s" % tuple(sorted((groups[ga] if ga >= 0 else "?",
                                          groups[gb] if gb >= 0 else "?")))
            entry = pairs.setdefault(key, {"edges": 0, "max_ratio": 0.0, "max_gap_mm": 0.0})
            entry["edges"] += 1
            entry["max_ratio"] = max(entry["max_ratio"], round(float(ratio[i]), 3))
            entry["max_gap_mm"] = max(entry["max_gap_mm"], round(float(gap[i]), 2))
        order = np.argsort(-gap[bad])[:args.top]
        report["frames"][frame] = {
            "visible_over_gate": int(len(bad)),
            "over_ratio_only": int((visible & (ratio > RATIO_GATE)).sum()),
            "over_gap": int((visible & (gap > GAP_GATE_MM)).sum()),
            "same_bone_edges": int((a == b).sum()),
            "cross_bone_edges": int((a != b).sum()),
            "offender_rest_mm": {
                "median": round(float(np.median(rest[bad])) * 1000, 3) if len(bad) else None,
                "max": round(float(rest[bad].max()) * 1000, 3) if len(bad) else None,
            },
            "by_bone_pair": dict(sorted(pairs.items(), key=lambda kv: -kv[1]["max_gap_mm"])[:args.top]),
            "worst_edges": [
                {
                    "rest_mm": round(float(rest[i]) * 1000, 2),
                    "gap_mm": round(float(gap[i]), 2),
                    "ratio": round(float(ratio[i]), 2),
                    "bones": [groups[a[order[k]]] if a[order[k]] >= 0 else "?",
                              groups[b[order[k]]] if b[order[k]] >= 0 else "?"],
                }
                for k, i in enumerate(bad[order])
            ],
        }
        print("frame %d: %d visible edges over gate (%d over ratio, %d over gap), "
              "%d cross-bone, %d same-bone" % (
                  frame, len(bad), report["frames"][frame]["over_ratio_only"],
                  report["frames"][frame]["over_gap"],
                  report["frames"][frame]["cross_bone_edges"],
                  report["frames"][frame]["same_bone_edges"]))
        for pair, entry in list(report["frames"][frame]["by_bone_pair"].items())[:6]:
            print("   %-28s edges %5d  max ratio %.2f  max gap %.1f mm"
                  % (pair, entry["edges"], entry["max_ratio"], entry["max_gap_mm"]))

    curve = knee_curve(rig)
    peak = max(range(len(curve)), key=lambda f: curve[f])
    scene.frame_start, scene.frame_end = 1, len(curve)
    report["left_knee_extension_deg"] = {
        "peak": round(curve[peak], 2), "peak_frame": peak + 1,
        "curve": {f + 1: round(curve[f], 2) for f in range(len(curve))},
    }
    print("LEFT KNEE extension peak %.2f deg at frame %d" % (curve[peak], peak + 1))
    for f in range(84, min(len(curve), 105)):
        print("   f%-3d %7.2f  (%+.2f)" % (f + 1, curve[f],
                                          curve[f] - curve[f - 1] if f else 0.0))

    text = json.dumps(report, indent=2)
    if args.json:
        open(args.json, "w").write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
