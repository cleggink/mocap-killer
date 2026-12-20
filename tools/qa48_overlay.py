"""Render the figure plain grey and dump projected vertices, so failing edges can be drawn on it.

    blender -b --factory-startup --python /tmp/qa48_overlay.py -- --glb PATH --outdir DIR

Each view renders the deformed mesh with Workbench in a single flat grey and writes, beside the
PNG, an npz holding the pixel position of every vertex, the per-edge stretch ratio and the edge
list. The overlay of failing edges is then drawn at full resolution by the caller, so what is
shown is the measured edge, not a vertex-colour interpolation.
"""

from __future__ import annotations

import argparse
import json
import os
import sys

import bpy
import numpy as np
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Vector

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
ap = argparse.ArgumentParser()
ap.add_argument("--glb", default="out/mocap52/fused52/cam2_cam3_fused_52.glb")
ap.add_argument("--outdir", default="/tmp/qa48b")
A = ap.parse_args(argv)
os.makedirs(A.outdir, exist_ok=True)

bpy.ops.wm.read_factory_settings(use_empty=True)
sc = bpy.context.scene
sc.render.fps = 30
bpy.ops.import_scene.gltf(filepath=os.path.abspath(A.glb))
arm = next(o for o in bpy.data.objects if o.type == "ARMATURE")
meshes = [o for o in bpy.data.objects if o.type == "MESH"]
body = max(meshes, key=lambda m: len(m.data.vertices))
me = body.data
rest = np.array([v.co[:] for v in me.vertices], dtype=np.float64)
ed = np.array([e.vertices[:] for e in me.edges], dtype=np.int32)
rest_len = np.linalg.norm(rest[ed[:, 0]] - rest[ed[:, 1]], axis=1)
keep = rest_len >= 0.01

sc.render.engine = "BLENDER_WORKBENCH"
sh = sc.display.shading
sh.light = "STUDIO"
sh.color_type = "SINGLE"
sh.single_color = (0.62, 0.64, 0.67)
sh.show_shadows = False
sh.show_cavity = True
sh.cavity_type = "BOTH"
sh.background_type = "VIEWPORT"
sh.background_color = (0.10, 0.11, 0.12)
sc.render.image_settings.file_format = "PNG"

cam_data = bpy.data.cameras.new("QACam")
cam_data.type = "ORTHO"
cam = bpy.data.objects.new("QACam", cam_data)
sc.collection.objects.link(cam)
sc.camera = cam


def deformed(frame):
    sc.frame_set(frame)
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()
    ev = body.evaluated_get(dg)
    tmp = ev.to_mesh()
    co = np.empty(len(tmp.vertices) * 3, dtype=np.float64)
    tmp.vertices.foreach_get("co", co)
    new = bpy.data.meshes.new_from_object(ev)
    ev.to_mesh_clear()
    co = co.reshape(-1, 3)
    mw = np.array(ev.matrix_world, dtype=np.float64)
    pts = co @ mw[:3, :3].T + mw[:3, 3]
    ln = np.linalg.norm(pts[ed[:, 0]] - pts[ed[:, 1]], axis=1)
    ratio = np.where(keep, ln / np.maximum(rest_len, 1e-9), 0.0)
    return new, pts, ratio


def show(mesh):
    for o in list(bpy.data.objects):
        if o.type == "MESH" and o.name.startswith("QAPanel"):
            bpy.data.objects.remove(o, do_unlink=True)
    ob = bpy.data.objects.new("QAPanel", mesh)
    sc.collection.objects.link(ob)
    return ob


def frame_at(center, dirv, ortho, res):
    sc.render.resolution_x, sc.render.resolution_y = res
    sc.render.resolution_percentage = 100
    cam_data.ortho_scale = ortho
    d = Vector(dirv).normalized()
    cam.location = Vector(center) + d * 4.0
    cam.rotation_euler = (Vector(center) - cam.location).to_track_quat("-Z", "Y").to_euler()


def proj(pts, res):
    out = np.zeros((len(pts), 2))
    for i, p in enumerate(pts):
        v = world_to_camera_view(sc, cam, Vector(p))
        out[i] = (v.x * res[0], (1.0 - v.y) * res[1])
    return out


# facing at f221, so "front" and "back" are the character's, not the world's
sc.frame_set(221)
bpy.context.view_layer.update()
fwd = np.array((arm.matrix_world @ arm.pose.bones["DEF-toe.L"].matrix).translation) - \
      np.array((arm.matrix_world @ arm.pose.bones["DEF-foot.L"].matrix).translation)
fwd[2] = 0.0
fwd /= (np.linalg.norm(fwd) or 1.0)
side = np.array([-fwd[1], fwd[0], 0.0])
print("FACING", np.round(fwd, 3).tolist(), flush=True)

mesh221, pts221, ratio221 = deformed(221)
lo = pts221.min(axis=0)
hi = pts221.max(axis=0)
centre = (lo + hi) / 2.0
centre[2] = 0.95
print("BBOX", np.round(lo, 3).tolist(), np.round(hi, 3).tolist(), flush=True)

i = int(np.argmax(ratio221))
a, b = int(ed[i, 0]), int(ed[i, 1])
mid = (pts221[a] + pts221[b]) / 2.0
print("WORST221 edge %d %.3fx %.2f->%.2f mm at %s"
      % (i, ratio221[i], rest_len[i] * 1000, np.linalg.norm(pts221[a] - pts221[b]) * 1000,
         np.round(mid, 3).tolist()), flush=True)

views = {
    "front_full": dict(frame=221, center=tuple(centre), dir=tuple(fwd), ortho=1.95, res=(1000, 1250)),
    "back_full": dict(frame=221, center=tuple(centre), dir=tuple(-fwd), ortho=1.95, res=(1000, 1250)),
    "chest": dict(frame=221, center=tuple(mid), dir=tuple(0.45 * side - 0.89 * fwd), ortho=0.40,
                  res=(1200, 1200)),
}
mesh971, pts971, ratio971 = deformed(971)
j = int(np.argmax(ratio971))
a2, b2 = int(ed[j, 0]), int(ed[j, 1])
mid2 = (pts971[a2] + pts971[b2]) / 2.0
print("WORST971 edge %d %.3fx %.2f->%.2f mm at %s"
      % (j, ratio971[j], rest_len[j] * 1000, np.linalg.norm(pts971[a2] - pts971[b2]) * 1000,
         np.round(mid2, 3).tolist()), flush=True)
views["elbow"] = dict(frame=971, center=tuple(mid2), dir=tuple(0.35 * side - 0.94 * fwd), ortho=0.30,
                      res=(1200, 1200))

meta = {}
for name, v in views.items():
    mesh, pts, ratio = deformed(v["frame"])
    show(mesh)
    frame_at(v["center"], v["dir"], v["ortho"], v["res"])
    path = os.path.join(A.outdir, name + ".png")
    sc.render.filepath = path
    bpy.ops.render.render(write_still=True)
    px = proj(pts, v["res"])
    np.savez(os.path.join(A.outdir, name + ".npz"), px=px, ratio=ratio, edges=ed,
             rest=rest_len, pts=pts)
    meta[name] = dict(frame=v["frame"], center=[float(x) for x in v["center"]],
                      res=list(v["res"]), ortho=v["ortho"])
    print("RENDER", path, "verts", len(px), flush=True)

with open(os.path.join(A.outdir, "views.json"), "w") as fh:
    json.dump(meta, fh, indent=1)
print("DONE", flush=True)
