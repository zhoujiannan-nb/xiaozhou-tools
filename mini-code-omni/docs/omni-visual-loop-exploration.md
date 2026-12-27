# 视觉闭环探索（R12）：取最新动作帧 → 输出短指令

> 任务：把 v6 自主模式里「**取最新动作帧 → 拼 prompt → 模型输出一行动作 → 执行 → 下一帧**」这条环
> 拆开量化，调研模型层/架构层的改进方向，并在 gpu8 上做可复现对照实验。
> 结论先行：
>
> 1. **模型不是瓶颈**。run14（132 步 / 259.4 s）里模型推理只占 **~23%**（0.38–0.52 s/步），
>    `hold` 动作自身时长占 **50.4%**（130.7 s），其余 **27%**（0.975 s/步）是帧抓取/传输/关键帧门控/
>    context 握手/动作往返。
> 2. **模型侧最划算的一刀是 prompt 压缩**：`ROBOT_SYSTEM`（~960 tok）→ 短 system（~106 tok）
>    + 简报去掉 ASCII 平面图（~1000 → ~700 字），实测单步模型时延 **0.490 → 0.319 s（-35%）**，
>    动作照抄准确率 **0.75 → 0.85**（63 样本交错 A/B，见 §3.3）。
> 3. **流水线侧最划算的是 context 握手**：sidecar 每步 `context_request` 拉取简报（实测 0.13–0.15 s/步，
>    explore 阶段监督器还要 70–380 ms 算 frontier A*）→ 改成动作完成后**主动推送**，实测省 **0.11–0.13 s/步**。
> 4. **架构侧最大杠杆是「少调模型」**：简报里已经有整条 A* 路线（5 段），现在每段都要一次模型调用 + 一次
>    新帧等待。动作分块（一次输出 2–3 段）或监督器直执 + 模型只在「认地点/夹取确认」时介入，
>    可把 132 步压到 45–70 步，全流程 **260 s → 160–190 s**。
> 5. **视觉能力是短板**：强制问答 5 个手验样本 3–4/5；run14 真实 28 次 `note` 只有 8 次被监督器接受，
>    模型答案严重先验偏置（28 次里 11 次答「厨房」）。**不要**把闭环的关键判断押在 VLM 的细粒度视觉上。
> 6. **明确不划算**：提高分辨率（+0.4 s/步）、历史帧（+0.08 s/帧，收益边际）、调 `max_tokens`（无影响）、
>    streaming（TTFT≈总时延，解码只占 30–40 ms）、前缀缓存（多模态下换图/换简报就 `cached_tokens=0`）。

---

## 1. 现状：这条环是怎么跑的

### 1.1 链路与角色

```
8787 仿真页 (robot_home_sim.html, __SIM__)
  │  CDP page.screenshot(jpeg q90, 1280x800)  ← browser_live.py: BrowserStream._send_loop
  ▼
9022 computer-use engine (session_live.py: SessionService / SessionStream)
  │  PIL 缩放 max_side=896 + JPEG q62 → 二进制 WS 帧 `!dI`(capture_ts, seq) + JPEG
  ▼  (公网 WAN，本地 → gpu8:9012)
gpu8 sidecar (session.py: ActionSession + runtime.py: StreamRuntime + encoder.py)
  │  关键帧门控(static 0.012 / change 0.04 / max_interval 0.20 / max_encode_fps 12)
  │  encoder: 缩到 ≤768x768 + JPEG q82（**不跑 ViT**，只是重编码）
  │  context_request ⇄ 监督器简报（JSON over WS）
  │  vllm_client.ask_with_frames → OpenAI image_url(base64 data URL)
  ▼  (gpu8 本机 :9007)
vLLM qwen3.8-flash-next（Qwen3.8-Flash-Next-W4A16-AutoRound, TP4×PP2+EP, MTP spec=1,
     enable_thinking=false, MM_SHORT=262144, KV fp8 + CPU offload 64GB/rank）
  │  输出一行动作（structured_outputs.regex = ROBOT_GUIDED_REGEX）
  ▼
sidecar → WS `action` → engine `_handle_action`（CDP keyboard down/wait/up）→ `action_result`
  │
  └─ 监督器 omni_robot_7501.py：每 25 ms 轮询 9022 `/live/session/state`，看到 `context_req.seq`
     → 读遥测/激光 → `HomeMap.brief()`（~1000 字）→ `POST /live/session/context {text, seq}`
```

### 1.2 一次决策的时序（代码级）

sidecar `_run_task`（`docs/deploy/gpu8/sidecar_session.py:1584`）：

| 阶段 | 代码位置 | 说明 |
|---|---|---|
| ① 等新关键帧 | `_wait_for_any_keyframe` / `_wait_for_fresh_keyframe`（L1599–1612） | 动作后必须等到 `ts > action_ts` 的关键帧；`request_keyframe(action_ts + fresh_grace_s)` 强制出帧 |
| ② 动作后稳定 | `_wait_for_post_settle`（L1623） | run14 `post_settle_s=0.0` → 跳过 |
| ③ 拉简报 | `_pull_robot_context`（L1557） | 发 `context_request{seq}`，等 `context{seq}`，超时 1.5 s 复用旧简报 |
| ④ 选帧 | `_select_context`（L1140） | run14 `history_frames=0` → 只发最新一帧 |
| ⑤ 拼 prompt | `_question_robot`（L1229） | 任务 + 简报 + 进度 + 拦截 + 最近 4 步动作 |
| ⑥ 模型 | `_generate_action`（L1326）→ `ask_with_frames` | `ROBOT_SYSTEM` + `ROBOT_GUIDED_REGEX`，`max_tokens=32` |
| ⑦ 执行 | `_emit(action)` → engine `_handle_action` → `action_result` | `hold` = keyboard.down + sleep(ms) + up |
| ⑧ 下一轮 | `_await_fresh_after = action_ts` | 回到 ① |

