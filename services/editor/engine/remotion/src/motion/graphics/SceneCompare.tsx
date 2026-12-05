import React from "react";
import { AbsoluteFill } from "remotion";
import { fitLine, sprSec, Stage, useMotionTime } from "../primitives";
import { SPRING_IN, theme } from "../theme";
import { MotionItem } from "../types";

type Column = { title: string; items?: string[] };

/**
 * Full-frame two-column comparison (`"type": "scene-compare"`):
 * optional `title`, `left: { title, items[] }`, `right: { title, items[] }`. The right column is accented.
 */
export const SceneCompare: React.FC<{ item: MotionItem }> = ({ item }) => {
  const { frame, fps } = useMotionTime();
  const from = item.from as number;
  const title = item.title ? String(item.title) : "";
  const left = (item.left as Column | undefined) ?? { title: "" };
  const right = (item.right as Column | undefined) ?? { title: "" };
  const titleP = sprSec(frame, fps, from, SPRING_IN);
  const col = (c: Column, k: number, accent: boolean) => {
    const start = from + 0.3 + k * 0.45;
    const p = sprSec(frame, fps, start, SPRING_IN);
    return (
      <div
        style={{
          flex: 1,
          padding: "36px 40px",
          borderRadius: 28,
          background: theme.surface,
          border: `2px solid ${accent ? theme.accent : theme.surfaceBorder}`,
          boxShadow: theme.shadow,
          opacity: Math.min(1, p * 1.5),
          transform: `translateY(${(1 - p) * 36}px)`,
        }}
      >
        <div style={{ fontSize: fitLine(c.title, 56, 640).size, fontWeight: 800, color: accent ? theme.accent : theme.text, marginBottom: 24 }}>
          {c.title}
        </div>
        {(c.items ?? []).slice(0, 5).map((line, i) => {
          const lp = sprSec(frame, fps, start + 0.25 + i * 0.18, SPRING_IN);
          return (
            <div
              key={i}
              style={{
                display: "flex",
                gap: 16,
                alignItems: "baseline",
                fontSize: fitLine(line, 40, 600).size,
                fontWeight: 600,
                color: theme.text,
                marginTop: 14,
                opacity: Math.min(1, lp * 1.4),
              }}
            >
              <span style={{ color: accent ? theme.accent : theme.faint, fontWeight: 900 }}>{accent ? "✓" : "•"}</span>
              <span>{line}</span>
            </div>
          );
        })}
      </div>
    );
  };
  return (
    <Stage item={item} pip={(item.pip as "right" | "none" | undefined) ?? "none"}>
      <AbsoluteFill style={{ justifyContent: "center", padding: "0 160px", fontFamily: theme.font }}>
        {title ? (
          <div
            style={{
              textAlign: "center",
              fontSize: fitLine(title, 72, 1500).size,
              fontWeight: 800,
              letterSpacing: "-0.03em",
              color: theme.text,
              marginBottom: 48,
              opacity: Math.min(1, titleP * 1.4),
            }}
          >
            {title}
          </div>
        ) : null}
        <div style={{ display: "flex", gap: 48 }}>
          {col(left, 0, false)}
          {col(right, 1, true)}
        </div>
      </AbsoluteFill>
    </Stage>
  );
};
