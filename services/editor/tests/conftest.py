import importlib
import json
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "engine" / "pipeline"))

TEXT = ("Hi I'm Sam. Today we build a cutter. Today we build a video cutter. First we sync the audio. "
        "Then we cut the retakes. Finally we render the draft. Thanks for watching.").split()


def make_words(start: float = 0.5, word_s: float = 0.32, gap: float = 0.08, sentence_gap: float = 0.6):
    words, t = [], start
    for i, w in enumerate(TEXT):
        words.append({"i": i, "w": w, "start": round(t, 3), "end": round(t + word_s, 3)})
        t += word_s + (sentence_gap if w.endswith(".") else gap)
    return words


@pytest.fixture()
def project(tmp_path, monkeypatch):
    """A prepared edit workspace with words/analysis/decisions, like `vcut prepare` leaves it."""
    engine = tmp_path / "engine"
    projects = engine / "projects"
    media = tmp_path / "media"
    media.mkdir(parents=True)
    projects.mkdir(parents=True)
    for name in ("talking.mp4", "screen.mp4"):
        (media / name).write_bytes(b"fake")
    monkeypatch.setenv("CLIPSE_EDITOR_ENGINE_DIR", str(engine))
    monkeypatch.setenv("CLIPSE_EDITOR_MEDIA_ROOTS", str(media))
    monkeypatch.setenv("CLIPSE_EDITOR_TOKEN", "secret")
    # The engine refuses writes outside its own projects folder; point it at the test workspace.
    import vcut.common
    monkeypatch.setattr(vcut.common, "PROJECTS", projects)
    return {"engine": engine, "projects": projects, "media": media, "tmp": tmp_path}


def write_prepared(pdir: Path, words: list[dict]) -> None:
    (pdir / "work").mkdir(parents=True, exist_ok=True)
    (pdir / "out").mkdir(parents=True, exist_ok=True)
    (pdir / "work/words.json").write_text(json.dumps({"words": words}))
    phrases = [{"id": 1, "w0": 0, "w1": len(words) - 1, "start": words[0]["start"], "end": words[-1]["end"],
                "text": " ".join(w["w"] for w in words), "gap_after": 0}]
    (pdir / "work/analysis.json").write_text(json.dumps({"natural_gap": 0.08, "phrases": phrases,
                                                          "candidates": [], "pauses": [], "flags": []}))
    (pdir / "work/decisions.json").write_text(json.dumps({"settings": {}, "cuts": [], "extra_cuts": [],
                                                          "force_keep": [], "gap_kinds": {}, "reviewed": False}))


def write_cut(pdir: Path, words: list[dict], kept: list[int], fps: float = 30.0) -> None:
    """A built cut: transcript_cut.json + edl.json with kept words laid end to end."""
    cut, t = [], 0.0
    for k in kept:
        w = words[k]
        d = w["end"] - w["start"]
        cut.append({"w": w["w"], "start": round(t, 3), "end": round(t + d, 3), "src_i": k})
        t += d + 0.1
    out_frames = int(round((t + 0.5) * fps))
    (pdir / "out").mkdir(parents=True, exist_ok=True)
    (pdir / "out/transcript_cut.json").write_text(json.dumps({"words": cut}))
    edl = {"fps": "30", "fps_float": fps, "out_frames": out_frames, "out_s": out_frames / fps, "source_s": 30.0,
           "joins": [], "segments": [{"src_start_s": 0, "src_end_s": out_frames / fps, "out_start_s": 0,
                                       "src_start": 0, "src_end": out_frames, "out_start": 0}]}
    (pdir / "out/edl.json").write_text(json.dumps(edl))


@pytest.fixture()
def client(project):
    import server.config as config
    importlib.reload(config)
    import server.steps as steps
    import server.app as app_module
    importlib.reload(steps)
    importlib.reload(app_module)
    from fastapi.testclient import TestClient
    with TestClient(app_module.app) as c:
        c.headers["Authorization"] = "Bearer secret"
        yield c
