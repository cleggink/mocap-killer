"""Inspect typed EBus classes exposed to Python."""
import azlmbr.bus as bus
import azlmbr.editor as editor

for cls_name in ("EditorComponentAPIBus", "EditorEntityContextRequestBus", "EditorEntityAPIBus", "EditorToolsApplicationRequestBus"):
    cls = getattr(editor, cls_name, None)
    if cls is None:
        print(cls_name, "MISSING")
        continue
    print(cls_name, [n for n in dir(cls) if not n.startswith("_")])

try:
    eid = editor.EditorEntityContextRequestBus(bus.Broadcast, "CreateEditorEntity")
    print("created via EditorEntityContextRequestBus:", eid, getattr(eid, "IsValid", lambda: "?")())
except Exception as exc:
    print("create ERR", type(exc).__name__, exc)
