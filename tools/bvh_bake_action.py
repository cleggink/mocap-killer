"""Bake the transferred motion the way Blender's Bake Action is meant to be used.

    blender -b --factory-startup --python tools/bvh_bake_action.py -- \
        [--bvh PATH] [--out out/mocap52/fbx_bake] [--align import|character]

Why this file exists. `bvh_rebake_aligned.py` computes each bone's world rotation and writes
the local channel for it straight onto the rig with `keyframe_insert`. That skips every rule
Blender's Bake Action exists to enforce, and it has a real failure mode:

  * the quaternions it writes have **no sign continuity**. `to_quaternion()` may return q on
    one frame and -q on the next, which is the same orientation but a different point in
    component space. F-curves interpolate the four components independently, so between two
    such keys the curve passes through a near-zero quaternion that evaluates as a wild spin.
    At the keyed frames everything looks right -- which is exactly why stills and a
    per-frame audit pass while playback flips.
  * nothing is baked through constrains, so `visual_keying` and `clear_constraints` never
    apply, and any future constraint added to the rig would be silently ignored.

So the motion is applied here as **constraints from an identical driver armature**, and the
keys are produced by `bpy.ops.nla.bake(visual_keying=True, clear_constraints=True)`, then
made quaternion-continuous, then verified against the transfer.

The transfer itself is unchanged (`mocap52.transfer`): the bone direction, twist and root
travel come from the same validated model. What changes is how those poses become keys.

`--roll180` rolls rest bones by 180 deg about their own axis (Blender's `roll`, so the head,
the tail and the bone direction are untouched) *before* the constraint bake, and
`--roll180-skip a,b,c` leaves named bones alone. The driver is then keyed against the rolled
rest, so the constrained rig lands on the same world poses as before: the skeleton is
identical and the skin, bound in rest space, twists 180 deg about each rolled bone. The
per-bone choice is measured (`roll180` and `skin` in report.json), not assumed.

`--anatomy` replaces that discrete flip with the continuous correction it was approximating.
It solves one constant roll per bone from `anatomy.py` -- source reference from the BVH joints,
mesh feature from the character's rest -- prints the per-bone table with its fit residual, and
applies it as `W -> W . Ry(rho)`, which is the same skin twist without the quantisation. The
`--solve-only` variant stops after the table and writes `anatomy.json`, so the numbers can be
read before any blend is produced. `--anatomy-raw` applies the solved value for *every* bone,
including the ones the table marks unresolved, instead of falling back to the approved 180 deg
map: it is the whole column, for inspection.
"""

import json
import math
import os
import sys

import bpy
import numpy as np
from mathutils import Matrix, Vector

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import anatomy                                                     # noqa: E402
import build_mocap52 as B                                          # noqa: E402
import mocap52                                                     # noqa: E402
from seam_strain import strain_roll                          # noqa: E402

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []


def opt(flag, default):
    return argv[argv.index(flag) + 1] if flag in argv else default


BVH = opt("--bvh", B.BVH)
OUT = opt("--out", "out/mocap52/fbx_bake")
ALIGN = opt("--align", "import")
ROLL180 = "--roll180" in argv
ROLL_SKIP = {v for v in opt("--roll180-skip", "").split(",") if v}
ANATOMY = "--anatomy" in argv
SOLVE_ONLY = "--solve-only" in argv
RAW = "--anatomy-raw" in argv
STRAIN = "--strain-shoulders" in argv
STRAIN_DIAG = opt("--strain-diag", "")
SET_ROLL = opt("--set-roll", "")
ROLL = float(opt("--roll", "1.0"))          # 1 = carry the source's twist, 0 = swing only
ROLL_BASE = "--roll-relative" in argv       # subtract each bone's constant rest twist
FLIP_Z = "--flip-z" in argv                  # also turn the bake over 180 deg about X
BLEND = os.path.join(OUT, "block_character_baked_action.blend")
FBX = os.path.join(OUT, "block_character_baked_action.fbx")
STILLS = [1, 30, 60, 90, 104]
FINGERS = {"LeftHand": ("LeftHandIndex1", "LeftHandMiddle1", "LeftHandRing1",
                        "LeftHandPinky1", "LeftHandThumb1"),
           "RightHand": ("RightHandIndex1", "RightHandMiddle1", "RightHandRing1",
                         "RightHandPinky1", "RightHandThumb1")}


def iter_fcurves(action):
    """F-curves of an action, for both the legacy and the layered (4.4+) layout."""
    if getattr(action, "fcurves", None):
        for fc in action.fcurves:
            yield fc
    for layer in getattr(action, "layers", []):
        for strip in layer.strips:
            for bag in getattr(strip, "channelbags", []):
                for fc in bag.fcurves:
                    yield fc


