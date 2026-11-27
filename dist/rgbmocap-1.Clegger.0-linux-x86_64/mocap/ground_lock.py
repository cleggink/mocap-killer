"""Ground locks for knees, elbows and hips beside the foot and palm locks.

A ground lock pins one named joint at the correction floor for user-timed
intervals. Locks that can physically exist together are solved together instead
of letting one override another:

- a knee or elbow whose distal joint is held by a foot or palm lock rotates its
  parent bone and then restores the distal contact with a two-bone solve, so a
  kneeling foot stays planted while the knee reaches the floor;
- hips translate the root and then re-solve every planted leg and palm-locked
  arm, so feet and hands stay where their own locks put them while the pelvis
  reaches the floor;
- with no distal contact the parent bone alone rotates, preserving the distal
  pose exactly.

Automatic timing is geometric evidence (height and speed), never pressure or a
reconstructed surface. Saved user timing is authoritative, exactly like the foot
and palm tracks.
"""
import math
import numpy as np
from scipy.ndimage import gaussian_filter1d
from scipy.spatial.transform import Rotation

LIMBS = (
    # The joint centre rests about one body-part radius above the floor, so the
    # surface touches the plane instead of the centre sinking into it.
    dict(track=4, name='knee', joints=(4, 5), parents=(1, 2), distal=(7, 8),
         kind='rotate', limit=np.deg2rad(80.), offset=.05),
    dict(track=6, name='elbow', joints=(18, 19), parents=(16, 17), distal=(20, 21),
         kind='rotate', limit=np.deg2rad(90.), offset=.035),
    # A hip lock moves the root; the legs and arms are re-solved around the
    # planted contacts afterwards.
    dict(track=8, name='hip', joints=(1, 2), parents=None, distal=(7, 8), children=(10, 11),
         kind='root', limit=1., offset=.09,
         legs=((1, 4, 7), (2, 5, 8)), arms=((16, 18, 20), (17, 19, 21))),
)
NAMES = ('L knee', 'R knee', 'L elbow', 'R elbow', 'L hip', 'R hip')
OPTIONS = ('knee_lock', 'elbow_lock', 'hip_lock')
TRACKS = tuple(cfg['track'] + side for cfg in LIMBS for side in (0, 1))
METHOD = 'Ground locks: parent-bone rotation for knees/elbows (distal contacts preserved), root translation for hips'


def _empty():
    return dict(segments=[], automatic=[[], [], [], [], [], []], contacts=0,
                max_error_m=0., max_root_offset_m=0., max_contact_shift_m=0., max_joint_move_m=0.,
                pelvis_drop_for_limbs_m=0., joints=[], skipped_foot_frames=0, method=METHOD, warning='')


def track_ranges(segments, track):
    """Timed intervals of one ground-lock track, in the shared track order."""
    return [(int(s['start']), int(s['end'])) for s in segments if int(s['track']) == track]


def plan(points, fps, mode, floor, manual=None, offset=0.):
    """Geometric timing for one limb, or the user's saved timing when present."""
    from .correction import intervals
    n = len(points)
    active = np.zeros((n, 2), bool)
    anchors = points.copy()
    if n < 2:
        return active, anchors, [], [[], []]
    smooth = gaussian_filter1d(points, max(.5, fps * .04), axis=0, mode='nearest')
    speed = np.linalg.norm(np.gradient(smooth, axis=0), axis=-1) * fps
    height = points[..., 1]
    near = np.abs(height - floor) < .12 if mode == 'flat' else np.ones_like(height, bool)
    active = (speed < .22) & near
    for side in (0, 1):
        for first, end in intervals(~active[:, side]):
            # A brief dropout between two observed supports is one lock.
            if first and end < n and end - first <= max(1, round(fps * .1)):
                active[first:end, side] = True
        for first, end in intervals(active[:, side]):
            if end - first < max(2, round(fps * .12)):
                active[first:end, side] = False
    automatic = [[(int(s), int(e)) for s, e in intervals(active[:, side])] for side in (0, 1)]
    if manual is not None:
        from .foot_contacts import normalize_ranges
        active[:] = False
        for side, track in enumerate(normalize_ranges(manual, n)):
            for first, end in track:
                active[first:end, side] = True
    segments = []
    for side in (0, 1):
        for first, end in intervals(active[:, side]):
            anchor = np.median(points[first:end, side], axis=0)
            # The lock height is the correction plane plus the part radius.
            if mode == 'flat':
                anchor[1] = floor + offset
            # Each frame aims straight down from its own joint position, so a
            # lock never drags the limb sideways towards a median over the
            # whole interval. The segment anchor stays the interval median.
            anchors[first:end, side] = points[first:end, side]
            anchors[first:end, side, 1] = anchor[1]
            segments.append(dict(start=int(first), end=int(end), side=side, anchor=anchor.tolist()))
    return active, anchors, segments, automatic