sidecar 每步把 `wait_s / gen_s / select_s / latency_s / ack_s / cycle_s` 写进 `steps`（L1873–1952），
其中 **`gen_s` 包含 ③ 的 context 等待**（`t_wait_done` 在 `_pull_robot_context` 之前取），
`wait_s` 只含 ①②，`ack_s` 含 ⑦。本报告的时延分解就是按这个口径实测的（§3.6）。

### 1.3 run14 实际参数

| 参数 | 值 | 位置 |
|---|---|---|
| engine `fps / max_side / jpeg_quality / grid` | 8 / 896 / 62 / False | `omni_robot_7501.py:1252` |
| sidecar `history_frames / recent_steps / max_tokens / frame_tokens` | 0 / 4 / 32 / 448 | 同上 |
| sidecar `post_settle_s / fresh_timeout_s / fresh_grace_s` | 0.0 / 3.5 / 0.0 | 同上 |
| runtime `target_fps / max_encode_fps / static_thresh / change_thresh / max_interval / keep_keyframes` | 15 / 12 / 0.012 / 0.04 / 0.20 / 16 | `sidecar_session.py:723` |
| vLLM `MM_SHORT / limit-mm-per-prompt` | 262144 / image 64 张 1024×1024 | `start_vllm_hi.sh` |
| 监督器轮询间隔 | 25 ms（`time.sleep(0.025)`） | `omni_robot_7501.py:1127` |

### 1.4 一帧到底变成多少 token（部署版与本地 `examples/vision10fps` 不同）

- gpu8 容器里的 `encoder.py`（md5 `cf9e23b8…`）是**轻量 encoder**：不跑 ViT，只把 JPEG 缩到 ≤768×768、
  重编码 q82，返回 `FrameImage(jpeg, nominal_tokens)`；`vllm_client.py` 检测到 `hasattr(f.emb,"jpeg")`
  就发 OpenAI `image_url`，**ViT 在 vLLM 内部跑**。
- 因此 `frame_tokens`（run14=448）**只是名义记账，对分辨率/视觉 token 无效**；`history_tokens=64` 同理。
- 真实 token 数由 vLLM 的 `MM_SHORT=262144`（最小像素面积）决定：`visual_tokens ≈ 像素面积 / 1024`
  （patch 16 × merge 2×2）。

| 链路节点 | 尺寸 | 实测 visual tokens |
|---|---|---|
| engine 截图 | 1280×800 q90 | — |
| engine 编码（max_side 896, q62） | 896×560 | — |
| sidecar encoder（≤768, q82） | 768×480 = 368640 px | **360**（与 run14 `last_multimodal_tokens=360` 一致） |
| 若送 512×320（163840 px < MM_SHORT） | vLLM 上采样到 ≥262144 px | **273**（探针实测，不是 160） |
| 若送 1280×800 | 1024000 px | **1000** |
| 若送 1024×640 | 655360 px | **640** |

> 结论：**降分辨率在 `MM_SHORT=262144` 下几乎不省 token**（512/384/256 都落在 273 的地板上）；
> 想省视觉 token 只能调 vLLM 的 `MM_SHORT`（65536 → 64 tok/帧），但 run11 已经证明那样 QA 接受率从 8/15 掉到 3/11。

### 1.5 时延分解（run14 实测 + 探针复刻）

**run14（132 步 / 259.4 s，`docs/evidence/visual_loop/run14_breakdown.json`）**

| 项 | 秒 | 占比 | 说明 |
|---|---|---|---|
| `hold` 动作自身时长 | 130.7 | 50.4% | 96 步，均值 1361 ms，中位 1000 ms，最长 9380 ms |
| 模型推理 | ~59 | 22.7% | 132 次 × 0.38–0.52 s（`last_latency_s=0.516`） |
| 其余流水线开销 | ~70 | 26.9% | 帧抓取/传输/门控 + context 握手 + 动作往返 + 动作后新帧等待 |
| 合计 | 259.4 | 100% | 非 hold 开销 **0.975 s/步** |

分阶段：

| 阶段 | 步数 | 用时 | 平均/步 | hold 时长 | 非 hold 开销 | 动作构成 |
|---|---|---|---|---|---|---|
| explore | 40 | 69.4 s | 1.735 s | 29.0 s (41.8%) | 40.4 s (1.01 s/步) | hold 22 / note 18 |
| task | 92 | 190.0 s | 2.065 s | 101.7 s (53.5%) | 88.3 s (0.96 s/步) | hold 74 / key 8 / note 10 |
| 合计 | 132 | 259.4 s | 1.965 s | 130.7 s (50.4%) | 128.7 s (0.975 s/步) | hold 96 / note 28 / key 8 |

**探针复刻（`loop` 子命令：本地假 engine 直连 gpu8 sidecar，8 步 × 2 轮，冷 prompt）**

| 配置 | cycle | wait（新帧） | gen（含 context） | ├ context 等待 | ├ 模型 | └ 其它 | ack（动作） |
|---|---|---|---|---|---|---|---|
| baseline（= run14 参数，fps 8，pull 0.12 s） | **2.038 s** | 0.215 | 0.629 | 0.150 | 0.480 | 0.010 | 1.194 |
| fps 2 | 2.031 | 0.243 | 0.609 | 0.138 | 0.472 | 0.010 | 1.178 |
| fps 15 | 1.970 | 0.180 | 0.611 | 0.139 | 0.472 | 0.010 | 1.179 |
| context 主动推送 | 1.928 | 0.230 | 0.496 | 0.026 | 0.470 | 0.010 | 1.201 |
| history_frames=1 | 2.018 | 0.215 | 0.686 | 0.154 | 0.532 | 0.010 | 1.116 |
| combined（fps15+push+hist1+max_tokens16） | 1.84（rep0） | 0.191 | 0.543 | 0.017 | 0.525 | 0.010 | 1.104 |

