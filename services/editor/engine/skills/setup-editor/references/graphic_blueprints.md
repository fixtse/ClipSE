# Remotion Graphic Engineering Blueprints

Follow these rules whenever creating or iterating on custom motion components in `remotion/src/motion/graphics/` during `setup-editor` or `motion`.

---

## 1. Two Canvas Modes: Side Graphics vs Full-Frame Scenes

`MotionLayer.tsx` renders every active `MotionItem` across the `1920x1080` timeline (note: `useMotionTime()` returns `{ frame, fps, width, height, t }` on the **cut timeline**, so compare `t` or `frame` against `item.from as number`, `item.to as number`, and `cueTime(item, key, fallbackOffset)`!).

### A. Side-Column Graphics (`side: "left" | "right"`, non-`scene-*` type)
- **What the engine does:** Smoothly reframes the camera/screen toward the opposite side (`reframe()`), paints a subtle gradient backdrop (`SideShade`), and mounts your component.
- **Two clean ways to position side graphics:**
  1. Position directly inside `left: 96` (when `item.side !== "right"`) or `right: 96` (when `item.side === "right"`), `maxWidth: 740` (see `CalloutSample.tsx`).
  2. Or wrap `1920x1080` content in `<Stage item={item}>` from `../primitives`, which automatically scales and anchors non-`scene-*` items into the `item.side` column!
- **Chained handoffs (`sideChains`):** If two side graphics sit `< 1.6 s` apart on the same side, `MotionLayer.tsx` holds the camera reframe steady and injects `_prev` / `_next` onto `item`. Always read `useChainPhase(item)` from `../primitives`:
  ```tsx
  const chain = useChainPhase(item);
  // Use `opacity: 1 - chain.exit` and `chain.chainedIn` / `chain.sameTypeIn` for smooth card-to-card morphs!
  ```
  - Keep side graphics focused: **1 headline + at most 3 short rows**. Never cram wide multi-column diagrams into a side overlay — make diagrams full-frame `scene-*` instead!

### B. Full-Frame Scenes (`type` starts with `"scene-"`, e.g. `"scene-flow"`, `"scene-compare"`, `"scene-spotlight"`)
- **What the engine does:** Covers the `1920x1080` frame cleanly without side-reframing the underlying layout.
- **Always wrap full-frame scenes in `<Stage item={item} pip={...}>`** from `../primitives`:
  ```tsx
  import { Stage, fitLine, cueTime, sprSec, useMotionTime } from "../primitives";
  ```
  - `<Stage>` paints `CANVAS_BG`, adds a subtle camera push, fades in/out cleanly, and automatically mounts a live synced `<SpeakerPip>` when `pip` is `"right"`, `"left"`, `"tr"`, or `"br"` (or pass `pip="none"` / `"pip": "none"` on `item` for graphics-only scenes; keep content inside the safe area opposite the PiP box in `PIP_BOXES`!).

---

## 2. Non-Negotiable Typography & Layout Rules

1. **Zero accidental line-wrap, cropped screenshots, or tiny mobile text:**
   - Always size dynamic titles with `fitLine(text, desiredSize, maxWidth)` from `../primitives`:
     ```tsx
     const fitted = fitLine(title, 84, 760);
     // returns { size, breakAtWord, estWidth, estHeight }
     ```
     so user copy of varying lengths never clips or creates 1-word orphan wraps.
   - **Never use `objectFit: "cover"` on real screenshots or screen clips** inside windows, phones, or cards (it trims sides or top headers); size the container to the asset's own aspect ratio or use `objectFit: "contain"` / `width: "100%", height: "auto"`.
   - **Phone-legible type:** Half of viewers watch on mobile — check full-frame scenes at `1.0` scale and keep labels/body text bold enough to read on a phone screen without squinting.
2. **Minimum readable type sizes (`1920x1080`):**
   - Eyebrow / tag: `>= 20 px` (`fontWeight: 700`, uppercase tracking `0.12em`–`0.20em`)
   - Body / list item / node subtitle: `>= 26 px`
   - Card / node title: `>= 36 px`
   - Hero stat / statement headline: `64 px`–`116 px`
3. **Word-anchored internal beats (`item.cues`):**
   - Graphics feel alive when internal elements (step 1 -> step 2 -> step 3, or before -> arrow -> after) appear **on the exact spoken words**, not on arbitrary fixed timers!
   - Read resolved cue seconds with `cueTime(item, "a", 0.35)` and animate with `sprSec(frame, fps, cueTime(item, "a", 0.35))` so components work both on word-anchored `motion.json` timelines and standalone in `HookPreview`.
4. **Pure frame-driven determinism:**
   - Never use CSS `transition`, CSS `@keyframes`, `setTimeout`, or `Math.random()`. Every pixel must be a pure function of `useCurrentFrame()` and `useVideoConfig()`.

---

## 3. Fast Visual Inspection Loop (`stills.mjs` & `HookPreview`)

Never guess how a component looks from JSX alone — render and inspect real frames every time you create or edit a graphic:

1. **Typecheck first:**
   ```bash
   npm --prefix remotion exec tsc -- --noEmit
   ```
2. **Batch-render multi-beat PNG stills in one bundle (`remotion/stills.mjs`):**
   Run from `remotion/` sampling **3 beats per graphic** (`entrance`, `mid`, `settled`):
   ```bash
   cd remotion && node stills.mjs HookPreview \
     '{"item":{"id":"P1","type":"scene-flow","from":0.1,"to":4.0,"title":"From Raw Take to Final Master","steps":["Audio Sync","Semantic Cut","Hybrid Render"]}}' \
     ../projects/example/work/stills 0.75 8:p1_enter 35:p1_mid 65:p1_settled
   ```
   *(Or render in context on `Main` with `'{"project":"example","proxy":true}'`!)*
3. **Inspect every PNG with `read_file` (including first & last frames):**
   Sample **first (entry), mid-build, settled, and last (exit)** frames — not just settled beats — to verify no window/phone hangs off-panel during transitions, no SVG `<linearGradient>` fails on a zero-height horizontal/vertical line (use `gradientUnits="userSpaceOnUse"`), and `<SpeakerPip>` stays clear of diagram content **before** showing stills to the user!
4. **Show inline in Antigravity:**
   Copy preview PNGs/MP4s into `<Artifact Directory Path>/` and embed them in a visual Markdown artifact (using ````carousel slides for Variation A vs Variation B comparisons or entrance -> mid -> settled progressions) so the user can react immediately.
