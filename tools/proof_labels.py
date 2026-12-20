#!/usr/bin/env python3
"""Turn rendered takes into a proof set that can be indexed, quoted and compared.

A contact sheet of 163 unlabelled tiles is not evidence: the reader cannot tell
which frame they are looking at, cannot see that the take is a candidate rather
than the delivery, and cannot put a footage frame beside the render. This tool
does the three jobs a QA proof set needs:

    .venv-pose/bin/python tools/proof_labels.py label \\
        --stills out/fresh_mocap_1123/stills \\
        --overlay out/qa_fresh1123/take_overlay.json \\
        --take <take dir> --outdir out/fresh_mocap_1123/proof/labelled

    .venv-pose/bin/python tools/proof_labels.py pair \\
        --video media/dropkick_source.webm --stills out/fresh_mocap_1123/proof/labelled \\
        --frames 108 109 110 111 112 115 --outdir out/fresh_mocap_1123/proof/pairs

    .venv-pose/bin/python tools/proof_labels.py compare \\
        --a out/fresh_mocap_1123/proof/labelled --b out/fresh_mocap_1123/proof/delivered \\
        --frames 109 139 --outdir out/fresh_mocap_1123/proof/inversion

`label` burns the frame number, the source time and the candidate hash into a
bar above and below the still, so no tile can be read without them, and writes
`index.json` with frame -> file -> time in the source. `pair` puts the footage
frame at the same time beside the render, which is the only comparison that
shows fidelity. `compare` puts two takes frame to frame for the inversion window.

Frame numbering follows the grader: the take is 30 fps and frame N is the source
time N/30 s (f108 = 3.600 s), not Blender's 1-based-first-frame convention.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

FPS = 30.0
BAR_TOP = 34
BAR_BOTTOM = 74
INK = (232, 236, 242)
DIM = (150, 160, 175)
WARN = (255, 176, 64)
PANEL = (18, 22, 30)

FONT_DIR = Path("/usr/share/fonts/truetype/dejavu")


def font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    name = "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf"
    path = FONT_DIR / name
    if path.is_file():
        return ImageFont.truetype(str(path), size)
    return ImageFont.load_default()


def source_time(frame: int) -> float:
    return frame / FPS


def short_hash(digest: str) -> str:
    return digest[:7] + "\u2026"


def take_sha(take: Path | str | None) -> str:
    """Hash the BVH: the take's file, or the BVH named inside a take directory."""
    if not take:
        return ""
    path = Path(take)
    if path.is_dir():
        path = path / "motion.bvh"
    if not path.is_file():
        return ""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def overlay_rows(path: Path | str | None) -> dict:
    if not path:
        return {}
    path = Path(path)
    if not path.is_file():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    return {int(row["frame"]): row for row in data.get("rows", [])}


def tags_for(frame: int, strike_peak: int = 115) -> list[str]:
    """Source-phase labels are shared by both takes; a knee peak is not.

    The left knee peaks at 165.50 deg at f51 on the candidate and 165.17 at f51 on the
    delivered take, so the strike-window peak differs per skeleton: f115 (144.03) for
    the candidate, f118 (132.04) for the delivered take. The frame is therefore an
    input, not a constant - passing the wrong one tags a take with another take's knee.
    """
    tags = []
    if 108 <= frame <= 112:
        tags.append("contact/apex")
    if frame == strike_peak:
        tags.append("strike knee peak")
    if frame >= 133:
        tags.append("solver floor pose (D14)")
    if frame in (118, 122):
        tags.append("ground contact")
    if frame in (1, 60):
        tags.append("standing")
    if 109 <= frame <= 139:
        # The delivered take's window, not this take's: on a candidate still the
        # bare name would read as if the candidate inverted here.
        tags.append("delivered inversion window")
    return tags


