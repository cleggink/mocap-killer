"""Create the Thanos dropkick actor entity in the running editor and start simulation.

Run through tools/o3de_agent.py:

    python3 tools/o3de_agent.py "$(cat tools/o3de_kick_entity.py)"

Notes that this script exists because of (O3DE 26.05, project Test, 2026-11-21):

* `general.find_editor_entity(name)` returns the *first* entity in the level for
  every name tried — it does not filter, so it cannot be used to look up an entity
  that was created by an earlier agent call. Everything therefore happens against
  the id `CreateNewEntityAtPosition` returns, inside one call.
* `AssetCatalogRequestBus.GetAssetIdByPath` needs the `assets/` prefix, a product
  path, and an `azlmbr.math.Uuid()` as the "type if not found" argument; passing an
  empty `AssetId()` returns None.
* `general.set_current_view_rotation(a, b, c)` is (pitch, roll, yaw) in degrees.
* Editor components must be added as `[type_id]` on an entity that came back from
  `CreateNewEntityAtPosition`; the same call on `CreateNewEntity` fails silently.
"""

import azlmbr.asset as asset
import azlmbr.bus as bus
import azlmbr.components as components
import azlmbr.editor as editor
import azlmbr.entity as entity
import azlmbr.legacy.general as general
import azlmbr.math as math

NAME = "ThanosDropkick"
DIR = "assets/characters/thanos/animation/"
POS = math.Vector3(-1.0, 1.0, 0.0)


def component_type(name):
    return editor.EditorComponentAPIBus(
        bus.Broadcast, "FindComponentTypeIdsByEntityType", [name],
        entity.EntityType().Game)[0]


def asset_id(product):
    return asset.AssetCatalogRequestBus(
        bus.Broadcast, "GetAssetIdByPath", DIR + product, math.Uuid(), False)


eid = editor.ToolsApplicationRequestBus(
    bus.Broadcast, "CreateNewEntityAtPosition", POS, entity.EntityId())
editor.EditorEntityAPIBus(bus.Event, "SetName", eid, NAME)
print("EID", str(eid.to_json())[:60])
print("NAME", str(editor.EditorEntityAPIBus(bus.Event, "GetName", eid)))

pairs = {}
for comp in ("Actor", "Simple Motion"):
    tid = component_type(comp)
    editor.EditorComponentAPIBus(bus.Broadcast, "AddComponentsOfType", eid, [tid])
    have = editor.EditorComponentAPIBus(bus.Broadcast, "GetComponentOfType", eid, tid)
    pairs[comp] = have.GetValue()
    print("ADDED", comp, int(have.IsSuccess()))

for comp, prop, product in (
    ("Actor", "Actor asset", "thanos_dropkick.actor"),
    ("Simple Motion", "Configuration|Motion", "thanos_dropkick.motion"),
):
    value = asset_id(product)
    ok = editor.EditorComponentAPIBus(
        bus.Broadcast, "SetComponentProperty", pairs[comp], prop, value)
    back = editor.EditorComponentAPIBus(
        bus.Broadcast, "GetComponentProperty", pairs[comp], prop)
    print("SET", comp, int(ok.IsSuccess()), str(back.GetValue().to_json())[:70])

components.TransformBus(bus.Event, "SetWorldTranslation", eid, POS)
general.set_current_view_position(1.6, -1.6, 1.3)
general.set_current_view_rotation(-8.0, 0.0, 45.0)
print("READY")
