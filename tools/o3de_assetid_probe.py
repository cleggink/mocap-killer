"""Probe Uuid/AssetId construction from strings.

Run inside the editor via tools/o3de_agent.py.
"""
import azlmbr.asset as asset
import azlmbr.math as math

GUID = "{A863EE1B-8CFD-4EDD-BA0D-1CEC2879AD44}"

uuid = None
for ctor in (lambda: math.Uuid(GUID), lambda: math.Uuid.CreateFromString(GUID)):
    try:
        uuid = ctor()
        print("uuid ok:", uuid.ToString())
        break
    except Exception as exc:
        print("uuid ctor ERR", type(exc).__name__, exc)

if uuid is not None:
    for args in ((uuid, 0), (uuid,)):
        try:
            print("AssetId", len(args), "->", asset.AssetId(*args))
        except Exception as exc:
            print("AssetId ERR", len(args), type(exc).__name__, exc)
