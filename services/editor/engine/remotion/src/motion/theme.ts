import { loadFont as loadInter } from "@remotion/google-fonts/Inter";
import { loadFont as loadJakarta } from "@remotion/google-fonts/PlusJakartaSans";
import { loadFont as loadGrotesk } from "@remotion/google-fonts/SpaceGrotesk";
import { loadFont as loadOutfit } from "@remotion/google-fonts/Outfit";
import {
  continueRender,
  delayRender,
  getInputProps,
  spring,
  SpringConfig,
} from "remotion";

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

/**
 * Render-time theme from the editor service (`REMOTION_ACCENT`, `REMOTION_ACCENT2`, `REMOTION_FONT`). The live preview
 * (`src/player`) runs in a browser without `process.env` and sets `globalThis.__REMOTION_ENV__` before loading instead.
 */
const env = (key: string): string | undefined => {
  const live = (
    globalThis as { __REMOTION_ENV__?: Record<string, string | undefined> }
  ).__REMOTION_ENV__?.[key];
  if (live) return live;
  try {
    const value = process.env[key];
    return value ? value : undefined;
  } catch {
    return undefined;
  }
};
const hexColor = (value: string | undefined) =>
  value && /^#[0-9a-fA-F]{6}$/.test(value) ? value : undefined;

const envAccent = hexColor(env("REMOTION_ACCENT"));
export const ACCENT = inputs.accent ?? envAccent ?? "#3B82F6";
export const ACCENT2 =
  inputs.accent2 ??
  hexColor(env("REMOTION_ACCENT2")) ??
  inputs.accent ??
  envAccent ??
  "#60A5FA";
export const ACCENT_GRAD = `linear-gradient(90deg, ${ACCENT}, ${ACCENT2})`;

const hx = ACCENT.replace("#", "").padEnd(6, "0");
export const ACCENT_RGB = `${parseInt(hx.slice(0, 2), 16)},${parseInt(hx.slice(2, 4), 16)},${parseInt(hx.slice(4, 6), 16)}`;

const FONTS = {
  inter: () =>
    loadInter("normal", {
      weights: ["500", "600", "700", "800", "900"],
      subsets: ["latin"],
    }),
  "plus-jakarta-sans": () =>
    loadJakarta("normal", {
      weights: ["500", "600", "700", "800"],
      subsets: ["latin"],
    }),
  "space-grotesk": () =>
    loadGrotesk("normal", {
      weights: ["500", "600", "700"],
      subsets: ["latin"],
    }),
  outfit: () =>
    loadOutfit("normal", {
      weights: ["500", "600", "700", "800", "900"],
      subsets: ["latin"],
    }),
} as const;
const WEIGHTS = ["400", "500", "600", "700", "800", "900"];

/**
 * Any other Google Fonts family (picked in the editor's font manager, e.g. "Bebas Neue"). Each weight is requested on
 * its own because Google rejects a whole request when one weight is missing; whatever loads is used, and the render
 * never fails on a font: Inter stays in the stack as the fallback.
 */
const loadGoogleFamily = (family: string): void => {
  if (typeof document === "undefined") return;
  const handle = delayRender(`Loading Google font ${family}`, {
    timeoutInMilliseconds: 60000,
  });
  const base = `https://fonts.googleapis.com/css2?family=${encodeURIComponent(family).replaceAll("%20", "+")}`;
  const css = (url: string) =>
    fetch(url)
      .then((r) => (r.ok ? r.text() : ""))
      .catch(() => "");
  void (async () => {
    try {
      let rules = (
        await Promise.all(
          WEIGHTS.map((w) => css(`${base}:wght@${w}&display=block`)),
        )
      ).join("\n");
      if (!rules.trim()) rules = await css(`${base}&display=block`);
      if (rules.trim()) {
        const style = document.createElement("style");
        style.textContent = rules;
        document.head.appendChild(style);
        await Promise.all(
          WEIGHTS.map((w) =>
            document.fonts.load(`${w} 48px "${family}"`).catch(() => []),
          ),
        );
      } else {
        console.warn(`Google font "${family}" not found; using Inter`);
      }
    } finally {
      continueRender(handle);
    }
  })();
};

const fontKey = env("REMOTION_FONT") ?? "inter";
const bundled = FONTS[fontKey as keyof typeof FONTS] as
  | (typeof FONTS)[keyof typeof FONTS]
  | undefined;
const custom = bundled
  ? undefined
  : fontKey.replace(/[^A-Za-z0-9 ]/g, "").trim();
if (custom) loadGoogleFamily(custom);

export const fontFamily = bundled
  ? bundled().fontFamily
  : custom
    ? `"${custom}", ${FONTS.inter().fontFamily}`
    : FONTS.inter().fontFamily;

/**
 * The creator's channel (`REMOTION_CHANNEL_NAME`, `REMOTION_CHANNEL_LOGO`: a `staticFile` path such as
 * `<edit>/media/channel-logo.png`), used by the subscribe and pinned-question graphics. Both optional.
 */
export const CHANNEL_NAME = env("REMOTION_CHANNEL_NAME") ?? "";
export const CHANNEL_LOGO = env("REMOTION_CHANNEL_LOGO") ?? "";

/** Backdrop used behind framed window layouts (`layout.window`) and full-frame scenes (`Stage`). */
export const CANVAS_BG =
  "radial-gradient(1200px 800px at 50% 25%, #18181B 0%, #09090B 75%)";

/** Optional accent border gradient when `layout.cardEdge` is enabled. */
export const EDGE_GRADIENT = `linear-gradient(135deg, ${ACCENT} 0%, ${ACCENT2} 100%)`;

/**
 * Glow around framed talking-head cards (b-roll inset/side): a soft haze from a cool colour on the top-left to the
 * accent on the bottom-right, like a neon box. The cool side is `accent2` when one is set, else violet.
 */
const explicitAccent2 = inputs.accent2 ?? hexColor(env("REMOTION_ACCENT2"));
export const GLOW_FROM =
  explicitAccent2 && explicitAccent2 !== ACCENT ? explicitAccent2 : "#A855F7";
export const GLOW_TO = ACCENT;
export const GLOW_GRADIENT = `linear-gradient(120deg, ${GLOW_FROM} 0%, ${GLOW_FROM} 25%, ${GLOW_TO} 75%, ${GLOW_TO} 100%)`;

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

export const SPRING_IN: Partial<SpringConfig> = {
  damping: 16,
  stiffness: 170,
  mass: 0.75,
};
export const SPRING_POP: Partial<SpringConfig> = {
  damping: 13,
  stiffness: 210,
  mass: 0.7,
};
export const SPRING_SOFT: Partial<SpringConfig> = {
  damping: 22,
  stiffness: 120,
  mass: 1,
};
export const SPRING_MORPH: Partial<SpringConfig> = {
  damping: 18,
  stiffness: 140,
  mass: 0.85,
};

export const springAt = (
  frame: number,
  fps: number,
  startFrame: number,
  config = SPRING_IN,
  durationInFrames?: number,
) => spring({ frame: frame - startFrame, fps, config, durationInFrames });

export const enterStyle = (
  frame: number,
  fps: number,
  startFrame: number,
  dist = 32,
  config = SPRING_IN,
) => {
  const p = springAt(frame, fps, startFrame, config);
  return {
    opacity: Math.min(1, p * 1.4),
    transform: `translateY(${(1 - p) * dist}px) scale(${0.95 + 0.05 * p})`,
  } as const;
};

export const exitProgress = (frame: number, endFrame: number, len = 8) =>
  Math.max(0, Math.min(1, (endFrame - frame) / len));
