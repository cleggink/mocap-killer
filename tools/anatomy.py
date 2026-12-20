"""One constant roll per bone, read from the source's own anatomy.

`mocap52.transfer_world` fixes every bone's *direction* exactly and carries the performer's
twist `phi(t)` about each bone axis, measured against `x_rest` -- a single world axis, because
a Mixamo rest is a column and every joint's rest frame is the identity. The quantity it cannot
know is the constant offset between that reference and *this* rig's authored bind roll, which
is a property of the character's mesh, not of the take. That offset is one angle per bone; the
0/180 flips of the last three takes were two-point guesses at it.

This module measures it:

  source side  the BVH joints, which are the performer's anatomy. The shoulder and hip lines
               give the torso's right/up/forward, the finger bases give a palm normal, and the
               elbow and knee hinges come from the two segments meeting at the joint.
  rig side     the mesh, which is the character's anatomy. Each bone's own region, taken into
               the bone's rest frame, gives the direction it protrudes (third moment of the
               cross-section) or, for a foot, the direction it is thin in (the sole normal).

No anatomical labels are needed to pair them: the mesh feature is expressed in the character's
*rest* body frame, and the same components are applied to the performer's body frame at each
frame. A limb that genuinely twists relative to the torso shows up as fit residual, and it is
reported per bone -- a constant that cannot be trusted is visible in the table instead of
being silently applied. The chosen value is compared against the nearest 0/180 flip
(`fold`/`remainder`) so it can be checked against what the eye already established.

The correction is applied by post-multiplying each bone's world rotation by Ry(rho), which
leaves the bone direction untouched (Ry fixes the bone's own Y) and twists the skin by rho
about that bone's axis -- the continuous form of the 180 deg rest-roll flip.

Pure numpy: no bpy. The caller passes arrays.
"""

import math

import numpy as np

import mocap52

AXIS = np.array([0.0, 1.0, 0.0])            # Blender bone axis, in the bone's own frame

# the source's landmark roles, by Mixamo joint name
SOURCE_ROLE = {
    "hips": "Hips", "spine": "Spine", "spine1": "Spine1", "spine2": "Spine2",
    "neck": "Neck", "head": "Head",
    "shoulder.L": "LeftShoulder", "shoulder.R": "RightShoulder",
    "arm.L": "LeftArm", "arm.R": "RightArm",
    "forearm.L": "LeftForeArm", "forearm.R": "RightForeArm",
    "hand.L": "LeftHand", "hand.R": "RightHand",
    "index.L": "LeftHandIndex1", "pinky.L": "LeftHandPinky1",
    "index.R": "RightHandIndex1", "pinky.R": "RightHandPinky1",
    "upleg.L": "LeftUpLeg", "upleg.R": "RightUpLeg",
    "leg.L": "LeftLeg", "leg.R": "RightLeg",
    "foot.L": "LeftFoot", "foot.R": "RightFoot",
    "toe.L": "LeftToeBase", "toe.R": "RightToeBase",
}

# the same roles on the catalogue rig
RIG_ROLE = {
    "hips": "DEF-hips", "spine": "DEF-spine.001", "spine1": "DEF-spine.002",
    "spine2": "DEF-spine.003", "neck": "DEF-neck", "head": "DEF-head",
    "shoulder.L": "DEF-shoulder.L", "shoulder.R": "DEF-shoulder.R",
    "arm.L": "DEF-upper_arm.L", "arm.R": "DEF-upper_arm.R",
    "forearm.L": "DEF-forearm.L", "forearm.R": "DEF-forearm.R",
    "hand.L": "DEF-hand.L", "hand.R": "DEF-hand.R",
    "index.L": "DEF-f_index.01.L", "pinky.L": "DEF-f_pinky.01.L",
    "index.R": "DEF-f_index.01.R", "pinky.R": "DEF-f_pinky.01.R",
    "upleg.L": "DEF-thigh.L", "upleg.R": "DEF-thigh.R",
    "leg.L": "DEF-shin.L", "leg.R": "DEF-shin.R",
    "foot.L": "DEF-foot.L", "foot.R": "DEF-foot.R",
    "toe.L": "DEF-toe.L", "toe.R": "DEF-toe.R",
}

