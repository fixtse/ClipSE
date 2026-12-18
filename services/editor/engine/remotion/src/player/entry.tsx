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

/** `source`: play the cut from the whole recording (`out/proxy/source.mp4`, version `sourceVersion`). */
type Config = { project: string; proxy?: boolean; version?: number; source?: boolean; sourceVersion?: number; screenSource?: boolean };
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

/** b-roll pieces (and their music) whose prepared clip is not there yet (prepared at the next draft render) are left out. */
const presentBrolls = async (props: FinalProps) => {
  const brolls = props.layout?.brolls ?? [];
  const audioClips = props.layout?.audioClips ?? [];
  if (!brolls.length && !audioClips.length) return props;
  const present = (items: readonly { src: string }[]) => Promise.all(
    items.map((b) =>
      fetch(staticFile(`${props.project}/${b.src}`), { method: "HEAD" })
        .then((r) => r.ok)
        .catch(() => false),
    ),
  );
  const [ok, audioOk] = await Promise.all([present(brolls), present(audioClips)]);
  return {
    ...props,
    layout: { ...props.layout!, brolls: brolls.filter((_, i) => ok[i]), audioClips: audioClips.filter((_, i) => audioOk[i]) },
  };
};


/**
 * The preview's copy of a proxy video, downloaded once per build and kept in the browser (Cache API), so playing and
 * seeking never wait on the network. Older builds of the same edit are dropped. Falls back to an in-memory download
 * where the Cache API is unavailable (plain http), and to streaming if even that fails.
 */
const PIECE = 8 * 1024 * 1024;
/** Why the downloaded preview could not be kept (private window, storage full), shown over the player. */
let keepFailed: string | null = null;

/**
 * Fetches a file in 8 MB byte ranges, four at a time: the size comes from the first range's `Content-Range` (proxies
 * may drop `Content-Length`), and parallel pieces fill a long-distance link far better than one stream.
 */
const downloadInPieces = async (url: string, onProgress: (got: number, total: number) => void): Promise<Blob> => {
  const range = async (from: number) => {
    // Its own URL and no HTTP cache: Chrome would otherwise queue it behind the <video> element's stream of the same
    // URL (one writer per cache entry), and the copy is kept in the Cache API anyway.
    const res = await fetch(`${url}&dl=1`, { cache: "no-store", headers: { Range: `bytes=${from}-${from + PIECE - 1}` } });
    if (!res.ok) throw new Error(String(res.status));
    return res;
  };
  const first = await range(0);
  const total = Number(first.headers.get("content-range")?.split("/")[1]);
  if (first.status !== 206 || !total) return first.blob();
  const parts: Blob[] = new Array<Blob>(Math.ceil(total / PIECE));
  let got = 0;
  const read = async (i: number, res: Response) => {
    const reader = res.body!.getReader();
    const chunks: Uint8Array[] = [];
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      chunks.push(value);
      got += value.length;
      tick();
    }
    parts[i] = new Blob(chunks as BlobPart[]);
  };
  const tick = () => {
    onProgress(got, total);
  };
  await read(0, first);
  let next = 1;
  const worker = async () => {
    while (next < parts.length) {
      const i = next++;
      await read(i, await range(i * PIECE));
    }
  };
  await Promise.all([worker(), worker(), worker(), worker()]);
  return new Blob(parts, { type: "video/mp4" });
};

/**
 * The preview proxies kept in this browser (IndexedDB, which works on plain http too, unlike the Cache API), one
 * entry per file path holding its build version (`?v=`): a new build replaces the old copy. Shared with the
 * videoManager QA player (same origin, database and keys).
 */
const DB = "editor-preview-media";
const STORE = "videos";
const openDb = () =>
  new Promise<IDBDatabase>((resolve, reject) => {
    const r = indexedDB.open(DB, 1);
    r.onupgradeneeded = () => r.result.createObjectStore(STORE);
    r.onsuccess = () => resolve(r.result);
    r.onerror = () => reject(r.error);
  });
