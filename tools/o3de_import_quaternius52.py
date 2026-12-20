"""Import the Quaternius platformer character into the open Levels/Basic, parented properly.

    python3 tools/o3de_agent.py "$(cat tools/o3de_import_quaternius52.py)"

Same shape as `tools/o3de_import_fused52.py`, for the second character:

  * the parent is looked up by name and must be valid (`Basic`), because
    `CreateNewEntityAtPosition(pos, entity.EntityId())` creates an orphan and a level saved from
    such a session comes back with `... lacks 'Parent Entity' value ...` (Editor.log 26 Nov
    23:23:12);
  * this script never saves; `tools/o3de_save_quaternius52.py` saves in a separate call, and the
    prefab is checked on disk afterwards;
  * the actor, motion set and graph are the products of `tools/build_quaternius_fused52.py`
    (GLB -> EMotionFX actor + motion), bound with the same three properties that were measured
    to draw for Fused52.

The entity sits beside Fused52 rather than on top of it, and is scaled to the same height: the
catalogue asset is 3.76 m tall, the DEF character 1.82 m, so 0.48 puts them on one ground plane.
"""

NAME = "Quaternius52"
POS = (1.6, 0.0, 0.0)
SCALE = 0.48
ANIM_DIR = "assets/characters/mocap52quaternius/"
ACTOR = "quaternius_fused52.actor"
GRAPH = "quaternius52.animgraph"       # motion node plays motion id "quaternius52"
MOTIONSET = "quaternius52.motionset"   # defines "quaternius52" -> quaternius_fused52.motion

import azlmbr.asset as asset
import azlmbr.bus as bus
import azlmbr.components as components
import azlmbr.editor as editor
import azlmbr.math as math
import azlmbr.legacy.general as general

level = general.get_current_level_name()
if level != "Basic":
    raise RuntimeError("level is %r, not Basic; open the saved level first" % (level,))

parent = general.find_editor_entity("Basic")
if parent is None or not parent.IsValid():
    raise RuntimeError("no valid 'Basic' entity: refusing to create a parentless character")
print("PARENT", parent, "valid", parent.IsValid())


def component_type(name):
    return editor.EditorComponentAPIBus(
        bus.Broadcast, 'FindComponentTypeIdsByEntityType', [name], 0)[0]


def asset_id(product):
    return asset.AssetCatalogRequestBus(
        bus.Broadcast, 'GetAssetIdByPath', ANIM_DIR + product, math.Uuid(), False)


for product in (ACTOR, GRAPH, MOTIONSET):
    aid = asset_id(product)
    # `Uuid.IsValid` is not callable through this binding (measured: TypeError), so the id is
    # reported and the null id is checked as a string instead
    print("CATALOG", ANIM_DIR + product, "id", aid, "null", str(aid).strip("{}0-") == "")

while True:
    stale = general.find_editor_entity(NAME)
    if stale is None or not stale.IsValid():
        break
    editor.ToolsApplicationRequestBus(bus.Broadcast, 'DeleteEntityById', stale)
    print("deleted stale", NAME)

eid = editor.ToolsApplicationRequestBus(
    bus.Broadcast, 'CreateNewEntityAtPosition',
    math.Vector3(POS[0], POS[1], 0.0), parent)
if not eid.IsValid():
    raise RuntimeError("CreateNewEntityAtPosition returned an invalid id")
editor.EditorEntityAPIBus(bus.Event, 'SetName', eid, NAME)
print("CREATED", eid, "valid", eid.IsValid(), "parent", parent)

pairs = {}
for name in ("Actor", "Anim Graph"):
    tid = component_type(name)
    editor.EditorComponentAPIBus(bus.Broadcast, 'AddComponentsOfType', eid, [tid])
    pairs[name] = editor.EditorComponentAPIBus(
        bus.Broadcast, 'GetComponentOfType', eid, tid).GetValue()
    print("component", name, pairs[name])

for pair, prop, product in (
    (pairs["Actor"], "Actor asset", ACTOR),
    (pairs["Anim Graph"], "Anim graph", GRAPH),
    (pairs["Anim Graph"], "Motion set asset", MOTIONSET),
):
    aid = asset_id(product)
    ok = editor.EditorComponentAPIBus(
        bus.Broadcast, 'SetComponentProperty', pair, prop, aid)
    print("set", prop, product, "ok", ok.IsSuccess(), "id", aid)

components.TransformBus(bus.Event, 'SetLocalUniformScale', eid, SCALE)
components.TransformBus(bus.Event, 'SetWorldTranslation',
                        eid, math.Vector3(POS[0], POS[1], 0.0))
print("IMPORTED", NAME, eid, "-- NOT saved; run tools/o3de_save_quaternius52.py")
