"""Per-edit workspace: `projects/<id>/` in the engine layout plus `edit.json` holding the service's state."""
from __future__ import annotations

import json
import os
import re
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Callable, Iterator

from .config import Settings

ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
ROLES = ("talking", "screen", "audio")

# What each stage's output depends on. A stage is stale once any of these revisions moved past the one it used.
DEPENDS: dict[str, tuple[str, ...]] = {
    "prepare": ("inputs",),
    "build": ("inputs", "decisions", "color"),
    "visuals": ("inputs", "decisions"),
    "draft": ("inputs", "decisions", "color", "visuals", "plan"),
    "final": ("inputs", "decisions", "color", "visuals", "plan"),
    "export": ("inputs", "decisions", "color", "visuals", "plan"),
    "resolve": ("inputs", "decisions", "color", "visuals", "plan"),
}

_locks: dict[str, threading.RLock] = {}
_locks_guard = threading.Lock()


class EditError(Exception):
    """A request the edit cannot satisfy in its current state (HTTP 409/400)."""

    def __init__(self, message: str, status: int = 409):
        super().__init__(message)
        self.status = status


def now() -> float:
    return round(time.time(), 3)


def within(path: Path, roots: list[Path]) -> bool:
    real = path.resolve()
    return any(real == root or root in real.parents for root in roots)


def checked_media(value: str, roots: list[Path]) -> Path:
    path = Path(value)
    if not path.is_absolute():
        raise EditError(f"Media paths must be absolute: {value}", 400)
    if not roots:
        raise EditError("CLIPSE_EDITOR_MEDIA_ROOTS is not configured on the editor service", 400)
    if not within(path, roots):
        raise EditError(f"{value} is outside the editor's media folders", 400)
    if not path.resolve().is_file():
        raise EditError(f"File not found on the editor service: {value}", 400)
    return path.resolve()


def atomic_write(path: Path, text: str) -> None:
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.write_text(text)
    tmp.replace(path)


class Workspace:
    def __init__(self, settings: Settings, edit_id: str):
        if not ID_RE.match(edit_id):
            raise EditError("Edit ids use letters, digits, '-' and '_' (max 64)", 400)
        self.settings = settings
        self.id = edit_id
        self.dir = settings.projects / edit_id
        with _locks_guard:
            self._lock = _locks.setdefault(edit_id, threading.RLock())

    # ------------------------------------------------------------------ paths
    @property
    def state_path(self) -> Path:
        return self.dir / "edit.json"

    @property
    def work(self) -> Path:
        return self.dir / "work"

    @property
    def out(self) -> Path:
        return self.dir / "out"

    def file(self, rel: str) -> Path:
        """A file inside the workspace (never in `inputs/`, never escaping it)."""
        target = (self.dir / rel).resolve()
        root = self.dir.resolve()
        if root not in target.parents or target.relative_to(root).parts[0] in ("inputs",):
            raise EditError("File is outside the edit workspace", 404)
        return target

    def exists(self) -> bool:
        return self.state_path.exists()

    # ------------------------------------------------------------------ state
    def load(self) -> dict[str, Any]:
        if not self.exists():
            raise EditError("Edit not found", 404)
        return json.loads(self.state_path.read_text())

    def save(self, state: dict[str, Any]) -> None:
        state["updatedAt"] = now()
        atomic_write(self.state_path, json.dumps(state, indent=2, ensure_ascii=False))

    @contextmanager
    def mutate(self) -> Iterator[dict[str, Any]]:
        with self._lock:
            state = self.load()
            yield state
            self.save(state)

    def update(self, fn: Callable[[dict[str, Any]], None]) -> dict[str, Any]:
        with self.mutate() as state:
            fn(state)
        return state

    # ------------------------------------------------------------------ helpers
    def json(self, rel: str, default: Any = None) -> Any:
        path = self.dir / rel
        if not path.exists():
            return default
        return json.loads(path.read_text())

    def text(self, rel: str, limit: int = 400_000) -> str | None:
        path = self.dir / rel
        if not path.exists():
            return None
        return path.read_text(errors="replace")[:limit]


def new_state(edit_id: str) -> dict[str, Any]:
    t = now()
    return {
        "id": edit_id,
        "title": edit_id,
        "inputs": {},
        "language": "en",
        "names": [],
        "settings": {},
        "revs": {"inputs": 0, "decisions": 0, "color": 0, "visuals": 0, "plan": 0},
        "stages": {},
        "job": None,
        "outputs": {"drafts": [], "final": None, "shorts": {}, "exports": []},
        "createdAt": t,
        "updatedAt": t,
    }


def bump(state: dict[str, Any], *keys: str) -> None:
    for key in keys:
        state["revs"][key] = state["revs"].get(key, 0) + 1


def stage_done(state: dict[str, Any], name: str, **extra: Any) -> None:
    deps = DEPENDS.get(name, ())
    state["stages"][name] = {
        "status": "done",
        "at": now(),
        "revs": {k: state["revs"].get(k, 0) for k in deps},
        **extra,
    }


def stage_failed(state: dict[str, Any], name: str, error: str) -> None:
    prev = state["stages"].get(name) or {}
    state["stages"][name] = {**prev, "status": "failed", "at": now(), "error": error[-2000:]}


def stage_view(state: dict[str, Any]) -> dict[str, Any]:
    """Stages with a `stale` flag computed from the revisions each stage used."""
    out = {}
    for name, rec in state["stages"].items():
        used = rec.get("revs") or {}
        stale = rec.get("status") == "done" and any(used.get(k, 0) != state["revs"].get(k, 0) for k in used)
        out[name] = {**rec, "stale": stale}
    return out


def link_inputs(ws: Workspace, inputs: dict[str, Path]) -> None:
    """Symlink the read-only originals into `inputs/` exactly like `vcut link` does."""
    folder = ws.dir / "inputs"
    folder.mkdir(parents=True, exist_ok=True)
    for old in folder.iterdir():
        if old.is_symlink():
            old.unlink()
        else:
            raise EditError(f"{old.name} in inputs/ is a real file; refusing to touch it", 500)
    for role, src in inputs.items():
        os.symlink(src, folder / f"{role}{src.suffix.lower()}")
