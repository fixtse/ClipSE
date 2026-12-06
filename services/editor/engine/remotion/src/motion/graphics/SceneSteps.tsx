import React from "react";
import { AbsoluteFill } from "remotion";
import { fitLine, inOrder, sprSec, Stage, useMotionTime } from "../primitives";
import { SPRING_IN, SPRING_POP, theme } from "../theme";
import { MotionItem } from "../types";

type Step = { text: string; at?: number };

/**
 * Full-frame numbered list (`"type": "scene-steps"`): `title`, `steps: [{ text, at? }]` (2-6 items).
 * Each step appears at its own word-anchored `at`, or staggered after the title.
 */
export const SceneSteps: React.FC<{ item: MotionItem }> = ({ item }) => {
  const { frame, fps } = useMotionTime();
  const from = item.from as number;
  const title = String(item.title ?? "");
  const steps = ((item.steps as Step[] | undefined) ?? []).slice(0, 6);
  const titleP = sprSec(frame, fps, from, SPRING_IN);
  const titleFit = fitLine(title, 76, 1400);
  const ats = inOrder(steps.map((s, i) => (typeof s.at === "number" ? s.at : from + 0.45 + i * 0.5)));
  return (
    <Stage item={item} pip={(item.pip as "right" | "none" | undefined) ?? "none"}>
      <AbsoluteFill style={{ justifyContent: "center", padding: "0 220px", fontFamily: theme.font }}>
        {title ? (
          <div
            style={{
              fontSize: titleFit.size,
              fontWeight: 800,
              letterSpacing: "-0.03em",
              color: theme.text,
              marginBottom: 44,
              opacity: Math.min(1, titleP * 1.4),
              transform: `translateY(${(1 - titleP) * 24}px)`,
            }}
          >
            {title}
          </div>
        ) : null}
        <div style={{ display: "flex", flexDirection: "column", gap: 24 }}>
          {steps.map((s, i) => {
            const at = ats[i];
            const p = sprSec(frame, fps, at, SPRING_POP);
            const fit = fitLine(s.text, 52, 1180);
            return (
              <div
                key={i}
                style={{
                  display: "flex",
                  alignItems: "center",
                  gap: 28,
                  padding: "20px 28px",
                  borderRadius: 20,
                  background: theme.surface,
                  border: `1px solid ${theme.surfaceBorder}`,
                  opacity: Math.min(1, p * 1.6),
                  transform: `translateX(${(1 - p) * -40}px)`,
                }}
              >
                <div
                  style={{
                    flex: "0 0 auto",
                    width: 72,
                    height: 72,
                    borderRadius: 36,
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "center",
                    background: theme.accentGrad,
                    color: theme.ink,
                    fontSize: 38,
                    fontWeight: 900,
                  }}
                >
                  {i + 1}
                </div>
                <div style={{ fontSize: fit.size, fontWeight: 700, color: theme.text, letterSpacing: "-0.015em", lineHeight: 1.15 }}>{s.text}</div>
              </div>
            );
          })}
        </div>
      </AbsoluteFill>
    </Stage>
  );
};
