# run `demo_agent_fast_arm`：`--model-arm` 模型自主控臂第一轮（2026-12-28 03:27–03:32 CST，honest + headless）

对应需求 `REQUIREMENTS.md` R13 / J3–J5。命令（在 `mini-code-omni/docs/deploy`）：

```
python -X utf8 omni_agent_demo.py --headless --model-arm --out ..\evidence\honest_runs\demo_agent_fast_arm\evidence_full.json
```

> 运行环境：本地 8787 仿真页（`?view=fpv`）+ 9022 engine + 7501 客户端 + gpu8 sidecar `:9012`（`qwen3.8-flash-next` @ `:9007`，MM_SHORT 262144 ≈512px）；honest（odom 帧、无真值），载入 `run26_floor_gate/robot_memory.json`（地标 6 / 房间 6 / 扫描 160），任务「去厨房拿厨余垃圾袋丢进绿色厨余桶」，`--agent` 任务分解，任务预算 120 步 / 600 s。

## 结果（如实）

| 项 | 值 |
|---|---|
| 结果 | **`done=False` `binned=False`**，`held=['Food waste bag / 06']`，终态 L0 (−1.913, −5.787) yaw −190.5° |
| 用时 / 步数 | 295.6 s；任务阶段 120 步（`max_steps` 用满） |
| 模型调用 | 116 次 prompt；120 动作发出 / 120 执行，0 失败 / 0 无效输出 / 0 stale / 0 `repeat_stops` |
| 子任务 | 4/7：去厨房 ✓ → 找厨余垃圾袋 ✓ → **夹取 ✓**（第 33 步 `hold K 600` 夹住，`grip=0.48`，`held=['Food waste bag / 06']`）→ 去电梯口 ✓ → 乘电梯换层 ✗ → 找绿色厨余桶 ✗ → 投放 ✗；agent 200 次工具调用（`pick` / `ride_elevator` / `route_to` / `where_am_i`） |
| 机械臂 | **全部由模型输出**：`skills.log` 记录 `pick` 16 个 `model_action` + `stowed`（9 个 pick 动作 + 7 个收臂动作，`arm_log` 16 条） |

模型自己发出的臂动作（第 25–40 步，每步 1 个，全部 `by=model`）：
`hold E 1000` → `key 2` → `hold J 1800` → `key 3` → `hold K 1250` → `key 4` → `hold J 150` → `key 6` → `hold K 600`（第 33 步夹住，`grip=0.48`，`held=['Food waste bag / 06']`）→ 收臂 `key 2` → `hold K 1800` → `key 3` → `hold J 1260` → `key 4` → `hold K 160` → `hold Q 950`（第 40 步收臂完成 → 下一子任务）。
（与标定序列不同：`hold J 1260 / hold K 160 / hold Q 950` 是模型自己定的时长，标定为 `1280 / 160 / 780`；且没有 `hold K 20`。）

## 未完成原因（既有电梯问题，非模型控臂引入）

第 65 步到达电梯口 (−1.89, −5.53)，第 66 步起在电梯口前反复：
`hold W 4000 → hold W 1500 → hold S 1000 → hold W 2000 …`（步骤 66–120 共 55 步），位置在 z −6.6 ～ −5.5 之间来回，`ride_elevator` 一直 `pending` —— 监督器换层提示（`_floor_change_hint`）在此场景先让「开出轿厢」再进，模型照做后在电梯口来回；与 run13–run25 的电梯问题同源（`run26_floor_gate` 曾通过），**本轮未修**（只记录）。

## 文件

- `evidence_full.json`：完整证据（`model_arm=true`、`phases`、`records` 120 步、`supervisor.skills.log`、`supervisor.arm_log`、`memory`）。
- `evidence_full.jpg` / `evidence_full.map.txt` / `evidence_full.svg`：终态截图 / 记忆简报 / 平面图。
- `actions.txt`：从 `evidence_full.json` 提取的 120 步动作 + 遥测表。

> 说明：本目录保留了这次**未完成**的实测（如实归档），同日的 `demo_agent_fast_arm3/` 是修复后完成 `TASK 02` 的对照运行。
