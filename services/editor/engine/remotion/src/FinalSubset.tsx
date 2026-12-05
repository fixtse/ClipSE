import React from "react";
import { CalculateMetadataFunction, Sequence, staticFile, useCurrentFrame } from "remotion";
import { calculateFinalMetadata, Final, FinalProps } from "./Final";

/**
 * Renders only the non-plain frames of `Final` back-to-back for `pipeline/tools/hybrid_render.py`.
 */
export type FinalSubsetProps = FinalProps & { frames?: number[] };

export const calculateFinalSubsetMetadata: CalculateMetadataFunction<FinalSubsetProps> = async (args) => {
  const base = await calculateFinalMetadata(args as never);
  const res = await fetch(staticFile(`${args.props.project}/out/hybrid/plan.json`));
  const frames: number[] = res.ok ? (await res.json()).remotion_frames : [];
  return { ...base, durationInFrames: Math.max(1, frames.length), props: { ...(base.props as FinalProps), frames } };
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
