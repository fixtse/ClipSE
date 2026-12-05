"""Re-transcribe cut audio around specific modified joins (`joincheck.py`) — fast alternative to full `vcut qa`
during Round-2 edits.

Usage:
  uv run --project pipeline python pipeline/tools/joincheck.py projects/<name> <src_word_i> [...]
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

import soundfile as sf

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from vcut import hw  # noqa: E402
from vcut.common import load_editor_config  # noqa: E402

pdir = Path(sys.argv[1])
after = {int(x) for x in sys.argv[2:]}
lang = load_editor_config().get("language") or "en"
wav = Path(tempfile.gettempdir()) / f"joincheck_{pdir.name}.wav"
subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(pdir / "work/cut_master.wav"), "-ac", "1", "-ar", "16000", str(wav)], check=True)
cw = json.loads((pdir / "out/transcript_cut.json").read_text())["words"]
m = hw.whisper_model("large-v3")
for k, w in enumerate(cw):
    if w["src_i"] in after and k > 0:
        a = max(0, cw[k - 1]["start"] - 2.5)
        b = w["end"] + 2.5
        x, _ = sf.read(str(wav), start=int(a * 16000), stop=int(b * 16000), dtype="float32")
        segs, _ = m.transcribe(x, language=lang, vad_filter=False, condition_on_previous_text=False)
        print(f"[{w['src_i']}] cut {w['start']:.1f}s\n  heard: {' '.join(s.text.strip() for s in segs)}\n"
              f"  text : {' '.join(c['w'] for c in cw if a <= c['start'] <= b)}")
wav.unlink(missing_ok=True)
