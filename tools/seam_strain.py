"""Seam strain: how much a joint's skin shears, and the roll that stops it.

A joint cap is skinned between two bones -- on this character the purple `M_Joints` sleeves
are the caps at every joint, and they are dominated by the finger knuckles. Twisting one bone
about its own axis by the wrong angle shears that blend, and edge length is fixed in rest, so
linear blend skinning turns every candidate angle into a measurable distortion.

This is the one implementation of that measurement. `strain_roll` returns the extra roll of
`target` that minimises strain across one seam, together with the strain at the pose as it
currently stands (candidate angle 0), which is what a disconnected joint reads as.

    rho, info = strain_roll(mesh, arm, rig, result, "DEF-f_index.02.L",
                            neighbour="DEF-f_index.01.L", material=1, curve=True)

`strain_pct_at_*` are RMS, `strain_p95_at_*` the 95th percentile: the RMS alone rises with a
sleeve's shortest crease edges, the percentile shows whether the seam as a whole is sheared.
"""

import math

import numpy as np
from mathutils import Matrix, Vector

import mocap52


def material_verts(mesh, material):
    """Vertex indices whose faces use `material` (one slot index or an iterable of them)."""
    if material is None:
        return None
    want = {material} if isinstance(material, int) else set(material)
    return {v for p in mesh.data.polygons if p.material_index in want for v in p.vertices}


