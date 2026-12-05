import React from "react";
import { Img, staticFile } from "remotion";
import {
  ACCENT,
  CHANNEL_LOGO,
  CHANNEL_NAME,
  GLOW_FROM,
  GLOW_GRADIENT,
} from "../theme";

/**
 * Shared look of the card graphics (pop-up lists, the board, the tally, the pinned question and the subscribe button),
 * in the creator's brand (fixtse.com): dark slate glass cards with white text and a blurred fuchsia -> orange glow
 * behind them, tones taken from the theme's accents (`ACCENT` = primary orange, `GLOW_FROM` = fuchsia).
 */
export const INK = "#F8FAFC";
export const INK_MUTED = "#94A3B8";
export const RULE = "rgba(255, 255, 255, 0.08)";
export const CARD_BG =
  "linear-gradient(180deg, rgba(30, 41, 59, 0.94) 0%, rgba(15, 23, 42, 0.96) 100%)";
export const CARD_BORDER = "1px solid rgba(255, 255, 255, 0.09)";
export const CARD_SHADOW = "0 24px 60px rgba(2, 6, 23, 0.55)";
/**
 * Backdrop of the full-frame board: fixtse.com's `site-textured-background` (slate, 45deg hairlines, a faint grid and
 * orange / sky light from the top corners), scaled for a 1920x1080 frame.
 */
export const BOARD_BG = [
  "linear-gradient(125deg, rgba(249, 115, 22, 0.16), transparent 38%)",
  "linear-gradient(245deg, rgba(14, 165, 233, 0.16), transparent 42%)",
  "linear-gradient(90deg, rgba(255, 255, 255, 0.045) 1px, transparent 1px) 0 0 / 84px 84px",
  "linear-gradient(0deg, rgba(255, 255, 255, 0.04) 1px, transparent 1px) 0 0 / 84px 84px",
  "repeating-linear-gradient(45deg, rgba(255, 255, 255, 0.035) 0, rgba(255, 255, 255, 0.035) 1.5px, transparent 1.5px, transparent 27px)",
  "linear-gradient(135deg, #1E293B 0%, #0F172A 100%)",
].join(", ");

export type Tone = "positive" | "concern" | "negative" | "accent" | "neutral";
export const TONES: Record<Tone, string> = {
  positive: ACCENT,
  concern: GLOW_FROM,
  negative: "#DC2626",
  accent: ACCENT,
  neutral: "#64748B",
};
export const toneOf = (value: unknown, fallback: Tone = "accent"): string =>
  TONES[
    (typeof value === "string" && value in TONES ? value : fallback) as Tone
  ];

/** A brand card: slate glass with the fuchsia -> orange glow bleeding out around it (`glow` 0-1). */
export const BrandCard: React.FC<{
  radius: number;
  glow?: number;
  style?: React.CSSProperties;
  children: React.ReactNode;
}> = ({ radius, glow = 1, style, children }) => (
  <div style={{ position: "relative", ...style }}>
    <div
      style={{
        position: "absolute",
        inset: -6,
        borderRadius: radius + 6,
        background: GLOW_GRADIENT,
        filter: "blur(22px)",
        opacity: 0.38 * glow,
      }}
    />
    <div
      style={{
        position: "absolute",
        inset: -1.5,
        borderRadius: radius + 1.5,
        background: GLOW_GRADIENT,
        opacity: 0.45 * glow,
      }}
    />
    <div
      style={{
        position: "relative",
        borderRadius: radius,
        background: CARD_BG,
        border: CARD_BORDER,
        boxShadow: CARD_SHADOW,
        overflow: "hidden",
      }}
    >
      {children}
    </div>
  </div>
);

export type Icon = "check" | "question" | "cross" | "number" | "dot";

/** Round icon badge: a check, a question mark, a cross, the item's number or a dot. */
export const Badge: React.FC<{
  icon: Icon;
  color: string;
  n: number;
  size?: number;
  scale?: number;
}> = ({ icon, color, n, size = 44, scale = 1 }) => {
  const glyph =
    icon === "check" ? (
      <svg
        width={size * 0.5}
        height={size * 0.5}
        viewBox="0 0 24 24"
        fill="none"
        stroke="#fff"
        strokeWidth={3.4}
        strokeLinecap="round"
        strokeLinejoin="round"
      >
        <path d="M5 12.5l4.5 4.5L19 7.5" />
      </svg>
    ) : icon === "cross" ? (
      <svg
        width={size * 0.42}
        height={size * 0.42}
        viewBox="0 0 24 24"
        fill="none"
        stroke="#fff"
        strokeWidth={3.6}
        strokeLinecap="round"
      >
        <path d="M6 6l12 12M18 6L6 18" />
      </svg>
    ) : icon === "dot" ? (
      <span
        style={{
          width: size * 0.3,
          height: size * 0.3,
          borderRadius: "50%",
          background: "#fff",
        }}
      />
    ) : (
      <span
        style={{
          color: "#fff",
          fontSize: size * 0.5,
          fontWeight: 900,
          lineHeight: 1,
        }}
      >
        {icon === "question" ? "?" : n}
      </span>
    );
  return (
    <span
      style={{
        flex: "0 0 auto",
        width: size,
        height: size,
        borderRadius: "50%",
        background: color,
        display: "inline-flex",
        alignItems: "center",
        justifyContent: "center",
        transform: `scale(${scale})`,
        boxShadow: `0 4px 12px ${color}55`,
      }}
    >
      {glyph}
    </span>
  );
};

/** The channel's logo (or its initial on an accent disc when no logo is set). */
export const ChannelLogo: React.FC<{ size: number; name?: string }> = ({
  size,
  name,
}) =>
  CHANNEL_LOGO ? (
    <Img
      src={staticFile(CHANNEL_LOGO)}
      style={{
        width: size,
        height: size,
        borderRadius: "50%",
        objectFit: "cover",
        flex: "0 0 auto",
        boxShadow: `0 0 0 3px ${ACCENT}, 0 4px 14px rgba(0,0,0,0.35)`,
      }}
    />
  ) : (
    <span
      style={{
        width: size,
        height: size,
        borderRadius: "50%",
        flex: "0 0 auto",
        background: GLOW_GRADIENT,
        color: "#fff",
        fontWeight: 900,
        fontSize: size * 0.45,
        display: "inline-flex",
        alignItems: "center",
        justifyContent: "center",
      }}
    >
      {(name || CHANNEL_NAME || "?").slice(0, 1).toUpperCase()}
    </span>
  );

export const channelName = (item: Record<string, unknown>) =>
  String(item.channel ?? "") || CHANNEL_NAME;
