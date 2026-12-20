"""Save Levels/Basic after the import, and do nothing else.

    python3 tools/o3de_agent.py "$(cat tools/o3de_save_fused52.py)"

This used to create the entity as well. It no longer does: the save is what wrote a level whose
root entity had no parent (`[Error] (Prefab) - ... lacks 'Parent Entity' value in
TransformComponent of Entity (... 'Basic')`, Editor.log 26 Nov 23:23:12), so creation
(`tools/o3de_import_fused52.py`) and saving are separate calls with a frame in between, and the
saved prefab is checked on disk afterwards, not read back through the editor.

The check that decides whether this save is good:

    python3 - <<'EOF'
    import json
    d = json.load(open('/home/zero/O3DE/Projects/Test/Levels/Basic/Basic.prefab'))
    ... every TransformComponent's 'Parent Entity' must be non-empty except the container's ...
    EOF

If the root entity's parent comes back empty, the save is bad: restore the copy taken before the
import and do not reload the level.
"""

NAME = "Fused52"

import azlmbr.legacy.general as general

level = general.get_current_level_name()
if level != "Basic":
    raise RuntimeError("level is %r, not Basic" % (level,))

entity = general.find_editor_entity(NAME)
if entity is None or not entity.IsValid():
    raise RuntimeError("no valid %r entity: run tools/o3de_import_fused52.py first" % (NAME,))
print("ENTITY", NAME, entity, "valid", entity.IsValid())

general.save_level()
print("SAVED_LEVEL", general.get_current_level_name())
