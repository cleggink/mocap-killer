"""Import the fused52 character into the open Levels/Basic, parented to the level's own root.

    python3 tools/o3de_agent.py "$(cat tools/o3de_import_fused52.py)"

Why this exists, and why it is not the old setup script.

`CreateNewEntityAtPosition(pos, entity.EntityId())` passes an **invalid** parent id. The entity
it returns is fine in memory, but a level saved from that session came back with
`[Error] (Prefab) - 'Levels/Basic/Basic.prefab' lacks 'Parent Entity' value in
TransformComponent of Entity (Entity_[1379449802595], 'Basic')` on the next load (Editor.log
26 Nov 23:23:12), i.e. the level's own root lost its parent link in the save. So:

  * the parent is looked up by name and must be valid, and creation is refused if it is not;
  * this script never saves. Saving is a separate, verified step
    (`tools/o3de_save_fused52.py`), because a save is what wrote the bad prefab.

Everything else is the binding that was measured to draw: Actor + Anim Graph components and the
three `assets/characters/mocap52/...` products from the delivered GLB pipeline.
"""

NAME = "Fused52"
ANIM_DIR = "assets/characters/mocap52/"
ACTOR = "cam2_cam3_fused_52.actor"
GRAPH = "fused52.animgraph"            # motion node plays motion id "fused52", loop=false
MOTIONSET = "fused52.motionset"        # defines "fused52" -> cam2_cam3_fused_52.motion

import azlmbr.asset as asset
import azlmbr.bus as bus
import azlmbr.components as components
import azlmbr.editor as editor
import azlmbr.math as math
import azlmbr.legacy.general as general

level = general.get_current_level_name()
if level != "Basic":
    raise RuntimeError("level is %r, not Basic; open the saved level first" % (level,))

# The level's entities (Global Sky, Grid, Camera, Sun) are all children of an entity named
# "Basic"; the character belongs beside them, not orphaned at the container.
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


# one entity, not the several a hand-driven session accumulates
while True:
    stale = general.find_editor_entity(NAME)
    if stale is None or not stale.IsValid():
        break
    editor.ToolsApplicationRequestBus(bus.Broadcast, 'DeleteEntityById', stale)
    print("deleted stale", NAME)

eid = editor.ToolsApplicationRequestBus(
    bus.Broadcast, 'CreateNewEntityAtPosition',
    math.Vector3(0.0, 0.0, 0.0), parent)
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

components.TransformBus(bus.Event, 'SetLocalUniformScale', eid, 1.0)
components.TransformBus(bus.Event, 'SetLocalTranslation', eid, math.Vector3(0.0, 0.0, 0.0))
print("IMPORTED", NAME, eid, "-- NOT saved; run tools/o3de_save_fused52.py")
