"""Re-measure the delivered play-mode series (PNG) frame by frame.

    python3 /tmp/qa46_png.py DIR

Prints consecutive mean |diff| and count of pixels changing by >8 in 0-255 grey, the two
numbers the plan quotes, plus the background fraction, so a background-only capture shows up
even when the diff looks non-zero.
"""

import os
import sys

import numpy as np
from PIL import Image

d = sys.argv[1] if len(sys.argv) > 1 else "media/o3de_fused52/play_saved"
files = sorted(f for f in os.listdir(d) if f.endswith(".png"))
imgs = []
for f in files:
    im = Image.open(os.path.join(d, f)).convert("L")
    imgs.append((f, np.asarray(im, dtype=np.int16)))
print("n=%d size=%s" % (len(imgs), imgs[0][1].shape))
for (n0, a), (n1, b) in zip(imgs, imgs[1:]):
    diff = np.abs(a - b)
    print("%s->%s mean|diff|=%.3f changed>8=%d  bg%%=%.2f"
          % (n0, n1, diff.mean(), int((diff > 8).sum()),
             100.0 * float((a == 148).sum()) / a.size))
a = imgs[0][1]
print("first frame unique-value histogram top:", np.bincount(a.ravel().astype(np.uint8)).argmax())