def make_quaternions_continuous(action):
    """Flipping q -> -q is the same pose but a different point in component space.

    Two keys that straddle such a flip interpolate through a degenerate quaternion, which
    reads as a spin between two frames that both look correct on their own. Walk each bone's
    four channels in frame order and negate every key whose quaternion has a negative dot
    product with the previous one. Returns the number of keys changed.
    """
    by_bone = {}
    for fc in iter_fcurves(action):
        if fc.data_path.endswith("rotation_quaternion"):
            by_bone.setdefault(fc.data_path, {})[fc.array_index] = fc
    flipped = 0
    for path, channels in by_bone.items():
        if len(channels) != 4:
            continue
        keys = sorted({round(kp.co[0]) for kp in channels[0].keyframe_points})
        prev = None
        for frame in keys:
            quat = np.array([channels[i].evaluate(frame) for i in range(4)])
            if prev is not None and float(quat @ prev) < 0.0:
                for i in range(4):
                    fc = channels[i]
                    for kp in fc.keyframe_points:
                        if round(kp.co[0]) == frame:
                            kp.co[1] = -kp.co[1]
                            kp.co_ui[1] = -kp.co_ui[1]
                quat = -quat
                flipped += 1
            prev = quat
    for fc in iter_fcurves(action):
        for kp in fc.keyframe_points:
            kp.interpolation = "LINEAR"
    return flipped


def count_quaternion_flips(action):
    """How many consecutive key pairs still disagree in sign, and the worst jump."""
    by_bone = {}
    for fc in iter_fcurves(action):
        if fc.data_path.endswith("rotation_quaternion"):
            by_bone.setdefault(fc.data_path, {})[fc.array_index] = fc
    bad, worst = 0, 0.0
    for path, channels in by_bone.items():
        if len(channels) != 4:
            continue
        frames = sorted({round(kp.co[0]) for kp in channels[0].keyframe_points})
        prev = None
        for frame in frames:
            quat = np.array([channels[i].evaluate(frame) for i in range(4)])
            if prev is not None:
                dot = float(quat @ prev)
                if dot < 0.0:
                    bad += 1
                    worst = max(worst, 180.0)
                else:
                    worst = max(worst, math.degrees(2.0 * math.acos(min(1.0, dot))))
            prev = quat
    return bad, worst


# --- 1) source, rig, transfer ---------------------------------------------------------
B.clean_scene()
scene = bpy.context.scene
scene.render.fps, scene.render.fps_base = 30, 1.0

take = mocap52.read_bvh(BVH)
arm, mesh = B.load_rig(B.CATALOG)
mesh.hide_render = False
mesh.hide_viewport = False
rig = B.rig_arrays(arm)

result = mocap52.transfer(take, rig, roll=ROLL, verbose=True, twist_base=ROLL_BASE)
result["bvh"] = BVH
frames = int(result["frames"])
# kept as a number: the verification scene at the end removes the objects it was read from
mesh_verts = len(mesh.data.vertices)
print("TRANSFER done: %d frames, %d joints" % (frames, len(rig["names"])), flush=True)

