"""Intrinsics for a take: measured when a calibration exists, assumed when not.

`tools/calibrate_focal.py` turns one checkerboard clip into the `K` read here, and
`tools/make_calibration_clip.py` proves that estimator recovers a synthetic focal it
never saw. The pipeline asks this module instead of writing `hypot(width, height)`
itself, so a measured number is used wherever one has been recorded and the default
survives only as a fallback with a reason attached.

A calibration is looked for in `<project>/calibration.json`, then
`<project>/../calibration.json` (a people group shares its scene camera), then
`$RGBMOCAP_CALIBRATION`, then `out/calibration.json` in this repository.

It records the frame size it was taken at, and focal length in pixels scales with
image width (same lens, no digital zoom): a 1920x1080 calibration answers a 1280x720
take as `fx * 1280/1920`, and the source string says so. A change of aspect is refused
rather than rescaled, because that means a crop, a different lens mode, or a zoom.

Nothing here raises: a malformed file falls through to the next candidate, and no
candidate at all returns the `hypot` default.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
from pathlib import Path

ENVIRONMENT_VARIABLE = "RGBMOCAP_CALIBRATION"
# `calibrate_focal.py` writes `image_size`; `resolution` is the same thing spelled
# differently in a hand-written file.
RESOLUTION_KEYS = ("image_size", "resolution")


def _paths(project=None) -> list[Path]:
    paths: list[Path] = []
    if project is not None:
        project = Path(project)
        paths += [project / "calibration.json", project.parent / "calibration.json"]
    explicit = os.environ.get(ENVIRONMENT_VARIABLE)
    if explicit:
        paths.append(Path(explicit))
    return paths + [Path(__file__).resolve().parents[2] / "out" / "calibration.json"]


def _entry(project=None) -> tuple[dict | None, Path | None]:
    """The first calibration that parses to a dict, and the path it came from."""
    for candidate in _paths(project):
        try:
            value = json.loads(Path(candidate).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(value, dict):
            return value, Path(candidate)
    return None, None


def _measured(entry: dict) -> float | None:
    """`fx` in pixels from a calibration entry, or None when it carries none."""
    value = entry.get("fx")
    if value is None:
        # calibrate_focal.py writes K = [[fx,0,cx],[0,fy,cy],[0,0,1]]; the two
        # diagonals differ slightly, so fx is their mean.
        try:
            matrix = entry["K"]
            value = (float(matrix[0][0]) + float(matrix[1][1])) / 2.0
        except (KeyError, TypeError, ValueError, IndexError):
            return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def source_identity(project=None) -> str:
    """What this project's focal resolves to, for a stage receipt's identity.

    Without this a stage that reads the focal is cached from its other inputs alone,
    so dropping in a measured calibration would silently reuse every stage computed
    with the `hypot` default. The value changes when the file appears, changes, or
    goes away; the selected path is not hashed so an identical calibration installed
    at a different lookup location does not invalidate a take. A file `focal` would
    reject for having no usable `fx` reads as the default here too, so this cannot
    claim a measurement the take does not use.
    """
    entry, path = _entry(project)
    if entry is None or _measured(entry) is None:
        return "default:hypot"
    try:
        return "measured:" + hashlib.sha256(path.read_bytes()).hexdigest()[:16]
    except OSError:
        return "default:hypot"


def focal(width: float, height: float, project=None) -> tuple[float, str]:
    """Return (fx in pixels for this frame size, where it came from)."""
    assumed = float(math.hypot(width, height))
    entry, path = _entry(project)
    if entry is None:
        return assumed, "hypot(width, height): no calibration.json found"

    measured = _measured(entry)
    if measured is None:
        return assumed, f"hypot(width, height): {path} has no fx"

    taken_at = next((entry[key] for key in RESOLUTION_KEYS
                     if isinstance(entry.get(key), (list, tuple)) and len(entry[key]) == 2),
                    None)
    if taken_at is None:
        return measured, f"measured {path} (resolution not recorded)"
    taken_width, taken_height = float(taken_at[0]), float(taken_at[1])
    if taken_width <= 0 or taken_height <= 0:
        return assumed, f"hypot(width, height): {path} has a bad resolution"
    if abs(taken_width / taken_height - width / height) > 0.01:
        # A different aspect means a crop or a zoom, not a resize: fx does not carry
        # over, and silently rescaling it would invent intrinsics.
        return assumed, (f"hypot(width, height): {path} was taken at "
                         f"{int(taken_width)}x{int(taken_height)}, this take is "
                         f"{int(width)}x{int(height)}")
    if abs(taken_width - width) < 0.5:
        return measured, f"measured {path} at {int(width)}x{int(height)}"
    scale = width / taken_width
    return (measured * scale,
            f"measured {path} at {int(taken_width)}x{int(taken_height)}, "
            f"scaled x{scale:.3f} to {int(width)}x{int(height)}")
