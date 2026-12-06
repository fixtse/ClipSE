import React from "react";
import { AbsoluteFill, Audio, CalculateMetadataFunction, interpolate, Sequence, Series, staticFile, useCurrentFrame, useVideoConfig } from "remotion";
import type { SfxLib } from "./MotionLayer";
import { CANVAS_BG, exitProgress, springAt, SPRING_MORPH, SPRING_POP, theme } from "./theme";
import { Chapter, sfxUrl } from "./types";

/**
 * CUSTOMIZE (`setup-editor`):
 * Clean starter chapter card designs (~2.2 s inserted between chapters).
 * During `setup-editor`, customize or add your own chapter style here to match your theme.
 *
 *  - Style `"A"`: blurred & dimmed freeze-frame of the upcoming chapter with a centred surface card.
 *  - Style `"B"`: clean full-bleed typographic chapter card on `CANVAS_BG`.
 *  - Style `"C"`: `ChapterCorner`, a small title in the top-left corner over the running video (nothing inserted).
 */
/** Seconds a corner chapter title (style "C") stays on screen. */
export const CORNER_SECONDS = 3.5;

/**
 * Style "C": the chapter title slides in at the top-left corner over the running video and leaves after
 * `CORNER_SECONDS`; the video keeps playing (no frames inserted, no freeze).
 */
export const ChapterCorner: React.FC<{ number: number; title: string; durationInFrames: number }> = ({ number, title, durationInFrames }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const p = springAt(frame, fps, 0, SPRING_MORPH);
  const out = 1 - exitProgress(frame, durationInFrames, 10); // 0 while shown, 1 at the end
  const bar = interpolate(frame, [6, durationInFrames - 10], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });
  return (
    <div
      style={{
        position: "absolute",
        left: 64,
        top: 56,
        maxWidth: 760,
        padding: "18px 26px 20px",
        borderRadius: 18,
        background: "rgba(15, 15, 18, 0.78)",
        border: `1px solid ${theme.surfaceBorder}`,
        boxShadow: theme.shadow,
        fontFamily: theme.font,
        opacity: Math.min(1, p * 1.4) * (1 - out),
        transform: `translateX(${(1 - p) * -60 - out * 40}px)`,
        WebkitFontSmoothing: "antialiased",
      }}
    >
      <div style={{ fontSize: 20, fontWeight: 700, letterSpacing: "0.22em", color: theme.accent, textTransform: "uppercase" }}>
        Chapter {String(number).padStart(2, "0")}
      </div>
      <div style={{ marginTop: 6, fontSize: 38, fontWeight: 800, letterSpacing: "-0.01em", lineHeight: 1.15, color: theme.text }}>{title}</div>
      <div style={{ marginTop: 12, height: 4, borderRadius: 2, background: "rgba(255,255,255,0.12)", overflow: "hidden" }}>
        <div style={{ width: `${bar * 100}%`, height: "100%", background: theme.accentGrad }} />
      </div>
    </div>
  );
};

export const ChapterCardA: React.FC<{
  number: number;
  title: string;
  sub?: string;
  durationInFrames: number;
  backdrop: React.ReactNode;
}> = ({ number, title, sub, durationInFrames, backdrop }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const inn = interpolate(frame, [0, 8], [0, 1], { extrapolateRight: "clamp" });
  const out = exitProgress(frame, durationInFrames, 8);
  const p = springAt(frame, fps, 2, SPRING_MORPH);
  const progress = interpolate(frame, [8, durationInFrames - 6], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });

  return (
    <AbsoluteFill style={{ background: "#000", fontFamily: theme.font, WebkitFontSmoothing: "antialiased" }}>
      <AbsoluteFill style={{ filter: `blur(${28 * inn * out}px) brightness(${1 - 0.65 * inn * out})`, transform: `scale(${1 + 0.04 * inn * out})` }}>
        {backdrop}
      </AbsoluteFill>
      <AbsoluteFill style={{ alignItems: "center", justifyContent: "center", opacity: out }}>
        <div
          style={{
            width: 1120,
            padding: "56px 72px",
            borderRadius: 32,
            background: theme.surface,
            border: `1px solid ${theme.surfaceBorder}`,
            boxShadow: theme.shadow,
            transform: `translateY(${(1 - p) * 28}px) scale(${0.95 + 0.05 * p})`,
            opacity: Math.min(1, p * 1.6),
            display: "flex",
            flexDirection: "column",
            gap: 16,
          }}
        >
          <div style={{ fontSize: 24, fontWeight: 700, letterSpacing: "0.22em", textTransform: "uppercase", color: theme.accent }}>
            Chapter {String(number).padStart(2, "0")}
          </div>
          <div style={{ fontSize: Math.min(88, Math.floor(960 / Math.max(1, 0.56 * title.length))), fontWeight: 800, letterSpacing: "-0.035em", lineHeight: 1.05, color: theme.text }}>
            {title}
          </div>
          {sub ? <div style={{ fontSize: 30, fontWeight: 500, color: theme.muted }}>{sub}</div> : null}
          <div style={{ height: 4, borderRadius: 2, background: "rgba(255,255,255,0.12)", marginTop: 12, overflow: "hidden" }}>
            <div style={{ height: "100%", width: `${progress * 100}%`, background: theme.accentGrad }} />
          </div>
        </div>
      </AbsoluteFill>
    </AbsoluteFill>
  );
};

