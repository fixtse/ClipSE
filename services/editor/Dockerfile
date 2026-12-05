# syntax=docker/dockerfile:1.7
# ClipSE editor: antigravity-video-editor engine (Python `vcut` + Remotion) behind a small job API.
# GPU: NVENC/NVDEC through the static ffmpeg, WhisperX/faster-whisper on CUDA via the PyTorch CUDA wheels.

FROM node:22-bookworm-slim AS node

FROM ubuntu:24.04 AS ffmpeg
ARG FFMPEG_URL=https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/ffmpeg-master-latest-linux64-gpl.tar.xz
ARG FFMPEG_SHA256
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends curl ca-certificates xz-utils \
  && cd /tmp \
  && archive="${FFMPEG_URL##*/}" \
  && if [ -n "$FFMPEG_SHA256" ]; then \
       printf '%s  %s\n' "$FFMPEG_SHA256" "$archive" > ffmpeg.sha256; \
     else \
       curl -fsSL --retry 3 "${FFMPEG_URL%/*}/checksums.sha256" -o checksums.sha256 \
       && awk -v archive="$archive" '$2 == archive { print }' checksums.sha256 > ffmpeg.sha256; \
     fi \
  && curl -fsSL --retry 3 "$FFMPEG_URL" -o "$archive" \
  && sha256sum --strict -c ffmpeg.sha256 \
  && mkdir /ffmpeg && tar -xJf "$archive" --strip-components=1 -C /ffmpeg

FROM ubuntu:24.04

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    UV_PYTHON_DOWNLOADS=never \
    UV_LINK_MODE=copy \
    UV_COMPILE_BYTECODE=1 \
    EDITOR_HOME=/opt/editor \
    CLIPSE_EDITOR_ENGINE_DIR=/opt/editor/engine \
    CLIPSE_EDITOR_DATA_DIR=/data \
    VCUT_PYTHON=/opt/editor/engine/pipeline/.venv/bin/python \
    HOME=/data/home \
    # Same Hugging Face cache as the `ai` service, so Whisper weights are downloaded once.
    HF_HOME=/models/whisper \
    HUGGINGFACE_HUB_CACHE=/models/whisper/hub \
    TORCH_HOME=/models/editor/torch \
    XDG_CACHE_HOME=/models/editor/cache \
    REMOTION_GL=swangle \
    NVIDIA_DRIVER_CAPABILITIES=compute,utility,video,graphics

# Python 3.12 (Ubuntu 24.04 default), fonts and the libraries Remotion's headless Chrome needs.
RUN apt-get update && apt-get install -y --no-install-recommends \
      python3.12 python3.12-venv ca-certificates curl bash procps \
      libnss3 libdbus-1-3 libatk1.0-0t64 libatk-bridge2.0-0t64 libcups2t64 libdrm2 libxkbcommon0 \
      libxcomposite1 libxdamage1 libxfixes3 libxrandr2 libgbm1 libpango-1.0-0 libcairo2 libasound2t64 \
      libegl1 libgl1 libglib2.0-0t64 libgomp1 fonts-dejavu-core fonts-noto-color-emoji \
  && rm -rf /var/lib/apt/lists/*

COPY --from=ffmpeg /ffmpeg/bin/ffmpeg /ffmpeg/bin/ffprobe /usr/local/bin/
COPY --from=node /usr/local/bin/node /usr/local/bin/node
COPY --from=node /usr/local/lib/node_modules /usr/local/lib/node_modules
RUN ln -s ../lib/node_modules/npm/bin/npm-cli.js /usr/local/bin/npm \
  && ln -s ../lib/node_modules/npm/bin/npx-cli.js /usr/local/bin/npx
COPY --from=ghcr.io/astral-sh/uv:0.13.10 /uv /usr/local/bin/uv

WORKDIR /opt/editor

# Python engine (locked) + API server dependencies in one venv.
COPY engine/pipeline/pyproject.toml engine/pipeline/uv.lock engine/pipeline/
RUN --mount=type=cache,target=/root/.cache/uv \
    cd engine/pipeline && uv sync --frozen --no-install-project --python /usr/bin/python3.12
COPY server/requirements.txt server/requirements.txt
RUN --mount=type=cache,target=/root/.cache/uv \
    uv pip install --python engine/pipeline/.venv/bin/python -r server/requirements.txt

# Remotion 4 + its headless Chrome.
COPY engine/remotion/package.json engine/remotion/package-lock.json* engine/remotion/
RUN --mount=type=cache,target=/root/.npm \
    cd engine/remotion && (if [ -f package-lock.json ]; then npm ci; else npm install; fi) \
    && npx remotion browser ensure

COPY engine engine
COPY server server
RUN --mount=type=cache,target=/root/.cache/uv \
    cd engine/pipeline && uv sync --frozen --python /usr/bin/python3.12 \
  # Engine state lives on the data volume: projects, hardware profile and editor config.
  && cd /opt/editor/engine && rm -rf projects && ln -s /data/projects projects \
  && ln -sf /data/hardware.json hardware.json && ln -sf /data/editor_config.json editor_config.json \
  # Remotion writes its bundle cache next to node_modules; let the runtime user do that.
  && mkdir -p /opt/editor/engine/remotion/node_modules/.cache && chmod -R a+rwX /opt/editor/engine/remotion \
  && mkdir -p /data /models && chmod 0777 /data /models

# ctranslate2 (faster-whisper) loads cuBLAS/cuDNN from the PyTorch CUDA wheels.
ENV LD_LIBRARY_PATH=/opt/editor/engine/pipeline/.venv/lib/python3.12/site-packages/nvidia/cublas/lib:/opt/editor/engine/pipeline/.venv/lib/python3.12/site-packages/nvidia/cudnn/lib \
    PATH=/opt/editor/engine/pipeline/.venv/bin:${PATH}

COPY entrypoint.sh /usr/local/bin/clipse-editor
RUN chmod +x /usr/local/bin/clipse-editor

EXPOSE 8010
ENTRYPOINT ["clipse-editor"]
CMD ["uvicorn", "server.app:app", "--host", "0.0.0.0", "--port", "8010"]
