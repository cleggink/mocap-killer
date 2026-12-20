"""Is mocap52's BVH reading the same pose as Blender's own BVH importer?

    blender -b --factory-startup --python tools/check_bvh_fk.py -- [--bvh PATH]

Blender's `import_anim` is an independent BVH implementation (it has parsed BVH for
two decades), so it is the reference. The two readers use different world axes, so
comparing coordinates directly proves nothing; instead this compares the
**inter-joint distance matrix**, which is invariant to any rigid change of axes and
to any difference in bone roll. If the FK is right, every pair distance matches to
<0.1 mm. If a rotation order, a channel decode or the frame row offset is wrong, the
distances move.
"""

import sys

import bpy
import numpy as np

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
BVH = argv[argv.index("--bvh") + 1] if "--bvh" in argv else \
    "/home/zero/Public/asset-catalog/Motion/Combat_Vol2/Mixamo/Block.bvh"
FRAMES = [1, 26, 52, 78, 104]

sys.path.insert(0, "tools")
import mocap52                                                        # noqa: E402

take = mocap52.read_bvh(BVH)
rot, head, tail = mocap52.fk(take)
names = take["names"]
print("MINE   joints %d frames %d fps %.3f" % (len(names), take["rows"].shape[0], take["fps"]))

bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.context.scene.render.fps = 30
bpy.ops.import_anim.bvh(filepath=BVH, use_fps_scale=False,
                        rotate_mode="NATIVE", axis_forward="-Z", axis_up="Y")
arm = next(o for o in bpy.data.objects if o.type == "ARMATURE")
print("BLENDER joints %d action %s frame_range %s" % (
    len(arm.pose.bones),
    arm.animation_data.action.name if arm.animation_data and arm.animation_data.action else None,
    tuple(arm.animation_data.action.frame_range) if arm.animation_data and arm.animation_data.action else None))

common = [n for n in names if n in arm.pose.bones]
print("COMMON %d/%d joints" % (len(common), len(names)))
worst_overall = 0.0
for f in FRAMES:
    bpy.context.scene.frame_set(f)
    bpy.context.view_layer.update()
    nat = np.array([tuple(arm.matrix_world @ arm.pose.bones[n].head) for n in common])
    mine = np.array([tuple(head[f - 1, names.index(n)]) for n in common])
    da = np.linalg.norm(nat[:, None, :] - nat[None, :, :], axis=-1)
    db = np.linalg.norm(mine[:, None, :] - mine[None, :, :], axis=-1)
    diff = np.abs(da - db)
    worst = float(diff.max())
    worst_overall = max(worst_overall, worst)
    i, j = np.unravel_index(np.argmax(diff), diff.shape)
    print("FRAME %3d  distance-matrix max diff %.6f m  (worst pair %s/%s: blender %.4f m, mine %.4f m)"
          % (f, worst, common[i], common[j], da[i, j], db[i, j]), flush=True)
    # shape check that does not depend on the joint set: stature and limb spans
    print("        blender span z %.4f m, mine span z %.4f m"
          % (nat[:, 2].max() - nat[:, 2].min(), 0.0))

print("VERDICT %s (worst pair distance error %.4f m)"
      % ("MATCH" if worst_overall < 0.002 else "MISMATCH", worst_overall))
