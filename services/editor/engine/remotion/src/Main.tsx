import React from "react";
import {
  AbsoluteFill,
  Audio,
  CalculateMetadataFunction,
  Easing,
  Img,
  interpolate,
  OffthreadVideo,
  getRemotionEnvironment,
  Sequence,
  spring,
  useCurrentFrame,
  useVideoConfig,
  Video,
} from "remotion";
import { CameraCrop, CameraVideoContext, Card, FaceContext } from "./lib/camera";
import { CutWord, Edl, loadEdl, projectFile } from "./lib/edl";
import { MotionLayer, presence, reframe, scenePresence, SfxLib, SfxTrack } from "./motion/MotionLayer";
import { BrollLayer, BrollSegment } from "./motion/broll";
import { BrandBackdrop } from "./motion/EndScreen";
import { DemoClip, DemoPanel, PhoneClip, PhoneLayer, phonesReframe } from "./motion/phones";
import { ACCENT, ACCENT_RGB, CANVAS_BG, EDGE_GRADIENT } from "./motion/theme";
import { isScene, MotionPlan, resolvePlan } from "./motion/types";
import { PhoneBlur, PhoneClipRange, PhoneDetail, PhoneRecLayout, PhoneRecView } from "./PhoneRec";

/**
 * Primary long-form layout composition (`Main`).
 * Supports 4 layout modes via `projects/<name>/out/layout.json`:
 *  1. Classic full-bleed screen + rounded face card (`card`)
 *  2. Framed display window on `CANVAS_BG` + corner face card (`window` + optional `cardEdge`)
 *  3. Portrait phone recording + camera card + magnified `DetailPanel` (`phoneRec` + `details`)
 *  4. Full-screen talking head (`full` ranges, alternating jump-cut `punchIn`, `headZooms`, floating `phones`, `brolls`)
 */

export type { Card };

export type Layout = {
  card: Card;
  full: { from: number; to: number; note?: string }[];
  punchIn: number;
  headZooms?: { from: number; to: number; scale: number; note?: string }[];
  images?: { from: number; to: number; src: string; note?: string; push?: { x: number; y: number; scale: number } }[];
  /** Action-following screen camera shots (`screencam.py`): visible-window rects `{from, to, x, y, w, h}` */
  cam?: CamShot[];
  zooms?: {
    from: number;
    to: number;
    x: number;
    y: number;
    scale: number;
    note?: string;
    marks?: { x: number; y: number; w: number; h: number }[];
  }[];
  phones?: PhoneClip[];
  demos?: DemoClip[];
  brolls?: BrollSegment[];
  audioClips?: { from: number; to: number; src: string; srcStart?: number; gainDb?: number; note?: string }[];
  blurs?: { from: number; to: number; x: number; y: number; w: number; h: number; note?: string }[];
  screenAspect?: number;
  screenPad?: string;
  faceKeys?: { t: number; x: number }[];
  window?: { x: number; y: number; w: number; h: number; radius: number; cropTop?: number };
  windowClips?: { from: number; to: number; src: string; note?: string }[];
  cardEdge?: boolean;
  phoneRec?: PhoneRecLayout;
  details?: PhoneDetail[];
  phoneBlurs?: PhoneBlur[];
  phoneClips?: PhoneClipRange[];
};

const EDGE = 4;
const PUNCH_MIN_GAP = 5;

/** CUSTOMIZE (`setup-editor`): default face card coordinates when `layout.json` omits keys. */
export const DEFAULT_CARD: Card = {
  x: 0.7085,
  y: 0.15,
  w: 0.2735,
  h: 0.69,
  radius: 26,
  faceX: 0.5,
  top: 0.0,
  zoom: 1.18,
};

const CanvasBackdrop: React.FC = () => <BrandBackdrop />;

const faceAt = (layout: Layout, t: number) => {
  const k = layout.faceKeys;
  if (!k?.length) return layout.card.faceX;
  if (t <= k[0].t) return k[0].x;
  for (let i = 1; i < k.length; i++) {
    if (t < k[i].t) {
      return interpolate(t, [k[i - 1].t, k[i].t], [k[i - 1].x, k[i].x], { easing: Easing.inOut(Easing.cubic) });
    }
  }
  return k[k.length - 1].x;
};

