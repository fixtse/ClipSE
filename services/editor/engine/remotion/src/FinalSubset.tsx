import React from "react";
import { CalculateMetadataFunction, Sequence, staticFile, useCurrentFrame } from "remotion";
import { calculateFinalMetadata, Final, FinalProps } from "./Final";

/**
 * Renders only the non-plain frames of `Final` back-to-back for `pipeline/tools/hybrid_render.py`.
 */
export type FinalSubsetProps = FinalProps & {
  frames?: number[];
  /** "overlay": only the frames whose graphics the renderer lays over the camera itself (drawn without the camera,
   * on a transparent background); "full": the other non-plain frames. Unset: all of them. */
  subset?: "full" | "overlay";
};

export const calculateFinalSubsetMetadata: CalculateMetadataFunction<FinalSubsetProps> = async (args) => {
  const base = await calculateFinalMetadata(args as never);
  const res = await fetch(staticFile(`${args.props.project}/out/hybrid/plan.json`));
  const plan = res.ok ? await res.json() : { remotion_frames: [], overlay: [] };
  const all: number[] = plan.remotion_frames;
  const over = new Set<number>((plan.overlay ?? []).map((o: number[]) => o[0]));
  const subset = args.props.subset;
  const frames = subset ? all.filter((_, k) => (subset === "overlay") === over.has(k)) : all;
  return {
    ...base,
    // Remotion clamps every frame number to the composition's length, frozen ones included: a composition as short as
    // its subset would draw the end screen's frozen last frame from the start of the video. The renderer asks for the
    // subset's frames with --frames.
    durationInFrames: Math.max(1, frames.length, base.durationInFrames ?? 1),
    props: { ...(base.props as FinalProps), frames, ...(subset === "overlay" ? { resolveLayer: "graphics" as const } : {}) },
  };
};

export const FinalSubset: React.FC<FinalSubsetProps> = (props) => {
  const f = useCurrentFrame();
  const target = props.frames?.[f] ?? f;
  return (
    <Sequence from={f - target} layout="none">
      <Final {...props} silent />
    </Sequence>
  );
};
