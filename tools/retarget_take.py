#!/usr/bin/env python3
"""Retarget the delivered FlowHMR take onto the fitted ThanosRig52 and bake it.

Both skeletons carry the same 52 Humanoid52 bone names, but their rest poses differ:
the take stands like the performer who was filmed (arms out, feet wide), the rig was
fitted to this mesh (arms down). Copying local rotations between two different rest
poses would fold the character up, so each frame transfers a *rotation* delta in
world space:

    delta_R   = R_pose(source) * R_rest(source)^-1
    R_target  = delta_R * R_rest(target)

Only rotation is transferred. An earlier version assigned whole world matrices, which
also carried the take's translation onto a skeleton whose bones are different lengths;
the local translation Blender computed to compensate tore the mesh metres apart
(measured: 2.38 m gap between neighbouring vertices at f97).

Bones are resolved top-down with a tracked world matrix per bone, so no depsgraph
update is needed per bone (52 per frame x 114 frames is minutes of mesh evaluation).
The mesh's armature modifier is muted while baking for the same reason.

World translation is dropped except for height: the take drifts 5-6 m horizontally
while the performer stays put (delivery README, D11), so the clip is in place and its
height is scaled by the rig/take stature ratio. Blender is Z-up, so the take's height
land on z.

Frames past the strike are not baked: the delivery README records that f112-f150 of
these takes follows the fallen opponent rather than the attacker.

    blender -b out/thanos_skinned.blend --python tools/retarget_take.py -- \
        --take out/mocap_delivery/flowhmr_dropkick.fbx \
        --blend out/thanos_dropkick.blend --fbx out/thanos_dropkick.fbx \
        --report out/retarget_report.json --range 1:114
"""

import argparse
import json
import math
import os
import sys

import bpy
from mathutils import Matrix, Quaternion, Vector

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from basecolor_relink import relink as relink_basecolor  # noqa: E402


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--take", required=True)
    ap.add_argument("--rig", default="ThanosRig52")
    ap.add_argument("--mesh", default="ThanosBody")
    ap.add_argument("--blend", default="out/thanos_dropkick.blend")
    ap.add_argument("--fbx", default=None)
    ap.add_argument("--report", default="out/retarget_report.json")
    ap.add_argument("--range", dest="range_", default="1:114")
    ap.add_argument("--root-bone", default="Hips")
    ap.add_argument("--rest-ref", default=None,
                    help="a second skeleton whose bind pose may match this rig better on "
                         "some bones; each bone takes whichever rest is closer to the rig's")
    ap.add_argument("--step-gate", type=float, default=90.0)
    ap.add_argument("--keep-root-yaw", dest="discard_root_yaw", action="store_false",
                    help="keep the take's accumulated root yaw (default: discard it, "
                         "per RIGGING_PLAN.md, and hold the rig's rest facing)")
    ap.add_argument("--trim-reason", default="")
    ap.set_defaults(discard_root_yaw=True)
    return ap.parse_args(argv)


def hierarchy_order(armature):
    order, seen = [], set()

    def walk(bone):
        if bone.name in seen:
            return
        seen.add(bone.name)
        order.append(bone.name)
        for child in bone.children:
            walk(child)

    for bone in armature.data.bones:
        if bone.parent is None:
            walk(bone)
    return order


def strip_yaw(delta):
    """Remove rotation about the world up axis (Blender Z) from a rotation matrix.

    The take accumulates hundreds of degrees of root yaw the footage does not
    contain (QA Q-01), while the pitch/roll of the airborne body is real motion.
    Swing-twist about Z keeps the swing (the body going horizontal) and drops the
    twist (the facing), so the character holds the rig's rest facing.
    """
    q = delta.to_quaternion()
    if q.w < 0.0:
        q.negate()
    twist = Quaternion((0.0, 0.0, 1.0), 2.0 * math.atan2(q.z, q.w))
    return (q @ twist.inverted()).to_matrix()


