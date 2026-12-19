"""Engine steps run by the job runner. Each wraps the same `vcut` commands and tools the upstream skills run."""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
import time
from fractions import Fraction
from tempfile import TemporaryDirectory
from pathlib import Path
from typing import Any

from . import color as camera_color
from . import compose as composer
from .decisions import view as dec_view
from .jobs import Cancelled, Context, StepFailed
from .resolve_export import LAYERS, write_timeline
from .timeline import Timeline, youtube_chapter_problems
from .workspace import EditError, atomic_write, stage_view, within

AUDIO_EXTS = (".wav", ".mp3", ".m4a", ".aif", ".aiff", ".flac", ".ogg")


# ---------------------------------------------------------------- command helpers

_CHUNK = re.compile(r"\[render\] (\w+): chunk (\d+)/(\d+)")


PAUSE_KEYS = ("sentence_gap_to", "comma_gap_to", "flow_gap_to", "topic_gap_to", "mid_gap_to", "sound_edges",
              "voice_isolation")


def _apply_pause_style(ctx: Context) -> None:
    """The channel's current pause lengths (editor_config `pause_settings`) win over the ones copied at prepare time."""
    cfg_path = ctx.settings.engine / "editor_config.json"
    cfg = json.loads(cfg_path.read_text()) if cfg_path.exists() else {}
    pauses = {k: v for k, v in (cfg.get("pause_settings") or {}).items() if k in PAUSE_KEYS and isinstance(v, (int, float))}
    if not pauses:
        return
    d = ctx.ws.json("work/decisions.json", {})
    d["settings"] = {**(d.get("settings") or {}), **pauses}
    atomic_write(ctx.ws.work / "decisions.json", json.dumps(d, indent=2, ensure_ascii=False))


def _chunk_progress(lo: float, hi: float):
    """Map the renderer's per-chunk lines onto [lo, hi]: the talking camera fills the first half, the screen the second."""
    def parse(line: str) -> float | None:
        m = _CHUNK.search(line)
        if not m:
            return None
        part = 0.5 if m.group(1).startswith("screen") else 0.0
        return lo + (hi - lo) * (part + 0.5 * int(m.group(2)) / max(int(m.group(3)), 1))
    return parse

def _hybrid_progress(lo: float, hi: float):  # noqa: C901
    """Whole-video progress for `hybrid_render.py`: Remotion renders in 2000-frame chunks and restarts its own
    "Rendered x/2000" count for each, so track the chunk start (`[hybrid] Remotion frames A-B of N`)."""
    import re
    state = {"base": 0, "total": 0}
    chunk = re.compile(r"\[hybrid\] Remotion frames (\d+)-\d+ of (\d+)")
    rendered = re.compile(r"Rendered (\d+)/\d+")

    def parse(line: str) -> float | None:
        m = chunk.search(line)
        if m:
            state["base"], state["total"] = int(m.group(1)), int(m.group(2))
            return lo + (hi - lo) * 0.9 * state["base"] / max(state["total"], 1)
        m = rendered.search(line)
        if m and state["total"]:
            done = state["base"] + int(m.group(1))
            return (lo + (hi - lo) * 0.9 * min(1.0, done / state["total"]),
                    f"graphics frame {done:,} of {state['total']:,}")
        if line.startswith("[hybrid] run "):
            return lo + (hi - lo) * 0.93
        return None
    return parse


def vcut(ctx: Context, *args: str) -> list[str]:
    return [ctx.settings.python, "-m", "vcut.cli", *args]


def tool(ctx: Context, name: str, *args: str) -> list[str]:
    return [ctx.settings.python, f"pipeline/tools/{name}.py", *args]


def proj_arg(ctx: Context) -> str:
    return f"projects/{ctx.ws.id}"


def state(ctx: Context) -> dict[str, Any]:
    return ctx.ws.load()


def has_screen(st: dict[str, Any]) -> bool:
    inputs = st.get("inputs") or {}
    return bool(inputs.get("screen")) and inputs.get("screen") != inputs.get("talking")


def layout_mode(st: dict[str, Any]) -> str:
    mode = (st.get("settings") or {}).get("layout")
    if not has_screen(st):
        return "full"
    return mode if mode in ("window", "classic", "full") else "window"


def require(ctx: Context, rel: str, message: str) -> None:
    if not (ctx.ws.dir / rel).exists():
        raise StepFailed(message)


# ---------------------------------------------------------------- prepare: probe + sync + transcribe + analyze
def prepare(ctx: Context) -> dict[str, Any]:
    st = state(ctx)
    o = ctx.job.options
    hw_file = ctx.settings.engine / "hardware.json"
    if not hw_file.exists():
        ctx.progress(0.02, "Testing GPU and video encoders (first run only)")
        ctx.run(vcut(ctx, "setup"), "Hardware setup")
    # The video's own names first, then terms taken from its script (brands, models, software), most frequent first.
    names = [n.strip() for n in [*(st.get("names") or []), *(st.get("scriptTerms") or [])] if n.strip()]
    atomic_write(ctx.ws.dir / "names.txt", "\n".join(names) + ("\n" if names else ""))
    sync_file = ctx.ws.dir / "sync.json"
    if o.get("screenStart") is not None:
        atomic_write(sync_file, json.dumps({"screen_start": float(o["screenStart"])}))
    elif o.get("clearSync"):
        sync_file.unlink(missing_ok=True)
    args = ["prepare", ctx.ws.id, "--language", st.get("language") or "en", "--model", str(o.get("model") or "large-v3")]
    if o.get("until"):
        args += ["--until", str(float(o["until"]))]
    if o.get("fps"):
        args += ["--fps", str(o["fps"])]
    if o.get("skipTranscribe") and (ctx.ws.work / "words.json").exists():
        args.append("--skip-transcribe")
    ctx.progress(0.05, "Syncing and transcribing")
    ctx.run(vcut(ctx, *args), "Sync, transcribe and analyze")
    probe = ctx.ws.json("work/probe.json", {})
    analysis = ctx.ws.json("work/analysis.json", {})
    return {
        "durationS": round(probe.get("duration", 0), 2),
        "warnings": probe.get("warnings", []),
        "sync": probe.get("sync", {}),
        "phrases": len(analysis.get("phrases", [])),
        "candidates": len(analysis.get("candidates", [])),
    }


