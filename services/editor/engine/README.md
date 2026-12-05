# Antigravity AI Video Editor (Template)

An agentic video editing studio built for **Google Antigravity**. Drop in your raw recordings and your agent:

- **Syncs** your camera, screen recording, and microphone automatically by audio (or via visual screen cues when a screen capture has no sound)
- **Transcribes** every word locally with word-level timing, disfluency preservation, and a loudness-gap recovery pass (`WhisperX large-v3` + `wav2vec2` + `mlx-whisper` / `faster-whisper`)
- **Cuts retakes & tightens pacing**: the last complete take wins, false starts and fillers are removed, and pauses are shaped semantically by meaning (`mid`, `comma`, `flow`, `topic`)
- **Follows spoken filming notes** (*"Editor, zoom in right here"*, *"Editor, blur my email"*, *"Editor, cut that last line"*)
- **Lays out the video** in Remotion: framed window canvas, full-bleed screen + face card, portrait phone + detail magnifier, or full-screen talking head with auto-zooms and frame-tracked privacy blurs
- **Adds custom motion graphics, chapter cards, ducked music, and sound effects** anchored directly to spoken words so re-cuts never break timing
- **Renders fast 720p drafts** for review and **hybrid 4K finals** (`ffmpeg` hardware compositing for plain frames + GPU-accelerated Remotion for graphics, mastered to `-14 LUFS`)
- **Cuts vertical Shorts, Reels, and TikToks** (`1080x1920`) either straight from finished long-form videos or from standalone recordings

The engine is complete, while the **visual style, animations, layout rules, and audio preferences start completely blank** so you can make it 100% yours.

> **Using this in a company of 4 or more people?** Videos are rendered with [Remotion](https://www.remotion.dev), which is free for individuals, companies with up to 3 employees, and non-profits, while larger companies require a [Remotion company license](https://www.remotion.dev/license). See [LICENSE](./LICENSE).

---

## Quickstart (Guided Setup in Antigravity)

1. Open this folder as a workspace in **Antigravity**.
2. In chat, invoke the **`/setup-editor`** skill:
   ```text
   /setup-editor
   ```
3. The `setup-editor` wizard will guide you step by step:
   - Check `ffmpeg`, `uv`, and `Node.js`, test your GPU/video encoders (`vcut setup`), and download + verify the local speech & vision models (`vcut models`).
   - Walk through what you record and teach you effortless **audio-first syncing** (plus **visual-cue syncing** for silent screen recordings).
   - Preview layout options on a synthetic test project (or a short clip of your own footage).
   - Act as an **interactive motion designer** — showing style archetypes, rendering real multi-beat Remotion stills and MP4 preview reels, and iterating back and forth until you love your custom animations.
   - Configure how you want to handle music and sound effects (connecting an audio MCP server, dropping local files into `projects/_assets/`, or keeping edits voice-only).
   - Run an end-to-end verification draft and vertical short render so you are ready for your first real video.

---

## Manual Install (Optional)

Prerequisites: **macOS, Windows, or Linux** with [uv](https://docs.astral.sh/uv/) (Python 3.12), Node.js 18+, `ffmpeg`, and `git`.

- **macOS:** `brew install uv node ffmpeg git`
- **Windows:** `winget install astral-sh.uv OpenJS.NodeJS.LTS Gyan.FFmpeg Git.Git`
- **Linux:** install `ffmpeg`, `nodejs`, and `git` via your package manager, and `uv` from `docs.astral.sh/uv`

```bash
uv run --project pipeline vcut setup          # installs Python env & benchmarks GPU / video encoders -> hardware.json
uv run --project pipeline vcut models         # downloads & verifies local WhisperX / wav2vec2 / OCR models
npm --prefix remotion install                 # installs Remotion 4
uv run --project pipeline python pipeline/tests/make_synthetic.py   # creates projects/example
```

---

## Included Antigravity Customizations

- [`GEMINI.md`](./GEMINI.md) — Workspace architecture, safety invariants, and command reference.
- [`.agents/skills/setup-editor/`](./.agents/skills/setup-editor/SKILL.md) — Step-by-step setup wizard, model installer, sync guide, and interactive animation studio.
- [`.agents/skills/cut/`](./.agents/skills/cut/SKILL.md) — End-to-end retake cutting, semantic pause pass, independent QA, privacy blurs, draft review, and 4K rendering.
- [`.agents/skills/motion/`](./.agents/skills/motion/SKILL.md) — Word-anchored motion plans, hook openers, chapter cards, music ducking, and SFX leveling.
- [`.agents/skills/shorts/`](./.agents/skills/shorts/SKILL.md) — Dynamic vertical shorts (`full` / `split` / `face`) cut from long-form videos or standalone shoots.
- [`.agents/skills/description/`](./.agents/skills/description/SKILL.md) — Validated final-timeline YouTube chapters, SEO descriptions, and short-form captions.
