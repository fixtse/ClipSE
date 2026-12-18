"""ClipSE editor service: an HTTP job API around the vendored antigravity-video-editor engine (`../engine`).

Clients (videoManager) create an edit from recordings on shared storage, then run the stages in order:
prepare -> keeps/pauses (client AI) -> build -> visuals -> plan (client AI) -> draft -> final -> export,
plus vertical shorts. Only one heavy job runs at a time.
"""
from __future__ import annotations

import hmac
from contextlib import asynccontextmanager
import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response

from . import decisions as dec
from . import color as camera_color
from .catalog import catalog, valid_font
from .compose import compose
from .config import settings
from .jobs import Job, Runner
from .steps import AUDIO_EXTS, STEPS, instant, media_current, broll_clips_for, broll_music_for, has_screen, images_for, layout_mode, resolve_destination, sfx_library
from .timeline import Timeline
from .workspace import (EditError, Workspace, atomic_write, bump, checked_media, link_inputs, new_state, now,
                        stage_done, stage_failed, stage_view)

@asynccontextmanager
async def lifespan(_app: FastAPI):
    recover_interrupted()
    yield


app = FastAPI(title="ClipSE Editor", version="1.0.0", lifespan=lifespan)
CONFIG_KEYS = {"language", "default_names", "pause_settings", "privacy_patterns", "audio_setup"}


# ---------------------------------------------------------------- auth & errors
def authorized(authorization: str = Header(default="")) -> None:
    if not settings.token:
        return
    if not hmac.compare_digest(authorization, f"Bearer {settings.token}"):
        raise HTTPException(401, "Invalid editor token")


@app.exception_handler(EditError)
async def edit_error(_request: Request, exc: EditError) -> JSONResponse:
    return JSONResponse({"detail": str(exc)}, status_code=exc.status)


def ws(edit_id: str) -> Workspace:
    return Workspace(settings, edit_id)


# ---------------------------------------------------------------- job bookkeeping
def on_change(job: Job, w: Workspace) -> None:
    if w.exists():
        w.update(lambda st: st.__setitem__("job", job.view()))
    if job.step == "resolve" and job.status in ("failed", "cancelled"):
        dest = resolve_destination(w.settings, job.options)
        dest.mkdir(parents=True, exist_ok=True)
        atomic_write(dest / "error.txt", job.error or "Resolve timeline preparation was cancelled")


def on_finish(job: Job, w: Workspace, error: Exception | None) -> None:
    def apply(st: dict[str, Any]) -> None:
        st["job"] = job.view()
        if error is not None:
            if job.status == "failed":
                stage_failed(st, job.step, job.error or "failed")
            return
        r = job.result
        if job.step == "prepare":
            stage_done(st, "prepare", result=r)
            bump(st, "decisions")  # analysis rewrote work/decisions.json
        elif job.step == "build":
            visuals = r.pop("visuals", None) if isinstance(r, dict) else None
            stage_done(st, "build", result=r)
            if visuals is not None:  # no screen recording: the build also refreshed the visuals
                stage_done(st, "visuals", result=visuals)
                bump(st, "visuals")
        elif job.step == "refit":
            # The refit applied the latest keep list to the edit list, transcript, camera layout and plan, so the cut
            # and the camera layout follow the latest decisions (renders re-cut the media first; QA needs a rebuild).
            for name in ("build", "visuals"):
                rec = st["stages"].get(name) or {}
                if rec.get("status") == "done" and "decisions" in (rec.get("revs") or {}):
                    rec["revs"]["decisions"] = st["revs"].get("decisions", 0)
        elif job.step == "visuals":
            stage_done(st, "visuals", result=r)
            bump(st, "visuals")
        elif job.step == "draft":
            stage_done(st, "draft", result=r)
            st["outputs"]["drafts"].append({**r, "at": now()})
        elif job.step == "final":
            stage_done(st, "final", result=r)
            st["outputs"]["final"] = {**r, "at": now()}
        elif job.step == "short":
            st["outputs"]["shorts"][r["shortId"]] = {**r, "at": now()}
        elif job.step == "stills":
            st["outputs"]["stills"] = {**r, "at": now()}
        elif job.step == "resolve":
            stage_done(st, "resolve", result=r)
        elif job.step == "export":
            stage_done(st, "export", result=r)
            st["outputs"]["exports"] = (st["outputs"].get("exports") or [])[-9:] + [{**r, "at": now()}]
    w.update(apply)


runner = Runner(STEPS, on_change, on_finish, settings)


