# 视觉闭环探索证据（R12）

对应文档：`docs/omni-visual-loop-exploration.md`
探针脚本：`docs/deploy/visual_loop_probe.py`（子命令 `local / frames / bench / ab / qa / loop`）

| 文件 | 生成命令 | 内容 |
|---|---|---|
| `local.json` | `python docs\deploy\visual_loop_probe.py local --memory docs\evidence\v6_autonomy_runs\run14_bigmodel_512_done\robot_memory_run14.json --poses docs\evidence\visual_loop\poses_input.json --n 15 --out local.json` | 本地 HTTP RTT（9022 state / 7501 state / 9012 health / 9012 sessions / 8787）+ `HomeMap.brief()` 耗时 |
| `poses_input.json` | 手工整理 | 采集位姿清单：19 个 run14 真实位姿 + 2 个设计位姿（f20 餐桌、f21 绿桶） |
| `frames/`（21 jpg + `poses.json`） | `python docs\deploy\visual_loop_probe.py frames --poses docs\evidence\visual_loop\poses_input.json --memory docs\evidence\v6_autonomy_runs\run14_bigmodel_512_done\robot_memory_run14.json --outdir docs\evidence\visual_loop\frames --qa-radius 0.6` | 独立系统 Chrome headless 打开 8787 按位姿截图（1280×800 q90）；`poses.json` 含位姿、简报、期望动作、QA 真值与选项 |
| `bench.json` | 容器内 `python3 /tmp/visual_loop_probe.py bench --frames /tmp/vloop_frames --out /tmp/bench.json` | 19 变体 × 21 样本冷启动时延矩阵 + streaming + 前缀缓存 + QA |
| `ab.json` | 容器内 `... ab --frames /tmp/vloop_frames --out /tmp/ab.json --repeats 3` | 交错 A/B：6 变体 × 21 样本 × 3 轮（prompt 压缩） |
| `qa.json` | 容器内 `... qa --frames /tmp/vloop_frames --out /tmp/qa.json` | 强制视觉问答（A–H）5 变体 × 5 手验样本 |
| `loop_configs.json` | 手工整理 | 闭环复刻配置（baseline / fps2 / fps15 / ctx_push / hist1 / combined） |
| `loop.json` | `python docs\deploy\visual_loop_probe.py loop --frames docs\evidence\visual_loop\frames --config docs\evidence\visual_loop\loop_configs.json --repeats 2 --out loop.json` | 闭环复刻：本地假 engine 直连 gpu8 sidecar，每步 `wait_s/gen_s/ack_s/cycle_s` |
| `run14_breakdown.json` | 由 `run14_bigmodel_512_done/evidence_v6_full_run14.json` 解析 | run14 每步耗时差分、hold/note/key 分类统计、分阶段（explore/task）统计 |

## 复现要点

- 模型实验在 gpu8 容器内直连 vLLM（`docker exec qwen-27b-sidecar python3 /tmp/visual_loop_probe.py ...`），
  每次请求带唯一 nonce 击穿前缀缓存；`temperature=0`、`enable_thinking=false`、`max_tokens=32`、
  `structured_outputs.regex=ROBOT_GUIDED_REGEX`。
- 闭环实验用本地假 engine 通过 WS 直连 `ws://115.231.162.180:9012/ws/sessions/<sid>`，
  **不触碰** 9022 / 9333 / 7501 的在跑会话。
- 帧采集用独立系统 Chrome（Playwright `channel="chrome"`, headless），不碰 9333 的隔离 Chrome。
- 冷启动时延有 ±0.1 s 抖动，结论以 `ab.json` 的交错 A/B 为准。
