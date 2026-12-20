"""Create and wire the Mocap52 FBX take inside the running O3DE editor.

    python3 tools/o3de_agent.py "$(cat tools/o3de_setup_block_fbx.py)"

Same shape as `tools/o3de_setup_block_glb.py`, but every product comes from the delivered
FBX (`assets/characters/mocap52/block_52.actor` and its `.motion`), so a still of this
entity is a still of the delivered take and nothing else. The motion set and the anim
graph are the ones already in the project; they name the motion by asset path
(`assets/characters/mocap52/block_52.motion`), so replacing the FBX replaces the motion
without re-wiring either of them.

Gotchas carried over from the Thanos and GLB runs (docs/QA_REPORT.md, tools/o3de_setup_actor.py):
a level must be open before an entity exists (an unowned entity's component properties are
accepted and silently lost); the level load is asynchronous, so wait for the name *and* a
few seconds; `SetComponentProperty` takes the EntityComponentIdPair; asset paths need the
`assets/` prefix and must name a product, never the `.fbx`; the capture bus honours one
request per frame, so stills are taken from separate calls.
"""

NAME = "Block52Take"
POS = (0.0, 0.0, 0.0)
ANIM_DIR = "assets/characters/mocap52/"
ACTOR = "block_52.actor"
GRAPH = "block_52_single.animgraph"   # one motion node, no transitions (see tools/o3de_single_motion_graph.py)
MOTIONSET = "block_52.motionset"
# Actors face +Y, so the camera parks on -Y and looks back down +Y (yaw 180) to see the
# character's front, the same side the catalogue viewer shows.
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

general.open_level_no_prompt(LEVEL_PATH)
for _ in range(80):
    if general.get_current_level_name() == "ESB_Level":
        break
    time.sleep(0.25)
time.sleep(6.0)                      # the prefab instantiates asynchronously
opened = general.get_current_level_name()
print("LEVEL", opened)
if opened != "ESB_Level":
    raise RuntimeError("no level open: got %r" % (opened,))


def component_type(name):
    return editor.EditorComponentAPIBus(
        bus.Broadcast, 'FindComponentTypeIdsByEntityType', [name], 0)[0]


def asset_id(product):
    return asset.AssetCatalogRequestBus(
        bus.Broadcast, 'GetAssetIdByPath', ANIM_DIR + product, math.Uuid(), False)


for stale in ("Block52Take", "BlockFBX", "BlockGLB", "BlockQA"):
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

# This build's Actor component defaults to dual-quaternion skinning; Blender's armature
# modifier (and therefore the .blend the take was approved in) is linear. Leaving it at
# the default bulges the torso and fuses the arms into it, which reads as a deformed
# character (docs/RIGGING_PLAN.md, "Skinning mode and mesh controls"). 1 = Linear.
skin = editor.EditorComponentAPIBus(
    bus.Broadcast, 'SetComponentProperty', pairs["Actor"],
    'Render options|Skinning method', 1)
print("set Skinning method Linear", skin.IsSuccess())

components.TransformBus(bus.Event, 'SetLocalUniformScale', eid, 1.0)
components.TransformBus(bus.Event, 'SetWorldTranslation',
                        eid, math.Vector3(POS[0], POS[1], 0.0))
general.set_current_view_rotation(VIEW_PITCH, VIEW_YAW, 0.0)
general.set_current_view_position(POS[0], POS[1] + VIEW_BACK, VIEW_Z)
general.update_viewport()
print("ENTITY", eid)
