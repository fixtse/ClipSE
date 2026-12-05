---
name: shorts
description: Create high-retention 1080x1920 vertical shorts (YouTube Shorts, Instagram Reels, TikTok) either extracted from a finished long-form project or cut from standalone recordings. Trigger when the user asks to pull shorts from a long-form video, edit a standalone short, or render YT/IG/TikTok vertical variants.
---

# Vertical Shorts Engine (`shorts`)

Build crisp `1080x1920` vertical shorts in two ways:
1. **Extracted from a finished long-form project** (`projects/<name>/`) — splicing together **only real lines already spoken** on the cut timeline into tight 30–55 second self-contained stories.
2. **Cut from standalone recordings** — running `vcut` first, including splitting multi-short batch shoots into individual short projects.

---

## CUSTOMIZE: Vertical Shorts Defaults
*(Populated automatically by `setup-editor` or first-time `/shorts` style pick — consult `editor_config.json -> shorts_defaults`)*
- **Preferred engine:** `ShortV2` (fast `full` / `split` / `face` layout switching) or `Short` (quick JSON 2-panel crop)
- **Platforms:** `"yt"` (YouTube Shorts with `"Full video"` bottom-left arrow `EndCard`) and/or `"ig"` (Instagram Reels / TikTok with `<CommentCTA>` or clean ending, no arrow)
- **Audio:** `-14 LUFS` mastered voice + optional speech-ducked music/SFX (`sfx_volume: 0.05`) from `projects/_assets/`

> **First-time Shorts style preview (if Shorts were skipped during `/setup-editor` or the user asks for style options):**
> After proposing the best candidate moments (Step 1), render **2–3 distinct vertical style options** (varying layout split/framing and caption treatment — e.g., Option A: `ShortV2` 50/50 split + bold pill captions on seam; Option B: `ShortV2` full-bleed proof + lower-third minimal badge captions; Option C: `Short` square `1080x1080` top + stroked active-word captions) as real PNG stills via `remotion/stills.mjs`, copy them to `<Artifact Directory Path>/` to show inline in a carousel **before** building the full short, and save the user's chosen style into `ShortV2.tsx` / `editor_config.json`!

---

## Workflow A: Extracting Vertical Shorts from a Long-Form Video

### Step 1: Mine & Propose 3–5 Candidate Stories (`short_candidates.py`)
1. Print the sentence-indexed cut transcript digest (with `[FACE]` / `[SCREEN]` layout indicators and `[src_i..src_j]` word indices):
   ```bash
   uv run --project pipeline python pipeline/tools/short_candidates.py projects/<project>
   ```
2. Propose **3–5 distinct short ideas** (30–55 s each) for user approval before building:
   - **Self-contained arc:** **Hook** (bold claim, surprising result, or painful problem in seconds `0–3`) -> **Proof / Mechanism** (2–3 concrete beats showing it working) -> **Payoff / CTA** (`EndCard` pointing to the full video on YouTube or keyword CTA on IG/TikTok).
   - **Real spoken words only:** Jump across non-adjacent `segments: [{from, to}, ...]` on `out/transcript_cut.json` (e.g., `[142.4, 151.8]` + `[612.1, 638.0]`) as long as the spliced sentences flow grammatically together!
   - **Boundary hygiene:** Start `0.06 s` before the first word's `start` and end `0.12 s` after the last word's `end` (check `out/transcript_cut.json` word timestamps so zero syllables clip).

### Step 2: Choose Clean Visual Sources (Critical Rule!)
- **Always pull face and screen separately** from the clean cut tracks:
  - Speaker face: `out/talking_cut.mp4` (cropped via `faceSplit` / `faceFull`)
  - Screen / demo proof: `out/screen_cut.mp4` (zoomed cleanly with `<ClipZoom>` in [kit.tsx](../../../remotion/src/shorts/kit.tsx)) or project screenshots (`<FitAsset>`)
  - Voice audio: `work/cut_master.wav` (clean `-14 LUFS` voice without baked long-form chapter cards or music!)
- **NEVER crop over a rendered 16:9 `*_final_4k.mp4` corner face card** — cropping a 16:9 composite that already contains a small corner speaker bubble while also showing the speaker in the bottom panel creates a double-face glitch!

### Step 3: Build in `ShortV2` (Recommended) or `Short` (Quick Crop)

