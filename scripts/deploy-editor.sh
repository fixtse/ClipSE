#!/usr/bin/env bash
# Build the editor image on this machine and restart the editor with it, without waiting for CI.
# Unchanged layers come from the local build cache, or from CI's registry cache the first time.
set -euo pipefail
cd "$(dirname "$0")/.."
image=ghcr.io/fixtse/clipse-editor
docker buildx build --builder default --load -t "$image:latest" \
  --cache-from "type=registry,ref=$image:buildcache" services/editor
# A restart kills a running step, so wait for the editor to be idle.
for _ in $(seq 360); do
  busy=$(docker compose exec -T editor sh -c 'grep -lE "\"status\": \"(running|queued)\"" /data/projects/*/edit.json 2>/dev/null || true')
  [ -z "$busy" ] && break
  echo "Waiting for a running step: $busy"; sleep 10
done
[ -z "$busy" ] || { echo "The editor is still busy; the new image is built but not started." >&2; exit 1; }
docker compose up -d --no-deps editor
for _ in $(seq 60); do
  curl -fsS "http://localhost:${CLIPSE_EDITOR_PORT:-8010}/health" >/dev/null 2>&1 && { echo "Editor is up"; exit 0; }
  sleep 1
done
echo "The editor did not answer after the restart" >&2; exit 1
