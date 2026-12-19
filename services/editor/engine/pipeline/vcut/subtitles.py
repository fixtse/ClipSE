"""Transcribe the rendered final video (`vcut subtitles`) -> `out/transcript_render.json`, the words its SRT is made of.

Times come from the final file itself. Whisper misspells product names, so words are checked against the cut's own
transcript (`out/transcript_cut.json`, transcribed with the project's names) and against the script when there is one.
"""
from __future__ import annotations

import difflib
import logging
import re
from pathlib import Path
from statistics import median

from . import audio, hw
from .common import Project, load_editor_config, load_json, norm_token, save_json

SR = 16000
OUT = "transcript_render.json"
SAME_WORD = 65  # letter similarity (0-100) from which a differing stretch is the same words spelled another way
MAX_DRIFT = 0.25  # seconds a word may be away from its time in the cut
MAX_STRETCH = 5  # words; a longer stretch that differs was said another way, not misspelled


def _tokens(words: list[dict]) -> list[str]:
    return [norm_token(w["w"]) for w in words]


def _similar(a: list[dict], b: list[dict]) -> bool:
    x, y = "".join(_tokens(a)), "".join(_tokens(b))
    return 100 * difflib.SequenceMatcher(None, x, y, autojunk=False).ratio() >= SAME_WORD


def _misspelled(said: list[dict], spelled: list[dict], names: set[str]) -> bool:
    """Both are the same words and `spelled` is the better writing of them."""
    a, b = _tokens(said), _tokens(spelled)
    if not _similar(said, spelled) or (len(said) == 1 and a[0] in names):
        return False
    if "".join(a) != "".join(b):
        return True
    # Only the spaces differ: join a name ("open nextion"), but never across a sentence or into a typo ("you r").
    if len(spelled) < len(said):
        return not any(w["w"][-1:] in ".,!?" for w in said[:-1])
    return len(spelled) > len(said) and min(map(len, b)) > 1


def script_words(text: str) -> list[dict]:
    """The script's words: no quotes or emphasis marks, and dashes or commas always separate words."""
    return [{"w": w} for w in re.sub(r"[—–]|,(?=[^\W\d])", lambda m: ", " if m[0] == "," else " ", re.sub(r'["“”*_]', "", text)).split()]


def _respell(said: list[dict], spelled: list[dict]) -> list[dict]:
    """`spelled`'s words at the times of `said`, ending with the punctuation that was heard."""
    end = said[-1]["w"]
    last = spelled[-1]["w"].rstrip(".,!?;:") + end[len(end.rstrip(".,!?;:")):]
    spelled = [*spelled[:-1], {"w": last}]
    if len(said) == len(spelled):
        return [{**h, "w": k["w"]} for h, k in zip(said, spelled)]
    # Another number of words ("open nextion" / "OpenNextion"): share the stretch by letters.
    start, total = said[0]["start"], said[-1]["end"] - said[0]["start"]
    letters, done, out = sum(len(k["w"]) for k in spelled), 0, []
    for k in spelled:
        a = start + total * done / letters
        done += len(k["w"])
        out.append({"w": k["w"], "start": round(a, 3), "end": round(start + total * done / letters, 3)})
    return out


def fix_spelling(heard: list[dict], known: list[dict], script: list[dict] | None = None,
                 names: set[str] = frozenset()) -> list[dict]:
    """`heard`, with the words of `known` (another transcript of the same speech, or the script) where both say the
    same thing. With a `script`, it decides which of two transcripts is right when only one of them matches it.
    `names` are the project's one-word names (normalized): heard exactly, they are kept."""
    a, b = _tokens(heard), _tokens(known)
    text = f" {' '.join(t for t in _tokens(script or []) if t)} "

    def scripted(before: list[str], words: list[str], after: list[str]) -> bool:
        """The words are in the script next to the same word as here, on either side."""
        mid = " ".join(t for t in words if t)
        return bool(mid) and ((bool(before) and f" {before[-1]} {mid} " in text) or (bool(after) and f" {mid} {after[0]} " in text))

    out: list[dict] = []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        said, spelled = heard[i1:i2], known[j1:j2]
        use_known = False
        if op == "replace" and max(len(said), len(spelled)) <= MAX_STRETCH:
            in_heard = scripted(a[:i1], a[i1:i2], a[i2:])
            in_known = scripted(b[:j1], b[j1:j2], b[j2:])
            use_known = in_known if in_heard != in_known else _misspelled(said, spelled, names)
        out += _respell(said, spelled) if use_known else said
    return out


