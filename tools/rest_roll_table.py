"""Per-bone rest-frame (roll) comparison: BVH rest vs catalogue rig rest, frame 1.

`tools/retarget_bvh_onto_catalog_rig.py` roll-corrects by keeping the rig's rest roll,
which is only meaningful if the rig's roll differs from the source's by a small constant.
This prints that constant per bone: the swing-aligned residual twist about the bone's own
axis, plus the raw rest-direction angle between the two skeletons.
"""

import math
import sys

import bpy

sys.path.insert(0, "/home/zero/Public/Project_mocap-killer/tools")
from retarget_bvh_onto_catalog_rig import CATALOG, axis, rotvec_twist, rig_bone_name  # noqa: E402


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    bvh = argv[0]

    scene = bpy.context.scene
    scene.render.fps = 30
    bpy.ops.import_anim.bvh(filepath=bvh, global_scale=1.0, use_fps_scale=False)
    take = next(o for o in bpy.data.objects if o.type == "ARMATURE")
    scene.frame_set(scene.frame_start)
    bpy.context.view_layer.update()
    bpy.ops.object.select_all(action="DESELECT")
    take.select_set(True)
    bpy.context.view_layer.objects.active = take
    bpy.ops.object.mode_set(mode="POSE")
    bpy.ops.pose.select_all(action="SELECT")
    bpy.ops.pose.armature_apply(selected=True)
    bpy.ops.object.mode_set(mode="OBJECT")
    bpy.context.view_layer.update()
    rest_src = {b.name: b.matrix_local.copy() for b in take.data.bones}

    bpy.ops.import_scene.gltf(filepath=CATALOG)
    rig = [o for o in bpy.data.objects if o.type == "ARMATURE" and o is not take][-1]
    rest_tgt = {b.name: b.matrix_local.copy() for b in rig.data.bones}

    rows = []
    for bone in take.data.bones:
        name = rig_bone_name(bone.name)
        if not name or name not in rest_tgt:
            continue
        rs, rt = rest_src[bone.name].to_3x3(), rest_tgt[name].to_3x3()
        ds, dt = axis(rs), axis(rt)
        swing = dt.rotation_difference(ds).to_matrix()
        dev = (swing @ rt).transposed() @ rs
        rows.append((abs(math.degrees(ds.angle(dt))),
                     math.degrees(rotvec_twist(dev, ds)), bone.name, name))

    print("\nREST FRAME COMPARISON (BVH rest rebuilt from frame 1 vs rig bind rest):", flush=True)
    print("%-18s %-18s %8s %8s" % ("rig bone", "bvh bone", "dir deg", "roll deg"), flush=True)
    for dir_deg, roll_deg, s, t in sorted(rows, key=lambda r: -abs(r[1]))[:20]:
        print("%-18s %-18s %8.1f %8.1f" % (t, s, dir_deg, roll_deg), flush=True)
    rolls = [abs(r[1]) for r in rows]
    dirs = [r[0] for r in rows]
    print("\nSUMMARY bones=%d | |roll| mean %.1f max %.1f | dir mean %.1f max %.1f"
          % (len(rows), sum(rolls) / len(rolls), max(rolls),
             sum(dirs) / len(dirs), max(dirs)), flush=True)
    big = [r for r in rows if abs(r[1]) > 90.0]
    print("bones with |roll offset| > 90 deg: %d %s"
          % (len(big), [r[3] for r in sorted(big, key=lambda r: -abs(r[1]))][:8]), flush=True)


if __name__ == "__main__":
    main()
