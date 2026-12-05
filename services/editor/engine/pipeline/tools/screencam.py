"""Action-following screen camera for framed-window screen recordings (`pipeline/tools/screencam.py`).

Zooms the screen recording only where localized action happens — a moving mouse pointer, active typing,
or a menu/dialog opening — and returns cleanly to full-screen everywhere else.

Workflow (for `layout.window` + `layout.cam` rendered by `Main.tsx` `camAt()`):
  1. Track cursor + UI changes across `out/proxy/screen_cut.mp4` (5 fps, 8 parallel workers):
       uv run --project pipeline --with "opencv-python-headless<4.12" python pipeline/tools/screencam.py track projects/<name>
  2. Propose smooth shots (`work/cam2/shots.json`, automatically skipping `full`, `phones`, and graphics):
       uv run --project pipeline --with "opencv-python-headless<4.12" python pipeline/tools/screencam.py plan projects/<name>
  3. Render 6-frame verification contact sheets (`work/cam2/sheets/sNN.jpg` — green = camera rect, red = face card, yellow = cursor):
       uv run --project pipeline --with "opencv-python-headless<4.12" python pipeline/tools/screencam.py sheets projects/<name>

Inspect every contact sheet, drop any unwanted shots in `make_plan.py` (e.g. `cam_drop.json`), and assign the kept
shots (`{from, to, x, y, w, h}` in cut seconds / visible-window fractions) to `layout["cam"]`.

Framing rules enforced automatically:
  - Zoom only while action stays inside a <= 40% x 34% box for >= 2.0 s; exit before scrolls or app/page switches.
  - Parked pointers, wandering pointers without UI changes, and ticking timers/spinners do not trigger zooms.
  - Widens horizontally to include complete text lines (`widen()`), zooms 1.3x-2.0x clear of the corner face card,
    and keeps >= 2.5 s of full-screen breathing room between shots in different locations.
"""
from __future__ import annotations

import json
import subprocess
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import cv2
import numpy as np

FPS = 5
MAX_BOX_W, MAX_BOX_H = 0.40, 0.34
MIN_SHOT, GAP_FULL, LEAD = 2.0, 2.5, 0.3
S_MAX, S_MIN = 2.0, 1.3
CUR = Path(__file__).parent / "cursors"


def size(video: Path) -> tuple[int, int]:
    o = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height", "-of", "csv=p=0", str(video)],
        capture_output=True, text=True,
    ).stdout.strip().split(",")
    return int(o[0]), int(o[1])


def duration(video: Path) -> float:
    return float(
        subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(video)],
            capture_output=True, text=True,
        ).stdout
    )


# ------------------------------------------------------------------ track
TPL = None


def templates():
    global TPL
    if TPL is None:
        TPL = []
        for p in sorted(CUR.glob("*.png")):
            if p.name.endswith("_mask.png"):
                continue
            c = cv2.imread(str(p), 0)
            m = (cv2.imread(str(p).replace(".png", "_mask.png"), 0) > 0).astype(np.uint8)
            for s in (1.1, 1.25):
                TPL.append((p.stem, cv2.resize(c, None, fx=s, fy=s), cv2.resize(m, None, fx=s, fy=s, interpolation=cv2.INTER_NEAREST)))
    return TPL


def pointer(g: np.ndarray):
    best = None
    for name, c, m in templates():
        r = np.nan_to_num(cv2.matchTemplate(g, c, cv2.TM_CCOEFF_NORMED, mask=m), nan=-1, posinf=-1, neginf=-1)
        _, mx, _, ml = cv2.minMaxLoc(r)
        r[max(0, ml[1] - 25): ml[1] + 25, max(0, ml[0] - 25): ml[0] + 25] = -1
        cand = (float(mx), float(mx - r.max()), name, ml[0], ml[1], c.shape[1], c.shape[0])
        if best is None or cand[0] > best[0]:
            best = cand
    return best


def changes(a: np.ndarray, b: np.ndarray, ptrs: list, W: int, H: int):
    m = (cv2.absdiff(a, b) > 22).astype(np.uint8)
    for p in ptrs:
        if p:
            x, y, w, h = p
            m[max(0, y - 6): y + h + 6, max(0, x - 6): x + w + 6] = 0
    frac = float(m.mean())
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((9, 9), np.uint8))
    _, _, st, _ = cv2.connectedComponentsWithStats(m)
    comps = [
        [round(int(s[0]) / W, 4), round(int(s[1]) / H, 4), round(int(s[2]) / W, 4), round(int(s[3]) / H, 4), int(s[4])]
        for s in st[1:]
        if s[4] >= 25
    ]
    comps.sort(key=lambda c: -c[4])
    return frac, comps[:8]


def _screen_src(proj: Path) -> Path:
    proxy = proj / "out/proxy/screen_cut.mp4"
    return proxy if proxy.exists() else proj / "out/screen_cut.mp4"


