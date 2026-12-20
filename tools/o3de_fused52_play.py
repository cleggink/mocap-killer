"""Play-mode capture for the fused52 build: one request per call, on Levels/Basic.

    python3 tools/o3de_agent.py "$(printf "ACTION='shot'\nSLOT=3\n%s" \
        "$(cat tools/o3de_fused52_play.py)")"

ACTIONS
    view     -- park the editor camera on the actor (position and rotation only)
    simstart -- enter simulation mode; the parked camera is what gets captured
    shot     -- one still to SHOT_DIR/s<SLOT>.ppm
    info     -- level name, simulation state, and the frame the viewport is on
    simstop  -- leave simulation mode

Why one capture per call: `FrameCaptureRequestBus` honours a single request per frame, so a
second request inside the same script overwrites the first, and two requests inside one agent
call land in the same frame. The caller waits (3 s) between calls instead.

`tools/o3de_play_capture.py` is Quality's version of this; it hard-codes the retired
`ESB_Level`, and the 26 Nov build lives on `Levels/Basic`.
"""

import os

ACTION = globals().get("ACTION", "info")
SLOT = globals().get("SLOT", 1)
SHOT_DIR = globals().get("SHOT_DIR",
                         "/home/zero/Public/Project_mocap-killer/media/o3de_fused52/play_upright")
# yaw 0 looks along +Y, so the camera sits on -Y to photograph an actor at the origin.
VIEW_BACK, VIEW_Z, VIEW_PITCH, VIEW_YAW = -4.6, 1.15, -4.0, 0.0
LEVEL_PATH = "/home/zero/O3DE/Projects/Test/Levels/Basic/Basic.prefab"

import azlmbr.bus as bus
import azlmbr.legacy.general as general

os.makedirs(SHOT_DIR, exist_ok=True)


def level_guard():
    name = general.get_current_level_name()
    if name != "Basic":
        raise RuntimeError("level is %r, not Basic; stop" % (name,))


if ACTION == "view":
    general.set_current_view_rotation(VIEW_PITCH, VIEW_YAW, 0.0)
    general.set_current_view_position(0.0, VIEW_BACK, VIEW_Z)
    general.update_viewport()
    print("VIEW", general.get_current_view_position(), "rot", VIEW_PITCH, VIEW_YAW)
elif ACTION == "simstart":
    general.set_current_view_rotation(VIEW_PITCH, VIEW_YAW, 0.0)
    general.set_current_view_position(0.0, VIEW_BACK, VIEW_Z)
    general.update_viewport()
    general.enter_simulation_mode()
    print("SIM_AFTER", general.is_in_simulation_mode())
elif ACTION == "shot":
    import azlmbr.atom as atom  # the capture bus lives here, not in a top-level `atom`
    level_guard()
    path = os.path.join(SHOT_DIR, "s%02d.ppm" % SLOT)
    outcome = atom.FrameCaptureRequestBus(bus.Broadcast, "CaptureScreenshot", path)
    ok = outcome.IsSuccess() if hasattr(outcome, "IsSuccess") else bool(outcome)
    print("CAPTURE", path, "ok", ok, "bytes", os.path.getsize(path) if os.path.exists(path) else 0)
elif ACTION == "info":
    print("LEVEL", general.get_current_level_name(),
          "SIM", general.is_in_simulation_mode(),
          "VIEW", general.get_current_view_position())
elif ACTION == "simstop":
    general.exit_simulation_mode()
    print("SIM_STOPPED", general.is_in_simulation_mode())
else:
    raise RuntimeError("unknown ACTION %r" % (ACTION,))
