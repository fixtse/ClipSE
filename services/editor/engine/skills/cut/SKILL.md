---
name: cut
description: End-to-end long-form video cutting, synchronization, semantic pause tightening, QA verification, privacy blurring, screen camera / auto-zoom, and draft/final mastering. Trigger when the user wants to edit or cut a raw talking-head and/or screen recording (or a folder of raw files) into a finished long-form video, review timestamped draft feedback, or export a finished project.
---

# Long-Form Video Editing (`cut`)

Turn raw camera + screen recordings (or camera-only / phone-screen shoots) into a polished, verified long-form video:
- **Round 1** runs autonomously end-to-end to produce a **complete** 720p draft (`out/<name>_draft_r1.mp4`) — tight semantic cut, clean audio joins, QA read-through, frame-tracked privacy blurs, face framing, action-following screen camera (`screencam.py`), motion graphics, chapter cards, and audio mix (never hand off a half-edited rough cut).
- **Revision Rounds & 4K Master** apply timestamped user notes surgically (`*.v1.*` backed up first), verify every modified join, render fast follow-up 720p drafts (`_draft_r2.mp4`, ...) when multiple changes need review, and render the **4K `-14 LUFS` master** (`out/<name>_final_4k.mp4`) once approved.

> **First-time check:** If `editor_config.json` or `hardware.json` does not exist yet at the repo root, suggest running `/setup-editor` first so hardware encoders, local ML models, and custom animations are configured.

---

## CUSTOMIZE: Channel Cutting & Layout Defaults
*(Populated automatically by `setup-editor` — fall back to `editor_config.json` or sensible defaults below if unconfigured)*
- **Language:** `en` (`editor_config.json -> language`)
- **Pause pacing (`pause_settings`):** `mid` (natural word gap), `comma` (`0.15 s`), `flow` (`0.35 s`), `topic` (`0.85 s`), `keep` (untouched demo beat)
- **Prompt / typing speed-ups:** `1.5x` (`speeds` in `work/decisions.json`) when dictating prompts or waiting on live typing
- **Default layout (`layout_defaults`):** `mode: "window"` (`punch_in: 1.08`, `card_edge: false`, zoomed via `screencam.py`)
- **Custom privacy regexes:** `editor_config.json -> privacy_patterns.custom_regexes`

---

## Round 1: Complete First Draft

### Step 1: Project Setup, Auto-Folder Discovery, Linking & Sync
1. **If the user passes a folder path** (e.g. `Edit the video in /path/to/shoot_folder`):
   - Derive `<name>` from the folder name (slugified) and inspect all media files inside with `ffprobe` + 1 extracted still frame per video:
     - **Audio-only file** (`.wav`, `.m4a`, `.mp3`, `.flac`) -> role `audio` (master clock).
     - **Camera video** (shows a person / camera aspect & framerate) -> role `talking`.
     - **Screen / phone capture** (desktop UI / high-DPI display resolution or portrait phone UI) -> role `screen` (or `phone1`, `phone2` for extra clips).
   - Also check the folder for any extra assets (screenshots, b-roll clips, reference images) to use in Step 6.
2. **Create project & symlink read-only originals** (never copy multi-GB originals onto disk):
   ```bash
   uv run --project pipeline vcut new <name>
   uv run --project pipeline vcut link <name> talking /abs/path/talking.mp4
   uv run --project pipeline vcut link <name> screen  /abs/path/screen.mp4
   ```
   - *External mic:* also run `vcut link <name> audio /abs/path/mic.wav` (becomes master clock).
   - *Talking-head-only shoot:* link the camera file as **both** `talking` and `screen`, and set `layout.full` across the whole video.
3. **Seed ASR vocabulary (`projects/<name>/names.txt`):**
   Write topic-specific proper nouns, CLI tools, and product names into `projects/<name>/names.txt` (supplements `editor_config.json -> default_names`) **before** running `prepare`.
4. **Probe, sync & transcribe (`vcut prepare`):**
   ```bash
   uv run --project pipeline vcut prepare <name> --language <lang>
   ```
   - Inspect `projects/<name>/work/probe.json` and any printed warnings.
   - **Silent screen fallback (no screen audio or weak correlation):** Follow `.agents/skills/setup-editor/references/sync_guide.md` — match a spoken UI cue + click on the master clock (`master_t`) against 25 fps screen frames (`screen_t`), write `projects/<name>/sync.json` (`{"screen_start": <master_t - screen_t>}`), and re-run `vcut prepare <name> --skip-transcribe`.

