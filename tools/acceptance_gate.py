#!/usr/bin/env python3
"""Run the acceptance gate (G1-G14) against a mocap export.

The gate is defined in `docs/ENGINEERING_HANDOFF.md` ("Source clip for the mocap
pass"); this script is the executable form of it. Every check reports one of:

    PASS     the condition was evaluated and holds
    FAIL     the condition was evaluated and does not hold
    BLOCKED  it could not be evaluated (missing input, missing tool) - never a pass

Exit status: 0 if everything passed, 1 if anything failed, 2 if nothing failed but
something was blocked. A blocked gate is not a working gate, so 2 is not success.

    python3 tools/acceptance_gate.py --export out/mocap_delivery
    python3 tools/acceptance_gate.py --export <dir> --blend out/thanos_rigged.blend \
        --o3de-frames <play-mode-stills> --repeat <dir> --json out/gate_report.json

Inputs are discovered from --export unless a flag overrides them:

    manifest.json      G9 (and cadence hints for G3/G5)
    *.bvh              G2, G3, G4/G5 (root translation), G14 (foot clearance)
    *.fbx              G3, G4, G10 (joint positions, via Blender)
    *.npz, *.npy, *.pt G2 (non-finite scan)
    --blend            G6 (stretch), G4 (if no FBX)
    --o3de-frames      G7 (rendered play-mode frames)
    --repeat           G8 (a second run of the same export, for hashing)
    --pose             G10 (MediaPipe landmarks for the same footage)
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

PASS, FAIL, BLOCKED = "PASS", "FAIL", "BLOCKED"

# Facts measured from media/dropkick_source.webm on 2026-11-15. These are the
# fallback: a delivery that describes its own source in `source_video` is compared
# against that instead, so a second take is not failed for being a second take
# (register D27). The pinned clip applies when the manifest names no facts, and a
# manifest that names only a path is trusted only if that path is this clip.
SOURCE = {
    "sha256": "28896bc32222bc0c8f7ce8aed8df70d266b5669e3d43ae2cdb51ac843d93189c",
    "md5": "3ecc23413b799f2f762825429db6204d",
    "codec": "vp9",
    "width": 1280,
    "height": 720,
    "fps": 50.0,
    "frames": 271,
    "duration": 5.441,
}

# Cadence is never assumed: it comes from a BVH Frame Time, the manifest, or frames
# over a declared take duration. G5 and the Blender rows use the same chain.


def source_path(value):
    """A source clip named on the command line or in a manifest, resolved against the
    repository rather than the process working directory.

    `--source` defaults to `media/dropkick_source.webm`; read from another directory that
    path does not exist, and a delivery whose bytes are fine failed G1 for where the gate
    was launched. A relative name always means the same file in this repository.
    """
    path = Path(str(value)).expanduser()
    return path if path.is_absolute() else REPO_ROOT / path


def source_expectation(manifest, source):
    """What the source file is expected to be, and where that expectation came from.

    A delivery describes its own source in `source_video`; when it does, those
    facts replace the pinned clip. A manifest that names only a path is trusted
    only if the path is the pinned clip, so a delivery cannot point the gate at
    arbitrary footage and pass by declaring nothing.
    """
    block = (manifest or {}).get("source_video")
    if block is None:
        return dict(SOURCE), "pinned clip"
    declared = dict(block) if isinstance(block, dict) else {"path": str(block)}
    expected = {key: declared[key] for key in
                ("sha256", "codec", "width", "height", "fps", "frames", "duration")
                if declared.get(key) is not None}
    name = declared.get("path")
    if name:
        same = source_path(name) == source_path(source)
        if not same:
            expected["path_mismatch"] = str(name)
            return expected, "manifest source block"
    if any(key != "path" for key in expected):
        return expected, "manifest source block"
    expected.update({k: SOURCE[k] for k in
                     ("codec", "width", "height", "fps", "frames", "duration")})
    expected["sha256"] = SOURCE["sha256"]
    return expected, "pinned clip, matched by the manifest path"


def take_duration(manifest, expected):
    """The duration the BVH should have: the delivery's own clip block wins.

    The source's *container* duration is not the take's: prepare can resample and the
    container carries padding, so frames/fps is the honest figure when the take declares
    them.
    """
    clip = (manifest or {}).get("clip") or {}
    frames, fps = clip.get("frames"), clip.get("fps")
    if frames and fps:
        return float(frames) / float(fps), "manifest clip, %d frames @ %s fps" % (frames, fps)
    if clip.get("seconds"):
        return float(clip["seconds"]), "manifest clip seconds"
    if expected.get("frames") and expected.get("fps"):
        return float(expected["frames"]) / float(expected["fps"]), "source frames/fps"
    return float((expected or SOURCE).get("duration") or SOURCE["duration"]), "source duration"

STRETCH_GATE = 2.0
HEIGHT_RANGE = (0.5, 2.5)      # metres, root in standing frames. Deliberately wide:
                               # this catches D9-class corruption (497 m, 2**127),
                               # not model scale - two working tools legitimately
                               # differ here (1.19-1.32 m and 0.86-1.02 m).
TRAVEL_WINDOW = 5              # frames in the sustained-mean window (1/6 s at 30 fps)
TRAVEL_MAX_5FRAME_SPEED = 5.0  # m/s, max mean speed over any 5-frame window. This is a
                               # policy choice: a genuine 5.2 m/s sprint for 1/6 s is not
                               # a defect, but a struck pelvis is the right side to err on.
TRAVEL_MAX_PEAK_SPEED = 10.0   # m/s, max single-interval speed; a one-frame pop is a
                               # solver defect, not sustained motion.
STANDING_FRACTION = 0.2        # first 20% of the clip counts as the standing opening
STANDING_JOINT_LIMIT = 150.0   # degrees from rest allowed on feet/toes/hands
CONSECUTIVE_LIMIT = 90.0       # degrees between consecutive frames; a real joint moves
                               # a few tens of degrees at 30-50 fps, while the D-12a pops
                               # measure 166-182, so 180 would wave them through
FRAME_DIFF_MIN = 1.0           # mean |diff| in 0-255 units proving the actor moved
CONTINUITY_BONES = re.compile(r"(foot|toe|upleg|leg|hand|arm)", re.I)


class Check:
    def __init__(self, key, title):
        self.key, self.title = key, title
        self.status = BLOCKED
        self.detail = "not evaluated"
        self.evidence = {}

    def set(self, status, detail, **evidence):
        self.status, self.detail = status, detail
        self.evidence.update(evidence)
        return self

    def as_dict(self):
        return {"check": self.key, "title": self.title, "status": self.status,
                "detail": self.detail, "evidence": self.evidence}


# ----------------------------------------------------------------------------- utils

def run(cmd, timeout=900):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except FileNotFoundError:
        return None
    except subprocess.TimeoutExpired:
        out = subprocess.CompletedProcess(cmd, 124, "", "timeout after %ss" % timeout)
        return out


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def which_blender():
    return shutil.which("blender")


def blender_json(script_body, argv, timeout=1800):
    """Run a Blender script with `-- argv`, returning the JSON it wrote."""
    blender = which_blender()
    if not blender:
        return None, "blender not found on PATH"
    with tempfile.TemporaryDirectory() as tmp:
        script = Path(tmp) / "gate_blender.py"
        out = Path(tmp) / "gate_blender.json"
        script.write_text(script_body)
        proc = run([blender, "-b", "--factory-startup", "--python", str(script),
                    "--", *[str(a) for a in argv], str(out)], timeout=timeout)
        if proc is None:
            return None, "blender could not be launched"
        if not out.exists():
            tail = (proc.stderr or proc.stdout or "").strip().splitlines()[-6:]
            return None, "blender wrote no result (exit %s): %s" % (
                proc.returncode, " | ".join(tail))
        try:
            return json.loads(out.read_text()), None
        except json.JSONDecodeError as exc:
            return None, "blender result was not JSON: %s" % exc


def finite_count(value, path="root"):
    """Recursively count non-finite floats in a nested structure."""
    bad, seen = 0, 0
    if isinstance(value, dict):
        for k, v in value.items():
            b, s = finite_count(v, "%s.%s" % (path, k))
            bad += b
            seen += s
    elif isinstance(value, (list, tuple)):
        for i, v in enumerate(value):
            b, s = finite_count(v, "%s[%d]" % (path, i))
            bad += b
            seen += s
    elif isinstance(value, float):
        seen = 1
        if not math.isfinite(value):
            bad = 1
    elif hasattr(value, "numel"):                     # torch tensor / numpy array
        try:
            import numpy as np
            arr = np.asarray(value.detach().cpu() if hasattr(value, "detach") else value,
                             dtype=float)
            seen = int(arr.size)
            bad = int((~np.isfinite(arr)).sum())
        except Exception:
            seen = 0
    return bad, seen


# ------------------------------------------------------------------------ G1 source

def check_source(path, expected=None, origin="pinned clip"):
    expected = dict(SOURCE) if expected is None else dict(expected)
    chk = Check("G1", "Source integrity")
    if expected.get("path_mismatch"):
        return chk.set(FAIL, "the delivery names source %s, the gate was given %s"
                       % (expected["path_mismatch"], path), expected=expected)
    if not path.exists():
        return chk.set(FAIL, "source clip missing: %s" % path)
    probe = run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-count_frames",
                 "-show_entries",
                 "stream=codec_name,width,height,r_frame_rate,nb_read_frames"
                 ":format=duration,size", "-of", "json", str(path)])
    if probe is None:
        return chk.set(BLOCKED, "ffprobe not found on PATH")
    if probe.returncode != 0:
        return chk.set(FAIL, "ffprobe failed: %s" % probe.stderr.strip()[:200])
    data = json.loads(probe.stdout or "{}")
    stream = (data.get("streams") or [{}])[0]
    fmt = data.get("format") or {}
    try:
        num, den = (stream.get("r_frame_rate") or "0/1").split("/")
        fps = float(num) / float(den or 1)
    except (ValueError, ZeroDivisionError):
        fps = 0.0
    got = {
        "codec": stream.get("codec_name"),
        "width": stream.get("width"),
        "height": stream.get("height"),
        "fps": round(fps, 3),
        "frames": int(stream.get("nb_read_frames") or 0),
        "duration": round(float(fmt.get("duration") or 0.0), 3),
        "size": int(fmt.get("size") or 0),
        "sha256": sha256(path),
    }
    problems = []
    for key in ("codec", "width", "height", "frames"):
        if expected.get(key) is not None and got[key] != expected[key]:
            problems.append("%s %r != %r" % (key, got[key], expected[key]))
    if expected.get("fps") is not None and abs(got["fps"] - expected["fps"]) > 0.01:
        problems.append("fps %s != %s" % (got["fps"], expected["fps"]))
    if expected.get("duration") is not None and abs(got["duration"] - expected["duration"]) > 0.02:
        problems.append("duration %s != %s" % (got["duration"], expected["duration"]))
    if expected.get("sha256") and got["sha256"] != expected["sha256"]:
        problems.append("sha256 mismatch (re-encoded or different footage)")
    if problems:
        return chk.set(FAIL, "; ".join(problems), measured=got, expected=expected)
    return chk.set(PASS, "%d frames @ %.3f fps, %dx%d %s, %.3fs (%s; expectation from %s)"
                   % (got["frames"], got["fps"], got["width"], got["height"], got["codec"],
                      got["duration"],
                      "sha256 match" if expected.get("sha256") else "no sha256 declared",
                      origin), measured=got, expected=expected)


# ------------------------------------------------------------------------ G2 numbers

def scan_file(path):
    """Return (non_finite, values_seen) for one artefact, or (None, reason)."""
    suffix = path.suffix.lower()
    if suffix in (".npz", ".npy"):
        try:
            import numpy as np
            if suffix == ".npz":
                with np.load(path, allow_pickle=False) as bundle:
                    total = bad = 0
                    for name in bundle.files:
                        arr = np.asarray(bundle[name], dtype=float)
                        total += arr.size
                        bad += int((~np.isfinite(arr)).sum())
                    return bad, total
            arr = np.load(path, allow_pickle=False)
            arr = np.asarray(arr, dtype=float)
            return int((~np.isfinite(arr)).sum()), arr.size
        except Exception as exc:
            return None, "numpy could not read it: %s" % exc
    if suffix in (".pt", ".pth", ".ckpt"):
        try:
            import torch
        except ImportError:
            return None, "torch not installed here (scan it where the stage ran)"
        try:
            blob = torch.load(str(path), map_location="cpu", weights_only=False)
        except Exception as exc:
            return None, "torch.load failed: %s" % exc
        return finite_count(blob)
    if suffix == ".json":
        try:
            return finite_count(json.loads(path.read_text()))
        except Exception as exc:
            return None, "invalid JSON: %s" % exc
    if suffix == ".bvh":
        tokens = re.findall(r"[-+]?(?:nan|inf(?:inity)?)",
                            path.read_text(errors="replace"), re.I)
        if not tokens:
            return 0, None
        return len(tokens), None
    if suffix == ".fbx":
        return None, "binary FBX (validated through Blender in G4)"
    return None, "unsupported type"


def check_numbers(export, extra_files):
    chk = Check("G2", "No NaN/inf in any output")
    files = sorted(p for p in export.rglob("*")
                   if p.is_file() and p.suffix.lower() in
                   (".npz", ".npy", ".pt", ".pth", ".ckpt", ".json", ".bvh", ".fbx"))
    files += [p for p in extra_files if p and p.exists()]
    if not files:
        return chk.set(BLOCKED, "no motion artefacts in %s to scan" % export)
    bad_total, scanned, unreadable = 0, [], []
    for path in files:
        bad, seen = scan_file(path)
        if bad is None:
            unreadable.append("%s: %s" % (path.name, seen))
        else:
            scanned.append(path.name)
            bad_total += bad
    if bad_total:
        return chk.set(FAIL, "%d non-finite values across %d file(s)"
                       % (bad_total, len(scanned)), scanned=scanned,
                       unreadable=unreadable)
    if not scanned:
        return chk.set(BLOCKED, "nothing could be parsed: %s" % "; ".join(unreadable))
    detail = "%d file(s) finite" % len(scanned)
    if unreadable:
        detail += "; %d unparsed (%s)" % (len(unreadable), ", ".join(
            u.split(":")[0] for u in unreadable))
    return chk.set(PASS, detail, scanned=scanned, unreadable=unreadable)


# ------------------------------------------------------------------ BVH header parse

def parse_bvh(path):
    text = Path(path).read_text(errors="replace")
    head = text[:text.find("MOTION")] if "MOTION" in text else text
    joints = [ln.split()[1] for ln in head.splitlines()
              if ln.strip().upper().startswith(("ROOT", "JOINT")) and len(ln.split()) > 1]
    frames_match = re.search(r"Frames:\s*(\d+)", text)
    time_match = re.search(r"Frame Time:\s*([0-9.eE+-]+)", text)
    root_channels = []
    for line in head.splitlines():
        parts = line.replace('"', " ").split()
        # Exporters write channel names quoted (the standard) or bare; accept both.
        if parts and parts[0].upper() == "CHANNELS":
            root_channels = parts[2:]
            break
    rows = []
    if "MOTION" in text:
        body = text[text.find("MOTION"):].splitlines()[1:]
        for line in body:
            parts = line.split()
            if len(parts) < 3:
                continue
            try:
                rows.append([float(t) for t in parts])
            except ValueError:
                continue
    return {
        "joints": joints,
        "channels": root_channels,
        "frames": int(frames_match.group(1)) if frames_match else None,
        "frame_time": float(time_match.group(1)) if time_match else None,
        "rows": rows,
    }


BLENDER_FBX = r"""
import bpy, json, sys
argv = sys.argv[sys.argv.index("--") + 1:]
fps, fbx, out = float(argv[0]), argv[1], argv[-1]
scene = bpy.context.scene
scene.render.fps = int(round(fps))
scene.render.fps_base = 1.0
bpy.ops.import_scene.fbx(filepath=fbx)
arms = [o for o in bpy.data.objects if o.type == "ARMATURE"]
arm = arms[0] if arms else None
res = {"armatures": len(arms), "bones": len(arm.data.bones) if arm else 0,
       "scene_fps": scene.render.fps}
