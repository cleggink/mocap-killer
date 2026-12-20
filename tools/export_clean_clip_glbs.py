"""Export one clean GLB per clip: translation/rotation only, actor included.

Stripping scale channels out of the GLB afterwards leaves the cooked actor and
the cooked motion disagreeing about joint scale, which explodes the skin. So the
scale curves are removed from the actions first, and every clip GLB keeps its own
mesh, rig and single animation, letting O3DE cook a matching actor and motion.

    blender -b --factory-startup --python tools/export_clean_clip_glbs.py
"""

import os

import bpy

BLEND = "/home/zero/Public/Project_mocap-killer/out/mixamo_review/base_character_mixamo.blend"
OUTDIR = "/home/zero/O3DE/Projects/Test/Assets/Characters/Base Character/mixamo_clips"

bpy.ops.wm.open_mainfile(filepath=BLEND)
os.makedirs(OUTDIR, exist_ok=True)

arm = next(o for o in bpy.data.objects if o.type == "ARMATURE")
meshes = [o for o in bpy.data.objects if o.type == "MESH"]


def channelbags(action):
    bags = []
    for layer in getattr(action, "layers", []):
        for strip in getattr(layer, "strips", []):
            bags.extend(getattr(strip, "channelbags", []))
    return bags


def drop_scale(action):
    removed = 0
    if hasattr(action, "fcurves") and len(action.fcurves):
        for fc in list(action.fcurves):
            if fc.data_path.endswith("scale"):
                action.fcurves.remove(fc)
                removed += 1
        return removed
    for bag in channelbags(action):
        for fc in list(bag.fcurves):
            if fc.data_path.endswith("scale"):
                bag.fcurves.remove(fc)
                removed += 1
    return removed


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
    removed = drop_scale(action)
    arm.animation_data.action = action
    try:
        if action.slots:
            arm.animation_data.action_slot = action.slots[0]
    except AttributeError:
        pass
    out = os.path.join(OUTDIR, name + ".glb")
    bpy.ops.export_scene.gltf(
        filepath=out, export_format="GLB", use_selection=True,
        export_animations=True, export_animation_mode="ACTIVE_ACTIONS",
        export_anim_single_armature=True, export_optimize_animation_size=True,
        export_anim_slide_to_zero=True, export_bake_animation=True,
        export_skins=True, export_yup=True, export_apply=False)
    print("EXPORTED %d/%d %s scale_curves_removed=%d size=%d"
          % (i, len(names), name, removed, os.path.getsize(out)), flush=True)

print("DONE", flush=True)
