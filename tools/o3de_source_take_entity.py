"""Create the source-take Thanos actor and a game camera in the running editor.

Run through tools/o3de_agent.py:

    python3 tools/o3de_agent.py "$(cat tools/o3de_source_take_entity.py)"

The asset stem is `thanos_source_take` because the previous `thanos_dropkick`
import left the catalog with two actor products and an actor whose mesh reference
did not load; a new source name gets fresh product ids.

Notes (O3DE 26.05, project Test):
* components must be added as [type_id] on an entity returned by
  CreateNewEntityAtPosition; on CreateNewEntity the add is silently dropped.
* asset paths need the `assets/` prefix and are product paths.
* the camera component's view direction is the transform's +Y.
"""

import azlmbr.asset as asset
import azlmbr.bus as bus
import azlmbr.components as components
import azlmbr.editor as editor
import azlmbr.entity as entity
import azlmbr.legacy.general as general
import azlmbr.math as math

NAME = "ThanosSourceTake"
CAMERA = "TakeCam"
DIR = "assets/characters/thanos/animation/"
STEM = "thanos_source_take"
ACTOR_POS = math.Vector3(0.0, 0.0, 0.0)
CAM_POS = math.Vector3(0.0, -3.2, 1.05)


def component_type(name):
    ids = editor.EditorComponentAPIBus(
        bus.Broadcast, "FindComponentTypeIdsByEntityType", [name],
        entity.EntityType().Game)[0]
    if not ids:
        raise SystemExit("component type not found: %s" % name)
    return ids[0]


def asset_id(product):
    return asset.AssetCatalogRequestBus(
        bus.Broadcast, "GetAssetIdByPath", DIR + product, math.Uuid(), False)


eid = editor.ToolsApplicationRequestBus(
    bus.Broadcast, "CreateNewEntityAtPosition", ACTOR_POS, entity.EntityId())
editor.EditorEntityAPIBus(bus.Event, "SetName", eid, NAME)
print("EID", str(eid.to_json())[:60])

pairs = {}
for comp in ("Actor", "Simple Motion"):
    tid = component_type(comp)
    editor.EditorComponentAPIBus(bus.Broadcast, "AddComponentsOfType", eid, [tid])
    have = editor.EditorComponentAPIBus(bus.Broadcast, "GetComponentOfType", eid, tid)
    pairs[comp] = have.GetValue()
    print("ADDED", comp, int(have.IsSuccess()))

for comp, prop, product in (
    ("Actor", "Actor asset", STEM + ".actor"),
    ("Simple Motion", "Configuration|Motion", STEM + ".motion"),
):
    value = asset_id(product)
    ok = editor.EditorComponentAPIBus(
        bus.Broadcast, "SetComponentProperty", pairs[comp], prop, value)
    back = editor.EditorComponentAPIBus(
        bus.Broadcast, "GetComponentProperty", pairs[comp], prop)
    print("SET", comp, int(ok.IsSuccess()), str(back.GetValue().to_json())[:70])

components.TransformBus(bus.Event, "SetWorldTranslation", eid, ACTOR_POS)

cam = editor.ToolsApplicationRequestBus(
    bus.Broadcast, "CreateNewEntityAtPosition", CAM_POS, entity.EntityId())
editor.EditorEntityAPIBus(bus.Event, "SetName", cam, CAMERA)
try:
    tid = component_type("Camera")
    editor.EditorComponentAPIBus(bus.Broadcast, "AddComponentsOfType", cam, [tid])
    have = editor.EditorComponentAPIBus(bus.Broadcast, "GetComponentOfType", cam, tid)
    print("ADDED Camera", int(have.IsSuccess()))
except SystemExit as exc:
    print("CAMERA_FAIL", str(exc))
components.TransformBus(bus.Event, "SetWorldTranslation", cam, CAM_POS)

general.set_current_view_position(0.0, -3.2, 1.05)
general.set_current_view_rotation(0.0, 0.0, 0.0)
print("READY")