def track_part(args):
    proj, a, b, part = args
    src = _screen_src(proj)
    W, H = size(src)
    pr = subprocess.Popen(
        ["ffmpeg", "-v", "error", "-ss", str(a), "-t", str(b - a), "-i", str(src), "-vf", f"fps={FPS},format=gray", "-f", "rawvideo", "-"],
        stdout=subprocess.PIPE,
    )
    rows, prev, prevp, i = [], None, None, 0
    while True:
        buf = pr.stdout.read(W * H)
        if len(buf) < W * H:
            break
        g = np.frombuffer(buf, np.uint8).reshape(H, W)
        sc, mg, kind, x, y, w, h = pointer(g)
        ok = sc >= 0.80 and mg >= 0.03
        pbox = (x, y, w, h) if ok else None
        row = {
            "t": round(a + i / FPS, 2),
            "p": [round((x + w * 0.3) / W, 4), round((y + h * 0.25) / H, 4)] if ok else None,
            "pk": kind if ok else None,
            "ps": round(sc, 3),
        }
        if prev is not None:
            row["chg"], row["comps"] = changes(prev, g, [pbox, prevp], W, H)
        rows.append(row)
        prev, prevp, i = g, pbox, i + 1
    (proj / f"work/cam2/track_{part}.json").write_text(json.dumps(rows))
    return part, len(rows), sum(1 for r in rows if r["p"])


def track(proj: Path, parts: int = 8) -> None:
    (proj / "work/cam2").mkdir(parents=True, exist_ok=True)
    for f in (proj / "work/cam2").glob("track_*.json"):
        f.unlink()
    d = duration(_screen_src(proj))
    jobs = [(proj, round(d * k / parts, 2), round(d * (k + 1) / parts, 2) + (5 if k == parts - 1 else 0), k) for k in range(parts)]
    with ProcessPoolExecutor(parts) as ex:
        for part, n, found in ex.map(track_part, jobs):
            print(f"part {part}: {n} samples, pointer in {100 * found / max(n, 1):.0f}%")


# ------------------------------------------------------------------ plan
class Geo:
    """Screen-frame fractions <-> visible-window fractions, plus face-card clearance margins."""

    def __init__(self, proj: Path):
        lay = json.loads((proj / "out/layout.json").read_text())
        win = lay.get("window") or {"x": 0.0, "y": 0.0, "w": 1.0, "h": 1.0, "cropTop": 0.0}
        card = lay.get("card", {})
        sw, sh = size(_screen_src(proj))
        ww, wh = win["w"] * 1920, win["h"] * 1080
        vh = ww * sh / sw
        self.vh_wh = vh / wh
        self.ct = win.get("cropTop", 0) * vh / wh
        self.card_x = ((card.get("x", 0.73) * 1920 - win["x"] * 1920) / ww) - 0.055 if card else 0.80
        self.card_y = ((card.get("y", 0.55) * 1080 - win["y"] * 1080) / wh) - 0.05 if card else 0.50

    def wy(self, sy: float) -> float:
        return sy * self.vh_wh - self.ct

    def sy(self, y: float) -> float:
        return (y + self.ct) / self.vh_wh


def load_track(proj: Path) -> list[dict]:
    rows = []
    for f in sorted((proj / "work/cam2").glob("track_*.json"), key=lambda f: int(f.stem.split("_")[1])):
        rows += json.loads(f.read_text())
    return sorted(rows, key=lambda r: r["t"])


def focus(rows: list[dict], geo: Geo) -> list[dict]:
    out, last_move, lastp, seen = [], -9.0, None, []
    for r in rows:
        pts, act, cact = [], False, False
        p = r.get("p")
        if p and lastp and (abs(p[0] - lastp[0]) > 0.004 or abs(p[1] - lastp[1]) > 0.004):
            last_move = r["t"]
        if p:
            lastp = p
        if p and r["t"] - last_move <= 1.5:
            pts.append((p[0], geo.wy(p[1])))
            act = act or r["t"] == last_move
        chg = r.get("chg", 0.0)
        big = chg > 0.04
        if not big:
            for x, y, w, h, _a in r.get("comps", [])[:3]:
                if w * h < 0.004 and h < 0.05 and w < 0.45:
                    c = (x + w / 2, y + h / 2)
                    tick = any(abs(c[0] - q[0]) < 0.01 and abs(c[1] - q[1]) < 0.01 and r["t"] - q[2] < 3.0 for q in seen)
                    seen.append((c[0], c[1], r["t"]))
                    if tick:
                        continue
                    pts.append((c[0], geo.wy(c[1])))
                    act = cact = True
        seen = [q for q in seen if r["t"] - q[2] < 3.0]
        out.append({"t": r["t"], "pts": pts, "act": act, "cact": cact, "big": big, "chg": chg})
    return out


