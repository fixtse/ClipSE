import React from "react";
import { AbsoluteFill, Easing, interpolate, OffthreadVideo, Sequence, spring, useCurrentFrame, useVideoConfig } from "remotion";
import { ACCENT, CANVAS_BG } from "./theme";

/**
 * B-roll over the edit (`layout.brolls`, written by the editor service from the plan's `brolls`).
 *
 * One request can use several clips: they share its range in order (`group`, `first`, `last`) and cross-fade
 * into each other while the frame around them (talking-head card, side panel) stays put. Styles:
 *  - `cover`: the clip fills the frame (hides jump cuts underneath).
 *  - `inset`: the clip fills the frame and the talking head shrinks into a corner card.
 *  - `side`: the clip in a large panel with the talking head beside it.
 * Pieces are pre-cut to their exact length by `tools/broll_prep.py`, so each plays from its first frame.
 */
export type BrollSegment = {
  from: number;
  to: number;
  src: string;
  style?: "cover" | "inset" | "side";
  group?: string;
  first?: boolean;
  last?: boolean;
  srcStart?: number;
  /** Clip width / height; narrow (portrait) clips sit over a blurred fill of themselves instead of being cropped. */
  aspect?: number;
  note?: string;
};

const EASE = Easing.bezier(0.45, 0, 0.2, 1);
const IN_S = 0.45;
const OUT_S = 0.35;
const XFADE_S = 0.3;

const clamp = { extrapolateLeft: "clamp", extrapolateRight: "clamp" } as const;

export const BrollLayer: React.FC<{
  brolls: BrollSegment[];
  resolve: (src: string) => string;
  talking: string;
  faceX: number;
}> = ({ brolls, resolve, talking, faceX }) => {
  const frame = useCurrentFrame();
  const { fps, width, height } = useVideoConfig();
  const t = frame / fps;
  const seg = brolls.find((b) => t >= b.from && t < b.to);
  if (!seg) return null;
  const group = brolls.filter((b) => (b.group ?? b.src) === (seg.group ?? seg.src));
  const g0 = Math.min(...group.map((b) => b.from));
  const g1 = Math.max(...group.map((b) => b.to));
  const style = seg.style ?? "cover";

  // Group presence: springs in at the start, eases out at the end. The previous piece stays underneath while the
  // current one fades in, so consecutive clips cross-fade instead of cutting.
  const enter = spring({ frame: frame - Math.round(g0 * fps), fps, config: { damping: 20, stiffness: 120 }, durationInFrames: Math.round(IN_S * fps) });
  const exit = interpolate(t, [g1 - OUT_S, g1], [1, 0], { ...clamp, easing: EASE });
  const presence = Math.min(enter, exit);
  const prev = seg.first ? undefined : group.filter((b) => b.to <= seg.from + 1e-3).at(-1);
  const fadeIn = prev ? interpolate(t, [seg.from, seg.from + XFADE_S], [0, 1], { ...clamp, easing: EASE }) : 1;

  /** `boxAspect`: the shape the clip is shown in; a clip much narrower than that is letterboxed over a blur. */
  const clip = (b: BrollSegment, opacity: number, key: string, boxAspect: number) => {
    const local = interpolate(t, [b.from, b.to], [0, 1], clamp);
    const narrow = (b.aspect ?? 16 / 9) < boxAspect * 0.8;
    const video = (fit: "cover" | "contain", style: React.CSSProperties = {}) => (
      <OffthreadVideo
        muted
        src={resolve(b.src)}
        startFrom={Math.round((b.srcStart ?? 0) * fps)}
        style={{ width: "100%", height: "100%", objectFit: fit, transform: `scale(${1.02 + 0.04 * local})`, ...style }}
      />
    );
    return (
      <Sequence key={key} from={Math.round(b.from * fps)} durationInFrames={Math.max(1, Math.round((b.to - b.from + XFADE_S) * fps))} layout="none">
        <AbsoluteFill style={{ opacity, overflow: "hidden", background: "#000" }}>
          {narrow ? (
            <>
              {video("cover", { filter: "blur(40px) brightness(0.55) saturate(1.2)", transform: "scale(1.15)" })}
              <AbsoluteFill>{video("contain")}</AbsoluteFill>
            </>
          ) : (
            video("cover")
          )}
        </AbsoluteFill>
      </Sequence>
    );
  };
  const clips = (boxAspect: number) => (
    <>
      {prev && fadeIn < 1 ? clip(prev, 1, "prev", boxAspect) : null}
      {clip(seg, fadeIn, "cur", boxAspect)}
    </>
  );
  const face = (
    <OffthreadVideo
      muted
      src={talking}
      style={{ width: "100%", height: "100%", objectFit: "cover", objectPosition: `${faceX * 100}% 30%` }}
    />
  );

  if (style === "side") {
    // The clip panel takes the clip's own shape (up to 63% of the width), the talking head gets the rest.
    const pad = Math.round(height * 0.045);
    const panelH = height - pad * 2;
    const groupAspect = Math.max(...group.map((b) => b.aspect ?? 16 / 9));
    const panelW = Math.round(Math.min(width * 0.63, panelH * groupAspect));
    const faceW = width - panelW - pad * 3;
    const panelBoxH = Math.min(panelH, Math.round(panelW / groupAspect));
    const slide = interpolate(presence, [0, 1], [60, 0]);
    const panel = (left: number, w: number, h: number, dx: number, child: React.ReactNode, accent = false) => (
      <div
        style={{
          position: "absolute",
          left: left + dx,
          top: Math.round((height - h) / 2),
          width: w,
          height: h,
          borderRadius: 28,
          overflow: "hidden",
          boxShadow: "0 24px 70px rgba(0,0,0,0.5)",
          outline: accent ? `3px solid ${ACCENT}` : undefined,
          outlineOffset: accent ? -3 : undefined,
        }}
      >
        <AbsoluteFill>{child}</AbsoluteFill>
      </div>
    );
    return (
      <AbsoluteFill style={{ background: CANVAS_BG, opacity: presence }}>
        {panel(pad, panelW, panelBoxH, -slide, clips(panelW / panelBoxH))}
        {panel(pad * 2 + panelW, faceW, panelBoxH, slide, face, true)}
      </AbsoluteFill>
    );
  }

  const fill = <AbsoluteFill style={{ opacity: style === "cover" ? presence : Math.min(1, presence * 1.4) }}>{clips(width / height)}</AbsoluteFill>;
  if (style === "cover") return fill;

  // inset: talking head shrinks into a corner card
  const cardW = Math.round(width * 0.22);
  const cardH = Math.round(cardW * 1.1);
  const margin = Math.round(height * 0.05);
  const pop = spring({ frame: frame - Math.round((g0 + 0.15) * fps), fps, config: { damping: 16, stiffness: 150 } });
  const cardScale = Math.min(pop, exit) * 0.15 + 0.85;
  return (
    <>
      {fill}
      <div
        style={{
          position: "absolute",
          right: margin,
          bottom: margin,
          width: cardW,
          height: cardH,
          borderRadius: 26,
          overflow: "hidden",
          opacity: Math.min(pop, exit),
          transform: `scale(${cardScale})`,
          transformOrigin: "100% 100%",
          boxShadow: "0 18px 50px rgba(0,0,0,0.55)",
          outline: `3px solid ${ACCENT}`,
          outlineOffset: -3,
        }}
      >
        {face}
      </div>
    </>
  );
};
