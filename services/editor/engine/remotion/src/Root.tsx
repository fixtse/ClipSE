import React from "react";
import { Composition } from "remotion";
import { calculateCutReviewMetadata, CutReview, CutReviewProps } from "./CutReview";
import { calculateFinalMetadata, Final, FinalProps } from "./Final";
import { calculateFinalSubsetMetadata, FinalSubset, FinalSubsetProps } from "./FinalSubset";
import { calculateMainMetadata, Main, MainProps } from "./Main";
import { calculateChapterReelMetadata, ChapterReel, ChapterReelProps } from "./motion/chapters";
import { calculateHookPreviewMetadata, HookPreview, HookPreviewProps } from "./motion/hookPreview";
import { calculateReelMetadata, MotionReel, ReelProps } from "./MotionReel";
import { calculateShortMetadata, Short, ShortProps } from "./Short";
import { calculateShortV2Metadata, ShortV2, ShortV2Props } from "./ShortV2";

// Preview any project with: npm run dev -- --props='{"project":"<name>"}'
export const RemotionRoot: React.FC = () => {
  return (
    <>
      <Composition
        id="Main"
        component={Main}
        durationInFrames={30}
        fps={25}
        width={1920}
        height={1080}
        defaultProps={{ project: "example" } satisfies MainProps}
        calculateMetadata={calculateMainMetadata}
      />
      <Composition
        id="Final"
        component={Final}
        durationInFrames={30}
        fps={25}
        width={1920}
        height={1080}
        defaultProps={{ project: "example", motionFile: "motion.json" } satisfies FinalProps}
        calculateMetadata={calculateFinalMetadata}
      />
      <Composition
        id="FinalSubset"
        component={FinalSubset}
        durationInFrames={30}
        fps={25}
        width={1920}
        height={1080}
        defaultProps={{ project: "example", motionFile: "motion.json" } satisfies FinalSubsetProps}
        calculateMetadata={calculateFinalSubsetMetadata}
      />
      <Composition
        id="MotionReel"
        component={MotionReel}
        durationInFrames={30}
        fps={25}
        width={1920}
        height={1080}
        defaultProps={{ project: "example", motionFile: "motion.json" } satisfies ReelProps}
        calculateMetadata={calculateReelMetadata}
      />
      <Composition
        id="ChapterReel"
        component={ChapterReel}
        durationInFrames={30}
        fps={25}
        width={1920}
        height={1080}
        defaultProps={{ project: "example", motionFile: "motion.json" } satisfies ChapterReelProps}
        calculateMetadata={calculateChapterReelMetadata}
      />
      <Composition
        id="HookPreview"
        component={HookPreview}
        durationInFrames={90}
        fps={25}
        width={1920}
        height={1080}
        defaultProps={{
          item: {
            id: "H0",
            type: "scene-headline",
            from: 0.1,
            to: 3.2,
            title: "Custom Motion Engine",
            sub: "Run setup-editor to design your visual pack",
          },
        } satisfies HookPreviewProps}
        calculateMetadata={calculateHookPreviewMetadata}
      />
      <Composition
        id="ShortV2"
        component={ShortV2}
        durationInFrames={30}
        fps={25}
        width={1080}
        height={1920}
        defaultProps={{
          project: "example",
          segments: [{ from: 0, to: 6 }],
          content: "example",
          audioSrc: "work/cut_master.wav",
        } satisfies ShortV2Props}
        calculateMetadata={calculateShortV2Metadata}
      />
      <Composition
        id="Short"
        component={Short}
        durationInFrames={30}
        fps={25}
        width={1080}
        height={1920}
        defaultProps={{
          project: "example",
          segments: [{ from: 0, to: 6 }],
          audioSrc: "work/cut_master.wav",
        } satisfies ShortProps}
        calculateMetadata={calculateShortMetadata}
      />
      <Composition
        id="CutReview"
        component={CutReview}
        durationInFrames={30}
        fps={30}
        width={1920}
        height={1080}
        defaultProps={{ project: "example" } satisfies CutReviewProps}
        calculateMetadata={calculateCutReviewMetadata}
      />
    </>
  );
};
