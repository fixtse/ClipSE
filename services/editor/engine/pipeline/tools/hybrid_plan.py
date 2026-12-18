"""Hybrid render planner: split `Final` frames into plain `ffmpeg` runs (screen + static face card)
and fancy `remotion` runs (graphics, full-screen talking head, zooms, blurs, phones, b-rolls, chapter cards).

Usage: uv run --project pipeline python pipeline/tools/hybrid_plan.py <project> [motion.json]
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import sys
from pathlib import Path

name = sys.argv[1]
OUT = Path("projects") / name / "out"
edl = json.loads((OUT / "edl.json").read_text())
layout = json.loads((OUT / "layout.json").read_text()) if (OUT / "layout.json").exists() else {"full": [], "punchIn": 1.08}
motion_file = sys.argv[2] if len(sys.argv) > 2 else "motion.json"
plan = json.loads((OUT / motion_file).read_text()) if (OUT / motion_file).exists() else {"items": []}
words = json.loads((OUT / "transcript_cut.json").read_text())["words"]
fps = edl["fps_float"]
total = edl["out_frames"]

by_src = {w["src_i"]: w for w in words}
jsround = lambda x: math.floor(x + 0.5)


def tref(r):
    if isinstance(r, (int, float)):
        return float(r)
    w = by_src.get(r["w"]) or next((x for x in words if x["src_i"] > r["w"]), words[-1])
    return (w["end"] if r.get("end") else w["start"]) + r.get("pad", 0)


if layout.get("faceKeys"):
    raise SystemExit("faceKeys (moving face crop) require Remotion chunked rendering: use `bash pipeline/tools/render_chunks.sh <project>`")
if layout.get("phoneRec"):
    raise SystemExit("phoneRec layouts render directly with Remotion `Final` or `bash pipeline/tools/render_chunks.sh <project>`")

items = [{**it, "from": tref(it["from"]), "to": tref(it["to"])} for it in plan.get("items", [])]
# Talking-head-only edit: the camera fills the frame the whole time. Its plain stretches are the cut camera itself
# (at the jump-cut punch-in zoom), which ffmpeg copies far faster than Remotion draws; only graphics, head zooms,
# chapter titles and b-roll need Remotion.
TALK = (not layout.get("window") and not layout.get("phones") and not layout.get("images") and not layout.get("demos")
        and any(r["from"] <= 0.05 and r["to"] >= edl["out_s"] - 0.05 for r in layout.get("full", [])))
full_ranges = ([] if TALK else layout.get("full", [])) + [
    {"from": it["from"], "to": it["to"]}
    for it in items
    if it.get("fullscreen") or str(it.get("type", "")).startswith("scene-")
]
others = [layout.get(k, []) for k in ("images", "demos", "zooms", "blurs", "brolls", "windowClips")]
# Screen-camera shots (`layout.cam`): camera eases back out after `to` (and holds/pans between linked shots)
others.append([{"from": c["from"], "to": c["to"] + 1.7} for c in layout.get("cam", [])])
phones = layout.get("phones", [])
if TALK:
    # Every graphic (with room for its exit animation and the camera easing back), and the head zooms.
    others.append([{"from": it["from"] - 0.1, "to": it["to"] + 1.0} for it in items])
    others.append([{"from": z["from"], "to": z["to"] + 0.45} for z in layout.get("headZooms", [])])

PUNCH_MIN_GAP = 5  # as Remotion's Main.tsx: jump cuts alternate the full-screen camera between 1 and `punchIn`
punch_at = []
_last = -math.inf
for j in edl.get("joins", []):
    if j.get("kind") in ("head", "tail", "pause", "mid_sentence") or (j.get("removed_s") or 0) < 1:
        continue
    if j["out_s"] - _last < PUNCH_MIN_GAP:
        continue
    punch_at.append(j["out_s"])
    _last = j["out_s"]


def talk_zoom(f: int) -> float:
    t = f / fps
    flips = sum(1 for x in punch_at if 0 < x <= t)
    return layout.get("punchIn", 1.08) if flips % 2 == 1 else 1.0
if not plan.get("chapterSeconds", 2):
    # Corner chapter titles (style "C") are overlays drawn by Remotion for 3.5 s from each chapter start.
    others.append([{"from": tref(c["at"]), "to": tref(c["at"]) + 3.6} for c in plan.get("chapters", [])])


def cut_fancy(f: int) -> str | None:
    t = f / fps
    if any(t >= r["from"] and t < r["to"] for r in full_ranges):
        return "full"
    for kind, rs in zip(("image", "demo", "zoom", "blur", "broll", "windowclip", "cam", "chapter", "graphic", "headzoom"), others):
        if any(t >= r["from"] and t < r["to"] for r in rs):
            return kind
    if any(t >= p["from"] - 1 and t < p["to"] + 1 for p in phones):
        return "phone"
    return None


card_frames = jsround(plan.get("chapterSeconds", 2) * fps)
chapters = sorted(({"at": jsround(tref(c["at"]) * fps), "number": c["number"]} for c in plan.get("chapters", [])),
                  key=lambda c: c["at"])
bounds = [0] + [c["at"] for c in chapters] + [total]
segments = [(bounds[i], bounds[i + 1]) for i in range(len(bounds) - 1)]

frames = []
seg_of = {}
for i, (s, e) in enumerate(segments):
    if i > 0:
        frames += [("card", None)] * card_frames
    for f in range(s, e):
        frames.append(("fancy" if cut_fancy(f) else "plain", f))
        seg_of[f] = s

# The end screen after the last word is drawn whole by Remotion, like a chapter card.
frames += [("card", None)] * jsround(plan.get("endScreenSeconds", 0) * fps)

runs = []
for F, (kind, cut) in enumerate(frames):
    k = "remotion" if kind in ("card", "fancy") else "ffmpeg"
    r = runs[-1] if runs else None
    z = talk_zoom(cut) if TALK and k == "ffmpeg" else None
    contiguous = r and r["kind"] == k and (k == "remotion" or (cut == r["cut1"] and r.get("zoom") == z))
    if contiguous:
        r["final1"] = F + 1
        if k == "ffmpeg":
            r["cut1"] = cut + 1
    else:
        runs.append({"kind": k, "final0": F, "final1": F + 1, "cut0": cut, "cut1": None if cut is None else cut + 1,
                     **({"zoom": z} if z is not None else {})})

rem_frames = [F for F, fr in enumerate(frames) if fr[0] != "plain"]
# Talking-head-only edit: Remotion draws just the graphics over a transparent background (several times faster than
# drawing the camera too), and `hybrid_render.py` lays them over the camera it moves itself. Chapter cards stay whole.
overlay = ([[k, frames[F][1], seg_of[frames[F][1]]] for k, F in enumerate(rem_frames) if frames[F][0] == "fancy"]
           if TALK else [])


# ---- what each overlay frame shows, so `hybrid_render.py` can reuse frames whose graphics did not change
def _files(value, acc):
    """Media files a graphic draws (images, clips): their size and time join its signature."""
    if isinstance(value, dict):
        for v in value.values():
            _files(v, acc)
    elif isinstance(value, list):
        for v in value:
            _files(v, acc)
    elif isinstance(value, str) and value.lower().endswith((".png", ".jpg", ".jpeg", ".webp", ".avif", ".gif", ".svg", ".mp4", ".mov", ".webm")):
        for cand in (Path(value), OUT.parent / value, OUT.parent.parent / value):
            if cand.is_file():
                st = cand.stat()
                acc.append(f"{value}:{st.st_size}:{st.st_mtime_ns}")
                break
        else:
            acc.append(value)


def _anchors(value, start: int, acc):
    """Inner anchors (list items, steps) as frames from the graphic's start: they move when the cut changes."""
    if isinstance(value, dict):
        if "w" in value and isinstance(value.get("w"), int):
            acc.append(jsround(tref(value) * fps) - start)
        for v in value.values():
            _anchors(v, start, acc)
    elif isinstance(value, list):
        for v in value:
            _anchors(v, start, acc)


