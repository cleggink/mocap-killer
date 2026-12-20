#!/usr/bin/env python3
"""D31 regression: a project without a `source` block must report, not raise KeyError.

`mocap/project_workspace.media_path` and `mocap/project_storage.source_video` both
read `state['source']['path']` with no guard, so opening any project whose
`project.json` predates the source block (or was hand-edited) died with a bare
`KeyError: 'source'` instead of naming the problem.

Run it with the GUI runtime, which has the app's imports:

    .venv-app/bin/python tools/project_source_guard.py

Exit 0 means both call sites raise ValueError with the "no source video recorded"
message and a project that does record a source still resolves it.
"""
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "_rgbmocap"))

from mocap import project_storage as storage  # noqa: E402
from mocap import project_workspace as workspace  # noqa: E402

MESSAGE = "no source video recorded"


def main() -> int:
    root = Path(tempfile.mkdtemp(prefix="source-guard-"))
    state = {"workspace_version": workspace.VERSION, "active_model": "exmr", "models": {}}
    (root / "project.json").write_text(json.dumps(state))

    failures = []
    for label, call in (("media_path", lambda: workspace.media_path(root, state)),
                        ("source_video", lambda: storage.source_video(root, state))):
        try:
            call()
        except KeyError as exc:
            failures.append("%s still raises KeyError %r" % (label, exc))
        except ValueError as exc:
            if MESSAGE not in str(exc):
                failures.append("%s raised ValueError without the explanation: %s" % (label, exc))
            else:
                print("%-13s ok - ValueError: %s" % (label, exc))
        else:
            failures.append("%s returned a path for a project with no source" % label)

    recorded = dict(state, source={"path": "/tmp/example.mp4"})
    try:
        resolved = workspace.media_path(root, recorded)
    except (KeyError, ValueError) as exc:
        failures.append("a recorded source no longer resolves: %r" % (exc,))
    else:
        if Path(resolved) != Path("/tmp/example.mp4"):
            failures.append("recorded source resolved to %s" % resolved)
        else:
            print("%-13s ok - %s" % ("recorded", resolved))

    for line in failures:
        print("FAIL " + line, file=sys.stderr)
    print("PROJECT_SOURCE_GUARD:%s" % ("ok" if not failures else "failed"))
    return 0 if not failures else 1


if __name__ == "__main__":
    sys.exit(main())
