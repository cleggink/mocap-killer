"""Audit every joint seam for twist, on the character's purple joint sleeves.

The character has two materials: `M_Main` (bronze plate) and `M_Joints` (purple). The purple
one *is* the joint hardware -- the sleeves and knuckles that sit across every joint seam, and
it is dominated by the finger bones. A joint whose roll is disconnected from its neighbour
shears that sleeve, and shear is measurable: edge length is fixed in rest, so linear blend
skinning with the real weights turns each candidate relative roll into a distortion figure.

For every bone with a parent this prints, for the purple band shared with that parent:

  strain now    shear (RMS edge-length error, %) with the take as it stands
  best delta    the extra roll of this bone that minimises it (0 = the joint is settled)
  strain best   what it falls to
  spread(+/-)   strain 20 deg either side of the minimum: how sharp the answer is, i.e. how
                much to trust it (a near-cylinder is flat and its minimum means little)

    blender -b --factory-startup --python tools/twist_audit.py -- \
        --take out/mocap52/fbx_bake_fix5 [--step 15] [--bones DEF-hand.L,DEF-hand.R] \
        [--all-materials] [--out out/mocap52/fbx_bake_fix5/twist_audit.json]

Writes nothing into the take unless --out names a path.
"""

import colorsys
import json
import os
import sys
from collections import defaultdict

import bpy

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import anatomy                                                      # noqa: E402
import build_mocap52 as B                                           # noqa: E402
import mocap52                                                      # noqa: E402
from seam_strain import strain_roll                                 # noqa: E402

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []


def opt(flag, default):
    return argv[argv.index(flag) + 1] if flag in argv else default


def _rel(deg):
    """An angle folded into -180..180, which is the range a twist is read in."""
    d = float(deg) % 360.0
    return d - 360.0 if d > 180.0 else d


TAKE = opt("--take", "out/mocap52/fbx_bake_fix5")
STEP = float(opt("--step", "15.0"))
BONES = {v for v in opt("--bones", "").split(",") if v}
ALL_MATS = "--all-materials" in argv
OUT = opt("--out", os.path.join(TAKE, "twist_audit.json"))
FRAMES = (1, 30, 60, 90, 104)

# --- 1) the take as it stands -----------------------------------------------------------
B.clean_scene()
scene = bpy.context.scene
scene.render.fps, scene.render.fps_base = 30, 1.0
report = json.load(open(os.path.join(TAKE, "report.json")))
# the take's own transfer setting: 1 carries the source's twist, 0 is swing only
TAKE_ROLL = float(report.get("transfer_roll", 1.0))
TAKE_BASE = bool(report.get("transfer_twist_base", False))
take = mocap52.read_bvh(B.BVH)
arm, mesh = B.load_rig(B.CATALOG)
rig = B.rig_arrays(arm)
result = mocap52.transfer(take, rig, roll=TAKE_ROLL, verbose=False, twist_base=TAKE_BASE)
rolls = {n: float(report["anatomy"]["applied_deg"].get(n, 0.0)) for n in rig["names"]}
applied = anatomy.apply_rolls(result["rot"], rig["names"], rolls)
moved = 0.0
for j in range(len(rig["names"])):
    before = result["rot"][:, j] @ anatomy.AXIS
    after = applied[:, j] @ anatomy.AXIS
    moved = max(moved, float(((before - after) ** 2).sum(1).max() ** 0.5))
result["rot"] = applied
print("TAKE %s: %d frames, transfer roll %.2f, rest twist %s, rolls of every bone as baked; "
      "bone directions moved %.2e"
      % (TAKE, int(result["frames"]), TAKE_ROLL,
         "removed per bone" if TAKE_BASE else "carried", moved), flush=True)

# --- 2) the materials: which ones are purple, and which bones they cover ----------------
gname = {g.index: g.name for g in mesh.vertex_groups}
weight = [dict() for _ in mesh.data.vertices]
for i, v in enumerate(mesh.data.vertices):
    for g in v.groups:
        if g.group in gname and g.weight > 0.02:
            weight[i][gname[g.group]] = float(g.weight)
mat_verts = defaultdict(set)
mat_faces = defaultdict(int)
for p in mesh.data.polygons:
    mat_faces[p.material_index] += 1
    for v in p.vertices:
        mat_verts[p.material_index].add(v)


def base_colour(mat):
    if mat is not None and mat.use_nodes:
        for n in mat.node_tree.nodes:
            if n.type == "BSDF_PRINCIPLED" and "Base Color" in n.inputs:
                return tuple(n.inputs["Base Color"].default_value)[:3]
    return tuple(mat.diffuse_color)[:3] if mat is not None else (0.0, 0.0, 0.0)


def dominant(vset, limit=8):
    tot = defaultdict(float)
    for i in vset:
        for n, w in weight[i].items():
            tot[n] += w
    s = sum(tot.values()) or 1.0
    return [(n, round(100.0 * w / s, 1)) for n, w in
            sorted(tot.items(), key=lambda kv: -kv[1])[:limit]]


