"""Find the catalog path form that resolves our products."""
import azlmbr.asset as asset
import azlmbr.bus as bus
import azlmbr.math as math

ZERO = "{00000000-0000-0000-0000-000000000000}"

candidates = [
    "characters/thanos/animation/thanos_dropkick.motion",
    "characters/thanos/animation/thanos_dropkick.fbx.motion",
    "characters/thanos/animation/thanos_dropkick.fbx",
    "characters/thanos/animation/thanos_dropkick",
    "linux/assets/characters/thanos/animation/thanos_dropkick.motion",
    "characters/thanos/thanos.azmodel",
    "characters/thanos/thanos.gltf",
    "characters/thanos/thanos.fbx",
    "actors/rin.fbx",
]
for path in candidates:
    try:
        aid = asset.AssetCatalogRequestBus(bus.Broadcast, "GetAssetIdByPath", path, math.Uuid(), False)
        text = str(aid)
        print(("HIT " if not text.startswith(ZERO) else "miss"), path, text)
    except Exception as exc:
        print("ERR", path, type(exc).__name__, exc)
