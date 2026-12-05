"""Group 5-fps `ocr_boxes.py` hits into continuous blur tracks on the source clock (`privacy_tracks.json`).

Map these source-clock tracks onto the cut timeline via `Plan.blur_src()` in your project's `make_plan.py`.
Automatically accounts for `layout.window.cropTop` when present in `out/layout.json`.

Usage:
  uv run --project pipeline python pipeline/tools/privacy_tracks.py projects/<name> [ocr_boxes.json]
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

P = Path(sys.argv[1])
boxes_path = Path(sys.argv[2]) if len(sys.argv) > 2 else P / "work/ocr_boxes.json"
hits = json.loads(boxes_path.read_text())

layout_path = P / "out/layout.json"
crop_top = 0.0
if layout_path.exists():
    win = json.loads(layout_path.read_text()).get("window")
    if win:
        crop_top = float(win.get("cropTop", 0.0))

boxes = [(h["t"], h["k"], h["x"], h["y"], h["x"] + h["w"], h["y"] + h["h"], h["s"]) for h in sorted(hits, key=lambda r: r["t"])]


def iou(a, b) -> float:
    inter = max(0, min(a[2], b[2]) - max(a[0], b[0])) * max(0, min(a[3], b[3]) - max(a[1], b[1]))
    denom = max(1e-9, min((a[2] - a[0]) * (a[3] - a[1]), (b[2] - b[0]) * (b[3] - b[1])))
    return inter / denom


tracks = []
for b in boxes:
    best = None
    for tr in tracks:
        lb = tr["last"]
        if tr["kind"] == b[1] and 0 <= b[0] - tr["t1"] <= 0.45 and iou(lb[2:6], b[2:6]) > 0.6:
            best = tr
            break
    if best:
        best["t1"] = b[0]
        best["last"] = b
        best["box"] = [min(best["box"][0], b[2]), min(best["box"][1], b[3]),
                       max(best["box"][2], b[4]), max(best["box"][3], b[5])]
        best["n"] += 1
    else:
        tracks.append({"kind": b[1], "t0": b[0], "t1": b[0], "last": b, "box": list(b[2:6]), "n": 1, "first": b[6]})

out = []
vis_h = max(1e-6, 1.0 - crop_top)
for tr in tracks:
    x0, y0, x1, y1 = tr["box"]
    pad = 0.008
    a = max(0.0, tr["t0"] - 0.4)
    b = tr["t1"] + 0.4
    yv0 = (y0 - crop_top) / vis_h
    yv1 = (y1 - crop_top) / vis_h
    out.append({
        "a": round(a, 2), "b": round(b, 2),
        "x": round(max(0.0, x0 - pad), 4),
        "y": round(max(0.0, yv0 - pad), 4),
        "w": round(min(1.0, (x1 - x0) + 2 * pad), 4),
        "h": round(min(1.0, (yv1 - yv0) + 2 * pad), 4),
        "kind": tr["kind"],
        "note": f"{tr['kind']}: {tr['first'][:32]} ({tr['n']} frames)",
    })

out.sort(key=lambda o: o["a"])
dst = P / "privacy_tracks.json"
dst.write_text(json.dumps(out, indent=2) + "\n")
print(f"{len(out)} blur tracks -> {dst}")
