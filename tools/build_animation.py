"""Rig Thanos from the static glTF and retarget MediaPipe motion (Blender headless).

The asset is a statue: 21 meshes, no skeleton, no weights. This script builds a
humanoid skeleton from measured mesh landmarks, skins it deterministically,
bakes the retargeted motion, and writes .blend + FBX + a JSON QA report.

Run:
  blender -b --factory-startup --python tools/build_animation.py -- \
      --pose out/stage_runs/dropkick_source_pose.json --track 0
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys

import bpy
from mathutils import Matrix, Quaternion, Vector

GLTF = "/home/zero/O3DE/Projects/Test/Assets/Characters/Thanos/thanos.gltf"
ROOT = "/home/zero/Public/Project_mocap-killer"

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
parser = argparse.ArgumentParser()
parser.add_argument("--pose", default=f"{ROOT}/out/dropkick_pose.json")
parser.add_argument("--track", type=int, default=0)
parser.add_argument("--blend", default=f"{ROOT}/out/thanos_dropkick.blend")
parser.add_argument("--fbx", default=f"{ROOT}/out/thanos_dropkick.fbx")
parser.add_argument("--report", default=f"{ROOT}/out/build_report.json")
parser.add_argument("--smooth", type=float, default=0.5)
parser.add_argument("--ground-percentile", type=float, default=15.0)
parser.add_argument("--materials-only", action="store_true",
                    help="import, relink base colours, print, exit before any save/export")
args = parser.parse_args(argv)

report: dict = {"stages": {}, "warnings": []}


def log(stage: str, **kv):
    report["stages"].setdefault(stage, {}).update(kv)


# ------------------------------------------------------------------ 1. import
#
# S6 lives here. The glTF declares a baseColorTexture for all 17 slots and all 17
# arrive with the image present, but Boots and Pants reach Base Color through a
# "Mix Vertex Color" node the FBX exporter does not traverse, so those two slots
# exported no albedo and O3DE compiled them textureless. The relink and its 17-slot
# assert live in tools/basecolor_relink.py, shared with tools/retarget_take.py,
# which is the script that writes the delivered asset.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from basecolor_relink import GLTF_BASECOLOR, basecolor_src, relink as _relink  # noqa: E402

for obj in list(bpy.data.objects):
    bpy.data.objects.remove(obj, do_unlink=True)
bpy.ops.import_scene.gltf(filepath=GLTF)
meshes = [o for o in bpy.data.objects if o.type == "MESH"]
if not meshes:
    raise SystemExit("import produced no meshes")
bpy.context.view_layer.update()
print(f"BASECOLOR after import: {json.dumps({m.name: basecolor_src(m) for m in bpy.data.materials}, indent=1)}",
      flush=True)
log("basecolor", **_relink("after import"))
if args.materials_only:
    print(f"MATERIALS_ONLY_OK {len(GLTF_BASECOLOR)} slots linked; nothing saved, nothing exported", flush=True)
    raise SystemExit(0)

clouds: dict[str, list[Vector]] = {}
for obj in meshes:
    mw = obj.matrix_world
    clouds[obj.name] = [mw @ v.co for v in obj.data.vertices]


def bbox(name: str):
    pts = clouds[name]
    return (Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts))),
            Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts))))


all_pts = [p for pts in clouds.values() for p in pts]
mins = Vector((min(p.x for p in all_pts), min(p.y for p in all_pts), min(p.z for p in all_pts)))
maxs = Vector((max(p.x for p in all_pts), max(p.y for p in all_pts), max(p.z for p in all_pts)))
H = maxs.z - mins.z
log("import", meshes=len(meshes), height=round(H, 4),
    bounds_min=[round(v, 4) for v in mins], bounds_max=[round(v, 4) for v in maxs])

# ------------------------------------------------------------------ 2. skeleton
body_lo, body_hi = bbox("Body_baked")
pants_lo, pants_hi = bbox("Pants_baked")
gauntlet_lo, gauntlet_hi = bbox("Object_18.002_baked")

# Torso profile from the body mesh: shoulders are the widest slice above mid-torso.
profile = []
for step in range(40):
    z = body_lo.z + (body_hi.z - body_lo.z) * step / 39.0
    xs = [p.x for p in clouds["Body_baked"] if abs(p.z - z) <= 0.02 * H]
    if xs:
        profile.append((z, max(abs(min(xs)), abs(max(xs)))))
upper = [(z, w) for z, w in profile if z > body_lo.z + 0.55 * (body_hi.z - body_lo.z)]
shoulder_z, shoulder_w = max(upper, key=lambda pair: pair[1])
shoulder_x = shoulder_w * 0.55
hips_z = pants_lo.z + 0.62 * (pants_hi.z - pants_lo.z)
hip_x = 0.30 * (pants_hi.x - pants_lo.x)
knee_z = 0.30 * H
ankle_z = 0.085 * H
chest_z = shoulder_z - 0.02 * H
neck_z = shoulder_z + 0.055 * H
top_z = body_hi.z


def boot_side(lo: Vector, hi: Vector):
    return Vector(((lo.x + hi.x) / 2, (lo.y + hi.y) / 2, ankle_z)), \
           Vector(((lo.x + hi.x) / 2, lo.y + 0.15 * (hi.y - lo.y), 0.02 * H))


bl_lo, bl_hi = bbox("Boot_L_baked")
br_lo, br_hi = bbox("Boot_R_baked")
foot_l, toe_l = boot_side(bl_lo, bl_hi) if (bl_lo.x + bl_hi.x) > 0 else boot_side(br_lo, br_hi)
foot_r, toe_r = boot_side(br_lo, br_hi) if (bl_lo.x + bl_hi.x) > 0 else boot_side(bl_lo, bl_hi)

# Arms: the asset's "Arm_*" meshes sit high and forward; the gauntlet mesh is the
# left forearm+hand. Anchor the chains to the measured geometry, not the naming.
arm_l_lo, arm_l_hi = bbox("Arm_L_baked")
arm_r_lo, arm_r_hi = bbox("Arm_R_baked")

sh_l = Vector((shoulder_x, -0.02 * H, shoulder_z))
sh_r = Vector((-shoulder_x, -0.02 * H, shoulder_z))
# Wrist sits in the lower third of the forearm+hand geometry (gauntlet on the left).
wrist_l = Vector(((gauntlet_lo.x + gauntlet_hi.x) / 2,
                  (gauntlet_lo.y + gauntlet_hi.y) / 2,
                  gauntlet_lo.z + 0.30 * (gauntlet_hi.z - gauntlet_lo.z)))
wrist_r = Vector(((arm_r_lo.x + arm_r_hi.x) / 2,
                  (arm_r_lo.y + arm_r_hi.y) / 2,
                  arm_r_lo.z + 0.30 * (arm_r_hi.z - arm_r_lo.z)))
elbow_l = Vector((sh_l.x * 1.15, sh_l.y + 0.35 * (wrist_l.y - sh_l.y), sh_l.z - 0.19 * H))
elbow_r = Vector((sh_r.x * 1.15, sh_r.y + 0.35 * (wrist_r.y - sh_r.y), sh_r.z - 0.19 * H))

BONES = [
    ("Hips", Vector((0, 0, hips_z)), Vector((0, 0, hips_z + 0.05 * H)), None, False),
    ("Spine", None, None, "Hips", True),
    ("Spine1", None, None, "Spine", True),
    ("Spine2", None, None, "Spine1", True),
    ("Neck", Vector((0, 0, chest_z + 0.04 * H)), Vector((0, 0, neck_z)), "Spine2", False),
    ("Head", Vector((0, 0, neck_z)), Vector((0, 0, top_z - 0.01 * H)), "Neck", True),
    ("LeftShoulder", Vector((0.01, -0.02 * H, chest_z)), sh_l, "Spine2", False),
    ("LeftArm", sh_l, elbow_l, "LeftShoulder", True),
    ("LeftForeArm", elbow_l, wrist_l, "LeftArm", True),
    ("LeftHand", wrist_l, wrist_l + (wrist_l - elbow_l).normalized() * 0.07 * H, "LeftForeArm", True),
    ("RightShoulder", Vector((-0.01, -0.02 * H, chest_z)), sh_r, "Spine2", False),
    ("RightArm", sh_r, elbow_r, "RightShoulder", True),
    ("RightForeArm", elbow_r, wrist_r, "RightArm", True),
    ("RightHand", wrist_r, wrist_r + (wrist_r - elbow_r).normalized() * 0.07 * H, "RightForeArm", True),
    ("LeftUpLeg", Vector((hip_x, 0, hips_z - 0.01 * H)), Vector((hip_x * 1.12, 0, knee_z)), "Hips", False),
    ("LeftLeg", Vector((hip_x * 1.12, 0, knee_z)), foot_l, "LeftUpLeg", True),
    ("LeftFoot", foot_l, toe_l, "LeftLeg", True),
    ("LeftToeBase", toe_l, toe_l + Vector((0, -0.05 * H, 0)), "LeftFoot", True),
    ("RightUpLeg", Vector((-hip_x, 0, hips_z - 0.01 * H)), Vector((-hip_x * 1.12, 0, knee_z)), "Hips", False),
    ("RightLeg", Vector((-hip_x * 1.12, 0, knee_z)), foot_r, "RightUpLeg", True),
    ("RightFoot", foot_r, toe_r, "RightLeg", True),
    ("RightToeBase", toe_r, toe_r + Vector((0, -0.05 * H, 0)), "RightFoot", True),
]

arm_data = bpy.data.armatures.new("ThanosRig")
rig = bpy.data.objects.new("ThanosRig", arm_data)
bpy.context.scene.collection.objects.link(rig)
bpy.context.view_layer.objects.active = rig
bpy.ops.object.mode_set(mode="EDIT")
eb = arm_data.edit_bones
spine_lo, spine_hi = hips_z + 0.05 * H, chest_z + 0.04 * H
for name, head, tail, parent, connected in BONES:
    bone = eb.new(name)
    if name in ("Spine", "Spine1", "Spine2"):
        idx = {"Spine": 1, "Spine1": 2, "Spine2": 3}[name]
        bone.head = Vector((0, 0, spine_lo + (spine_hi - spine_lo) * (idx - 1) / 3.0))
        bone.tail = Vector((0, 0, spine_lo + (spine_hi - spine_lo) * idx / 3.0))
    else:
        bone.head, bone.tail = head, tail
    if parent:
        bone.parent = eb[parent]
        bone.use_connect = connected
bpy.ops.object.mode_set(mode="OBJECT")

bone_rest = {b.name: (b.head_local.copy(), b.tail_local.copy()) for b in arm_data.bones}
log("skeleton", bones=len(arm_data.bones),
    anchors={name: [round(v, 3) for v in head] for name, head, _, _, _ in BONES if head},
    lengths={n: round((tail - head).length, 3) for n, (head, tail) in bone_rest.items()},
    shoulder_z=round(shoulder_z, 3), shoulder_x=round(shoulder_x, 3),
    hips_z=round(hips_z, 3), hip_x=round(hip_x, 3), knee_z=round(knee_z, 3))

# ------------------------------------------------------------------ 3. skinning
BONE_ALLOW = {
    "Body_baked": ["Hips", "Spine", "Spine1", "Spine2", "Neck", "Head",
                   "LeftShoulder", "RightShoulder",
                   "LeftUpLeg", "LeftLeg", "LeftFoot", "LeftToeBase",
                   "RightUpLeg", "RightLeg", "RightFoot", "RightToeBase"],
    "Pants_baked": ["Hips", "Spine", "LeftUpLeg", "RightUpLeg"],
    "Arm_L_baked": ["LeftShoulder", "LeftArm", "LeftForeArm", "Spine2"],
    "Arm_R_baked": ["RightShoulder", "RightArm", "RightForeArm", "Spine2"],
    "Boot_L_baked": ["LeftUpLeg", "LeftLeg", "LeftFoot", "LeftToeBase"],
    "Boot_R_baked": ["RightUpLeg", "RightLeg", "RightFoot", "RightToeBase"],
}
RIGID_PARTS = [n for n in clouds if n not in BONE_ALLOW]


def seg_dist(point: Vector, head: Vector, tail: Vector) -> float:
    seg = tail - head
    l2 = seg.length_squared
    t = 0.0 if l2 < 1e-9 else max(0.0, min(1.0, (point - head).dot(seg) / l2))
    return (point - (head + seg * t)).length


def attach(obj):
    obj.parent = rig
    obj.matrix_parent_inverse = rig.matrix_world.inverted()
    if not any(m.type == "ARMATURE" for m in obj.modifiers):
        mod = obj.modifiers.new("Armature", "ARMATURE")
        mod.object = rig


skinned = {}
weight_stats = {}
for name, allowed in BONE_ALLOW.items():
    obj = bpy.data.objects[name]
    for vg in list(obj.vertex_groups):
        obj.vertex_groups.remove(vg)
    groups = {bone: obj.vertex_groups.new(name=bone) for bone in allowed}
    local = [rig.matrix_world.inverted() @ (obj.matrix_world @ v.co) for v in obj.data.vertices]
    per_bone: dict[str, list[tuple[int, float]]] = {b: [] for b in allowed}
    blended = 0
    for index, point in enumerate(local):
        ranked = sorted(((seg_dist(point, bone_rest[b][0], bone_rest[b][1]), b) for b in allowed),
                        key=lambda pair: pair[0])[:3]
        nearest = ranked[0][0]
        keep = [(b, 1.0 / ((d + 1e-4) ** 4)) for d, b in ranked
                if d <= max(nearest * 1.8, nearest + 0.02 * H)]
        total = sum(w for _, w in keep) or 1.0
        keep = [(b, w / total) for b, w in keep if w / total >= 0.04]
        if len(keep) > 1:
            blended += 1
        norm = sum(w for _, w in keep) or 1.0
        for bone, weight in keep:
            per_bone[bone].append((index, weight / norm))
    for bone, entries in per_bone.items():
        for index, weight in entries:
            groups[bone].add([index], weight, "REPLACE")
    attach(obj)
    skinned[name] = {"mode": "distance", "bones": len(allowed)}
    weight_stats[name] = {"verts": len(local), "blended_verts": blended,
                          "rigid_verts": len(local) - blended}

for name in RIGID_PARTS:
    obj = bpy.data.objects[name]
    centroid = sum(clouds[name], Vector()) / len(clouds[name])
    bone_name = min(bone_rest, key=lambda b: seg_dist(centroid, *bone_rest[b]))
    for vg in list(obj.vertex_groups):
        obj.vertex_groups.remove(vg)
    obj.vertex_groups.new(name=bone_name).add(range(len(obj.data.vertices)), 1.0, "REPLACE")
    attach(obj)
    skinned[name] = {"mode": "rigid", "bone": bone_name}

log("skinning", detail=skinned, weights=weight_stats)

# ------------------------------------------------------------------ 4. retarget
pose_doc = json.load(open(args.pose, encoding="utf-8"))
frames = []
for frame in pose_doc["frames"]:
    person = next((p for p in frame["people"] if p["track"] == args.track), None)
    if person:
        frames.append((frame["index"], frame["time"], person))
if not frames:
    raise SystemExit(f"track {args.track} not found")
log("pose_track", track=args.track, frames=len(frames), fps=pose_doc["fps"],
    source_frames=pose_doc["frame_count"], extractor=pose_doc.get("extractor"))

NOSE, LSH, RSH, LEL, REL, LWR, RWR = 0, 11, 12, 13, 14, 15, 16
LHIP, RHIP, LKNEE, RKNEE, LANK, RANK, LFOOT, RFOOT = 23, 24, 25, 26, 27, 28, 31, 32
LIDX, RIDX = 19, 20

nose_heights = []
for _, _, person in frames:
    w = person["world"]
    nose_heights.append((w[LANK]["y"] + w[RANK]["y"]) / 2 - w[NOSE]["y"])
nose_heights.sort()
median_nose = nose_heights[len(nose_heights) // 2]
scale = (H * 0.93) / median_nose if median_nose > 1e-3 else 1.0

img_w, img_h = pose_doc["width"], pose_doc["height"]
spans = []
for _, _, person in frames:
    nose = Vector((person["landmarks"][NOSE]["x"] * img_w, person["landmarks"][NOSE]["y"] * img_h))
    ankles = [(person["landmarks"][LANK], person["landmarks"][RANK])]
    ay = (person["landmarks"][LANK]["y"] + person["landmarks"][RANK]["y"]) / 2 * img_h
    spans.append(ay - nose.y)
spans.sort()
px_per_m = (spans[len(spans) // 2] / median_nose) if spans[len(spans) // 2] > 1 else 800.0

hip_px_x = [((f[2]["landmarks"][LHIP]["x"] + f[2]["landmarks"][RHIP]["x"]) / 2) * img_w for f in frames]
hip_px_y = [((f[2]["landmarks"][LHIP]["y"] + f[2]["landmarks"][RHIP]["y"]) / 2) * img_h for f in frames]
rest_px_x = hip_px_x[0]
rest_px_y = sorted(hip_px_y)[int(len(hip_px_y) * 0.6)]


def raw_joints(person):
    """Landmark positions in armature space, root at the hips landmark, no ground fix."""
    w = person["world"]
    hx = ((person["landmarks"][LHIP]["x"] + person["landmarks"][RHIP]["x"]) / 2) * img_w
    hy = ((person["landmarks"][LHIP]["y"] + person["landmarks"][RHIP]["y"]) / 2) * img_h
    # Root translation comes from image space: landmark depth drifts badly when
    # the performer is occluded, while the image position cannot fly away.
    root_z = hips_z + (rest_px_y - hy) / px_per_m
    root_z = min(max(root_z, 0.12 * H), 1.35 * H)
    offset = Vector(((hx - rest_px_x) / px_per_m, 0.0, root_z))
    out = {}
    for key, idx in {"nose": NOSE, "lsh": LSH, "rsh": RSH, "lel": LEL, "rel": REL,
                     "lwr": LWR, "rwr": RWR, "lhip": LHIP, "rhip": RHIP, "lknee": LKNEE,
                     "rknee": RKNEE, "lank": LANK, "rank": RANK, "lfoot": LFOOT,
                     "rfoot": RFOOT, "lidx": LIDX, "ridx": RIDX}.items():
        lm = w[idx]
        out[key] = Vector((lm["x"], lm["z"], -lm["y"])) * scale + offset
    out["_hip_px_y"] = hy
    return out


raw_by_index = {index: raw_joints(person) for index, _, person in frames}

# Dropout filter: monocular depth occasionally explodes on occlusion. A jump of
# more than 60 cm between 20 ms frames is not human motion, so hold the previous
# pose instead of letting the root fly.
filtered: dict[int, dict] = {}
previous_row = None
dropped = 0
for index in sorted(raw_by_index):
    row = raw_by_index[index]
    if not all(math.isfinite(value.z) for key, value in row.items() if not key.startswith("_")):
        dropped += 1
        continue
    if previous_row is not None:
        jump = max((row[key] - previous_row[key]).length
                   for key in ("lhip", "rhip", "lsh", "rsh", "nose"))
        if jump > 0.6:
            dropped += 1
            continue
    filtered[index] = row
    previous_row = row
raw_by_index = filtered
report["stages"].setdefault("filter", {}).update(dropped_outliers=dropped, kept=len(raw_by_index))

# Ground contact: shift the whole clip so the lowest ankle sits at rest ankle height.
lowest = sorted(min(r["lank"].z, r["rank"].z) for r in raw_by_index.values())
cut = lowest[max(0, min(len(lowest) - 1, int(len(lowest) * args.ground_percentile / 100.0)))]
ground_shift = (ankle_z - cut) + (hips_z - 0.5 * H)

# Bake every source frame. Tracking dropouts hold the last valid pose instead of
# leaving a gap, so the exported action has a key on every frame.
first_available = raw_by_index[sorted(raw_by_index)[0]] if raw_by_index else None
alpha = max(0.05, min(1.0, args.smooth))
sequence = []
previous = None
held = 0
for index in range(pose_doc["frame_count"]):
    source = raw_by_index.get(index)
    if source is None:
        held += 1
        source = previous if previous is not None else first_available
        if source is None:
            continue
    joints = {}
    for key, value in source.items():
        joints[key] = value if key.startswith("_") else Vector((value.x, value.y, value.z + ground_shift))
    if previous is not None:
        for key, value in joints.items():
            if not key.startswith("_") and key in previous:
                joints[key] = previous[key].lerp(value, alpha)
    previous = joints
    sequence.append((index, joints))

# Left/right guard: the tracker can swap identity, which mirrors the hip axis
# and twists the whole body 180 deg in one frame. Detect a flipped pelvis
# lateral axis and swap the side-suffixed joints back.
SWAP_PAIRS = [("lhip", "rhip"), ("lknee", "rknee"), ("lank", "rank"),
              ("lfoot", "rfoot"), ("lidx", "ridx"),
              ("lsh", "rsh"), ("lel", "rel"), ("lwr", "rwr")]
previous_lateral = None
side_swaps = 0
for _, joints in sequence:
    lateral = joints["lhip"] - joints["rhip"]
    if previous_lateral is not None and lateral.dot(previous_lateral) < 0.0:
        for left, right in SWAP_PAIRS:
            joints[left], joints[right] = joints[right], joints[left]
        side_swaps += 1
        lateral = joints["lhip"] - joints["rhip"]
    previous_lateral = lateral
report["stages"].setdefault("sequence", {}).update(side_swaps_corrected=side_swaps)

# Limb continuity guard: when a limb direction flips more than 50 deg in one
# frame (occlusion or a swapped identity) re-aim it at the previous direction at
# the current length. Without this the leg/arm snaps through the body.
LIMBS = [("lhip", "lknee"), ("lknee", "lank"), ("rhip", "rknee"), ("rknee", "rank"),
         ("lank", "lfoot"), ("rank", "rfoot"),
         ("lsh", "lel"), ("lel", "lwr"), ("rsh", "rel"), ("rel", "rwr")]
DIR_ALPHA = 0.6  # weight on the filtered (previous) direction
filtered_dir: dict[tuple[str, str], Vector] = {}
flipped = 0
for _, joints in sequence:
    for base, tip in LIMBS:
        vec = joints[tip] - joints[base]
        if vec.length < 1e-4:
            continue
        unit = vec.normalized()
        previous = filtered_dir.get((base, tip))
        if previous is None:
            blended = unit
        else:
            blended = previous * DIR_ALPHA + unit * (1.0 - DIR_ALPHA)
            if blended.length < 0.25:
                # Near reversal: keep the previous heading instead of spinning.
                blended = previous.copy()
                flipped += 1
        blended.normalize()
        filtered_dir[(base, tip)] = blended
        joints[tip] = joints[base] + blended * vec.length
snapped = flipped

report["stages"].setdefault("sequence", {}).update(
    total_frames=pose_doc["frame_count"], tracked=len(frames), held=held,
    limb_flips_corrected=snapped)

log("retarget", performer_height_m=round(median_nose / 0.93, 3), scale=round(scale, 4),
    px_per_m=round(px_per_m, 2), ground_shift=round(ground_shift, 3),
    hip_travel_m=round((max(hip_px_x) - min(hip_px_x)) / px_per_m, 2),
    height_travel_m=round((max(hip_px_y) - min(hip_px_y)) / px_per_m, 2),
    lowest_ankle_before=round(cut, 3))

# ------------------------------------------------------------------ 5. animation
scene = bpy.context.scene
scene.render.fps = int(round(pose_doc["fps"]))
scene.render.fps_base = 1.0
rig.animation_data_create()
action = bpy.data.actions.new("ThanosDropkick")
rig.animation_data.action = action
for pbone in rig.pose.bones:
    pbone.rotation_mode = "QUATERNION"

bpy.context.view_layer.objects.active = rig
bpy.ops.object.mode_set(mode="POSE")
pose = rig.pose.bones


def basis(direction: Vector, roll_ref: Vector) -> Matrix:
    y = direction.normalized()
    z = roll_ref - y * roll_ref.dot(y)
    if z.length < 1e-5:
        z = Vector((0, 0, 1)) - y * y.z
        if z.length < 1e-5:
            z = Vector((1, 0, 0)) - y * y.x
    z.normalize()
    x = y.cross(z)
    x.normalize()
    return Matrix(((x.x, y.x, z.x, 0.0),
                   (x.y, y.y, z.y, 0.0),
                   (x.z, y.z, z.z, 0.0),
                   (0.0, 0.0, 0.0, 1.0)))


previous_rotation: dict[str, Quaternion] = {}


def set_bone(name: str, head: Vector, direction: Vector, roll_ref: Vector, frame_no: int):
    """Aim a bone along `direction`, keeping its twist continuous over time.

    `basis()` is ambiguous when the roll reference is parallel to the bone, and
    the fallback then flips 180 deg between frames. Pick whichever of the two
    valid twists is closer to the previous frame.
    """
    if direction.length < 1e-5:
        return
    m = basis(direction, roll_ref)
    y = m.col[1].to_3d().normalized()
    z = m.col[2].to_3d()
    q = m.to_quaternion()
    previous = previous_rotation.get(name)
    if previous is not None and abs(q.dot(previous)) < 0.7:
        # Ambiguous roll: try the 180-deg alternative and keep the closer twist.
        alt_z = -z
        alt_x = y.cross(alt_z)
        alt = Matrix(((alt_x.x, y.x, alt_z.x, 0.0),
                      (alt_x.y, y.y, alt_z.y, 0.0),
                      (alt_x.z, y.z, alt_z.z, 0.0),
                      (0.0, 0.0, 0.0, 1.0)))
        alt_q = alt.to_quaternion()
        if abs(alt_q.dot(previous)) > abs(q.dot(previous)):
            m, q = alt, alt_q
    previous_rotation[name] = q
    m.translation = head
    pose[name].matrix = m
    bpy.context.view_layer.update()
    pose[name].keyframe_insert("rotation_quaternion", frame=frame_no)


DRIVER = {
    "LeftArm": ("lsh", "lel"), "LeftForeArm": ("lel", "lwr"), "LeftHand": ("lwr", "lidx"),
    "RightArm": ("rsh", "rel"), "RightForeArm": ("rel", "rwr"), "RightHand": ("rwr", "ridx"),
    "LeftUpLeg": ("lhip", "lknee"), "LeftLeg": ("lknee", "lank"), "LeftFoot": ("lank", "lfoot"),
    "RightUpLeg": ("rhip", "rknee"), "RightLeg": ("rknee", "rank"), "RightFoot": ("rank", "rfoot"),
}

animated = []
previous_forward = None
filtered_up = None
for frame_index, j in sequence:
    frame_no = frame_index + 1
    hips_c = (j["lhip"] + j["rhip"]) / 2
    chest_c = (j["lsh"] + j["rsh"]) / 2
    up = chest_c - hips_c
    if up.length < 1e-4:
        up = Vector((0, 0, 1))
    # Low-pass the torso axis: a single frame where the chest landmark drops
    # below the hips would otherwise invert the whole spine for 20 ms.
    if filtered_up is None:
        filtered_up = up.normalized()
    else:
        blended = filtered_up * 0.65 + up.normalized() * 0.35
        filtered_up = filtered_up.copy() if blended.length < 0.3 else blended.normalized()
    up = filtered_up * up.length + Vector((0, 0, 1e-9))
    left = j["lhip"] - j["rhip"]
    left -= up.normalized() * left.dot(up.normalized())
    if left.length < 1e-4:
        left = Vector((1, 0, 0))
    forward = left.normalized().cross(up.normalized())
    # A roll hint that flips 180 deg in one frame twists every bone; keep the
    # previous hint when the cross product inverts (degenerate landmark frame).
    if previous_forward is not None and forward.dot(previous_forward) < 0.0:
        forward = previous_forward.copy()
    previous_forward = forward

    set_bone("Hips", hips_c, up, forward, frame_no)
    pose["Hips"].keyframe_insert("location", frame=frame_no)
    for name in ("Spine", "Spine1", "Spine2"):
        set_bone(name, pose[name].head, up, forward, frame_no)
    chest_head = pose["Spine2"].tail
    # The neck stays on the spine axis; only the head leans toward the face landmark.
    # Letting the neck aim at the nose buries the head in the shoulders when the
    # monocular depth estimate puts the nose low.
    set_bone("Neck", chest_head, up, forward, frame_no)
    nose_dir = j["nose"] - pose["Neck"].tail
    head_dir = up.normalized().lerp(nose_dir.normalized(), 0.55) if nose_dir.length > 1e-4 else up
    set_bone("Head", pose["Neck"].tail, head_dir, forward, frame_no)
    set_bone("LeftShoulder", chest_head, j["lsh"] - chest_head, up, frame_no)
    set_bone("RightShoulder", chest_head, j["rsh"] - chest_head, up, frame_no)
    for name, (hkey, tkey) in DRIVER.items():
        # Feet are near-horizontal, so a body-relative roll reference degenerates;
        # world up keeps their roll stable from frame to frame.
        roll = Vector((0.0, 0.0, 1.0)) if name.endswith("Foot") else forward
        set_bone(name, j[hkey], j[tkey] - j[hkey], roll, frame_no)
    for name in ("LeftToeBase", "RightToeBase"):
        parent = pose[name].parent.name
        set_bone(name, pose[parent].tail, bone_rest[name][1] - bone_rest[name][0],
                 Vector((0.0, 0.0, 1.0)), frame_no)
    animated.append(frame_no)

bpy.ops.object.mode_set(mode="OBJECT")

# ---- quaternion hemisphere pass: keep consecutive keys on the short arc ----
previous_quat: dict[str, Quaternion] = {}
for frame_no in sorted(animated):
    scene.frame_set(frame_no)
    for pbone in pose:
        quat = pbone.rotation_quaternion.copy()
        prev = previous_quat.get(pbone.name)
        if prev is not None and quat.dot(prev) < 0.0:
            quat = Quaternion((-quat.w, -quat.x, -quat.y, -quat.z))
            pbone.rotation_quaternion = quat
            pbone.keyframe_insert("rotation_quaternion", frame=frame_no)
        previous_quat[pbone.name] = quat

# ---- ground contact pass: translate the root so the lowest foot touches z=0 ----
dep = bpy.context.evaluated_depsgraph_get()
foot_bones = ("LeftToeBase", "RightToeBase", "LeftFoot", "RightFoot")
lowest_per_frame = []
for frame_no in animated:
    scene.frame_set(frame_no)
    dep.update()
    lowest_per_frame.append(min((rig.matrix_world @ pose[b].tail).z for b in foot_bones))
ordered = sorted(lowest_per_frame)
cut = ordered[max(0, min(len(ordered) - 1, int(len(ordered) * args.ground_percentile / 100.0)))]
ground_shift = -cut
for frame_no in animated:
    scene.frame_set(frame_no)
    dep.update()
    # Shift in armature space, not bone-local space (the Hips bone points +Z).
    matrix = pose["Hips"].matrix.copy()
    matrix.translation.z += ground_shift
    pose["Hips"].matrix = matrix
    bpy.context.view_layer.update()
    pose["Hips"].keyframe_insert("location", frame=frame_no)
    pose["Hips"].keyframe_insert("rotation_quaternion", frame=frame_no)

after = []
for frame_no in animated:
    scene.frame_set(frame_no)
    dep.update()
    after.append(min((rig.matrix_world @ pose[b].tail).z for b in foot_bones))
log("ground", applied_shift=round(ground_shift, 3), min_before=round(min(lowest_per_frame), 3),
    max_before=round(max(lowest_per_frame), 3), min_after=round(min(after), 3),
    max_after=round(max(after), 3), sample_frames=len(after))


def all_fcurves(act):
    curves = []
    legacy = getattr(act, "fcurves", None)
    if legacy is not None:
        curves.extend(legacy)
    for layer in getattr(act, "layers", []):
        for strip in layer.strips:
            for slot in getattr(act, "slots", []):
                if hasattr(strip, "channelbag"):
                    cbag = strip.channelbag(slot)
                    if cbag is not None:
                        curves.extend(cbag.fcurves)
    return curves


fcurves = all_fcurves(action)
keyed = {pb.name: sum(1 for fc in fcurves if f'pose.bones["{pb.name}"]' in fc.data_path)
         for pb in pose}
missing = [n for n, c in keyed.items() if c == 0]
if missing:
    report["warnings"].append(f"bones without fcurves: {missing}")

scene.frame_start, scene.frame_end = min(animated), max(animated)
log("animation", action=action.name, frames=len(animated), fps=scene.render.fps,
    frame_start=scene.frame_start, frame_end=scene.frame_end, fcurves=len(fcurves),
    bones=len(pose), bones_with_curves=sum(1 for c in keyed.values() if c),
    duration_s=round((scene.frame_end - scene.frame_start + 1) / scene.render.fps, 2))

# ------------------------------------------------------------------ 6. output
log("basecolor_before_save", **_relink("before save"))
os.makedirs(os.path.dirname(args.blend), exist_ok=True)
bpy.ops.wm.save_as_mainfile(filepath=args.blend)
log("blend", path=args.blend, bytes=os.path.getsize(args.blend))
bpy.ops.object.select_all(action="SELECT")
try:
    bpy.ops.export_scene.fbx(
        filepath=args.fbx, use_selection=True, apply_scale_options="FBX_SCALE_NONE",
        bake_anim=True, bake_anim_use_all_bones=True, bake_anim_use_nla_strips=False,
        # Blender's default here is True, which writes one take per action in the
        # file -- including the BVH import leftovers `flowhmr_dropkick|...` (163
        # frames) that sit next to the built action. O3DE then took the first
        # stack and played the pre-rig BVH motion instead of ThanosDropkick.
        bake_anim_use_all_actions=False,
        bake_anim_force_startend_keying=True, add_leaf_bones=False, mesh_smooth_type="FACE",
        path_mode="COPY", embed_textures=True, object_types={"ARMATURE", "MESH"})
    log("fbx", path=args.fbx, bytes=os.path.getsize(args.fbx))
except Exception as exc:  # noqa: BLE001
    report["warnings"].append(f"fbx export failed: {exc}")

with open(args.report, "w", encoding="utf-8") as handle:
    json.dump(report, handle, indent=2)
print("BUILD_OK")
