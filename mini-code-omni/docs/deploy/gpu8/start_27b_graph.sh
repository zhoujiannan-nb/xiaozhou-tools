#!/bin/bash
# Qwen3.8-27B-FP8 fast config: CUDA graphs + MTP speculative decoding, tight image budget.
set -e
NAME=${NAME:-qwen38-27b-vl}
PORT=${PORT:-9010}
MEM_UTIL=${MEM_UTIL:-0.13}
OFFLOAD_GB=${OFFLOAD_GB:-1.2}
MAXPIX=${MAXPIX:-87808}
MINPIX=${MINPIX:-3136}
IMAGE=${IMAGE:-vllm-sm89:0.33.0-uva7}
MTP=${MTP:-true}
SPEC_TOKENS=${SPEC_TOKENS:-2}
EAGER=${EAGER:-false}
CACHE_DIR=${CACHE_DIR:-/data/models/deploy/qwen38-27b-vl/vllm_cache}
mkdir -p "$CACHE_DIR"
docker rm -f "$NAME" >/dev/null 2>&1 || true
ARGS=( -m vllm.entrypoints.openai.api_server
  --model /data/models/Qwen3.8-27B-FP8 --served-model-name qwen3.8-27b
  --host 0.0.0.0 --port "$PORT" --trust-remote-code
  --tensor-parallel-size 8
  --gpu-memory-utilization "$MEM_UTIL"
  --cpu-offload-gb "$OFFLOAD_GB" --offload-backend auto
  --max-model-len 4096 --max-num-seqs 1 --max-num-batched-tokens 256
  --limit-mm-per-prompt '{"image": 8, "video": 0}'
  --mm-processor-kwargs "{\"max_pixels\": $MAXPIX, \"min_pixels\": $MINPIX}"
  --no-enable-log-requests --disable-log-stats )
if [ "$EAGER" = "true" ]; then
  ARGS+=( --enforce-eager )
fi
if [ "$MTP" = "true" ]; then
  ARGS+=( --speculative-config "{\"method\":\"mtp\",\"num_speculative_tokens\":$SPEC_TOKENS}" )
fi
docker run -d --name "$NAME" --gpus all --ipc=host --shm-size=16g \
  --network host --restart no \
  -e VLLM_WORKER_MULTIPROC_METHOD=spawn -e PYTHONUNBUFFERED=1 \
  -e PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True \
  -v /data/models:/data/models \
  -v "$CACHE_DIR":/root/.cache/vllm \
  --entrypoint python3 "$IMAGE" "${ARGS[@]}" >/dev/null
echo "started $NAME util=$MEM_UTIL offload=$OFFLOAD_GB maxpix=$MAXPIX mtp=$MTP spec=$SPEC_TOKENS eager=$EAGER"
