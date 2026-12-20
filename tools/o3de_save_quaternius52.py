"""Save Levels/Basic after importing Quaternius52, and do nothing else.

    python3 tools/o3de_agent.py "$(cat tools/o3de_save_quaternius52.py)"

Creation and saving stay in separate agent calls: a save written in the same call that created
the entity is what produced a prefab whose root entity had no parent (Editor.log 26 Nov
23:23:12). The saved prefab is checked on disk afterwards with
`python3 tools/o3de_prefab_parents.py /home/zero/O3DE/Projects/Test/Levels/Basic/Basic.prefab`.
"""

NAME = "Quaternius52"

import azlmbr.legacy.general as general

level = general.get_current_level_name()
if level != "Basic":
    raise RuntimeError("level is %r, not Basic" % (level,))

entity = general.find_editor_entity(NAME)
if entity is None or not entity.IsValid():
    raise RuntimeError("no valid %r entity: run tools/o3de_import_quaternius52.py first" % (NAME,))
print("ENTITY", NAME, entity, "valid", entity.IsValid())

general.save_level()
print("SAVED_LEVEL", general.get_current_level_name())
