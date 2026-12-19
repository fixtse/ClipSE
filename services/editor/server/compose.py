"""Turn a declarative, word-anchored edit plan into the engine's `out/motion.json` + `out/layout.json`.

This replaces the per-project `make_plan.py` that an agent writes upstream: the client (and its AI) sends JSON that
anchors every graphic, chapter card and talking-head range to spoken words of the cut, and the engine's own
`vcut.plan_helper.Plan` resolves those anchors frame-accurately. Face framing, screen-camera shots and privacy
blurs come from the `visuals` stage and are merged in here, so re-applying a plan never loses them.
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

from .catalog import GRAPHIC_TYPES, GRAPHICS, SIDE_TYPES, valid_font

_PIPELINE = Path(__file__).resolve().parents[1] / "engine" / "pipeline"
if str(_PIPELINE) not in sys.path:
    sys.path.insert(0, str(_PIPELINE))

from vcut.plan_helper import Plan  # noqa: E402

# Framed-window preset: a 16:9 window on the left and a speaker card of the same height on the right (1920x1080 units).
WINDOW_PRESET = {"x": 0.03, "y": 0.17, "w": 0.66, "h": 0.66, "radius": 18}
WINDOW_CARD = {"x": 0.715, "y": 0.17, "w": 0.255, "h": 0.66, "radius": 18}
FIELDS = {g["type"]: set(g["fields"]) | {"pip"} for g in GRAPHICS}
MAX_ITEMS = 120
# Default level of the sound effects (Remotion volume) when the voice level cannot be measured; normally it follows
# the voice (`_sfx_volume_for`). `plan.sfx.volume` overrides both.
DEFAULT_SFX_VOLUME = 0.12
# Where the effects' peaks sit relative to the loudness of active speech (dB): about 8-10 dB under the voice's peaks.
SFX_OVER_SPEECH_DB = 5.0


def _voice_level_db(project_dir: Path) -> float | None:
    """RMS (dBFS) of the active speech in the cut's camera audio, cached per file in `work/voice_level.json`."""
    src = project_dir / "out/talking_cut.mp4"
    if not src.exists():
        return None
    stamp = f"{src.stat().st_size}:{int(src.stat().st_mtime)}"
    cache = project_dir / "work/voice_level.json"
    if cache.exists():
        saved = json.loads(cache.read_text())
        if saved.get("stamp") == stamp:
            return saved.get("db")
    try:
        raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(src), "-map", "0:a:0", "-ac", "1", "-ar", "16000",
                              "-f", "f32le", "-"], capture_output=True, check=True, timeout=600).stdout
    except (subprocess.SubprocessError, OSError):
        return None
    import numpy as np  # the pipeline venv has it; imported here so the API does not need it otherwise

    x = np.frombuffer(raw, np.float32)
    hop = 800  # 50 ms
    if len(x) < hop * 4:
        return None
    frames = x[: len(x) // hop * hop].reshape(-1, hop)
    rms = np.sqrt((frames ** 2).mean(axis=1)) + 1e-9
    loud = rms[20 * np.log10(rms) > 20 * np.log10(rms.max()) - 30]
    level = float(20 * np.log10(np.sqrt((loud ** 2).mean())))
    cache.parent.mkdir(exist_ok=True)
    cache.write_text(json.dumps({"stamp": stamp, "db": round(level, 2)}))
    return level


def _sfx_volume_for(project_dir: Path) -> float:
    """Remotion volume that puts the (-1 dBFS peak) effects `SFX_OVER_SPEECH_DB` above active speech RMS."""
    level = _voice_level_db(project_dir)
    if level is None:
        return DEFAULT_SFX_VOLUME
    return round(min(0.6, max(0.004, 10 ** ((level + SFX_OVER_SPEECH_DB) / 20) / 0.89)), 4)


class PlanError(ValueError):
    pass


class Anchors:
    """Resolve client anchors (`{"w": i}`, `{"phrase": ...}` or cut seconds) to source word indices in the cut."""

    def __init__(self, plan: Plan):
        self.p = plan
        self.pos = {src: k for k, src in enumerate(plan.order)}

    def word(self, ref: Any, last: bool = False) -> int:
        p = self.p
        if isinstance(ref, bool):
            raise PlanError(f"invalid anchor {ref!r}")
        if isinstance(ref, (int, float)):
            t = float(ref)
            best = min(p.cut, key=lambda w: abs((w["end"] if last else w["start"]) - t))
            return best["src_i"]
        if isinstance(ref, dict) and "w" in ref:
            idx = int(ref["w"])
            if idx in p.words:
                return idx
            later = [s for s in p.order if s > idx]
            if not later:
                return p.order[-1]
            # A cut word: snap to the nearest kept word on the side that keeps the span inside the cut.
            if last:
                earlier = [s for s in p.order if s < idx]
                return earlier[-1] if earlier else later[0]
            return later[0]
        if isinstance(ref, dict) and isinstance(ref.get("phrase"), str):
            try:
                return p.F(ref["phrase"], last=bool(ref.get("last", last)))
            except KeyError as e:
                raise PlanError(str(e)) from None
        raise PlanError(f"invalid anchor {ref!r}")

    def entry(self, ref: Any, text: str, after: int | None = None) -> int:
        """Anchor of a list line / step: when its word was cut (the plan was made on an earlier cut), the kept word
        nearest to it that says the line's first word ("ONX2432G028"), so the line still appears as it is spoken; the
        same when the anchor word is not the line's first word.
        Rows stay in reading order: with `after` (the row above's anchor), only words after it are taken."""
        later = lambda s: after is None or self.pos[s] > self.pos[after]
        # Re-found also when the plan pointed at a different word than the line starts with (the planner anchored
        # "Working power slider" on "exits"): the line appears when its first word is said.
        if isinstance(ref, dict) and "w" in ref and (
            int(ref["w"]) not in self.p.words
            or _norm_word(self.p.words[int(ref["w"])]["w"]) != (_norm_word(text.split()[0]) if text.split() else "")
        ):
            want = _norm_word(text.split()[0]) if text.split() else ""
            if len(want) >= 3:
                idx = int(ref["w"])
                near = [s for s in self.p.order if abs(s - idx) <= 60 and later(s) and _norm_word(self.p.words[s]["w"]) == want]
                if near:
                    return min(near, key=lambda s: abs(s - idx))
        w = self.word(ref)
        if not later(w):
            # Still before the row above: the next kept word after it.
            i = self.pos[after] + 1
            w = self.p.order[i] if i < len(self.p.order) else after
        return w

    def ordered(self, a: int, b: int) -> tuple[int, int]:
        return (a, b) if self.pos[a] <= self.pos[b] else (b, a)


def _norm_word(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", s.lower())


def image_aspect(path: Path) -> float:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height", "-of", "csv=p=0", str(path)],
        capture_output=True, text=True,
    ).stdout.strip()
    try:
        w, h = (int(x) for x in out.split(",")[:2])
        return round(w / h, 4) if w and h else 16 / 9
    except ValueError:
        return 16 / 9


def _sfx(anchors: Anchors, item: dict, library: dict, warnings: list[str]) -> list[dict]:
    out = []
    for s in item.get("sfx") or []:
        name = str(s.get("name", ""))
        if name not in library:
            warnings.append(f"{item.get('id')}: sound '{name}' is not in the SFX library, skipped")
            continue
        try:
            w = anchors.word(s.get("at", item["from"]))
        except PlanError as e:
            warnings.append(f"{item.get('id')}: sound '{name}': {e}")
            continue
        out.append(anchors.p.sfx(name, w, float(s.get("pad", 0.0)), float(s.get("vol", 1.0)), bool(s.get("hit", True))))
    return out


def _anchored_entries(anchors: Anchors, raw: Any, limit: int, length: int, item: dict, warnings: list[str]) -> list[dict]:
    """`[{text, at?}]` (or plain strings) with each `at` resolved to a word time."""
    out = []
    prev: int | None = None
    for entry in (raw if isinstance(raw, list) else [])[:limit]:
        if isinstance(entry, str):
            entry = {"text": entry}
        if not isinstance(entry, dict) or not str(entry.get("text", "")).strip():
            continue
        row = {"text": str(entry["text"]).strip()[:length]}
        if entry.get("at") is not None:
            try:
                prev = anchors.entry(entry["at"], row["text"], prev)
                row["at"] = anchors.p.W(prev)
            except PlanError as e:
                warnings.append(f"{item.get('id')}: item anchor: {e}")
        out.append(row)
    return out


# ---------------------------------------------------------------- automatic sound effects
# Techy transition sounds for every graphic, chapter card and b-roll, unless the plan sets `sfx.auto: false` or an item
# picks its own `sfx`. Names are the defaults `pipeline/tools/sfx_synth.py` makes; a missing sound is skipped.
CHAPTER_SFX = "tech-transition"
SUBSCRIBE_CLICK_S = 1.05
SUBSCRIBE_BELL_S = 1.45
MIN_SUBSCRIBE_S = 3.0


def _auto_sfx(p: Plan, kind: str, a: int, b: int, fields: dict, library: dict) -> list[dict]:
    out: list[dict] = []

    def add(name: str, ref: dict, vol: float = 1.0, hit: bool = True) -> None:
        if name in library:
            out.append({"name": name, "at": ref, "vol": vol, "hit": hit})

    start, end = p.W(a), p.W(b, 0.2, end=True)
    if kind.startswith("scene-"):
        add("tech-transition", start)
        if kind == "scene-code":
            add("tech-data", p.W(a, 0.4), 0.6, False)
        for col in fields.get("columns") or []:
            for e in col.get("items") or []:
                if e.get("at"):
                    add("tech-pop", e["at"], 0.7)
        add("tech-whoosh-out", end, 0.55, False)
    elif kind == "subscribe":
        add("tech-whoosh-in", start, 0.8)
        add("tech-click", p.W(a, SUBSCRIBE_CLICK_S), 1.0)
        add("tech-bell", p.W(a, SUBSCRIBE_BELL_S), 0.8)
    elif kind == "question":
        add("tech-chirp", start, 0.9)
    elif kind == "tally":
        add("tech-blip", start, 0.8)
        if any(c.get("from") is not None and c["from"] != c["value"] for c in fields.get("counters") or []):
            add("tech-hit", p.W(a, 0.85), 0.5)
    else:
        add("tech-whoosh-in", start, 0.85 if kind != "lower-third" else 0.7)
        for e in fields.get("items") or []:
            if e.get("at"):
                add("tech-pop", e["at"], 0.75)
        if kind == "stat":
            add("tech-hit", p.W(a, 0.45), 0.6)
        add("tech-whoosh-out", end, 0.5, False)
    return out


def _project_image(p, ctx: dict, image_id: str) -> dict | None:
    """Copy a provided project image next to the plan's media: its `src` (for staticFile) and `aspect`."""
    src = ctx["images"].get(image_id)
    if not src:
        return None
    media = p.P / "media"
    media.mkdir(exist_ok=True)
    dst = media / f"{image_id}{src.suffix.lower()}"
    if not dst.exists() or dst.stat().st_size != src.stat().st_size:
        shutil.copyfile(src, dst)
    return {"src": f"{p.name}/media/{dst.name}", "aspect": image_aspect(dst)}


def is_logo(path: Path) -> bool:
    """A flat-colour graphic (brand or app logo) rather than a photo of a device: nearly all of its visible pixels fall
    into a handful of colours. Logos are shown smaller than products."""
    try:
        from PIL import Image

        with Image.open(path) as im:
            im = im.convert("RGBA")
            im.thumbnail((128, 128))
            counts: dict[tuple[int, int, int], int] = {}
            total = 0
            for r, g, b, a in im.getdata():
                if a > 200:
                    key = (r >> 4, g >> 4, b >> 4)
                    counts[key] = counts.get(key, 0) + 1
                    total += 1
    except Exception:  # noqa: BLE001 - an unreadable image is shown as a product
        return False
    if not total:
        return False
    top6 = sum(sorted(counts.values(), reverse=True)[:6]) / total
    return len(counts) <= 60 and top6 >= 0.88


def _fields(anchors: Anchors, item: dict, kind: str, ctx: dict, warnings: list[str]) -> dict | None:
    """Copy the documented fields of a graphic, resolving nested anchors and project images."""
    p = anchors.p
    fields = {k: v for k, v in item.items() if k in FIELDS[kind]}
    if kind in SIDE_TYPES:
        fields["side"] = fields.get("side") if fields.get("side") in ("left", "right") else "left"
    if kind == "callout":
        lines = []
        prev: int | None = None
        for line in (fields.get("lines") or [])[:4]:
            if not isinstance(line, dict) or not str(line.get("text", "")).strip():
                continue
            entry = {"text": str(line["text"])[:60], **({"accent": True} if line.get("accent") else {})}
            if line.get("at") is not None:
                try:
                    prev = anchors.entry(line["at"], entry["text"], prev)
                    entry["at"] = p.W(prev)
                except PlanError as e:
                    warnings.append(f"{item.get('id')}: line anchor: {e}")
            lines.append(entry)
        if not lines:
            warnings.append(f"{item.get('id')}: callout without lines, skipped")
            return None
        fields["lines"] = lines
    if kind == "scene-steps":
        steps = []
        prev: int | None = None
        for step in (fields.get("steps") or [])[:6]:
            if not isinstance(step, dict) or not str(step.get("text", "")).strip():
                continue
            entry = {"text": str(step["text"])[:80]}
            if step.get("at") is not None:
                try:
                    prev = anchors.entry(step["at"], entry["text"], prev)
                    entry["at"] = p.W(prev)
                except PlanError as e:
                    warnings.append(f"{item.get('id')}: step anchor: {e}")
            steps.append(entry)
        fields["steps"] = steps
    if kind == "member-credits":
        hidden = fields.pop("hideNames", None)
        hidden = {str(n).strip().casefold() for n in hidden} if isinstance(hidden, list) else set()
        names = [n for n in (str(m).strip()[:40] for m in ctx.get("members") or []) if n and n.casefold() not in hidden][:400]
        if not names:
            warnings.append(f"{item.get('id')}: no member names (connect Fixtse in Settings), skipped")
            return None
        fields["names"] = names
        fields["title"] = str(fields.get("title") or "")[:40] or None
    if kind == "popup-list":
        fields["items"] = _anchored_entries(anchors, fields.get("items"), 6, 60, item, warnings)
        if len(fields["items"]) < 2:
            warnings.append(f"{item.get('id')}: popup-list needs at least 2 items, skipped")
            return None
    if kind == "scene-board":
        columns = []
        for col in (fields.get("columns") or [])[:2]:
            if not isinstance(col, dict):
                continue
            entries = _anchored_entries(anchors, col.get("items"), 5, 70, item, warnings)
            if entries:
                columns.append({**{k: str(col[k])[:48] for k in ("title", "label", "tone", "icon") if col.get(k)}, "items": entries})
        if not columns:
            warnings.append(f"{item.get('id')}: scene-board without items, skipped")
            return None
        fields["columns"] = columns
    if kind == "tally":
        counters = []
        for c in (fields.get("counters") or [])[:3]:
            try:
                counters.append({"label": str(c["label"])[:14], "value": int(c["value"]),
                                 **({"from": int(c["from"])} if c.get("from") is not None else {}),
                                 **({"tone": str(c["tone"])} if c.get("tone") else {})})
            except (KeyError, TypeError, ValueError):
                continue
        if not counters:
            warnings.append(f"{item.get('id')}: tally without counters, skipped")
            return None
        fields["counters"] = counters
    if kind == "question":
        # Shown on the right half while the camera slides the face left (like the side cards), never over the face.
        fields["side"] = "right"
        fields["text"] = str(fields.get("text", "")).strip()[:120]
        if not fields["text"]:
            warnings.append(f"{item.get('id')}: question without text, skipped")
            return None
        if fields.get("answers") is not None:
            fields["answers"] = [str(a)[:16] for a in fields["answers"] if str(a).strip()][:3] if isinstance(fields["answers"], list) else []
    if kind == "scene-voice":
        steps = []
        prev: int | None = None
        for step in (fields.get("steps") or [])[:4]:
            if not isinstance(step, dict) or not str(step.get("say", "")).strip():
                continue
            src = _project_image(p, ctx, str(step.get("image", "")))
            if not src:
                warnings.append(f"{item.get('id')}: step image '{step.get('image')}' was not provided, step skipped")
                continue
            entry = {"say": str(step["say"]).strip().strip('"\u201c\u201d')[:40], **src,
                     **({"caption": str(step["caption"])[:28]} if step.get("caption") else {})}
            if step.get("at") is not None:
                try:
                    prev = anchors.entry(step["at"], entry["say"], prev)
                    entry["at"] = p.W(prev)
                except PlanError as e:
                    warnings.append(f"{item.get('id')}: step anchor: {e}")
            steps.append(entry)
        if len(steps) < 2:
            warnings.append(f"{item.get('id')}: scene-voice needs at least 2 steps with images, skipped")
            return None
        fields["steps"] = steps
        fields["title"] = str(fields.get("title") or "")[:40]
        fields["sub"] = str(fields.get("sub") or "")[:90] or None
    if kind in ("scene-image", "product"):
        image_id = str(fields.pop("image", ""))
        src = ctx["images"].get(image_id)
        if not src:
            warnings.append(f"{item.get('id')}: image '{image_id}' was not provided, skipped")
            return None
        fields.update(_project_image(p, ctx, image_id) or {})
        if kind == "product":
            logo = fields.get("logo")
            fields["logo"] = bool(logo) if isinstance(logo, bool) else is_logo(src)
            fields["name"] = str(fields.get("name") or "")[:40]
            fields["sub"] = str(fields.get("sub") or "")[:50] or None
    if kind == "stat":
        try:
            fields["value"] = float(fields.get("value", 0))
        except (TypeError, ValueError):
            warnings.append(f"{item.get('id')}: stat value is not a number, skipped")
            return None
    return fields


def visuals_layout(project_dir: Path, mode: str) -> dict:
    """Base layout for a layout mode plus the face framing measured by the `visuals` stage."""
    layout: dict[str, Any] = {"full": [], "punchIn": 1.08}
    face = {}
    face_file = project_dir / "work/face_card.json"
    if face_file.exists():
        face = json.loads(face_file.read_text())
    if mode == "window":
        layout["window"] = dict(WINDOW_PRESET)
        layout["card"] = {**WINDOW_CARD, **{k: v for k, v in face.items() if k in ("faceX", "top", "zoom")}}
    elif face:
        layout["card"] = face
    return layout


BROLL_STYLES = ("cover", "inset", "side", "phone")
MAX_BROLLS = 60
MIN_BROLL_PIECE_S = 1.2


def _duration(path: Path) -> float:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                         capture_output=True, text=True).stdout.strip()
    try:
        return float(out)
    except ValueError:
        return 0.0


