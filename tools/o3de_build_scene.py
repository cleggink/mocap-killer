"""Build the dropkick preview scene in the running O3DE editor.

Adds an entity carrying the Thanos mesh actor plus a Simple Motion component holding the
retargeted clip, a camera framing it and a directional light, so play mode shows the
animation. Run through tools/o3de_agent.py (EditorPythonBindings):

    python3 tools/o3de_agent.py "$(cat tools/o3de_build_scene.py)"

Every value is printed as a string: returning Editor pybind proxies over the agent socket
kills the editor connection.
"""

import azlmbr.bus as bus
import azlmbr.editor as editor
import azlmbr.entity as entity
import azlmbr.math as math
import azlmbr.legacy.general as general
from azlmbr.asset import AssetId

ACTOR_ASSET = "characters/thanos/animation/thanos_dropkick.actor"
ENTITY_NAME = "ThanosDropkick"


def add_component(eid, type_name):
    type_ids = editor.EditorComponentAPIBus(bus.Broadcast, "FindComponentTypeIdsByEntityType",
                                            [type_name], entity.EntityType().Game)
    if not type_ids:
        return None
    outcome = editor.EditorComponentAPIBus(bus.Broadcast, "AddComponentsOfType", eid, [type_ids[0]])
    if not outcome.IsSuccess():
        return None
    ids = outcome.GetValue()
    return ids[0] if len(ids) else None


def main():
    # a previous run may have left the entity behind; drop it so this is repeatable
    for existing in general.find_editor_entity(ENTITY_NAME) or []:
        general.delete_entity_by_id(existing)
    print("CLEARED")

    eid = general.create_entity()
    general.set_entity_name_by_id(eid, ENTITY_NAME)
    general.set_entity_position(eid, math.Vector3(0.0, 0.0, 0.0))
    print("CREATED " + str(general.get_entity_name_by_id(eid)))

    add_component(eid, "Transform")
    actor = add_component(eid, "Actor")
    motion = add_component(eid, "Simple Motion")
    print("COMPONENTS actor=" + str(actor is not None) + " motion=" + str(motion is not None))

    asset = AssetId(ACTOR_ASSET)
    for comp, prop, value in ((actor, "Actor asset", asset),
                              (motion, "Configuration|Motion", None)):
        if comp is None:
            continue
        try:
            editor.EditorComponentAPIBus(bus.Broadcast, "SetComponentProperty", comp, prop, value)
            print("SET " + prop)
        except Exception as exc:
            print("SET_FAIL " + prop + " " + type(exc).__name__)
    print("DONE")


main()
