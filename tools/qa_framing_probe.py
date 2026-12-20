#!/usr/bin/env python3
"""Re-measure a rendered clip's framing from the blend itself.

The stills are rendered by `tools/render_take_frames.py`, which builds its own
`QACam` (lens 50, 480x600) in memory and writes its framing to
`camera_*.json`; that camera is not stored in the .blend, whose own scene
camera (`RigCam`, 60 mm, 760x980) is unused. This probe therefore rebuilds the
framing camera from the saved json, then projects every vertex of every mesh
skinned to the rig at each requested frame. Reports normalised camera extents
and whether any vertex left the picture.

The projection is a vectorised copy of Blender's `world_to_camera_view`
formula; the script validates it against that function on a sample of vertices
before it measures anything.

    blender -b <blend> --python tools/qa_framing_probe.py -- \
        --camera-json out/fresh_mocap_1123/proof/camera_fresh.json \
        --out out/qa_proofcheck/framing_fresh.json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import bpy
import numpy as np
from mathutils import Vector
from bpy_extras.object_utils import world_to_camera_view


def char_meshes():
    meshes = []
    for obj in bpy.context.scene.objects:
        if obj.type != "MESH":
            continue
        arm = None
        for mod in obj.modifiers:
            if mod.type == "ARMATURE" and mod.object is not None:
                arm = mod.object
                break
        if arm is None and obj.parent is not None and obj.parent.type == "ARMATURE":
            arm = obj.parent
        if arm is not None:
            meshes.append(obj)
    return meshes


def verts_world(obj, dg):
    ev = obj.evaluated_get(dg)
    me = ev.to_mesh()
    n = len(me.vertices)
    co = np.empty(n * 3, dtype=np.float64)
    me.vertices.foreach_get("co", co)
    co = co.reshape(n, 3)
    mw = np.array(ev.matrix_world, dtype=np.float64)
    ev.to_mesh_clear()
    return co @ mw[:3, :3].T + mw[:3, 3]


def ndc(co_world, cam, scene):
    """Blender's world_to_camera_view, vectorised, normalised [0,1]."""
    m = np.array(cam.matrix_world.normalized().inverted(), dtype=np.float64)
    p = co_world @ m[:3, :3].T + m[:3, 3]
    z = -p[:, 2]
    # Blender 5.x: frame = [-(v / (v.z / z)) for v in view_frame[:3]], then
    # min/max from frame[2].x, frame[1].x and frame[1].y, frame[0].y. Written as
    # k_i = -v_i / v_i.z so the vertex depth cancels out of the corner terms.
    vf = [np.array(v, dtype=np.float64) for v in cam.data.view_frame(scene=scene)[:3]]
    k = [np.array([-v[0] / v[2], -v[1] / v[2]]) for v in vf]
    with np.errstate(divide="ignore", invalid="ignore"):
        x = (p[:, 0] / z - k[2][0]) / (k[1][0] - k[2][0])
        y = (p[:, 1] / z - k[1][1]) / (k[0][1] - k[1][1])
    return x, y, z