def label_one(image: Image.Image, frame: int, digest: str, row: dict,
              grade: str, noun: str = "candidate", strike_peak: int = 115) -> Image.Image:
    width, height = image.size
    canvas = Image.new("RGB", (width, height + BAR_TOP + BAR_BOTTOM), PANEL)
    canvas.paste(image, (0, BAR_TOP))
    draw = ImageDraw.Draw(canvas)

    draw.text((10, 8), "f%03d" % frame, font=font(17, bold=True), fill=INK)
    draw.text((62, 11), "t=%.3f s" % source_time(frame), font=font(13), fill=INK)
    side = "SOURCE t=%.3f s" % source_time(frame)
    draw.text((width - 10 - draw.textlength(side, font=font(12)), 12), side,
              font=font(12), fill=DIM)

    top = height + BAR_TOP + 6
    if digest:
        draw.text((10, top), "%s %s \u00b7 %s" % (noun, short_hash(digest), grade),
                  font=font(11, bold=True), fill=WARN)
        draw.text((10, top + 15), "sha256 " + digest, font=font(8), fill=DIM)
    else:
        draw.text((10, top), grade, font=font(11, bold=True), fill=WARN)

    line = ""
    if row:
        low = row.get("low")
        inside = row.get("inside")
        total = row.get("n")
        tilt = row.get("tilt")
        line = "lowest joint %.3f m \u00b7 joints %s/%s in box" % (low, inside, total)
        if tilt is not None:
            line += " \u00b7 tilt %.1f\u00b0" % tilt
    draw.text((10, top + 28), line, font=font(10), fill=INK)

    tags = tags_for(frame, strike_peak)
    if tags:
        draw.text((10, top + 42), " \u00b7 ".join(tags), font=font(10, bold=True), fill=WARN)

    draw.line([(0, BAR_TOP - 1), (width, BAR_TOP - 1)], fill=(60, 68, 82))
    draw.line([(0, height + BAR_TOP), (width, height + BAR_TOP)], fill=(60, 68, 82))
    return canvas


def cmd_label(args) -> int:
    argv = args
    digest = take_sha(argv.take)
    grade = argv.grade
    rows = overlay_rows(argv.overlay)
    outdir = Path(argv.outdir)
    outdir.mkdir(parents=True, exist_ok=True)

    files = sorted((p for p in Path(argv.stills).glob("*.png")
                    if any(ch.isdigit() for ch in p.stem)),
                   key=lambda p: int("".join(ch for ch in p.stem if ch.isdigit())))
    if not files:
        raise SystemExit("no stills in " + str(argv.stills))
    index = {"take": str(argv.take) if argv.take else None, "sha256": digest,
             "grade": grade, "strike_peak_frame": argv.strike_peak_frame,
             "convention": "take is 30 fps; frame N is source time N/30 s (f108 = 3.600 s)",
             "overlay": str(argv.overlay) if argv.overlay else None,
             "frames": []}
    for path in files:
        frame = int("".join(ch for ch in path.stem if ch.isdigit()))
        row = rows.get(frame, {})
        image = Image.open(path).convert("RGB")
        labelled = label_one(image, frame, digest, row, grade, argv.noun, argv.strike_peak_frame)
        target = outdir / ("f%03d.png" % frame)
        labelled.save(target)
        index["frames"].append({
            "frame": frame,
            "file": target.name,
            "t_source_s": round(source_time(frame), 3),
            "tags": tags_for(frame, argv.strike_peak_frame),
            "lowest_joint_m": round(row["low"], 3) if row.get("low") is not None else None,
            # The count is the 22 graded joints inside the box, not hips: the hip
            # row is its own measurement (163/163). Named for what it counts.
            "joints_in_box": "%s/%s" % (row.get("inside"), row.get("n")) if row else None,
            "tilt_deg": round(row["tilt"], 2) if row.get("tilt") is not None else None,
        })
    (outdir / "index.json").write_text(json.dumps(index, indent=2) + "\n", encoding="utf-8")
    print("LABELLED %d stills -> %s" % (len(files), outdir))
    print("INDEX %s" % (outdir / "index.json"))
    return 0


