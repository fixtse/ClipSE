import React from "react";
import { AbsoluteFill, interpolate } from "remotion";
import { CLAMP, sprSec, Stage, useMotionTime } from "../primitives";
import { SPRING_IN, theme } from "../theme";
import { MotionItem } from "../types";

/**
 * Full-frame terminal / code window (`"type": "scene-code"`): `title` (file name or command),
 * `lines: string[]` (up to 14), optional `language`. Lines type out over the first half of the item.
 */
export const SceneCode: React.FC<{ item: MotionItem }> = ({ item }) => {
  const { frame, fps, t } = useMotionTime();
  const from = item.from as number;
  const to = item.to as number;
  const lines = ((item.lines as string[] | undefined) ?? []).slice(0, 14).map((l) => String(l).slice(0, 90));
  const total = lines.reduce((n, l) => n + l.length, 0) || 1;
  const typeEnd = from + Math.max(0.6, Math.min(4, (to - from) * 0.5));
  const shown = Math.floor(interpolate(t, [from + 0.3, typeEnd], [0, total], CLAMP));
  const p = sprSec(frame, fps, from, SPRING_IN);
  let left = shown;
  return (
    <Stage item={item} pip={(item.pip as "right" | "none" | undefined) ?? "br"}>
      <AbsoluteFill style={{ justifyContent: "center", alignItems: "center" }}>
        <div
          style={{
            width: 1380,
            borderRadius: 22,
            overflow: "hidden",
            background: "#0B0D12",
            border: `1px solid ${theme.surfaceBorder}`,
            boxShadow: theme.shadow,
            opacity: Math.min(1, p * 1.5),
            transform: `translateY(${(1 - p) * 30}px) scale(${0.96 + 0.04 * p})`,
          }}
        >
          <div style={{ display: "flex", alignItems: "center", gap: 10, height: 56, padding: "0 22px", borderBottom: `1px solid ${theme.surfaceBorder}` }}>
            {["#FF5F57", "#FEBC2E", "#28C840"].map((c) => (
              <span key={c} style={{ width: 14, height: 14, borderRadius: 7, background: c }} />
            ))}
            <span style={{ marginLeft: 14, fontFamily: theme.mono, fontSize: 22, color: theme.muted }}>{String(item.title ?? "")}</span>
          </div>
          <div style={{ padding: "28px 36px", fontFamily: theme.mono, fontSize: 34, lineHeight: 1.5, color: "#E6EDF3", minHeight: 200 }}>
            {lines.map((line, i) => {
              const visible = line.slice(0, Math.max(0, left));
              left -= line.length;
              const typing = left < 0 && left + line.length >= 0;
              return (
                <div key={i} style={{ whiteSpace: "pre" }}>
                  <span style={{ color: theme.faint, marginRight: 24 }}>{String(i + 1).padStart(2, " ")}</span>
                  {visible}
                  {typing ? <span style={{ background: theme.accent, opacity: frame % 16 < 8 ? 1 : 0 }}>&nbsp;</span> : null}
                </div>
              );
            })}
          </div>
        </div>
      </AbsoluteFill>
    </Stage>
  );
};