export type CamShot = { from: number; to: number; x: number; y: number; w: number; h: number; note?: string };
type CamState = { cx: number; cy: number; s: number };
const CAM_EASE = 0.75;
const CAM_LINK = 1.6;
const CAM_MAX = 2.4;
const CAM_ID: CamState = { cx: 0.5, cy: 0.5, s: 1 };
const camTarget = (c: CamShot): CamState => ({
  cx: c.x + c.w / 2,
  cy: c.y + c.h / 2,
  s: Math.min(CAM_MAX, Math.max(1, 0.94 / Math.max(c.w, c.h))),
});
const camEase = (k: number) => Easing.bezier(0.65, 0, 0.35, 1)(Math.min(1, Math.max(0, k)));
const camLerp = (a: CamState, b: CamState, k: number): CamState => ({
  cx: a.cx + (b.cx - a.cx) * k,
  cy: a.cy + (b.cy - a.cy) * k,
  s: a.s * Math.pow(b.s / a.s, k),
});

/** Eases into each `layout.cam` shot, pans directly between shots `< CAM_LINK` s apart, and eases back out. */
export const camAt = (t: number, cams?: CamShot[]): CamState => {
  if (!cams?.length) return CAM_ID;
  for (let i = 0; i < cams.length; i++) {
    const c = cams[i];
    const T = camTarget(c);
    const prev = i > 0 && c.from - cams[i - 1].to < CAM_LINK ? camTarget(cams[i - 1]) : CAM_ID;
    if (t >= c.from && t < c.to) return camLerp(prev, T, camEase((t - c.from) / CAM_EASE));
    const next = cams[i + 1];
    if (t >= c.to && (!next || t < next.from)) {
      if (next && next.from - c.to < CAM_LINK) return T;
      return camLerp(T, CAM_ID, camEase((t - c.to) / CAM_EASE));
    }
  }
  return CAM_ID;
};

const zoomAmount = (t: number, from: number, to: number) => {
  const e = (a: number, b: number) =>
    interpolate(t, [a, b], [0, 1], {
      extrapolateLeft: "clamp",
      extrapolateRight: "clamp",
      easing: Easing.bezier(0.65, 0, 0.35, 1),
    });
  return e(from, from + 0.6) * (1 - e(to - 0.6, to));
};

export type MainProps = {
  project: string;
  edl?: Edl;
  layout?: Layout;
  plan?: MotionPlan;
  sfxLib?: SfxLib;
  motionFile?: string;
  silent?: boolean;
  proxy?: boolean;
  /** URLs that replace the cut videos (the live preview's local copies of the proxies). */
  /**
   * Preview-only local media. `source`: the whole recording (`out/proxy/source.mp4`, on the edit list's source
   * timeline); when set, the talking head is cut from it here, segment by segment, so a changed edit list plays
   * without rendering the cut. `screenSource`: the same for the screen recording (`out/proxy/screen_source.mp4`).
   */
  media?: { talking?: string; screen?: string; source?: string; screenSource?: string };
  scenesOnly?: boolean;
  resolveLayer?: "picture" | "graphics" | "dialogue" | "music" | "effects";
};

export const calculateMainMetadata: CalculateMetadataFunction<MainProps> = async ({ props }) => {
  const edl = await loadEdl(props.project);
  const res = await fetch(projectFile(props.project, "out/layout.json"), { cache: "no-cache" });
  const layout: Layout = res.ok ? await res.json() : { card: DEFAULT_CARD, full: [], punchIn: 1.08 };
  layout.card = { ...DEFAULT_CARD, ...layout.card };

  let plan: MotionPlan | undefined;
  let sfxLib: SfxLib = {};
  const mres = await fetch(projectFile(props.project, `out/${props.motionFile ?? "motion.json"}`), { cache: "no-cache" });
  if (mres.ok) {
    const wordsRes = await fetch(projectFile(props.project, "out/transcript_cut.json"), { cache: "no-cache" });
    const words: CutWord[] = wordsRes.ok ? (await wordsRes.json()).words : [];
    plan = resolvePlan(await mres.json(), words);
  }
  const libRes = await fetch(projectFile("_assets", "sfx/library.json"));
  if (libRes.ok) sfxLib = await libRes.json();

  return { fps: edl.fps_float, durationInFrames: edl.out_frames, props: { ...props, edl, layout, plan, sfxLib } };
};