# ---------------------------------------------------------------- build: EDL + cut media + verify + QA
def _edl_stamp(ctx: Context) -> str:
    """Identifies the edit list's cut (its segments), to tell whether the cut media matches it."""
    import hashlib
    segs = (ctx.ws.json("out/edl.json", {}) or {}).get("segments") or []
    return hashlib.sha1(json.dumps(segs, sort_keys=True).encode()).hexdigest()


def _mark_media(ctx: Context) -> None:
    atomic_write(ctx.ws.work / "media_edl.txt", _edl_stamp(ctx))


def instant(ws) -> bool:
    """Cut changes can be previewed without rendering: the preview copies of every recording exist."""
    proxy = ws.out / "proxy"
    if not (proxy / "source.mp4").exists():
        return False
    if not has_screen(ws.load()):
        return True
    # Phone-recording layouts draw the screen cut file directly; those still need a rebuild to show cut changes.
    return (proxy / "screen_source.mp4").exists() and not (ws.json("out/layout.json") or {}).get("phoneRec")


def media_current(ws) -> bool:
    """The rendered cut (`out/talking_cut.mp4` and its proxy) matches the edit list. The live editor refits the edit
    list without rendering, so drafts and exports re-cut the media first when it does not."""
    stamp = ws.work / "media_edl.txt"
    return stamp.exists() and (ws.out / "talking_cut.mp4").exists() and \
        stamp.read_text().strip() == __import__("hashlib").sha1(json.dumps(
            (ws.json("out/edl.json", {}) or {}).get("segments") or [], sort_keys=True).encode()).hexdigest()


def _ensure_cut_media(ctx: Context) -> None:
    if media_current(ctx.ws):
        return
    ctx.progress(0.01, "Cutting the camera for the latest cut")
    _color_env(ctx)
    ctx.run(vcut(ctx, "render", ctx.ws.id), "Cut media")
    ctx.run(vcut(ctx, "proxy", ctx.ws.id), "Preview copies")
    _mark_media(ctx)


def source_proxy(ctx: Context) -> dict[str, Any]:
    """Small copies of the whole recordings the live preview plays any cut from: the graded camera
    (`out/proxy/source.mp4`) and, with a screen recording, the screen (`out/proxy/screen_source.mp4`)."""
    require(ctx, "out/edl.json", "Build the cut first")
    _color_env(ctx)
    ctx.progress(0.02, "Making the preview copy of the recording")
    ctx.run(vcut(ctx, "source-proxy", ctx.ws.id), "Source preview copy", on_line=_chunk_progress(0.02, 0.95))
    files = [f for f in (ctx.ws.out / "proxy" / "source.mp4", ctx.ws.out / "proxy" / "screen_source.mp4") if f.exists()]
    return {"file": "out/proxy/source.mp4", "sizeMB": round(sum(f.stat().st_size for f in files) / 1e6, 1)}


def refit(ctx: Context) -> dict[str, Any]:
    """Apply the keep list in seconds, without rendering: new edit list and cut transcript, the camera layout and the
    plan refitted to them. The live preview plays it from the source preview copy; renders re-cut the media first."""
    again = ctx.ws.work / "refit_again"
    again.unlink(missing_ok=True)
    result = _refit_once(ctx)
    # Changes made while this ran (refit_again) are applied before finishing, so the preview never misses one.
    for _ in range(5):
        if not again.exists():
            break
        again.unlink(missing_ok=True)
        result = _refit_once(ctx)
    return result


def _refit_once(ctx: Context) -> dict[str, Any]:
    _apply_pause_style(ctx)
    ctx.progress(0.1, "Edit list")
    ctx.run(vcut(ctx, "edl", ctx.ws.id), "Edit list")
    edl = ctx.ws.json("out/edl.json", {}) or {}
    out_s = edl.get("out_s", 0)
    if layout_mode(state(ctx)) == "full" and not has_screen(state(ctx)):
        layout = ctx.ws.json("out/layout.json", {}) or {}
        full = layout.get("full") or []
        if len(full) <= 1:  # the whole video is the talking head: stretch that range over the new length
            layout["full"] = [{"from": 0, "to": out_s + 1, "note": "talking head"}]
            atomic_write(ctx.ws.out / "layout.json", json.dumps(layout, indent=2) + "\n")
    ctx.run(vcut(ctx, "transcript", ctx.ws.id), "Cut transcript", ok_codes=(0, 1))
    v = dec_view(ctx.ws)
    atomic_write(ctx.ws.work / "built_keeps.json", json.dumps({"keeps": v["keeps"], "gapKinds": v["gapKinds"], "holds": v.get("holds") or {}}))
    warnings: list[str] = []
    plan = ctx.ws.json("plan.json")
    if isinstance(plan, dict) and plan:
        ctx.progress(0.6, "Fitting the graphics to the new cut")
        warnings = compose_current(ctx, plan, build_music=False).get("warnings", [])[:10]
    return {"cutS": round(out_s, 2), "segments": len(edl.get("segments", [])), "warnings": warnings}


