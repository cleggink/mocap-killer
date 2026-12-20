"""Inspect the fluent entity builder."""
import ai_companion.api as api

b = api.build_entity("ThanosActorProbe")
print("builder type:", type(b).__name__)
print("methods:", [n for n in dir(b) if not n.startswith("_")])
for m in ("at", "with_position", "component", "with_component", "add"):
    fn = getattr(b, m, None)
    if fn is not None:
        try:
            import inspect
            print("sig", m, inspect.signature(fn))
        except Exception as exc:
            print("sig", m, "?", exc)