# --- 1a) one constant roll per bone, solved from the anatomy and the mesh --------------
# The transfer carries the performer's twist about a single world axis; the rig's bind roll is
# its own. The difference is one angle per bone, so measure it instead of sampling 0/180: the
# source reference comes from the BVH's joints, the rig's feature from the mesh's rest.
anatomy_rows, rho_by_bone, anatomy_skin, strain_report = {}, {}, None, {}
policy = {}                        # filled by the anatomy block; empty means "bind roll kept"
if ANATOMY:
    if ROLL180:
        raise SystemExit("--anatomy and --roll180 are alternatives; pass one")
    to_arm = arm.matrix_world.inverted() @ mesh.matrix_world
    co = np.array([(to_arm @ v.co)[:] for v in mesh.data.vertices])
    gname = {g.index: g.name for g in mesh.vertex_groups}
    regions = {}
    for i, v in enumerate(mesh.data.vertices):
        for ge in v.groups:
            if ge.weight >= 0.5:
                regions.setdefault(gname.get(ge.group), []).append((i, ge.weight))
    features = anatomy.mesh_features(co, regions, rig)
    _r, _h, _t = mocap52.fk(take)
    _, src_head_w, _ = mocap52.to_world(_r, _h, _t)
    src_lm = anatomy.landmarks(take["names"], src_head_w, anatomy.SOURCE_ROLE)
    rig_lm = anatomy.landmarks_rig(rig, anatomy.RIG_ROLE)
    print("\nANATOMY  one constant roll per bone: source reference from the BVH joints, mesh "
          "feature from the character's rest (%d bones carry a mesh feature)"
          % len(features), flush=True)
    print("  %-18s %-5s %9s %6s %7s %11s %7s %7s"
          % ("bone", "mode", "rho deg", "rms", "max", "frames", "fold", "rem"),
          flush=True)
    anatomy_rows = anatomy.solve_rig(rig["names"], rig["head"], rig["rot"], result["rot"],
                                     src_lm, rig_lm, features)
    # What gets applied is not the raw solve for every bone, and the table is why. A mesh
    # feature is only a *definitional* anatomical direction where it is the thing the
    # reference names: a palm normal, the chest plate. A limb segment's bulge is not the
    # elbow/knee flexion plane, so the hinge fit is rigid (rms 0.00) yet lands tens of degrees
    # away from the flip the eye already approved -- a well-conditioned wrong answer. So the
    # definitional references are applied; every other bone keeps the map the visual review
    # established (arms and legs at 180 deg, the rest at 0), and the unresolved ones are named.
    FOLD180 = {"DEF-upper_arm.L", "DEF-upper_arm.R", "DEF-forearm.L", "DEF-forearm.R",
               "DEF-thigh.L", "DEF-thigh.R", "DEF-shin.L", "DEF-shin.R",
               "DEF-foot.L", "DEF-foot.R", "DEF-toe.L", "DEF-toe.R"}
    TRUNK = {"DEF-hips", "DEF-spine.001", "DEF-spine.002", "DEF-spine.003",
             "DEF-neck", "DEF-head"}
    rho_by_bone, policy = {}, {}
    for name in rig["names"]:
        row = anatomy_rows[name]
        if RAW:
            # the whole solved column, every bone, nothing held back
            rho_by_bone[name], policy[name] = row["rho_deg"], "raw-solve (" + row["mode"] + ")"
        elif row["mode"] == "palm":
            rho_by_bone[name], policy[name] = row["rho_deg"], "palm-normal"
        elif row["mode"] == "body" and name in TRUNK:
            rho_by_bone[name], policy[name] = row["rho_deg"], "trunk-facing"
        elif name in FOLD180:
            rho_by_bone[name], policy[name] = 180.0, "fold180 (visually approved)"
        else:
            rho_by_bone[name], policy[name] = 0.0, "unresolved"
    print("\nAPPLIED  %s" % ("the raw solved column, every bone" if RAW else
                              "the definitional references from the table, the approved 180 "
                              "deg map for the limb bones, 0 elsewhere"), flush=True)
    for name in rig["names"]:
        if abs(rho_by_bone[name]) > 1e-9:
            print("  %-18s %+8.2f deg   %s" % (name, rho_by_bone[name], policy[name]),
                  flush=True)
    unresolved = [n for n in rig["names"] if policy[n] == "unresolved"]
    print("  left at 0 as unresolved: %d bones (%s)"
          % (len(unresolved), ", ".join(unresolved[:8])), flush=True)
    if STRAIN_DIAG:
        for name in [v for v in STRAIN_DIAG.split(",") if v]:
            nb = None
            for a, b in (("forearm", "upper_arm"), ("shin", "thigh"), ("hand", "forearm")):
                if a in name:
                    nb = name.replace(a, b)
            rho, info = strain_roll(mesh, arm, rig, result, name, neighbour=nb, curve=True)
            print("STRAIN DIAG %-18s rho %+7.2f deg  %s" % (name, rho, info), flush=True)
        sys.stdout.flush()
        sys.stderr.flush()
        os._exit(0)
    if STRAIN:
        # A joint cap has no facing to measure, so its angle is solved from the surface it sits
        # in instead: the roll that minimises blend strain across its own band. This replaces
        # whatever the anatomy table produced for those bones.
        print("\nSTRAIN  the roll that keeps a joint cap attached to the surface around it",
              flush=True)
        for name in ("DEF-shoulder.L", "DEF-shoulder.R"):
            rho, info = strain_roll(mesh, arm, rig, result, name)
            strain_report[name] = info
            print("  %-18s rho %+7.2f deg  band %d verts / %d edges  strain %.2f%% at the "
                  "minimum, %.2f%% at 0, %.2f%% at +110, %.2f%% at -110  (min +-20 deg: "
                  "%.2f / %.2f)"
                  % (name, rho, info.get("band_verts", 0), info.get("edges", 0),
                     info.get("strain_pct_at_min", 0.0), info.get("strain_pct_at_zero", 0.0),
                     info.get("strain_pct_at_plus110", 0.0),
                     info.get("strain_pct_at_minus110", 0.0),
                     info.get("strain_pct_at_min_plus20", 0.0),
                     info.get("strain_pct_at_min_minus20", 0.0)), flush=True)
            rho_by_bone[name] = rho
            policy[name] = "strain-minimised"
    if SET_ROLL:
        for pair in SET_ROLL.split(","):
            if "=" not in pair:
                continue
            k, v = pair.split("=", 1)
            rho_by_bone[k.strip()] = float(v)
            policy[k.strip()] = "set on the command line"
        print("SET-ROLL " + ", ".join("%s %+.2f" % (k.strip(), float(v))
                                      for k, v in (p.split("=", 1) for p in SET_ROLL.split(",")
                                                   if "=" in p)), flush=True)
    applied = anatomy.apply_rolls(result["rot"], rig["names"], rho_by_bone)
    # Ry(rho) fixes the bone's own Y, so W . Ry(rho) must leave W's Y column bit-for-bit:
    # measure that with the cross product (which is exactly zero there) rather than with
    # arccos, which turns a 1e-9 normalisation error into 0.01 deg and reports a rotation
    # that is not happening.
    worst_axis = 0.0
    for j in range(len(rig["names"])):
        before = np.einsum("tij,j->ti", result["rot"][:, j], anatomy.AXIS)
        after = np.einsum("tij,j->ti", applied[:, j], anatomy.AXIS)
        worst_axis = max(worst_axis, float(np.linalg.norm(np.cross(before, after), axis=1).max()))
    orth_in = float(np.abs(np.einsum("tbij,tbkj->tbik", result["rot"], result["rot"])
                           - np.eye(3)).max())
    orth_out = float(np.abs(np.einsum("tbij,tbkj->tbik", applied, applied)
                            - np.eye(3)).max())
    result["rot"] = applied
    print("ANATOMY applied: every world rotation turned by rho about its own bone axis; bone "
          "directions moved %.2e (sin of the angle, worst), matrix orthonormality %.1e in / "
          "%.1e out" % (worst_axis, orth_in, orth_out), flush=True)
    if worst_axis > 1e-6:
        raise SystemExit("the solved rolls changed a bone direction; they must not")
    if SOLVE_ONLY:
        os.makedirs(OUT, exist_ok=True)
        with open(os.path.join(OUT, "anatomy.json"), "w") as fh:
            json.dump(dict(frames=frames,
                           floors=dict(feature=anatomy.FEATURE_FLOOR, thin=anatomy.THIN_FLOOR,
                                       support=anatomy.SUPPORT_FLOOR,
                                       coverage=anatomy.COVERAGE_FLOOR),
                           bones=anatomy_rows), fh, indent=1)
        print("SOLVE ONLY: %s written, nothing baked"
              % os.path.join(OUT, "anatomy.json"), flush=True)
        sys.stdout.flush()
        sys.stderr.flush()
        os._exit(0)                         # skip the bake; the table is the deliverable

