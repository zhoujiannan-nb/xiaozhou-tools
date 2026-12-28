"""OpenAI-compatible client for the mll3 Strata server (Qwen4-35B-A3B).

Frames are sent as native ``image_url`` content parts (base64 JPEG data URLs).
The old gpu8 deployment shipped pre-computed ``image_embeds`` from a separate
vision tower; that path is gone.

Environment configuration (read at import; restart the sidecar to change):

    VLLM_URL       default http://127.0.0.1:8080 (``.../v1`` also accepted)
    VLLM_MODEL     default qwen4-35b-a3b
    VLLM_API_KEY   default sk-mll3-qwen4-20261228 (falls back to OPENAI_API_KEY)
    OMNI_THINKING  off (default) | chat_template | reasoning | none
                   off = send both ``reasoning_effort="none"`` and
                   ``chat_template_kwargs.enable_thinking=false``.
    OMNI_EXTRA_BODY_JSON  optional JSON object merged into every request body

``response_format`` (json_schema/json_object) is supported by Strata as a
server-side validation + retry, not constrained decoding; a sample that fails
validation comes back as HTTP 502 ``structured_output_failed``.  The action
prompt already demands bare JSON, so a failed structured request is retried once
without ``response_format`` and the caller's tolerant parser takes over.
"""
from __future__ import annotations

import base64
import json
import os
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any

VLLM_URL = os.environ.get("VLLM_URL", "http://127.0.0.1:8080")
VLLM_MODEL = os.environ.get("VLLM_MODEL", "qwen4-35b-a3b")
VLLM_API_KEY = (
    os.environ.get("VLLM_API_KEY")
    or os.environ.get("OPENAI_API_KEY")
    or "sk-mll3-qwen4-20261228"
)
THINKING_MODE = (os.environ.get("OMNI_THINKING", "off") or "off").strip().lower()

try:  # optional per-deployment request tweaks (e.g. top_k)
    _EXTRA_BODY: dict[str, Any] = json.loads(os.environ.get("OMNI_EXTRA_BODY_JSON") or "{}")
    if not isinstance(_EXTRA_BODY, dict):
        _EXTRA_BODY = {}
except Exception:
    _EXTRA_BODY = {}


class ModelError(RuntimeError):
    """HTTP/transport error from the OpenAI-compatible endpoint."""

    def __init__(self, status: int, detail: str, code: str = "", type_: str = ""):
        super().__init__("vLLM HTTP %s: %s" % (status, detail))
        self.status = int(status)
        self.detail = detail
        self.code = code
        self.type = type_

    @property
    def retryable(self) -> bool:
        text = "%s %s %s" % (self.code, self.type, self.detail)
        if self.status in (0, 408, 409, 429, 500, 502, 503, 504):
            return True
        return "structured_output_failed" in text or "response_format" in text


@dataclass
class FrameSpec:
    """One keyframe as a JPEG image part (old code stored ``emb``/``grid``)."""

    ts: float
    jpeg: bytes
    width: int = 0
    height: int = 0
    tokens: int = 0
    label: str = ""
    mime: str = "image/jpeg"

    def data_url(self) -> str:
        return "data:%s;base64,%s" % (
            self.mime, base64.b64encode(self.jpeg).decode("ascii"))


@dataclass
class AskResult:
    answer: str
    latency_s: float
    prompt_tokens: int = 0
    multimodal_tokens: int = 0
    cached_tokens: int = 0
    completion_tokens: int = 0
    usage: dict[str, Any] = field(default_factory=dict)
    frames: list[dict[str, Any]] = field(default_factory=list)
    raw: dict[str, Any] = field(default_factory=dict)


def api_base() -> str:
    base = VLLM_URL.rstrip("/")
    return base if base.endswith("/v1") else base + "/v1"


def thinking_fields() -> dict[str, Any]:
    mode = THINKING_MODE
    out: dict[str, Any] = {}
    if mode in ("off", "both", "false", "0"):
        out["chat_template_kwargs"] = {"enable_thinking": False}
        out["reasoning_effort"] = "none"
    elif mode in ("chat_template", "template"):
        out["chat_template_kwargs"] = {"enable_thinking": False}
    elif mode in ("reasoning", "effort"):
        out["reasoning_effort"] = "none"
    elif mode in ("on", "true", "1"):
        out["chat_template_kwargs"] = {"enable_thinking": True}
    # "none"/"raw": send neither
    return out