const inStore = <T,>(mode: IDBTransactionMode, run: (s: IDBObjectStore) => IDBRequest) =>
  openDb().then(
    (db) =>
      new Promise<T>((resolve, reject) => {
        const tx = db.transaction(STORE, mode);
        const req = run(tx.objectStore(STORE));
        tx.oncomplete = () => {
          db.close();
          resolve(req.result as T);
        };
        tx.onerror = tx.onabort = () => {
          db.close();
          reject(tx.error ?? new Error("IndexedDB transaction failed"));
        };
      }),
  );
const keyOf = (url: string) => {
  const u = new URL(url, location.href);
  return { path: u.pathname, v: u.searchParams.get("v") ?? "" };
};
const keptCopy = async (url: string): Promise<Blob | null> => {
  const { path, v } = keyOf(url);
  const row = await inStore<{ v: string; blob: Blob } | undefined>("readonly", (s) => s.get(path));
  return row && row.v === v ? row.blob : null;
};
const keepCopy = (url: string, blob: Blob) => {
  const { path, v } = keyOf(url);
  return inStore<unknown>("readwrite", (s) => s.put({ v, blob }, path));
};

const localCopy = async (rel: string, onProgress: (got: number, total: number) => void, version = config.version ?? 0): Promise<string> => {
  const url = `${staticFile(`${config.project}/${rel}`)}?v=${version}`;
  try {
    const hit = await keptCopy(url);
    if (hit) return URL.createObjectURL(hit);
  } catch (e) {
    keepFailed = `browser storage unavailable (${e instanceof Error ? e.message : String(e)})`;
  }
  try {
    const blob = await downloadInPieces(url, onProgress);
    // Ask the browser not to evict it under storage pressure, and say so when it can't be kept.
    await navigator.storage?.persist?.().catch(() => false);
    await keepCopy(url, blob).catch((e: unknown) => {
      keepFailed = `${e instanceof Error ? e.name : "Error"}: ${e instanceof Error ? e.message : String(e)}`;
      console.warn("[preview] could not keep the video in this browser", e);
    });
    return URL.createObjectURL(blob);
  } catch {
    return url;
  }
};

/** Local copies of the proxies the edit plays: the screen one only when some part of the video shows the screen. */
const localMedia = async (props: FinalProps, onProgress: (pct: number, label: string) => void) => {
  if (config.proxy === false) return undefined;
  const layout = props.layout;
  const end = props.edl?.out_s ?? Infinity;
  const talkingOnly = !!layout && !layout.phoneRec && !layout.window && (layout.full ?? []).some((r) => r.from <= 0.05 && r.to >= end - 0.05);
  if (config.source && (talkingOnly || config.screenSource)) {
    // Instant cut previews: the whole recordings, cut here from the edit list, so cut changes need no new download.
    const v = config.sourceVersion ?? 0;
    const files = ["out/proxy/source.mp4", ...(config.screenSource && !talkingOnly ? ["out/proxy/screen_source.mp4"] : [])];
    const got: Record<string, [number, number]> = {};
    const [source, screenSource] = await Promise.all(
      files.map((rel) =>
        localCopy(rel, (g, t) => {
          got[rel] = [g, t];
          const [a, b] = Object.values(got).reduce(([x, y], [p, q]) => [x + p, y + q], [0, 0]);
          onProgress(b ? Math.min(99, Math.round((a / b) * 100)) : 0, `${Math.round(a / 1e6)} of ${b ? Math.round(b / 1e6) : "?"} MB`);
        }, v),
      ),
    );
    return { source, ...(screenSource ? { screenSource } : {}) };
  }
  const names = talkingOnly ? ["talking"] : ["talking", "screen"];
  const sizes: Record<string, [number, number]> = {};
  const report = () => {
    const [got, total] = Object.values(sizes).reduce(([g, t], [a, b]) => [g + a, t + b], [0, 0]);
    onProgress(total ? Math.min(99, Math.round((got / total) * 100)) : 0, `${Math.round(got / 1e6)} of ${total ? Math.round(total / 1e6) : "?"} MB`);
  };
  const urls = await Promise.all(
    names.map(async (name) => {
      const head = await fetch(`${staticFile(`${config.project}/out/proxy/${name}_cut.mp4`)}?v=${config.version ?? 0}`, { method: "HEAD" }).catch(() => null);
      if (!head?.ok) return [name, undefined] as const;
      sizes[name] = [0, Number(head.headers.get("content-length")) || 0];
      return [name, await localCopy(`out/proxy/${name}_cut.mp4`, (got, total) => { sizes[name] = [got, total]; report(); })] as const;
    }),
  );
  return Object.fromEntries(urls.filter(([, u]) => u)) as { talking?: string; screen?: string };
};

