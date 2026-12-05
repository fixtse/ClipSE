"""On-screen OCR & bounding boxes: macOS Vision on macOS, RapidOCR (ONNX CPU) on Windows/Linux.

Used by:
  - `pipeline/tools/autozoom.py` (find spoken button labels like "Connect" or "Settings" on screen)
  - `pipeline/tools/ocr_scan.py` (fast privacy pass over the kept cut)
  - `pipeline/tools/ocr_boxes.py` (frame-accurate bounding boxes of emails, keys, or custom patterns)

Tool invocation dependencies:
  macOS:          `--with pyobjc-framework-Vision --with pyobjc-framework-Quartz`
  Windows/Linux:  `--with rapidocr-onnxruntime --with "opencv-python-headless<4.12"`
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

_rapid = None


def read(png: Path | str, fast: bool = False) -> list[tuple[str, float, tuple[float, float, float, float]]]:
    """Return `(text, confidence, (x, y, w, h))` as 0..1 image fractions (origin top-left), one per detected line."""
    if sys.platform == "darwin":
        try:
            return _vision(Path(png), fast)
        except ImportError:
            pass
    return _rapidocr(Path(png))


def read_matches(png: Path | str, patterns: list[tuple[str, re.Pattern]], full_line_kinds: set[str] | None = None) -> list[dict]:
    """Find regex matches inside OCR lines and return sub-line (or full-line) bounding boxes:
    `[{"k": kind, "s": matched_str, "line": full_line, "x": x, "y": y, "w": w, "h": h}]`."""
    full_line_kinds = full_line_kinds or set()
    if sys.platform == "darwin":
        try:
            return _vision_matches(Path(png), patterns, full_line_kinds)
        except ImportError:
            pass
    out = []
    for line, _conf, (lx, ly, lw, lh) in _rapidocr(Path(png)):
        n = max(1, len(line))
        for kind, rx in patterns:
            for m in rx.finditer(line):
                if kind in full_line_kinds:
                    bx, bw = lx, lw
                else:
                    bx = lx + lw * (m.start() / n)
                    bw = lw * max(0.02, (m.end() - m.start()) / n)
                out.append({"k": kind, "s": m.group(0), "line": line, "x": bx, "y": ly, "w": bw, "h": lh})
    return out


def _vision(png: Path, fast: bool):
    import Vision
    from Foundation import NSURL
    req = Vision.VNRecognizeTextRequest.alloc().init()
    req.setRecognitionLevel_(1 if fast else 0)
    if not fast:
        req.setUsesLanguageCorrection_(False)
    Vision.VNImageRequestHandler.alloc().initWithURL_options_(NSURL.fileURLWithPath_(str(png)), None).performRequests_error_([req], None)
    res = []
    for r in req.results() or []:
        c = r.topCandidates_(1)[0]
        bb = r.boundingBox()
        res.append((str(c.string()), float(c.confidence()),
                    (bb.origin.x, 1 - bb.origin.y - bb.size.height, bb.size.width, bb.size.height)))
    return res


def _vision_matches(png: Path, patterns: list[tuple[str, re.Pattern]], full_line_kinds: set[str]) -> list[dict]:
    import Vision
    from Foundation import NSMakeRange, NSURL
    req = Vision.VNRecognizeTextRequest.alloc().init()
    req.setRecognitionLevel_(0)
    Vision.VNImageRequestHandler.alloc().initWithURL_options_(NSURL.fileURLWithPath_(str(png)), None).performRequests_error_([req], None)
    out = []
    for r in req.results() or []:
        cand = r.topCandidates_(1)[0]
        s = str(cand.string())
        for kind, rx in patterns:
            for m in rx.finditer(s):
                if kind in full_line_kinds:
                    bb = r.boundingBox()
                else:
                    o, _err = cand.boundingBoxForRange_error_(NSMakeRange(m.start(), m.end() - m.start()), None)
                    if o is None:
                        continue
                    bb = o.boundingBox()
                out.append({
                    "k": kind, "s": m.group(0), "line": s,
                    "x": float(bb.origin.x), "y": float(1 - bb.origin.y - bb.size.height),
                    "w": float(bb.size.width), "h": float(bb.size.height),
                })
    return out


def _rapidocr(png: Path):
    global _rapid
    try:
        from rapidocr_onnxruntime import RapidOCR
    except ImportError:
        raise SystemExit("OCR requires RapidOCR on this OS: run with `uv run --project pipeline --with rapidocr-onnxruntime --with \"opencv-python-headless<4.12\" …`")
    import cv2
    if _rapid is None:
        _rapid = RapidOCR()
    img = cv2.imread(str(png))
    H, W = img.shape[:2]
    found, _ = _rapid(img)
    res = []
    for box, text, conf in found or []:
        xs, ys = [p[0] for p in box], [p[1] for p in box]
        res.append((text, float(conf), (min(xs) / W, min(ys) / H, (max(xs) - min(xs)) / W, (max(ys) - min(ys)) / H)))
    return res
