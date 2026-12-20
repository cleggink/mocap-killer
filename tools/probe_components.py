"""List animation-related components and the gem's own function catalog."""
import json

import ai_companion.api as api

cat = api.get_component_catalog()
print("CAT TYPE", type(cat).__name__)
text = json.dumps(cat) if not isinstance(cat, str) else cat
for token in ("Actor", "Simple Motion", "Anim Graph", "Mesh", "Motion"):
    hits = [seg for seg in text.split("{") if token in seg]
    print(token, "->", len(hits), hits[:2])

fns = api.get_available_functions()
print("FUNCTIONS", json.dumps(fns)[:1500] if not isinstance(fns, str) else fns[:1500])
