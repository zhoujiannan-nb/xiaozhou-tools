#!/bin/bash
# Launch the vision10fps sidecar on gpu8 (:9012).
# Default backend (since 2026-12-26, R7): the bigger Qwen3.8-Flash-Next-W4A16 vLLM
# on :9007 (qwen3.8-flash-next).  The model runs its native multimodal processor
# inside vLLM, so this sidecar has no ViT: it only gates keyframes (pixel-diff),
# attaches JPEGs and forwards them as OpenAI image_url parts.
# Override VLLM_URL/VLLM_MODEL to go back to the 27B (:9010 / qwen3.8-27b).
set -e
NAME=${NAME:-qwen-27b-sidecar}
PORT=${PORT:-9012}
BASE=/data/models/deploy/qwen38-27b-vl
VLLM_URL=${VLLM_URL:-http://127.0.0.1:9007}
VLLM_MODEL=${VLLM_MODEL:-qwen3.8-flash-next}
MODEL_DIR=${MODEL_DIR:-/data/models/Qwen3.8-Flash-Next-W4A16-AutoRound}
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
