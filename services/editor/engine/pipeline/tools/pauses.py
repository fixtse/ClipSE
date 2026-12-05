"""AI semantic pause pass (`pipeline/tools/pauses.py`).

Lists every kept word gap that could represent a sentence or thought boundary, then applies semantic labels
into `work/decisions.json` `gap_kinds`:
  `mid`    same sentence (thinking pause or mid-thought ASR period) -> speaker's natural word gap
  `comma`  breath inside one thought or right before a chapter card -> 0.15 s
  `flow`   new sentence on the same topic                           -> 0.35 s
  `topic`  topic shift / new section                                -> 0.85 s
  `keep`   leave pause untouched (e.g. audio playback on camera)

Usage:
  uv run --project pipeline python pipeline/tools/pauses.py list  projects/<name>
  uv run --project pipeline python pipeline/tools/pauses.py apply projects/<name> projects/<name>/pauses.txt
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

END = re.compile(r'[.?!]["”]?$')
KINDS = {"mid", "comma", "flow", "topic", "sentence", "keep"}


def kept_words(pdir: Path):
    d = json.loads((pdir / "work/decisions.json").read_text())
    ws = json.loads((pdir / "work/words.json").read_text())["words"]
    if d.get("_keeps"):
        keep = set()
        for a, b, *_ in d["_keeps"]:
            keep.update(range(a, b + 1))
        return ws, sorted(keep), d
    from vcut.edl import _cut_set
    cut, _ = _cut_set(d, len(ws))
    return ws, [k for k in range(len(ws)) if k not in cut], d


def candidates(ws, kept):
    out = []
    for a, b in zip(kept, kept[1:]):
        wa, wb = ws[a]["w"].strip(), ws[b]["w"].strip()
        join = b != a + 1
        gap = ws[b]["start"] - ws[a]["end"]
        ends = bool(END.search(wa))
        cap = wb[:1].isupper() and wb not in ("I", "I'm", "I'll", "I've", "I'd")
        if ends or cap or (join and gap > 0.3) or gap > 0.6:
            out.append((a, b, "join" if join else f"{gap:.1f}s"))
    return out


def cmd_list(pdir: Path):
    ws, kept, d = kept_words(pdir)
    gk = d.get("gap_kinds", {})
    pos = {k: i for i, k in enumerate(kept)}
    lines = [
        "# Pause list: label every line in pauses.txt as `<index> mid|comma|flow|topic|keep`",
        "",
        "Read as the viewer hears it: same sentence -> mid · comma/card -> comma · same topic -> flow · new topic -> topic.",
        "",
    ]
    for a, _b, why in candidates(ws, kept):
        i = pos[a]
        before = " ".join(ws[k]["w"] for k in kept[max(0, i - 11): i + 1])
        after = " ".join(ws[k]["w"] for k in kept[i + 1: i + 12])
        cur = gk.get(str(a), "")
        lines.append(f"{a:5d} [{why:>4}]{' (' + cur + ')' if cur else ''}  …{before}  ‖  {after}…")
    out = pdir / "work/pauses_list.md"
    out.write_text("\n".join(lines) + "\n")
    print(f"{len(lines) - 4} pauses -> {out}")


def cmd_apply(pdir: Path, f: Path):
    p = pdir / "work/decisions.json"
    d = json.loads(p.read_text())
    gk = d.setdefault("gap_kinds", {})
    n = {}
    for line in f.read_text().splitlines():
        line = line.split("#", 1)[0].strip()
        if not line:
            continue
        idx, kind = line.split()[:2]
        if kind not in KINDS:
            sys.exit(f"unknown pause kind {kind!r} in: {line}")
        gk[str(int(idx))] = kind
        n[kind] = n.get(kind, 0) + 1
    p.write_text(json.dumps(d, indent=2))
    print("gap_kinds set:", n)


if __name__ == "__main__":
    cmd, pdir = sys.argv[1], Path(sys.argv[2])
    cmd_list(pdir) if cmd == "list" else cmd_apply(pdir, Path(sys.argv[3]))
