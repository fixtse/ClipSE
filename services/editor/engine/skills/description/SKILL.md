---
name: description
description: Generate accurate, non-spoiler YouTube descriptions, validated final-timeline chapters, SEO tags, pinned comments, and short-form social captions from a finished project's transcript. Trigger when the user asks for a YouTube description, video chapters/timestamps, tags, titles, or social post copy for a video or short.
---

# YouTube Description, Validated Chapters & Social Copy (`description`)

Write high-converting, human-sounding metadata directly from the **actual finished video timeline** (`out/transcript_cut.json` + `out/motion.json` chapter card offsets) — never guess timestamps or invent claims not in the video.

---

## CUSTOMIZE: Channel Links, Tone & CTA Defaults
*(Populated automatically by `setup-editor` — consult `editor_config.json -> description_defaults`)*
- **Primary CTA / Link:** *(configure in `editor_config.json -> description_defaults.primary_cta` or ask the user if unset)*
- **Recurring links / socials:** *(configure in `editor_config.json -> description_defaults.links`)*
- **Voice & formatting:** Direct, clear, zero corporate fluff, **never use em-dashes or en-dashes** (use periods, commas, colons, or parentheses instead).

---

## Step 1: Extract Exact Final-Timeline Timestamps (`vcut chapters`)

Remember that `Final` inserts `chapterSeconds` (`2.2 s` default) title cards at every chapter boundary in `out/motion.json`, shifting every subsequent timestamp on `out/<name>_final_4k.mp4`!

Always run:
```bash
uv run --project pipeline vcut chapters <project> --transcript
```
This reads `out/transcript_cut.json` + `out/motion.json` and writes:
1. `projects/<project>/out/youtube_chapters.txt` — any chapters in `motion.json`, shifted to **exact final-video `MM:SS`** and validated against YouTube's rules.
2. `projects/<project>/out/transcript_final_timeline.md` — every spoken sentence stamped with its **exact final-video `[MM:SS]`** so you can build or expand granular chapters (`6–12` chapters for a 10–25 min video).

### YouTube Chapter Validation Checklist (Mandatory)
Before outputting chapters, verify all 4 rules required by YouTube:
1. First chapter starts at **`0:00`** (e.g., `0:00 ...`).
2. At least **3 chapters** in chronological order.
3. Every chapter is **>= 10 seconds** apart (`next_ts - prev_ts >= 10 s`).
4. Chapter titles summarize the value/topic clearly in **2–6 words** without spoiling the final reveal or using clickbait caps.

---

## Step 2: Mine Real Keywords & Tools Mentioned

Scan `out/transcript_final_timeline.md` (and `names.txt`) for:
- Exact tools, frameworks, models, CLI commands, and workflows actually demonstrated in the video.
- The core problem solved in the first 45 seconds (this anchors the **above-the-fold first 2 lines** of the YouTube description, which appear in YouTube search snippets!).

---

## Step 3: Draft the Metadata Package (`projects/<project>/out/description.md`)

Write `projects/<project>/out/description.md` (automatically copied alongside the video when `vcut export <project>` runs!) with these copy-paste blocks:

### 1. Title Ideas (3–5 Options, `< 60 chars` Ideal)
- Concrete outcome or curiosity gap grounded in what is actually built/shown on screen.

### 2. YouTube Description
Structure cleanly without em/en-dashes:
- **Lines 1–2 (Above the Fold, `< 150 chars`):** Punchy 1–2 sentence hook stating what the viewer gets and the core topic keyword, followed immediately by the primary link/CTA if configured in `editor_config.json`.
- **What You Will Learn / Overview (3–5 concise bullets or 1 short paragraph):** Practical summary of the workflow covered (no spoilers if the video builds to a benchmark or surprise outcome).
- **Resources & Links Mentioned:** Every tool, repo, or resource explicitly referenced in the cut transcript (use `[Link: <tool>]` placeholders for any URL not yet in `editor_config.json` so nothing is hallucinated).
- **Timestamps (`Chapters`):** The validated `0:00` list from Step 1 (also update `out/youtube_chapters.txt` if you refined chapter titles/timestamps!).

### 3. YouTube Tags (`< 500 characters` total, comma-separated)
- Mix exact tool names, specific workflow phrases, and broader category search terms in a single copy-paste comma-separated line under 500 characters total.

### 4. Pinned Comment
- Short, conversational 1–2 line comment inviting specific viewer engagement or pointing to the main resource link.

### 5. Optional Short-Form Captions (When Shorts Exist in `projects/<project>/shorts/`)
If shorts were generated for this project, include ready-to-paste short captions:
- **YouTube Shorts title (`< 55 chars`):** Punchy curiosity hook.
- **Instagram Reels / TikTok caption:** 1-line hook + brief context + keyword CTA (if `variant: "ig"` used a `<CommentCTA>`).
