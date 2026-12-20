#!/usr/bin/env bash
# Build the side-by-side QA comparison: source footage | retargeted character.
set -euo pipefail
cd "$(dirname "$0")/.."

SRC="media/dropkick_source.webm"
SEQ="media/anim_frames/seq_%04d.png"
OUT="${1:-out/side_by_side.mp4}"
FONT="/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"

ffmpeg -y -v error \
  -i "$SRC" \
  -framerate 50 -i "$SEQ" \
  -filter_complex "\
[0:v]scale=-2:820,pad=iw+16:ih+16:8:8:color=0x0b0d12,drawtext=fontfile=${FONT}:text='SOURCE — dropkick (Wikimedia Commons, CC BY 3.0)':x=14:y=14:fontsize=22:fontcolor=white[left];\
[1:v]scale=-2:820,pad=iw+16:ih+16:8:8:color=0x0b0d12,drawtext=fontfile=${FONT}:text='THANOS — MediaPipe pose retarget (Blender 5.3)':x=14:y=14:fontsize=22:fontcolor=white[right];\
[left][right]hstack=inputs=2:shortest=1" \
  -c:v libx264 -preset medium -crf 20 -pix_fmt yuv420p -movflags +faststart "$OUT"

ffprobe -v error -show_entries format=duration,size:stream=width,height,nb_frames,r_frame_rate \
  -of default=noprint_wrappers=1 "$OUT"
