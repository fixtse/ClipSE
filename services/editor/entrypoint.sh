#!/usr/bin/env bash
# Prepare the data volume (projects, shared music/SFX library, HOME for npm) and start the editor API.
set -euo pipefail
mkdir -p /data/projects/_assets/music /data/projects/_assets/sfx /data/home "${TORCH_HOME}" "${XDG_CACHE_HOME}"

# Whisper/alignment weights are shared with the `ai` service through HF_HOME (/models/whisper). That cache is
# usually created by the ai container as root, so when this (non-root) user cannot write to it, use a private
# cache and link in the models the ai service already downloaded: they are read, never downloaded twice.
shared="${HF_HOME}"
mkdir -p "${shared}/hub" 2>/dev/null || true
if ! { [ -d "${shared}/hub" ] && [ -w "${shared}/hub" ]; }; then
  private=/models/editor/hf
  mkdir -p "${private}/hub"
  if [ -d "${shared}/hub" ]; then
    for model in "${shared}"/hub/models--*; do
      [ -e "${model}" ] || continue
      [ -e "${private}/hub/$(basename "${model}")" ] || ln -s "${model}" "${private}/hub/$(basename "${model}")"
    done
  fi
  export HF_HOME="${private}" HUGGINGFACE_HUB_CACHE="${private}/hub"
  echo "clipse-editor: ${shared} is read-only for uid $(id -u); downloading new models to ${private}" >&2
fi

cd "${EDITOR_HOME}"
exec "$@"
