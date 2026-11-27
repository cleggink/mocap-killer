"""One-point SAM 3.1 probe: build a clip, plan it, run the real worker, keep the evidence.

Every line is flushed and fsync'd, and the run directory lives in the repo, not
/tmp, because the 2026-11-23 freezes took the previous harness with them.

    python3 tools/sam31_probe.py --frames 6 --label f6_360
    python3 tools/sam31_probe.py --frames 6 --plan-only        # no GPU work

What it does, in order:
  1. encodes exactly N frames of the source at the target size (a session must
     see a clip with exactly N frames; a shorter max_frame_num_to_track raises
     IndexError inside sam3_multiplex_detector) and verifies the count;
  2. writes the project manifest sam31_discovery reads;
  3. prints compute_policy.sam31_plan() for this card, so the refusal path is
     exercised before anything loads;
  4. starts tools/sam31_watch.py in its own session (VRAM guard + amdgpu
     devcoredump capture) against the worker pid;
  5. runs sam31_worker_boot.py through runtime_exmr, the same entry point the
     app uses, sampling device VRAM from sysfs throughout;
  6. writes result.json with the plan, the peak, the worker's own events and
     the exit status.
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

# Keep the `_rgbmocap` symlink in the path: resolving it lands the workspace
# parent one directory too high and the source clip disappears. The manifest
# needs the workspace that owns media/, so try both roots.
HERE = Path(__file__).absolute()
ROOT = HERE.parents[1]
WORKSPACE = ROOT.parent
CALIB = ROOT / '_calib'
GIB = 1024 ** 3
FPS = 30


def source_clip():
    for candidate in (WORKSPACE / 'media' / 'dropkick_source.webm',
                      Path('/home/zero/Public/Project_mocap-killer/media/dropkick_source.webm')):
        if candidate.is_file():
            return candidate
    raise SystemExit('source clip not found; pass --source')


def stamp():
    return time.strftime('%Y-%m-%dT%H:%M:%S')


class Log:
    """Append-only log that survives a hard reset: fsync after every line."""

    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.file = self.path.open('a', encoding='utf-8', buffering=1)

    def __call__(self, message):
        line = f'{stamp()} {message}'
        print(line, flush=True)
        self.file.write(line + '\n')
        self.file.flush()
        os.fsync(self.file.fileno())

    def close(self):
        self.file.close()


def vram():
    """Device-level VRAM in bytes from sysfs, for the largest amdgpu card."""
    best = None
    for used in glob.glob('/sys/class/drm/card*/device/mem_info_vram_used'):
        total = Path(used.replace('vram_used', 'vram_total'))
        try:
            used_bytes, total_bytes = int(Path(used).read_text()), int(total.read_text())
        except (OSError, ValueError):
            continue
        if best is None or total_bytes > best[1]:
            best = (used_bytes, total_bytes)
    if best is None:
        raise SystemExit('no amdgpu VRAM counters under /sys/class/drm')
    return best


def probe_stream(clip):
    result = subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-count_frames',
                             '-show_entries', 'stream=nb_read_frames,width,height,r_frame_rate',
                             '-of', 'json', str(clip)], capture_output=True, text=True)
    if result.returncode:
        raise SystemExit('ffprobe failed: ' + result.stderr.strip()[:300])
    return json.loads(result.stdout)['streams'][0]


def build_project(source, frames, width, height, project, log):
    project.mkdir(parents=True, exist_ok=True)
    clip = project / 'input.mp4'
    if not clip.is_file():
        log(f'encode: {frames} frames {width}x{height} @ {FPS} from {source}')
        encode = subprocess.run(['ffmpeg', '-y', '-v', 'error', '-i', str(source),
                                 '-vf', f'fps={FPS},scale={width}:{height}',
                                 '-frames:v', str(frames), '-c:v', 'libx264', '-crf', '18',
                                 '-pix_fmt', 'yuv420p', str(clip)],
                                capture_output=True, text=True)
        if encode.returncode:
            raise SystemExit('ffmpeg failed: ' + encode.stderr.strip()[:400])
    stream = probe_stream(clip)
    got = int(stream['nb_read_frames'])
    if got != frames:
        raise SystemExit(f'clip has {got} frames, but a session must see exactly {frames}; '
                         f'remove {clip} and retry')
    source_probe = probe_stream(source)
    # `workspace_version: 2` makes project_workspace.root_for() return this
    # folder itself. Without it the publisher follows `workspace_root`, and a
    # relative path out of .linux-spike lands above the repo (measured: it read
    # /home/zero/Public/project.json and failed after the GPU work was done).
    manifest = {
        'version': 1,
        'workspace_version': 2,
        'name': project.name,
        'active_model': 'exmr',
        'models': {},
        'view': {},
        'origins': [],
        'time_offset': 0.0,
        'media': None,
        'source': {'path': str(source), 'width': int(source_probe['width']),
                   'height': int(source_probe['height']), 'fps': 50.0, 'frames': 272},
        'start': 0.0,
        'end': round(frames / FPS, 3),
        'fps': FPS,
        'frames': frames,
        'width': width,
        'height': height,
        'camera': 'static',
        'pipeline': {'model': 'exmr', 'result': 'corrected_initial', 'htd_refine': False,
                     'footmr': False, 'handflow': False},
        'timeline': {'start': 0.0, 'step': 1 / FPS, 'frames': frames},
        'original_times': [i / FPS for i in range(frames)],
        'exmr_options': {'static_camera': True, 'smoothing': 'global'},
    }
    (project / 'project.json').write_text(json.dumps(manifest, indent=2), encoding='utf-8')
    log(f'project: {project} ({got} frames {stream["width"]}x{stream["height"]}, '
        f'{stream["r_frame_rate"]} fps)')
    return manifest


def plan_preview(frames, width, height, log):
    sys.path.insert(0, str(ROOT))
    from mocap.compute_policy import GIB as _GIB, sam31_plan
    used, total = vram()
    plan = sam31_plan(frames, width, height, total - used, total)
    log(f'plan: {frames} frames {width}x{height} -> work {plan["work_width"]}x{plan["work_height"]}, '
        f'est {plan["estimated_bytes"] / _GIB:.2f} GiB, budget {plan["budget_bytes"] / _GIB:.2f} GiB, '
        f'batch {plan["batch"]}, fits {plan["fits"]}'
        + ('' if plan['fits'] else f', limit_frames {plan["limit_frames"]}'))
    return plan


class Sampler(threading.Thread):
    """Peak device VRAM while the worker runs."""

    def __init__(self, interval=0.1):
        super().__init__(daemon=True)
        self.interval, self.peak, self.last, self.running = interval, 0, 0, True

    def run(self):
        while self.running:
            try:
                used, _ = vram()
            except (OSError, SystemExit):
                used = 0
            self.last = used
            self.peak = max(self.peak, used)
            time.sleep(self.interval)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--frames', type=int, default=6)
    parser.add_argument('--width', type=int, default=640)
    parser.add_argument('--height', type=int, default=360)
    parser.add_argument('--label', default=None)
    parser.add_argument('--source', type=Path, default=None)
    parser.add_argument('--prompt', default='person')
    parser.add_argument('--kill-fraction', type=float, default=0.60,
                        help='watchdog SIGKILLs the worker at this share of device VRAM')
    parser.add_argument('--plan-only', action='store_true')
    args = parser.parse_args()

    label = args.label or f'f{args.frames}_{args.width}x{args.height}'
    run = CALIB / label
    log = Log(run / 'probe.log')
    log(f'=== sam31 probe {label} ===')
    log(f'host: {os.uname().sysname} {os.uname().release}; watchdog kill at '
        f'{args.kill_fraction:.0%} of the card')

    project = ROOT / '.linux-spike' / f'sam31_probe_{label}'
    build_project(args.source or source_clip(), args.frames, args.width, args.height, project, log)
    plan = plan_preview(args.frames, args.width, args.height, log)
    if args.plan_only:
        log('plan-only: no worker started')
        log.close()
        return 0
    if not plan['fits']:
        log('refused by the planner; nothing loaded')
        log.close()
        return 2

    runner = ROOT / 'runtime_exmr' / 'bin' / 'python'
    if not runner.is_file():
        log(f'missing interpreter {runner}')
        log.close()
        return 2
    options = json.dumps({'prompt': args.prompt, 'points': [], 'time': 0.0})
    command = [str(runner), '-I', '-X', 'utf8', str(ROOT / 'sam31_worker_boot.py'),
               '--project', str(project), '--sam31-options', options]
    log('worker: ' + ' '.join(command[:2]) + f' sam31_worker_boot.py --project {project.name}')

    sampler = Sampler()
    sampler.start()
    started = time.monotonic()
    child = subprocess.Popen(command, cwd=str(ROOT), stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT, text=True, bufsize=1)
    log(f'worker pid {child.pid}; starting watchdog')
    watchdog = subprocess.Popen([sys.executable, str(ROOT / 'tools' / 'sam31_watch.py'),
                                 '--pid', str(child.pid), '--log', str(run / 'watch.log'),
                                 '--kill-fraction', str(args.kill_fraction),
                                 '--coredump-dir', str(run / 'devcoredump')],
                                start_new_session=True, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL)

    events, failed = [], None
    for line in child.stdout:
        line = line.rstrip('\n')
        if line.startswith('@@MOCAP@@'):
            event = json.loads(line[len('@@MOCAP@@'):])
            events.append(event)
            if event.get('type') == 'failed':
                failed = event.get('message')
                log('event failed: ' + str(failed)[:400])
            elif event.get('type') == 'progress':
                log(f'progress {event.get("current")}/{event.get("total")}: '
                    f'{event.get("message", "")}')
            else:
                log('event ' + event.get('type', '?') + ': '
                    + json.dumps({k: v for k, v in event.items() if k != 'type'})[:300])
        elif line.strip():
            log('worker> ' + line[:500])
    code = child.wait()
    elapsed = time.monotonic() - started
    sampler.running = False
    sampler.join(timeout=2)
    watchdog.terminate()
    log(f'worker exit {code} after {elapsed:.1f}s; peak device VRAM '
        f'{sampler.peak / GIB:.2f} GiB of {vram()[1] / GIB:.2f} GiB')

    people = None
    people_file = project / 'people.json'
    if people_file.is_file():
        try:
            state = json.loads(people_file.read_text(encoding='utf-8'))
            people = [{'id': p.get('id'), 'name': p.get('name'),
                       'observations': p.get('observations'),
                       'first': p.get('first'), 'last': p.get('last')}
                      for p in state.get('people', [])]
        except (OSError, ValueError) as error:
            log(f'people.json unreadable: {error}')
    result = {'label': label, 'frames': args.frames, 'width': args.width,
              'height': args.height, 'exit': code, 'seconds': round(elapsed, 1),
              'peak_device_gib': round(sampler.peak / GIB, 3),
              'card_gib': round(vram()[1] / GIB, 3), 'plan': plan, 'people': people,
              'failure': failed, 'events': events}
    target = run / 'result.json'
    target.write_text(json.dumps(result, indent=2), encoding='utf-8')
    with target.open('rb') as handle:
        os.fsync(handle.fileno())
    log(f'result: {target}; people: {len(people) if people else 0}')
    log.close()
    return code


if __name__ == '__main__':
    raise SystemExit(main())
