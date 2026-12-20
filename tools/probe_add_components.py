"""Resolve EMotionFX component type ids and attach them via EditorComponentAPIBus."""
import azlmbr.bus as bus
import azlmbr.editor as editor
from azlmbr.entity import EntityId

def tids(name):
    try:
        return list(editor.EditorComponentAPIBus(bus.Broadcast, "FindComponentTypeIdsByEntityType", [name], 1))
    except Exception as exc:
        print("find ERR", name, type(exc).__name__, exc)
        return []

def show(name):
    out = []
    for u in tids(name):
        try:
            out.append(u.ToString())
        except Exception:
            out.append(repr(u))
    print("TID", name, out)
    return out

for n in ("Mesh", "Actor", "Simple Motion", "Anim Graph", "ZZNotARealComponent"):
    show(n)

eid = EntityId(6240327125805446669)
print("entity valid:", eid.IsValid())
for comp in ("Actor", "Simple Motion"):
    try:
        res = editor.EditorComponentAPIBus(bus.Broadcast, "AddComponentsOfType", eid, tids(comp))
        print("add", comp, "->", res)
    except Exception as exc:
        print("add ERR", comp, type(exc).__name__, exc)
