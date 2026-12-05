---
name: setup-editor
description: Interactive onboarding and design studio wizard for setting up the video editor from scratch. Trigger when the user asks to set up the editor, run first-time setup, install local ML models, learn how audio/screen syncing works, configure music and sound effects, or design and customize their motion graphics and shorts style.
---

# Setup Editor (`setup-editor`)

Run this interactive, conversational wizard whenever a new user sets up the template (or asks to redesign their style, hardware profile, or audio workflow).

## Core Principles for Running This Wizard

1. **Conversational pacing (never a wall of text):** Ask **2–3 focused questions per turn**, wait for the user's answers, run the needed commands, and move to the next phase.
2. **Show, don't just describe:** When choosing layouts, typography, colors, and animations, **render real PNG stills and short MP4 previews** via Remotion (`remotion/stills.mjs`, `HookPreview`, `MotionReel`), inspect them yourself with `read_file`, copy them into `<Artifact Directory Path>/`, and present them inline (using ````carousel slides for visual comparisons).
3. **Iterate generously on animations:** Never settle for the first draft unless the user genuinely loves it. Expect **multiple rounds of back-and-forth** — tweaking fonts, spacing, palette warmth, card borders, entrance springs, `<SpeakerPip>` placement, and graphic density until the user explicitly approves!
4. **Persist everything cleanly:** By the end of setup, save `editor_config.json` (matching [editor_config.example.json](../../../editor_config.example.json)), `hardware.json`, `remotion/src/motion/theme.ts`, custom components in `remotion/src/motion/graphics/`, and fill in every `CUSTOMIZE` block across [GEMINI.md](../../../GEMINI.md) and `.agents/skills/{cut,motion,shorts,description}/SKILL.md`.

---

## Phase 1: Machine Check, Dependencies & Local Models

1. **Inspect the machine silently first** (`BypassSandbox: false`):
   - Check OS/CPU/RAM and installed CLI tools: `ffmpeg -version`, `uv --version`, `node -v`, `npm -v`, `git --version`.
   - Check whether `remotion/node_modules` and `pipeline/.venv` exist.
2. **Report status concisely & ask before installing anything missing:**
   - If `ffmpeg`, `uv`, or `node` (>= 18) are missing, give the exact install command (`brew install uv node ffmpeg git` on macOS; `winget` on Windows) and ask permission before running system installs.
   - Install project dependencies if missing:
     ```bash
     uv sync --project pipeline
     npm --prefix remotion install
     ```
3. **Benchmark hardware encoders (`vcut setup`):**
   ```bash
   uv run --project pipeline vcut setup
   ```
   Confirm `hardware.json` is written at the repo root (benchmarks Apple VideoToolbox + MPS + MLX, Nvidia NVENC + CUDA, QuickSync/AMF, or CPU `x264` + `int8`).
4. **Ask 2 quick questions before downloading ML models:**
   - What **language** do they primarily record in? (ISO code such as `en`, `es`, `de`, `fr`, `pt`, `ja` — configures WhisperX + the matching `wav2vec2` forced aligner.)
   - What **proper nouns, product names, or technical terms** do they say often? (Seeds `"default_names"` in `editor_config.json` so Whisper spells them right from day one.)
5. **Download & verify all local ML models (`vcut models`):**
   ```bash
   uv run --project pipeline vcut models --language <lang>
   ```
   Verifies **WhisperX `large-v3` + VAD**, **`wav2vec2` word aligner**, **`mlx-whisper` (Apple Silicon GPU) / `faster-whisper` gap recovery**, and **`macOS Vision` / `RapidOCR`** on-screen text detection.
6. **Generate the synthetic sandbox project (`projects/example`) — or offer a 30s real clip:**
   - Build the synthetic test project so layout and animation previews work immediately:
     ```bash
     uv run --project pipeline python pipeline/tests/make_synthetic.py
     uv run --project pipeline vcut prepare example --language en
     uv run --project pipeline vcut build example --force
     ```
   - Mention that if they already have a short camera + screen test clip on disk, they can optionally share the paths (`vcut new sample` + `vcut link sample talking ...` + `vcut link sample screen ...`) so you preview layouts and animations on **their actual face and screen**!

---

## Phase 2: What They Film & Sync Coaching

Read [references/sync_guide.md](references/sync_guide.md) before guiding this phase.

