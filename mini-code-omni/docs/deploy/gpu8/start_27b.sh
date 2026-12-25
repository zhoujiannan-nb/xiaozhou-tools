#!/bin/bash
# Deploy a multimodal model from /data/models alongside the existing strata server (port 9007).
# Qwen3.8-27B-FP8 = Qwen3_5ForConditionalGeneration (vision tower 27L + 64L dense LLM, FP8, ~29GB)
# Sharded TP=8 across the 8 RTX 4090s with a small gpu-memory-utilization budget so it fits in
# the free VRAM left by the strata server.
set -e
NAME=${NAME:-qwen38-27b-vl}
PORT=${PORT:-9010}
MODEL=${MODEL:-/data/models/Qwen3.8-27B-FP8}
SERVED=${SERVED:-qwen3.8-27b}
IMAGE=${IMAGE:-vllm-sm89:0.33.0}
MEM_UTIL=${MEM_UTIL:-0.165}
MAX_LEN=${MAX_LEN:-8192}
MAX_SEQS=${MAX_SEQS:-2}
MAX_BATCH=${MAX_BATCH:-2048}
TP=${TP:-8}

docker rm -f "$NAME" >/dev/null 2>&1 || true
docker run -d --name "$NAME" --gpus all --ipc=host --shm-size=16g \
  --network host --restart no \
  -e VLLM_WORKER_MULTIPROC_METHOD=spawn \
  -e PYTHONUNBUFFERED=1 \
  -v /data/models:/data/models \
  --entrypoint python3 "$IMAGE" \
  -m vllm.entrypoints.openai.api_server \
    --model "$MODEL" \
    --served-model-name "$SERVED" \
    --host 0.0.0.0 --port "$PORT" \
    --trust-remote-code \
    --tensor-parallel-size "$TP" \
    --gpu-memory-utilization "$MEM_UTIL" \
    --max-model-len "$MAX_LEN" \
    --max-num-seqs "$MAX_SEQS" \
    --max-num-batched-tokens "$MAX_BATCH" \
    --enforce-eager \
    --limit-mm-per-prompt '{"image": 4, "video": 0}' \
    --no-enable-log-requests \
    --disable-log-stats
echo "container $NAME started on port $PORT model=$MODEL"
