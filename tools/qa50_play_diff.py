"""Re-measure rev 2's play-mode captures: consecutive mean |diff| and px changed > 8."""

import glob
import numpy as np
from PIL import Image

CONV = "L"


def load(p):
    return np.asarray(Image.open(p).convert(CONV), dtype=np.float64)


def diff(a, b):
    d = np.abs(a - b)
    return float(d.mean()), int((d > 8).sum())


def series(pattern, label):
    paths = sorted(glob.glob(pattern))
    print(f"\n== {label} ({len(paths)} frames) ==")
    imgs = [load(p) for p in paths]
    print("   shape", imgs[0].shape)
    for i in range(len(imgs) - 1):
        m, px = diff(imgs[i], imgs[i + 1])
        print("   %s -> %s  mean|diff| %.4f   px>8 %d"
              % (paths[i].split("/")[-1], paths[i + 1].split("/")[-1], m, px))
    return paths


series("/home/zero/Public/Project_mocap-killer/media/o3de_fused52/play_oneshot/s*.png", "play_oneshot")
series("/home/zero/Public/Project_mocap-killer/media/o3de_fused52/play_import/s*.png", "play_import")
