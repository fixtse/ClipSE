import { staticFile } from "remotion";

/**
 * `projects/<name>/out/motion.json` — word-anchored motion plan.
 * Any `TimeRef` (`{ w: <src_word_index>, pad?: seconds, end?: boolean }`) resolves automatically
 * to seconds on the cut timeline so re-cuts never break graphic or SFX timing.
 */
export type TimeRef = number | { w: number; pad?: number; end?: boolean };

export type SfxRef = { name: string; at: TimeRef; vol?: number; hit?: boolean };

export type FocusBox = { x: number; y: number; w: number; h: number };

export type MotionItem = {
  id: string;
  /** Key in `remotion/src/motion/graphics/index.ts`. Prefix with `"scene-"` for full-frame scenes. */
  type: string;
  from: TimeRef;
  to: TimeRef;
  side?: "left" | "right" | "center";
  /** Switch layout to full-screen talking head for the duration of this graphic */
  fullscreen?: boolean;
  /** Keep the layout's face card visible on top of a full-frame scene */
  card?: boolean;
  /** Named beat timestamps inside the graphic, resolved to cut-timeline seconds */
  cues?: Record<string, TimeRef>;
  sfx?: SfxRef[];
  note?: string;
  /** Injected at runtime by `MotionLayer` when back-to-back side items form a chain */
  _prev?: MotionItem;
  _next?: MotionItem;
  [key: string]: unknown;
};

export const isScene = (it: { type: string; fullscreenScene?: boolean }) =>
  it.type.startsWith("scene-") || Boolean(it.fullscreenScene);

export type Chapter = {
  at: TimeRef;
  number: number;
  title: string;
  sub?: string;
  art?: string;
};

export type MotionPlan = {
  items: MotionItem[];
  chapters?: Chapter[];
  chapterSeconds?: number;
  /** Seconds of end screen appended after the last word (0 / absent: none). */
  endScreenSeconds?: number;
  chapterStyle?: "A" | "B" | "C";
  chapterSfx?: string;
  music?: { file: string; lufs: number; gainDb?: number; label?: string };
  sfxVolume?: number;
  /** Sounds not tied to a graphic (e.g. b-roll transitions), played like the items' `sfx`. */
  sfx?: SfxRef[];
};

export type CutWord = { w: string; start: number; end: number; src_i: number };

/** Resolve every `TimeRef` in `plan` to seconds on the cut timeline. */
export const resolvePlan = (plan: MotionPlan, words: CutWord[]): MotionPlan => {
  if (!words.length) return plan;
  const bySrc = new Map(words.map((w) => [w.src_i, w]));
  const nearest = (src: number) => {
    if (bySrc.has(src)) return bySrc.get(src)!;
    const after = words.find((w) => w.src_i > src);
    return after ?? words[words.length - 1];
  };
  const toSec = (r: TimeRef): number => {
    if (typeof r === "number") return r;
    const w = nearest(r.w);
    return (r.end ? w.end : w.start) + (r.pad ?? 0);
  };
  const walk = (v: unknown): unknown => {
    // Leave `{x, y, w, h}` bounding boxes intact (`"h"` distinguishes a box from a `{w, pad}` word anchor).
    if (
      v &&
      typeof v === "object" &&
      !Array.isArray(v) &&
      "w" in (v as object) &&
      typeof (v as { w: unknown }).w === "number" &&
      !("h" in (v as object))
    ) {
      return toSec(v as TimeRef);
    }
    if (Array.isArray(v)) return v.map((x) => walk(x));
    if (v && typeof v === "object") {
      const o: Record<string, unknown> = {};
      for (const [k, x] of Object.entries(v)) o[k] = walk(x);
      return o;
    }
    return v;
  };
  return walk(plan) as MotionPlan;
};

export const sfxUrl = (name: string) => staticFile(`_assets/sfx/${name}.wav`);