materials, purple = {}, []
print("\nMATERIALS", flush=True)
for mi, mat in enumerate(mesh.data.materials):
    c = base_colour(mat)
    h, s, v = colorsys.rgb_to_hsv(*c)
    hue = 360.0 * h
    is_purple = 230.0 <= hue <= 335.0 and s > 0.25 and v > 0.15
    materials[mi] = dict(name=mat.name if mat else None, rgb=[round(x, 3) for x in c],
                         hue_deg=round(hue, 1), purple=is_purple,
                         faces=mat_faces.get(mi, 0), verts=len(mat_verts.get(mi, ())),
                         dominant=dominant(mat_verts.get(mi, ())))
    if is_purple:
        purple.append(mi)
    print("  [%d] %-10s rgb %s  hue %5.1f deg  %s  %d faces / %d verts"
          % (mi, materials[mi]["name"], materials[mi]["rgb"], hue,
             "PURPLE" if is_purple else "not purple", materials[mi]["faces"],
             materials[mi]["verts"]), flush=True)
    print("        skinned by: %s"
          % ", ".join("%s %.0f%%" % (n, w) for n, w in materials[mi]["dominant"]), flush=True)
material_filter = None if ALL_MATS else (purple or None)
print("  auditing the band of %s"
      % ("every material" if material_filter is None
         else "material slot(s) %s (%s)" % (material_filter,
                                            ", ".join(materials[m]["name"]
                                                      for m in material_filter))), flush=True)

# --- 3) one seam per bone, measured on that band ---------------------------------------
rows = []
print("\nJOINT SEAMS  purple band shared with the parent: strain now, and the roll that "
      "settles it", flush=True)
print("  %-18s %-18s %6s %8s %9s %9s %8s"
      % ("bone", "parent", "verts", "strain%", "best d", "strain%m", "spread"), flush=True)
for bone in arm.data.bones:
    name = bone.name
    if BONES and name not in BONES:
        continue
    par = bone.parent.name if bone.parent is not None else None
    if par not in rig["names"]:
        par = None
    rel_now = None if par is None else _rel(rolls[name] - rolls[par])
    rho, info = strain_roll(mesh, arm, rig, result, name, neighbour=par, material=material_filter,
                            step=STEP, curve=True, frames=FRAMES)
    if "note" in info:
        rows.append(dict(bone=name, parent=par, note=info["note"],
                         band_verts=info.get("band_verts", 0), edges=info.get("edges", 0)))
        print("  %-18s %-18s %6d  %s" % (name, par, info.get("band_verts", 0), info["note"]),
              flush=True)
        continue
    spread = 0.5 * (info["strain_pct_at_min_plus20"] + info["strain_pct_at_min_minus20"]) \
        - info["strain_pct_at_min"]
    row = dict(bone=name, parent=par, band_verts=info["band_verts"], edges=info["edges"],
               rel_now_deg=round(rel_now, 2) if rel_now is not None else None,
               best_delta_deg=round(rho, 2),
               rel_at_min_deg=round(_rel(rel_now + rho), 2) if rel_now is not None else None,
               strain_pct_now=round(info["strain_pct_at_zero"], 2),
               strain_pct_min=round(info["strain_pct_at_min"], 2),
               p95_now=round(info.get("strain_p95_at_zero", 0.0), 2),
               p95_min=round(info.get("strain_p95_at_min", 0.0), 2),
               spread_20_deg=round(spread, 2),
               curve=info.get("curve"))
    rows.append(row)
    print("  %-18s %-18s %6d %8.2f %+9.2f %9.2f %8.2f"
          % (name, par, info["band_verts"], info["strain_pct_at_zero"], rho,
             info["strain_pct_at_min"], spread), flush=True)

# --- 4) the verdict: worst seams now, and the ones furthest from their own minimum ------
real = [r for r in rows if "strain_pct_now" in r and r["band_verts"] >= 8]
worst = sorted(real, key=lambda r: -r["strain_pct_now"])
gaps = sorted(real, key=lambda r: -abs(r["best_delta_deg"]))
print("\nWORST SEAMS NOW  (strain at the pose as baked)", flush=True)
for r in worst[:10]:
    print("  %-18s rms %6.2f%%  p95 %6.2f%%  best delta %+8.2f deg  -> rms %6.2f%%  "
          "(spread %.2f)"
          % (r["bone"], r["strain_pct_now"], r.get("p95_now", 0.0), r["best_delta_deg"],
             r["strain_pct_min"], r["spread_20_deg"]), flush=True)
print("\nFURTHEST FROM THEIR OWN MINIMUM  (the twist that is still open)", flush=True)
for r in gaps[:10]:
    print("  %-18s best delta %+8.2f deg  (rel now %+8.2f -> %+8.2f)  strain %6.2f%% -> %5.2f%%"
          % (r["bone"], r["best_delta_deg"], r["rel_now_deg"] or 0.0,
             r["rel_at_min_deg"] or 0.0, r["strain_pct_now"], r["strain_pct_min"]), flush=True)

if OUT:
    os.makedirs(os.path.dirname(os.path.abspath(OUT)), exist_ok=True)
    with open(OUT, "w") as fh:
        json.dump(dict(take=os.path.abspath(TAKE), frames=FRAMES, step_deg=STEP,
                       materials=materials, material_filter=material_filter,
                       bones=rows), fh, indent=1)
    print("\nwrote %s" % OUT, flush=True)
