"""Split a long video's layout.json + motion.json into part projects (`<name>_p1`, `<name>_p2`, ...).

Step 1 (exact join edges before `vcut build` of each part):
  uv run --project pipeline python pipeline/tools/parts_split.py edges <full> <part1> <part2> ...

Step 2 (move layout & motion into each part after `vcut build` of each part):
  uv run --project pipeline python pipeline/tools/parts_split.py <full> <part1> <part2> ...
"""
from __future__ import annotations

import bisect
import json
import math
import sys
from pathlib import Path


def edges(full: str, parts: list[str]) -> None:
    root = Path("projects")
    edl = json.loads((root / full / "out/edl.json").read_text())
    segs, fps = edl["segments"], edl["fps_float"]
    words = json.loads((root / full / "work/words.json").read_text())["words"]
    dec = [json.loads((root / n / "work/decisions.json").read_text()) for n in parts]
    seg_of = lambda t: next((s for s in segs if s["src_start_s"] <= t < s["src_end_s"]), None)
    at: list[dict] = [{} for _ in parts]
    for k in range(len(parts) - 1):
        wa, wb = dec[k]["_keeps"][-1][1], dec[k + 1]["_keeps"][0][0]
        a, b = seg_of(words[wa]["start"]), seg_of(words[wb]["start"])
        if a is None or b is None:
            raise SystemExit(f"full cut does not keep word {wa} or {wb}: run `vcut keep` + `vcut edl` on full project first")
        if a is b:
            t = round((words[wa]["end"] + words[wb]["start"]) / 2 * fps) / fps
            at[k]["tail_at"], at[k + 1]["head_at"] = t, t
        else:
            at[k]["tail_at"], at[k + 1]["head_at"] = a["src_end_s"], b["src_start_s"]
    for name, d, e in zip(parts, dec, at):
        for key in ("head_at", "tail_at"):
            d["settings"].pop(key, None)
        d["settings"].update(e)
        (root / name / "work/decisions.json").write_text(json.dumps(d, indent=2) + "\n")
        print(f"{name}: {e}")


if sys.argv[1] == "edges":
    edges(sys.argv[2], sys.argv[3:])
    sys.exit(0)

full, parts = sys.argv[1], sys.argv[2:]
F = Path("projects") / full / "out"
layout = json.loads((F / "layout.json").read_text())
motion = json.loads((F / "motion.json").read_text())
flist = json.loads((F / "transcript_cut.json").read_text())["words"]
fwords = {w["src_i"]: w for w in flist}
fstarts = [w["start"] for w in flist]
fps = json.loads((F / "edl.json").read_text())["fps_float"]
jsround = lambda x: math.floor(x + 0.5)
card_s = jsround(motion.get("chapterSeconds", 2) * fps) / fps

spans = []
for name in parts:
    ws = json.loads((Path("projects") / name / "out/transcript_cut.json").read_text())["words"]
    spans.append((ws[0]["src_i"], ws[-1]["src_i"]))

music_from = 0.0
for k, name in enumerate(parts):
    P = Path("projects") / name / "out"
    words = json.loads((P / "transcript_cut.json").read_text())["words"]
    edl = json.loads((P / "edl.json").read_text())
    dur = edl["out_frames"] / fps
    lo, hi = words[0]["src_i"], words[-1]["src_i"]
    pw = {w["src_i"]: w for w in words}

    def to_part(T: float) -> float | None:
        i = bisect.bisect_right(fstarts, T) - 1
        if i < 0:
            return 0.0 if k == 0 else None
        w = flist[i]
        if w["src_i"] < lo:
            return 0.0 if flist[min(i + 1, len(flist) - 1)]["src_i"] >= lo else None
        if w["src_i"] > hi:
            return None
        return pw[w["src_i"]]["start"] + min(T - w["start"], 10.0) if w["src_i"] in pw else None

    def shift(rs):
        out = []
        for r in rs or []:
            a, b = to_part(r["from"]), to_part(r["to"])
            if a is None and b is None:
                continue
            a = 0.0 if a is None else a
            b = dur if b is None else b
            if b <= a or b <= 0 or a >= dur:
                continue
            out.append({**r, "from": round(max(0.0, a), 3), "to": round(min(dur, b), 3)})
        return out

    L = {**layout}
    for key in ("full", "images", "zooms", "blurs", "phones", "demos", "brolls", "windowClips", "audioClips"):
        if key in L:
            L[key] = shift(L[key])
    if L.get("faceKeys"):
        L["faceKeys"] = [{**f, "t": round(to_part(f["t"]), 3)} for f in L["faceKeys"] if to_part(f["t"]) is not None]
    inside = lambda ref: isinstance(ref, dict) and lo <= ref["w"] <= hi
    M = {
        **motion,
        "items": [it for it in motion["items"] if inside(it["from"])],
        "chapters": [({**c, "at": 0} if isinstance(c["at"], dict) and c["at"]["w"] <= lo else c)
                     for c in motion.get("chapters", [])
                     if isinstance(c["at"], dict) and (inside(c["at"]) or (k > 0 and c["at"]["w"] == lo))],
    }
    if k + 1 < len(parts):
        M.pop("endScreenSeconds", None)  # only the last part ends the video
    (P / "layout.json").write_text(json.dumps(L, indent=2) + "\n")
    (P / "motion.json").write_text(json.dumps(M, indent=2) + "\n")
    final_s = dur + len(M["chapters"]) * card_s
    card_after = k + 1 < len(parts) and any(isinstance(c["at"], dict) and hi < c["at"]["w"] <= spans[k + 1][0]
                                            for c in motion.get("chapters", []))
    part = {
        "musicFrom": round(music_from, 3),
        **({"noFadeIn": True} if k else {}),
        **({"noFadeOut": True} if k + 1 < len(parts) else {}),
        **({"cardAfter": True} if card_after else {}),
    }
    print(f"{name}: words {lo}-{hi}, cut {dur:.2f}s, {len(M['items'])} graphics, final {final_s:.2f}s\n"
          f"  render: hybrid_render.py {name} --no-master --part '{json.dumps(part)}'")
    music_from += final_s