# --- 1b) optional: roll every rest bone 180 deg about its own axis ---------------------
# `bone.roll` is the rotation about the bone's own Y axis (head -> tail), so adding pi keeps
# the head, the tail and the bone's pointing direction exactly where they were and only
# turns the bone's local frame. The transfer above ran on the unrolled rest, so the world
# poses it produced are the validated ones; the rest is flipped afterwards, the driver is
# re-keyed against the flipped rest, and the constraint bake therefore reproduces those same
# world poses on a rig whose bind is rolled. Bone lines unchanged, skin twisted 180 deg.
rest_before = [b.matrix_local.copy() for b in arm.data.bones]
heads_before = [b.head_local.copy() for b in arm.data.bones]
tails_before = [b.tail_local.copy() for b in arm.data.bones]
roll_bones = len(arm.data.bones)
TWIST = np.diag([-1.0, 1.0, -1.0])          # Ry(180) in the bone's own frame
roll_err, roll_moved = 0.0, 0.0
rolled, kept = [], []
twist = {}
skin = None
if ROLL180:
    rolled = [b.name for b in arm.data.bones if b.name not in ROLL_SKIP]
    kept = [b.name for b in arm.data.bones if b.name in ROLL_SKIP]
    missing = sorted(ROLL_SKIP - {b.name for b in arm.data.bones})
    if missing:
        raise SystemExit("--roll180-skip names bones the rig does not have: %s" % missing)
    bpy.ops.object.select_all(action="DESELECT")
    arm.select_set(True)
    bpy.context.view_layer.objects.active = arm
    bpy.ops.object.mode_set(mode="EDIT")
    for eb in arm.data.edit_bones:
        if eb.name in ROLL_SKIP:
            continue
        eb.roll = eb.roll + math.pi
    bpy.ops.object.mode_set(mode="OBJECT")
    for i, (b, before, h0, t0) in enumerate(zip(arm.data.bones, rest_before,
                                                heads_before, tails_before)):
        rel = (before.to_3x3().normalized().transposed()
               @ b.matrix_local.to_3x3().normalized())
        want = np.eye(3) if b.name in ROLL_SKIP else TWIST
        twist[i] = (np.eye(3) if b.name in ROLL_SKIP else TWIST)
        roll_err = max(roll_err, float(np.abs(np.array(rel) - want).max()))
        roll_moved = max(roll_moved, (b.head_local - h0).length, (b.tail_local - t0).length)
    print("ROLL 180: %d/%d bones rolled about their own axis, %d left as authored (%s); "
          "rest frame matches the expected Ry(180)/identity to %.2e, head/tail moved %.2e m"
          % (len(rolled), roll_bones, len(kept), ",".join(kept) or "none",
             roll_err, roll_moved), flush=True)
    # 1e-4 on matrix entries is 0.006 deg: a wrong roll is O(1), a right one is float noise
    # (the deepest bones accumulate ~1e-5 through matrix_local's normalisation).
    if roll_err > 1e-4 or roll_moved > 1e-6:
        raise SystemExit("roll flip did not land as a 180 deg twist about the bone axis")
    rig = B.rig_arrays(arm)                  # rest arrays now describe the rolled rig

