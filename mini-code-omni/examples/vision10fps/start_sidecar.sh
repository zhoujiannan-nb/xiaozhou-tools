#!/bin/bash
# Launch the vision10fps sidecar.
#
# 2026-12-28: no separate vision tower and no docker/gpu8 needed any more.
# The sidecar only resizes keyframes (Pillow) and calls an OpenAI-compatible
# server with native `image_url` parts.  Deployed on mll3 next to Strata:
#
#   VLLM_URL=http://127.0.0.1:8080 VLLM_MODEL=qwen4-35b-a3b \
#   VLLM_API_KEY=sk-mll3-qwen4-20261228 PORT=9011 HOST=127.0.0.1 \
#   bash start_sidecar.sh
#
# Works from the repo (examples/vision10fps/start_sidecar.sh) and from the
# mll3 layout (/root/omni-sidecar/start_sidecar.sh + vision10fps/*.py).
# Env: PORT=9011 HOST=127.0.0.1 VLLM_URL=http://127.0.0.1:8080
#      VLLM_MODEL=qwen4-35b-a3b VLLM_API_KEY=... PYTHON=python3
#      OMNI_THINKING=off OMNI_JPEG_QUALITY=80 OMNI_MAX_SIDE=0
set -e
HERE=$(cd "$(dirname "$0")" && pwd)
if [ -f "$HERE/__init__.py" ] && [ -f "$HERE/app.py" ]; then
  PKG_DIR="$HERE"                       # started from inside the package
else
  PKG_DIR="$HERE/vision10fps"           # wrapper next to the package dir
fi
if [ ! -f "$PKG_DIR/app.py" ]; then
  echo "cannot find app.py under $PKG_DIR" >&2
  exit 1
fi
APP_DIR=$(dirname "$PKG_DIR")
APP_MODULE=$(basename "$PKG_DIR").app:app

PORT=${PORT:-9011}
HOST=${HOST:-127.0.0.1}
PY=${PYTHON:-python3}
export VLLM_URL=${VLLM_URL:-http://127.0.0.1:8080}
export VLLM_MODEL=${VLLM_MODEL:-qwen4-35b-a3b}
export VLLM_API_KEY=${VLLM_API_KEY:-sk-mll3-qwen4-20261228}
export OMNI_THINKING=${OMNI_THINKING:-off}
export PYTHONUNBUFFERED=1
cd "$APP_DIR"
echo "[sidecar] $(date '+%F %T') $APP_MODULE host=$HOST port=$PORT vllm=$VLLM_URL model=$VLLM_MODEL thinking=$OMNI_THINKING"
exec "$PY" -m uvicorn "$APP_MODULE" --host "$HOST" --port "$PORT" --workers 1 --log-level "${LOG_LEVEL:-info}"
