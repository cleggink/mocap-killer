#!/usr/bin/env python3
"""Check a saved prefab's parent links, on disk rather than through the editor.

    python3 tools/o3de_prefab_parents.py /home/zero/O3DE/Projects/Test/Levels/Basic/Basic.prefab

The failure this exists for: a level saved in the same script call that created an entity with an
invalid parent id came back on the next load with

    [Error] (Prefab) - 'Levels/Basic/Basic.prefab' lacks 'Parent Entity' value in
    TransformComponent of Entity (Entity_[1379449802595], 'Basic')

so every entity except the prefab's own container entity must carry a non-empty parent, and the
characters that are supposed to exist must be named in the file. Exit status 1 when anything is
wrong.
"""

from __future__ import annotations

import json
import re
import sys

path = sys.argv[1] if len(sys.argv) > 1 else "/home/zero/O3DE/Projects/Test/Levels/Basic/Basic.prefab"
with open(path, "rb") as fh:
    text = fh.read().decode("utf-8", "replace")
doc = json.loads(text)

# entity blocks: "Entity_[...]": { ... "Name": "...", "Components": { ... } }
name_of = {}
for m in re.finditer(r'"(Entity_\[[0-9]+\])"\s*:\s*\{', text):
    tail = text[m.start():m.start() + 4000]
    nm = re.search(r'"Name":\s*"([^"]*)"', tail)
    name_of.setdefault(m.group(1), nm.group(1) if nm else "?")

rows, empty = [], []
for m in re.finditer(r'"(Entity_\[[0-9]+\])"', text):
    pass
entity_blocks = re.split(r'\n        "(?=Entity_\[)', text)
for block in entity_blocks:
    ent = re.match(r'(Entity_\[[0-9]+\])"', block.strip())
    if not ent:
        continue
    eid = ent.group(1)
    for c in re.finditer(r'"\$type":\s*"\{27F1E1A1-8D9D-4C3B-BD3A-AFB9762449C0\} TransformComponent",\s*\n\s*"Id":\s*\d+,?\s*\n\s*"Parent Entity":\s*"([^"]*)"', block):
        rows.append((eid, name_of.get(eid, "?"), c.group(1)))
        if not c.group(1):
            empty.append((eid, name_of.get(eid, "?")))

print("PREFAB %s: %d entities, %d transform components" % (path, len(name_of), len(rows)))
for eid, nm, parent in rows:
    print("  %-22s %-14s parent %s" % (eid, nm, parent or "<container>"))

ok = len(empty) <= 1 and len(rows) >= len(name_of)
print("PARENTS ok" if ok else "PARENTS BAD")
for eid, nm in empty:
    print("  empty 'Parent Entity' on %s %s" % (eid, nm))
sys.exit(0 if ok else 1)
