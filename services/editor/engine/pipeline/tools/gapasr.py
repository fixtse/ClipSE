"""Transcribe suspicious kept gaps reported by `gapcheck.py` using `faster-whisper` (`gapasr.py`).

Usage:
  uv run --project pipeline python pipeline/tools/gapasr.py <asr16k.wav> <gaps.txt>
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

import soundfile as sf

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from vcut import hw  # noqa: E402
from vcut.common import load_editor_config  # noqa: E402

wav, listing = sys.argv[1], sys.argv[2]
lang = load_editor_config().get("language") or "en"
m = hw.whisper_model("large-v3")
for line in open(listing):
    mm = re.match(r"(\d+)->(\d+) ([\d.]+)-([\d.]+)", line)
    if not mm:
        continue
    a, b = float(mm.group(3)) + 0.05, float(mm.group(4)) - 0.05
    if b <= a:
        continue
    x, _sr = sf.read(wav, start=int(a * 16000), stop=int(b * 16000), dtype="float32")
    segs, _ = m.transcribe(x, language=lang, word_timestamps=True, vad_filter=True, condition_on_previous_text=False)
    words = [f"{w.word.strip()}@{a + w.start:.2f}-{a + w.end:.2f}({w.probability:.2f})" for s in segs for w in (s.words or [])]
    print(line.strip()[:60], "=>", " ".join(words) or "-", flush=True)
