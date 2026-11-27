"""Independent VRAM guard and amdgpu devcoredump capture for one probe worker.

Runs in its own session so it is not killed with the shell that started the
probe, and fsyncs every line so a hard reset cannot take the record with it.

    python3 tools/sam31_watch.py --pid <worker pid> --log <file>

Two jobs:
  * peak VRAM from sysfs, sampled continuously, with the samples written out;
  * amdgpu's devcoredump. The driver writes it to RAM
    (/sys/class/drm/cardN/device/devcoredump/data) and a hard reset throws it
    away, so it is copied to disk the moment it appears. Reading the file
    consumes it, which is why this copies rather than tails.

The kill is a backstop, not the fix: SIGKILL cannot take effect on a process
parked in an uninterruptible GPU wait, and this process dies with the machine if
the wedge is total. The binding limit stays the 0.625 allocator cap; the kernel
side of that is kernel.hung_task_panic + kdump (docs/sysctl-crash-forensics.conf).
"""
from __future__ import annotations

import argparse
import glob
import os
import signal
import time
from pathlib import Path

GIB = 1024 ** 3


def stamp():
    return time.strftime('%Y-%m-%dT%H:%M:%S')


class Log:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.file = self.path.open('a', encoding='utf-8', buffering=1)

    def __call__(self, message):
        line = f'{stamp()} watch {message}'
        print(line, flush=True)
        self.file.write(line + '\n')
        self.file.flush()
        os.fsync(self.file.fileno())


def cards():
    found = []
    for used in glob.glob('/sys/class/drm/card*/device/mem_info_vram_used'):
        total = Path(used.replace('vram_used', 'vram_total'))
        try:
            found.append((int(Path(used).read_text()), int(total.read_text()),
                          Path(used).parent / 'devcoredump' / 'data'))
        except (OSError, ValueError):
            continue
    return found


def alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--pid', type=int, required=True)
    parser.add_argument('--log', required=True)
    parser.add_argument('--kill-fraction', type=float, default=0.60)
    parser.add_argument('--coredump-dir', default=None)
    parser.add_argument('--interval', type=float, default=0.1)
    args = parser.parse_args()

    log = Log(args.log)
    directory = Path(args.coredump_dir) if args.coredump_dir else Path(args.log).parent / 'devcoredump'
    directory.mkdir(parents=True, exist_ok=True)
    found = cards()
    if not found:
        log('no amdgpu VRAM counters; nothing to watch')
        return 1
    used, total, dump = max(found, key=lambda row: row[1])
    kill_at = int(total * args.kill_fraction)
    log(f'pid {args.pid}: start {used / GIB:.2f} GiB of {total / GIB:.2f} GiB, '
        f'kill at {kill_at / GIB:.2f} GiB ({args.kill_fraction:.0%})')

    peak, last_report, killed, dumps = used, 0.0, False, 0
    denied = False
    while alive(args.pid):
        for _, _, other in found:
            try:
                if not other.is_file():
                    continue
                blob = other.read_bytes()
            except PermissionError:
                # devcoredump/data is root-only. Measured 2026-11-23: the driver
                # wrote five of them mid-run and this watcher quietly skipped
                # every one, which is worse than not capturing at all.
                if not denied:
                    denied = True
                    log('devcoredump is root-only: cannot capture as this user; '
                        'run the probe via sudo or watch it by hand')
                continue
            except OSError:
                continue
            if blob:
                dumps += 1
                target = directory / f'devcoredump-{time.strftime("%Y%m%d-%H%M%S")}.bin'
                target.write_bytes(blob)
                with target.open('rb') as handle:
                    os.fsync(handle.fileno())
                log(f'devcoredump {len(blob)} B captured to {target}')
        try:
            used, total, _ = max(cards(), key=lambda row: row[1])
        except ValueError:
            break
        peak = max(peak, used)
        now = time.monotonic()
        if now - last_report > 2:
            last_report = now
            log(f'vram {used / GIB:.2f} GiB (peak {peak / GIB:.2f})')
        if not killed and used >= kill_at:
            log(f'KILL: {used / GIB:.2f} GiB reached {kill_at / GIB:.2f}; '
                f'pid {args.pid} SIGKILLed as a backstop')
            try:
                os.kill(args.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            killed = True
        time.sleep(args.interval)

    log(f'pid {args.pid} gone; peak {peak / GIB:.2f} GiB, '
        f'{dumps} devcoredump capture(s), killed {killed}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
