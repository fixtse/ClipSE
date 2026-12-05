"""Lookup kept words around a FINAL-video timestamp (including chapter-card offsets).

Used in Round 2 when the user leaves review notes against a draft (`--transcript out/transcript_cut.v1.json`).

Usage:
  uv run --project pipeline python pipeline/tools/at.py projects/<name> MM:SS [before_s] [after_s] [--transcript out/transcript_cut.v1.json]
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

_skip = {sys.argv.index("--transcript") + 1} if "--transcript" in sys.argv else set()
args = [a for k, a in enumerate(sys.argv[1:], 1) if not a.startswith("--") and k not in _skip]
pdir = Path(args[0])
m, s = args[1].split(":")
T = int(m) * 60 + float(s)
b = float(args[2]) if len(args) > 2 else 15.0
f = float(args[3]) if len(args) > 3 else 25.0
tf = sys.argv[sys.argv.index("--transcript") + 1] if "--transcript" in sys.argv else "out/transcript_cut.json"
cut = json.loads((pdir / tf).read_text())["words"]
by_src = {w["src_i"]: w for w in cut}
mot = pdir / "out/motion.json"
plan = json.loads(mot.read_text()) if mot.exists() else {}


def resolve_at(ref) -> float:
    if isinstance(ref, (int, float)):
        return float(ref)
    w = by_src.get(ref["w"]) or next((x for x in cut if x["src_i"] > ref["w"]), cut[-1])
    return (w["end"] if ref.get("end") else w["start"]) + ref.get("pad", 0)


ch = [resolve_at(c["at"]) for c in plan.get("chapters", [])]
card = plan.get("chapterSeconds", 2.2)
fin = lambda t: t + card * sum(1 for a in ch if a <= t)
mmss = lambda t: f"{int(t // 60)}:{t % 60:04.1f}"

line, last = [], None
for w in cut:
    F_ = fin(w["start"])
    if T - b <= F_ <= T + f:
        i = w["src_i"]
        if last is not None and i != last + 1:
            line.append("‖")
        line.append(f"{w['w']}[{i}]")
        last = i
        if w["w"][-1:] in ".?!":
            print(mmss(F_), " ".join(line))
            line = []
if line:
    print("…", " ".join(line))