const ImagePanel: React.FC<{
  src: string;
  from: number;
  to: number;
  areaW: number;
  push?: { x: number; y: number; scale: number };
}> = ({ src, from, to, areaW, push }) => {
  const frame = useCurrentFrame();
  const { fps, height } = useVideoConfig();
  const p = spring({ frame: frame - Math.round(from * fps), fps, config: { damping: 18, stiffness: 140 } });
  const pad = 40;
  const boxH = height - 2 * 44;
  return (
    <AbsoluteFill style={{ background: CANVAS_BG }}>
      <div style={{ position: "absolute", left: 0, top: 0, width: areaW, height, display: "flex", alignItems: "center", justifyContent: "center" }}>
        <div
          style={{
            maxHeight: boxH,
            padding: pad,
            background: "#fff",
            borderRadius: 28,
            boxShadow: "0 24px 70px rgba(0,0,0,0.35)",
            opacity: interpolate(p, [0, 1], [0, 1]),
            transform: `translateY(${interpolate(p, [0, 1], [24, 0])}px) scale(${interpolate(p, [0, 1], [0.95, 1])})`,
          }}
        >
          <div style={{ overflow: "hidden", borderRadius: 8 }}>
            <Img
              src={src}
              style={{
                maxHeight: boxH - 2 * pad,
                maxWidth: areaW - 2 * pad - 72,
                width: "auto",
                height: "auto",
                display: "block",
                transform: push
                  ? `scale(${interpolate(frame / fps, [from, to], [1, push.scale], {
                      extrapolateLeft: "clamp",
                      extrapolateRight: "clamp",
                      easing: Easing.inOut(Easing.cubic),
                    })})`
                  : undefined,
                transformOrigin: push ? `${push.x * 100}% ${push.y * 100}%` : undefined,
              }}
            />
          </div>
        </div>
      </div>
    </AbsoluteFill>
  );
};

/**
 * The full-screen talking head's camera at a frame: which full-screen range it is in, the side-graphic reframe (`rf`:
 * horizontal shift as a fraction of the width, and zoom), the scene blur amount (`sp`), the jump-cut punch-in and
 * head zooms (`zoom`), and the face position (`faceX`). The video is drawn with
 * `translateX(rf.dx * width) scale(max(zoom, rf.scale) * (1 + 0.06 * sp))` about (faceX, 90%). Pure, so the hybrid
 * renderer's compositor (`src/tools/camera-params.ts`) reproduces exactly what Remotion draws.
 */
export const cameraAt = (frame: number, fps: number, edl: Edl, layout: Layout, plan: MotionPlan | undefined) => {
  const t = frame / fps;
  const fullRanges = [
    ...layout.full,
    ...(plan?.items ?? [])
      .filter((it) => it.fullscreen || isScene(it))
      .map((it) => ({ from: it.from as number, to: it.to as number })),
  ];
  const full = fullRanges.find((r) => t >= r.from && t < r.to);
  const rf = full && plan ? reframe(frame, fps, plan.items) : { dx: 0, scale: 1 };
  const ph = full ? phonesReframe(frame, fps, layout.phones) : { amount: 0, side: "left" as const };
  if (ph.amount > 0) {
    rf.dx += (ph.side === "left" ? 1 : -1) * 0.15 * ph.amount;
    rf.scale = Math.max(rf.scale, 1 + 0.32 * ph.amount);
  }
  const sp = full && plan ? scenePresence(frame, fps, plan.items) : 0;
  let zoom = 1;
  if (full) {
    let last = -Infinity;
    let flips = 0;
    for (const j of edl.joins) {
      if (j.out_s <= full.from || j.out_s > t) continue;
      if (j.kind === "head" || j.kind === "tail" || j.kind === "pause" || j.kind === "mid_sentence") continue;
      if ((j.removed_s ?? 0) < 1 || j.out_s - last < PUNCH_MIN_GAP) continue;
      flips += 1;
      last = j.out_s;
    }
    zoom = flips % 2 === 1 ? layout.punchIn : 1;
    for (const hz of layout.headZooms ?? []) {
      if (t < hz.from || t > hz.to + 0.35) continue;
      const k = interpolate(t, [hz.from, hz.from + 0.35, hz.to, hz.to + 0.35], [0, 1, 1, 0], {
        extrapolateLeft: "clamp",
        extrapolateRight: "clamp",
        easing: Easing.bezier(0.45, 0, 0.2, 1),
      });
      zoom = Math.max(zoom, 1 + (hz.scale - 1) * k);
    }
  }
  return { full, rf, sp, zoom, faceX: faceAt(layout, t) };
};

