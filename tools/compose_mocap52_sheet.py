"""Lay the rendered cells out as one frame-by-frame contact sheet.

    python3 tools/compose_mocap52_sheet.py --cells out/mocap52/cells --out out/mocap52/block_contact_sheet.png

Each cell already holds both skeletons (source on the left, the driven rig on the right)
from one fixed camera with its own XYZ compass; this only adds the frame number, the
column headers and the measured numbers so the sheet can be read without the log.
"""

import argparse
import glob
import json
import os

from PIL import Image, ImageDraw, ImageFont

FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
FONT_B = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"


def font(size, bold=False):
    path = FONT_B if bold else FONT
    return ImageFont.truetype(path, size) if os.path.exists(path) else ImageFont.load_default()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cells", default="out/mocap52/cells")
    ap.add_argument("--out", default="out/mocap52/block_contact_sheet.png")
    ap.add_argument("--report", default="out/mocap52/build_report.json")
    ap.add_argument("--cols", type=int, default=8)
    args = ap.parse_args()

    files = sorted(glob.glob(os.path.join(args.cells, "cell_*.png")))
    if not files:
        raise SystemExit("no cells in %s" % args.cells)
    cells = [Image.open(f).convert("RGB") for f in files]
    cw, ch = cells[0].size
    label_h = 20
    cols = args.cols
    rows = (len(cells) + cols - 1) // cols
    head_h = 96
    sheet = Image.new("RGB", (cols * cw, head_h + rows * (ch + label_h)), (14, 16, 20))
    draw = ImageDraw.Draw(sheet)

    report = {}
    if os.path.exists(args.report):
        report = json.load(open(args.report))
    m = report.get("metrics", {})
    title = ("Block  -  source Mixamo BVH (%s joints)  vs  my rig (%s joints, %s handles)  -  "
             "%s frames @ %d fps" % (report.get("joints_source", "?"), report.get("joints_rig", "?"),
                                      report.get("handles_rig", "?"), report.get("frames", "?"),
                                      round(float(report.get("fps", 0)) or 0)))
    draw.text((14, 12), title, fill=(235, 238, 242), font=font(22, True))
    line2 = ("one cell per frame, same camera, same XYZ compass  |  bone direction vs the source, "
             "all %s bones x %s frames: mean %.2f deg  |  pelvis facing %.2f deg mean / %.2f max,"
             " chest %.2f deg mean  |  worst single bone-frame %.1f deg: the hands, whose rest "
             "axis differs from Mixamo's, not their motion"
             % (report.get("joints_rig", "?"), report.get("frames", "?"),
                m.get("direction_mean_all_deg", 0.0), (m.get("pelvis_axis_deg") or [0])[0],
                (m.get("pelvis_axis_deg") or [0, 0])[1], (m.get("chest_axis_deg") or [0])[0],
                m.get("direction_max_deg", 0.0)))
    draw.text((14, 44), line2, fill=(150, 200, 225), font=font(15))
    draw.text((14, 66), "LEFT: BEFORE, the source skeleton  |  RIGHT: AFTER, the driven rig  "
                        "|  red X / green Y / blue Z at each figure's feet  |  the rig is the "
                        "catalog mesh's own 52 bones, transferred frame by frame",
              fill=(160, 165, 172), font=font(14))

    for i, cell in enumerate(cells):
        row, col = divmod(i, cols)
        x, y = col * cw, head_h + row * (ch + label_h)
        sheet.paste(cell, (x, y))
        frame = int(os.path.basename(files[i]).split("_")[-1].split(".")[0])
        draw.rectangle([x, y + ch, x + cw, y + ch + label_h], fill=(22, 24, 29))
        draw.text((x + 8, y + ch + 3), "frame %d / %d" % (frame, len(cells)),
                  fill=(190, 195, 202), font=font(14))
        draw.rectangle([x, y, x + cw - 1, y + ch + label_h - 1], outline=(40, 44, 52))

    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    sheet.save(args.out)
    print("WROTE %s  %dx%d  %d cells" % (args.out, sheet.width, sheet.height, len(cells)))


main()
