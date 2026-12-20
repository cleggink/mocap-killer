"""Collect asset ids for the per-clip glTF files from the Asset Processor's database.

    python3 tools/collect_clip_ids.py OUT.json

Writes `{"actor": {...}, "clips": [{"name", "guid", "subId", "hint"}]}` for every
`mixamo_clips/<clip>.motion` product whose source is a per-clip GLB.
"""

import json
import sqlite3
import sys
import uuid

DB = "/home/zero/O3DE/Projects/Test/Cache/assetdb.sqlite"


def ident(prod, sub, guid):
    hint = prod.split("/", 1)[1] if "/" in prod else prod
    return {"guid": "{" + str(uuid.UUID(bytes=guid)).upper() + "}",
            "subId": sub & 0xFFFFFFFF,
            "hint": hint}


def main():
    folder = sys.argv[2] if len(sys.argv) > 2 else "mixamo_clips"
    con = sqlite3.connect("file:%s?mode=ro" % DB, uri=True)
    cur = con.cursor()
    rows = cur.execute("""
    select lower(p.ProductName), p.SubID, s.SourceGuid, lower(s.SourceName)
    from Products p join Jobs j on p.JobPK=j.JobID join Sources s on j.SourcePK=s.SourceID
    where lower(s.SourceName) like ?
    """, ("%%%s/%%" % folder,)).fetchall()

    motions, actors = {}, {}
    for prod, sub, guid, source in rows:
        clip = source.rsplit("/", 1)[-1].rsplit(".", 1)[0]
        if prod.endswith(".motion") and "/%s/" % folder in prod:
            motions[clip] = dict(ident(prod, sub, guid), name=clip)
        elif prod.endswith(".actor"):
            actors[clip] = ident(prod, sub, guid)

    clip_names = sorted(motions)
    actor_name = clip_names[0] if clip_names else None
    fallback = actors.get(actor_name)
    for name in clip_names:
        motions[name]["actor"] = actors.get(name, fallback)
    out = {"actor": fallback, "clips": [motions[n] for n in clip_names],
           "actor_source": actor_name}
    json.dump(out, open(sys.argv[1], "w"), indent=1)
    print("CLIPS", len(out["clips"]), "ACTOR", actor_name,
          "missing_actor", len(actors) < 1)


if __name__ == "__main__":
    main()