def recover_interrupted() -> None:
    settings.projects.mkdir(parents=True, exist_ok=True)
    for state_file in settings.projects.glob("*/edit.json"):
        w = ws(state_file.parent.name)
        st = w.load()
        job = st.get("job")
        if job and job.get("status") in ("queued", "running"):
            def fail(s: dict[str, Any]) -> None:
                s["job"] = {**s["job"], "status": "failed", "error": "Interrupted by an editor restart", "finishedAt": now()}
                stage_failed(s, s["job"]["step"], "Interrupted by an editor restart")
            w.update(fail)


# ---------------------------------------------------------------- service
@app.get("/health")
def health() -> dict[str, Any]:
    hw_file = settings.engine / "hardware.json"
    return {
        "ok": True,
        "engine": (settings.engine / "pipeline/vcut").is_dir(),
        "remotion": (settings.engine / "remotion/node_modules").is_dir(),
        "hardware": json.loads(hw_file.read_text()) if hw_file.exists() else None,
        "mediaRoots": [str(p) for p in settings.media_roots],
        "exportRoots": [str(p) for p in settings.export_roots],
        "busy": any(j.status == "running" for j in runner.jobs.values()),
    }


def _assets() -> dict[str, Any]:
    root = settings.projects / "_assets"
    music = sorted(str(p.relative_to(root / "music")) for p in (root / "music").rglob("*")
                   if p.suffix.lower() in AUDIO_EXTS) if (root / "music").exists() else []
    lib_file = root / "sfx/library.json"
    sfx = sorted(json.loads(lib_file.read_text())) if lib_file.exists() else sorted(
        {p.stem for p in (root / "sfx").glob("*") if p.suffix.lower() in AUDIO_EXTS}) if (root / "sfx").exists() else []
    return {"music": music, "sfx": sfx}


@app.get("/catalog", dependencies=[Depends(authorized)])
def get_catalog() -> dict[str, Any]:
    return {**catalog(), "assets": _assets()}


@app.get("/config", dependencies=[Depends(authorized)])
def get_config() -> dict[str, Any]:
    path = settings.engine / "editor_config.json"
    return json.loads(path.read_text()) if path.exists() else {}


@app.put("/config", dependencies=[Depends(authorized)])
def put_config(body: dict[str, Any]) -> dict[str, Any]:
    current = get_config()
    current.update({k: v for k, v in body.items() if k in CONFIG_KEYS})
    path = settings.engine / "editor_config.json"
    target = path.resolve() if path.is_symlink() else path
    target.parent.mkdir(parents=True, exist_ok=True)
    atomic_write(target, json.dumps(current, indent=2))
    return current


# ---------------------------------------------------------------- edits
def _files(w: Workspace) -> dict[str, bool]:
    names = ["out/edl.json", "out/transcript_cut.json", "out/qa.md", "out/review.md", "out/face_check.png",
             "out/layout.json", "out/motion.json", "plan.json", "privacy_tracks.json", "work/cam2/shots.json"]
    return {n: (w.dir / n).exists() for n in names}


def _view(w: Workspace) -> dict[str, Any]:
    st = w.load()
    job = runner.active(w.id)
    return {**st, "stages": stage_view(st), "job": job.view() if job else st.get("job"), "files": _files(w),
            "hasScreen": has_screen(st), "layoutMode": layout_mode(st)}


@app.get("/edits", dependencies=[Depends(authorized)])
def list_edits() -> list[dict[str, Any]]:
    out = []
    for state_file in sorted(settings.projects.glob("*/edit.json")):
        st = json.loads(state_file.read_text())
        out.append({"id": st["id"], "title": st.get("title"), "updatedAt": st.get("updatedAt")})
    return out


