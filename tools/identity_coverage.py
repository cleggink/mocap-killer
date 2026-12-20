#!/usr/bin/env python3
"""Prove the stage receipts see the files their stage depends on.

A receipt is only worth anything if it changes when an input changes. Two gaps of
this class were found by hand: the crop source was invisible to `flow_features`/`exmr`
until `silhouette.source_identity()` existed, and the take's focal was invisible to
*every* stage - `calibration.focal()` reads `calibration.json`, but no identity
function referenced it, so installing a measured board would have silently reused
every cached stage computed with the `hypot` default.

This tool writes a calibration into a project, recomputes each stage's identity, and
asserts the identity changed. It never runs a stage and removes the file again, so
caches are untouched.

Run it under an interpreter that has torch: `flow_backend.identity()` records the
torch version, so the QA pose venv cannot import it.

    _rgbmocap/runtime/bin/python tools/identity_coverage.py \
        --flow-project _rgbmocap/.linux-spike/flow163/flowhmr \
        --exmr-project _rgbmocap/.linux-spike/clip001/exmr

Exit codes: 0 every listed stage is focal-sensitive, 1 one is not, 2 nothing to check.
"""
from __future__ import annotations

import argparse
import importlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "_rgbmocap"))

BACKENDS = (("flow_backend", ("flow_camera", "flow_features", "flow_export"), "flow_project"),
            ("exmr_backend", ("exmr_features", "exmr"), "exmr_project"))
CALIBRATION = {"fx": 1100.08, "fy": 1100.08, "image_size": [1280, 720],
               "note": "identity-coverage probe; written and removed by this tool"}


def check(module_name: str, stages, project: Path) -> list[dict]:
    module = importlib.import_module("mocap." + module_name)
    return [{"stage": stage, "module": module_name,
             **sensitive(lambda: module.identity(project, stage), project)}
            for stage in stages]


def sensitive(identity, project: Path) -> dict:
    """Does this stage's identity change when the take gains a calibration?"""
    before = json.dumps(identity(), sort_keys=True, default=str)
    written = project / "calibration.json"
    existed = written.read_bytes() if written.exists() else None
    try:
        written.write_text(json.dumps(CALIBRATION), encoding="utf-8")
        after = json.dumps(identity(), sort_keys=True, default=str)
    finally:
        if existed is None:
            written.unlink(missing_ok=True)
        else:
            written.write_bytes(existed)
    # `flow_backend` nests its inputs and `exmr_backend` puts crop/focal at the top,
    # so the key is looked for in both rather than in a substring of the JSON.
    payload = json.loads(before)
    declared = "focal" in set(payload.get("inputs") or {}) | set(payload)
    return {"focal_in_identity": declared, "identity_changed": before != after,
            "ok": bool(declared and before != after)}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    for _, _, flag in BACKENDS:
        parser.add_argument("--" + flag.replace("_", "-"), type=Path, default=None)
    parser.add_argument("--json", type=Path, default=None)
    args = parser.parse_args()

    rows = []
    for module_name, stages, flag in BACKENDS:
        project = getattr(args, flag)
        if project is None:
            continue
        try:
            rows += check(module_name, stages, project.expanduser().resolve())
        except ImportError as error:
            print("%s: %s - run this under an interpreter with torch, e.g. "
                  "_rgbmocap/runtime/bin/python" % (module_name, error), file=sys.stderr)
            return 2
    if not rows:
        print("give --flow-project and/or --exmr-project", file=sys.stderr)
        return 2

    width = max(len(row["stage"]) for row in rows) + 2
    print("%-*s %-14s %-9s %s" % (width, "stage", "module", "focal", "identity changes"))
    for row in rows:
        print("%-*s %-14s %-9s %s" % (width, row["stage"], row["module"],
                                      "yes" if row["focal_in_identity"] else "NO",
                                      "yes" if row["identity_changed"] else "NO"))
    failed = [row["stage"] for row in rows if not row["ok"]]
    print("")
    print("%d/%d stages are focal-sensitive" % (len(rows) - len(failed), len(rows)))
    if failed:
        print("NOT SENSITIVE: %s" % ", ".join(failed))
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps({"rows": rows, "not_sensitive": failed}, indent=2),
                             encoding="utf-8")
        print("report: %s" % args.json)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
