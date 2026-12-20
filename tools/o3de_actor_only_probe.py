"""Bind-in-sim control: the spawned actor in simulation with no anim graph driving it.

Quality's question (22 Nov): every take7 capture shows a white mesh, never the
actor's materials, and the only textured render of this actor is still the take6
game-mode still. If this control is white too, the spawned actor never receives
materials in simulation and no sim capture can be read for material; if it is
textured, materials are lost when the graph drives the actor.

Deliberate difference from `tools/o3de_retarget_probe.py`: the entity gets the
**Actor** component only -- no Anim Graph, no motion set -- so nothing can drive a
pose and the engine has only the actor's own bind to draw. Everything else (position,
scale, camera) is the same, so a comparison against the take7 captures is fair.

Run through the AI Companion gem:

    python3 tools/o3de_agent.py "$(cat tools/o3de_actor_only_probe.py)"

Then enter simulation mode and capture through `tools/o3de_play_capture.py`.
"""

X_CLEAR, Y_POS = 83.0, -1.7
VIEW_BACK, VIEW_Z, VIEW_PITCH = 2.0, 1.00, -5.0
SCALE = 1.0
DIR = "assets/characters/thanos/animation/"
LEVEL_PATH = "/home/zero/O3DE/Projects/Test/Levels/ESB_Level/ESB_Level.prefab"
NAME = "ThanosBind"

import azlmbr.asset as asset
import azlmbr.bus as bus
import azlmbr.components as components
import azlmbr.editor as editor
import azlmbr.entity as entity
import azlmbr.math as math
import azlmbr.legacy.general as general

if general.get_current_level_name() != "ESB_Level":
    general.open_level_no_prompt(LEVEL_PATH)
    opened = general.get_current_level_name()
    print("LEVEL", opened)
    if opened != "ESB_Level":
        raise RuntimeError("refusing to create an entity outside the level; got %r" % (opened,))


def tid(name):
    return editor.EditorComponentAPIBus(
        bus.Broadcast, "FindComponentTypeIdsByEntityType", [name], 0)[0]


def aid(product):
    return asset.AssetCatalogRequestBus(
        bus.Broadcast, "GetAssetIdByPath", DIR + product, math.Uuid(), False)


for gone in (NAME, "ThanosQA"):
    old = general.find_editor_entity(gone)
    if old is not None:
        editor.ToolsApplicationRequestBus(bus.Broadcast, "DeleteEntityById", old)
        print("removed", gone)

eid = editor.ToolsApplicationRequestBus(
    bus.Broadcast, "CreateNewEntityAtPosition",
    math.Vector3(X_CLEAR, Y_POS, 0.0), entity.EntityId())
editor.EditorEntityAPIBus(bus.Event, "SetName", eid, NAME)

t = tid("Actor")
editor.EditorComponentAPIBus(bus.Broadcast, "AddComponentsOfType", eid, [t])
pair = editor.EditorComponentAPIBus(
    bus.Broadcast, "GetComponentOfType", eid, t).GetValue()
ok = editor.EditorComponentAPIBus(
    bus.Broadcast, "SetComponentProperty", pair, "Actor asset",
    aid("thanos_dropkick.actor"))
print("set Actor | Actor asset", ok.IsSuccess())

components.TransformBus(bus.Event, "SetLocalUniformScale", eid, SCALE)
components.TransformBus(bus.Event, "SetWorldTranslation",
                        eid, math.Vector3(X_CLEAR, Y_POS, 0.0))
general.set_current_view_rotation(VIEW_PITCH, 0.0, 0.0)
general.set_current_view_position(X_CLEAR, Y_POS - VIEW_BACK, VIEW_Z)
general.update_viewport()
print("ENTITY", eid)
print("VIEW", general.get_current_view_position(), general.get_current_view_rotation())