@app.put("/edits/{edit_id}", dependencies=[Depends(authorized)])
def put_edit(edit_id: str, body: dict[str, Any]) -> dict[str, Any]:
    w = ws(edit_id)
    if runner.active(edit_id):
        raise EditError("Wait for the running step to finish")
    if not w.exists():
        w.dir.mkdir(parents=True, exist_ok=True)
        for sub in ("inputs", "work", "out"):
            (w.dir / sub).mkdir(exist_ok=True)
        w.save(new_state(edit_id))

    inputs = body.get("inputs")
    linked: dict[str, Path] | None = None
    if inputs is not None:
        if not inputs.get("talking"):
            raise EditError("A camera (talking) recording is required", 400)
        linked = {role: checked_media(str(inputs[role]), settings.media_roots)
                  for role in ("talking", "screen", "audio") if inputs.get(role)}
        if "screen" not in linked:
            linked["screen"] = linked["talking"]  # talking-head only: the camera is also the "screen"

    # The channel logo is copied into the edit (`media/channel-logo.<ext>`) so renders and the preview can load it.
    logo_rel: str | None = None
    settings_in = body.get("settings") if isinstance(body.get("settings"), dict) else None
    if settings_in is not None and settings_in.get("channelLogo"):
        src = checked_media(str(settings_in["channelLogo"]), settings.media_roots)
        ext = src.suffix.lower()
        if ext not in (".png", ".jpg", ".jpeg", ".webp"):
            raise EditError("The channel logo must be a PNG, JPEG or WebP image", 400)
        media = w.dir / "media"
        media.mkdir(exist_ok=True)
        for old in media.glob("channel-logo.*"):
            old.unlink()
        shutil.copyfile(src, media / f"channel-logo{ext}")
        logo_rel = f"media/channel-logo{ext}"

    def apply(st: dict[str, Any]) -> None:
        if body.get("title"):
            st["title"] = str(body["title"])[:180]
        if body.get("language"):
            st["language"] = str(body["language"])[:8]
        if body.get("names") is not None:
            st["names"] = [str(n)[:80] for n in body["names"]][:200]
        if body.get("members") is not None:
            # The creator's active members' credit names (from Fixtse), for `member-credits` graphics.
            members = [str(n).strip()[:40] for n in body["members"] if str(n).strip()][:400]
            if members != st.get("members"):
                st["members"] = members
                bump(st, "plan")
        if body.get("scriptTerms") is not None:
            st["scriptTerms"] = [str(n)[:80] for n in body["scriptTerms"]][:200]
        if body.get("settings") is not None:
            s = body["settings"]
            st["settings"] = {
                "layout": s.get("layout") if s.get("layout") in ("window", "classic", "full") else "window",
                "accent": s.get("accent") if isinstance(s.get("accent"), str) else None,
                "accent2": s.get("accent2") if isinstance(s.get("accent2"), str) else None,
                "font": valid_font(s.get("font")) or "inter",
                "channelName": str(s.get("channelName") or "").strip()[:80] or None,
                "channelLogo": logo_rel,
                # Where the logo came from, so the client can tell when it changed and send it again.
                "channelLogoSource": str(settings_in["channelLogo"]) if logo_rel and settings_in else None,
            }
            bump(st, "plan")
        if linked is not None:
            new = {role: str(path) for role, path in linked.items()}
            if new != st.get("inputs"):
                link_inputs(w, linked)
                st["inputs"] = new
                bump(st, "inputs")
    w.update(apply)
    return _view(w)


@app.get("/edits/{edit_id}", dependencies=[Depends(authorized)])
def get_edit(edit_id: str) -> dict[str, Any]:
    return _view(ws(edit_id))


@app.delete("/edits/{edit_id}", dependencies=[Depends(authorized)])
def delete_edit(edit_id: str) -> dict[str, Any]:
    w = ws(edit_id)
    if runner.active(edit_id):
        raise EditError("Cancel the running step first")
    if w.dir.exists():
        # rmtree removes the `inputs/` symlinks themselves, never the recordings they point to.
        shutil.rmtree(w.dir)
    return {"deleted": edit_id}


@app.post("/edits/{edit_id}/jobs", status_code=202, dependencies=[Depends(authorized)])
def start_job(edit_id: str, body: dict[str, Any]) -> dict[str, Any]:
    w = ws(edit_id)
    w.load()
    step = str(body.get("step", ""))
    if step not in STEPS:
        raise EditError(f"Unknown step '{step}'", 400)
    options = dict(body.get("options") or {})
    if step == "resolve":
        resolve_destination(w.settings, options)
    try:
        job = runner.submit(w, step, options)
    except RuntimeError as e:
        raise EditError(str(e)) from None
    return job.view()


@app.post("/edits/{edit_id}/cancel", dependencies=[Depends(authorized)])
def cancel_job(edit_id: str) -> dict[str, Any]:
    job = runner.cancel(edit_id)
    return {"cancelled": bool(job)}


@app.get("/edits/{edit_id}/log", dependencies=[Depends(authorized)])
def latest_log(edit_id: str, lines: int = 200) -> dict[str, Any]:
    logs = sorted((ws(edit_id).dir / "logs").glob("*.log"))
    if not logs:
        return {"name": None, "text": ""}
    text = logs[-1].read_text(errors="replace").splitlines()[-max(1, min(lines, 2000)):]
    return {"name": logs[-1].name, "text": "\n".join(text)}


