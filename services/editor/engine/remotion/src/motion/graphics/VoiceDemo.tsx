import React from "react";
import { AbsoluteFill, Img, interpolate, staticFile } from "remotion";
import { CLAMP, fitLine, inOrder, sprSec, Stage, useMotionTime } from "../primitives";
import { ACCENT_RGB, SPRING_IN, SPRING_POP, theme } from "../theme";
import { MotionItem } from "../types";

type Step = { say: string; src: string; aspect?: number; caption?: string; at?: number };

const COL_W = 380;
const GAP = 44;
const SCREEN_H = 520;
const BUBBLE_H = 128;

/** Three bars that bounce while a command is being "heard", then settle. */
const Waves: React.FC<{ t: number; at: number; color: string }> = ({ t, at, color }) => {
  const live = interpolate(t, [at, at + 0.15, at + 1.0, at + 1.3], [0, 1, 1, 0], CLAMP);
  return (
    <div style={{ display: "flex", alignItems: "center", gap: 5, height: 30, marginRight: 14 }}>
      {[0, 1, 2].map((i) => {
        const h = 8 + live * (10 + 12 * Math.abs(Math.sin(t * 11 + i * 1.7)));
        return <div key={i} style={{ width: 6, height: h, borderRadius: 3, background: color }} />;
      })}
    </div>
  );
};

/**
 * Voice commands driving the panel (`"type": "scene-voice"`): a `title`, an optional `sub` line and 2-4 `steps`
 * (`{ say, image, caption?, at? }`). At each step's word anchor the spoken command pops up in a speech bubble, typed
 * out as it is heard, and the screen it opens rises underneath with a glow, its `caption` below. The step being
 * spoken is lifted and lit; the earlier ones stay on screen, dimmed.
 */