def _aspect(path: Path) -> float:
    """Display aspect ratio (width / height, rotation applied) of a video's first stream; 16:9 if unknown."""
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                          "stream=width,height:stream_side_data=rotation", "-of", "json", str(path)],
                         capture_output=True, text=True).stdout
    try:
        stream = json.loads(out)["streams"][0]
        w, h = int(stream["width"]), int(stream["height"])
        rot = next((abs(int(d.get("rotation", 0))) for d in stream.get("side_data_list", []) if "rotation" in d), 0)
        if rot in (90, 270):
            w, h = h, w
        return round(w / h, 4) if w and h else 16 / 9
    except (KeyError, IndexError, ValueError, json.JSONDecodeError):
        return 16 / 9


DEFAULT_VOICE_DB = -23.0  # when the recording's voice level has not been measured yet


def _voice_db(project_dir: Path) -> float:
    """The recorded voice's level (`work/voice_level.json`): music is set against it, as renders master the mix later."""
    try:
        return float(json.loads((project_dir / "work/voice_level.json").read_text())["db"])
    except (OSError, ValueError, KeyError, TypeError):
        return DEFAULT_VOICE_DB


MIN_VISIBLE_GRAPHIC_S = 1.2


def drop_hidden_items(p: Plan, segments: list[dict]) -> list[str]:
    """B-roll is drawn over the graphics: one that plays behind it is left out, sounds included, and one that is partly
    behind it only plays the part that is seen (or is left out when that is too short to read). Returns the ids left out."""
    hidden: list[str] = []
    ranges: list[list[float]] = []
    for s in sorted(segments, key=lambda s: s["from"]):
        if ranges and s["from"] - ranges[-1][1] < 0.05:
            ranges[-1][1] = max(ranges[-1][1], s["to"])
        else:
            ranges.append([s["from"], s["to"]])
    kept = []
    for it in p.items:
        a, b = p._resolve_t(it["from"]), p._resolve_t(it["to"])
        pieces = [(a, b)]
        for t0, t1 in ranges:
            pieces = [q for x, y in pieces for q in ((x, min(y, t0)), (max(x, t1), y)) if q[1] - q[0] > 0.01]
        if pieces == [(a, b)]:
            kept.append(it)
            continue
        x, y = max(pieces, key=lambda q: q[1] - q[0], default=(a, a))
        if y - x < min(MIN_VISIBLE_GRAPHIC_S, b - a):
            hidden.append(str(it.get("id")))
            continue
        if x > a:
            it["from"] = round(x, 3)
        if y < b:
            it["to"] = round(y, 3)
        if it.get("sfx"):
            it["sfx"] = [s for s in it["sfx"] if x - 0.3 <= p._resolve_t(s["at"]) <= y + 0.3]
        kept.append(it)
    p.items[:] = kept
    return hidden


