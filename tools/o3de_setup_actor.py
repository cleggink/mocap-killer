"""Create and wire a Thanos actor + anim graph inside the running O3DE editor.

Run the script body through the AI Companion gem:

    python3 tools/o3de_agent.py "$(cat tools/o3de_setup_actor.py)"

It is idempotent-ish: it deletes an existing entity named `ThanosQA` first, then
creates a fresh one with the Actor and Anim Graph components at FINAL_X/FINAL_Y,
assigns the compiled products as assets, scales the actor to metres and parks
the editor camera VIEW_BACK behind it. The rotation call comes **first**: it applies
once per editor session and then no-ops, so position may be corrected afterwards but
the first rotation is the one the session keeps.

Verified against O3DE 26.05 / project `Test` on 2026-11-14. Notes from that run:

* `FindComponentTypeIdsByEntityType(["Actor"], 0)` -> `{A863EE1B-...}` (editor
  component) and `["Anim Graph"]` -> `{770F0A71-...}`.
* `SetComponentProperty` takes the *EntityComponentIdPair* from
  `GetComponentOfType`, not a component-id integer.
* Asset paths in `AssetCatalogRequestBus.GetAssetIdByPath` need the `assets/`
  prefix and must point at a *product* (`.actor`, `.animgraph`, `.motionset`);
  source `.fbx` paths resolve to a null id.
* `general.find_editor_entity(name)` returns a usable EntityId; constructing one
  from an int (`entity.EntityId(123)`) yields an invalid id whose bus calls
  silently do nothing.
* One `CaptureScreenshot` request per frame only: the last request wins, so
  capture, return, wait, then capture again from a second call.
* A level must be open first. `CreateNewEntityAtPosition` on an empty editor
  makes an unowned entity, the undo cache cannot find it, and the prefab system
  asserts on template id SIZE_MAX and segfaults. The guard below opens the level
  by absolute path: the relative path `Levels/ESB_Level/ESB_Level.prefab` is a
  silent no-op that leaves the level `Untitled`.
"""

FINAL_X, FINAL_Y = 79.0, -1.7
# G7 framing: camera VIEW_BACK metres behind the actor at VIEW_Z, pitched VIEW_PITCH
# degrees down. Both calls are made once per session and land before simulation mode
# starts, because simulation renders from this parked editor camera.
# The level places its own Thanos at (79, -1.7, 0); an actor created there renders on
# top of it, so place this entity clear of that spot unless the overlap is intended.
VIEW_BACK, VIEW_Z, VIEW_PITCH = 1.25, 0.85, -5.0   # the G7 stills of 22 Nov 05:51
# The actor is already in metres: the rig measures 1.43 m at frame 1 (Hips 0.64,
# Head 1.05 in out/thanos_dropkick.blend) and renders at that height at scale 1.0.
# The old value here was 0.01, which made a 1.4 cm actor - invisible in a 1205x647
# still, and the figure measured in every G7 still before 22 Nov 06:00 was the
# level's own `assets/characters/thanos/thanos.gltf` character, not this entity.
SCALE = 1.0
ANIM_DIR = "assets/characters/thanos/animation/"
LEVEL_PATH = "/home/zero/O3DE/Projects/Test/Levels/ESB_Level/ESB_Level.prefab"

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
        raise RuntimeError(
            "refusing to create an entity outside a level; "
            "open_level_no_prompt(%r) left %r" % (LEVEL_PATH, opened))


def component_type(name):
    return editor.EditorComponentAPIBus(
        bus.Broadcast, 'FindComponentTypeIdsByEntityType', [name], 0)[0]


def asset_id(product):
    return asset.AssetCatalogRequestBus(
        bus.Broadcast, 'GetAssetIdByPath', ANIM_DIR + product, math.Uuid(), False)


old = general.find_editor_entity("ThanosQA")
if old is not None:
    editor.ToolsApplicationRequestBus(bus.Broadcast, 'DeleteEntityById', old)

eid = editor.ToolsApplicationRequestBus(
    bus.Broadcast, 'CreateNewEntityAtPosition',
    math.Vector3(FINAL_X, FINAL_Y, 0.0), entity.EntityId())
editor.EditorEntityAPIBus(bus.Event, 'SetName', eid, "ThanosQA")

pairs = {}
for name in ("Actor", "Anim Graph"):
    tid = component_type(name)
    editor.EditorComponentAPIBus(bus.Broadcast, 'AddComponentsOfType', eid, [tid])
    pairs[name] = editor.EditorComponentAPIBus(
        bus.Broadcast, 'GetComponentOfType', eid, tid).GetValue()

for pair, path, value in (
    (pairs["Actor"], "Actor asset", asset_id("thanos_dropkick.actor")),
    (pairs["Anim Graph"], "Anim graph", asset_id("thanos_dropkick.animgraph")),
    (pairs["Anim Graph"], "Motion set asset", asset_id("thanos_dropkick.motionset")),
):
    ok = editor.EditorComponentAPIBus(
        bus.Broadcast, 'SetComponentProperty', pair, path, value)
    print("set", path, ok.IsSuccess(), value)

components.TransformBus(bus.Event, 'SetLocalUniformScale', eid, SCALE)
components.TransformBus(bus.Event, 'SetWorldTranslation',
                        eid, math.Vector3(FINAL_X, FINAL_Y, 0.0))
# Rotation first: general.set_current_view_rotation applies once per editor session
# and then no-ops, so a second call never corrects the first. Yaw 0 looks along +Y,
# i.e. from behind the actor's -Y side toward it.
general.set_current_view_rotation(VIEW_PITCH, 0.0, 0.0)
general.set_current_view_position(FINAL_X, FINAL_Y - VIEW_BACK, VIEW_Z)
general.update_viewport()
print("ENTITY", eid)
