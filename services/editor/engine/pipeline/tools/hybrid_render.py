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
import re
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
BROWSERS = int(os.environ.get("HY_BROWSERS", "3"))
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


def render_remotion(root: Path, rem: Path, idx: list[int], props: str, conc: str, chunk: int, scale: str, jpeg_q: str,
                    fmt: str = "jpeg", base: int = 0, total: int = 0, done=None,
                    only: tuple[int, int] | None = None) -> None:
    """Render FinalSubset's frames in chunks; output frame i is saved as `rem/{idx[i]:06d}.{fmt}`. `done(k)` says
    whether frame k is already finished elsewhere (the composited overlays), so a resumed render skips it."""
    from concurrent.futures import ThreadPoolExecutor

    rem.mkdir(exist_ok=True)
    n = len(idx)
    have = done or (lambda k: (rem / f"{k:06d}.{fmt}").exists())
    lo, hi = only or (0, n)

    drawn: dict[int, int] = {}

    def draw(cmd: list[str], a: int) -> bool:
        """Run one browser, adding its frames to the chunk's count (`Rendered x/y`, read by the editor's progress)."""
        tail: list[str] = []
        with subprocess.Popen(cmd, cwd=root / "remotion", stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                              errors="replace") as p:
            for line in p.stdout:
                m = re.search(r"Rendered (\d+)/\d+", line)
                if not m:
                    tail = [*tail, line][-40:]
                elif int(m.group(1)) % 10 == 0:
                    drawn[a] = int(m.group(1))
                    print(f"Rendered {sum(drawn.values())}/{span}", flush=True)
        if p.returncode:
            print("".join(tail), flush=True)
        return p.returncode == 0

    def stretch(a: int, b: int, tabs: str) -> None:
        tmp = rem.parent / f"frames_tmp_{a}"
        cmd = [str(root / "remotion/node_modules/.bin/remotion"), "render", "FinalSubset", str(tmp), "--sequence", f"--image-format={fmt}",
               f"--frames={a}-{b}", f"--scale={scale}", *([f"--jpeg-quality={jpeg_q}"] if fmt == "jpeg" else []),
               f"--concurrency={tabs}", "--timeout=120000", f"--gl={GL}", f"--props={props}",
               # Each browser's run bundles the project. Side by side they would write the same bundler cache, which
               # makes the bundler crash ("Transaction already in progress"), so then none of them uses it.
               *(["--bundle-cache=false"] if k > 1 else [])]
        for attempt in (1, 2):
            shutil.rmtree(tmp, ignore_errors=True)
            ok = draw(cmd, a)
            if ok:
                break
            if attempt == 2:
                raise SystemExit(f"Remotion failed twice on frames {a}-{b}; re-run to resume")
        for f in tmp.glob(f"element-*.{fmt}"):
            f.rename(rem / f"{idx[int(f.stem.split('-')[1])]:06d}.{fmt}")
        shutil.rmtree(tmp, ignore_errors=True)

    for a in range(lo, hi, chunk):
        b = min(hi, a + chunk) - 1
        if all(have(idx[i]) for i in (a, b)):
            continue
        # One browser paints one page at a time, so a long stretch is shared by a few of them. Each needs a while to
        # reach full speed: short stretches stay with one.
        k = max(1, min(BROWSERS, int(conc) // 2, (b + 1 - a) // 250))
        cuts = [a + (b + 1 - a) * i // k for i in range(k + 1)]
        tabs = str(max(1, -(-int(conc) // k)))
        drawn.clear()
        span = b + 1 - a
        print(f"[hybrid] Remotion frames {base + a}-{base + b} of {total or n} ({k} browsers)", flush=True)
        try:
            with ThreadPoolExecutor(k) as ex:
                list(ex.map(lambda i: stretch(cuts[i], cuts[i + 1] - 1, tabs), range(k)))
        finally:
            hw.kill_headless_chrome(root)


def _css_saturate(img: np.ndarray, s: float) -> np.ndarray:
    """CSS `saturate()` on a BGR float image (the filter-effects matrix, which mixes towards Rec.709 luma)."""
    luma = img @ np.array([0.0722, 0.7152, 0.2126], np.float32)
    return luma[..., None] + (img - luma[..., None]) * s


def _blur(img: np.ndarray, sigma: float) -> np.ndarray:
    """A wide Gaussian blur (CSS `blur(sigma)`), computed at a quarter size: identical to the eye, 10x cheaper."""
    if sigma < 0.5:
        return img
    h, w = img.shape[:2]
    d = 4 if sigma > 8 else 1
    small = cv2.resize(img, (w // d, h // d), interpolation=cv2.INTER_AREA) if d > 1 else img
    small = cv2.GaussianBlur(small, (0, 0), sigma / d, borderType=cv2.BORDER_REFLECT)
    return cv2.resize(small, (w, h), interpolation=cv2.INTER_LINEAR) if d > 1 else small


def _affine(k: float, tx: float, ty: float) -> np.ndarray:
    # cv2 samples at pixel centres; CSS maps continuous coordinates.
    return np.float32([[k, 0, tx + 0.5 * (k - 1)], [0, k, ty + 0.5 * (k - 1)]])


def composite_overlays(job: tuple) -> int:
    """Draw the full-screen camera for a run of consecutive cut frames as Remotion's Main.tsx does (the same
    translate/scale about the face, blurred edge fill and scene dimming), lay the transparent graphics on top and save
    the finished frames where the full Remotion frames go."""
    src, fps, cut0, items, ov, rem, w, h, s_, q = job
    sw, sh = 1920, 1080
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-ss", f"{cut0 / fps:.6f}", "-i", str(src), "-frames:v",
                          str(len(items)), "-vf", "scale=in_color_matrix=bt709:in_range=tv,format=bgr24",
                          "-f", "rawvideo", "-"], stdout=subprocess.PIPE)
    probe = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v", "-show_entries", "stream=width,height",
                            "-of", "csv=p=0", str(src)], capture_output=True, text=True).stdout.strip().split(",")
    sw, sh = int(probe[0]), int(probe[1])
    n = 0
    for k, c in items:
        raw = p.stdout.read(sw * sh * 3)
        if len(raw) < sw * sh * 3:
            break
        cam = np.frombuffer(raw, np.uint8).reshape(sh, sw, 3)
        kx = c["scale"] * w / sw
        ox, oy = c["faceX"] * w, 0.9 * h
        m = _affine(kx, (1 - c["scale"]) * ox + c["dx"] * w, (1 - c["scale"]) * oy)
        fg = cv2.warpAffine(cam, m, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT)
        if c["sp"] > 0.001:
            sp = c["sp"]
            f32 = _blur(fg.astype(np.float32), 34 * sp * s_ * c["scale"]) * (1 - 0.62 * sp)
            fg = np.clip(_css_saturate(f32, 1 - 0.45 * sp), 0, 255).astype(np.uint8)
        if c["fill"]:
            mask = cv2.warpAffine(np.full((sh, sw), 255, np.uint8), m, (w, h), flags=cv2.INTER_LINEAR)
            bg = cv2.warpAffine(cam, _affine(1.25 * w / sw, -0.125 * w, -0.125 * h), (w, h), flags=cv2.INTER_LINEAR,
                                borderMode=cv2.BORDER_REFLECT)
            bg = _css_saturate(_blur(bg.astype(np.float32), 40 * s_) * 0.55, 0.8)
            a = mask[..., None].astype(np.float32) / 255
            fg = np.clip(fg * a + bg * (1 - a), 0, 255).astype(np.uint8)
        fg = cv2.subtract(fg, 2)  # MATCH: Chrome draws video 2 levels darker than ffmpeg's conversion
        g = cv2.imread(str(ov / f"{k:06d}.png"), cv2.IMREAD_UNCHANGED)
        if g is not None and g.ndim == 3 and g.shape[2] == 3:
            fg = g  # saved without alpha: a fully opaque frame (a full-screen scene) replaces the camera
        elif g is not None and g.shape[2] == 4 and g[..., 3].any():
            a = g[..., 3:].astype(np.float32) / 255
            fg = (g[..., :3] * a + fg * (1 - a) + 0.5).astype(np.uint8)
        if not cv2.imwrite(str(rem / f"{k:06d}.jpeg"), fg, [cv2.IMWRITE_JPEG_QUALITY, q]):
            raise SystemExit(f"could not write {rem / f'{k:06d}.jpeg'}")
        (ov / f"{k:06d}.png").unlink(missing_ok=True)
        n += 1
    p.stdout.close()
    p.wait()
    return n


def composite_overlays_gpu(jobs: list, src: Path, fps: float, ov: Path, rem: Path, w: int, h: int, s_: float,
                           q: int) -> int:
    """`composite_overlays` on the GPU (PyTorch/CUDA): the camera is decoded by NVDEC, moved, blurred and dimmed with
    the same maths, the graphics laid on top and each frame JPEG-encoded on the GPU. Decoding and PNG reading overlap
    with the GPU work in a few threads."""
    import threading
    from concurrent.futures import ThreadPoolExecutor

    import torch
    import torch.nn.functional as F
    from torchvision.io import encode_jpeg

    dev = torch.device("cuda")
    probe = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v", "-show_entries", "stream=width,height",
                            "-of", "csv=p=0", str(src)], capture_output=True, text=True).stdout.strip().split(",")
    sw, sh = int(probe[0]), int(probe[1])
    xs = torch.arange(w, device=dev, dtype=torch.float32) + 0.5
    ys = torch.arange(h, device=dev, dtype=torch.float32) + 0.5
    luma = torch.tensor([0.0722, 0.7152, 0.2126], device=dev).view(1, 3, 1, 1)  # BGR
    kernels: dict[float, torch.Tensor] = {}
    lock = threading.Lock()

    def warp(img: torch.Tensor, k: float, tx: float, ty: float, pad: str) -> torch.Tensor:
        # Output pixel centre x' maps back to source u = (x' - tx) / k (in source pixels), normalised for grid_sample.
        gx = 2 * ((xs - tx) / k) / sw - 1
        gy = 2 * ((ys - ty) / k) / sh - 1
        grid = torch.stack(torch.meshgrid(gy, gx, indexing="ij")[::-1], -1)[None]
        return F.grid_sample(img, grid, mode="bilinear", padding_mode=pad, align_corners=False)

    def blur(img: torch.Tensor, sigma: float) -> torch.Tensor:
        if sigma < 0.5:
            return img
        d = 4 if sigma > 8 else 1
        small = F.avg_pool2d(img, d) if d > 1 else img
        sg = round(sigma / d, 2)
        if sg not in kernels:
            rad = max(1, int(3 * sg))
            t = torch.arange(-rad, rad + 1, device=dev, dtype=torch.float32)
            g = torch.exp(-0.5 * (t / sg) ** 2)
            kernels[sg] = g / g.sum()
        g = kernels[sg]
        rad = (g.numel() - 1) // 2
        c = small.shape[1]
        small = F.conv2d(F.pad(small, (rad, rad, 0, 0), mode="reflect"), g.view(1, 1, 1, -1).repeat(c, 1, 1, 1), groups=c)
        small = F.conv2d(F.pad(small, (0, 0, rad, rad), mode="reflect"), g.view(1, 1, -1, 1).repeat(c, 1, 1, 1), groups=c)
        return F.interpolate(small, size=img.shape[-2:], mode="bilinear", align_corners=False) if d > 1 else small

    def saturate(img: torch.Tensor, sat: float) -> torch.Tensor:
        l_ = (img * luma).sum(1, keepdim=True)
        return l_ + (img - l_) * sat

    def frames(job):
        p = subprocess.Popen(["ffmpeg", "-v", "error", "-hwaccel", "cuda", "-ss", f"{job[0][2] / fps:.6f}", "-i",
                              str(src), "-frames:v", str(len(job)), "-vf",
                              "scale=in_color_matrix=bt709:in_range=tv,format=bgr24", "-f", "rawvideo", "-"],
                             stdout=subprocess.PIPE)
        for k, c, _ in job:
            raw = p.stdout.read(sw * sh * 3)
            if len(raw) < sw * sh * 3:
                break
            g = cv2.imread(str(ov / f"{k:06d}.png"), cv2.IMREAD_UNCHANGED)
            yield k, c, np.frombuffer(raw, np.uint8).reshape(sh, sw, 3), g
        p.stdout.close()
        p.wait()

    def run_job(job) -> int:
        n = 0
        for k, c, cam_np, g in frames(job):
            with lock, torch.no_grad():
                cam = torch.from_numpy(cam_np).to(dev, non_blocking=True).permute(2, 0, 1)[None].float()
                sc = c["scale"]
                kx = sc * w / sw
                tx = (1 - sc) * c["faceX"] * w + c["dx"] * w
                ty = (1 - sc) * 0.9 * h
                if c["fill"]:
                    cam4 = torch.cat([cam, torch.full_like(cam[:, :1], 255)], 1)
                    fg4 = warp(cam4, kx, tx, ty, "zeros")
                    fg, a = fg4[:, :3], fg4[:, 3:] / 255
                else:
                    fg = warp(cam, kx, tx, ty, "zeros")
                if c["sp"] > 0.001:
                    sp = c["sp"]
                    fg = saturate(blur(fg, 34 * sp * s_ * sc) * (1 - 0.62 * sp), 1 - 0.45 * sp).clamp(0, 255)
                if c["fill"]:
                    bg = warp(cam, 1.25 * w / sw, -0.125 * w, -0.125 * h, "reflection")
                    bg = saturate(blur(bg, 40 * s_) * 0.55, 0.8)
                    fg = (fg * a + bg * (1 - a)).clamp(0, 255)
                fg = fg.round().clamp(0, 255) - 2  # MATCH: Chrome draws video 2 levels darker
                fg = fg.clamp(0, 255)
                if g is not None and g.ndim == 3 and g.shape[2] == 3:
                    # Saved without alpha: a fully opaque frame (a full-screen scene) replaces the camera.
                    fg = torch.from_numpy(g).to(dev).permute(2, 0, 1)[None].float()
                elif g is not None and g.shape[2] == 4:
                    gt = torch.from_numpy(g).to(dev).permute(2, 0, 1)[None].float()
                    al = gt[:, 3:] / 255
                    fg = gt[:, :3] * al + fg * (1 - al)
                out = (fg + 0.5).clamp(0, 255).to(torch.uint8)[0].flip(0)  # BGR -> RGB
                data = encode_jpeg(out, quality=q).cpu().numpy().tobytes()
            (rem / f"{k:06d}.jpeg").write_bytes(data)
            (ov / f"{k:06d}.png").unlink(missing_ok=True)
            n += 1
        return n

    with ThreadPoolExecutor(6) as ex:
        return sum(ex.map(run_job, jobs))


def gpu_ok() -> bool:
    if os.environ.get("HY_GPU_COMPOSITE", "1") == "0":
        return False
    try:
        import torch
        return torch.cuda.is_available()
    except Exception:  # noqa: BLE001
        return False


def camera_params(root: Path, P: Path, H_: Path, motion: str, reqs: list[list[int]]) -> list[dict]:
    """Main.tsx's own `cameraAt`, run in Node for the given [cut frame, chapter segment start] pairs."""
    js = H_ / "camera-params.js"
    run([str(root / "remotion/node_modules/.bin/esbuild"), str(root / "remotion/src/tools/camera-params.ts"),
         "--bundle", "--platform=node", "--format=cjs", "--log-level=error", f"--outfile={js}"])
    (H_ / "camera-req.json").write_text(json.dumps(reqs))
    out = subprocess.run(["node", str(js), str(P), motion, str(H_ / "camera-req.json")], capture_output=True,
                         text=True, check=True).stdout
    return json.loads(out)


def fingerprint(root: Path, P: Path, H_: Path, motion: str, props: str) -> str:
    h = hashlib.sha256(props.encode())
    # The channel theme (colours, font, name, logo) reaches the graphics through REMOTION_* variables.
    h.update(json.dumps(sorted((k, v) for k, v in os.environ.items() if k.startswith("REMOTION_"))).encode())
    srcs = [H_.parent / "hybrid/plan.json", P / "layout.json", P / motion, P / "edl.json", SRC / "screen_cut.mp4",
            SRC / "talking_cut.mp4", *sorted((root / "remotion/src").rglob("*.ts*"))]
    for f in srcs:
        if f.exists():
            st = f.stat()
            h.update(f"{f}:{st.st_size}:{st.st_mtime_ns}\n".encode() if f.suffix == ".mp4" else f.read_bytes())
    return h.hexdigest()


def graphics_key(root: Path, P: Path, motion: str, scale: str) -> str:
    """What every overlay frame shares: the graphics code, the theme, the scale and the plan's global settings.
    With each frame's own signature (from `hybrid_plan.py`) it names a cached overlay frame."""
    h = hashlib.sha256(f"{scale}\n".encode())
    h.update(json.dumps(sorted((k, v) for k, v in os.environ.items() if k.startswith("REMOTION_"))).encode())
    # The code the frames are drawn with, bundled and minified: the live player, the shorts or a comment don't count.
    h.update(subprocess.run([str(root / "remotion/node_modules/.bin/esbuild"), str(root / "remotion/src/FinalSubset.tsx"),
                             "--bundle", "--minify", "--packages=external", "--format=esm", "--log-level=error"],
                            capture_output=True, check=True).stdout)
    h.update((root / "remotion/package.json").read_bytes())
    m = json.loads((P / motion).read_text()) if (P / motion).exists() else {}
    # Sound is mixed apart, and each graphic and chapter title is in its frames' own signatures.
    skip = ("items", "chapters", "sfx", "sfxVolume", "chapterSfx", "music", "endScreenSeconds")
    h.update(json.dumps({k: v for k, v in m.items() if k not in skip}, sort_keys=True).encode())
    lay = json.loads((P / "layout.json").read_text()) if (P / "layout.json").exists() else {}
    h.update(json.dumps({k: v for k, v in lay.items() if k not in ("brolls", "full", "audioClips")}, sort_keys=True).encode())
    return h.hexdigest()[:16]


def missing_ranges(flags: list[bool], gap: int = 48) -> list[tuple[int, int]]:
    """[a, b) stretches of missing frames, joining ones less than `gap` apart (each stretch starts a render)."""
    out: list[list[int]] = []
    for i, miss in enumerate(flags):
        if not miss:
            continue
        if out and i - out[-1][1] <= gap:
            out[-1][1] = i + 1
        else:
            out.append([i, i + 1])
    return [(a, b) for a, b in out]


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
    ap.add_argument("--chunk", type=int, default=0, help="frames per step (default: 6000 for drafts, 3000 for finals)")
    ap.add_argument("--part", default="{}")
    ap.add_argument("--out", default="")
    ap.add_argument("--no-master", action="store_true")
    ap.add_argument("--keep", action="store_true")
    a = ap.parse_args()
    a.chunk = a.chunk or (6000 if a.draft else 3000)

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
        shutil.rmtree(H_ / "overlay", ignore_errors=True)
        for f in H_.glob("run_*.mp4"):
            f.unlink()
    (H_ / "inputs.txt").write_text(fp)
    tm["plan"] = time.time() - t

    only = {int(x) for x in a.runs.split(",") if x}
    t = time.time()
    rem = H_ / "frames"
    nrem = len(plan["remotion_frames"])
    overlay = plan.get("overlay", []) if os.environ.get("HY_OVERLAY", "1") != "0" else []
    jpeg_q = "92" if a.draft else "100"
    if nrem and not only:
        if overlay:
            over = {o[0] for o in overlay}
            full_idx = [k for k in range(nrem) if k not in over]
            p2 = json.loads(props)
            if full_idx:
                render_remotion(root, rem, full_idx, json.dumps({**p2, "subset": "full"}), conc, a.chunk, scale,
                                jpeg_q, total=nrem)
            ov = H_ / "overlay"
            rem.mkdir(exist_ok=True)
            done = lambda k: (rem / f"{k:06d}.jpeg").exists()  # noqa: E731
            todo = [o for o in overlay if not done(o[0])]
            if todo:
                cams = camera_params(root, P, H_, a.motion, [[o[1], o[2]] for o in todo])
                # Graphics in chunks, each composited (in parallel) as soon as it is drawn.
                ov_idx = [o[0] for o in overlay]
                # Overlay frames whose graphics did not change are reused from earlier renders (any cut or plan).
                store = P / "hybrid_cache" / f"{'draft' if a.draft else 'hd' if a.hd else 'master'}-{graphics_key(root, P, a.motion, scale)}"
                store.mkdir(parents=True, exist_ok=True)
                ov.mkdir(exist_ok=True)
                sig = {o[0]: o[3] for o in overlay if len(o) > 3}
                reused = 0
                for k, h in sig.items():
                    dst, src_png = ov / f"{k:06d}.png", store / f"{h}.png"
                    if not done(k) and not dst.exists() and src_png.exists():
                        os.link(src_png, dst)
                        reused += 1
                if reused:
                    print(f"[hybrid] reused {reused} unchanged graphics frames from earlier renders", flush=True)
                # Keep the cache small: other graphics versions go, and frames unused for 3 days.
                for old in store.parent.glob(f"{store.name.split('-')[0]}-*"):
                    if old != store:
                        shutil.rmtree(old, ignore_errors=True)
                live = {f"{h}.png" for h in sig.values()}
                for f in store.iterdir():
                    if f.name in live:
                        os.utime(f)
                    elif time.time() - f.stat().st_mtime > 3 * 86400:
                        f.unlink(missing_ok=True)
                for c0 in range(0, len(ov_idx), a.chunk):
                    part_idx = ov_idx[c0:c0 + a.chunk]
                    if all(done(k) for k in part_idx):
                        continue
                    sub = {**p2, "subset": "overlay"}
                    # Render only the missing stretches of this chunk: FinalSubset numbers the overlay frames 0..n-1.
                    need = [not done(k) and not (ov / f"{k:06d}.png").exists() for k in part_idx]
                    for r0, r1 in missing_ranges(need):
                        render_remotion(root, ov, ov_idx, json.dumps(sub), conc, a.chunk, scale, jpeg_q, fmt="png",
                                        base=len(full_idx), total=nrem,
                                        done=lambda k: done(k) or (ov / f"{k:06d}.png").exists(),
                                        only=(c0 + r0, c0 + r1))
                    for k in part_idx:
                        png = ov / f"{k:06d}.png"
                        if k in sig and png.exists() and not (store / f"{sig[k]}.png").exists():
                            os.link(png, store / f"{sig[k]}.png")
                    cam_of = {o[0]: c for o, c in zip(todo, cams)}
                    jobs, cur = [], []
                    for o in overlay[c0:c0 + a.chunk]:
                        if done(o[0]):
                            continue
                        if cur and (o[1] != cur[-1][2] + 1 or len(cur) >= 120):
                            jobs.append(cur)
                            cur = []
                        cur.append((o[0], cam_of[o[0]], o[1]))
                    if cur:
                        jobs.append(cur)
                    from concurrent.futures import ProcessPoolExecutor
                    t1 = time.time()
                    if gpu_ok():
                        nn = composite_overlays_gpu(jobs, SRC / "talking_cut.mp4", fps, ov, rem, W, H, S, int(jpeg_q))
                        where = "GPU"
                    else:
                        with ProcessPoolExecutor(max(1, (os.cpu_count() or 4) - 2)) as ex:
                            nn = sum(ex.map(composite_overlays, [
                                (SRC / "talking_cut.mp4", fps, j[0][2], [(k, c) for k, c, _ in j], ov, rem, W, H, S,
                                 int(jpeg_q)) for j in jobs]))
                        where = "CPU"
                    print(f"[hybrid] composited {nn} graphics frames over the camera on the {where} in "
                          f"{time.time() - t1:.0f}s", flush=True)
        else:
            render_remotion(root, rem, list(range(nrem)), props, conc, a.chunk, scale, jpeg_q)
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
        shutil.rmtree(H_ / "overlay", ignore_errors=True)
        for f in [*H_.glob("run_*.mp4"), H_ / "video.mp4", H_ / "audio.wav"]:
            f.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
