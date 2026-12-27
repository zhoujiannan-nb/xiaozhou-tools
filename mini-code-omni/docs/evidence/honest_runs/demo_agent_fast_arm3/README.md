# run `demo_agent_fast_arm3`：`--model-arm` 模型自主控臂完成 TASK 02（2026-12-28 03:36:57–03:39:12 CST，honest + headless）

对应需求 `REQUIREMENTS.md` R13 / J3–J5。命令（在 `mini-code-omni/docs/deploy`）：

```
python -X utf8 omni_agent_demo.py --headless --model-arm --out ..\evidence\honest_runs\demo_agent_fast_arm3\evidence_full.json
```

> 运行环境：本地 8787 仿真页（`?view=fpv`）+ 9022 engine + 7501 客户端 + gpu8 sidecar `:9012`（`qwen3.8-flash-next` @ `:9007`，MM_SHORT 262144 ≈512px）；honest（odom 帧、无真值），载入 `run26_floor_gate/robot_memory.json`（地标 6 / 房间 6 / 扫描 160），任务「去厨房拿厨余垃圾袋丢进绿色厨余桶」，`--agent` 任务分解，任务预算 120 步 / 600 s。

## 结果

| 项 | 值 |
|---|---|
| 结果 | **`done=True` `binned=True`**（toast「厨余垃圾已投入 绿色厨余桶 · 任务完成」），终态 L1 (−6.705, 3.542) yaw −180.0°，`held=[]` |
| 用时 / 步数 | **125.5 s / 55 步**（阶段 2 TASK 02：124.8 s，attempt 1 `outcome=done`） |
| 模型调用 | 52 次 prompt；55 动作发出 / 54 执行（`wait` 不执行），0 失败 / 0 无效输出 / 0 stale / 0 `repeat_stops`；432 帧；last latency 0.441 s，last prompt 2017 tok（含 360 多模态 tok） |
| 子任务（task_agent 7/7） | 去厨房 → 找厨余垃圾袋 → **夹取厨余垃圾袋** → 去电梯口 → 乘电梯换层（L0→L1）→ 去绿色厨余桶 → 投放绿色厨余桶，全部 `done`；110 次工具调用（`drop` / `pick` / `ride_elevator` / `route_to` / `where_am_i`） |
| 机械臂 | **19 个动作全部由模型输出**（`supervisor.skills.log`：`pick` 9 个 `model_action` + 收臂 7 个 `model_action` + `stowed` + `drop` 3 个 `model_action`，每条 `by: "model"`）；`skills.names = ["drop","pick"]`（未使用标定照抄序列） |
| 记忆 | L0 free 31.51 m² / explored 47.68 m²（扫描 132）；L1 free 114.53 m² / explored 130.78 m²（扫描 86）；地标 6 个：厨余垃圾袋 L0 (−3.249, 0.252)、厨房 L0 (−2.942, 0.275)、餐桌 L0 (−2.35, −1.23)、电梯口 L0 (−1.936, −6.1)、电梯口 L1 (−0.017, 0.088)、绿色厨余桶 L1 (−6.998, 3.06) |

## 机械臂闭环（模型每步看「上一步后」实测 + 尖端/关节/手持读数，自己发 1 个 key/hold）

| 步 | 模型输出 | 实测结果（`records[].tel` / `arm_log`） |
|---|---|---|
| 11 | `hold E 1000` | 升降 0 → −0.236 m（到底），尖端 up 0.647 → 0.411 |
| 12 | `key 2` | 选中 `shoulder_lift`（关节未动） |
| 13 | `hold J 1800` | J2 −90° → +96.5°，尖端 fwd 0.354 → −0.02、up 0.411 → 0.326 |
| 14 | `key 3` | 选中 `elbow_flex` |
| 15 | `hold K 1250` | J3 +90° → −40.6°，尖端 fwd −0.02 → **0.466**、up 0.326 → **0.086**（前伸下探） |
| 16 | `key 4` | 选中 `wrist_flex` |
| 17 | `hold J 150` | J4 0° → +15.5°，尖端 fwd 0.466 → 0.429、up 0.086 → 0.062 |
| 18 | `key 6` | 选中 `gripper` |
| 19 | `hold K 600` | J6 90° → 27.3°，夹爪 1.571 → **0.476 rad**，`held=['Food waste bag / 06']`，toast「辅助夹持完成 · 已抓住 厨余垃圾袋」 |
| 20–25 | 收臂：`key 2` → `hold K 1800`（J2 → −90°）→ `key 3` → `hold J 1270`（J3 → +90.9°）→ `key 4` → `hold K 150`（J4 → −1.7°） | 持袋收臂中，夹爪保持 0.48 |
| 26 | `hold Q 950` | 升降 −0.236 → **0.004 m**；关节 [0, −90, 90.9, −1.7, 2.8, 27.3] 满足收臂判据 → `stowed` → 下一子任务 |
| 27–52 | 模型驾驶：走出厨房 → 到电梯口 → 第 37–38 步乘梯到 L1 → 到绿色厨余桶投放位 (−6.705, 3.542) | 全程持袋 `held=['Food waste bag / 06']` |
| 53 | `key 6` | 选中 `gripper` |
| 54 | `hold J 900` | 夹爪 0.48 → **1.745 rad**（张开），`held=[]`，toast「松手 · 厨余垃圾袋 正落入绿色厨余桶 …」 |
| 55 | `wait` | 落桶判定 → **`done=True` `binned=True`**「厨余垃圾已投入 绿色厨余桶 · 任务完成」 |

模型动作与提示里的「常见构型参考」基本一致（E 1000 → J2 1800 → K 1250 → J4 150 → 夹爪 K 600；收臂 K 1800 → J 1270 → K 150 → Q 950），但**每个动作都是模型在看到「上一步后」反馈后自己发出的**（`skill_log` 每条 `by=model`）；同日另一轮 `demo_agent_fast_arm`（修复前/前一轮）模型自己给出的时长就不同（`hold J 1260 / hold K 160 / hold Q 950`，夹住用 `hold K 600` 于第 33 步），说明不是照抄固定序列。

## 文件

- `evidence_full.json`：完整证据（`model_arm=true`、`phases.task.attempts[0]` 55 步 records、`supervisor.skills.log` 22 条、`supervisor.arm_log` 19 条、`memory`、`final`）。
- `evidence_full.jpg` / `evidence_full.map.txt` / `evidence_full.svg`：终态截图 / 记忆简报 / 平面图。
- `actions.txt`：55 步动作 + 遥测表（从 `evidence_full.json` 导出）。

> 复现前提：本地需 8787 仿真页、9022 engine、7501 客户端在跑；`--model-arm` 需要 gpu8 sidecar `:9012`（vLLM `:9007`）。gpu8 已于 2026-12-28 09:00 CST 释放并清理（见 `docs/evidence/gpu8_cleanup_20261228/`），之后需换本地/其它模型端点才能复跑。
