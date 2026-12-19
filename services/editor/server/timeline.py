"""Final-video timeline helpers: chapter-card time shift, subtitles (SRT), YouTube chapters and sentence digests."""
from __future__ import annotations

import json
from math import floor
from pathlib import Path
from typing import Any


def _load(path: Path, default: Any) -> Any:
    return json.loads(path.read_text()) if path.exists() else default


def _ref_seconds(ref: Any, by_src: dict[int, dict], words: list[dict]) -> float:
    if isinstance(ref, (int, float)):
        return float(ref)
    w = by_src.get(ref["w"]) or next((x for x in words if x["src_i"] > ref["w"]), words[-1])
    return (w["end"] if ref.get("end") else w["start"]) + ref.get("pad", 0.0)


class Timeline:
    """Maps cut-timeline seconds to the final video (each chapter card inserts `chapterSeconds`)."""

    def __init__(self, project_dir: Path, *, snap_cards: bool = False):
        out = Path(project_dir) / "out"
        self.words: list[dict] = _load(out / "transcript_cut.json", {"words": []})["words"]
        edl = _load(out / "edl.json", {})
        self.fps: float = edl.get("fps_float", 30.0)
        self.cut_s: float = edl.get("out_frames", 0) / self.fps if edl else 0.0
        motion = _load(out / "motion.json", {})
        self.card: float = float(motion.get("chapterSeconds", 2)) if motion.get("chapters") else 0.0
        if snap_cards:
            # Match Math.round in the Remotion composition at fractional frame rates.
            self.card = floor(self.card * self.fps + 0.5) / self.fps
        by_src = {w["src_i"]: w for w in self.words}
        cuts = []
        for c in motion.get("chapters", []):
            t = _ref_seconds(c["at"], by_src, self.words) if self.words else 0.0
            frame = floor(t * self.fps + 0.5) if snap_cards else round(t * self.fps)
            cuts.append((frame / self.fps, c["title"]))
        self.cards = sorted(cuts)

    def shift(self, t: float) -> float:
        return t + self.card * sum(1 for ct, _ in self.cards if ct <= t + 1e-6)

    @property
    def final_s(self) -> float:
        return self.cut_s + self.card * len(self.cards)

    def chapters(self, intro: str = "Intro") -> list[dict]:
        rows = [{"startSeconds": 0.0, "title": intro}]
        rows += [{"startSeconds": round(ct + self.card * i, 3), "title": title} for i, (ct, title) in enumerate(self.cards)]
        return rows

    def sentences(self, gap: float = 0.6) -> list[dict]:
        out, cur = [], []
        for i, w in enumerate(self.words):
            cur.append(w)
            nxt = self.words[i + 1] if i + 1 < len(self.words) else None
            if nxt is None or w["w"].rstrip("\"'").endswith((".", "?", "!")) or nxt["start"] - w["end"] > gap:
                out.append({
                    "cutStart": round(cur[0]["start"], 2),
                    "cutEnd": round(cur[-1]["end"], 2),
                    "finalStart": round(self.shift(cur[0]["start"]), 2),
                    "w0": cur[0]["src_i"],
                    "w1": cur[-1]["src_i"],
                    "text": " ".join(x["w"] for x in cur),
                })
                cur = []
        return out

    def srt(self, max_chars: int = 42, max_lines: int = 2, max_s: float = 6.0, rendered: list[dict] | None = None) -> str:
        """Subtitles of the final video, from the cut's words or from `rendered`: words already timed on that video."""
        source = self.words if rendered is None else rendered
        shift = self.shift if rendered is None else float
        cues: list[tuple[float, float, str]] = []
        cur: list[dict] = []

        def flush() -> None:
            if not cur:
                return
            lines, line = [], ""
            for w in cur:
                cand = f"{line} {w['w']}".strip()
                if len(cand) > max_chars and line:
                    lines.append(line)
                    line = w["w"]
                else:
                    line = cand
            lines.append(line)
            cues.append((shift(cur[0]["start"]), shift(cur[-1]["end"]), "\n".join(lines)))
            cur.clear()

        for i, w in enumerate(source):
            if cur:
                text = " ".join(x["w"] for x in cur + [w])
                too_long = len(text) > max_chars * max_lines or w["end"] - cur[0]["start"] > max_s
                gap = w["start"] - cur[-1]["end"] > 0.6
                # A chapter card between the two words always splits the cue.
                card = shift(w["start"]) - shift(cur[-1]["end"]) > (w["start"] - cur[-1]["end"]) + 1e-6
                if too_long or gap or card:
                    flush()
            cur.append(w)
            if w["w"].rstrip("\"'").endswith((".", "?", "!")) and len(" ".join(x["w"] for x in cur)) > max_chars // 2:
                flush()
        flush()

        def ts(t: float) -> str:
            ms = max(0, int(round(t * 1000)))
            h, ms = divmod(ms, 3_600_000)
            m, ms = divmod(ms, 60_000)
            s, ms = divmod(ms, 1000)
            return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"

        blocks = []
        for n, (a, b, text) in enumerate(cues, 1):
            nxt = cues[n][0] if n < len(cues) else None
            end = max(a + 0.4, b + 0.25)
            if nxt is not None:
                end = min(end, nxt - 0.02)
            blocks.append(f"{n}\n{ts(a)} --> {ts(max(end, a + 0.2))}\n{text}\n")
        return "\n".join(blocks)


def youtube_chapter_problems(chapters: list[dict], final_s: float) -> list[str]:
    problems = []
    if len(chapters) < 3:
        problems.append("YouTube needs at least 3 chapters (including the intro)")
    bounds = [c["startSeconds"] for c in chapters] + [final_s]
    for c, end in zip(chapters, bounds[1:]):
        if end - c["startSeconds"] < 10:
            problems.append(f"'{c['title']}' is shorter than 10 s")
    return problems
