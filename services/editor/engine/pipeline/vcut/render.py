"""Stage 6: render both cut files from the shared `edl.json` on one constant-frame-rate grid.

Video: decode -> CFR working copy (for VFR sources) -> frame-exact chunked cuts -> hardware/CPU encode + 720p proxies.
Audio: sample-accurate NumPy slice on exact frame boundaries, with 4 ms raised-cosine fades at joins and pitch-kept
time-stretching (`atempo`) on sped-up segments.
"""
from __future__ import annotations

import bisect
import os
import concurrent.futures as cf
import threading
import shutil
import subprocess
import time
from fractions import Fraction
from pathlib import Path

import numpy as np
import soundfile as sf

from . import audio, hw
from .color import camera_filter, grade_filter, tone_filter
from .common import Project, ensure_writable, load_json, run

FADE = 0.004  # 4 ms raised-cosine fade out / fade in at each join
CFR_CHUNK_S = 30
# Kept small: the live preview downloads these over the internet (about 200 MB for a 13-minute talking cut).
PROXY_BITRATE = {"talking": "1800k", "screen": "1200k"}


def seg_len(sg: dict) -> int:
    return sg.get("n_out", sg["src_end"] - sg["src_start"])


def stretch(x: np.ndarray, sr: int, rate: float, n: int) -> np.ndarray:
    """Time-stretch `x` by `rate` preserving pitch (`ffmpeg atempo`), returning exactly `n` samples."""
    ch = x.shape[1]
    r = subprocess.run(
        ["ffmpeg", "-v", "error", "-f", "f32le", "-ar", str(sr), "-ac", str(ch), "-i", "pipe:0",
         "-af", f"atempo={rate}", "-f", "f32le", "-ar", str(sr), "-ac", str(ch), "pipe:1"],
        input=np.ascontiguousarray(x, np.float32).tobytes(), capture_output=True, check=True,
    )
    y = np.frombuffer(r.stdout, np.float32).reshape(-1, ch)
    if len(y) >= n:
        return y[:n]
    return np.concatenate([y, np.zeros((n - len(y), ch), np.float32)])


def voice_master(project: Project) -> Path:
    """The recording's audio for every cut: `work/master.wav`, or its voice-isolated copy (`work/master_voice.wav`,
    NVIDIA Maxine via HUSH, see `denoise.py`) when the edit's `voice_isolation` setting (0-100, default 100) is on and
    the engine is available. The clean copy is made once per master and strength."""
    import json

    master = project.work / "master.wav"
    settings = (load_json(project.work / "decisions.json") if (project.work / "decisions.json").exists() else {}).get("settings") or {}
    amount = float(settings.get("voice_isolation", 100))
    if amount <= 0:
        return master
    from . import denoise

    why = denoise.available()
    if why:
        print(f"[render] voice isolation skipped: {why}", flush=True)
        return master
    clean = project.work / "master_voice.wav"
    stamp_file = project.work / "master_voice.json"
    st = master.stat()
    stamp = {"master": [st.st_size, st.st_mtime_ns], "intensity": amount}
    if clean.exists() and stamp_file.exists() and json.loads(stamp_file.read_text()).get("stamp") == stamp:
        return clean
    t0 = time.time()
    print(f"[render] isolating the voice (NVIDIA Maxine, strength {amount:.0f}%)…", flush=True)
    tmp = clean.with_suffix(".part.wav")
    info = denoise.isolate(master, tmp, amount / 100)
    tmp.replace(clean)
    stamp_file.write_text(json.dumps({"stamp": stamp, **info}))
    print(f"[render] voice isolated in {time.time() - t0:.0f}s ({info['model']})", flush=True)
    return clean


