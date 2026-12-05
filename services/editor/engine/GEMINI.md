# AI Video Editor — Workspace Rules

An agentic video editing system powered by Antigravity. It syncs raw recordings, cuts retakes (the last complete take wins), shapes pauses by meaning, lays out the video, adds word-anchored motion graphics, chapter cards, music, and sound effects, renders fast 720p drafts and hybrid 4K finals, and extracts vertical shorts.

## Skills (`.agents/skills/`)
- **`setup-editor`** (`.agents/skills/setup-editor/SKILL.md`): First-time onboarding wizard — hardware & local model setup, audio/visual sync coaching, layout previews, multi-round custom animation design, and audio/MCP setup. Run this first when "Your Editor" below is still empty.
- **`cut`** (`.agents/skills/cut/SKILL.md`): Full long-form workflow — sync, transcribe, explicit keep-list, semantic pause pass, QA pass, privacy blurs, layout + motion first pass → 720p draft → Round-2 notes → 4K final.
- **`motion`** (`.agents/skills/motion/SKILL.md`): Word-anchored motion graphics, hook openers, chapter cards, music ducking, and sound effects.
- **`shorts`** (`.agents/skills/shorts/SKILL.md`): Vertical 1080x1920 shorts cut from finished long-form projects or standalone short recordings.
- **`description`** (`.agents/skills/description/SKILL.md`): Validated real-timestamp YouTube chapters, SEO descriptions, tags, and platform short captions.

## Your Editor
<!-- CUSTOMIZE: Filled in by `setup-editor`. Describe the creator, channel/topic, typical video types & lengths, recording files per video (camera, screen, mic, phone), spoken language, where raw recordings live, audio/MCP workflow, and draft review preferences. -->
_Not configured yet. Activate the `setup-editor` skill to configure your hardware, local models, layouts, and custom animations._

The engine supports up to three primary inputs per video in `projects/<name>/inputs/`: **talking** (camera, required), **screen** (screen or phone recording, required — for talking-head-only videos, link the camera file as both `talking` and `screen` and set `layout.full` across the whole video), and **audio** (dedicated microphone, optional; becomes the master clock when present).

**Sacred Originals Rule:** Never modify, move, or rename original recordings, and never write files next to them except via `vcut export` (which writes only new files into `<originals>/export/`). Inputs are symlinks (`vcut link`). `vcut` refuses writes outside `projects/` and verifies every original's byte size and mtime before and after every command.

## Repository Layout
```text
pipeline/            Python 3.12 (`uv`). `vcut` CLI
  vcut/hw.py           hardware profile (`vcut setup` -> hardware.json): GPU encoders/decoders, ASR/alignment devices
  vcut/models.py       local ML model downloader & verifier (`vcut models`): WhisperX, wav2vec2, MLX/faster-whisper, OCR
  vcut/ocr.py          on-screen text & bounding boxes (macOS Vision on Mac, RapidOCR ONNX on Windows/Linux)
  vcut/probe.py        inspect inputs, auto-sync by audio xcorr (+ drift check), or manual sync.json for silent screen
  vcut/transcribe.py   WhisperX large-v3 (disfluent prompt + names.txt) + wav2vec2 alignment + gap recovery pass
  vcut/analyze.py      phrases, natural word gap, heuristic retake/filler/fragment candidates -> candidates.md
  vcut/edl.py          decisions -> frame-exact shared edl.json (loudness-envelope joins, semantic pauses, moves, speeds)
  vcut/render.py       sample-accurate numpy audio (+ pitch-kept stretch); chunked CFR copy & video cut; 720p proxies
  vcut/verify.py       frame-count equality, audio length, kept-word presence, silence at joins, A/V sync
  vcut/qa.py           independent faster-whisper re-transcription of cut audio -> qa.md + qa_heard.md
  vcut/plan_helper.py  reusable `Plan` helper for project `make_plan.py` scripts (phrase lookup `F()`, join-exact `jb()`)
  vcut/housekeeping.py safe atomic `export` + verified regenerable media `clean`
  tests/make_synthetic.py  builds `projects/example` with planted retakes, stutters, pauses & VFR screen
  tools/pauses.py          semantic pause pass (`list` / `apply`: mid, comma, flow, topic, keep)
  tools/assets.py          indexes `projects/_assets/sfx` -> `library.json` (peak_at + trim_db) & builds music beds
  tools/hybrid_render.py   fast 4K final & 720p draft: ffmpeg draws plain frames, Remotion FinalSubset draws graphics,
                           numpy mixes audio (`hybrid_plan.py`, `hybrid_audio.py`); `render_chunks.sh` for faceKeys/phoneRec
  tools/facecard.py        sizes face card & centers face (`out/face_check.png`); `facetrack.py` tracks chair drift
  tools/screencam.py       action-following screen camera for `layout.window` (`track` -> `plan` -> `sheets` -> `layout.cam`)
  tools/autozoom.py        OCR + cursor-template auto-zoom proposals on pointing phrases ("click on X", "right here")
  tools/ocr_scan.py, ocr_boxes.py, privacy_tracks.py   privacy scan & frame-accurate blur tracks
  tools/screen_sync_check.py   compares every 4 s of `screen_cut.mp4` against true VFR source packets
  tools/short_candidates.py    timestamped phrase blocks from a finished long-form cut for the `shorts` skill
  tools/parts_split.py         splits multi-hour projects into part projects with exact join edges & continuous music
  tools/at.py, cut2src.py, fixwords.py, retx.py, joincheck.py, joinsilence.py, gapcheck.py, gapasr.py, stitch_scroll.py, fit_demo.py
remotion/            Remotion 4 (`publicDir = ../projects`, ANGLE GPU rendering enabled)
  stills.mjs           single-bundle multi-frame still renderer for fast visual checks and design previews
  src/Main.tsx         4 layout modes: classic screen+card, framed `window` canvas, `phoneRec`, `full` talking head
  src/PhoneRec.tsx     portrait phone bezel + camera card + animated magnified `DetailPanel`
  src/Final.tsx        `Main` + inserted chapter cards (`afterCard` bleed guard) + speech-ducked music bed
  src/FinalSubset.tsx  renders only non-plain frames for `hybrid_render.py`
  src/MotionReel.tsx   renders each motion graphic in context for rapid review
  src/ShortV2.tsx      dynamic 1080x1920 vertical short (`full` / `split` / `face` shots + pill captions); modules in `src/shorts/`
  src/Short.tsx        JSON-driven 1080x1920 quick-crop vertical short from long-form cuts
  src/CutReview.tsx    side-by-side cut review with captions and join timeline
  src/motion/          `theme.ts`, `primitives.tsx` (Stage, PiP, chain handoffs, text fit), `graphics/` registry, `chapters.tsx`
projects/<name>/     per-video workspace (git-ignored): `inputs/` (symlinks), `names.txt`, `keeps.txt`, `pauses.txt`, `work/`, `out/`
projects/_assets/    shared local `music/` and `sfx/` libraries (git-ignored, populated during setup or via MCP)
```