let media: Promise<{ talking?: string; screen?: string; source?: string; screenSource?: string } | undefined> | null = null;

const load = async (onProgress: (pct: number, label: string) => void): Promise<Loaded> => {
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
  // Downloaded once per page; a plan or layout reload keeps the same videos.
  media ??= localMedia(props, onProgress);
  return {
    props: { ...props, media: await media },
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
      to: from + (cardFrames || 3.5 * fps) / fps, // corner titles (style "C") insert nothing but show 3.5 s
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
  /**
   * Stretches (seconds, [from, to)) the live editor's pending cuts remove: playback jumps over them, so changes can be
   * heard before the cut is rebuilt.
   */
  const skips = useRef<[number, number][]>([]);
  const [loaded, setLoaded] = useState<Loaded | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [version, setVersion] = useState(0);
  const [noteClosed, setNoteClosed] = useState(false);
  const [progress, setProgress] = useState<{ pct: number; label: string } | null>(null);
  const resume = useRef<{ frame: number; playing: boolean } | null>(null);

  const refresh = useCallback(async () => {
    try {
      const next = await load((pct, label) => setProgress({ pct, label }));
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
      const data = event.data as { type?: string; t?: number; ranges?: [number, number][] };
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
      } else if (data.type === "skips" && Array.isArray(data.ranges)) {
        skips.current = data.ranges
          .filter((x) => Array.isArray(x) && x[1] > x[0])
          .sort((a, b) => a[0] - b[0]);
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
      if (player.isPlaying() && skips.current.length) {
        const t = player.getCurrentFrame() / loaded.fps;
        const hit = skips.current.find(([a, b]) => t >= a && t < b);
        if (hit) {
          player.seekTo(Math.min(loaded.durationInFrames - 1, Math.ceil(hit[1] * loaded.fps)));
          return;
        }
      }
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
  if (!loaded)
    return (
      <div className="msg">
        {progress ? (
          <div style={{ width: "min(360px, 80vw)" }}>
            <div>Downloading the preview video… {progress.pct}%</div>
            <div style={{ height: 6, margin: "10px 0 6px", background: "#27272a", borderRadius: 3, overflow: "hidden" }}>
              <div style={{ width: `${progress.pct}%`, height: "100%", background: "#a1a1aa", transition: "width .2s" }} />
            </div>
            <div style={{ fontSize: 12, opacity: 0.7 }}>{progress.label} · kept in this browser until the next build</div>
          </div>
        ) : (
          "Loading the preview…"
        )}
      </div>
    );
  return (
    <>
    {keepFailed && !noteClosed ? (
      <div style={{ position: "absolute", zIndex: 10, top: 8, left: 8, right: 8, display: "flex", gap: 8, alignItems: "flex-start", padding: "6px 10px", borderRadius: 6, background: "rgba(180,83,9,0.92)", color: "#fff", font: "12px system-ui" }}>
        <span style={{ flex: 1 }}>
          This browser didn&apos;t keep the preview video, so it downloads again next time ({keepFailed}). A private
          window or full browser storage causes this.
        </span>
        <button type="button" aria-label="Dismiss" onClick={() => setNoteClosed(true)} style={{ border: 0, background: "transparent", color: "#fff", font: "bold 14px system-ui", cursor: "pointer", lineHeight: 1 }}>
          ×
        </button>
      </div>
    ) : null}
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
    </>
  );
};

createRoot(document.getElementById("root")!).render(<App />);
