---
name: motion
description: Word-anchored Remotion motion graphics, hook sequences, action-following screen camera, chapter transitions, and speech-ducked music/SFX design for long-form videos. Trigger when designing or updating motion.json, creating new visual components in remotion/src/motion/graphics/, building a hook opener, framing screen camera zooms, or mixing music and sound effects.
---

# Motion Graphics, Hooks & Audio Polish (`motion`)

Add purposeful, word-anchored motion graphics, screen-camera movements, chapter cards, and subtle sound design on top of a cut long-form project (`projects/<name>/out/motion.json` + `out/layout.json`) without slowing down rendering — `hybrid_render.py` renders **only** graphic/camera/effect frames in Remotion (`FinalSubset`) and composites static window/screen runs directly via FFmpeg!

---

## CUSTOMIZE: Channel Motion & Audio Profile
*(Populated automatically by `setup-editor` — consult `editor_config.json` and `remotion/src/motion/theme.ts`)*
- **Theme tokens:** [theme.ts](../../../remotion/src/motion/theme.ts)
- **Registered graphics (`GRAPHICS`):** [index.ts](../../../remotion/src/motion/graphics/index.ts)
- **Chapter card styles (`"A"` / `"B"`):** [chapters.tsx](../../../remotion/src/motion/chapters.tsx)
- **Audio workflow (`mcp` | `local` | `none`):** `editor_config.json -> audio_setup` (default `sfx_volume: 0.0155`)

---

## 1. Golden Rules of Editorial Motion

1. **Anchor every timestamp to spoken words (`vcut.plan_helper.Plan`) — never hardcode raw seconds:**
   Write a reproducible `projects/<name>/make_plan.py` script using `Plan` from [plan_helper.py](../../../pipeline/vcut/plan_helper.py):
   ```python
   from pathlib import Path
   from vcut.plan_helper import Plan

   p = Plan(Path(__file__).parent)
   F, W = p.F, p.W

   p.add_item(
       id="G1",
       type="callout",
       side="left",
       **p.span(F("here are the three steps"), F("every single time", last=True)),
       lines=[
           {"text": "Three Core Steps", "accent": True},
           {"text": "1. Audio Sync", "at": W(F("first step"))},
           {"text": "2. Semantic Cut", "at": W(F("second step"))},
       ],
       cues={"a": W(F("first step")), "b": W(F("second step"))},
       sfx=[p.sfx("pop_soft", F("here are the three steps"), -0.04)],
   )

   p.save(
       layout_update={
           "full": [p.full(p.order[0], F("every single time", last=True), "hook")],
       },
       chapters=[
           {"number": 1, "title": "Architecture", "at": p.card_at(F("now let's look at"))},
       ],
       chapter_style="A",
   )
   ```
   If a later round trims 10 seconds earlier in the video, re-running `make_plan.py` shifts every graphic, `cues` beat, `layout.full` switch, privacy blur (`p.blur_src()`), chapter card, and SFX automatically!
2. **Never cover active screen demos — use the Screen Camera (`screencam.py` -> `layout.cam`):**
   - When the speaker is clicking, typing, or demonstrating UI on `screen_cut.mp4`, **never cover the screen** with a full-frame `scene-*` graphic.
   - **Default for `layout.window` recordings (`screencam.py`):** Run `pipeline/tools/screencam.py track|plan|sheets projects/<name>`. It follows moving mouse pointers and active typing/menus (`1.3x–2.0x`), widens boxes to full text lines, stays clear of the corner face card, breaks before scrolls or app switches, and keeps `>= 2.5 s` of full-screen breathing room between distant shots (`Main.tsx` `camAt()` eases in, pans directly between nearby shots `< 1.6 s` apart, and eases out). **Inspect every 6-frame contact sheet in `work/cam2/sheets/`** and drop any false-positive shot (such as a ticking timer) in `make_plan.py` before passing `shots` to `layout["cam"]`.
   - **Classic full-bleed `screen + card` layouts:** Use `layout.zooms` (`{from, to, x, y, scale}` proposed by `autozoom.py`).
3. **Mix Full-Frame Scenes (`scene-*`) and Side Graphics (`side: "left" | "right"`):**
   - **Side graphics:** Reframe the speaker/screen smoothly toward the opposite side (`reframe()` + `SideShade`) for punchy takeaways, definitions, metrics, and 2–3 item lists.
   - **Chained side graphics (`< 1.6 s` gap on the same side):** `MotionLayer.tsx` holds the camera reframe steady (`sideChains`) and passes `_prev` / `_next` into your components (`useChainPhase(item)`) so consecutive cards cross-fade cleanly without camera bounce.
   - **Full-frame scenes (`type` starting with `"scene-"`):** Wrap in `<Stage item={item} pip="right" | "left" | "tr" | "br" | "none">` from [primitives.tsx](../../../remotion/src/motion/primitives.tsx). Ensure every scene's final internal beat finishes **before** its `layout.full` range switches back to the screen!
