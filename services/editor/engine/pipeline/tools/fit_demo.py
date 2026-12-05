"""Time-fit a recorded UI demo clip (`typing -> waiting -> answer`) to match spoken narration (`fit_demo.py`).

Usage:
  python pipeline/tools/fit_demo.py <raw.mp4> <out.mp4> <type0> <send> <answer> <dur_type> <dur_wait> <dur_hold> [crop=0.2,0.8]
"""
from __future__ import annotations

import subprocess
import sys

raw, out = sys.argv[1], sys.argv[2]
t0, ts, ta, dt, dw, dh = map(float, sys.argv[3:9])
c = list(map(float, (sys.argv[9] if len(sys.argv) > 9 else "0.2,0.8").split(",")))
x0, x1 = c[0], c[1]
y0, y1 = (c[2], c[3]) if len(c) == 4 else (0.0, 1.0)
crop = f"crop=trunc(iw*{x1 - x0}/2)*2:trunc(ih*{y1 - y0}/2)*2:trunc(iw*{x0}/2)*2:trunc(ih*{y0}/2)*2"
segs = [(t0, ts, dt), (ts, ta, dw), (ta, ta + dh, dh)]
parts = []
for i, (a, b, d) in enumerate(segs):
    f = (b - a) / d
    parts.append(f"[0:v]trim={a:.3f}:{b:.3f},setpts=(PTS-STARTPTS)/{f:.5f},fps=30,{crop}[s{i}]")
fc = ";".join(parts) + ";" + "".join(f"[s{i}]" for i in range(len(segs))) + f"concat=n={len(segs)}:v=1:a=0,format=yuv420p[v]"
subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", raw, "-filter_complex", fc, "-map", "[v]",
                "-c:v", "libx264", "-crf", "16", "-preset", "medium", "-r", "30", out], check=True)
d = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", out],
                   capture_output=True, text=True).stdout.strip()
print(f"{out}: {d}s (target {dt + dw + dh:.2f}s)")