def build(ctx: Context) -> dict[str, Any]:
    st = state(ctx)
    decisions = ctx.ws.json("work/decisions.json", {})
    if not decisions.get("reviewed"):
        raise StepFailed("Apply a keep list before building the cut")
    o = ctx.job.options
    (ctx.ws.out / "qa_verdicts.json").unlink(missing_ok=True)  # verdicts belong to the previous cut's QA spots
    _apply_pause_style(ctx)
    # What this build cuts, recorded once it succeeds, so the live editor can show which changes are not built yet.
    _v = dec_view(ctx.ws)
    built_keeps = json.dumps({"keeps": _v["keeps"], "gapKinds": _v["gapKinds"], "holds": _v.get("holds") or {}})
    ctx.progress(0.03, "Building the edit list")
    ctx.run(vcut(ctx, "edl", ctx.ws.id), "Edit list")
    ctx.progress(0.1, "Cutting camera and screen")
    _color_env(ctx)
    ctx.run(vcut(ctx, "render", ctx.ws.id), "Cut media", on_line=_chunk_progress(0.1, 0.55))
    # 720p copies for the live preview: the full-resolution cut is too heavy to stream and decode in a browser.
    ctx.progress(0.55, "Making the 720p preview copies")
    ctx.run(vcut(ctx, "proxy", ctx.ws.id), "Preview copies")
    _mark_media(ctx)
    if not has_screen(st) and not (ctx.ws.out / "proxy" / "source.mp4").exists():
        # Once per edit: lets the live editor preview later cut changes without rebuilding.
        ctx.progress(0.57, "Making the preview copy of the whole recording")
        ctx.run(vcut(ctx, "source-proxy", ctx.ws.id), "Source preview copy")
    if layout_mode(st) == "full" and not (ctx.ws.out / "layout.json").exists():
        # No screen recording: preview the talking head full frame, not a screen with a face card over it.
        out_s = (ctx.ws.json("out/edl.json", {}) or {}).get("out_s", 0)
        base = {**composer.visuals_layout(ctx.ws.dir, "full"), "full": [{"from": 0, "to": out_s + 1, "note": "talking head"}]}
        atomic_write(ctx.ws.out / "layout.json", json.dumps(base, indent=2) + "\n")
    ctx.progress(0.6, "Verifying frame counts, joins and sync")
    verified = ctx.run(vcut(ctx, "verify", ctx.ws.id), "Verify", ok_codes=(0, 1)) == 0
    warnings = [] if verified else ["Verification found problems; see the build log"]
    if has_screen(st):
        ctx.run(tool(ctx, "screen_sync_check", proj_arg(ctx)), "Screen sync check", ok_codes=(0, 1))
    if o.get("qa", True):
        ctx.progress(0.7, "Second-ears QA transcription")
        ctx.run(vcut(ctx, "qa", ctx.ws.id, "--language", st.get("language") or "en"), "QA")
    ctx.run(vcut(ctx, "transcript", ctx.ws.id), "Final transcript")
    edl = ctx.ws.json("out/edl.json", {})
    extra: dict[str, Any] = {}
    if not has_screen(st):
        # Without a screen recording "visuals" only lays out the camera for the new cut (seconds), so do it here
        # instead of leaving the visuals stage stale after every rebuild.
        ctx.progress(0.95, "Laying out the camera for the new cut")
        extra["visuals"] = visuals(ctx)
    atomic_write(ctx.ws.work / "built_keeps.json", built_keeps)
    plan = ctx.ws.json("plan.json")
    if isinstance(plan, dict) and plan:
        # Graphics, chapters and b-roll are anchored on spoken (source) words, so the saved plan follows the new cut:
        # recompose it now, and the live preview shows the rebuilt edit with everything in place.
        ctx.progress(0.97, "Fitting the graphics to the new cut")
        try:
            composed = compose_current(ctx, plan, build_music=False)
            warnings += [f"Plan: {x}" for x in composed.get("warnings", [])][:10]
        except Exception as e:  # noqa: BLE001 - a plan problem must not fail the cut
            warnings.append(f"Plan not refitted: {e}")
    return {
        **extra,
        "verified": verified,
        "warnings": warnings,
        "cutS": round(edl.get("out_s", 0), 2),
        "sourceS": round(edl.get("source_s", 0), 2),
        "segments": len(edl.get("segments", [])),
    }


# ---------------------------------------------------------------- visuals: face card, face drift, screen camera, auto-zoom, privacy
def _privacy(ctx: Context, st: dict[str, Any]) -> int:
    ctx.run(tool(ctx, "ocr_scan", proj_arg(ctx), "3"), "Privacy scan")
    hits = ctx.ws.json("out/ocr_hits.json", [])
    if not hits:
        (ctx.ws.dir / "privacy_tracks.json").write_text("[]\n")
        return 0
    probe = ctx.ws.json("work/probe.json", {})
    cfr = ctx.ws.work / "screen_cfr.mp4"
    if cfr.exists():
        video, offset = cfr, 0.0
    else:
        inputs = sorted((ctx.ws.dir / "inputs").glob("screen.*"))
        if not inputs:
            raise StepFailed("Screen recording is missing")
        video, offset = inputs[0], float(probe.get("seek", {}).get("screen", 0.0))
    windows: list[list[float]] = []
    for h in sorted(hits, key=lambda x: x["src"]):
        a, b = max(0.0, h["src"] - 3.5), h["src"] + 3.5
        if windows and a <= windows[-1][1] + 1:
            windows[-1][1] = max(windows[-1][1], b)
        else:
            windows.append([a, b])
    boxes = ctx.ws.work / "ocr_boxes.json"
    ctx.run(tool(ctx, "ocr_boxes", str(video), str(boxes), *[f"{a + offset:.2f}:{b + offset:.2f}" for a, b in windows]),
            "Privacy boxes")
    if offset:
        data = json.loads(boxes.read_text())
        for row in data:
            row["t"] = round(row["t"] - offset, 2)
        boxes.write_text(json.dumps(data, indent=2) + "\n")
    ctx.run(tool(ctx, "privacy_tracks", proj_arg(ctx), str(boxes)), "Blur tracks")
    return len(ctx.ws.json("privacy_tracks.json", []))


