/**
 * Live preview of an edit (`Final` with the 720p proxies) in the browser through `@remotion/player`, so the plan can be
 * edited and seen without rendering. Built to `player-dist/preview.js` (`npm run build:player`) and served by the
 * editor service; the host page sets, before loading this script:
 *  - `window.__EDITOR_PREVIEW__ = {project, proxy}`: the edit id (the folder under the public dir) and whether to play
 *    the 720p proxies (made by the build) instead of the full-size cut;
 *  - `window.remotion_staticBase`: the URL `staticFile()` paths are served from;
 *  - `globalThis.__REMOTION_ENV__`: the theme (`REMOTION_ACCENT`, `REMOTION_ACCENT2`, `REMOTION_FONT`).
 *
 * Talks to its parent window (same origin only) with `postMessage`:
 *  - in:  `{type: "seek", t}`, `{type: "play"}`, `{type: "pause"}`, `{type: "reload"}` (re-reads plan + layout, keeps the time)
 *  - out: `{type: "ready", fps, durationS, timeline}`, `{type: "time", t, playing}`, `{type: "error", message}`
 * `timeline` maps the resolved plan to the final video's seconds (chapter cards included), plus what is needed to map a
 * time back to a spoken word (`words`, `chapters`, `cardS`).
 */
import React, { useCallback, useEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import { Player, PlayerRef } from "@remotion/player";
import { staticFile } from "remotion";
import { calculateFinalMetadata, Final, FinalProps } from "../Final";
import type { CutWord } from "../lib/edl";

type Config = { project: string; proxy?: boolean };
const config = (window as unknown as { __EDITOR_PREVIEW__: Config })
  .__EDITOR_PREVIEW__;

type Loaded = { props: FinalProps; fps: number; durationInFrames: number };

export type TimelineEntry =
  | {
      kind: "graphic";
      id: string;
      type: string;
      from: number;
      to: number;
      label: string;
    }
  | { kind: "chapter"; index: number; title: string; from: number; to: number }
  | {
      kind: "broll";
      id: string;
      style: string;
      from: number;
      to: number;
      label: string;
    };

const post = (message: Record<string, unknown>) => {
  if (window.parent !== window)
    window.parent.postMessage(
      { source: "editor-preview", ...message },
      window.location.origin,
    );
};

/** The first readable text of a graphic, for its label on the timeline. */
const labelOf = (item: Record<string, unknown>): string => {
  for (const key of [
    "title",
    "text",
    "headline",
    "label",
    "name",
    "quote",
    "value",
  ]) {
    const v = item[key];
    if (typeof v === "string" && v.trim()) return v.trim();
  }
  for (const key of ["lines", "items", "steps", "points"]) {
    const v = item[key];
    if (Array.isArray(v)) {
      const first = v.find(
        (x) =>
          typeof x === "string" ||
          (x && typeof (x as { text?: unknown }).text === "string"),
      );
      if (first)
        return typeof first === "string"
          ? first
          : String((first as { text: string }).text);
    }
  }
  return String(item.type ?? "graphic");
};

/** b-roll pieces whose prepared clip is not there yet (prepared at the next draft render) are left out. */
const presentBrolls = async (props: FinalProps) => {
  const brolls = props.layout?.brolls ?? [];
  if (!brolls.length) return props;
  const ok = await Promise.all(
    brolls.map((b) =>
      fetch(staticFile(`${props.project}/${b.src}`), { method: "HEAD" })
        .then((r) => r.ok)
        .catch(() => false),
    ),
  );
  return {
    ...props,
    layout: { ...props.layout!, brolls: brolls.filter((_, i) => ok[i]) },
  };
};

const load = async (): Promise<Loaded> => {
  const input = {
    project: config.project,
    motionFile: "motion.json",
    proxy: config.proxy !== false,
  } satisfies FinalProps;
  const meta = await calculateFinalMetadata({
    props: input,
    defaultProps: input,
    abortSignal: new AbortController().signal,
    compositionId: "Final",
    isRendering: false,
  } as never);
  const props = await presentBrolls(meta.props as FinalProps);
  return {
    props,
    fps: meta.fps as number,
    durationInFrames: meta.durationInFrames as number,
  };
};

const timelineOf = async ({ props, fps, durationInFrames }: Loaded) => {
  const cardFrames = props.cardFrames ?? 0;
  const cards = props.cards ?? [];
  /** Cut-timeline seconds -> final seconds (every chapter card before it adds its length). */
  const shift = (s: number) =>
    s + (cards.filter((c) => c.at <= s * fps + 0.5).length * cardFrames) / fps;
  const entries: TimelineEntry[] = [];
  for (const item of props.plan?.items ?? []) {
    const it = item as unknown as Record<string, unknown> & {
      from: number;
      to: number;
    };
    entries.push({
      kind: "graphic",
      id: String(it.id ?? ""),
      type: String(it.type ?? ""),
      from: shift(it.from),
      to: shift(it.to),
      label: labelOf(it),
    });
  }
  cards.forEach((c, i) => {
    const from = (c.at + i * cardFrames) / fps;
    entries.push({
      kind: "chapter",
      index: i,
      title: c.title,
      from,
      to: from + cardFrames / fps,
    });
  });
  const groups = new Map<
    string,
    { style: string; from: number; to: number; note: string }
  >();
  for (const b of props.layout?.brolls ?? []) {
    const id = String(b.group ?? b.src);
    const g = groups.get(id);
    if (g) {
      g.from = Math.min(g.from, b.from);
      g.to = Math.max(g.to, b.to);
    } else
      groups.set(id, {
        style: b.style ?? "cover",
        from: b.from,
        to: b.to,
        note: b.note ?? "",
      });
  }
  for (const [id, g] of groups)
    entries.push({
      kind: "broll",
      id,
      style: g.style,
      from: shift(g.from),
      to: shift(g.to),
      label: g.note || id,
    });

  const res = await fetch(
    staticFile(`${props.project}/out/transcript_cut.json`),
  );
  const words: CutWord[] = res.ok
    ? ((await res.json()) as { words: CutWord[] }).words
    : [];
  return {
    fps,
    durationS: durationInFrames / fps,
    timeline: entries.sort((a, b) => a.from - b.from),
    words: words.map((w) => ({
      i: w.src_i,
      s: Math.round(w.start * 1000) / 1000,
      e: Math.round(w.end * 1000) / 1000,
    })),
    chapters: cards.map((c) => c.at / fps),
    cardS: cardFrames / fps,
  };
};

const App: React.FC = () => {
  const ref = useRef<PlayerRef>(null);
  const [loaded, setLoaded] = useState<Loaded | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [version, setVersion] = useState(0);
  const resume = useRef<{ frame: number; playing: boolean } | null>(null);

  const refresh = useCallback(async () => {
    try {
      const next = await load();
      setLoaded(next);
      setError(null);
      setVersion((v) => v + 1);
      post({ type: "ready", ...(await timelineOf(next)) });
    } catch (e) {
      const message = e instanceof Error ? e.message : String(e);
      setError(message);
      post({ type: "error", message });
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  useEffect(() => {
    const onMessage = (event: MessageEvent) => {
      if (
        event.origin !== window.location.origin ||
        event.source !== window.parent
      )
        return;
      const data = event.data as { type?: string; t?: number };
      const player = ref.current;
      if (data.type === "reload") {
        resume.current = player
          ? { frame: player.getCurrentFrame(), playing: player.isPlaying() }
          : null;
        void refresh();
      } else if (
        data.type === "seek" &&
        player &&
        loaded &&
        typeof data.t === "number"
      ) {
        player.seekTo(
          Math.max(
            0,
            Math.min(
              loaded.durationInFrames - 1,
              Math.round(data.t * loaded.fps),
            ),
          ),
        );
      } else if (data.type === "play") player?.play();
      else if (data.type === "pause") player?.pause();
    };
    window.addEventListener("message", onMessage);
    return () => window.removeEventListener("message", onMessage);
  }, [loaded, refresh]);

  // Report the playhead (throttled to ~8 updates a second) and restore it after a reload.
  useEffect(() => {
    const player = ref.current;
    if (!player || !loaded) return;
    if (resume.current) {
      player.seekTo(
        Math.min(loaded.durationInFrames - 1, resume.current.frame),
      );
      if (resume.current.playing) player.play();
      resume.current = null;
    }
    let last = 0;
    const send = () =>
      post({
        type: "time",
        t: player.getCurrentFrame() / loaded.fps,
        playing: player.isPlaying(),
      });
    const onFrame = () => {
      const now = performance.now();
      if (now - last > 120) {
        last = now;
        send();
      }
    };
    player.addEventListener("frameupdate", onFrame);
    player.addEventListener("seeked", send);
    player.addEventListener("play", send);
    player.addEventListener("pause", send);
    send();
    return () => {
      player.removeEventListener("frameupdate", onFrame);
      player.removeEventListener("seeked", send);
      player.removeEventListener("play", send);
      player.removeEventListener("pause", send);
    };
  }, [loaded, version]);

  if (error && !loaded)
    return <div className="msg">Could not load the preview: {error}</div>;
  if (!loaded) return <div className="msg">Loading the preview…</div>;
  return (
    <Player
      key={version}
      ref={ref}
      component={Final}
      inputProps={loaded.props}
      durationInFrames={loaded.durationInFrames}
      fps={loaded.fps}
      compositionWidth={1920}
      compositionHeight={1080}
      controls
      clickToPlay
      doubleClickToFullscreen
      spaceKeyToPlayOrPause
      showVolumeControls
      allowFullscreen
      acknowledgeRemotionLicense
      style={{ width: "100%", height: "100%" }}
    />
  );
};

createRoot(document.getElementById("root")!).render(<App />);