def _weights(active, fps):
    """Full hold inside the interval, smooth approach outside it."""
    from .correction import intervals
    n = len(active)
    weights = np.zeros((n, 2), np.float64)
    ramp = max(2, round(fps * .2))
    for side in (0, 1):
        for first, end in intervals(active[:, side]):
            weights[first:end, side] = 1.
            for step in range(ramp):
                value = .5 - .5 * np.cos(np.pi * (step + 1) / (ramp + 1))
                before, after = first - ramp + step, end + step
                if before >= 0:
                    weights[before, side] = max(weights[before, side], value)
                if after < n:
                    weights[after, side] = max(weights[after, side], value)
    return weights


def _blend(old, new, weight):
    """Partial application of a solved rotation, so ramps stay continuous."""
    if np.all(weight >= 1.):
        return new
    relative = new @ np.swapaxes(old, -1, -2)
    turn = Rotation.from_matrix(relative.reshape(-1, 3, 3)).as_rotvec() * weight[:, None]
    return Rotation.from_rotvec(turn).as_matrix().reshape(-1, 3, 3) @ old


def _turns(current, goal, ok):
    """Per-frame rotations taking `current` onto `goal`, identity elsewhere."""
    from .mixamo_rig import align
    result = np.tile(np.eye(3), (len(current), 1, 1))
    for index in np.flatnonzero(ok):
        result[index] = align(current[index], goal[index])
    return result


def _level_sphere(current, pivot, level, radius):
    """Point on the limb sphere at the requested height, least bend from current."""
    k = (level - pivot[1]) / max(float(radius), 1e-9)
    k = min(max(float(k), -1.), 1.)
    flat = current - pivot
    flat[1] = 0.
    norm = np.linalg.norm(flat)
    if norm < 1e-9:
        flat = np.array([0., 0., 1.])
    else:
        flat = flat / norm
    return pivot + radius * (flat * math.sqrt(max(0., 1. - k * k)) + np.array([0., k, 0.]))


def _level_circle(current, center, axis, level, radius):
    """Point on the pin circle at the requested height, least bend from current."""
    axis = np.asarray(axis, float)
    amp = math.sqrt(max(0., 1. - float(axis[1]) ** 2))
    rel = current - center
    up = rel - (rel @ axis) * axis
    norm = np.linalg.norm(up)
    if norm < 1e-9:
        up = np.cross(axis, [0., 0., 1.])
        if np.linalg.norm(up) < 1e-9:
            up = np.cross(axis, [1., 0., 0.])
        norm = np.linalg.norm(up)
    up = up / max(norm, 1e-9)
    if amp < 1e-9:
        return center + radius * up
    k = (level - center[1]) / max(float(radius), 1e-9)
    side = np.cross(axis, up)
    phase = math.atan2(float(side[1]), float(up[1]))
    if abs(k) >= amp:
        angle = phase if k > 0 else phase + math.pi
    else:
        delta = math.acos(max(-1., min(1., k / amp)))
        angles = (phase - delta, phase + delta)
        angle = min(angles, key=lambda a: abs((a + math.pi) % (2. * math.pi) - math.pi))
    return center + radius * (math.cos(angle) * up + math.sin(angle) * side)


