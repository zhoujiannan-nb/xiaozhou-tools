#!/bin/bash
# Launch the vision10fps sidecar adapted for the Qwen3.8-27B-FP8 vLLM server on gpu8 (:9010).
# The 27B model runs its native multimodal processor inside vLLM, so this sidecar has no ViT:
# it only gates keyframes (pixel-diff), attaches JPEGs and forwards them as OpenAI image_url parts.
set -e
NAME=${NAME:-qwen-27b-sidecar}
PORT=${PORT:-9012}
BASE=/data/models/deploy/qwen38-27b-vl
VLLM_URL=${VLLM_URL:-http://127.0.0.1:9010}
VLLM_MODEL=${VLLM_MODEL:-qwen3.8-27b}
MODEL_DIR=${MODEL_DIR:-/data/models/Qwen3.8-27B-FP8}
IMAGE=${IMAGE:-vllm-sm89:0.33.0}

docker rm -f "$NAME" >/dev/null 2>&1 || true
docker run -d --name "$NAME" --ipc=host --shm-size=2g \
  --network host --restart no \
  -e VLLM_URL="$VLLM_URL" \
  -e VLLM_MODEL="$VLLM_MODEL" \
  -e MODEL_DIR="$MODEL_DIR" \
  -e PYTHONUNBUFFERED=1 \
  -v /data/models:/data/models:ro \
  -v "$BASE/vision10fps":/app/vision10fps:ro \
  --entrypoint python3 "$IMAGE" \
  -m uvicorn vision10fps.app:app --app-dir /app --host 0.0.0.0 --port "$PORT" --workers 1
echo "sidecar started: $NAME port=$PORT vllm=$VLLM_URL model=$VLLM_MODEL"
