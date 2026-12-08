import React from "react";
import { AbsoluteFill, Easing, Img, interpolate, staticFile, useCurrentFrame, useVideoConfig } from "remotion";
import { ACCENT_RGB, CHANNEL_LOGO } from "./theme";

const CLAMP = { extrapolateLeft: "clamp", extrapolateRight: "clamp" } as const;

/** Faint channel marks drifting in the background (x, y in % of the frame, size px, drift phase). */
const MARKS: [number, number, number, number][] = [
  [31, 41, 64, 0.0],
  [83, 52, 70, 1.7],
  [69, 94, 64, 3.1],
  [12, 78, 56, 4.4],
  [50, 8, 52, 2.3],
  [94, 18, 48, 5.2],
];

/**
 * The channel backdrop: navy gradient, a slowly drifting accent dot grid and faint floating channel marks.
 * `glow` (0..1) fades the accent glow, dots and marks in; the end screen ramps it, other layouts keep it at 1.
 */
export const BrandBackdrop: React.FC<{ glow?: number }> = ({ glow = 1 }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const t = frame / fps;
  const drift = t * 6;
  return (
    <AbsoluteFill style={{ background: "#0B1020", overflow: "hidden" }}>
      <AbsoluteFill
        style={{
          background: `radial-gradient(1100px 700px at 50% 60%, rgba(${ACCENT_RGB}, ${0.1 * glow}) 0%, rgba(0,0,0,0) 70%), linear-gradient(160deg, #26324A 0%, #1A2236 45%, #121827 100%)`,
        }}
      />
      {/* A slow-moving dot grid, like the channel's own end screens. */}
      <AbsoluteFill
        style={{
          backgroundImage: `radial-gradient(circle, rgba(${ACCENT_RGB}, 0.9) 3px, transparent 3.6px)`,
          backgroundSize: "120px 120px",
          backgroundPosition: `${60 + drift}px ${60 + drift * 0.5}px`,
          opacity: 0.55 * glow,
        }}
      />
      {CHANNEL_LOGO
        ? MARKS.map(([x, y, size, phase], i) => (
            <Img
              key={i}
              src={staticFile(CHANNEL_LOGO)}
              style={{
                position: "absolute",
                left: `${x}%`,
                top: `${y}%`,
                width: size,
                height: size,
                borderRadius: "50%",
                filter: "grayscale(1) brightness(1.6)",
                opacity: 0.12 * glow,
                transform: `translate(-50%, -50%) translateY(${Math.sin(t * 0.6 + phase) * 14}px) rotate(${Math.sin(t * 0.3 + phase) * 8}deg)`,
              }}
            />
          ))
        : null}
    </AbsoluteFill>
  );
};

/**
 * The last seconds of a video (`plan.endScreenSeconds`): a calm, on-brand backdrop that leaves room for YouTube's
 * end-screen elements (two videos on the sides and the subscribe button in the middle, added in YouTube Studio).
 * The last frame of the video eases into it: it pushes in, blurs and fades while the backdrop appears.
 */
export const EndScreen: React.FC<{ backdrop?: React.ReactNode }> = ({ backdrop }) => {
  const frame = useCurrentFrame();
  const { fps, durationInFrames } = useVideoConfig();
  const t = frame / fps;
  const total = durationInFrames / fps;
  const out = interpolate(t, [0, 0.9], [0, 1], { ...CLAMP, easing: Easing.inOut(Easing.cubic) });
  const glow = interpolate(t, [0.3, 1.6], [0, 1], CLAMP);
  return (
    <AbsoluteFill style={{ background: "#0B1020", overflow: "hidden" }}>
      <BrandBackdrop glow={glow} />
      {backdrop ? (
        <AbsoluteFill
          style={{
            opacity: 1 - out,
            filter: `blur(${24 * out}px)`,
            transform: `scale(${1 + 0.08 * out})`,
          }}
        >
          {backdrop}
        </AbsoluteFill>
      ) : null}
      {/* Soft fade to black in the very last frames so the video does not end on a hard cut. */}
      <AbsoluteFill style={{ background: "#000", opacity: interpolate(t, [total - 0.4, total], [0, 1], CLAMP) }} />
    </AbsoluteFill>
  );
};