# --- 2) a driver armature with the same motion, keyed directly ------------------------
# The driver is an exact copy of the rig (same rest, same bone names, same object matrix),
# so a world-space Copy Transforms from a driver bone to its twin is the identity when both
# are posed alike. It exists so the delivered rig can be driven by *constraints* and baked
# by Blender, instead of having finished values written into its channels by hand.
driver = arm.copy()
driver.data = arm.data.copy()
driver.name = "DriverRig"
driver.data.name = "DriverRigData"
scene.collection.objects.link(driver)
driver.matrix_world = arm.matrix_world.copy()
driver.animation_data_clear()
B.apply_pose(driver, rig, result)
driver_action = driver.animation_data.action
print("DRIVER %r keyed with %d frames of source motion (action %r)"
      % (driver.name, frames, driver_action.name), flush=True)

# --- 3) constraint-driven bake --------------------------------------------------------
for pb in arm.pose.bones:
    pb.rotation_mode = "QUATERNION"
    for con in list(pb.constraints):
        pb.constraints.remove(con)
    con = pb.constraints.new("COPY_TRANSFORMS")
    con.name = "RETARGET"
    con.target = driver
    con.subtarget = pb.name
    con.target_space = "WORLD"
    con.owner_space = "WORLD"
    con.mix_mode = "REPLACE"
print("CONSTRAINTS %d world-space Copy Transforms from the driver onto the rig"
      % sum(len(pb.constraints) for pb in arm.pose.bones), flush=True)

if arm.animation_data:
    arm.animation_data_clear()
arm.animation_data_create()
scene.frame_start, scene.frame_end = 1, frames

bpy.ops.object.select_all(action="DESELECT")
arm.select_set(True)
bpy.context.view_layer.objects.active = arm
bpy.ops.object.mode_set(mode="POSE")
bpy.ops.pose.select_all(action="SELECT")
scene.frame_set(scene.frame_start)
bpy.ops.nla.bake(frame_start=scene.frame_start, frame_end=scene.frame_end, step=1,
                 only_selected=False, visual_keying=True, clear_constraints=True,
                 clear_parents=False, use_current_action=False, clean_curves=False,
                 bake_types={"POSE"}, channel_types={"LOCATION", "ROTATION", "SCALE"})
bpy.ops.object.mode_set(mode="OBJECT")
action = arm.animation_data.action
action.name = "MOCAP52_" + os.path.splitext(os.path.basename(BVH))[0] + "_bake"

remaining = sum(len(pb.constraints) for pb in arm.pose.bones)
baked_keys = sum(len(fc.keyframe_points) for fc in iter_fcurves(action))
print("BAKE ACTION visual_keying=True clear_constraints=True -> action %r, %d keys on %d "
      "curves, %d constraints left" % (action.name, baked_keys,
                                       len(list(iter_fcurves(action))), remaining), flush=True)

flipped = make_quaternions_continuous(action)
bad, worst_step = count_quaternion_flips(action)
print("QUATERNION continuity: %d keys negated; %d sign disagreements left, worst "
      "frame-to-frame rotation %.1f deg" % (flipped, bad, worst_step), flush=True)
if remaining:
    raise SystemExit("bake left %d constraints behind" % remaining)

# --- 4) verify the bake against the transfer, frame by frame --------------------------
mx = 0.0
worst = None
for t in range(frames):
    scene.frame_set(t + 1)
    for j, name in enumerate(rig["names"]):
        got = np.array((arm.matrix_world @ arm.pose.bones[name].matrix).to_3x3().normalized())
        want = np.array(result["rot"][t, j])
        ang = math.degrees(math.acos(max(-1.0, min(1.0, (np.trace(got.T @ want) - 1.0) / 2.0))))
        if ang > mx:
            mx, worst = ang, (name, t + 1)
print("VERIFY baked pose vs the transfer: worst bone rotation %.4f deg %s"
      % (mx, worst if worst else ""), flush=True)

# --- 4b) what the roll change does to the skin, measured on the bound mesh -------------
# D_new = pose @ rest^-1 for every bone; the bake it replaces had rest *before* the flip, so
# D_old = D_new @ C with C the 180 deg rotation about that bone's own rest axis (through the
# bone head). Linear blend skinning with the real weights gives the vertex displacement the
# roll causes -- if this were 0 the change would be cosmetic on the bones only.
if ROLL180:
    scene.frame_set(60)
    bpy.context.view_layer.update()
    bone_index = {b.name: i for i, b in enumerate(arm.data.bones)}
    group_bone = {vg.index: bone_index.get(vg.name) for vg in mesh.vertex_groups}
    d_new, c_old = {}, {}
    for i, b in enumerate(arm.data.bones):
        d_new[i] = arm.pose.bones[b.name].matrix @ b.matrix_local.inverted()
        r_old = rest_before[i].to_3x3().normalized()
        c3 = r_old @ Matrix(twist[i]) @ r_old.transposed()
        h = heads_before[i]
        c_old[i] = Matrix.Translation(h) @ c3.to_4x4() @ Matrix.Translation(-h)
    moved, counted = [], 0
    to_arm = arm.matrix_world.inverted() @ mesh.matrix_world
    for v in mesh.data.vertices:
        co = to_arm @ v.co
        p_new, p_old, total = Vector((0.0, 0.0, 0.0)), Vector((0.0, 0.0, 0.0)), 0.0
        for g in v.groups:
            j = group_bone.get(g.group)
            if j is None or g.weight <= 0.0:
                continue
            p_new += g.weight * (d_new[j] @ co)
            p_old += g.weight * (d_new[j] @ (c_old[j] @ co))
            total += g.weight
        if total <= 1e-9:
            continue
        moved.append((p_new - p_old).length / total)
        counted += 1
    skin = dict(frame=60, verts=counted,
                mean_mm=float(np.mean(moved)) * 1000.0,
                max_mm=float(np.max(moved)) * 1000.0)
    print("SKIN at frame 60: the per-bone roll moves %d skinned vertices by %.1f mm mean, "
          "%.1f mm max; the skeleton itself is unchanged"
          % (counted, skin["mean_mm"], skin["max_mm"]), flush=True)
    scene.frame_set(1)

