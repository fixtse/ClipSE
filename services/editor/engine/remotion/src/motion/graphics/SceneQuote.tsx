import React from "react";
import { AbsoluteFill } from "remotion";
import { sprSec, Stage, useMotionTime, WordReveal } from "../primitives";
import { SPRING_IN, theme } from "../theme";
import { MotionItem } from "../types";

/** Full-frame quote (`"type": "scene-quote"`): `text`, optional `by`, optional `pip`. */
export const SceneQuote: React.FC<{ item: MotionItem }> = ({ item }) => {
  const { frame, fps } = useMotionTime();
  const at = item.from as number;
  const text = String(item.text ?? "");
  const by = item.by ? String(item.by) : "";
  const markP = sprSec(frame, fps, at, SPRING_IN);
  const byP = sprSec(frame, fps, at + 0.25 + text.split(/\s+/).length * 0.04, SPRING_IN);
  return (
    <Stage item={item} pip={(item.pip as "right" | "none" | undefined) ?? "none"}>
      <AbsoluteFill style={{ justifyContent: "center", alignItems: "center", padding: "0 200px", fontFamily: theme.font }}>
        <div style={{ fontSize: 220, lineHeight: 0.6, fontWeight: 900, color: theme.accent, opacity: markP, transform: `translateY(${(1 - markP) * 30}px)` }}>
          &ldquo;
        </div>
        <WordReveal text={text} at={at + 0.1} size={84} align="center" weight={700} stagger={0.04} />
        {by ? (
          <div style={{ marginTop: 36, fontSize: 36, fontWeight: 600, color: theme.muted, opacity: Math.min(1, byP * 1.4) }}>— {by}</div>
        ) : null}
      </AbsoluteFill>
    </Stage>
  );
};
