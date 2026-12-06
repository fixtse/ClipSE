import React from "react";
import { Easing, interpolate } from "remotion";
import { CLAMP, sprSec, useMotionTime } from "../primitives";
import { SPRING_IN, theme } from "../theme";
import { MotionItem } from "../types";
import { ChannelLogo, channelName } from "./cards";

/**
 * The creator's intro tag in the lower-left corner (`"type": "name-tag"`), for "Hi, I'm <name>": the channel logo in a
 * round badge, a dark pill with a small `greeting` ("Hi, I'm") over the `name` (default: the channel name) in bold
 * italic capitals, and an accent bar that wipes in under it. Sits over the current layout without reframing it.
 */
export const NameTag: React.FC<{ item: MotionItem }> = ({ item }) => {
  const { frame, fps, t } = useMotionTime();
  const from = item.from as number;
  const to = item.to as number;
  const name = String(item.name ?? "") || channelName(item);
  const greeting = String(item.greeting ?? "Hi, I'm");
  const badge = sprSec(frame, fps, from, SPRING_IN);
  const pill = sprSec(frame, fps, from + 0.12, SPRING_IN);
  const bar = interpolate(t, [from + 0.3, from + 0.75], [0, 1], { ...CLAMP, easing: Easing.out(Easing.cubic) });
  const out = interpolate(t, [to - 0.05, to + 0.3], [0, 1], { ...CLAMP, easing: Easing.in(Easing.cubic) });
  const LOGO = 150;
  return (
    <div
      style={{
        position: "absolute",
        left: 80,
        bottom: 70,
        height: LOGO,
        display: "flex",
        alignItems: "center",
        opacity: 1 - out,
        transform: `translateX(${out * -40}px)`,
        fontFamily: theme.font,
      }}
    >
      <div
        style={{
          position: "absolute",
          left: LOGO / 2,
          top: LOGO / 2 - 52,
          height: 104,
          paddingLeft: LOGO / 2 + 26,
          paddingRight: 44,
          borderRadius: 52,
          background: "rgba(24, 24, 27, 0.92)",
          boxShadow: theme.shadow,
          display: "flex",
          flexDirection: "column",
          justifyContent: "center",
          transformOrigin: "left center",
          transform: `scaleX(${pill})`,
          opacity: Math.min(1, pill * 1.6),
          whiteSpace: "nowrap",
        }}
      >
        <div style={{ fontSize: 30, fontWeight: 800, fontStyle: "italic", letterSpacing: "0.02em", color: "#E4E4E7", textTransform: "uppercase", lineHeight: 1 }}>
          {greeting}
        </div>
        <div style={{ fontSize: 52, fontWeight: 900, fontStyle: "italic", letterSpacing: "0.01em", color: "#FFFFFF", textTransform: "uppercase", lineHeight: 1.05 }}>
          {name}
        </div>
        <div
          style={{
            position: "absolute",
            left: LOGO / 2 - 10,
            right: 20,
            bottom: -16,
            height: 20,
            borderRadius: 10,
            background: theme.accentGrad,
            transformOrigin: "left center",
            transform: `scaleX(${bar})`,
          }}
        />
      </div>
      <div style={{ position: "relative", transform: `scale(${0.6 + 0.4 * badge}) rotate(${(1 - badge) * -40}deg)`, opacity: Math.min(1, badge * 1.6) }}>
        <ChannelLogo size={LOGO} name={name} />
      </div>
    </div>
  );
};