# bones whose roll is the hinge of the two segments meeting at their joint:
# bone -> (parent role, joint role, child role)
HINGE = {
    "DEF-upper_arm.L": ("arm.L", "forearm.L", "hand.L"),
    "DEF-forearm.L": ("arm.L", "forearm.L", "hand.L"),
    "DEF-upper_arm.R": ("arm.R", "forearm.R", "hand.R"),
    "DEF-forearm.R": ("arm.R", "forearm.R", "hand.R"),
    "DEF-thigh.L": ("upleg.L", "leg.L", "foot.L"),
    "DEF-shin.L": ("upleg.L", "leg.L", "foot.L"),
    "DEF-thigh.R": ("upleg.R", "leg.R", "foot.R"),
    "DEF-shin.R": ("upleg.R", "leg.R", "foot.R"),
}

HANDS = {"DEF-hand.L": ".L", "DEF-hand.R": ".R"}
FEET = {"DEF-foot.L", "DEF-foot.R", "DEF-toe.L", "DEF-toe.R"}

FEATURE_FLOOR = 0.05        # protrusion strength: skew of the cross-section, 0 = symmetric
THIN_FLOOR = 0.75           # flat region: sqrt(min/max) of the cross-section spread, < 1 = flat
SOLE_FLOOR = 0.80           # sole: planarity of the bottom patch, 1 = perfectly flat
# A body-frame reference is credible only if it lands this close to the 0/180 map the visual
# review established. Every feature that really is a facing lands within a few degrees of it;
# the shoulder cap, which has no facing at all, lands 65-71 deg away.
BODY_MAP_TOLERANCE = 45.0
SUPPORT_FLOOR = 0.20        # a reference needs at least this much of the plane to live in
COVERAGE_FLOOR = 0.50       # ... and must be defined on this fraction of the clip


def _unit(v):
    n = np.linalg.norm(v, axis=-1, keepdims=True)
    return v / np.maximum(n, 1e-12)


def _wrap(deg):
    return (deg + 180.0) % 360.0 - 180.0


def _perp_unit(v, axis):
    """Component of each row of `v` perpendicular to `axis`, normalised, plus its support."""
    proj = v - np.sum(v * axis, axis=1)[:, None] * axis
    n = np.linalg.norm(proj, axis=1)
    support = n / np.maximum(np.linalg.norm(v, axis=1), 1e-12)
    return proj / np.maximum(n, 1e-12)[:, None], support


# --- landmarks -------------------------------------------------------------------------

def landmarks(names, heads, role_map):
    """Role -> joint positions (F,3) from an array of per-joint positions."""
    index = {n: i for i, n in enumerate(names)}
    missing = sorted(r for r, n in role_map.items() if n not in index)
    if missing:
        raise KeyError("landmark roles with no joint: %s" % missing)
    return {r: np.array(heads[:, index[n]], dtype=float) for r, n in role_map.items()}


def landmarks_rig(rig, role_map):
    """Role -> rest positions (1,3) from `build_mocap52.rig_arrays`."""
    pos = {n: rig["head"][j] for j, n in enumerate(rig["names"])}
    missing = sorted(r for r, n in role_map.items() if n not in pos)
    if missing:
        raise KeyError("landmark roles with no rig bone: %s" % missing)
    return {r: np.array(pos[n], dtype=float)[None, :] for r, n in role_map.items()}


def body_frame(lm):
    """(forward, right, up) per frame, from the torso: spine up, shoulder line across it.

    The sign is fixed by construction: with right on +X and up on +Z, cross(up, right) is
    +Y, which is the character's front in the rest frame and the performer's facing in the
    take. A single-frame landmark set (the rig's rest) returns one frame, which broadcasts.
    """
    up = _unit(lm["spine2"] - lm["hips"])
    right = lm["shoulder.R"] - lm["shoulder.L"]
    right = _unit(right - np.sum(right * up, axis=1)[:, None] * up)
    forward = np.cross(up, right)
    return _unit(forward), right, up


def _palm(lm, side):
    """Palm normal from three joints that are fixed within the hand segment."""
    n = np.cross(lm["index" + side] - lm["hand" + side],
                 lm["pinky" + side] - lm["hand" + side])
    return n


# --- the mesh's own anatomy ------------------------------------------------------------

