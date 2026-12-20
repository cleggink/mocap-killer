#!/usr/bin/env python3
"""Build the 52-bone Humanoid52 armature onto the cleaned Thanos mesh.

Joint positions come from the mesh, not from guessing: the take's rest pose supplies
the bone names, hierarchy, segment proportions and finger layout, but every joint
position is measured off the geometry (see `measure`). That matters because the
delivered take is a slender figure standing with arms out at ~45 degrees, while this
mesh stands with its arms down; fitting the take's stance to the mesh put the hands
130 mm away from the hands in the mesh and left 14 joints outside the body.

Landmarks, all measured from vertex positions (material slots are used only to tell
the gauntlet and the boots apart from the skin):

  hips     midline of the pelvis, and one hip joint per side from the pants band
  knees    centroid of each leg at knee height
  ankles   centroid of each boot near the floor
  toes     the front-most boot vertex per side
  shoulders outer skin at shoulder height
  elbows    interpolated along shoulder -> wrist using the take's segment ratio
  wrists   the gauntlet's hand region (the other side is mirrored)
  neck     skin the width of the neck at neck height
  head     eye level, and the top of the mesh

The right-hand chain is mirrored from the left so the rig is exactly symmetric.
Rolls are taken from the take's own rest orientation, rotated onto each new bone
direction, so local rotations retarget cleanly.

    blender -b out/thanos_clean.blend --python tools/build_thanos_armature.py -- \
        --source out/mocap_delivery/flowhmr_dropkick.fbx \
        --blend out/thanos_rigged.blend --report out/armature_fit.json
"""

import argparse
import json
import sys

import bpy
from mathutils import Matrix, Quaternion, Vector

REPORT_OUTSIDE = 0.020     # metres outside the surface still worth reporting

SPINE = ["Hips", "Spine", "Spine1", "Spine2", "Neck", "Head"]
LEG = ["UpLeg", "Leg", "Foot", "ToeBase"]
ARM = ["Shoulder", "Arm", "ForeArm", "Hand"]


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", required=True, help="take supplying topology and proportions")
    ap.add_argument("--blend", default=None, help="save the rigged scene here")
    ap.add_argument("--report", default=None)
    ap.add_argument("--name", default="ThanosRig52")
    ap.add_argument("--mesh", default="ThanosBody")
    return ap.parse_args(argv)


def read_source_rest(path):
    """Import the take for its skeleton, then remove the imported objects."""
    before = set(bpy.data.objects)
    bpy.ops.import_scene.fbx(filepath=path)
    added = [o for o in bpy.data.objects if o not in before]
    arms = [o for o in added if o.type == "ARMATURE"]
    if not arms:
        raise SystemExit("no armature in %s" % path)
    src = arms[0]

    order, seen = [], set()

    def walk(bone):
        if bone.name in seen:
            return
        seen.add(bone.name)
        order.append(bone)
        for child in bone.children:
            walk(child)

    for bone in src.data.bones:
        if bone.parent is None:
            walk(bone)

    rest = {}
    for bone in order:
        rest[bone.name] = {
            "parent": bone.parent.name if bone.parent else None,
            "matrix": bone.matrix_local.copy(),
            "length": bone.length,
        }

    for obj in added:
        data = obj.data
        bpy.data.objects.remove(obj, do_unlink=True)
        if data and data.users == 0:
            if isinstance(data, bpy.types.Armature):
                bpy.data.armatures.remove(data)
            elif isinstance(data, bpy.types.Mesh):
                bpy.data.meshes.remove(data)
    for action in list(bpy.data.actions):
        if action.users == 0:
            bpy.data.actions.remove(action)
    return rest


def vertex_slots(body):
    """Map each vertex to the first material slot that uses it."""
    slot_of = {}
    for poly in body.data.polygons:
        for vi in poly.vertices:
            slot_of.setdefault(vi, poly.material_index)
    names = [m.name if m else "" for m in body.data.materials]
    return slot_of, names


