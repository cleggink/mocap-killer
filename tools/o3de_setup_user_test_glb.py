"""Create the UserTest actor in the running editor from `user-test.glb`'s own products.

    python3 tools/o3de_agent.py "$(cat tools/o3de_setup_user_test_glb.py)"

Same shape as `tools/o3de_setup_block_glb.py`: nothing here comes from the FBX or from the
earlier GLB. The actor and the motion are the products of `user_test_52j_69h.glb` (built by
tools/retarget_user_test_glb.py from the user's file), and the motion set is
`user_test.motionset`, which is `block_52_glb.motionset` with its motion path moved to the
new motion -- the anim graph reads its motion entries by name, so it is shared unchanged.
"""

NAME = "UserTestGLB"
POS = (0.0, 0.0, 0.0)
ANIM_DIR = "assets/characters/mocap52/"
ACTOR = "user_test_52j_69h.actor"
GRAPH = "block_52.animgraph"
MOTIONSET = "user_test.motionset"
# Actors face +Y (tools/check_facing.py), so a camera at -Y photographs their back.
# Park it on +Y and look back down -Y; `set_current_view_rotation` yaw 0 looks along +Y.
VIEW_BACK, VIEW_Z, VIEW_PITCH, VIEW_YAW = -2.75, 1.02, -2.0, 180.0
LEVEL_PATH = "/home/zero/O3DE/Projects/Test/Levels/ESB_Level/ESB_Level.prefab"

import time

import azlmbr.asset as asset
import azlmbr.bus as bus
import azlmbr.components as components
import azlmbr.editor as editor
import azlmbr.entity as entity
import azlmbr.math as math
import azlmbr.legacy.general as general

# Open the level unconditionally; a restored level hands CreateNewEntityAtPosition an
# unowned entity whose components are accepted and then silently dropped.
general.open_level_no_prompt(LEVEL_PATH)
if general.get_current_level_name() != "ESB_Level":
    raise RuntimeError("no level open: got %r" % (general.get_current_level_name(),))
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


for stale in ("UserTestGLB", "BlockGLB", "BlockFBX", "BlockQA", "BlockGLBUnit", "RefQA"):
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
