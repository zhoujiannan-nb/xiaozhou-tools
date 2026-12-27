"""Thin client for the vLLM OpenAI-compatible server using pre-computed
``image_embeds`` (requires the server started with ``--enable-mm-embeds``).
"""
from __future__ import annotations

import base64
import io
import json
import os
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Callable

import torch

VLLM_URL = os.environ.get("VLLM_URL", "http://127.0.0.1:9007")
VLLM_MODEL = os.environ.get("VLLM_MODEL", "qwen3.8-flash-next")


def tensor_to_b64(t: torch.Tensor) -> str:
    buf = io.BytesIO()
    torch.save(t.detach().to("cpu"), buf)
    return base64.b64encode(buf.getvalue()).decode()


@dataclass
class FrameSpec:
    ts: float
    emb: torch.Tensor
    grid: list[int]
    label: str = ""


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


def _post(path: str, body: dict[str, Any], timeout: float = 300.0) -> dict[str, Any]:
    url = VLLM_URL.rstrip("/") + path
    req = urllib.request.Request(
        url,
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "replace")[:1500]
        raise RuntimeError(f"vLLM HTTP {e.code}: {detail}") from None


def _post_stream(
    path: str,
    body: dict[str, Any],
    timeout: float = 300.0,
    early_stop: Callable[[str], bool] | None = None,
) -> dict[str, Any]:
    """POST with ``stream: True`` and return an OpenAI-shaped response dict.

    The response is read as SSE; ``delta.content`` is accumulated and
    ``early_stop(text)`` is checked after every chunk.  When it returns True
    the connection is closed immediately and the partial text is returned as
    the answer (the caller already has a complete action and does not need
    the tail).  ``continuous_usage_stats`` puts token usage in every chunk so
    the early-returned result still carries prompt/completion token counts.
    """
    url = VLLM_URL.rstrip("/") + path
    req = urllib.request.Request(
        url,
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    content = ""
    usage: dict[str, Any] = {}
    finish_reason: str | None = None
    stopped_early = False
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            for raw in r:
                line = raw.decode("utf-8", "replace").strip()
                if not line.startswith("data:"):
                    continue
                data = line[5:].strip()
                if data == "[DONE]":
                    break
                try:
                    ch = json.loads(data)
                except Exception:
                    continue
                if ch.get("usage"):
                    usage = ch["usage"]
                choices = ch.get("choices") or []
                if not choices:
                    continue
                c0 = choices[0]
                delta = c0.get("delta") or {}
                piece = delta.get("content") or ""
                if piece:
                    content += piece
                if c0.get("finish_reason"):
                    finish_reason = c0.get("finish_reason")
                if early_stop is not None and content and early_stop(content):
                    stopped_early = True
                    break
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "replace")[:1500]
        raise RuntimeError(f"vLLM HTTP {e.code}: {detail}") from None
    return {
        "choices": [{
            "index": 0,
            "message": {"role": "assistant", "content": content},
            "finish_reason": finish_reason or ("early" if stopped_early else "stop"),
        }],
        "usage": usage,
        "_streamed": True,
        "_stopped_early": stopped_early,
    }


def chat_text(
    messages: list[dict[str, Any]],
    max_tokens: int = 128,
    temperature: float = 0.0,
    tools: list[dict[str, Any]] | None = None,
    response_format: dict[str, Any] | None = None,
    guided_regex: str | None = None,
    timeout: float = 300.0,
    stream: bool = False,
    early_stop: Callable[[str], bool] | None = None,
) -> dict[str, Any]:
    body: dict[str, Any] = {
        "model": VLLM_MODEL,
        "messages": messages,
        "max_tokens": max_tokens,
        "temperature": temperature,
        "chat_template_kwargs": {"enable_thinking": False},
    }
    if tools:
        body["tools"] = tools
    if response_format:
        # vLLM 0.33 supports OpenAI-style response_format with json_schema.
        # This constrains the action object to valid JSON instead of relying
        # solely on the system prompt.
        body["response_format"] = response_format
    if guided_regex:
        # vLLM 0.33 removed the old guided_regex field; structured_outputs
        # constrains the compact one-line action grammar instead.
        body["structured_outputs"] = {"regex": guided_regex}
    if stream:
        body["stream"] = True
        body["stream_options"] = {"include_usage": True,
                                  "continuous_usage_stats": True}
        return _post_stream("/v1/chat/completions", body, timeout=timeout,
                            early_stop=early_stop)
    return _post("/v1/chat/completions", body, timeout=timeout)


def ask_with_frames(
    question: str,
    frames: list[FrameSpec],
    system_prompt: str | None = None,
    max_tokens: int = 96,
    temperature: float = 0.0,
    response_format: dict[str, Any] | None = None,
    guided_regex: str | None = None,
    timeout: float = 300.0,
    stream: bool = False,
    early_stop: Callable[[str], bool] | None = None,
) -> AskResult:
    if system_prompt is None:
        system_prompt = (
            "你是实时视频理解助手。用户会给出直播视频按时间顺序抽取的若干关键帧"
            "（每帧前标注该帧时间戳与变化分数），以及一个关于视频内容的问题。"
            "请只根据这些关键帧作答；若关键帧信息不足以回答，请直接说明。"
        )
    content: list[dict[str, Any]] = [
        {"type": "text", "text": "以下是从实时视频流抽取的关键帧（按时间顺序）："}
    ]
    for f in frames:
        label = f.label or f"t={f.ts:.2f}s"
        content.append({"type": "text", "text": f"[{label}]"})
        if hasattr(f.emb, "jpeg"):
            # Qwen3.8-27B-FP8 served natively: send the JPEG as an OpenAI image_url part
            b64 = base64.b64encode(f.emb.jpeg).decode()
            content.append(
                {
                    "type": "image_url",
                    "image_url": {"url": "data:image/jpeg;base64," + b64},
                }
            )
        else:
            content.append(
                {
                    "type": "image_embeds",
                    "image_embeds": {
                        "image_embeds": tensor_to_b64(f.emb),
                        "image_grid_thw": [int(x) for x in f.grid],
                    },
                }
            )
    content.append({"type": "text", "text": f"问题：{question}"})
    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": content},
    ]
    t0 = time.perf_counter()
    raw = chat_text(messages, max_tokens=max_tokens, temperature=temperature,
                    response_format=response_format, guided_regex=guided_regex,
                    timeout=timeout, stream=stream, early_stop=early_stop)
    latency = time.perf_counter() - t0
    choice = (raw.get("choices") or [{}])[0]
    msg = choice.get("message") or {}
    answer = (msg.get("content") or "").strip()
    usage = raw.get("usage") or {}
    details = usage.get("prompt_tokens_details") or {}
    mm = details.get("multimodal_tokens") or {}
    mm_tokens = sum(int(v) for v in mm.values()) if isinstance(mm, dict) else 0
    return AskResult(
        answer=answer,
        latency_s=latency,
        prompt_tokens=int(usage.get("prompt_tokens") or 0),
        multimodal_tokens=mm_tokens,
        cached_tokens=int(details.get("cached_tokens") or 0),
        completion_tokens=int(usage.get("completion_tokens") or 0),
        usage=usage,
        frames=[{"ts": f.ts, "grid": f.grid, "label": f.label} for f in frames],
        raw=raw,
    )
