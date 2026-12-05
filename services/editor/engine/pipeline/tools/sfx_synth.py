"""Synthesise the editor's default "techy" sound effects (original, procedurally generated, no samples or licences).

  python pipeline/tools/sfx_synth.py <out_dir>

Writes 48 kHz stereo 16-bit `.wav` files named `tech-*.wav`. The editor service copies any that are missing into
`projects/_assets/sfx/` (a file of the same name the user put there wins), then `assets.py sfx` indexes them.

  tech-whoosh-in    filtered-noise sweep up with a digital shimmer; peaks where a graphic lands
  tech-whoosh-out   the same sweep falling away; for graphics leaving
  tech-transition   whoosh into a glitchy hit; chapter cards and full-frame scenes
  tech-glitch       short bit-crushed stutter
  tech-hit          low digital impact; big numbers landing
  tech-blip         tiny UI blip
  tech-pop          bubbly pop; pop-up cards and list items
  tech-chirp        rising questioning chirp; question pop-ups
  tech-click        crisp button click
  tech-bell         notification bell; the subscribe animation
  tech-data         burst of data chatter; code and terminal scenes
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy import signal

SR = 48_000
RNG = np.random.default_rng(20261205)


def t_axis(seconds: float) -> np.ndarray:
    return np.arange(int(seconds * SR)) / SR


def env_adsr(n: int, attack: float, release: float, curve: float = 3.0) -> np.ndarray:
    """Swell for `attack` s, then an exponential-ish fall over the rest (`release` s)."""
    a = int(attack * SR)
    e = np.ones(n)
    if a:
        e[:a] = np.linspace(0, 1, a) ** 2
    r = n - a
    if r > 0:
        e[a:] = np.exp(-curve * np.linspace(0, 1, r)) * (1 - np.linspace(0, 1, r) ** 4)
    return e


def sweep_noise(seconds: float, f0: float, f1: float, q: float = 2.5, bands: int = 48) -> np.ndarray:
    """Noise through a band-pass whose centre glides f0 -> f1 (processed in short overlapping blocks)."""
    n = int(seconds * SR)
    noise = RNG.standard_normal(n + SR // 10)
    out = np.zeros(n)
    block = max(1, n // bands)
    win = np.hanning(block * 2)
    for k in range(0, n, block):
        pos = k / max(1, n - 1)
        fc = f0 * (f1 / f0) ** pos
        lo, hi = max(40.0, fc / (1 + 1 / q)), min(SR / 2 - 200, fc * (1 + 1 / q))
        sos = signal.butter(2, [lo, hi], btype="band", fs=SR, output="sos")
        seg = signal.sosfilt(sos, noise[k:k + block * 2 + 2000])[2000 - 2000:][: block * 2]
        seg = seg[: len(win)] * win[: len(seg)]
        end = min(n, k + len(seg))
        out[k:end] += seg[: end - k]
    return out / (np.abs(out).max() + 1e-9)


def chirp(seconds: float, f0: float, f1: float, method: str = "logarithmic") -> np.ndarray:
    return signal.chirp(t_axis(seconds), f0=f0, f1=f1, t1=seconds, method=method)


def crush(x: np.ndarray, bits: int = 5, hold: int = 6) -> np.ndarray:
    held = np.repeat(x[::hold], hold)[: len(x)]
    q = 2 ** (bits - 1)
    return np.round(held * q) / q


def stereo(x: np.ndarray, pan_from: float = 0.0, pan_to: float = 0.0, width: float = 0.0) -> np.ndarray:
    """Constant-power pan gliding pan_from -> pan_to (-1 left .. 1 right), plus a little Haas width."""
    pan = np.linspace(pan_from, pan_to, len(x))
    ang = (pan + 1) * np.pi / 4
    left, right = x * np.cos(ang), x * np.sin(ang)
    if width:
        d = int(width * SR)
        right = np.concatenate([np.zeros(d), right[:-d]]) if d else right
    return np.stack([left, right], axis=1) * np.sqrt(2)


def pad(x: np.ndarray, seconds: float) -> np.ndarray:
    return np.concatenate([x, np.zeros((int(seconds * SR),) + x.shape[1:])])


def mix(*parts: tuple[np.ndarray, float]) -> np.ndarray:
    n = max(len(p) for p, _ in parts)
    out = np.zeros(n)
    for p, at in parts:
        k = int(at * SR)
        m = min(n - k, len(p))
        out[k:k + m] += p[:m]
    return out


def normalize(x: np.ndarray, peak_db: float = -1.0) -> np.ndarray:
    return x * (10 ** (peak_db / 20)) / (np.abs(x).max() + 1e-9)


# ---------------------------------------------------------------- the sounds
def whoosh_in() -> np.ndarray:
    d = 0.55
    n = int(d * SR)
    air = sweep_noise(d, 250, 7000) * env_adsr(n, 0.36, d - 0.36, 6)
    shimmer = chirp(d, 900, 3200) * 0.18 * env_adsr(n, 0.34, d - 0.34, 9)
    sub = np.sin(2 * np.pi * np.cumsum(np.linspace(90, 55, n)) / SR) * env_adsr(n, 0.33, 0.2, 10) * 0.35
    return pad(stereo(normalize(air + shimmer + sub), -0.6, 0.5, 0.004), 0.05)


def whoosh_out() -> np.ndarray:
    d = 0.45
    n = int(d * SR)
    air = sweep_noise(d, 6000, 300) * env_adsr(n, 0.06, d - 0.06, 4)
    shimmer = chirp(d, 2800, 700) * 0.14 * env_adsr(n, 0.05, d - 0.05, 7)
    return pad(stereo(normalize(air + shimmer), 0.5, -0.6, 0.004), 0.05)


def glitch(seconds: float = 0.32) -> np.ndarray:
    n = int(seconds * SR)
    out = np.zeros(n)
    k = 0
    while k < n:
        seg = int(RNG.uniform(0.008, 0.035) * SR)
        f = RNG.choice([220, 330, 440, 660, 880, 1320, 1760, 2640])
        tt = np.arange(seg) / SR
        tone = signal.square(2 * np.pi * f * tt) * 0.5 + RNG.standard_normal(seg) * RNG.uniform(0.1, 0.6)
        if RNG.random() < 0.25:
            tone *= 0
        out[k:k + seg] = tone[: max(0, min(seg, n - k))]
        k += seg + int(RNG.uniform(0, 0.01) * SR)
    out = crush(out, 4, 5) * env_adsr(n, 0.004, seconds - 0.004, 2.5)
    return out


def tech_glitch() -> np.ndarray:
    return pad(stereo(normalize(glitch()), -0.3, 0.3, 0.003), 0.05)


def hit() -> np.ndarray:
    d = 0.6
    n = int(d * SR)
    body = np.sin(2 * np.pi * np.cumsum(np.geomspace(140, 42, n)) / SR) * np.exp(-6 * np.linspace(0, 1, n))
    crack = signal.sosfilt(signal.butter(2, 2500, "high", fs=SR, output="sos"), RNG.standard_normal(n)) * np.exp(-60 * np.linspace(0, 1, n))
    zap = chirp(0.12, 3000, 300) * np.exp(-np.linspace(0, 6, int(0.12 * SR)))
    return pad(stereo(normalize(mix((body, 0), (crack * 0.6, 0), (zap * 0.25, 0))), 0, 0, 0.003), 0.05)


def transition() -> np.ndarray:
    w = whoosh_in()[:, 0] + whoosh_in()[:, 1]
    g = glitch(0.22) * 0.55
    h = hit()[:, 0] * 0.8
    x = mix((w, 0), (g, 0.33), (h, 0.36))
    return pad(stereo(normalize(x), -0.4, 0.4, 0.004), 0.05)


def blip() -> np.ndarray:
    d = 0.11
    n = int(d * SR)
    tone = np.sin(2 * np.pi * np.cumsum(np.linspace(1700, 2500, n)) / SR) * np.exp(-28 * np.linspace(0, 1, n))
    tone += np.sin(2 * np.pi * 5000 * t_axis(d)) * np.exp(-80 * np.linspace(0, 1, n)) * 0.2
    return pad(stereo(normalize(tone)), 0.04)


def pop() -> np.ndarray:
    d = 0.2
    n = int(d * SR)
    body = np.sin(2 * np.pi * np.cumsum(np.geomspace(950, 260, n)) / SR) * np.exp(-14 * np.linspace(0, 1, n))
    tick = signal.sosfilt(signal.butter(2, 3000, "high", fs=SR, output="sos"), RNG.standard_normal(n)) * np.exp(-120 * np.linspace(0, 1, n))
    sparkle = np.sin(2 * np.pi * 3100 * t_axis(d)) * np.exp(-40 * np.linspace(0, 1, n)) * 0.15
    return pad(stereo(normalize(body + tick * 0.35 + sparkle)), 0.04)


def chirp_question() -> np.ndarray:
    d = 0.34
    n = int(d * SR)
    tt = t_axis(d)
    f = np.geomspace(520, 1500, n) * (1 + 0.03 * np.sin(2 * np.pi * 22 * tt))
    tone = np.sin(2 * np.pi * np.cumsum(f) / SR) + 0.3 * np.sin(2 * 2 * np.pi * np.cumsum(f) / SR)
    tone *= env_adsr(n, 0.03, d - 0.03, 3)
    second = blip()[:, 0] * 0.6
    return pad(stereo(normalize(mix((tone, 0), (second, 0.26))), -0.2, 0.2), 0.05)


def click() -> np.ndarray:
    d = 0.07
    n = int(d * SR)
    tick = signal.sosfilt(signal.butter(2, [2000, 9000], "band", fs=SR, output="sos"), RNG.standard_normal(n)) * np.exp(-90 * np.linspace(0, 1, n))
    knock = np.sin(2 * np.pi * 1400 * t_axis(d)) * np.exp(-60 * np.linspace(0, 1, n)) * 0.5
    release = np.zeros(int(0.06 * SR))
    up = tick[: int(0.02 * SR)] * 0.35
    return pad(stereo(normalize(np.concatenate([tick + knock, release, up]))), 0.03)


def bell() -> np.ndarray:
    d = 1.3
    n = int(d * SR)
    tt = t_axis(d)
    f0 = 1318.5
    partials = [(1.0, 1.0, 3.2), (2.76, 0.45, 5.0), (5.40, 0.25, 8.0), (8.93, 0.12, 12.0), (0.5, 0.2, 2.5)]
    tone = sum(a * np.sin(2 * np.pi * f0 * r * tt + RNG.uniform(0, 6.28)) * np.exp(-dcy * tt) for r, a, dcy in partials)
    strike = signal.sosfilt(signal.butter(2, 4000, "high", fs=SR, output="sos"), RNG.standard_normal(n)) * np.exp(-200 * tt) * 0.3
    second = np.zeros(n)
    k = int(0.16 * SR)
    second[k:] = tone[: n - k] * 0.55
    return pad(stereo(normalize((tone + second + strike) * np.minimum(1, tt / 0.002)), 0, 0, 0.006), 0.05)


def data() -> np.ndarray:
    d = 0.42
    n = int(d * SR)
    out = np.zeros(n)
    k = 0
    while k < n:
        seg = int(0.022 * SR)
        f = RNG.choice([1200, 1600, 2000, 2400, 3200])
        tt = np.arange(seg) / SR
        out[k:k + seg] = (np.sin(2 * np.pi * f * tt) * np.exp(-50 * tt))[: max(0, min(seg, n - k))] * RNG.uniform(0.4, 1)
        k += seg + int(RNG.uniform(0.004, 0.02) * SR)
    out = crush(out, 6, 2) * env_adsr(n, 0.01, d - 0.01, 1.5)
    return pad(stereo(normalize(out), -0.2, 0.2, 0.002), 0.04)


SOUNDS = {
    "tech-whoosh-in": whoosh_in,
    "tech-whoosh-out": whoosh_out,
    "tech-transition": transition,
    "tech-glitch": tech_glitch,
    "tech-hit": hit,
    "tech-blip": blip,
    "tech-pop": pop,
    "tech-chirp": chirp_question,
    "tech-click": click,
    "tech-bell": bell,
    "tech-data": data,
}


def main(out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    for name, make in SOUNDS.items():
        x = make()
        x = np.clip(x * (10 ** (-1 / 20)) / (np.abs(x).max() + 1e-9), -1, 1)
        sf.write(out / f"{name}.wav", x.astype(np.float32), SR, subtype="PCM_16")
        print(f"{name:18s} {len(x) / SR:.2f}s")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    main(Path(sys.argv[1]))
