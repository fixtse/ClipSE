import React from "react";
import { Easing, interpolate } from "remotion";
import { CLAMP, fitLine, sprSec, useMotionTime } from "../primitives";
import { SPRING_IN, theme } from "../theme";
import { MotionItem } from "../types";

/**
 * Name / topic bar in the lower-left corner (`"type": "lower-third"`): `title`, optional `sub`.
 * Sits over the current layout without reframing it.
 */
export const LowerThird: React.FC<{ item: MotionItem }> = ({ item }) => {
  const { frame, fps, t } = useMotionTime();
  const from = item.from as number;
  const to = item.to as number;
  const title = String(item.title ?? "");
  const sub = item.sub ? String(item.sub) : "";
  const p = sprSec(frame, fps, from, SPRING_IN);
  const subP = sprSec(frame, fps, from + 0.18, SPRING_IN);
  const out = interpolate(t, [to - 0.05, to + 0.3], [0, 1], { ...CLAMP, easing: Easing.in(Easing.cubic) });
  const titleFit = fitLine(title, 50, 820);
  return (
    <div
      style={{
        position: "absolute",
        left: 96,
        bottom: 110,
        display: "flex",
        alignItems: "stretch",
        gap: 0,
        opacity: Math.min(1, p * 1.5) * (1 - out),
        transform: `translateX(${(1 - p) * -40}px)`,
        fontFamily: theme.font,
      }}
    >
      <div style={{ width: 8, borderRadius: 4, background: theme.accentGrad, transform: `scaleY(${p})`, transformOrigin: "bottom" }} />
      <div
        style={{
          marginLeft: 14,
          padding: "16px 26px",
          borderRadius: 16,
          background: theme.surface,
          border: `1px solid ${theme.surfaceBorder}`,
          boxShadow: theme.shadow,
          maxWidth: 900,
        }}
      >
        <div style={{ fontSize: titleFit.size, fontWeight: 800, letterSpacing: "-0.02em", lineHeight: 1.1, color: theme.text }}>{title}</div>
        {sub ? (
          <div
            style={{
              marginTop: 6,
              fontSize: 30,
              fontWeight: 600,
              color: theme.muted,
              opacity: Math.min(1, subP * 1.4),
              transform: `translateY(${(1 - subP) * 10}px)`,
            }}
          >
            {sub}
          </div>
        ) : null}
      </div>
    </div>
  );
};