def visuals(ctx: Context) -> dict[str, Any]:
    st = state(ctx)
    require(ctx, "out/edl.json", "Build the cut first")
    o = ctx.job.options
    mode = layout_mode(st)
    screen = has_screen(st)
    result: dict[str, Any] = {"mode": mode, "warnings": []}
    (ctx.ws.work / "face_card.json").unlink(missing_ok=True)
    base = composer.visuals_layout(ctx.ws.dir, mode)
    atomic_write(ctx.ws.out / "layout.json", json.dumps(base, indent=2) + "\n")

    if o.get("face", True) and (mode != "full" or not screen):
        # Full-frame talking head: only the face position is measured (corner picture-in-picture, zoom origin).
        ctx.progress(0.05, "Framing the speaker")
        args = [proj_arg(ctx)] + (["--keep-box"] if mode in ("window", "full") else [])
        code = ctx.run(tool(ctx, "facecard", *args), "Face card", ok_codes=(0, 1))
        card = (ctx.ws.json("out/layout.json", {}) or {}).get("card")
        if card:
            atomic_write(ctx.ws.work / "face_card.json", json.dumps(card, indent=2))
            result["faceCard"] = card
        if code:
            result["warnings"].append("The face could not be centred reliably; check out/face_check.png")
    if mode != "full" and o.get("faceTrack"):
        ctx.progress(0.2, "Tracking speaker drift")
        ctx.run(tool(ctx, "facetrack", proj_arg(ctx)), "Face drift")
        result["faceKeys"] = len(ctx.ws.json("out/face_track.json", []))
    if screen and mode == "window" and o.get("screenCamera", True):
        for k, sub in enumerate(("track", "plan", "sheets")):
            ctx.progress(0.3 + 0.1 * k, f"Screen camera: {sub}")
            ctx.run(tool(ctx, "screencam", sub, str(ctx.ws.dir)), f"Screen camera {sub}")
        result["shots"] = len(ctx.ws.json("work/cam2/shots.json", []))
    if screen and mode == "classic" and o.get("autoZoom", True):
        ctx.progress(0.6, "Auto-zoom on pointing phrases")
        ctx.run(tool(ctx, "autozoom", ctx.ws.id), "Auto-zoom")
        result["zooms"] = len((ctx.ws.json("out/layout_autozoom.json", {}) or {}).get("zooms", []))
    if screen and o.get("privacy", True):
        ctx.progress(0.7, "Scanning the screen for private data")
        result["blurs"] = _privacy(ctx, st)
    plan = ctx.ws.json("plan.json")
    composed = compose_current(ctx, plan or {"layout": {"mode": mode}}, build_music=False)
    result["warnings"] += composed["warnings"]
    return result


# ---------------------------------------------------------------- compose + render
DEFAULT_SFX = Path(__file__).resolve().parents[1] / "engine" / "assets" / "sfx"


def seed_sfx(settings) -> bool:
    """Copy the bundled techy sound effects (`tools/sfx_synth.py`, made at image build) into `_assets/sfx/` when they
    are missing; a file the user put there under the same name is kept. Returns whether anything was added."""
    if not DEFAULT_SFX.is_dir():
        return False
    dst = settings.projects / "_assets" / "sfx"
    dst.mkdir(parents=True, exist_ok=True)
    added = False
    for src in DEFAULT_SFX.glob("*.wav"):
        target = dst / src.name
        if not target.exists():
            shutil.copyfile(src, target)
            added = True
    return added


def sfx_library(settings) -> dict:
    """The indexed sound-effect library (`_assets/sfx/library.json`), seeding the defaults and re-indexing when the
    folder changed. Used by the API (plan saves) and by jobs."""
    seed_sfx(settings)
    sfx_dir = settings.projects / "_assets" / "sfx"
    lib_file = sfx_dir / "library.json"
    files = [p for p in sfx_dir.glob("*") if p.suffix.lower() in AUDIO_EXTS] if sfx_dir.exists() else []
    if files and (not lib_file.exists() or max(f.stat().st_mtime for f in files) > lib_file.stat().st_mtime):
        subprocess.run([settings.python, str(settings.engine / "pipeline/tools/assets.py"), "sfx"], check=True,
                       cwd=settings.engine, capture_output=True, timeout=300)
    return json.loads(lib_file.read_text()) if lib_file.exists() else {}


def _sfx_library(ctx: Context) -> dict:
    seed_sfx(ctx.settings)
    sfx_dir = ctx.settings.projects / "_assets" / "sfx"
    lib_file = sfx_dir / "library.json"
    files = [p for p in sfx_dir.glob("*") if p.suffix.lower() in AUDIO_EXTS] if sfx_dir.exists() else []
    if files and (not lib_file.exists() or max(f.stat().st_mtime for f in files) > lib_file.stat().st_mtime):
        ctx.run(tool(ctx, "assets", "sfx"), "Index sound effects")
    return json.loads(lib_file.read_text()) if lib_file.exists() else {}


def music_track(settings, name: str) -> Path:
    root = (settings.projects / "_assets" / "music").resolve()
    path = (root / name).resolve()
    if root not in path.parents or not path.is_file() or path.suffix.lower() not in AUDIO_EXTS:
        raise EditError(f"Music track not found: {name}", 400)
    return path