def compose_broll_music(p: Plan, plan: dict, segments: list[dict], tracks: dict[str, Path], warnings: list[str],
                        voice_db: float = DEFAULT_VOICE_DB) -> tuple[list[dict], list[dict]]:
    """B-roll `music` (a file of the shared music folder) -> `layout.audioClips` + preparation jobs.

    The track plays only while its b-roll is shown: full in the pauses, lowered under the voice, faded at both ends.
    `tools/broll_prep.py` bakes that level into the file, so the preview and every render play it the same way.
    """
    clips: list[dict] = []
    jobs: list[dict] = []
    for b in dict.fromkeys(s["group"] for s in segments):
        row = next((r for n, r in enumerate(plan.get("brolls") or []) if (r.get("id") or f"B{n + 1}") == b), None)
        name = str((row or {}).get("music") or "")
        if not name:
            continue
        src = tracks.get(name)
        if src is None:
            warnings.append(f"b-roll {b}: music '{name}' was not found, skipped")
            continue
        t0 = min(s["from"] for s in segments if s["group"] == b)
        t1 = max(s["to"] for s in segments if s["group"] == b)
        speech: list[list[float]] = []
        for w in p.order:
            s, e = p.T(w) - t0, p.E(w) - t0
            if e <= 0 or s >= t1 - t0:
                continue
            if speech and s - speech[-1][1] < 0.6:
                speech[-1][1] = round(e, 3)
            else:
                speech.append([round(s, 3), round(e, 3)])
        job = {"music": True, "src": str(src), "duration": round(t1 - t0, 3), "speech": speech,
               "voiceDb": round(voice_db, 1)}
        digest = hashlib.sha1(json.dumps([job, src.stat().st_mtime], sort_keys=True).encode()).hexdigest()[:10]
        rel = f"media/broll/{b}_music_{digest}.wav"
        jobs.append({**job, "dst": rel})
        clips.append({"from": round(t0, 3), "to": round(t1, 3), "src": rel, "note": f"music under b-roll {b}"})
    return clips, jobs


