import React from "react";
import { fitLine, inOrder, sprSec, Stage, useMotionTime } from "../primitives";
import { SPRING_IN, SPRING_POP, theme } from "../theme";
import { MotionItem } from "../types";
import { Badge, BrandCard, Icon, INK, RULE, toneOf } from "./cards";

type Entry = { text: string; at?: number };

/**
 * Pop-up list beside the speaker (`"type": "popup-list"`): an optional `title` and 2-6 `items: [{text, at?}]`, each
 * popping in when it is said, with a round `icon` badge (check / question / cross / number / dot) in the list's
 * `tone` colour. For anything the speaker enumerates ("three things…", "it's faster, lighter and…").
 */
export const PopupList: React.FC<{ item: MotionItem }> = ({ item }) => {
  const { frame, fps } = useMotionTime();
  const from = item.from as number;
  const title = String(item.title ?? "");
  const items = ((item.items as Entry[] | undefined) ?? [])
    .filter((e) => e && String(e.text ?? "").trim())
    .slice(0, 6);
  const icon = (
    ["check", "question", "cross", "number", "dot"].includes(String(item.icon))
      ? item.icon
      : "check"
  ) as Icon;
  const color = toneOf(
    item.tone,
    icon === "question" ? "concern" : icon === "check" ? "positive" : "accent",
  );
  const cardP = sprSec(frame, fps, from, SPRING_IN);
  const ats = inOrder(items.map((e, i) => (typeof e.at === "number" ? e.at : from + 0.35 + i * 0.45)));
  return (
    <Stage item={item} pip="none">
      <div
        style={{
          position: "absolute",
          top: "50%",
          [item.side === "right" ? "right" : "left"]: 90,
          width: 1560,
          transform: `translateY(-50%) scale(${0.9 + 0.1 * cardP})`,
          transformOrigin: item.side === "right" ? "100% 50%" : "0% 50%",
          opacity: Math.min(1, cardP * 1.5),
          fontFamily: theme.font,
        }}
      >
        <BrandCard radius={36} glow={cardP}>
          <div style={{ padding: "56px 68px 44px" }}>
            {title ? (
              <div
                style={{
                  fontSize: fitLine(title, 86, 1420).size,
                  fontWeight: 800,
                  color,
                  letterSpacing: "-0.02em",
                  marginBottom: 14,
                }}
              >
                {title}
              </div>
            ) : null}
            {items.map((e, i) => {
              const at = ats[i];
              const p = sprSec(frame, fps, at, SPRING_POP);
              const badge = sprSec(frame, fps, at + 0.08, {
                damping: 9,
                stiffness: 260,
                mass: 0.6,
              });
              return (
                <div
                  key={i}
                  style={{
                    display: "flex",
                    alignItems: "center",
                    gap: 40,
                    padding: "30px 0",
                    borderTop: i === 0 && !title ? "none" : `2px solid ${RULE}`,
                    opacity: Math.min(1, p * 1.8),
                    transform: `translateX(${(1 - p) * -36}px)`,
                  }}
                >
                  <Badge
                    icon={icon}
                    color={color}
                    n={i + 1}
                    size={86}
                    scale={badge}
                  />
                  <span
                    style={{
                      fontSize: fitLine(e.text, 72, 1280).size,
                      fontWeight: 700,
                      color: INK,
                      letterSpacing: "-0.015em",
                      lineHeight: 1.15,
                    }}
                  >
                    {e.text}
                  </span>
                </div>
              );
            })}
          </div>
        </BrandCard>
      </div>
    </Stage>
  );
};
