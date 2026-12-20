#!/usr/bin/env python3
"""Quality's check that a still set is the footage it claims, plus review sheets.

Two independent things, neither of which reads the exporter's code:

  identity   every still is matched back to the frame of the source clip it says
             it is, by nearest-neighbour SSD on a downscaled grey image, against
             BOTH the take's input.mp4 (30 fps) and the original webm (50 fps, at
             the take's own timebase). A still that is a duplicate, a shifted
             frame or a contact-sheet substitute lands off the diagonal.

  sheets     crops around the tracked box, tiled 4x3 with a frame label, so every
             frame can be looked at with the body large enough to judge.

    tools/qa_still_identity.py --take <take dir> --stills <dir> --vid <webm> \
        --outdir out/qa_1124
"""
from __future__ import annotations

import argparse
import subprocess
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

TW, TH = 320, 180


def decode(path: Path, fps: float | None) -> np.ndarray:
    cmd = ["ffmpeg", "-v", "error", "-i", str(path)]
    if fps:
        cmd += ["-vf", f"fps={fps}"]
    cmd += ["-f", "rawvideo", "-pix_fmt", "gray", "-s", f"{TW}x{TH}", "-"]
    raw = subprocess.run(cmd, capture_output=True, check=True).stdout
    n = len(raw) // (TW * TH)
    return np.frombuffer(raw[: n * TW * TH], dtype=np.uint8).reshape(n, TH, TW).astype(np.float32)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--take", required=True, type=Path)
    ap.add_argument("--stills", required=True, type=Path)
    ap.add_argument("--vid", required=True, type=Path)
    ap.add_argument("--outdir", required=True, type=Path)
    ap.add_argument("--sheets", type=int, default=12)
    a = ap.parse_args()
    a.outdir.mkdir(parents=True, exist_ok=True)

    stills = sorted(a.stills.glob("f*.png"))
    vid = decode(a.take / "input.mp4", 30.0)
    webm = decode(a.vid, 50.0)
    src = np.stack([np.asarray(Image.open(p).convert("L").resize((TW, TH), Image.BILINEAR),
                               dtype=np.float32) for p in stills])
    print(f"stills {len(stills)}  input.mp4 {len(vid)}  webm@50fps {len(webm)}")

    def match(a_mat, b_mat):
        d = ((a_mat[:, None, :, :] - b_mat[None, :, :, :]) ** 2).mean(axis=(2, 3))
        return d.argmin(1), d.min(1), np.sort(d, 1)[:, 1]

    idx_vid, err_vid, second_vid = match(src, vid)
    # take frame i is at t=(i)/30 s in the footage; the webm is 50 fps.
    t = np.arange(len(stills)) / 30.0
    idx_webm, err_webm, _ = match(src, webm)
    expect = np.round(t * 50.0).astype(int)

    diag_vid = int((idx_vid == np.arange(len(stills))).sum())
    off = np.where(idx_vid != np.arange(len(stills)))[0]
    webm_err = np.abs(idx_webm - expect)
    print(f"input.mp4 diagonal {diag_vid}/{len(stills)}; off-diagonal frames "
          + (", ".join(f"f{i + 1}->{idx_vid[i] + 1}" for i in off[:20]) if len(off) else "none"))
    print(f"webm nearest-frame offset from t*50: median {np.median(webm_err):.1f}, "
          f"max {webm_err.max():.0f}, within 1: {int((webm_err <= 1).sum())}/{len(stills)}")

    # ---- review sheets -------------------------------------------------
    rows_meta = np.asarray([[float(v) for v in r] for r in []]) if False else None
    import json
    meta = {r["frame"]: r for r in json.loads((a.stills / "index.json").read_text())["rows"]}
    n = len(stills)
    per = max(1, a.sheets)
    cols, tile = 4, 380
    labels = []
    for s0 in range(0, n, per):
        chunk = stills[s0:s0 + per]
        rows_n = (len(chunk) + cols - 1) // cols
        sheet = Image.new("RGB", (cols * tile, rows_n * (tile + 26)), (28, 28, 30))
        dr = ImageDraw.Draw(sheet)
        for k, p in enumerate(chunk):
            im = Image.open(p).convert("RGB")
            x0, y0, x1, y1 = meta[k + s0 + 1]["box"]
            cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
            side = max(x1 - x0, y1 - y0) * 2.05
            side = min(max(side, 260), 720)
            bx0, by0 = int(max(0, cx - side / 2)), int(max(0, cy - side / 2))
            bx1, by1 = int(min(im.width, cx + side / 2)), int(min(im.height, cy + side / 2))
            crop = im.crop((bx0, by0, bx1, by1))
            crop.thumbnail((tile, tile), Image.LANCZOS)
            r, c = divmod(k, cols)
            px, py = c * tile, r * (tile + 26)
            sheet.paste(crop, (px + (tile - crop.width) // 2, py + 20))
            f = k + s0 + 1
            dr.text((px + 4, py + 4), f"f{f:03d}  in {meta[f]['inside']}/22  tilt {meta[f]['tilt']:.0f}"
                                      f"  low {meta[f]['low']:.3f}", fill=(255, 255, 255))
        out = a.outdir / f"sheet_{s0 // per + 1:02d}_f{s0 + 1:03d}-f{min(n, s0 + len(chunk)):03d}.png"
        sheet.save(out)
        labels.append(str(out))
    print("\n".join(labels))
    (a.outdir / "identity.json").write_text(json.dumps({
        "stills": len(stills),
        "input_mp4": {"frames": len(vid), "diagonal": diag_vid,
                      "off_diagonal": {f"f{i + 1}": int(idx_vid[i] + 1) for i in off},
                      "mean_ssd": round(float(err_vid.mean()), 2),
                      "margin_to_second_best": round(float((second_vid - err_vid).mean()), 2)},
        "webm_50fps": {"frames": len(webm),
                       "nearest_offset_median": float(np.median(webm_err)),
                       "nearest_offset_max": int(webm_err.max()),
                       "within_one_frame": int((webm_err <= 1).sum())},
        "sheets": labels,
    }, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
