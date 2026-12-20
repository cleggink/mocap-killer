"""One look at the actor with the anim graph's `retarget` off, nothing else changed.

Run through the AI Companion gem:

    python3 tools/o3de_agent.py "$(cat tools/o3de_retarget_probe.py)"

Same wiring as `tools/o3de_setup_actor.py`, with two deliberate differences:

* the entity is created at X_CLEAR, 4 m from the level's own Thanos at (79, -1.7, 0),
  which is otherwise standing in the same place and in front of the camera;
* no scale or rotation is applied that the setup script does not already apply —
  SCALE is 1.0 because the rig is metric (1.43 m at frame 1).

The only asset change behind this run is `thanos_dropkick.animgraph`, motion node
`Dropkick`, `retarget` true -> false (backup: media/o3de_take4/asset_backup/).
The box is created where the camera can see the whole figure: 1.25 m back, 0.85 m up,
-5 deg pitch, yaw 0 (looking along +Y).
"""

X_CLEAR, Y_POS = 83.0, -1.7
VIEW_BACK, VIEW_Z, VIEW_PITCH = 2.0, 1.00, -5.0
SCALE = 1.0
DIR = "assets/characters/thanos/animation/"
LEVEL_PATH = "/home/zero/O3DE/Projects/Test/Levels/ESB_Level/ESB_Level.prefab"
NAME = "ThanosQA"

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


old = general.find_editor_entity(NAME)
if old is not None:
    editor.ToolsApplicationRequestBus(bus.Broadcast, "DeleteEntityById", old)

eid = editor.ToolsApplicationRequestBus(
    bus.Broadcast, "CreateNewEntityAtPosition",
    math.Vector3(X_CLEAR, Y_POS, 0.0), entity.EntityId())
editor.EditorEntityAPIBus(bus.Event, "SetName", eid, NAME)

pairs = {}
for comp in ("Actor", "Anim Graph"):
    t = tid(comp)
    editor.EditorComponentAPIBus(bus.Broadcast, "AddComponentsOfType", eid, [t])
    pairs[comp] = editor.EditorComponentAPIBus(
        bus.Broadcast, "GetComponentOfType", eid, t).GetValue()

for comp, prop, value in (
    ("Actor", "Actor asset", aid("thanos_dropkick.actor")),
    ("Anim Graph", "Anim graph", aid("thanos_dropkick.animgraph")),
    ("Anim Graph", "Motion set asset", aid("thanos_dropkick.motionset")),
):
    ok = editor.EditorComponentAPIBus(bus.Broadcast, "SetComponentProperty", pairs[comp], prop, value)
    print("set", comp, "|", prop, ok.IsSuccess())

components.TransformBus(bus.Event, "SetLocalUniformScale", eid, SCALE)
components.TransformBus(bus.Event, "SetWorldTranslation",
                        eid, math.Vector3(X_CLEAR, Y_POS, 0.0))
# Rotation first: it applies once per editor session; the position call after it takes.
general.set_current_view_rotation(VIEW_PITCH, 0.0, 0.0)
general.set_current_view_position(X_CLEAR, Y_POS - VIEW_BACK, VIEW_Z)
general.update_viewport()
print("ENTITY", eid)
print("VIEW", general.get_current_view_position(), general.get_current_view_rotation())
