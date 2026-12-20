"""At the clip's most-extended frames, is the raised leg a kick or a step?

    blender -b --factory-startup --python /tmp/qa46_kick.py -- --glb PATH

Prints, per frame 205..245: torso tilt, knee flexion (thigh->shin angle), and how far each foot
sits ahead of the hips along the character's own forward axis (+Y in the asset frame, which
tools/glb_skeleton_check.py measures from foot->toe).
"""

from __future__ import annotations

import math
import os
import sys

import bpy
import numpy as np

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
glb = argv[argv.index("--glb") + 1] if "--glb" in argv else "out/mocap52/fused52/cam2_cam3_fused_52.glb"

bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.context.scene.render.fps = 30
bpy.ops.import_scene.gltf(filepath=os.path.abspath(glb))
arm = next(o for o in bpy.data.objects if o.type == "ARMATURE")


def P(name):
    return np.array((arm.matrix_world @ arm.pose.bones[name].matrix).translation, dtype=np.float64)


def ang(a, b):
    c = float(np.dot(a, b) / (np.linalg.norm(a) * np.linalg.norm(b)))
    return math.degrees(math.acos(max(-1.0, min(1.0, c))))


for f in list(range(205, 246, 3)):
    bpy.context.scene.frame_set(f)
    bpy.context.view_layer.update()
    hips = P("DEF-hips")
    tilt = ang(P("DEF-spine.003") - hips, np.array([0.0, 0.0, 1.0]))
    out = ["f%-4d tilt=%5.1f" % (f, tilt)]
    for side in ("L", "R"):
        th, sh, ft, to = (P("DEF-thigh." + side), P("DEF-shin." + side),
                          P("DEF-foot." + side), P("DEF-toe." + side))
        knee = ang(hips - th if False else th - sh, sh - ft)  # thigh seg vs shin seg
        knee = ang(sh - th, ft - sh)
        fwd = float(ft[1] - hips[1])
        out.append("%s knee=%5.1f foot_fwd=%+.3f foot_z=%+.3f toe_z=%+.3f"
                   % (side, knee, fwd, float(ft[2]), float(to[2])))
    print("  ".join(out), flush=True)