4. **Authentic Hooks & Real UI Assets (First 20–30 Seconds):**
   - Prioritize **real proof** in the hook: actual finished UI screenshots inside `<FocusFrame>`, crisp screen-camera zooms into the working result, real metrics (`<AnimatedCounter>`), and visual changes every 3–5 seconds — never generic abstract shapes or cartoon icons.
   - **Never use `objectFit: "cover"` on real screenshots or recordings** inside windows, phones, or cards (it trims sides or headers) — size the frame to the asset's natural aspect ratio or use `objectFit: "contain"` / `width: 100%, height: auto`.

---

## 2. Chapter Cards (`chapters` in `motion.json`)

- `Final.tsx` splits `Main` at each chapter's `at` timestamp and inserts a `chapterSeconds` (`2.2 s` default) chapter card (`ChapterCardA` blurred freeze-frame or `ChapterCardB` typographic canvas; if adding custom chapter art, use real UI screenshots in a clean window rather than cartoon icons, and keep the window strictly inside its slot).
- **Placement rules:**
  1. Never place a chapter at `0:00` in `motion.json` (`0:00 Intro` is added automatically by `vcut chapters` for YouTube descriptions, not as an inserted title card before the hook!).
  2. Always anchor chapter starts with `p.card_at(F("first words of new section"))` — it lands on the exact EDL join frame before the sentence (`jb()`), and pair that boundary with at least a `comma` (`0.15 s`) pause in `pauses.txt`.
  3. `Final.tsx` enforces `afterCard()` so graphics ending right before a chapter card never bleed into the frame after the card. Still render and check the first frame right after every chapter card!

---

## 3. Music & Sound Effects Workflow

Check `editor_config.json -> audio_setup.mode` and `projects/_assets/sfx/library.json`:

1. **Populating & indexing audio (`pipeline/tools/assets.py`):**
   - **MCP mode (`audio_setup.mode == "mcp"`):** Use the user's connected audio MCP server to download royalty-free background tracks into `projects/_assets/music/` and subtle UI/transition SFX (`whoosh_transition`, `pop_soft`, `tick_clean`, etc.) into `projects/_assets/sfx/`.
   - **Index SFX (`peak_at` + `trim_db`):**
     ```bash
     uv run --project pipeline python pipeline/tools/assets.py sfx
     ```
   - **Build a seamless crossfaded project music bed (`music_bed.wav`):**
     ```bash
     uv run --project pipeline python pipeline/tools/assets.py music <project> projects/_assets/music/<track>.mp3
     ```
     Paste the printed `music` dict into `p.save(music=...)` in `make_plan.py`.
   - **Voice-only mode (`audio_setup.mode == "none"`):** Omit `music` and `sfx` cleanly — the entire pipeline renders safely when `_assets/` is empty.
2. **Precision SFX Cues (`hit=True`) & Subtle Level (`0.0155`):**
   - `p.sfx("pop_soft", F("first step"), hit=True)` aligns the sound's measured transient `peak_at` on the exact cue frame and balances loudness across samples via `trim_db`.
   - Keep `sfxVolume` very subtle — start at **`0.0155` or lower** (never loud over speech) so transitions and pops are felt rather than distracting.

---

## 4. Visual Verification Loop (Mandatory Before Full Render)

Read [graphic_blueprints.md](../setup-editor/references/graphic_blueprints.md) whenever authoring new components in `remotion/src/motion/graphics/`.

1. **Typecheck custom graphics:**
   ```bash
   npm --prefix remotion exec tsc -- --noEmit
   ```
2. **Batch-render stills of every graphic — including FIRST and LAST frames (`remotion/stills.mjs`):**
   Sample **entry, mid-beat, settled, and exit** frames (not just mid-beats!) in a single bundle:
   ```bash
   cd remotion && node stills.mjs Main '{"project":"<name>","proxy":true}' ../projects/<name>/work/stills 1.0 26:g1_first 45:g1_mid 80:g1_settled 98:g1_last
   ```
   Inspect every PNG with `read_file` to verify:
   - Devices, windows, and cards stay completely inside their panels on entry and exit frames (nothing hanging off-frame).
   - Real screenshots use their natural aspect / `contain` with zero trimmed sides or headers.
   - Text is large enough to read effortlessly on a **phone screen** (render at `scale: 1.0` and check mobile legibility; bump small labels +20–40% if needed).
   - `<SpeakerPip>` and privacy blurs stay cleanly aligned.
3. **Optional standalone reel check (`MotionReel` / `ChapterReel`):**
   ```bash
   cd remotion && npx remotion render MotionReel ../projects/<name>/work/motion_reel.mp4 --gl=angle --props='{"project":"<name>","proxy":true,"motionFile":"motion.json"}'
   ```
