#!/usr/bin/env bash
# Launch the RGB MoCap GUI the way this Linux checkout requires.
#
# The app drawer starts programs with a minimal environment and a different working
# directory, so the frozen runtime has to be selected explicitly: `RGB_MOCAP_MANAGED=1`
# tells runtime_registry to use `runtime/` instead of the Windows dev-folder layout,
# which is the only supported launcher here (AGENTS.md section 13).
#
# Extra arguments are passed through to app.py, e.g.
#   tools/launch_mocap.sh --video media/dropkick_source.webm
set -u

here=$(cd -- "$(dirname -- "$0")" && pwd)
project=$(cd -- "$here/.." && pwd)
# The installation is `_rgbmocap/` in this project folder -- a real directory since
# 2026-12-02; before that it lived at /home/zero/Public/rgb-mocap and was symlinked in.
# RGB_MOCAP_HOME still points it at another copy.
app="${RGB_MOCAP_HOME:-$project/_rgbmocap}"
# Session output is a write like any other; keep it in the tmpfs work root the
# app uses, and fall back to the project folder only when this host has no tmpfs.
work="${RGB_MOCAP_TMPFS:-}"
if [ -z "$work" ] && [ -d /dev/shm ] && [ "$(stat -f -c %T -- /dev/shm 2>/dev/null)" = tmpfs ]; then
    work="/dev/shm/rgb-mocap-$(id -u)"
fi
if [ -n "$work" ]; then
    log="${RGB_MOCAP_LAUNCH_LOG:-$work/logs/mocap_gui.log}"
else
    log="${RGB_MOCAP_LAUNCH_LOG:-$project/out/mocap_gui.log}"
fi

if [ ! -x "$app/runtime/bin/python" ]; then
    printf 'RGB MoCap: the frozen runtime is missing at %s\n' "$app/runtime/bin/python" >&2
    exit 1
fi

cd "$app" || exit 1
export RGB_MOCAP_MANAGED=1

# A desktop launch has no terminal, so keep the session output for diagnosis. The GUI
# itself does not depend on this file; nothing is read back from it.
mkdir -p -- "$(dirname -- "$log")"
printf '\n=== %s launch: %s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$*" >>"$log"
exec ./runtime/bin/python -X utf8 app.py "$@" >>"$log" 2>&1
