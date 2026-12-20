"""Wire the Thanos actor/motion onto an entity and aim the viewport at it.

Run inside the O3DE editor through tools/o3de_agent.py.
"""
import azlmbr.asset as asset
import azlmbr.bus as bus
import azlmbr.editor as editor
import azlmbr.legacy.general as general
import azlmbr.math as math

ACTOR = "characters/thanos/animation/thanos_dropkick.actor"
MOTION = "characters/thanos/animation/thanos_dropkick.motion"
ENTITY_NAME = "ThanosProbe1"


def aid(path):
    return asset.AssetCatalogRequestBus(bus.Broadcast, "GetAssetIdByPath", path, math.Uuid(), False)


def tids(name):
    return list(editor.EditorComponentAPIBus(bus.Broadcast, "FindComponentTypeIdsByEntityType", [name], 1))


actor_id = aid(ACTOR)
motion_id = aid(MOTION)
print("asset ids", actor_id, motion_id)
if str(actor_id) == "{00000000-0000-0000-0000-000000000000}:0":
    raise RuntimeError("actor asset is not in the catalog yet")

eid = general.find_editor_entity(ENTITY_NAME)
print("entity", eid, eid.IsValid())

pair = {}
for name in ("Actor", "Simple Motion"):
    outcome = editor.EditorComponentAPIBus(bus.Broadcast, "GetComponentOfType", eid, tids(name))
    pair[name] = outcome.GetValue()

settings = [
    ("Actor", "Actor asset", actor_id),
    ("Simple Motion", "Configuration|Motion", motion_id),
    ("Simple Motion", "Preview In Editor", True),
    ("Simple Motion", "Configuration|Play on active", True),
    ("Simple Motion", "Configuration|Loop motion", True),
]
for comp, path, value in settings:
    try:
        editor.EditorComponentAPIBus(bus.Broadcast, "SetComponentProperty", pair[comp], path, value)
        print("set", comp, path)
    except Exception as exc:
        print("set ERR", comp, path, type(exc).__name__, exc)

for comp, path in (("Actor", "Actor asset"), ("Simple Motion", "Configuration|Motion")):
    try:
        got = editor.EditorComponentAPIBus(bus.Broadcast, "GetComponentProperty", pair[comp], path)
        print("read", comp, path, got)
    except Exception as exc:
        print("read ERR", comp, path, type(exc).__name__, exc)

general.set_current_view_position(0.0, -2.2, 0.9)
general.set_current_view_rotation(-3.0, 0.0, 0.0)
general.update_viewport()
print("viewport aimed")