export const ChapterCardB: React.FC<{
  number: number;
  title: string;
  sub?: string;
  durationInFrames: number;
}> = ({ number, title, sub, durationInFrames }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const p = springAt(frame, fps, 2, SPRING_POP);
  const bar = springAt(frame, fps, 5, SPRING_MORPH);
  const out = exitProgress(frame, durationInFrames, 7);

  return (
    <AbsoluteFill style={{ background: CANVAS_BG, fontFamily: theme.font, WebkitFontSmoothing: "antialiased", overflow: "hidden" }}>
      <AbsoluteFill style={{ justifyContent: "center", paddingLeft: 160, paddingRight: 160, opacity: out }}>
        <div style={{ fontSize: 28, fontWeight: 700, letterSpacing: "0.24em", textTransform: "uppercase", color: theme.accent, transform: `translateX(${(1 - p) * -40}px)`, opacity: p }}>
          Chapter {String(number).padStart(2, "0")}
        </div>
        <div style={{ height: 6, width: 140, borderRadius: 3, background: theme.accentGrad, margin: "24px 0 28px", transform: `scaleX(${bar})`, transformOrigin: "left" }} />
        <div style={{ fontSize: title.length > 18 ? 96 : 124, fontWeight: 800, letterSpacing: "-0.04em", lineHeight: 1.02, color: theme.text, maxWidth: 1400, transform: `translateY(${(1 - p) * 40}px)`, opacity: Math.min(1, p * 1.5) }}>
          {title}
        </div>
        {sub ? (
          <div style={{ fontSize: 34, fontWeight: 500, color: theme.muted, marginTop: 22, maxWidth: 1100, opacity: p }}>
            {sub}
          </div>
        ) : null}
      </AbsoluteFill>
    </AbsoluteFill>
  );
};

/* ------------------------------------------------------------------ ChapterReel: preview all chapter cards back-to-back */

export type ChapterReelProps = {
  project: string;
  motionFile?: string;
  seconds?: number;
  chapters?: Chapter[];
  chapterStyle?: "A" | "B";
  chapterSfx?: string;
  sfxVolume?: number;
  sfxLib?: SfxLib;
};

export const calculateChapterReelMetadata: CalculateMetadataFunction<ChapterReelProps> = async ({ props }) => {
  const res = await fetch(staticFile(`${props.project}/out/${props.motionFile ?? "motion.json"}`));
  const plan = res.ok ? await res.json() : {};
  const seconds = plan.chapterSeconds ?? 2.2;
  const chapters: Chapter[] = plan.chapters ?? [{ at: 0, number: 1, title: "Sample Chapter", sub: "Preview subtitle" }];
  let sfxLib: SfxLib = {};
  const libRes = await fetch(staticFile("_assets/sfx/library.json"));
  if (libRes.ok) sfxLib = await libRes.json();
  return {
    durationInFrames: Math.max(1, Math.round(seconds * 25) * chapters.length),
    props: {
      ...props,
      seconds,
      chapters,
      chapterStyle: props.chapterStyle ?? plan.chapterStyle ?? "B",
      chapterSfx: plan.chapterSfx ?? "whoosh_transition",
      sfxVolume: plan.sfxVolume ?? 0.0155,
      sfxLib,
    },
  };
};

export const ChapterReel: React.FC<ChapterReelProps> = ({
  chapters = [],
  seconds = 2.2,
  chapterStyle = "B",
  chapterSfx = "whoosh_transition",
  sfxVolume = 0.0155,
  sfxLib = {},
}) => {
  const { fps } = useVideoConfig();
  const len = Math.round(seconds * fps);
  const hasSfx = Boolean(sfxLib[chapterSfx]);
  return (
    <AbsoluteFill style={{ background: "#000" }}>
      <Series>
        {chapters.map((c) => (
          <Series.Sequence key={c.number} durationInFrames={len}>
            {chapterStyle === "A" ? (
              <ChapterCardA number={c.number} title={c.title} sub={c.sub} durationInFrames={len} backdrop={<AbsoluteFill style={{ background: CANVAS_BG }} />} />
            ) : (
              <ChapterCardB number={c.number} title={c.title} sub={c.sub} durationInFrames={len} />
            )}
            {hasSfx ? (
              <Sequence from={0} layout="none">
                <Audio src={sfxUrl(chapterSfx)} volume={sfxVolume * 0.9} startFrom={Math.round(0.3 * fps)} />
              </Sequence>
            ) : null}
          </Series.Sequence>
        ))}
      </Series>
    </AbsoluteFill>
  );
};
