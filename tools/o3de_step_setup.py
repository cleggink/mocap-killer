"""Step-by-step Thanos actor setup inside the O3DE editor (prints every step)."""
import azlmbr.asset as asset
import azlmbr.bus as bus
import azlmbr.editor as editor
import azlmbr.legacy.general as general
import azlmbr.math as math

import ai_companion.api as api

NAME = "ThanosDropkickActor"
ACTOR = "characters/thanos/animation/thanos_dropkick.actor"
MOTION = "characters/thanos/animation/thanos_dropkick.motion"


def aid(path):
    return asset.AssetCatalogRequestBus(bus.Broadcast, "GetAssetIdByPath", path, math.Uuid(), True)


def tids(name):
    return list(editor.EditorComponentAPIBus(bus.Broadcast, "FindComponentTypeIdsByEntityType", [name], 1))


print("1 level:", general.get_current_level_name())
actor_id = aid(ACTOR)
motion_id = aid(MOTION)
print("2 actor asset:", actor_id)
print("3 motion asset:", motion_id)

eid = general.find_editor_entity(NAME)
if eid and eid.IsValid():
    print("4 reusing entity", eid)
else:
    result = api.build_entity(NAME).at_position(0.0, 0.0, 0.0).with_component("Mesh").build()
    print("4 create result:", result)
    eid = general.find_editor_entity(NAME)
print("5 entity:", eid, eid.IsValid())
if not eid.IsValid():
    raise RuntimeError("entity missing")

for comp in ("Actor", "Simple Motion"):
    got = editor.EditorComponentAPIBus(bus.Broadcast, "GetComponentOfType", eid, tids(comp)[0])
    if not got.IsSuccess():
        added = editor.EditorComponentAPIBus(bus.Broadcast, "AddComponentsOfType", eid, tids(comp))
        print("6 added", comp, added.IsSuccess())
    else:
        print("6 present", comp)

got = editor.EditorComponentAPIBus(bus.Broadcast, "GetComponentOfType", eid, tids("Actor")[0])
actor_pair = got.GetValue()
print("7 actor component pair:", actor_pair)

editor.EditorComponentAPIBus(bus.Broadcast, "SetComponentProperty", actor_pair, "Actor asset", actor_id)
print("8 actor asset assigned")
back = editor.EditorComponentAPIBus(bus.Broadcast, "GetComponentProperty", actor_pair, "Actor asset")
print("9 read back:", back)

got = editor.EditorComponentAPIBus(bus.Broadcast, "GetComponentOfType", eid, tids("Simple Motion")[0])
motion_pair = got.GetValue()
editor.EditorComponentAPIBus(bus.Broadcast, "SetComponentProperty", motion_pair, "Configuration|Motion", motion_id)
print("10 motion assigned")
editor.EditorComponentAPIBus(bus.Broadcast, "SetComponentProperty", motion_pair, "Configuration|Loop motion", True)
editor.EditorComponentAPIBus(bus.Broadcast, "SetComponentProperty", motion_pair, "Preview In Editor", True)
print("11 playback flags set")
print("12 motion read back:",
      editor.EditorComponentAPIBus(bus.Broadcast, "GetComponentProperty", motion_pair, "Configuration|Motion"))
print("DONE")
