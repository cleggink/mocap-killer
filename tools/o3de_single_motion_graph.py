"""Copy an O3DE anim graph down to a single motion node, so a take plays once.

The project's `block_52.animgraph` is a two-take experiment: the root state machine
holds two `AnimGraphMotionNode` children (`Block` and `SourceTake`) that both name the
same motion asset, plus a Speed-driven 0.3 s transition between them. Both nodes also
carry `retarget: true`. In the engine that mixed two phases of one take into a single
pose, which inflates every blended region (chest, shoulders, arms) while the legs,
near-identical in both phases, stay clean.

This cuts the file down to the entry motion node only: no second node, no transitions,
`retarget` off. What is left is one node with one motion entry, so what the engine plays
is the delivered take and nothing else.

    python3 tools/o3de_single_motion_graph.py \
        --src /home/zero/O3DE/Projects/Test/Assets/Characters/Mocap52/block_52.animgraph \
        --dst /home/zero/O3DE/Projects/Test/Assets/Characters/Mocap52/block_52_single.animgraph \
        --keep Block

The edit is line surgery on the serialized ObjectStream rather than an ElementTree
rewrite: the engine's reader does not care about whitespace, but keeping the original
text untouched outside the removed subtrees makes the diff reviewable.
"""

from __future__ import annotations

import argparse
import re
import sys
import xml.etree.ElementTree as ET

MOTION_NODE = 'class name="AnimGraphMotionNode" field="element"'.lower()


def element_span(lines, start):
    """Return (first, last) line indices of the <Class ...>...</Class> subtree at start."""
    depth = 0
    for i in range(start, len(lines)):
        line = lines[i]
        stripped = line.strip()
        if stripped.startswith("<Class"):
            if stripped.endswith("/>"):
                pass                      # self-closing: no depth change
            else:
                depth += 1
        if "</Class>" in line:
            depth -= 1
        if depth <= 0 and i > start or (depth <= 0 and i == start and "</Class>" in line):
            return start, i
    raise ValueError("unterminated <Class> element at line %d" % (start + 1,))


def node_name(lines, first, last):
    for line in lines[first:last + 1]:
        m = re.search(r'field="name" value="([^"]*)"', line)
        if m:
            return m.group(1)
    return None


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", required=True)
    ap.add_argument("--dst", required=True)
    ap.add_argument("--keep", default="Block", help="motion node name to keep")
    args = ap.parse_args(argv)

    with open(args.src, "r", encoding="utf-8") as fh:
        lines = fh.read().split("\n")

    starts = [i for i, line in enumerate(lines) if MOTION_NODE in line.lower()]
    if not starts:
        sys.exit("no AnimGraphMotionNode in %s" % (args.src,))

    spans = {node_name(lines, *element_span(lines, s)): element_span(lines, s) for s in starts}
    print("motion nodes:", {name: (a + 1, b + 1) for name, (a, b) in spans.items()})
    if args.keep not in spans:
        sys.exit("no motion node named %r" % (args.keep,))

    drop = []
    for name, span in spans.items():
        if name != args.keep:
            drop.append(span)
    for i, line in enumerate(lines):
        if '<Class name="AnimGraphStateTransition" field="element"' in line:
            drop.append(element_span(lines, i))
    drop.sort(reverse=True)

    for first, last in drop:
        print("drop lines %d-%d: %s" % (first + 1, last + 1, lines[first].strip()[:70]))
        del lines[first:last + 1]

    text = "\n".join(lines)
    kept = [node_name(lines, *element_span(
        lines, i)) for i, line in enumerate(lines) if MOTION_NODE in line.lower()]
    if kept != [args.keep]:
        sys.exit("expected exactly [%r] left, got %r" % (args.keep, kept))

    # No retargeting: with one motion on the matching skeleton it can only introduce error.
    seen = element_span(lines, next(i for i, line in enumerate(lines) if MOTION_NODE in line.lower()))
    for i in range(seen[0], seen[1] + 1):
        lines[i] = lines[i].replace('field="retarget" value="true"',
                                    'field="retarget" value="false"')
    text = "\n".join(lines)
    with open(args.dst, "w", encoding="utf-8") as fh:
        fh.write(text)

    # --- validate what a reader will see ---------------------------------------------
    root = ET.parse(args.dst).getroot()
    nodes = [c for c in root.iter("Class") if c.get("name") == "AnimGraphMotionNode"]
    trans = [c for c in root.iter("Class") if c.get("name") == "AnimGraphStateTransition"]
    ids = {}
    for node in nodes:
        for c in node.iter("Class"):
            if c.get("field") == "id":
                ids[c.get("name")] = c
    entry = next((c.get("value") for c in root.iter("Class")
                  if c.get("field") == "entryStateId"), None)
    kept_id = next((c.get("value") for c in nodes[0].iter("Class") if c.get("field") == "id"), None)
    retarget = [c.get("value") for c in nodes[0].iter("Class") if c.get("field") == "retarget"]
    motion_ids = [c.get("value") for c in nodes[0].iter("Class")
                  if c.get("field") == "value1"]
    print("VALIDATED nodes=%d transitions=%d entryStateId=%s keptId=%s retarget=%s motions=%s"
          % (len(nodes), len(trans), entry, kept_id, retarget, motion_ids))
    if len(nodes) != 1 or trans or entry != kept_id or retarget != ["false"]:
        sys.exit("validation failed")
    print("WROTE", args.dst)


if __name__ == "__main__":
    main()