def _rotate_bone(rest, root, quat, joint, parent, weight, targets, limit, level=False):
    """Rotate only the parent bone so the locked joint reaches its target."""
    from .correction import fk, PARENTS
    n = len(root)
    maximum = 0.
    limited = 0
    for first in range(0, n, 512):
        last = min(n, first + 512)
        w = weight[first:last]
        if not w.any():
            continue
        positions, global_r = fk(rest, root[first:last], quat[first:last])
        local = Rotation.from_quat(quat[first:last, :, [1, 2, 3, 0]].reshape(-1, 4)).as_matrix().reshape(last - first, 22, 3, 3)
        pivot = positions[:, parent]
        current = positions[:, joint] - pivot
        desired = targets[first:last] - pivot
        ok = (w > 0) & (np.linalg.norm(current, axis=1) > 1e-6) & (np.linalg.norm(desired, axis=1) > 1e-6)
        if ok.any() and level:
            placed = np.array(positions[:, joint], float)
            for index in np.flatnonzero(ok):
                placed[index] = _level_sphere(positions[index, joint], pivot[index],
                                              targets[first + index, 1], np.linalg.norm(current[index]))
            desired = placed - pivot
        if ok.any():
            turn = _turns(current, desired, ok)
            angle = Rotation.from_matrix(turn[ok]).as_rotvec()
            scale = np.minimum(1., limit / np.maximum(np.linalg.norm(angle, axis=1), 1e-12))
            limited += int((scale < 1).sum())
            turn[:] = np.eye(3)
            turn[ok] = Rotation.from_rotvec(angle * (scale * w[ok])[:, None]).as_matrix()
            grand = PARENTS[parent]
            desired_global = turn @ global_r[:, parent]
            local[:, parent] = desired_global if grand < 0 else global_r[:, grand].swapaxes(-1, -2) @ desired_global
            quat[first:last] = Rotation.from_matrix(local.reshape(-1, 3, 3)).as_quat().reshape(last - first, 22, 4)[..., [3, 0, 1, 2]]
        # A ground lock promises the floor height; a stale horizontal anchor
        # must not be reported as a failure to reach the floor.
        positions, _ = fk(rest, root[first:last], quat[first:last])
        error = np.abs(positions[:, joint, 1] - targets[first:last, 1])
        maximum = max(maximum, float(error[w > 0].max(initial=0.)))
    return maximum, limited


