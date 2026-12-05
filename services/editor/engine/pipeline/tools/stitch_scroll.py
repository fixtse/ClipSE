"""Stitch a scrolling document/webpage in a screen recording into one clean tall PNG (`stitch_scroll.py`).

Template-matches consecutive frame offsets and median-merges overlaps (removing the cursor).

Usage:
  uv run --no-project --with "opencv-python-headless<4.12" --with numpy python pipeline/tools/stitch_scroll.py <video> <from_s> <to_s> <out.png> <x0> <x1> <y0> <y1>
"""
from __future__ import annotations

import subprocess
import sys

import cv2
import numpy as np

src, a, b, out = sys.argv[1], float(sys.argv[2]), float(sys.argv[3]), sys.argv[4]
X0, X1, Y0, Y1 = [int(v) for v in sys.argv[5:9]]
W, H = X1 - X0, Y1 - Y0
raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(a), "-t", str(b - a), "-i", src,
                      "-vf", f"fps=15,crop={W}:{H}:{X0}:{Y0}", "-f", "rawvideo", "-pix_fmt", "bgr24", "-"],
                     capture_output=True, check=True).stdout
fr = np.frombuffer(raw, np.uint8).reshape(-1, H, W, 3)
g = [cv2.cvtColor(f, cv2.COLOR_BGR2GRAY).astype(np.float32) for f in fr]
y = [0]
bands = [b0 for b0 in (int(H * 0.65), int(H * 0.15), int(H * 0.4)) if b0 + 160 < H]
for k in range(1, len(fr)):
    best = (-1.0, 0)
    for b0 in bands:
        t = g[k - 1][b0:b0 + 160, 80:W - 80]
        if t.std() < 8:
            continue
        r = cv2.matchTemplate(g[k][:, 80:W - 80], t, cv2.TM_CCOEFF_NORMED)
        _, mx, _, loc = cv2.minMaxLoc(r)
        if mx > best[0]:
            best = (mx, b0 - loc[1])
    y.append(y[-1] + best[1])
y_arr = np.array(y)
y_arr -= y_arr.min()
Ht = int(y_arr.max()) + H
canvas = np.zeros((Ht, W, 3), np.uint8)
for r0 in range(0, Ht, 40):
    r1 = min(Ht, r0 + 40)
    cov = [k for k in range(len(fr)) if y_arr[k] <= r0 and y_arr[k] + H >= r1]
    if not cov:
        continue
    sel = cov[::max(1, len(cov) // 7)][:9]
    canvas[r0:r1] = np.median(np.stack([fr[k][r0 - y_arr[k]:r1 - y_arr[k]] for k in sel]), axis=0).astype(np.uint8)
cv2.imwrite(out, canvas)
print(f"stitched {len(fr)} frames -> {out} ({W}x{Ht})")