if arm and arm.animation_data and arm.animation_data.action:
    lo, hi = arm.animation_data.action.frame_range
    res["action_range"] = [float(lo), float(hi)]
    res["action_frames"] = int(round(float(hi) - float(lo))) + 1
json.dump(res, open(out, "w"))
"""


def motion_glob(export, suffix, select=None):
    files = sorted(export.glob("*" + suffix))
    if select:
        files = [f for f in files if select.lower() in f.name.lower()]
    return files


def pose_cadence(pose):
    """(fps, source) for a MediaPipe sidecar, or (None, None) when it declares neither.

    The sidecar normally states `fps`; if it states a frame count and a duration instead,
    that ratio is usable. `elapsed_s` is extraction time, not clip time, so it is not
    accepted as a substitute.
    """
    try:
        rate = float(pose.get("fps") or 0.0)
    except (TypeError, ValueError):
        rate = 0.0
    if rate > 0:
        return rate, "pose sidecar fps"
    try:
        frames = int(pose.get("frame_count") or len(pose.get("frames") or []))
        seconds = float(pose.get("duration") or pose.get("seconds") or 0.0)
    except (TypeError, ValueError):
        return None, None
    if frames and seconds > 0:
        return frames / seconds, "pose frames / duration"
    return None, None


def export_cadence(export, manifest_fps=None, frames=None, seconds=None, select=None):
    """(fps, source) for the rig, from the same chain G5 uses.

    A BVH's own `Frame Time` wins, then the manifest, then a declared frame count over the
    take duration. There is no constant fallback: a 50 fps take read at 30 would be judged
    against a rate it never had.
    """
    for path in motion_glob(export, ".bvh", select):
        bvh = parse_bvh(path)
        if bvh.get("frame_time"):
            return track_cadence(1.0 / bvh["frame_time"], manifest_fps,
                                 bvh.get("frames"), seconds)
    try:
        declared_frames = int(frames) if frames else None
    except (TypeError, ValueError):
        declared_frames = None
    return track_cadence(None, manifest_fps, declared_frames, seconds)


def check_roundtrip(export, manifest, source_duration, select=None):
    chk = Check("G3", "Skeleton and timing survive a round trip")
    bvhs = motion_glob(export, ".bvh", select)
    fbxs = motion_glob(export, ".fbx", select)
    if not bvhs:
        return chk.set(BLOCKED, "no BVH in %s" % export)
    bvh = parse_bvh(bvhs[0])
    declared_frames = (manifest or {}).get("frames")
    declared_fps = (manifest or {}).get("fps")
    if bvh["frames"] is None or bvh["frame_time"] in (None, 0):
        return chk.set(FAIL, "%s has no MOTION header (Frames/Frame Time)"
                       % bvhs[0].name)
    fps = 1.0 / bvh["frame_time"]
    duration = bvh["frames"] * bvh["frame_time"]
    notes = ["%s: %d joints, %d frames @ %.3f fps (%.3fs)"
             % (bvhs[0].name, len(bvh["joints"]), bvh["frames"], fps, duration)]
    problems = []
    if abs(duration - source_duration) > 0.02:
        problems.append("BVH duration %.3fs != source %.3fs" % (duration, source_duration))
    if declared_frames and declared_frames != bvh["frames"]:
        problems.append("manifest frames %s != BVH %s" % (declared_frames, bvh["frames"]))
    if declared_fps and abs(float(declared_fps) - fps) > 0.01:
        problems.append("manifest fps %s != BVH %.3f" % (declared_fps, fps))
    if not fbxs:
        return chk.set(BLOCKED, "; ".join(notes + problems + ["no FBX to re-import"]),
                       bvh={"joints": len(bvh["joints"]), "frames": bvh["frames"],
                            "fps": round(fps, 3), "duration": round(duration, 3)})
    result, err = blender_json(BLENDER_FBX, [fps, str(fbxs[0])])
    if result is None:
        return chk.set(BLOCKED, "%s; FBX re-import blocked: %s"
                       % ("; ".join(notes), err))
    notes.append("%s: %d bones, frames %s-%s (%s), scene fps %s"
                 % (fbxs[0].name, result.get("bones"),
                    result.get("action_range", ["?"])[0],
                    result.get("action_range", ["?", "?"])[1],
                    result.get("action_frames"), result.get("scene_fps")))
    if result.get("bones") != len(bvh["joints"]):
        problems.append("FBX %s bones != BVH %d joints"
                        % (result.get("bones"), len(bvh["joints"])))
    if result.get("action_frames") and result["action_frames"] != bvh["frames"]:
        problems.append("FBX %d frames != BVH %d" % (result["action_frames"], bvh["frames"]))
    if problems:
        return chk.set(FAIL, "; ".join(notes + problems), bvh=result)
    return chk.set(PASS, "; ".join(notes), bvh=result)


# -------------------------------------------------------------------- G4 continuity

BLENDER_JOINTS = r"""
import bpy, json, math, sys
argv = sys.argv[sys.argv.index("--") + 1:]
src, fps, out = argv[0], float(argv[1]), argv[-1]
scene = bpy.context.scene
scene.render.fps = int(round(fps))
scene.render.fps_base = 1.0
if src.lower().endswith(".fbx"):
    bpy.ops.import_scene.fbx(filepath=src)
arms = [o for o in bpy.data.objects if o.type == "ARMATURE"]
if not arms:
    json.dump({"error": "no armature in %s" % src}, open(out, "w")); raise SystemExit
arm = arms[0]
if not (arm.animation_data and arm.animation_data.action):
    json.dump({"error": "armature has no action"}, open(out, "w")); raise SystemExit
lo, hi = arm.animation_data.action.frame_range
lo, hi = int(round(float(lo))), int(round(float(hi)))
frames = list(range(lo, hi + 1))
bones = list(arm.pose.bones)

def angle_from_rest(q):
    return math.degrees(2.0 * math.acos(max(-1.0, min(1.0, abs(q.w)))))

prev, worst, standing = {}, {"angle": 0.0}, {}
clip_standing = max(1, int(len(frames) * 0.2))
for f in frames:
    scene.frame_set(f)
    for pb in bones:
        # matrix_basis reflects the evaluated pose whatever the rotation mode is,
        # so euler-driven FBX actions are measured correctly.
        q = pb.matrix_basis.to_quaternion()
        rest_angle = angle_from_rest(q)
        if pb.name in prev:
            dot = abs(q.dot(prev[pb.name]))
            delta = math.degrees(2.0 * math.acos(max(-1.0, min(1.0, dot))))
            if delta > worst["angle"]:
                worst = {"angle": round(delta, 1), "bone": pb.name, "frame": f}
        if f - lo < clip_standing and rest_angle > standing.get(pb.name, 0.0):
            standing[pb.name] = round(rest_angle, 1)
        prev[pb.name] = q
import re
pat = re.compile(r"(foot|toe|upleg|leg|hand|arm)", re.I)
flagged = {k: v for k, v in standing.items() if pat.search(k)}
json.dump({"frames": len(frames), "bones": len(bones),
           "worst_delta": worst, "standing": dict(sorted(flagged.items(),
           key=lambda kv: -kv[1])[:8]), "max_standing": max(standing.values()) if standing else 0.0,
           "standing_bones": len(standing)}, open(out, "w"))
