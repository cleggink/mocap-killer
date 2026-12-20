"""Export one FBX per clip: mesh + rig + a single baked take.

O3DE cooks a motion with real joint data from an FBX that also carries the
actor (that is how `base_character_mixamo.fbx` produced a 41 KB motion), and
skins correctly when actor and motion come from the same file. The glTF path
cooks an empty 210-byte motion for our exported animations, so this is the
route that stays inside one importer and one bind pose.

    blender -b --factory-startup --python tools/export_per_clip_fbx.py
"""

import os

import bpy

BLEND = "/home/zero/Public/Project_mocap-killer/out/mixamo_review/base_character_mixamo.blend"
OUTDIR = "/home/zero/O3DE/Projects/Test/Assets/Characters/Base Character/mixamo_fbx"

bpy.ops.wm.open_mainfile(filepath=BLEND)
os.makedirs(OUTDIR, exist_ok=True)

arm = next(o for o in bpy.data.objects if o.type == "ARMATURE")
meshes = [o for o in bpy.data.objects if o.type == "MESH"]
scene = bpy.context.scene

bpy.ops.object.select_all(action="DESELECT")
arm.select_set(True)
for mesh in meshes:
    mesh.select_set(True)
bpy.context.view_layer.objects.active = arm
arm.animation_data_create()

names = sorted(a.name for a in bpy.data.actions)
print("CLIPS", len(names), flush=True)

for i, name in enumerate(names, 1):
    action = bpy.data.actions[name]
    arm.animation_data.action = action
    try:
        if action.slots:
            arm.animation_data.action_slot = action.slots[0]
    except AttributeError:
        pass
    start, end = action.frame_range
    scene.frame_start, scene.frame_end = int(start), int(end)
    out = os.path.join(OUTDIR, name + ".fbx")
    bpy.ops.export_scene.fbx(
        filepath=out, use_selection=True,
        apply_scale_options="FBX_SCALE_NONE", bake_anim=True,
        bake_anim_use_all_bones=True, bake_anim_use_nla_strips=False,
        bake_anim_use_all_actions=False, bake_anim_force_startend_keying=True,
        add_leaf_bones=False, mesh_smooth_type="FACE", path_mode="COPY",
        embed_textures=False, object_types={"ARMATURE", "MESH"})
    print("EXPORTED %d/%d %s frames=%d-%d size=%d"
          % (i, len(names), name, int(start), int(end), os.path.getsize(out)), flush=True)

print("DONE", flush=True)
