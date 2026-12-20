"""Play-mode capture for the Quaternius52 build: one request per call, on Levels/Basic.

    python3 tools/o3de_agent.py "$(printf "ACTION='shot'\\nSLOT=3\\n%s" \
        "$(cat tools/o3de_quaternius_play.py)")"

ACTIONS view / simstart / shot / info / simstop -- same protocol as `o3de_fused52_play.py`,
which documents why each capture needs its own agent call: `FrameCaptureRequestBus` honours one
request per frame, so two inside one call land in the same frame.

The entity stands at x = +1.6 (beside Fused52) and is scaled to 0.48 of the catalogue's 3.76 m,
so the camera parks on that x and the same 1.15 m height as the other character.
"""

import os

ACTION = globals().get("ACTION", "info")
SLOT = globals().get("SLOT", 1)
SHOT_DIR = globals().get("SHOT_DIR", "/home/zero/Public/Project_mocap-killer/media/o3de_quaternius/play")
ENTITY_X = 1.6
VIEW_BACK, VIEW_Z, VIEW_PITCH, VIEW_YAW = -4.6, 1.15, -4.0, 0.0

import azlmbr.bus as bus
import azlmbr.legacy.general as general

os.makedirs(SHOT_DIR, exist_ok=True)


def park():
    general.set_current_view_rotation(VIEW_PITCH, VIEW_YAW, 0.0)
    general.set_current_view_position(ENTITY_X, VIEW_BACK, VIEW_Z)
    general.update_viewport()


if ACTION == "view":
    park()
    print("VIEW", general.get_current_view_position())
elif ACTION == "simstart":
    park()
    general.enter_simulation_mode()
    print("SIM_AFTER", general.is_in_simulation_mode())
elif ACTION == "shot":
    import azlmbr.atom as atom
    if general.get_current_level_name() != "Basic":
        raise RuntimeError("level is %r, not Basic" % (general.get_current_level_name(),))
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
