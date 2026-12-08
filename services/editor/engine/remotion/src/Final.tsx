import React from "react";
import { AbsoluteFill, Audio, CalculateMetadataFunction, Freeze, interpolate, Sequence, Series, staticFile, useCurrentFrame, useVideoConfig } from "remotion";
import { calculateMainMetadata, Main, MainProps } from "./Main";
import { EndScreen } from "./motion/EndScreen";
import { ChapterCardA, ChapterCardB, ChapterCorner, CORNER_SECONDS } from "./motion/chapters";
import { theme } from "./motion/theme";
import { CutWord, sfxUrl } from "./motion/types";

/**
 * Finished long-form video (`Final`): `Main` split at chapter starts with inserted chapter cards
 * (`afterCard` prevents pre-card graphics from bleeding across a chapter card), plus an optional
 * speech-ducked music bed. Gracefully skips SFX/music when `projects/_assets/` is empty.
 */
export type MusicTrack = { file: string; lufs: number; gainDb?: number; label?: string };

export type FinalProps = MainProps & {
  chapterStyle?: "A" | "B" | "C";
  music?: MusicTrack;
  label?: string;
  musicFrom?: number;
  noFadeIn?: boolean;
  noFadeOut?: boolean;
  cardAfter?: boolean;
  segments?: { start: number; end: number }[];
  cards?: { number: number; title: string; sub?: string; art?: string; at: number }[];
  speech?: [number, number][];
  cardSpans?: [number, number][];
  cardFrames?: number;
  endFrames?: number;
  musicExists?: boolean;
};

export const calculateFinalMetadata: CalculateMetadataFunction<FinalProps> = async (args) => {
  const base = await calculateMainMetadata(args as never);
  const props = base.props as FinalProps;
  const fps = base.fps as number;
  const total = base.durationInFrames as number;
  const plan = props.plan;
  const cardFrames = Math.round((plan?.chapterSeconds ?? 2.2) * fps);
  const chapters = (plan?.chapters ?? [])
    .map((c) => ({ number: c.number, title: c.title, sub: c.sub, art: c.art, at: Math.round((c.at as number) * fps) }))
    .sort((a, b) => a.at - b.at);
  // Style "C" (corner titles) inserts nothing: one segment, the titles are overlays (`chapterSeconds` is 0).
  const bounds = cardFrames > 0 ? [0, ...chapters.map((c) => c.at), total] : [0, total];
  const segments = bounds.slice(0, -1).map((s, i) => ({ start: s, end: bounds[i + 1] }));

  const wordsRes = await fetch(staticFile(`${props.project}/out/transcript_cut.json`), { cache: "no-cache" });
  const words: CutWord[] = wordsRes.ok ? (await wordsRes.json()).words : [];
  const shift = (cutSec: number) => cutSec + (chapters.filter((c) => c.at <= cutSec * fps + 0.5).length * cardFrames) / fps;
  const speech: [number, number][] = [];
  for (const w of words) {
    const s = shift(w.start);
    const e = shift(w.end);
    const last = speech[speech.length - 1];
    if (last && s - last[1] < 0.45) last[1] = e;
    else speech.push([s, e]);
  }
  const cardSpans: [number, number][] = cardFrames === 0 ? [] : chapters.map((c, i) => {
    const s = (c.at + i * cardFrames) / fps;
    return [s, s + cardFrames / fps];
  });

  // The end screen after the last word (YouTube's end-screen elements go over it).
  const endFrames = Math.max(0, Math.round((plan?.endScreenSeconds ?? 0) * fps));
  const music = props.music ?? plan?.music;
  let musicExists = false;
  if (music?.file) {
    const mCheck = await fetch(staticFile(music.file), { method: "HEAD" });
    musicExists = mCheck.ok;
  }

  return {
    ...base,
    durationInFrames: total + chapters.length * cardFrames + endFrames,
    props: { ...props, segments, cards: chapters, speech, cardSpans, cardFrames, endFrames, musicExists },
  };
};

const db = (x: number) => Math.pow(10, x / 20);

export const afterCard = <P extends { items: { from: unknown }[] }>(
  plan: P | undefined,
  startFrame: number,
  fps: number,
): P | undefined =>
  plan && startFrame > 0 ? { ...plan, items: plan.items.filter((it) => (it.from as number) * fps >= startFrame - 1) } : plan;

const musicGain = (
  t: number,
  total: number,
  speech: [number, number][],
  cards: [number, number][],
  trackLufs: number,
  gainDb = 0,
  noFadeIn = false,
  noFadeOut = false,
) => {
  const norm = db(-20 - trackLufs + gainDb);
  const inCard = cards.some(([a, b]) => t >= a - 0.1 && t <= b + 0.1);
  if (inCard) return norm * db(-12);
  let duck = 0;
  for (const [a, b] of speech) {
    if (t >= a - 0.15 && t <= b) {
      duck = 1;
      break;
    }
    if (t < a - 0.15) {
      duck = Math.max(duck, interpolate(a - t, [0.15, 0.45], [1, 0], { extrapolateLeft: "clamp", extrapolateRight: "clamp" }));
      break;
    }
    if (t > b) {
      duck = Math.max(duck, interpolate(t - b, [0, 0.6], [1, 0], { extrapolateLeft: "clamp", extrapolateRight: "clamp" }));
    }
  }
  const level = interpolate(duck, [0, 1], [-17, -22]);
  const fadeIn = noFadeIn ? 1 : interpolate(t, [0, 1.5], [0, 1], { extrapolateRight: "clamp" });
  const fadeOut = noFadeOut ? 1 : interpolate(t, [total - 3, total], [1, 0], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });
  return norm * db(level) * fadeIn * fadeOut;
};

