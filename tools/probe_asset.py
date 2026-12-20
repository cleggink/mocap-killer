"""Probe generic EBus access + level state."""
import azlmbr
import azlmbr.bus as bus
import azlmbr.legacy.general as general
import azlmbr.math as math

print("legacy.general:", [n for n in dir(general) if not n.startswith("_")][:40])

for path in (
    "characters/thanos/animation/thanos_dropkick.motion",
    "characters/thanos/animation/thanos_dropkick.actor",
    "characters/thanos/thanos.azmodel",
):
    try:
        aid = bus.Event("AssetCatalogRequestBus", "GetAssetIdByPath", path, math.Uuid.CreateRandom(), False)
        print("ASSET", path, "->", aid, getattr(aid, "IsValid", lambda: "?")())
    except Exception as exc:
        print("ASSET", path, "ERR", type(exc).__name__, exc)

try:
    print("level:", general.get_current_level_name())
except Exception as exc:
    print("level ERR", exc)
