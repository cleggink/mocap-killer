import bpy, json, sys
path = sys.argv[-1]
bpy.ops.wm.read_factory_settings(use_empty=True)
sc = bpy.context.scene
sc.render.fps = 30
bpy.ops.import_anim.bvh(filepath=path, global_scale=1.0, use_fps_scale=False)
arm = [o for o in sc.objects if o.type == "ARMATURE"][0]
sc.frame_set(1)
start, end = sc.frame_start, sc.frame_end
out = {"armature": arm.name, "bones": len(arm.pose.bones), "frame_range": [start, end],
       "fps": sc.render.fps, "samples": {}}
for f in (1, 60, 108, 122, 140, 163):
    if f > end:
        continue
    sc.frame_set(f)
    hips = arm.pose.bones["Hips"].head
    low = min(min(b.head.z, b.tail.z) for b in arm.pose.bones)
    out["samples"][f] = {"hips_z": round(hips.z, 4), "lowest_z": round(low, 4)}
print("@@QA@@" + json.dumps(out))