"""


def pick_rig(export, blend, select=None):
    fbxs = motion_glob(export, ".fbx", select)
    if fbxs:
        return fbxs[0]
    return blend if blend and blend.exists() else None


def check_joints(export, blend, fps, select=None, fps_source=None):
    chk = Check("G4", "No flipped or discontinuous joints")
    rig = pick_rig(export, blend, select)
    if rig is None:
        return chk.set(BLOCKED, "no FBX and no --blend to inspect")
    if not fps:
        return chk.set(BLOCKED, "no cadence for G4: no BVH Frame Time, no manifest fps, "
                                "no declared frames/duration")
    result, err = blender_json(BLENDER_JOINTS, [rig, float(fps)])
    if result is None:
        return chk.set(BLOCKED, err)
    if result.get("error"):
        return chk.set(FAIL, "%s: %s" % (rig.name, result["error"]))
    problems = []
    worst = result.get("worst_delta") or {}
    if worst.get("angle", 0) >= CONSECUTIVE_LIMIT:
        problems.append("%s jumps %.1f deg between frames %s and %s"
                        % (worst.get("bone"), worst.get("angle"),
                           worst.get("frame", 0) - 1, worst.get("frame")))
    flagged = result.get("standing") or {}
    if flagged:
        name, value = max(flagged.items(), key=lambda kv: kv[1])
        if value >= STANDING_JOINT_LIMIT:
            problems.append("%s sits %.1f deg from rest during the standing opening"
                            % (name, value))
    detail = "%d frames, %d bones; worst consecutive delta %.1f deg (%s @ %s); " \
             "worst standing offset %s deg" % (
                 result.get("frames"), result.get("bones"), worst.get("angle", 0.0),
                 worst.get("bone", "-"), worst.get("frame", "-"),
                 max(flagged.values()) if flagged else 0.0)
    evidence = dict(joints=result, fps=round(float(fps), 3), fps_source=fps_source)
    if problems:
        return chk.set(FAIL, "; ".join(problems), **evidence)
    return chk.set(PASS, detail, **evidence)


# ----------------------------------------------------------------------- G5 world space

def track_cadence(cadence, fps, frames, seconds=None):
    """(fps, where it came from) for one root track, or (None, None) if nothing declares it.

    In order: the track's own cadence (a BVH states one in `Frame Time`), the export
    manifest's fps, the take's frame count over its clip duration. There is deliberately no
    constant fallback - 30 is only right when the take happens to be 30 fps, and a 50 fps
    take read at 30 under-reports its speed by 40%.
    """
    if cadence:
        return float(cadence), "bvh header"
    if fps:
        return float(fps), "manifest"
    if seconds and frames:
        return frames / float(seconds), "frames / clip duration"
    return None, None


def root_tracks(export, select=None):
    """Every per-frame root trajectory the export offers, with its cadence.

    Both the BVH root channels and any array named like a root translation are
    returned, because a derived BVH and the solver's own `transl` can disagree -
    G5 fails if *any* of them is implausible, rather than trusting whichever is
    found first. A BVH states its own fps in `Frame Time`; an npz does not, so its
    cadence is settled by `track_cadence` instead - see `check_world`.
    """
    tracks = []
    for bvh_path in motion_glob(export, ".bvh", select):
        bvh = parse_bvh(bvh_path)
        channels = [c.lower() for c in bvh["channels"]]
        idx = [channels.index(axis) for axis in ("xposition", "yposition", "zposition")
               if axis in channels]
        if len(idx) == 3 and bvh["rows"]:
            track = [[row[i] for i in idx] for row in bvh["rows"] if len(row) > max(idx)]
            if track:
                cadence = 1.0 / bvh["frame_time"] if bvh.get("frame_time") else None
                tracks.append((track, bvh_path.name, cadence))
    try:
        import numpy as np
        for npz_path in sorted(export.glob("*.npz")):
            with np.load(npz_path, allow_pickle=False) as bundle:
                for name in bundle.files:
                    if not re.search(r"(transl|trans|root|trajectory)", name, re.I):
                        continue
                    arr = np.asarray(bundle[name], dtype=float)
                    if (arr.ndim == 2 and arr.shape[1] == 3 and arr.shape[0] >= 30
                            and np.isfinite(arr).all()):
                        tracks.append((arr.tolist(), "%s:%s" % (npz_path.name, name),
                                       None))
    except Exception:
        pass
    return tracks


def _frame_list(indices, cap=12):
    """`f114->f115, f116->f117` for interval indices, the labels the drift reports use."""
    labels = ["f%d->f%d" % (i + 1, i + 2) for i in indices]
    if len(labels) > cap:
        return "%s, ... (%d more)" % (", ".join(labels[:cap]), len(labels) - cap)
    return ", ".join(labels)


def judge_track(track, fps):
    """Return (problems, stats, detail) for one root trajectory.

    The travel bound is a speed, so it needs the take's real cadence and will not invent
    one: `fps` of 0 or None raises. `check_world` is what settles the cadence.
    """
    if not fps:
        raise ValueError("judge_track needs the take's fps, got %r" % (fps,))
    fps = float(fps)
    heights = [abs(t[1]) for t in track]
    standing = heights[:max(3, int(len(heights) * STANDING_FRACTION))]
    ordered = sorted(heights)
    scale, unit = 1.0, "m"
    if ordered[len(ordered) // 2] > 10.0:      # BVH written in centimetres
        scale, unit = 0.01, "m (from cm)"
    stand = [h * scale for h in standing]
    travel = [math.dist(track[i], track[i - 1]) * scale for i in range(1, len(track))]
    lo, hi = min(stand), max(stand)
    t_max = max(travel) if travel else 0.0
    t_mean = sum(travel) / len(travel) if travel else 0.0
    at = max(range(len(travel)), key=lambda i: travel[i]) if travel else 0
    problems = []
    if not (HEIGHT_RANGE[0] <= lo and hi <= HEIGHT_RANGE[1]):
        problems.append("standing root height %.3f-%.3f m outside %.1f-%.1f m"
                        % (lo, hi, HEIGHT_RANGE[0], HEIGHT_RANGE[1]))
    window = TRAVEL_WINDOW
    window_speeds = [sum(travel[i:i + window]) / window * fps
                     for i in range(len(travel) - window + 1)]
    mean_max = max(window_speeds) if window_speeds else 0.0
    mean_at = (max(range(len(window_speeds)), key=window_speeds.__getitem__)
               if window_speeds else None)
    peak_over = [i for i, step in enumerate(travel)
                 if step * fps > TRAVEL_MAX_PEAK_SPEED]
    mean_over = [i for i, speed in enumerate(window_speeds)
                 if speed > TRAVEL_MAX_5FRAME_SPEED]
    if mean_over:
        # A fast body and a solver pop are different defects. This row names the sustained
        # shape; the single-interval row below names a one-frame jump.
        problems.append("max 5-frame mean travel %.3f m/frame at %.1f fps = %.2f m/s > "
                        "%.1f m/s over f%d..f%d; %d of %d windows over the bound"
                        % (mean_max / fps, fps, mean_max, TRAVEL_MAX_5FRAME_SPEED,
                           mean_at + 1, mean_at + 1 + window,
                           len(mean_over), len(window_speeds)))
    if peak_over:
        # The count and the frames, not just the maximum: a take whose placements are right but
        # whose body moves fast is a G4/G10 conversation, and one bad frame is a solver bug. The
        # report has to say which it is looking at.
        problems.append("max single-interval travel %.3f m/frame at %.1f fps = %.2f m/s > "
                        "%.1f m/s at f%d->f%d; %d of %d intervals over the bound: %s"
                        % (t_max, fps, t_max * fps, TRAVEL_MAX_PEAK_SPEED,
                           at + 1, at + 2, len(peak_over), len(travel),
                           _frame_list(peak_over)))
    stats = {"standing_min": round(lo, 3), "standing_max": round(hi, 3),
             "travel_mean_mm": round(t_mean * 1000, 1),
             "travel_max_mm": round(t_max * 1000, 1),
             "travel_max_m_per_s": round(t_max * fps, 2),
             "travel_5frame_max_m_per_s": round(mean_max, 2),
             "travel_5frame_max_at": ("f%d..f%d" % (mean_at + 1, mean_at + 1 + window)
                                      if mean_at is not None else None),
             "travel_max_at": "f%d->f%d" % (at + 1, at + 2) if travel else None,
             "frames_over_bound_at": ["f%d->f%d" % (i + 1, i + 2) for i in peak_over],
             "fps": round(fps, 3), "frames": len(track), "unit": unit}
    detail = "height %.3f-%.3f %s, travel %.1f/%.1f mm mean/max " \
             "(%.1f m/s over 5 frames, %.1f m/s single frame)" % (
                 lo, hi, unit, t_mean * 1000.0, t_max * 1000.0, mean_max, t_max * fps)
    return problems, stats, detail


def check_world(export, select=None, fps=None, seconds=None):
    """G5 over every root track, each judged at the take's own cadence.

    The cadence comes from the track (a BVH's `Frame Time`), else the manifest, else the
    take's frames over its clip duration. A track with none of those is not judged at a
    guessed rate: it blocks the row, because a speed bound read at the wrong fps is wrong,
    not merely imprecise. `fps_source` in each track's stats says which source was used.
    """
    chk = Check("G5", "Plausible world space")
    tracks = root_tracks(export, select)
    if not tracks:
        return chk.set(BLOCKED, "no per-frame root translation (BVH root channels or "
                                "a root-like (N,3) array in an .npz)")
    problems, per_track, details, unknown = [], {}, [], []
    for track, label, cadence in tracks:
        rate, source = track_cadence(cadence, fps, len(track), seconds)
        if not rate:
            unknown.append(label)
            continue
        bad, stats, detail = judge_track(track, rate)
        stats["fps_source"] = source
        per_track[label] = stats
        details.append("%s %s" % (label, detail))
        if bad:
            problems.append("%s: %s" % (label, "; ".join(bad)))
    if unknown:
        return chk.set(BLOCKED, "no cadence for %s - no BVH Frame Time, no manifest fps, no "
                                "clip duration - so its speed cannot be judged%s"
                       % (", ".join(unknown),
                          ("; readable tracks: " + ", ".join(details)) if details else ""),
                       tracks=per_track)
    summary = ", ".join(details)
    if problems:
        return chk.set(FAIL, "; ".join(problems), tracks=per_track)
    return chk.set(PASS, summary, tracks=per_track)


# ------------------------------------- G14 floor clearance / penetration (exported BVH)

FLOOR_PENETRATION_M = 0.02   # a foot joint this far under Y=0 has gone through the floor
FLOOR_FLOAT_M = 0.10         # a take whose lowest foot joint stays above this never grounds
FOOT_JOINTS = ("LeftFoot", "RightFoot", "LeftToeBase", "RightToeBase")


def foot_heights(path):
    """(foot joints found, lowest foot Y per frame, lowest joint Y, that joint's name).

    Read out of the BVH's own hierarchy and channels rather than through Blender: G5
    already trusts the file's root track, and this row asks where the *ends* of the
    skeleton are, not what a mesh does around them. Both working tools export the same
    52-joint Y-up skeleton in metres, so the four foot joints are found by name and the
    heights are read in the unit the file is written in: every ExMR `initial_motion.bvh`
    in this checkout is centimetres (root y 90-119), so the unit is detected from the take's
    own foot height and returned with the numbers rather than rescaled silently.
    """
    import numpy as np

    import visual_review

    joints, rows, _ = visual_review.parse_bvh(path)
    feet = [joint.name for joint in joints if joint.name in FOOT_JOINTS]
    if not feet:
        return feet, None, None, None, "m"
    foot_y, any_y, any_name = [], [], []
    for row in rows:
        world = visual_review.fk(joints, row)
        foot_y.append(min(world[name][0][1] for name in feet))
        name, height = min(((n, p[0][1]) for n, p in world.items()), key=lambda item: item[1])
        any_y.append(height)
        any_name.append(name)
    feet_y, any_y = np.asarray(foot_y, dtype=float), np.asarray(any_y, dtype=float)
    if np.median(np.abs(feet_y)) > 5.0:          # a standing foot is ~10 cm up in centimetres
        return feet, feet_y * 0.01, any_y * 0.01, any_name, "cm"
    return feet, feet_y, any_y, any_name, "m"


def check_floor_clearance(export, select=None):
    """G14: does the exported skeleton stand on the floor, and stay out of it?

    G5 bounds the root's height and G10 reprojects the body against the footage; neither
    looks at the ends of the skeleton, so a take whose feet hang 30 cm above the floor or
    sink through it passes both. This row takes the lowest foot/toe joint per frame, so a
    constant offset (D13) and a penetrated frame are both visible.

    The two lines are properties of a foot, not of the takes they were first run on:

    * **2 cm under Y=0.** The joint sits inside the foot, so a joint at Y=0 is already at
      sole level. Measured over whole clips, the lowest toe joint of each delivered take
      sits **+1.6 cm** (ExMR) and **+2.6 cm** (FlowHMR) above Y=0, so 2 cm under is about
      4 cm below where a resting toe reads here - a sole's depth under the floor - and it
      is the line the two pre-fix `*_refine` takes cross at -3.6 / -3.9 cm.
    * **never reaching the floor.** Ten centimetres is a foot's height of air, not a margin
      copied from a take: the shipped takes bottom out at 1.6-2.6 cm and the float this row
      exists for (D13) hangs the whole body about 0.3 m up. Any line between those two
      describes the same defect, and 0.10 is a round one no resting foot can sit under.
    """
    chk = Check("G14", "Feet meet the floor without going through it")
    try:
        import numpy as np
        import visual_review  # noqa: F401 - the BVH reader, which imports cv2 at module level
    except ImportError as exc:
        # Deliberately BLOCKED, not an exception: this row is the only one that reads a BVH
        # through visual_review, and a machine without opencv must still get the other rows.
        return chk.set(BLOCKED, "cannot read a BVH without %s (%s). This row walks the "
                                "hierarchy with tools/visual_review.py, which needs numpy "
                                "and opencv (cv2); run the gate in .venv-pose, or install "
                                "them, and re-run - no other row needs this reader"
                       % (getattr(exc, "name", None) or "numpy or visual_review", exc))
    paths = motion_glob(export, ".bvh", select)
    if not paths:
        return chk.set(BLOCKED, "no .bvh to measure")
    problems, per_file, details = [], {}, []
    for path in paths:
        feet, foot_y, any_y, any_name, units = foot_heights(path)
        if foot_y is None:
            problems.append("%s: no foot or toe joint (looked for %s)"
                            % (path.name, ", ".join(FOOT_JOINTS)))
            continue
        lowest = float(foot_y.min())
        lowest_frame = int(foot_y.argmin()) + 1
        through = int((foot_y < -FLOOR_PENETRATION_M).sum())
        deepest_joint = float(any_y.min())
        per_file[path.name] = {
            "feet": feet, "frames": len(foot_y), "units": units,
            "clearance_min_m": round(lowest, 3), "lowest_frame": lowest_frame,
            "frames_through_floor": through,
            "lowest_joint_any_m": round(deepest_joint, 3),
            "lowest_joint_any": any_name[int(any_y.argmin())]}
        details.append("%s foot min %+.3f m at f%d (%d through floor), lowest joint %+.3f m (%s)%s"
                       % (path.name, lowest, lowest_frame, through, deepest_joint,
                          per_file[path.name]["lowest_joint_any"],
                          "" if units == "m" else " [written in cm, read as m]"))
        if through:
            problems.append("%s: %d frame(s) put a foot %.3f m through the floor, deepest at f%d"
                            % (path.name, through, lowest, lowest_frame))
        elif lowest > FLOOR_FLOAT_M:
            problems.append("%s: lowest foot point %.3f m - the take never reaches the floor"
                            % (path.name, lowest))
    if not per_file:
        return chk.set(BLOCKED, "; ".join(problems) or "no foot or toe joint in any .bvh")
    if problems:
        return chk.set(FAIL, "; ".join(problems), files=per_file)
    return chk.set(PASS, "; ".join(details), files=per_file)


# -------------------------------------------------------------------------- G6 stretch

def check_stretch(blend, step):
    chk = Check("G6", "Skin survives the motion (edge stretch)")
    if blend is None or not blend.exists():
        return chk.set(BLOCKED, "no --blend supplied; the skin cannot be measured")
    blender = which_blender()
    if not blender:
        return chk.set(BLOCKED, "blender not found on PATH")
    script = Path(__file__).resolve().parent / "check_stretch.py"
    if not script.exists():
        return chk.set(BLOCKED, "%s is missing" % script.name)
    proc = run([blender, "-b", str(blend), "--python", str(script), "--",
                "--step", str(step)], timeout=3600)
    if proc is None or proc.returncode != 0:
        tail = (proc.stderr or proc.stdout or "").strip().splitlines()[-4:] if proc else []
        return chk.set(BLOCKED, "check_stretch.py did not run: %s" % " | ".join(tail))
    text = proc.stdout or ""
    rows = []
    for line in text.splitlines():
        m = re.match(r"\s*(\d+\.\d+)\s+(\d+)\s+(\S+)\s+(\d+)", line)
        if m:
            rows.append({"ratio": float(m.group(1)), "frame": int(m.group(2)),
                         "part": m.group(3)})
    if not rows:
        return chk.set(BLOCKED, "check_stretch.py printed no ratio table")
    worst = max(rows, key=lambda r: r["ratio"])
    frames = re.search(r"FRAMES\s+(\d+)", text)
    if worst["ratio"] <= STRETCH_GATE:
        return chk.set(PASS, "max edge ratio %.2fx at frame %d (%s) <= %.1fx"
                       % (worst["ratio"], worst["frame"], worst["part"], STRETCH_GATE),
                       worst=worst, frames_evaluated=int(frames.group(1)) if frames else None)
    return chk.set(FAIL, "max edge ratio %.2fx at frame %d (%s) exceeds %.1fx"
                   % (worst["ratio"], worst["frame"], worst["part"], STRETCH_GATE),
                   worst=worst, top=rows[:6])


# ------------------------------------------------------------------------- G7 engine

def load_image(path):
    try:
        import cv2
        img = cv2.imread(str(path), cv2.IMREAD_GRAYSCALE)
        if img is not None:
            return img.astype("float32")
    except Exception:
        pass
    try:
        from PIL import Image
        import numpy as np
        return np.asarray(Image.open(path).convert("L"), dtype="float32")
    except Exception:
        return None


def check_engine(frames_dir):
    chk = Check("G7", "It animates in an engine")
    if not frames_dir or not frames_dir.exists():
        return chk.set(BLOCKED, "no --o3de-frames directory of play-mode stills")
    images = sorted(p for p in frames_dir.iterdir()
                    if p.suffix.lower() in (".png", ".jpg", ".jpeg", ".ppm"))
    if len(images) < 2:
        return chk.set(BLOCKED, "%s holds %d image(s); need at least 2"
                       % (frames_dir, len(images)))
    arrays = [(p, load_image(p)) for p in images]
    arrays = [(p, a) for p, a in arrays if a is not None]
    if len(arrays) < 2:
        return chk.set(BLOCKED, "could not decode the frames (needs cv2 or Pillow)")
    shapes = {a.shape for _, a in arrays}
    if len(shapes) != 1:
        return chk.set(FAIL, "frames differ in size %s; not a fixed camera" % sorted(shapes))
    base = arrays[0][1]
    diffs = [(round(float(abs(a - base).mean()), 3), p.name) for p, a in arrays[1:]]
    best = max(diffs)
    moved = sum(1 for d, _ in diffs if d >= FRAME_DIFF_MIN)
    detail = "%d frames compared from a fixed view; max mean |diff| %.2f/255 (%s)" % (
        len(arrays), best[0], best[1])
    if best[0] < FRAME_DIFF_MIN:
        return chk.set(FAIL, "%s; the actor is static, i.e. probably in bind pose" % detail,
                       diffs=diffs)
    return chk.set(PASS, "%s; %d/%d frames differ from the first by >= %.1f"
                   % (detail, moved, len(diffs), FRAME_DIFF_MIN), diffs=diffs)


# -------------------------------------------------------------------- G8 determinism

def check_determinism(export, repeat):
    chk = Check("G8", "Determinism across two runs")
    if repeat is None or not repeat.exists():
        return chk.set(BLOCKED, "no --repeat directory holding a second run of the same "
                                "export")
    pairs, mismatched = 0, []
    for path in sorted(export.rglob("*")):
        if not path.is_file():
            continue
        twin = repeat / path.relative_to(export)
        if not twin.exists():
            continue
        pairs += 1
        if sha256(path) != sha256(twin):
            mismatched.append(path.name)
    if not pairs:
        return chk.set(BLOCKED, "no file names overlap between the two runs")
    if mismatched:
        return chk.set(FAIL, "%d of %d shared files differ: %s"
                       % (len(mismatched), pairs, ", ".join(mismatched[:6])))
    return chk.set(PASS, "%d shared file(s) byte-identical across both runs" % pairs)


# --------------------------------------------------------------------- G10 body accuracy

# Joints that mean the same thing in both skeletons. MediaPipe's landmark set sits on
# the surface, so only joint centres are compared: pelvis, hips, knees, ankles, toe
# tips, elbows and wrists. Spine2 is left out because a spine joint has no MediaPipe
# counterpart at the same height, and a constant height offset would read as a moving
# error.
BODY_JOINTS = {
    "Hips": (23, 24),
    "LeftUpLeg": (23,), "RightUpLeg": (24,),
    "LeftLeg": (25,), "RightLeg": (26,),
    "LeftFoot": (27,), "RightFoot": (28,),
    "LeftToeBase": (31,), "RightToeBase": (32,),
    "LeftArm": (13,), "RightArm": (14,),
    "LeftForeArm": (15,), "RightForeArm": (16,),
}
VISIBILITY_MIN = 0.5
# Baseline ratchets, not targets: measured on the two takes that exist (delivery 17.1 %
# median / 61.9 % p90, clip001 6.8 % / 21.3 %), so this catches a body placed on the
# wrong geometry or the wrong person - not the last centimetre of pose error, which the
# strike-knee measurement below covers without a camera in the way.
REPROJECTION_MEDIAN_MAX = 0.20   # fraction of the performer's on-screen height
REPROJECTION_P90_MAX = 0.70
KNEE_TOLERANCE = 20.0            # degrees the export may sit below the observed strike knee
# Camera-free measures. The knee curve is compared 3D against 3D - the export's knee
# angle against the one MediaPipe's lift gives for the same frame - because a 3D angle
# and a 2D one are not the same quantity (on a synthetic take with a known perfect pose
# the mixing alone scores 37-42 deg). Its bar is not a constant: it is the footage's own
# disagreement between its 2D reading and its 3D reading on the same frames, because
# below that the row cannot tell a pose error from the instrument. The apparent-knee row
# compares projected 2D angles, but its reference is the same 2D landmarks and it is
# just as unable to resolve a pose error below that footage disagreement; it therefore
# uses the same footage-derived bar. Limb proportions remain a separate fixed tolerance.
KNEE_MIN_DEG = 15.0              # deg, neither knee row is ever stricter than this
KNEE_NOISE_MULTIPLE = 1.5        # times the footage's own 2D-vs-3D knee disagreement
LIMB_RATIO_TOLERANCE = 0.10      # projected/measured thigh and shin, |x - 1|

BLENDER_JOINTS3D = r"""
import bpy, json, sys
argv = sys.argv[sys.argv.index("--") + 1:]
src, fps, out = argv[0], float(argv[1]), argv[-1]
scene = bpy.context.scene
scene.render.fps = int(round(fps))
scene.render.fps_base = 1.0
if src.lower().endswith(".fbx"):
    bpy.ops.import_scene.fbx(filepath=src)
arms = [o for o in bpy.data.objects if o.type == "ARMATURE"]
if not arms:
    json.dump({"error": "no armature in %s" % src}, open(out, "w")); raise SystemExit
arm = arms[0]
if not (arm.animation_data and arm.animation_data.action):
    json.dump({"error": "armature has no action"}, open(out, "w")); raise SystemExit
lo, hi = arm.animation_data.action.frame_range
lo, hi = int(round(float(lo))), int(round(float(hi)))
names = [pb.name for pb in arm.pose.bones]
rows = []
for f in range(lo, hi + 1):
    scene.frame_set(f)
    world = arm.matrix_world
    rows.append([[round(float(v), 5) for v in (world @ arm.pose.bones[n].head)] for n in names])
json.dump({"source": src, "fps": scene.render.fps, "bones": names, "start": lo,
           "frames": rows}, open(out, "w"))
"""


def affine_camera(points3, points2):
    """One 2x4 camera for the whole take, fitted by least squares.

    The real lens is not measurable from these clips (no checkerboard; see
    docs/CALIBRATION_CAPTURE.md) and the solver's world scale is not trustworthy either,
    so both are absorbed into one constant projective map per take - exactly the part a
    fixed camera would have supplied. What is left is the body's own error. Two trimming
    passes keep one broken frame from deciding the fit.
    """
    import numpy as np

    points3 = np.asarray(points3, dtype=float)
    points2 = np.asarray(points2, dtype=float)
    homogeneous = np.c_[points3, np.ones(len(points3))]
    design = np.zeros((2 * len(points3), 8))
    design[0::2, :4] = homogeneous
    design[1::2, 4:] = homogeneous
    target = np.empty(2 * len(points3))
    target[0::2] = points2[:, 0]
    target[1::2] = points2[:, 1]
    keep = np.ones(len(points3), dtype=bool)
    params = None
    for _ in range(3):
        rows = np.repeat(keep, 2)
        params, *_ = np.linalg.lstsq(design[rows], target[rows], rcond=None)
        error = np.linalg.norm((design @ params).reshape(-1, 2) - points2, axis=1)
        median = float(np.median(error)) or 1.0
        keep = error <= 3.0 * median
        if keep.sum() < max(12, 0.3 * len(points3)):
            keep = np.ones(len(points3), dtype=bool)
            break
    return params, (design @ params).reshape(-1, 2)


def joint_angle(a, b, c):
    """The angle at `b`, degrees."""
    import numpy as np

    v1 = np.asarray(a, dtype=float) - np.asarray(b, dtype=float)
    v2 = np.asarray(c, dtype=float) - np.asarray(b, dtype=float)
    cosine = v1 @ v2 / max(float(np.linalg.norm(v1) * np.linalg.norm(v2)), 1e-9)
    return float(np.degrees(np.arccos(max(-1.0, min(1.0, cosine)))))


def knee_bar(noise_floor):
    """The knee rows' bar: the footage's own 2D-vs-3D disagreement, with margin.

    One frame's knee angle can be read two ways from the same annotation - MediaPipe's 2D
    landmarks and its 3D lift - and on this footage those two disagree by ~17 deg. A row
    that compares the export's 3D angle with the 2D reading is measuring that difference,
    not the pose, so the export is compared 3D against 3D instead and may disagree with
    the footage's 3D knee by as much as the footage disagrees with itself (plus half
    again for the lift's bias) before the row calls it a pose error. The apparent row
    uses the same floor because its 2D reference carries the same uncertainty.
    """
    if noise_floor is None:
        return KNEE_MIN_DEG
    return max(KNEE_MIN_DEG, KNEE_NOISE_MULTIPLE * float(noise_floor))


def knee_curve_scores(export_curve, world_curve, image_curve):
    """(score, noise floor, frames) for the knee-curve row, all in degrees.

    `score` is the RMS of export-minus-observed in 3D; `noise_floor` is the RMS of the
    footage's own 2D-minus-3D reading over exactly the frames the score uses, so the two
    numbers describe one set of frames and the bar cannot borrow frames the score ignored.
    """
    import numpy as np

    export_curve = np.asarray(export_curve, dtype=float)
    world_curve = np.asarray(world_curve, dtype=float)
    image_curve = np.asarray(image_curve, dtype=float)
    shared = np.isfinite(export_curve) & np.isfinite(world_curve) & np.isfinite(image_curve)
    if int(shared.sum()) < 5:
        return None, None, int(shared.sum())
    score = float(np.sqrt(np.mean((export_curve[shared] - world_curve[shared]) ** 2)))
    floor = float(np.sqrt(np.mean((image_curve[shared] - world_curve[shared]) ** 2)))
    return score, floor, int(shared.sum())


def knee_curve_unavailable(score, shared_frames, world_frames, image_frames):
    """Why the knee curve has no score, or None when it has one.

    A pose sidecar can omit `world` landmarks; without them the row has no 3D
    reference and must not disappear from the result. The message names the missing
    input and the minimum sample, so a bare 2D sidecar fails visibly.
    """
    if score is not None:
        return None
    if world_frames < 5:
        return ("knee curve unavailable: pose sidecar has %d usable 3D (`world`) "
                "knee frame(s), need at least 5" % world_frames)
    if image_frames < 5:
        return ("knee curve unavailable: only %d usable 2D knee frame(s), "
                "need at least 5" % image_frames)
    return ("knee curve unavailable: only %d frame(s) share export, 3D and 2D, "
            "need at least 5" % shared_frames)


def check_body_accuracy(export, fps, pose_path, select=None, fps_source=None):
    """G10: does the exported body move like the performer in the footage?

    Four measurements, because they fail differently:

    reprojection  Every mapped joint of the export is projected with one camera fitted
                  across the whole take and compared with the MediaPipe landmark of the
                  same joint. A take can pass every geometric check and still put the
                  knee 30 cm from where the video shows it; this is how that is caught.
                  The error is reported as a fraction of the performer's on-screen
                  height so it does not depend on how far away they stand.

    strike knee   The contact frame is the one where a foot is furthest from the hips,
                  which is the moment of full reach. At that frame the exported knee is
                  compared with the knee MediaPipe measures from the same frame. A
                  dropkick whose strike never extends is a take whose knee sits far
                  below the observed angle, and that has to fail the gate.

    knee curve    The same two 3D angles over every frame, scored by RMS against the
                  footage's own 2D-vs-3D disagreement. This catches a compressed range
                  or a mistimed take that one contact frame can hide.

    apparent      The export's projected knee against the 2D knee the footage shows,
                  plus thigh and shin length ratios. This is the scale-free check that
                  does not use the footage's 3D lift as the reference.
    """
    chk = Check("G10", "Body accuracy against the footage")
    fbxs = motion_glob(export, ".fbx", select)
    if not fbxs:
        return chk.set(BLOCKED, "no FBX in %s to measure (the joint names have to be the "
                                "exported skeleton's)" % export)
    rig = fbxs[0]
    if not pose_path or not Path(pose_path).exists():
        return chk.set(BLOCKED, "no MediaPipe landmarks for this take; pass --pose <json> "
                                "(tools/pose_extract.py) or declare `pose_landmarks` in "
                                "the manifest")
    try:
        import numpy as np
    except ImportError:
        return chk.set(BLOCKED, "numpy is not installed here")
    try:
        pose = json.loads(Path(pose_path).read_text())
    except (OSError, json.JSONDecodeError) as exc:
        return chk.set(BLOCKED, "%s could not be read: %s" % (Path(pose_path).name, exc))
    pose_fps, pose_fps_source = pose_cadence(pose)
    if not pose_fps:
        return chk.set(BLOCKED, "%s declares no fps and no frames/duration, so G10 cannot "
                                "map its frames" % Path(pose_path).name)
    if not fps:
        return chk.set(BLOCKED, "no cadence for G10: no BVH Frame Time, no manifest fps, "
                                "no declared frames/duration")
    result, err = blender_json(BLENDER_JOINTS3D, [rig, float(fps)])
    if result is None:
        return chk.set(BLOCKED, "skeleton positions blocked: %s" % err)
    if result.get("error"):
        return chk.set(FAIL, "%s: %s" % (rig.name, result["error"]))

    bones = result["bones"]
    index = {name: i for i, name in enumerate(bones)}
    missing = sorted(name for name in BODY_JOINTS if name not in index)
    if missing:
        return chk.set(BLOCKED, "%s has no %s" % (rig.name, ", ".join(missing)))
    rig_frames = np.asarray(result["frames"], dtype=float)
    total = len(rig_frames)
    pose_frames = pose.get("frames") or []
    if not pose_frames:
        return chk.set(BLOCKED, "%s holds no frames" % Path(pose_path).name)
    width = float(pose.get("width") or 1280.0)
    height = float(pose.get("height") or 720.0)
    rig_fps = float(fps)
    mapping = [min(len(pose_frames) - 1, int(round(f / rig_fps * pose_fps)))
               for f in range(total)]

    people = {}
    for f, s in enumerate(mapping):
        for person in pose_frames[s].get("people") or []:
            people.setdefault(person.get("track"), []).append((f, person))
    if not people:
        return chk.set(BLOCKED, "%s tracks no person" % Path(pose_path).name)

    candidates = []
    for track, entries in people.items():
        triples, labels, body = [], [], {}
        for f, person in entries:
            landmarks = person["landmarks"]
            visible = [lm["y"] * height for lm in landmarks
                       if lm.get("visibility", 0.0) >= VISIBILITY_MIN]
            if len(visible) >= 6:
                body[f] = max(visible) - min(visible)
            for name, ids in BODY_JOINTS.items():
                if any(landmarks[i].get("visibility", 0.0) < VISIBILITY_MIN for i in ids):
                    continue
                triples.append(rig_frames[f, index[name]])
                labels.append((f, name,
                               float(np.mean([landmarks[i]["x"] for i in ids]) * width),
                               float(np.mean([landmarks[i]["y"] for i in ids]) * height)))
        if len(triples) < 60 or len(entries) < 0.15 * total:
            continue
        _, projected = affine_camera(triples, [(l[2], l[3]) for l in labels])
        error = np.linalg.norm(projected - np.array([(l[2], l[3]) for l in labels]), axis=1)
        fallback = float(np.median([body[f] for f in body])) if body else 600.0
        relative = np.array([e / max(body.get(l[0], fallback), 1.0)
                             for e, l in zip(error, labels)])
        per_joint = {}
        for e, l in zip(error, labels):
            per_joint.setdefault(l[1], []).append(float(e))
        candidates.append({
            "track": track, "observations": len(triples), "frames": len(entries),
            "median_px": round(float(np.median(error)), 1),
            "p90_px": round(float(np.percentile(error, 90)), 1),
            "median_fraction": round(float(np.median(relative)), 3),
            "p90_fraction": round(float(np.percentile(relative, 90)), 3),
            "worst_joint_px": round(max(float(np.median(v)) for v in per_joint.values()), 1),
            "_entries": entries,
            # kept for the leg comparison below: the same fit, per joint, in pixels
            "_labels": labels, "_projected": projected,
        })
    if not candidates:
        return chk.set(BLOCKED, "no MediaPipe person overlaps enough of the %d frames to "
                                "compare" % total)
    # A track has to cover the clip before its error can be the performer's: on the
    # f1-125 source-take clip a 34-frame identity fragment scored 29.9 % against the
    # 116-frame performer's 33.8 %, and G10 graded the fragment. Coverage first.
    covering = [c for c in candidates if c["frames"] >= 0.5 * total]
    if not covering:
        return chk.set(BLOCKED, "no MediaPipe track covers half of the %d frames; the "
                                "tracks seen are %s" % (
                                    total, ", ".join("%s:%d" % (c["track"], c["frames"])
                                                     for c in candidates)))
    best = min(covering, key=lambda c: c["median_fraction"])

    reach = []
    for f, person in best["_entries"]:
        landmarks = person["landmarks"]
        hip = np.array([float(np.mean([landmarks[23]["x"] * width,
                                       landmarks[24]["x"] * width])),
                        float(np.mean([landmarks[23]["y"] * height,
                                       landmarks[24]["y"] * height]))])
        for side, tip in (("left", 31), ("right", 32)):
            landmark = landmarks[tip]
            if landmark.get("visibility", 0.0) < VISIBILITY_MIN:
                continue
            foot = np.array([landmark["x"] * width, landmark["y"] * height])
            reach.append((float(np.linalg.norm(foot - hip)), f, side))
    if not reach:
        return chk.set(BLOCKED, "the chosen person has no visible foot to locate contact")
    _, contact_frame, side = max(reach)
    side_set = (("LeftUpLeg", "LeftLeg", "LeftFoot") if side == "left"
                else ("RightUpLeg", "RightLeg", "RightFoot"))
    hip_joint, knee_joint, ankle_joint = (23, 25, 27) if side == "left" else (24, 26, 28)

    # One frame is a coin toss: a take whose motion is a few frames early reads as a
    # lost degree of extension, and a range compression is invisible at a single
    # instant. Both curves are 3D angles at the same three joints, so no 2D/3D mixing
    # enters the score; the bar is the footage's own 2D-vs-3D disagreement (knee_bar).
    def person_at(f):
        return next((p for p in pose_frames[mapping[f]].get("people") or []
                     if p.get("track") == best["track"]), None)

    def observed_knee(f, require_visibility=True):
        person = person_at(f)
        ids = (hip_joint, knee_joint, ankle_joint)
        if not person or not person.get("world"):
            return float("nan")
        if any(i >= len(person["world"]) for i in ids):
            return float("nan")
        if (require_visibility and any(person["landmarks"][i].get("visibility", 0.0)
                                      < VISIBILITY_MIN for i in ids)):
            return float("nan")
        world = person["world"]
        return joint_angle(*[[world[i][k] for k in "xyz"] for i in ids])

    def image_knee(f):
        person = person_at(f)
        ids = (hip_joint, knee_joint, ankle_joint)
        if not person:
            return float("nan")
        landmarks = person["landmarks"]
        if any(landmarks[i].get("visibility", 0.0) < VISIBILITY_MIN for i in ids):
            return float("nan")
        points = [np.array([landmarks[i]["x"] * width, landmarks[i]["y"] * height])
                  for i in ids]
        return joint_angle(points[0], points[1], points[2])

    def exported_knee(f):
        return joint_angle(rig_frames[f, index[side_set[0]]],
                           rig_frames[f, index[side_set[1]]],
                           rig_frames[f, index[side_set[2]]])

    export_curve = np.array([exported_knee(f) for f in range(total)])
    world_curve = np.array([observed_knee(f) for f in range(total)])
    image_curve = np.array([image_knee(f) for f in range(total)])
    world_frames = int(np.isfinite(world_curve).sum())
    image_frames = int(np.isfinite(image_curve).sum())
    window = [f for f in range(max(0, contact_frame - 2), min(total, contact_frame + 3))]
    strike = max((export_curve[f] for f in window), default=None)
    observed = observed_knee(contact_frame, require_visibility=False)
    if not np.isfinite(observed):
        observed = None
    curve_rms, noise_floor, curve_frames = knee_curve_scores(
        export_curve, world_curve, image_curve)
    curve_unavailable = knee_curve_unavailable(
        curve_rms, curve_frames, world_frames, image_frames)
    knee_limit = knee_bar(noise_floor)

    # ---- scale-free: the export's skeleton projected onto the footage ---------
    # One affine camera for the take absorbs scale (so no world scale and no focal
    # are assumed) and the comparison is apparent angle against apparent angle.
    projected_by_frame, image_by_frame = {}, {}
    for (f, name, x, y), xy in zip(best["_labels"], best["_projected"]):
        projected_by_frame.setdefault(f, {})[name] = np.asarray(xy, dtype=float)
        image_by_frame.setdefault(f, {})[name] = np.array([x, y], dtype=float)
    apparent_gap, thigh_ratio, shin_ratio = [], [], []
    apparent_at_contact = None
    for f in sorted(projected_by_frame):
        placed, measured = projected_by_frame[f], image_by_frame[f]
        if not all(name in placed and name in measured for name in side_set):
            continue
        pelvis, thigh, shin = (placed[n] for n in side_set)
        hip, knee, ankle = (measured[n] for n in side_set)
        if min(np.linalg.norm(knee - hip), np.linalg.norm(ankle - knee)) < 5:
            continue
        row = {
            "frame": f + 1,
            "apparent": joint_angle(pelvis, thigh, shin),
            "observed": joint_angle(hip, knee, ankle),
            "thigh_ratio": float(np.linalg.norm(thigh - pelvis)
                                 / np.linalg.norm(knee - hip)),
            "shin_ratio": float(np.linalg.norm(shin - thigh)
                                / np.linalg.norm(ankle - knee)),
        }
        apparent_gap.append(row["apparent"] - row["observed"])
        thigh_ratio.append(row["thigh_ratio"])
        shin_ratio.append(row["shin_ratio"])
        if f == contact_frame:
            apparent_at_contact = row
    apparent_rms = (float(np.sqrt(np.mean(np.square(apparent_gap))))
                    if apparent_gap else None)
    thigh_median = float(np.median(thigh_ratio)) if thigh_ratio else None
    shin_median = float(np.median(shin_ratio)) if shin_ratio else None

    problems = []
    if best["median_fraction"] > REPROJECTION_MEDIAN_MAX:
        problems.append("reprojection median %.1f%% of body height > %.0f%%"
                        % (best["median_fraction"] * 100, REPROJECTION_MEDIAN_MAX * 100))
    if best["p90_fraction"] > REPROJECTION_P90_MAX:
        problems.append("reprojection p90 %.1f%% > %.0f%%"
                        % (best["p90_fraction"] * 100, REPROJECTION_P90_MAX * 100))
    if curve_unavailable:
        problems.append(curve_unavailable)
    elif curve_rms > knee_limit:
        problems.append("knee curve RMS %.1f deg vs the footage's 3D knee > %.1f "
                        "(the footage's own 2D and 3D readings differ by %.1f deg)"
                        % (curve_rms, knee_limit, noise_floor))
    if apparent_rms is not None and apparent_rms > knee_limit:
        floor = ("%.1f" % noise_floor) if noise_floor is not None else "unavailable"
        problems.append("apparent knee (export reprojected) RMS %.1f deg > %.1f "
                        "(footage's own 2D/3D gap %s)"
                        % (apparent_rms, knee_limit, floor))
    for label, value in (("thigh", thigh_median), ("shin", shin_median)):
        if value is not None and abs(value - 1.0) > LIMB_RATIO_TOLERANCE:
            problems.append("projected %s is %.2f of the measured length (tolerance +/-%.2f)"
                            % (label, value, LIMB_RATIO_TOLERANCE))
    if observed is not None and strike is not None and strike < observed - KNEE_TOLERANCE:
        problems.append("%s knee %.1f deg at the contact frame f%d, %.1f deg short of the "
                        "%.1f deg the footage shows"
                        % (side, strike, contact_frame + 1, observed - strike, observed))
    detail = ("%d joints, %d observations: reprojection median %.1f px (%.1f%%), p90 %.1f px "
              "(%.1f%%); %s knee at contact f%d %.1f deg vs %.1f observed"
              % (len(BODY_JOINTS), best["observations"], best["median_px"],
                 best["median_fraction"] * 100, best["p90_px"], best["p90_fraction"] * 100,
                 side, contact_frame + 1,
                 strike if strike is not None else float("nan"),
                 observed if observed is not None else float("nan")))
    evidence = {
        "rig": rig.name, "pose": str(pose_path), "fps": round(rig_fps, 3),
        "fps_source": fps_source, "pose_fps": round(pose_fps, 3),
        "pose_fps_source": pose_fps_source, "persons": [
            {k: v for k, v in c.items() if not k.startswith("_")} for c in candidates],
        "chosen_track": best["track"], "contact_frame": contact_frame + 1,
        "striking_side": side, "strike_knee_deg": None if strike is None else round(strike, 1),
        "observed_knee_deg": None if observed is None else round(observed, 1),
        "knee_curve": {"rms_deg": None if curve_rms is None else round(curve_rms, 1),
                       "bar_deg": round(knee_limit, 1),
                       "noise_floor_deg": None if noise_floor is None
                       else round(noise_floor, 1),
                       "available": curve_rms is not None,
                       "frames": curve_frames,
                       "world_frames": world_frames,
                       "image_frames": image_frames},
        "apparent_knee": {"rms_deg": None if apparent_rms is None else round(apparent_rms, 1),
                          "bar_deg": round(knee_limit, 1),
                          "noise_floor_deg": None if noise_floor is None
                          else round(noise_floor, 1),
                          "frames": len(apparent_gap),
                          "thigh_ratio_median": None if thigh_median is None
                          else round(thigh_median, 3),
                          "shin_ratio_median": None if shin_median is None
                          else round(shin_median, 3),
                          "at_contact": None if apparent_at_contact is None else
                          {k: round(v, 1) if k != "frame" else v
                           for k, v in apparent_at_contact.items()}},
        "thresholds": {"median_fraction": REPROJECTION_MEDIAN_MAX,
                       "p90_fraction": REPROJECTION_P90_MAX,
                       "knee_tolerance_deg": KNEE_TOLERANCE,
                       "knee_min_deg": KNEE_MIN_DEG,
                       "knee_noise_multiple": KNEE_NOISE_MULTIPLE,
                       "apparent_knee_bar_deg": round(knee_limit, 1),
                       "limb_ratio_tolerance": LIMB_RATIO_TOLERANCE},
    }
    if curve_rms is not None:
        detail += "; knee curve %.1f deg vs the footage's 3D knee, bar %.1f (footage's own " \
                  "2D/3D gap %.1f)" % (curve_rms, knee_limit, noise_floor)
    if observed is None:
        detail += " (the observed knee could not be measured at that frame)"
    if problems:
        return chk.set(FAIL, "; ".join(problems) + " - " + detail, **evidence)
    return chk.set(PASS, detail, **evidence)


# ------------------------------------------------------------------------ G9 manifest

def load_manifest(export):
    for name in ("manifest.json", "delivery_manifest.json"):
        path = export / name
        if path.exists():
            try:
                return json.loads(path.read_text()), path
            except json.JSONDecodeError:
                return None, path
    return None, None


def check_manifest(export, manifest, manifest_path):
    chk = Check("G9", "Manifest records the provenance")
    if manifest is None:
        if manifest_path and manifest_path.exists():
            return chk.set(FAIL, "%s is not valid JSON" % manifest_path.name)
        return chk.set(BLOCKED, "no manifest.json in %s" % export)
    flat = json.dumps(manifest).lower()
    required = {
        "source hash": ("sha256" in flat or "source_hash" in flat),
        "fps": ("fps" in flat or "frame_rate" in flat),
        "frame count": ("frames" in flat or "frame_count" in flat),
        "tool/stage names": ("stage" in flat or "tool" in flat),
        "bone count": ("bone" in flat),
        "artifact hashes": ("sha256" in flat or "hash" in flat),
    }
    missing = [k for k, ok in required.items() if not ok]
    if missing:
        return chk.set(FAIL, "manifest is missing %s" % ", ".join(missing),
                       keys=sorted(manifest)[:12])
    # Declaring "sha256" somewhere is not the same as recording the hashes of the files
    # beside it, so the file list is compared with the bytes. A manifest that no longer
    # matches the folder is a delivery nobody has hashed, and one that lists no files at
    # all cannot be compared - BLOCKED, not the pass the key-word scan used to give it.
    listed = manifest.get("files")
    if not isinstance(listed, dict) or not listed:
        return chk.set(BLOCKED, "manifest declares %s but lists no files with their hashes, "
                       "so its hashes cannot be compared with the delivered bytes"
                       % ", ".join(required), keys=sorted(manifest)[:12])
    mismatched, unreadable, absent = [], [], []
    for name, entry in sorted(listed.items()):
        path = export / name
        if not isinstance(entry, dict) or not str(entry.get("sha256") or ""):
            unreadable.append(name)
            continue
        if not path.is_file():
            absent.append(name)
            continue
        here = sha256(path)
        recorded_bytes = entry.get("bytes")
        if here != str(entry["sha256"]) or (isinstance(recorded_bytes, int)
                                            and path.stat().st_size != recorded_bytes):
            mismatched.append("%s (manifest %s, file %s)" % (name,
                                                             str(entry["sha256"])[:12],
                                                             here[:12]))
    if mismatched:
        return chk.set(FAIL, "the manifest's hash does not match the delivered bytes: %s"
                       % "; ".join(mismatched), files=listed)
    if absent or unreadable:
        return chk.set(BLOCKED, "%d of %d file(s) the manifest lists cannot be hashed here: %s"
                       % (len(absent) + len(unreadable), len(listed),
                          ", ".join(absent + ["%s (no sha256)" % n for n in unreadable])),
                       files=listed)
    return chk.set(PASS, "manifest declares %s; %d file hash(es) match the delivered bytes"
                   % (", ".join(required), len(listed)), keys=sorted(manifest)[:12],
                   files=listed)


# ------------------------------------------------------------ G13 delivered vs take

REPO_ROOT = Path(__file__).resolve().parents[1]


def resolve_origin(text, base):
    """Resolve a path recorded relative to the export folder or the repository.

    Never the process working directory: which take a delivery is graded against must not
    depend on where the gate was launched. None means neither root holds it, and the
    caller blocks that link instead of failing a file for a path it cannot follow.
    """
    path = Path(str(text or "")).expanduser()
    if not path.name:
        return None
    if path.is_absolute():
        return path if path.exists() else None
    for root in (base, REPO_ROOT):
        if (root / path).exists():
            return root / path
    return None


def receipt_stat(stamp):
    """The [size, mtime_ns] pair a receipt's `outputs` entry records, or None.

    Receipts written by this app record a two-integer stat. A 3-element list, a dict of
    named fields or a bare string is not a disagreement with the take, only a shape this
    row cannot compare, so the caller blocks the link instead of failing the file.
    """
    if not isinstance(stamp, (list, tuple)) or len(stamp) != 2:
        return None
    if not all(isinstance(value, int) and not isinstance(value, bool) for value in stamp):
        return None
    return tuple(stamp)


def check_delivery_origin(export, manifest):
    """G13: is each delivered file the solved take the gate evaluated, byte for byte?

    The folder drifted once and no row noticed: `flowhmr_dropkick.bvh` sat at
    `d25eb942` while the crop re-solved take was `b2dbe1df`, and every other row graded
    the stale copy and passed. A hash in the manifest cannot catch that by itself - the
    manifest is the folder's own claim about itself - so the chain is checked link by
    link, against the take a stage receipt says produced it:

        stage receipt -> take file on disk -> delivered BVH bytes
        delivered BVH bytes -> conversion record -> delivered FBX bytes

    Each file gets one verdict. A disagreement is FAIL; a link that cannot be read or
    resolved is BLOCKED (unrunnable, never a pass), because a folder that cannot prove
    its files are the take is not a folder that has been shown to be the take.
    """
    chk = Check("G13", "The delivered files are the solved take, byte for byte")
    origin = (manifest or {}).get("origin")
    origin = origin if isinstance(origin, dict) else {}

    def receipt_link(take, text):
        """(verdict, status) for the receipt an origin entry names."""
        name = Path(str(text)).name
        receipt = resolve_origin(text, take.parent)
        if receipt is None:
            return BLOCKED, "%s is not resolvable from the take's folder or the repository" % name
        try:
            outputs = json.loads(receipt.read_text()).get("outputs") or {}
        except (OSError, ValueError) as exc:
            return BLOCKED, "%s unreadable: %s" % (name, exc)
        if not isinstance(outputs, dict):
            return BLOCKED, "%s records `outputs` as %s, not a mapping" % (
                name, type(outputs).__name__)
        stamp = outputs.get(take.name)
        if not stamp:
            return FAIL, "%s does not list %s" % (name, take.name)
        stat = receipt_stat(stamp)
        if stat is None:
            return BLOCKED, "%s records %s as %r, not [size, mtime_ns]" % (name, take.name, stamp)
        if stat != (take.stat().st_size, take.stat().st_mtime_ns):
            return FAIL, "%s recorded a different %s" % (name, take.name)
        return PASS, "matches the take"

    def bvh_row(path):
        """(row, verdict, status) for a delivered BVH, through manifest.origin."""
        row = {"file": path.name}
        entry = origin.get(path.name)
        if not isinstance(entry, dict) or not entry.get("take"):
            return row, BLOCKED, "no origin record (manifest.origin[%r])" % path.name
        row["take"] = entry["take"]
        take = resolve_origin(entry["take"], export)
        if take is None:
            return row, BLOCKED, ("origin take is not resolvable from the export or the "
                                  "repository: %s" % entry["take"])
        here, want = sha256(path), sha256(take)
        recorded = str(entry.get("sha256") or "")
        if recorded and recorded != want:
            return row, FAIL, "the take moved on: recorded %s, on disk %s" % (
                recorded[:16], want[:16])
        if here != want:
            return row, FAIL, "delivered bytes differ from the take"
        if entry.get("receipt"):
            verdict, status = receipt_link(take, entry["receipt"])
            return row, verdict, status
        return row, PASS, "matches the take"

    def fbx_row(path):
        """(row, verdict, status) for a delivered FBX, through its conversion record."""
        row = {"file": path.name}
        sidecar = path.with_suffix(path.suffix + ".origin.json")
        if not sidecar.is_file():
            return row, BLOCKED, "no conversion record (%s)" % sidecar.name
        try:
            record = json.loads(sidecar.read_text())
        except ValueError as exc:
            return row, FAIL, "%s is not valid JSON: %s" % (sidecar.name, exc)
        row["source_bvh"] = record.get("source_bvh")
        source = resolve_origin(record.get("source_bvh"), export)
        if source is None:
            return row, BLOCKED, ("its source BVH is not resolvable from the export or the "
                                  "repository: %s" % record.get("source_bvh"))
        if sha256(source) != str(record.get("source_sha256") or ""):
            return row, FAIL, "its source BVH is not the one it was built from"
        if sha256(path) != str(record.get("fbx_sha256") or ""):
            return row, FAIL, "the FBX bytes differ from the recorded conversion"
        return row, PASS, "built from %s" % Path(str(record.get("source_bvh"))).name

    graded = [bvh_row(path) for path in sorted(motion_glob(export, ".bvh", None))]
    graded += [fbx_row(path) for path in sorted(motion_glob(export, ".fbx", None))]
    if not graded:
        return chk.set(BLOCKED, "no BVH or FBX in %s to certify" % export)
    files = [dict(row, verdict=verdict, status=status) for row, verdict, status in graded]

    failed = [row for row in files if row["verdict"] == FAIL]
    if failed:
        return chk.set(FAIL, "; ".join("%s: %s" % (row["file"], row["status"])
                                       for row in failed), files=files)
    blocked = [row for row in files if row["verdict"] == BLOCKED]
    if blocked:
        return chk.set(BLOCKED, "%d of %d file(s) cannot be tied to a take: %s"
                       % (len(blocked), len(files), ", ".join(row["file"] for row in blocked)),
                       files=files)
    return chk.set(PASS, "%d file(s) chain to the take a stage receipt recorded: %s"
                   % (len(files), ", ".join(row["file"] for row in files)), files=files)


# ---------------------------------------------------------------- G11 track identity

def check_track_identity(tracking_path, pose_path=None, frame_width=None):
    """G11: did the tracked box hold the same performer for the whole take?

    Both catastrophic failures in this project were tracking, not solvers: D12 left
    the performer and pinned the box to the right border for nine frames (height
    collapsing 430 -> 74 px, then a 1068 px jump back), and the take-wide identity
    swap produced the same kind of step. Every other row grades whatever the box
    cropped, so without this a take that never held the performer scores like any
    other.
    """
    chk = Check("G11", "The tracked box followed one performer")
    if tracking_path is None or not Path(tracking_path).exists():
        return chk.set(BLOCKED, "no tracking.npz given (--tracking)")
    import numpy as np
    with np.load(tracking_path) as data:
        boxes = np.asarray(data["boxes"], dtype=float).reshape(-1, 4)
        observed = (np.asarray(data["observed"]).astype(bool)
                    if "observed" in data.files else np.ones(len(boxes), bool))
        K = np.asarray(data["K"]).reshape(-1, 3) if "K" in data.files else None
    if not len(boxes):
        return chk.set(BLOCKED, "%s holds no boxes" % Path(tracking_path).name)
    if K is not None:
        width, height = 2.0 * float(K[0, 2]), 2.0 * float(K[1, 2])
    else:
        width = float(frame_width) if frame_width else max(1280.0, float(boxes[:, [0, 2]].max()) + 1.0)
        height = max(float(boxes[:, [1, 3]].max()) + 1.0, width * 9.0 / 16.0)
    widths = boxes[:, 2] - boxes[:, 0]
    heights = boxes[:, 3] - boxes[:, 1]
    seen = observed & (heights > 1) & (widths > 1)
    median_h = float(np.median(heights[seen])) if seen.any() else 0.0

    # A box that touches the frame border and is less than half the take's median
    # height is cropping something other than the performer (D12 measured 74 px
    # against a 430 px median).
    pinned = ((boxes[:, 0] <= 2) | (boxes[:, 2] >= width - 2) | (boxes[:, 1] <= 2))
    suspect = seen & pinned & (heights < 0.5 * median_h)
    runs, run, start = [], 0, None
    for index, flag in enumerate(suspect):
        if flag:
            run += 1
            start = index if start is None else start
            continue
        if run >= 3:
            runs.append([int(start), int(index - 1)])
        run, start = 0, None
    if run >= 3:
        runs.append([int(start), int(len(suspect) - 1)])

    # A step larger than half the frame width cannot be the performer; the take's
    # real motion is tens of pixels per frame at this frame rate.
    centres = np.stack([(boxes[:, 0] + boxes[:, 2]) / 2, (boxes[:, 1] + boxes[:, 3]) / 2], 1)
    steps = np.linalg.norm(np.diff(centres, axis=0), axis=1)
    steps = np.where(seen[1:] & seen[:-1], steps, np.nan)
    finite = np.isfinite(steps)
    worst_step = float(np.nanmax(steps)) if finite.any() else 0.0
    worst_at = int(np.nanargmax(steps)) if finite.any() else None
    jumps = int(np.sum(finite & (steps > 0.5 * width)))

    hips_ok = None
    alignment = None
    if pose_path is not None and Path(pose_path).exists():
        pose = json.loads(Path(pose_path).read_text(encoding="utf-8"))
        people = pose if isinstance(pose, list) else (pose.get("frames") or pose.get("people") or [])
        # Pair by time, not by list position. A 50 fps sidecar against 30 fps boxes
        # compares different moments (163 boxes and 271 landmarks both span the same
        # 5.4 s), and the mispairing reads as an identity failure that is not there.
        pose_fps = float(pose.get("fps") or 0.0) if isinstance(pose, dict) else 0.0
        order = None
        if pose_fps > 0 and people and len(people) != len(boxes):
            box_fps = len(boxes) / (len(people) / pose_fps)
            order = [min(int(round((i / box_fps) * pose_fps)), len(people) - 1)
                     for i in range(len(boxes))]
            alignment = ("time-matched: %d boxes over %.3f s (%.2f fps) against %d pose frames "
                         "at %.2f fps" % (len(boxes), len(people) / pose_fps, box_fps,
                                          len(people), pose_fps))
        elif len(people) == len(boxes):
            alignment = "index: %d boxes and %d pose frames agree" % (len(boxes), len(people))
        else:
            alignment = "index, unverified: %d boxes against %d pose frames with no fps" % (
                len(boxes), len(people))
        # Several people per frame are normal in the source clip, and the first
        # detection is often a stray half-body; taking it graded the box against
        # another person. Pick one track id for the whole take so an identity swap
        # still shows up as a hip far outside the box.
        here_track = []
        for index in range(len(boxes)):
            position = order[index] if order else index
            entry = people[position] if position < len(people) else None
            bodies = (entry.get("people") if isinstance(entry, dict) else entry) or []
            found = []
            for person in bodies:
                landmarks = person.get("landmarks") or []
                if len(landmarks) < 25:
                    continue
                points = [landmarks[i] for i in (23, 24)]
                if any(float(p.get("visibility", 0)) < 0.3 for p in points):
                    continue
                hip_x = sum(float(p["x"]) for p in points) / 2 * width
                hip_y = sum(float(p["y"]) for p in points) / 2 * height
                if not (np.isfinite(hip_x) and np.isfinite(hip_y)):
                    continue
                found.append((person.get("track", 0), hip_x, hip_y))
            here_track.append(found)

        def hip_outside(box, hip_x, hip_y):
            dx = max(box[0] - hip_x, hip_x - box[2], 0.0)
            dy = max(box[1] - hip_y, hip_y - box[3], 0.0)
            return float((dx * dx + dy * dy) ** 0.5)

        ids = {track for found in here_track for track, _, _ in found}
        if ids:
            scored = []
            for track in ids:
                values = [hip_outside(boxes[i], hx, hy)
                          for i, found in enumerate(here_track)
                          for t, hx, hy in found if t == track]
                scored.append((sum(1 for v in values if v == 0), len(values), track))
            pose_track = max(scored)[2]
            outside_px = [hip_outside(boxes[i], hx, hy)
                          for i, found in enumerate(here_track)
                          for t, hx, hy in found if t == pose_track]
            counted = len(outside_px)
            if len(ids) == 1:
                pose_track = None
        else:
            outside_px, counted, pose_track = [], 0, None
        if counted:
            hips_ok = sum(1 for value in outside_px if value == 0) / counted
            hip_p95 = float(np.percentile(outside_px, 95))

    evidence = {"frames": int(len(boxes)), "observed": int(seen.sum()),
                # the frame the border and half-frame rules were judged against; without a
                # K it is derived from the boxes, so a caller can see which one was used
                "frame_width_px": round(width, 1), "frame_height_px": round(height, 1),
                "median_box_height_px": round(median_h, 1),
                "short_border_runs": runs, "worst_step_px": round(worst_step, 1),
                "worst_step_at": worst_at, "jumps_over_half_frame": jumps}
    if hips_ok is not None:
        evidence["hip_inside_box"] = round(hips_ok, 3)
        evidence["hip_outside_p95_px"] = round(hip_p95, 1)
        evidence["pose_alignment"] = alignment
        if pose_track is not None:
            evidence["pose_track"] = pose_track
        # Half a box height away is not a tight box, it is another person.
        evidence["hip_tolerance_px"] = round(0.5 * median_h, 1)
    problems = []
    if runs:
        problems.append("%d border-pinned short run(s): %s"
                        % (len(runs), ", ".join("%d-%d" % tuple(r) for r in runs[:4])))
    if jumps:
        problems.append("%d step(s) over half the frame, worst %.0f px at f%d"
                        % (jumps, worst_step, worst_at or 0))
    if hips_ok is not None and hip_p95 > 0.5 * median_h:
        problems.append("hip is %.0f px outside the box at the 95th percentile (tolerance "
                        "%.0f px, half a box height) - the box is not on the performer"
                        % (hip_p95, 0.5 * median_h))
    if problems:
        return chk.set(FAIL, "; ".join(problems), **evidence)
    return chk.set(PASS, "%d/%d frames observed, box height %.0f px, worst step %.0f px%s"
                   % (seen.sum(), len(boxes), median_h, worst_step,
                      "" if hips_ok is None else
                      ", hip %.0f px outside at p95 (tolerance %.0f)"
                      % (hip_p95, 0.5 * median_h)),
                   **evidence)


# ------------------------------------------------------------------- G12 export units

def check_export_units(export):
    """G12: do the exports of one take agree on scale?

    `motion.bvh` and `initial_motion.bvh` are written from the same take and the same
    solver, but the delivered pair differs by exactly 100x in root translation. A
    consumer that opens the wrong one imports a 178 m walk, and nothing in the export
    declares the unit of each file.
    """
    chk = Check("G12", "The exports of one take agree on scale")
    paths = {}
    for bvh_path in motion_glob(export, ".bvh", None):
        bvh = parse_bvh(bvh_path)
        channels = [c.lower() for c in bvh["channels"]]
        idx = [channels.index(axis) for axis in ("xposition", "yposition", "zposition")
               if axis in channels]
        if len(idx) != 3 or not bvh["rows"]:
            continue
        rows = [[row[i] for i in idx] for row in bvh["rows"] if len(row) > max(idx)]
        length = sum(abs(rows[i + 1][0] - rows[i][0]) + abs(rows[i + 1][2] - rows[i][2])
                     for i in range(len(rows) - 1))
        if length > 0:
            paths[bvh_path.name] = round(length, 3)
    if len(paths) < 2:
        return chk.set(BLOCKED, "need two BVH roots to compare, found %d" % len(paths))
    ordered = sorted(paths.values())
    ratio = ordered[-1] / ordered[0]
    if ratio > 1.5:
        return chk.set(FAIL, "root paths differ by %.1fx between exports (%s)"
                       % (ratio, ", ".join("%s %.1f" % item for item in sorted(paths.items()))),
                       root_path_m=paths, ratio=round(ratio, 2))
    return chk.set(PASS, "%d exports agree within %.2fx (%s)"
                   % (len(paths), ratio, ", ".join("%s %.1f" % item
                                                  for item in sorted(paths.items()))),
                   root_path_m=paths, ratio=round(ratio, 2))


# ------------------------------------------------------------------------------ main

def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--export", required=True, type=Path,
                    help="directory holding the returned export")
    ap.add_argument("--source", type=Path, default=Path("media/dropkick_source.webm"))
    ap.add_argument("--blend", type=Path, default=None,
                    help="rigged .blend for the stretch gate (G6)")
    ap.add_argument("--o3de-frames", type=Path, default=None,
                    help="directory of play-mode stills for G7")
    ap.add_argument("--repeat", type=Path, default=None,
                    help="second run of the same export, for G8")
    ap.add_argument("--stretch-step", type=int, default=4)
    ap.add_argument("--select", default=None, metavar="TEXT",
                    help="evaluate only motion files whose name contains TEXT "
                         "(e.g. --select flowhmr); G2 still scans everything)")
    ap.add_argument("--pose", type=Path, default=None,
                    help="MediaPipe pose JSON for the same footage (tools/pose_extract.py); "
                         "G10 is BLOCKED without it")
    ap.add_argument("--tracking", type=Path, default=None,
                    help="tracking.npz for the same footage; G11 (track identity) is "
                         "BLOCKED without it")
    ap.add_argument("--frame-width", type=float, default=None,
                    help="frame width for G11 when the tracking file has no K")
    ap.add_argument("--json", type=Path, default=None, help="write the report here")
    ap.add_argument("--verbose", action="store_true")
    args = ap.parse_args()

    export = args.export.expanduser().resolve()
    if not export.is_dir():
        print("export directory does not exist: %s" % export, file=sys.stderr)
        return 2
    args.source = source_path(args.source)

    manifest, manifest_path = load_manifest(export)
    expected, origin = source_expectation(manifest, args.source)
    take_seconds, take_origin = take_duration(manifest, expected)
    fps = None
    if manifest:
        try:
            fps = float(manifest.get("fps") or 0) or None
        except (TypeError, ValueError):
            fps = None
    export_fps, export_fps_source = export_cadence(
        export, fps, (manifest or {}).get("frames"), take_seconds, args.select)

    checks = [
        check_source(args.source, expected, origin),
        check_numbers(export, []),
        check_roundtrip(export, manifest, take_seconds, args.select),
        check_export_units(export),
        check_joints(export, args.blend, export_fps, args.select, export_fps_source),
        check_world(export, args.select, fps, take_seconds),
        check_floor_clearance(export, args.select),
        check_stretch(args.blend, args.stretch_step),
        check_engine(args.o3de_frames),
        check_determinism(export, args.repeat),
        check_manifest(export, manifest, manifest_path),
        check_delivery_origin(export, manifest),
        check_track_identity(args.tracking, args.pose, args.frame_width),
        check_body_accuracy(export, export_fps,
                            args.pose or (manifest or {}).get("pose_landmarks"),
                            args.select, export_fps_source),
    ]

    width = max(len(c.title) for c in checks) + 2
    print("acceptance gate: %s" % export)
    print("source: %s  (expected facts from %s)" % (args.source, origin))
    print("take:   %.3fs expected from %s" % (take_seconds, take_origin))
    print("cadence: %s" % (("%.3f fps (%s)" % (export_fps, export_fps_source))
                            if export_fps else "unknown - G4/G10 block rather than assume 30"))
    print("")
    for chk in checks:
        print("%-4s %-*s %-7s %s" % (chk.key, width, chk.title, chk.status, chk.detail))
    passed = sum(1 for c in checks if c.status == PASS)
    failed = [c for c in checks if c.status == FAIL]
    blocked = [c for c in checks if c.status == BLOCKED]
    print("")
    print("%d passed, %d failed, %d blocked" % (passed, len(failed), len(blocked)))
    if failed:
        print("FAILED: %s" % ", ".join(c.key for c in failed))
    if blocked:
        print("BLOCKED: %s (not a pass - see the note in each row)"
              % ", ".join(c.key for c in blocked))

    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps({
            "export": str(export),
            "source": str(args.source),
            "checks": [c.as_dict() for c in checks],
            "summary": {"passed": passed, "failed": len(failed),
                        "blocked": len(blocked)},
        }, indent=2, default=str))
        print("report: %s" % args.json)

    if failed:
        return 1
    return 2 if blocked else 0


if __name__ == "__main__":
    sys.exit(main())