def fix_times(heard: list[dict], cut: list[dict]) -> list[dict]:
    """Alignment misplaces numbers and stretches a word into the silence after it. Where a word's time jumps away from
    the cut's, next to words that agree, use the cut's (moved by the same offset: chapter cards insert seconds)."""
    out = [dict(w) for w in heard]
    pairs = [(m.a + q, m.b + q) for m in difflib.SequenceMatcher(None, _tokens(heard), _tokens(cut), autojunk=False).get_matching_blocks()
             for q in range(m.size)]
    offsets = [heard[i]["start"] - cut[j]["start"] for i, j in pairs]
    for n, (i, j) in enumerate(pairs):
        offset = median(offsets[max(0, n - 7):n + 8])
        start, end = cut[j]["start"] + offset, cut[j]["end"] + offset
        if abs(out[i]["start"] - start) > MAX_DRIFT or abs(out[i]["end"] - end) > MAX_DRIFT:
            out[i].update(start=round(start, 3), end=round(end, 3))
    for a, b in zip(out, out[1:]):  # words stay in order
        b["start"] = max(b["start"], a["start"])
        a["end"] = max(a["start"], min(a["end"], b["start"]))
        b["end"] = max(b["end"], b["start"])
    return out


def correct(heard: list[dict], cut: list[dict], script: str = "", names: set[str] = frozenset()) -> list[dict]:
    lines = script_words(script)
    words = fix_spelling(fix_times(heard, cut), lines, names=names)
    return fix_spelling(fix_spelling(words, cut, lines, names), lines, names=names)


def _names(project: Project) -> set[str]:
    f = project.dir / "names.txt"
    return {norm_token(n) for n in (f.read_text().splitlines() if f.exists() else []) if len(n.split()) == 1}


def subtitles(project: Project, src: Path, model_name: str = "large-v3", language: str | None = None,
              script: Path | None = None) -> dict:
    import whisperx

    from .transcribe import _fill_missing_times, _flatten

    hw.keep_awake()
    logging.getLogger("whisperx").setLevel(logging.WARNING)
    lang = language or load_editor_config().get("language") or "en"
    wav = project.work / "render16k.wav"
    audio.extract(src, wav, SR, mono=True)
    try:
        samples, _ = audio.load_mono(wav)
    finally:
        wav.unlink(missing_ok=True)
    dev, compute_type = hw.asr_device()
    print(f"[subtitles] transcribing {len(samples) / SR / 60:.1f} min of the final video ({dev})…", flush=True)
    model = whisperx.load_model(model_name, dev, compute_type=compute_type, language=lang,
                                asr_options={"condition_on_previous_text": False})
    result = model.transcribe(samples, batch_size=8, chunk_size=15, language=lang)
    print("[subtitles] aligning words…", flush=True)
    align_dev = hw.align_device()
    align_model, meta = whisperx.load_align_model(language_code=lang, device=align_dev)
    words = _flatten(whisperx.align(result["segments"], align_model, meta, samples, align_dev))
    _fill_missing_times(words)
    heard = [{"w": w["w"], "start": round(float(w["start"]), 3), "end": round(float(w["end"]), 3)}
             for w in words if w.get("start") is not None]
    if not heard:
        raise SystemExit("No speech was found in the final video")
    cut = project.out / "transcript_cut.json"
    out = {"language": lang, "words": correct(heard, load_json(cut)["words"] if cut.exists() else [],
                                             script.read_text() if script else "", _names(project))}
    save_json(project.out / OUT, out)
    print(f"[subtitles] {len(out['words'])} words -> {project.out / OUT}", flush=True)
    return out
