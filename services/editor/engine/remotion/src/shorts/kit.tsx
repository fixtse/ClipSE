import React from "react";
import { AbsoluteFill, Easing, Img, interpolate, OffthreadVideo, useVideoConfig } from "remotion";
import { projectFile } from "../lib/edl";
import { ACCENT_GRAD, SPRING_POP, springAt, theme } from "../motion/theme";

/**
 * Reusable vertical-short building blocks (`1080x1920` full or `1080x960` split).
 * Keep vertical visuals clean: zoom into real proof (`out/screen_cut.mp4` or raw screen clips),
 * never clip text at the frame edges, and keep at most one auxiliary label away from captions.
 */

export type ZoomStop = {
  /** Cut-timeline timestamp (seconds) */
  t: number;
  /** Normalized horizontal focus center (0..1) on the source video */
  cx: number;
  /** Normalized vertical focus center (0..1) on the source video */
  cy: number;
  /** Zoom factor relative to cover-fit (>= 1) */
  zoom: number;
};

/**
 * Keyframed pan & zoom over a 16:9 (or custom AR) clip inside a vertical or half-vertical box.
 * Always use `out/screen_cut.mp4` or raw screen clips rather than cropping a rendered 16:9 final
 * over a corner face card.
 */
export const ClipZoom: React.FC<{
  project: string;
  src?: string;
  cutT: number;
  segFrom: number;
  box: { w: number; h: number };
  srcAR?: number;
  stops?: ZoomStop[];
}> = ({ project, src = "out/screen_cut.mp4", cutT, segFrom, box, srcAR = 16 / 9, stops }) => {
  const { fps } = useVideoConfig();
  let cx = 0.5;
  let cy = 0.45;
  let zoom = 1.05;

  if (stops && stops.length > 0) {
    if (stops.length === 1 || cutT <= stops[0].t) {
      ({ cx, cy, zoom } = stops[0]);
    } else if (cutT >= stops[stops.length - 1].t) {
      ({ cx, cy, zoom } = stops[stops.length - 1]);
    } else {
      const idx = stops.findIndex((s, i) => i < stops.length - 1 && cutT >= s.t && cutT <= stops[i + 1].t);
      const a = stops[Math.max(0, idx)];
      const b = stops[Math.min(stops.length - 1, idx + 1)];
      const p = interpolate(cutT, [a.t, b.t], [0, 1], {
        easing: Easing.inOut(Easing.cubic),
        extrapolateLeft: "clamp",
        extrapolateRight: "clamp",
      });
      cx = a.cx + (b.cx - a.cx) * p;
      cy = a.cy + (b.cy - a.cy) * p;
      zoom = a.zoom + (b.zoom - a.zoom) * p;
    }
  }

  const boxAR = box.w / box.h;
  const baseW = srcAR >= boxAR ? box.h * srcAR : box.w;
  const baseH = baseW / srcAR;
  const vw = baseW * zoom;
  const vh = baseH * zoom;
  const left = Math.min(0, Math.max(box.w - vw, box.w / 2 - cx * vw));
  const top = Math.min(0, Math.max(box.h - vh, box.h / 2 - cy * vh));

  return (
    <AbsoluteFill style={{ background: theme.bg, overflow: "hidden" }}>
      <OffthreadVideo
        src={projectFile(project, src)}
        muted
        startFrom={Math.round(segFrom * fps)}
        style={{ position: "absolute", left, top, width: vw, height: vh }}
      />
    </AbsoluteFill>
  );
};

/**
 * Frames a still image / screenshot cleanly inside `box` with breathing room so UI text is never clipped.
 */
export const FitAsset: React.FC<{
  project: string;
  file: string;
  box: { w: number; h: number };
  padding?: number;
}> = ({ project, file, box, padding = 48 }) => (
  <AbsoluteFill
    style={{
      background: theme.bg,
      padding,
      alignItems: "center",
      justifyContent: "center",
    }}
  >
    <Img
      src={projectFile(project, file)}
      style={{
        maxWidth: box.w - padding * 2,
        maxHeight: box.h - padding * 2,
        objectFit: "contain",
        borderRadius: 24,
        border: `1px solid ${theme.surfaceBorder}`,
        boxShadow: theme.shadow,
      }}
    />
  </AbsoluteFill>
);

/**
 * Minimal top badge for vertical proof shots (stays well clear of seam/lower-third captions).
 */
export const PillBadge: React.FC<{
  label: string;
  frameOffset?: number;
  fps?: number;
}> = ({ label, frameOffset = 0, fps = 25 }) => {
  const p = springAt(frameOffset, fps, 0, SPRING_POP);
  return (
    <div
      style={{
        position: "absolute",
        top: 64,
        left: 0,
        right: 0,
        display: "flex",
        justifyContent: "center",
        opacity: Math.min(1, p * 1.6),
        transform: `translateY(${(1 - p) * -18}px) scale(${0.92 + 0.08 * p})`,
        pointerEvents: "none",
      }}
    >
      <div
        style={{
          padding: "12px 26px",
          borderRadius: 999,
          background: theme.surface,
          border: `1px solid ${theme.surfaceBorder}`,
          boxShadow: theme.shadow,
          fontFamily: theme.font,
          fontWeight: 700,
          fontSize: 30,
          letterSpacing: "0.06em",
          textTransform: "uppercase",
          color: theme.text,
        }}
      >
        {label}
      </div>
    </div>
  );
};

/**
 * Optional social CTA pill for Instagram Reels / TikTok (`variant === "ig"`) where there is no
 * YouTube related-video link arrow.
 */
export const CommentCTA: React.FC<{
  keyword: string;
  prompt?: string;
  top?: number;
}> = ({ keyword, prompt = "Comment", top = 220 }) => (
  <div
    style={{
      position: "absolute",
      left: 0,
      right: 0,
      top,
      display: "flex",
      justifyContent: "center",
      pointerEvents: "none",
    }}
  >
    <div
      style={{
        display: "flex",
        alignItems: "center",
        gap: 16,
        padding: "18px 34px",
        borderRadius: 999,
        background: "rgba(9, 9, 11, 0.9)",
        border: `1px solid ${theme.surfaceBorder}`,
        boxShadow: theme.shadow,
        fontFamily: theme.font,
        fontSize: 40,
        fontWeight: 800,
        color: theme.text,
      }}
    >
      <span>{prompt}</span>
      <span
        style={{
          padding: "6px 20px",
          borderRadius: 999,
          background: ACCENT_GRAD,
          color: theme.ink,
          fontWeight: 900,
        }}
      >
        {keyword}
      </span>
    </div>
  </div>
);