def cut_audio(src_wav: Path, dst_wav: Path, edl: dict) -> None:
    ensure_writable(dst_wav)
    data, sr = audio.load(src_wav)
    fps = Fraction(edl["fps"])
    n_src = len(data)

    def samp(frame: int) -> int:
        return int(round(frame / fps * sr))

    total = samp(edl["out_frames"])
    out = np.zeros((total, data.shape[1]), np.float32)

    def src_slice(a: int, b: int) -> np.ndarray:
        res = np.zeros((b - a, data.shape[1]), np.float32)
        lo, hi = max(a, 0), min(b, n_src)
        if hi > lo:
            res[lo - a: hi - a] = data[lo:hi]
        return res

    bounds, joined = [], []
    prev_end = None
    for sg in edl["segments"]:
        o = samp(sg["out_start"])
        n = samp(sg["out_start"] + seg_len(sg)) - o
        a = samp(sg["src_start"]) + int(round(sg.get("audio_offset_s", 0.0) * sr))
        n = min(n, total - o)
        if sg.get("rate", 1) != 1:
            m = samp(sg["src_end"]) - samp(sg["src_start"])
            out[o:o + n] = stretch(src_slice(a, a + m), sr, sg["rate"], n)
        else:
            out[o:o + n] = src_slice(a, a + n)
        joined.append(prev_end is not None and prev_end == sg["src_start"])
        prev_end = sg["src_end"]
        bounds.append((o, o + n))

    h = int(FADE * sr)
    ramp = (0.5 - 0.5 * np.cos(np.linspace(0, np.pi, h, dtype=np.float32)))[:, None]
    for k, ((s1, e1), (s2, e2)) in enumerate(zip(bounds, bounds[1:])):
        if joined[k + 1]:
            continue
        if e1 - s1 > 2 * h:
            out[e1 - h:e1] *= ramp[::-1]
        if e2 - s2 > 2 * h:
            out[s2:s2 + h] *= ramp

    e = min(int(0.01 * sr), total // 2)
    if e:
        ramp = np.linspace(0, 1, e, dtype=np.float32)[:, None]
        out[:e] *= ramp
        out[-e:] *= ramp[::-1]
    sf.write(str(dst_wav), out, sr, subtype="FLOAT")


def _bitrate(w: int, h: int, fps: float) -> int:
    return int(min(150e6, max(8e6, w * h * fps * 0.25)))


def _venc(encoder: str, w: int, h: int, fpsf: float) -> list[str]:
    if encoder == "x264":
        return hw.encoder_args(_bitrate(w, h, fpsf), w, h, enc="x264")
    return hw.encoder_args(_bitrate(w, h, fpsf), w, h, hevc=(encoder == "hevc"))


def _out_size(info: dict, max_height: int | None) -> tuple[int, int, str]:
    w, h = info["width"], info["height"]
    if abs(info.get("rotation", 0)) in (90, 270):
        w, h = h, w
    if max_height and h > max_height:
        w, h = int(round(w * max_height / h / 2)) * 2, max_height
        return w, h, f"scale={w}:{h}:flags=lanczos,"
    return w, h, ""


def cfr_copy(src: Path, dst: Path, fps: str, seek: float, duration: float, info: dict) -> Path:
    """Convert VFR sources (screen recordings) to a frame-accurate CFR working copy in 30 s pieces.
    Starts each piece from the packet actually showing on screen (`bisect_right` on `pts_time`) with `+igndts`
    so long static screens or ReplayKit DTS glitches never run the screen ahead of the voice."""
    ensure_writable(dst)
    stamp = dst.with_suffix(".json")
    key = f"{src.resolve()}|{fps}|{seek:.4f}|{duration:.4f}|chunked{CFR_CHUNK_S}|held|{tone_filter(src)}"
    if dst.exists() and stamp.exists() and stamp.read_text() == key:
        return dst

    w, h, _ = _out_size(info, None)
    fpsf = float(Fraction(fps))
    total = int(round(duration * fpsf))
    pk = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v", "-show_entries", "packet=pts_time", "-of", "csv=p=0", str(src)],
        capture_output=True, text=True,
    ).stdout
    frame_times = sorted(float(x.split(",")[0]) for x in pk.split() if x.strip(","))
    per = int(round(CFR_CHUNK_S * fpsf))
    tmp = dst.with_name(dst.stem + "_pieces")
    if tmp.exists():
        shutil.rmtree(tmp)
    tmp.mkdir()
    dec = hw.decode_args()
    tone = tone_filter(src)

    def piece(k: int) -> Path:
        f0, n = k * per, min(per, total - k * per)
        s = seek + f0 / fpsf
        out = tmp / f"{k:05d}.mp4"
        lead = max(0.0, -s)
        pad = (f",tpad=start_duration={lead:.4f}:color=black" if lead > 0 else "") + ",tpad=stop_mode=clone:stop=-1"
        if s > 0 and frame_times:
            shown = frame_times[max(bisect.bisect_right(frame_times, s) - 1, 0)]
            seek_args = ["-ss", f"{max(shown - 0.001, 0):.4f}"]
            pts = f"setpts=PTS-STARTPTS+({shown - s:.6f})/TB,fps={fps}:round=near:start_time=0"
        else:
            seek_args = []
            pts = f"setpts=PTS-STARTPTS,fps={fps}:round=near"
        run([
            "ffmpeg", "-y", "-v", "error", "-fflags", "+igndts", *dec,
            *seek_args, "-i", str(src), "-an",
            "-vf", f"{pts}{pad},{tone}format=yuv420p", "-frames:v", str(n),
            *_venc("auto", w, h, fpsf), "-g", str(int(round(fpsf * 2))), "-r", fps, str(out),
        ])
        return out

    n_pieces = (total + per - 1) // per
    with cf.ThreadPoolExecutor(max_workers=3) as ex:
        outs = list(ex.map(piece, range(n_pieces)))
    lst = tmp / "list.txt"
    lst.write_text("".join(f"file '{o.name}'\n" for o in outs))
    run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", str(dst)])
    shutil.rmtree(tmp)
    ensure_writable(stamp).write_text(key)
    return dst