# ---------------------------------------------------------------- editorial decisions
@app.get("/edits/{edit_id}/transcript", dependencies=[Depends(authorized)])
def get_transcript(edit_id: str) -> dict[str, Any]:
    return dec.transcript(ws(edit_id))


@app.get("/edits/{edit_id}/decisions", dependencies=[Depends(authorized)])
def get_decisions(edit_id: str) -> dict[str, Any]:
    return dec.view(ws(edit_id))


def _decide(edit_id: str, fn) -> dict[str, Any]:
    w = ws(edit_id)
    if runner.active(edit_id):
        raise EditError("Wait for the running step to finish")
    result = fn(w)
    w.update(lambda st: bump(st, "decisions"))
    return result


@app.put("/edits/{edit_id}/keeps", dependencies=[Depends(authorized)])
def put_keeps(edit_id: str, body: dict[str, Any]) -> dict[str, Any]:
    # Recorded for undo and applied to the live preview right away (no rebuild); renders re-cut the media themselves.
    result = _record(edit_id, lambda w: dec.apply_keeps(w, body))
    return {**result, "pauses": dec.pause_candidates(ws(edit_id))}


# Cuts made from the live editor, with undo/redo: each change stores the keep list it replaced
# (`work/cut_history.json`), so an undo restores exactly the previous cut, across reloads too.
def _keep_snapshot(w: Workspace) -> dict[str, Any]:
    v = dec.view(w)
    return {"keeps": v["keeps"], "speeds": v["speeds"], "moves": v["moves"], "gapKinds": v["gapKinds"], "holds": v.get("holds") or {}}


def _cut_history(w: Workspace) -> dict[str, list]:
    h = w.json("work/cut_history.json", {}) or {}
    return {"undo": list(h.get("undo") or []), "redo": list(h.get("redo") or [])}


def _cut_state(w: Workspace, h: dict[str, list] | None = None) -> dict[str, Any]:
    """Undo/redo depth, plus what changed since the last build: words now cut and pause labels (`pending`)."""
    h = h or _cut_history(w)
    now = _keep_snapshot(w)
    built = w.json("work/built_keeps.json", {}) or {}
    kept = {i for k in now["keeps"] for i in range(k["from"], k["to"] + 1)}
    was = {i for k in built.get("keeps") or [] for i in range(k["from"], k["to"] + 1)}
    removed = sorted(was - kept) if built else []
    pending = bool(built) and (built.get("keeps") != now["keeps"] or (built.get("gapKinds") or {}) != (now["gapKinds"] or {})
                               or (built.get("holds") or {}) != (now["holds"] or {}))
    bg = built.get("gapKinds") or {}
    changed = {k: v for k, v in (now["gapKinds"] or {}).items() if bg.get(k) != v} if built else {}
    return {"undo": len(h["undo"]), "redo": len(h["redo"]), "removed": removed, "gapKinds": now["gapKinds"], "holds": now["holds"],
            "changedGaps": changed, "pending": pending, "instant": _instant(w), "mediaCurrent": media_current(w)}


def _instant(w: Workspace) -> bool:
    """Cut changes can be previewed without rendering (preview copies of the camera and any screen recording)."""
    return instant(w)


def _refit(w: Workspace, result: dict[str, Any]) -> dict[str, Any]:
    """With instant previews, apply a cut change right away (a few seconds, no rendering)."""
    if not _instant(w):
        return result
    try:
        job = runner.submit(w, "refit", {})
    except RuntimeError:
        active = runner.active(w.id)
        if active and active.step == "refit":
            # A refit is running: it picks this change up when it finishes (see steps.refit).
            (w.work / "refit_again").touch()
            return {**result, "job": active.view(), "state": {**result.get("state", {}), "pending": True}}
        return result
    return {**result, "job": job.view(), "state": {**result.get("state", {}), "pending": True}}


def _record(edit_id: str, fn) -> dict[str, Any]:
    """Apply a live-editor change to the keep list, remembering the state it replaced for undo."""
    w = ws(edit_id)
    before = _keep_snapshot(w)
    result = _decide(edit_id, fn)
    h = _cut_history(w)
    h = {"undo": [*h["undo"], before][-30:], "redo": []}
    atomic_write(w.work / "cut_history.json", json.dumps(h))
    return _refit(w, {**result, "state": _cut_state(w, h)})


