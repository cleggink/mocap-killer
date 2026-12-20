"""Full gem function catalog (the API returns JSON strings)."""
import json

import ai_companion.api as api

raw = api.get_available_functions()
data = json.loads(raw) if isinstance(raw, str) else raw
if isinstance(data, dict):
    data = data.get("data", [])
for f in data:
    print("-", f.get("name"), f.get("args"), "|", f.get("description"))
