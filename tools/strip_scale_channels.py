"""Drop `scale` animation channels from a GLB, in place.

O3DE's glTF importer cooks an empty 210-byte motion for a GLB whose animation
carries scale channels on every joint; the GLB that already plays correctly has
only translation/rotation channels. The buffers are left alone (unused accessors
are harmless), only the animation channel/sampler tables shrink.

    python3 tools/strip_scale_channels.py FILE.glb [...]
"""

import json
import struct
import sys


def strip(path):
    raw = open(path, "rb").read()
    magic, version, total = struct.unpack_from("<III", raw, 0)
    assert magic == 0x46546C67, path
    offset, chunks = 12, []
    while offset < len(raw):
        length, ctype = struct.unpack_from("<II", raw, offset)
        chunks.append((ctype, raw[offset + 8: offset + 8 + length]))
        offset += 8 + length

    out_chunks, removed = [], 0
    for ctype, data in chunks:
        if ctype != 0x4E4F534A:  # JSON
            out_chunks.append((ctype, data))
            continue
        doc = json.loads(data)
        for anim in doc.get("animations", []):
            keep = [c for c in anim["channels"] if c["target"].get("path") != "scale"]
            removed += len(anim["channels"]) - len(keep)
            used = {c["sampler"] for c in keep}
            old_samplers = anim.get("samplers", [])
            anim["samplers"] = [s for i, s in enumerate(old_samplers) if i in used]
            remap = {old: new for new, old in enumerate(sorted(used))}
            for c in keep:
                c["sampler"] = remap[c["sampler"]]
            anim["channels"] = keep
        text = json.dumps(doc, separators=(",", ":")).encode()
        text += b" " * ((4 - len(text) % 4) % 4)
        out_chunks.append((ctype, text))

    body = b""
    for ctype, data in out_chunks:
        body += struct.pack("<II", len(data), ctype) + data
    new = struct.pack("<III", magic, version, 12 + len(body)) + body
    open(path, "wb").write(new)
    return removed, len(new)


if __name__ == "__main__":
    for path in sys.argv[1:]:
        removed, size = strip(path)
        print("STRIPPED", path, "channels", removed, "bytes", size)