/**
 * The talking head cut live from the source recording: one video per edit-list segment, each starting at its source
 * frame, premounted 2 s early so the browser has already sought to it and buffered it when the jump comes (short
 * segments, like the silence a hold borrows from elsewhere in the recording, otherwise stall the audio).
 */
const SourceCut: React.FC<{ src: string; edl: Edl; muted: boolean; style: React.CSSProperties }> = ({ src, edl, muted, style }) => (
  <>
    {edl.segments.map((sg) => {
      const n = sg.n_out ?? sg.src_end - sg.src_start;
      return n > 0 ? (
        <Sequence key={`${sg.out_start}-${sg.src_start}`} from={sg.out_start} durationInFrames={n} premountFor={60}>
          {getRemotionEnvironment().isRendering ? (
            // Rendering: frame-exact decoding (the browser's <video> can show a stale frame after a seek).
            <OffthreadVideo src={src} trimBefore={sg.src_start} muted={muted} playbackRate={sg.rate ?? 1} style={{ position: "absolute", inset: 0, ...style }} />
          ) : (
            <Video
              src={src}
              trimBefore={sg.src_start}
              muted={muted}
              playbackRate={sg.rate ?? 1}
              pauseWhenBuffering={false}
              style={{ position: "absolute", inset: 0, ...style }}
            />
          )}
        </Sequence>
      ) : null;
    })}
  </>
);

