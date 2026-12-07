import React from "react";
import { Easing, getInputProps, Img, interpolate, spring, staticFile, useCurrentFrame, useVideoConfig } from "remotion";
import { CameraCrop, CameraVideoContext, FaceContext } from "../lib/camera";
import { CANVAS_BG, EDGE_GRADIENT, SPRING_IN, SPRING_POP, theme } from "./theme";
import { FocusBox, isScene, MotionItem } from "./types";

/**
 * Style-neutral motion primitives & layout mechanics (`remotion/src/motion/primitives.tsx`).
 *
 * Provides clean geometry, timing, text-fitting, side-chain handoff state, live speaker PiP,
 * and screenshot spotlighting so custom components created during `setup-editor` stay crisp,
 * readable, and synced without copying any fixed visual aesthetic.
 */

/**
 * Reveal times for a list's rows, kept in reading order: a row never appears before the one above it (at least
 * `gap` s after it), even when its spoken anchor comes earlier (a name said twice, or a cue that lands early).
 */
export const inOrder = (ats: number[], gap = 0.3) => {
  const out: number[] = [];
  for (const a of ats) out.push(out.length ? Math.max(a, out[out.length - 1] + gap) : a);
  return out;
};

export const CLAMP = { extrapolateLeft: "clamp", extrapolateRight: "clamp" } as const;
const EXPO_OUT = Easing.bezier(0.16, 1, 0.3, 1);
const IN_OUT = Easing.bezier(0.65, 0, 0.35, 1);

export const useMotionTime = () => {
  const frame = useCurrentFrame();
  const { fps, width, height } = useVideoConfig();
  return { frame, fps, width, height, t: frame / fps };
};

export const expoOut = (t: number, start: number | undefined, dur = 0.42) =>
  start === undefined ? 0 : interpolate(t, [start, start + dur], [0, 1], { ...CLAMP, easing: EXPO_OUT });

export const easeInOut = (t: number, start: number | undefined, dur = 0.45) =>
  start === undefined ? 0 : interpolate(t, [start, start + dur], [0, 1], { ...CLAMP, easing: IN_OUT });

export const sprSec = (frame: number, fps: number, startSec: number | undefined, config = SPRING_IN) =>
  startSec === undefined ? 0 : spring({ frame: frame - Math.round(startSec * fps), fps, config });

export const cueTime = (item: MotionItem, key: string, fallbackOffset = 0): number => {
  const v = item.cues?.[key];
  return typeof v === "number" ? v : (item.from as number) + fallbackOffset;
};

/** Handoff state for back-to-back side graphics (`MotionLayer.sideChains`). */
export const useChainPhase = (item: MotionItem) => {
  const { t } = useMotionTime();
  const next = item._next;
  const handoffAt = next ? (next.from as number) : (item.to as number);
  const exit = next
    ? easeInOut(t, handoffAt - 0.2, 0.36)
    : interpolate(t, [(item.to as number) - 0.05, (item.to as number) + 0.3], [0, 1], {
        ...CLAMP,
        easing: Easing.in(Easing.cubic),
      });
  return {
    exit,
    handoffAt,
    chainedIn: Boolean(item._prev),
    chainedOut: Boolean(next),
    sameTypeIn: item._prev?.type === item.type,
    sameTypeOut: next?.type === item.type,
  };
};

/* ------------------------------------------------------------------ Text Fitting (Prevents Ugly Line Wraps) */

