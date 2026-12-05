"""Second-opinion faster-whisper transcription of an audio slice with absolute word timestamps (`retx.py`).

Usage:
  uv run --project pipeline python pipeline/tools/retx.py <asr16k.wav> <start_s> <end_s> [lang]
"""
from __future__ import annotations

import sys
from pathlib import Path

import soundfile as sf

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from vcut import hw  # noqa: E402
from vcut.common import load_editor_config  # noqa: E402

wav, a, b = sys.argv[1], float(sys.argv[2]), float(sys.argv[3])
lang = sys.argv[4] if len(sys.argv) > 4 else (load_editor_config().get("language") or "en")
x, _sr = sf.read(wav, start=int(a * 16000), stop=int(b * 16000), dtype="float32")
m = hw.whisper_model("large-v3")
segs, _ = m.transcribe(x, language=lang, word_timestamps=True, vad_filter=False, condition_on_previous_text=False)
for s in segs:
    print(" ".join(f"{w.word.strip()}@{a + w.start:.2f}-{a + w.end:.2f}" for w in (s.words or [])))
