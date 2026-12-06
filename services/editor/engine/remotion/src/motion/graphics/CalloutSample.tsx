import React from "react";
import { fitLine, inOrder, sprSec, useChainPhase, useMotionTime } from "../primitives";
import { SPRING_IN, theme } from "../theme";
import { MotionItem } from "../types";

/**
 * Minimal starter side graphic (`"type": "callout"`).
 * Replaced or customized during `setup-editor`.
 */
type CalloutLine = { text: string; at?: number; accent?: boolean };

export const CalloutSample: React.FC<{ item: MotionItem }> = ({ item }) => {
  const { frame, fps } = useMotionTime();
  const chain = useChainPhase(item);
  const lines = (item.lines as CalloutLine[] | undefined) ?? [];
  const side = item.side ?? "left";
  const maxW = 760;

  const ats = inOrder(lines.map((l, i) => l.at ?? (item.from as number) + i * 0.2), 0.2);
  return (
    <div
      style={{
        position: "absolute",
        top: 0,
        bottom: 0,
        left: side === "left" ? 96 : undefined,
        right: side === "right" ? 96 : undefined,
        display: "flex",
        flexDirection: "column",
        justifyContent: "center",
        gap: 18,
        opacity: 1 - chain.exit,
        transform: `translateY(${-20 * chain.exit}px)`,
        fontFamily: theme.font,
      }}
    >
      {lines.map((l, i) => {
        const at = ats[i];
        const p = sprSec(frame, fps, at, SPRING_IN);
        const fitted = fitLine(l.text, i === 0 ? 84 : 62, maxW);
        return (
          <div
            key={i}
            style={{
              fontSize: fitted.size,
              fontWeight: i === 0 ? 800 : 700,
              letterSpacing: "-0.03em",
              lineHeight: 1.1,
              color: l.accent ? theme.accent : theme.text,
              textShadow: theme.textShadow,
              opacity: Math.min(1, p * 1.4),
              transform: `translateY(${(1 - p) * 24}px)`,
            }}
          >
            {l.text}
          </div>
        );
      })}
    </div>
  );
};
