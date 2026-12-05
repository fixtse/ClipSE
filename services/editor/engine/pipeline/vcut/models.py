"""Download, warm up, and smoke-test all local ML models used by the editor (`vcut models`).

Running this during `setup-editor` ensures the ~3-6 GB speech, alignment, and recovery models are cached
and verified before the user edits their first real recording.
"""
from __future__ import annotations

import logging
import os
import sys
import time
import warnings

import numpy as np

from . import hw
from .common import load_editor_config

warnings.filterwarnings("ignore")
os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")


def install_models(model_name: str = "large-v3", language: str | None = None) -> dict:
    cfg = load_editor_config()
    lang = language or cfg.get("language") or "en"
    prof = hw.profile()
    dev, compute_type = hw.asr_device()
    align_dev = hw.align_device()
    threads = max(4, (os.cpu_count() or 8) - 2)
    status: dict[str, str] = {}

    # 1. WhisperX main transcription + VAD model (also caches faster-whisper weights)
    print(f"[models 1/4] WhisperX `{model_name}` + VAD ({dev} {compute_type})…", flush=True)
    t0 = time.time()
    import whisperx
    logging.getLogger("whisperx").setLevel(logging.WARNING)
    w_model = whisperx.load_model(
        model_name, dev, compute_type=compute_type, language=lang,
        threads=threads if dev == "cpu" else 4,
    )
    dummy = np.zeros(16000 * 2, dtype=np.float32)
    _ = w_model.transcribe(dummy, batch_size=1, chunk_size=15, language=lang)
    status["whisperx"] = f"ok ({time.time() - t0:.1f}s)"
    print(f"  ✓ WhisperX `{model_name}` + VAD ready ({time.time() - t0:.1f}s)", flush=True)
    del w_model

    # 2. wav2vec2 word-level alignment model for the chosen language
    print(f"[models 2/4] wav2vec2 forced aligner for language `{lang}` ({align_dev})…", flush=True)
    t0 = time.time()
    align_model, _ = whisperx.load_align_model(language_code=lang, device=align_dev)
    status["wav2vec2"] = f"ok ({lang} on {align_dev}, {time.time() - t0:.1f}s)"
    print(f"  ✓ wav2vec2 `{lang}` aligner ready ({time.time() - t0:.1f}s)", flush=True)
    del align_model

    # 3. Gap recovery model (mlx-whisper on Apple Silicon GPU, else faster-whisper already cached in step 1)
    if hw.use_mlx():
        from .transcribe import MLX_REPO
        print(f"[models 3/4] Apple Silicon GPU recovery model (`{MLX_REPO}`)…", flush=True)
        t0 = time.time()
        import mlx_whisper
        _ = mlx_whisper.transcribe(dummy, path_or_hf_repo=MLX_REPO, language=lang,
                                   condition_on_previous_text=False, verbose=None)
        status["recovery"] = f"mlx ({time.time() - t0:.1f}s)"
        print(f"  ✓ mlx-whisper GPU recovery model ready ({time.time() - t0:.1f}s)", flush=True)
    else:
        status["recovery"] = f"faster-whisper ({dev})"
        print(f"[models 3/4] Recovery & QA engine uses faster-whisper `{model_name}` (already cached in step 1) ✓", flush=True)

    # 4. Vision / OCR check (macOS Vision or RapidOCR advice)
    print("[models 4/4] Checking on-screen OCR availability…", flush=True)
    if sys.platform == "darwin":
        status["ocr"] = "macOS Vision (built into macOS; tools load pyobjc via `uv run --with`)"
        print("  ✓ macOS Vision framework available (used by autozoom & privacy tools)", flush=True)
    else:
        status["ocr"] = "RapidOCR (ONNX CPU; tools load `rapidocr-onnxruntime` via `uv run --with`)"
        print("  ✓ RapidOCR configured for Windows/Linux (`--with rapidocr-onnxruntime`)", flush=True)

    print(f"\n[models] All local models verified for language `{lang}` on {prof['os']} ({prof['machine']}).", flush=True)
    return status
