"""Editorial decisions on a prepared edit: the keep-list (`vcut keep`), speed-ups, moves and semantic pause labels
(`tools/pauses.py`). Mirrors the engine's own logic so it runs instantly inside the API process."""
from __future__ import annotations

import json
import re
from typing import Any

from .catalog import PAUSE_KINDS
from .workspace import EditError, Workspace, atomic_write

END = re.compile(r'[.?!]["”]?$')
SETTING_KEYS = {"pause_edge_db", "sound_edges", "voice_isolation", "comma_gap_to", "flow_gap_to", "topic_gap_to", "sentence_gap_to", "mid_gap_to",
                "head_at", "tail_at"}


def _words(ws: Workspace) -> list[dict]:
    data = ws.json("work/words.json")
    if not data:
        raise EditError("Prepare (transcribe) the recording first")
    return data["words"]


def _decisions(ws: Workspace) -> dict:
    d = ws.json("work/decisions.json")
    if not d:
        raise EditError("Prepare (transcribe) the recording first")
    return d


MAX_HOLD = 6.0  # longest extra hold after a line (s); the edit list clamps to the same


def _save(ws: Workspace, d: dict) -> None:
    atomic_write(ws.work / "decisions.json", json.dumps(d, indent=2, ensure_ascii=False))


def _range(value: Any, n: int, what: str) -> tuple[int, int]:
    try:
        a, b = int(value[0]), int(value[1])
    except (TypeError, ValueError, IndexError, KeyError):
        raise EditError(f"{what}: expected [first_word, last_word]", 400) from None
    if not (0 <= a <= b < n):
        raise EditError(f"{what}: words {a}-{b} are outside 0-{n - 1}", 400)
    return a, b


def apply_keeps(ws: Workspace, body: dict) -> dict:
    """Keep only the listed word ranges (the last clean take of each thought), like `vcut keep`."""
    words = _words(ws)
    n = len(words)
    keeps = []
    for k in body.get("keeps") or []:
        a, b = _range([k.get("from"), k.get("to")] if isinstance(k, dict) else k, n, "keep range")
        note = str(k.get("note", "") if isinstance(k, dict) else (k[2] if len(k) > 2 else ""))[:200]
        keeps.append((a, b, note.replace("\n", " ")))
    if not keeps:
        raise EditError("Keep at least one range", 400)
    keeps.sort()
    prev = -1
    for a, b, note in keeps:
        if a <= prev:
            raise EditError(f"Keep ranges overlap at words {a}-{b} ({note})", 400)
        prev = b
    d = _decisions(ws)
    for c in d.get("cuts", []):
        c["accept"] = False
    extra, cur = [], 0
    for a, b, _ in keeps:
        if a > cur:
            extra.append([cur, a - 1, "not in keep-list"])
        cur = b + 1
    if cur < n:
        extra.append([cur, n - 1, "not in keep-list"])
    kept = {i for a, b, _ in keeps for i in range(a, b + 1)}

    speeds = []
    for s in body.get("speeds") or []:
        a, b = _range(s.get("words"), n, "speed range")
        rate = float(s.get("rate", 1.5))
        if not 0.5 <= rate <= 3:
            raise EditError("Speed rates must be between 0.5 and 3", 400)
        speeds.append({"words": [a, b], "rate": round(rate, 3), **({"note": str(s["note"])[:120]} if s.get("note") else {})})
    moves = []
    for m in body.get("moves") or []:
        a, b = _range(m.get("words"), n, "move range")
        before = int(m.get("before", -1))
        if before not in kept or any(i not in kept for i in (a, b)):
            raise EditError("Moves must use kept words", 400)
        if not any(ka == a and kb == b for ka, kb, _ in keeps):
            raise EditError(f"Moved words {a}-{b} must be their own keep range", 400)
        moves.append({"words": [a, b], "before": before, **({"note": str(m["note"])[:120]} if m.get("note") else {})})

    settings = {k: v for k, v in (body.get("settings") or {}).items() if k in SETTING_KEYS and isinstance(v, (int, float))}
    d.update({"extra_cuts": extra, "_keeps": [list(k) for k in keeps], "reviewed": True, "speeds": speeds, "moves": moves})
    d["settings"] = {**d.get("settings", {}), **settings}
    # Pause labels for words that are no longer kept would only confuse the next pass.
    d["gap_kinds"] = {k: v for k, v in (d.get("gap_kinds") or {}).items() if int(k) in kept}
    d["holds"] = {k: v for k, v in (d.get("holds") or {}).items() if int(k) in kept}
    _save(ws, d)
    atomic_write(ws.dir / "keeps.txt", "".join(f"{a} {b} # {note}\n" for a, b, note in keeps))
    return {"keeps": len(keeps), "keptWords": len(kept), "words": n}


def remove_words(ws: Workspace, drop: set[int]) -> dict:
    """Split the keep list around `drop` (source word indexes), keeping speeds and moves that stay intact."""
    current = view(ws)
    keeps: list[dict] = []
    for k in current["keeps"]:
        run: list[int] = []
        for i in range(k["from"], k["to"] + 2):
            if i <= k["to"] and i not in drop:
                run.append(i)
            elif run:
                keeps.append({"from": run[0], "to": run[-1], "note": k["note"]})
                run = []
    if not keeps:
        raise EditError("That would remove the whole cut", 400)
    kept = {i for k in keeps for i in range(k["from"], k["to"] + 1)}
    ranges = {(k["from"], k["to"]) for k in keeps}
    speeds = [s for s in current["speeds"] if all(i in kept for i in range(s["words"][0], s["words"][1] + 1))]
    moves = [m for m in current["moves"] if tuple(m["words"]) in ranges and m["before"] in kept]
    return apply_keeps(ws, {"keeps": keeps, "speeds": speeds, "moves": moves})


