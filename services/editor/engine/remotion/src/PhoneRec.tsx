import React from "react";
import { AbsoluteFill, Easing, interpolate, OffthreadVideo, Sequence, useCurrentFrame, useVideoConfig } from "remotion";
import { CameraCrop, Card } from "./lib/camera";
import { ACCENT, ACCENT_RGB, EDGE_GRADIENT } from "./motion/theme";

/**
 * Portrait phone recording as the main screen (`layout.phoneRec`):
 *  - `base`: phone in a thin bezel on the left + large camera card on the right
 *  - `detail`: when `details` crop ranges are active, phone slides left, a box marks the region,
 *    a magnified `DetailPanel` appears in the middle, and the camera card tucks into the corner.
 */
export type Box = { x: number; y: number; w: number; h: number };
export type PhoneRecLayout = {
  aspect: number;
  island?: Box;
  base: { phone: { x: number; y: number; h: number }; card: Box };
  detail: { phone: { x: number; y: number; h: number }; panel: Box; card: Box };
};
export type PhoneDetail = { from: number; to: number; x: number; y: number; w: number; h: number; note?: string };
export type PhoneBlur = { from: number; to: number; x: number; y: number; w: number; h: number; note?: string; strength?: number };
export type PhoneClipRange = { from: number; to: number; src: string; note?: string };

const EDGE = 4;
const TRANS = 0.5;
const SWITCH = 0.45;

