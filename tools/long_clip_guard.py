#!/usr/bin/env python3
"""Does a long clip degrade gracefully, or does it fall over?

Every test so far ran 163-274 frames.  The app offers no length limit, so a
10-minute take is one click away, and the failure mode there is an OOM several
minutes in -- after the user has waited.  This answers two questions with
measurements instead of guesses:

1. **Planning.**  `prepare` special-cases clips longer than 18000 frames
   (it stops writing the per-frame `original_times` list).  Does a 10-minute
   clip hit that branch, and is the resulting manifest still complete?
2. **Growth.**  Does resident memory grow with frames *processed*?  The stage
   is sampled from /proc while it runs, progress lines give frames completed,
   and the report is the slope in MB/frame.  A flat slope means the stage is
   streaming and clip length is irrelevant; a rising slope is the OOM guard the
   port is missing.

    .venv-pose/bin/python tools/long_clip_guard.py make \
        --source "media/How to do the dropkick_001.mp4" --minutes 10 \
        --out media/qa_visual_review/long_10min.mp4

    .venv-pose/bin/python tools/long_clip_guard.py probe \
        --video media/qa_visual_review/long_10min.mp4 \
        --project _rgbmocap/.linux-spike/long10/exmr \
        --sample-seconds 150 --json out/stage_runs/long_clip_guard.json

`probe` prepares the clip with the app's own `prepare` stage, starts `track`,
samples it for `--sample-seconds`, then stops it and reports what it saw.  The
stage is not meant to finish: the question is the shape of the curve, not the
last frame.  Exit code 0 when memory growth is flat (<= 0.5 MB/frame), 1 when
it grows, 2 when the stage could not start.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import signal
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
APP = ROOT / "_rgbmocap"
FRAME_GUARD = 18000


def make(args) -> int:
    args.out.parent.mkdir(parents=True, exist_ok=True)
    seconds = args.minutes * 60
    command = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
               "-stream_loop", "-1", "-i", str(args.source), "-t", str(seconds),
               "-map", "0:v:0", "-an", "-c:v", "libx264", "-preset", "veryfast",
               "-crf", "23", "-pix_fmt", "yuv420p", str(args.out)]
    proc = subprocess.run(command, capture_output=True, text=True)
    if proc.returncode != 0:
        print(proc.stderr, file=sys.stderr)
        return 2
    probe = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0",
                            "-show_entries", "stream=nb_frames,duration,width,height",
                            "-of", "json", str(args.out)],
                           capture_output=True, text=True, check=True)
    info = json.loads(probe.stdout)["streams"][0]
    print(f"wrote {args.out}: {info.get('nb_frames')} frames, "
          f"{float(info.get('duration', 0)):.1f} s, {info.get('width')}x{info.get('height')}")
    return 0


def rss_mb(pid: int) -> float | None:
    try:
        status = Path(f"/proc/{pid}/status").read_text()
    except OSError:
        return None
    match = re.search(r"VmRSS:\s+(\d+) kB", status)
    return int(match.group(1)) / 1024.0 if match else None


def write_manifest(project: Path, video: Path) -> dict:
    """The manifest `prepare` would write, from ffprobe, without re-encoding."""
    probe = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0",
                            "-show_entries",
                            "stream=width,height,r_frame_rate,nb_frames:format=duration,size",
                            "-of", "json", str(video)],
                           capture_output=True, text=True, check=True)
    stream = json.loads(probe.stdout)["streams"][0]
    fmt = json.loads(probe.stdout)["format"]
    num, den = (stream.get("r_frame_rate") or "30/1").split("/")
    frames = int(stream.get("nb_frames") or 0)
    project.mkdir(parents=True, exist_ok=True)
    (project / "input.mp4").write_bytes(video.read_bytes())
    manifest = {"version": 1, "source": {"path": str(video.resolve()),
                "width": stream["width"], "height": stream["height"],
                "fps": float(num) / float(den), "duration": float(fmt["duration"]),
                "frames": frames, "bytes": int(fmt["size"])},
                "start": 0, "end": float(fmt["duration"]), "fps": 30, "frames": frames,
                "width": stream["width"], "height": stream["height"],
                "camera": "static", "stages": {}, "pipeline": {"model": "exmr"},
                "timeline": {"start": 0, "step": 1 / 30, "frames": frames}}
    (project / "project.json").write_text(json.dumps(manifest, indent=1))
    return manifest


def probe(args) -> int:
    env = dict(os.environ, RGB_MOCAP_MANAGED="1")
    python = APP / "runtime" / "bin" / "python"
    prepare_log = ROOT / "out" / "stage_runs" / "long_clip_prepare.log"
    prepare_log.parent.mkdir(parents=True, exist_ok=True)
    if args.no_prepare:
        manifest = write_manifest(args.project.resolve() / "exmr", args.video)
        prepare = {"exit": 0, "skipped": True, "manifest_frames": manifest["frames"],
                   "note": "manifest written from ffprobe; the clip was not re-encoded"}
        manifests = [{"path": str(args.project.resolve() / "exmr" / "project.json"),
                      "frames": manifest["frames"],
                      "has_original_times": False,
                      "guard_branch": manifest["frames"] > FRAME_GUARD}]
    else:
        started = time.monotonic()
        with prepare_log.open("w") as handle:
            proc = subprocess.run([str(python), "-m", "mocap.worker_progress", "prepare",
                                   "--video", str(args.video.resolve()), "--motion-tool", "exmr",
                                   "--project", str(args.project.resolve())],
                                  cwd=APP, env=env, stdout=handle, stderr=subprocess.STDOUT)
        prepare = {"exit": proc.returncode, "seconds": round(time.monotonic() - started, 1),
                   "log": str(prepare_log)}
        if proc.returncode != 0:
            print(f"prepare failed: {prepare}")
            return 2
        manifest_paths = sorted(args.project.resolve().rglob("project.json"))
        manifests = []
        for path in manifest_paths:
            data = json.loads(path.read_text())
            manifests.append({"path": str(path), "frames": data.get("frames"),
                              "has_original_times": "original_times" in data,
                              "guard_branch": data.get("frames", 0) > FRAME_GUARD})
    target = next((m["path"] for m in manifests if m["frames"]), None)

    track_log = ROOT / "out" / "stage_runs" / "long_clip_track.log"
    with track_log.open("w") as handle:
        child = subprocess.Popen(
            [str(python), "-m", "mocap.worker_progress", "track", "--project", str(Path(target).parent), "--force"],
            cwd=APP, env=env, stdout=handle, stderr=subprocess.STDOUT, start_new_session=True)
    samples, frames = [], 0
    deadline = time.monotonic() + args.sample_seconds
    try:
        while time.monotonic() < deadline and child.poll() is None:
            value = rss_mb(child.pid)
            text = track_log.read_text(errors="ignore")
            found = re.findall(r'"current":\s*(\d+).*?Tracking the actor', text)
            if found:
                frames = max(frames, int(found[-1]))
            if value is not None:
                samples.append({"t": round(time.monotonic() - (deadline - args.sample_seconds), 1),
                                "rss_mb": round(value, 1), "frames": frames})
            time.sleep(args.interval)
    finally:
        if child.poll() is None:
            os.killpg(os.getpgid(child.pid), signal.SIGTERM)
            child.wait(timeout=30)

    usable = [s for s in samples if s["frames"] > 0]
    slope = None
    if len(usable) >= 3:
        first, last = usable[0], usable[-1]
        if last["frames"] > first["frames"]:
            slope = (last["rss_mb"] - first["rss_mb"]) / (last["frames"] - first["frames"])
    report = {
        "video": str(args.video), "project": str(args.project),
        "prepare": prepare, "manifests": manifests,
        "track": {"log": str(track_log), "sampled_seconds": args.sample_seconds,
                  "frames_completed": frames, "rss_mb_first": usable[0]["rss_mb"] if usable else None,
                  "rss_mb_last": usable[-1]["rss_mb"] if usable else None,
                  "rss_slope_mb_per_frame": round(slope, 4) if slope is not None else None},
        "flat_memory": slope is not None and abs(slope) <= 0.5,
        "samples": samples[-20:],
    }
    print(json.dumps(report, indent=2))
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(report, indent=2) + "\n")
    if slope is None:
        print("BLOCKED: no frames were processed before the sample window closed")
        return 2
    return 0 if report["flat_memory"] else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="mode", required=True)
    build = sub.add_parser("make")
    build.add_argument("--source", required=True)
    build.add_argument("--minutes", type=float, default=10.0)
    build.add_argument("--out", required=True, type=Path)
    build.set_defaults(func=make)
    run = sub.add_parser("probe")
    run.add_argument("--video", required=True, type=Path)
    run.add_argument("--project", required=True, type=Path)
    run.add_argument("--sample-seconds", type=float, default=150.0)
    run.add_argument("--no-prepare", action="store_true",
                     help="write the manifest from ffprobe instead of re-encoding the clip")
    run.add_argument("--interval", type=float, default=2.0)
    run.add_argument("--json", type=Path, default=None)
    run.set_defaults(func=probe)
    args = ap.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
