# syntax=docker/dockerfile:1.7
# ClipSE editor: antigravity-video-editor engine (Python `vcut` + Remotion) behind a small job API.
# GPU: NVENC/NVDEC through the static ffmpeg, WhisperX/faster-whisper on CUDA via the PyTorch CUDA wheels.
#
# Layers go from the slowest-changing to the fastest-changing so a code edit only rebuilds the last few MB:
#   system packages -> torch + CUDA wheels (~6 GB, keyed on TORCH_VERSION only) -> the rest of uv.lock
#   -> API requirements -> Remotion node_modules + Chrome (keyed on package-lock.json) -> engine/server code.
# BuildKit cache mounts keep the uv, npm and apt download caches between builds, so even a rebuilt
# dependency layer is reinstalled from local disk instead of re-downloaded.

ARG TORCH_VERSION=2.8.0
ARG TORCHAUDIO_VERSION=2.8.0
ARG TORCHVISION_VERSION=0.23.0

FROM node:22-bookworm-slim AS node

FROM ubuntu:24.04 AS ffmpeg
ARG FFMPEG_URL=https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/ffmpeg-master-latest-linux64-gpl.tar.xz
ARG FFMPEG_SHA256
RUN --mount=type=cache,target=/var/cache/apt,sharing=locked --mount=type=cache,target=/var/lib/apt/lists,sharing=locked \
     rm -f /etc/apt/apt.conf.d/docker-clean \
  && apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends curl ca-certificates xz-utils \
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

# Build-time caches live under /root and are BuildKit cache mounts (not part of the image).
ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    UV_PYTHON_DOWNLOADS=never \
    UV_LINK_MODE=copy \
    UV_CACHE_DIR=/root/.cache/uv \
    npm_config_cache=/root/.npm \
    EDITOR_HOME=/opt/editor \
    VIRTUAL_ENV=/opt/editor/engine/pipeline/.venv

# Python 3.12 (Ubuntu 24.04 default), fonts and the libraries Remotion's headless Chrome needs.
RUN --mount=type=cache,target=/var/cache/apt,sharing=locked --mount=type=cache,target=/var/lib/apt/lists,sharing=locked \
     rm -f /etc/apt/apt.conf.d/docker-clean \
  && apt-get update && apt-get install -y --no-install-recommends \
      python3.12 python3.12-venv ca-certificates curl bash procps \
      libnss3 libdbus-1-3 libatk1.0-0t64 libatk-bridge2.0-0t64 libcups2t64 libdrm2 libxkbcommon0 \
      libxcomposite1 libxdamage1 libxfixes3 libxrandr2 libgbm1 libpango-1.0-0 libcairo2 libasound2t64 \
      libegl1 libgl1 libglib2.0-0t64 libgomp1 fonts-dejavu-core fonts-noto-color-emoji

COPY --from=ffmpeg /ffmpeg/bin/ffmpeg /ffmpeg/bin/ffprobe /usr/local/bin/
COPY --from=node /usr/local/bin/node /usr/local/bin/node
COPY --from=node /usr/local/lib/node_modules /usr/local/lib/node_modules
RUN ln -s ../lib/node_modules/npm/bin/npm-cli.js /usr/local/bin/npm \
  && ln -s ../lib/node_modules/npm/bin/npx-cli.js /usr/local/bin/npx
COPY --from=ghcr.io/astral-sh/uv:0.13.10 /uv /usr/local/bin/uv

WORKDIR /opt/editor

# 1. PyTorch + its CUDA libraries, the bulk of the image. Keyed only on the versions below (keep them equal
#    to engine/pipeline/uv.lock), so changing any other Python dependency does not rebuild this layer.
ARG TORCH_VERSION
ARG TORCHAUDIO_VERSION
ARG TORCHVISION_VERSION
RUN --mount=type=cache,target=/root/.cache/uv,sharing=locked \
    uv venv "$VIRTUAL_ENV" --python /usr/bin/python3.12 \
  && uv pip install --python "$VIRTUAL_ENV/bin/python" \
       "torch==${TORCH_VERSION}" "torchaudio==${TORCHAUDIO_VERSION}" "torchvision==${TORCHVISION_VERSION}"

# 2. Everything else in the lock (WhisperX, ctranslate2, OpenCV, OCR...). torch is already satisfied, so
#    uv only installs the remaining packages. Bytecode is compiled once here for the whole venv.
COPY engine/pipeline/pyproject.toml engine/pipeline/uv.lock engine/pipeline/
RUN --mount=type=cache,target=/root/.cache/uv,sharing=locked \
    cd engine/pipeline && uv sync --frozen --no-install-project --compile-bytecode --python /usr/bin/python3.12

# 3. API server dependencies.
COPY server/requirements.txt server/requirements.txt
RUN --mount=type=cache,target=/root/.cache/uv,sharing=locked \
    uv pip install --python "$VIRTUAL_ENV/bin/python" --compile-bytecode -r server/requirements.txt

# 4. Remotion 4 + its headless Chrome. Only the webpack cache dir must be writable by the runtime user.
COPY engine/remotion/package.json engine/remotion/package-lock.json engine/remotion/
RUN --mount=type=cache,target=/root/.npm,sharing=locked \
    cd engine/remotion && npm ci --no-audit --no-fund \
  && npx remotion browser ensure \
  && mkdir -p node_modules/.cache && chmod -R a+rwX node_modules/.cache

# 5. Code. The engine runs from source through PYTHONPATH (set per job), so no project install is needed here.
COPY engine engine
RUN cd engine/remotion && npm run build:player \
  && cd .. && "$VIRTUAL_ENV/bin/python" pipeline/tools/sfx_synth.py assets/sfx
COPY server server
COPY entrypoint.sh /usr/local/bin/clipse-editor
# Engine state lives on the data volume: projects, hardware profile and editor config.
RUN cd /opt/editor/engine && rm -rf projects && ln -s /data/projects projects \
  && ln -sf /data/hardware.json hardware.json && ln -sf /data/editor_config.json editor_config.json \
  && chmod a+rwx /opt/editor/engine/remotion \
  && mkdir -p /data /models && chmod 0777 /data /models \
  && chmod +x /usr/local/bin/clipse-editor

# Runtime environment. ctranslate2 (faster-whisper) loads cuBLAS/cuDNN from the PyTorch CUDA wheels.
ENV CLIPSE_EDITOR_ENGINE_DIR=/opt/editor/engine \
    CLIPSE_EDITOR_DATA_DIR=/data \
    VCUT_PYTHON=/opt/editor/engine/pipeline/.venv/bin/python \
    PYTHONPATH=/opt/editor/engine/pipeline \
    HOME=/data/home \
    # Same Hugging Face cache as the `ai` service, so Whisper weights are downloaded once.
    HF_HOME=/models/whisper \
    HUGGINGFACE_HUB_CACHE=/models/whisper/hub \
    TORCH_HOME=/models/editor/torch \
    XDG_CACHE_HOME=/models/editor/cache \
    REMOTION_GL=swangle \
    NVIDIA_DRIVER_CAPABILITIES=compute,utility,video,graphics \
    LD_LIBRARY_PATH=/opt/editor/engine/pipeline/.venv/lib/python3.12/site-packages/nvidia/cublas/lib:/opt/editor/engine/pipeline/.venv/lib/python3.12/site-packages/nvidia/cudnn/lib \
    PATH=/opt/editor/engine/pipeline/.venv/bin:${PATH}

EXPOSE 8010
ENTRYPOINT ["clipse-editor"]
CMD ["uvicorn", "server.app:app", "--host", "0.0.0.0", "--port", "8010"]
