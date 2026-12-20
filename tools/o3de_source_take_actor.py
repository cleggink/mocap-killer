"""Create the source-take Thanos actor entity only (no camera).

Run through tools/o3de_agent.py after the editor has fully loaded the level:

    python3 tools/o3de_agent.py "$(cat tools/o3de_source_take_actor.py)"

Creating an entity before the level's prefab template is registered asserts inside
PrefabSystemComponent::FindTemplateDom (template id -1), so this is called only
after the editor has been idle for a few minutes.
"""

import azlmbr.asset as asset
import azlmbr.bus as bus
import azlmbr.components as components
import azlmbr.editor as editor
import azlmbr.entity as entity
import azlmbr.legacy.general as general
import azlmbr.math as math

NAME = "ThanosSourceTake"
DIR = "assets/characters/thanos/animation/"
STEM = "thanos_source_take"
POS = math.Vector3(0.0, 0.0, 0.0)


def component_type(name):
    ids = editor.EditorComponentAPIBus(
        bus.Broadcast, "FindComponentTypeIdsByEntityType", [name],
        entity.EntityType().Game)
    if not ids:
        raise SystemExit("component type not found: %s" % name)
    return ids[0]


def asset_id(product):
    return asset.AssetCatalogRequestBus(
        bus.Broadcast, "GetAssetIdByPath", DIR + product, math.Uuid(), False)


eid = editor.ToolsApplicationRequestBus(
    bus.Broadcast, "CreateNewEntityAtPosition", POS, entity.EntityId())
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
    print("SET", comp, int(ok.IsSuccess()), str(back.GetValue().to_json())[:80])

components.TransformBus(bus.Event, "SetWorldTranslation", eid, POS)
general.set_current_view_position(2.4, -2.4, 1.2)
general.set_current_view_rotation(-6.0, 0.0, 45.0)
print("READY")