> 复刻口径与 run14 的 0.975 s/步非 hold 开销对得上：wait 0.215 + ctx 0.15 + 模型 0.48 + ack 往返 0.03
> ≈ 0.88 s，剩下 ~0.1 s 是 engine 侧截图/编码（实测 37 ms + 18 ms）与监督器简报生成。
> `combined` 的 rep1 出现异常（cycle 5.40 s，gen 均值 1.74 s、ack 均值 3.47 s，单步 ack 最高 5.27 s，
> 而模型时延仍 0.536 s）——**fps 15 + 历史帧同时开时 sidecar 事件循环会被帧解码/低清预编码拖慢**
> （`push_jpeg` 里 `cv2.imdecode` 在事件循环上同步执行），所以 fps 15 不建议与历史帧叠加。

**本地组件时延（`local` 子命令，15 次中位数）**

| 调用 | 中位数 | 备注 |
|---|---|---|
| 9022 `/live/session/state` | 2.5 ms（p95 21.9） | 45 KB 响应，监督器每 25 ms 轮询一次 |
| 7501 `/api/omni/state` | 1.9 ms | |
| gpu8:9012 `/health` | 24.2 ms | WAN RTT |
| gpu8:9012 `/sessions` | 36.5 ms | 22 KB |
| 8787 首页 | 6.8 ms | 2.6 MB |
| `HomeMap.brief()` explore（frontier A*） | **70–380 ms**（首算 346/323/365/379/70/73/69 ms） | 在 context 握手的关键路径上 |
| `HomeMap.brief()` task（A* 路线） | 3–15 ms | 有缓存后 ~3 ms |
| `HomeMap.brief()` 汇总（285 次，975 字均值） | 中位 6.3 ms / 均值 89.6 / p95 377.8 / max 396.4 | 长尾全是 explore 的 frontier 首算 |
| CDP 截图 1280×800 q90 | 37 ms（33–62） | 系统 Chrome headless |
| engine 编码（896 q62） | 18 ms | PIL |

---

## 2. 改进方向调研（模型 + 架构）

### 2.1 感知侧

| 方向 | 现状 | 评估 | 证据 |
|---|---|---|---|
| **多帧/历史帧** | `history_frames=0`（run14） | 每帧 +360 visual tokens（名义 64 无效）；1 帧 +0.03–0.08 s，准确率 0.85→0.90（边际）；2/4 帧 +0.1–0.2 s 且准确率回落 | §3.2 `hist_*`、§3.3 `E` |
| **帧差分/运动线索** | 已有：runtime 每帧算 `score`（static/change 门控），但**没有把差分图/变化区域送进 prompt** | 门控已经免费拿到变化分数，可把「上一步画面变化=0.03（几乎没动）」写进 prompt（现在只写「画面无明显变化」布尔值）；差分图本身送模型收益不明、成本 +1 帧 | 代码 `_delta_metrics`/`post_changed` |
| **分辨率/token 预算** | 768×480 → 360 tok | 1280×800 → 1000 tok，+0.4 s；512/384/256 → 273 tok，**不省时**（MM_SHORT 上采样）；要省只能调 `MM_SHORT`，但伤 QA | §3.2 `res_*` |
| **事件触发推理** | 每步都调模型 | 本任务里「画面没变」只发生在 `note`/`key` 之后，而下一步恰恰需要模型决策（脱困/继续），**直接跳过模型不安全**；真正的收益在「一次调用覆盖多步」（见 2.2 动作分块） | run14：note 28 步 × 0.98 s |
| **视觉编码器位置** | sidecar CPU 重编码（~10–20 ms/帧），ViT 在 vLLM 内 | 现状合理；把重编码也去掉（直接转发 engine 的 896×560 q62）可省 ~15 ms/帧 + 减少事件循环占用，但 vLLM 会按 896×560=501760 px → 490 tok（+130 tok，+0.05 s），**不划算** | §1.4 |

### 2.2 决策/控制侧

| 方向 | 评估 | 预期收益 |
|---|---|---|
| **分层控制（快反射环 + 慢 VLM）** | 监督器已经算好 A* 路线（`legs_hint` 直接给 `hold W 1510`），模型只是「照抄第一项」。可以让监督器**直接执行路线**（v5 逐字模式已验证：TASK 02 2.5–2.7 min），VLM 只在「认地点/夹取确认/异常恢复」时介入 | 步数 132 → 45–70；全流程 260 s → **160–190 s** |
| **动作分块（一次输出 N 步）** | 简报里一条路线有 3–5 段；让模型一次输出 2–3 行（`hold D 330` / `hold W 2670`），sidecar 顺序执行并只在块尾重新决策。需要改 `ROBOT_GUIDED_REGEX`（允许多行）+ `_run_task`（队列）+ 监督器简报（给「接下来 2 段」） | 96 个 hold 步 → 32–48 次调用，省 **30–45 s** |
| **短指令/视觉伺服** | 现在模型输出的是「开环毫秒」（`hold W 1560`），误差靠下一步重算。可让模型输出「前进到 0.7 m 处」这类闭环指令，由监督器用里程计/激光伺服执行（`legs_hint` 已有 `MS_PER_M`/`MS_PER_DEG` 标定） | 减少 1 步/段的修正步；run14 里 96 个 hold 步中约 1/3 是修正步 |
| **闭环频率** | fps 8 → 15 只省 0.035–0.05 s/步（新帧等待 0.215 → 0.180），且与历史帧叠加会拖慢事件循环 | 收益小，**保持 fps 8**（或降到 6 并降分辨率减带宽） |
| **prompt 压缩** | 见 §3.3：短 system + 去 ASCII 图 → 模型 0.49 → 0.32 s，准确率还升 | **-0.17 s/步** |
| **context 握手** | 改成「动作完成即推」：监督器在 `handle_steps` 看到新步就立刻 `POST /live/session/context`（无 seq 的主动推送），sidecar 的 `context_request` 到达时直接命中已推简报（`_robot_ctx_applied` 已有 seq 语义） | **-0.11~0.13 s/步** |
| **简报生成** | explore 阶段 frontier A* 70–380 ms 在关键路径上；可缓存/增量算（只在扫描变化 >X 时重算），或与模型调用并行（先发上一份简报，模型调用期间再更新） | 0.07–0.38 s/步（explore 40 步 → 最多 15 s） |