def _two_bone(rest, root, quat, side, weight, chain, targets=None, pins=None, level=False):
    """Two-bone solve: place the middle joint, keep the distal joint pinned.

    `targets` is where the middle joint should go (the correction floor for a
    knee or elbow). Without it the middle joint stays as close as possible to
    where it already is, which is what restores a planted limb after the root
    moved. Only the two bones that carry the chain rotate, so the foot (below
    the ankle) or the hand (below the wrist) keeps its world pose exactly and
    its own lock is not disturbed.
    """
    from .correction import fk, PARENTS
    parent, joint, distal = chain
    n = len(root)
    v1 = rest[joint] - rest[parent]
    v2 = rest[distal] - rest[joint]
    length1 = float(np.linalg.norm(v1))
    length2 = float(np.linalg.norm(v2))
    reach = length1 + length2
    for first in range(0, n, 512):
        last = min(n, first + 512)
        w = weight[first:last]
        if not (w > 0).any():
            continue
        positions, global_r = fk(rest, root[first:last], quat[first:last])
        root_joint = positions[:, parent]
        middle = positions[:, joint]
        pin = positions[:, distal] if pins is None else pins[first:last]
        target = middle if targets is None else targets[first:last]
        offset = pin - root_joint
        distance = np.linalg.norm(offset, axis=1)
        axis = offset / np.maximum(distance, 1e-9)[:, None]
        # Circle of middle-joint positions that keep both bone lengths and the
        # pinned distal joint; closest point on it to the requested target.
        clamped = np.minimum(distance, reach * .9995)
        along = (length1 ** 2 - length2 ** 2 + clamped ** 2) / (2 * np.maximum(clamped, 1e-9))
        radius = np.sqrt(np.maximum(length1 ** 2 - along ** 2, 0.))
        center = root_joint + axis * along[:, None]
        wanted = target - center
        wanted = wanted - (wanted * axis).sum(1)[:, None] * axis
        current = middle - center
        current = current - (current * axis).sum(1)[:, None] * axis
        fallback = np.where(np.linalg.norm(current, axis=1)[:, None] > 1e-7, current,
                            np.cross(axis, np.array([0., 1., 0.])))
        weak = np.linalg.norm(fallback, axis=1) < 1e-7
        fallback[weak] = np.cross(axis[weak], np.array([1., 0., 0.]))
        wanted_norm = np.linalg.norm(wanted, axis=1)
        # Aim at the floor target; fall back to the existing bend side only when
        # the target sits on the pivot axis and the direction is undefined.
        direction = np.where(wanted_norm[:, None] > 1e-7, wanted, fallback)
        direction = direction / np.maximum(np.linalg.norm(direction, axis=1), 1e-9)[:, None]
        placed = center + radius[:, None] * direction
        straight = distance > reach * .9995
        placed = np.where(straight[:, None], root_joint + axis * length1, placed)
        if level and targets is not None:
            held = np.flatnonzero(w > 0)
            for index in held:
                placed[index] = _level_circle(middle[index], center[index], axis[index],
                                              targets[first + index, 1], radius[index])
                if straight[index]:
                    placed[index] = root_joint[index] + axis[index] * length1
        turn1 = _turns(middle - root_joint, placed - root_joint, (w > 0) & (np.linalg.norm(placed - root_joint, axis=1) > 1e-6))
        new_parent = turn1 @ global_r[:, parent]
        # The bone from the middle joint to the pinned joint is driven by the
        # middle joint's own rotation; the pinned joint itself never rotates.
        segment = np.einsum('nij,j->ni', global_r[:, joint], v2)
        goal = pin - placed
        turn2 = _turns(segment, goal, (w > 0) & (np.linalg.norm(goal, axis=1) > 1e-6))
        new_joint = turn2 @ global_r[:, joint]
        new_parent = _blend(global_r[:, parent], new_parent, w)
        new_joint = _blend(global_r[:, joint], new_joint, w)
        local = Rotation.from_quat(quat[first:last, :, [1, 2, 3, 0]].reshape(-1, 4)).as_matrix().reshape(last - first, 22, 3, 3)
        grand = PARENTS[parent]
        from_parent = new_parent if grand < 0 else global_r[:, grand].swapaxes(-1, -2) @ new_parent
        local[:, parent] = from_parent
        local[:, joint] = new_parent.swapaxes(-1, -2) @ new_joint
        # Counter-rotate the pinned joint itself so the foot or hand below it
        # keeps the world orientation its own lock published.
        local[:, distal] = new_joint.swapaxes(-1, -2) @ global_r[:, distal]
        quat[first:last] = Rotation.from_matrix(local.reshape(-1, 3, 3)).as_quat().reshape(last - first, 22, 4)[..., [3, 0, 1, 2]]


def _positions(rest, root, quat):
    from .correction import fk
    n = len(root)
    points = np.empty((n, 22, 3))
    for first in range(0, n, 512):
        last = min(n, first + 512)
        points[first:last] = fk(rest, root[first:last], quat[first:last])[0]
    return points


