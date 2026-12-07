import React from "react";
import { Img, interpolate, staticFile } from "remotion";
import { CLAMP, fitLine, sprSec, Stage, useMotionTime } from "../primitives";
import { SPRING_IN, theme } from "../theme";
import { MotionItem } from "../types";
import { BrandCard, INK, INK_MUTED } from "./cards";

const CARD_W = 1560;
const PAD = 60;
const PHOTO_H = 1180;

/**
 * A product beside the speaker (`"type": "product"`): the project image `src` (a product photo or brand logo, `aspect`
 * width / height) on a light panel, with the product `name` and an optional `sub` line under it. For the moment a
 * device, product or brand is named.
 */
export const ProductCard: React.FC<{ item: MotionItem }> = ({ item }) => {
  const { frame, fps, t } = useMotionTime();
  const from = item.from as number;
  const to = item.to as number;
  const src = String(item.src ?? "");
  if (!src) return null;
  const name = String(item.name ?? "");
  const sub = String(item.sub ?? "");
  const aspect = Number(item.aspect ?? 1) || 1;
  const cardP = sprSec(frame, fps, from, SPRING_IN);
  const photoP = sprSec(frame, fps, from + 0.12, SPRING_IN);
  // A slow push-in while it is on screen keeps the still photo alive.
  const push = interpolate(t, [from, to + 0.3], [1, 1.06], CLAMP);
  const innerW = CARD_W - 2 * PAD;
  const fit = aspect > innerW / PHOTO_H ? { width: innerW - 80, height: (innerW - 80) / aspect } : { width: (PHOTO_H - 80) * aspect, height: PHOTO_H - 80 };
  return (
    <Stage item={item} pip="none">
      <div
        style={{
          position: "absolute",
          top: "50%",
          [item.side === "right" ? "right" : "left"]: 90,
          width: CARD_W,
          transform: `translateY(-50%) scale(${0.9 + 0.1 * cardP})`,
          transformOrigin: item.side === "right" ? "100% 50%" : "0% 50%",
          opacity: Math.min(1, cardP * 1.5),
          fontFamily: theme.font,
        }}
      >
        <BrandCard radius={40} glow={cardP}>
          <div style={{ padding: PAD }}>
            <div
              style={{
                height: PHOTO_H,
                borderRadius: 28,
                background: "#F4F4F5",
                overflow: "hidden",
                display: "flex",
                alignItems: "center",
                justifyContent: "center",
              }}
            >
              <Img
                src={staticFile(src)}
                style={{
                  ...fit,
                  objectFit: "contain",
                  opacity: Math.min(1, photoP * 1.4),
                  transform: `scale(${(0.92 + 0.08 * photoP) * push})`,
                }}
              />
            </div>
            {name ? (
              <div style={{ marginTop: 44, fontSize: fitLine(name, 96, innerW).size, fontWeight: 900, color: INK, letterSpacing: "-0.02em", lineHeight: 1.05 }}>
                {name}
              </div>
            ) : null}
            {sub ? (
              <div style={{ marginTop: 14, fontSize: fitLine(sub, 60, innerW).size, fontWeight: 600, color: INK_MUTED }}>{sub}</div>
            ) : null}
            {name ? <div style={{ marginTop: 28, height: 14, width: 240, borderRadius: 7, background: theme.accentGrad }} /> : null}
          </div>
        </BrandCard>
      </div>
    </Stage>
  );
};