export const VoiceDemo: React.FC<{ item: MotionItem }> = ({ item }) => {
  const { frame, fps, t } = useMotionTime();
  const from = item.from as number;
  const to = item.to as number;
  const title = String(item.title ?? "");
  const sub = String(item.sub ?? "");
  const steps = ((item.steps as Step[] | undefined) ?? []).filter((s) => s.src).slice(0, 4);
  const n = Math.max(1, steps.length);
  const span = Math.max(0.6, (to - from - 0.9) / n);
  const ats = inOrder(steps.map((s, i) => (typeof s.at === "number" ? s.at : from + 0.6 + i * span)), 0.6);
  const titleP = sprSec(frame, fps, from, SPRING_IN);
  const totalW = n * COL_W + (n - 1) * GAP;
  const active = ats.reduce((a, at, i) => (t >= at ? i : a), -1);
  return (
    <Stage item={item} pip={(item.pip as "br" | "tr" | "none" | undefined) ?? "none"}>
      <AbsoluteFill style={{ fontFamily: theme.font, alignItems: "center" }}>
        <div
          style={{
            marginTop: 70,
            fontSize: fitLine(title, 84, 1500).size,
            fontWeight: 800,
            letterSpacing: "-0.03em",
            color: theme.text,
            opacity: Math.min(1, titleP * 1.4),
            transform: `translateY(${(1 - titleP) * 24}px)`,
          }}
        >
          {title}
        </div>
        {sub ? (
          <div
            style={{
              marginTop: 10,
              fontSize: fitLine(sub, 34, 1500).size,
              color: theme.muted,
              opacity: interpolate(t, [from + 0.2, from + 0.6], [0, 1], CLAMP),
            }}
          >
            {sub}
          </div>
        ) : null}
        <div style={{ position: "absolute", top: sub ? 250 : 210, left: (1920 - totalW) / 2, width: totalW, height: 800 }}>
          {steps.map((s, i) => {
            const at = ats[i];
            const bubble = sprSec(frame, fps, at, SPRING_POP);
            const screen = sprSec(frame, fps, at + 0.45, SPRING_IN);
            const typed = Math.round(interpolate(t, [at + 0.05, at + 0.05 + Math.max(0.5, s.say.length * 0.035)], [0, s.say.length], CLAMP));
            const isActive = i === active;
            const lift = interpolate(t, [at + 0.3, at + 0.6], [0, 1], CLAMP) * (isActive ? 1 : 0);
            const dim = i < active ? 0.62 : 1;
            const glow = isActive ? interpolate(t, [at + 0.45, at + 0.8, at + 1.8], [0, 1, 0.45], CLAMP) : 0;
            const aspect = Number(s.aspect ?? 0.6667) || 0.6667;
            const fit = aspect > COL_W / SCREEN_H ? { width: COL_W, height: COL_W / aspect } : { width: SCREEN_H * aspect, height: SCREEN_H };
            const sayFit = fitLine(`"${s.say}"`, 36, COL_W - 100);
            return (
              <div
                key={i}
                style={{
                  position: "absolute",
                  left: i * (COL_W + GAP),
                  top: 0,
                  width: COL_W,
                  display: "flex",
                  flexDirection: "column",
                  alignItems: "center",
                  opacity: dim,
                  transform: `translateY(${-14 * lift}px) scale(${1 + 0.035 * lift})`,
                }}
              >
                <div
                  style={{
                    position: "relative",
                    width: COL_W,
                    height: BUBBLE_H,
                    boxSizing: "border-box",
                    padding: "0 26px",
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "center",
                    borderRadius: 30,
                    background: `rgba(${ACCENT_RGB}, ${0.18 + 0.2 * glow})`,
                    border: `3px solid ${theme.accent}`,
                    boxShadow: `0 0 ${30 * glow}px rgba(${ACCENT_RGB}, 0.7)`,
                    opacity: Math.min(1, bubble * 1.6),
                    transform: `translateY(${(1 - bubble) * 30}px) scale(${0.8 + 0.2 * bubble})`,
                  }}
                >
                  <Waves t={t} at={at} color={theme.accent} />
                  <div style={{ fontSize: sayFit.size, fontWeight: 600, color: theme.text, lineHeight: 1.2, textAlign: "center" }}>
                    “{s.say.slice(0, typed)}
                    <span style={{ opacity: typed >= s.say.length ? 1 : 0 }}>”</span>
                  </div>
                  <div
                    style={{
                      position: "absolute",
                      bottom: -16,
                      left: COL_W / 2 - 14,
                      width: 28,
                      height: 28,
                      background: theme.accent,
                      clipPath: "polygon(0 0, 100% 0, 50% 60%)",
                    }}
                  />
                </div>
                <div
                  style={{
                    marginTop: 36,
                    height: SCREEN_H,
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "center",
                    opacity: Math.min(1, screen * 1.5),
                    transform: `translateY(${(1 - screen) * 70}px) scale(${0.9 + 0.1 * screen})`,
                  }}
                >
                  <div
                    style={{
                      padding: 10,
                      borderRadius: 34,
                      background: "#0B0D12",
                      border: "2px solid rgba(255,255,255,0.14)",
                      boxShadow: `0 30px 60px rgba(0,0,0,0.5), 0 0 ${50 * glow}px rgba(${ACCENT_RGB}, ${0.8 * glow})`,
                    }}
                  >
                    <Img src={staticFile(s.src)} style={{ display: "block", width: fit.width - 20, height: fit.height - 20, borderRadius: 24 }} />
                  </div>
                </div>
                {s.caption ? (
                  <div
                    style={{
                      marginTop: 26,
                      fontSize: fitLine(s.caption, 38, COL_W + GAP - 10).size,
                      fontWeight: 600,
                      whiteSpace: "nowrap",
                      color: theme.text,
                      opacity: interpolate(t, [at + 0.7, at + 1.0], [0, 1], CLAMP),
                    }}
                  >
                    {s.caption}
                  </div>
                ) : null}
              </div>
            );
          })}
        </div>
      </AbsoluteFill>
    </Stage>
  );
};
