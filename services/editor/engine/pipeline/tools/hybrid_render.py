"""Fast hybrid renderer for 720p drafts (`--draft`), 1080p finals (`--hd`) and 4K finals:
`ffmpeg` composites plain runs (screen + face card, or framed window + face card), while Remotion's `FinalSubset`
renders only frames with motion graphics, full-screen talking head, zooms, blurs, phones, or chapter cards.

Usage:
  uv run --project pipeline --with "opencv-python-headless<4.12" python pipeline/tools/hybrid_render.py <name> [--draft]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from vcut import hw  # noqa: E402

W, H, S = 3840, 2160, 2.0
CAM_AR = 16 / 9
DEFAULT_CARD = {"x": 0.7085, "y": 0.15, "w": 0.2735, "h": 0.69, "radius": 26, "faceX": 0.48, "top": 0.0, "zoom": 1.18}
ENC: list[str] = []
TO_OUT = "scale=out_color_matrix=bt601:out_range=pc,format=yuvj420p"
MATCH = "lutrgb=r='clip(val-2,0,255)':g='clip(val-2,0,255)':b='clip(val-2,0,255)'"
SRC = Path()
GL = os.environ.get("REMOTION_GL", "angle")
SCR_FLAGS = os.environ.get("HY_SCR_FLAGS", "bilinear")
CAM_FLAGS = os.environ.get("HY_CAM_FLAGS", "bicubic")
CAM_PARAMS = os.environ.get("HY_CAM_PARAMS", ":param0=0.1:param1=0.5")


def run(cmd: list[str]) -> None:
    subprocess.run(cmd, check=True)


def rounded_mask(w: int, h: int, r: float, ss: int = 4) -> np.ndarray:
    m = np.zeros((h * ss, w * ss), np.uint8)
    R = int(r * ss)
    cv2.rectangle(m, (R, 0), (w * ss - 1 - R, h * ss - 1), 255, -1)
    cv2.rectangle(m, (0, R), (w * ss - 1, h * ss - 1 - R), 255, -1)
    for cx, cy in ((R, R), (w * ss - 1 - R, R), (R, h * ss - 1 - R), (w * ss - 1 - R, h * ss - 1 - R)):
        cv2.circle(m, (cx, cy), R, 255, -1)
    return cv2.resize(m, (w, h), interpolation=cv2.INTER_AREA)


def card_geometry(layout: dict) -> dict:
    c = {**DEFAULT_CARD, **layout.get("card", {})}
    bw, bh = c["w"] * 1920, c["h"] * 1080
    vh = bh * c["zoom"]
    vw = vh * CAM_AR
    left = min(0.0, max(bw - vw, bw / 2 - c["faceX"] * vw))
    top = -c["top"] * vh
    x0, y0 = round(c["x"] * 1920 * S), round(c["y"] * 1080 * S)
    x1, y1 = round((c["x"] * 1920 + bw) * S), round((c["y"] * 1080 + bh) * S)
    return {
        "x": x0, "y": y0, "w": x1 - x0, "h": y1 - y0, "radius": c["radius"] * S,
        "vw": vw * S, "vh": vh * S, "vx": (c["x"] * 1920 + left) * S - x0, "vy": (c["y"] * 1080 + top) * S - y0,
    }


def make_assets(out: Path, g: dict) -> None:
    mask = rounded_mask(g["w"], g["h"], g["radius"])
    cv2.imwrite(str(out / "card_mask.png"), mask)
    a = np.zeros((H, W), np.float32)
    full = rounded_mask(g["w"], g["h"], g["radius"]).astype(np.float32) / 255
    y = g["y"] + round(12 * S)
    h_clip = max(0, min(g["h"], H - y))
    if h_clip > 0:
        a[y:y + h_clip, g["x"]:g["x"] + g["w"]] = full[:h_clip]
    a = cv2.GaussianBlur(a, (0, 0), 20 * S) * 0.35
    rgba = np.zeros((H, W, 4), np.uint8)
    rgba[..., 3] = np.clip(a * 255 + 0.5, 0, 255).astype(np.uint8)
    cv2.imwrite(str(out / "card_shadow.png"), rgba)


def window_geometry(layout: dict) -> dict | None:
    w = layout.get("window")
    if not w:
        return None
    x0, y0 = round(w["x"] * 1920 * S), round(w["y"] * 1080 * S)
    x1, y1 = round((w["x"] + w["w"]) * 1920 * S), round((w["y"] + w["h"]) * 1080 * S)
    ww, wh = x1 - x0, y1 - y0
    vh = wh / (1 - w.get("cropTop", 0))
    return {"x": x0, "y": y0, "w": ww, "h": wh, "radius": w["radius"] * S, "vh": round(vh), "top": round(vh - wh)}


def make_window_assets(root: Path, out: Path, wg: dict, frame: int, props: str, scale: str) -> None:
    if not (out / "bg.png").exists():
        subprocess.run([hw.npx(), "remotion", "still", "Main", str(out / "bg.png"), f"--frame={frame}",
                        f"--scale={scale}", f"--gl={GL}", f"--props={props}"], cwd=root / "remotion", check=True)
    cv2.imwrite(str(out / "win_mask.png"), rounded_mask(wg["w"], wg["h"], wg["radius"]))


def plain_window_cmd(H_: Path, r: dict, g: dict, wg: dict, fps: float, dst: Path) -> list[str]:
    n = r["final1"] - r["final0"]
    ss = f"{r['cut0'] / fps:.6f}"
    vw, vh = max(round(g["vw"]), g["w"]), max(round(g["vh"]), g["h"])
    cx, cy = min(round(-g["vx"]), vw - g["w"]), min(round(-g["vy"]), vh - g["h"])
    f = (f"[0:v]scale={wg['w']}:{wg['vh']}:flags={SCR_FLAGS}:in_color_matrix=bt709:in_range=tv,format=gbrp,"
         f"crop={wg['w']}:{wg['h']}:0:{wg['top']},{MATCH},format=gbrap[sc];[4:v]format=gray[wm];[sc][wm]alphamerge[scr];"
         f"[1:v]scale={vw}:{vh}:flags={CAM_FLAGS}{CAM_PARAMS}:in_color_matrix=bt709:in_range=tv,format=gbrp,"
         f"crop={g['w']}:{g['h']}:{cx}:{cy},{MATCH},format=gbrap[camc];[3:v]format=gray[m];[camc][m]alphamerge[cam];"
         f"[2:v]format=gbrp[bg];[bg][scr]overlay={wg['x']}:{wg['y']}:format=gbrp[b1];"
         f"[b1][cam]overlay={g['x']}:{g['y']}:format=gbrp,{TO_OUT}[v]")
    return ["ffmpeg", "-v", "error", "-y", "-ss", ss, "-i", str(SRC / "screen_cut.mp4"), "-ss", ss, "-i",
            str(SRC / "talking_cut.mp4"), "-loop", "1", "-i", str(H_ / "bg.png"), "-i", str(H_ / "card_mask.png"),
            "-i", str(H_ / "win_mask.png"),
            "-filter_complex", f, "-map", "[v]", "-frames:v", str(n), "-r", f"{fps:g}", *ENC, str(dst)]


def plain_cmd(H_: Path, r: dict, g: dict, scr_wh: tuple[int, int], fps: float, dst: Path) -> list[str]:
    n = r["final1"] - r["final0"]
    ss = f"{r['cut0'] / fps:.6f}"
    sw, sh = scr_wh
    k = max(W / sw, H / sh)
    cw, ch = round(sw * k), round(sh * k)
    vw, vh = max(round(g["vw"]), g["w"]), max(round(g["vh"]), g["h"])
    cx, cy = min(round(-g["vx"]), vw - g["w"]), min(round(-g["vy"]), vh - g["h"])
    aspect, pad = g.get("screenAspect"), g.get("screenPad")
    pad_in = []
    if aspect and min(1, aspect * H / W) < 1:
        fw = round(W * aspect * H / W)
        f = f"[0:v]scale={fw}:{H}:flags={SCR_FLAGS}:in_color_matrix=bt709:in_range=tv,format=gbrp,pad={W}:{H}:0:0[s0];"
        if pad:
            f += f"[4:v]scale={W - fw + 1}:{H},format=gbrp[p];[s0][p]overlay={fw}:0:format=gbrp[scr];"
            pad_in = ["-i", str(pad)]
        else:
            f += "[s0]null[scr];"
    else:
        f = (f"[0:v]scale={cw}:{ch}:flags={SCR_FLAGS}:in_color_matrix=bt709:in_range=tv,format=gbrp,"
             f"crop={W}:{H}:{(cw - W) // 2}:{(ch - H) // 2}[scr];")
    f += (f"[1:v]scale={vw}:{vh}:flags={CAM_FLAGS}{CAM_PARAMS}:in_color_matrix=bt709:in_range=tv,format=gbrp,"
          f"crop={g['w']}:{g['h']}:{cx}:{cy},format=gbrap[camc];[3:v]format=gray[m];"
          f"[camc][m]alphamerge[cam];"
          f"[scr][2:v]overlay=0:0:format=gbrp[sh];[sh][cam]overlay={g['x']}:{g['y']}:format=gbrp,{MATCH},{TO_OUT}[v]")
    return ["ffmpeg", "-v", "error", "-y", "-ss", ss, "-i", str(SRC / "screen_cut.mp4"), "-ss", ss, "-i",
            str(SRC / "talking_cut.mp4"), "-i", str(H_ / "card_shadow.png"), "-i", str(H_ / "card_mask.png"), *pad_in,
            "-filter_complex", f, "-map", "[v]", "-frames:v", str(n), "-r", f"{fps:g}", *ENC, str(dst)]


def plain_talk_cmd(r: dict, face_x: float, fps: float, dst: Path) -> list[str]:
    """A plain stretch of a talking-head-only edit: the cut camera filling the frame, at the run's punch-in zoom about
    the face (Remotion's Main.tsx scales about faceX, 90% down)."""
    n = r["final1"] - r["final0"]
    z = float(r.get("zoom") or 1.0)
    if z > 1.0001:
        # Scale up, then crop in output pixels: matches Remotion's CSS scale to ~39 dB PSNR (an integer crop of the
        # source before scaling is off by sub-pixels and shows as a jump at graphic boundaries).
        zw, zh = round(W * z), round(H * z)
        f = (f"[0:v]scale={zw}:{zh}:flags=bilinear:in_color_matrix=bt709:in_range=tv,format=gbrp,"
             f"crop={W}:{H}:{round((zw - W) * face_x)}:{round((zh - H) * 0.9)},{MATCH},{TO_OUT}[v]")
    else:
        f = (f"[0:v]scale={W}:{H}:flags={CAM_FLAGS}{CAM_PARAMS}:in_color_matrix=bt709:in_range=tv,format=gbrp,"
             f"{MATCH},{TO_OUT}[v]")
    return ["ffmpeg", "-v", "error", "-y", "-ss", f"{r['cut0'] / fps:.6f}", "-i", str(SRC / "talking_cut.mp4"),
            "-filter_complex", f, "-map", "[v]", "-frames:v", str(n), "-r", f"{fps:g}", *ENC, str(dst)]


def remotion_cmd(H_: Path, r: dict, offset: int, fps: float, dst: Path) -> list[str]:
    n = r["final1"] - r["final0"]
    return ["ffmpeg", "-v", "error", "-y", "-framerate", f"{fps:g}", "-start_number", str(offset), "-i",
            str(H_ / "frames/%06d.jpeg"), "-frames:v", str(n), *ENC, str(dst)]


def render_remotion(root: Path, rem: Path, n: int, props: str, conc: str, chunk: int, scale: str, jpeg_q: str) -> None:
    rem.mkdir(exist_ok=True)
    tmp = rem.parent / "frames_tmp"
    for a in range(0, n, chunk):
        b = min(n, a + chunk) - 1
        if all((rem / f"{i:06d}.jpeg").exists() for i in (a, b)):
            continue
        cmd = [hw.npx(), "remotion", "render", "FinalSubset", str(tmp), "--sequence", "--image-format=jpeg",
               f"--frames={a}-{b}", f"--scale={scale}", f"--jpeg-quality={jpeg_q}", f"--concurrency={conc}",
               "--timeout=120000", f"--gl={GL}", f"--props={props}"]
        print(f"[hybrid] Remotion frames {a}-{b} of {n}", flush=True)
        for attempt in (1, 2):
            shutil.rmtree(tmp, ignore_errors=True)
            ok = subprocess.run(cmd, cwd=root / "remotion").returncode == 0
            hw.kill_headless_chrome(root)
            if ok:
                break
            if attempt == 2:
                raise SystemExit(f"Remotion failed twice on frames {a}-{b}; re-run to resume")
        for f in tmp.glob("element-*.jpeg"):
            f.rename(rem / f"{int(f.stem.split('-')[1]):06d}.jpeg")
        shutil.rmtree(tmp, ignore_errors=True)


def fingerprint(root: Path, P: Path, H_: Path, motion: str, props: str) -> str:
    h = hashlib.sha256(props.encode())
    srcs = [H_.parent / "hybrid/plan.json", P / "layout.json", P / motion, P / "edl.json", SRC / "screen_cut.mp4",
            SRC / "talking_cut.mp4", *sorted((root / "remotion/src").rglob("*.ts*"))]
    for f in srcs:
        if f.exists():
            st = f.stat()
            h.update(f"{f}:{st.st_size}:{st.st_mtime_ns}\n".encode() if f.suffix == ".mp4" else f.read_bytes())
    return h.hexdigest()


def main() -> None:
    global W, H, S, ENC, SRC
    hw.keep_awake()
    ap = argparse.ArgumentParser()
    ap.add_argument("project")
    ap.add_argument("--runs", default="")
    ap.add_argument("--motion", default="motion.json")
    ap.add_argument("--concurrency", default="")
    ap.add_argument("--draft", action="store_true", help="720p draft from the cut media")
    ap.add_argument("--hd", action="store_true", help="1080p final from the full-quality cut files")
    ap.add_argument("--chunk", type=int, default=2000)
    ap.add_argument("--part", default="{}")
    ap.add_argument("--out", default="")
    ap.add_argument("--no-master", action="store_true")
    ap.add_argument("--keep", action="store_true")
    a = ap.parse_args()

    root = Path.cwd()
    P = root / "projects" / a.project / "out"
    SRC = P
    if a.draft:
        W, H, S = 1280, 720, 2 / 3
        ENC = hw.final_encoder_args("4M")
    elif a.hd:
        W, H, S = 1920, 1080, 1.0
        ENC = hw.final_encoder_args("16M")
    else:
        ENC = hw.final_encoder_args("60M")

    H_ = P / ("hybrid_draft" if a.draft else "hybrid_hd" if a.hd else "hybrid")
    scale = "0.6666666666666666" if a.draft else "1" if a.hd else "2"
    H_.mkdir(exist_ok=True)
    conc = a.concurrency or str(hw.remotion_concurrency(draft=a.draft))
    tm: dict[str, float] = {}
    t = time.time()

    run([sys.executable, "pipeline/tools/hybrid_plan.py", a.project, a.motion])
    plan = json.loads((P / "hybrid/plan.json").read_text())
    layout = json.loads((P / "layout.json").read_text()) if (P / "layout.json").exists() else {"full": [], "punchIn": 1.08}
    fps = plan["fps"]
    g = card_geometry(layout)
    g["screenAspect"] = layout.get("screenAspect")
    g["screenPad"] = str(P.parent / layout["screenPad"]) if layout.get("screenPad") else None
    make_assets(H_, g)
    props = json.dumps({"project": a.project, "motionFile": a.motion, **json.loads(a.part)})
    wg = window_geometry(layout)
    first_plain = next((r for r in plan["runs"] if r["kind"] == "ffmpeg"), None)
    if wg and first_plain:
        (H_ / "bg.png").unlink(missing_ok=True)
        make_window_assets(root, H_, wg, first_plain["cut0"],
                           json.dumps({"project": a.project}),
                           scale)
    fp = fingerprint(root, P, H_, a.motion, props + " ".join(ENC))
    if (H_ / "inputs.txt").exists() and (H_ / "inputs.txt").read_text() != fp:
        print("[hybrid] inputs changed since last run: clearing cached frames and runs")
        shutil.rmtree(H_ / "frames", ignore_errors=True)
        for f in H_.glob("run_*.mp4"):
            f.unlink()
    (H_ / "inputs.txt").write_text(fp)
    tm["plan"] = time.time() - t

    only = {int(x) for x in a.runs.split(",") if x}
    t = time.time()
    rem = H_ / "frames"
    nrem = len(plan["remotion_frames"])
    if nrem and not only:
        render_remotion(root, rem, nrem, props, conc, a.chunk, scale,
                        "92" if a.draft else "100")
    tm["remotion"] = time.time() - t
    print(f"[hybrid] Remotion: {nrem} frames in {tm['remotion']:.0f}s", flush=True)

    scr = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v", "-show_entries", "stream=width,height",
                          "-of", "csv=p=0", str(SRC / "screen_cut.mp4")], capture_output=True, text=True).stdout
    scr_wh = tuple(int(x) for x in scr.strip().split(","))
    t = time.time()
    tp = tr = 0.0
    offset = 0
    lst = []
    for i, r in enumerate(plan["runs"]):
        dst = H_ / f"run_{i:03d}.mp4"
        lst.append(f"file '{dst}'")
        n = r["final1"] - r["final0"]
        if (not only or i in only) and not dst.exists():
            t0 = time.time()
            tmp = H_ / "run_tmp.mp4"
            if r["kind"] == "ffmpeg":
                run(plain_talk_cmd(r, plan.get("faceX", 0.5), fps, tmp) if plan.get("talk")
                    else plain_window_cmd(H_, r, g, wg, fps, tmp) if wg else plain_cmd(H_, r, g, scr_wh, fps, tmp))
                tp += time.time() - t0
            else:
                run(remotion_cmd(H_, r, offset, fps, tmp))
                tr += time.time() - t0
            tmp.rename(dst)
            print(f"[hybrid] run {i} {r['kind']} {n} frames in {time.time() - t0:.0f}s "
                  f"({n / max(time.time() - t0, 1e-3):.0f} fps)", flush=True)
        if r["kind"] == "remotion":
            offset += n
    tm["encode_plain"], tm["encode_remotion"] = tp, tr
    if only:
        print(json.dumps(tm))
        return

    t = time.time()
    (H_ / "list.txt").write_text("\n".join(lst) + "\n")
    run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(H_ / "list.txt"), "-c", "copy",
         str(H_ / "video.mp4")])
    part = json.loads(a.part)
    run([sys.executable, "pipeline/tools/hybrid_audio.py", a.project, "--motion", a.motion,
         "--out", str(H_ / "audio.wav"),
         *(["--music-from", str(part["musicFrom"])] if part.get("musicFrom") else []),
         *(["--no-fade-in"] if part.get("noFadeIn") else []),
         *(["--no-fade-out"] if part.get("noFadeOut") else []),
         *(["--card-after"] if part.get("cardAfter") else [])])
    run(["ffmpeg", "-v", "error", "-y", "-i", str(H_ / "video.mp4"), "-i", str(H_ / "audio.wav"), "-map", "0:v",
         "-map", "1:a", "-c:v", "copy", "-c:a", "pcm_s16le", str(H_ / "joined.mov")])
    tm["join_audio"] = time.time() - t
    if not a.no_master:
        t = time.time()
        dst = P / (a.out or f"{a.project}_{'draft_720p' if a.draft else 'final_1080p' if a.hd else 'final_4k'}.mp4")
        from vcut.master import master
        print(master(H_ / "joined.mov", dst))
        tm["master"] = time.time() - t
    tm["total"] = sum(tm.values())
    (H_ / "timing.json").write_text(json.dumps({k: round(v, 1) for k, v in tm.items()}, indent=1))
    print("[hybrid]", json.dumps({k: round(v) for k, v in tm.items()}))
    if not a.keep and not a.no_master:
        shutil.rmtree(rem, ignore_errors=True)
        for f in [*H_.glob("run_*.mp4"), H_ / "video.mp4", H_ / "audio.wav"]:
            f.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
