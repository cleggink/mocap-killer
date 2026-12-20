"""Per-frame, per-bone angular steps on the delivered GLB -> npz for analysis.

    blender -b --factory-startup --python /tmp/qa47_steps.py -- --glb PATH --out PATH.npz

Row 2 of the rig's list is measured by sampling every 10th frame and dividing by the span,
which smooths a single-frame pop over ten frames. This samples every frame so the pop, if
there is one, is visible as itself.
"""

from __future__ import annotations

import argparse
import math
import os
import sys

import bpy
import numpy as np

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
ap = argparse.ArgumentParser()
ap.add_argument("--glb", default="out/mocap52/fused52/cam2_cam3_fused_52.glb")
ap.add_argument("--out", default="/tmp/qa47_steps.npz")
A = ap.parse_args(argv)

bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.context.scene.render.fps = 30
bpy.ops.import_scene.gltf(filepath=os.path.abspath(A.glb))
arm = next(o for o in bpy.data.objects if o.type == "ARMATURE")
f0, f1 = int(round(arm.animation_data.action.frame_range[0])), int(round(arm.animation_data.action.frame_range[1]))
bones = [b.name for b in arm.data.bones]
mats = []
for f in range(f0, f1 + 1):
    bpy.context.scene.frame_set(f)
    bpy.context.view_layer.update()
    mats.append(np.array([np.array((arm.matrix_world @ arm.pose.bones[n].matrix).to_3x3().normalized())
                          for n in bones]))
mats = np.array(mats)
np.savez(A.out, mats=mats, bones=np.array(bones), range=np.array([f0, f1]))
print("DUMP %s %s bones %d frames %d" % (os.path.abspath(A.out), mats.shape, len(bones), f1 - f0 + 1),
      flush=True)