def build_camera(scene, spec: dict):
    data = bpy.data.cameras.new("QACamProbe")
    data.lens = float(spec["lens"])
    data.sensor_fit = spec.get("sensor_fit", "AUTO")
    data.sensor_width = float(spec.get("sensor_width", 36.0))
    cam = bpy.data.objects.new("QACamProbe", data)
    scene.collection.objects.link(cam)
    cam.location = spec["location"]
    cam.rotation_euler = spec["rotation_euler"]
    scene.camera = cam
    return cam


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--camera-json", type=Path,
                    help="framing written by render_take_frames.py --save-camera")
    ap.add_argument("--width", type=int, default=480)
    ap.add_argument("--height", type=int, default=600)
    ap.add_argument("--frames", default="all", help="'all' or comma list")
    args = ap.parse_args(argv)

    scene = bpy.context.scene
    scene.render.resolution_x = args.width
    scene.render.resolution_y = args.height
    scene.render.resolution_percentage = 100

    if args.camera_json:
        spec = json.loads(args.camera_json.read_text(encoding="utf-8"))
        cam = build_camera(scene, spec)
        print("CAMERA rebuilt from", args.camera_json, "lens", cam.data.lens,
              "loc", tuple(round(v, 4) for v in cam.location))
    else:
        cam = scene.camera
    if cam is None:
        print("NO_CAMERA")
        return 1

    meshes = char_meshes()
    if not meshes:
        print("NO_SKINNED_MESH")
        return 1
    print("CHAR_MESHES", len(meshes), [o.name for o in meshes])
    print("RES", scene.render.resolution_x, scene.render.resolution_y,
          "bounds", scene.frame_start, scene.frame_end)

    start, end = scene.frame_start, scene.frame_end
    frames = (list(range(start, end + 1)) if args.frames == "all"
              else [int(x) for x in args.frames.split(",")])

    scene.frame_set(frames[len(frames) // 2])
    dg = bpy.context.evaluated_depsgraph_get()
    probe = verts_world(meshes[0], dg)
    idx = np.linspace(0, len(probe) - 1, 200).astype(int)
    xv, yv, _ = ndc(probe[idx], cam, scene)
    diff = 0.0
    for k, i in enumerate(idx):
        ref = world_to_camera_view(scene, cam, Vector(probe[i]))
        diff = max(diff, abs(ref.x - xv[k]), abs(ref.y - yv[k]))
    print("PROJECTION_CHECK max_abs_diff", "%.3e" % diff, "on", len(idx), "vertices")
    if diff > 1e-4:
        print("PROJECTION_MISMATCH aborting")
        return 1

    rows = []
    for f in frames:
        scene.frame_set(f)
        dg = bpy.context.evaluated_depsgraph_get()
        xs, ys = [], []
        for obj in meshes:
            cw = verts_world(obj, dg)
            if not len(cw):
                continue
            x, y, _ = ndc(cw, cam, scene)
            xs.append(x)
            ys.append(y)
        x = np.concatenate(xs)
        y = np.concatenate(ys)
        x0, x1, y0, y1 = float(x.min()), float(x.max()), float(y.min()), float(y.max())
        rows.append({"frame": f, "x": [round(x0, 4), round(x1, 4)],
                     "y": [round(y0, 4), round(y1, 4)],
                     "clear": bool(x0 >= 0.0 and x1 <= 1.0 and y0 >= 0.0 and y1 <= 1.0)})
        if f % 20 == 0 or f in (95, 102, 108, 109, 121, 125):
            print("FRAME", f, rows[-1], flush=True)

    clipped = [r["frame"] for r in rows if not r["clear"]]
    minx = min(rows, key=lambda r: r["x"][0])
    maxx = max(rows, key=lambda r: r["x"][1])
    miny = min(rows, key=lambda r: r["y"][0])
    maxy = max(rows, key=lambda r: r["y"][1])
    print("FRAMING frames", len(rows), "clipped", len(clipped), clipped[:20])
    print("TIGHT x", minx["frame"], minx["x"][0], "|", maxx["frame"], maxx["x"][1])
    print("TIGHT y", miny["frame"], miny["y"][0], "|", maxy["frame"], maxy["y"][1])

    out = {
        "blend": bpy.data.filepath,
        "camera_from": str(args.camera_json) if args.camera_json else cam.name,
        "lens_mm": cam.data.lens,
        "location": [round(v, 6) for v in cam.location],
        "rotation_euler": [round(v, 6) for v in cam.rotation_euler],
        "resolution": [scene.render.resolution_x, scene.render.resolution_y],
        "meshes": [o.name for o in meshes],
        "projection_check_max_abs_diff": diff,
        "frames": rows,
        "clipped_frames": clipped,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    print("WROTE", args.out)
    return 0


if __name__ == "__main__":
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    raise SystemExit(main(argv))