def _music(ctx: Context, plan: dict, build_bed: bool) -> dict | None:
    m = plan.get("music") or {}
    name = m.get("file")
    if not name:
        return None
    bed_file = ctx.ws.work / "music_bed.json"
    edl_stamp = (ctx.ws.out / "edl.json").stat().st_mtime
    bed = ctx.ws.json("work/music_bed.json")
    fresh = bed and bed.get("track") == name and bed.get("edl") == edl_stamp and (ctx.ws.out / "music_bed.wav").exists()
    if not fresh:
        if not build_bed:
            return None
        track = music_track(ctx.settings, name)
        ctx.run(tool(ctx, "assets", "music", ctx.ws.id, str(track), "--skip-intro", str(float(m.get("skipIntro") or 0))),
                "Music bed")
        log = ctx.job.log.read_text() if ctx.job.log else ""
        found = re.findall(r'"music": (\{.*\})', log)
        if not found:
            raise StepFailed("Could not read the music bed result")
        bed = {"track": name, "edl": edl_stamp, "music": json.loads(found[-1])}
        atomic_write(bed_file, json.dumps(bed))
    entry = dict(bed["music"])
    if m.get("gainDb") is not None:
        entry["gainDb"] = float(m["gainDb"])
    return entry


def images_for(media_roots: list[Path], plan: dict) -> dict[str, Path]:
    """Project images the plan may show (`scene-image`, `product`), limited to files inside the media folders."""
    out = {}
    for key, value in (plan.get("images") or {}).items():
        path = Path(str(value))
        if re.fullmatch(r"[A-Za-z0-9_-]{1,64}", str(key)) and path.is_absolute() and within(path, media_roots) \
                and path.resolve().is_file():
            out[str(key)] = path.resolve()
    return out


VIDEO_EXTS = {".mp4", ".mov", ".m4v", ".mkv", ".webm", ".avi", ".mts", ".m2ts"}


def broll_clips_for(media_roots: list[Path], plan: dict) -> dict[str, Path]:
    """B-roll video clips the plan may show (`brollClips`), limited to video files inside the media folders."""
    out = {}
    for key, value in (plan.get("brollClips") or {}).items():
        path = Path(str(value))
        if re.fullmatch(r"[A-Za-z0-9_-]{1,64}", str(key)) and path.is_absolute() and within(path, media_roots) \
                and path.suffix.lower() in VIDEO_EXTS and path.resolve().is_file():
            out[str(key)] = path.resolve()
    return out


def broll_music_for(settings, plan: dict) -> dict[str, Path]:
    """Tracks of the shared music folder the plan plays under its b-roll; missing ones are left out (a warning)."""
    out = {}
    for name in {str(b["music"]) for b in plan.get("brolls") or [] if b.get("music")}:
        try:
            out[name] = music_track(settings, name)
        except EditError:
            continue
    return out


def compose_current(ctx: Context, plan: dict, build_music: bool) -> dict[str, Any]:
    st = state(ctx)
    plan = {**plan, "layout": {**(plan.get("layout") or {}), "mode": layout_mode(st)},
            "members": st.get("members") or []}
    composed = composer.compose(ctx.ws.dir, plan, images=images_for(ctx.settings.media_roots, plan),
                                music=_music(ctx, plan, build_music), sfx_library=_sfx_library(ctx),
                                broll_clips=broll_clips_for(ctx.settings.media_roots, plan),
                                broll_music=broll_music_for(ctx.settings, plan))
    _prepare_brolls(ctx)
    return composed


def _prepare_brolls(ctx: Context) -> None:
    """Cut the b-roll pieces of the composed plan; the ones already made are kept, so this is instant when nothing changed."""
    if ctx.ws.json("out/broll_jobs.json", []):
        ctx.progress(0.03, "Preparing b-roll clips")
        ctx.run([ctx.settings.python, "pipeline/tools/broll_prep.py", ctx.ws.id], "B-roll clips")


def _color_env(ctx: Context) -> None:
    """The camera file's grade for `vcut render` (read by `vcut/color.py`)."""
    ctx.env["VCUT_COLOR"] = json.dumps(camera_color.stored((state(ctx).get("inputs") or {}).get("talking")) or {})


def _render_env(ctx: Context) -> None:
    ctx.env.update(composer.theme_env(state(ctx).get("settings") or {}, ctx.ws.id))
    _color_env(ctx)


def draft(ctx: Context) -> dict[str, Any]:
    st = state(ctx)
    require(ctx, "out/edl.json", "Build the cut first")
    _ensure_cut_media(ctx)
    plan = ctx.ws.json("plan.json") or {"layout": {"mode": layout_mode(st)}}
    plan = {**plan, "visuals": {**(plan.get("visuals") or {}), "faceTrack": False}}
    ctx.progress(0.02, "Applying the plan")
    composed = compose_current(ctx, plan, build_music=True)
    _render_env(ctx)
    n = len(st["outputs"]["drafts"]) + 1
    name = f"{ctx.ws.id}_draft_r{n}.mp4"
    ctx.progress(0.05, "Rendering the 720p draft")
    ctx.run([ctx.settings.python, "pipeline/tools/hybrid_render.py", ctx.ws.id, "--draft", "--out", name], "720p draft",
            on_line=_hybrid_progress(0.05, 0.98))
    return {"file": f"out/{name}", "round": n, "warnings": composed["warnings"], "durationS": composed["durationS"]}


