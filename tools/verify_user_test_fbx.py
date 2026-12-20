"""Does the FBX carry the same take as the GLB it was converted from?

    blender -b --factory-startup --python tools/verify_user_test_fbx.py -- in.fbx in.glb

Reads both files back with Blender's own importers and compares the thing that decides
whether the animation survived: where each joint is, every frame. Reports bone count,
frame range, duration, and the per-frame worst joint distance. A uniform scale difference
is reported on its own (FBX is unit-scaled on write and converted back on read), so a real
pose difference cannot hide behind a fit.
"""

import os
import sys

import bpy
import numpy as np

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
FBX, GLB = argv[0], argv[1]


def clean():
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    for act in list(bpy.data.actions):
        bpy.data.actions.remove(act)


def sample(path, importer):
    clean()
    if importer == "fbx":
        bpy.ops.import_scene.fbx(filepath=path)
    else:
        bpy.ops.import_scene.gltf(filepath=path)
    arm = next(o for o in bpy.data.objects if o.type == "ARMATURE")
    mesh = next((o for o in bpy.data.objects if o.type == "MESH"), None)
    act = arm.animation_data.action if arm.animation_data else None
    first, last = (int(round(act.frame_range[0])), int(round(act.frame_range[1]))) \
        if act else (1, 1)
    mw = arm.matrix_world.copy()
    names = [b.name for b in arm.data.bones]
    frames = {}
    for f in range(first, last + 1):
        bpy.context.scene.frame_set(f)
        frames[f] = {pb.name: np.array((mw @ pb.matrix).translation) for pb in arm.pose.bones}
    info = dict(bones=len(names), first=first, last=last, action=(act.name if act else None),
                fps=bpy.context.scene.render.fps,
                verts=(len(mesh.data.vertices) if mesh else 0),
                names=names, frames=frames)
    print("%-3s %s: armature %r, %d bones, action %r, frames %d..%d (%.3f s at %d fps), mesh %d verts"
          % (importer.upper(), os.path.basename(path), arm.name, len(names),
             info["action"], first, last, (last - first + 1) / 30.0, info["fps"],
             info["verts"]), flush=True)
    return info


fbx = sample(FBX, "fbx")
glb = sample(GLB, "glb")

shared = [n for n in fbx["names"] if n in set(glb["names"])]
print("\nshared joints: %d of %d" % (len(shared), len(glb["names"])), flush=True)
print("bone names identical: %s" % (sorted(fbx["names"]) == sorted(glb["names"])), flush=True)

worst = 0.0
per_frame = []
for f in sorted(set(fbx["frames"]) & set(glb["frames"])):
    p = np.array([fbx["frames"][f][n] for n in shared])
    q = np.array([glb["frames"][f][n] for n in shared])
    err = float(np.linalg.norm(p - q, axis=1).max())
    per_frame.append((f, err))
    worst = max(worst, err)
scale = float(np.linalg.norm(np.array([fbx["frames"][1][n] for n in shared])
                            - np.array([fbx["frames"][1][n] for n in shared]).mean(0))
              / max(np.linalg.norm(np.array([glb["frames"][1][n] for n in shared])
                                   - np.array([glb["frames"][1][n] for n in shared]).mean(0)), 1e-9))
print("joint position agreement over %d frames: worst %.4f mm, mean %.4f mm"
      % (len(per_frame), worst * 1000.0, 1000.0 * np.mean([e for _, e in per_frame])),
      flush=True)
print("overall size ratio fbx/glb at frame 1: %.6f" % scale, flush=True)
print("frames compared: %d" % len(per_frame), flush=True)
for f, e in per_frame[::13]:
    print("  frame %3d: %.4f mm" % (f, e * 1000.0), flush=True)
print("VERDICT", "same take" if worst < 1e-3 else "DIFFERS", flush=True)
