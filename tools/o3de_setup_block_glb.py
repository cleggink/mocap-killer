"""Create the Block actor in the running editor from the GLB's own products.

    python3 tools/o3de_agent.py "$(cat tools/o3de_setup_block_glb.py)"

Same shape as `tools/o3de_setup_actor.py`, but nothing here comes from the FBX:
the actor, the motion and the motion set are all the GLB pipeline's products, so a
good render proves the delivered GLB and only the delivered GLB.
"""

NAME = "BlockGLB"
POS = (0.0, 0.0, 0.0)
ANIM_DIR = "assets/characters/mocap52/"
ACTOR = "block_52j_69h.actor"
GRAPH = "block_52.animgraph"
MOTIONSET = "block_52_glb.motionset"        # -> block_52j_69h.motion (not the FBX)
# Actors face +Y (tools/check_facing.py measures the catalogue rest with its toes on +Y), so
# a camera placed at -Y photographs their BACK. Park it on +Y and look back down -Y: that is
# the same side the catalogue viewer shows. `set_current_view_rotation` yaw 0 looks along +Y,
# so looking back at the character needs yaw 180.
VIEW_BACK, VIEW_Z, VIEW_PITCH, VIEW_YAW = -2.75, 1.02, -2.0, 180.0
LEVEL_PATH = "/home/zero/O3DE/Projects/Test/Levels/ESB_Level/ESB_Level.prefab"

import azlmbr.asset as asset
import azlmbr.bus as bus
import azlmbr.components as components
import azlmbr.editor as editor
import azlmbr.entity as entity
import azlmbr.math as math
import azlmbr.legacy.general as general

# Open the level unconditionally. Matching the level *name* is not enough: an editor
# that restored the level still hands CreateNewEntityAtPosition an unowned entity, whose
# components silently fail to attach (measured: two entities with zero components and
# nothing drawn, while every SetComponentProperty call reported success).
import time

general.open_level_no_prompt(LEVEL_PATH)
opened = general.get_current_level_name()
if opened != "ESB_Level":
    raise RuntimeError("no level open: got %r" % (opened,))
# The level load is asynchronous: creating an entity the instant the name changes hands
# back an unowned entity whose component properties are accepted and then silently lost
# (measured: SetComponentProperty -> true, the actor asset reads back as nothing, and the
# viewport draws only an empty entity's bounds). Let the prefab finish instantiating.
for _ in range(80):
    if general.get_current_level_name() == "ESB_Level":
        break
    time.sleep(0.25)
time.sleep(6.0)
print("LEVEL", general.get_current_level_name(), "settled")


def component_type(name):
    return editor.EditorComponentAPIBus(
        bus.Broadcast, 'FindComponentTypeIdsByEntityType', [name], 0)[0]


def asset_id(product):
    return asset.AssetCatalogRequestBus(
        bus.Broadcast, 'GetAssetIdByPath', ANIM_DIR + product, math.Uuid(), False)


for stale in ("BlockGLB", "BlockFBX", "BlockQA", "BlockGLBUnit", "RefQA"):
    old = general.find_editor_entity(stale)
    if old is not None and old.IsValid():
        editor.ToolsApplicationRequestBus(bus.Broadcast, 'DeleteEntityById', old)
        print("deleted stale", stale)

eid = editor.ToolsApplicationRequestBus(
    bus.Broadcast, 'CreateNewEntityAtPosition',
    math.Vector3(POS[0], POS[1], 0.0), entity.EntityId())
editor.EditorEntityAPIBus(bus.Event, 'SetName', eid, NAME)

pairs = {}
for name in ("Actor", "Anim Graph"):
    tid = component_type(name)
    editor.EditorComponentAPIBus(bus.Broadcast, 'AddComponentsOfType', eid, [tid])
    pairs[name] = editor.EditorComponentAPIBus(
        bus.Broadcast, 'GetComponentOfType', eid, tid).GetValue()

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
components.TransformBus(bus.Event, 'SetWorldTranslation',
                        eid, math.Vector3(POS[0], POS[1], 0.0))
general.set_current_view_rotation(VIEW_PITCH, VIEW_YAW, 0.0)
general.set_current_view_position(POS[0], POS[1] + VIEW_BACK, VIEW_Z)
general.update_viewport()
print("ENTITY", eid)
