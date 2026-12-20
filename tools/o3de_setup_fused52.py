"""Create the Block actor in the running editor from the GLB's own products.

    python3 tools/o3de_agent.py "$(cat tools/o3de_setup_block_glb.py)"

Same shape as `tools/o3de_setup_actor.py`, but nothing here comes from the FBX:
the actor, the motion and the motion set are all the GLB pipeline's products, so a
good render proves the delivered GLB and only the delivered GLB.
"""

NAME = "Fused52"
POS = (0.0, 0.0, 0.0)
ANIM_DIR = "assets/characters/mocap52/"
ACTOR = "cam2_cam3_fused_52.actor"
GRAPH = "fused52.animgraph"             # motion node asks for "fused52"
MOTIONSET = "fused52.motionset"        # -> cam2_cam3_fused_52.motion, entry "fused52"
# The graph and the motion set must agree on one id. `block_52.animgraph` plays motion id
# "block" (it was built for the Block clip); bound to a motion set that defines only
# "fused52" it resolves nothing and the actor holds bind pose while every
# SetComponentProperty still reports success (QA_REPORT 44.2). `fused52.animgraph` is
# `block_52_single.animgraph` with that one id changed, so both sides now say fused52.
#
# `set_current_view_rotation(pitch, yaw, roll)` takes yaw 0 as "look along +Y", so the
# camera has to SIT on -Y to photograph the actor; parking it on +Y (VIEW_BACK positive)
# looks away from the figure and returns an empty frame (QA_REPORT 44.6, measured).
VIEW_BACK, VIEW_Z, VIEW_PITCH, VIEW_YAW = -4.6, 1.15, -4.0, 0.0
LEVEL_PATH = "/home/zero/O3DE/Projects/Test/Levels/Basic/Basic.prefab"

import azlmbr.asset as asset
import azlmbr.bus as bus
import azlmbr.components as components
import azlmbr.editor as editor
import azlmbr.entity as entity
import azlmbr.math as math
import azlmbr.legacy.general as general

# The level must be OPEN AND SETTLED before any entity is created, because
# CreateNewEntityAtPosition on a level that is still instantiating hands back an unowned
# entity whose components silently fail to attach (measured: two entities with zero
# components, nothing drawn, every SetComponentProperty reporting success).
import time

# Re-opening a level the editor ALREADY holds wedges it: the load stops mid-line in
# Editor.log and every later capture is background only (measured 26 Nov: 99.76 % background,
# 0.001-0.006 mean diff, against frames of the same build that were playing). So open only
# when Basic is not already the current level; the binding steps below are unchanged.
current = general.get_current_level_name()
if current == "Basic":
    # Creating an entity on a level that has been open for a while can report success and draw
    # nothing (26 Nov 23:22: three ok True, 100 % background, two frames 6 s apart 0.0065 mean).
    # The same script on a level it opened in the same call draws. So: warn, and prefer the saved
    # level (Levels/Basic already holds Fused52) or a fresh editor.
    print("WARNING Basic already open: not reopening. An entity created on a long-open level "
          "may not draw; prefer the saved level, or restart the editor and re-run this script.")
else:
    general.open_level_no_prompt(LEVEL_PATH)
    for _ in range(160):
        if general.get_current_level_name() == "Basic":
            break
        time.sleep(0.25)
    opened = general.get_current_level_name()
    if opened != "Basic":
        raise RuntimeError("no level open: got %r" % (opened,))
# The level load is asynchronous: creating an entity the instant the name changes hands
# back an unowned entity whose component properties are accepted and then silently lost
# (measured: SetComponentProperty -> true, the actor asset reads back as nothing, and the
# viewport draws only an empty entity's bounds). Let the prefab finish instantiating.
for _ in range(80):
    if general.get_current_level_name() == "Basic":
        break
    time.sleep(0.25)
time.sleep(6.0)
print("LEVEL", general.get_current_level_name(), "settled")


def component_type(name):
    return editor.EditorComponentAPIBus(
        bus.Broadcast, 'FindComponentTypeIdsByEntityType', [name], 0)[0]


def asset_id(product):
    return asset.AssetCatalogRequestBus(
        bus.Broadcast, 'GetAssetIdByPath', ANIM_DIR + product, math.Uuid(), False)


for stale in ("Fused52", "BlockGLB", "BlockFBX", "BlockQA", "BlockGLBUnit", "RefQA",
              "Fused52QA"):
    old = general.find_editor_entity(stale)
    if old is not None and old.IsValid():
        editor.ToolsApplicationRequestBus(bus.Broadcast, 'DeleteEntityById', old)
        print("deleted stale", stale)

# The parent must be a real entity. Passing `entity.EntityId()` (invalid) creates an orphan, and
# a level saved from a session that held one came back with `[Error] (Prefab) - ... lacks 'Parent
# Entity' value in TransformComponent of Entity (... 'Basic')` on the next load (26 Nov 23:23).
# The level's own entities are children of an entity named "Basic", so the character goes there.
root = general.find_editor_entity("Basic")
if root is None or not root.IsValid():
    raise RuntimeError("no valid 'Basic' entity: refusing to create a parentless character")
print("PARENT", root, "valid", root.IsValid())
eid = editor.ToolsApplicationRequestBus(
    bus.Broadcast, 'CreateNewEntityAtPosition',
    math.Vector3(POS[0], POS[1], 0.0), root)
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

components.TransformBus(bus.Event, 'SetLocalUniformScale', eid, 1.0)
components.TransformBus(bus.Event, 'SetWorldTranslation',
                        eid, math.Vector3(POS[0], POS[1], 0.0))
general.set_current_view_rotation(VIEW_PITCH, VIEW_YAW, 0.0)
general.set_current_view_position(POS[0], POS[1] + VIEW_BACK, VIEW_Z)
general.update_viewport()
print("ENTITY", eid)