1. **Ask about their filming setup & format:**
   - What files does a typical shoot produce?
     - Camera talking head + screen recording (`talking` + `screen`)
     - Camera + screen + dedicated external microphone (`talking` + `screen` + `audio`)
     - Camera talking head only (`talking` linked as both `talking` and `screen` with full-screen `layout.full`)
     - Portrait phone screen recordings (`phoneRec` or floating `phones`)
   - Where do raw recordings usually live on disk, what is their typical finished video length, and do they also publish vertical Shorts/Reels?
2. **Teach how syncing works (clear, practical, 60-second read):**
   - **Audio-first sync (default & automatic):** Explain that `vcut probe` cross-correlates room audio across tracks to **~1 ms accuracy** and checks 8 windows for clock drift (`work/probe.json`) — while the final video **only** uses their clean `audio` or `talking` track. Walk through the 10-second check in [references/sync_guide.md](references/sync_guide.md) to ensure scratch mic audio is enabled in their screen recorder (`Cmd+Shift+5` -> *Options* -> *Microphone*, OBS, QuickTime, or iPhone).
   - **Visual screen-cue sync (when screen audio is missing):** Reassure them that even if a screen recording is completely silent, the editor still syncs it visually via `projects/<name>/sync.json` (`{"screen_start": <master_t - screen_t>}`). Teach both:
     1. The 3-second *"Sync click now"* window-toggle cue for silent captures.
     2. Retroactive visual matching (matching narrated UI clicks against 25 fps screen frames + verifying with `screen_sync_check.py`).
   - **3 high-leverage filming habits:** Pausing 0.5 s cleanly before retakes, speaking live *"Editor, ..."* instructions aloud on camera, and naming clicked buttons aloud so `autozoom.py` proposes `1.6x` zooms automatically.

---

## Phase 3: Cutting Rules & Layout Preview

1. **Ask about their editing preferences:**
   - **Pacing & pauses (`pause_settings`):** Snappy tutorial pace (`comma_gap_to: 0.15`, `flow_gap_to: 0.35`, `topic_gap_to: 0.85`), relaxed conversational pace (`flow_gap_to: 0.45`, `topic_gap_to: 1.0`), or ultra-tight?
   - **Auto speed-ups & filler cleanup:** Should slow prompt-dictation/typing stretches speed up (`1.5x` pitch-preserved `speeds`), and should standalone *"um / uh"* fillers be cut automatically?
   - **Privacy scanning (`privacy_patterns.custom_regexes`):** Any specific domains, internal URLs, client names, or token prefixes that `ocr_scan.py` and `ocr_boxes.py` should **always** flag for blur?
2. **Render & show real layout previews (`1920x1080`):**
   Write sample `out/layout.json` variants on `projects/example` (or their test clip) and batch-render PNG stills via `remotion/stills.mjs`:
   ```bash
   cd remotion && node stills.mjs Main '{"project":"example","proxy":true}' ../projects/example/work/stills 0.75 25:layout_a
   ```
   Show side-by-side previews of:
   - **Option A — Framed Window Canvas (`layout.window`):** Rounded screen window floating over `CANVAS_BG` with corner speaker card (`card`) and optional accent `cardEdge`.
   - **Option B — Classic Full-Bleed Screen + Face Card (`window` omitted):** Edge-to-edge crisp screen capture with rounded speaker `card` on the right/left.
   - **Option C — Full-Screen Talking Head <-> Screen Switching (`layout.full` + `punchIn`):** Full-screen camera during explanations (`1.08x` alternating jump-cut punch-ins), cutting to screen during demos + optional `phoneRec` portrait phone magnifier.
   Copy the rendered PNGs into `<Artifact Directory Path>/`, present them in a ````carousel artifact, and tweak `DEFAULT_CARD` (`Main.tsx` + `hybrid_render.py`) or `window` geometry until approved!

---

## Phase 4: Interactive Animation & Motion Design Studio (Multi-Round Back & Forth)

Read [references/style_archetypes.md](references/style_archetypes.md) and [references/graphic_blueprints.md](references/graphic_blueprints.md) before starting this phase. **Take your time here — this is where their editor gets a custom, original look.**

### Round 1: Discover Aesthetic Direction
1. Present the **5 visual archetypes** from [references/style_archetypes.md](references/style_archetypes.md) (*1. Editorial Paper & Ink*, *2. Minimalist Keynote*, *3. Swiss Grid & Technical Blueprint*, *4. Warm Studio & Tactile Cards*, *5. Custom Brand / Reference Remix*) and ask:
   - Which 1–2 directions (or brand colors/website/reference) resonate most?
   - Light canvas, dark canvas, or dark canvas with high-contrast light cards?
   - Motion energy: **calm & editorial** (smooth glides, zero bounce), **confident keynote** (crisp deceleration), or **tactile & kinetic** (snappy spring micro-bounce, word-by-word punch)?
   - During full-screen diagrams (`scene-*`), should the speaker stay visible in a `<SpeakerPip>` frame (`"right"`, `"left"`, `"tr"`, `"br"`), or cut cleanly to `"none"`?

