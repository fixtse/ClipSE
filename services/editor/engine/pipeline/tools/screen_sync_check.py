"""Verify VFR screen sync across the entire cut (`pipeline/tools/screen_sync_check.py`).

Every `step_s` seconds (default 4 s), compares `out/screen_cut.mp4` against the true source frame that was
showing at that instant in the original screen recording (via packet `pts_time`).

Usage:
  uv run --project pipeline python pipeline/tools/screen_sync_check.py projects/<name> [step_s=4]
"""
from __future__ import annotations

import bisect
import json
import subprocess
import sys
from pathlib import Path

import numpy as np

pdir = Path(sys.argv[1])
step = float(sys.argv[2]) if len(sys.argv) > 2 else 4.0
probe = json.loads((pdir / "work/probe.json").read_text())
e = json.loads((pdir / "out/edl.json").read_text())
src = str(next(pdir.glob("inputs/screen.*")))
seek = probe["seek"]["screen"]

out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v", "-show_entries", "packet=pts_time", "-of", "csv=p=0", src],
                     capture_output=True, text=True).stdout
pts = sorted(float(x.split(",")[0]) for x in out.split() if x.split(",")[0].replace(".", "", 1).isdigit())
W, H = 320, 192


def grab(path: str, t: float):
    r = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{max(t, 0):.4f}", "-i", path, "-frames:v", "1",
                        "-vf", f"scale={W}:{H},format=gray", "-f", "rawvideo", "-"], capture_output=True).stdout
    return np.frombuffer(r, np.uint8).astype(np.int16) if len(r) == W * H else None


cut = str(pdir / "out/screen_cut.mp4")
bad = []
n = 0
for s in e["segments"]:
    if s.get("rate", 1) != 1:
        continue
    k = 0.0
    L = s["src_end_s"] - s["src_start_s"]
    while k < L:
        t_src = s["src_start_s"] + k + seek
        if pts and 0.5 < t_src < pts[-1]:
            i = bisect.bisect_right(pts, t_src) - 1
            a = grab(src, pts[i] - 0.001)
            b = grab(cut, s["out_start_s"] + k)
            if a is not None and b is not None:
                n += 1
                d = float(np.abs(a - b).mean())
                if d > 6:
                    bad.append((s["out_start_s"] + k, t_src, d))
        k += step

print(f"{n} moments compared, {len(bad)} off")
last = -99.0
for o, t, d in bad:
    if o - last > 12:
        print(f"  cut {int(o // 60)}:{o % 60:04.1f}  recording {t:7.1f}s  diff {d:.0f}")
    last = o
sys.exit(1 if bad else 0)
