# QwenDive（千跃）实现原理 vs 我们的机器人链路 — 对比调研

> 调研日期：2026-12-27。对象：`https://github.com/SSS-Sunshine/QwenDive`（千跃，全双工语音+视觉+Windows UIA 桌面副驾驶，基于 Qwen4-35B-A3B-FP8）。
> 同名仓库 `GrandeVx/QwenDive` 是另一项目（GB10 上的 C++/CUDA 推理运行时，跑 Realtime-Venus-Omni，实验性、0/5 任务完成），不是本次对比对象。
> 源码依据：`docs/ARCHITECTURE.md`、`server/scripts/serve_qwen4_vlm.sh`、`server/gateway.py`、`server/voice_pipeline.py`、`client/qwendive_app.py`、`client/edge_audio.py`、`client/local_shortcuts.py`、`client/uia_inspector.py`。

## 1. 有没有改模型？——没有

- 权重：官方 `Qwen/Qwen4-35B-A3B-FP8`，未微调、未蒸馏、无自定义 kernel。
- 推理：原版 vLLM，启动参数只有：
  `--tensor-parallel-size 2 --enable-prefix-caching --kv-cache-dtype fp8 --attention-config.indexer_kv_dtype fp8 --limit-mm-per-prompt '{"image": 6, "video": 0}' --gpu-memory-utilization 0.90 --max-model-len 32768`
  （没有 MTP/投机解码、没有 PP、没有 EP、没有 CPU KV offload。）
- 模型侧只做「用法」层面的四件事：
  1. 每次请求 `chat_template_kwargs: {"enable_thinking": False}` + `reasoning_effort: "none"`（Qwen4 默认是 thinking high，关掉后不产 CoT）；
  2. `response_format: {"type": "json_schema", ...}`（XGrammar 结构化解码，100% 合法 JSON，无解析重试）；
  3. 静态 system prompt 常驻前缀缓存（`_SKYDIVE_SYSTEM_BASE` 是常量字符串）；
  4. `temperature: 0.1`、`max_tokens: 360`（fast）/`580`（plan）/`260`（讲解）。

## 2. 为什么快——模型本身 + 链路工程

### 2.1 模型本身（最大差异）

| | QwenDive | 我们（gpu8 :9007） |
|---|---|---|
| 模型 | `Qwen4-35B-A3B-FP8` | `Qwen3.8-Flash-Next-W4A16-AutoRound` |
| 规模 | 35B 总参 / **3B 激活**，40 层，hidden 2048 | 169 GB W4A16，hidden 2560 / 48 层 / 27 层 ViT |
| 架构 | 混合 Gated DeltaNet（线性注意力）+ Qwen Sparse Attention（预算 512 blocks / 2048 tokens），20B n-gram embedding，2B MTP，原生 1M 上下文 | Qwen4Exp MoE，TP4×PP2+EP，MTP spec=1，KV fp8 + CPU KV offload 64 GB |
| 部署 | 2×RTX 4090 TP=2，FP8 权重 + FP8 KV，prefix caching | 8 卡 TP4×PP2+EP，512px 图预算（`MM_SHORT=262144`） |
| 实测 | 纯文本 163.6 tok/s、TTFT 42.5 ms；1080p + XGrammar JSON 规划 162.5 tok/s、**热单步 550–1100 ms**、合法率 100% | **0.38–0.52 s/步**（run12 `last_latency_s=0.468`，prompt 1948 tok，multimodal 360 tok，completion 8 tok，invalid_outputs=0） |

**结论：单次模型调用我们并不慢（0.47 s vs 0.55–1.1 s），甚至更快。** 用户感知的「快很多」来自端到端交互链路，不是模型调用。

### 2.2 链路工程（真正的差距）