def windows(fs: list[dict], visible) -> list[dict]:
    res, i, n = [], 0, len(fs)
    while i < n:
        if fs[i]["big"] or not fs[i]["pts"] or not visible(fs[i]["t"]):
            i += 1
            continue
        box, j, acts, cacts, last_pt, cum = None, i, 0, 0, i, 0.0
        while j < n and not fs[j]["big"] and visible(fs[j]["t"]):
            cum += fs[j]["chg"]
            if cum > 0.12:
                break
            if fs[j]["pts"]:
                xs = [p[0] for p in fs[j]["pts"]] + ([box[0], box[2]] if box else [])
                ys = [p[1] for p in fs[j]["pts"]] + ([box[1], box[3]] if box else [])
                nb = (min(xs), min(ys), max(xs), max(ys))
                if nb[2] - nb[0] > MAX_BOX_W or nb[3] - nb[1] > MAX_BOX_H:
                    break
                box, last_pt = nb, j
                acts += fs[j]["act"]
                cacts += fs[j]["cact"]
            elif fs[j]["t"] - fs[last_pt]["t"] > 2.0:
                break
            j += 1
        t0 = fs[i]["t"]
        t1 = min(fs[last_pt]["t"] + 0.6, fs[j]["t"] - 0.2 if j < n else 1e9)
        if box and t1 - t0 >= MIN_SHOT and acts >= 4 and cacts >= 2:
            res.append({"from": t0, "to": t1, "box": box, "acts": acts})
        i = max(j, i + 1)
    return res


def frame(box: tuple | list, geo: Geo) -> dict | None:
    """Action box (window fractions) -> camera rect `{x, y, w, h}` (`w = h = 1/zoom`), clear of the face card."""
    side = max(box[2] - box[0] + 0.12, box[3] - box[1] + 0.12, 1 / S_MAX)
    while side <= 1 / S_MIN + 1e-9:
        cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
        x0 = min(max(cx - side / 2, 0), 1 - side)
        y0 = min(max(cy - side / 2, 0), 1 - side)
        if box[2] > x0 + geo.card_x * side and box[3] > y0 + geo.card_y * side:
            nx = box[2] - (geo.card_x - 0.02) * side
            ny = box[3] - (geo.card_y - 0.02) * side
            if nx <= 1 - side + 1e-9 and nx <= box[0] - 0.01:
                x0 = nx
            elif ny <= 1 - side + 1e-9 and ny <= box[1] - 0.01:
                y0 = ny
            else:
                side += 0.04
                continue
        if box[0] < x0 or box[2] > x0 + side or box[1] < y0 or box[3] > y0 + side:
            side += 0.04
            continue
        return {"x": round(x0, 4), "y": round(y0, 4), "w": round(side, 4), "h": round(side, 4)}
    return None


