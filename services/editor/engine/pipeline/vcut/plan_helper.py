"""Reusable `Plan` builder for per-project `projects/<name>/make_plan.py` scripts.

Lets you anchor every layout switch, motion graphic, chapter card, blur, and sound effect to spoken phrases
in `out/transcript_cut.json` (`F("phrase")`) and exact join boundaries in `out/edl.json` (`jb(word)`), so
Round-2 re-cuts never break timing or flash 1-2 stale frames around chapter cards.

Example (`projects/my_video/make_plan.py`):
    from pathlib import Path
    from vcut.plan_helper import Plan

    p = Plan(Path(__file__).parent)
    F, W = p.F, p.W

    p.add_item(
        id="G1", type="callout", side="left",
        **p.span(F("here are the three steps"), F("every single time", last=True)),
        cues={"a": W(F("first step")), "b": W(F("second step")), "c": W(F("third step"))},
        sfx=[p.sfx("whoosh_soft", F("here are the three steps"), -0.05)],
    )
    p.save(
        layout_update={"full": [p.full(p.order[0], F("every single time", last=True), "intro")]},
        chapters=[{"number": 1, "title": "Setup", "at": p.card_at(F("now let's set it up"))}],
    )
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from .common import ensure_writable, load_editor_config


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9%$]", "", s.lower())


class Plan:
    def __init__(self, project_dir: Path | str):
        self.P = Path(project_dir)
        self.name = self.P.name
        self.cut = json.loads((self.P / "out/transcript_cut.json").read_text())["words"]
        self.words = {w["src_i"]: w for w in self.cut}
        self.order = [w["src_i"] for w in self.cut]
        self.edl = json.loads((self.P / "out/edl.json").read_text())
        self.END = self.edl["out_frames"] / self.edl["fps_float"]
        self.NW = [_norm(w["w"]) for w in self.cut]
        self.items: list[dict] = []

    # ---------------------------------------------------------------- word & join lookups
    def T(self, src_i: int) -> float:
        return float(self.words[src_i]["start"])

    def E(self, src_i: int) -> float:
        return float(self.words[src_i]["end"])

    def F(self, phrase: str, after: int = -1, last: bool = False) -> int:
        """Find `phrase` in cut-timeline word order (optionally after cut position of `after` src_i).
        Returns the `src_i` of the first word (or last word if `last=True`)."""
        ws = [_norm(x) for x in phrase.split() if _norm(x)]
        after_pos = self.order.index(after) if after in self.words else -1
        for k in range(after_pos + 1, len(self.cut) - len(ws) + 1):
            if self.NW[k:k + len(ws)] == ws:
                return self.order[k + len(ws) - 1] if last else self.order[k]
        raise KeyError(f"{self.name}: phrase not found in transcript_cut: {phrase!r}")

    def after(self, src_i: int) -> int:
        return self.order[self.order.index(src_i) + 1]

    def before(self, src_i: int) -> int:
        return self.order[self.order.index(src_i) - 1]

    def jb(self, src_i: int) -> float:
        """Exact cut-timeline second of the join immediately before `src_i` (falls back to `T(src_i) - 0.12`)."""
        js = [j for j in self.edl["joins"] if j.get("before_word") == src_i and abs(j["out_s"] - self.T(src_i)) < 1.0]
        if js:
            return round(min(js, key=lambda j: abs(j["out_s"] - self.T(src_i)))["out_s"], 3)
        return round(max(0.0, self.T(src_i) - 0.12), 3)

    @staticmethod
    def W(src_i: int, pad: float = 0.0, end: bool = False) -> dict:
        return {"w": src_i, "pad": round(pad, 3), **({"end": True} if end else {})}

    def card_at(self, first_word_src_i: int) -> dict:
        """Place a chapter card frame-accurately on the join right before `first_word_src_i`."""
        return self.W(first_word_src_i, round(self.jb(first_word_src_i) - self.T(first_word_src_i), 3))

    def span(self, start_word: int, end_word: int, pad_start: float = -0.06, pad_end: float = 0.22) -> dict:
        return {"from": self.W(start_word, pad_start), "to": self.W(end_word, pad_end, end=True)}

    def full(self, start_word: int, end_word: int, note: str = "") -> dict:
        """Full-screen talking-head range landing cleanly on EDL joins."""
        t0 = 0.0 if start_word == self.order[0] else self.jb(start_word)
        t1 = round(self.END, 3) if end_word == self.order[-1] else self.jb(self.after(end_word))
        return {"from": t0, "to": t1, "note": note}

    def S2C(self, src_s: float) -> float | None:
        """Map a source-window timestamp (seconds) onto the cut timeline (accounting for segment `rate`)."""
        for sg in self.edl["segments"]:
            if sg["src_start_s"] <= src_s <= sg["src_end_s"]:
                r = sg.get("rate", 1)
                return round(sg["out_start_s"] + (src_s - sg["src_start_s"]) / r, 3)
        return None

    def blur_src(self, tracks: list[dict]) -> list[dict]:
        """Map source-clock privacy blur tracks (`[{a, b, x, y, w, h, note}]`) across all overlapping cut segments."""
        fps = self.edl["fps_float"]
        out = []
        for tr in tracks:
            for sg in self.edl["segments"]:
                s0, s1 = sg["src_start_s"], sg["src_end_s"]
                a, b = max(tr["a"], s0), min(tr["b"], s1)
                if b - a <= 0.02:
                    continue
                r = sg.get("rate", 1)
                o0 = sg["out_start_s"] + (a - s0) / r
                o1 = sg["out_start_s"] + (b - s0) / r
                n_end = sg["out_start_s"] + sg.get("n_out", sg["src_end"] - sg["src_start"]) / fps
                out.append({
                    "from": round(max(sg["out_start_s"], o0), 3),
                    "to": round(min(n_end, o1), 3),
                    "x": tr["x"], "y": tr["y"], "w": tr["w"], "h": tr["h"],
                    **({"note": tr["note"]} if tr.get("note") else {}),
                })
        return out

    # ---------------------------------------------------------------- motion items & output
    def sfx(self, name: str, word_src_i: int, pad: float = 0.0, vol: float = 1.0, hit: bool = True) -> dict:
        return {"name": name, "at": self.W(word_src_i, pad), "vol": vol, "hit": hit}

    def add_item(self, **item) -> dict:
        self.items.append(item)
        return item

    def _resolve_t(self, ref) -> float:
        if isinstance(ref, (int, float)):
            return float(ref)
        fn = self.E if ref.get("end") else self.T
        return fn(ref["w"]) + ref.get("pad", 0.0)

    def save(self, layout_update: dict | None = None, chapters: list[dict] | None = None,
             chapter_style: str = "A", chapter_seconds: float = 2.2, music: dict | None = None,
             sfx_volume: float | None = None) -> tuple[dict, dict]:
        cfg = load_editor_config()
        audio_cfg = cfg.get("audio_setup") or {}
        sfx_vol = sfx_volume if sfx_volume is not None else float(audio_cfg.get("sfx_volume", 0.0155))

        its = sorted(self.items, key=lambda it: self._resolve_t(it["from"]))
        for a, b in zip(its, its[1:]):
            ea, sb = self._resolve_t(a["to"]), self._resolve_t(b["from"])
            if ea > sb - 0.08 and isinstance(a["to"], dict):
                a["to"] = {**a["to"], "pad": round(a["to"].get("pad", 0.0) - (ea - (sb - 0.08)), 3)}

        motion = {
            "sfxVolume": sfx_vol,
            "chapterStyle": chapter_style,
            "chapterSeconds": chapter_seconds,
            "chapters": chapters or [],
            "items": its,
            **({"music": music} if music else {}),
        }
        mp = ensure_writable(self.P / "out/motion.json")
        mp.write_text(json.dumps(motion, indent=2) + "\n")

        lp = ensure_writable(self.P / "out/layout.json")
        layout = json.loads(lp.read_text()) if lp.exists() else {"full": [], "punchIn": 1.08}
        if layout_update:
            layout.update(layout_update)
        lp.write_text(json.dumps(layout, indent=2) + "\n")
        print(f"[plan] {self.name}: {len(its)} graphics, {len(chapters or [])} chapters -> {mp.name}, {lp.name}")
        return layout, motion
