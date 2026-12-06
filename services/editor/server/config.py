"""Editor service settings, read once from the environment."""
from __future__ import annotations

import os
import shutil
import sys
from dataclasses import dataclass, field
from pathlib import Path


def _paths(value: str) -> list[Path]:
    return [Path(p).expanduser().resolve() for p in value.split(":") if p.strip()]


@dataclass(frozen=True)
class Settings:
    engine: Path
    data: Path
    token: str
    media_roots: list[Path] = field(default_factory=list)
    export_roots: list[Path] = field(default_factory=list)
    python: str = sys.executable
    remotion_gl: str = "swangle"

    @property
    def projects(self) -> Path:
        # The engine resolves `projects/` relative to its own folder; the Docker image links it to the data volume.
        return self.engine / "projects"


def load() -> Settings:
    engine = Path(os.environ.get("CLIPSE_EDITOR_ENGINE_DIR", Path(__file__).resolve().parents[1] / "engine")).resolve()
    data = Path(os.environ.get("CLIPSE_EDITOR_DATA_DIR", engine / "projects")).resolve()
    media = _paths(os.environ.get("CLIPSE_EDITOR_MEDIA_ROOTS", ""))
    export = _paths(os.environ.get("CLIPSE_EDITOR_EXPORT_ROOTS", "")) or media
    return Settings(
        engine=engine,
        data=data,
        token=os.environ.get("CLIPSE_EDITOR_TOKEN", ""),
        media_roots=media,
        export_roots=export,
        python=os.environ.get("VCUT_PYTHON", sys.executable),
        remotion_gl=_gl(os.environ.get("REMOTION_GL", "auto")),
    )


def _gl(value: str) -> str:
    """Chrome's GL backend for Remotion. `auto`: the GPU (`angle-egl`) when an Nvidia GPU is visible, else `swangle`."""
    if value and value != "auto":
        return value
    return "angle-egl" if Path("/dev/nvidiactl").exists() or shutil.which("nvidia-smi") else "swangle"


settings = load()
