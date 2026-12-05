# Audio-First & Visual-Cue Sync Guide

Use this reference during `setup-editor` Phase 2 (and whenever a user's footage fails automatic sync in `cut`) to coach the user on effortless multi-track synchronization.

---

## 1. Primary Method: Audio Cross-Correlation (Automatic, Sub-Millisecond)

When **both** the camera/mic file and the screen recording contain room audio, `vcut prepare <project>` aligns them automatically in `pipeline/vcut/probe.py`:

1. It extracts 16 kHz mono audio from the master clock (`audio.*` if linked, otherwise `talking.*`) and from `screen.*`.
2. It runs a two-stage loudness-envelope + multi-window sample-level FFT cross-correlation (`scipy.signal.fftconvolve`) to find `screen_start` on the master clock accurate to ~1 ms.
3. It checks **8 windows across the recording** to confirm correlation (`confirmed: true`) and measures **clock drift** (`drift_ms_over_file`), saving everything in `projects/<name>/work/probe.json`.

### How to Enable Mic Audio on Screen Recordings (One-Time Check)
Even a tinny built-in laptop mic on the screen recording is enough for sub-millisecond alignment — the final video **only** uses your clean dedicated mic (`audio.*`) or camera mic (`talking.*`), never the screen audio!

- **macOS Screenshot Bar (`Cmd + Shift + 5`):** Click **Options** -> under **Microphone**, select **Built-in Microphone** (instead of *None*). macOS remembers this setting permanently.
- **QuickTime Player (`New Screen Recording`):** Click the arrow/Options next to Record and select any active microphone.
- **OBS Studio (macOS / Windows / Linux):** Ensure **Mic/Aux** is unmuted in the Audio Mixer so Track 1 records room sound alongside the display capture.
- **iPhone / iPad Screen Recording:** Long-press the **Screen Recording** button in Control Center and tap the **Microphone** icon until it says **Microphone On**.

> **What about separate external mics (WAV/MP3)?**
> Link your clean microphone as `vcut link <name> audio /path/to/mic.wav`. It automatically becomes the master clock, and both `talking` and `screen` align to it via scratch audio!

---

## 2. Fallback Method: Visual Screen-Cue Sync (`projects/<name>/sync.json`)

Sometimes a screen recording has **no audio track at all** (`probe` exits asking for `sync.json`), or was recorded in a silent room where `probe.json` warns `audio sync correlation is weak`.

When that happens, `vcut` aligns the screen recording **visually** by matching an event seen on the screen to an event heard/seen on the master clock, then writing `projects/<name>/sync.json`:

```json
{
  "screen_start": 24.58
}
```

### Exact Definition of `screen_start`
`screen_start` is **where `screen` `00:00` sits on the master clock** (`master_time = screen_time + screen_start`, so `screen_start = master_time - screen_time` for the same real-world instant):
- **Positive `screen_start`** (`+24.58`): `screen.*` started **24.58 s after** the master (`talking` / `audio`) recording started.
- **Negative `screen_start`** (`-3.10`): `screen.*` started **3.10 s before** the master recording started.

### Two Ways to Find `screen_start` Visually

#### Option A: Intentional 3-Second Start Cue (Recommended Habit if Recording Silent Screens)
If you ever record without screen audio, do one crisp action near the start while speaking:
1. Hit record on both camera and screen.
2. Look at the screen, say **"Sync click now"**, and click to open/close a window or toggle a dark/light tab on the word **"now"**.
3. Transcribe the master audio (temporarily link `talking` as `screen` if needed, or inspect `master.wav`), read the exact timestamp of `"now"` (`master_t`), and step frames on `screen.*` (`ffmpeg -ss ... -vf fps=25`) to find the exact frame the window changes (`screen_t`).
4. Set `"screen_start": round(master_t - screen_t, 3)` in `projects/<name>/sync.json`, then re-run `vcut probe <name>`.

#### Option B: Retroactive Sync on Already-Recorded Footage (No Slate Needed)
Even if you forgot a start cue and recorded zero screen audio, the agent can still sync the files by inspecting the screen:
1. Inspect spoken cues (`"Let's click Run"`, `"If I open settings"`, `"Look at this error"`) or audible mouse clicks / keyboard return hits on the master audio (`master_t`).
2. Extract a coarse 1 fps strip around that window on `inputs/screen.*`, narrow down to a 25 fps strip (`0.04 s` per frame), and locate the exact frame where the button depresses, modal opens, or terminal command fires (`screen_t`).
3. Cross-check on **two** moments (one near the start of the shoot, one near the end) to confirm zero clock drift.
4. Write `projects/<name>/sync.json` (`{"screen_start": <master_t - screen_t>}`), run `vcut prepare <name>` + `vcut build <name>`, and verify across the whole cut with:
   ```bash
   uv run --project pipeline python pipeline/tools/screen_sync_check.py projects/<name>
   ```

---

## 3. High-Leverage Filming Habits to Share During Setup

Share these brief tips with the user during Phase 2 — they multiply cut quality with zero extra filming effort:

1. **Pause 0.5 s cleanly before retakes:** If you stumble on a sentence, stop speaking for half a second and restart the sentence cleanly from the beginning. Avoid starting the retake mid-breath over the tail of the mistake.
2. **Speak live instructions to the editor:** Anytime during filming you can say *"Editor, cut that last minute"*, *"Scratch that, let me explain it simpler"*, or *"Editor, put a diagram of these three steps right here"*. The agent reads every spoken instruction during `cut` and `motion` and removes the instruction itself from the cut!
3. **Name UI elements out loud when clicking:** Saying *"Click **Deploy** in the top right"* lets `autozoom.py` match your spoken word `"Deploy"` against screen OCR + cursor templates to propose smooth `1.6x` zooms automatically.
4. **Dictated prompts & long typing:** Don't worry about typing slowly on camera — `cut` can speed up prompt-dictation stretches (`1.5x` pitch-preserving stretch via `speeds` in `decisions.json`) or trim silent typing waits.
