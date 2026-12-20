"""Place one take entity in the open level, so two takes can be compared side by side.

Send it with a prefix that says what to place:

    python3 tools/o3de_agent.py "$(printf "NAME='Block52GLB'\\nPOS=(1.6, 0, 0)\\nACTOR='assets/characters/mocap52/block_52_glb_take.actor'\\nMOTIONSET='assets/characters/mocap52/block_glb_take.motionset'\\n%s" "$(cat tools/o3de_place_take.py)")"

Why a separate tool from `o3de_setup_block_fbx.py`: that one clears the level's other
take entities by name and pins the entity to the origin, which is where the level's own
`AnimatedBaseCharacter` stands. This one only touches the entity it is told to create, so
a take can sit next to the base character and both can be read in one still.

`Render options|Skinning method` is set to 1 (Linear) because this build's Actor
component defaults to dual quaternions while the .blend the take was approved in is
linear (docs/RIGGING_PLAN.md, "Skinning mode and mesh controls").
"""

NAME = globals().get("NAME", "Block52Take")
POS = globals().get("POS", (0.0, 0.0, 0.0))
ACTOR = globals().get("ACTOR", "assets/characters/mocap52/block_52.actor")
GRAPH = globals().get("GRAPH", "assets/characters/mocap52/block_52_single.animgraph")
MOTIONSET = globals().get("MOTIONSET", "assets/characters/mocap52/block_52.motionset")

import azlmbr.asset as asset
import azlmbr.bus as bus
import azlmbr.components as components
import azlmbr.editor as editor
import azlmbr.entity as entity
import azlmbr.legacy.general as general
import azlmbr.math as math


def component_type(name):
    return editor.EditorComponentAPIBus(
        bus.Broadcast, 'FindComponentTypeIdsByEntityType', [name], 0)[0]


def asset_id(product):
    return asset.AssetCatalogRequestBus(
        bus.Broadcast, 'GetAssetIdByPath', product, math.Uuid(), False)


if general.get_current_level_name() != "ESB_Level":
    raise RuntimeError("no ESB_Level open: %r" % (general.get_current_level_name(),))

old = general.find_editor_entity(NAME)
if old is not None and old.IsValid():
    editor.ToolsApplicationRequestBus(bus.Broadcast, 'DeleteEntityById', old)
    print("deleted stale", NAME)

eid = editor.ToolsApplicationRequestBus(
    bus.Broadcast, 'CreateNewEntityAtPosition',
    math.Vector3(POS[0], POS[1], 0.0), entity.EntityId())
editor.EditorEntityAPIBus(bus.Event, 'SetName', eid, NAME)

pairs = {}
for comp in ("Actor", "Anim Graph"):
    tid = component_type(comp)
    editor.EditorComponentAPIBus(bus.Broadcast, 'AddComponentsOfType', eid, [tid])
    pairs[comp] = editor.EditorComponentAPIBus(
        bus.Broadcast, 'GetComponentOfType', eid, tid).GetValue()

for pair, prop, product in (
    (pairs["Actor"], "Actor asset", ACTOR),
    (pairs["Anim Graph"], "Anim graph", GRAPH),
    (pairs["Anim Graph"], "Motion set asset", MOTIONSET),
):
    aid = asset_id(product)
    ok = editor.EditorComponentAPIBus(
        bus.Broadcast, 'SetComponentProperty', pair, prop, aid)
    print("set", prop, product.rsplit('/', 1)[-1], "ok", ok.IsSuccess(), "id", aid)

skin = editor.EditorComponentAPIBus(
    bus.Broadcast, 'SetComponentProperty', pairs["Actor"],
    'Render options|Skinning method', 1)
print("set Skinning method Linear", skin.IsSuccess())

components.TransformBus(bus.Event, 'SetWorldTranslation', eid, math.Vector3(POS[0], POS[1], 0.0))
print("ENTITY", NAME, eid, "at", POS)