### 2.3 推理侧

| 方向 | 评估 | 证据 |
|---|---|---|
| **前缀缓存** | 多模态请求下**不命中**：换简报/换图后 `cached_tokens=0`（`warm_new_brief` 0.460 s / cached 0；只有完全相同的 prompt 才 0.215 s / cached 2368）。所以「system prompt 是稳定前缀所以免费」的假设**不成立**——短 system 是实打实的收益 | §3.2 `prefix_cache` |
| **量化** | 已是 W4A16-AutoRound（4bit 权重），无更激进选项可用（AWQ-INT4 同量级） | 部署配置 |
| **投机解码（MTP）** | 已开 `spec=1`；输出只有 7–8 token，解码总共 30–40 ms，**再快也省不到 0.05 s** | §3.2 `stream`：TTFT 0.452 / total 0.494 |
| **模型选择（27B vs Flash-Next）** | 27B 单步 3.1–7.68 s（v6 文档 §12），Flash-Next 0.38–0.52 s；gpu8 显存（GPU4-7 已用 22 GB/24 GB）也放不下第二个模型 | v6 文档 §12 |
| **思考开关** | 已 `enable_thinking=false`；开思考 11.24 s（v6 文档） | 保持关闭 |
| **streaming** | TTFT 0.452 s ≈ 总时延 0.494 s，解码只占 40 ms；单行动作也无法「边出边执行」 | §3.2 `stream` |
| **`max_tokens`** | 16/32/64 无差别（completion 7.6 tok） | §3.2 |
| **guided regex** | 关掉不省时（0.606 vs 0.687，噪声内），准确率反而 0.75 vs 0.80 → **保留** | §3.2 `no_regex` |
| **专用小模型 / VLA 动作 token** | 当前 gpu8 无显存余量（GPU4-7 剩 2.5 GB），且任务动作空间是「按键+毫秒」的离散指令，用 4B 级 VLM 微调收益不确定；**建议作为中期方向**（先在 gpu8 之外评估） | — |
| **摄像头低成本方案** | 真机侧：`RobotStream` 走 HTTP 桥 `GET /frame.jpg`（fps 8、896、q62），比 CDP 截图便宜（无浏览器）；仿真侧 CDP 37 ms 已是小头 | `robot_live.py` |

### 2.4 方案对比表（按「收益/成本/风险」排序）

| # | 方案 | 层 | 实测/估算收益 | 改动量 | 风险 | 优先级 |
|---|---|---|---|---|---|---|
| 1 | **短 system prompt + 简报去 ASCII 图** | 模型/prompt | **-0.17 s/步**（0.49→0.32），准确率 0.75→0.85 | sidecar 加 `system_prompt` 选项（或换 `ROBOT_SYSTEM`）+ 监督器 `brief(include_map=False)` | 低（准确率不降） | **P0** |
| 2 | **context 主动推送** | 流水线 | **-0.11~0.13 s/步** | 监督器 `handle_steps` 里推；sidecar 已有 seq 语义，无需改 | 低（seq 乱序已有保护） | **P0** |
| 3 | **动作分块（一次 2–3 段）** | 架构 | **-30~45 s/全流程** | sidecar 解析多行 + 队列；监督器简报给「接下来 2 段」 | 中（块内出错要能中断） | **P1** |
| 4 | **监督器直执路线 + VLM 只做认地点/夹取确认** | 架构 | **-70~100 s/全流程**（260→160–190 s） | 监督器加「直执模式」；sidecar 只保留 note/QA 调用 | 中（回到 v5 思路，但保留视觉标注） | **P1** |
| 5 | **QA 提准（1280 或短 system + 更严的选项）** | 模型/prompt | 少 20 次被拒 note ≈ **-13~20 s** | 监督器 QA 简报 + sidecar 分辨率 | 低 | **P1** |
| 6 | **fps 8→15** | 流水线 | -0.035~0.05 s/步 | 监督器 `fps` 参数 | 低（勿与历史帧叠加） | P2 |
| 7 | **explore 简报缓存/并行** | 流水线 | explore 阶段最多 -15 s | `spatial_memory` 缓存 frontier 结果 | 低 | P2 |
| 8 | 历史帧 1 帧 | 感知 | +0.03–0.08 s/步，准确率 +0.05（边际） | 监督器 `history_frames=1` | 低 | P2（可选） |
| 9 | 降分辨率到 512 | 感知 | 0（MM_SHORT 地板） | — | — | 不做 |
| 10 | 提高分辨率到 1280 | 感知 | -0.4 s/步（更慢） | — | — | 不做（除非 QA 专项） |
| 11 | 调 `MM_SHORT=65536` | 推理 | 视觉 token 360→64，约 -0.1 s/步 | 重启 vLLM（**本次不允许**） | 高（run11 QA 3/11） | 不做 |
| 12 | streaming / 调 max_tokens / 关 regex | 推理 | ~0 | — | — | 不做 |

---

## 3. gpu8 对照实验

### 3.1 实验设置与可复现命令