def clip(ctx: Context) -> dict[str, Any]:
    """Render one section of the video (`fromS`-`toS` in final-video seconds, max 3 minutes) at 1080p to check it,
    exactly as the render will look: frame-exact decoding instead of the live preview's seeking browser player.
    With instant previews it cuts from the source preview copy (no rebuild); otherwise the cut media is made current."""
    require(ctx, "out/edl.json", "Build the cut first")
    require(ctx, "out/motion.json", "Make a motion plan first")
    a, b = float(ctx.job.options.get("fromS", 0)), float(ctx.job.options.get("toS", 0))
    if not 0 <= a < b or b - a > 180:
        raise EditError("Pick a section of up to 3 minutes", 400)
    edl = ctx.ws.json("out/edl.json") or {}
    fps = float(edl.get("fps_float") or 30)
    media: dict[str, str] = {}
    if instant(ctx.ws):
        media = {"source": f"/public/{ctx.ws.id}/out/proxy/source.mp4"}
        if has_screen(state(ctx)):
            media["screenSource"] = f"/public/{ctx.ws.id}/out/proxy/screen_source.mp4"
    else:
        _ensure_cut_media(ctx)
    _prepare_brolls(ctx)  # saving a plan does not cut its b-roll
    _render_env(ctx)
    (ctx.ws.out / "clips").mkdir(exist_ok=True)
    name = f"clips/clip-{int(a * 1000)}-{int(b * 1000)}-{int(time.time())}.mp4"
    props = json.dumps({"project": ctx.ws.id, "motionFile": "motion.json", **({"media": media} if media else {})})
    ctx.progress(0.03, "Rendering the section")

    def on_line(line: str):
        m = re.search(r"Rendered (\d+)/(\d+)", line)
        return 0.03 + 0.95 * int(m.group(1)) / max(1, int(m.group(2))) if m else None

    ctx.run(["npx", "remotion", "render", "Final", str(ctx.ws.out / name), f"--frames={int(a * fps)}-{int(b * fps) - 1}",
             "--scale=0.5", "--timeout=120000", f"--gl={ctx.settings.remotion_gl}", f"--props={props}"],
            "Rendering the section", cwd=ctx.settings.engine / "remotion", on_line=on_line)
    return {"file": f"out/{name}", "fromS": a, "toS": b}


def _final_cut_key(ws, height: str, color: object) -> str:
    """Everything the full-resolution camera cut depends on, and the cut file itself (a rebuild replaces it)."""
    import hashlib

    def stat(path: Path) -> list:
        return [path.stat().st_size, path.stat().st_mtime_ns] if path.exists() else []

    talking = (ws.load().get("inputs") or {}).get("talking")
    return hashlib.sha1(json.dumps([
        height, color, (ws.json("out/edl.json", {}) or {}).get("segments") or [], str(talking),
        stat(Path(talking)) if talking else [],
        [stat(ws.work / n) for n in ("probe.json", "master.wav", "master_voice.wav", "cut_master.wav")],
        stat(ws.out / "talking_cut.mp4"),
    ], sort_keys=True).encode()).hexdigest()


def _final_cut(ctx: Context, hd: bool) -> None:
    """The camera cut at the final's resolution. One already made for this exact cut is kept: it takes minutes, and a
    new file would also discard the frames an interrupted final had finished."""
    height = "1080" if hd else "0"
    stamp = ctx.ws.work / "final_cut.txt"
    color = camera_color.stored((state(ctx).get("inputs") or {}).get("talking")) or {}
    current = media_current(ctx.ws)
    if current and stamp.exists() and stamp.read_text().strip() == _final_cut_key(ctx.ws, height, color):
        return
    stamp.unlink(missing_ok=True)
    if current:
        ctx.run(vcut(ctx, "render", ctx.ws.id, "--only", "talking", "--talking-height", height), "Full-resolution camera")
    else:  # the screen cut and preview copies follow the latest cut too
        ctx.run(vcut(ctx, "render", ctx.ws.id, "--talking-height", height), "Full-resolution camera")
        ctx.run(vcut(ctx, "proxy", ctx.ws.id), "Preview copies")
        _mark_media(ctx)
    atomic_write(stamp, _final_cut_key(ctx.ws, height, color))


def final(ctx: Context) -> dict[str, Any]:
    st = state(ctx)
    require(ctx, "out/edl.json", "Build the cut first")
    hd = ctx.job.options.get("resolution") == "1080p"
    label = "1080p" if hd else "4K"
    plan = ctx.ws.json("plan.json") or {"layout": {"mode": layout_mode(st)}}
    ctx.progress(0.02, "Applying the plan")
    composed = compose_current(ctx, plan, build_music=True)
    _render_env(ctx)
    ctx.progress(0.05, "Re-cutting the camera at full resolution")
    _final_cut(ctx, hd)
    layout = ctx.ws.json("out/layout.json", {})
    name = f"{ctx.ws.id}_final_{'1080p' if hd else '4k'}.mp4"
    ctx.progress(0.2, f"Rendering the {label} master")
    if layout.get("faceKeys") or layout.get("phoneRec"):
        ctx.run(["bash", "pipeline/tools/render_chunks.sh", ctx.ws.id, "4000", "", "motion.json", name],
                f"{label} master (chunked)", env={"REMOTION_SCALE": "1" if hd else "2"})
    else:
        ctx.run([ctx.settings.python, "pipeline/tools/hybrid_render.py", ctx.ws.id, "--out", name,
                 *(["--hd"] if hd else [])], f"{label} master", on_line=_hybrid_progress(0.2, 0.98))
    return {"file": f"out/{name}", "resolution": "1080p" if hd else "2160p", "warnings": composed["warnings"],
            "durationS": composed["durationS"], "chapters": Timeline(ctx.ws.dir).chapters()}


# ---------------------------------------------------------------- editable Resolve timeline
def resolve_destination(settings, options: dict[str, Any]) -> Path:
    dest = Path(str(options.get("dest") or ""))
    if (not dest.is_absolute() or not within(dest, settings.export_roots)
            or dest.parent.name != "Resolve" or not re.fullmatch(r"Timeline-[0-9a-f-]{36}", dest.name)):
        raise EditError("Resolve timeline destination is outside the configured export folders", 400)
    return dest