def _chunks(segments: list[dict], max_gap: int = 250, max_segs: int = 40) -> list[list[dict]]:
    groups: list[list[dict]] = []
    for sg in segments:
        prev = groups[-1][-1] if groups else None
        if (prev is not None and not sg.get("hold") and not prev.get("hold") and not sg.get("rate") and not prev.get("rate")
                and 0 <= sg["src_start"] - prev["src_end"] <= max_gap and len(groups[-1]) < max_segs):
            groups[-1].append(sg)
        else:
            groups.append([sg])
    return groups


def screen_resync(edl: dict, anchors: list[list[float]], fps: float,
                  out_overrides: list[list] | None = None) -> list[dict]:
    vts = [a[0] for a in anchors]

    def warp(t: float) -> float:
        i = bisect.bisect_right(vts, t) - 1
        if i < 0:
            return t
        st = anchors[i][1] + (t - anchors[i][0])
        if i + 1 < len(anchors):
            st = min(st, anchors[i + 1][1] - 1.0 / fps)
        return st

    frames: list = []
    for sg in edl["segments"]:
        if sg.get("rate", 1) != 1:
            frames.append({"src_start": int(round(warp(sg["src_start"] / fps) * fps)), "rate": sg["rate"], "n": seg_len(sg)})
            continue
        for f in range(sg["src_start"], sg["src_end"]):
            frames.append(int(round(warp(f / fps) * fps)))
    assert not (out_overrides and any(isinstance(f, dict) for f in frames)), "out_overrides + speeds not supported together"
    for ov in out_overrides or []:
        o0, o1, st = int(round(ov[0] * fps)), int(round(ov[1] * fps)), ov[2]
        hold = len(ov) > 3 and ov[3] == "hold"
        for o in range(max(0, o0), min(len(frames), o1)):
            frames[o] = int(round(st * fps)) + (0 if hold else o - o0)

    runs: list[dict] = []
    for sf_ in frames:
        if isinstance(sf_, dict):
            runs.append({"src_start": sf_["src_start"], "src_end": sf_["src_start"] + int(round(sf_["n"] * sf_["rate"])),
                         "hold": False, "rate": sf_["rate"], "n": sf_["n"]})
            continue
        last = runs[-1] if runs else None
        if last and not last["hold"] and not last.get("rate") and sf_ == last["src_end"]:
            last["src_end"] += 1
        elif last and not last.get("rate") and sf_ == last["src_start"] and (last["hold"] or last["src_end"] - last["src_start"] == 1):
            last["hold"] = True
            last["n"] = last.get("n", 1) + 1
        else:
            runs.append({"src_start": sf_, "src_end": sf_ + 1, "hold": False})
    for r in runs:
        if r["hold"]:
            r["src_end"] = r["src_start"] + 1
        r.setdefault("n", r["src_end"] - r["src_start"])
        if r.get("rate"):
            r["n_out"] = r["n"]
    return runs


