"""Track horizontal chair drift across long recordings so the face card stays centred (`out/face_track.json`).

Samples 2 fps on `out/proxy/talking_cut.mp4`, median-smooths over 9 s, holds steady until drift exceeds `THR`,
and snaps adjustments onto nearby jump cuts (or eases over 0.8 s).

Usage:
  uv run --no-project --with "opencv-python-headless==4.10.0.84" --with "numpy<2.3" python pipeline/tools/facetrack.py projects/<name>
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import cv2
import numpy as np

pdir = Path(sys.argv[1])
FPS = 2
THR = 0.015
SNAP = 2.0
EASE = 0.8
vid = pdir / "out/proxy/talking_cut.mp4"
if not vid.exists():
    vid = pdir / "out/talking_cut.mp4"
W, H = 640, 360
p = subprocess.Popen(["ffmpeg", "-v", "error", "-i", str(vid), "-vf", f"fps={FPS},scale={W}:{H}",
                      "-f", "rawvideo", "-pix_fmt", "gray", "-"], stdout=subprocess.PIPE)
casc = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
xs = []
while True:
    buf = p.stdout.read(W * H)
    if len(buf) < W * H:
        break
    g = np.frombuffer(buf, np.uint8).reshape(H, W)
    f = casc.detectMultiScale(g, 1.1, 5, minSize=(50, 50))
    if len(f):
        x, y, w, h = max(f, key=lambda r: r[2] * r[3])
        xs.append((x + w / 2) / W)
    else:
        xs.append(np.nan)
xs = np.array(xs)
t = np.arange(len(xs)) / FPS
ok = ~np.isnan(xs)
xs = np.interp(t, t[ok], xs[ok])
k = 9 * FPS
sm = np.array([np.median(xs[max(0, i - k // 2): i + k // 2 + 1]) for i in range(len(xs))])
edl = json.loads((pdir / "out/edl.json").read_text())
joins = np.array([j["out_s"] for j in edl["joins"] if j.get("kind") not in ("head", "tail")])
keys = [{"t": 0.0, "x": round(float(sm[0]), 4)}]
held = sm[0]
i = 0
while i < len(sm):
    if abs(sm[i] - held) > THR:
        new = float(np.median(sm[i: i + 4 * FPS]))
        tc = t[i]
        near = joins[np.abs(joins - tc) < SNAP] if len(joins) else []
        if len(near):
            tj = float(near[np.argmin(np.abs(near - tc))])
            keys += [{"t": round(tj - 0.001, 3), "x": round(float(held), 4)}, {"t": round(tj, 3), "x": round(new, 4)}]
        else:
            keys += [{"t": round(tc - EASE / 2, 3), "x": round(float(held), 4)}, {"t": round(tc + EASE / 2, 3), "x": round(new, 4)}]
        held = new
        i += 4 * FPS
    else:
        i += 1
(pdir / "out/face_track.json").write_text(json.dumps(keys, indent=2) + "\n")
print(f"{len(xs)} samples, x range {xs.min():.3f}-{xs.max():.3f}, {len(keys)} keys -> {pdir / 'out/face_track.json'}")