### Step 2: Editorial Read-Through, Retake Cutting & Semantic Pauses
Read `projects/<name>/work/candidates.md` (and run `uv run --project pipeline vcut phrases <name> --indexed`) **from start to finish** before finalizing cuts.

1. **Spoken *"Editor, ..."* instructions:** Search the transcript for live spoken filming notes (*"cut that"*, *"let's redo this"*, *"zoom in here"*, *"put a graphic here"*). Obey every note, log graphic/zoom requests for Steps 5–6, and cut the spoken instruction itself (unless the speaker is intentionally demonstrating a spoken command on camera).
2. **Write explicit `projects/<name>/keeps.txt` & apply (`vcut keep`):**
   - Format: one `<first_word_i> <last_word_i> # optional note` per line, keeping **only** the cleanest complete final attempt of each thought.
   - Apply keeps and read the resulting script end-to-end:
     ```bash
     uv run --project pipeline vcut keep <name> projects/<name>/keeps.txt
     uv run --project pipeline vcut text <name> --marks
     ```
   - **Reordering (`moves`) & speed-ups (`speeds`) in `work/decisions.json` (applied after `vcut keep`):**
     - **Reorder a kept range (only when requested):** `"moves": [{"words": [a, b], "before": target_w, "note": "..."}]` (make `a..b` its own keep range; plans step through words in **cut order** `order.index`, not raw `src_i`).
     - **Dictated prompts / slow typing (`1.5x`):** `"speeds": [{"words": [a, b], "rate": 1.5, "note": "prompt dictation"}]` — drops frames evenly and pitch-preserves audio (`atempo`). Keep the live screen visible while dictating rather than covering it with a graphic.
     - **Optional whole-video speed-up (never by default — only when the user explicitly asks, e.g. `1.15x`):** Append a catch-all `{"words": [0, <last>], "rate": 1.15}` **last** in `speeds`. The **first** matching entry wins: place prompt-dictation entries first (multiplied by the global rate, e.g. `1.5 * 1.15 = 1.725`) and put `"rate": 1.0` entries before the catch-all for any real-time playback/audio demo clips. Speeding the cut rather than the rendered master keeps graphics, music, and SFX at `1.0x`!
3. **Pre-build trap checks (mandatory before `vcut build`):**
   - **Untranscribed speech inside kept gaps:** Run `uv run --project pipeline python pipeline/tools/gapcheck.py projects/<name>` (and `gapasr.py projects/<name>/work/asr16k.wav <gaps.txt>` if any hit appears) to catch misplaced forced-alignment words or quiet mumbles.
   - **Numbers squeezed at their end & clipped trailing syllables:** Forced alignment often squeezes multi-syllable numbers, `%`, or prices (`"85%"` getting `0.16 s` at the end so the pause shortener cuts `"-ty five"` out of the middle) or ends words before their final consonant (`"4K"`, `"spent"`). Compare every kept number/price duration against its spoken syllables (~`0.15 s` each), inspect the 50 ms dB profile, and fix `start`/`end` before building.
   - **Hidden hesitations folded into a single word token:** Whisper over a wide chunk can fold a stutter or repeated word (`"And... it made"`, `"new... new project"`) into one clean-looking word token whose duration is abnormally long. For any word longer than its syllables or any join that sounds off, re-transcribe a narrow few-second window with `pipeline/tools/retx.py projects/<name>/work/asr16k.wav <t0> <t1>`, inspect the 20–50 ms dB profile, split out the hesitation with `pipeline/tools/fixwords.py`, and set `"hard_start": true` on the kept word.
   - **Look-away pauses at joins:** A `topic` (`0.85 s`) pause at a camera join can expose the tail where the speaker looks off-camera and looks back. Label those camera joins `comma` or `flow` and set `"hard_start": true` on the next word (also check frame 0 so the video starts cleanly on the first word).
   - **Room or fan noise in pauses (`pause_edge_db` tuning):** If pauses sit `20+ dB` above a quiet floor (e.g. fan noise at `-45..-50 dB`), default `pause_edge_db: 16` may treat noise as speech and leave in-sentence pauses too long. Raise `settings.pause_edge_db` carefully — **`19` is usually the sweet spot** (`24` can clip soft trailing fricatives like `"s"`/`"t"`, turning `"AI skills"` into `"a skill"`). Test on a few joins, add `"hard_end": true` where stop-consonant dips occur, and always re-run `vcut qa` after tightening pauses.
