"""Voice isolation with NVIDIA Maxine's denoiser (the engine of the HUSH virtual microphone), run offline on a file.

HUSH downloads Maxine's Audio Effects runtime and the denoiser model built for this GPU into
`~/.local/share/hush/sdk/<version>/`; mount that folder (read-only) and point `VCUT_MAXINE_SDK` at the version
directory. The model works on 48 kHz mono in fixed 10 ms frames, so a file is fed frame by frame through
`NvAFX_Run`: sample-exact, much faster than real time, and without touching the live audio devices.

Usage: python -m vcut.denoise <in.wav> <out.wav> [--intensity 0-1]
"""
from __future__ import annotations

import argparse
import ctypes
import os
import subprocess
from pathlib import Path

import numpy as np

SR = 48000


def sdk_dir() -> Path | None:
    """The Maxine SDK version folder (`.../hush/sdk/2.1.0`), or None when it is not mounted."""
    env = os.environ.get("VCUT_MAXINE_SDK")
    roots = [Path(env)] if env else [Path("/hush/sdk"), Path.home() / ".local/share/hush/sdk"]
    for root in roots:
        if (root / "nvafx/lib/libnv_audiofx.so.2").is_file():
            return root
        versions = sorted((p for p in root.glob("*") if (p / "nvafx/lib/libnv_audiofx.so.2").is_file()), reverse=True) \
            if root.is_dir() else []
        if versions:
            return versions[0]
    return None


def gpu_arch() -> str:
    out = subprocess.run(["nvidia-smi", "--query-gpu=compute_cap", "--format=csv,noheader"], capture_output=True,
                         text=True, check=True).stdout.split()[0]
    return "sm_" + out.replace(".", "")


def model_dirs(sdk: Path) -> list[Path]:
    """Where HUSH keeps the denoiser models built per GPU: its cache (`~/.cache/hush/models`, mounted at
    `/hush-models`) or the SDK's own feature folder."""
    env = os.environ.get("VCUT_MAXINE_MODELS")
    return [Path(env)] if env else [Path("/hush-models"), Path.home() / ".cache/hush/models",
                                    sdk / "features/denoiser/models"]


def model_path(sdk: Path) -> tuple[Path, int] | None:
    """The denoiser model for this GPU and its effect version (v2 model preferred)."""
    arch = gpu_arch()
    for root in model_dirs(sdk):
        for name, version in (("denoiser_v2_48k.trtpkg", 2), ("denoiser_48k.trtpkg", 1)):
            if (root / arch / name).is_file():
                return root / arch / name, version
    return None


def available() -> str | None:
    """None when voice isolation can run; otherwise why not (shown to the creator)."""
    sdk = sdk_dir()
    if not sdk:
        return "the NVIDIA Maxine runtime is not installed: open HUSH once and let it download its engine"
    try:
        if not model_path(sdk):
            return f"no Maxine denoiser model for this GPU ({gpu_arch()}): download it in HUSH (Download & set up)"
    except (OSError, subprocess.CalledProcessError, IndexError):
        return "no NVIDIA GPU is visible"
    return None


class _Maxine:
    def __init__(self, sdk: Path):
        # The runtime finds its CUDA and denoiser libraries next to it; load them first so the dlopen inside succeeds.
        for lib in ("external/cuda/lib", "features/denoiser/lib", "nvafx/lib"):
            for so in sorted((sdk / lib).glob("*.so.*")):
                try:
                    ctypes.CDLL(str(so), mode=ctypes.RTLD_GLOBAL)
                except OSError:
                    pass
        os.environ.setdefault("NVAFX_SDK", str(sdk))
        self.lib = ctypes.CDLL(str(sdk / "nvafx/lib/libnv_audiofx.so.2"), mode=ctypes.RTLD_GLOBAL)
        L = self.lib
        H = ctypes.c_void_p
        L.NvAFX_CreateEffect.argtypes = [ctypes.c_char_p, ctypes.POINTER(H)]
        L.NvAFX_SetString.argtypes = [H, ctypes.c_char_p, ctypes.c_char_p]
        L.NvAFX_SetU32.argtypes = [H, ctypes.c_char_p, ctypes.c_uint]
        L.NvAFX_SetFloat.argtypes = [H, ctypes.c_char_p, ctypes.c_float]
        L.NvAFX_GetU32.argtypes = [H, ctypes.c_char_p, ctypes.POINTER(ctypes.c_uint)]
        L.NvAFX_Load.argtypes = [H]
        L.NvAFX_Run.argtypes = [H, ctypes.POINTER(ctypes.POINTER(ctypes.c_float)),
                                ctypes.POINTER(ctypes.POINTER(ctypes.c_float)), ctypes.c_uint, ctypes.c_uint]
        L.NvAFX_DestroyEffect.argtypes = [H]
        for f in ("NvAFX_CreateEffect", "NvAFX_SetString", "NvAFX_SetU32", "NvAFX_SetFloat", "NvAFX_GetU32",
                  "NvAFX_Load", "NvAFX_Run", "NvAFX_DestroyEffect"):
            getattr(L, f).restype = ctypes.c_int

    def check(self, status: int, what: str) -> None:
        if status != 0:
            raise RuntimeError(f"Maxine {what} failed (NvAFX status {status})")


