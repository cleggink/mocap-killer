"""Does the delivered clip close its loop? World joint positions at frame 1 and frame 1083.

    blender -b --factory-startup --python /tmp/qa47_loop.py -- --glb PATH

The anim graph's motion node is `loop = true` (fused52.animgraph), so a mismatch between the
first and last frame is a visible pop at every wrap, once per 36.07 s.
"""

from __future__ import annotations

import argparse
import os
import sys

import bpy
import numpy as np

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
ap = argparse.ArgumentParser()
ap.add_argument("--glb", default="out/mocap52/fused52/cam2_cam3_fused_52.glb")
A = ap.parse_args(argv)

bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.context.scene.render.fps = 30
bpy.ops.import_scene.gltf(filepath=os.path.abspath(A.glb))
arm = next(o for o in bpy.data.objects if o.type == "ARMATURE")
f0, f1 = (int(round(x)) for x in arm.animation_data.action.frame_range)
bones = [b.name for b in arm.data.bones]


def snap(f):
    bpy.context.scene.frame_set(f)
    bpy.context.view_layer.update()
    return {n: np.array((arm.matrix_world @ arm.pose.bones[n].matrix).translation, dtype=np.float64)
            for n in bones}


a, b = snap(f0), snap(f1)
rows = sorted(((float(np.linalg.norm(b[n] - a[n]) * 1000.0), n) for n in bones), reverse=True)
print("FRAMES %d..%d" % (f0, f1), flush=True)
for d, n in rows[:10]:
    print("  %-20s %8.1f mm   f%d %s  f%d %s"
          % (n, d, f0, np.round(a[n], 3).tolist(), f1, np.round(b[n], 3).tolist()), flush=True)
core = [n for n in ("DEF-hips", "DEF-spine.003", "DEF-head", "DEF-foot.L", "DEF-foot.R",
                    "DEF-hand.L", "DEF-hand.R") if n in a]
print("core deltas:", {n: round(float(np.linalg.norm(b[n] - a[n]) * 1000.0), 1) for n in core}, flush=True)
print("hips z f%d %.4f  f%d %.4f" % (f0, a["DEF-hips"][2], f1, b["DEF-hips"][2]), flush=True)