| 环节 | QwenDive | 我们（run12 实测） |
|---|---|---|
| 每步墙钟 | 热单步 550–1100 ms（模型）+ 动作 ~ms + 新鲜帧等待（step1 复用热画布 0 等待；step≥2 事件驱动，最多 1.1 s，首个变化帧即返回） | 探索 2.11 s/步（中位 1.7，p90 3.8）；任务 2.48 s/步（中位 1.9，p90 4.9） |
| 动作时长 | 鼠标/键盘 `SendInput` ~ms；一次可批量 1–4 个动作 | `hold W/A/D…` 物理动作 **平均 1.73 s（探索）/1.97 s（任务），中位 1.6 s，最大 5.5 s**，占每步 ~70% |
| 模型调用方式 | **流式**（`stream: True`），JSON 一解析完立即返回，不等完整生成 | 非流式 `_post`，等完整响应（8 token 影响小，长输出时是尾延迟） |
| 图像/传输 | 2 fps 1080p H.264 AUD 整帧，8–15 KB/s，PyAV 解码 10–18 ms，独立 WSS 通道无队头阻塞；每次只发 1 张当前图 + 文本历史 | 10 fps JPEG，run12 1599 帧 / 58.8 MB ≈ 36 KB/帧 ≈ 360 KB/s；每次 1 张当前图 + 最多 4 张低清历史帧（64 tok/帧） |
| 帧等待/握手 | step1 零等待复用热画布；step≥2 等动作结束时间戳后的新帧（≤1.1 s） | `fresh_timeout_s=2.0` + `post_settle_s=0.2` + context pull 握手（`robot_context_timeout_s=3.0`，run12 `last_context_wait_s=0.044`，已不是瓶颈）+ 7501→9022→Chrome CDP→8787 往返 |
| 语音/全双工 | 端侧 SenseVoice-Small int8 80–240 ms、Silero VAD 280 ms 静音切句/350 ms 部分字幕、CAM++ 声纹 ~50 ms、本地快捷键 <20 ms；打断（barge-in）、实时纠偏注入下一步、任务排队、L0–L3 选择性执行 | 暂无语音（后期接入） |
| 网关 | 0 GPU CPU 网关（FastAPI），ASR/VAD/声纹全在端侧 | 本地监督器 + 9022 engine + sidecar |

### 2.3 我们已经对齐的部分

- `enable_thinking: False`（sidecar `chat_text` 已带）；
- 结构化输出：我们用 `structured_outputs: {"regex": ACTION_GUIDED_REGEX}`（比 JSON schema 更紧，一行动作）；
- 静态 `ROBOT_SYSTEM` 前缀缓存、512px 图预算、MTP spec=1、KV fp8、`--prefix-match-unit 4`；
- 新鲜帧门控（`fresh_grace_s=0.0`、`post_settle_s=0.2`）、context pull 握手（run12 已降到 0.044 s）。

## 3. 可借鉴项（不改模型，按优先级）

- **P0 流式 + 早返回**：sidecar `vllm_client._post` 改 `stream: True`，正则/解析一匹配就返回，不等完整生成。
- **P0 历史帧精简**：机器人模式当前最多 4 张历史帧 × 64 tok；QwenDive 只发 1 张当前图 + 文本历史（`HIST` 最近 5 步）。可降到 1 张当前图 + 1 张动作前锚点。
- **P1 传输改 H.264/AUD**：10 fps JPEG（~360 KB/s）→ 2 fps H.264 AUD（8–15 KB/s），真机 Wi-Fi 必需；解码 10–18 ms。
- **P1 动作分块/批量**：QwenDive 一次返回 1–4 个动作批量执行；我们每步一个 `hold` 动作，动作时长占 70%，可考虑把「转向+前进」合并成一步或动作块。
- **P2 语音全双工（后期）**：端侧 SenseVoice int8 + Silero VAD + CAM++ 声纹 + 本地快捷键；打断/实时纠偏/任务排队；网关 0 GPU。
- **模型选项（需决策）**：`Qwen4-35B-A3B-FP8`（3B 激活，2×4090 可跑）可作快速档，但需在机器人任务上评估质量；当前 169 GB 模型单步 0.47 s 已不是瓶颈，换模型收益主要在 TTFT/并发，不在单步墙钟。

## 4. 一句话结论

QwenDive 没有改模型；它快在「3B 激活的小模型 + 关思考 + 结构化解码 + 前缀缓存 + 流式早返回 + 事件驱动新鲜帧 + 端侧语音/本地快捷键 + 毫秒级动作」。我们的模型调用已经同级（0.47 s），端到端慢主要来自物理动作时长（~1.7–2.0 s/步，占 70%）、非流式、10 fps JPEG 传输与尚无语音全双工。