def compose_brolls(p: Plan, anchors: "Anchors", plan: dict, clips: dict[str, Path], warnings: list[str],
                   holds: dict[str, float] | None = None) -> tuple[list[dict], list[dict]]:
    """Plan `brolls` -> timed layout segments (one per clip, sharing the range in order) + clip-preparation jobs.

    Each job cuts exactly the shown stretch of a clip, converted and graded like the camera (HDR tone mapping + the
    clip's own grade) and held on its last frame when the clip is shorter (`tools/broll_prep.py`). The file name
    hashes everything that affects the pixels, so renders never reuse a stale clip.
    """
    from . import color as camera_color  # local: keeps compose importable without the colour store

    segments: list[dict] = []
    jobs: list[dict] = []
    durations: dict[str, float] = {}
    aspects: dict[str, float] = {}
    taken: list[tuple[float, float]] = []
    for n, b in enumerate((plan.get("brolls") or [])[:MAX_BROLLS]):
        bid = re.sub(r"[^A-Za-z0-9_-]", "", str(b.get("id") or f"B{n + 1}"))[:40] or f"B{n + 1}"
        style = b.get("style") if b.get("style") in BROLL_STYLES else "cover"
        try:
            a, z = anchors.ordered(anchors.word(b["from"]), anchors.word(b["to"], last=True))
        except (PlanError, KeyError) as e:
            warnings.append(f"b-roll {bid}: {e}")
            continue
        t0 = max(0.0, p.T(a) - 0.06)
        t1 = min(p.END, p.E(z) + 0.22)
        if str(z) in (holds or {}) and anchors.pos[z] + 1 < len(p.order):
            # A hold after its last word is time given to the b-roll: stay up until just before the next word.
            t1 = max(t1, p.T(p.order[anchors.pos[z] + 1]) - 0.2)
        if any(t0 < e1 and s0 < t1 for s0, e1 in taken):
            warnings.append(f"b-roll {bid}: overlaps another b-roll, skipped")
            continue
        picks = []
        for c in (b.get("clips") or [])[:8]:
            c = c if isinstance(c, dict) else {"clip": c}
            src = clips.get(str(c.get("clip")))
            if src is None:
                warnings.append(f"b-roll {bid}: clip '{c.get('clip')}' was not provided, skipped")
                continue
            try:
                length = max(0.0, float(c["length"])) if c.get("length") is not None else None
            except (TypeError, ValueError):
                length = None
            try:
                end = float(c["end"]) if c.get("end") is not None else None
            except (TypeError, ValueError):
                end = None
            picks.append((src, c.get("start"), length, end))
        if not picks:
            continue
        # Never cut a clip shorter than MIN_BROLL_PIECE_S: drop the extra clips instead.
        picks = picks[:max(1, int((t1 - t0) // MIN_BROLL_PIECE_S))]
        if t1 - t0 < 0.8:
            warnings.append(f"b-roll {bid}: range is shorter than 0.8 s, skipped")
            continue
        taken.append((t0, t1))
        # Clips share the range in proportion to their `length` (equal shares for clips without one).
        given = [ln for _, _, ln, _ in picks if ln]
        fallback = (sum(given) / len(given)) if given else 1.0
        weights = [ln or fallback for _, _, ln, _ in picks]
        slots = [(t1 - t0) * wt / sum(weights) for wt in weights]
        at = t0
        for k, (src, start, _len, end) in enumerate(picks):
            slot = slots[k]
            dur = durations.setdefault(str(src), _duration(src))
            if end is not None and not 0 < end <= dur:
                end = None
            try:
                wanted = max(0.0, float(start))
            except (TypeError, ValueError):
                wanted = None
            if end is not None:
                # Trimmed: start at the in point (or as late as fits), never before it; a short part holds its last frame.
                s0 = min(wanted or 0.0, end - 0.05)
                if end - s0 > slot and wanted is None:
                    s0 = (end - slot) / 2
            else:
                room = max(0.0, dur - slot)
                s0 = room / 2 if wanted is None else min(room, wanted)  # the middle of a clip is usually steadier
            color = camera_color.stored(src) or {}
            digest = hashlib.sha1(json.dumps([str(src), round(s0, 3), round(slot, 3), end, color, p.edl["fps"]],
                                             sort_keys=True).encode()).hexdigest()[:10]
            rel = f"media/broll/{bid}_{k}_{digest}.mp4"
            jobs.append({"src": str(src), "dst": rel, "start": round(s0, 3), "duration": round(slot, 3),
                         "color": color, **({"end": round(end, 3)} if end is not None else {})})
            segments.append({"from": round(at, 3), "to": round(at + slot, 3), "src": rel,
                             "style": style, "group": bid, "first": k == 0, "last": k == len(picks) - 1,
                             "aspect": aspects.setdefault(str(src), _aspect(src)),
                             **({"note": str(b["note"])[:120]} if b.get("note") else {})})
            at += slot
    return segments, jobs


def compose(project_dir: Path, plan: dict, *, images: dict[str, Path] | None = None,
            music: dict | None = None, sfx_library: dict | None = None,
            broll_clips: dict[str, Path] | None = None, broll_music: dict[str, Path] | None = None) -> dict:
    """Write `out/motion.json` + `out/layout.json` for `plan`. Returns `{"warnings": [...], "items": n, ...}`."""
    project_dir = Path(project_dir)
    p = Plan(project_dir)
    try:
        holds = (json.loads((Path(project_dir) / "work/decisions.json").read_text()).get("holds") or {})
    except (OSError, ValueError):
        holds = {}
    anchors = Anchors(p)
    warnings: list[str] = []
    ctx = {"images": images or {}, "members": plan.get("members") or []}
    library = sfx_library or {}
    sfx_cfg = plan.get("sfx") or {}
    auto_sfx = sfx_cfg.get("enabled", True) and sfx_cfg.get("auto", True)

    lay = plan.get("layout") or {}
    mode = lay.get("mode") if lay.get("mode") in ("window", "classic", "full") else "window"
    layout = visuals_layout(project_dir, mode)
    layout["punchIn"] = float(lay.get("punchIn") or 1.08)
    if lay.get("cardEdge"):
        layout["cardEdge"] = True

    # Talking-head ranges
    if mode == "full":
        layout["full"] = [p.full(p.order[0], p.order[-1], "talking head")]
    else:
        for r in lay.get("full") or []:
            try:
                a, b = anchors.ordered(anchors.word(r["from"]), anchors.word(r["to"], last=True))
                layout["full"].append(p.full(a, b, str(r.get("note", ""))[:80]))
            except (PlanError, KeyError) as e:
                warnings.append(f"talking-head range skipped: {e}")
        layout["full"].sort(key=lambda r: r["from"])

    # Screen camera (window layout), auto-zoom (classic layout), face drift and privacy blurs from `visuals`
    vis = plan.get("visuals") or {}
    shots_file = project_dir / "work/cam2/shots.json"
    if mode == "window" and vis.get("screenCamera", True) and shots_file.exists():
        drop = set(vis.get("dropShots") or [])
        layout["cam"] = [
            {k: s[k] for k in ("from", "to", "x", "y", "w", "h") if k in s}
            for i, s in enumerate(json.loads(shots_file.read_text())) if i not in drop
        ]
    zoom_file = project_dir / "out/layout_autozoom.json"
    if mode == "classic" and vis.get("autoZoom", True) and zoom_file.exists():
        drop = set(vis.get("dropZooms") or [])
        layout["zooms"] = [z for i, z in enumerate(json.loads(zoom_file.read_text()).get("zooms", [])) if i not in drop]
    track_file = project_dir / "out/face_track.json"
    if mode != "full" and vis.get("faceTrack") and track_file.exists():
        layout["faceKeys"] = json.loads(track_file.read_text())
    blur_file = project_dir / "privacy_tracks.json"
    if mode != "full" and vis.get("blurs", True) and blur_file.exists():
        drop = set(vis.get("dropBlurs") or [])
        tracks = [t for i, t in enumerate(json.loads(blur_file.read_text())) if i not in drop]
        layout["blurs"] = p.blur_src(tracks)

    # Graphics
    seen: set[str] = set()
    intro = _auto_name_tag(p, plan)
    if intro:
        plan = {**plan, "items": [intro, *(plan.get("items") or [])]}
    credits = _auto_member_credits(p, plan)
    if credits:
        plan = {**plan, "items": [*(plan.get("items") or []), credits]}
    for n, item in enumerate((plan.get("items") or [])[:MAX_ITEMS]):
        kind = str(item.get("type", ""))
        iid = str(item.get("id") or f"G{n + 1}")[:40]
        if iid in seen:
            iid = f"{iid}_{n + 1}"
        seen.add(iid)
        if kind not in GRAPHIC_TYPES:
            warnings.append(f"{iid}: unknown graphic type '{kind}', skipped")
            continue
        try:
            a, b = anchors.ordered(anchors.word(item["from"]), anchors.word(item["to"], last=True))
        except (PlanError, KeyError) as e:
            warnings.append(f"{iid}: {e}")
            continue
        fields = _fields(anchors, {**item, "id": iid}, kind, ctx, warnings)
        if fields is None:
            continue
        # Keep the graphic up until its last line / item / step has been said (and shown for a moment).
        nested = [e.get("at") for key in ("lines", "items", "steps") for e in (fields.get(key) or [])
                  if isinstance(e, dict) and isinstance(e.get("at"), dict)]
        last_at = max((e["w"] for e in nested if e["w"] in anchors.pos), key=lambda w: anchors.pos[w], default=None)
        if last_at is not None and anchors.pos[last_at] + 3 > anchors.pos[b]:
            b = p.order[min(len(p.order) - 1, anchors.pos[last_at] + 3)]
        extra = {"fullscreen": True} if kind in SIDE_TYPES else {}
        sfx = _sfx(anchors, {**item, "id": iid}, library, warnings)
        if not item.get("sfx") and auto_sfx:
            sfx = _auto_sfx(p, kind, a, b, fields, library)
        span = p.span(a, b)
        # A hold after the graphic's last word (extra seconds for it to be seen): keep it on screen through the hold.
        if str(b) in holds and anchors.pos[b] + 1 < len(p.order):
            gap = p.T(p.order[anchors.pos[b] + 1]) - p.E(b)
            if gap > 0.4:
                span["to"] = p.W(b, round(max(0.22, gap - 0.2), 3), end=True)
        if kind == "subscribe" and p.E(b) - p.T(a) < MIN_SUBSCRIBE_S:
            span["to"] = p.W(a, MIN_SUBSCRIBE_S)
        p.add_item(id=iid, type=kind, **span, **fields, **extra, **({"sfx": sfx} if sfx else {}),
                   **({"note": str(item["note"])[:120]} if item.get("note") else {}))

    # B-roll
    layout["brolls"], broll_jobs = compose_brolls(p, anchors, plan, broll_clips or {}, warnings, holds)
    hidden = drop_hidden_items(p, layout["brolls"])
    layout["audioClips"], music_jobs = compose_broll_music(p, plan, layout["brolls"], broll_music or {}, warnings,
                                                           _voice_db(project_dir))
    broll_jobs += music_jobs
    jobs_file = project_dir / "out/broll_jobs.json"
    jobs_file.parent.mkdir(exist_ok=True)
    jobs_file.write_text(json.dumps(broll_jobs, indent=1) + "\n")

    # Chapter cards
    chapters = []
    first = p.order[0]
    for c in plan.get("chapters") or []:
        title = str(c.get("title", "")).strip()
        if not title:
            continue
        try:
            w = anchors.word(c["at"])
        except (PlanError, KeyError) as e:
            warnings.append(f"chapter '{title}': {e}")
            continue
        if w == first or p.T(w) < 3:
            warnings.append(f"chapter '{title}' is at the very start; the intro needs no card, skipped")
            continue
        chapters.append({"w": w, "title": title[:90], **({"sub": str(c["sub"])[:60]} if c.get("sub") else {})})
    chapters.sort(key=lambda c: anchors.pos[c["w"]])
    deduped = []
    for c in chapters:
        if deduped and p.T(c["w"]) - p.T(deduped[-1]["w"]) < 10:
            warnings.append(f"chapter '{c['title']}' is within 10 s of the previous one, skipped")
            continue
        deduped.append(c)
    chapter_list = [
        {"number": i + 1, "title": c["title"], **({"sub": c["sub"]} if "sub" in c else {}), "at": p.card_at(c["w"])}
        for i, c in enumerate(deduped)
    ]

    style = plan.get("chapterStyle") if plan.get("chapterStyle") in ("A", "B", "C") else "C"
    # "C" (corner titles over the running video) inserts no frames; A and B insert a card of `seconds`.
    seconds = 0.0 if style == "C" else min(4.0, max(1.2, float(plan.get("chapterSeconds") or 2.2)))
    # B-roll transitions: a whoosh as each request's clips come in and go out (cover and side change the whole frame).
    extra_sfx = []
    if auto_sfx:
        groups: dict[str, list[dict]] = {}
        for piece in layout.get("brolls") or []:
            groups.setdefault(piece["group"], []).append(piece)
        for pieces in groups.values():
            t0 = min(x["from"] for x in pieces)
            t1 = max(x["to"] for x in pieces)
            if "tech-whoosh-in" in library:
                extra_sfx.append({"name": "tech-whoosh-in", "at": round(t0 + 0.2, 3), "vol": 0.8, "hit": True})
            if "tech-whoosh-out" in library:
                extra_sfx.append({"name": "tech-whoosh-out", "at": round(t1 - 0.3, 3), "vol": 0.45, "hit": False})

    (project_dir / "out/layout.json").unlink(missing_ok=True)
    layout_out, motion = p.save(
        layout_update=layout,
        chapters=chapter_list,
        chapter_style=style,
        chapter_seconds=seconds,
        music=music,
        sfx_volume=float(sfx_cfg["volume"]) if sfx_cfg.get("volume") is not None else (_sfx_volume_for(project_dir) if library else None),
    )
    if not sfx_cfg.get("enabled", True):
        for item in motion["items"]:
            item.pop("sfx", None)
    else:
        if extra_sfx:
            motion["sfx"] = extra_sfx
        if auto_sfx and CHAPTER_SFX in library:
            motion["chapterSfx"] = CHAPTER_SFX
    # The end screen after the last word: room for YouTube's end-screen elements (8 s; `"endScreen": false` removes it).
    end = plan.get("endScreen", {})
    end_s = 0.0 if end is False else min(20.0, max(5.0, float((end or {}).get("seconds", 8) if isinstance(end, dict) else 8)))
    if end_s:
        motion["endScreenSeconds"] = end_s
    (project_dir / "out/motion.json").write_text(json.dumps(motion, indent=2) + "\n")
    return {
        "warnings": warnings,
        "hidden": hidden,
        "items": len(motion["items"]),
        "chapters": len(chapter_list),
        "fullRanges": len(layout_out.get("full", [])),
        "brolls": len({b["group"] for b in layout_out.get("brolls", [])}),
        "mode": mode,
        "durationS": round(p.END + seconds * len(chapter_list) + end_s, 2),
    }


# Phrases that thank the channel's members (English and Spanish), as runs of cut words.
MEMBER_PHRASES = [
    ("amazing", "people"), ("awesome", "people"), ("wonderful", "people"), ("incredible", "people"),
    ("my", "members"), ("our", "members"), ("channel", "members"), ("my", "supporters"), ("my", "patrons"),
    ("gente", "increíble"), ("personas", "increíbles"), ("mis", "miembros"), ("los", "miembros"),
]


def member_credits_seconds(n: int) -> float:
    """How long the credits stay up: long enough to read a scrolling list, never more than 16 s."""
    return min(16.0, max(7.0, 4.0 + 0.35 * n))


def _auto_member_credits(p: "Plan", plan: dict) -> dict | None:
    """`member-credits` where the creator thanks their members ("all these amazing people"), when the editor has the
    members' names and the plan has none (or did not turn them off with `"memberCredits": false`)."""
    members = plan.get("members") or []
    items = plan.get("items") or []
    if not members or plan.get("memberCredits") is False or any((it or {}).get("type") == "member-credits" for it in items):
        return None
    cut = p.cut
    norm = [w["w"].lower().strip(",.!?\"'“”¡¿") for w in cut]
    for k in range(len(cut) - 1):
        if (norm[k], norm[k + 1]) not in MEMBER_PHRASES:
            continue
        # Start at "all these amazing people" / "todas estas personas increíbles" when that is how it is said.
        while k > 0 and norm[k - 1] in ("all", "these", "this", "those", "todas", "todos", "estas", "estos", "esta"):
            k -= 1
        start = cut[k]["start"]
        end_t = start + member_credits_seconds(len(members))
        last = next((j for j in range(k + 1, len(cut)) if cut[j]["end"] >= end_t), len(cut) - 1)
        return {"id": "auto-member-credits", "type": "member-credits", "from": {"w": cut[k]["src_i"]},
                "to": {"w": cut[last]["src_i"]}, "side": "right"}
    return None


def _auto_name_tag(p: "Plan", plan: dict) -> dict | None:
    """A `name-tag` where the creator says "Hi, I'm <Name>" in the first minutes of the cut, unless the plan already
    has one (or turned it off with `"nameTag": false`). The name is shown as spoken ("Fixt", not the channel handle)."""
    if plan.get("nameTag") is False or any((it or {}).get("type") == "name-tag" for it in plan.get("items") or []):
        return None
    cut = p.cut
    for k, w in enumerate(cut[:-1]):
        if w["start"] > 180:
            break
        here = w["w"].lower().strip(",.!?\"'“”")
        nxt = cut[k + 1]["w"].strip(",.!?\"'“”")
        if here in ("i'm", "i’m") and nxt[:1].isupper() and nxt.lower() not in ("a", "an", "the", "going", "here", "so"):
            last = next((j for j in range(k + 1, len(cut)) if cut[j]["end"] >= cut[k]["start"] + 4.0), len(cut) - 1)
            return {"id": "auto-name-tag", "type": "name-tag", "from": {"w": cut[k]["src_i"]},
                    "to": {"w": cut[last]["src_i"]}, "name": nxt}
    return None


def theme_env(settings: dict, project: str | None = None) -> dict[str, str]:
    """`REMOTION_*` variables that `remotion/src/motion/theme.ts` reads at render time."""
    env = {}
    name = str(settings.get("channelName") or "").strip()
    if name:
        env["REMOTION_CHANNEL_NAME"] = name[:80]
    logo = str(settings.get("channelLogo") or "")
    if logo and project:
        env["REMOTION_CHANNEL_LOGO"] = f"{project}/{logo}"
    accent = str(settings.get("accent") or "")
    if len(accent) == 7 and accent.startswith("#"):
        env["REMOTION_ACCENT"] = accent
    accent2 = str(settings.get("accent2") or "")
    if len(accent2) == 7 and accent2.startswith("#"):
        env["REMOTION_ACCENT2"] = accent2
    font = valid_font(settings.get("font"))
    if font:
        env["REMOTION_FONT"] = font
    return env
