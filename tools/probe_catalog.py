"""Diagnose catalog lookups."""
import azlmbr.asset as asset
import azlmbr.bus as bus
import azlmbr.math as math

P = "characters/thanos/animation/thanos_dropkick.motion"

for clear in (False, True):
    try:
        aid = asset.AssetCatalogRequestBus(bus.Broadcast, "GetAssetIdByPath", P, math.Uuid(), clear)
        print("clear=%s ->" % clear, aid)
    except Exception as exc:
        print("clear=%s ERR" % clear, type(exc).__name__, exc)

try:
    info = asset.AssetCatalogRequestBus(bus.Broadcast, "GetAssetInfo", P)
    print("GetAssetInfo ->", info)
except Exception as exc:
    print("GetAssetInfo ERR", type(exc).__name__, exc)

try:
    ids = asset.AssetCatalogRequestBus(bus.Broadcast, "GetAllProductPaths", P)
    print("all paths type", type(ids).__name__, len(ids))
except Exception as exc:
    print("GetAllProductPaths ERR", type(exc).__name__, exc)