def resolve_export(ctx: Context) -> dict[str, Any]:
    _ensure_cut_media(ctx)
    st = state(ctx)
    dest = resolve_destination(ctx.settings, ctx.job.options)
    dest.mkdir(parents=True, exist_ok=True)
    build_stage = stage_view(st).get("build") or {}
    if build_stage.get("status") != "done" or build_stage.get("stale"):
        raise StepFailed("Build the current cut before exporting to Resolve")
    require(ctx, "out/edl.json", "Build the cut first")
    plan = ctx.ws.json("plan.json") or {"layout": {"mode": layout_mode(st)}}
    compose_current(ctx, plan, build_music=True)
    _render_env(ctx)
    hd = ctx.job.options.get("resolution") != "2160p"
    scale = "1" if hd else "2"
    if not hd:
        ctx.run(vcut(ctx, "render", ctx.ws.id, "--only", "talking", "--talking-height", "0"), "Full-resolution camera")

    with TemporaryDirectory(prefix=".render-", dir=dest) as directory:
        folder = Path(directory)
        for index, (key, name, extension, role) in enumerate(LAYERS):
            ctx.progress(0.1 + index * 0.16, f"Rendering {name.lower()}")
            output = folder / f"{key}.{extension}"
            props = json.dumps({"project": ctx.ws.id, "resolveLayer": key})
            if role:
                args = ["--codec=wav", "--enforce-audio-track", "--sample-rate=48000"]
            elif key == "graphics":
                args = ["--codec=prores", "--prores-profile=4444", "--pixel-format=yuva444p10le",
                        "--image-format=png", "--muted", f"--scale={scale}"]
            else:
                args = ["--codec=prores", "--prores-profile=standard", "--pixel-format=yuv422p10le",
                        "--muted", f"--scale={scale}"]
            ctx.run(["npx", "remotion", "render", "Final", str(output), f"--props={props}",
                     f"--gl={ctx.settings.remotion_gl}", *args], f"Resolve {name}", cwd=ctx.settings.engine / "remotion")

        ctx.progress(0.95, "Preparing the Resolve timeline")
        probe = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                                "stream=width,height,nb_frames,avg_frame_rate", "-of", "json", str(folder / "picture.mov")],
                               check=True, capture_output=True, text=True)
        picture = json.loads(probe.stdout)["streams"][0]
        fps = Fraction(picture["avg_frame_rate"])
        frames = int(picture["nb_frames"])
        if ctx.job.cancelled:
            raise Cancelled()
        media = dest / "Media"
        media.mkdir(exist_ok=True)
        for key, _, extension, _ in LAYERS:
            filename = f"{key}.{extension}"
            (folder / filename).replace(media / filename)
        atomic_write(dest / "Subtitles.srt", Timeline(ctx.ws.dir, snap_cards=True).srt())
        # Publishing the XML last tells the Resolve worker every referenced file is ready.
        write_timeline(dest / "Timeline.fcpxml", str(ctx.job.options.get("name") or ctx.ws.id)[:180],
                       fps, frames, picture["width"], picture["height"])
    return {"durationS": float(frames / fps)}


# ---------------------------------------------------------------- shorts
def short(ctx: Context) -> dict[str, Any]:
    _ensure_cut_media(ctx)
    st = state(ctx)
    require(ctx, "out/transcript_cut.json", "Build the cut first")
    o = ctx.job.options
    sid = str(o.get("shortId") or "")
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,40}", sid):
        raise StepFailed("Short ids use letters, digits, '-' and '_'")
    spec = o.get("spec") or {}
    segments = [{"from": round(float(s["from"]), 3), "to": round(float(s["to"]), 3)} for s in spec.get("segments") or []]
    segments = [s for s in segments if s["to"] - s["from"] >= 0.3]
    total = sum(s["to"] - s["from"] for s in segments)
    if not segments or total < 5 or total > 180:
        raise StepFailed("A short needs 5-180 s of segments")
    screen = has_screen(st)
    shots = []
    for s in spec.get("shots") or []:
        layout = s.get("layout") if s.get("layout") in ("face", "split", "full") else "face"
        shots.append({"from": float(s["from"]), "to": float(s["to"]), "layout": layout if screen else "face"})
    if not shots:
        shots = [{"from": 0, "to": 1e9, "layout": "face"}]
    variant = "ig" if spec.get("variant") == "ig" else "yt"
    props = {
        "project": ctx.ws.id, "content": "auto", "segments": segments, "shots": shots,
        "stops": [{k: float(z[k]) for k in ("t", "cx", "cy", "zoom")} for z in spec.get("stops") or []],
        "badges": [{"from": float(b["from"]), "to": float(b["to"]), "label": str(b["label"])[:28]} for b in spec.get("badges") or []],
        "audioSrc": "work/cut_master.wav", "faceSrc": "out/talking_cut.mp4", "variant": variant,
        **({"endCard": str(spec["endCard"])[:40], "endSeconds": float(spec.get("endSeconds") or 3)} if spec.get("endCard") else {}),
    }
    folder = ctx.ws.dir / "shorts"
    folder.mkdir(exist_ok=True)
    props_file = folder / f"{sid}.json"
    atomic_write(props_file, json.dumps(props, indent=2))
    _render_env(ctx)
    raw = ctx.ws.work / f"short_{sid}_raw.mov"
    ctx.progress(0.05, "Rendering the vertical short")
    ctx.run(["npx", "remotion", "render", "ShortV2", str(raw), "--codec=h264", "--audio-codec=pcm-16",
             f"--gl={ctx.settings.remotion_gl}", f"--props={props_file}"], "Vertical short", cwd=ctx.settings.engine / "remotion")
    dst = ctx.ws.out / f"short_{sid}.mp4"
    ctx.run([ctx.settings.python, "-c", "import sys; from pathlib import Path; from vcut.master import master; "
             "print(master(Path(sys.argv[1]), Path(sys.argv[2])))", str(raw), str(dst)], "Master to -14 LUFS")
    raw.unlink(missing_ok=True)
    return {"file": f"out/{dst.name}", "shortId": sid, "title": str(spec.get("title") or "")[:100], "durationS": round(total, 2)}


