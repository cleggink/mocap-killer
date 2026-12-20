"""Compose the foot-contact figure: side views with the floor line, a readings block, the trace."""

import json
import os
import textwrap

import numpy as np
from PIL import Image, ImageDraw, ImageFont

SRC = "/tmp/qa49"
DATA = "/home/zero/Public/Project_mocap-killer/media/o3de_fused52/qa46_acceptance.json"
OUT = "/home/zero/Public/Project_mocap-killer/media/o3de_fused52/qa49_foot_contact.png"
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
FONTB = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
WHITE, GREY, RED, AMBER, GREEN = (255, 255, 255), (190, 196, 204), (255, 74, 74), (255, 190, 60), (120, 220, 140)


def font(size, bold=False):
    try:
        return ImageFont.truetype(FONTB if bold else FONT, size)
    except Exception:
        return ImageFont.load_default()


def panel(name, height):
    raw = Image.open(os.path.join(SRC, name + ".png")).convert("RGB")
    k = height / raw.height
    img = raw.resize((int(raw.width * k), height), Image.LANCZOS)
    d = np.load(os.path.join(SRC, name + ".npz"))
    dr = ImageDraw.Draw(img)
    y = d["px_ground"][1] * k
    x = d["px_low"][0] * k
    lw = max(2, int(img.width / 380))
    dash = max(8, int(img.width / 55))
    xx = 0
    while xx < img.width:
        dr.line([(xx, y), (min(xx + dash, img.width), y)], fill=(70, 200, 255), width=lw)
        xx += dash * 2
    dr.line([(x, y), (x, d["px_low"][1] * k)], fill=RED, width=lw)
    for yy in (y, d["px_low"][1] * k):
        dr.line([(x - 8, yy), (x + 8, yy)], fill=RED, width=lw)
    dr.ellipse([x - 5, d["px_low"][1] * k - 5, x + 5, d["px_low"][1] * k + 5], fill=RED)
    dr.text((x + 14, (y + d["px_low"][1] * k) / 2 - 13), "%.1f mm" % (d["lowest_m"] * 1000),
            font=font(26, True), fill=RED)
    return img, float(d["lowest_m"]) * 1000.0


data = json.load(open(DATA))["row3_lowest_per_frame"]
frames = sorted(int(k) for k in data)
vals = [data[str(f)] * 1000.0 for f in frames]

PAD, HEAD, COL = 30, 170, 26
full, v651 = panel("full651", 900)
f641, v641 = panel("foot641", 620)
f651, v651b = panel("foot651", 620)
f661, v661 = panel("foot661", 620)

row2_w = f641.width + COL + f651.width + COL + f661.width
BLOCK_W = 900
W = max(row2_w, full.width + COL + BLOCK_W) + PAD * 2 + 150
chart_h = 470
H = HEAD + 900 + 76 + 620 + 96 + chart_h + 130
canvas = Image.new("RGB", (W, H), (16, 17, 20))
dr = ImageDraw.Draw(canvas)

dr.text((PAD, 24), "Foot contact — fused52, measured on the delivered GLB", font=font(34, True), fill=WHITE)
dr.text((PAD, 70), "Dashed cyan line = z 0, the floor. Red bracket = measured distance from the lowest mesh "
                   "vertex to it.", font=font(20), fill=GREY)
dr.text((PAD, 98), "Row 3 of the rig's acceptance list scores |lowest vertex| ≤ 30 mm. Five of 110 sampled "
                   "frames fail it; f651 is the worst at 61.5 mm.",
        font=font(20), fill=GREY)
dr.text((PAD, 126), "The rest of the clip is grounded: −18.3 mm … +29.9 mm. Nothing drives through the floor.",
        font=font(20), fill=(255, 170, 120))

canvas.paste(full, (PAD, HEAD))
dr.text((PAD, HEAD + 900 + 8), "f651 · side view — both feet clear, the whole body rides 6.15 cm high",
        font=font(21, True), fill=WHITE)