4. **Semantic pause pass (`pauses.py`):**
   List every candidate thought boundary:
   ```bash
   uv run --project pipeline python pipeline/tools/pauses.py list projects/<name>
   ```
   Read `projects/<name>/work/pauses_list.md` and write `projects/<name>/pauses.txt` (`<word_index> mid|comma|flow|topic|keep`):
   - `mid` — mid-sentence hesitation -> speaker's natural word gap
   - `comma` — clause breath (`0.15 s`) or **right before a chapter card** (the card itself is the pause!)
   - `flow` — next sentence on the same topic (`0.35 s`)
   - `topic` — section / idea transition (`0.85 s`)
   - `keep` — preserve intentional silent demo payoff
   Apply labels:
   ```bash
   uv run --project pipeline python pipeline/tools/pauses.py apply projects/<name> projects/<name>/pauses.txt
   ```

### Step 3: Build Cut Media & Run Mandatory QA
1. **Build EDL, cut media (1440p camera + 720p proxies), and verify frame/join invariants:**
   ```bash
   uv run --project pipeline vcut build <name>
   ```
   *(For multi-hour shoots > 75 min, split into `<name>_p1`, `<name>_p2`, ... after `edl` using `pipeline/tools/parts_split.py`.)*
2. **Verify VFR screen sync across the cut (`screen_sync_check.py`):**
   ```bash
   uv run --project pipeline python pipeline/tools/screen_sync_check.py projects/<name>
   ```
3. **Run independent second-ears QA (`vcut qa`) & read `out/qa_heard.md` line-by-line:**
   ```bash
   uv run --project pipeline vcut qa <name>
   ```
   - Give every spot in `out/qa.md` a verdict (*fix*, *fine (why)*, or *ask user*) and read `out/qa_heard.md` top-to-bottom to catch any missed duplicate take, clipped syllable, or awkward join.

### Step 4: Privacy Blur Pass (Screen Recordings)
Never skip privacy scanning when a real screen recording is present:
1. Scan kept screen frames:
   ```bash
   # macOS:
   uv run --project pipeline --with pyobjc-framework-Vision --with pyobjc-framework-Quartz python pipeline/tools/ocr_scan.py projects/<name>
   # Windows/Linux:
   uv run --project pipeline --with rapidocr-onnxruntime --with "opencv-python-headless<4.12" python pipeline/tools/ocr_scan.py projects/<name>
   ```
2. Review `out/ocr_hits.json` + inspect frames around credentials, `.env` files, personal emails, billing/cloud dashboards, or private URLs.
3. Box every blur target frame-by-frame at 5 fps & group into continuous source-clock tracks (`privacy_tracks.json` — hand-timed static boxes miss repeat appearances and scroll drift!):
   ```bash
   uv run --project pipeline --with pyobjc-framework-Vision --with pyobjc-framework-Quartz python pipeline/tools/ocr_boxes.py projects/<name>/work/screen_cfr.mp4 projects/<name>/work/ocr_boxes.json <src_a:src_b> ...
   uv run --project pipeline python pipeline/tools/privacy_tracks.py projects/<name>
   ```
   Map `privacy_tracks.json` onto the cut timeline via `p.blur_src(tracks)` inside `make_plan.py`.

### Step 5: Face Framing, Motion Plan & Action-Following Screen Camera
1. **Face card & chair-drift tracking:**
   - Run `facecard.py` (`uv run --no-project --with "opencv-python-headless==4.10.0.84" --with "numpy<2.3" python pipeline/tools/facecard.py projects/<name> --check`) and inspect `out/face_check.png`.
   - Run `facetrack.py` if the speaker shifts horizontally across a long shoot (`out/face_track.json` -> `faceKeys` in `layout.json`).
2. **Initial motion & layout plan (`make_plan.py`):**
   Follow the `motion` skill to write `projects/<name>/make_plan.py` (`vcut.plan_helper.Plan`) defining `layout.full` talking-head ranges, graphics, chapters, blurs, and audio -> writes `out/layout.json` and `out/motion.json`.