# ---------------------------------------------------------------- stills for visual checks
def stills(ctx: Context) -> dict[str, Any]:
    _ensure_cut_media(ctx)
    require(ctx, "out/edl.json", "Build the cut first")
    times = [float(t) for t in ctx.job.options.get("times") or []][:12]
    if not times:
        raise StepFailed("Pass the cut-timeline seconds to preview")
    edl = ctx.ws.json("out/edl.json", {})
    fps = edl.get("fps_float", 30)
    last = max(0, edl.get("out_frames", 1) - 1)
    frames = [f"{min(last, max(0, round(t * fps)))}:t{k:02d}" for k, t in enumerate(times)]
    out = ctx.ws.work / "stills"
    shutil.rmtree(out, ignore_errors=True)
    _render_env(ctx)
    props = json.dumps({"project": ctx.ws.id})
    ctx.run(["node", "stills.mjs", "Main", props, str(out), "0.5", *frames], "Preview stills", cwd=ctx.settings.engine / "remotion")
    return {"files": [f"work/stills/t{k:02d}.png" for k in range(len(times))]}


SUBTITLES_VERSION = 2  # raise it when `vcut subtitles` changes, so kept transcripts are made again


def _rendered_words(ctx: Context, video: Path, script: str) -> list[dict]:
    """What is said in the final video itself, transcribed with Whisper. Kept until the video or the script changes."""
    stat = video.stat()
    key = hashlib.sha256(f"{SUBTITLES_VERSION}|{video.name}|{stat.st_size}|{stat.st_mtime_ns}|{script}".encode()).hexdigest()
    stamp, out = ctx.ws.dir / "work/transcript_render.txt", ctx.ws.dir / "out/transcript_render.json"
    if not (out.exists() and stamp.exists() and stamp.read_text() == key):
        stamp.unlink(missing_ok=True)
        text = ctx.ws.dir / "work/script.txt"
        atomic_write(text, script)
        ctx.progress(0.1, "Transcribing the final video for the subtitles")
        ctx.run(vcut(ctx, "subtitles", ctx.ws.id, "--src", str(video), "--script", str(text),
                     "--language", state(ctx).get("language") or "en"), "Transcribe the final video")
        atomic_write(stamp, key)
    return json.loads(out.read_text())["words"]


# ---------------------------------------------------------------- export next to the client's project
def export(ctx: Context) -> dict[str, Any]:
    o = ctx.job.options
    st = state(ctx)
    dest = Path(str(o.get("dest") or ""))
    if not dest.is_absolute() or not within(dest, ctx.settings.export_roots):
        raise StepFailed("Export folder is outside CLIPSE_EDITOR_EXPORT_ROOTS")
    base = re.sub(r"[^A-Za-z0-9._ -]+", "-", str(o.get("basename") or ctx.ws.id)).strip(" .-")[:120] or ctx.ws.id
    final_rec = st["outputs"].get("final")
    if not final_rec:
        raise StepFailed("Render the final video first")
    src = ctx.ws.dir / final_rec["file"]
    if not src.exists():
        raise StepFailed("The final video is missing; render it again")
    dest.mkdir(parents=True, exist_ok=True)

    def place(source: Path | None, name: str, text: str | None = None) -> str:
        target = dest / name
        tmp = dest / f".{name}.part"
        if text is not None:
            tmp.write_text(text)
        else:
            assert source is not None
            shutil.copyfile(source, tmp)
        tmp.replace(target)
        return str(target)

    tl = Timeline(ctx.ws.dir)
    subtitles = tl.srt(rendered=_rendered_words(ctx, src, str(o.get("script") or "")))
    ctx.progress(0.8, "Copying the final video")
    video = place(src, f"{base}.mp4")
    srt = place(None, f"{base}.srt", subtitles)
    # The chapters the video was rendered with: the plan may have changed since.
    chapters = final_rec.get("chapters") or tl.chapters()
    final_s = float(final_rec.get("durationS") or tl.final_s)
    chapter_txt = "\n".join(
        f"{int(c['startSeconds']) // 60}:{int(c['startSeconds']) % 60:02d} {c['title']}" for c in chapters
    ) + "\n"
    chapters_file = place(None, f"{base}.chapters.txt", chapter_txt) if len(chapters) > 1 else None
    shorts = []
    for sid, rec in (st["outputs"].get("shorts") or {}).items():
        if sid in (o.get("shorts") or []) and (ctx.ws.dir / rec["file"]).exists():
            shorts.append({"shortId": sid, "title": rec.get("title", ""),
                           "path": place(ctx.ws.dir / rec["file"], f"{base}.short-{sid}.mp4")})
    return {
        "video": video, "srt": srt, "chapters": chapters, "chaptersFile": chapters_file,
        "chapterProblems": youtube_chapter_problems(chapters, final_s) if len(chapters) > 1 else [],
        "language": st.get("language") or "en", "shorts": shorts, "durationS": round(final_s, 2),
    }


STEPS = {
    "prepare": prepare,
    "build": build,
    "refit": refit,
    "source-proxy": source_proxy,
    "visuals": visuals,
    "draft": draft,
    "final": final,
    "clip": clip,
    "short": short,
    "stills": stills,
    "export": export,
    "resolve": resolve_export,
}
