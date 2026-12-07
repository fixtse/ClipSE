"""Face finder shared by the face tools: OpenCV's YuNet model, with the Haar cascade as a fallback."""
from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

MODEL = Path(__file__).resolve().parent / "face_detection_yunet_2023mar.onnx"
_yn = None
_casc = None


def faces(img: np.ndarray, min_px: int = 40, score: float = 0.6) -> list[tuple[int, int, int, int]]:
    """Face boxes (x, y, w, h) in a grey or BGR frame."""
    global _yn, _casc
    bgr = cv2.cvtColor(img, cv2.COLOR_GRAY2BGR) if img.ndim == 2 else img
    h, w = bgr.shape[:2]
    if MODEL.exists() and hasattr(cv2, "FaceDetectorYN"):
        if _yn is None:
            _yn = cv2.FaceDetectorYN.create(str(MODEL), "", (w, h), score, 0.3, 50)
        _yn.setInputSize((w, h))
        _, found = _yn.detect(bgr)
        if found is None:
            return []
        return [tuple(int(v) for v in f[:4]) for f in found if f[2] >= min_px and f[3] >= min_px]
    if _casc is None:
        _casc = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
    g = img if img.ndim == 2 else cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    return [tuple(int(v) for v in r) for r in _casc.detectMultiScale(g, 1.1, 5, minSize=(min_px, min_px))]


def biggest(img: np.ndarray, min_px: int = 40):
    f = faces(img, min_px)
    return max(f, key=lambda r: r[2] * r[3]) if f else None
