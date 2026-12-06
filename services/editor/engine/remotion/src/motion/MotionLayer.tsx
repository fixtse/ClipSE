import React from "react";
import {
  AbsoluteFill,
  Audio,
  Sequence,
  spring,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";
import { BARE_OVERLAYS, GRAPHICS } from "./graphics";
import { SPRING_SOFT, theme } from "./theme";
import { isScene, MotionItem, MotionPlan, sfxUrl } from "./types";

/** `projects/_assets/sfx/library.json` (`pipeline/tools/assets.py sfx`): duration, peak_at, and trim_db per sound. */
export type SfxLib = Record<
  string,
  { duration: number; peak_at: number; trim_db?: number }
>;

export const SideShade: React.FC<{ side?: string; amount: number }> = ({
  side = "left",
  amount,
}) => {
  if (side === "center") {
    return (
      <AbsoluteFill
        style={{
          background: `linear-gradient(to top, rgba(5,7,12,${0.68 * amount}) 0%, rgba(5,7,12,0) 45%)`,
        }}
      />
    );
  }
  const dir = side === "right" ? "to left" : "to right";
  return (
    <AbsoluteFill
      style={{
        background: `linear-gradient(${dir}, rgba(5,7,12,${0.76 * amount}) 0%, rgba(5,7,12,${0.42 * amount}) 38%, rgba(5,7,12,0) 62%)`,
      }}
    />
  );
};

const Missing: React.FC<{ item: MotionItem }> = ({ item }) => (
  <AbsoluteFill style={{ justifyContent: "center", alignItems: "center" }}>
    <div
      style={{
        padding: "18px 30px",
        borderRadius: 16,
        background: "rgba(200,30,30,0.85)",
        color: "#fff",
        fontFamily: theme.font,
        fontSize: 34,
        fontWeight: 800,
      }}
    >
      Graphic type &ldquo;{item.type}&rdquo; is not registered in
      remotion/src/motion/graphics/index.ts
    </div>
  </AbsoluteFill>
);

export const presence = (
  frame: number,
  fps: number,
  from: number,
  to: number,
) => {
  const a = spring({
    frame: frame - Math.round(from * fps),
    fps,
    config: SPRING_SOFT,
  });
  const b = spring({
    frame: frame - Math.round(to * fps),
    fps,
    config: SPRING_SOFT,
  });
  return Math.max(0, Math.min(1, a - b));
};

export const scenePresence = (
  frame: number,
  fps: number,
  items: MotionItem[],
) =>
  Math.max(
    0,
    ...items
      .filter(isScene)
      .map((it) => presence(frame, fps, it.from as number, it.to as number)),
  );

/**
 * Side graphics that follow closely on the same side (`gap < CHAIN_GAP`) form one chain:
 * the camera reframe holds steady across the chain instead of zooming in/out/in, and each item
 * receives `_prev` / `_next` so consecutive cards can cross-fade or morph cleanly.
 */
export const CHAIN_GAP = 1.6;
const isSide = (it: MotionItem) => Boolean(it.side) && !isScene(it);
export type SideChain = {
  from: number;
  to: number;
  side: string;
  items: MotionItem[];
};

export const sideChains = (items: MotionItem[]): SideChain[] => {
  const sorted = items
    .filter(isSide)
    .slice()
    .sort((a, b) => (a.from as number) - (b.from as number));
  const out: SideChain[] = [];
  for (const it of sorted) {
    const last = out[out.length - 1];
    if (
      last &&
      last.side === it.side &&
      (it.from as number) - last.to < CHAIN_GAP
    ) {
      last.items.push(it);
      last.to = Math.max(last.to, it.to as number);
    } else {
      out.push({
        from: it.from as number,
        to: it.to as number,
        side: it.side as string,
        items: [it],
      });
    }
  }
  return out;
};

export const reframe = (frame: number, fps: number, items: MotionItem[]) => {
  let dx = 0;
  let sc = 0;
  for (const ch of sideChains(items)) {
    const p = presence(frame, fps, ch.from, ch.to);
    if (p <= 0) continue;
    const dir = ch.side === "left" ? 1 : ch.side === "right" ? -1 : 0;
    // A side graphic covers the far ~38% of the frame: move the face 16% toward the other edge so the text has
    // room. Zoom 1.32 is the least that still fills the frame after that shift (shift <= (zoom-1)/2); the zoom is
    // anchored low (see Main.tsx) so it grows upward and keeps the chin.
    dx += dir * 0.16 * p;
    sc += (dir === 0 ? 0.06 : 0.32) * p;
  }
  return { dx, scale: 1 + sc };
};

export const MotionLayer: React.FC<{
  plan: MotionPlan;
  sfxLib: SfxLib;
  visibleOnly?: (it: MotionItem) => boolean;
}> = ({ plan, visibleOnly }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const t = frame / fps;
  const chains = sideChains(plan.items);
  const neighbors = new Map<
    string,
    { _prev?: MotionItem; _next?: MotionItem }
  >();
  for (const ch of chains) {
    ch.items.forEach((it, i) =>
      neighbors.set(it.id, { _prev: ch.items[i - 1], _next: ch.items[i + 1] }),
    );
  }
  const until = (it: MotionItem) => {
    const nxt = neighbors.get(it.id)?._next;
    return Math.max(
      (it.to as number) + 0.5,
      nxt ? (nxt.from as number) + 0.7 : 0,
    );
  };
  const active = plan.items.filter(
    (it) =>
      t >= (it.from as number) - 0.1 &&
      t <= until(it) &&
      (!visibleOnly || visibleOnly(it)),
  );

  return (
    <AbsoluteFill>
      {chains
        .filter(
          (ch) =>
            t >= ch.from - 0.1 &&
            t <= ch.to + 1 &&
            (!visibleOnly || ch.items.some(visibleOnly)),
        )
        .map((ch, i) => (
          <SideShade
            key={`shade-${i}`}
            side={ch.side}
            amount={presence(frame, fps, ch.from, ch.to)}
          />
        ))}
      {active.map((it) => {
        const Component = GRAPHICS[it.type] ?? Missing;
        const p = presence(frame, fps, it.from as number, it.to as number);
        return (
          <AbsoluteFill key={it.id}>
            {!it.side && !isScene(it) && !BARE_OVERLAYS.has(it.type) ? (
              <SideShade amount={p} />
            ) : null}
            <Component item={{ ...it, ...neighbors.get(it.id) }} />
          </AbsoluteFill>
        );
      })}
    </AbsoluteFill>
  );
};

/** Plays every sound effect in `plan` that exists in `sfxLib`, aligning `peak_at` on the cue when `hit=true`. */
export const SfxTrack: React.FC<{
  plan: MotionPlan;
  sfxLib: SfxLib;
  offsetFrames?: (f: number) => number;
}> = ({ plan, sfxLib, offsetFrames }) => {
  const { fps } = useVideoConfig();
  const base = plan.sfxVolume ?? 0.0155;
  // Graphics' own sounds plus plan-level ones (b-roll transitions).
  const events = [
    ...plan.items.flatMap((it) => it.sfx ?? []),
    ...(plan.sfx ?? []),
  ];
  return (
    <>
      {events.map((s, i) => {
        const lib = sfxLib[s.name];
        if (!lib) return null;
        const start = (s.at as number) - (s.hit ? lib.peak_at : 0);
        let from = Math.round(start * fps);
        if (offsetFrames) from = offsetFrames(from);
        return (
          <Sequence
            key={i}
            from={from}
            durationInFrames={Math.ceil(lib.duration * fps) + 2}
            layout="none"
          >
            <Audio
              src={sfxUrl(s.name)}
              volume={
                base * (s.vol ?? 1) * Math.pow(10, (lib.trim_db ?? 0) / 20)
              }
            />
          </Sequence>
        );
      })}
    </>
  );
};
