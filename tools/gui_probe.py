"""Launch the RGB MoCap main window with Qt offscreen and check criterion 1.

Criterion 1 (AGENTS.md section 4) asks for a window that builds with a fully
populated menu bar, no Windows-only shims, and a clean shutdown. This builds the
real `MainWindow`, records every menu and its actions, checks the widgets the
test plan refers to — by the names the app actually uses — then closes the window
and verifies that no worker thread is left running.

Before 2026-11-19 the probe did none of that last part: it printed the menu tree
and let the interpreter exit, so the five loader threads built with the window
were destroyed while running and the process aborted with
`QThread: Destroyed while thread '' is still running` (exit 134). A clean close
is part of launching, so it is part of the check.

Run: .venv-app/bin/python tools/gui_probe.py
Exit code 0 only when every check below passes.
"""
from __future__ import annotations

import json
import os
import sys
import traceback

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
APP_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "_rgbmocap")
sys.path.insert(0, APP_DIR)

REQUIRED_MENUS = ("File", "View", "Help")
# Names the app really exposes. `video_track` appears in the old test plan but was
# never a widget here; the video surface is `video_view` and the timeline is `slider`.
REQUIRED_WIDGETS = {
    "video_view": "VideoView",
    "slider": "TimelineSlider",
    "motion_view": "MotionView",
    "bone_overlay": "QCheckBox",
}

result: dict = {"menus": [], "widgets": {}, "errors": [], "checks": {}}
exit_code = 0
try:
    from PySide6.QtWidgets import QApplication, QMenuBar
    from PySide6.QtCore import QThread
    from PySide6 import __version__ as pyside_version

    app = QApplication([])
    result["pyside"] = pyside_version
    from mocap.gui import MainWindow

    window = MainWindow(None)
    result["window_title"] = window.windowTitle()
    bar: QMenuBar = window.menuBar()
    # PySide hands back a menu() wrapper it may own; if that wrapper dies, the QMenu
    # and every QAction in it are deleted, and the window's own references go stale.
    # That is what made this probe corrupt the window it was measuring (a later
    # setEnabled raised 'Internal C++ object already deleted'). Hold them explicitly.
    # No longer needs to hold anything: the window keeps every QMenu and QAction in
    # `held_menus`/`held_actions` (D24), so walking `action.menu()` here can no longer
    # delete the tree it is measuring. That ownership gap was the D24 failure.
    for action in bar.actions():
        menu = action.menu()
        entry = {"title": action.text().replace("&", ""), "actions": []}
        if menu is not None:
            for item in menu.actions():
                if item.isSeparator():
                    entry["actions"].append("---")
                else:
                    entry["actions"].append(item.text().replace("&", ""))
        result["menus"].append(entry)

    for name in REQUIRED_WIDGETS:
        widget = getattr(window, name, None)
        result["widgets"][name] = type(widget).__name__ if widget is not None else None

    titles = [m["title"] for m in result["menus"]]
    result["checks"]["menus_present"] = all(t in titles for t in REQUIRED_MENUS)
    result["checks"]["menus_populated"] = all(
        any(m["title"] == t and [a for a in m["actions"] if a != "---"] for m in result["menus"])
        for t in REQUIRED_MENUS)
    result["checks"]["widgets_present"] = all(result["widgets"].get(k) == v
                                              for k, v in REQUIRED_WIDGETS.items())
    view_actions = next((m["actions"] for m in result["menus"] if m["title"] == "View"), [])
    result["checks"]["view_actions"] = view_actions
    # Recorded but never asserted before 2026-11-20: an empty View menu passed.
    result["checks"]["view_actions_present"] = bool([a for a in view_actions if a != "---"])

    # The probe used to pass while the documented launch (`python3 _rgbmocap/app.py`)
    # could not start at all, because it ran itself under the app runtime and never
    # compared. The launcher is the supported entry point, so the interpreter must be
    # the one it selects; otherwise this run proves nothing about launching.
    launcher = os.path.join(os.path.dirname(APP_DIR), "rgbomap")
    expected = os.path.join(APP_DIR, "runtime", "bin", "python")
    running = os.path.realpath(sys.executable)
    result["interpreter"] = running
    result["launcher"] = launcher if os.path.exists(launcher) else None
    result["launch_command"] = f"{launcher} <video>" if os.path.exists(launcher) else None
    result["checks"]["differs_from_launcher"] = bool(os.path.exists(launcher)
                                                     and running != os.path.realpath(expected))
    result["checks"]["launcher_interpreter"] = not result["checks"]["differs_from_launcher"]

    # D24: an unattended run has to be able to tell "finished" from "stalled".
    # The flag is cleared by next_job() when the queue drains; drive it directly,
    # because that is the path a completing stage takes.
    window.jobs = []
    window.busy = True
    try:
        window.next_job()
        completion_error = None
    except Exception as error:  # noqa: BLE001 - reported, not swallowed
        completion_error = f"{type(error).__name__}: {error}"
    result["completion_error"] = completion_error
    # Two separate facts, because they fail differently: the flag is cleared early in
    # next_job(), while the rest of the update (status, progress, menus) can still die.
    result["checks"]["busy_clears"] = window.busy is False
    result["checks"]["completion_completes"] = completion_error is None

    window_size = [window.width(), window.height()]
    window.close()
    app.processEvents()
    running = [(type(t).__name__, t.isRunning()) for t in window.findChildren(QThread)
               if t.isRunning()]
    result["checks"]["threads_stopped"] = not running
    result["running_threads_after_close"] = running
    result["window_size"] = window_size
    passed = all(bool(result["checks"][k]) for k in
                 ("menus_present", "menus_populated", "widgets_present", "threads_stopped",
                  "view_actions_present", "launcher_interpreter", "busy_clears",
                  "completion_completes"))
    result["status"] = "ok" if passed else "incomplete"
    exit_code = 0 if passed else 1
except Exception:  # noqa: BLE001
    result["status"] = "error"
    result["errors"].append(traceback.format_exc())
    exit_code = 2

print("GUI_PROBE:" + json.dumps(result))
raise SystemExit(exit_code)
