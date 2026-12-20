"""Create and wire the Thanos actor entity inside the O3DE editor."""
import azlmbr.asset as asset
import azlmbr.bus as bus
import azlmbr.editor as editor
import azlmbr.legacy.general as general
import azlmbr.math as math

import ai_companion.api as api

NAME = "ThanosDropkickActor"
ACTOR = "characters/thanos/animation/thanos_dropkick.actor"
MOTION = "characters/thanos/animation/thanos_dropkick.motion"
ZERO = "{00000000-0000-0000-0000-000000000000}"


def aid(path):
    # clearRegistryIfAssetNotFound=True makes the catalog fall back to disk for
    # products the running editor registered before they were indexed.
    return asset.AssetCatalogRequestBus(bus.Broadcast, "GetAssetIdByPath", path, math.Uuid(), True)


def tids(name):
    return list(editor.EditorComponentAPIBus(bus.Broadcast, "FindComponentTypeIdsByEntityType", [name], 1))


actor_id, motion_id = aid(ACTOR), aid(MOTION)
print("actor asset:", actor_id, "| motion asset:", motion_id)
if str(actor_id).startswith(ZERO) or str(motion_id).startswith(ZERO):
    raise RuntimeError("assets missing from the catalog")

existing = general.find_editor_entity(NAME)
if existing and existing.IsValid():
    print("entity already exists:", existing)
else:
    api.build_entity(NAME).at_position(0.0, 0.0, 0.0).with_component("Mesh").build()
    print("entity created:", NAME)

eid = general.find_editor_entity(NAME)
if not eid or not eid.IsValid():
    raise RuntimeError("entity not found after creation")

pairs = {}
for comp in ("Mesh", "Actor", "Simple Motion"):
    got = editor.EditorComponentAPIBus(bus.Broadcast, "GetComponentOfType", eid, tids(comp)[0])
    if not got.IsSuccess():
        outcome = editor.EditorComponentAPIBus(bus.Broadcast, "AddComponentsOfType", eid, tids(comp))
        print("added", comp, outcome.IsSuccess())
        got = editor.EditorComponentAPIBus(bus.Broadcast, "GetComponentOfType", eid, tids(comp)[0])
    pairs[comp] = got.GetValue()

settings = [
    ("Actor", "Actor asset", actor_id),
    ("Simple Motion", "Configuration|Motion", motion_id),
    ("Simple Motion", "Preview In Editor", True),
    ("Simple Motion", "Configuration|Play on active", True),
    ("Simple Motion", "Configuration|Loop motion", True),
]
for comp, path, value in settings:
    try:
        editor.EditorComponentAPIBus(bus.Broadcast, "SetComponentProperty", pairs[comp], path, value)
        print("set", comp, "|", path)
    except Exception as exc:
        print("set ERR", comp, path, type(exc).__name__, exc)

for comp, path in (("Actor", "Actor asset"), ("Simple Motion", "Configuration|Motion"),
                   ("Simple Motion", "Preview In Editor")):
    try:
        got = editor.EditorComponentAPIBus(bus.Broadcast, "GetComponentProperty", pairs[comp], path)
        print("read", comp, "|", path, "=", got)
    except Exception as exc:
        print("read ERR", comp, path, type(exc).__name__, exc)

general.set_current_view_position(0.0, -2.6, 0.9)
general.set_current_view_rotation(-2.0, 0.0, 0.0)
general.update_viewport()
print("viewport aimed at the actor")
