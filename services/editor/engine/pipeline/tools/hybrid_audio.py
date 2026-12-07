"""Mix `Final`'s soundtrack in NumPy in seconds (voice per chapter segment + optional `audioClips` +
optional chapter card SFX + optional motion SFX + optional ducked music bed).

Gracefully skips SFX or music when `projects/_assets/sfx/library.json` or music beds are not present.
"""
from __future__ import annotations

import argparse
import json
import math
import subprocess
from pathlib import Path

import numpy as np
import soundfile as sf

SR = 48000
jsround = lambda x: math.floor(x + 0.5)


def decode(p: Path) -> np.ndarray:
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(p), "-map", "0:a:0", "-ac", "2", "-ar", str(SR),
                          "-f", "f32le", "-"], capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.float32).reshape(-1, 2).copy()


def interp(x: float, a: float, b: float, ya: float, yb: float) -> float:
    if x <= a:
        return ya
    if x >= b:
        return yb
    return ya + (yb - ya) * (x - a) / (b - a)


def music_gain(t: float, total: float, speech, cards, lufs: float, gain_db: float, fade_in=True, fade_out=True) -> float:
    db = lambda x: 10 ** (x / 20)
    norm = db(-20 - lufs + gain_db)
    if any(t >= a - 0.1 and t <= b + 0.1 for a, b in cards):
        return norm * db(-12)
    duck = 0.0
    for a, b in speech:
        if t >= a - 0.15 and t <= b:
            duck = 1.0
            break
        if t < a - 0.15:
            duck = max(duck, interp(a - t, 0.15, 0.45, 1, 0))
            break
        if t > b:
            duck = max(duck, interp(t - b, 0, 0.6, 1, 0))
    level = -17 + (-22 - -17) * duck
    fi = min(1.0, t / 1.5) if fade_in else 1.0
    fo = interp(t, total - 3, total, 1, 0) if fade_out else 1.0
    return norm * db(level) * fi * fo


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("project")
    ap.add_argument("--motion", default="motion.json")
    ap.add_argument("--out", default="")
    ap.add_argument("--music-from", type=float, default=0.0)
    ap.add_argument("--no-fade-in", action="store_true")
    ap.add_argument("--no-fade-out", action="store_true")
    ap.add_argument("--card-after", action="store_true")
    ap.add_argument("--smooth-music", action="store_true")
    ap.add_argument("--block", type=int, default=4096)
    a = ap.parse_args()

    root = Path("projects")
    P = root / a.project / "out"
    edl = json.loads((P / "edl.json").read_text())
    plan = json.loads((P / a.motion).read_text()) if (P / a.motion).exists() else {"items": []}
    words = json.loads((P / "transcript_cut.json").read_text())["words"]
    lib_path = root / "_assets/sfx/library.json"
    lib = json.loads(lib_path.read_text()) if lib_path.exists() else {}
    fps = edl["fps_float"]
    spf = round(SR / fps)
    total_cut = edl["out_frames"]
    by_src = {w["src_i"]: w for w in words}

    def tref(r):
        if isinstance(r, (int, float)):
            return float(r)
        w = by_src.get(r["w"]) or next((x for x in words if x["src_i"] > r["w"]), words[-1])
        return (w["end"] if r.get("end") else w["start"]) + r.get("pad", 0)

    card_frames = jsround(plan.get("chapterSeconds", 2) * fps)
    chapters = sorted(jsround(tref(c["at"]) * fps) for c in plan.get("chapters", []))
    bounds = [0] + chapters + [total_cut]
    segs = [(bounds[i], bounds[i + 1]) for i in range(len(bounds) - 1)]
    # The end screen after the last word: no voice, the music plays on and fades out with the video.
    total = total_cut + len(chapters) * card_frames + jsround(plan.get("endScreenSeconds", 0) * fps)
    out = np.zeros((total * spf, 2), np.float32)

    # 1. Voice per chapter segment
    voice = decode(P / "talking_cut.mp4")
    seg_final0 = []
    for i, (s, e) in enumerate(segs):
        f0 = s + i * card_frames
        seg_final0.append(f0)
        src = voice[s * spf: e * spf]
        out[f0 * spf: f0 * spf + len(src)] += src

    lay_p = P / "layout.json"
    for c in (json.loads(lay_p.read_text()).get("audioClips", []) if lay_p.exists() else []):
        clip_path = root / a.project / c["src"]
        if not clip_path.exists():
            continue
        f_from, f_to = jsround(c["from"] * fps), jsround(c["to"] * fps)
        i = next(k for k, (s, e) in enumerate(segs) if s <= f_from < e or k == len(segs) - 1)
        clip = decode(clip_path)[jsround(c.get("srcStart", 0) * fps) * spf:][: (f_to - f_from) * spf]
        f0 = (f_from + i * card_frames) * spf
        out[f0: f0 + len(clip)] += clip[: len(out) - f0] * (10 ** (c.get("gainDb", 0) / 20))

    # 2. Chapter card SFX (only if present in sfx library)
    card_sfx_name = plan.get("chapterSfx", "whoosh_transition")
    if len(segs) > 1 and card_sfx_name in lib and (root / lib[card_sfx_name]["file"]).exists():
        sfx_base = plan.get("sfxVolume", 0.0155)
        wh_full = decode(root / lib[card_sfx_name]["file"])
        offset_samp = min(jsround(0.6 * fps) * spf, max(0, len(wh_full) - card_frames * spf))
        wh = wh_full[offset_samp:][: card_frames * spf]
        for i in range(1, len(segs)):
            c0 = (seg_final0[i] - card_frames) * spf
            out[c0: c0 + len(wh)] += wh * sfx_base * 0.9

    # 3. SFX events (only sounds present in library.json)
    base = plan.get("sfxVolume", 0.0155)
    cache: dict[str, np.ndarray] = {}
    # Graphics' own sounds plus plan-level ones (b-roll transitions), like `SfxTrack` in the Remotion renders.
    events = [ev for it in plan.get("items", []) for ev in it.get("sfx", [])] + list(plan.get("sfx", []))
    for ev in events:
        L = lib.get(ev["name"])
        if not L or not (root / L["file"]).exists():
            continue
        x = cache.setdefault(ev["name"], decode(root / L["file"]))
        start = tref(ev["at"]) - (L["peak_at"] if ev.get("hit") else 0)
        fr = jsround(start * fps)
        x_scaled = x[: (math.ceil(L["duration"] * fps) + 2) * spf] * (base * ev.get("vol", 1) * 10 ** (L.get("trim_db", 0) / 20))
        for i, (s, e) in enumerate(segs):
            a0, a1 = max(fr * spf, s * spf), min(fr * spf + len(x_scaled), e * spf)
            if a1 <= a0:
                continue
            d0 = (seg_final0[i] - s) * spf + a0
            out[d0: d0 + (a1 - a0)] += x_scaled[a0 - fr * spf: a1 - fr * spf]

    # 4. Ducked music bed (only if configured and file exists)
    m = plan.get("music")
    if m and (root / m["file"]).exists():
        shift = lambda cs: cs + sum(1 for c in chapters if c <= cs * fps + 0.5) * card_frames / fps
        speech = []
        for w in words:
            s_, e_ = shift(w["start"]), shift(w["end"])
            if speech and s_ - speech[-1][1] < 0.45:
                speech[-1][1] = e_
            else:
                speech.append([s_, e_])
        cards = [((c + i * card_frames) / fps, (c + i * card_frames) / fps + card_frames / fps) for i, c in enumerate(chapters)]
        if a.card_after:
            cards.append((total / fps, (total + card_frames) / fps))
        mus = decode(root / m["file"])[jsround(a.music_from * fps) * spf:][: total * spf]
        g = np.array([music_gain(F / fps, total / fps, speech, cards, m["lufs"], m.get("gainDb", 0),
                                 not a.no_fade_in, not a.no_fade_out) for F in range(total)])
        if a.smooth_music:
            gs = np.repeat(g, spf)[: len(mus)]
        else:
            q = np.array([float(f"{math.floor(v * 97 + 0.5) / 97:.3f}") for v in g] + [0.0])
            blk = np.arange(len(mus)) // a.block * a.block
            gs = q[np.minimum(np.floor(blk / SR * fps + 0.5).astype(int), len(q) - 1)]
        out[: len(mus)] += mus * gs[:, None].astype(np.float32)

    dst = Path(a.out) if a.out else P / "hybrid" / "audio.wav"
    dst.parent.mkdir(exist_ok=True)
    sf.write(str(dst), out, SR, subtype="FLOAT")
    print(f"[audio] {total} frames, {len(out) / SR:.2f} s, peak {20 * np.log10(np.abs(out).max() + 1e-12):.1f} dBFS -> {dst}")


if __name__ == "__main__":
    main()