### Round 2: Prototype 2 Visual Candidates & Compare Real Stills
1. Based on their Round 1 answers, build **2 distinct prototype variations** (Variation A vs Variation B differing in Google Font pairing, surface treatment, or accent contrast) across **two hero graphics**:
   - A **Side Callout / Steps graphic** (`side: "left" | "right"`, rendered on `Main` so they see the live camera reframe + `SideShade` + typography together).
   - A **Full-Frame Diagram / Comparison scene** (`scene-*`, rendered on `HookPreview` / `Main` showing `CANVAS_BG`, connectors, and `<SpeakerPip>`).
2. Run `npm --prefix remotion exec tsc -- --noEmit`, batch-render **entrance, mid-build, and settled** frames via `cd remotion && node stills.mjs ...`, inspect every PNG yourself with `read_file` to catch any overflow or contrast issue, then copy the PNGs to `<Artifact Directory Path>/` and display a visual comparison carousel.
3. Ask specific, easy-to-answer design questions:
   - *"Between Variation A and B, which typography and card surface feels more like your channel?"*
   - *"How does the accent color feel — warmer, bolder, or more subtle?"*
   - *"Want more breathing room, sharper corners, bigger headlines, or snappier spring motion?"*

### Round 3+: Build Full Custom Graphic Pack & Render `MotionReel` Video Preview
1. Incorporate all feedback into `remotion/src/motion/theme.ts` and build their cohesive **6–7 component graphic pack** in `remotion/src/motion/graphics/` (registered in `remotion/src/motion/graphics/index.ts`) + matching `ChapterCardA` / `ChapterCardB` in `remotion/src/motion/chapters.tsx`:
   - `callout` — side-column key takeaway / definition (`useChainPhase(item)` ready)
   - `steps` — progressive 2–4 step list lighting up on spoken `cues` (`cueTime`)
   - `scene-compare` — `before` vs `after` / two-option contrast scene
   - `metric` — animated stat/counter (`AnimatedCounter`) with context label
   - `scene-flow` — full-frame 3–4 node process/architecture diagram with animated connectors + `<SpeakerPip>`
   - `scene-spotlight` — real screenshot showcase (`FocusFrame`) with Ken Burns push-in + callout highlights
2. Write a sample `projects/example/make_plan.py` showcasing every component + a chapter transition, run it to produce `out/motion.json` & `out/layout.json`, verify stills via `stills.mjs`, and render a **playable MP4 preview** (`MotionReel` + `ChapterReel`) copied to `<Artifact Directory Path>/` so they can judge **real motion timing and springs**!
3. **Keep iterating freely:** Do as many refinement rounds as the user wants until they explicitly confirm: **"Lock it in!"**

---

## Phase 5: Music, Sound Effects & Vertical Shorts Setup

### A. Music & Sound Effects (`projects/_assets/{music,sfx}` Ships Empty)
Explain clearly that `projects/_assets/music/` and `projects/_assets/sfx/` ship **empty** so no unwanted stock sounds are forced on them, and ask how they want to handle audio:

1. **Option 1 — Connect an Audio MCP Server / Plugin (`audio_setup.mode = "mcp"`):**
   - Check if an audio library MCP server is connected in your available tools (or note the provider they plan to link, such as a licensed music & SFX MCP server).
   - Agree on their preferred sonic vibe:
     - **Music vibe:** e.g., *lo-fi chill beats*, *warm acoustic*, *minimal ambient synth*, *clean electronic pulse* (built into a seamless bed via `assets.py music <project> <track>` and speech-ducked automatically).
     - **SFX palette:** subtle UI ticks, soft whoosh transitions (`whoosh_transition`), gentle card pops (`pop_soft`) — indexed via `assets.py sfx` (`peak_at` + `trim_db`) and mixed subtly (`sfx_volume: 0.0155`).
   - If their audio MCP is already connected right now, offer to search, download a starter set into `projects/_assets/music/` and `projects/_assets/sfx/`, and index them immediately:
     ```bash
     uv run --project pipeline python pipeline/tools/assets.py sfx
     ```
