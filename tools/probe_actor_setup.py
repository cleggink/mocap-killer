"""Attach EMotionFX components to the probe entity and inspect the result APIs."""
import azlmbr.asset as asset
import azlmbr.bus as bus
import azlmbr.editor as editor
import azlmbr.legacy.general as general

print("AssetId attrs:", [n for n in dir(asset.AssetId) if not n.startswith("_")])
try:
    print("AssetId():", asset.AssetId())
except Exception as exc:
    print("AssetId() ERR", type(exc).__name__, exc)

eid = general.find_editor_entity("ThanosProbe1")
print("entity:", eid, "valid:", eid.IsValid() if eid else None)

def tids(name):
    return list(editor.EditorComponentAPIBus(bus.Broadcast, "FindComponentTypeIdsByEntityType", [name], 1))

for comp in ("Actor", "Simple Motion"):
    try:
        outcome = editor.EditorComponentAPIBus(bus.Broadcast, "AddComponentsOfType", eid, tids(comp))
        print("add", comp, "attrs:", [n for n in dir(outcome) if not n.startswith("_")][:20])
        try:
            print("  success:", outcome.IsSuccess(), "value:", outcome.GetValue())
        except Exception as exc:
            print("  outcome ERR", type(exc).__name__, exc)
    except Exception as exc:
        print("add ERR", comp, type(exc).__name__, exc)
