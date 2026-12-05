"""Auto-zoom proposals on pointing phrases ("click on X", "press X", "right here", "look at").

Uses `vcut.ocr` (macOS Vision on Mac, RapidOCR on Windows/Linux) + cursor template matching (`cursors/`).
Writes `out/layout_autozoom.json` (layout + 1.6x `zooms` + `marks`) and `out/autozoom.md`.

Usage:
  macOS:          uv run --project pipeline --with pyobjc-framework-Vision --with pyobjc-framework-Quartz --with "opencv-python-headless<4.12" python pipeline/tools/autozoom.py <name>
  Windows/Linux:  uv run --project pipeline --with rapidocr-onnxruntime --with "opencv-python-headless<4.12" python pipeline/tools/autozoom.py <name>
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from vcut import ocr  # noqa: E402

NAMED = {"click", "clicking", "clicked", "press", "pressing", "tap", "select", "hit", "type", "typing"}
SKIP = {"on", "in", "the", "this", "that", "these", "those", "a", "an", "into", "onto", "to", "again", "just"}
STOP_AFTER = {"and", "then", "to", "so", "it", "or", "but", "which", "will", "button", "right", "here", "now"}
UNNAMED = [("right", "here"), ("over", "here"), ("one", "here"), ("look", "at"), ("look", "what"), ("in", "here")]
GENERIC = {"button", "buttons", "icon", "icons", "it", "one", "link", "tab", "option", "here", "there", "them"}
MIN_GAP, SCALE = 8.0, 1.6
CURSORS = None


def norm(w: str) -> str:
    return re.sub(r"[^a-z0-9/]", "", w.lower())


def triggers(words: list[dict]) -> list[dict]:
    out = []
    n = len(words)
    for i, w in enumerate(words):
        t = norm(w["w"])
        if t in NAMED:
            j = i + 1
            while j < n and norm(words[j]["w"]) in SKIP:
                j += 1
            tgt = []
            while j < n and len(tgt) < 3:
                k = norm(words[j]["w"])
                if not k or k in STOP_AFTER:
                    break
                tgt.append(words[j]["w"].strip(".,!?:;\"'"))
                if re.search(r"[.,!?:;]$", words[j]["w"]):
                    break
                j += 1
            if tgt and all(norm(x) in GENERIC for x in tgt):
                tgt = []
            out.append({"i": i, "t": w["start"], "say": " ".join(x["w"] for x in words[max(0, i - 3): i + 6]),
                        "target": " ".join(tgt) or None, "verb": t})
        for a, b in UNNAMED:
            if t == a and i + 1 < n and norm(words[i + 1]["w"]) == b:
                out.append({"i": i, "t": w["start"], "say": " ".join(x["w"] for x in words[max(0, i - 4): i + 5]),
                            "target": None, "verb": f"{a} {b}"})
    out.sort(key=lambda x: x["t"])
    return out


def sentence_end(words: list[dict], i: int) -> float:
    for j in range(i, min(len(words), i + 25)):
        if re.search(r"[.!?]$", words[j]["w"]):
            return words[j]["end"]
    return words[min(len(words) - 1, i + 12)]["end"]


def frame_at(video: Path, t: float, tmp: Path, tag: str) -> np.ndarray:
    p = tmp / f"{tag}.png"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{t:.3f}", "-i", str(video), "-frames:v", "1", str(p)], check=True)
    return cv2.imread(str(p))


def match_text(target: str, boxes, near: tuple | None = None) -> tuple | None:
    tg = [norm(x) for x in target.split() if norm(x)]
    if not tg:
        return None
    cands = []
    for text, _conf, bb in boxes:
        tx = [norm(x) for x in text.split()]
        joined = "".join(tx)
        hit = sum(1.0 if x in tx else (0.5 if len(x) > 3 and x in joined else 0) for x in tg) / len(tg)
        if hit < 0.5:
            continue
        score = hit - 0.04 * max(0, len(tx) - len(tg)) - 0.004 * max(0, len(text) - len(target) - 3)
        if near:
            cx, cy = bb[0] + bb[2] / 2, bb[1] + bb[3] / 2
            score -= 2.0 * ((cx - near[0]) ** 2 + (cy - near[1]) ** 2) ** 0.5
        cands.append((score, text, bb))
    return max(cands) if cands else None


def find_pointer(img: np.ndarray) -> tuple | None:
    global CURSORS
    if CURSORS is None:
        d = Path(__file__).parent / "cursors"
        CURSORS = [(cv2.imread(str(p), 0), (cv2.imread(str(p).replace(".png", "_mask.png"), 0) > 0).astype(np.uint8))
                   for p in sorted(d.glob("*.png")) if not p.name.endswith("_mask.png")]
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    best = None
    for c, m in CURSORS:
        r = np.nan_to_num(cv2.matchTemplate(g, c, cv2.TM_CCOEFF_NORMED, mask=m), nan=-1, posinf=-1, neginf=-1)
        _, mx, _, ml = cv2.minMaxLoc(r)
        r[max(0, ml[1] - 30): ml[1] + 30, max(0, ml[0] - 30): ml[0] + 30] = -1
        cand = (mx, mx - r.max(), (ml[0] + c.shape[1] / 2) / g.shape[1], (ml[1] + c.shape[0] / 2) / g.shape[0])
        if best is None or cand[0] > best[0]:
            best = cand
    return (best[2], best[3]) if best and best[0] >= 0.83 and best[1] >= 0.035 else None


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("project")
    ap.add_argument("--from", dest="t0", type=float, default=0)
    ap.add_argument("--to", dest="t1", type=float, default=1e9)
    a = ap.parse_args()

    P = Path("projects") / a.project / "out"
    subprocess.run([sys.executable, "pipeline/tools/hybrid_plan.py", a.project],
                   check=True, capture_output=True)
    plan = json.loads((P / "hybrid/plan.json").read_text())
    fps = plan["fps"]
    plain = [(r["cut0"] / fps, r["cut1"] / fps) for r in plan["runs"] if r["kind"] == "ffmpeg"]
    words = json.loads((P / "transcript_cut.json").read_text())["words"]
    layout = json.loads((P / "layout.json").read_text()) if (P / "layout.json").exists() else {"full": [], "punchIn": 1.08}
    scr = P / "screen_cut.mp4"
    sw, sh = (int(x) for x in subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v", "-show_entries",
              "stream=width,height", "-of", "csv=p=0", str(scr)], capture_output=True, text=True).stdout.strip().split(","))

    win = layout.get("window")
    if win:
        ct = win.get("cropTop", 0.0)
        to_out = lambda x, y: (x, max(0.0, (y - ct) / max(1e-6, 1 - ct)))
        card_x = 1.0
    else:
        k = max(1920 / sw, 1080 / sh)
        ox, oy = (sw * k - 1920) / 2, (sh * k - 1080) / 2
        to_out = lambda x, y: ((x * sw * k - ox) / 1920, (y * sh * k - oy) / 1080)
        card_x = layout.get("card", {}).get("x", 0.7085)

    zooms, log, cands, taken = [], [], [], []
    tmp = Path(tempfile.mkdtemp())
    for tr in triggers(words):
        t = tr["t"]
        if not (a.t0 <= t < a.t1):
            continue
        row = {**tr, "result": ""}
        log.append(row)
        rng = next(((s, e) for s, e in plain if s <= t - 0.3 and t + 1.5 <= e), None)
        if not rng:
            row["result"] = "skip: graphics / full-screen head / image active"
            continue
        f0 = frame_at(scr, t, tmp, "f0")
        ptr = find_pointer(f0)
        for dt in (0.3, -0.3, 0.6):
            if ptr:
                break
            ptr = find_pointer(frame_at(scr, max(0, t + dt), tmp, "fp"))
        cv2.imwrite(str(tmp / "ocr.png"), f0)
        box, how, mark = None, None, None
        if tr["target"]:
            m = match_text(tr["target"], ocr.read(tmp / "ocr.png", fast=False), ptr)
            if not m:
                f1 = frame_at(scr, t + 0.8, tmp, "f1")
                cv2.imwrite(str(tmp / "ocr.png"), f1)
                m = match_text(tr["target"], ocr.read(tmp / "ocr.png", fast=False), ptr or find_pointer(f1))
            if m:
                box, how, mark = m[2], f"OCR \"{m[1][:40]}\"" + (" near pointer" if ptr else ""), m[2]
        if box is None and ptr:
            box, how = (ptr[0] - 0.01, ptr[1] - 0.01, 0.02, 0.02), "mouse pointer"
        if box is None:
            row["result"] = "skip: target not found on screen"
            continue
        cx, cy = to_out(box[0] + box[2] / 2, box[1] + box[3] / 2)
        if cx > card_x - 0.02:
            row["result"] = "skip: target sits behind face card"
            continue
        end = min(max(sentence_end(words, tr["i"]), t + 2.5), t + 5, rng[1] - 0.1)
        z = {"from": round(max(rng[0], t - 0.35), 3), "to": round(end, 3), "x": round(cx, 4), "y": round(cy, 4),
             "scale": SCALE, "note": f"auto: \"{tr['say']}\" ({how})"}
        if mark:
            mx, my = to_out(mark[0], mark[1])
            mx2, my2 = to_out(mark[0] + mark[2], mark[1] + mark[3])
            z["marks"] = [{"x": round(mx, 4), "y": round(my, 4), "w": round(mx2 - mx, 4), "h": round(my2 - my, 4)}]
        prio = 0 if how.startswith("OCR") else (1 if tr["target"] or tr["verb"] in NAMED else 2)
        cands.append((prio, t, z, row, how, cx, cy))
        row["result"] = "candidate"

    for prio, t, z, row, how, cx, cy in sorted(cands, key=lambda c: (c[0], c[1])):
        clash = next((zt for zt in taken if abs(zt - t) < MIN_GAP), None)
        if clash is not None:
            row["result"] = f"skip: {abs(t - clash):.1f}s from stronger zoom"
            continue
        taken.append(t)
        zooms.append(z)
        row["result"] = f"ZOOM {z['from']:.1f}-{z['to']:.1f}s at ({cx:.2f}, {cy:.2f}) via {how}"
    zooms.sort(key=lambda z: z["from"])
    out = {**layout, "zooms": (layout.get("zooms") or []) + zooms}
    (P / "layout_autozoom.json").write_text(json.dumps(out, indent=2) + "\n")
    md = [
        f"# Auto-zoom proposals: {a.project}",
        "",
        f"{len(zooms)} zooms proposed from {len(log)} pointing moments.",
        "",
        "| cut time | said | result |",
        "|---|---|---|",
    ]
    md += [f"| {int(r['t'] // 60)}:{r['t'] % 60:04.1f} | {r['say']} | {r['result']} |" for r in log]
    (P / "autozoom.md").write_text("\n".join(md) + "\n")
    print("\n".join(md))


if __name__ == "__main__":
    main()