## Key Commands (from repo root, `V="uv run --project pipeline vcut"`)
- `$V setup`: benchmark video encoders/decoders and GPU devices → `hardware.json`
- `$V models [--language en]`: download, cache, and smoke-test local transcription, alignment, recovery, face, and OCR models
- `$V new <name>` then `$V link <name> talking|screen|audio "<path>"`
- `$V prepare <name> [--until 600] [--language en]`: probe + transcribe + analyze
- `$V phrases <name> [from] [to] [--indexed]`: compact phrase transcript for writing `keeps.txt`
- `$V keep <name> projects/<name>/keeps.txt`: apply explicit keep-list → `work/decisions.json`
- `$V text <name> [--marks]`: print the resulting script (read end to end before building)
- `$V build <name>`: `edl` + `render` (camera at 1440p + 720p proxies) + `verify`
- `$V qa <name>`: independent second-ears re-transcription of the cut → `out/qa.md` + `out/qa_heard.md`
- `$V transcript <name>` / `$V chapters <name> [--transcript]`: final-timeline transcript & validated YouTube chapters
- `$V export <name>` / `$V clean <name> [--yes]`: copy final to `<recordings>/export/`; clean regenerable media **only after user confirms export**
- **720p draft:** `uv run --project pipeline --with "opencv-python-headless<4.12" python pipeline/tools/hybrid_render.py <name> --draft`
- **4K final:** first re-cut camera at full source height (`$V render <name> --only talking --talking-height 0`), then run `hybrid_render.py <name>` without `--draft` (for `faceKeys` or `phoneRec` projects, use `bash pipeline/tools/render_chunks.sh <name>`)
- **Batch preview stills:** `cd remotion && node stills.mjs Main '{"project":"<name>","proxy":true}' ../projects/<name>/work/stills 0.5 100:beat1 250:beat2`

## Core Invariants
- **Single frame grid:** Both `talking_cut.mp4` and `screen_cut.mp4` are cut by frame index from **one** `edl.json` on one CFR grid → identical frame counts. Never cut video with `-c copy`.
- **Silence-envelope joins:** Cut points sit inside real silence measured from the 5 ms loudness envelope near each word edge. Tight joins (glued words) cut at the quietest 5 ms and may slide that segment's audio by `≤ ½ frame`.
- **Semantic pauses:** Sentence breaks are labelled by meaning (`tools/pauses.py`): `mid` → speaker's natural word gap, `comma` → `0.15 s` (also used right before chapter cards), `flow` (same topic) → `0.35 s`, `topic` (new section/idea) → `0.85 s`.
- **Word-anchored graphics:** Motion items and chapter cards anchor to `{ "w": <src_word_index>, "pad": <sec> }` (built via `Plan.F("phrase")` in `make_plan.py`), so re-cuts never desync visuals from speech. Chapter cards sit on the exact join frame before a chapter's first word (`card_at()`).
- **Drafts before 4K:** Always send 720p proxy drafts for review; render full 4K only after explicit user approval. Never use proxies for a 4K final.
- **Audio mastering:** All renders (drafts, 4K finals, shorts) are mastered to `-14 LUFS / -1 dBTP` via `vcut.master`. Missing SFX/music files are skipped gracefully when `projects/_assets/` is empty.

<!-- CUSTOMIZE: Machine-specific notes from `hardware.json` (chip, RAM, concurrency, encoder quirks). -->
