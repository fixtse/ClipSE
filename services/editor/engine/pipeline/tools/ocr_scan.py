"""Privacy scan over the KEPT screen recording (`pipeline/tools/ocr_scan.py`).

OCRs one frame every `step_s` seconds of the cut (`vcut.ocr`: macOS Vision on Mac, RapidOCR on Windows/Linux),
flagging email addresses, API keys/tokens, password/account-chooser dialogs, verification codes, and any
custom `privacy_patterns.custom_regexes` configured in `editor_config.json`.

Writes `projects/<name>/out/ocr_hits.json` and prints grouped cut-timeline spans.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from vcut import ocr  # noqa: E402
from vcut.common import load_editor_config  # noqa: E402

pdir = Path(sys.argv[1])
STEP = float(sys.argv[2]) if len(sys.argv) > 2 else 3.0
e = json.loads((pdir / "out/edl.json").read_text())

pts = []
for s in e["segments"]:
    k = 0.0
    while k < s["src_end_s"] - s["src_start_s"]:
        pts.append((s["out_start_s"] + k, s["src_start_s"] + k))
        k += STEP

priv = load_editor_config().get("privacy_patterns") or {}
parts = [
    r"choose an account|verification code|\bcode\b.*\d{4}|password|shared with me|my drive",
]
if priv.get("emails", True):
    parts.append(r"[\w.+-]+@[\w-]+\.[\w.]+")
if priv.get("api_keys", True):
    parts.append(r"\bsk-[A-Za-z0-9_-]{8,}|\bghp_[A-Za-z0-9]{8,}|\bAIza[0-9A-Za-z_-]{12,}|\bBearer\s+[A-Za-z0-9._-]{12,}|api[ _-]?key")
for custom in priv.get("custom_regexes") or []:
    if custom:
        parts.append(custom)
pat = re.compile("|".join(f"(?:{p})" for p in parts), re.I)

scr = pdir / "work/screen_cfr.mp4"
if not scr.exists():
    scr = pdir / "out/screen_cut.mp4"
use_cut = scr.name == "screen_cut.mp4"

png = Path(tempfile.gettempdir()) / f"ocr_{pdir.name}.png"
hits = []
for o, src in pts:
    t_seek = o if use_cut else src
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{t_seek:.2f}", "-i", str(scr), "-frames:v", "1", str(png)], check=True)
    lines = [txt for txt, _c, _bb in ocr.read(png, fast=True)]
    h = [t for t in lines if pat.search(t)]
    if h:
        hits.append({"cut": round(o, 2), "src": round(src, 2), "hits": h})
png.unlink(missing_ok=True)

(pdir / "out/ocr_hits.json").write_text(json.dumps(hits, indent=2) + "\n")
groups = []
for h in hits:
    if groups and h["cut"] - groups[-1]["end"] < 8:
        groups[-1]["end"] = h["cut"]
        groups[-1]["t"].update(x[:60] for x in h["hits"])
    else:
        groups.append({"start": h["cut"], "end": h["cut"], "src": h["src"], "t": set(x[:60] for x in h["hits"])})
for g in groups:
    print(f"cut {g['start']:.0f}-{g['end']:.0f}s (src {g['src']:.0f}s): " + " | ".join(sorted(g["t"]))[:240])
