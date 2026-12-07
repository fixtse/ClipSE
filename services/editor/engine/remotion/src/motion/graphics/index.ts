import React from "react";
import { MotionItem } from "../types";
import { CalloutSample } from "./CalloutSample";
import { LowerThird } from "./LowerThird";
import { MemberCredits } from "./MemberCredits";
import { NameTag } from "./NameTag";
import { PopupList } from "./PopupList";
import { ProductCard } from "./ProductCard";
import { Question } from "./Question";
import { SceneBoard } from "./SceneBoard";
import { SceneCode } from "./SceneCode";
import { SceneCompare } from "./SceneCompare";
import { SceneHeadlineSample } from "./SceneHeadlineSample";
import { SceneImage } from "./SceneImage";
import { SceneQuote } from "./SceneQuote";
import { SceneSteps } from "./SceneSteps";
import { VoiceDemo } from "./VoiceDemo";
import { Stat } from "./Stat";
import { Subscribe } from "./Subscribe";
import { Tally } from "./Tally";

/**
 * Motion graphics registry (`motion.json` item `type` -> Remotion component).
 *
 * The ClipSE editor service documents each type's fields in `services/editor/server/catalog.py`,
 * which is what the AI planner sees. Keep the two in sync when adding a graphic.
 */
export const GRAPHICS: Record<string, React.FC<{ item: MotionItem }>> = {
  callout: CalloutSample,
  "lower-third": LowerThird,
  "name-tag": NameTag,
  stat: Stat,
  "scene-headline": SceneHeadlineSample,
  "scene-quote": SceneQuote,
  "scene-steps": SceneSteps,
  "scene-voice": VoiceDemo,
  "scene-compare": SceneCompare,
  "scene-code": SceneCode,
  "scene-image": SceneImage,
  "popup-list": PopupList,
  "scene-board": SceneBoard,
  tally: Tally,
  question: Question,
  subscribe: Subscribe,
  "member-credits": MemberCredits,
  product: ProductCard,
};

/** Overlays that bring their own card and need no darkening shade behind them. */
export const BARE_OVERLAYS = new Set(["tally", "question", "subscribe"]);