@app.get("/edits/{edit_id}/cut-history", dependencies=[Depends(authorized)])
def get_cut_history(edit_id: str) -> dict[str, Any]:
    return _cut_state(ws(edit_id))


@app.put("/edits/{edit_id}/remove-words", dependencies=[Depends(authorized)])
def put_remove_words(edit_id: str, body: dict[str, Any]) -> dict[str, Any]:
    """Drop the given source words from the keep list (a cut made from the live editor); rebuild to apply."""
    drop = {int(i) for i in body.get("words") or []}
    if not drop:
        raise EditError("Pick the words to remove", 400)
    return _record(edit_id, lambda w: dec.remove_words(w, drop))


@app.put("/edits/{edit_id}/live-pause", dependencies=[Depends(authorized)])
def put_live_pause(edit_id: str, body: dict[str, Any]) -> dict[str, Any]:
    """Set how long the silence after a word is (`kind`: comma 0.15 s, flow 0.35 s, mid natural, keep as recorded)."""
    after, kind = int(body.get("after", -1)), str(body.get("kind") or "")
    row: dict[str, Any] = {"after": after, "kind": kind}
    if "hold" in body:  # extra seconds after the line for a graphic to be seen (0 removes it)
        row["hold"] = body["hold"]
    result = _record(edit_id, lambda w: dec.apply_pauses(w, {"labels": [row]}))
    if not result.get("labelled"):
        raise EditError("That pause is not in the cut", 400)
    return result


@app.post("/edits/{edit_id}/cut-history/{direction}", dependencies=[Depends(authorized)])
def step_cut_history(edit_id: str, direction: str) -> dict[str, Any]:
    """Undo or redo the last live-editor change: restore the keep list and pause labels it replaced."""
    if direction not in ("undo", "redo"):
        raise EditError("Direction must be undo or redo", 400)
    w = ws(edit_id)
    h = _cut_history(w)
    other = "redo" if direction == "undo" else "undo"
    if not h[direction]:
        raise EditError(f"Nothing to {direction}", 400)
    target = h[direction].pop()
    current = _keep_snapshot(w)

    def restore(ws_: Workspace) -> dict[str, Any]:
        r = dec.apply_keeps(ws_, {k: target[k] for k in ("keeps", "speeds", "moves")})
        dec.restore_gap_kinds(ws_, target.get("gapKinds") or {}, target.get("holds") or {})
        return r

    result = _decide(edit_id, restore)
    h[other].append(current)
    h = {"undo": h["undo"][-30:], "redo": h["redo"][-30:]}
    atomic_write(w.work / "cut_history.json", json.dumps(h))
    return _refit(w, {**result, "state": _cut_state(w, h)})


@app.get("/edits/{edit_id}/pauses", dependencies=[Depends(authorized)])
def get_pauses(edit_id: str) -> list[dict[str, Any]]:
    return dec.pause_candidates(ws(edit_id))


@app.put("/edits/{edit_id}/pauses", dependencies=[Depends(authorized)])
def put_pauses(edit_id: str, body: dict[str, Any]) -> dict[str, Any]:
    return _record(edit_id, lambda w: dec.apply_pauses(w, body))


# ---------------------------------------------------------------- the built cut
@app.get("/edits/{edit_id}/cut", dependencies=[Depends(authorized)])
def get_cut(edit_id: str) -> dict[str, Any]:
    w = ws(edit_id)
    if not (w.out / "transcript_cut.json").exists():
        raise EditError("Build the cut first")
    tl = Timeline(w.dir)
    edl = w.json("out/edl.json", {})
    return {
        "cutS": round(tl.cut_s, 2),
        "finalS": round(tl.final_s, 2),
        "fps": tl.fps,
        "sourceS": round(edl.get("source_s", 0), 2),
        "joins": len(edl.get("joins", [])),
        "sentences": tl.sentences(),
        "chapters": tl.chapters(),
        "review": w.text("out/review.md", 60_000),
        "qa": w.text("out/qa.md", 60_000),
        "qaHeard": w.text("out/qa_heard.md", 200_000),
        "qaSpots": _qa_spots(w),
        # Every word of the cut with its source index and time in the cut, to find and fix any spot by hand.
        "words": [{"i": x["src_i"], "w": x["w"], "t": round(x["start"], 2), "e": round(x["end"], 2)} for x in tl.words],
        # Same as preview-info's `version`: the browser keeps one copy of the proxy per build.
        "proxyVersion": int(p.stat().st_mtime) if (p := w.out / "proxy" / "talking_cut.mp4").exists() else 0,
    }