def isolate(src: Path, dst: Path, intensity: float = 1.0) -> dict:
    """Denoise `src` (any audio the ffmpeg can read) into a 48 kHz WAV `dst` with the same channel count and length.
    The voice is processed as mono (the mic is mono; a stereo file's channels are averaged) and copied to every
    channel. Returns what was used."""
    import soundfile as sf

    sdk = sdk_dir()
    why = available()
    if why or not sdk:
        raise RuntimeError(f"Voice isolation is unavailable: {why}")
    libs = [str(sdk / d) for d in ("nvafx/lib", "external/cuda/lib", "features/denoiser/lib")]
    if not all(d in os.environ.get("LD_LIBRARY_PATH", "").split(":") for d in libs):
        # The runtime loads its denoiser plugin by name, which only the library search path set at start-up finds:
        # run in a child process that has it (as HUSH starts hushd).
        import json
        import sys
        env = {**os.environ, "LD_LIBRARY_PATH": ":".join([*libs, os.environ.get("LD_LIBRARY_PATH", "")]).rstrip(":")}
        out = subprocess.run([sys.executable, "-m", "vcut.denoise", str(src), str(dst), "--intensity", str(intensity),
                              "--json"], env=env, capture_output=True, text=True, cwd=str(Path(__file__).parents[1]))
        if out.returncode != 0:
            raise RuntimeError(f"Voice isolation failed: {(out.stderr or out.stdout).strip()[-400:]}")
        return json.loads(out.stdout.strip().splitlines()[-1])
    model, version = model_path(sdk)  # type: ignore[misc]
    data, sr = sf.read(str(src), dtype="float32", always_2d=True)
    if sr != SR:
        raise RuntimeError(f"voice isolation needs 48 kHz audio, got {sr} Hz")
    channels = data.shape[1]
    mono = np.ascontiguousarray(data.mean(axis=1), dtype=np.float32)

    mx = _Maxine(sdk)
    L = mx.lib
    h = ctypes.c_void_p()
    mx.check(L.NvAFX_CreateEffect(b"denoiser", ctypes.byref(h)), "CreateEffect")
    try:
        mx.check(L.NvAFX_SetString(h, b"model_path", str(model).encode()), "SetString(model_path)")
        mx.check(L.NvAFX_SetU32(h, b"sample_rate", SR), "SetU32(sample_rate)")
        mx.check(L.NvAFX_SetU32(h, b"effect_version", version), "SetU32(effect_version)")
        mx.check(L.NvAFX_SetFloat(h, b"intensity_ratio", float(min(1.0, max(0.0, intensity)))), "SetFloat(intensity_ratio)")
        mx.check(L.NvAFX_Load(h), "Load")
        n = ctypes.c_uint()
        mx.check(L.NvAFX_GetU32(h, b"num_samples_per_frame", ctypes.byref(n)), "GetU32(num_samples_per_frame)")
        frame = n.value
        total = len(mono)
        # Extra frames at the end flush the model's look-ahead delay (measured below) out of it.
        padded = np.zeros(((total + MAX_DELAY + frame - 1) // frame + 1) * frame, np.float32)
        padded[:total] = mono
        out = np.zeros_like(padded)
        fptr = ctypes.POINTER(ctypes.c_float)
        for i in range(0, len(padded), frame):
            inp = padded[i:i + frame]
            o = out[i:i + frame]
            ip = (fptr * 1)(inp.ctypes.data_as(fptr))
            op = (fptr * 1)(o.ctypes.data_as(fptr))
            mx.check(L.NvAFX_Run(h, ip, op, frame, 1), "Run")
    finally:
        L.NvAFX_DestroyEffect(h)
    delay = measure_delay(mono, out)
    clean = out[delay:delay + total]
    sf.write(str(dst), np.repeat(clean[:, None], channels, axis=1), SR, subtype="PCM_24")
    return {"engine": "maxine", "model": model.name, "arch": model.parent.name, "intensity": intensity,
            "frame": frame, "delaySamples": delay, "seconds": round(total / SR, 2)}


MAX_DELAY = SR // 5  # the denoiser delays its output by a few frames (40 ms for denoiser_v2_48k); never more than 200 ms


def measure_delay(dry: np.ndarray, wet: np.ndarray) -> int:
    """How many samples later the denoised voice comes out, by cross-correlating the loudest stretch of speech
    (FFT, up to 30 s). Shifting the output back by it keeps the voice sample-aligned with the picture."""
    win = min(len(dry), 30 * SR)
    if win < SR // 2:
        return 0
    # The loudest 30 s window: the most speech to correlate.
    hop = SR * 5
    starts = range(0, max(1, len(dry) - win + 1), hop)
    s = max(starts, key=lambda i: float(np.square(dry[i:i + win:16]).sum()))
    a = dry[s:s + win].astype(np.float64)
    b = wet[s:s + win + MAX_DELAY].astype(np.float64)
    n = 1 << int(np.ceil(np.log2(len(a) + len(b))))
    corr = np.fft.irfft(np.fft.rfft(b, n) * np.conj(np.fft.rfft(a, n)), n)[:MAX_DELAY + 1]
    return int(np.argmax(corr))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("src", type=Path)
    ap.add_argument("dst", type=Path)
    ap.add_argument("--intensity", type=float, default=1.0)
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    info = isolate(a.src, a.dst, a.intensity)
    print(__import__("json").dumps(info) if a.json else info)


if __name__ == "__main__":
    main()