- 探针：`docs/deploy/visual_loop_probe.py`（新文件，5 个子命令 `local / frames / bench / ab / qa / loop`）。
- 帧集：用**独立系统 Chrome headless**（Playwright `channel="chrome"`，不碰 9333 的隔离 Chrome）打开 8787，
  按 `poses_input.json` 的 21 个位姿（19 个来自 run14 真实轨迹 + 2 个设计位姿）`teleport/setFpvCam/setView` 后截图，
  同时用 run14 最终记忆生成简报、期望动作（简报第一条建议的第一个动作）与 QA 真值。
  帧与元数据：`docs/evidence/visual_loop/frames/`（21 张 1280×800 q90 + `poses.json`）。
- 模型实验在 gpu8 容器内直连 vLLM（`docker exec qwen-27b-sidecar python3 /tmp/visual_loop_probe.py ...`），
  每次请求都带唯一 nonce 击穿前缀缓存（冷启动公平对比），`temperature=0`、`enable_thinking=false`、
  `structured_outputs.regex=ROBOT_GUIDED_REGEX`、`max_tokens=32`，prompt 与 sidecar `_question_robot` 同构。
- 闭环实验：本地假 engine 通过 WebSocket 直连 `ws://115.231.162.180:9012/ws/sessions/<sid>`，
  按 fps 推帧（同一帧在动作期间重复推，动作完成后换下一帧，模拟真实「静止→动作→新画面」），
  收到 `context_request` 后按配置延迟回简报，收到 `action` 后按 `hold ms` 睡眠再回 `action_result`，
  从 sidecar `state.steps` 读 `wait_s/gen_s/ack_s/cycle_s`。**不触碰 9022/9333/7501 的会话**。

```powershell
# 1) 本地组件时延
python docs\deploy\visual_loop_probe.py local --memory docs\evidence\v6_autonomy_runs\run14_bigmodel_512_done\robot_memory_run14.json `
  --poses docs\evidence\visual_loop\poses_input.json --n 15 --out local.json
# 2) 采集确定性帧（独立 Chrome）
python docs\deploy\visual_loop_probe.py frames --poses docs\evidence\visual_loop\poses_input.json `
  --memory docs\evidence\v6_autonomy_runs\run14_bigmodel_512_done\robot_memory_run14.json `
  --outdir docs\evidence\visual_loop\frames --qa-radius 0.6
# 3) 容器内跑模型矩阵 / A-B / QA
scp docs\deploy\visual_loop_probe.py gpu8:/tmp/ ; scp frames.zip gpu8:/tmp/
ssh gpu8 'docker cp /tmp/visual_loop_probe.py qwen-27b-sidecar:/tmp/ && docker cp /tmp/vloop_frames.zip qwen-27b-sidecar:/tmp/ && docker exec qwen-27b-sidecar python3 -c "import zipfile;zipfile.ZipFile(\"/tmp/vloop_frames.zip\").extractall(\"/tmp/vloop_frames\")"'
ssh gpu8 'docker exec qwen-27b-sidecar python3 /tmp/visual_loop_probe.py bench --frames /tmp/vloop_frames --out /tmp/bench.json'
ssh gpu8 'docker exec qwen-27b-sidecar python3 /tmp/visual_loop_probe.py ab    --frames /tmp/vloop_frames --out /tmp/ab.json --repeats 3'
ssh gpu8 'docker exec qwen-27b-sidecar python3 /tmp/visual_loop_probe.py qa    --frames /tmp/vloop_frames --out /tmp/qa.json'
# 4) 闭环复刻（本地）
python docs\deploy\visual_loop_probe.py loop --frames docs\evidence\visual_loop\frames `
  --config docs\evidence\visual_loop\loop_configs.json --repeats 2 --out loop.json
```

### 3.2 时延矩阵（`bench`，21 样本，冷启动，单位 s）

| 变体 | 均值 | p90 | prompt tok | visual tok | completion | exact | key |
|---|---|---|---|---|---|---|---|
| **baseline**（768 / 全简报 / ROBOT_SYSTEM / max_tokens 32 / regex） | **0.687** | 1.028 | 2276 | 360 | 7.6 | 0.80 | 0.85 |
| res_1280 | 0.850 | 1.174 | 2921 | 1000 | 7.6 | 0.70 | 0.75 |
| res_1024 | 0.783 | 1.070 | 2561 | 640 | 7.6 | 0.80 | 0.90 |
| res_512 | 0.609 | 0.949 | 2192 | 273 | 7.7 | 0.75 | 0.80 |
| res_384 | 0.659 | 0.970 | 2193 | 273 | 7.7 | 0.75 | 0.80 |
| res_256 | 0.623 | 0.948 | 2193 | 273 | 7.7 | 0.75 | 0.80 |
| hist_1 | 0.620 | 0.834 | 2641 | 703 | 7.5 | 0.85 | 0.95 |
| hist_2 | 0.821 | 1.010 | 2986 | 1029 | 7.6 | 0.80 | 0.85 |
| hist_4 | 0.794 | 1.081 | 3621 | 1629 | 7.5 | 0.75 | 0.85 |
| brief_0（不给简报） | 0.481 | 0.427 | 1762 | 360 | 7.8 | **0.05** | 0.15 |
| brief_300（截断到 300 字） | 0.566 | 0.957 | 1997 | 360 | 7.7 | 0.70 | 0.75 |
| brief_1000 | 0.630 | 0.981 | 2268 | 360 | 7.7 | 0.75 | 0.80 |
| brief_1500（= 全文） | 0.581 | 0.980 | 2281 | 360 | 7.6 | 0.75 | 0.85 |
| system_short（~106 tok） | **0.394** | 0.423 | 1423 | 360 | 7.5 | 0.80 | 0.85 |
| system_none | 0.457 | 0.738 | 1322 | 360 | 7.8 | 0.70 | 0.75 |
| max_tokens_16 | 0.583 | 0.784 | 2280 | 360 | 7.6 | 0.80 | 0.85 |
| max_tokens_64 | 0.582 | 0.910 | 2280 | 360 | 7.6 | 0.75 | 0.85 |
| no_regex | 0.606 | 0.910 | 2277 | 360 | 7.7 | 0.75 | 0.80 |
| text_only（无图） | 0.438 | 0.410 | 1915 | 0 | 7.7 | 0.75 | 0.80 |