def measure(body):
    """Measure the landmarks this rig is fitted to."""
    slot_of, names = vertex_slots(body)
    world = body.matrix_world
    verts = [(world @ v.co, slot_of.get(v.index, -1)) for v in body.data.vertices]

    def has(v, *needles):
        name = names[v[1]].lower() if 0 <= v[1] < len(names) else ""
        return any(n in name for n in needles)

    zs = [p.z for p, _ in verts]
    z0, zt = min(zs), max(zs)
    height = zt - z0

    boots = [p for p, s in verts if has((p, s), "boot")]
    skin = [p for p, s in verts if has((p, s), "thanos_body")]
    pants = [p for p, s in verts if has((p, s), "pants")]
    gauntlet = [p for p, s in verts if has((p, s), "gauntlet")]
    eyes = [p for p, s in verts if has((p, s), "eyes")]

    def centroid(points):
        if not points:
            return None
        total = Vector((0.0, 0.0, 0.0))
        for p in points:
            total += p
        return total / len(points)

    def band(points, lo, hi, side=None, narrow=None):
        picked = []
        for p in points:
            if not (lo <= p.z <= hi):
                continue
            if side is not None and p.x * side <= 0.0:
                continue
            if narrow is not None and abs(p.x) > narrow:
                continue
            picked.append(p)
        return picked

    marks = {"height": height, "floor": z0, "top": zt}
    sides = {}
    for side in (1, -1):
        ankle = centroid(band(boots, z0, z0 + 0.09, side))
        knee = centroid(band(boots + pants, z0 + 0.26 * height, z0 + 0.31 * height, side))
        hip = centroid(band(pants, z0 + 0.53 * height, z0 + 0.58 * height, side))
        toes = [p for p in boots if p.x * side > 0.0 and p.z < z0 + 0.10 * height]
        toe_tip = min(toes, key=lambda p: p.y) if toes else None
        shoulder_band = band(skin, z0 + 0.74 * height, z0 + 0.80 * height, side)
        shoulder = None
        if shoulder_band:
            outer = max(abs(p.x) for p in shoulder_band)
            shoulder = centroid([p for p in shoulder_band if abs(p.x) > 0.55 * outer])
        # the bare hand is skin, so it can be measured instead of mirrored: the
        # mirrored gauntlet wrist left the bare forearm 31 mm outside the arm
        hand_band = [p for p in skin
                     if p.x * side > 0.0
                     and z0 + 0.34 * height <= p.z <= z0 + 0.47 * height
                     and abs(p.x) > 0.5 * 0.28]
        sides[side] = {"ankle": ankle, "knee": knee, "hip": hip, "toe_tip": toe_tip,
                       "shoulder": shoulder, "hand": centroid(hand_band)}

    marks["sides"] = sides
    marks["pelvis"] = centroid([p for p in pants
                                if z0 + 0.53 * height <= p.z <= z0 + 0.58 * height])
    marks["neck"] = centroid(band(skin, z0 + 0.83 * height, z0 + 0.87 * height,
                                  narrow=0.05))
    marks["head_centre"] = centroid(eyes) or centroid(band(skin, z0 + 0.93 * height, zt,
                                                           narrow=0.06))
    hand = [p for p in gauntlet if p.z < z0 + 0.50 * height]
    marks["wrist"] = centroid(hand) or centroid(gauntlet)
    marks["hand_bottom"] = min((p.z for p in hand), default=None)
    marks["height"] = height
    return marks


def outside_distance(body, point):
    """Signed distance from `point` to the mesh surface: positive means outside."""
    ok, local, normal, _ = body.closest_point_on_mesh(
        body.matrix_world.inverted() @ point)
    if not ok:
        return None, None
    surface = body.matrix_world @ local
    normal_world = (body.matrix_world.to_3x3() @ normal).normalized()
    return (point - surface).dot(normal_world), (surface, normal_world)


def bone_frame(matrix):
    """(head, unit direction, roll reference axis) of a source bone matrix."""
    head = matrix.to_translation()
    basis = matrix.to_3x3()
    direction = (basis @ Vector((0.0, 1.0, 0.0))).normalized()
    roll_axis = (basis @ Vector((0.0, 0.0, 1.0))).normalized()
    return head, direction, roll_axis


