import React from "react";
import { AbsoluteFill, CalculateMetadataFunction, Sequence, Series, useVideoConfig } from "remotion";
import { calculateMainMetadata, Main, MainProps } from "./Main";
import { theme } from "./motion/theme";

/**
 * Preview reel (`MotionReel`): renders every motion graphic in context (0.8 s before -> 0.6 s after),
 * labelled by item ID — ideal for reviewing custom animations during `setup-editor` and the `motion` skill.
 */
export type ReelProps = MainProps & { clips?: { id: string; note?: string; start: number; end: number }[]; only?: string[] };

export const calculateReelMetadata: CalculateMetadataFunction<ReelProps> = async (args) => {
  const base = await calculateMainMetadata(args as never);
  const props = base.props as ReelProps;
  const fps = base.fps as number;
  const items = (props.plan?.items ?? []).filter((it) => !args.props.only || args.props.only.includes(it.id));
  const clips = items.map((it) => ({
    id: it.id,
    note: it.note,
    start: Math.max(0, (it.from as number) - 0.8),
    end: (it.to as number) + 0.6,
  }));
  const total = clips.reduce((s, c) => s + Math.max(1, Math.round((c.end - c.start) * fps)), 0);
  return { ...base, durationInFrames: Math.max(1, total), props: { ...props, clips } };
};

export const MotionReel: React.FC<ReelProps> = (props) => {
  const { fps } = useVideoConfig();
  const clips = props.clips ?? [];
  return (
    <AbsoluteFill style={{ background: "#000" }}>
      <Series>
        {clips.map((c) => {
          const len = Math.max(1, Math.round((c.end - c.start) * fps));
          return (
            <Series.Sequence key={c.id} durationInFrames={len}>
              <Sequence from={-Math.round(c.start * fps)}>
                <Main {...props} />
              </Sequence>
              <div style={{ position: "absolute", top: 28, left: 28, padding: "10px 20px", borderRadius: 14, background: "rgba(0,0,0,0.72)", color: "#fff", fontFamily: theme.font, fontSize: 28, fontWeight: 800 }}>
                {c.id}
                {c.note ? <span style={{ fontWeight: 600, opacity: 0.72, marginLeft: 14, fontSize: 22 }}>{c.note}</span> : null}
              </div>
            </Series.Sequence>
          );
        })}
      </Series>
    </AbsoluteFill>
  );
};
