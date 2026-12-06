# ClipSE editor

AI long-form video editing without a desktop NLE. An HTTP API (FastAPI, port 8010) wraps the vendored
[antigravity-video-editor](https://github.com/danbuica/antigravity-video-editor) pipeline (`engine/`).
The client (videoManager) asks its own AI provider for decisions and sends them here; this service runs the media steps.

## Flow

1. `PUT /edits/{id}`: register the camera, screen and mic recordings (paths under `CLIPSE_EDITOR_MEDIA_ROOTS`) and the settings.
2. `POST /edits/{id}/jobs {"step":"prepare"}`: sync, WhisperX transcription with word alignment, analysis.
3. `GET /edits/{id}/transcript`: compact words, phrases and retake candidates for the AI.
4. `PUT /edits/{id}/keeps`, then `PUT /edits/{id}/pauses`: the reviewed cut.
5. `build`: EDL, cut render, verify, QA. `visuals`: face card, screen camera, auto zoom, privacy blurs.
6. `PUT /edits/{id}/plan`: motion graphics, chapter cards, music and SFX (see `GET /catalog`).
7. `draft` (720p preview), `final` (`{"resolution": "1080p"}` or 4K by default, −14 LUFS), `short`, `export`
   (copy into an export root with .srt and chapters).

Every job is queued on one GPU worker. `GET /edits/{id}` shows stages (with a `stale` flag when inputs changed
after the stage ran), the running job and outputs. `GET /edits/{id}/files/...` serves drafts and previews with Range support.

## Configuration

| Variable | Default | |
| --- | --- | --- |
| `CLIPSE_EDITOR_TOKEN` | empty | Bearer token clients must send |
| `CLIPSE_EDITOR_MEDIA_ROOTS` | `/media` | Colon-separated folders recordings may come from |
| `CLIPSE_EDITOR_EXPORT_ROOTS` | media roots | Folders exports may be written to |
| `REMOTION_GL` | `auto` | Chrome GL backend: `auto` uses the GPU (`angle-egl`) when an Nvidia GPU is visible, else `swangle` |

Models are cached in `/models` (`HF_HOME=/models/whisper`, shared with the `ai` service).

## Building the image

The Dockerfile is layered for caching: PyTorch and its CUDA wheels (~6 GB) sit in their own layer keyed on
`TORCH_VERSION`, then the rest of `uv.lock`, the API requirements, Remotion's `node_modules` and Chrome, and only then
the code. Editing the engine or the API rebuilds a few MB. BuildKit cache mounts keep the uv, npm and apt downloads,
so a changed dependency layer reinstalls from local disk. CI pushes the layer cache to `clipse-editor:buildcache`.
Keep the `TORCH_*` build args equal to `engine/pipeline/uv.lock` (a test checks this).

## Tests

```sh
make editor-test
```