def render_one(src: Path, wav: Path, dst: Path, edl: dict, info: dict, encoder: str, seek: float = 0.0,
               max_height: int | None = None, work: Path | None = None, name: str = "video",
               segments: list[dict] | None = None, grade: bool = False) -> None:
    """`grade` applies the camera colour grade (`VCUT_COLOR`) on top of the HDR tone mapping every source gets."""
    ensure_writable(dst)
    fps = edl["fps"]
    fpsf = edl["fps_float"]
    w, h, scale = _out_size(info, max_height)
    gpu = hw.filter_device_args()
    # GPU tone mapping (libplacebo) retimes frames and drops some at the jumps `select` leaves, so it runs on the
    # continuous frames right after `fps`; the CPU chain runs after `select`, on only the kept frames.
    pre = tone_filter(src, gpu=True) if gpu else ""
    if pre != tone_filter(src, gpu=False) and pre:
        scale = (grade_filter() if grade else "") + scale
    else:
        pre = ""
        scale = (camera_filter(src) if grade else tone_filter(src)) + scale
    venc = _venc(encoder, w, h, fpsf)
    dec = [*gpu, *hw.decode_args()]
    cdir = (work or dst.parent) / f"chunks_{name}"
    cdir.mkdir(parents=True, exist_ok=True)
    for old in cdir.glob("*"):
        old.unlink()
    groups = _chunks(segments or edl["segments"])

    def one(idx_group):
        i, g = idx_group
        cs = g[0]["src_start"]
        if g[0].get("hold"):
            n = g[0]["n"]
            out = ensure_writable(cdir / f"{i:04d}.mp4")
            run([
                "ffmpeg", "-y", "-v", "error", *dec,
                # Bounded input: filters that look ahead (GPU tone mapping) would otherwise read to the end of the file.
                "-ss", f"{max(seek + (cs - 0.3) / fpsf, 0):.4f}", "-t", "2", "-i", str(src), "-an",
                "-vf", f"setpts=PTS-STARTPTS,fps={fps}:round=near,{pre}select='eq(n,0)',loop=loop={n - 1}:size=1:start=0,"
                       f"setpts=N/({fps})/TB,{scale}format=yuv420p",
                *venc, "-g", str(int(round(fpsf * 2))), "-r", fps, "-frames:v", str(n), str(out),
            ])
            return out
        if g[0].get("rate"):
            sg = g[0]
            n = seg_len(sg)
            L = sg["src_end"] - sg["src_start"]
            out = ensure_writable(cdir / f"{i:04d}.mp4")
            run([
                "ffmpeg", "-y", "-v", "error", *dec,
                "-ss", f"{max(seek + (cs - 0.3) / fpsf, 0):.4f}", "-t", f"{(L + 3) / fpsf:.4f}", "-i", str(src), "-an",
                "-vf", f"setpts=PTS-STARTPTS,fps={fps}:round=near,{pre}select='between(n,0,{L - 1})',"
                       f"setpts=N/({fps}*{sg['rate']})/TB,fps={fps}:round=near,tpad=stop_mode=clone:stop=3,"
                       f"{scale}format=yuv420p",
                *venc, "-g", str(int(round(fpsf * 2))), "-r", fps, "-frames:v", str(n), str(out),
            ])
            return out
        n_frames = sum(sg["src_end"] - sg["src_start"] for sg in g)
        terms = "+".join(f"between(n,{sg['src_start'] - cs},{sg['src_end'] - 1 - cs})" for sg in g)
        out = ensure_writable(cdir / f"{i:04d}.mp4")
        t = seek + (cs - 0.3) / fpsf
        run([
            "ffmpeg", "-y", "-v", "error", *dec,
            "-ss", f"{max(t, 0):.4f}", "-t", f"{(g[-1]['src_end'] - cs) / fpsf + 2.5:.4f}",
            "-i", str(src), "-an",
            "-vf", f"setpts=PTS-STARTPTS,fps={fps}:round=near,{pre}select='{terms}',setpts=N/({fps})/TB,{scale}format=yuv420p",
            *venc, "-g", str(int(round(fpsf * 2))), "-r", fps, "-frames:v", str(n_frames), str(out),
        ])
        return out

    finished, lock = [0], threading.Lock()

    def counted(item):
        out = one(item)
        with lock:
            finished[0] += 1
            print(f"[render] {name or dst.stem}: chunk {finished[0]}/{len(groups)}", flush=True)
        return out

    with cf.ThreadPoolExecutor(max_workers=3) as ex:
        parts = list(ex.map(counted, enumerate(groups)))
    lst = ensure_writable(cdir / "list.txt")
    lst.write_text("".join(f"file '{p_.name}'\n" for p_ in parts))
    run([
        "ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-i", str(wav),
        "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-b:a", "320k",
        "-movflags", "+faststart", str(dst),
    ])
    for old in cdir.glob("*"):
        old.unlink()
    cdir.rmdir()