def import_take(path):
    """Load the take's skeleton.

    Prefer the BVH: it is the graded artefact and it is frame-exact. The FBX
    conversion beside it is one frame late (its f108 knee is the BVH's f107) and
    its bind pose has the knees bent 30 deg, both of which bias a retarget.
    """
    before = {o.name for o in bpy.data.objects}
    if path.lower().endswith(".bvh"):
        bpy.ops.import_anim.bvh(filepath=path, use_fps_scale=False, global_scale=1.0)
    else:
        bpy.ops.import_scene.fbx(filepath=path)
    added = [o for o in bpy.data.objects if o.name not in before]
    armatures = [o for o in added if o.type == "ARMATURE"]
    if not armatures:
        raise SystemExit("no armature in %s" % path)
    return armatures[0], added, [o for o in added if o.type == "MESH"]


def main():
    args = parse_args()
    start, end = (int(v) for v in args.range_.split(":"))
    scene = bpy.context.scene
    scene.render.fps = 30
    scene.render.fps_base = 1.0

    rig = bpy.data.objects[args.rig]
    mesh = bpy.data.objects[args.mesh]
    order = hierarchy_order(rig)

    take, added, take_meshes = import_take(args.take)
    for obj in take_meshes:            # a take is pose data only
        bpy.data.objects.remove(obj, do_unlink=True)

    take_bones = {b.name for b in take.data.bones}
    missing = [n for n in order if n not in take_bones]
    if missing:
        raise SystemExit("take is missing bones: %s" % missing[:8])

    def stature(arm):
        zs = [b.head_local.z for b in arm.data.bones] + [b.tail_local.z for b in arm.data.bones]
        return max(zs) - min(zs)

    height_ratio = stature(rig) / stature(take)

    # Blender's BVH importer keeps the file's Y-up frame on the armature *object*, so
    # its pose-bone matrices are not in this rig's frame until they are converted.
    conv = rig.matrix_world.inverted() @ take.matrix_world

    rest_src = {b.name: conv @ b.matrix_local for b in take.data.bones}
    rest_tgt = {b.name: b.matrix_local.copy() for b in rig.data.bones}
    src_parent_of = {b.name: (b.parent.name if b.parent else None) for b in take.data.bones}

    rest_choice = {name: "take" for name in rest_src}
    if args.rest_ref:
        take_action = take.animation_data.action if take.animation_data else None
        ref, ref_added, _ = import_take(args.rest_ref)
        conv_ref = rig.matrix_world.inverted() @ ref.matrix_world
        for bone in ref.data.bones:
            name = bone.name
            if name not in rest_src:
                continue
            alt = conv_ref @ bone.matrix_local
            # how far each candidate rest is from this rig's rest for that bone
            here = rest_tgt[name].to_3x3().normalized()
            d_take = here.inverted() @ rest_src[name].to_3x3().normalized()
            d_alt = here.inverted() @ alt.to_3x3().normalized()
            leg = name.startswith(("LeftUpLeg", "LeftLeg", "LeftFoot", "LeftToe",
                                   "RightUpLeg", "RightLeg", "RightFoot", "RightToe"))
            if not leg and d_alt.to_quaternion().angle < d_take.to_quaternion().angle:
                rest_src[name] = alt
                rest_choice[name] = "ref"
        for obj in ref_added:
            data = obj.data
            bpy.data.objects.remove(obj, do_unlink=True)
            if data and data.users == 0 and isinstance(data, bpy.types.Armature):
                bpy.data.armatures.remove(data)
        for stale in [a for a in bpy.data.actions if a is not take_action]:
            bpy.data.actions.remove(stale)

    # parent-relative rest frames: transferring the pose in this space keeps every
    # joint angle identical to the take's even when the two rigs' bind poses differ
    # (they do here: the take's rest knee is 180 deg, this rig's is 174.6).
    src_rest_local = {}
    for name in order:
        src_parent = src_parent_of[name]
        src_rest_local[name] = (rest_src[src_parent].inverted() @ rest_src[name]
                                if src_parent else rest_src[name].copy())

    # parent -> child rest offset, used to resolve target world matrices top-down
    rest_rel = {}
    for name in order:
        bone = rig.data.bones[name]
        rest_rel[name] = (bone.parent.matrix_local.inverted() @ bone.matrix_local
                          if bone.parent else bone.matrix_local.copy())
    parent_of = {name: (rig.data.bones[name].parent.name
                        if rig.data.bones[name].parent else None) for name in order}

    for bone in rig.pose.bones:
        bone.rotation_mode = "QUATERNION"
        bone.matrix_basis = Matrix.Identity(4)

    modifiers = [m for m in mesh.modifiers if m.type == "ARMATURE"]
    for modifier in modifiers:
        modifier.show_viewport = False

    scene.frame_start = start
    scene.frame_end = end

    hips_z = []
    previous_quat = {}
    previous_world = {}
    steps = {}
    worst = {"bone": None, "degrees": 0.0, "frame": None}

    for frame in range(start, end + 1):
        scene.frame_set(frame)

        source_hips = (conv @ take.pose.bones[args.root_bone].matrix).to_translation()
        source_rest_head = rest_src[args.root_bone].to_translation()
        dz = (source_hips.z - source_rest_head.z) * height_ratio

        world = {}
        for name in order:
            # the take's rotation *change from its own rest*, applied to this rig's rest.
            # Copying the take's world orientation instead reads 0.6 deg at the knee but
            # twists the mesh where the two rigs' rest rolls differ (feet, forearms):
            # 3,145 floored edges over the gate at f118 against 1,263 here.
            pose_r = (conv @ take.pose.bones[name].matrix).to_3x3()
            delta_r = pose_r @ rest_src[name].to_3x3().inverted()
            if name == args.root_bone and args.discard_root_yaw:
                delta_r = strip_yaw(delta_r)
            target_r = delta_r @ rest_tgt[name].to_3x3()

            parent = parent_of[name]
            if parent is None:
                head = rest_tgt[name].to_translation() + Vector((0.0, 0.0, dz))
                target = target_r.to_4x4()
                target.translation = head
                basis = rest_rel[name].inverted() @ target
            else:
                target = target_r.to_4x4()
                target.translation = (world[parent] @ rest_rel[name]).to_translation()
                basis = (rest_rel[name].inverted() @ world[parent].inverted() @ target)

            bone = rig.pose.bones[name]
            quat = basis.to_quaternion()
            if name in previous_quat and quat.dot(previous_quat[name]) < 0.0:
                quat.negate()
            bone.rotation_quaternion = quat
            bone.location = basis.to_translation()
            previous_quat[name] = quat.copy()
            world[name] = target
            if name == args.root_bone:
                hips_z.append(round(head.z, 4))

            if name in previous_world:
                # geodesic angle from the quaternion dot: rotation_difference().angle
                # runs to 2*pi and reports 356 deg for a sign flip
                dot = max(-1.0, min(1.0, abs(previous_world[name].dot(target.to_quaternion()))))
                step = math.degrees(2.0 * math.acos(dot))
                steps[name] = max(steps.get(name, 0.0), step)
                if step > worst["degrees"]:
                    worst = {"bone": name, "degrees": round(step, 1), "frame": frame}
            previous_world[name] = target.to_quaternion()

        for name in order:
            bone = rig.pose.bones[name]
            bone.keyframe_insert("rotation_quaternion", frame=frame, group=name)
            if name == args.root_bone:
                bone.keyframe_insert("location", frame=frame, group=name)

    for modifier in modifiers:
        modifier.show_viewport = True

    for obj in added:
        data = obj.data
        bpy.data.objects.remove(obj, do_unlink=True)
        if data and data.users == 0 and isinstance(data, bpy.types.Armature):
            bpy.data.armatures.remove(data)

    action = rig.animation_data.action if rig.animation_data else None
    if action:
        action.name = "ThanosDropkick"
        curves = list(getattr(action, "fcurves", []))
        for layer in getattr(action, "layers", []):
            for strip in layer.strips:
                for bag in getattr(strip, "channelbags", []):
                    curves.extend(bag.fcurves)
        for curve in curves:
            for key in curve.keyframe_points:
                key.interpolation = "BEZIER"

    scene.frame_start = start
    scene.frame_end = end
    scene.frame_set(start)

    report = {
        "take": args.take,
        "rig": args.rig,
        "frames": [start, end],
        "fps": 30,
        "duration_s": round((end - start + 1) / 30.0, 3),
        "height_ratio_rig_over_take": round(height_ratio, 4),
        "root_height_range_m": [min(hips_z), max(hips_z)] if hips_z else None,
        "root_bone": args.root_bone,
        "action": action.name if action else None,
        "bones_keyed": len(order),
        "transfer": "rotation delta from the take's rest to this rig's rest; "
                    "translation confined to root height",
        "take_format": args.take.rsplit(".", 1)[-1].lower(),
        "rest_reference": ({args.rest_ref: sum(1 for v in rest_choice.values() if v == "ref")}
                           if args.rest_ref else None),
        "max_joint_step_deg": worst,
        "step_gate_deg": args.step_gate,
        "max_step_per_bone": {k: round(v, 1) for k, v in
                              sorted(steps.items(), key=lambda kv: -kv[1])[:6]},
        "root_motion": "in place: take XZ dropped, height kept (D11)",
        "root_yaw": ("discarded: twist about world Z removed from the root delta; "
                     "the rig holds its rest facing")
                    if args.discard_root_yaw else "kept from the take",
        "trim_reason": args.trim_reason or "none",
    }
    report["step_gate_passed"] = worst["degrees"] <= args.step_gate

    # The take's actions outlive the take's armature in bpy.data.actions. Left in the
    # delivered .blend they let any exporter write extra FBX animation stacks, and O3DE
    # plays the first stack rather than the bake (QA Q-02). Drop them before saving.
    leftover_names = [a.name for a in bpy.data.actions if a is not action]
    for leftover in list(bpy.data.actions):
        if leftover is not action:
            bpy.data.actions.remove(leftover)
    print("PURGED_ACTIONS", leftover_names)

    # S6: this blend and its FBX are what O3DE compiles, so the base-colour links are
    # restored from the glTF here, after the last bake and before the file is written.
    # relink_basecolor exits non-zero if any of the 17 slots is left unlinked, so a
    # third slot cannot go white unnoticed (tools/basecolor_relink.py).
    report["basecolor"] = relink_basecolor("delivery export")

    bpy.ops.wm.save_as_mainfile(filepath=args.blend)

    if args.fbx:
        bpy.ops.object.select_all(action="DESELECT")
        rig.select_set(True)
        mesh.select_set(True)
        bpy.context.view_layer.objects.active = rig
        bpy.ops.export_scene.fbx(
            filepath=args.fbx, use_selection=True, apply_scale_options="FBX_SCALE_NONE",
            bake_anim=True, bake_anim_use_all_bones=True, bake_anim_use_nla_strips=False,
            # Deliberately the all-actions path: it is the only one that names the take
            # `<rig>|<action>`, which is what the O3DE motion set binds to. It is safe
            # only because every other action was purged above and before the .blend was
            # saved, so exactly one stack is written.
            bake_anim_use_all_actions=True,
            bake_anim_force_startend_keying=True, add_leaf_bones=False,
            mesh_smooth_type="FACE", path_mode="COPY", embed_textures=True,
            object_types={"ARMATURE", "MESH"})
        report["fbx"] = args.fbx

    with open(args.report, "w") as fh:
        json.dump(report, fh, indent=2)

    print("RETARGET frames=%d..%d fps=30 bones=%d action=%s" % (
        start, end, len(order), report["action"]))
    print("  height ratio %.3f, root height %.3f..%.3f m" % (
        height_ratio, min(hips_z), max(hips_z)))
    print("  max joint step %.1f deg (%s @ f%s), gate %s: %s" % (
        worst["degrees"], worst["bone"], worst["frame"], args.step_gate,
        report["step_gate_passed"]))
    print("  saved %s" % args.blend)
    return 0


if __name__ == "__main__":
    sys.exit(main())
