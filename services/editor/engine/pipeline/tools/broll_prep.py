#!/usr/bin/env python3
"""Prepare the b-roll pieces listed in `out/broll_jobs.json` (written when a plan is composed).

Each job cuts `duration` seconds of a clip from `start`, at the edit's frame rate, through the same colour chain as
the camera (HDR -> SDR tone mapping plus the clip's own grade), scaled to fit 3840x2160 and held on its last frame
when the clip runs out (plus 0.5 s for the cross-fade into the next piece). Existing files are reused (their names hash every input) and unused ones are removed.

    python pipeline/tools/broll_prep.py <project>
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import soundfile as sf

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from vcut import hw  # noqa: E402
from vcut.color import camera_filter  # noqa: E402
from vcut.common import PROJECTS  # noqa: E402


SR = 48000
PAUSE_DB = -3.0   # music in the pauses, relative to the voice
DUCK_DB = -13.0   # further down while the voice is speaking


def prepare_music(job: dict, dst: Path) -> None:
    """Cut a track to the b-roll's length (looped if shorter), level it, lower it under the voice and fade the ends."""
    src, dur = job["src"], float(job["duration"])
    log = subprocess.run(["ffmpeg", "-nostats", "-i", src, "-af", "ebur128=framelog=quiet", "-f", "null", "-"],
                         capture_output=True, text=True, check=True).stderr
    lufs = float([ln for ln in log.splitlines() if ln.strip().startswith("I:")][-1].split()[1])
    raw = subprocess.run(["ffmpeg", "-v", "error", "-stream_loop", "-1", "-i", src, "-t", f"{dur:.3f}", "-vn", "-ac", "2",
                          "-ar", str(SR), "-f", "f32le", "-"], capture_output=True, check=True).stdout
    x = np.frombuffer(raw, np.float32).reshape(-1, 2).copy()
    t = np.arange(len(x)) / SR
    duck = np.zeros(len(x))
    for a, b in job.get("speech") or []:  # down 0.3 s before the voice, back up over 0.7 s after it
        duck = np.maximum(duck, np.interp(t, [a - 0.4, a - 0.1, b + 0.1, b + 0.8], [0, 1, 1, 0]))
    gain = 10 ** ((float(job["voiceDb"]) + PAUSE_DB - lufs + DUCK_DB * duck) / 20)
    gain *= np.clip(t / 0.4, 0, 1) * np.clip((dur - t) / 1.2, 0, 1)
    tmp = dst.with_suffix(".tmp.wav")
    sf.write(str(tmp), x * gain[:, None].astype(np.float32), SR, subtype="PCM_16")
    tmp.rename(dst)


def main() -> None:
    project = PROJECTS / sys.argv[1]
    jobs = json.loads((project / "out/broll_jobs.json").read_text())
    fps = json.loads((project / "out/edl.json").read_text())["fps"]
    folder = project / "media/broll"
    folder.mkdir(parents=True, exist_ok=True)
    wanted = {Path(j["dst"]).name for j in jobs}
    for old in [*folder.glob("*.mp4"), *folder.glob("*.wav")]:
        if old.name not in wanted:
            old.unlink()
    for n, job in enumerate(jobs, 1):
        dst = project / job["dst"]
        if dst.exists() and dst.stat().st_size > 0:
            continue
        if job.get("music"):
            prepare_music(job, dst)
            print(f"[broll] {n}/{len(jobs)} music {Path(job['src']).name} for {job['duration']:.2f}s", flush=True)
            continue
        src = Path(job["src"])
        dur = float(job["duration"])
        fit = "scale=w='min(3840,iw)':h='min(2160,ih)':force_original_aspect_ratio=decrease:force_divisible_by=2"
        vf = f"{camera_filter(src, job.get('color') or {})}{fit},fps={fps},tpad=stop_mode=clone:stop_duration={dur + 1:.3f},format=yuv420p"
        tmp = dst.with_suffix(".tmp.mp4")
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{float(job['start']):.3f}",
                        # A clip's out point: nothing after it is shown (the last frame is held instead).
                        *(["-t", f"{max(0.05, float(job['end']) - float(job['start'])):.3f}"] if job.get("end") else []),
                        "-i", str(src), "-an",
                        "-vf", vf, "-t", f"{dur + 0.5:.3f}", *hw.encoder_args("40M"), "-r", fps, "-movflags", "+faststart",
                        str(tmp)], check=True)
        tmp.rename(dst)
        print(f"[broll] {n}/{len(jobs)} {src.name} @ {job['start']}s for {dur:.2f}s -> {dst.name}", flush=True)
    print(f"[broll] {len(jobs)} pieces ready")


if __name__ == "__main__":
    main()
