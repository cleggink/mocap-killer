"""Try creating an actor entity through the gem's fluent builder."""
import json

import ai_companion.api as api

b = api.build_entity("ThanosProbe1").at_position(0.0, 0.0, 0.0)
for comp in ("Mesh", "Actor", "Simple Motion", "Anim Graph"):
    try:
        b = b.with_component(comp)
        print("added component:", comp)
    except Exception as exc:
        print("component ERR", comp, type(exc).__name__, exc)

try:
    eid = b.build()
    print("built:", eid)
except Exception as exc:
    print("build ERR", type(exc).__name__, exc)
    raise SystemExit

try:
    info = api.inspect_entity(eid)
    print("INSPECT", json.dumps(info)[:3000] if not isinstance(info, str) else info[:3000])
except Exception as exc:
    print("inspect ERR", type(exc).__name__, exc)
