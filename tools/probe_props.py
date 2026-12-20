"""List property paths of the Actor / Simple Motion components and resolve asset ids."""
import azlmbr.asset as asset
import azlmbr.bus as bus
import azlmbr.editor as editor
import azlmbr.legacy.general as general
import azlmbr.math as math

def aid(path):
    return asset.AssetCatalogRequestBus(bus.Broadcast, "GetAssetIdByPath", path, math.Uuid(), False)

for path in (
    "characters/thanos/animation/thanos_dropkick.actor",
    "characters/thanos/animation/thanos_dropkick.motion",
    "characters/thanos/thanos.azmodel",
):
    try:
        print("ASSET", path, "=>", aid(path))
    except Exception as exc:
        print("ASSET ERR", path, type(exc).__name__, exc)

eid = general.find_editor_entity("ThanosProbe1")
tids = {n: list(editor.EditorComponentAPIBus(bus.Broadcast, "FindComponentTypeIdsByEntityType", [n], 1))[0]
        for n in ("Actor", "Simple Motion")}

for name, tid in tids.items():
    try:
        comp = editor.EditorComponentAPIBus(bus.Broadcast, "GetComponentOfType", eid, tid)
        pair = comp.GetValue()
        props = editor.EditorComponentAPIBus(bus.Broadcast, "BuildComponentPropertyList", pair)
        print(name, "props:", list(props))
    except Exception as exc:
        print(name, "props ERR", type(exc).__name__, exc)
