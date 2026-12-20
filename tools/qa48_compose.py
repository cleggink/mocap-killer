"""Compose the deformation figure: grey renders + the measured failing edges drawn on them."""

import json
import os

import numpy as np
from PIL import Image, ImageDraw, ImageFont

SRC = "/tmp/qa48b"
OUT = "/home/zero/Public/Project_mocap-killer/media/o3de_fused52/qa48_deform_figure.png"

FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
FONTB = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"


def font(size, bold=False):
    p = FONTB if bold and os.path.exists(FONTB) else FONT
    try:
        return ImageFont.truetype(p if os.path.exists(p) else FONT, size)
    except Exception:
        return ImageFont.load_default()


AMBER = (255, 190, 60)
RED = (255, 60, 60)
WHITE = (255, 255, 255)
GREY = (200, 205, 210)


def overlay(name, target_h=None, thr_red=2.0, thr_amber=1.9, ring=None):
    # line width is set below from the rendered panel size
    d = np.load(os.path.join(SRC, name + ".npz"))
    px, ratio, edges = d["px"], d["ratio"], d["edges"]
    img = Image.open(os.path.join(SRC, name + ".png")).convert("RGB")
    dr = ImageDraw.Draw(img)
    w = max(3, int(img.width / 260))
    over = np.where(ratio >= thr_amber)[0]
    n_red = int((ratio >= thr_red).sum())
    n_amb = int(len(over) - n_red)
    for i in over:
        r = ratio[i]
        col = RED if r >= thr_red else AMBER
        p0, p1 = px[edges[i, 0]], px[edges[i, 1]]
        dr.line([tuple(p0), tuple(p1)], fill=col, width=w + (2 if r >= thr_red else 0))
    info = dict(n_red=n_red, n_amber=n_amb)
    if ring is not None:
        i = int(ring)
        p0, p1 = px[edges[i, 0]], px[edges[i, 1]]
        c = ((p0[0] + p1[0]) / 2, (p0[1] + p1[1]) / 2)
        rad = max(img.width, img.height) * 0.055
        for k, (rr, col) in enumerate([(rad, WHITE), (rad * 0.92, (30, 30, 30))]):
            dr.ellipse([c[0] - rr, c[1] - rr, c[0] + rr, c[1] + rr], outline=col, width=max(2, int(rad / 9)))
        info["ring"] = c
    if target_h:
        img = img.resize((int(img.width * target_h / img.height), target_h), Image.LANCZOS)
    return img, info


ratio221 = np.load(os.path.join(SRC, "chest.npz"))["ratio"]
worst221 = int(np.argmax(ratio221))
ratio971 = np.load(os.path.join(SRC, "elbow.npz"))["ratio"]
worst971 = int(np.argmax(ratio971))

front, f_info = overlay("front_full", 900, ring=worst221)
back, b_info = overlay("back_full", 900, ring=worst221)
chest, c_info = overlay("chest", 760, ring=worst221)
elbow, e_info = overlay("elbow", 760, ring=worst971)

PAD = 28
HEAD = 180
COL = 40
row1_h = 900
width = PAD * 2 + front.width + COL + back.width
top_h = HEAD + row1_h + 96
row2_h = 760
width2 = PAD * 2 + chest.width + COL + elbow.width
W = max(width, width2)
H = top_h + 40 + 70 + row2_h + 190
canvas = Image.new("RGB", (W, H), (18, 19, 22))
dr = ImageDraw.Draw(canvas)

dr.text((PAD, 26), "Skin deformation — fused52, measured on the delivered GLB", font=font(34, True), fill=WHITE)
dr.text((PAD, 72), "Each segment is a real mesh edge, drawn where its measured length exceeds the 2.0× gate:",
        font=font(20), fill=GREY)
dr.text((PAD, 100), "red ≥ 2.0×, amber 1.9–2.0×, on edges whose rest length is ≥ 10 mm.  White ring = the worst edge.",
        font=font(20), fill=GREY)
dr.text((PAD, 128), "Frame 221 of 1083 (7.37 s): three edges over the gate, worst 10.58 mm → 24.04 mm. "
                    "No tearing, no hole.",
        font=font(20), fill=(255, 170, 120))

x = PAD
canvas.paste(front, (x, HEAD))
dr.text((x, HEAD + row1_h + 10), "f221 · front  (red %d, amber %d)" % (f_info["n_red"], f_info["n_amber"]),
        font=font(22, True), fill=WHITE)
x += front.width + COL
canvas.paste(back, (x, HEAD))
dr.text((PAD, HEAD + row1_h + 46), "The three red segments are the upper chest (2.272× and 2.25×, both endpoints on "
        "DEF-spine.003) and the right elbow (2.03×) — no hole, no tear, just 13 mm of stretch on a 10.6 mm edge.",
        font=font(19), fill=GREY)

y2 = top_h + 40 + 70
x = PAD
canvas.paste(chest, (x, y2))
dr.text((x, y2 + row2_h + 12), "chest close-up, f221 — worst edge 2.272×", font=font(24, True), fill=WHITE)
dr.text((x, y2 + row2_h + 46), "10.58 mm → 24.04 mm (+13.46 mm), both endpoints on DEF-spine.003",
        font=font(19), fill=GREY)
x += chest.width + COL
canvas.paste(elbow, (x, y2))
dr.text((x, y2 + row2_h + 12), "left elbow close-up, f971 — 2.101×", font=font(24, True), fill=WHITE)
dr.text((x, y2 + row2_h + 46), "11.22 mm → 23.58 mm, DEF-upper_arm.L ↔ DEF-forearm.L",
        font=font(19), fill=GREY)

dr.text((PAD, H - 46), "Rendered in Blender 5.3 (Workbench, flat grey) from out/mocap52/fused52/"
                       "cam2_cam3_fused_52.glb · tools/qa48_overlay.py + qa48_compose.py",
        font=font(17), fill=(120, 126, 134))
os.makedirs(os.path.dirname(OUT), exist_ok=True)
canvas.save(OUT)
print("SAVED", OUT, canvas.size)
print("front", f_info, "back", b_info, "chest", c_info, "elbow", e_info)