def read_video_frame(video_path: Path, want_time: float):
    import cv2

    capture = cv2.VideoCapture(str(video_path))
    if not capture.isOpened():
        raise SystemExit("cannot open " + str(video_path))
    fps = capture.get(cv2.CAP_PROP_FPS) or 0.0
    if not fps:
        raise SystemExit("no fps in " + str(video_path))
    position = int(round(want_time * fps))
    capture.set(cv2.CAP_PROP_POS_FRAMES, position)
    ok, frame = capture.read()
    capture.release()
    if not ok:
        raise SystemExit("no frame at %.3f s in %s" % (want_time, video_path))
    return frame, fps, position


def cmd_pair(args) -> int:
    import cv2

    outdir = Path(args.outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    made = []
    for frame in args.frames:
        still = Path(args.stills) / ("f%03d.png" % frame)
        if not still.is_file():
            raise SystemExit("missing still " + str(still))
        render = Image.open(still).convert("RGB")
        rgb, fps, position = read_video_frame(Path(args.video), source_time(frame))
        source = Image.fromarray(cv2.cvtColor(rgb, cv2.COLOR_BGR2RGB))
        source = source.resize((render.width, int(render.width * source.height / source.width)),
                               Image.LANCZOS)

        height = render.height
        canvas = Image.new("RGB", (render.width * 2 + 8, height), PANEL)
        offset = 40 + (height - 40 - source.height) // 2
        canvas.paste(source, (0, offset))
        canvas.paste(render, (render.width + 8, 0))
        draw = ImageDraw.Draw(canvas)
        draw.text((8, 8), "FOOTAGE f%03d  t=%.3f s" % (frame, source_time(frame)),
                  font=font(14, bold=True), fill=INK)
        draw.text((8, 26), "source frame %d @ %.0f fps \u00b7 what the solver was given"
                  % (position, fps), font=font(10), fill=DIM)
        draw.line([(0, height - 34), (render.width, height - 34)], fill=(60, 68, 82))
        draw.text((8, height - 26),
                  "left: video \u00b7 right: render of candidate solve (not the delivered take)",
                  font=font(10), fill=WARN)
        target = outdir / ("pair_f%03d.png" % frame)
        canvas.save(target)
        made.append(target.name)
    print("PAIRS %d -> %s" % (len(made), outdir))
    return 0


def cmd_compare(args) -> int:
    def numbered(directory: str) -> dict:
        out = {}
        for path in sorted(Path(directory).glob("*.png")):
            digits = "".join(ch for ch in path.stem if ch.isdigit())
            if digits:
                out[int(digits)] = path
        return out

    first, last = args.frames
    a_index = numbered(args.a)
    b_index = numbered(args.b)
    frames = [f for f in range(first, last + 1) if f in a_index and f in b_index]
    if not frames:
        raise SystemExit("no overlapping frames in %s and %s" % (args.a, args.b))
    outdir = Path(args.outdir)
    outdir.mkdir(parents=True, exist_ok=True)

    scale = 0.5
    tiles = []
    for frame in frames:
        left = Image.open(a_index[frame]).convert("RGB")
        right = Image.open(b_index[frame]).convert("RGB")
        size = (int(left.width * scale), int(left.height * scale))
        left = left.resize(size, Image.LANCZOS)
        right = right.resize(size, Image.LANCZOS)
        tile = Image.new("RGB", (size[0] * 2 + 6, size[1]), PANEL)
        tile.paste(left, (0, 0))
        tile.paste(right, (size[0] + 6, 0))
        tiles.append((frame, tile))

    columns = 2
    rows = (len(tiles) + columns - 1) // columns
    w, h = tiles[0][1].size
    sheet = Image.new("RGB", (w * columns + 12, h * rows + 12), (8, 10, 14))
    for slot, (frame, tile) in enumerate(tiles):
        row, column = divmod(slot, columns)
        sheet.paste(tile, (6 + column * (w + 6), 6 + row * h))
    target = outdir / ("inversion_f%03d_f%03d.png" % (first, last))
    sheet.save(target)
    print("COMPARE %d frames -> %s" % (len(frames), target))
    print("left=%s right=%s" % (Path(args.a).name, Path(args.b).name))
    return 0


def wrap_lines(draw, text: str, fnt, width: int) -> list:
    lines = []
    current = ""
    for word in text.split():
        trial = (current + " " + word).strip()
        if draw.textlength(trial, font=fnt) <= width or not current:
            current = trial
        else:
            lines.append(current)
            current = word
    if current:
        lines.append(current)
    return lines


def cmd_sheet(args) -> int:
    tiles = []
    width = args.width or 0
    for item in args.tile:
        path, _, caption = item.partition("|")
        image = Image.open(path).convert("RGB")
        if args.width:
            ratio = args.width / image.width
            image = image.resize((args.width, int(image.height * ratio)), Image.LANCZOS)
        tiles.append((image, caption))
    if not tiles:
        raise SystemExit("no tiles")
    columns = min(args.columns, len(tiles))
    rows = (len(tiles) + columns - 1) // columns
    w = max(tile.width for tile, _ in tiles)
    title_font = font(14, bold=True)
    caption_font = font(11)
    scratch = ImageDraw.Draw(Image.new("RGB", (10, 10)))
    title_lines = wrap_lines(scratch, args.title, title_font, w * columns) if args.title else []
    wrapped = [wrap_lines(scratch, caption, caption_font, w - 10) for _, caption in tiles]
    caption_h = max(len(lines) for lines in wrapped) * 14 + 10
    tile_h = max(tile.height for tile, _ in tiles) + caption_h
    head = 8 + len(title_lines) * 18
    sheet = Image.new("RGB", (w * columns + 12, tile_h * rows + head + 6), (8, 10, 14))
    draw = ImageDraw.Draw(sheet)
    for index, line in enumerate(title_lines):
        draw.text((10, 8 + index * 18), line, font=title_font, fill=INK)
    for slot, (tile, _) in enumerate(tiles):
        row, column = divmod(slot, columns)
        x = 6 + column * w
        y = head + row * tile_h
        sheet.paste(tile, (x, y))
        for index, line in enumerate(wrapped[slot]):
            draw.text((x + 4, y + tile.height + 6 + index * 14), line,
                      font=caption_font, fill=WARN)
    sheet.save(args.out)
    print("SHEET %d tiles -> %s" % (len(tiles), args.out))
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="command", required=True)

    label = sub.add_parser("label")
    label.add_argument("--stills", required=True)
    label.add_argument("--outdir", required=True)
    label.add_argument("--overlay", default=None)
    label.add_argument("--take", default=None)
    label.add_argument("--grade", default="graded 23 Nov 2026 \u00b7 NOT the delivered take")
    label.add_argument("--strike-peak-frame", type=int, default=115,
                       help="frame of THIS take's strike-window knee peak (candidate 115,\n                       delivered take 118) - never inherited from the other take")
    label.add_argument("--noun", default="candidate",
                       help="what the hashed file is: 'candidate' for the graded solve,\n                       'delivered take' for the failing delivery")
    label.set_defaults(func=cmd_label)

    pair = sub.add_parser("pair")
    pair.add_argument("--video", required=True)
    pair.add_argument("--stills", required=True)
    pair.add_argument("--outdir", required=True)
    pair.add_argument("--frames", type=int, nargs="+", required=True)
    pair.set_defaults(func=cmd_pair)

    compare = sub.add_parser("compare")
    compare.add_argument("--a", required=True)
    compare.add_argument("--b", required=True)
    compare.add_argument("--outdir", required=True)
    compare.add_argument("--frames", type=int, nargs=2, required=True)
    compare.set_defaults(func=cmd_compare)

    sheet = sub.add_parser("sheet")
    sheet.add_argument("--out", required=True)
    sheet.add_argument("--title", default="")
    sheet.add_argument("--tile", action="append", default=[],
                       help="image path, then '|', then the caption")
    sheet.add_argument("--width", type=int, default=0, help="scale each tile to this width")
    sheet.add_argument("--columns", type=int, default=2)
    sheet.set_defaults(func=cmd_sheet)

    args = ap.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
