"""Keyframe image preprocessor for the sidecar (no separate vision tower).

The former gpu8 deployment loaded the model's ViT (Qwen4ExpVisionModel) inside
this process and shipped pre-computed ``image_embeds`` to a vLLM server started
with ``--enable-mm-embeds``.  The mll3 deployment talks to a Qwen4-35B-A3B
Strata server that accepts native OpenAI ``image_url`` content parts, so there
is no visual tower to load or warm up here: all we do is resize/re-encode each
keyframe JPEG to a pixel budget and estimate its visual-token cost.

Pixel budget mapping (keeps the old ``frame_tokens`` option meaningful):

    max_side = sqrt(frame_tokens * 1024)

e.g. 448 tokens -> ~677 px (current frame), 64 tokens -> 256 px (history).
That is the same pixel area the old Qwen4 processor target represented.  The
actual token count is decided by the server's image processor; the estimate
(``(max_side / 32)^2``) is only used for context-budget telemetry.

Environment overrides:
    OMNI_MAX_SIDE     0 = derive max_side from frame_tokens (default)
    OMNI_JPEG_QUALITY JPEG quality for the prepared current-frame image (80)
"""
from __future__ import annotations

import io
import math
import os
import time
from dataclasses import dataclass
from typing import Any

from PIL import Image

# Hard override for every prepared frame (0 = derive from frame_tokens).
MAX_SIDE_OVERRIDE = int(os.environ.get("OMNI_MAX_SIDE", "0") or "0")
JPEG_QUALITY = int(os.environ.get("OMNI_JPEG_QUALITY", "80") or "80")
# Qwen vision: patch 16 x spatial merge 2 -> 32 px per visual token along a side.
PATCH_MERGE = 32
MIN_SIDE = 224
MAX_SIDE_LIMIT = 1280


@dataclass
class PreparedFrame:
    """One keyframe ready for an OpenAI ``image_url`` content part."""

    jpeg: bytes
    width: int
    height: int
    tokens: int
    ms: float = 0.0


def max_side_for_tokens(frame_tokens: int | None) -> int:
    if MAX_SIDE_OVERRIDE > 0:
        return MAX_SIDE_OVERRIDE
    t = int(frame_tokens or 448)
    t = max(16, min(2048, t))
    side = int(round(math.sqrt(t * 1024.0)))
    return max(MIN_SIDE, min(MAX_SIDE_LIMIT, side))


def estimate_tokens(width: int, height: int) -> int:
    """Approximate Qwen4 visual tokens after the server's 32-px merge."""
    n = max(1, int(math.ceil(max(width, height) / float(PATCH_MERGE))))
    return max(1, n * n)


class JpegFrameEncoder:
    """Resize + JPEG-encode a PIL image to the pixel budget of ``frame_tokens``.

    Thread-safe enough for the sidecar: Pillow operations on independent images
    hold no shared mutable state (only a call counter).
    """

    def __init__(self) -> None:
        self.quality = int(JPEG_QUALITY)
        self.calls = 0
        self.last_ms = 0.0

    def prepare(self, image: Image.Image, frame_tokens: int | None = None) -> PreparedFrame:
        t0 = time.perf_counter()
        img = image.convert("RGB")
        max_side = max_side_for_tokens(frame_tokens)
        w, h = img.size
        scale = min(1.0, max_side / float(max(w, h) or 1))
        if scale < 1.0:
            nw = max(1, int(round(w * scale)))
            nh = max(1, int(round(h * scale)))
            img = img.resize((nw, nh), Image.LANCZOS)
        else:
            nw, nh = w, h
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=self.quality)
        ms = (time.perf_counter() - t0) * 1000.0
        self.calls += 1
        self.last_ms = ms
        return PreparedFrame(
            jpeg=buf.getvalue(),
            width=int(nw),
            height=int(nh),
            tokens=estimate_tokens(nw, nh),
            ms=ms,
        )

    # Backwards-compatible method names used by runtime.py / session.py.
    def encode(self, image: Image.Image, frame_tokens: int | None = None) -> PreparedFrame:
        return self.prepare(image, frame_tokens)

    def encode_pil_bytes(self, data: bytes, frame_tokens: int | None = None) -> PreparedFrame:
        img = Image.open(io.BytesIO(data))
        img.load()
        return self.prepare(img, frame_tokens)


# ``VisionEncoder`` was the old tower loader's name.  app.py and
# SessionManager still use it as the generic keyframe-preparer interface.
VisionEncoder = JpegFrameEncoder


def describe() -> dict[str, Any]:
    """Small diagnostic dict for /health."""
    return {
        "mode": "native_image_url",
        "max_side_override": MAX_SIDE_OVERRIDE,
        "jpeg_quality": JPEG_QUALITY,
        "current_max_side": max_side_for_tokens(448),
        "history_max_side": max_side_for_tokens(64),
    }
