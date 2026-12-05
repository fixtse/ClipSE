import React from "react";
import { Easing, interpolate } from "remotion";
import { CLAMP, sprSec, useMotionTime } from "../primitives";
import { SPRING_IN, theme } from "../theme";
import { MotionItem } from "../types";
import { BrandCard, toneOf } from "./cards";

type Counter = { label: string; value: number; from?: number; tone?: string };

/**
 * Running score card at the top of the frame (`"type": "tally"`): 1-3 `counters: [{label, value, from?, tone}]`.
 * For something that recurs through the video (reasons for vs against, bugs found, times it crashed): place one each
 * time the count changes; a counter whose `from` differs from `value` rolls up and pulses so the change is noticed.
 */
export const Tally: React.FC<{ item: MotionItem }> = ({ item }) => {
  const { frame, fps, t } = useMotionTime();
  const from = item.from as number;
  const to = item.to as number;
  const counters = ((item.counters as Counter[] | undefined) ?? []).slice(0, 3);
  const p = sprSec(frame, fps, from, SPRING_IN);
  const out = interpolate(t, [to - 0.05, to + 0.3], [0, 1], {
    ...CLAMP,
    easing: Easing.in(Easing.cubic),
  });
  const roll = interpolate(t, [from + 0.35, from + 0.9], [0, 1], {
    ...CLAMP,
    easing: Easing.out(Easing.cubic),
  });
  return (
    <div
      style={{
        position: "absolute",
        left: "50%",
        top: 56,
        transform: `translateX(-50%) translateY(${(1 - p) * -40}px) scale(${0.92 + 0.08 * p})`,
        opacity: Math.min(1, p * 1.5) * (1 - out),
        fontFamily: theme.font,
      }}
    >
      <BrandCard radius={26} glow={p}>
        <div
          style={{
            display: "flex",
            alignItems: "center",
            gap: 40,
            padding: "18px 44px 14px",
          }}
        >
          {counters.map((c, i) => {
            const color = toneOf(
              c.tone,
              i === 0 ? "positive" : i === 1 ? "concern" : "accent",
            );
            const start = typeof c.from === "number" ? c.from : c.value;
            const changed = start !== c.value;
            const shown = Math.round(start + (c.value - start) * roll);
            const bump = changed
              ? interpolate(
                  t,
                  [from + 0.8, from + 0.95, from + 1.3],
                  [1, 1.3, 1],
                  CLAMP,
                )
              : 1;
            return (
              <React.Fragment key={i}>
                {i > 0 ? (
                  <span
                    style={{
                      width: 12,
                      height: 12,
                      borderRadius: "50%",
                      background: "#475569",
                    }}
                  />
                ) : null}
                <div style={{ textAlign: "center", minWidth: 130 }}>
                  <div
                    style={{
                      fontSize: 22,
                      fontWeight: 800,
                      letterSpacing: "0.12em",
                      color,
                      textTransform: "uppercase",
                    }}
                  >
                    {c.label}
                  </div>
                  <div
                    style={{
                      fontSize: 92,
                      fontWeight: 900,
                      lineHeight: 1,
                      color,
                      transform: `scale(${bump})`,
                    }}
                  >
                    {shown}
                  </div>
                </div>
              </React.Fragment>
            );
          })}
        </div>
      </BrandCard>
    </div>
  );
};
