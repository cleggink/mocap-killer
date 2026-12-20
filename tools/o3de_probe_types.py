"""Print which editor component type names resolve in this build.

Run through tools/o3de_agent.py. Earlier attempts to add a Camera to a new entity
failed with "Not all Type Names provided could be converted to Type Ids", so this
lists the candidates that actually exist before the entity script relies on one.
"""

import azlmbr.bus as bus
import azlmbr.editor as editor
import azlmbr.entity as entity

NAMES = [
    "Camera",
    "Atom Camera",
    "Camera Component",
    "Frame Capture",
    "FrameCapture",
    "Actor",
    "Simple Motion",
    "Anim Graph",
    "Mesh",
]

for name in NAMES:
    try:
        found = editor.EditorComponentAPIBus(
            bus.Broadcast, "FindComponentTypeIdsByEntityType", [name],
            entity.EntityType().Game)
        if found:
            print("TYPE %s -> %s" % (name, str(found[0].to_json())[:44]))
        else:
            print("TYPE %s -> none" % name)
    except Exception as exc:                      # noqa: BLE001 - probe only
        print("TYPE %s -> error %s" % (name, str(exc)[:80]))
