"""One-motion-node variants of the shipped anim graph, for the playback A/B.

Quality's discriminator is "does the motion tear the actor through the shipping
graph too, or only through a graph with a single motion node". This writes the
second graph without touching the shipped asset:

    python3 tools/animgraph_variant.py --only dropkick   --out /tmp/d.animgraph
    python3 tools/animgraph_variant.py --only sourcetake --out /tmp/s.animgraph

Both variants keep exactly one `AnimGraphMotionNode` as a child of the root state
machine, make it the `entryStateId`, and leave `transitions` empty, so nothing
about the two-node state machine (Dropkick -> SourceTake on `Speed`) is left to
explain a difference. Everything else -- motion ids and weights, `retarget`,
`loop`, `inPlace`, `motionExtraction`, the Speed parameter, the graph-level
`retarget=false` and the motion set -- is copied from the source unchanged.

`retarget` stays true, as shipped: the checkbox is not the variable under test.

The edit is line surgery on the original text, not a re-serialisation: every byte
outside the removed node and transition is the shipping asset's. An XML round-trip
through ElementTree produced a graph the editor accepted but an actor it then did
not draw at all -- a serialisation difference I do not want standing between the
two cells of the A/B.
"""

import argparse
import re

SRC = ("/home/zero/O3DE/Projects/Test/Assets/Characters/Thanos/Animation/"
       "thanos_dropkick.animgraph")
KEEP = {"dropkick": "Dropkick", "sourcetake": "SourceTake"}


MOTION_OPEN = re.compile(
    r'^(\s*)<Class name="AnimGraphMotionNode" field="element" version="3"')
NAME_LINE = re.compile(r'<Class name="AZStd::string" field="name" value="([^"]*)"')
ID_LINE = re.compile(r'<Class name="AZ::u64" field="id" value="([0-9]+)"')
TRANSITION_OPEN = re.compile(
    r'^(\s*)<Class name="AnimGraphStateTransition" field="element" version="3"')
TRANSITIONS_VEC = re.compile(
    r'^(\s*)<Class name="AZStd::vector" field="transitions"')
ENTRY = re.compile(r'(<Class name="AZ::u64" field="entryStateId" value=")([0-9]+)(")')


def block_end(lines, start):
    """Index of the line closing the element opened on `start`."""
    depth = 0
    for i in range(start, len(lines)):
        opens = lines[i].count("<Class")
        closes = lines[i].count("</Class>")
        selfclosed = lines[i].count("/>")
        depth += opens - selfclosed - closes
        if depth == 0 and i > start:
            return i
    raise RuntimeError("unbalanced element from line %d" % (start + 1))


def motion_nodes(lines):
    """(start, end, name, id) for each motion node of the state machine, in order."""
    out = []
    for i, line in enumerate(lines):
        if not MOTION_OPEN.match(line):
            continue
        end = block_end(lines, i)
        name = ident = None
        for probe in lines[i:end + 1]:
            m = NAME_LINE.search(probe)
            if m and name is None:
                name = m.group(1)
            m = ID_LINE.search(probe)
            if m and ident is None:
                ident = m.group(1)
        out.append((i, end, name, ident))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default=SRC)
    ap.add_argument("--only", required=True, choices=sorted(KEEP))
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    with open(args.src, encoding="utf-8") as handle:
        lines = handle.read().splitlines(keepends=True)

    nodes = motion_nodes(lines)
    print("SOURCE_NODES", [n[2] for n in nodes])

    keep = KEEP[args.only]
    kept = [n for n in nodes if n[2] == keep]
    if len(kept) != 1:
        raise RuntimeError("expected one node named %r, found %d" % (keep, len(kept)))
    _, _, _, keep_id = kept[0]

    # (start, end, replacement_lines): drops the other motion node and collapses the
    # whole transitions vector -- elements, conditions and its closing tag -- into the
    # empty self-closing tag the shipping asset uses.
    edits = [(s, e, []) for (s, e, name, _) in nodes if name != keep]
    for i, line in enumerate(lines):
        if TRANSITIONS_VEC.match(line):
            indent = TRANSITIONS_VEC.match(line).group(1)
            edits.append((i, block_end(lines, i), [
                "%s<Class name=\"AZStd::vector\" field=\"transitions\" "
                "type=\"{7BE4AF47-DDD5-5B41-9BE0-6739C8A2694E}\" />\n" % indent]))
            break
    for start, end, replacement in sorted(edits, key=lambda e: e[0], reverse=True):
        lines[start:end + 1] = replacement

    text = "".join(lines)
    text, count = ENTRY.subn(lambda m: m.group(1) + keep_id + m.group(3), text)
    if count != 1:
        raise RuntimeError("expected one entryStateId, rewrote %d" % count)

    with open(args.out, "w", encoding="utf-8") as handle:
        handle.write(text)
    print("VARIANT only=%s entryStateId=%s edits=%d out=%s"
          % (keep, keep_id, len(edits), args.out))


if __name__ == "__main__":
    main()