def region_feature(coords, idx, weights, head, rot, kind="protrusion", down_local=None):
    """Direction a bone's skinned region stands out in, in the bone's rest frame.

    `coords` (N,3) in armature space, `idx` the vertex indices that bone owns and `weights`
    their weights. The region is moved into the bone's frame (axis = local +Y) and reduced to
    its cross-section about that axis:

      protrusion  argmax of the third moment  sum(w (p.u)^3) over u in the plane -- the
                  direction the surface bulges. A capsule is symmetric and reads ~0.
      thin        minor eigenvector of the cross-section covariance. Useful only when the
                  whole region is flat about its axis; a foot's region includes the ankle,
                  so its cross-section is nearly round and this reads the *lateral* axis,
                  not the sole. Kept for completeness, not used for feet.
      sole        a flat patch at the bottom of the region: the vertices furthest along the
                  rest 'down' direction are taken and a plane is fitted to them, whose normal
                  is the sole. This is what a foot actually needs -- the sole is a plane
                  containing the bone axis, so no cross-section statistic can find it.

    No sign is chosen here: the caller maps the direction through the body frame, so the same
    vector is interpreted on both sides and an arbitrary eigenvector sign cancels.
    """
    p = (coords[idx] - head) @ rot                       # rows, bone axis = +Y
    x, z, w = p[:, 0], p[:, 2], np.asarray(weights, dtype=float)
    total = float(w.sum()) or 1.0
    mux, muz = float((w * x).sum()) / total, float((w * z).sum()) / total
    cxx = float((w * (x - mux) ** 2).sum()) / total
    czz = float((w * (z - muz) ** 2).sum()) / total
    cxz = float((w * (x - mux) * (z - muz)).sum()) / total

    if kind == "sole":
        # The sole is a plane containing the bone axis, so it cannot be found from the
        # cross-section: fit it to the vertices nearest the ground instead. `down_local` is
        # the rest down direction expressed in the bone's own frame, so p @ down_local is
        # largest for the lowest vertices.
        if down_local is None:
            raise ValueError("a sole feature needs the rest down direction in the bone frame")
        along = p @ down_local
        take = np.argsort(-along)[:max(8, int(round(0.35 * len(along))))]
        q = p[take]
        q = q - q.mean(axis=0)
        vals, vecs = np.linalg.eigh(q.T @ q)
        normal = vecs[:, 0]                              # thinnest spread = plane normal
        axis = np.array([0.0, 1.0, 0.0])
        normal = normal - float(normal @ axis) * axis     # keep it across the bone axis
        planarity = 1.0 - float(vals[0] / max(vals[1], 1e-12))
        return _unit(normal), float(planarity)

    if kind == "thin":
        vals, vecs = np.linalg.eigh(np.array([[cxx, cxz], [cxz, czz]]))
        v = vecs[:, 0]
        ratio = math.sqrt(max(vals[0], 0.0) / max(vals[1], 1e-12))
        return np.array([v[0], 0.0, v[1]]), float(ratio)

    radius = np.hypot(x, z)
    scale = float((w * radius ** 3).sum()) or 1e-9
    best, best_t = -1e9, 0.0
    for deg in range(0, 360, 5):
        th = math.radians(deg)
        m = float((w * (x * math.cos(th) + z * math.sin(th)) ** 3).sum()) / scale
        if m > best:
            best, best_t = m, th
    for step in (2.0, 0.5, 0.1, 0.02):
        moved = True
        while moved:
            moved = False
            for d in (-step, step):
                th = best_t + math.radians(d)
                m = float((w * (x * math.cos(th) + z * math.sin(th)) ** 3).sum()) / scale
                if m > best + 1e-12:
                    best, best_t, moved = m, th, True
    return np.array([math.cos(best_t), 0.0, math.sin(best_t)]), float(best)


def mesh_features(coords, regions, rig, feet=FEET, down=np.array([0.0, 0.0, -1.0])):
    """Per-bone feature direction from the mesh, keyed by rig bone name."""
    features = {}
    for j, name in enumerate(rig["names"]):
        reg = regions.get(name)
        if not reg or len(reg) < 12:
            continue
        idx = np.array([r[0] for r in reg])
        w = np.array([r[1] for r in reg], dtype=float)
        kind = "sole" if name in feet else "protrusion"
        down_local = rig["rot"][j].T @ down
        local, strength = region_feature(coords, idx, w, rig["head"][j], rig["rot"][j], kind,
                                         down_local=down_local)
        features[name] = dict(local=local, kind=kind, strength=strength, verts=len(idx))
    return features