def _qa_spots(w: Workspace) -> list[dict[str, Any]]:
    """The QA report's spots with the cut words around each (with their source index) and the user's verdict."""
    spots = (w.json("out/qa.json", {}) or {}).get("spots") or []
    words = (w.json("out/transcript_cut.json", {}) or {}).get("words") or []
    verdicts = w.json("out/qa_verdicts.json", {}) or {}
    fine = w.json("work/qa_fine.json", []) or []
    out = []
    for i, s in enumerate(spots):
        t, end = float(s.get("t", 0)), float(s.get("end", s.get("t", 0)))
        near = [{"w": x["w"], "start": x["start"], "src": x["src_i"]} for x in words
                if x.get("src_i") is not None and x["end"] >= t - 0.4 and x["start"] <= end + 0.4]
        # Always include the last words before the spot: in a long silence they are further back than 0.4 s, and the
        # word right before a pause is what "Shorten pause" attaches to.
        before = [{"w": x["w"], "start": x["start"], "src": x["src_i"]} for x in words
                  if x.get("src_i") is not None and x["start"] < t and x["end"] < t - 0.4][-3:]
        core = [x["src"] for x in near]
        near = before + near
        verdict = verdicts.get(f"{t:.2f}") or _fine_before(fine, s.get("flags", []), core)
        out.append({"index": i, "t": t, "end": end, "severity": s.get("severity", "low"), "flags": s.get("flags", []),
                    "words": near[:80], "verdict": verdict})
    return out


def _fine_before(fine: list[dict[str, Any]], flags: list[dict[str, Any]], src: list[int]) -> dict[str, Any] | None:
    """A spot the creator already marked fine in an earlier build: the same kinds of flag on mostly the same recorded
    words (source indexes do not move when the cut changes, cut times do)."""
    kinds = {str(f.get("kind")) for f in flags}
    here = set(src)
    for entry in fine:
        was = set(entry.get("src") or [])
        if kinds <= set(entry.get("kinds") or []) and here and was and len(here & was) >= 0.5 * min(len(here), len(was)):
            return {"verdict": "fine", "words": [], "carried": True}
    return None


@app.put("/edits/{edit_id}/qa/{index}", dependencies=[Depends(authorized)])
def put_qa_verdict(edit_id: str, index: int, body: dict[str, Any]) -> dict[str, Any]:
    """Mark a QA spot `fine`, or `remove` it: drop the given source words from the keep list (rebuild to apply)."""
    w = ws(edit_id)
    spots = (w.json("out/qa.json", {}) or {}).get("spots") or []
    if not 0 <= index < len(spots):
        raise EditError("QA spot not found", 404)
    verdict = body.get("verdict")
    if verdict not in ("fine", "remove", "shorten", None):
        raise EditError("Verdict must be fine, remove, shorten or null", 400)
    result: dict[str, Any] = {}
    if verdict == "remove":
        drop = {int(i) for i in body.get("words") or []}
        if not drop:
            raise EditError("Pick the words to remove", 400)
        result = _decide(edit_id, lambda ws_: dec.remove_words(ws_, drop))
    if verdict == "shorten":
        # Relabel the pause after this word (default: a new sentence on the same topic) so the next build trims it.
        after, kind = int(body.get("after", -1)), str(body.get("kind") or "flow")
        result = _decide(edit_id, lambda ws_: dec.apply_pauses(ws_, {"labels": [{"after": after, "kind": kind}]}))
        if not result.get("labelled"):
            raise EditError("That pause is not in the keep list", 400)
    key = f"{float(spots[index].get('t', 0)):.2f}"
    verdicts = w.json("out/qa_verdicts.json", {}) or {}
    if verdict:
        verdicts[key] = {"verdict": verdict, "words": sorted(int(i) for i in body.get("words") or [])
                         if verdict == "remove" else ([int(body["after"])] if verdict == "shorten" else [])}
    else:
        verdicts.pop(key, None)
    atomic_write(w.out / "qa_verdicts.json", json.dumps(verdicts, indent=2) + "\n")
    if verdict in ("remove", "shorten"):
        result = _refit(w, result)
    # "Fine" is remembered by recorded words, so the same spot is not asked again after the next build.
    spot = next((x for x in _qa_spots(w) if x["index"] == index), None)
    if spot:
        t, end = spot["t"], spot["end"]
        src = sorted({x["src"] for x in spot["words"] if x["start"] >= t - 0.4 and x["start"] <= end + 0.4})
        kinds = sorted({str(f.get("kind")) for f in spot["flags"]})
        fine = [e for e in (w.json("work/qa_fine.json", []) or []) if not set(e.get("src") or []) & set(src)]
        if verdict == "fine" and src:
            fine.append({"src": src, "kinds": kinds})
        atomic_write(w.work / "qa_fine.json", json.dumps(fine, indent=2) + "\n")
    return {"verdict": verdicts.get(key), **result}


