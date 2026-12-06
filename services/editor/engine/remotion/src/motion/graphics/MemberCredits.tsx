import React from "react";
import { Easing, interpolate } from "remotion";
import { CLAMP, fitLine, sprSec, Stage, useMotionTime } from "../primitives";
import { SPRING_IN, theme } from "../theme";
import { MotionItem } from "../types";
import { BrandCard, INK } from "./cards";

/** Internal (pre-Stage-scale) size of the card: the side Stage scales it to ~0.42, so it fills most of the height. */
const CARD_W = 1560;
const CARD_H = 2140;
const TITLE_H = 260;
const PAD = 70;
const VIEW_H = CARD_H - TITLE_H - 2 * PAD;
const ROW_H = 150;

/**
 * Thank-you credits beside the speaker (`"type": "member-credits"`): a `title` over the active members' `names`
 * (filled in by the editor from the creator's site, never by the planner) scrolling upward like film credits, faded in
 * and out at the edges. Long lists use two columns; a short list that fits just fades in name by name.
 */
export const MemberCredits: React.FC<{ item: MotionItem }> = ({ item }) => {
  const { frame, fps, t } = useMotionTime();
  const from = item.from as number;
  const to = item.to as number;
  const names = ((item.names as string[] | undefined) ?? []).map((n) => String(n).trim()).filter(Boolean);
  const title = String(item.title ?? "") || "Thank you, members!";
  const cols = names.length > 24 ? 2 : 1;
  const rows = Math.ceil(names.length / cols);
  const listH = rows * ROW_H;
  const cardP = sprSec(frame, fps, from, SPRING_IN);
  const scrolls = listH > VIEW_H;
  // Credits roll: the list enters from the bottom edge and the last row leaves the top just before the graphic ends.
  const y = scrolls
    ? interpolate(t, [from + 0.4, to - 0.2], [VIEW_H, -listH], CLAMP)
    : (VIEW_H - listH) / 2;
  const colW = (CARD_W - 2 * PAD) / cols;
  const fontSize = Math.min(...names.map((n) => fitLine(n, cols === 2 ? 88 : 104, colW - 40).size), 104);
  const fade = 140;
  return (
    <Stage item={item} pip="none">
      <div
        style={{
          position: "absolute",
          top: "50%",
          [item.side === "right" ? "right" : "left"]: 90,
          width: CARD_W,
          height: CARD_H,
          transform: `translateY(-50%) scale(${0.9 + 0.1 * cardP})`,
          transformOrigin: item.side === "right" ? "100% 50%" : "0% 50%",
          opacity: Math.min(1, cardP * 1.5),
          fontFamily: theme.font,
        }}
      >
        <BrandCard radius={40} glow={cardP} style={{ height: CARD_H }}>
          <div style={{ height: CARD_H, padding: PAD, boxSizing: "border-box" }}>
            <div
              style={{
                height: TITLE_H,
                display: "flex",
                flexDirection: "column",
                justifyContent: "center",
                fontSize: fitLine(title, 104, CARD_W - 2 * PAD).size,
                fontWeight: 900,
                letterSpacing: "-0.02em",
                color: INK,
                lineHeight: 1.05,
              }}
            >
              {title}
              <div style={{ marginTop: 28, height: 14, width: 260, borderRadius: 7, background: theme.accentGrad }} />
            </div>
            <div
              style={{
                position: "relative",
                height: VIEW_H,
                overflow: "hidden",
                WebkitMaskImage: `linear-gradient(to bottom, transparent 0, #000 ${fade}px, #000 ${VIEW_H - fade}px, transparent ${VIEW_H}px)`,
                maskImage: `linear-gradient(to bottom, transparent 0, #000 ${fade}px, #000 ${VIEW_H - fade}px, transparent ${VIEW_H}px)`,
              }}
            >
              <div style={{ position: "absolute", left: 0, right: 0, top: 0, transform: `translateY(${y}px)` }}>
                {names.map((n, i) => {
                  const col = i % cols;
                  const row = Math.floor(i / cols);
                  const k = scrolls
                    ? 1
                    : interpolate(t, [from + 0.35 + i * 0.12, from + 0.75 + i * 0.12], [0, 1], {
                        ...CLAMP,
                        easing: Easing.out(Easing.cubic),
                      });
                  return (
                    <div
                      key={i}
                      style={{
                        position: "absolute",
                        left: col * colW,
                        top: row * ROW_H,
                        width: colW,
                        height: ROW_H,
                        display: "flex",
                        alignItems: "center",
                        fontSize,
                        fontWeight: 700,
                        color: INK,
                        whiteSpace: "nowrap",
                        opacity: k,
                        transform: `translateY(${(1 - k) * 30}px)`,
                      }}
                    >
                      {n}
                    </div>
                  );
                })}
              </div>
            </div>
          </div>
        </BrandCard>
      </div>
    </Stage>
  );
};
