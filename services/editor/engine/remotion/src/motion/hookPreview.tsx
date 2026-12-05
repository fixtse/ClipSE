import React from "react";
import { AbsoluteFill, CalculateMetadataFunction } from "remotion";
import { GRAPHICS } from "./graphics";
import { CANVAS_BG, theme } from "./theme";
import { MotionItem } from "./types";

/**
 * Preview a single `MotionItem` on its own (no footage required) — handy during `setup-editor`
 * and when prototyping hook/graphic ideas. Times inside `item` are plain seconds from 0.
 *
 * Example:
 *   npx remotion render HookPreview out.mp4 --props='{"item":{"id":"P1","type":"scene-headline","from":0.1,"to":3.5,"title":"Three Core Steps","sub":"Built for clarity"}}'
 */
export type HookPreviewProps = { item?: MotionItem };

export const calculateHookPreviewMetadata: CalculateMetadataFunction<HookPreviewProps> = async ({ props }) => ({
  durationInFrames: Math.max(25, Math.round((((props.item?.to as number) ?? 3.5) + 0.6) * 25)),
});

export const HookPreview: React.FC<HookPreviewProps> = ({ item }) => {
  const Component = item ? GRAPHICS[item.type] : undefined;
  return (
    <AbsoluteFill style={{ background: CANVAS_BG, fontFamily: theme.font }}>
      {item && Component ? <Component item={item} /> : null}
    </AbsoluteFill>
  );
};