- 冷启动均值有 ±0.1 s 抖动（同一 baseline 两次跑 0.555 / 0.687），所以结论以 §3.3 的交错 A/B 为准。
- **streaming**：TTFT 中位 0.452 s，总时延中位 0.494 s → 解码只占 ~40 ms。
- **前缀缓存**：`cold` 0.508 s / cached 0 → `warm_same`（完全相同 prompt）0.215 s / cached 2368 →
  `warm_new_brief`（换简报、同图）0.460 s / **cached 0**。多模态请求下换图或换简报都会整段重算。
- **纯文本 vs 带图**：0.438 vs 0.687 → 图像（ViT + 360 tok）约 0.25 s。
- **不给简报**：模型退化成固定输出 `hold W 1500`（exact 0.05）→ **闭环的动作正确性几乎全部来自简报**，
  模型是「照抄 + 少量判断」的角色。

### 3.3 交错 A/B：prompt 压缩（`ab`，6 变体 × 21 样本 × 3 轮 = 63 样本/变体，冷启动）

| 变体 | system | 简报 | 历史帧 | 分辨率 | 时延均值 | 中位 | p90 | prompt tok | visual tok | exact | key |
|---|---|---|---|---|---|---|---|---|---|---|---|
| A_baseline | ROBOT_SYSTEM (~960 tok) | 全文（含 ASCII 图） | 0 | 768 | **0.490** | 0.488 | 0.508 | 2277 | 360 | 0.75 | 0.82 |
| B_short_sys | 短 system (~106 tok) | 全文 | 0 | 768 | 0.332 | 0.331 | 0.352 | 1424 | 360 | 0.75 | 0.80 |
| **C_short_nomap** | 短 system | 去 ASCII 图（~700 字） | 0 | 768 | **0.319** | 0.314 | 0.341 | 1240 | 360 | **0.85** | **0.90** |
| D_short_compact | 短 system | 只留位置/地标/建议（~300 字） | 0 | 768 | 0.326 | 0.326 | 0.349 | 1209 | 360 | 0.80 | 0.85 |
| E_short_nomap_hist1 | 短 system | 去 ASCII 图 | 1 | 768 | 0.353 | 0.354 | 0.369 | 1604 | 703 | **0.90** | **0.95** |
| F_short_nomap_512 | 短 system | 去 ASCII 图 | 0 | 512 | 0.341 | 0.338 | 0.376 | 1157 | 273 | 0.90 | 0.95 |

- **C 相对 A：-0.171 s/步（-35%），准确率 0.75 → 0.85**（三轮一致：0.90/0.85/0.85 vs 0.75/0.75/0.75）。
- 短 system 单独就值 -0.158 s；去 ASCII 图再省 -0.013 s 并提升准确率（图会干扰「照抄第一条建议」）。
- 历史帧 1 帧：+0.034 s，准确率 0.85 → 0.90（可选，不是必需）。
- 512 分辨率：+0.022 s（不省时），准确率 0.90（噪声内）。

### 3.4 动作准确率

- 口径：期望动作 = 该简报里**第一条建议的第一个动作**（如 `hold W 1560`）；`exact` = 动作+按键一致且
  `hold` 毫秒误差 ≤15%；`key` = 动作+按键一致（不看毫秒）。
- baseline 失败样本（21 个里 4 个）：f01 `hold W 1800` vs `hold W 1560`（毫秒偏 15.4%，擦线）、
  f07 `hold W 2670` vs `hold D 480`、f16 `hold W 3560` vs `hold D 300`、f21 `hold W 1290` vs `hold D 360`
  —— 都是**抄了建议里的第二段/另一条建议**，不是看不懂画面。
- 压缩后（C）失败 3 个，且都是毫秒偏差或选了第二段；`brief_0` 则完全失效（0.05）。
- run14 真实闭环：132 步 0 失败 / 0 无效输出 / 0 stale（sidecar `invalid_outputs=0`、`action_failures=0`），
  说明「照抄建议」这条路在真实闭环里是稳定的。

### 3.5 视觉问答（强制选项 A–H）

`qa` 子命令，5 个手验样本（f03/f04/f14/f15/f21，真值：厨余垃圾袋 ×3、绿色厨余桶 ×2）：

| 变体 | 正确 | 时延 | prompt tok | visual tok |
|---|---|---|---|---|
| QA + 仅状态行（768） | 3/5 | 0.441 | 1660 | 360 |
| QA + 完整简报去建议（768，= run14 口径） | 3/5 | 0.349 | 1660 | 360 |
| QA + 完整简报（1280） | 4/5 | 0.558 | 2301 | 1000 |
| QA + 完整简报（512） | 4/5 | 0.357 | 1573 | 273 |
| QA + 完整简报（768）+ 短 system | 4/5 | **0.285** | 808 | 360 |

- 唯一在所有变体都失败的是 f04（画面里餐桌比垃圾袋更显眼，模型答「餐桌」/「厨房」）；f15 在
  `state_only` / `fullbrief_768` / `short_sys` 下答「厨房」，在 1280 与 512 下答对。
- **run14 真实数据更说明问题**：`qa.asked=15`，`note` 共 28 次，**只有 8 次被监督器接受**（20 次被拒：
  位置不符/距目标太远/无法映射）；答案分布：厨房 11、绿色厨余桶 7、厨余垃圾袋 5、走廊 2、餐桌 2
  —— 模型有强烈的「答任务里提到的词」先验（任务说「4F 厨房的厨余垃圾袋」，它就一路答厨房）。
