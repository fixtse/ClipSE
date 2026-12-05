import React from "react";
import type { Shot, VisualProps } from "../ShortV2";
import { ClipZoom, CommentCTA, PillBadge } from "./kit";

/**
 * Starter `ShortV2` module demonstrating fast layout cuts (`face` -> `split` -> `full` -> `face`)
 * on the synthetic `example` project. Create a new module in `src/shorts/` for each custom short
 * and register it in `src/shorts/index.ts`.
 */
export const exampleShots = (): Shot[] => [
  { from: 0, to: 1.6, layout: "face" },
  { from: 1.6, to: 3.6, layout: "split" },
  { from: 3.6, to: 5.4, layout: "full" },
  { from: 5.4, to: 999, layout: "face" },
];

export const ExampleVisual: React.FC<VisualProps> = ({ t, segFrom, project, box, layout, variant }) => {
  if (layout === "face") {
    return variant === "ig" && t >= 5.4 ? <CommentCTA keyword="GUIDE" /> : null;
  }
  return (
    <>
      <ClipZoom
        project={project}
        src="out/screen_cut.mp4"
        cutT={t}
        segFrom={segFrom}
        box={box}
        stops={[
          { t: 1.6, cx: 0.48, cy: 0.42, zoom: 1.1 },
          { t: 4.5, cx: 0.52, cy: 0.36, zoom: 1.35 },
        ]}
      />
      {layout === "full" ? <PillBadge label="Live Demo" /> : null}
    </>
  );
};