def _desc(raw: dict, f0: float, f1: float, extra=()) -> tuple[int, int, str]:
    start, end = jsround(f0 * fps), jsround(f1 * fps)
    inner: list[int] = []
    _anchors({k: v for k, v in raw.items() if k not in ("from", "to", "sfx")}, start, inner)
    files: list[str] = []
    _files(raw, files)
    body = json.dumps({k: v for k, v in raw.items() if k not in ("from", "to", "sfx", "note", "pinned")}, sort_keys=True)
    return start, end, hashlib.sha1(f"{body}|{inner}|{files}|{end - start}|{list(extra)}".encode()).hexdigest()


# Everything on the graphics layer, with its frame range on the cut timeline (generous: entry/exit animations).
_shown: list[tuple[int, int, int, str]] = []
for raw, it in zip(plan.get("items", []), items):
    s0, s1, h = _desc(raw, it["from"], it["to"])
    _shown.append((s0 - jsround(0.6 * fps), s1 + jsround(1.6 * fps), s0, h))
for b in layout.get("brolls", []):
    # Side and corner b-roll draw the camera too: those frames belong to this exact cut.
    cam = [] if b.get("style") == "cover" else [os.stat(OUT / "talking_cut.mp4").st_mtime_ns if (OUT / "talking_cut.mp4").exists() else 0]
    s0, s1, h = _desc(b, b["from"], b["to"], cam)
    _shown.append((s0 - jsround(0.6 * fps), s1 + jsround(1.6 * fps), s0, h))
if not plan.get("chapterSeconds", 2):
    for c in plan.get("chapters", []):
        s0, s1, h = _desc(c, tref(c["at"]), tref(c["at"]) + 3.6)
        _shown.append((s0 - jsround(0.6 * fps), s1 + jsround(1.6 * fps), s0, h))
for o in overlay:
    cut = o[1]
    on = sorted((h, cut - s0) for lo, hi, s0, h in _shown if lo <= cut < hi)
    o.append(hashlib.sha1(json.dumps(on).encode()).hexdigest())

n_plain = sum(r["final1"] - r["final0"] for r in runs if r["kind"] == "ffmpeg")
res = {
    "project": name, "fps": fps, "talk": TALK, "faceX": (layout.get("card") or {}).get("faceX", 0.5), "final_frames": len(frames), "plain_frames": n_plain,
    "plain_pct": round(100 * n_plain / max(1, len(frames)), 1), "runs": runs,
    "remotion_frames": rem_frames, "overlay": overlay,
}
(OUT / "hybrid").mkdir(exist_ok=True)
(OUT / "hybrid" / "plan.json").write_text(json.dumps(res))
print(f"{name}: {len(frames)} final frames, {n_plain} plain ({res['plain_pct']}%), "
      f"{sum(r['kind'] == 'ffmpeg' for r in runs)} ffmpeg runs, {sum(r['kind'] == 'remotion' for r in runs)} Remotion runs, {len(overlay)} graphics-only frames")