- 注意：仿真画面里带 HUD 文字（「TASK 02 把厨余垃圾袋带下楼，投进 1F 绿色厨余桶」），**真机没有这个泄漏**，
  所以这里的 QA 准确率是**乐观上界**。

### 3.6 闭环复刻（`loop`，8 步 × 2 轮，冷 prompt）

见 §1.5 表。要点：

- 单步 cycle 2.04 s = 新帧等待 0.215 + context 0.150 + 模型 0.480 + 其它 0.010 + 动作 1.194。
- **context 主动推送**：0.150 → 0.026 s（-0.124 s/步，-6%）。
- **fps 15**：新帧等待 0.215 → 0.180 s（-0.035 s/步）。
- **历史帧 1 帧**：模型 0.480 → 0.532 s（+0.052 s/步）。
- **combined（fps15 + push + hist1 + max_tokens16）**：rep0 1.84 s/步（-0.20 s）；rep1 出现事件循环拖慢
  （cycle 5.40 s，gen 均值 1.74 s、ack 均值 3.47 s，单步 ack 最高 5.27 s，模型时延仍 0.536 s），
  提示 **fps 15 与历史帧叠加不稳**。

### 3.7 对 v6 全流程的影响评估

以 run14（132 步 / 259.4 s，hold 130.7 s，非 hold 128.7 s）为基线，按实测增量做解析投影：

| 方案组合 | 每步非 hold 开销 | 步数 | 全流程估算 | 相对 run14 |
|---|---|---|---|---|
| run14 现状 | 0.975 s | 132 | 259.4 s | — |
| + P0（短 system + 去 ASCII 图 + context 主动推送） | 0.975 − 0.17 − 0.12 = **0.685 s** | 132 | **221 s** | **-15%** |
| + P1（fps 15、QA 提准少 20 次被拒 note） | 0.685 − 0.035 = 0.65 s | 112 | **204 s** | -21% |
| + 动作分块（2 段/次，hold 步 96 → 48） | 0.65 s | ~84 | **185 s** | -29% |
| + 监督器直执路线（模型只做 note/QA/夹取确认） | 0.65 s | ~45 | **160 s** | -38% |

> 说明：`hold` 动作时长（130.7 s）是物理下界，任何方案都省不掉；上表的收益全部来自「减少模型调用次数」
> 与「缩短每次调用的固定开销」。v5 逐字路线（无模型调用）TASK 02 用时 2.5–2.7 min，可作为「直执模式」的
> 经验下界参考。

---

## 4. 推荐方案与落地步骤

### P0（低风险、当天可上，预计 -15% 全流程）

1. **短 system prompt**
   - sidecar：`_read_options` 增加 `system_prompt`（或 `robot_system="short"`），`_generate_action` 里
     `ROBOT_SYSTEM` 换成 `ROBOT_SYSTEM_SHORT`（~106 tok，见 `visual_loop_probe.py: SHORT_SYSTEM`）。
   - 监督器 `start_session` body 加 `"robot_system": "short"`。
   - 预期：模型 0.49 → 0.33 s/步；准确率不降（0.75 → 0.75~0.85）。
2. **简报去 ASCII 平面图**
   - 监督器 `brief()` 调 `hm.brief(..., include_map=False, include_local=False)`（`spatial_memory.brief` 已有这两个参数），
     或只保留「统计」行。
   - 预期：再 -0.01~0.02 s，准确率 0.75 → 0.85（图会诱导模型抄错行）。
   - 注意：`ROBOT_SYSTEM` 里「地图 . 可走 # 障碍 ? 未探索：只沿 . 走」这条规则在去掉图后要同步删掉。
3. **context 主动推送**
   - 监督器 `handle_steps` 收到新步后立刻 `refresh()` + `brief()` + `POST /live/session/context {text}`（不带 seq）；
     `handle_context` 保留作为兜底（收到 `context_request` 时若已有更新的简报就立即回）。
   - sidecar 无需改动（`_robot_ctx_applied` 已支持无 seq 推送覆盖）。
   - 预期：-0.11~0.13 s/步；explore 阶段 frontier A* 的 70–380 ms 也被移出关键路径。

### P1（1–2 天，预计再 -15~20%）

4. **动作分块**：`ROBOT_GUIDED_REGEX` 允许 2–3 行；`_run_task` 维护待执行队列，块内动作顺序执行、
   块尾才重新拉简报+调模型；监督器简报把「接下来 2 段」写成两行（`hold D 330` / `hold W 2670`）。
   风险：块内被挡/卡住要能提前中断（用 `post_changed=False` 触发清空队列）。
5. **QA 提准**：QA 步用 1280 分辨率或短 system（实测 4/5、0.285 s），并把「位置不符」的拒绝规则放宽到
   「距离目标 ≤2.5 m 且朝向大致对」；目标是把 28 次 note 尝试降到 ~10 次（省 13–20 s）。
6. **监督器直执模式（可选开关）**：`--direct-route`：路线段由监督器直接下发 `hold`（v5 已验证），
   模型只在「到达新区域/需要 note」「夹取技能确认」「异常恢复」时调用。

### P2（观察项）

7. fps 8 → 12（不要 15，且不要与历史帧叠加）。
8. explore 简报缓存（frontier 结果按扫描序号缓存）。
9. 历史帧 1 帧（若后续 QA/脱困需要「动作前后对比」再开）。

### 不建议做

- 降分辨率（MM_SHORT 地板，不省 token）、提分辨率（+0.4 s/步）、调 `max_tokens`、关 regex、streaming、
  依赖前缀缓存、`MM_SHORT=65536`（伤 QA）、在 gpu8 上再起第二个模型（显存不足）。

### 4.1 落地记录（2026-12-26）

