import React from "react";
import { Img, interpolate, staticFile } from "remotion";
import { CLAMP, fitLine, sprSec, Stage, useMotionTime } from "../primitives";
import { SPRING_IN, SPRING_POP, theme } from "../theme";
import { MotionItem } from "../types";

/** Internal (pre-Stage-scale) box the product fits in: the side Stage scales it to ~0.42 of the frame. */
const BOX_W = 1500;
const BOX_H = 1500;
/** White outline around the cut-out, in internal pixels (~6 px on a 1080p frame). */
const OUTLINE = 14;

/** A solid outline that follows a transparent PNG's shape: the image's own silhouette shadowed in 8 directions. */
const outline = (w: number, color: string) =>
  [0, 45, 90, 135, 180, 225, 270, 315]
    .map((deg) => {
      const r = (deg * Math.PI) / 180;
      return `drop-shadow(${(Math.cos(r) * w).toFixed(1)}px ${(Math.sin(r) * w).toFixed(1)}px 0 ${color})`;
    })
    .join(" ");

/**
 * A product beside the speaker (`"type": "product"`): the project image `src` (usually a transparent cut-out of the
 * device, `aspect` width / height) floating with a white outline and a soft shadow, no card, with the product `name`
 * and an optional `sub` line under it. For the moment a device, product or brand is named.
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
  const pop = sprSec(frame, fps, from, SPRING_POP);
  const text = sprSec(frame, fps, from + 0.18, SPRING_IN);
  // A slow drift while it is on screen keeps the still photo alive.
  const drift = interpolate(t, [from, to + 0.3], [0, 1], CLAMP);
  const textH = (name ? 150 : 0) + (sub ? 90 : 0);
  // A logo (`logo`, detected from the image) is a mark, not a device: about half the size of a product photo.
  const scale = item.logo ? 0.5 : 1;
  const maxH = (BOX_H - textH) * scale;
  const maxW = BOX_W * scale;
  const fit = aspect > maxW / maxH ? { width: maxW, height: maxW / aspect } : { width: maxH * aspect, height: maxH };
  const side = item.side === "right" ? "right" : "left";
  const textShadow = "0 4px 18px rgba(0,0,0,0.55), 0 2px 4px rgba(0,0,0,0.6)";
  return (
    <Stage item={item} pip="none">
      <div
        style={{
          position: "absolute",
          top: "50%",
          [side]: 110,
          width: BOX_W,
          height: BOX_H,
          transform: "translateY(-50%)",
          display: "flex",
          flexDirection: "column",
          alignItems: "center",
          justifyContent: "center",
          fontFamily: theme.font,
        }}
      >
        <Img
          src={staticFile(src)}
          style={{
            ...fit,
            objectFit: "contain",
            filter: `${outline(OUTLINE, "#FFFFFF")} drop-shadow(0 30px 40px rgba(0,0,0,0.45))`,
            opacity: Math.min(1, pop * 1.6),
            transform: `translateY(${(1 - pop) * 60 - 18 * drift}px) scale(${(0.82 + 0.18 * pop) * (1 + 0.04 * drift)}) rotate(${(1 - pop) * (side === "right" ? 6 : -6)}deg)`,
          }}
        />
        {name ? (
          <div
            style={{
              marginTop: 50,
              fontSize: fitLine(name, 110, BOX_W).size,
              fontWeight: 900,
              color: "#FFFFFF",
              letterSpacing: "-0.02em",
              lineHeight: 1.05,
              textAlign: "center",
              textShadow,
              opacity: text,
              transform: `translateY(${(1 - text) * 24}px)`,
            }}
          >
            {name}
          </div>
        ) : null}
        {sub ? (
          <div
            style={{
              marginTop: 12,
              fontSize: fitLine(sub, 64, BOX_W).size,
              fontWeight: 700,
              color: "#F4F4F5",
              textAlign: "center",
              textShadow,
              opacity: text,
            }}
          >
            {sub}
          </div>
        ) : null}
        {name ? (
          <div
            style={{
              marginTop: 26,
              height: 14,
              width: 240 * text,
              borderRadius: 7,
              background: theme.accentGrad,
              boxShadow: "0 4px 14px rgba(0,0,0,0.4)",
            }}
          />
        ) : null}
      </div>
    </Stage>
  );
};
