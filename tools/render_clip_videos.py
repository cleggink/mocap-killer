"""Render one video per animation by running O3DE in batches.

Each batch authors a review level with six glTF actors playing six different
motions, launches the game, records the desktop with GNOME's screencast API and
cuts the recording into one video per cell. The actors, motions and materials
all come from the glTF importer, which is the only path that skins this rig
correctly (see docs/RIGGING_PLAN.md).

    python3 tools/render_clip_videos.py IDS.json OUTDIR [BATCH_FROM] [BATCH_TO]
"""

import importlib.util
import json
import os
import shutil
import subprocess
import sys
import time

_spec = importlib.util.spec_from_file_location(
    "build_review_level", os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                       "build_review_level.py"))
_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_mod)
build = _mod.build

PROJECT = "/home/zero/O3DE/Projects/Test"
LAUNCHER = PROJECT + "/build/linux/bin/profile/Test.GameLauncher"
LEVEL = "MixamoReview"
COLS, ROWS = 3, 2
CAM_DIST = 8.0
SPACING = 2.8
WINDOW_X, WINDOW_Y, WINDOW_W, WINDOW_H = 2880, 559, 1920, 1080
RECORD_SECONDS = 10


def log(*parts):
    print(*parts, flush=True)


def wait_for_cook(prefab, spawnable, timeout=120):
    start = time.time()
    prefab_mtime = os.path.getmtime(prefab)
    while time.time() - start < timeout:
        if os.path.exists(spawnable) and os.path.getmtime(spawnable) >= prefab_mtime:
            return True
        time.sleep(2)
    return False


def wait_for_window(timeout=120):
    start = time.time()
    while time.time() - start < timeout:
        out = subprocess.run(["xwininfo", "-root", "-tree"], capture_output=True, text=True).stdout
        for line in out.splitlines():
            if '("Test" "Test")' in line:
                return True
        time.sleep(2)
    return False


def record(path, seconds):
    subprocess.run(["python3", "/tmp/rec_screen.py", path, str(seconds), "30"],
                   check=False, capture_output=True)


def extract(frames_dir, video):
    os.makedirs(frames_dir, exist_ok=True)
    subprocess.run(["ffmpeg", "-v", "error", "-i", video, "-vsync", "0",
                    os.path.join(frames_dir, "f_%04d.png")], check=False)


def cut_and_encode(frames_dir, clip, out_dir, cell):
    from PIL import Image, ImageDraw

    cx, cy, cw, ch = cell
    frames = sorted(os.listdir(frames_dir))
    out_frames = os.path.join(out_dir, "frames_" + clip)
    if os.path.isdir(out_frames):
        shutil.rmtree(out_frames)
    os.makedirs(out_frames)

    n = 0
    for name in frames:
        im = Image.open(os.path.join(frames_dir, name)).crop((cx, cy, cx + cw, cy + ch))
        im = im.resize((cw * 2, ch * 2))  # the game window is 1:1, upscale 2x for legibility
        draw = ImageDraw.Draw(im)
        draw.text((14, 12), clip, fill=(255, 255, 255))
        im.save(os.path.join(out_frames, "out_%04d.png" % n))
        n += 1

    mp4 = os.path.join(out_dir, clip + ".mp4")
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-framerate", "8",
                    "-i", os.path.join(out_frames, "out_%04d.png"),
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "20", mp4],
                   check=False)
    shutil.rmtree(out_frames)
    return mp4, n


def run_batch(index, clips, actor, out_dir, work):
    build(LEVEL, clips, actor, cols=COLS, spacing=SPACING, cam_dist=CAM_DIST)
    prefab = "%s/Levels/%s/%s.prefab" % (PROJECT, LEVEL, LEVEL)
    spawnable = "%s/Cache/linux/levels/%s/%s.spawnable" % (PROJECT, LEVEL.lower(), LEVEL.lower())
    if not wait_for_cook(prefab, spawnable):
        log("BATCH", index, "COOK_TIMEOUT")
        return []

    log_path = os.path.join(work, "launcher_%02d.log" % index)
    with open(log_path, "wb") as logf:
        proc = subprocess.Popen(
            [LAUNCHER, "--project-path", PROJECT, "+LoadLevel", LEVEL],
            cwd=PROJECT, stdout=logf, stderr=subprocess.STDOUT)
        try:
            if not wait_for_window():
                log("BATCH", index, "NO_WINDOW")
                return []
            time.sleep(8)
            video = os.path.join(work, "rec_%02d.webm" % index)
            record(video, RECORD_SECONDS)
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=15)
            except subprocess.TimeoutExpired:
                proc.kill()

    frames_dir = os.path.join(work, "frames_%02d" % index)
    extract(frames_dir, video)

    cell_w, cell_h = WINDOW_W // COLS, WINDOW_H // ROWS
    made = []
    for i, clip in enumerate(clips):
        col, row = i % COLS, i // COLS
        # entities are laid out from the top row down; the camera keeps the grid
        # centred, so cell (col,row) maps straight onto the window grid
        cell = (WINDOW_X + col * cell_w, WINDOW_Y + row * cell_h, cell_w, cell_h)
        mp4, n = cut_and_encode(frames_dir, clip["name"], out_dir, cell)
        made.append((clip["name"], n, mp4))
        log("CLIP", clip["name"], "frames", n, mp4)
    shutil.rmtree(frames_dir, ignore_errors=True)
    return made


def main():
    spec = json.load(open(sys.argv[1]))
    out_dir = sys.argv[2]
    first = int(sys.argv[3]) if len(sys.argv) > 3 else 0
    last = int(sys.argv[4]) if len(sys.argv) > 4 else 10 ** 6
    os.makedirs(out_dir, exist_ok=True)
    work = os.path.join(out_dir, "_work")
    os.makedirs(work, exist_ok=True)

    clips = spec["clips"]
    per = COLS * ROWS
    batches = [clips[i:i + per] for i in range(0, len(clips), per)]
    log("BATCHES", len(batches), "CLIPS", len(clips))

    summary = []
    for index, batch in enumerate(batches):
        if index < first or index > last:
            continue
        log("BATCH_START", index, [c["name"] for c in batch])
        summary.extend(run_batch(index, batch, spec["actor"], out_dir, work))
        log("BATCH_DONE", index)

    json.dump(summary, open(os.path.join(out_dir, "render_summary.json"), "w"), indent=1)
    log("ALL_DONE", len(summary))


if __name__ == "__main__":
    main()
