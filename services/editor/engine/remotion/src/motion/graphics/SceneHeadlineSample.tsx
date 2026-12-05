import React from "react";
import { AbsoluteFill } from "remotion";
import { Stage, WordReveal, sprSec, useMotionTime } from "../primitives";
import { SPRING_IN, theme } from "../theme";
import { MotionItem } from "../types";

/**
 * Minimal starter full-frame scene (`"type": "scene-headline"`).
 * Replaced or customized during `setup-editor`.
 */
export const SceneHeadlineSample: React.FC<{ item: MotionItem }> = ({ item }) => {
  const { frame, fps } = useMotionTime();
  const at = (item.at as number | undefined) ?? (item.from as number);
  const subP = sprSec(frame, fps, at + 0.3, SPRING_IN);
  const title = (item.title as string | undefined) ?? "";
  const sub = item.sub as string | undefined;
  const hi = (item.hi as number[] | undefined) ?? [];

  return (
    <Stage item={item} pip={(item.pip as "right" | "none" | undefined) ?? "none"}>
      <AbsoluteFill style={{ justifyContent: "center", alignItems: "center", padding: "0 160px" }}>
        <WordReveal text={title} at={at} size={116} highlightWords={hi} align="center" weight={800} />
        {sub ? (
          <div
            style={{
              marginTop: 28,
              fontFamily: theme.font,
              fontSize: 42,
              fontWeight: 600,
              color: theme.muted,
              opacity: Math.min(1, subP * 1.4),
              transform: `translateY(${(1 - subP) * 20}px)`,
              textAlign: "center",
            }}
          >
            {sub}
          </div>
        ) : null}
      </AbsoluteFill>
    </Stage>
  );
};