const charAdvanceEm = (c: string) =>
  /[mwMW@]/.test(c) ? 0.86 : /[A-Z]/.test(c) ? 0.7 : /[il|!.,:;'’·]/.test(c) ? 0.3 : c === " " ? 0.27 : /[frtj]/.test(c) ? 0.42 : /[0-9]/.test(c) ? 0.6 : 0.6;

export const estimateEm = (s: string, tracking = -0.02) =>
  [...s].reduce((acc, ch) => acc + charAdvanceEm(ch) + tracking, 0);

export type FittedLine = { size: number; breakAtWord: number; estWidth: number; estHeight: number };

/** Compute a safe font size (and optional balanced 2-row word break) so a line never overflows `maxWidth`. */
export const fitLine = (text: string, desiredSize: number, maxWidth: number, lineHeight = 1.14): FittedLine => {
  const words = text.trim().split(/\s+/);
  let em = estimateEm(text);
  let breakAtWord = -1;
  if (em * desiredSize * 0.82 > maxWidth && words.length >= 3) {
    let best = Infinity;
    for (let k = 1; k <= words.length - 1; k++) {
      const m = Math.max(estimateEm(words.slice(0, k).join(" ")), estimateEm(words.slice(k).join(" ")));
      if (m < best) {
        best = m;
        breakAtWord = k;
      }
    }
    if (breakAtWord > 0) em = best;
  }
  const size = Math.floor(Math.min(desiredSize, maxWidth / Math.max(1, em * 0.94)));
  const rows = breakAtWord > 0 ? 2 : 1;
  return { size, breakAtWord, estWidth: em * size, estHeight: size * lineHeight * rows };
};

/* ------------------------------------------------------------------ Live Synced Speaker PiP & Stage */

export type PipPosition = "right" | "left" | "tr" | "br" | "none";

export const PIP_BOXES: Record<Exclude<PipPosition, "none">, { left: number; top: number; w: number; h: number }> = {
  right: { left: 1300, top: 190, w: 540, h: 700 },
  left: { left: 80, top: 190, w: 540, h: 700 },
  tr: { left: 1380, top: 44, w: 496, h: 356 },
  br: { left: 1380, top: 680, w: 496, h: 356 },
};

const currentTalkingSrc = () => {
  try {
    const p = getInputProps() as { project?: string; proxy?: boolean };
    if (!p.project) return null;
    return staticFile(`${p.project}/out/${p.proxy ? "proxy/" : ""}talking_cut.mp4`);
  } catch {
    return null;
  }
};

/** Live synced speaker picture-in-picture using `FaceContext` measurements from `facecard.py`. */
export const SpeakerPip: React.FC<{ at: number; pos: Exclude<PipPosition, "none">; radius?: number }> = ({
  at,
  pos,
  radius = 28,
}) => {
  const { frame, fps } = useMotionTime();
  const video = React.useContext(CameraVideoContext);
  const src = currentTalkingSrc();
  const measured = React.useContext(FaceContext);
  // Unmeasured values (no face card for this edit) fall back to a safe framing.
  const face = {
    faceX: Number.isFinite(measured?.faceX) ? measured!.faceX : 0.5,
    top: Number.isFinite(measured?.top) ? measured!.top : 0,
    zoom: Number.isFinite(measured?.zoom) ? measured!.zoom : 1.22,
  };
  if (!src && !video) return null;
  const p = sprSec(frame, fps, at + 0.1, SPRING_POP);
  const box = PIP_BOXES[pos];
  return (
    <div
      style={{
        position: "absolute",
        left: box.left,
        top: box.top,
        width: box.w,
        height: box.h,
        borderRadius: radius,
        padding: 2,
        background: EDGE_GRADIENT,
        boxShadow: theme.shadow,
        opacity: Math.min(1, p * 1.5),
        transform: `translateX(${(1 - p) * (pos === "left" ? -90 : 90)}px) scale(${0.92 + 0.08 * p})`,
      }}
    >
      <div style={{ position: "relative", width: "100%", height: "100%", borderRadius: radius - 2, overflow: "hidden", background: "#000" }}>
        {/* Corner boxes show the camera's whole height (head to chin), trimmed at the sides around the face. */}
        <CameraCrop src={src ?? ""} bw={box.w - 4} bh={box.h - 4} card={pos === "right" || pos === "left" ? face : { faceX: face.faceX, top: 0, zoom: 1 }} muted />
      </div>
    </div>
  );
};

/**
 * Universal graphic wrapper:
 * - When `item.type` starts with `"scene-"` (full-frame): draws `CANVAS_BG`, gentle camera push, and optional `SpeakerPip`.
 * - Otherwise (side graphic): scales cleanly into the left or right column while `MotionLayer` reframes the speaker away.
 */
export const Stage: React.FC<{
  item: MotionItem;
  pip?: PipPosition;
  background?: string;
  children: React.ReactNode;
}> = ({ item, pip = "right", background = CANVAS_BG, children }) => {
  const { t } = useMotionTime();
  const from = item.from as number;
  const to = item.to as number;
  const inP = expoOut(t, from - 0.04, 0.38);
  const outP = interpolate(t, [to - 0.05, to + 0.28], [0, 1], { ...CLAMP, easing: Easing.in(Easing.cubic) });
  const push = interpolate(t, [from, to + 0.25], [0, 1], CLAMP);

  if (!isScene(item)) {
    const side = item.side ?? "left";
    // Graphics beside the speaker (no picture-in-picture) stay in the outer ~38% of the frame, clear of the face
    // that `reframe` moves to the other side.
    const fit = pip === "right" || pip === "left" ? 0.78 : 0.42;
    const scale = fit * (0.95 + 0.05 * inP) * (1 + 0.02 * push);
    const originX = side === "right" ? "1920px" : "0px";
    const tx = (side === "right" ? -44 : 44) + (1 - inP) * (side === "right" ? 50 : -50);
    return (
      <div style={{ position: "absolute", inset: 0, opacity: inP * (1 - outP), pointerEvents: "none" }}>
        <div style={{ position: "absolute", inset: 0, transformOrigin: `${originX} 540px`, transform: `translateX(${tx}px) scale(${scale})` }}>
          {children}
        </div>
      </div>
    );
  }

  const scale = (1.06 - 0.06 * inP) * (1 + 0.03 * push);
  const resolvedPip = (item.pip as PipPosition | undefined) ?? pip;
  return (
    <div style={{ position: "absolute", inset: 0, opacity: inP * (1 - outP) }}>
      <div style={{ position: "absolute", inset: 0, background }} />
      <div style={{ position: "absolute", inset: 0, transform: `scale(${scale})` }}>{children}</div>
      {resolvedPip !== "none" ? <SpeakerPip at={from} pos={resolvedPip} /> : null}
    </div>
  );
};

/* ------------------------------------------------------------------ Word Reveal, Counter & Screenshot Spotlight */

export const WordReveal: React.FC<{
  text: string;
  at: number;
  size: number;
  highlightWords?: number[];
  highlightColor?: string;
  color?: string;
  weight?: number;
  align?: "left" | "center" | "right";
  stagger?: number;
}> = ({
  text,
  at,
  size,
  highlightWords = [],
  highlightColor = theme.accent,
  color = theme.text,
  weight = 800,
  align = "left",
  stagger = 0.05,
}) => {
  const { t } = useMotionTime();
  const fitted = fitLine(text, size, 1200);
  const words = text.trim().split(/\s+/);
  return (
    <div style={{ fontFamily: theme.font, fontWeight: weight, fontSize: fitted.size, lineHeight: 1.12, letterSpacing: "-0.025em", textAlign: align, color }}>
      {words.map((w, i) => {
        const p = expoOut(t, at + i * stagger, 0.38);
        const hi = highlightWords.includes(i);
        return (
          <React.Fragment key={i}>
            <span
              style={{
                display: "inline-block",
                opacity: p,
                transform: `translateY(${(1 - p) * 0.32}em)`,
                color: hi ? highlightColor : undefined,
              }}
            >
              {w}
            </span>
            {i < words.length - 1 ? (i + 1 === fitted.breakAtWord ? <br /> : " ") : null}
          </React.Fragment>
        );
      })}
    </div>
  );
};

export const AnimatedCounter: React.FC<{
  value: number;
  at: number;
  duration?: number;
  decimals?: number;
  prefix?: string;
  suffix?: string;
  style?: React.CSSProperties;
}> = ({ value, at, duration = 0.85, decimals = 0, prefix = "", suffix = "", style }) => {
  const { t } = useMotionTime();
  const p = expoOut(t, at, duration);
  const cur = (value * p).toFixed(decimals);
  return (
    <span style={{ fontVariantNumeric: "tabular-nums", ...style }}>
      {prefix}
      {cur}
      {suffix}
    </span>
  );
};

export type PinNote = { text: string; x: number; y: number; at: number };

/** Real screenshot / UI artifact frame with smooth push-in to `focus` and optional pinned notes. */
export const FocusFrame: React.FC<{
  src: string;
  aspectRatio: number;
  box: { left: number; top: number; maxW: number; maxH: number };
  inAt: number;
  zoomAt?: number;
  backAt?: number;
  focus?: FocusBox;
  label?: string;
  notes?: PinNote[];
}> = ({ src, aspectRatio, box, inAt, zoomAt, backAt, focus, label, notes = [] }) => {
  const { frame, fps, t } = useMotionTime();
  const p = sprSec(frame, fps, inAt, SPRING_IN);
  const headerH = label ? 42 : 0;
  let w = box.maxW;
  let h = w / aspectRatio;
  if (h + headerH > box.maxH) {
    h = box.maxH - headerH;
    w = h * aspectRatio;
  }
  const zIn = zoomAt !== undefined ? easeInOut(t, zoomAt, 0.55) : 0;
  const zOut = backAt !== undefined ? easeInOut(t, backAt, 0.55) : 0;
  const zAmt = zIn * (1 - zOut);
  const targetScale = focus ? Math.min(2.4, Math.max(1.35, 0.75 / Math.max(focus.w, focus.h))) : 1;
  const sc = 1 + (targetScale - 1) * zAmt;
  const fx = focus ? focus.x + focus.w / 2 : 0.5;
  const fy = focus ? focus.y + focus.h / 2 : 0.5;

  return (
    <div
      style={{
        position: "absolute",
        left: box.left + (box.maxW - w) / 2,
        top: box.top + (box.maxH - (h + headerH)) / 2,
        width: w,
        height: h + headerH,
        borderRadius: 20,
        overflow: "hidden",
        background: theme.surface,
        border: `1px solid ${theme.surfaceBorder}`,
        boxShadow: theme.shadow,
        opacity: Math.min(1, p * 1.5),
        transform: `translateY(${(1 - p) * 32}px) scale(${0.94 + 0.06 * p})`,
      }}
    >
      {label ? (
        <div style={{ height: headerH, display: "flex", alignItems: "center", padding: "0 18px", gap: 8, borderBottom: `1px solid ${theme.surfaceBorder}`, fontFamily: theme.mono, fontSize: 16, color: theme.muted }}>
          <span style={{ width: 10, height: 10, borderRadius: 5, background: "rgba(255,255,255,0.22)" }} />
          <span style={{ width: 10, height: 10, borderRadius: 5, background: "rgba(255,255,255,0.22)" }} />
          <span style={{ width: 10, height: 10, borderRadius: 5, background: "rgba(255,255,255,0.22)", marginRight: 8 }} />
          {label}
        </div>
      ) : null}
      <div style={{ position: "relative", width: w, height: h, overflow: "hidden" }}>
        <div style={{ position: "absolute", inset: 0, transform: `scale(${sc})`, transformOrigin: `${fx * 100}% ${fy * 100}%` }}>
          <Img src={staticFile(src)} style={{ width: w, height: h, display: "block" }} />
          {focus && zAmt > 0.05 ? (
            <div
              style={{
                position: "absolute",
                left: focus.x * w - 4,
                top: focus.y * h - 4,
                width: focus.w * w + 8,
                height: focus.h * h + 8,
                borderRadius: 8,
                border: `${3 / sc}px solid ${theme.accent}`,
                opacity: zAmt,
              }}
            />
          ) : null}
        </div>
        {notes.map((n, i) => {
          const np = sprSec(frame, fps, n.at, SPRING_POP);
          if (np <= 0.01) return null;
          return (
            <div
              key={i}
              style={{
                position: "absolute",
                left: `${n.x * 100}%`,
                top: `${n.y * 100}%`,
                transform: `translate(-50%, -120%) scale(${0.85 + 0.15 * np})`,
                opacity: Math.min(1, np * 1.8),
                padding: "8px 16px",
                borderRadius: 999,
                background: theme.bg,
                border: `1.5px solid ${theme.accent}`,
                color: theme.text,
                fontFamily: theme.font,
                fontWeight: 700,
                fontSize: 22,
                whiteSpace: "nowrap",
                boxShadow: theme.shadow,
              }}
            >
              {n.text}
            </div>
          );
        })}
      </div>
    </div>
  );
};
