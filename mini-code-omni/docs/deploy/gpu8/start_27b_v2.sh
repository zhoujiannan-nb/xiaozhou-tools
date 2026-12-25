#!/bin/bash
# Qwen3.8-27B-FP8 (Qwen3_5ForConditionalGeneration, vision+text, FP8 ~29GB) on gpu8
# alongside the strata server (9007, all 8 GPUs). TP=8 with a small VRAM budget and
# CPU offloading of part of the weights so it fits in the free VRAM.
set -e
NAME=${NAME:-qwen38-27b-vl}
PORT=${PORT:-9010}
MODEL=${MODEL:-/data/models/Qwen3.8-27B-FP8}
SERVED=${SERVED:-qwen3.8-27b}
IMAGE=${IMAGE:-vllm-sm89:0.33.0}
MEM_UTIL=${MEM_UTIL:-0.15}
OFFLOAD_GB=${OFFLOAD_GB:-1.6}
OFFLOAD_BACKEND=${OFFLOAD_BACKEND:-auto}
OFFLOAD_PARAMS=${OFFLOAD_PARAMS:-}
MAX_LEN=${MAX_LEN:-8192}
MAX_SEQS=${MAX_SEQS:-2}
MAX_BATCH=${MAX_BATCH:-2048}
TP=${TP:-8}

ARGS=(
  --model "$MODEL"
  --served-model-name "$SERVED"
  --host 0.0.0.0 --port "$PORT"
  --trust-remote-code
  --tensor-parallel-size "$TP"
  --gpu-memory-utilization "$MEM_UTIL"
  --cpu-offload-gb "$OFFLOAD_GB"
  --offload-backend "$OFFLOAD_BACKEND"
  --max-model-len "$MAX_LEN"
  --max-num-seqs "$MAX_SEQS"
  --max-num-batched-tokens "$MAX_BATCH"
  --enforce-eager
  --limit-mm-per-prompt '{"image": 8, "video": 0}'
  --mm-processor-kwargs "{\"max_pixels\": 200704, \"min_pixels\": 50176}"
  ${OFFLOAD_PARAMS:+--cpu-offload-params "$OFFLOAD_PARAMS"}
  --no-enable-log-requests
  --disable-log-stats
)

docker rm -f "$NAME" >/dev/null 2>&1 || true
docker run -d --name "$NAME" --gpus all --ipc=host --shm-size=16g \
  --network host --restart no \
  -e VLLM_WORKER_MULTIPROC_METHOD=spawn \
  -e PYTHONUNBUFFERED=1 \
  -e PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True \
  -v /data/models:/data/models \
  --entrypoint python3 "$IMAGE" \
  -m vllm.entrypoints.openai.api_server "${ARGS[@]}"
echo "container $NAME started on port $PORT model=$MODEL mem_util=$MEM_UTIL offload_gb=$OFFLOAD_GB backend=$OFFLOAD_BACKEND params=$OFFLOAD_PARAMS"