# --- 4c) what the solved rolls do to the skin, against the uncorrected transfer --------
# W' = W . Ry(rho) means D' = D . C with C the rotation about the bone's rest axis by rho, so
# the bake this replaces is recovered by C^-1 = Ry(-rho) in the bone's own frame.
if ANATOMY:
    scene.frame_set(60)
    bpy.context.view_layer.update()
    bone_index = {b.name: i for i, b in enumerate(arm.data.bones)}
    group_bone = {vg.index: bone_index.get(vg.name) for vg in mesh.vertex_groups}
    d_new, c_old = {}, {}
    for i, b in enumerate(arm.data.bones):
        d_new[i] = arm.pose.bones[b.name].matrix @ b.matrix_local.inverted()
        r_ml = b.matrix_local.to_3x3().normalized()
        rho = math.radians(rho_by_bone.get(b.name, 0.0))
        c3 = r_ml @ Matrix(mocap52._rot_y(-rho).tolist()) @ r_ml.transposed()
        head = b.head_local.copy()
        c_old[i] = Matrix.Translation(head) @ c3.to_4x4() @ Matrix.Translation(-head)
    moved, counted = [], 0
    to_arm = arm.matrix_world.inverted() @ mesh.matrix_world
    for v in mesh.data.vertices:
        p_new, p_old, total = Vector((0.0, 0.0, 0.0)), Vector((0.0, 0.0, 0.0)), 0.0
        for g in v.groups:
            j = group_bone.get(g.group)
            if j is None or g.weight <= 0.0:
                continue
            co = to_arm @ v.co
            p_new += g.weight * (d_new[j] @ co)
            p_old += g.weight * (d_new[j] @ (c_old[j] @ co))
            total += g.weight
        if total <= 1e-9:
            continue
        moved.append((p_new - p_old).length / total)
        counted += 1
    anatomy_skin = dict(frame=60, verts=counted,
                        mean_mm=float(np.mean(moved)) * 1000.0,
                        max_mm=float(np.max(moved)) * 1000.0)
    print("SKIN at frame 60: the solved rolls move %d skinned vertices by %.1f mm mean, "
          "%.1f mm max relative to the uncorrected transfer"
          % (counted, anatomy_skin["mean_mm"], anatomy_skin["max_mm"]), flush=True)
    scene.frame_set(1)

# --- 5) the driver has done its job ---------------------------------------------------
driver_action_name = driver_action.name
scene.collection.objects.unlink(driver)
bpy.data.objects.remove(driver, do_unlink=True)
old = bpy.data.actions.get(driver_action_name)
if old is not None and old.users == 0:
    bpy.data.actions.remove(old)
print("DRIVER removed; %d actions left" % len(bpy.data.actions), flush=True)

# --- 6) frame, camera, export ---------------------------------------------------------
if ALIGN == "import":
    rz = Matrix.Rotation(math.pi, 4, "Z")
    placed = rz
    if FLIP_Z:
        # --flip-z: a half turn about X on top of the Z half turn, i.e. the up axis (z) is
        # flipped as well. Kept as a rotation (det +1) rather than a negated z scale, so the
        # mesh is turned over and not mirrored; x, y and z all change sign, which is the same
        # matrix as a half turn about Y.
        placed = Matrix.Rotation(math.pi, 4, "X") @ rz
    arm.matrix_world = placed @ arm.matrix_world
    bpy.context.view_layer.update()
    bpy.ops.object.select_all(action="DESELECT")
    arm.select_set(True)
    mesh.select_set(True)
    bpy.context.view_layer.objects.active = arm
    bpy.ops.object.transform_apply(location=False, rotation=True, scale=False)
    print("ALIGNED to the Blender BVH import frame%s (det of the applied matrix %+.4f)"
          % (" + 180 deg about X (z flipped)" if FLIP_Z else "", placed.to_3x3().determinant()),
          flush=True)
elif ALIGN != "character":
    raise SystemExit("--align must be import or character")