bx = PAD + full.width + COL
dr.text((bx, HEAD), "Readings", font=font(26, True), fill=WHITE)
lines = [
    ("worst frame", "f651 (21.70 s) — 61.5 mm", RED),
    ("frames over 30 mm", "5 of 110 sampled", WHITE),
    ("", "f161 30.7 · f651 61.5 · f781 33.1 · f831 37.9 · f891 39.8 mm", GREY),
    ("range over the clip", "−18.3 mm … +61.5 mm", WHITE),
    ("frames below zero", "0 — nothing penetrates the floor", GREEN),
    ("frame step in this chart", "every 10th frame, plus f1083", GREY),
    ("", "", GREY),
    ("related, not shown", "toe slide while in contact: 6.71 mm/frame mean (L),", GREY),
    ("", "5.38 (R); p95 29.98 / 23.45; max 142.93 / 74.21", GREY),
    ("", "feet in contact 71.6 % (L) / 68.5 % (R) of frames", GREY),
]
yy = HEAD + 46
for lab, txt, col in lines:
    if lab:
        dr.text((bx, yy), lab.upper(), font=font(15, True), fill=(130, 136, 146))
        yy += 22
    for seg in textwrap.wrap(txt, 74) if txt else [""]:
        dr.text((bx, yy), seg, font=font(20), fill=col)
        yy += 27
    yy += 12

y2 = HEAD + 900 + 76
x = PAD
for img, lab, col in ((f641, "f641 — 27.1 mm (inside the threshold)", GREEN),
                      (f651, "f651 — 61.5 mm (worst)", RED),
                      (f661, "f661 — 25.3 mm", GREEN)):
    canvas.paste(img, (x, y2))
    dr.text((x, y2 + 620 + 10), lab, font=font(21, True), fill=col)
    x += img.width + COL

y3 = y2 + 620 + 96
x0, x1 = PAD + 80, W - PAD - 150
y0, y1 = y3, y3 + chart_h - 110
dr.rectangle([x0, y0, x1, y1], outline=(60, 64, 72), width=2)
vmin, vmax = -25.0, 70.0
py = lambda v: y1 - (v - vmin) / (vmax - vmin) * (y1 - y0)
px = lambda f: x0 + (f - min(frames)) / (max(frames) - min(frames)) * (x1 - x0)

for v, col, lab in ((0.0, (150, 158, 168), "0 (floor)"), (30.0, AMBER, "+30 mm threshold"),
                    (-30.0, AMBER, "−30 mm")):
    yy = py(v)
    xx = x0
    while xx < x1:
        dr.line([(xx, yy), (min(xx + 14, x1), yy)], fill=col, width=2)
        xx += 28
    dr.text((x1 + 10, yy - 11), lab, font=font(17), fill=col)
dr.line([(px(f), py(v)) for f, v in zip(frames, vals)], fill=(120, 190, 255), width=3)
for f, v in zip(frames, vals):
    if abs(v) > 30.0:
        dr.ellipse([px(f) - 6, py(v) - 6, px(f) + 6, py(v) + 6], fill=RED)
        dr.text((px(f) - 14, py(v) - 34), "%d\n%.1f" % (f, v), font=font(15, True), fill=RED, spacing=2)
dr.text((x0, y0 - 32), "lowest mesh vertex per sampled frame, mm above the floor — 110 samples over 1,083 frames",
        font=font(20, True), fill=WHITE)
dr.text((x0, y1 + 22), "frame 1", font=font(15), fill=GREY)
dr.text((x1 - 90, y1 + 22), "frame 1083", font=font(15), fill=GREY)

dr.text((PAD, H - 40), "Rendered from out/mocap52/fused52/cam2_cam3_fused_52.glb in Blender 5.3 "
                       "(Workbench, object colours) · tools/qa49_render.py + qa49_compose.py",
        font=font(16), fill=(110, 116, 124))
os.makedirs(os.path.dirname(OUT), exist_ok=True)
canvas.save(OUT)
print("SAVED", OUT, canvas.size)
