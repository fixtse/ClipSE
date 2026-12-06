import React from "react";
import { Easing, interpolate } from "remotion";
import { CLAMP, fitLine, sprSec, useMotionTime } from "../primitives";
import { SPRING_IN, SPRING_POP, theme } from "../theme";
import { MotionItem } from "../types";
import {
  BrandCard,
  ChannelLogo,
  channelName,
  INK,
  INK_MUTED,
  TONES,
} from "./cards";

const ANSWER_COLORS = [TONES.positive, TONES.concern, TONES.neutral];

/**
 * A question to the viewers as a pinned comment (`"type": "question"`): the channel's logo and name, a pinned label
 * (`pinned`, e.g. "Pinned by"), the question `text` and optional `answers` chips (e.g. ["Yes", "No"]).
 * Slides in on its `side` (compose sets "right") while the face moves to the other half; the text types in.
 */
export const Question: React.FC<{ item: MotionItem }> = ({ item }) => {
  const { frame, fps, t } = useMotionTime();
  const from = item.from as number;
  const to = item.to as number;
  const text = String(item.text ?? "");
  const answers = ((item.answers as string[] | undefined) ?? [])
    .filter(Boolean)
    .slice(0, 3);
  const name = channelName(item);
  const pinned = String(item.pinned ?? "Pinned by");
  const p = sprSec(frame, fps, from, SPRING_POP);
  const out = interpolate(t, [to - 0.05, to + 0.3], [0, 1], {
    ...CLAMP,
    easing: Easing.in(Easing.cubic),
  });
  const typed = Math.round(
    interpolate(
      t,
      [from + 0.25, from + 0.25 + Math.min(1.4, text.length * 0.03)],
      [0, text.length],
      CLAMP,
    ),
  );
  // With a `side` the camera slides the face to the other half (MotionLayer's reframe) and the card slides in on
  // this half, vertically centred; without one it sits over the lower part of the frame.
  const side = item.side === "left" || item.side === "right" ? item.side : null;
  const fit = fitLine(text, 52, side ? 600 : 1060);
  const enter = side === "right" ? (1 - p) * 220 : side === "left" ? (p - 1) * 220 : 0;
  return (
    <div
      style={{
        position: "absolute",
        ...(side
          ? { [side]: 90, top: "50%", width: 780, transform: `translate(${enter}px, -50%)`, transformOrigin: "50% 50%" }
          : {
              left: "50%",
              bottom: 96,
              width: 1240,
              transform: `translateX(-50%) translateY(${(1 - p) * 60}px) scale(${0.9 + 0.1 * p})`,
              transformOrigin: "50% 100%",
            }),
        opacity: Math.min(1, p * 1.5) * (1 - out),
        fontFamily: theme.font,
      }}
    >
      <BrandCard radius={30} glow={p}>
        <div style={{ display: "flex", gap: 30, padding: "34px 44px" }}>
          <ChannelLogo size={92} name={name} />
          <div style={{ minWidth: 0, flex: 1 }}>
            {name ? (
              <>
                <div
                  style={{
                    fontSize: 26,
                    fontWeight: 700,
                    color: INK_MUTED,
                    display: "flex",
                    alignItems: "center",
                    gap: 10,
                  }}
                >
                  <svg
                    width={26}
                    height={26}
                    viewBox="0 0 24 24"
                    fill={TONES.accent}
                  >
                    <path d="M16 3l5 5-3 1-4 4 1 5-2 2-4-4-5 5-1-1 5-5-4-4 2-2 5 1 4-4z" />
                  </svg>
                  {pinned} {name}
                </div>
                <div
                  style={{
                    fontSize: 28,
                    fontWeight: 800,
                    color: INK,
                    marginTop: 2,
                  }}
                >
                  {name}
                </div>
              </>
            ) : null}
            <div
              style={{
                fontSize: fit.size,
                fontWeight: 800,
                color: INK,
                lineHeight: 1.14,
                letterSpacing: "-0.02em",
                marginTop: 10,
                minHeight: fit.size * 1.14,
              }}
            >
              {text.slice(0, typed)}
              <span
                style={{
                  opacity: typed < text.length ? 1 : 0,
                  color: theme.accent,
                }}
              >
                |
              </span>
            </div>
            {answers.length ? (
              <div style={{ display: "flex", gap: 18, marginTop: 22 }}>
                {answers.map((a, i) => {
                  const ap = sprSec(
                    frame,
                    fps,
                    from +
                      0.25 +
                      Math.min(1.4, text.length * 0.03) +
                      0.1 +
                      i * 0.15,
                    SPRING_IN,
                  );
                  return (
                    <span
                      key={i}
                      style={{
                        padding: "12px 34px",
                        borderRadius: 999,
                        background: ANSWER_COLORS[i],
                        color: "#fff",
                        fontSize: 34,
                        fontWeight: 900,
                        transform: `scale(${ap})`,
                        boxShadow: `0 6px 16px ${ANSWER_COLORS[i]}55`,
                      }}
                    >
                      {a}
                    </span>
                  );
                })}
              </div>
            ) : null}
          </div>
        </div>
      </BrandCard>
    </div>
  );
};
