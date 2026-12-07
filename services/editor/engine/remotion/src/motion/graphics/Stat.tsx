import React from "react";
import { AnimatedCounter, fitLine, sprSec, useChainPhase, useMotionTime } from "../primitives";
import { SPRING_IN, SPRING_POP, theme } from "../theme";
import { MotionItem } from "../types";

/**
 * Big animated number beside the speaker (`"type": "stat"`, `side: "left" | "right"`):
 * `value` (number), optional `prefix`, `suffix`, `decimals`, `label`, `sub`.
 */
export const Stat: React.FC<{ item: MotionItem }> = ({ item }) => {
  const { frame, fps } = useMotionTime();
  const chain = useChainPhase(item);
  const from = item.from as number;
  const side = item.side ?? "left";
  const value = Number(item.value ?? 0);
  const label = item.label ? String(item.label) : "";
  const sub = item.sub ? String(item.sub) : "";
  const pop = sprSec(frame, fps, from, SPRING_POP);
  const labelP = sprSec(frame, fps, from + 0.35, SPRING_IN);
  const labelFit = fitLine(label, 56, 700);
  return (
    <div
      style={{
        position: "absolute",
        top: 0,
        bottom: 0,
        left: side === "left" ? 110 : undefined,
        right: side === "right" ? 110 : undefined,
        width: 720,
        display: "flex",
        flexDirection: "column",
        justifyContent: "center",
        alignItems: side === "right" ? "flex-end" : "flex-start",
        textAlign: side === "right" ? "right" : "left",
        fontFamily: theme.font,
        opacity: 1 - chain.exit,
      }}
    >
      <div
        style={{
          fontSize: 200,
          fontWeight: 900,
          letterSpacing: "-0.05em",
          lineHeight: 0.95,
          // tight tracking pushes the last digit past the box; pad so the gradient covers it
          padding: "0 0.12em",
          margin: "0 -0.12em",
          color: "transparent",
          background: theme.accentGrad,
          WebkitBackgroundClip: "text",
          backgroundClip: "text",
          opacity: Math.min(1, pop * 1.5),
          transform: `scale(${0.8 + 0.2 * pop})`,
          transformOrigin: side === "right" ? "right center" : "left center",
        }}
      >
        <AnimatedCounter
          value={value}
          at={from}
          decimals={Number(item.decimals ?? 0)}
          prefix={item.prefix ? String(item.prefix) : ""}
          suffix={item.suffix ? String(item.suffix) : ""}
        />
      </div>
      {label ? (
        <div
          style={{
            marginTop: 18,
            fontSize: labelFit.size,
            fontWeight: 800,
            letterSpacing: "-0.02em",
            color: theme.text,
            textShadow: theme.textShadow,
            opacity: Math.min(1, labelP * 1.4),
            transform: `translateY(${(1 - labelP) * 18}px)`,
          }}
        >
          {label}
        </div>
      ) : null}
      {sub ? (
        <div style={{ marginTop: 10, fontSize: 34, fontWeight: 600, color: theme.muted, opacity: Math.min(1, labelP * 1.2) }}>{sub}</div>
      ) : null}
    </div>
  );
};
