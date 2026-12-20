"""Render the foot-contact failure: side views with the floor slab in frame.

    blender -b --factory-startup --python /tmp/qa49_render.py -- --glb PATH --outdir DIR

Whole-figure side view at f651 (the worst float, 61.5 mm) plus foot close-ups at f641, f651 and
f661 so the 61.5 mm can be read against its neighbours. Workbench, colour_type OBJECT: the body
is light grey, the floor slab dark, so the gap is the air between them. Each view writes an npz
with the projected pixel of the lowest vertex and of the floor point directly below it, so the
annotation is drawn from the measurement rather than placed by eye.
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
ap.add_argument("--outdir", default="/tmp/qa49")
A = ap.parse_args(argv)
os.makedirs(A.outdir, exist_ok=True)

bpy.ops.wm.read_factory_settings(use_empty=True)
sc = bpy.context.scene
sc.render.fps = 30
bpy.ops.import_scene.gltf(filepath=os.path.abspath(A.glb))
arm = next(o for o in bpy.data.objects if o.type == "ARMATURE")
meshes = [o for o in bpy.data.objects if o.type == "MESH"]
body = max(meshes, key=lambda m: len(m.data.vertices))

# floor slab: top face exactly at z = 0, 40 mm thick, so the contact line is unambiguous
bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.3, 0.0, -0.02))
floor = bpy.context.active_object
floor.name = "QAFloor"
floor.scale = (3.0, 3.0, 0.02)
bpy.context.view_layer.update()

sc.render.engine = "BLENDER_WORKBENCH"
sh = sc.display.shading
sh.light = "STUDIO"
sh.color_type = "OBJECT"
sh.show_shadows = False
sh.show_cavity = True
sh.cavity_type = "BOTH"
sh.background_type = "VIEWPORT"
sh.background_color = (0.11, 0.12, 0.14)
sc.render.image_settings.file_format = "PNG"
body.color = (0.72, 0.74, 0.78, 1.0)
floor.color = (0.20, 0.22, 0.25, 1.0)

cam_data = bpy.data.cameras.new("QACam")
cam_data.type = "ORTHO"
cam = bpy.data.objects.new("QACam", cam_data)
sc.collection.objects.link(cam)
sc.camera = cam


def frame_side(center, dirv, ortho, res):
    sc.render.resolution_x, sc.render.resolution_y = res
    sc.render.resolution_percentage = 100
    cam_data.ortho_scale = ortho
    d = Vector(dirv).normalized()
    cam.location = Vector(center) + d * 5.0
    cam.rotation_euler = (Vector(center) - cam.location).to_track_quat("-Z", "Y").to_euler()


def lowest(frame):
    sc.frame_set(frame)
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()
    ev = body.evaluated_get(dg)
    tmp = ev.to_mesh()
    co = np.empty(len(tmp.vertices) * 3, dtype=np.float64)
    tmp.vertices.foreach_get("co", co)
    ev.to_mesh_clear()
    co = co.reshape(-1, 3)
    mw = np.array(ev.matrix_world, dtype=np.float64)
    pts = co @ mw[:3, :3].T + mw[:3, 3]
    i = int(np.argmin(pts[:, 2]))
    return pts[i], pts


def proj(p, res):
    v = world_to_camera_view(sc, cam, Vector(p))
    return [float(v.x) * res[0], (1.0 - float(v.y)) * res[1]]


# facing at f651
sc.frame_set(651)
bpy.context.view_layer.update()
fwd = np.array((arm.matrix_world @ arm.pose.bones["DEF-toe.L"].matrix).translation) - \
      np.array((arm.matrix_world @ arm.pose.bones["DEF-foot.L"].matrix).translation)
fwd[2] = 0.0
fwd /= (np.linalg.norm(fwd) or 1.0)
side = np.array([-fwd[1], fwd[0], 0.0])
print("FACING", np.round(fwd, 3).tolist(), flush=True)

views = []

p651, pts651 = lowest(651)
print("LOWEST 651 %.4f m at %s" % (p651[2], np.round(p651, 3).tolist()), flush=True)
centre_full = np.array([(pts651[:, 0].min() + pts651[:, 0].max()) / 2,
                        (pts651[:, 1].min() + pts651[:, 1].max()) / 2, 0.90])
views.append(("full651", 651, tuple(centre_full), tuple(side), 2.05, (1000, 1250)))

for f in (641, 651, 661):
    p, _ = lowest(f)
    c = np.array([p[0], p[1], 0.10])
    views.append(("foot%d" % f, f, tuple(c), tuple(side), 0.62, (900, 750)))

meta = {}
for name, f, center, dirv, ortho, res in views:
    p, _ = lowest(f)
    frame_side(center, dirv, ortho, res)
    path = os.path.join(A.outdir, name + ".png")
    sc.render.filepath = path
    bpy.ops.render.render(write_still=True)
    px_low = proj(p, res)
    px_ground = proj([p[0], p[1], 0.0], res)
    np.savez(os.path.join(A.outdir, name + ".npz"), px_low=px_low, px_ground=px_ground,
             lowest_m=p[2], frame=f)
    meta[name] = dict(frame=f, lowest_m=float(p[2]), res=list(res), px_low=px_low,
                      px_ground=px_ground, ortho=ortho)
    print("RENDER %s frame %d lowest %.4f m" % (path, f, p[2]), flush=True)

with open(os.path.join(A.outdir, "views.json"), "w") as fh:
    json.dump(meta, fh, indent=1)
print("DONE", flush=True)
