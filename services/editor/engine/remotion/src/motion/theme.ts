import { loadFont as loadInter } from "@remotion/google-fonts/Inter";
import { loadFont as loadJakarta } from "@remotion/google-fonts/PlusJakartaSans";
import { loadFont as loadGrotesk } from "@remotion/google-fonts/SpaceGrotesk";
import { loadFont as loadOutfit } from "@remotion/google-fonts/Outfit";
import { getInputProps, spring, SpringConfig } from "remotion";

/**
 * CUSTOMIZE (`setup-editor`):
 * Neutral starter design tokens. During `setup-editor`, replace fonts, colors, canvas background,
 * surfaces, borders, and spring physics here to match the user's chosen visual direction.
 */
const inputs = (() => {
  try {
    return getInputProps() as { accent?: string; accent2?: string };
  } catch {
    return {} as { accent?: string; accent2?: string };
  }
})();

/** Render-time theme from the editor service (`REMOTION_ACCENT`, `REMOTION_ACCENT2`, `REMOTION_FONT`). */
const env = (key: string): string | undefined => {
  try {
    const value = process.env[key];
    return value ? value : undefined;
  } catch {
    return undefined;
  }
};
const hexColor = (value: string | undefined) => (value && /^#[0-9a-fA-F]{6}$/.test(value) ? value : undefined);

const envAccent = hexColor(env("REMOTION_ACCENT"));
export const ACCENT = inputs.accent ?? envAccent ?? "#3B82F6";
export const ACCENT2 = inputs.accent2 ?? hexColor(env("REMOTION_ACCENT2")) ?? (inputs.accent ?? envAccent ?? "#60A5FA");
export const ACCENT_GRAD = `linear-gradient(90deg, ${ACCENT}, ${ACCENT2})`;

const hx = ACCENT.replace("#", "").padEnd(6, "0");
export const ACCENT_RGB = `${parseInt(hx.slice(0, 2), 16)},${parseInt(hx.slice(2, 4), 16)},${parseInt(hx.slice(4, 6), 16)}`;

const FONTS = {
  inter: () => loadInter("normal", { weights: ["500", "600", "700", "800", "900"], subsets: ["latin"] }),
  "plus-jakarta-sans": () => loadJakarta("normal", { weights: ["500", "600", "700", "800"], subsets: ["latin"] }),
  "space-grotesk": () => loadGrotesk("normal", { weights: ["500", "600", "700"], subsets: ["latin"] }),
  outfit: () => loadOutfit("normal", { weights: ["500", "600", "700", "800", "900"], subsets: ["latin"] }),
} as const;
const fontKey = env("REMOTION_FONT") ?? "inter";

export const { fontFamily } = (FONTS[fontKey as keyof typeof FONTS] ?? FONTS.inter)();

/** Backdrop used behind framed window layouts (`layout.window`) and full-frame scenes (`Stage`). */
export const CANVAS_BG = "radial-gradient(1200px 800px at 50% 25%, #18181B 0%, #09090B 75%)";

/** Optional accent border gradient when `layout.cardEdge` is enabled. */
export const EDGE_GRADIENT = `linear-gradient(135deg, ${ACCENT} 0%, ${ACCENT2} 100%)`;

export const theme = {
  font: fontFamily,
  mono: "ui-monospace, SFMono-Regular, Menlo, monospace",
  bg: "#09090B",
  surface: "rgba(24, 24, 27, 0.88)",
  surfaceBorder: "rgba(255, 255, 255, 0.12)",
  text: "#FAFAFA",
  white: "#FFFFFF",
  ink: "#09090B",
  muted: "rgba(250, 250, 250, 0.72)",
  faint: "rgba(250, 250, 250, 0.45)",
  accent: ACCENT,
  accent2: ACCENT2,
  accentGrad: ACCENT_GRAD,
  positive: "#22C55E",
  warning: "#F59E0B",
  danger: "#EF4444",
  shadow: "0 24px 60px rgba(0, 0, 0, 0.45)",
  textShadow: "0 2px 12px rgba(0, 0, 0, 0.40)",
};

export const SPRING_IN: Partial<SpringConfig> = { damping: 16, stiffness: 170, mass: 0.75 };
export const SPRING_POP: Partial<SpringConfig> = { damping: 13, stiffness: 210, mass: 0.7 };
export const SPRING_SOFT: Partial<SpringConfig> = { damping: 22, stiffness: 120, mass: 1 };
export const SPRING_MORPH: Partial<SpringConfig> = { damping: 18, stiffness: 140, mass: 0.85 };

export const springAt = (
  frame: number,
  fps: number,
  startFrame: number,
  config = SPRING_IN,
  durationInFrames?: number,
) => spring({ frame: frame - startFrame, fps, config, durationInFrames });

export const enterStyle = (frame: number, fps: number, startFrame: number, dist = 32, config = SPRING_IN) => {
  const p = springAt(frame, fps, startFrame, config);
  return {
    opacity: Math.min(1, p * 1.4),
    transform: `translateY(${(1 - p) * dist}px) scale(${0.95 + 0.05 * p})`,
  } as const;
};

export const exitProgress = (frame: number, endFrame: number, len = 8) =>
  Math.max(0, Math.min(1, (endFrame - frame) / len));
