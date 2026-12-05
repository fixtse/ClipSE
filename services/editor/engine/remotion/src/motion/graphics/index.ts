import React from "react";
import { MotionItem } from "../types";
import { CalloutSample } from "./CalloutSample";
import { LowerThird } from "./LowerThird";
import { SceneCode } from "./SceneCode";
import { SceneCompare } from "./SceneCompare";
import { SceneHeadlineSample } from "./SceneHeadlineSample";
import { SceneImage } from "./SceneImage";
import { SceneQuote } from "./SceneQuote";
import { SceneSteps } from "./SceneSteps";
import { Stat } from "./Stat";

/**
 * Motion graphics registry (`motion.json` item `type` -> Remotion component).
 *
 * The ClipSE editor service documents each type's fields in `services/editor/server/catalog.py`,
 * which is what the AI planner sees. Keep the two in sync when adding a graphic.
 */
export const GRAPHICS: Record<string, React.FC<{ item: MotionItem }>> = {
  callout: CalloutSample,
  "lower-third": LowerThird,
  stat: Stat,
  "scene-headline": SceneHeadlineSample,
  "scene-quote": SceneQuote,
  "scene-steps": SceneSteps,
  "scene-compare": SceneCompare,
  "scene-code": SceneCode,
  "scene-image": SceneImage,
};
