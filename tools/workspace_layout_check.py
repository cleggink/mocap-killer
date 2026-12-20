"""Check the right-hand settings panel at startup, offscreen.

The panel used to open narrower than its own content: the five lock checkboxes
were one row needing 305 px, the sidebar opened at 260 px, and the scroll area's
horizontal bar was disabled, so every combo's drop-down arrow was cut off until
the user dragged the splitter. This builds the real window, measures the panel
at two window sizes and on every model page, and fails if any visible combo is
clipped or the content does not fit the viewport.

Run: QT_QPA_PLATFORM=offscreen .venv-app/bin/python tools/workspace_layout_check.py
Exit 0 only when every case passes.
"""
from __future__ import annotations

import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "_rgbmocap"))

from PySide6.QtWidgets import QApplication, QComboBox, QScrollArea, QWidget  # noqa: E402

from mocap import theme  # noqa: E402
from mocap.gui import MainWindow  # noqa: E402

ok = True


def report(name, passed, detail=""):
    global ok
    ok = ok and passed
    print(("PASS " if passed else "FAIL ") + name + ((" - " + detail) if detail else ""))


def measure(window, label):
    scroll = window.findChild(QScrollArea, "modelSettings")
    sidebar = window.findChild(QWidget, "modelSidebar")
    viewport = scroll.viewport()
    content = scroll.widget()
    clipped = []
    for combo in content.findChildren(QComboBox):
        if not combo.isVisible():
            continue
        left = combo.mapTo(viewport, combo.rect().topLeft()).x()
        if left + combo.width() > viewport.width():
            clipped.append(combo.currentText())
    needed = content.minimumSizeHint().width()
    report(f"{label}: content fits the panel", needed <= viewport.width(),
           f"needs {needed} px, viewport {viewport.width()} px")
    report(f"{label}: no combo is clipped", not clipped, ", ".join(clipped[:3]))
    report(f"{label}: panel opens wider than its minimum", sidebar.width() >= 265,
           f"{sidebar.width()} px")


def main():
    app = QApplication([])
    theme.configure_application(app)
    window = MainWindow(None)
    for width, height in ((1440, 880), (1280, 720)):
        window.resize(width, height)
        window.show()
        app.processEvents()
        measure(window, f"{width}x{height}")
        for index in range(window.model_choice.count()):
            window.model_choice.setCurrentIndex(index)
            app.processEvents()
            measure(window, f"{width}x{height} {window.model_choice.currentData()}")
    window.hide()
    window.close()
    app.processEvents()
    print("WORKSPACE_LAYOUT_CHECK:" + ("ok" if ok else "failed"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