- **P0-3 context 主动推送已实现**（`docs/deploy/omni_robot_7501.py`）：
  - `serve()` 在 `handle_steps()` 处理完新步后立刻调用 `_push_brief()`（复用刚刷新的 `last_tel/last_pose`，
    不额外 `refresh()`），把简报以**无 seq** 的 `POST /live/session/context` 推给 sidecar；
  - `handle_context(es, cached=...)` 收到 `context_request(seq)` 时直接复用刚推的文本回 `{"text","seq"}`，
    不再重复 `refresh()+brief()`（也避免 `_frontier_progress_check` 双计数）；
  - 动机：honest 模式 `refresh()+brief()` 超过 sidecar 1.5 s 拉取超时（run8 v1：`context_timeouts=135/203`，
    非 honest run14 为 0），模型约 2/3 的步数在用旧简报；推送后 sidecar 的 `_robot_context` 在它发
    `context_request` 之前就已更新（sidecar 对无 seq 推送直接覆盖，见 `sidecar_session.py` L847）。
  - 验证：run8 v2（honest + `--agent`）`context_timeouts=128/202`（v1 为 135/203）——**超时计数没有下降**，
    因为超时计的是 sidecar 的 `context_request` 拉取握手，而主动推送（无 seq）在 `handle_steps` 之后
    立即发出，sidecar 的 `_robot_context` 在它发请求前就已更新，模型拿到的仍是新简报；拉取握手只是
    迟到（`handle_context` 仍会回 seq 兜底）。超时的真正根因是 `_honest_read` 对页面每个采样做一次
    scan matching（实测 `ScanOdom.update` ≈ 21 ms/样本；8 fps × ~3 s/步 ≈ 24 样本 ≈ 0.5 s/次读取），
    下一步优化方向：只对批次最后一个采样做 scan matching（其余按轮式里程计积分）或把 `stride`/`step`
    调粗。详见 `docs/omni-task-agent.md` §5.2 与 `docs/evidence/honest_runs/run8_agent/`。
- 其余 P0/P1 项（短 system prompt、简报去 ASCII 图、动作分块、QA 提准、直执模式）尚未落地，按 §4 步骤执行。

---

## 5. 风险与未决问题

1. **QA 样本量小**（5 个手验样本 + run14 的 28 次真实 note），QA 提准方案需要更多样本验证；
   仿真 HUD 文字泄漏任务信息，真机 QA 准确率可能更低。
2. **动作分块的正确性**：块内若被挡（`post_changed=False`）必须能中断并回退到单步，否则会撞墙/空转。
3. **context 主动推送的时序**：监督器推的简报必须对应「动作之后」的位姿；若推送早于遥测刷新，
   模型会拿到旧位姿。需要保留 seq 兜底（`handle_context` 仍在）。
4. **fps 15 + 历史帧**在复刻里出现事件循环拖慢（`push_jpeg` 的 `cv2.imdecode` 在事件循环上同步执行），
   若要提高 fps，应先把帧解码挪到线程池或降低帧分辨率/质量。
5. **模型时延抖动**：冷启动 baseline 两次跑 0.555 / 0.687 s（p90 1.03 s），单步时延不是常数；
   全流程评估用的是均值，实际 run 可能因个别慢步偏长。
6. **`frame_tokens` / `history_tokens` 是名义值**：任何依赖它们做 token 预算的调参都是无效的，
   要改视觉预算只能改 vLLM 的 `MM_SHORT` 或换 encoder 实现（跑真 ViT + image_embeds）。
7. 本次实验**没有**改动任何正在跑的服务，也**没有**跑完整 v6 全流程（会占用 9022/9333 会话）；
   全流程影响是「实测组件增量 × run14 步分布」的解析投影，落地后需要一次完整 run 复核。

---

## 6. 附录：证据文件与探针

| 文件 | 内容 |
|---|---|
| `docs/evidence/visual_loop/README.md` | 各证据文件的生成命令与复现要点 |
| `docs/evidence/visual_loop/local.json` | 本地 HTTP RTT（9022/7501/9012/8787）+ 简报生成耗时 |
| `docs/evidence/visual_loop/frames/` | 21 张确定性帧（1280×800 q90）+ `poses.json`（位姿/简报/期望动作/QA 真值） |
| `docs/evidence/visual_loop/poses_input.json` | 采集用位姿清单（19 个 run14 真实位姿 + 2 个设计位姿） |
| `docs/evidence/visual_loop/bench.json` | 时延矩阵（19 变体 × 21 样本，冷启动）+ streaming + 前缀缓存 + QA |
| `docs/evidence/visual_loop/ab.json` | 交错 A/B（6 变体 × 63 样本） |
| `docs/evidence/visual_loop/qa.json` | 强制视觉问答 5 变体 |
| `docs/evidence/visual_loop/loop.json` | 闭环复刻（6 配置 × 2 轮，含每步 wait/gen/ack/cycle） |
| `docs/evidence/visual_loop/loop_configs.json` | 闭环复刻配置 |
| `docs/evidence/visual_loop/run14_breakdown.json` | run14 每步耗时差分与分阶段统计 |
| `docs/deploy/visual_loop_probe.py` | 探针（`local / frames / bench / ab / qa / loop`） |

环境事实（本次核对）：gpu8 容器 `qwen-27b-sidecar` 内 `session.py` md5 `0081a054946f44df142a0a6c409e54a9`
（= 本地 `docs/deploy/gpu8/sidecar_session.py`）、`encoder.py` md5 `cf9e23b89a22331ff96a9481e6d97f5c`、
`vllm_client.py` md5 `941ab7134e42d5f5984f2cf578cc59af`、`runtime.py` md5 `3bd9ff12246c93d24c1830acde7d7629`；
vLLM 容器 `qwen-vision10fps`（`vllm-sm89:0.33.0`，:9007）；sidecar :9012 无 GPU（encoder 纯 CPU）。