# --- the fit ---------------------------------------------------------------------------

def _angles(c, h, d, support, floor=SUPPORT_FLOOR):
    """Signed angle from the rig's feature to the source's reference, about the bone axis."""
    out = []
    for t in range(c.shape[0]):
        if support[t] < floor or float(np.linalg.norm(h[t])) < 1e-9:
            continue
        out.append(mocap52.twist_about_frame(c[t], h[t], d[t]))
    return np.degrees(np.array(out)) if out else np.zeros(0)


def _stats(ang):
    if ang.size < 8:
        return dict(rho=0.0, rms=180.0, mx=180.0, n=int(ang.size))
    r = np.radians(ang)
    mean = math.degrees(math.atan2(float(np.sin(r).mean()), float(np.cos(r).mean())))
    dev = _wrap(ang - mean)
    return dict(rho=mean, rms=float(np.sqrt((dev ** 2).mean())),
                mx=float(np.abs(dev).max()), n=int(ang.size))


def _resid_at(ang, rho):
    if ang.size == 0:
        return 180.0, 180.0
    dev = _wrap(ang - rho)
    return float(np.sqrt((dev ** 2).mean())), float(np.abs(dev).max())


def solve_rig(names, rig_head, rig_rot, world_rot, src_lm, rig_lm, features,
              verbose=True):
    """One constant roll per bone; returns a row per bone, with the evidence for it."""
    frames = world_rot.shape[0]
    src_forward, src_right, src_up = body_frame(src_lm)
    rest_forward, rest_right, rest_up = (a[0] for a in body_frame(rig_lm))
    rest_body = (rest_forward, rest_right, rest_up)
    src_body = (src_forward, src_right, src_up)

    def emit(name, row):
        if not verbose:
            return
        facing = row.get("facing")
        face = ("a%+.2f b%+.2f c%+.2f" % facing) if facing else "-"
        print("  %-18s %-5s rho %+7.2f  rms %5.2f  max %6.2f  %3d/%d  fold %+5.1f rem %+6.2f  "
              "%s %.2f  %s%s"
              % (name, row["mode"], row["rho_deg"], row["rms"], row["max"], row["n"], frames,
                 row["fold"], row["remainder"], row.get("kind", "-"),
                 row.get("strength", 0.0), face,
                 ("  " + row["why"]) if row.get("why") else ""), flush=True)

    rows = {}
    for j, name in enumerate(names):
        feature = features.get(name)
        palm_source = None
        if name in HANDS:
            # The palm needs neither the mesh nor the torso: the finger bases are fixed in
            # the hand segment on both sides, so the two palms are directly comparable.
            rig_palm = _unit(_palm(rig_lm, HANDS[name]))[0]
            feature = dict(local=_unit(rig_rot[j].T @ rig_palm), kind="palm",
                           strength=1.0, verts=0)
            palm_source = _palm(src_lm, HANDS[name])
        if feature is None:
            weak, kind, strength = True, "-", 0.0
        else:
            kind, strength = feature["kind"], float(feature["strength"])
            if kind == "protrusion":
                weak = strength < FEATURE_FLOOR
            elif kind == "thin":
                weak = strength > THIN_FLOOR
            elif kind == "sole":
                weak = strength < SOLE_FLOOR
            else:
                weak = False

        d = np.einsum("tij,j->ti", world_rot[:, j], AXIS)         # bone axis in world
        candidates = []
        facing, why = None, ""

        if palm_source is not None:
            h, support = _perp_unit(_unit(palm_source), d)
            candidates.append(("palm", h, support))
        elif feature is not None and not weak:
            world_rest = rig_rot[j] @ feature["local"]            # feature at rest, world
            a = float(world_rest @ rest_body[0])
            b = float(world_rest @ rest_body[1])
            g = float(world_rest @ rest_body[2])
            facing = (a, b, g)
            raw = a * src_body[0] + b * src_body[1] + g * src_body[2]
            h, support = _perp_unit(raw, d)
            candidates.append(("sole" if kind == "sole" else "body", h, support))
        else:
            why = "no feature" if feature is None else "feature too weak"

        if name in HINGE and feature is not None and palm_source is None:
            u_role, joint_role, child_role = HINGE[name]
            u = _unit(src_lm[joint_role] - src_lm[u_role])
            v = _unit(src_lm[child_role] - src_lm[joint_role])
            cross = np.cross(u, v)
            support = np.linalg.norm(cross, axis=1)
            axis = _unit(cross)
            for t in range(1, axis.shape[0]):                     # keep the hinge's sign
                if float(axis[t] @ axis[t - 1]) < 0.0:
                    axis[t] = -axis[t]
            h = _unit(np.cross(axis, d))
            # which side of the hinge: the mesh feature's side of the performer's body, read
            # at the frame where the hinge is best conditioned (that is what fixes the sign)
            best = int(np.argmax(support))
            if feature is not None and not weak:
                world_rest = rig_rot[j] @ feature["local"]
                a = float(world_rest @ rest_body[0])
                b = float(world_rest @ rest_body[1])
                g = float(world_rest @ rest_body[2])
                side = a * src_body[0][best] + b * src_body[1][best] + g * src_body[2][best]
                side = side - float(side @ d[best]) * d[best]
                if float(h[best] @ side) < 0.0:
                    h = -h
            candidates.append(("hinge", h, support))

        lines = []
        for mode, h, support in candidates:
            c = np.einsum("tij,j->ti", world_rot[:, j], feature["local"])
            ang = _angles(c, h, d, support)
            st = _stats(ang)
            lines.append(dict(mode=mode, angles=ang, **st, coverage=st["n"] / float(frames)))
        # Credibility gate, applied only to *body* references. Every bone whose mesh feature is
        # a real facing (chest, pelvis, face, spine.002's strap) solves within a few degrees of
        # the 0/180 map the review established; the shoulder cap, which has no facing at all,
        # solves 65-71 deg away and twisted the caps into the chest. Sole, hinge and palm
        # references are measured differently and are not gated this way.
        def _fold(rho):
            return 0.0 if abs(_wrap(rho)) < 90.0 else math.copysign(180.0, _wrap(rho))

        dropped = [r for r in lines if r["mode"] == "body"
                   and abs(_wrap(r["rho"] - _fold(r["rho"]))) > BODY_MAP_TOLERANCE]
        lines = [r for r in lines if r not in dropped]
        if dropped and not lines:
            why = "body reference %+.1f deg from the approved map" % dropped[0]["rho"]
        usable = [r for r in lines if r["coverage"] >= COVERAGE_FLOOR and r["rms"] < 90.0]
        choice = min(usable or lines, key=lambda r: r["rms"]) if lines else None
        if choice is None:
            rows[name] = dict(mode="none", rho_deg=0.0, rms=180.0, max=180.0, n=0,
                              coverage=0.0, fold=0.0, remainder=0.0, kind=kind,
                              strength=strength, facing=facing, why=why or "no candidate",
                              candidates=[])
            emit(name, rows[name])
            continue

        rho = choice["rho"]
        fold = 0.0 if abs(_wrap(rho)) < 90.0 else math.copysign(180.0, _wrap(rho))
        at_fold = _resid_at(choice["angles"], fold)
        at_sol = _resid_at(choice["angles"], rho)
        rows[name] = dict(mode=choice["mode"], rho_deg=rho, rms=at_sol[0], max=at_sol[1],
                          rms_at_fold=at_fold[0], max_at_fold=at_fold[1],
                          n=choice["n"], coverage=choice["coverage"],
                          fold=fold, remainder=_wrap(rho - fold), kind=kind,
                          strength=strength, facing=facing, why=why,
                          candidates=[dict(mode=r["mode"], rho_deg=r["rho"], rms=r["rms"],
                                           mx=r["mx"], coverage=r["coverage"])
                                      for r in lines])
        emit(name, rows[name])
    return rows


def apply_rolls(world_rot, names, rho_deg):
    """W -> W . Ry(rho) per bone: the bone direction is unchanged, the skin twists by rho."""
    out = np.array(world_rot, dtype=float, copy=True)
    for j, name in enumerate(names):
        rho = math.radians(rho_deg.get(name, 0.0))
        if abs(rho) > 1e-12:
            out[:, j] = out[:, j] @ mocap52._rot_y(rho)
    return out
