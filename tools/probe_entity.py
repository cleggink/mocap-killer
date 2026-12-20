"""Probe entity creation + EMotionFX component type ids."""
import azlmbr.bus as bus
import azlmbr.editor as editor
import azlmbr.math as math

def aid(path):
    return bus.Event("AssetCatalogRequestBus", "GetAssetIdByPath", path, math.Uuid(), False)

for path in (
    "characters/thanos/animation/thanos_dropkick.motion",
    "characters/thanos/animation/thanos_dropkick.actor",
    "characters/thanos/thanos.azmodel",
):
    try:
        a = aid(path)
        print("asset", path, "=>", a)
    except Exception as exc:
        print("asset", path, "ERR", type(exc).__name__, exc)

for name in ("Mesh", "Actor", "Simple Motion", "Anim Graph", "AnimGraph", "SimpleMotion"):
    try:
        ids = editor.EditorComponentAPIBus(bus.Broadcast, "FindComponentTypeIdsByEntityType", [name], 1)
        print("component", name, "=>", list(ids))
    except Exception as exc:
        print("component", name, "ERR", type(exc).__name__, exc)

for label, fn in (
    ("EditorEntityContextRequestBus", lambda: bus.Event("EditorEntityContextRequestBus", "CreateEditorEntity")),
    ("ToolsApplicationRequestBus", lambda: editor.ToolsApplicationRequestBus(bus.Broadcast, "CreateNewEntity")),
):
    try:
        eid = fn()
        print("create", label, "=>", eid, "valid:", getattr(eid, "IsValid", lambda: "?")())
    except Exception as exc:
        print("create", label, "ERR", type(exc).__name__, exc)
