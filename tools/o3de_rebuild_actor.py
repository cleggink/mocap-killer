"""Create (or recreate) the ThanosQA actor + anim graph entity in the open level.

Run through the AI Companion gem:

    python3 tools/o3de_agent.py "$(cat tools/o3de_rebuild_actor.py)"

Deleting and recreating is what forces EMotionFX to re-instantiate the actor
after the Asset Processor rewrites `thanos_dropkick.actor`; re-assigning the same
asset id to an existing entity leaves the stale instance in place.

Camera is parked ~3 m from the actor; capture separately (one CaptureScreenshot
per frame, so call it from its own agent request).
"""

import azlmbr.asset as asset
import azlmbr.bus as bus
import azlmbr.editor as editor
import azlmbr.entity as entity
import azlmbr.legacy.general as general
import azlmbr.math as math

NAME = "ThanosQA"
DIR = "assets/characters/thanos/animation/"
POS = (79.0, -1.7, 0.0)


def level_guard():
    """Refuse to build in an empty level.

    The editor can come up on an "Untitled" level; creating entities there took
    the whole editor down without an assert (22 Nov, three times). The capture
    tool has had this guard all along; this one did not.
    """
    name = general.get_current_level_name()
    if name != "ESB_Level":
        raise RuntimeError("level is %r, not ESB_Level; open it first" % (name,))


def tid(name):
    return editor.EditorComponentAPIBus(
        bus.Broadcast, "FindComponentTypeIdsByEntityType", [name], 0)[0]


def aid(path):
    return asset.AssetCatalogRequestBus(
        bus.Broadcast, "GetAssetIdByPath", path, math.Uuid(), False)


level_guard()

old = general.find_editor_entity(NAME)
if old is not None:
    editor.ToolsApplicationRequestBus(bus.Broadcast, "DeleteEntityById", old)

eid = editor.ToolsApplicationRequestBus(
    bus.Broadcast, "CreateNewEntityAtPosition", math.Vector3(*POS), entity.EntityId())
editor.EditorEntityAPIBus(bus.Event, "SetName", eid, NAME)

pairs = {}
for comp in ("Actor", "Anim Graph"):
    editor.EditorComponentAPIBus(bus.Broadcast, "AddComponentsOfType", eid, [tid(comp)])
    pairs[comp] = editor.EditorComponentAPIBus(
        bus.Broadcast, "GetComponentOfType", eid, tid(comp)).GetValue()

for comp, prop, value in (
    ("Actor", "Actor asset", aid(DIR + "thanos_dropkick.actor")),
    ("Anim Graph", "Anim graph", aid(DIR + "thanos_dropkick.animgraph")),
    ("Anim Graph", "Motion set asset", aid(DIR + "thanos_dropkick.motionset")),
):
    ok = editor.EditorComponentAPIBus(
        bus.Broadcast, "SetComponentProperty", pairs[comp], prop, value)
    print("set", comp, "|", prop, ok.IsSuccess())

general.set_current_view_position(POS[0], POS[1] - 3.4, 0.8)
general.set_current_view_rotation(-3.0, 270.0, 0.0)
general.update_viewport()
print("ENTITY", eid)