export const Main: React.FC<MainProps> = ({ project, edl, layout, plan, sfxLib = {}, silent, proxy, media, scenesOnly, resolveLayer }) => {
  const frame = useCurrentFrame();
  const { fps, width, height } = useVideoConfig();
  if (!edl || !layout) return null;

  if (scenesOnly) {
    const centred = plan
      ? { ...plan, items: plan.items.map((it) => (it.side ? { ...it, side: "center" as const } : it)) }
      : undefined;
    const phones = (layout.phones ?? []).map((p) => ({ ...p, side: "center" as const }));
    return (
      <AbsoluteFill style={{ background: CANVAS_BG }}>
        {phones.length ? <PhoneLayer phones={phones} resolve={(s) => projectFile(project, s)} /> : null}
        {centred ? <MotionLayer plan={centred} sfxLib={sfxLib} /> : null}
      </AbsoluteFill>
    );
  }

  const t = frame / fps;
  const cam = cameraAt(frame, fps, edl, layout, plan);
  const full = cam.full;
  const image = full ? undefined : (layout.images ?? []).find((r) => t >= r.from && t < r.to);
  const demo = full || image ? undefined : (layout.demos ?? []).find((r) => t >= r.from && t < r.to);
  const zr = full || image || demo ? undefined : (layout.zooms ?? []).find((r) => t >= r.from && t < r.to);
  const za = zr ? zoomAmount(t, zr.from, zr.to) : 0;
  const rf = cam.rf;
  const sp = cam.sp;
  const cardScene =
    full && plan
      ? Math.max(0, ...plan.items.filter((it) => it.card).map((it) => presence(frame, fps, it.from as number, it.to as number)))
      : 0;

  const dir = proxy ? "out/proxy" : "out";
  const talking = media?.talking ?? projectFile(project, `${dir}/talking_cut.mp4`);
  const screen = media?.screen ?? projectFile(project, `${dir}/screen_cut.mp4`);
  const card = { ...layout.card, faceX: cam.faceX };
  const zoom = cam.zoom;

  const fitW = layout.screenAspect ? Math.min(1, (layout.screenAspect * height) / width) : 1;
  const bw = card.w * width;
  const bh = card.h * height;
  const win = layout.window;

  const muteVideo = silent || Boolean(resolveLayer);
  // Talking head for the whole video (no screen recording): one video carries picture and sound. Mounting the hidden
  // screen and face-card videos as well triples the decoding, which can lock up the browser preview.
  const talkingOnly =
    !layout.phoneRec && !win && layout.full.some((r) => r.from <= 0.05 && r.to >= edl.out_s - 0.05);
  // In the live preview of a talking-head edit, cut the camera from the whole recording (see SourceCut).
  const talkingVideo = (muted: boolean, style: React.CSSProperties) =>
    media?.source && (talkingOnly || media.screenSource) ? (
      <SourceCut src={media.source} edl={edl} muted={muted} style={style} />
    ) : (
      <OffthreadVideo src={talking} muted={muted} style={style} />
    );
  // The screen recording, cut from its whole-recording preview copy like the camera when there is one.
  const screenVideo = (style: React.CSSProperties) =>
    media?.screenSource ? <SourceCut src={media.screenSource} edl={edl} muted style={style} /> : <OffthreadVideo src={screen} muted style={style} />;
  const cardBox = (opacity = 1) => (
    <div style={{ position: "absolute", left: card.x * width, top: card.y * height, width: bw, height: bh, opacity }}>
      {layout.cardEdge ? (
        <>
          <div style={{ position: "absolute", inset: -EDGE, borderRadius: card.radius + EDGE, background: EDGE_GRADIENT, filter: "blur(14px)", opacity: 0.65 }} />
          <div style={{ position: "absolute", inset: -EDGE, borderRadius: card.radius + EDGE, background: EDGE_GRADIENT }} />
        </>
      ) : null}
      <div style={{ position: "absolute", inset: 0, borderRadius: card.radius, overflow: "hidden", boxShadow: layout.cardEdge ? undefined : "0 12px 40px rgba(0,0,0,0.35)" }}>
        <CameraCrop src={talking} bw={bw} bh={bh} card={card} muted={muteVideo || opacity < 1} />
      </div>
    </div>
  );

  const foreground = (
    <CameraVideoContext.Provider value={(style) => talkingVideo(true, style)}>
      {layout.phones?.length ? <PhoneLayer phones={layout.phones} resolve={(s) => projectFile(project, s)} /> : null}
      {full && plan ? (
        <FaceContext.Provider value={card}>
          <MotionLayer plan={plan} sfxLib={sfxLib} />
        </FaceContext.Provider>
      ) : null}
      {layout.brolls?.length ? (
        <BrollLayer brolls={layout.brolls} resolve={(s) => projectFile(project, s)} talking={talking} faceX={card.faceX} />
      ) : null}
    </CameraVideoContext.Provider>
  );

  const effects = (
    <>
      {(layout.audioClips ?? []).map((c, i) => (
        <Sequence key={`ac${i}`} from={Math.round(c.from * fps)} durationInFrames={Math.round((c.to - c.from) * fps)} layout="none">
          <Audio src={projectFile(project, c.src)} startFrom={Math.round((c.srcStart ?? 0) * fps)} volume={Math.pow(10, (c.gainDb ?? 0) / 20)} />
        </Sequence>
      ))}
      {plan ? <SfxTrack plan={plan} sfxLib={sfxLib} /> : null}
    </>
  );

  if (resolveLayer === "dialogue") return <Audio src={projectFile(project, "work/cut_master.wav")} />;
  if (resolveLayer === "effects") return effects;
  if (resolveLayer === "graphics") {
    return (
      <>
        {foreground}
        {full && cardScene ? (
          layout.phoneRec
            ? <PhoneRecView layout={layout.phoneRec} screen={screen} talking={talking} card={card} cardOnly={cardScene} silent />
            : cardBox(cardScene)
        ) : null}
      </>
    );
  }

  const sharedOverlays = (
    <>
      {full ? (
        <AbsoluteFill style={{ overflow: "hidden" }}>
          {Math.abs(rf.dx) > 0.001 ? (
            // Fills the edge the side reframe uncovers: the same shot, enlarged, blurred and dimmed.
            talkingVideo(true, { position: "absolute", width: "100%", height: "100%", objectFit: "cover", transform: "scale(1.25)", filter: "blur(40px) brightness(0.55) saturate(0.8)" })
          ) : null}
          {talkingVideo(!talkingOnly || muteVideo, {
              width: "100%",
              height: "100%",
              objectFit: "cover",
              transform: `translateX(${rf.dx * width}px) scale(${Math.max(zoom, rf.scale) * (1 + 0.06 * sp)})`,
              // Zoom (punch-ins, side graphics) grows from near the chin: a framed talking head runs from ~18% (hair) to
              // ~95% (chin) of the height, and scaling about 80% keeps both in frame up to 1.2x.
              transformOrigin: `${card.faceX * 100}% 90%`,
              filter: sp > 0.001 ? `blur(${34 * sp}px) brightness(${1 - 0.62 * sp}) saturate(${1 - 0.45 * sp})` : undefined,
          })}
        </AbsoluteFill>
      ) : null}
      {resolveLayer !== "picture" ? foreground : null}
      {!silent && !resolveLayer ? effects : null}
    </>
  );

  if (layout.phoneRec) {
    const phoneScreen = projectFile(project, "out/screen_cut.mp4");
    return (
      <AbsoluteFill style={{ background: "#09090B" }}>
        <AbsoluteFill style={{ visibility: full ? "hidden" : "visible" }}>
          <CanvasBackdrop />
          <PhoneRecView
            layout={layout.phoneRec}
            details={layout.details}
            screen={phoneScreen}
            talking={talking}
            card={card}
            silent={muteVideo}
            blurs={layout.phoneBlurs}
            clips={layout.phoneClips}
            resolve={(s) => projectFile(project, s)}
          />
        </AbsoluteFill>
        {sharedOverlays}
        {!resolveLayer && full && cardScene ? <PhoneRecView layout={layout.phoneRec} screen={phoneScreen} talking={talking} card={card} cardOnly={cardScene} /> : null}
      </AbsoluteFill>
    );
  }

  if (win) {
    const ww = win.w * width;
    const wh = win.h * height;
    const ct = win.cropTop ?? 0;
    const vh = wh / (1 - ct);
    const wclip = (layout.windowClips ?? []).find((r) => t >= r.from && t < r.to);
    return (
      <AbsoluteFill style={{ background: "#09090B" }}>
        <AbsoluteFill style={{ visibility: full ? "hidden" : "visible" }}>
          <CanvasBackdrop />
          <div style={{ position: "absolute", left: win.x * width, top: win.y * height, width: ww, height: wh, borderRadius: win.radius, boxShadow: "0 22px 60px rgba(0,0,0,0.65), 0 0 0 1.5px rgba(255,255,255,0.14)" }} />
          <div style={{ position: "absolute", left: win.x * width, top: win.y * height, width: ww, height: wh, borderRadius: win.radius, overflow: "hidden", background: "#000" }}>
            <div
              style={{
                position: "absolute",
                inset: 0,
                ...(layout.cam?.length && !full && !image && !demo
                  ? (() => {
                      const c = camAt(t, layout.cam);
                      const tx = Math.min(0, Math.max(ww - c.s * ww, ww / 2 - c.s * c.cx * ww));
                      const ty = Math.min(0, Math.max(wh - c.s * wh, wh / 2 - c.s * c.cy * wh));
                      return { transform: `translate(${tx}px, ${ty}px) scale(${c.s})`, transformOrigin: "0 0" };
                    })()
                  : {
                      transform: zr ? `scale(${1 + (zr.scale - 1) * za})` : undefined,
                      transformOrigin: zr ? `${zr.x * 100}% ${zr.y * 100}%` : undefined,
                    }),
              }}
            >
              {screenVideo({ position: "absolute", left: 0, top: -ct * vh, width: ww, height: vh, objectFit: "fill", visibility: image || demo || wclip ? "hidden" : "visible" })}
              {wclip ? (
                <Sequence from={Math.round(wclip.from * fps)} durationInFrames={Math.round((wclip.to - wclip.from) * fps)} layout="none">
                  <OffthreadVideo src={projectFile(project, wclip.src)} muted style={{ position: "absolute", left: 0, top: 0, width: ww, height: wh, objectFit: "cover" }} />
                </Sequence>
              ) : null}
              {zr?.marks?.map((m, i) => {
                const k =
                  interpolate(t, [zr.from + 0.55 + i * 0.25, zr.from + 0.95 + i * 0.25], [0, 1], {
                    extrapolateLeft: "clamp",
                    extrapolateRight: "clamp",
                    easing: Easing.bezier(0.33, 1, 0.68, 1),
                  }) * za;
                return (
                  <div
                    key={i}
                    style={{
                      position: "absolute",
                      left: m.x * ww - 6,
                      top: m.y * wh - 4,
                      width: m.w * ww + 12,
                      height: m.h * wh + 8,
                      borderRadius: 10,
                      border: `${3.5 / zr.scale}px solid ${ACCENT}`,
                      background: `rgba(${ACCENT_RGB},${0.1 * k})`,
                      boxShadow: `0 0 ${20 * k}px rgba(${ACCENT_RGB},0.5)`,
                      clipPath: `inset(0 ${100 - 100 * k}% 0 0 round 10px)`,
                      opacity: k > 0 ? 1 : 0,
                    }}
                  />
                );
              })}
              {!image && !demo
                ? (layout.blurs ?? [])
                    .filter((b) => t >= b.from && t < b.to)
                    .map((b, i) => (
                      <div key={i} style={{ position: "absolute", left: b.x * ww, top: b.y * wh, width: b.w * ww, height: b.h * wh, backdropFilter: "blur(18px)", WebkitBackdropFilter: "blur(18px)", background: "rgba(240,240,240,0.25)", borderRadius: 6 }} />
                    ))
                : null}
            </div>
            {image ? <ImagePanel src={projectFile(project, image.src)} from={image.from} to={image.to} push={image.push} areaW={ww} /> : null}
            {demo ? <DemoPanel clip={demo} src={projectFile(project, demo.src)} areaW={ww} /> : null}
          </div>
          {cardBox()}
        </AbsoluteFill>
        {sharedOverlays}
        {!resolveLayer && full && cardScene ? cardBox(cardScene) : null}
      </AbsoluteFill>
    );
  }

  if (talkingOnly) {
    return (
      <AbsoluteFill style={{ background: "#000" }}>
        {sharedOverlays}
        {!resolveLayer && full && cardScene ? cardBox(cardScene) : null}
      </AbsoluteFill>
    );
  }

  return (
    <AbsoluteFill style={{ background: "#000" }}>
      <AbsoluteFill style={{ visibility: full ? "hidden" : "visible" }}>
        <AbsoluteFill style={{ transform: zr ? `scale(${1 + (zr.scale - 1) * za})` : undefined, transformOrigin: zr ? `${zr.x * 100}% ${zr.y * 100}%` : undefined }}>
          {screenVideo({ position: "absolute", left: 0, top: 0, width: `${fitW * 100}%`, height: "100%", objectFit: fitW < 1 ? "fill" : "cover", visibility: image || demo ? "hidden" : "visible" })}
          {fitW < 1 && layout.screenPad ? (
            <Img src={projectFile(project, layout.screenPad)} style={{ position: "absolute", left: `${fitW * 100}%`, top: 0, width: `${(1 - fitW) * 100 + 0.1}%`, height: "100%", visibility: image || demo ? "hidden" : "visible" }} />
          ) : null}
          {zr?.marks?.map((m, i) => {
            const k =
              interpolate(t, [zr.from + 0.55 + i * 0.25, zr.from + 0.95 + i * 0.25], [0, 1], {
                extrapolateLeft: "clamp",
                extrapolateRight: "clamp",
                easing: Easing.bezier(0.33, 1, 0.68, 1),
              }) * za;
            return (
              <div
                key={i}
                style={{
                  position: "absolute",
                  left: m.x * width - 6,
                  top: m.y * height - 4,
                  width: m.w * width + 12,
                  height: m.h * height + 8,
                  borderRadius: 10,
                  border: `${3.5 / zr.scale}px solid ${ACCENT}`,
                  background: `rgba(${ACCENT_RGB},${0.1 * k})`,
                  boxShadow: `0 0 ${20 * k}px rgba(${ACCENT_RGB},0.5)`,
                  clipPath: `inset(0 ${100 - 100 * k}% 0 0 round 10px)`,
                  opacity: k > 0 ? 1 : 0,
                }}
              />
            );
          })}
        </AbsoluteFill>
        {!image && !demo
          ? (layout.blurs ?? [])
              .filter((b) => t >= b.from && t < b.to)
              .map((b, i) => (
                <div key={i} style={{ position: "absolute", left: b.x * width, top: b.y * height, width: b.w * width, height: b.h * height, backdropFilter: "blur(18px)", WebkitBackdropFilter: "blur(18px)", background: "rgba(240,240,240,0.25)", borderRadius: 6 }} />
              ))
          : null}
        {image ? <ImagePanel src={projectFile(project, image.src)} from={image.from} to={image.to} push={image.push} areaW={card.x * width} /> : null}
        {demo ? <DemoPanel clip={demo} src={projectFile(project, demo.src)} areaW={card.x * width} /> : null}
        {cardBox()}
      </AbsoluteFill>
      {sharedOverlays}
      {!resolveLayer && full && cardScene ? cardBox(cardScene) : null}
    </AbsoluteFill>
  );
};