os.makedirs(OUT, exist_ok=True)
bpy.ops.mesh.primitive_plane_add(size=6.0, location=(0.0, 0.0, 0.0))
floor = bpy.context.active_object
floor.name = "floor"
floor.data.materials.append(B.material("floor_mat", B.COL["ground"]))

target = Vector((0.0, 0.0, 0.80))
cam_data = bpy.data.cameras.new("TakeCam")
cam_data.lens = 55.0
cam = bpy.data.objects.new("TakeCam", cam_data)
scene.collection.objects.link(cam)
front = -1.0 if ALIGN == "import" else 1.0
cam.location = Vector((0.85 * front, 3.15 * front, 1.20))
cam.rotation_euler = (target - cam.location).to_track_quat("-Z", "Y").to_euler()
scene.camera = cam

scene.render.engine = "BLENDER_WORKBENCH"
sh = scene.display.shading
sh.light, sh.studio_light = "STUDIO", "rim.sl"
sh.color_type = "MATERIAL"
sh.show_shadows = True
sh.show_cavity = True
sh.cavity_type = "WORLD"
sh.background_type = "VIEWPORT"
sh.background_color = (0.055, 0.06, 0.075)
scene.display.render_aa = "8"
scene.view_settings.view_transform = "Standard"
scene.render.resolution_x, scene.render.resolution_y = 640, 800
scene.render.image_settings.file_format = "PNG"

scene.frame_set(1)
bpy.ops.object.select_all(action="DESELECT")
arm.select_set(True)
mesh.select_set(True)
bpy.context.view_layer.objects.active = arm
bpy.ops.export_scene.fbx(
    filepath=os.path.abspath(FBX), use_selection=True,
    object_types={"ARMATURE", "MESH"}, apply_scale_options="FBX_SCALE_ALL",
    axis_forward="-Z", axis_up="Y", bake_anim=True, bake_anim_use_all_actions=False,
    bake_anim_use_nla_strips=False, bake_anim_force_startend_keying=True,
    add_leaf_bones=False, use_mesh_modifiers=False, mesh_smooth_type="FACE",
    path_mode="AUTO", embed_textures=False)
print("EXPORTED %s (%d bytes)" % (os.path.abspath(FBX), os.path.getsize(FBX)), flush=True)

os.makedirs(os.path.join(OUT, "stills"), exist_ok=True)
for frame in STILLS:
    scene.frame_set(frame)
    scene.render.filepath = os.path.join(OUT, "stills", "f_%03d.png" % frame)
    bpy.ops.render.render(write_still=True)
scene.frame_set(1)

bool_before = set(bpy.data.objects)
bpy.ops.import_anim.bvh(filepath=BVH, use_fps_scale=False, rotate_mode="NATIVE",
                        axis_forward="-Z", axis_up="Y")
ref = next(o for o in bpy.data.objects if o not in bool_before and o.type == "ARMATURE")
ref.name = "BVH_reference"
ref.hide_viewport = True
ref.hide_render = True
for child in ref.children:
    child.hide_viewport = True

bpy.ops.wm.save_as_mainfile(filepath=os.path.abspath(BLEND))
print("BLEND %s (%d bytes)" % (os.path.abspath(BLEND), os.path.getsize(BLEND)), flush=True)

# --- 7) independent check on the exported file ---------------------------------------
B.clean_scene()
scene = bpy.context.scene
scene.render.fps, scene.render.fps_base = 30, 1.0
bpy.ops.import_scene.fbx(filepath=os.path.abspath(FBX))
fbx_arm = next(o for o in bpy.data.objects if o.type == "ARMATURE")
bpy.ops.import_anim.bvh(filepath=BVH, use_fps_scale=False, rotate_mode="NATIVE",
                        axis_forward="-Z", axis_up="Y")
ref_arm = next(o for o in bpy.data.objects if o.type == "ARMATURE" and o is not fbx_arm)


def posed_dir(armature, name):
    pb = armature.pose.bones.get(name)
    if pb is None:
        return None
    mw = armature.matrix_world
    return np.array(mw @ pb.tail) - np.array(mw @ pb.head)


def bend(u, v):
    if u is None or v is None:
        return float("nan")
    return math.degrees(math.acos(max(-1.0, min(1.0,
                                            (u / np.linalg.norm(u)) @ (v / np.linalg.norm(v))))))


pairs = [(n, mocap52.TARGET_TO_SOURCE[n]) for n in rig["names"]
         if n in mocap52.TARGET_TO_SOURCE]