export const Final: React.FC<FinalProps> = (props) => {
  const { segments = [], cards = [], cardFrames = 55, endFrames = 0, speech = [], cardSpans = [], sfxLib = {} } = props;
  const lastSeg = segments[segments.length - 1];
  const chapterStyle = props.chapterStyle ?? props.plan?.chapterStyle ?? "A";
  const chapterSfx = props.plan?.chapterSfx ?? "whoosh_transition";
  const layer = props.resolveLayer;
  const visual = !layer || layer === "graphics";
  const hasChapterSfx = Boolean(sfxLib[chapterSfx]) && !props.silent && (!layer || layer === "effects");
  const music = props.music ?? props.plan?.music;
  const { fps, durationInFrames } = useVideoConfig();
  const sfxBase = props.plan?.sfxVolume ?? 0.0155;

  return (
    <AbsoluteFill style={{ background: layer ? "transparent" : "#000" }}>
      <Series>
        {segments.map((sg, i) => (
          <React.Fragment key={i}>
            {i > 0 ? (
              <Series.Sequence durationInFrames={cardFrames}>
                {visual && (chapterStyle === "A" ? (
                  <ChapterCardA
                    number={cards[i - 1].number}
                    title={cards[i - 1].title}
                    sub={cards[i - 1].sub}
                    durationInFrames={cardFrames}
                    backdrop={
                      <Freeze frame={sg.start}>
                        <Main {...props} resolveLayer={undefined} silent />
                      </Freeze>
                    }
                  />
                ) : (
                  <ChapterCardB
                    number={cards[i - 1].number}
                    title={cards[i - 1].title}
                    sub={cards[i - 1].sub}
                    durationInFrames={cardFrames}
                  />
                ))}
                {hasChapterSfx ? (
                  <Sequence from={0} layout="none">
                    <Audio src={sfxUrl(chapterSfx)} volume={sfxBase * 0.9} startFrom={Math.round(0.3 * fps)} />
                  </Sequence>
                ) : null}
              </Series.Sequence>
            ) : null}
            {sg.end > sg.start ? (
              <Series.Sequence durationInFrames={sg.end - sg.start}>
                <Sequence from={-sg.start}>
                  {layer !== "music" ? <Main {...props} plan={afterCard(props.plan, sg.start, fps)} /> : null}
                </Sequence>
              </Series.Sequence>
            ) : null}
          </React.Fragment>
        ))}
        {endFrames > 0 && lastSeg ? (
          <Series.Sequence durationInFrames={endFrames}>
            {visual ? (
              <EndScreen
                backdrop={
                  <Freeze frame={Math.max(0, lastSeg.end - 1)}>
                    <Main {...props} plan={afterCard(props.plan, lastSeg.start, fps)} resolveLayer={undefined} silent />
                  </Freeze>
                }
              />
            ) : null}
          </Series.Sequence>
        ) : null}
      </Series>
      {cardFrames === 0
        ? cards.map((c) => (
            <Sequence key={`ch${c.number}`} from={c.at} durationInFrames={Math.round(CORNER_SECONDS * fps)} layout="none">
              {visual ? <ChapterCorner number={c.number} title={c.title} durationInFrames={Math.round(CORNER_SECONDS * fps)} /> : null}
              {hasChapterSfx ? <Audio src={sfxUrl(chapterSfx)} volume={sfxBase * 0.6} startFrom={Math.round(0.3 * fps)} /> : null}
            </Sequence>
          ))
        : null}
      {music && props.musicExists && !props.silent && (!layer || layer === "music") ? (
        <Audio
          src={staticFile(music.file)}
          startFrom={Math.round((props.musicFrom ?? 0) * fps)}
          volume={(f) =>
            musicGain(
              f / fps,
              durationInFrames / fps,
              speech,
              props.cardAfter ? [...cardSpans, [durationInFrames / fps, durationInFrames / fps + cardFrames / fps]] : cardSpans,
              music.lufs,
              music.gainDb ?? 0,
              props.noFadeIn,
              props.noFadeOut,
            )
          }
        />
      ) : null}
      {props.label ? (
        <div style={{ position: "absolute", top: 28, left: 28, padding: "10px 20px", borderRadius: 14, background: "rgba(0,0,0,0.72)", color: "#fff", fontFamily: theme.font, fontSize: 30, fontWeight: 800 }}>
          {props.label}
        </div>
      ) : null}
    </AbsoluteFill>
  );
};

export const useFinalFrame = () => useCurrentFrame();
