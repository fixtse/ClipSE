#!/usr/bin/env bash
# Resumable 4K chunked Remotion render (used for projects with moving `faceKeys` or `phoneRec` layouts).
# Each chunk renders `Final` with uncompressed PCM audio in `.mov`, joins sample-exact, and masters once to -14 LUFS.
#
# Usage (from repo root):
#   bash pipeline/tools/render_chunks.sh <project> [chunk=4000] [concurrency=auto] [motionFile=motion.json] [out=<project>_final_4k.mp4]
set -euo pipefail

P="$1"
CHUNK="${2:-4000}"
CONC="${3:-$(${VCUT_PYTHON:-uv run --project pipeline python} -m vcut.hw remotion.concurrency)}"
MOTION="${4:-motion.json}"
NAME="${5:-${P}_final_4k.mp4}"
ROOT="$PWD"
OUT="$ROOT/projects/$P/out"
PARTS="$OUT/chunks"
PROPS="{\"project\":\"$P\",\"motionFile\":\"$MOTION\"}"
ENC=$(${VCUT_PYTHON:-uv run --project pipeline python} -m vcut.hw video.encoder)
HW_FLAGS=()
if [[ "$ENC" == "videotoolbox" ]]; then
  HW_FLAGS=(--hardware-acceleration=required --video-bitrate=60M)
else
  HW_FLAGS=(--crf=16)
fi

mkdir -p "$PARTS"
cd "$ROOT/remotion"

TOTAL=$(npx remotion compositions --props="$PROPS" 2>/dev/null | awk '$1=="Final"{print $4}')
[[ -z "$TOTAL" ]] && { echo "could not read Final's duration"; exit 1; }
echo "[$(date +%T)] $P: $TOTAL frames, chunks of $CHUNK, concurrency $CONC"

render_chunk() {
  npx remotion render Final "$PARTS/tmp.mov" --frames="$1-$2" --codec=h264 --audio-codec=pcm-16 \
    --scale="${REMOTION_SCALE:-2}" --jpeg-quality=100 --concurrency="$CONC" --timeout=120000 --gl="${REMOTION_GL:-angle}" \
    "${HW_FLAGS[@]}" ${REMOTION_EXTRA:-} --props="$PROPS"
}

: > "$PARTS/list.txt"
for ((a=0; a<TOTAL; a+=CHUNK)); do
  b=$(( a+CHUNK-1 < TOTAL-1 ? a+CHUNK-1 : TOTAL-1 ))
  f=$(printf "%s/c_%06d.mov" "$PARTS" "$a")
  echo "file '$f'" >> "$PARTS/list.txt"
  [[ -s "$f" ]] && { echo "[$(date +%T)] chunk $a-$b already done"; continue; }
  echo "[$(date +%T)] chunk $a-$b"
  if ! render_chunk "$a" "$b"; then
    echo "[$(date +%T)] chunk $a-$b failed, retrying once"
    pkill -f "remotion/node_modules/.remotion/chrome-headless-shell" || true
    render_chunk "$a" "$b"
  fi
  pkill -f "remotion/node_modules/.remotion/chrome-headless-shell" || true
  ffmpeg -v error -y -i "$PARTS/tmp.mov" -map 0 -c copy -video_track_timescale 16000 "$f" && rm -f "$PARTS/tmp.mov"
done

echo "[$(date +%T)] join"
ffmpeg -v error -y -f concat -safe 0 -i "$PARTS/list.txt" -c copy "$OUT/chunks_joined.mov"
cd "$ROOT"
${VCUT_PYTHON:-uv run --project pipeline python} -c "from pathlib import Path; from vcut.master import master; print(master(Path('$OUT/chunks_joined.mov'), Path('$OUT/$NAME')))"
echo "[$(date +%T)] done -> $OUT/$NAME"