def render(project: Project, encoder: str = "auto", only: str | None = None, talking_height: int | None = 1440) -> None:
    hw.keep_awake()
    edl = load_json(project.out / "edl.json")
    probe = load_json(project.work / "probe.json")
    t0 = time.time()
    print(f"[render] cutting audio ({len(edl['segments'])} segments)…", flush=True)
    cut_audio(voice_master(project), project.work / "cut_master.wav", edl)

    # Talking-head-only edits use the camera as the "screen" too; grade it the same way.
    same_camera = project.screen.resolve() == project.talking.resolve()
    jobs = [("talking", project.talking, project.out / "talking_cut.mp4"),
            ("screen", project.screen, project.out / "screen_cut.mp4")]
    for name, src, dst in jobs:
        if only and name != only:
            continue
        if name == "screen" and same_camera and jobs[0][2].exists():
            # No screen recording: the camera stands in for it, and its cut is already made.
            _link(jobs[0][2], dst)
            print("[render] screen: no screen recording, reusing the talking cut", flush=True)
            continue
        info, seek = probe[name], probe.get("seek", {}).get(name, 0.0)
        if info.get("vfr") or seek < 0:
            print(f"[render] {name}: building constant-frame-rate working copy (cached)…", flush=True)
            src = cfr_copy(src, project.work / f"{name}_cfr.mp4", edl["fps"], seek, probe["duration"], info)
            seek = 0.0
        segs = None
        sync_file = project.dir / "screen_sync.json"
        if name == "screen" and sync_file.exists():
            sync = load_json(sync_file)
            anchors = sync["anchors"]
            segs = screen_resync(edl, [[a[0], a[1]] for a in anchors], edl["fps_float"], sync.get("out_overrides"))
            assert sum(r["n"] for r in segs) == edl["out_frames"]
            print(f"[render] screen: re-synced with {len(anchors)} anchors "
                  f"({sum(1 for r in segs if r['hold'])} held stills)", flush=True)
        print(f"[render] {name} -> {dst.name} ({edl['out_frames']} frames @ {edl['fps']}, "
              f"{len(_chunks(segs or edl['segments']))} chunks)…", flush=True)
        render_one(src, project.work / "cut_master.wav", dst, edl, info, encoder, seek=seek,
                   max_height=talking_height if name == "talking" else None, work=project.work, name=name,
                   segments=segs, grade=name == "talking" or same_camera)
        print(f"[render]   done at {time.time() - t0:.0f}s", flush=True)
    print(f"[render] done in {time.time() - t0:.0f}s", flush=True)


def _link(src: Path, dst: Path) -> None:
    """`dst` becomes the same file as `src` (a hard link, or a copy across file systems)."""
    ensure_writable(dst)
    dst.unlink(missing_ok=True)
    try:
        os.link(src, dst)
    except OSError:
        shutil.copy2(src, dst)


