"""Bind and play-mode stills of the rigged take, one capture per agent call.

Send it with one line in front that says what this call should do:

    python3 tools/o3de_agent.py "$(printf "ACTION='shot'\nSLOT=3\n%s" \
        "$(cat tools/o3de_play_capture.py)")"

ACTIONS
    probe  -- what this editor build offers for play mode, and the anim graph
              asset ids; captures nothing
    bind   -- one still in bind pose (no play mode) to SHOT_DIR/bind.ppm
    start  -- enter game mode, print the mode; captures nothing
    simstart -- enter simulation mode instead (renders from the parked editor
              camera; game mode here renders through the level's own camera,
              so the parked view is ignored)
    simstop -- leave simulation mode
    shot   -- one still to SHOT_DIR/s<SLOT>.ppm
    stop   -- leave game mode

Why one capture per call: `FrameCaptureRequestBus` honours a single request per
frame, so a second request inside the same script overwrites the first (recorded
in docs/QA_REPORT.md). The caller waits between calls instead.

`general.CaptureScreenshot` does not exist in this build; the Atom frame-capture
bus (`azlmbr.atom.FrameCaptureRequestBus` — `import atom` on its own raises
ModuleNotFoundError) does, and writes PPM at the viewport resolution
(1205x647 here).
"""

import os

ACTION = globals().get("ACTION", "probe")
SLOT = globals().get("SLOT", 1)
SHOT_DIR = globals().get(
    "SHOT_DIR", "/home/zero/Public/Project_mocap-killer/media/o3de_take6")
LEVEL_PATH = "/home/zero/O3DE/Projects/Test/Levels/ESB_Level/ESB_Level.prefab"

import azlmbr.bus as bus
import azlmbr.legacy.general as general

os.makedirs(SHOT_DIR, exist_ok=True)


def level_guard():
    if general.get_current_level_name() != "ESB_Level":
        raise RuntimeError("level is %r, not ESB_Level; stop"
                           % (general.get_current_level_name(),))


def capture(path):
    import azlmbr.atom as atom  # the capture bus lives here, not in a top-level `atom`
    outcome = atom.FrameCaptureRequestBus(
        bus.Broadcast, "CaptureScreenshot", path)
    ok = outcome.IsSuccess() if hasattr(outcome, "IsSuccess") else bool(outcome)
    size = os.path.getsize(path) if os.path.exists(path) else 0
    print("CAPTURE", path, "ok", ok, "bytes", size, "exists", os.path.exists(path))


if ACTION == "probe":
    print("GENERAL_GAME", [n for n in dir(general)
                           if "game" in n.lower() or "sim" in n.lower()])
    print("LEVEL", general.get_current_level_name())
elif ACTION == "bind":
    level_guard()
    capture(os.path.join(SHOT_DIR, "bind.ppm"))
elif ACTION == "start":
    level_guard()
    print("HAS_ENTER", hasattr(general, "enter_game_mode"))
    general.enter_game_mode()
    print("MODE_AFTER", [n for n in dir(general) if "game" in n.lower()])
elif ACTION == "simstart":
    level_guard()
    general.enter_simulation_mode()
    print("SIM_AFTER", general.is_in_simulation_mode())
elif ACTION == "simstop":
    general.exit_simulation_mode()
    print("SIM_STOPPED")
elif ACTION == "shot":
    level_guard()
    capture(os.path.join(SHOT_DIR, "s%02d.ppm" % SLOT))
elif ACTION == "stop":
    general.exit_game_mode()
    print("MODE_STOPPED")
else:
    raise RuntimeError("unknown ACTION %r" % (ACTION,))