def _post(path: str, body: dict[str, Any], timeout: float = 300.0) -> dict[str, Any]:
    url = api_base() + path
    headers = {"Content-Type": "application/json"}
    if VLLM_API_KEY:
        headers["Authorization"] = "Bearer " + VLLM_API_KEY
    req = urllib.request.Request(
        url, data=json.dumps(body).encode("utf-8"), headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read()
    except urllib.error.HTTPError as e:
        raw = e.read()
        detail = raw.decode("utf-8", "replace")[:2000]
        code = type_ = ""
        try:
            obj = json.loads(detail)
            err = obj.get("error") if isinstance(obj, dict) else None
            if isinstance(err, dict):
                code = str(err.get("code") or "")
                type_ = str(err.get("type") or "")
                msg = err.get("message")
                if msg:
                    detail = str(msg)[:1500]
            elif isinstance(err, str):
                detail = err[:1500]
        except Exception:
            pass
        raise ModelError(e.code, detail, code, type_) from None
    except urllib.error.URLError as e:
        raise ModelError(0, "URLError: %s" % (e.reason,)) from None
    try:
        return json.loads(raw)
    except Exception as e:
        raise ModelError(
            0, "invalid JSON from server: %s; body=%s"
               % (e, raw[:400].decode("utf-8", "replace"))) from None


def chat_text(
    messages: list[dict[str, Any]],
    max_tokens: int = 128,
    temperature: float = 0.0,
    tools: list[dict[str, Any]] | None = None,
    response_format: dict[str, Any] | None = None,
    timeout: float = 300.0,
    extra_body: dict[str, Any] | None = None,
) -> dict[str, Any]:
    body: dict[str, Any] = {
        "model": VLLM_MODEL,
        "messages": messages,
        "max_tokens": int(max_tokens),
        "temperature": float(temperature),
    }
    body.update(thinking_fields())
    if tools:
        body["tools"] = tools
    if response_format:
        # Strata validates the sample against the schema server-side and
        # answers 502 structured_output_failed when the sample is invalid.
        body["response_format"] = response_format
    if _EXTRA_BODY:
        body.update(_EXTRA_BODY)
    if extra_body:
        body.update(extra_body)
    return _post("/chat/completions", body, timeout=timeout)


def _content_text(msg: dict[str, Any]) -> str:
    content = msg.get("content")
    if isinstance(content, list):
        parts: list[str] = []
        for p in content:
            if isinstance(p, dict):
                t = p.get("text")
                if t:
                    parts.append(str(t))
            elif isinstance(p, str):
                parts.append(p)
        content = "".join(parts)
    text = str(content or "").strip()
    if not text:
        # Only as a last resort (thinking was misconfigured): some servers put
        # the model output into reasoning_content.
        rc = msg.get("reasoning_content")
        if isinstance(rc, str) and rc.strip():
            text = rc.strip()
    return text


def _multimodal_tokens(usage: dict[str, Any]) -> int:
    details = usage.get("prompt_tokens_details") or {}
    mm = details.get("multimodal_tokens") or details.get("image_tokens") or 0
    if isinstance(mm, dict):
        return sum(int(v) for v in mm.values() if isinstance(v, (int, float)))
    if isinstance(mm, (int, float)):
        return int(mm)
    return 0


def ask_with_frames(
    question: str,
    frames: list[FrameSpec],
    system_prompt: str | None = None,
    max_tokens: int = 96,
    temperature: float = 0.0,
    response_format: dict[str, Any] | None = None,
    timeout: float = 300.0,
) -> AskResult:
    if system_prompt is None:
        system_prompt = (
            "你是实时视频理解助手。用户会给出直播视频按时间顺序抽取的若干关键帧"
            "（每帧前标注该帧时间戳与变化分数），以及一个关于视频内容的问题。"
            "请只根据这些关键帧作答；若关键帧信息不足以回答，请直接说明。"
        )
    content: list[dict[str, Any]] = [
        {"type": "text", "text": "以下是从实时屏幕/视频流抽取的关键帧（按时间顺序，最后一张是当前画面）："}
    ]
    for f in frames:
        label = f.label or ("t=%.2fs" % f.ts)
        content.append({"type": "text", "text": "[%s]" % label})
        content.append({"type": "image_url", "image_url": {"url": f.data_url()}})
    content.append({"type": "text", "text": "问题/指令：\n" + question})
    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": content},
    ]
    t0 = time.perf_counter()
    format_fallback = False
    attempts = 0
    raw: dict[str, Any]
    try:
        attempts += 1
        raw = chat_text(messages, max_tokens=max_tokens, temperature=temperature,
                        response_format=response_format, timeout=timeout)
    except ModelError as e:
        if not (response_format and e.retryable):
            raise
        # Structured output failed or is unsupported.  The prompts already ask
        # for a bare JSON object; retry once unconstrained and let the tolerant
        # parsers in session.py recover the object.
        format_fallback = True
        attempts += 1
        raw = chat_text(messages, max_tokens=max_tokens, temperature=temperature,
                        response_format=None, timeout=timeout)
    latency = time.perf_counter() - t0
    choice = (raw.get("choices") or [{}])[0]
    msg = choice.get("message") or {}
    answer = _content_text(msg)
    usage = raw.get("usage") or {}
    details = usage.get("prompt_tokens_details") or {}
    cached = details.get("cached_tokens")
    if cached is None:
        cached = usage.get("prompt_cache_hit_tokens") or 0
    if isinstance(raw, dict):
        raw["_omni_meta"] = {
            "format_fallback": format_fallback,
            "attempts": attempts,
            "finish_reason": choice.get("finish_reason"),
        }
    return AskResult(
        answer=answer,
        latency_s=latency,
        prompt_tokens=int(usage.get("prompt_tokens") or 0),
        multimodal_tokens=_multimodal_tokens(usage),
        cached_tokens=int(cached or 0),
        completion_tokens=int(usage.get("completion_tokens") or 0),
        usage=usage,
        frames=[{"ts": f.ts, "width": f.width, "height": f.height,
                 "tokens": f.tokens, "label": f.label} for f in frames],
        raw=raw,
    )
