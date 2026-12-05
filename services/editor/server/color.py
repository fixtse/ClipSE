"""Per-file colour grades and before/after preview frames for the editor UI.

A grade belongs to a media file (the camera recording, each b-roll clip), not to an edit: it is stored by the file's
resolved path in `<data>/colors.json`, can be set before any edit exists, and every edit using the file renders it.

The filter maths lives in the engine (`engine/pipeline/vcut/color.py`) so a preview frame goes through exactly the same
chain as the cut. That module is stdlib-only and loaded by path, so the API never imports the heavy engine package.
"""
from __future__ import annotations

import functools
import importlib.util
import json
import subprocess
import threading
from pathlib import Path
from types import ModuleType
from typing import Any

from . import config
from .workspace import atomic_write


PREVIEW_WIDTH = 960
_store_lock = threading.Lock()


def _store_file() -> Path:
    return config.settings.data / "colors.json"


def _store() -> dict[str, dict]:
    path = _store_file()
    try:
        return json.loads(path.read_text()) if path.exists() else {}
    except json.JSONDecodeError:
        return {}


def key(path: Path | str) -> str:
    return str(Path(path).resolve())


def stored(path: Path | str | None) -> dict | None:
    """The saved grade for a file, or None (the automatic conversion only)."""
    return _store().get(key(path)) if path else None


def save(path: Path | str, color: object) -> tuple[dict, bool]:
    """Store a file's grade; returns it normalized and whether it changed."""
    normalized = engine().normalize(color)
    with _store_lock:
        data = _store()
        changed = data.get(key(path)) != normalized
        if changed:
            data[key(path)] = normalized
            _store_file().parent.mkdir(parents=True, exist_ok=True)
            atomic_write(_store_file(), json.dumps(data, indent=1))
    return normalized, changed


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
