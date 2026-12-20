#!/usr/bin/env python3
"""Frozen-install parity: do the runtimes on this machine match the pins?

The registry (``_rgbmocap/installer/runtime-lock.json``) is the frozen install:
each group names its interpreter version and the exact package versions.  A
runtime that drifted from it can pass every stage locally and still fail on a
fresh machine, which is exactly the kind of "works here" gap the Linux port is
not allowed to hide.  This compares, per group:

    python     installed interpreter vs the group's pinned version
    missing    pinned packages that are not installed at all
    extra      installed packages with no pin
    mismatched installed version differs from the pin

    .venv-pose/bin/python tools/install_parity.py            # every runtime present
    .venv-pose/bin/python tools/install_parity.py --runtime runtime_exmr

Exit code 0 only when every compared group has no mismatch and no missing pin.
"Extra" packages are reported but do not fail the check: they are usually
transitive dependencies the lock lists under another group.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
APP = ROOT / "_rgbmocap"
LOCK = APP / "installer" / "runtime-lock.json"


def normalise(name: str) -> str:
    """PEP 503 name form, so ``typing_extensions`` and ``typing-extensions`` are one package."""
    return re.sub(r"[-_.]+", "-", name.strip().lower())


def group_pins(group: dict) -> dict[str, str]:
    return {normalise(p["name"]): p["version"] for p in group.get("packages", [])}


PROBE = (
    "import sys,json,importlib.metadata as m\n"
    "d={}\n"
    "for x in m.distributions():\n"
    "    n=x.metadata['Name']\n"
    "    if n: d.setdefault(n.lower(), x.version)\n"
    "print(json.dumps({'python':'%d.%d.%d' % sys.version_info[:3],'packages':d}))\n"
)


def installed(python: Path) -> tuple[str, dict[str, str]]:
    """Read the interpreter version and distributions without pip (the frozen
    runtimes ship no pip, which is the point of a frozen install)."""
    proc = subprocess.run([str(python), "-c", PROBE],
                          capture_output=True, text=True, check=True)
    payload = json.loads(proc.stdout.strip().splitlines()[-1])
    return payload["python"], {normalise(k): v for k, v in payload["packages"].items()}


def compare(runtime: Path, group: dict) -> dict:
    pins = group_pins(group)
    if not (runtime / "bin" / "python").exists():
        return {"runtime": str(runtime), "group": group["key"], "present": False}
    version, packages = installed(runtime / "bin" / "python")
    missing = sorted(set(pins) - set(packages))
    extra = sorted(set(packages) - set(pins))
    mismatched = {name: {"pin": pins[name], "installed": packages[name]}
                  for name in sorted(set(pins) & set(packages)) if pins[name] != packages[name]}
    return {
        "runtime": str(runtime),
        "group": group["key"],
        "present": True,
        "python": {"pin": group.get("python"), "installed": version,
                   "match": group.get("python") == version},
        "pinned_packages": len(pins),
        "installed_packages": len(packages),
        "missing": missing,
        "mismatched": mismatched,
        "extra_count": len(extra),
        "extra": extra[:40],
        "parity": not missing and not mismatched and group.get("python") == version,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--runtime", action="append", default=None,
                    help="runtime directory name (repeatable); default: every group")
    ap.add_argument("--json", type=Path, default=None)
    args = ap.parse_args()

    lock = json.loads(LOCK.read_text(encoding="utf-8"))
    groups = lock["groups"]
    if args.runtime:
        groups = [g for g in groups if g["target"] in args.runtime or g["key"] in args.runtime]
        if not groups:
            print(f"no group matches {args.runtime}", file=sys.stderr)
            return 2

    reports = []
    for group in groups:
        for target in {group["target"], group["key"]}:
            runtime = APP / target
            if (runtime / "bin" / "python").exists() and not any(
                    r["runtime"] == str(runtime) for r in reports):
                reports.append(compare(runtime, group))

    failed = [r for r in reports if r["present"] and not r["parity"]]
    for r in reports:
        if not r["present"]:
            print(f"{r['group']:>10}: runtime missing ({r['runtime']})")
            continue
        state = "PARITY" if r["parity"] else "DRIFT"
        print(f"{r['group']:>10} {Path(r['runtime']).name:<14} python "
              f"{r['python']['installed']} (pin {r['python']['pin']}) {state}")
        if r["missing"]:
            print(f"           missing   {len(r['missing'])}: {', '.join(r['missing'][:8])}")
        for name, value in list(r["mismatched"].items())[:12]:
            print(f"           mismatch  {name}: pin {value['pin']} != {value['installed']}")
        print(f"           extra     {r['extra_count']} (not compared)")

    report = {"lock": str(LOCK), "lock_version": lock.get("version"),
              "python_versions": lock.get("python_versions"), "runtimes": reports,
              "parity": not failed}
    print()
    print("PARITY" if not failed else f"DRIFT in {', '.join(Path(r['runtime']).name for r in failed)}")
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(report, indent=2) + "\n")
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
