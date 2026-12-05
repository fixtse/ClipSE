import React from "react";
import { interpolate } from "remotion";
import { CLAMP, fitLine, sprSec, Stage, useMotionTime } from "../primitives";
import { SPRING_IN, SPRING_POP, theme } from "../theme";
import { MotionItem } from "../types";
import { Badge, BOARD_BG, BrandCard, Icon, INK, RULE, toneOf } from "./cards";

type Entry = { text: string; at?: number };
type Column = {
  title?: string;
  tone?: string;
  icon?: string;
  label?: string;
  items?: Entry[];
};

const ICONS: Icon[] = ["check", "question", "cross", "number", "dot"];

/**
 * Full-frame board (`"type": "scene-board"`): 1-2 `columns: [{title, tone, icon, label?, items: [{text, at?}]}]` of
 * cards whose items pop in as they are said, plus (`tally: true`, default with two columns) a score card on top that
 * counts each column's items as they appear (`label` names its counter, e.g. "A FAVOR" / "PREOCUPA").
 * For pros vs cons, for vs against, works vs worries.
 */
export const SceneBoard: React.FC<{ item: MotionItem }> = ({ item }) => {
  const { frame, fps, t } = useMotionTime();
  const from = item.from as number;
  const columns = ((item.columns as Column[] | undefined) ?? []).slice(0, 2);
  const showTally = item.tally !== false && columns.length === 2;
  const tallyP = sprSec(frame, fps, from + 0.1, SPRING_IN);

  // When every item appears: its own `at`, or staggered (both columns interleaved).
  const times = columns.map((c, ci) =>
    (c.items ?? [])
      .slice(0, 5)
      .map((e, i) =>
        typeof e.at === "number"
          ? e.at
          : from + 0.5 + (i * columns.length + ci) * 0.42,
      ),
  );
  return (
    <Stage item={item} pip="none" background={BOARD_BG}>
      <div style={{ position: "absolute", inset: 0, fontFamily: theme.font }}>
        {showTally ? (
          <div
            style={{
              position: "absolute",
              left: "50%",
              top: 90,
              transform: `translateX(-50%) translateY(${(1 - tallyP) * -30}px)`,
              opacity: Math.min(1, tallyP * 1.5),
            }}
          >
            <BrandCard radius={30} glow={tallyP}>
              <div
                style={{
                  display: "flex",
                  alignItems: "center",
                  gap: 56,
                  padding: "26px 60px 22px",
                }}
              >
                {columns.map((c, ci) => {
                  const count = times[ci]!.filter((at) => t >= at).length;
                  const last = Math.max(
                    -1,
                    ...times[ci]!.filter((at) => t >= at),
                  );
                  const bump =
                    last >= 0
                      ? interpolate(
                          t,
                          [last, last + 0.12, last + 0.4],
                          [1, 1.22, 1],
                          CLAMP,
                        )
                      : 1;
                  const color = toneOf(
                    c.tone,
                    ci === 0 ? "positive" : "concern",
                  );
                  return (
                    <React.Fragment key={ci}>
                      {ci === 1 ? (
                        <span
                          style={{
                            width: 16,
                            height: 16,
                            borderRadius: "50%",
                            background: "#475569",
                          }}
                        />
                      ) : null}
                      <div style={{ textAlign: "center", minWidth: 180 }}>
                        <div
                          style={{
                            fontSize: 28,
                            fontWeight: 800,
                            letterSpacing: "0.12em",
                            color,
                            textTransform: "uppercase",
                          }}
                        >
                          {c.label ?? c.title ?? ""}
                        </div>
                        <div
                          style={{
                            fontSize: 132,
                            fontWeight: 900,
                            lineHeight: 1,
                            color,
                            transform: `scale(${bump})`,
                          }}
                        >
                          {count}
                        </div>
                      </div>
                    </React.Fragment>
                  );
                })}
              </div>
            </BrandCard>
          </div>
        ) : null}
        <div
          style={{
            position: "absolute",
            left: 110,
            right: 110,
            top: showTally ? 430 : 200,
            display: "flex",
            gap: 64,
            alignItems: "flex-start",
            justifyContent: "center",
          }}
        >
          {columns.map((c, ci) => {
            const color = toneOf(c.tone, ci === 0 ? "positive" : "concern");
            const icon = (
              ICONS.includes(c.icon as Icon)
                ? c.icon
                : ci === 0
                  ? "check"
                  : "question"
            ) as Icon;
            const first = times[ci]![0] ?? from + 0.3;
            const cardP = sprSec(
              frame,
              fps,
              Math.min(first - 0.15, from + 0.25 + ci * 0.15),
              SPRING_IN,
            );
            return (
              <div
                key={ci}
                style={{
                  flex: 1,
                  maxWidth: 820,
                  opacity: Math.min(1, cardP * 1.5),
                  transform: `translateY(${(1 - cardP) * 40}px)`,
                }}
              >
                <BrandCard radius={32} glow={cardP}>
                  <div style={{ padding: "40px 48px 26px" }}>
                    {c.title ? (
                      <div
                        style={{
                          fontSize: fitLine(c.title, 50, 720).size,
                          fontWeight: 800,
                          color,
                          letterSpacing: "-0.01em",
                          marginBottom: 10,
                        }}
                      >
                        {c.title}
                      </div>
                    ) : null}
                    {(c.items ?? []).slice(0, 5).map((e, i) => {
                      const at = times[ci]![i]!;
                      const p = sprSec(frame, fps, at, SPRING_POP);
                      const badge = sprSec(frame, fps, at + 0.06, {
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
                            gap: 24,
                            padding: "18px 0",
                            borderTop: `2px solid ${RULE}`,
                            opacity: Math.min(1, p * 1.8),
                            transform: `translateX(${(1 - p) * -26}px)`,
                          }}
                        >
                          <Badge
                            icon={icon}
                            color={color}
                            n={i + 1}
                            size={52}
                            scale={badge}
                          />
                          <span
                            style={{
                              fontSize: fitLine(e.text, 42, 640).size,
                              fontWeight: 700,
                              color: INK,
                              lineHeight: 1.18,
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
            );
          })}
        </div>
      </div>
    </Stage>
  );
};