def _hips(rest, root, quat, active, anchors, weight, cfg, foot_active, hand_active):
    """Translate the root, then re-solve every planted leg and palm-locked arm."""
    from .correction import fk
    n = len(root)
    before = _positions(rest, root, quat)
    drop = np.zeros((n, 2))
    for first in range(0, n, 512):
        last = min(n, first + 512)
        positions, _ = fk(rest, root[first:last], quat[first:last])
        for side, joint in enumerate(cfg['joints']):
            drop[first:last, side] = (anchors[first:last, side, 1] - positions[:, joint, 1]) * weight[first:last, side]
    count = (np.abs(drop) > 0).sum(1)
    delta = np.clip(np.where(count > 0, drop.sum(1) / np.maximum(count, 1), 0.), -cfg['limit'], cfg['limit'])
    root[:, 1] += delta
    limited = int((np.abs(delta) >= cfg['limit'] - 1e-9).sum())
    # Root motion carries the feet and hands with it: put each planted contact
    # back with the leg or arm chain that owns it, so both locks hold at once.
    for side in (0, 1):
        if foot_active is not None and (foot_active[:, side] & (weight[:, side] > 0)).any():
            _two_bone(rest, root, quat, side, weight[:, side] * foot_active[:, side],
                      cfg['legs'][side], targets=None, pins=before[:, cfg['legs'][side][2]])
        if hand_active is not None and (hand_active[:, side] & (weight[:, side] > 0)).any():
            _two_bone(rest, root, quat, side, weight[:, side] * hand_active[:, side],
                      cfg['arms'][side], targets=None, pins=before[:, cfg['arms'][side][2]])
    return float(np.abs(delta).max(initial=0.)), limited


def _limb(rest, root, quat, cfg, active, anchors, weight, distal_active):
    """Knee or elbow: reach the floor while keeping a locked distal contact."""
    from .correction import fk
    maximum = 0.
    limited = 0
    n = len(root)
    for side in (0, 1):
        w = weight[:, side]
        if not (w > 0).any():
            continue
        pinned = np.zeros(n, bool) if distal_active is None else np.asarray(distal_active[:, side], bool)
        free = w * (~pinned)
        held = w * pinned
        if free.any():
            error, count = _rotate_bone(rest, root, quat, cfg['joints'][side], cfg['parents'][side],
                                        free, anchors[:, side], cfg['limit'], level=True)
            maximum = max(maximum, error)
            limited += count
        if (held > 0).any():
            _two_bone(rest, root, quat, side, held, (cfg['parents'][side], cfg['joints'][side],
                     cfg['distal'][side]), targets=anchors[:, side], level=True)
        positions, _ = fk(rest, root, quat)
        error = np.abs(positions[:, cfg['joints'][side], 1] - anchors[:, side, 1])
        maximum = max(maximum, float(error[w > 0].max(initial=0.)))
    return maximum, limited


def _limb_shortfall(rest, root, quat, plans):
    """Pelvis drop a locked knee or elbow still needs to reach its floor."""
    n = len(root)
    drop = np.zeros(n)
    full = np.zeros(n, bool)
    if not any(plans[index] is not None for index in (0, 1)):
        return drop, full
    positions = _positions(rest, root, quat)
    for index in (0, 1):
        planned = plans[index]
        if planned is None:
            continue
        cfg = planned['cfg']
        for side, joint in enumerate(cfg['joints']):
            held = planned['weight'][:, side] >= 1.
            if not held.any():
                continue
            gap = positions[:, joint, 1] - planned['anchors'][:, side, 1]
            drop = np.where(held, np.maximum(drop, gap), drop)
            full |= held
    hip = plans[2]
    if hip is not None:
        # A hip lock already owns the pelvis height at its own frames.
        room = np.full(n, np.inf)
        for side, joint in enumerate(hip['cfg']['joints']):
            held = hip['weight'][:, side] >= 1.
            if held.any():
                room = np.where(held, np.minimum(
                    room, np.maximum(positions[:, joint, 1] - hip['anchors'][:, side, 1], 0.)), room)
        drop = np.minimum(drop, room)
    drop[drop < .003] = 0.
    return drop, full