@app.get("/edits/{edit_id}/visuals", dependencies=[Depends(authorized)])
def get_visuals(edit_id: str) -> dict[str, Any]:
    w = ws(edit_id)
    sheets = sorted(p.relative_to(w.dir).as_posix() for p in (w.work / "cam2/sheets").glob("*.jpg")) \
        if (w.work / "cam2/sheets").exists() else []
    return {
        "faceCard": w.json("work/face_card.json"),
        "faceCheck": "out/face_check.png" if (w.out / "face_check.png").exists() else None,
        "shots": w.json("work/cam2/shots.json", []),
        "sheets": sheets,
        "zooms": (w.json("out/layout_autozoom.json", {}) or {}).get("zooms", []),
        "blurs": w.json("privacy_tracks.json", []),
        "ocrHits": w.json("out/ocr_hits.json", []),
    }


# ---------------------------------------------------------------- plan (graphics, chapters, layout, audio)
@app.get("/edits/{edit_id}/plan", dependencies=[Depends(authorized)])
def get_plan(edit_id: str) -> dict[str, Any]:
    w = ws(edit_id)
    return {"plan": w.json("plan.json"), "motion": w.json("out/motion.json"), "layout": w.json("out/layout.json"),
            "result": w.json("work/plan_result.json")}


@app.put("/edits/{edit_id}/plan", dependencies=[Depends(authorized)])
def put_plan(edit_id: str, body: dict[str, Any]) -> dict[str, Any]:
    w = ws(edit_id)
    if runner.active(edit_id):
        raise EditError("Wait for the running step to finish")
    st = w.load()
    plan = body.get("plan")
    if not isinstance(plan, dict):
        raise EditError("Send {plan: {...}}", 400)
    atomic_write(w.dir / "plan.json", json.dumps(plan, indent=2, ensure_ascii=False))
    result: dict[str, Any] = {"warnings": [], "applied": False}
    if (w.out / "edl.json").exists():
        resolved = {**plan, "layout": {**(plan.get("layout") or {}), "mode": layout_mode(st)},
                    "members": st.get("members") or []}
        result = {**compose(w.dir, resolved, images=images_for(settings.media_roots, resolved),
                            sfx_library=sfx_library(settings),
                            broll_clips=broll_clips_for(settings.media_roots, resolved),
                            broll_music=broll_music_for(settings, resolved)), "applied": True}
        atomic_write(w.work / "plan_result.json", json.dumps(result, indent=2))
    w.update(lambda s: bump(s, "plan"))
    return result



# ---------------------------------------------------------------- b-roll picks
@app.get("/edits/{edit_id}/broll-picks", dependencies=[Depends(authorized)])
def get_broll_picks(edit_id: str) -> dict[str, Any]:
    """Clips chosen for each b-roll request (keyed by the client's request key), in show order."""
    return ws(edit_id).json("broll_picks.json", {}) or {}


@app.put("/edits/{edit_id}/broll-picks", dependencies=[Depends(authorized)])
def put_broll_picks(edit_id: str, body: dict[str, Any]) -> dict[str, Any]:
    w = ws(edit_id)
    w.load()
    picks = body.get("picks")
    if not isinstance(picks, dict):
        raise EditError("Send {picks: {key: [paths]}}", 400)
    clean: dict[str, list[str]] = {}
    for k, paths in list(picks.items())[:200]:
        if not isinstance(paths, list):
            continue
        clean[str(k)[:200]] = [str(checked_media(str(p), settings.media_roots)) for p in paths[:8]]
    atomic_write(w.dir / "broll_picks.json", json.dumps(clean, indent=1, ensure_ascii=False))
    return clean


# ---------------------------------------------------------------- per-file colour
def _media(path: str) -> Path:
    if not path:
        raise EditError("path is required", 400)
    src = checked_media(path, settings.media_roots)
    if not src.is_file():
        raise EditError("File not found", 404)
    return src