def strain_roll(mesh, arm, rig, result, target, frames=(1, 15, 30, 45, 60, 75, 90, 104),
                step=5.0, neighbour=None, curve=False, material=None):
    """The roll that lets a joint cap sit continuously: minimise blend strain in its band.

    A cap like the clavicle's is skinned between its own bone and its neighbours. Twisting it
    by the wrong angle shears that blend -- which is what "sunk into the chest" looks like --
    and a *facing* cannot be measured on a cap, because a cap has none. Edge length, however,
    is fixed in rest, so linear blend skinning with the real weights turns every candidate
    angle into a measurable distortion, and the minimum is the angle that keeps the cap
    attached to the surface around it.

    `material` restricts the band to the faces of one material slot (or several), so a joint's
    own sleeve can be measured on its own. Returns (rho_deg, evidence); rho is the rotation of
    `target` about its own axis *on top of* the poses in `result`, so rho 0 is the pose as it
    stands and `strain_pct_at_zero` is its strain.
    """
    idx = {n: i for i, n in enumerate(rig["names"])}
    if target not in idx:
        return 0.0, dict(note="no such bone")
    allowed = material_verts(mesh, material)
    mw_inv = rig["matrix_world"].inverted()
    to_arm = mw_inv @ mesh.matrix_world
    co = np.array([(to_arm @ v.co)[:] for v in mesh.data.vertices])
    gname = {g.index: g.name for g in mesh.vertex_groups}
    weights = [[(gname[g.group], float(g.weight)) for g in v.groups
                if g.group in gname and g.weight > 0.02] for v in mesh.data.vertices]
    band = {i for i, w in enumerate(weights) if any(n == target for n, _ in w)}
    if neighbour:
        # A limb's own band mixes two seams -- the elbow and the wrist -- and the wrist, where
        # the hand's roll is already settled, then dominates the answer. Restrict to the seam
        # in question: the skin shared with that one neighbour, which is the surface a wrong
        # twist at *this* joint shears.
        band = {i for i in band if any(n == neighbour for n, _ in weights[i])}
    if allowed is not None:
        band &= allowed
    # Include the 1-ring around it. A joint cap's own edges are rigid under its own roll, so a
    # band that stops at the cap cannot see the very thing at issue -- the seam between the cap
    # and the surface it is stitched into (the pec surface here is partly skinned to the
    # clavicle, and moves 44 mm with it). The seam edges are what a wrong roll shears.
    ring = set(band)
    for a, b in ((e.vertices[0], e.vertices[1]) for e in mesh.data.edges):
        if a in ring or b in ring:
            ring.update((a, b))
    if allowed is not None:
        ring &= allowed
    band = sorted(ring)
    bset = set(band)
    edges = [(a, b) for a, b in ((e.vertices[0], e.vertices[1]) for e in mesh.data.edges)
             if a in bset and b in bset]
    if len(band) < 8 or len(edges) < 8:
        return 0.0, dict(band_verts=len(band), edges=len(edges), note="band too small")

    rest = {n: arm.data.bones[n].matrix_local.copy() for n in rig["names"]}
    head = rest[target].to_translation()
    r3 = rest[target].to_3x3().normalized()
    slot = {v: k for k, v in enumerate(band)}
    ea = np.array([slot[a] for a, _ in edges])
    eb = np.array([slot[b] for _, b in edges])
    cb = co[band]
    cb_h = np.hstack([cb, np.ones((len(cb), 1))])
    rest_len = np.linalg.norm(cb[ea] - cb[eb], axis=1)

    # per sample frame: everything except the target bone, plus the target's weight per vertex
    data = []
    for f in frames:
        t = max(0, min(f, result["rot"].shape[0])) - 1
        D, mw_r = {}, np.array(rig["rot_world"])
        for n in rig["names"]:
            i = idx[n]
            m = Matrix([list(row) + [0.0] for row in mw_r.T @ np.array(result["rot"][t, i])]
                       + [[0.0, 0.0, 0.0, 1.0]])
            m.translation = Vector(mw_inv @ Vector(result["head"][t, i]))
            D[n] = m @ rest[n].inverted()
        base = np.zeros((len(cb), 3))
        tw = np.zeros(len(cb))
        for v in band:
            k = slot[v]
            for n, w in weights[v]:
                if n == target:
                    tw[k] += w
                else:
                    base[k] += w * np.array((D[n] @ Vector(co[v]))[:])
        data.append((base, tw, D[target]))

    def detail(deg):
        """(rms %, 95th-percentile %): a sleeve's shortest crease edges make an RMS alone
        jump, so the percentile is what says whether the whole seam is sheared."""
        rot = Matrix(mocap52._rot_y(math.radians(deg)).tolist()).to_4x4()
        c_h = (Matrix.Translation(head) @ (r3 @ rot.to_3x3() @ r3.transposed()).to_4x4()
               @ Matrix.Translation(-head))
        total, errs = 0.0, []
        for base, tw, Dt in data:
            moved = (c_h @ Dt)
            p = base + tw[:, None] * (np.array([(moved @ Vector(q))[:] for q in cb_h]))[:, :3]
            d = np.linalg.norm(p[ea] - p[eb], axis=1)
            rel = d / rest_len - 1.0
            total += float(np.mean(rel ** 2))
            errs.append(rel)
        return (100.0 * math.sqrt(total / len(data)),
                100.0 * float(np.percentile(np.abs(np.concatenate(errs)), 95)))

    def strain(deg):
        return detail(deg)[0]

    grid = np.arange(-180.0, 180.0, step)
    scores = [(strain(a), float(a)) for a in grid]
    best_score, best = min(scores)
    for fine in (1.0, 0.2, 0.05):                     # refine around the coarse minimum
        cand = [(strain(best + d), best + d) for d in (-fine, fine)]
        s, a = min(cand)
        if s < best_score:
            best_score, best = s, a
    curves = {a: strain(a) for a in (0.0, 110.0, -110.0)}
    p95_zero, p95_min = detail(0.0)[1], detail(best)[1]
    extra = {}
    if curve:
        extra["curve"] = " ".join("%d:%.1f" % (a, s) for s, a in scores if round(a) % 15 == 0)
    return best, dict(band_verts=len(band), edges=len(edges), frames=list(frames),
                      material_verts=(len(allowed) if allowed is not None else None),
                      strain_p95_at_zero=p95_zero, strain_p95_at_min=p95_min,
                      strain_pct_at_min=best_score, strain_pct_at_zero=curves[0.0],
                      strain_pct_at_plus110=curves[110.0],
                      strain_pct_at_minus110=curves[-110.0],
                      strain_pct_at_min_plus20=strain(best + 20.0),
                      strain_pct_at_min_minus20=strain(best - 20.0), **extra)
