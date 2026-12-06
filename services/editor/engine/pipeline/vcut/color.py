"""Camera colour: HDR -> SDR tone mapping plus a simple grade (saturation, contrast, brightness, gamma, warmth).

Shared by the renderer (`render.py`) and the editor service's colour preview, so the preview frame is produced by
exactly the same filter chain as the cut. Settings arrive as JSON in `VCUT_COLOR` (see `normalize`); stdlib only.
"""
from __future__ import annotations

import functools
import json
import os
import subprocess
from pathlib import Path

# Phones record HLG by default (Galaxy, iPhone, Pixel), some cameras PQ. Untreated they look flat and pale.
HDR_TRANSFERS = {"arib-std-b67", "smpte2084"}

# Hable (filmic) rolls bright skin off smoothly; Mobius keeps more punch but burns faces lit close to a lamp/window.
CURVES = {"hable": "hable", "mobius": "mobius:param=0.3", "reinhard": "reinhard", "clip": "clip"}

# `peak` (nominal peak luminance for the HDR conversion, in nits: higher = darker, softer highlights) only applies to
# HDR sources; the rest is a grade applied to the camera whatever its source.
DEFAULTS: dict[str, float | str] = {
    "curve": "hable", "peak": 150, "saturation": 1.0, "contrast": 1.0, "brightness": 0.0, "gamma": 1.0, "warmth": 0.0,
    "punch": 0.0, "coolShadows": 0.0,
}
LIMITS: dict[str, tuple[float, float]] = {
    "peak": (50, 400), "saturation": (0.0, 2.0), "contrast": (0.5, 1.8), "brightness": (-0.25, 0.25),
    "gamma": (0.6, 1.6), "warmth": (-1.0, 1.0), "punch": (0.0, 1.0), "coolShadows": (0.0, 1.0),
}
# Ready-made looks for the UI. "cinematic" matches a moody desk-setup reference: S-curve (deeper shadows, richer mids,
# softer highlights), slightly cool shadows, a touch brighter and more saturated.
PRESETS: dict[str, dict[str, float | str]] = {
    "natural": dict(DEFAULTS),
    "cinematic": {**DEFAULTS, "punch": 1.0, "coolShadows": 1.0, "brightness": 0.02, "saturation": 1.25},
}
# HLG phone footage is mastered vivid; at saturation 1.0 the converted image reads as over-saturated on SDR screens.
HDR_SATURATION = 0.85


def normalize(raw: object) -> dict[str, float | str]:
    """Clamp untrusted settings to the supported ranges, filling in defaults."""
    src = raw if isinstance(raw, dict) else {}
    out: dict[str, float | str] = dict(DEFAULTS)
    if src.get("curve") in CURVES:
        out["curve"] = src["curve"]
    for key, (lo, hi) in LIMITS.items():
        try:
            value = float(src[key])
        except (KeyError, TypeError, ValueError):
            continue
        if value == value:  # not NaN
            out[key] = round(min(hi, max(lo, value)), 3)
    return out


def from_env() -> dict[str, float | str]:
    try:
        return normalize(json.loads(os.environ.get("VCUT_COLOR") or "{}"))
    except json.JSONDecodeError:
        return dict(DEFAULTS)


@functools.lru_cache(maxsize=64)
def _transfer(src: str) -> str:
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=color_transfer",
                          "-of", "csv=p=0", src], capture_output=True, text=True).stdout.strip()
    return out.split(",")[0] if out else ""


def is_hdr(src: Path | str) -> bool:
    return _transfer(str(Path(src).resolve())) in HDR_TRANSFERS


# The same conversion on the GPU (libplacebo on Vulkan; needs `-init_hw_device vulkan=vk -filter_hw_device vk`), about
# 3x faster. Only for the default curve and peak, where it was checked to match the CPU chain (same brightness, ~35 dB
# PSNR on HLG phone footage); libplacebo's perceptual gamut mapping already gives the HDR_SATURATION look.
GPU_TONEMAP = ("format=yuv420p10le,hwupload,libplacebo=colorspace=bt709:color_primaries=bt709:color_trc=bt709:range=tv:"
               "tonemapping=hable:peak_detect=0:format=yuv420p10le,hwdownload,format=yuv420p10le,")


def gpu_tone_ok(color: dict | None = None) -> bool:
    c = normalize(color if color is not None else from_env())
    return c["curve"] == DEFAULTS["curve"] and c["peak"] == DEFAULTS["peak"]


def tone_filter(src: Path | str, color: dict | None = None, gpu: bool = False) -> str:
    """Filter prefix (ending in a comma) converting an HDR source to SDR BT.709, or "" for SDR sources.
    The converted frames are tagged BT.709, so a working copy made from an HDR source is never converted twice.
    `gpu` uses the libplacebo chain when the settings allow it (see `GPU_TONEMAP`)."""
    if not is_hdr(src):
        return ""
    c = normalize(color if color is not None else from_env())
    if gpu and gpu_tone_ok(c):
        return GPU_TONEMAP
    return (f"zscale=t=linear:npl={c['peak']:g},format=gbrpf32le,zscale=p=bt709,tonemap={CURVES[str(c['curve'])]}:desat=0,"
            f"zscale=t=bt709:m=bt709:r=tv,format=yuv444p10le,eq=saturation={HDR_SATURATION},")


def grade_filter(color: dict | None = None) -> str:
    """Filter prefix (ending in a comma) for the creative grade, or "" when it is neutral."""
    c = normalize(color if color is not None else from_env())
    parts = []
    p, cool = float(c["punch"]), float(c["coolShadows"])
    if p or cool:
        # Gentle S-curve that never lowers the white point (pulling whites down reads as a muddy, "burned" image).
        master = f"0/0 0.25/{0.25 - 0.04 * p:.4f} 0.75/{0.75 + 0.02 * p:.4f} 1/1"
        blue = f":blue='0/{0.03 * cool:.4f} 0.5/0.5 1/{1 - 0.02 * cool:.4f}'" if cool else ""
        parts.append(f"curves=master='{master}'{blue}")
    eq = {k: c[k] for k in ("saturation", "contrast", "brightness", "gamma") if c[k] != DEFAULTS[k]}
    if eq:
        parts.append("eq=" + ":".join(f"{k}={v:g}" for k, v in eq.items()))
    w = float(c["warmth"])
    if w:
        shift = f"{w * 0.035:g}*maxval"  # warmer = less blue difference, more red difference
        parts.append(f"lutyuv=u=clipval-{shift}:v=clipval+{shift}")
    return "".join(p + "," for p in parts)


def camera_filter(src: Path | str, color: dict | None = None, gpu: bool = False) -> str:
    """Tone mapping (HDR only) followed by the grade: the full colour treatment for the camera."""
    return tone_filter(src, color, gpu) + grade_filter(color)
