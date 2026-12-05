"""Frame-accurate privacy bounding boxes at 5 fps over source-clock windows (`pipeline/tools/ocr_boxes.py`).

Finds exact bounding boxes of emails, API keys/secrets, and any custom regexes configured in
`editor_config.json` (`privacy_patterns.custom_regexes`), then feed the output JSON into `privacy_tracks.py`.

Usage:
  uv run --project pipeline --with pyobjc-framework-Vision --with pyobjc-framework-Quartz python pipeline/tools/ocr_boxes.py <screen_cfr.mp4> <out.json> <src_a:src_b> [...]
"""
from __future__ import annotations

import glob
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from vcut import ocr  # noqa: E402
from vcut.common import load_editor_config  # noqa: E402

vid, out = sys.argv[1], sys.argv[2]
priv = load_editor_config().get("privacy_patterns") or {}

patterns: list[tuple[str, re.Pattern]] = []
if priv.get("emails", True):
    patterns.append(("email", re.compile(r"[\w.*+-]+@[\w-]+\.[\w.]+", re.I)))
if priv.get("api_keys", True):
    patterns.append(("secret", re.compile(r"\bsk-[A-Za-z0-9_-]{8,}|\bghp_[A-Za-z0-9]{8,}|\bAIza[0-9A-Za-z_-]{12,}", re.I)))
for idx, custom in enumerate(priv.get("custom_regexes") or []):
    if custom:
        patterns.append((f"custom_{idx}", re.compile(custom, re.I)))

res = []
for win in sys.argv[3:]:
    a, b = map(float, win.split(":"))
    d = tempfile.mkdtemp()
    subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{a}", "-t", f"{b - a}", "-i", vid,
                    "-vf", "fps=5,scale=1800:-1", f"{d}/f%05d.png"], check=True)
    for k, png in enumerate(sorted(glob.glob(f"{d}/*.png"))):
        t = round(a + k / 5, 2)
        for m in ocr.read_matches(png, patterns):
            res.append({"t": t, **m})
        os.remove(png)
    os.rmdir(d)

Path(out).write_text(json.dumps(res, indent=2) + "\n")
print(f"{len(res)} hits -> {out}")
