import React from "react";
import { AbsoluteFill } from "remotion";
import { FocusFrame, Stage, useMotionTime } from "../primitives";
import { MotionItem } from "../types";

/**
 * Full-frame screenshot / image (`"type": "scene-image"`): `src` (path under the projects folder),
 * `aspect` (width / height), optional `label`, optional `focus: { x, y, w, h }` (0-1) to push in on.
 */
export const SceneImage: React.FC<{ item: MotionItem }> = ({ item }) => {
  const { width, height } = useMotionTime();
  const from = item.from as number;
  const to = item.to as number;
  const src = String(item.src ?? "");
  if (!src) return null;
  const focus = item.focus as { x: number; y: number; w: number; h: number } | undefined;
  const dur = to - from;
  return (
    <Stage item={item} pip={(item.pip as "right" | "none" | undefined) ?? "br"}>
      <AbsoluteFill>
        <FocusFrame
          src={src}
          aspectRatio={Number(item.aspect ?? 16 / 9)}
          box={{ left: 140, top: 90, maxW: width - 280, maxH: height - 180 }}
          inAt={from}
          zoomAt={focus ? from + Math.min(1.2, dur * 0.3) : undefined}
          backAt={focus ? to - Math.min(0.9, dur * 0.2) : undefined}
          focus={focus}
          label={item.label ? String(item.label) : undefined}
        />
      </AbsoluteFill>
    </Stage>
  );
};
