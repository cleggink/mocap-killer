#!/usr/bin/env bash
# Capture a pending GPU devcoredump before it is lost.
#
# amdgpu writes the dump into RAM and exposes it through the devcoredump class;
# reading the data file is what consumes it and the kernel drops an unread dump
# after a timeout. The file is mode 0400 root, which is why the non-root watcher
# could not read the five dumps the driver produced during the 11:17 run.
#
# Wired to udev: /etc/udev/rules.d/99-mocap-devcoredump.rules
# Runs as root, copies every pending dump to the repo, then leaves the file
# readable so the analysis can happen after the reboot.
set -u

dest=/home/zero/Public/Project_mocap-killer/_rgbmocap/_calib/devcoredump
mkdir -p "$dest" 2>/dev/null || exit 0
stamp=$(date +%Y%m%d-%H%M%S)
copied=0

for data in /sys/class/devcoredump/devcd*/data \
            /sys/class/drm/card*/device/devcoredump/data; do
    [ -r "$data" ] || continue
    tag=$(printf '%s' "$data" | tr '/' '_')
    out="$dest/devcoredump-${stamp}${tag}.bin"
    if cat "$data" > "$out" 2>/dev/null && [ -s "$out" ]; then
        chown zero:zero "$out" 2>/dev/null
        chmod 0644 "$out" 2>/dev/null
        copied=$((copied + 1))
        printf '%s captured %s bytes to %s\n' "$stamp" "$(stat -c %s "$out")" "$out" >> "$dest/capture.log"
    else
        rm -f "$out" 2>/dev/null
    fi
done

sync
[ "$copied" -gt 0 ] && exit 0
exit 0