def _kept(ws: Workspace) -> tuple[list[dict], list[int], dict]:
    words = _words(ws)
    d = _decisions(ws)
    if not d.get("_keeps"):
        raise EditError("Apply a keep list first")
    keep = sorted({i for a, b, *_ in d["_keeps"] for i in range(a, b + 1)})
    return words, keep, d


def pause_candidates(ws: Workspace) -> list[dict]:
    """Every kept gap that may be a sentence or thought boundary (same rule as `tools/pauses.py list`)."""
    words, kept, d = _kept(ws)
    gk = d.get("gap_kinds") or {}
    pos = {k: i for i, k in enumerate(kept)}
    out = []
    for a, b in zip(kept, kept[1:]):
        wa, wb = words[a]["w"].strip(), words[b]["w"].strip()
        join = b != a + 1
        gap = words[b]["start"] - words[a]["end"]
        ends = bool(END.search(wa))
        cap = wb[:1].isupper() and wb not in ("I", "I'm", "I'll", "I've", "I'd")
        if ends or cap or (join and gap > 0.3) or gap > 0.6:
            i = pos[a]
            out.append({
                "after": a,
                "join": join,
                "gapS": round(gap, 2),
                "before": " ".join(words[k]["w"] for k in kept[max(0, i - 11): i + 1]),
                "next": " ".join(words[k]["w"] for k in kept[i + 1: i + 12]),
                "label": gk.get(str(a)),
                "hold": (d.get("holds") or {}).get(str(a)),
            })
    return out


def restore_gap_kinds(ws: Workspace, gk: dict, holds: dict | None = None) -> None:
    """Set the pause labels (and holds) back to an earlier state (live-editor undo/redo)."""
    _, kept, d = _kept(ws)
    kept_set = set(kept)
    d["gap_kinds"] = {str(k): v for k, v in (gk or {}).items() if int(k) in kept_set and v in PAUSE_KINDS}
    d["holds"] = {str(k): float(v) for k, v in (holds or {}).items() if int(k) in kept_set and 0 < float(v) <= MAX_HOLD}
    _save(ws, d)
    atomic_write(ws.dir / "pauses.txt", "".join(f"{k} {v}\n" for k, v in sorted(d["gap_kinds"].items(), key=lambda x: int(x[0]))))


def apply_pauses(ws: Workspace, body: dict) -> dict:
    _, kept, d = _kept(ws)
    kept_set = set(kept)
    gk = d.setdefault("gap_kinds", {})
    counts: dict[str, int] = {}
    holds = d.setdefault("holds", {})
    for row in body.get("labels") or []:
        idx, kind = int(row.get("after", -1)), str(row.get("kind", ""))
        if kind and kind not in PAUSE_KINDS:
            raise EditError(f"Unknown pause kind '{kind}'", 400)
        if idx not in kept_set:
            continue
        if kind:
            gk[str(idx)] = kind
            counts[kind] = counts.get(kind, 0) + 1
        if "hold" in row:
            # Extra seconds after the line so a graphic can be seen (0 removes the hold).
            try:
                secs = round(min(MAX_HOLD, max(0.0, float(row["hold"]))), 2)
            except (TypeError, ValueError):
                raise EditError("hold: seconds expected", 400) from None
            if secs > 0:
                holds[str(idx)] = secs
            else:
                holds.pop(str(idx), None)
            counts["hold"] = counts.get("hold", 0) + 1
    _save(ws, d)
    atomic_write(ws.dir / "pauses.txt", "".join(f"{k} {v}\n" for k, v in sorted(gk.items(), key=lambda x: int(x[0]))))
    return {"labelled": counts}


def view(ws: Workspace) -> dict:
    words = _words(ws)
    d = _decisions(ws)
    keeps = d.get("_keeps") or []
    kept = {i for a, b, *_ in keeps for i in range(a, b + 1)}
    text = []
    in_cut = False
    for k, w in enumerate(words):
        if keeps and k not in kept:
            if not in_cut:
                text.append("✂")
            in_cut = True
            continue
        in_cut = False
        text.append(w["w"])
    return {
        "reviewed": bool(d.get("reviewed")),
        "keeps": [{"from": a, "to": b, "note": rest[0] if rest else ""} for a, b, *rest in keeps],
        "speeds": d.get("speeds", []),
        "moves": d.get("moves", []),
        "gapKinds": d.get("gap_kinds", {}),
        "holds": d.get("holds", {}),
        "settings": d.get("settings", {}),
        "text": " ".join(text),
    }


def transcript(ws: Workspace) -> dict:
    """Words, phrases and heuristic retake candidates from `vcut prepare`, compact enough for an AI prompt."""
    words = _words(ws)
    analysis = ws.json("work/analysis.json", {})
    return {
        "naturalGap": analysis.get("natural_gap"),
        "words": [{"i": w["i"], "w": w["w"], "s": round(w["start"], 2), "e": round(w["end"], 2),
                   **({"recovered": True} if w.get("recovered") else {})} for w in words],
        "phrases": [{"id": p["id"], "w0": p["w0"], "w1": p["w1"], "start": round(p["start"], 2), "end": round(p["end"], 2),
                     "text": p["text"], "gapAfter": round(p.get("gap_after", 0), 2)} for p in analysis.get("phrases", [])],
        "candidates": [{"id": c.get("id"), "words": c["words"], "type": c["type"], "accept": c["accept"],
                        "confidence": c.get("confidence"), "reason": c.get("reason")} for c in analysis.get("candidates", [])],
        "flags": analysis.get("flags", []),
    }
