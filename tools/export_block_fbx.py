"""Convert the delivered 52-joint GLB to an FBX the O3DE scene builder imports cleanly.

    blender -b --factory-startup --python tools/export_block_fbx.py -- in.glb out.fbx

Why this exists: the `.motion` product O3DE builds straight from the GLB applies to the
actor but deforms it (joint translations arrive in the armature's 1/100 object space, so
the posed skeleton disagrees with the baked bind). The FBX importer bakes the animation
through its own unit conversion, which is the path this project already plays correctly
(`Assets/Characters/Thanos/Animation/thanos_dropkick.fbx`).

The armature's 100x object scale and its -X/Z rotation are applied into the bone data
first, so the exported rig is at scale 1 with identity object transforms - the same shape
as the FBX that already works here.
"""

import sys

import bpy
from mathutils import Matrix

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
if len(argv) < 2:
    raise SystemExit("usage: export_block_fbx.py -- <in.glb> <out.fbx>")
SOURCE, OUT = argv[0], argv[1]

bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.context.scene.render.fps = 30
bpy.context.scene.render.fps_base = 1.0
bpy.ops.import_scene.gltf(filepath=SOURCE)

arm = None
meshes = []
for obj in list(bpy.data.objects):
    if obj.type == "ARMATURE":
        arm = obj
    elif obj.type == "MESH":
        meshes.append(obj)
    else:
        bpy.data.objects.remove(obj, do_unlink=True)
# the catalogue scene carries a stray low-poly icosphere next to the character
for obj in list(meshes):
    if obj.name.lower().startswith(("icosphere", "sphere", "cube")):
        bpy.data.objects.remove(obj, do_unlink=True)
        meshes.remove(obj)
if arm is None:
    raise SystemExit("no armature in %s" % SOURCE)

print("IMPORTED armature=%s bones=%d meshes=%s scale=%s"
      % (arm.name, len(arm.data.bones), [m.name for m in meshes], tuple(arm.scale)))

# Bake the object transform into the skeleton: the world pose is unchanged, but the bones
# end up in metres with an identity object matrix (no 100x, no swapped axes).
bpy.context.view_layer.objects.active = arm
for obj in bpy.data.objects:
    obj.select_set(True)
world = arm.matrix_world.copy()
bpy.ops.object.transform_apply(location=False, rotation=True, scale=True)
print("APPLIED world_before=%s world_after=%s"
      % (tuple(round(v, 4) for v in world.to_scale()), tuple(round(v, 4) for v in arm.matrix_world.to_scale())))
print("BONE_LEN hips=%.4f m" % (arm.data.bones[0].length if arm.data.bones else -1.0))

# The FBX bake follows the SCENE range, not the action's: without this the 104-frame
# Block clip is written as 250 frames (8.3 s) with the last pose held.
act = arm.animation_data.action if arm.animation_data else None
if act is not None:
    bpy.context.scene.frame_start = int(round(act.frame_range[0]))
    bpy.context.scene.frame_end = int(round(act.frame_range[1]))
    print("FRAME_RANGE %d..%d (%d frames, %.3f s at 30 fps)"
          % (bpy.context.scene.frame_start, bpy.context.scene.frame_end,
             bpy.context.scene.frame_end - bpy.context.scene.frame_start + 1,
             (bpy.context.scene.frame_end - bpy.context.scene.frame_start + 1) / 30.0))
else:
    print("FRAME_RANGE none")

for obj in bpy.data.objects:
    obj.select_set(True)
bpy.context.view_layer.objects.active = arm
if OUT.lower().endswith((".glb", ".gltf")):
    bpy.ops.export_scene.gltf(
        filepath=OUT,
        export_format="GLB",
        use_selection=True,
        export_apply=False,
        export_animations=True,
        export_animation_mode="ACTIONS",
        export_bake_animation=True,
        export_anim_slide_to_zero=True,
        export_skins=True,
        export_yup=True,
    )
    print("EXPORTED", OUT)
    raise SystemExit(0)
bpy.ops.export_scene.fbx(
    filepath=OUT,
    use_selection=True,
    object_types={"ARMATURE", "MESH"},
    apply_scale_options="FBX_SCALE_ALL",
    axis_forward="-Z",
    axis_up="Y",
    bake_anim=True,
    bake_anim_use_all_actions=False,
    bake_anim_use_nla_strips=False,
    bake_anim_force_startend_keying=True,
    add_leaf_bones=False,
    use_mesh_modifiers=False,
    mesh_smooth_type="FACE",
    path_mode="AUTO",
    embed_textures=False,
)
print("EXPORTED", OUT)
