import React from "react";
import type { Shot, VisualProps } from "../ShortV2";
import { ClipZoom, PillBadge } from "./kit";

/**
 * Data-driven `ShortV2` module (`content: "auto"`): the short's JSON carries `shots`, optional screen
 * `stops` and `badges`, so shorts planned by the editor service need no per-short TypeScript.
 */
export const autoShots = (): Shot[] => [{ from: 0, to: 1e9, layout: "face" }];

export const AutoVisual: React.FC<VisualProps> = ({ t, segFrom, project, box, layout, stops, badges }) => {
  if (layout === "face") return null;
  const badge = (badges ?? []).find((b) => t >= b.from && t < b.to);
  return (
    <>
      <ClipZoom project={project} src="out/screen_cut.mp4" cutT={t} segFrom={segFrom} box={box} stops={stops} />
      {layout === "full" && badge ? <PillBadge label={badge.label} /> : null}
    </>
  );
};
