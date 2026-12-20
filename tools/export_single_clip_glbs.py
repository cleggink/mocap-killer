"""Export one GLB per retargeted clip, each carrying a single animation.

O3DE's glTF importer makes a single `.motion` product per file; a GLB holding
all 99 animations cooked a 210-byte empty motion. One animation per file
produces the same kind of motion product that plays correctly on the glTF actor.

    blender -b --factory-startup --python tools/export_single_clip_glbs.py
"""

import os

import bpy

BLEND = "/home/zero/Public/Project_mocap-killer/out/mixamo_review/base_character_mixamo.blend"
OUTDIR = "/home/zero/O3DE/Projects/Test/Assets/Characters/Base Character/mixamo_clips"

bpy.ops.wm.open_mainfile(filepath=BLEND)
os.makedirs(OUTDIR, exist_ok=True)

arm = next(o for o in bpy.data.objects if o.type == "ARMATURE")
meshes = [o for o in bpy.data.objects if o.type == "MESH"]
bpy.ops.object.select_all(action="DESELECT")
arm.select_set(True)
for mesh in meshes:
    mesh.select_set(True)
bpy.context.view_layer.objects.active = arm

names = sorted(a.name for a in bpy.data.actions)
print("CLIPS", len(names), flush=True)
arm.animation_data_create()

for i, name in enumerate(names, 1):
    action = bpy.data.actions[name]
    arm.animation_data.action = action
    try:
        if action.slots:
            arm.animation_data.action_slot = action.slots[0]
    except AttributeError:
        pass
    out = os.path.join(OUTDIR, name + ".glb")
    if os.path.exists(out) and os.path.getsize(out) > 50000:
        print("SKIP %d/%d %s" % (i, len(names), name), flush=True)
        continue
    bpy.ops.export_scene.gltf(
        filepath=out, export_format="GLB", use_selection=True,
        export_animations=True, export_animation_mode="ACTIVE_ACTIONS",
        export_force_sampling=True, export_skins=True, export_yup=True,
        export_apply=False)
    print("EXPORTED %d/%d %s %d" % (i, len(names), name, os.path.getsize(out)), flush=True)

print("DONE", len(names), flush=True)
