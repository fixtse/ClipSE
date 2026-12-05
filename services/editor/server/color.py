"""Camera colour settings and before/after preview frames for the editor UI.

The filter maths lives in the engine (`engine/pipeline/vcut/color.py`) so a preview frame goes through exactly the same
chain as the cut. That module is stdlib-only and loaded by path, so the API never imports the heavy engine package.
"""
from __future__ import annotations

import functools
import importlib.util
import subprocess
from pathlib import Path
from types import ModuleType
from typing import Any


PREVIEW_WIDTH = 960


@functools.cache
def engine() -> ModuleType:
    # Next to this package (/opt/editor/{server,engine} in the image), not CLIPSE_EDITOR_ENGINE_DIR: tests point that
    # at a scratch engine folder.
    path = Path(__file__).resolve().parents[1] / "engine/pipeline/vcut/color.py"
    spec = importlib.util.spec_from_file_location("clipse_editor_vcut_color", path)
    assert spec and spec.loader, path
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@functools.lru_cache(maxsize=32)
def duration(src: str) -> float:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", src],
                         capture_output=True, text=True).stdout.strip()
    try:
        return float(out)
    except ValueError:
        return 0.0


def describe(src: Path | None, color: object) -> dict[str, Any]:
    c = engine()
    return {
        "color": c.normalize(color),
        "defaults": c.DEFAULTS,
        "limits": {k: list(v) for k, v in c.LIMITS.items()},
        "curves": list(c.CURVES),
        "presets": c.PRESETS,
        "hdr": bool(src and c.is_hdr(src)),
        "durationS": round(duration(str(src)), 2) if src else 0.0,
    }


def preview(src: Path, at: float, color: object) -> bytes:
    """One JPEG frame of the camera at `at` seconds with `color` applied (None = the automatic defaults only)."""
    c = engine()
    total = duration(str(src))
    at = max(0.0, min(at, total - 0.5 if total > 1 else 0.0))
    # Downscale first: the preview only needs ~1K pixels and the HDR conversion is float maths per pixel.
    vf = f"scale={PREVIEW_WIDTH}:-2:flags=bilinear,{c.camera_filter(src, c.normalize(color))}format=yuv420p"
    r = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{at:.3f}", "-i", str(src), "-frames:v", "1", "-an",
                        "-vf", vf, "-f", "image2pipe", "-c:v", "mjpeg", "-q:v", "3", "-strict", "unofficial", "pipe:1"],
                       capture_output=True, timeout=60)
    if r.returncode != 0 or not r.stdout:
        raise RuntimeError((r.stderr.decode(errors="replace") or "ffmpeg produced no frame")[-400:])
    return r.stdout