def make_proxy(project: Project, name: str) -> Path:
    """Build aspect-preserving 720p proxy in `out/proxy/` for fast Remotion drafts."""
    src = project.out / f"{name}_cut.mp4"
    dst = project.out / "proxy" / f"{name}_cut.mp4"
    ensure_writable(dst)
    dst.parent.mkdir(exist_ok=True)
    talking = project.out / "talking_cut.mp4"
    if name == "screen" and talking.exists() and src.exists() and os.path.samefile(src, talking) \
            and (project.out / "proxy" / "talking_cut.mp4").exists():
        _link(project.out / "proxy" / "talking_cut.mp4", dst)
        print("[render] screen: same as the talking cut, reusing its proxy", flush=True)
        return dst
    t0 = time.time()
    audio_args = ["-c:a", "aac", "-b:a", "128k"] if name == "talking" else ["-an"]
    fit = "scale=w='if(gt(a,16/9),-2,1280)':h='if(gt(a,16/9),720,-2)'"
    run(["ffmpeg", "-v", "error", "-y", *hw.decode_args(), "-i", str(src), "-vf", fit,
         *hw.encoder_args(PROXY_BITRATE[name], quality="proxy"),
         # x264 encodes by quality; cap it to the same bitrate. Keyframe every ~1 s for seeking; index at the start.
         *(["-maxrate", PROXY_BITRATE[name], "-bufsize", PROXY_BITRATE[name]] if hw.profile()["video"]["encoder"] == "x264" else []),
         "-g", "30", "-movflags", "+faststart", *audio_args, str(dst)])
    print(f"[render] {name}: 720p draft proxy in {time.time() - t0:.0f}s", flush=True)
    return dst


SOURCE_PROXY_HEIGHT = 540
SOURCE_PROXY_BITRATE = "600k"
SCREEN_SOURCE_PROXY_HEIGHT = 720
SCREEN_SOURCE_PROXY_BITRATE = "1000k"


def make_source_proxy(project: Project, name: str = "talking") -> Path:
    """A small copy of a whole recording on the master-audio timeline (time t here = source time t in the edit list),
    so the live preview can play any cut straight from it: changing the cut then needs no render. A keyframe every
    0.5 s for quick jumps between segments.
    - `talking` -> `out/proxy/source.mp4`: graded camera, 540p at ~600 kb/s, mono AAC (the preview's sound).
    - `screen` -> `out/proxy/screen_source.mp4`: the screen recording, 720p at ~1 Mb/s so text stays legible, no
      audio. Aligned by its sync offset; the anchor re-sync the full render applies (`screen_sync.json`) is not."""
    probe = load_json(project.work / "probe.json")
    edl = load_json(project.out / "edl.json")
    fps, fpsf = edl["fps"], edl["fps_float"]
    screen = name == "screen"
    info, seek = probe[name], probe.get("seek", {}).get(name, 0.0)
    src = project.screen if screen else project.talking
    if info.get("vfr") or seek < 0:
        src = cfr_copy(src, project.work / f"{name}_cfr.mp4", fps, seek, probe["duration"], info)
        seek = 0.0
    n = int(probe["duration"] * fpsf)
    step = int(round(fpsf * 60))
    segs = [{"src_start": a, "src_end": min(a + step, n), "out_start": a} for a in range(0, n, step)]
    t0 = time.time()
    height, bitrate = (SCREEN_SOURCE_PROXY_HEIGHT, SCREEN_SOURCE_PROXY_BITRATE) if screen else (SOURCE_PROXY_HEIGHT, SOURCE_PROXY_BITRATE)
    full = project.work / f"{name}_source_full.mp4"
    print(f"[render] {name} source proxy: {probe['duration'] / 60:.0f} min of the recording at {height}p…", flush=True)
    render_one(src, voice_master(project), full, {**edl, "segments": segs, "out_frames": n}, info, "auto",
               seek=seek, max_height=height, work=project.work, name=f"{name}_source", grade=not screen)
    dst = project.out / "proxy" / ("screen_source.mp4" if screen else "source.mp4")
    ensure_writable(dst)
    dst.parent.mkdir(exist_ok=True)
    tmp = dst.with_suffix(".part.mp4")
    run(["ffmpeg", "-v", "error", "-y", *hw.decode_args(), "-i", str(full),
         *hw.encoder_args(bitrate, quality="proxy"),
         *(["-maxrate", bitrate, "-bufsize", bitrate] if hw.profile()["video"]["encoder"] == "x264" else []),
         "-g", str(int(round(fpsf / 2))), "-movflags", "+faststart",
         *(["-an"] if screen else ["-c:a", "aac", "-b:a", "96k", "-ac", "1"]), str(tmp)])
    tmp.replace(dst)
    full.unlink(missing_ok=True)
    print(f"[render] {name} source proxy: {dst.stat().st_size / 1e6:.0f} MB in {time.time() - t0:.0f}s", flush=True)
    return dst