2. **Option 2 — Local Royalty-Free Files (`audio_setup.mode = "local"`):**
   - Point them to `projects/_assets/music/` and `projects/_assets/sfx/`.
   - Whenever they drop files into `projects/_assets/sfx/`, running `uv run --project pipeline python pipeline/tools/assets.py sfx` converts to 48 kHz `.wav`, measures transient `peak_at` + `trim_db`, and writes `projects/_assets/sfx/library.json`.
3. **Option 3 — Voice-Only (`audio_setup.mode = "none"`):**
   - Record `"mode": "none"` in `editor_config.json`. `Final.tsx`, `Short.tsx`, `ShortV2.tsx`, and `hybrid_audio.py` skip missing audio assets cleanly with zero errors.

### B. Vertical Shorts (`1080x1920`) Setup (Now or Skip for Later)
1. Ask whether they want to **configure Vertical Shorts now** or **skip Shorts for later** (they can configure Shorts anytime later by running `/shorts` on a finished video!).
2. **If configuring Shorts now:**
   - Ask whether they cut shorts from **finished long-form videos** (`short_candidates.py` + `ShortV2` / `Short`), **standalone short recordings**, or **both**, and which platforms they publish to (**YouTube Shorts** `"yt"` with related-video arrow `EndCard`, **Instagram Reels / TikTok** `"ig"` with `<CommentCTA>` or clean ending).
   - Align `PillCaptions` / `EndCard` in `ShortV2.tsx` & `Short.tsx` with their new `theme.ts` font and accent tokens, and render 3 vertical preview stills (`face`, `split`, `full` on `ShortV2`) via `stills.mjs` (`10:s_face 50:s_split 100:s_full`) to confirm framing.
   *(If they choose to skip Shorts for now, leave `"configured": false` under `shorts_defaults` in `editor_config.json` so `/shorts` knows to offer 2–3 style preview stills the first time they run it!)*

---

## Phase 6: Save Configuration, Populate `CUSTOMIZE` Blocks & Final Smoke Test

Once the user approves everything:

1. **Write `editor_config.json` at the repo root** (matching the exact top-level keys read by `vcut` and `pipeline/tools` — see [editor_config.example.json](../../../editor_config.example.json)):
   - `"language"`: `"en"` (or their ISO code)
   - `"default_names"`: `[...]` (their recurring proper nouns & tool names)
   - `"pause_settings"`: `{ "sentence_gap_to", "comma_gap_to", "flow_gap_to", "topic_gap_to", "pause_edge_db" }`
   - `"privacy_patterns"`: `{ "emails": true, "api_keys": true, "custom_regexes": [...] }`
   - `"layout_defaults"`: `{ "mode": "window" | "classic" | "full", "punch_in": 1.08, "card_edge": false }`
   - `"audio_setup"`: `{ "mode": "mcp" | "local" | "none", "mcp_provider": "...", "sfx_volume": 0.0155, "music_gain_db": -6.0 }`
   - `"shorts_defaults"`: `{ "engine": "ShortV2", "platforms": [...], "default_end_card": "Full video", "sfx_volume": 0.05 }`
   - `"description_defaults"`: `{ "primary_cta": "...", "links": [...] }`
2. **Update `CUSTOMIZE` sections across project instructions & skills:**
   - Fill in `## Your Editor` and machine notes in [GEMINI.md](../../../GEMINI.md).
   - Update `.agents/skills/cut/SKILL.md` (default layout, pause targets, privacy rules, and if `language != "en"`, add translated retake/filler/pointing phrases for their language!).
   - Update `.agents/skills/motion/SKILL.md` (document every custom component in `remotion/src/motion/graphics/index.ts`, its props, `cues`, and audio/MCP rules).
   - Update `.agents/skills/shorts/SKILL.md` and `.agents/skills/description/SKILL.md` with their platform & CTA defaults.
3. **Run the end-to-end smoke test:**
   - Typecheck Remotion: `npm --prefix remotion exec tsc -- --noEmit`
   - Render a fast 720p hybrid draft on `projects/example`:
     ```bash
     uv run --project pipeline --with "opencv-python-headless<4.12" python pipeline/tools/hybrid_render.py example --draft
     ```
4. **Present a concise "Ready for Video #1" cheat sheet:**
   - Show how to start their first edit (`"Edit my new video from /path/to/camera.mp4 and /path/to/screen.mp4"`), how to pull shorts (`"Give me 3 shorts from <project>"`), and remind them that saying **"remember this for next time"** during any edit saves new preferences permanently.