const ease = (t: number, a: number, b: number) =>
  interpolate(t, [a, b], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp", easing: Easing.bezier(0.65, 0, 0.35, 1) });
const mix = (a: number, b: number, k: number) => a + (b - a) * k;
const mixBox = (a: Box, b: Box, k: number): Box => ({ x: mix(a.x, b.x, k), y: mix(a.y, b.y, k), w: mix(a.w, b.w, k), h: mix(a.h, b.h, k) });

export const detailState = (t: number, details: PhoneDetail[] = []) => {
  const ds = [...details].sort((a, b) => a.from - b.from);
  let k = 0;
  let crop: Box | null = null;
  for (let i = 0; i < ds.length; i++) {
    const d = ds[i];
    const prev = ds[i - 1];
    const next = ds[i + 1];
    const joinedPrev = prev && d.from - prev.to < 1.0;
    const joinedNext = next && next.from - d.to < 1.0;
    const kin = joinedPrev ? 1 : ease(t, d.from, d.from + TRANS);
    const kout = joinedNext ? 1 : 1 - ease(t, d.to - TRANS, d.to);
    const end = joinedNext ? next.from : d.to;
    if (t >= d.from && t < end) {
      k = Math.min(kin, kout);
      const s = joinedPrev ? ease(t, d.from, d.from + SWITCH) : 1;
      crop = joinedPrev ? mixBox(prev, d, s) : d;
    }
  }
  return { k, crop };
};

const ScreenLayer: React.FC<{
  src: string;
  w: number;
  h: number;
  island?: Box;
  blurs?: PhoneBlur[];
  t: number;
  clip?: { src: string; from: number } | null;
}> = ({ src, w, h, island, blurs, t, clip }) => {
  const { fps } = useVideoConfig();
  return (
    <>
      <OffthreadVideo src={src} muted style={{ position: "absolute", left: 0, top: 0, width: w, height: h, visibility: clip ? "hidden" : "visible" }} />
      {clip ? (
        <Sequence from={Math.round(clip.from * fps)} layout="none">
          <OffthreadVideo src={clip.src} muted style={{ position: "absolute", left: 0, top: 0, width: w, height: h }} />
        </Sequence>
      ) : null}
      {island ? (
        <div style={{ position: "absolute", left: island.x * w, top: island.y * h, width: island.w * w, height: island.h * h, borderRadius: (island.h * h) / 2, background: "#000" }} />
      ) : null}
      {(blurs ?? [])
        .filter((b) => t >= b.from && t < b.to)
        .map((b, i) => (
          <div
            key={i}
            style={{
              position: "absolute",
              left: b.x * w,
              top: b.y * h,
              width: b.w * w,
              height: b.h * h,
              borderRadius: Math.min(16, (b.h * h) / 4),
              backdropFilter: `blur(${Math.max(10, w / 40) * (b.strength ?? 1)}px)`,
              WebkitBackdropFilter: `blur(${Math.max(10, w / 40) * (b.strength ?? 1)}px)`,
              background: `rgba(235,235,240,${b.strength && b.strength > 1 ? 0.55 : 0.35})`,
            }}
          />
        ))}
    </>
  );
};

const PhoneBody: React.FC<{
  src: string;
  x: number;
  y: number;
  h: number;
  aspect: number;
  island?: Box;
  mark?: Box | null;
  markK: number;
  blurs?: PhoneBlur[];
  t: number;
  clip?: { src: string; from: number } | null;
}> = ({ src, x, y, h, aspect, island, mark, markK, blurs, t, clip }) => {
  const w = h * aspect;
  const bz = Math.max(8, h / 70);
  const r = w * 0.15;
  return (
    <>
      <div style={{ position: "absolute", left: x - bz, top: y - bz, width: w + 2 * bz, height: h + 2 * bz, borderRadius: r + bz, background: "#08080a", boxShadow: "0 0 0 2px rgba(70,74,86,1), 0 28px 70px rgba(0,0,0,0.75)" }} />
      <div style={{ position: "absolute", left: x, top: y, width: w, height: h, borderRadius: r, overflow: "hidden", background: "#fff" }}>
        <ScreenLayer src={src} w={w} h={h} island={island} blurs={blurs} t={t} clip={clip} />
      </div>
      {mark && markK > 0.001 ? (
        <div style={{ position: "absolute", left: x + mark.x * w - 4, top: y + mark.y * h - 4, width: mark.w * w + 8, height: mark.h * h + 8, borderRadius: 14, border: `4px solid ${ACCENT}`, boxShadow: `0 0 18px rgba(${ACCENT_RGB},0.5)`, opacity: markK }} />
      ) : null}
    </>
  );
};

const DetailPanel: React.FC<{
  src: string;
  crop: Box;
  panel: Box;
  aspect: number;
  k: number;
  blurs?: PhoneBlur[];
  t: number;
  clip?: { src: string; from: number } | null;
}> = ({ src, crop, panel, aspect, k, blurs, t, clip }) => {
  const { width, height } = useVideoConfig();
  const pw0 = panel.w * width;
  const ph0 = panel.h * height;
  const cropAR = (crop.w * aspect) / crop.h;
  let pw = pw0;
  let ph = pw0 / cropAR;
  if (ph > ph0) {
    ph = ph0;
    pw = ph0 * cropAR;
  }
  const px = panel.x * width + (pw0 - pw) / 2;
  const py = panel.y * height + (ph0 - ph) / 2;
  const vw = pw / crop.w;
  const vh = vw / aspect;
  return (
    <div
      style={{
        position: "absolute",
        left: px,
        top: py,
        width: pw,
        height: ph,
        borderRadius: 26,
        overflow: "hidden",
        background: "#fff",
        opacity: k,
        transform: `translateX(${(1 - k) * -40}px) scale(${0.94 + 0.06 * k})`,
        transformOrigin: "0% 50%",
        boxShadow: "0 24px 70px rgba(0,0,0,0.7), 0 0 0 1.5px rgba(255,255,255,0.14)",
      }}
    >
      <div style={{ position: "absolute", left: -crop.x * vw, top: -crop.y * vh, width: vw, height: vh }}>
        <ScreenLayer src={src} w={vw} h={vh} blurs={blurs} t={t} clip={clip} />
      </div>
    </div>
  );
};

export const PhoneRecView: React.FC<{
  layout: PhoneRecLayout;
  details?: PhoneDetail[];
  screen: string;
  talking: string;
  card: Card;
  silent?: boolean;
  cardOnly?: number;
  blurs?: PhoneBlur[];
  clips?: PhoneClipRange[];
  resolve?: (s: string) => string;
}> = ({ layout, details, screen, talking, card, silent, cardOnly, blurs, clips, resolve }) => {
  const frame = useCurrentFrame();
  const { fps, width, height } = useVideoConfig();
  const t = frame / fps;
  const { k, crop } = detailState(t, details);
  const cr = (clips ?? []).find((c) => t >= c.from && t < c.to);
  const clip = cr && resolve ? { src: resolve(cr.src), from: cr.from } : null;
  const pb = layout.base.phone;
  const pd = layout.detail.phone;
  const phH = mix(pb.h, pd.h, k) * height;
  const phX = mix(pb.x, pd.x, k) * width;
  const phY = mix(pb.y, pd.y, k) * height;
  const cb = mixBox(layout.base.card, layout.detail.card, k);
  const bw = cb.w * width;
  const bh = cb.h * height;
  const radius = mix(28, 22, k);

  const cardEl = (opacity = 1) => (
    <div style={{ position: "absolute", left: cb.x * width, top: cb.y * height, width: bw, height: bh, opacity }}>
      <div style={{ position: "absolute", inset: -EDGE, borderRadius: radius + EDGE, background: EDGE_GRADIENT, filter: "blur(14px)", opacity: 0.6 }} />
      <div style={{ position: "absolute", inset: -EDGE, borderRadius: radius + EDGE, background: EDGE_GRADIENT }} />
      <div style={{ position: "absolute", inset: 0, borderRadius: radius, overflow: "hidden" }}>
        <CameraCrop src={talking} bw={bw} bh={bh} card={card} muted={silent || opacity < 1} />
      </div>
    </div>
  );

  if (cardOnly !== undefined) return <AbsoluteFill>{cardEl(cardOnly)}</AbsoluteFill>;
  return (
    <AbsoluteFill>
      <PhoneBody src={screen} x={phX} y={phY} h={phH} aspect={layout.aspect} island={layout.island} mark={crop} markK={k} blurs={blurs} t={t} clip={clip} />
      {crop && k > 0.001 ? <DetailPanel src={screen} crop={crop} panel={layout.detail.panel} aspect={layout.aspect} k={k} blurs={blurs} t={t} clip={clip} /> : null}
      {cardEl()}
    </AbsoluteFill>
  );
};