print("\nCHAIN ANGLES  exported FBX vs a fresh BVH import, same frames")
chain = dict(wrist_deg=[], elbow_deg=[], neck_head_deg=[])
for frame in STILLS:
    scene.frame_set(frame)
    wrists, elbows = [], []
    for side, src_hand, src_fore, src_arm in (
            ("L", "LeftHand", "LeftForeArm", "LeftArm"),
            ("R", "RightHand", "RightForeArm", "RightArm")):
        tgt_hand, tgt_fore, tgt_arm = ("DEF-hand." + side, "DEF-forearm." + side,
                                       "DEF-upper_arm." + side)
        hand_rig = posed_dir(fbx_arm, tgt_hand)
        fore_rig = posed_dir(fbx_arm, tgt_fore)
        h = np.array(ref_arm.matrix_world @ ref_arm.pose.bones[src_hand].head)
        palm = np.mean([np.array(ref_arm.matrix_world @ ref_arm.pose.bones[f].head)
                        for f in FINGERS[src_hand]], axis=0) - h
        wrists.append(abs(bend(hand_rig, fore_rig) - bend(palm, posed_dir(ref_arm, src_fore))))
        elbows.append(abs(bend(fore_rig, posed_dir(fbx_arm, tgt_arm))
                           - bend(posed_dir(ref_arm, src_fore), posed_dir(ref_arm, src_arm))))
    neck = abs(bend(posed_dir(fbx_arm, "DEF-head"), posed_dir(fbx_arm, "DEF-neck"))
               - bend(posed_dir(ref_arm, "Head"), posed_dir(ref_arm, "Neck")))
    chain["wrist_deg"].append(float(np.mean(wrists)))
    chain["elbow_deg"].append(float(np.mean(elbows)))
    chain["neck_head_deg"].append(float(neck))
    print("  frame %3d: wrist %.1f deg, elbow %.1f deg, neck-head %.1f deg from the source"
          % (frame, np.mean(wrists), np.mean(elbows), neck), flush=True)

angles, scales, resid = [], [], []
for frame in STILLS:
    scene.frame_set(frame)
    p, q = [], []
    for name, src in pairs:
        a = fbx_arm.pose.bones.get(name)
        b = ref_arm.pose.bones.get(src)
        if a is None or b is None:
            continue
        p.append(np.array(fbx_arm.matrix_world @ a.head))
        q.append(np.array(ref_arm.matrix_world @ b.head))
    p, q = np.array(p), np.array(q)
    p, q = p - p[0], q - q[0]
    u, sv, vt = np.linalg.svd(q.T @ p)
    d = np.sign(np.linalg.det(vt.T @ u.T))
    r = vt.T @ np.diag([1.0, 1.0, d]) @ u.T
    scale = float(sv.sum() / max((q ** 2).sum(), 1e-9))
    fitted = (r @ q.T).T * math.sqrt(scale)
    ang = math.degrees(math.acos(max(-1.0, min(1.0, (np.trace(r) - 1.0) / 2.0))))
    err = float(np.sqrt(((fitted - p) ** 2).sum(1).mean()))
    angles.append(ang)
    scales.append(math.sqrt(scale))
    resid.append(err)
print("OVERLAY FIT rotation %.1f deg mean, scale %.3f, residual %.3f m (frames %s)"
      % (float(np.mean(angles)), float(np.mean(scales)), float(np.mean(resid)), STILLS),
      flush=True)

fbx_bones = len(fbx_arm.data.bones)
fbx_start, fbx_end = fbx_arm.animation_data.action.frame_range
print("FBX REIMPORT %d bones, frames %.1f-%.1f, %.3f s at 30 fps"
      % (fbx_bones, fbx_start, fbx_end, (fbx_end - fbx_start) / 30.0), flush=True)

report = dict(bvh=os.path.abspath(BVH), blend=os.path.abspath(BLEND),
              fbx=os.path.abspath(FBX), align=ALIGN, flip_z=FLIP_Z, frames=frames, fps=30,
              action=action.name, rig_joints=len(rig["names"]),
              mesh_verts=mesh_verts, stature_ratio=result["ratio"], transfer_roll=ROLL,
              transfer_twist_base=ROLL_BASE,
              bake=dict(method="bpy.ops.nla.bake", visual_keying=True,
                        clear_constraints=True, clear_parents=False,
                        only_selected=False, step=1, bake_types=["POSE"],
                        constraints_left=remaining, keys=baked_keys,
                        quaternion_keys_negated=flipped,
                        quaternion_sign_disagreements_left=bad,
                        worst_frame_step_deg=worst_step),
              verify=dict(baked_vs_transfer_deg_max=mx, worst=worst),
              roll180=dict(enabled=ROLL180, bones=roll_bones, rolled=rolled, kept=kept,
                           rest_frame_max_err=roll_err,
                           head_tail_moved_m=roll_moved, skin=skin),
              anatomy=dict(enabled=ANATOMY, applied_deg={n: rho_by_bone.get(n, 0.0)
                                                         for n in rig["names"]},
                           policy=policy, bones=anatomy_rows, skin=anatomy_skin,
                           strain=strain_report),
              chain_deg={k: float(np.mean(v)) for k, v in chain.items()},
              overlay_fit=dict(rotation_deg_mean=float(np.mean(angles)),
                               scale_mean=float(np.mean(scales)),
                               residual_m_mean=float(np.mean(resid))),
              fbx_reimport=dict(bones=fbx_bones, frame_start=float(fbx_start),
                                frame_end=float(fbx_end)))
with open(os.path.join(OUT, "report.json"), "w") as fh:
    json.dump(report, fh, indent=1)
print("DONE", flush=True)
