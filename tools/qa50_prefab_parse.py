"""Independent parse of Levels/Basic/Basic.prefab: entity tree, parents, assets, hashes."""

import hashlib
import json
import pathlib
import re

P = pathlib.Path("/home/zero/O3DE/Projects/Test/Levels/Basic/Basic.prefab")
print("prefab", P.stat().st_size, "B", hashlib.sha256(P.read_bytes()).hexdigest())
d = json.loads(P.read_text())
ent_root = d["Entities"]
print("Entities keys", list(ent_root))
print("ContainerEntity", ent_root.get("ContainerEntity"))
ents = ent_root["Entities"]
print("entities", len(ents))


def comps(e):
    out = {}
    for c in e.get("Components", []):
        t = c.get("$type", "")
        out[t.split("::")[-1].split("}")[0].strip()] = c
    return out


def parent_of(e):
    c = comps(e).get("TransformComponent")
    if not c:
        return "NO-TRANSFORM"
    par = c.get("Parent Entity")
    if isinstance(par, str):
        return par
    if isinstance(par, dict):
        return par.get("id", json.dumps(par)[:40])
    return repr(par)


for e in ents:
    c = comps(e)
    name = c.get("EditorEntitySortComponent", {}).get("Entity Name") or e.get("Name") or "?"
    print(f"  {e['Id']:>16} | {name!r:40} | parent {parent_of(e)} | children {len(e.get('Children', []))}")

raw = P.read_text()
for asset in ("cam2_cam3_fused_52.actor", "fused52.animgraph", "fused52.motionset"):
    print("asset", asset, "present:", asset.lower() in raw.lower())
for m in sorted({m for m in re.findall(r'"[^"]*mocap52[^"]*"', raw, re.I)}):
    print("  ref", m)

# the Fused52 entity in full
for e in ents:
    c = comps(e)
    name = c.get("EditorEntitySortComponent", {}).get("Entity Name", "")
    if "Fused" in name or "fused" in json.dumps(e).lower():
        print("\n--- Fused52 entity", e["Id"], "---")
        for t, cc in c.items():
            keep = {k: v for k, v in cc.items() if k in ("Entity Name", "Components", "Parent Entity", "Children", "Id")}
            print("   comp", t, json.dumps(keep)[:220])