def _uses(st: dict[str, Any], w: Workspace, target: str) -> bool:
    """Whether an edit renders `target` (its camera or a b-roll clip of its plan)."""
    paths = [(st.get("inputs") or {}).get("talking"),
             *((w.json("plan.json", {}) or {}).get("brollClips") or {}).values()]
    return any(p and camera_color.key(p) == target for p in paths)


@app.get("/media/color", dependencies=[Depends(authorized)])
def get_media_color(path: str) -> dict[str, Any]:
    src = _media(path)
    return camera_color.describe(src, camera_color.stored(src))


@app.put("/media/color", dependencies=[Depends(authorized)])
def put_media_color(body: dict[str, Any]) -> dict[str, Any]:
    src = _media(str(body.get("path") or ""))
    _, changed = camera_color.save(src, body.get("color"))
    if changed:
        # Renders of every edit using this file are out of date now.
        target = camera_color.key(src)
        for state_file in settings.projects.glob("*/edit.json"):
            w = ws(state_file.parent.name)
            if _uses(w.load(), w, target):
                w.update(lambda st: bump(st, "color"))
    return get_media_color(str(src))


@app.get("/media/color/preview", dependencies=[Depends(authorized)])
def media_color_preview(path: str, at: float = 10.0, color: str | None = None, auto: bool = False) -> Response:
    """JPEG of `path` at `at` s with `color` (JSON; default the saved grade), or only the automatic conversion."""
    src = _media(path)
    if auto:
        chosen: object = {}
    elif color:
        try:
            chosen = json.loads(color)
        except json.JSONDecodeError as e:
            raise EditError("color must be JSON", 400) from e
    else:
        chosen = camera_color.stored(src)
    try:
        frame = camera_color.preview(src, at, chosen)
    except (RuntimeError, subprocess.TimeoutExpired) as e:
        raise EditError(f"Could not render the preview: {e}", 500) from e
    return Response(frame, media_type="image/jpeg", headers={"Cache-Control": "no-store"})


# ---------------------------------------------------------------- files (drafts, finals, previews)
@app.get("/edits/{edit_id}/files/{rel:path}", dependencies=[Depends(authorized)])
def get_file(edit_id: str, rel: str) -> FileResponse:
    path = ws(edit_id).file(rel)
    if not path.is_file():
        raise HTTPException(404, "File not found")
    return FileResponse(path)


def _theme(edit_id: str) -> dict[str, str]:
    st = ws(edit_id).load()
    s = st.get("settings") or {}
    logo = f"{edit_id}/{s['channelLogo']}" if s.get("channelLogo") else None
    return {k: v for k, v in {"accent": s.get("accent"), "accent2": s.get("accent2"), "font": s.get("font"),
                              "channelName": s.get("channelName"), "channelLogo": logo}.items() if v}


@app.get("/edits/{edit_id}/preview-info", dependencies=[Depends(authorized)])
def preview_info(edit_id: str) -> dict[str, Any]:
    """What the live preview page needs: the edit's theme and whether there is a cut to show."""
    w = ws(edit_id)
    if not w.exists():
        raise HTTPException(404, "Edit not found")
    proxy = w.out / "proxy" / "talking_cut.mp4"
    source = w.out / "proxy" / "source.mp4"
    return {"theme": _theme(edit_id), "built": (w.out / "edl.json").exists(), "proxy": proxy.exists(),
            # Changes with every build, so the browser can keep its copy of the proxies until then.
            "version": int(proxy.stat().st_mtime) if proxy.exists() else 0,
            # The whole recording, which the preview cuts itself from the edit list (no rebuild per cut change).
            "source": _instant(w), "sourceVersion": int(source.stat().st_mtime) if source.exists() else 0,
            "screenSource": _instant(w) and has_screen(w.load())}


@app.get("/preview/preview.js", dependencies=[Depends(authorized)])
def preview_bundle() -> FileResponse:
    """The live preview (`engine/remotion/src/player`, built with `npm run build:player`)."""
    path = settings.engine / "remotion" / "player-dist" / "preview.js"
    if not path.is_file():
        raise HTTPException(404, "The preview bundle is not built")
    return FileResponse(path, media_type="text/javascript")


@app.get("/assets/files/{rel:path}", dependencies=[Depends(authorized)])
def asset_file(rel: str) -> FileResponse:
    """Shared music and sound effects (`projects/_assets/`), which the preview plays like the renders do."""
    root = (settings.projects / "_assets").resolve()
    path = (root / rel).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        raise HTTPException(404, "File not found")
    return FileResponse(path)
