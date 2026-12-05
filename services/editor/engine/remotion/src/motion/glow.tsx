import React from "react";
import { GLOW_GRADIENT } from "./theme";

/**
 * A rounded frame with a neon-style glow: a blurred gradient haze bleeding out of the edges (violet to accent),
 * a thin bright gradient rim and a faint inner highlight. Fills its positioned parent; `intensity` (0-1) fades the
 * glow with enter/exit animations.
 */
export const GlowFrame: React.FC<{ radius: number; intensity?: number; children: React.ReactNode }> = ({
  radius,
  intensity = 1,
  children,
}) => (
  <div style={{ position: "absolute", inset: 0 }}>
    <div
      style={{
        position: "absolute",
        inset: -10,
        borderRadius: radius + 10,
        background: GLOW_GRADIENT,
        filter: "blur(26px)",
        opacity: 0.75 * intensity,
      }}
    />
    <div
      style={{
        position: "absolute",
        inset: -2,
        borderRadius: radius + 2,
        background: GLOW_GRADIENT,
        opacity: 0.9 * intensity,
      }}
    />
    <div style={{ position: "absolute", inset: 0, borderRadius: radius, overflow: "hidden", background: "#09090B" }}>
      {children}
      <div style={{ position: "absolute", inset: 0, borderRadius: radius, boxShadow: "inset 0 0 0 1px rgba(255,255,255,0.14)" }} />
    </div>
  </div>
);
