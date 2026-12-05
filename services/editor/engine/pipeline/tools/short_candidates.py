"""Print a clean, sentence-indexed digest of a finished long-form cut (`out/transcript_cut.json`) for mining
standalone vertical shorts (`pipeline/tools/short_candidates.py`).

Shows cut-timeline `start..end` seconds, source word indices `[src_i..src_j]`, and whether the camera is
currently full-screen (`[FACE]`) or showing the screen (`[SCREEN]`) in `out/layout.json`.

Usage:
  uv run --project pipeline python pipeline/tools/short_candidates.py projects/<name> [from_s] [to_s]
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

pdir = Path(sys.argv[1])
t0 = float(sys.argv[2]) if len(sys.argv) > 2 else 0.0
t1 = float(sys.argv[3]) if len(sys.argv) > 3 else 1e9

words = json.loads((pdir / "out/transcript_cut.json").read_text())["words"]
layout_path = pdir / "out/layout.json"
full_ranges = json.loads(layout_path.read_text()).get("full", []) if layout_path.exists() else []


def is_full(t: float) -> bool:
    return any(r["from"] <= t < r["to"] for r in full_ranges)


sentences = []
cur = []
for i, w in enumerate(words):
    cur.append(w)
    nxt = words[i + 1] if i + 1 < len(words) else None
    if nxt is None or w["w"].rstrip('"\'').endswith((".", "?", "!")) or nxt["start"] - w["end"] > 0.6:
        sentences.append(cur)
        cur = []

print(f"# Short candidates digest: {pdir.name} ({len(sentences)} sentences)")
print("# Format: [cut_start - cut_end] (dur) [src_first..src_last] [MODE] text\n")
for s in sentences:
    a, b = s[0]["start"], s[-1]["end"]
    if b < t0 or a > t1:
        continue
    mode = "FACE  " if is_full(a) else "SCREEN"
    txt = " ".join(w["w"] for w in s)
    print(f"[{a:7.2f} - {b:7.2f}] ({b - a:4.1f}s) [{s[0]['src_i']}..{s[-1]['src_i']}] [{mode}] {txt}")
