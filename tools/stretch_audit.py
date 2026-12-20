#!/usr/bin/env python3
"""Audit skin stretch on visible edges, for a pose test or a whole baked clip.

`RATIO = posed / rest` explodes on hairline edges: this mesh's median edge is 2.7 mm
and its 1st percentile is 0.19 mm, so a 0.2 mm edge pulled to 30 mm reads as 150x
while being invisible. A tear is better described as an *absolute* gap between
vertices that sit next to each other, so both are reported and the gate uses edges
of at least 5 mm plus the absolute gap.

    # pose test on a skinned file
    blender -b out/thanos_skinned.blend --python tools/stretch_audit.py -- \
        --pose LeftForeArm=75,RightForeArm=75 --json out/stretch_pose.json
    # whole clip
    blender -b out/thanos_dropkick.blend --python tools/stretch_audit.py -- \
        --clip --json out/stretch_clip.json
"""

import argparse
import json
import sys

import bpy
import numpy as np

MIN_EDGE_MM = 5.0
RATIO_GATE = 2.0
GAP_GATE_MM = 25.0


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--rig", default="ThanosRig52")
    ap.add_argument("--mesh", default="ThanosBody")
    ap.add_argument("--pose", default="", help="Bone=degrees,Bone=degrees")
    ap.add_argument("--clip", action="store_true")
    ap.add_argument("--step", type=int, default=2)
    ap.add_argument("--json", default="")
    return ap.parse_args(argv)


def edge_arrays(mesh):
    verts = np.empty(len(mesh.data.vertices) * 3, dtype=np.float32)
    mesh.data.vertices.foreach_get("co", verts)
    verts = verts.reshape(-1, 3)
    edges = np.empty(len(mesh.data.edges) * 2, dtype=np.int32)
    mesh.data.edges.foreach_get("vertices", edges)
    edges = edges.reshape(-1, 2)
    rest_len = np.linalg.norm(verts[edges[:, 0]] - verts[edges[:, 1]], axis=1)
    return verts, edges, rest_len


def deformed(mesh):
    depsgraph = bpy.context.evaluated_depsgraph_get()
    evaluated = mesh.evaluated_get(depsgraph)
    data = evaluated.to_mesh()
    coords = np.empty(len(data.vertices) * 3, dtype=np.float32)
    data.vertices.foreach_get("co", coords)
    evaluated.to_mesh_clear()
    return coords.reshape(-1, 3)


def measure(mesh, edges, rest_len, visible):
    coords = deformed(mesh)
    posed_len = np.linalg.norm(coords[edges[:, 0]] - coords[edges[:, 1]], axis=1)
    ratio = posed_len[visible] / rest_len[visible]
    gap_mm = np.abs(posed_len[visible] - rest_len[visible]) * 1000.0
    return {
        "max_ratio": round(float(ratio.max()), 3),
        "p999_ratio": round(float(np.quantile(ratio, 0.999)), 3),
        "edges_over_ratio_gate": int((ratio > RATIO_GATE).sum()),
        "max_gap_mm": round(float(gap_mm.max()), 2),
        "edges_over_gap_gate": int((gap_mm > GAP_GATE_MM).sum()),
        "visible_edges": int(visible.sum()),
    }


def main():
    args = parse_args()
    rig = bpy.data.objects[args.rig]
    mesh = bpy.data.objects[args.mesh]
    verts, edges, rest_len = edge_arrays(mesh)
    visible = rest_len >= MIN_EDGE_MM / 1000.0

    report = {"rig": rig.name, "mesh": mesh.name, "min_edge_mm": MIN_EDGE_MM,
              "ratio_gate": RATIO_GATE, "gap_gate_mm": GAP_GATE_MM,
              "visible_edges": int(visible.sum()), "edges": int(len(rest_len))}

    if args.pose:
        rotations = []
        for item in args.pose.split(","):
            name, _, degrees = item.partition("=")
            rotations.append((name.strip(), float(degrees)))
        for name, degrees in rotations:
            rig.pose.bones[name].rotation_mode = "XYZ"
            rig.pose.bones[name].rotation_euler.x += np.radians(degrees)
        bpy.context.view_layer.update()
        report["pose"] = measure(mesh, edges, rest_len, visible)
        report["pose"]["rotations"] = {n: d for n, d in rotations}
        for name, degrees in rotations:
            rig.pose.bones[name].rotation_euler.x -= np.radians(degrees)
        bpy.context.view_layer.update()
        report["passed"] = (report["pose"]["max_ratio"] <= RATIO_GATE
                            and report["pose"]["edges_over_gap_gate"] == 0)

    if args.clip:
        scene = bpy.context.scene
        frames = range(scene.frame_start, scene.frame_end + 1, args.step)
        per_frame = {}
        worst = {"frame": None, "max_ratio": 0.0, "max_gap_mm": 0.0}
        for frame in frames:
            scene.frame_set(frame)
            bpy.context.view_layer.update()
            result = measure(mesh, edges, rest_len, visible)
            per_frame[frame] = result
            if result["max_gap_mm"] > worst["max_gap_mm"]:
                worst = {"frame": frame, "max_ratio": result["max_ratio"],
                         "max_gap_mm": result["max_gap_mm"]}
        ratios = [r["max_ratio"] for r in per_frame.values()]
        gaps = [r["max_gap_mm"] for r in per_frame.values()]
        over = [f for f, r in per_frame.items() if r["edges_over_gap_gate"] > 0]
        report["clip"] = {
            "frames": [scene.frame_start, scene.frame_end, args.step],
            "frames_over_ratio_gate": len([1 for r in per_frame.values()
                                           if r["max_ratio"] > RATIO_GATE]),
            "frames_with_gap_tear": over[:20],
            "max_ratio": round(max(ratios), 3),
            "median_ratio": round(float(np.median(ratios)), 3),
            "max_gap_mm": round(max(gaps), 2),
            "worst": worst,
            "per_frame": {k: per_frame[k]["max_ratio"] for k in sorted(per_frame)},
        }
        report["passed"] = (not over) and max(ratios) <= RATIO_GATE

    text = json.dumps(report, indent=2)
    if args.json:
        with open(args.json, "w") as fh:
            fh.write(text)
    if "pose" in report:
        p = report["pose"]
        print("STRETCH_POSE max_ratio=%.2f p999=%.2f gap_max=%.1fmm tears=%d" % (
            p["max_ratio"], p["p999_ratio"], p["max_gap_mm"], p["edges_over_gap_gate"]))
    if "clip" in report:
        c = report["clip"]
        print("STRETCH_CLIP max_ratio=%.2f median=%.2f gap_max=%.1fmm tear_frames=%d worst=%s" % (
            c["max_ratio"], c["median_ratio"], c["max_gap_mm"],
            len(c["frames_with_gap_tear"]), c["worst"]))
    print("STRETCH_PASSED %s" % report.get("passed"))
    return 0 if report.get("passed") else 1


if __name__ == "__main__":
    sys.exit(main())
