"""Dump the azlmbr surfaces we need for in-engine actor playback."""
import azlmbr

for name in ("bus", "editor", "asset", "legacy", "scene"):
    mod = getattr(azlmbr, name, None)
    if mod is None:
        print(name, "MISSING")
        continue
    print(name, [n for n in dir(mod) if not n.startswith("_")])