def main():
    args = parse_args()
    body = bpy.data.objects.get(args.mesh) or next(
        (o for o in bpy.context.scene.objects if o.type == "MESH"), None)
    if body is None:
        print("FIT FAIL: no mesh to fit to")
        return 1

    rest = read_source_rest(args.source)
    marks = measure(body)
    z0, zt, height = marks["floor"], marks["top"], marks["height"]
    sides = marks["sides"]
    missing = [k for k, v in marks.items() if v is None]
    if missing:
        print("FIT FAIL: no landmark for %s" % missing)
        return 1

    # elbow position along shoulder -> wrist, using the take's own segment ratio
    src_arm = rest["LeftArm"]["length"]
    src_fore = rest["LeftForeArm"]["length"]
    elbow_frac = src_arm / (src_arm + src_fore)

    def chain_length(name):
        total = rest[name]["length"]
        longest = 0.0
        for child, info in rest.items():
            if info["parent"] == name:
                longest = max(longest, chain_length(child))
        return total + longest

    hand_chain_src = chain_length("LeftHand")
    hand_bottom = marks.get("hand_bottom")

    gauntlet_side = 1 if marks["wrist"].x > 0 else -1
    wrist = marks["wrist"]
    hand_marks = {gauntlet_side: wrist, -gauntlet_side: None}

    # positions of the major joints, per side, straight off the mesh
    joints = {}
    for side in (1, -1):
        s = sides[side]
        shoulder = s["shoulder"]
        hand = hand_marks[side] or s.get("hand")
        if hand is None:                      # mirror the gauntleted side
            hand = Vector((2.0 * marks["pelvis"].x - wrist.x, wrist.y, wrist.z))
        elbow = shoulder + (hand - shoulder) * elbow_frac
        joints[side] = {"hip": s["hip"], "knee": s["knee"], "ankle": s["ankle"],
                        "toe_tip": s["toe_tip"], "shoulder": shoulder,
                        "elbow": elbow, "wrist": hand}
    hand_marks[-gauntlet_side] = joints[-gauntlet_side]["wrist"]

    pelvis = marks["pelvis"]
    neck = marks["neck"]
    head_centre = marks["head_centre"]

    # hand scale for the finger layout, and the frame that carries it over
    src_hand_head, src_hand_dir, _ = bone_frame(rest["LeftHand"]["matrix"])
    positions = {}
    orientations = {}

    def place(name, head, tail, from_name=None):
        positions[name] = (head.copy(), tail.copy())
        if from_name and from_name in rest:
            src_head, src_dir, src_roll = bone_frame(rest[from_name]["matrix"])
            new_dir = (tail - head).normalized()
            rotation = src_dir.rotation_difference(new_dir)
            orientations[name] = rotation @ src_roll
        else:
            up = Vector((0.0, 0.0, 1.0))
            new_dir = (tail - head).normalized()
            reference = Vector((0.0, -1.0, 0.0))
            orientations[name] = (reference - new_dir * reference.dot(new_dir)).normalized()

    # spine: pelvis to neck in the take's proportions, head bone up to the crown
    spine_names = ["Hips", "Spine", "Spine1", "Spine2"]
    level = [pelvis + (neck - pelvis) * (i / float(len(spine_names))) for i in range(len(spine_names))]
    head_base = neck + (Vector((head_centre.x, head_centre.y, zt)) - neck) * 0.45
    for i, name in enumerate(spine_names):
        place(name, level[i], level[i + 1] if i + 1 < len(level) else neck, name)
    place("Neck", neck, head_base, "Neck")
    place("Head", head_base, Vector((head_centre.x, head_centre.y, zt)), "Head")

    # legs and arms, one side at a time
    for side in (1, -1):
        prefix = "Left" if side < 0 else "Right"
        j = joints[side]
        ball = j["ankle"] + (j["toe_tip"] - j["ankle"]) * 0.55
        place(prefix + "UpLeg", j["hip"], j["knee"], prefix + "UpLeg")
        place(prefix + "Leg", j["knee"], j["ankle"], prefix + "Leg")
        place(prefix + "Foot", j["ankle"], ball, prefix + "Foot")
        place(prefix + "ToeBase", ball, j["toe_tip"], prefix + "ToeBase")

        clavicle_root = Vector((pelvis.x + (j["shoulder"].x - pelvis.x) * 0.15,
                                j["shoulder"].y, neck.z - 0.02))
        place(prefix + "Shoulder", clavicle_root, j["shoulder"], prefix + "Shoulder")
        place(prefix + "Arm", j["shoulder"], j["elbow"], prefix + "Arm")
        place(prefix + "ForeArm", j["elbow"], j["wrist"], prefix + "ForeArm")

        # The take's segment lengths are in its own units, so they are scaled onto
        # this arm. The hand chain is then scaled again to the measured extent of the
        # gauntlet's hand: at take proportions the fingertips stuck 40 mm out of the
        # closed fist.
        limb_scale = (j["wrist"] - j["shoulder"]).length / (src_arm + src_fore)
        hand_extent = j["wrist"].z - hand_bottom if hand_bottom else None
        chain_scale = limb_scale
        if hand_extent and hand_chain_src > 1e-4:
            chain_scale = min(limb_scale, hand_extent / hand_chain_src)
        hand_len = rest[prefix + "Hand"]["length"] * chain_scale
        hand_dir = (j["wrist"] - j["elbow"]).normalized()
        place(prefix + "Hand", j["wrist"], j["wrist"] + hand_dir * hand_len,
              prefix + "Hand")

        # fingers: carry the take's hand layout onto the new hand frame
        src_head, src_dir, _ = bone_frame(rest[prefix + "Hand"]["matrix"])
        rotation = src_dir.rotation_difference(hand_dir)
        scale = chain_scale
        for name, info in rest.items():
            if not name.startswith(prefix + "Hand") or name == prefix + "Hand":
                continue
            src_bone_head, _, _ = bone_frame(info["matrix"])
            offset = rotation @ (src_bone_head - src_head) * scale
            head = j["wrist"] + offset
            tail = head + (rotation @ bone_frame(info["matrix"])[1]) * info["length"] * scale
            place(name, head, tail, name)

    positions_mid = marks["pelvis"].x
    # Final tidy: nothing may sit outside the skin. Each stray joint is pulled just
    # inside it, along the surface normal, with the bone's direction and length kept.
    clamped = {}
    for name, (head, tail) in list(positions.items()):
        if name.startswith("Right"):
            continue                      # the right side is mirrored below
        distance, hit = outside_distance(body, head)
        if distance is None or distance <= 0.0:
            continue
        surface, normal_world = hit
        new_head = surface - normal_world * 0.010
        positions[name] = (new_head, tail + (new_head - head))
        clamped[name] = round(distance * 1000, 1)

    # Mirror the fitted left side onto the right, so the rig is exactly symmetric
    # (clamping each side against its own geometry left the hands 63 mm apart).
    for name in [n for n in positions if n.startswith("Left")]:
        twin = "Right" + name[len("Left"):]
        if twin not in positions:
            continue
        head, tail = positions[name]
        flip = lambda p: Vector((2.0 * positions_mid - p.x, p.y, p.z))
        positions[twin] = (flip(head), flip(tail))

    # The gauntlet is not shaped like the bare arm, so a mirrored joint can land just
    # outside it. Shift the pair together (one vector, mirrored) instead of each side
    # separately, which would put the two sides back out of symmetry.
    for _ in range(2):
        for name in [n for n in positions if n.startswith("Right")]:
            head, tail = positions[name]
            distance, hit = outside_distance(body, head)
            if distance is None or distance <= 0.0:
                continue
            surface, normal_world = hit
            delta = (surface - normal_world * 0.010) - head
            tail = tail + delta
            positions[name] = (head + delta, tail)
            left = "Left" + name[len("Right"):]
            if left in positions:
                lhead, ltail = positions[left]
                mirrored_delta = Vector((-delta.x, delta.y, delta.z))
                positions[left] = (lhead + mirrored_delta, ltail + mirrored_delta)

    # build the armature
    arm_data = bpy.data.armatures.new(args.name)
    arm = bpy.data.objects.new(args.name, arm_data)
    bpy.context.scene.collection.objects.link(arm)
    bpy.context.view_layer.objects.active = arm
    bpy.ops.object.mode_set(mode="EDIT")
    for name in rest:
        bone = arm_data.edit_bones.new(name)
        head, tail = positions[name]
        bone.head = head
        bone.tail = tail
        bone.align_roll(orientations[name])
        parent = rest[name]["parent"]
        if parent:
            bone.parent = arm_data.edit_bones[parent]
            bone.use_connect = False
    bpy.ops.object.mode_set(mode="OBJECT")

    if body.parent is None:
        body.parent = arm
        body.matrix_parent_inverse = arm.matrix_world.inverted()

    # symmetry check: the two sides should be mirror images
    midline = marks["pelvis"].x
    symmetry = {}
    for bone in arm_data.bones:
        if not bone.name.startswith("Left"):
            continue
        twin = arm_data.bones.get("Right" + bone.name[len("Left"):])
        if twin is None:
            continue
        left = arm.matrix_world @ bone.head_local
        right = arm.matrix_world @ twin.head_local
        mirrored = Vector((2.0 * midline - left.x, left.y, left.z))
        symmetry[bone.name] = round((mirrored - right).length * 1000, 1)

    audit = {}
    for bone in arm_data.bones:
        distance, _ = outside_distance(body, arm.matrix_world @ bone.head_local)
        if distance is not None:
            audit[bone.name] = round(distance, 4)
    bad = {k: v for k, v in audit.items() if v > REPORT_OUTSIDE}

    report = {
        "source": args.source,
        "mesh": body.name,
        "bones": len(arm_data.bones),
        "roots": [b.name for b in arm_data.bones if b.parent is None],
        "fitted_to": "mesh landmarks (see measure()); take supplies hierarchy/proportions",
        "mesh_height_m": round(height, 4),
        "elbow_fraction_from_source": round(elbow_frac, 4),
        "landmarks": {
            "pelvis": [round(v, 4) for v in marks["pelvis"]],
            "neck": [round(v, 4) for v in marks["neck"]],
            "head_centre": [round(v, 4) for v in marks["head_centre"]],
            "wrist_gauntlet_side": [round(v, 4) for v in marks["wrist"]],
            "left_hip": [round(v, 4) for v in joints[-1]["hip"]],
            "right_hip": [round(v, 4) for v in joints[1]["hip"]],
            "left_shoulder": [round(v, 4) for v in joints[-1]["shoulder"]],
            "right_shoulder": [round(v, 4) for v in joints[1]["shoulder"]],
        },
        "symmetry_error_mm": symmetry,
        "symmetry_max_error_mm": round(max(symmetry.values()), 1) if symmetry else None,
        "joints_clamped_inside": clamped,
        "joints_outside_20mm": bad,
        "inside_margin_min_m": round(min(audit.values()), 4) if audit else None,
        "bone_lengths_min_m": round(min(b.length for b in arm_data.bones), 4),
        "bone_lengths_max_m": round(max(b.length for b in arm_data.bones), 4),
        "audit": audit,
    }

    if args.blend:
        bpy.ops.wm.save_as_mainfile(filepath=args.blend)
    if args.report:
        with open(args.report, "w") as fh:
            json.dump(report, fh, indent=2)

    print("FIT OK  bones=%d roots=%s height=%.3f m" % (
        len(arm_data.bones), report["roots"], height))
    print("  hips z=%.3f neck z=%.3f wrists x=+-%.3f" % (
        pelvis.z, neck.z, abs(marks["wrist"].x)))
    print("  joints outside >20 mm: %s" % (bad if bad else "none"))
    print("  symmetry: max %.1f mm across %d pairs" % (
        max(symmetry.values()) if symmetry else 0.0, len(symmetry)))
    if args.blend:
        print("  saved %s" % args.blend)
    return 0


if __name__ == "__main__":
    sys.exit(main())