def grab(src: Path, t: float, gray: bool = True) -> np.ndarray | None:
    W, H = size(src)
    raw = subprocess.run(
        ["ffmpeg", "-v", "error", "-ss", f"{t:.2f}", "-i", str(src), "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "gray" if gray else "bgr24", "-"],
        capture_output=True,
    ).stdout
    n = W * H * (1 if gray else 3)
    return np.frombuffer(raw, np.uint8).reshape((H, W) if gray else (H, W, 3)).copy() if len(raw) == n else None


def widen(box: tuple | list, t: float, src: Path, geo: Geo) -> tuple:
    """Grow the box horizontally to include the full text lines it touches."""
    g = grab(src, t)
    if g is None:
        return tuple(box)
    H, W = g.shape
    y0, y1 = int(max(0, geo.sy(box[1])) * H), int(min(1, geo.sy(box[3])) * H)
    band = g[max(0, y0 - int(0.05 * H)): min(H, y1 + int(0.05 * H))]
    ink = (band < 150).sum(0) > 0
    x0, x1, gap = int(box[0] * W), int(box[2] * W), int(0.03 * W)
    while x0 > 0 and ink[max(0, x0 - gap): x0].any():
        x0 -= 1
    while x1 < W - 1 and ink[x1: min(W, x1 + gap)].any():
        x1 += 1
    return (min(box[0], x0 / W), box[1], max(box[2], x1 / W), box[3])


def visibility(proj: Path):
    lay = json.loads((proj / "out/layout.json").read_text())
    blocks = [(f["from"], f["to"]) for f in lay.get("full", [])] + [(ph["from"], ph["to"]) for ph in lay.get("phones", [])]
    WD = {w["src_i"]: w for w in json.loads((proj / "out/transcript_cut.json").read_text())["words"]}

    def at(a):
        if isinstance(a, (int, float)):
            return float(a)
        k = min((k for k in WD if k >= a["w"]), default=max(WD))
        return WD[k]["end" if a.get("end") else "start"] + a.get("pad", 0)

    mo = proj / "out/motion.json"
    if mo.exists():
        for it in json.loads(mo.read_text()).get("items", []):
            blocks.append((at(it["from"]), at(it["to"])))
    return lambda t: not any(a - 0.3 <= t < b + 0.3 for a, b in blocks)


def plan(proj: Path) -> None:
    geo, visible = Geo(proj), visibility(proj)
    src = _screen_src(proj)
    shots = []
    for w in windows(focus(load_track(proj), geo), visible):
        w["box"] = widen(w["box"], (w["from"] + w["to"]) / 2, src, geo)
        r = frame(w["box"], geo)
        if not r:
            continue
        s = {"from": round(w["from"] - LEAD, 2), "to": round(w["to"], 2), **r, "acts": w["acts"], "box": [round(v, 3) for v in w["box"]]}
        if shots:
            pv = shots[-1]
            gap = s["from"] - pv["to"]
            near = abs((pv["x"] + pv["w"] / 2) - (s["x"] + s["w"] / 2)) < 0.12 and abs((pv["y"] + pv["h"] / 2) - (s["y"] + s["h"] / 2)) < 0.12
            if gap < GAP_FULL and near:
                ub = [min(pv["box"][0], s["box"][0]), min(pv["box"][1], s["box"][1]), max(pv["box"][2], s["box"][2]), max(pv["box"][3], s["box"][3])]
                ur = frame(ub, geo)
                if ur:
                    pv.update(to=s["to"], box=ub, acts=pv["acts"] + s["acts"], **ur)
                    continue
            if gap < GAP_FULL:
                if s["acts"] > pv["acts"]:
                    shots[-1] = s
                continue
        shots.append(s)
    shots = [s for s in shots if s["to"] - s["from"] >= MIN_SHOT]
    (proj / "work/cam2/shots.json").write_text(json.dumps(shots, indent=2) + "\n")
    d = duration(src)
    vis = sum(1 for k in range(int(d * FPS)) if visible(k / FPS)) / FPS
    total = sum(s["to"] - s["from"] for s in shots)
    print(f"{len(shots)} shots, {total:.0f} s zoomed of {vis:.0f} s of screen ({100 * total / max(vis, 1):.0f}%) -> work/cam2/shots.json")
    for s in shots:
        print(f'{s["from"]:7.1f}-{s["to"]:7.1f}  x{s["x"]:.2f} y{s["y"]:.2f} side {s["w"]:.2f} ({0.94 / s["w"]:.1f}x)  acts {s["acts"]}')


# ------------------------------------------------------------------ sheets
def sheets(proj: Path) -> None:
    geo, src = Geo(proj), _screen_src(proj)
    shots = json.loads((proj / "work/cam2/shots.json").read_text())
    trk = {round(r["t"], 1): r for r in load_track(proj)}
    out = proj / "work/cam2/sheets"
    out.mkdir(parents=True, exist_ok=True)
    for f in out.glob("*.jpg"):
        f.unlink()
    W, H, rows = 480, 312, []
    for k, s in enumerate(shots):
        tiles = []
        for t in np.linspace(s["from"] + 0.35, s["to"] - 0.1, 6):
            im = grab(src, float(t), gray=False)
            im = cv2.resize(im, (W, H)) if im is not None else np.zeros((H, W, 3), np.uint8)
            x0, y0, x1, y1 = s["x"], geo.sy(s["y"]), s["x"] + s["w"], geo.sy(s["y"] + s["h"])
            cv2.rectangle(im, (int(x0 * W), int(y0 * H)), (int(x1 * W), int(y1 * H)), (0, 220, 0), 2)
            cx, cy = s["x"] + (geo.card_x + 0.055) * s["w"], geo.sy(s["y"] + (geo.card_y + 0.05) * s["h"])
            cv2.rectangle(im, (int(cx * W), int(cy * H)), (int(x1 * W), int(y1 * H)), (0, 0, 230), 1)
            r = trk.get(round(round(float(t) * FPS) / FPS, 1))
            if r and r.get("p"):
                cv2.circle(im, (int(r["p"][0] * W), int(r["p"][1] * H)), 6, (0, 230, 255), -1)
            cv2.putText(im, f"#{k} {t:.1f}", (6, 20), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (255, 0, 255), 2)
            tiles.append(im)
        rows.append(np.hstack(tiles))
        if len(rows) == 4 or k == len(shots) - 1:
            cv2.imwrite(str(out / f"s{k // 4:02d}.jpg"), np.vstack(rows), [cv2.IMWRITE_JPEG_QUALITY, 80])
            rows = []
    print(f"{len(shots)} shots -> {out}")


if __name__ == "__main__":
    cmd, proj = sys.argv[1], Path(sys.argv[2]).resolve()
    {"track": track, "plan": plan, "sheets": sheets}[cmd](proj)