#### Mode 1 — `ShortV2` (Dynamic Multi-Layout: `full` / `split` / `face`)
Switches layout every **1.5–3 seconds** to hold retention:
- `"face"` (`1080x1920` alternating punch-in on speaker) — hook line, reactions, punchlines, CTA
- `"split"` (`1080x960` visual top + `1080x960` speaker bottom) — explaining while showing live UI
- `"full"` (`1080x1920` visual alone) — close-up proof moments, terminal output, diagrams

To add a `ShortV2` short `<id>`:
1. Create `remotion/src/shorts/<id>.tsx` exporting `shots(variant)` and `Visual` (see [example.tsx](../../../remotion/src/shorts/example.tsx) and helpers in [kit.tsx](../../../remotion/src/shorts/kit.tsx): `ClipZoom`, `FitAsset`, `PillBadge`, `CommentCTA`).
2. Register `<id>` in `CONTENT` inside [index.ts](../../../remotion/src/shorts/index.ts).
3. Write `projects/<project>/shorts/<id>.json`:
   ```json
   {
     "project": "<project>",
     "content": "<id>",
     "segments": [{ "from": 42.10, "to": 58.40 }, { "from": 190.20, "to": 211.65 }],
     "audioSrc": "work/cut_master.wav",
     "faceSrc": "out/talking_cut.mp4",
     "endCard": "Full video",
     "endSeconds": 3.5,
     "variant": "yt",
     "fixes": {}
   }
   ```

#### Mode 2 — `Short` (JSON-Only 2-Panel Crop)
No TypeScript file needed — write `projects/<project>/shorts/<id>.json` with `segments`, `top: [{from, to, mode: "crop" | "fit", x, y, w}]` over `topSrc: "out/screen_cut.mp4"`, `full: [{from, to}]` for hook talking-head moments, and `endCard`.

---

## Workflow B: Standalone Short Recordings (Single or Batch Shoot)

1. If the user recorded **several shorts in one continuous take**, run `vcut new` + `vcut link` + `vcut prepare` once to inspect `work/candidates.md`, split the boundaries into clean per-short projects (`<batch>_s1`, `<batch>_s2`, ...), and edit each short individually.
2. Run the tight `cut` pass (`keeps.txt` -> `vcut keep`, `pauses.py` with snappy `0.20 s` flow pauses, `vcut build`, `vcut qa`) so `work/cut_master.wav` and `out/talking_cut.mp4` are crisp.
3. Frame and render with `ShortV2` (`segments: [{"from": 0, "to": <duration>}]`).

---

## Visual Verification & Rendering (`-14 LUFS`)

1. **Typecheck & inspect stills first (`remotion/stills.mjs`):**
   - Run `npm --prefix remotion exec tsc -- --noEmit`.
   - Batch-render 4–6 stills across `face`, `split`, `full`, and the `EndCard`:
     ```bash
     cd remotion && node stills.mjs ShortV2 "$(cat ../projects/<project>/shorts/<id>.json)" ../projects/<project>/work/short_stills 0.5 10:face 55:split 110:full
     ```
   - Inspect every PNG with `read_file`:
     - Verify speaker's eyes sit near the upper third in `face` / well-centered in `split` (adjust `faceSplit` / `faceFull` if off-center).
     - Verify no UI text is clipped at the left/right edges of `1080` px (`FitAsset` / `ClipZoom`).
     - Verify **one text focus at a time** — badges sit near `top: 64`, never colliding with `PillCaptions` (`y=960` in `split`, `y=1380` in `full`/`face`) or platform safe zones.
2. **Render & master to `-14 LUFS`:**
   ```bash
   cd remotion && npx remotion render ShortV2 ../projects/<project>/work/short_<id>_raw.mov \
     --codec=h264 --audio-codec=pcm-16 --gl=angle --props=../projects/<project>/shorts/<id>.json
   cd .. && uv run --project pipeline python -c "from pathlib import Path; from vcut.master import master; print(master(Path('projects/<project>/work/short_<id>_raw.mov'), Path('projects/<project>/out/short_<id>_yt.mp4')))"
   ```
   *(For an Instagram/TikTok variant without the YouTube related-video arrow, pass `"variant": "ig"` and omit `endCard` or use `<CommentCTA>`.)*