3. **Screen zooms (`screencam.py` for `layout.window`, or `autozoom.py` for classic full-bleed):**
   - **Framed window layout (`layout.window`, default):** Run the action-following screen camera **after** the initial `make_plan.py` (so it automatically skips `full`, `phones`, and graphic spans):
     ```bash
     uv run --project pipeline --with "opencv-python-headless<4.12" python pipeline/tools/screencam.py track  projects/<name>
     uv run --project pipeline --with "opencv-python-headless<4.12" python pipeline/tools/screencam.py plan   projects/<name>
     uv run --project pipeline --with "opencv-python-headless<4.12" python pipeline/tools/screencam.py sheets projects/<name>
     ```
     **Inspect every contact strip in `work/cam2/sheets/sNN.jpg` with `read_file`**, drop any false-positive shot (e.g. `cam_drop.json`), load `work/cam2/shots.json` into `layout["cam"]` inside `make_plan.py`, and re-run `make_plan.py`.
   - **Classic full-bleed screen + card layout:** Run `pipeline/tools/autozoom.py <name>` to propose spoken-cue `zooms`.

### Step 6: Visual Verification & Fast 720p Draft Render
1. Batch-render verification stills (checking **first, mid, and last frames** of graphics and blurs!) with `cd remotion && node stills.mjs Main '{"project":"<name>","proxy":true}' ...` and inspect every PNG with `read_file`.
2. **Render the 720p Round 1 draft:**
   ```bash
   uv run --project pipeline --with "opencv-python-headless<4.12" python pipeline/tools/hybrid_render.py <name> --draft --out <name>_draft_r1.mp4
   ```
3. Share `projects/<name>/out/<name>_draft_r1.mp4` with a concise summary of runtime, chapters, blurs applied, and graphics added. Invite timestamped notes (`MM:SS` on the draft)!

---

## Revision Rounds & 4K Master Export

1. **Snapshot the previous round before editing anything:**
   Copy `keeps.txt -> keeps.v1.txt`, `pauses.txt -> pauses.v1.txt`, `out/edl.json -> out/edl.v1.json`, `out/transcript_cut.json -> out/transcript_cut.v1.json`, `out/layout.json -> out/layout.v1.json`, and `out/motion.json -> out/motion.v1.json` (incrementing `.v2`, `.v3` on later rounds).
2. **Map user draft timestamps accurately (`at.py` & `cut2src.py`):**
   `at.py` automatically accounts for chapter-card offsets! Look up exact words & source indices around any `MM:SS` draft note:
   ```bash
   uv run --project pipeline python pipeline/tools/at.py projects/<name> <MM:SS> --transcript out/transcript_cut.v1.json
   ```
3. **Apply edits & verify modified joins:**
   - Update `keeps.txt` / `pauses.txt` / `make_plan.py`. If the cut changed, re-run `vcut keep` + `pauses.py apply` + `vcut build <name>`, re-run `make_plan.py` (and `screencam.py plan` if screen timing shifted), and check every modified join with `pipeline/tools/joincheck.py projects/<name> <src_word_i> ...`.
   - Record every change in `projects/<name>/out/changes_v2.md` with the **new-draft timestamp ~2 s before each fix** so the user only needs to spot-check changed moments!
   - If the user gave many notes or asked for another draft first, render a fast 720p draft (`--draft --out <name>_draft_r2.mp4`). If the user says *"fix these and export in 4K"* (or approves the latest draft), proceed directly to Step 4.
   - Whenever the user states a standing preference (*"always do X"*), save it in [GEMINI.md](../../../GEMINI.md) and `editor_config.json`.
4. **Render the 4K `-14 LUFS` Final Master:**
   First re-cut the camera at full source resolution (`--talking-height 0`), then run the 4K hybrid render:
   ```bash
   uv run --project pipeline vcut render <name> --only talking --talking-height 0
   uv run --project pipeline --with "opencv-python-headless<4.12" python pipeline/tools/hybrid_render.py <name>
   ```
   *(If `layout.json` uses moving `faceKeys` or `phoneRec`, render via `bash pipeline/tools/render_chunks.sh <name>`.)*
5. **Export & Confirmed Housekeeping:**
   - Generate chapters/description (`vcut chapters <name> --transcript` + `description` skill) or vertical shorts (`/shorts`) when requested.
   - Export next to originals (`<originals_dir>/export/`): `uv run --project pipeline vcut export <name>`.
   - Dry-run `uv run --project pipeline vcut clean <name>`, and **only pass `--yes` after explicit user confirmation** that the exported 4K file plays cleanly!
