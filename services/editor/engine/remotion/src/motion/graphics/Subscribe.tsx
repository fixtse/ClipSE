import React from "react";
import { Easing, interpolate } from "remotion";
import { CLAMP, sprSec, useMotionTime } from "../primitives";
import { ACCENT, GLOW_GRADIENT, SPRING_POP, theme } from "../theme";
import { MotionItem } from "../types";
import { BrandCard, ChannelLogo, channelName, INK } from "./cards";

/** When things happen, in seconds after `from` (the compose step times the click and bell sounds to these). */
export const SUBSCRIBE_TIMING = { cursorIn: 0.45, click: 1.05, bell: 1.45 };

/**
 * Subscribe call to action (`"type": "subscribe"`): the channel's logo and name with a subscribe button; a cursor
 * glides in and clicks it (it turns into `done`, e.g. "Subscribed"), then the bell rings. `label` / `done` are the
 * button texts in the video's language. Sits in the lower-left corner, off the face.
 */
export const Subscribe: React.FC<{ item: MotionItem }> = ({ item }) => {
  const { frame, fps, t } = useMotionTime();
  const from = item.from as number;
  const to = Math.max(item.to as number, from + 2.6);
  const label = String(item.label ?? "Subscribe");
  const done = String(item.done ?? "Subscribed");
  const name = channelName(item);
  const T = SUBSCRIBE_TIMING;

  const p = sprSec(frame, fps, from, SPRING_POP);
  const out = interpolate(t, [to - 0.05, to + 0.3], [0, 1], {
    ...CLAMP,
    easing: Easing.in(Easing.cubic),
  });
  const clicked = t >= from + T.click;
  const press = interpolate(
    t,
    [from + T.click - 0.06, from + T.click, from + T.click + 0.14],
    [1, 0.9, 1],
    CLAMP,
  );
  const ripple = interpolate(
    t,
    [from + T.click, from + T.click + 0.5],
    [0, 1],
    CLAMP,
  );
  const cursor = interpolate(
    t,
    [from + T.cursorIn, from + T.click - 0.05],
    [0, 1],
    { ...CLAMP, easing: Easing.out(Easing.cubic) },
  );
  const cursorOut = interpolate(
    t,
    [from + T.bell + 0.5, from + T.bell + 0.9],
    [0, 1],
    CLAMP,
  );
  // The cursor dips as the button is pressed, and a burst of short rays marks the click at its tip.
  const pressCursor = interpolate(
    t,
    [from + T.click - 0.08, from + T.click, from + T.click + 0.16],
    [1, 0.78, 1],
    CLAMP,
  );
  const burst = interpolate(
    t,
    [from + T.click, from + T.click + 0.35],
    [0, 1],
    { ...CLAMP, easing: Easing.out(Easing.cubic) },
  );
  const ring =
    t >= from + T.bell
      ? Math.sin((t - from - T.bell) * 38) *
        22 *
        Math.exp(-(t - from - T.bell) * 3.2)
      : 0;
  const bellP = sprSec(frame, fps, from + T.bell - 0.1, SPRING_POP);

  const red = ACCENT;
  return (
    <div
      style={{
        position: "absolute",
        // Lower-left, like the name tag, so it stays off the face (which sits at the centre of the frame).
        left: 80,
        bottom: 90,
        transformOrigin: "left bottom",
        transform: `translateY(${(1 - p) * 50}px) scale(${0.85 + 0.15 * p})`,
        opacity: Math.min(1, p * 1.5) * (1 - out),
        fontFamily: theme.font,
      }}
    >
      <BrandCard radius={70} glow={p}>
        <div
          style={{
            display: "flex",
            alignItems: "center",
            gap: 26,
            padding: "22px 26px 22px 24px",
          }}
        >
          <ChannelLogo size={84} name={name} />
          {name ? (
            <span
              style={{
                fontSize: 40,
                fontWeight: 800,
                color: INK,
                letterSpacing: "-0.01em",
                maxWidth: 620,
                whiteSpace: "nowrap",
                overflow: "hidden",
                textOverflow: "ellipsis",
              }}
            >
              {name}
            </span>
          ) : null}
          <span style={{ position: "relative", display: "inline-flex" }}>
            <span
              style={{
                padding: "18px 40px",
                borderRadius: 999,
                background: clicked ? "#334155" : GLOW_GRADIENT,
                color: clicked ? "#CBD5E1" : "#fff",
                fontSize: 36,
                fontWeight: 900,
                letterSpacing: "0.02em",
                textTransform: "uppercase",
                transform: `scale(${press})`,
                boxShadow: clicked ? "none" : `0 8px 22px ${red}66`,
                display: "inline-block",
              }}
            >
              {clicked ? done : label}
            </span>
            {ripple > 0 && ripple < 1 ? (
              <span
                style={{
                  position: "absolute",
                  inset: 0,
                  borderRadius: 999,
                  border: `4px solid ${red}`,
                  transform: `scale(${1 + ripple * 0.5})`,
                  opacity: 1 - ripple,
                }}
              />
            ) : null}
            {cursor > 0 && cursorOut < 1 ? (
              <span
                style={{
                  position: "absolute",
                  left: "58%",
                  top: "40%",
                  width: 0,
                  height: 0,
                  transform: `translate(${(1 - cursor) * 210}px, ${(1 - cursor) * 34}px)`,
                  opacity: Math.min(1, cursor * 3) * (1 - cursorOut),
                }}
              >
                {burst > 0 && burst < 1
                  ? [0, 1, 2, 3, 4, 5].map((k) => {
                      const a = (k / 6) * Math.PI * 2 - Math.PI / 2;
                      const r0 = 18 + burst * 38;
                      return (
                        <span
                          key={k}
                          style={{
                            position: "absolute",
                            left: Math.cos(a) * r0 - 3,
                            top: Math.sin(a) * r0 - 11,
                            width: 7,
                            height: 26,
                            borderRadius: 3,
                            background: ACCENT,
                            opacity: 1 - burst,
                            transform: `rotate(${(a * 180) / Math.PI + 90}deg)`,
                          }}
                        />
                      );
                    })
                  : null}
                <svg
                  width={92}
                  height={92}
                  viewBox="0 0 24 24"
                  style={{
                    position: "absolute",
                    left: -15,
                    top: -7,
                    transform: `scale(${pressCursor})`,
                    transformOrigin: "16% 8%",
                    filter: "drop-shadow(0 6px 10px rgba(0,0,0,0.5))",
                  }}
                >
                  <path
                    d="M4 2l15 10-6.5 1.5L16 21l-3 1.3-3.4-7.4L4 19z"
                    fill="#fff"
                    stroke="#0F172A"
                    strokeWidth={1.3}
                    strokeLinejoin="round"
                  />
                </svg>
              </span>
            ) : null}
          </span>
          <span
            style={{
              width: 72,
              height: 72,
              borderRadius: "50%",
              background: clicked ? "#1E293B" : "transparent",
              display: "inline-flex",
              alignItems: "center",
              justifyContent: "center",
              transform: `scale(${clicked ? bellP : 0}) rotate(${ring}deg)`,
              transformOrigin: "50% 15%",
            }}
          >
            <svg width={40} height={40} viewBox="0 0 24 24" fill={INK}>
              <path
                fill={ACCENT}
                d="M12 22a2.5 2.5 0 0 0 2.4-2h-4.8A2.5 2.5 0 0 0 12 22zm7-6V11a7 7 0 0 0-5.5-6.8V3.5a1.5 1.5 0 0 0-3 0v.7A7 7 0 0 0 5 11v5l-2 2v1h18v-1z"
              />
            </svg>
          </span>
        </div>
      </BrandCard>
    </div>
  );
};