def _drop_for_limbs(rest, root, quat, plans, foot_active, hand_active, fps, limit=.25):
    """Lower the pelvis until an over-high knee or elbow reaches its floor.

    The knee/elbow chain alone cannot reach the floor when its hip is too high:
    a planted foot fixes the ankle and the thigh length fixes the rest. The
    planted feet and palms are restored with the same two-bone solve the hip
    lock uses, then the knee/elbow pass runs again, so both locks hold at once.
    """
    n = len(root)
    offset = np.zeros(n)
    chains = LIMBS[2]
    for _ in range(3):
        drop, _ = _limb_shortfall(rest, root, quat, plans)
        if not drop.any():
            break
        drop = gaussian_filter1d(drop, max(.5, fps * .05), mode='nearest')
        hip = plans[2]
        if hip is not None:
            room = np.full(n, np.inf)
            for side, joint in enumerate(hip['cfg']['joints']):
                held = hip['weight'][:, side] >= 1.
                if held.any():
                    room = np.where(held, np.minimum(
                        room, np.maximum(_positions(rest, root, quat)[:, joint, 1] - hip['anchors'][:, side, 1], 0.)), room)
            drop = np.minimum(drop, room)
        drop = np.clip(drop, 0., np.maximum(limit - offset, 0.))
        if drop.max(initial=0.) < .001:
            break
        before = _positions(rest, root, quat)
        root[:, 1] -= drop
        moved = drop > .0005
        for side in (0, 1):
            # Both feet keep their world position, not only the locked ones:
            # lowering the pelvis must not drive the other foot into the floor.
            chain = chains['legs'][side]
            weight = moved.astype(float)
            if weight.any():
                _two_bone(rest, root, quat, side, weight, chain, targets=None,
                          pins=before[:, chain[2]])
            if hand_active is not None:
                chain = chains['arms'][side]
                weight = (np.asarray(hand_active[:, side], bool) & moved).astype(float)
                if weight.any():
                    _two_bone(rest, root, quat, side, weight, chain, targets=None,
                              pins=before[:, chain[2]])
        for index in (0, 1):
            planned = plans[index]
            if planned is not None and planned['active'].any():
                _limb(rest, root, quat, planned['cfg'], planned['active'], planned['anchors'],
                      planned['weight'], foot_active if index == 0 else hand_active)
        offset += drop
    return float(offset.max(initial=0.))


def apply(rest, root, quat, fps, mode, floor, preset, manual=None, options=None,
          foot_active=None, hand_active=None, emit=lambda *a, **k: None):
    """Plan and solve every enabled ground lock; leaves disabled limbs untouched."""
    options = options or {}
    enabled = [bool(options.get(key, False)) for key in OPTIONS]
    if not any(enabled) or len(root) < 2:
        return _empty()
    n = len(root)
    report = _empty()
    joints = set()
    manual = list(manual) if manual is not None else None
    entry = _positions(rest, root, quat)
    plans = [None] * len(LIMBS)
    for index, cfg in enumerate(LIMBS):
        if not enabled[index]:
            continue
        emit('progress', stage='correct', phase='ground_locks', current=index, total=len(LIMBS),
             message='Motion Correction: stabilizing ' + cfg['name'] + ' contacts')
        points = entry[:, list(cfg['joints'])]
        # Manual timing arrives as the six ground-lock tracks (knees, elbows, hips).
        tracks = manual[2 * index:2 * index + 2] if manual is not None and len(manual) == 6 else None
        active, anchors, segments, automatic = plan(points, fps, mode, floor, tracks, cfg['offset'])
        report['automatic'][2 * index:2 * index + 2] = automatic
        for segment in segments:
            report['segments'].append(dict(segment, track=cfg['track'] + segment['side'], limb=cfg['name']))
        if active.any():
            joints.update(cfg['joints'])
            joints.update(cfg['parents'] or ())
        report['contacts'] += int(active.sum())
        plans[index] = dict(cfg=cfg, active=active, anchors=anchors, weight=_weights(active, fps))
    limited = 0
    # Hips first (they move everything), then the limbs whose distal contacts
    # were already locked, so each later pass restores what it must not break.
    if plans[2] and plans[2]['active'].any():
        offset, count = _hips(rest, root, quat, plans[2]['active'], plans[2]['anchors'],
                              plans[2]['weight'], plans[2]['cfg'], foot_active, hand_active)
        report['max_root_offset_m'] = offset
        limited += count
    if plans[0] and plans[0]['active'].any():
        error, count = _limb(rest, root, quat, plans[0]['cfg'], plans[0]['active'], plans[0]['anchors'],
                             plans[0]['weight'], foot_active)
        report['max_error_m'] = max(report['max_error_m'], error)
        limited += count
    if plans[1] and plans[1]['active'].any():
        error, count = _limb(rest, root, quat, plans[1]['cfg'], plans[1]['active'], plans[1]['anchors'],
                             plans[1]['weight'], hand_active)
        report['max_error_m'] = max(report['max_error_m'], error)
        limited += count
    # A knee or elbow held by a planted foot or palm cannot reach the floor
    # when the pelvis is too high. Lower the pelvis by the measured gap and
    # restore every planted contact, so the requested floor lock is what wins.
    if any(plans[index] is not None and plans[index]['active'].any() for index in (0, 1)):
        report['pelvis_drop_for_limbs_m'] = _drop_for_limbs(rest, root, quat, plans, foot_active, hand_active, fps)
        report['max_root_offset_m'] = max(report['max_root_offset_m'], report['pelvis_drop_for_limbs_m'])
    # Published result: hip heights and distal contacts measured after every pass.
    report['max_error_m'] = 0.
    final = _positions(rest, root, quat)
    for planned in plans:
        if planned is None or not planned['active'].any():
            continue
        cfg, active, anchors, weight = planned['cfg'], planned['active'], planned['anchors'], planned['weight']
        if cfg['kind'] == 'root':
            for side, joint in enumerate(cfg['joints']):
                mask = weight[:, side] >= 1.
                if mask.any():
                    error = np.abs(final[mask, joint, 1] - anchors[mask, side, 1])
                    report['max_error_m'] = max(report['max_error_m'], float(error.max(initial=0.)))
        else:
            for side, joint in enumerate(cfg['joints']):
                mask = weight[:, side] >= 1.
                if mask.any():
                    error = np.abs(final[mask, joint, 1] - anchors[mask, side, 1])
                    report['max_error_m'] = max(report['max_error_m'], float(error.max(initial=0.)))
    for kind, active in (('foot', foot_active), ('hand', hand_active)):
        if active is None:
            continue
        for side, joint in enumerate((7, 8) if kind == 'foot' else (20, 21)):
            local = active[:, side] & any(planned['weight'][:, side].any() for planned in plans if planned is not None)
            if np.any(local):
                shift = np.linalg.norm(final[local, joint] - entry[local, joint], axis=1)
                report['max_contact_shift_m'] = max(report['max_contact_shift_m'], float(shift.max(initial=0.)))
    if report['joints'] or joints:
        moved = np.linalg.norm(final - entry, axis=2)
        report['max_joint_move_m'] = float(moved[:, sorted(joints)].max(initial=0.)) if joints else 0.
    report['joints'] = sorted(joints)
    if limited:
        report['warning'] = ' '.join(filter(None, (report['warning'],
            'Some ground locks reached their movement limit; check timing.')))
    if report['max_error_m'] > .01:
        report['warning'] = ' '.join(filter(None, (report['warning'],
            'Some ground locks could not reach the floor; check bone length and timing.')))
    if report['max_contact_shift_m'] > .005:
        report['warning'] = ' '.join(filter(None, (report['warning'],
            'A ground lock had to move a planted foot or hand; review the overlapping timings.')))
    return report
