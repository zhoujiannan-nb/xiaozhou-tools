# 任务分解 agent 与工具化子任务上下文（R10）

> 对应需求：`REQUIREMENTS.md` R10 / G1–G4。
> 代码：`docs/deploy/task_agent.py`（`TaskAgent`）、`docs/deploy/omni_robot_7501.py`（`--agent` / `--task`）、`docs/deploy/omni_agent_demo.py` + `start_agent_demo.bat`（一键演示）。
> 证据：`docs/evidence/task_agent/offline_test.json`、`docs/evidence/honest_runs/run8_agent/`、`docs/evidence/honest_runs/run26_floor_gate/`（F4 达成：honest 全流程 `done=True binned=True`）、`docs/evidence/honest_runs/demo_agent/`（一键演示实测）。

## 1. 目标

用户原话（R10）：执行新任务时「通过这个任务，找出它需要拼接的指令，然后这个指令会被注入到一个新的上下文的任务里面去……类似于 agent……通过调取工具或者是通过把压缩的信息给他展开来就能知道大概……结合现在的空间的一些传回的图，然后他要去进行操控」。

落地为三件事：

1. **G1 任务解析**：自然语言任务 → 有序子任务序列（`go_to` / `find_object` / `pick` / `ride_elevator` / `drop`），自动补齐隐含步骤。
2. **G2 工具集**：`list_rooms` / `where_am_i` / `route_to` / `describe_room` / `find_object` / `pick` / `drop` / `ride_elevator`，每个工具只返回**压缩信息**（短 dict / 一行文本），调用方按需展开。
3. **G3 子任务独立上下文**：每一步只把「当前子任务」需要的空间信息 + 技能提示注入模型；主上下文只保留一行任务进度（`任务进度 3/7：✓1.去厨房 ✓2.找厨余垃圾袋 ▶3.夹取厨余垃圾袋 ·4.去电梯口 …`）。

agent **不直接驱动机器人**：和 v6 监督器一样，它只产出文本提示，动作仍由模型自己输出（`hold/key/note/wait/done`），因此动作语言与硬件无关（真实机器人同样适用）。

## 2. 任务解析（G1）

`TaskAgent.parse(text)` 的规则（`task_agent.py` L111–L189）：

| 意图 | 触发词 | 例 |
|---|---|---|
| `go_to(place)` | 去/到/前往/走到/回到/抵达/进入/进 + 地点 | 去厨房 |
| `find_object(obj)` | 找/寻找/找到/寻/搜 + 物体 | 找厨余垃圾袋 |
| `pick(obj)` | 拿/夹/抓/取/捡/拾/夹起/拿起/抓起 + 物体 | 拿厨余垃圾袋 |
| `drop(obj)` | 丢/扔/投放/倒/放 + 物体 | 丢进绿色厨余桶 |
| `ride_elevator` | 乘/坐/搭电梯、下楼、上楼、换层、到1F、到一楼 | 乘电梯下楼 |

隐含步骤自动补齐：

- `pick(obj)` 前若没有 `find_object(obj)` → 插入 `find_object(obj)`；
- `drop(绿色厨余桶)` 时若当前预期楼层（`_expected_floor`）与桶所在楼层不同 → 插入 `go_to(电梯口)` + `ride_elevator`；
- `drop` 前若没有 `go_to(桶)` → 插入 `go_to(绿色厨余桶)`；
- 「把 X 扔/丢/放进 Y」把字句：`把厨余垃圾袋扔进绿色厨余桶` → `find_object(厨余垃圾袋) → pick(厨余垃圾袋) → go_to(电梯口) → ride_elevator → go_to(绿色厨余桶) → drop(绿色厨余桶)`。

实测（`docs/evidence/task_agent/offline_test.json`）：

| 输入 | 解析结果 |
|---|---|
| `去厨房拿厨余垃圾袋丢掉` | 7 个子任务：去厨房 → 找厨余垃圾袋 → 夹取厨余垃圾袋 → 去电梯口 → 乘电梯换层 → 去绿色厨余桶 → 投放绿色厨余桶 |
| `把厨余垃圾袋扔进绿色厨余桶` | 6 个子任务：找厨余垃圾袋 → 夹取厨余垃圾袋 → 去电梯口 → 乘电梯换层 → 去绿色厨余桶 → 投放绿色厨余桶 |
| `去客厅` | 1 个子任务：去客厅 |
| `乘电梯下楼` | 1 个子任务：乘电梯换层 |

## 3. 工具集（G2）

| 工具 | 返回（压缩） |
|---|---|
| `list_rooms()` | `[{id, floor, label, area_m2, landmarks, neighbors}]` |
| `where_am_i(pose)` | `{floor, x, z, yawDeg, room, room_label}` |
| `route_to(pose, target)` | `{found, routable, name, distance_m, text, via_unknown, legs}`（A* 路线；目标在未知区时 `allow_unknown` 回退） |
| `describe_room(room_id)` | `{id, floor, label, area_m2, centroid, landmarks, views, neighbors}` |
| `find_object(name, pose)` | `{name, floor, x, z, source, dist_m, rel_deg}` 或 `null` |
| `pick(obj)` / `drop(obj)` | 标定技能摘要 `{skill, object, floor, offset, yaw, steps}` |
| `ride_elevator(pose)` | `{floor, landmark:{x,z,yaw,source,verified}, dist_m, rel_deg}` |

每次调用都记录在 `agent.tool_calls`（最多 200 条），`summary()` 给出 `tools_used` 统计。离线自测（同一份 `offline_test.json`）在 run7 的 honest 空间记忆上调用全部 8 个工具：`list_rooms` 返回 4 个房间（含标签/地标/邻居），`where_am_i` 返回 `room=R1`，`route_to` 返回 A* 路线，`describe_room` 返回房间详情，`find_object` 返回「厨余垃圾袋」位置与方位，`pick`/`drop` 返回标定技能摘要，`ride_elevator` 返回候选电梯口（`verified=false`）。

## 4. 子任务独立上下文（G3）

`TaskAgent.context(pose, tel, sup)` 只拼当前子任务：

```
任务进度 3/7：✓1.去厨房 ✓2.找厨余垃圾袋 ▶3.夹取厨余垃圾袋 ·4.去电梯口 ·5.乘电梯换层 ·6.去绿色厨余桶 ·7.投放绿色厨余桶
【子任务 3/7】夹取「厨余垃圾袋」｜现在在 L0「厨房」(-2.00, -0.50)
【夹取位】…（路线/细对准，来自 sup._skill_hint）
```

- `go_to`：`where_am_i` + `route_to`（或「还没记到位置：先探索」+ `frontier_route`）；
- `find_object`：`find_object` + 路线；
- `pick` / `drop`：`pick`/`drop` 技能摘要 + 监督器的标定技能/细对准提示（`sup._skill_hint`）；
- `ride_elevator`：`ride_elevator` + 监督器的换层提示（`sup._floor_change_hint`）。

`TaskAgent.update(pose, tel)` 从遥测推进子任务指针（不依赖真值）：

| 子任务 | 完成条件 |
|---|---|
| `go_to(target)` | 到达该地标 ≤0.9 m，或所在房间标签 == target |
| `find_object(target)` | 记忆里已有该地标 |
| `pick` | `held` 非空或 `item.held=True`（注意 `tel.trash` 是仿真「丢垃圾任务已激活」状态，不是手持，不能用） |
| `ride_elevator` | 楼层号与进入该子任务时不同 |
| `drop` | `done=True` 或 `item.binned=True` |

监督器集成（`omni_robot_7501.py`）：`--agent` 开启；任务阶段 `sup.agent.start(task_text or "去厨房拿厨余垃圾袋丢进绿色厨余桶")`；`brief()` 在任务阶段直接返回 `agent.context(...) + 状态行`（不再注入整张地图/全部地标），主上下文只剩一行进度。探索阶段仍用普通简报（`explore_hint=True`）。

离线推进自测（`offline_test.json` → `progression`）：按 7 个子任务依次喂入合成遥测（到厨房 → 手持垃圾袋 → 到电梯口 → 楼层 L0→L1 → 到桶 → `done=True`），指针依次推进 `idx 0→2→3→4→5`，`go_to 厨房` 完成时连带完成 `find_object`（同一位置已在地标记忆里）。

## 5. 实测（G4）

### 5.1 离线自测

命令：

```powershell
python -X utf8 docs\deploy\task_agent.py --memory build\omni\robot_memory_headless_honest.json --task "去厨房拿厨余垃圾袋丢掉" --pose=-2.0,-0.5,0
python -X utf8 <test_task_agent.py>   # 解析 4 条任务 + 8 个工具 + 推进自测 → docs/evidence/task_agent/offline_test.json
```

结果：解析 4/4 正确；8 个工具全部可用；推进自测按预期前进（`go_to 绿色厨余桶` 因记忆里还没有桶地标而停住，符合「没记到就先探索」的设计）。

### 5.2 真机/仿真全流程（`--agent`）

命令（honest 去真值化 + `--agent`，探索 80 步预算 + 任务 120 步预算）：

```powershell
python -X utf8 docs\deploy\omni_robot_7501.py --headless --honest --fresh --agent ^
  --max-explore-steps 80 --max-task-steps 120 ^
  --out docs\evidence\honest_runs\run8_agent\evidence_full.json
```

#### run8 v1（`docs/evidence/honest_runs/run8_agent/v1/`）

| 项 | 结果 |
|---|---|
| 任务解析 | 「去厨房拿厨余垃圾袋丢进绿色厨余桶」→ 7 个子任务：去厨房 → 找厨余垃圾袋 → 夹取厨余垃圾袋 → 去电梯口 → 乘电梯换层 → 去绿色厨余桶 → 投放绿色厨余桶 |
| 探索阶段 | 80 步 / 254.1 s（max_steps），L0 自由 38.3 m²、已探明 63.6 m²、扫描 402 次 |
| 任务阶段 | 120 步 / 416.7 s（max_steps），总 671.6 s |
| 子任务推进 | **4/7**：去厨房 ✓（(-0.20, 0.57) 房间标签=厨房）→ 找厨余垃圾袋 ✓ → **夹取厨余垃圾袋 ✓**（(-3.44, 0.36)，`held=['Food waste bag / 06']`，标定 pick 技能 17 步全部执行）→ 去电梯口 ✓（(-0.94, 0.95)）→ 乘电梯换层 ✗（停在 pending） |
| 工具调用 | 200 次（`route_to` / `where_am_i` / `ride_elevator`） |
| 动作统计 | 203 次模型调用、200 动作全部执行、0 失败 / 0 无效输出 / 0 stale |
| 终态 | `done=False binned=False`，`held=['Food waste bag / 06']`，L0 (3.68, -2.42) |
| 未完成原因 | 模型把「电梯口」记在 (-0.88, 0.86)（实际电梯口在 odom (-1.7, -5.1) 附近），agent 认为「去电梯口」已完成，之后 60 步一直带着垃圾袋在客厅/厨房找电梯；`_elev_try` 两次乘梯未换层后把该候选标 bad，但任务预算已用完 |
| 附带发现 | `context_timeouts=135/203`：honest 模式下 `refresh()+brief()` 超过 sidecar 1.5 s 拉取超时，模型约 2/3 的步数用的是**旧简报**（非 honest run14 为 0 次超时）→ 已按 R12 P0 实现「context 主动推送」（见 §5.2 v2） |

结论：**任务分解 agent 在去真值化模式下可用**——解析、子任务上下文注入、工具调用、进度推进都按设计工作，并且**首次在 honest 模式完成夹取**（`held=['Food waste bag / 06']`）；卡点在视觉语义（电梯口位置）而不是 agent 本身。

#### run8 v2（`docs/evidence/honest_runs/run8_agent/`，含 R12 P0「context 主动推送」）

#### run8 v2（`docs/evidence/honest_runs/run8_agent/`，含 R12 P0「context 主动推送」）

| 项 | 结果 |
|---|---|
| 探索阶段 | 80 步 / 216.3 s（max_steps），L0 自由 33.2 m²、已探明 51.9 m²、扫描 368 次 |
| 任务阶段 | 120 步 / 406.7 s（max_steps），总 626.5 s |
| 子任务推进 | **4/7**：去厨房 ✓（(-0.46, 0.94)）→ 找厨余垃圾袋 ✓ → **夹取厨余垃圾袋 ✓**（(-3.34, 0.39)，`held=['Food waste bag / 06']`，标定 pick 技能 10 步完成）→ 去电梯口 ✓（(-0.66, 1.06)）→ 乘电梯换层 ✗ |
| 工具调用 | 200 次（`where_am_i` / `ride_elevator`） |
| 动作统计 | 202 次模型调用、200 动作全部执行、0 失败 / 0 无效输出 / 0 stale |
| 终态 | `done=False binned=False`，`held=['Food waste bag / 06']`，L0 (2.71, -3.77) |
| 电梯验证机制 | 候选电梯口 (-0.07, 0.79) 尝试乘梯 2 次未换层 → `mark_landmark_bad` 标坏；之后模型再 `note 电梯口` 不会复活坏地标（`note_landmark` 对 bad 地标只认 `elevator_ride`） |
| 失败原因 | 探索 80 步没有走到南侧走廊/电梯厅（ASCII 图 z≈-4.5..-7 仍为 `?`）；模型把「电梯口」记在客厅 (-0.07, 0.79)，标坏后 agent 正确回退为「还没记下电梯口：先探索找电梯门」+ 探索路线，但剩余 ~70 步在公寓东侧打转，预算耗尽 |
| context 超时 | `context_timeouts=128/202`（v1 为 135/203）：超时计数的是 sidecar 的 `context_request` 拉取握手；主动推送已在 `handle_steps` 之后立即发出（无 seq），sidecar 的 `_robot_context` 在它发请求前就已更新，所以模型拿到的仍是新简报。超时根因是 `_honest_read` 对每个页面采样做一次 scan matching（~21 ms/样本，8 fps × ~3 s/步 ≈ 24 样本 ≈ 0.5 s/次读取） |

结论（v1+v2 一致）：**任务分解 agent 在去真值化模式下可用**——解析、子任务上下文、工具调用、进度推进都按设计工作，honest 模式两次都成功夹起厨余垃圾袋；未完成全流程的卡点是**探索覆盖不到电梯厅 + 模型视觉认不出电梯口**，不是 agent 逻辑。

### 5.3 run15–run19（R9.4 视觉伺服 + R9.5 电梯对准 + R9.6 检测器提示 + R9.7 候选验证）

#### run15（`docs/evidence/honest_runs/run15_odom_fix/`）

| 项 | 结果 |
|---|---|
| 探索 / 任务 | 探索 80 步 / 179.6 s；任务 120 步 / 145.2 s |
| pick | 17/17 技能跑了 3 次均未夹住：odom 漂移 0.2–0.3 m，机器人按 odom 标定位姿到达时实际偏差超出技能 ~0.10 m / 12° 容差 |
| 子任务 | 3/7（夹取 pending），200 次工具调用 |
| 终态 | `done=False binned=False held=[] L0 (-3.08, 0.56)`；「电梯口」记在 (-0.94,-2.6)（真实门 odom ≈(-1.7,-6.5)） |

#### R9.4 视觉伺服（`_visual_servo` + `_skill_hint`）

- 根因：旧伺服返回 `"far"` 后按 odom 目标点转向，目标在身后时转 180° → 物体离开 ±40° 检测 FOV → 回退陈旧地标判「已到位」→ 再转回 180° → 死循环；且 `yaw_err = bearing - bearing_des` 把位置误差误当朝向误差。
- 修复：纯机器人系误差 `(ef, el)`（不按 dpsi 旋转）；前向 `hold W/S`；横向 3 行批 `hold A/D 950 → hold W <ms> → hold D/A 950`（±40° FOV 下转 90° 会丢目标，整批一次输出、批后重算简报）；`aligned` 仅要求物体在机器人系标定点 `(fwd_des=0.387, left_des=0.151)`（机械臂在机器人系内固定点取物，底盘朝向无关）；`held` 分支与 skill 启动改用 `pose0` / 0.15 m 容差。
- 离线验证 `test_servo.py` 7/7 通过：baseline 1 步、too_close_0.25 4 步、too_far_0.25 2 步、lateral_0.20 2 步、yaw_+15 2 步、yaw_-15 4 步、combo 3 步，全部 `held=['Food waste bag / 06'] grip=0.52`。

#### run16（`docs/evidence/honest_runs/run16_servo/`，R9.4 实测）

| 项 | 结果 |
|---|---|
| 探索 | 80 步 / 147.4 s（max_steps），L0 已探明 74.83 m²、5 房间 6 边、205 次扫描 |
| 任务 | 120 步 / 281.0 s（max_steps） |
| 子任务 | **4/7**：去厨房 ✓ → 找厨余垃圾袋 ✓ → **夹取厨余垃圾袋 ✓**（(-2.98, 0.67)，`held=['Food waste bag / 06']`）→ 去电梯口 ✓ → 乘电梯换层 pending |
| pick 过程 | 第 11–13 步 3 行横向批 `hold D 950 → hold W 230 → hold A 950` 对准；第 14–23 步技能 10/17 `hold K 580` 夹住；第 24–25 步 11–12/17 |
| 动作统计 | 138 次模型调用、201 动作 200 执行、0 失败 / 0 无效 / 0 stale；`context_timeouts` 未再出现（`context_stale=0`） |
| 终态 | `done=False binned=False held=['Food waste bag / 06'] L0 (8.98, -2.72)` |
| 未完成原因 | 模型把「电梯口」记在客厅/厨房/东侧房间（错误候选，`_elev_try` 两次失败后标坏）；唯一靠谱的候选 (-1.30,-3.56) 朝南（真实门在 2.9 m 外）在 `hold W 4000` 两次后因机器人停在电梯走廊东侧 0.1 m 处被墙挡住，旧 `_elev_try` 以「离开 >1.2 m」误判为失败并标坏；之后模型在公寓东侧打转 |
| 附带发现 | 第 23 步夹住后 agent 立即把「夹取」标 done、切到 `go_to 电梯口`，`context()` 的 go_to 分支不调 `_skill_hint`，模型第 26 步直接按路线开走，pick 13–17 步收臂被跳过（仿真里袋子仍 held，真机上等于伸着机械臂行驶） |

#### R9.5 电梯对准（`_door_shift_hint` + `_elev_try` + 收臂提示）

- `_door_shift_hint`：在电梯口（`near_door and dyaw<=25°`）先按地图检查沿入口朝向 1.2 m 内、±0.3 m 车体宽度是否可通行；被挡则找左/右 0.4–0.8 m 的可行横向偏移，输出 3 行批「转 90° → 前进偏移 → 转回」，下一步再 `hold W 4000` 进轿厢。
- `_elev_try`：候选电梯口是「看到电梯的位置」（机器人当时位姿），轿厢在入口朝向 pyaw 更远处；沿 pyaw 前进算接近不算失败；只有「开过电梯口（along>4.5）」「离开门朝向（along<-0.5 或 lateral>1.2）」「在电梯口被挡住（已试过横向偏移）」才计失败，2 次后标坏。
- `task_agent.context()`：`held` 且 pick 技能未走完时，在 go_to/ride_elevator 等子任务里继续提示剩余收臂步骤（`_skill_hint` 的 held 分支）。
- 离线验证：`test_elev_shift.py`（在 run16 记忆上）step60 输出 `hold A 950 / hold W 890 / hold D 950`，平移后前方畅通；`test_stow_hint.py` 验证 go_to 上下文含 `hold K 2020 / key 3 / hold J 1280`。

#### run17（`docs/evidence/honest_runs/run17_elev_shift/`，R9.5 实测）

| 项 | 结果 |
|---|---|
| 探索 | 80 步 / 169.7 s（max_steps），L0 已探明 80.03 m²、L1 63.09 m²、5 房间 5 边；**探索中乘梯 3 次**（L0→L1→L0→L1） |
| 任务 | 120 步 / 298.6 s（max_steps） |
| 电梯口 | **模型自己找到并乘梯验证**：`电梯口 L0 (-2.29,-5.91) source=elevator_ride obs=10`、`L1 (-0.15,0.59) source=elevator_ride obs=7`；任务第 5 步乘梯 L1→L0 回公寓层 |
| 子任务 | **1/7**：去厨房 ✓（(-1.55,-2.18)）→ 找厨余垃圾袋 pending |
| 未完成原因 | **厨余垃圾袋地标没记上**：探索第 12 步机器人距袋 1.49 m、袋在检测器 ±40° FOV 内（rel -24°）但模型没 note；第 15 步模型在 rel 114° 时 note 厨余垃圾袋 → 检测器拒绝。任务阶段模型在公寓东侧反复 note 厨余垃圾袋（均被拒），从未回西侧厨房 |
| 终态 | `done=False binned=False held=[] L0 (4.94, -3.25)`；156 次模型调用、201 动作 200 执行、0 失败 / 0 无效 |

#### R9.6 检测器主动提示（`_detector_note_line`）

- 根因：模型视觉不可靠——袋在相机 FOV 内时不 note，不在 FOV 时乱 note（被检测器拒绝）。
- 修复：honest 模式下，相机检测器当前看到「厨余垃圾袋」/「绿色厨余桶」且该层未记录（或记录位置距检测位置 >1.0 m）时，简报直接给出「【相机检测】正看到「厨余垃圾袋」（前方 X m、左 Y m）：本步只输出 note 厨余垃圾袋」；agent 路径插在子任务上下文之后、探索路径加入 remind。
- 离线验证：`test_det_note.py` 5 例通过（未记录→提示、同位置已记录→不提示、记录偏 1.5 m→再提示、检测不到→不提示、非 honest→不提示）。

#### run18（`docs/evidence/honest_runs/run18_det_note/`，R9.6 实测）

| 项 | 结果 |
|---|---|
| 探索 | 80 步 / 164.6 s（max_steps），L0 已探明 44.96 m²、5 房间 5 边；探索中到过南侧 (-1.41,-4.85) 但模型又折返厨房，未到电梯走廊 |
| 任务 | 120 步 / 382.0 s（max_steps） |
| 检测器提示 | **R9.6 生效**：探索第 4/10/53 步检测器看到厨余垃圾袋 → 模型 note 被接受，`厨余垃圾袋 L0 (-3.30,0.31) source=model_vision+detector obs=3` |
| pick | **17/17 完整走完含收臂**（R9.5 收臂提示生效）：第 10 步 `hold K 580` 夹住 `held=['Food waste bag / 06']`，第 11–17 步 `hold Q 780 → key 2 → hold K 2020 → key 3 → hold J 1280 → key 4 → hold K 160` |
| 子任务 | **4/7**：去厨房 ✓ → 找厨余垃圾袋 ✓ → 夹取 ✓ → 去电梯口 ✓ → 乘电梯换层 pending |
| 未完成原因 | 模型把「电梯口」记在厨房西北角 (-3.51,0.78)（错误候选）；机器人到 (-3.83,0.99) 被墙挡住（along=0.38 < 0.4，地图无可行横向偏移、`_door_shift_hint` 返回 None），旧 `_elev_try` 的「被挡」条件要求 `along>=0.4 且 shift>=1` 永不成立 → 候选一直没被标坏；任务第 26–120 步在角落反复 `hold W 2000/4000`、`hold S 450`、转向（脱困 5 次） |
| 附带发现 | pick 走完后 `_skill_hint` 的 held 分支落到 drop 分支，简报重复输出两条【换层】且「（手里已夹住垃圾袋…）」后没有动作 |
| 终态 | `done=False binned=False held=['Food waste bag / 06'] L0 (-3.85, 0.96)`；147 次模型调用、201 动作 200 执行、0 失败 / 0 无效 |

#### R9.7 候选电梯口被挡判定 + 重复提示修复

- `_elev_try` 被挡判定：改为「W 动作且 moved<0.06 且（along>=0.15 或 dd<=1.0）」即计一次失败（不再要求 `shift>=1`）；横向位移 `dlat>0.15 m` 才重置计数（后退 `hold S` 不重置）。run18 的错误候选在 2 次被挡后即标坏并从 `find_landmark` 隐藏，简报改为「还没记下电梯口…探索路线」；run16 的好候选 1.5 m 前进 + 被挡 1 次 + 横向平移重置 + 换层清空，不误标坏。
- `_skill_hint`：pick 序列已走完（17/17）时清空 skill 并返回 `[]`，不再落到 drop 分支。
- 离线验证：`test_r97.py` 通过（pick-complete 返回 `[]`；run18 错误候选 2 次被挡标坏；run16 好候选不被误标坏）。

#### run19（`docs/evidence/honest_runs/run19_elev_verify/`，R9.7 实测）

| 项 | 结果 |
|---|---|
| 探索 | 80 步 / 159.4 s（max_steps），L0 已探明 71.09 m²、3 房间 1 边；未记下电梯口 |
| 任务 | 120 步 / 293.9 s（max_steps） |
| 地标 | `厨余垃圾袋 L0 (-3.79,0.06) source=model_vision+detector obs=2`、`厨房 L0 (1.88,-0.75)`（东侧房间被模型误标厨房） |
| 子任务 | **2/7**：去厨房 ✓（room label 捷径，东侧房间误标）、找厨余垃圾袋 ✓ → 夹取 pending |
| 未完成原因 | 机器人在东侧房间被挡（地图把 0.6 m 窄口/家具当可通行，A* 在 clearance 3 放行），模型循环「`hold W` 被挡 → 转 45° → 转回 → `hold W` 被挡」，转向把 `stuck_n` 清零导致脱困从未触发，任务第 40–120 步困在东侧房间 |
| 终态 | `done=False binned=False held=[] L0 (4.03,-3.35)`；106 次模型调用、202 动作 200 执行、0 失败 / 0 无效 |

#### R9.8 前进被挡计数 + 前方绕行区

- 根因：`_stuck_check` 只在「没位移且没转向」时计数，模型用「转 45° → 转回」把计数清零；且被挡时 `add_avoid` 标的是机器人当前位置而不是前方被挡处。
- 修复：`handle_steps` 记录 `_last_key`；`_stuck_check` 单独统计「W 动作且位移 <0.06 m」的连续被挡次数 `blocked_n`（转向不重置，真实位移 ≥0.06 m 才重置）；`blocked_n>=2` 时把前方 0.5 m、半径 0.45 m 标为 60 s 临时绕行区（`add_avoid`）并附加脱困 `hold S 450`。
- 离线验证：`test_r98.py` 通过（W 被挡→转 45°→转回→W 被挡 → 触发脱困 + 前方绕行区；真实位移后计数清零）。

#### run20（`docs/evidence/honest_runs/run20_stuck_avoid/`，R9.8 实测）

| 项 | 结果 |
|---|---|
| 探索 | 80 步 / 173.5 s（max_steps），L0 + L1 均建图（L1 已探明 89.46 m²、7 房间 8 边）；**模型自己找到电梯并乘梯 L0→L1**（第 28/29 步，`电梯口 L0 (-1.69,-6.40)` → L1 `(0,0)`） |
| 任务 | 120 步 / 134.1 s（max_steps），**120 步全部 `wait`**，机器人停在 L1 (0.21, 0.86) yaw 157.5 未动 |
| 地标 | `厨余垃圾袋 L0 (-3.24,0.20) model_vision+detector obs=1`、`厨房 L0 (-0.44,0.92)`、`电梯口 L0 (-1.69,-6.40) elevator_ride obs=2`、`电梯口 L1 (0.22,0.80) elevator_ride obs=6`（**被模型 note 从轿厢中心 (0,0) 拖到门口**）、`绿色厨余桶 L1 (-7.06,2.23) model_vision+detector obs=1` |
| 子任务 | **1/7**（去厨房 pending） |
| 未完成原因 | 探索中模型多次 `note 电梯口`（第 31/47/68/74/79 步，source=model_vision），`note_landmark` 把 `elevator_ride` 锚点按观测次数平均，从轿厢中心 (0,0) 拖到 (0.22,0.80)；任务开始时机器人恰在 (0.21,0.86)（距该地标 0.06 m），旧 `_floor_change_hint` 的 `d_door<=0.25 && elevator_ride → wait` 分支误判「已在轿厢内」，简报连续 120 步要求 `wait`，而电梯实际 `phase=idle`（机器人离轿厢中心 0.88 m，不在触发区） |
| 终态 | `done=False binned=False held=[] L1 (0.206,0.857)`；162 次模型调用、201 动作 200 执行、0 失败 / 0 无效 |

#### R9.9 电梯锚点不被拖拽 + 轿厢内 idle 判定

- 根因 1：`note_landmark` 对 `d<=1.2 m` 的重复观测一律按次数平均，`elevator_ride`（轿厢中心）锚点被模型在门口/走廊的 `note 电梯口` 拖走 0.83 m → 简报误判机器人在轿厢内。
- 根因 2：`_floor_change_hint` 在 `d_door<=0.25` 时无条件输出 `wait`，不看电梯 `phase`；而电梯到达后 `needExit=true`，必须**先离开轿厢区再进入**才会再次运行，机器人站在中心只会一直等。
- 修复：
  - `spatial_memory.note_landmark`：强锚点（`elevator_ride` / `detector` / `model_vision+detector`）在 `d<=1.2 m` 时不被裸 `model_vision` note 平均（只累加 observations / `position_spread_m`）；`d>1.2 m` 记入 `guesses`；`elevator_ride` 的 yaw 不被 `model_vision` 覆盖。
  - `_floor_change_hint`：轿厢中心（`d_door<=0.25 && src=="elevator_ride"`）先看 `last_tel["phase"]`：`closing/moving/opening` → `wait`；`idle` → 按地标 yaw（= 出轿厢朝向）先转向（`|d_out|>25°` 时 `hold A/D`），再 `hold W 1500` 开出轿厢、下一步再开回来；未知 phase → `wait`。
  - `_on_floor_change`：`电梯口` 地标 yaw 统一存「出轿厢朝向」——旧层 = 进轿厢朝向 + 180°，新层 = 到达朝向（已朝外）。
- 离线验证：`test_r99.py` 通过（锚点不被拖拽；门口差 36° → 转向提示；面向轿厢 → `hold W 4000`；中心 idle → `hold W 1500`；closing/moving/opening → `wait`；面向轿厢内 → 转 180°；未知 phase → `wait`；L0 出轿厢朝向 = 进轿厢 + 180°）。

#### run21（`docs/evidence/honest_runs/run21_elev_idle/`，R9.9 实测）

| 项 | 结果 |
|---|---|
| 探索 | 80 步 / 170.3 s（max_steps），L0 已探明 49.1 m² + L1 122.44 m²（东侧）、5 房间 6 边；**模型自己乘梯 L0→L1→L0**（第 59–69 步，`电梯口 L0 (-1.95,-6.55)`、`L1 (0.01,0.28)` 均 `elevator_ride`） |
| 任务 | 120 步 / 265.0 s（max_steps）；**5/7 子任务完成**：去厨房 ✓ → 找厨余垃圾袋 ✓ → **夹取 ✓**（第 27 步 `hold K 580` 夹住 `held=['Food waste bag / 06']`，pick 17/17 含收臂）→ 去电梯口 ✓ → **乘电梯换层 ✓**（第 47 步 `hold W 1500` 进轿厢，第 48 步 `wait`（moving），第 49 步 `hold A 230`（opening，被锁吞掉），第 50 步 `hold W 2200` 出轿厢到 L1 (-0.03,1.46)） |
| 地标 | `厨余垃圾袋 L0 (-3.26,0.09) model_vision+detector obs=2`、`厨房 L0 (-3.13,0.73) model_vision obs=4`、`电梯口 L0 (-1.96,-6.57) elevator_ride obs=5`、`电梯口 L1 (0.01,0.28) elevator_ride obs=3`；**无「绿色厨余桶」** |
| 未完成原因 | ① 探索阶段在 L1 只待了 7 步（第 61–67 步）就按「通行建议 去电梯口」回了 L0（没跟「探索建议」去未探明区），L1 的绿色厨余桶没被看到；② 任务阶段到 L1 后 72 步探索东侧（x 0→9.8、z −0.9→5.8），从未往西（x<0，桶在 (-7.06,2.23) 一带）；③ 其中约 30 步浪费在原地转向——`task_agent._frontier_text` 每步重新选最近前沿，两个分数接近的候选随朝向互换（第 73–78 步简报交替「左转19°/右转42°/左转41°/右转40°/左转124°/右转76°」） |
| 终态 | `done=False binned=False held=['Food waste bag / 06'] L1 (5.394,-0.428)`；141 次模型调用、201 动作 200 执行、0 失败 / 0 无效 |

#### R9.10 任务阶段前沿目标粘性（`task_agent._frontier_text`）

- 根因：`_frontier_text` 每步调用 `hm.frontier_route(pose)` 不带 `prefer_target`，最近前沿在两个分数接近的候选间随地图更新/朝向互换 → 机器人在原地反复左右转（run21 第 73–78 步 6 步原地转，L1 72 步里约 30 步是转向）。
- 修复：`TaskAgent` 记录 `_fr_target` / `_fr_state`；`_frontier_text` 把上次目标作为 `prefer_target` 传入（`frontier_route` 已有粘性逻辑：0.6 m 内保留）；到达目标（≤0.85 m）→ `mark_frontier_done` 并换下一个；原地 0.45 m 内连续 ≥4 次简报且 ≥12 s 无进展 → 放弃该目标（`mark_frontier_done`）换下一个；`start()` 重置。
- 离线验证：`test_r910.py` 通过（run21 记忆 (4.96,0.97) 连续 6 个朝向 → 目标恒为 (4.95,2.25)；到达 ≤0.85 m → 标 done 并换新目标；原地 4 次/12 s → 放弃）。

#### run22（`docs/evidence/honest_runs/run22_sticky_frontier/`，R9.10 实测）

| 项 | 结果 |
|---|---|
| 探索 | 80 步 / 220.1 s（max_steps），L0 50.56 m² + L1 92.3 m²（R9 电梯厅 72.9 m²）；**模型自己乘梯 L0→L1→L0**（第 47–50 步） |
| 任务 | 120 步 / 280.3 s（max_steps）；**5/7 子任务完成**：去厨房 ✓ → 找厨余垃圾袋 ✓ → **夹取 ✓**（第 29 步 `hold K 580` 夹住 `held=['Food waste bag / 06']`，pick 17/17 含收臂）→ 去电梯口 ✓ → **乘电梯换层 ✓**（第 47 步 `hold W 4000` → opening → L1；第 48 步 `hold W 1800` 出轿厢到 (-0.02,1.32)） |
| 地标 | `厨余垃圾袋 L0 (-3.27,0.15) model_vision+detector obs=2`、`厨房 L0 (-0.52,1.02) obs=2`、`电梯口 L0 (-1.68,-6.41) elevator_ride obs=7`、`电梯口 L1 (-0.02,0.33) elevator_ride obs=3`、**`绿色厨余桶 L1 (-7.02,2.97) model_vision+detector obs=2 steps=[64,81]`**（R9.10 生效：机器人从电梯向西探索，第 64 步检测器看到桶（前方 4.6 m、左 -1.2 m）→ note 成功） |
| 未完成原因 | ① **go_to 目标点选错**：`绿色厨余桶` 地标记在桶中心 (-7.02,2.97)，而桶本身是障碍（激光只扫到桶外壁，桶内 0.83 m² 是 UNKNOWN 小口袋）→ `route()` 用已知 FREE 格从第 80–120 步全部 `routable=False`；`tool_route_to` 回退 `allow_unknown=True` 后路线从桶与桶之间的缝隙钻进桶内（如 (-3.73,4.06)→(-3.75,3.05)→(-4.45,2.95)→(-5.05,2.65)→(-7.02,2.97)），机器人照走被挡 → `_stuck_check` 3 次 `hold S 450` + `add_avoid`，在 (-7.84,2.15)/(-7.77,2.15) 振荡约 10 步，又被 allow_unknown 路线带去东侧长绕行（第 100–106 步 x -6.04→-2.08）再折返，120 步耗尽；② 第 119 步简报误报「绿色厨余桶」还没记到位置：`context()` 的 else 分支在地标存在但不可路由时也输出该句；③ 实际投放位 = 桶 + offset [0.299,1.044] = (-6.72,4.02)（朝 yaw 180°），`route(pose, 投放位)` 在 run22 各姿态下全部 `routable=True`（终态约 3.0 m 直线），但 go_to 从未路由到它 |
| 终态 | `done=False binned=False held=['Food waste bag / 06'] L1 (-3.727, 4.06) yaw -9.0`；142 次模型调用、201 动作 200 执行、0 失败 / 0 无效 / 0 repeat_block |

#### R9.11 go_to 物体地标路由到技能接近位 + allow_unknown 小口袋保护 + 地标存在但不可路由的诚实提示

- 根因 1：物体地标记在物体中心（桶内），go_to 直接路由到中心 → 不可达；`allow_unknown` 回退把路线带进桶内/缝隙。
- 根因 2：go_to 完成判定 `hypot(pose - 地标) <= 0.9`，而投放位距桶中心 1.09 m（桶深 1.03 m），即使走到投放位也不会完成 go_to。
- 根因 3：`context()` 的 else 分支把「地标存在但不可路由」也说成「还没记到位置」。
- 修复：
  - `SKILLS_HONEST` 增加 `landmark` 字段（pick→厨余垃圾袋，drop→绿色厨余桶）；`TaskAgent._skill_for_landmark` / `_approach_pose` 用 `地标 + offset` 算接近位（投放位 (-6.72,4.02) yaw 180°）。
  - `TaskAgent.context()` go_to：目标有技能时先路由到接近位（输出「地标在 (x,z)；投放位在 (ax,az) 朝 yaw…（物体本身是障碍，走到投放位即可）」+ 路线），接近位不可路由再退回地标路由。
  - `TaskAgent.update()` go_to：除 `<=0.9 m` 到地标外，到达接近位 `<=0.8 m` 也算完成（随后 drop 子任务用视觉伺服对准）。
  - `spatial_memory.FloorGrid.unknown_component_size()` + `route(allow_unknown=True)`：目标格是 UNKNOWN 且其 UNKNOWN 连通块 < 250 格（2.5 m²）时拒绝走未知区（桶内 83 格；真正未探明区域数千格不受影响）。
  - `context()` go_to：地标在本层但不可路由 → 「「X」记在 (x, z)，但地图上还没有可通行路径（入口未探明或被挡）：先探索过去」+ 探索路线。
- 离线验证：`test_r911.py` 通过（run22 终态记忆：桶中心 allow_unknown 被拒；go_to 简报给出投放位 (-6.72,4.02) 路线「约3.0m：右转82°≈hold D 870 → 前进3.0m≈hold W 6640」；到达投放位 → go_to 完成并切到 drop；无技能时输出「记在 (-7.02,2.97)…还没有可通行路径」；清空 L1 外围后 allow_unknown 仍可路由到远处目标）。

#### run23（`docs/evidence/honest_runs/run23_approach_pose/`，R9.11 验证未覆盖：没找到桶）

| 项 | 结果 |
|---|---|
| 探索 | 80 步 / 157.3 s（max_steps），L0 49.47 m² + L1 121.92 m²；第 63–65 步乘梯到 L1，只待了 8 步（第 73 步在 (-0.10,0.45) 原地转向时被电梯带回 L0：该点距轿厢中心仅 0.46 m，odom 漂移下已在触发区内） |
| 任务 | 120 步 / 254.9 s（max_steps）；**5/7 子任务完成**：去厨房 ✓ → 找厨余垃圾袋 ✓ → 夹取 ✓（`held=['Food waste bag / 06']`）→ 去电梯口 ✓ → 乘电梯换层 ✓（第 60 步到 L1 (-0.10,0.45)） |
| 地标 | `厨余垃圾袋 L0 (-3.29,0.36) model_vision+detector obs=4`、`厨房 L0 (-0.77,1.02)`、`电梯口 L0 (-2.20,-5.64) elevator_ride obs=5`、`电梯口 L1 (-0.04,0.18) elevator_ride obs=5`、`餐桌 L0 (-2.15,-0.29)`；**无「绿色厨余桶」** |
| 未完成原因 | ① 探索阶段到 L1 太晚（第 65 步）且被电梯带回 L0，L1 西侧（桶在 odom x≈-7）没探；② 任务阶段到 L1 后（第 60 步）`frontier_route` 最近前沿在东侧（(2.6,2.0) 4.0 m）→ 第 62–97 步一路向东探到 x=9.8（L1 北厅在 odom 里向东延伸很远），第 98–120 步才折返向西，到 x=2.06 步数耗尽；③ 全程没进过 x<0 的 L1 区域 → 检测器从未看到桶，R9.11 的 go_to 接近位逻辑没被触发 |
| 终态 | `done=False binned=False held=['Food waste bag / 06'] L1 (2.063, 3.335)`；142 次模型调用、201 动作 200 执行、0 失败 / 0 无效 / 0 repeat_block |

#### R9.12 找目标时的「远前沿扫层」（`frontier_route(prefer_far=True)`）

- 根因：`frontier_route` 按「最近」排序（`score = d - 0.02*sqrt(sz)` / `d - 0.5*min(dt,2)`），机器人沿已探明区域的边界以 ~1.2 m 小步挪动；run23 的 L1 北厅 20 m × 6 m，60 步只扫完东半边，步数耗尽时还在折返路上。
- 修复：`HomeMap.frontier_route(..., prefer_far=True)` 把候选按 `(-min(d, FAR_CAP=10.0), 原分数)` 排序——优先去最远的未探明候选（≥10 m 时用原分数打破平局，避免两端来回摆）；`task_agent._frontier_text`（任务阶段找未记录地标）、`omni_robot_7501._skill_hint` 的「找%s」分支、`spatial_memory.brief` 的探索建议都传 `prefer_far=True`。远前沿给出多段长路线（模型按「请一次输出前 2 行」批量执行），机器人一趟穿过整层，沿途激光/相机扫过所有物体，下一趟再扫另一端。
- 离线验证：`test_r912.py` 通过（run23 终态记忆：从 (2.06,3.33) 最近前沿 1.2 m / 远前沿 10.1 m；agent `_frontier_text` 取远目标且粘性保持；合成 20 m 大厅：近前沿 1.5 m / 远前沿 7.5 m 到另一端）。
- run24（`docs/evidence/honest_runs/run24_far_sweep/`，R9.12 实测）：

| 项 | 结果 |
|---|---|
| 探索 | 80 步 / 157 次模型调用、201 动作 201 执行、0 失败 / 0 无效 / 0 repeat_block；L0 42.72 m² + L1 143.96 m²（run23 121.92）；**第 50 步乘梯到 L1**（run23 第 63 步），L1 第 57 步 `hold W 15130` 一趟到西端 (-5.045,4.832)、第 59 步 `hold W 20000` 到 (2.92,3.73)，第 80 步结束于 (3.626,1.599) |
| 地标 | `厨房 L0 (-1.115,-2.454) obs=3`、`厨余垃圾袋 L0 (-3.481,-0.019) model_vision+detector obs=1`、`电梯口 L0 (-1.87,-6.447) obs=2`、`电梯口 L1 (0,0) obs=3`；**无「绿色厨余桶」**（第 73 步模型在 (-1.04,1.41) yaw 649 主动 note，但桶距 6.0 m > `detect_max_dist=5.0` → 检测器门控拒绝） |
| 任务 | 120 步 / 0/7 子任务（探索结束时机器人在 L1，任务第 1 步起要回 L0 厨房 → 先去电梯口）：第 6 步到 odom (-0.32,0.75) 后 120 步全卡死（`hold W 4000/2250/2000` 被拒 + `hold S 450` 后退再顶回 + 原地转向），终态 `held=[] done=False binned=False L1 (-0.281,0.714) yaw 878.1` |
| 根因 | **L1 odom 漂移约 1.96 m**：终态 odom (-0.281,0.714)，sim 真值 (5.046,6.498) → L1 odom 帧 (1.551,1.418)；机器人实际卡在北厅箱体 `de(6.1,5.82,.91,.38)`（odom 帧 (2.605,0.74)）角上（碰撞半径 0.33 m 内整步被拒、无滑动），odom 却以为在电梯口。回放实验（`exp_replay24.py`，确定性 `stepSim`）显示：北厅沿 x 长直线行驶（第 59 步 `hold W 20000`，轮式里程 9.0 m 与真值一致）时 `ScanOdom` 扫描匹配被平行墙「孔径问题」拉回约 1.2 m（每 32 ms 样本约 -2 mm，20 s 累积），run24 多次长直线（第 59/65/75/77/79 步）累积成 ~1.8 m x 漂移 |

#### R9.13 状态层 + 语义层 + 任务层修复（run24 根因）

- **状态层：ScanOdom 扫描匹配先验加强**（`robot_backend.py` `ScanOdom.__init__` 默认 `reg` 0.12 → 0.40）。
  - 根因：平行墙走廊/大厅里扫描匹配沿行进方向几乎无约束（score 平坦），`reg=0.12` 的弱先验压不住噪声，最优解被拉向预测后方 → 长直线系统性少计（run24 北厅沿 x 20 s 少计 1.06–1.2 m）；而轮式里程在直行时与真值一致（`truth_d == wheel_d == 8.99`），只有贴墙滑动时才过计。
  - 确定性实验（`exp_odom2.py`，10 个场景：北厅东西向 20 s、北厅 z=8.5 20 s、走廊东西向 20 s、斜向贴墙滑动、被挡、转弯；`S.stepSim` 1/60 步进 + 每 2 tick 采样，与后端 `SENSOR_JS` 一致）：

    | 场景 | 真值位移 | 轮式里程 | reg=0.12 漂移 | reg=0.40 漂移 |
    |---|---|---|---|---|
    | 北厅沿 x 20 s | 8.99 m | 8.99 m | 1.06 m | **0.01 m** |
    | 北厅 z=8.5 沿 x 20 s | 8.99 m | 8.99 m | 0.62 m | **0.01 m** |
    | 北厅向西 20 s（被桶挡） | 2.12 m | 8.99 m | 0.01 m | 0.01 m |
    | 走廊沿 x 20 s（被挡） | 3.35 m | 8.99 m | 0.01 m | 0.01 m |
    | 走廊向西 20 s | 8.99 m | 8.99 m | 0.10 m | **0.01 m** |
    | 斜向贴墙滑动 12 s | 3.98 m | 5.39 m | 0.24 m | 0.20 m |
    | 北墙斜向滑动 12 s | 4.02 m | 5.39 m | 0.83 m | **0.38 m** |
    | 直行 8 s + 转 90° + 直行 8 s | 1.63 m | 6.61 m | 0.06 m | 0.02 m |

    `reg` 0.30–0.50 都在 0.40 m 内；0.60 起「被挡/滑动」场景开始失效（北厅被挡 6.86 m、走廊被挡 5.63 m）→ 取 0.40。另测过「接受门控」（最优 score 比预测好出阈值才采用）：`gate=0.002` 与 `reg=0.30` 相当，但 `gate≥0.005` 会误拒滑动修正，未采用。
- **状态层：脱困升级**（`omni_robot_7501.py` `_stuck_escape_text`，替换三处固定 `hold S 450` 提示）。
  - 根因：run24 卡在箱体角上时 `hold W 4000` 被拒 → `hold S 450` 后退 0.2 m（`blocked_n` 清零）→ 简报又让 `hold W` 顶回同一角，120 步循环。
  - 修复：按「同一处 0.6 m 内、40 s 内再次触发脱困」升级：L1 `hold S 450`；L2 三行批 `hold S 700 → hold A 950 → hold W 900`（后退 0.3 m → 左转 90° → 前进 0.4 m 离开角落）；L3 `hold S 900 → hold A 1900 → hold W 1200`（后退 0.4 m → 掉头 180° → 前进 0.5 m）；离开 0.6 m 或超 40 s 重置；同一步重复调用不重复升级。
- **语义层：待确认猜测**（`spatial_memory.HomeMap.note_pending / find_pending / clear_pending` + `omni_robot_7501._pending_note_line` + `handle_steps` note 分支）。
  - 根因：run24 第 73 步模型在 (-1.04,1.41) 主动 `note 绿色厨余桶`（桶距 6.0 m > 检测器 5 m 门限）被拒 → 机器人对桶毫无记录。
  - 修复：检测器没看到时不再直接丢弃，而是记一条**未确认猜测**（`pending_notes`，持久化在记忆 JSON，**不是地标**、不参与路由/`find_landmark`）；简报输出「【待确认】第 73 步你说看到「绿色厨余桶」在 (-1.04, 1.41) 附近（当时检测器没看到，未确认）；现在距那里 X m。靠近到 5m 内、画面里看到它时再输出 note 绿色厨余桶 确认（不要凭猜测 note）」；检测器确认后 `clear_pending`。
- **任务层：任务驱动探索**
  - 探索阶段提前结束（`Runner._explore_targets_done` + `run_phase`）：任务所需地标（探索阶段 targets：电梯口/厨房/厨余垃圾袋）在起始层全部记录、且「电梯口」已由实际乘梯验证（`source=elevator_ride`；run24 第 22 步模型把电梯口记在 (-1.69,-1.77)，第 50 步乘梯才重锚到真轿厢 (-1.87,-6.45)）→ 立即结束探索（outcome `targets_found`）进入任务阶段，不再扫全层（run24 第 22 步目标就齐了，却又扫了 58 步 L1）。
  - 任务阶段找未记录物体优先用待确认猜测（`TaskAgent._pending_text`）：`find_object` / `go_to` 找不到地标时，若本层有该物体的待确认猜测，路由到「猜测点 + 沿当时朝向 2.5 m」的确认视点（run24 第 73 步朝 yaw 289.4° 看到桶 → 视点 (-3.39, 2.24)，距桶 3.6 m，检测器可见），而不是扫全层；没有猜测才退回 `_frontier_text`。
- 离线验证：`test_r913.py` 22/22 通过（reg 默认 0.40；脱困 L1/L2/L3 升级、同一步不重复升级、离开后重置；待确认猜测存取/合并/持久化/不是地标/清除；简报待确认行；`_pending_text` 视点路线；探索提前结束需电梯已乘梯验证）；回归 `test_r912.py` / `test_r99.py` / `test_r98.py` / `test_r97.py` / `test_det_note.py` / `test_elev_shift.py` / `test_stow_hint.py` / `test_task_agent.py` / `test_servo.py` 通过（`test_r910.py` / `test_r911.py` 依赖被 run23/24 覆盖的在线记忆文件，非代码回归）。
- run25（`docs/evidence/honest_runs/run25_state_fix/`，R9.13 实测）：

| 项 | 结果 |
|---|---|
| 探索 | 80 步 / 302.3 s（max_steps）；L0 只探 25.44 m²（run24 42.72）；第 2 步 `hold D 1880` 掉头 → 第 9 步到电梯 → **第 10 步乘梯到 L1**（`prefer_far=True` 在起始层选了最远的电梯走廊前沿，跳过厨房/厨余垃圾袋）；L1 第 16 步检测器看到绿色厨余桶 → note 成功 (-7.249,2.102)（距真值 (-6.955,2.42) 0.43 m）；`_explore_targets_done` 因 L0 的厨房/厨余垃圾袋未记录一直 False → 扫到 80 步 |
| 待确认猜测 | 第 21/27/37/44/62 步 note 绿色厨余桶被检测器门控拒绝 → 记 pending（console 5 条「记为待确认猜测」）；第 69 步检测器确认 → 地标更新 (-9.446,2.791) 并 clear_pending；终态 `pending_notes` 为空 |
| 脱困升级 | 未触发（全程无 hold S，机器人未被挡） |
| 任务 | 114 步 / 598.5 s（timeout 600 s 墙钟）；起始在 L1，子任务 1 去厨房 → 厨房未记录 → 无跨层兜底 → 在 L1 扫了 114 步；第 34 步模型在 L1 `note 厨房` 被接受 (-2.856,1.144)（source model_vision）→ `update()` 判 go_to 厨房完成（2/7）；第 51 步又 note 厨房 (4.252,2.521)；子任务 2 找厨余垃圾袋一直未找到；第 58、84 步检测器又看到绿色厨余桶 → 地标被更新到 (-11.872,1.186)、(-14.039,-0.094)（超出 L1 网格 x∈[-10,10]） |
| 终态 | `done=False binned=False held=[] L1 (0.054,-5.225)`；152 次模型调用、195 动作 194 执行、0 失败；任务进度 2/7 |
| 根因 | ① 起始层 `prefer_far=True` 选了最远的电梯走廊前沿 → 跳过厨房/垃圾袋；② `_explore_targets_done` 不分层 → L1 上桶+电梯口齐了仍不结束；③ 任务阶段 `go_to`/`find_object` 目标未记录时没有跨层兜底 → 在 L1 扫 114 步；④ L1 上 `note 厨房` 被接受（无楼层门控）→ 误判完成；⑤ **L1 odom 漂移 6.62 m**（终态 sim 真值 (9.851,1.882) → L1 odom 帧 (6.356,-3.198)，odom (0.054,-5.225)；yaw 误差仅 ~5°，gyro 正常；sim `R.odometer` 总里程 279.47 m → 漂移率 ~2.4%）：大量 20 s 直行撞墙滑动 → 轮式里程过计（`R.odometer += |R.speed|*W` 即使被挡/滑动也按指令速度累计），`reg=0.40` 只修正 ~86%，地标随漂移被拖走（第 16 步 0.43 m → 第 69 步 2.5 m → 任务第 58 步 5.1 m → 第 84 步 7.5 m），L1 地图严重涂抹变形 |

#### R9.14 分层探索 + 跨层任务兜底 + 房间标签楼层门控（run25 根因）

- **探索起始层近前沿优先**（`omni_robot_7501.brief` + `spatial_memory.brief(..., prefer_far)`）：`prefer_far` 只在非起始层为 True；起始层（L0 公寓）近前沿优先，先探厨房/厨余垃圾袋，再坐电梯。`HomeMap.brief` 新增 `prefer_far: bool = True` 参数透传给 `frontier_route`。
- **探索提前结束分层感知**（`Runner._explore_targets_done(sup, pose)`）：起始层要求 targets 去掉「绿色厨余桶」全部记录；其他层要求「绿色厨余桶」+「电梯口」（`source=elevator_ride`）记录。当前层没有要再找的目标就结束探索（outcome `targets_found`），交给任务阶段；任务 agent 的跨层兜底会把机器人送回目标所在层。
- **任务 agent 跨层兜底**（`TaskAgent.context` go_to / find_object 的「未记录」分支）：目标没有地标且没有待确认猜测时，用 `_floor_of(target)`（地标 → 房间标签 → `DEFAULT_FLOOR`）判断目标通常在的楼层；若与当前层不同，输出「「%s」还没记到位置（通常在 %s 层），当前在 %s 层：先坐电梯换层，到 %s 层再探索找它」+ `sup._floor_change_hint(pose, tgt_fl, target)`，不再说「先探索」在错误楼层扫。
- **任务阶段前沿偏好**（`TaskAgent._frontier_text`）：`prefer_far = (start_floor is None) or (cur_fl != start_floor)`，与探索阶段一致。
- **房间标签楼层门控**（`omni_robot_7501.ROOM_FLOOR = {"厨房":"L0","客厅":"L0","餐桌":"L0"}` + `handle_steps` note 分支）：honest 模式下 note 的房间标签若与当前楼层不符（如 L1 街道上 note 厨房）直接拒绝，不写地标/房间。
- 离线验证：`test_r914.py` 26/26 通过（run25 记忆：L1 目标（桶+电梯口）完成、L0 目标（厨房+垃圾袋）未完成、pose=None 回退起始层；缺桶/电梯口未乘梯验证 → 未完成；run24 记忆 L0 完成；go_to 厨房 / find_object 厨余垃圾袋 在 L1 输出跨层兜底 + 换层提示，在 L0 不触发；`_frontier_text` 起始层 prefer_far=False、L1 True、无 start_floor 时 True；`hm.brief` 透传 prefer_far；`Supervisor.brief` 起始层 False / L1 True；ROOM_FLOOR 表）；`test_r913.py` 22/22 通过（第 6 项按分层语义改为「起始层缺目标」）。

#### R9.15 贴墙滑动里程修正 + 亚厘米级扫描匹配（run25 L1 漂移 6.62 m 根因）

- 根因：仿真碰撞解算在贴墙滑动时按**指令速度**累计轮式里程（`R.odometer += |R.speed|*W`，即使整步被拒/只走 x 或 z 分量也照计），20 s 贴墙滑动过计可达 1/sin(角度)；`ScanOdom` 的搜索框是「0 到轮式预测」，平行墙孔径问题下 `reg=0.40` 把最优解拉向过计的预测 → 每次 20 s 滑动漂移 0.3–0.9 m，run25 累积 6.62 m。另：旧细搜网格步长 3 mm 无法表示预测位移（如 45° 贴墙滑动每样本 10.6 mm），每样本被吸附到最近格点偏 ~1 mm。
- 修复（`robot_backend.py` `ScanOdom`）：
  - `_contact_bearing(ranges, angles_deg)`：前半球（`cos a > 0.25`）最近距离 ≤ 0.33+0.05 m 视为贴墙接触；对接触点（最近距离 +3 cm 内的射线点）做 PCA 拟合墙面法向，返回法向方位角（5° 射线网格单射线会有 ±2.5° 偏差 → 0.02 m/s 侧向漂移，PCA 消除）。
  - `update()`：接触且前进（`d>0`）时把轮式预测投影到墙面切向（机器人系 `(-sin b cos b, sin² b)·d`，再按 `mid` 旋转到世界系），预测与真实滑动一致；完全正对墙（`sin b≈0`）时预测为 0。
  - 细搜改为**收缩坐标下降**（0.015 → 0.00375 → 0.00094 → 0.00023 → 0.00006，每级最多 6 次四方向检查），替代固定 3 mm 网格；每样本 6.8 ms（旧 ~10 ms）。
- 确定性实验（`exp_odom3.py`，复用 `odom_samples.json` 10 场景，`S.stepSim` 1/60 + 每 2 tick 采样）：

  | 场景 | 真值位移 | 轮式里程 | 旧（reg=0.40，3 mm 网格） | 新（切向修正 + 坐标下降） |
  |---|---|---|---|---|
  | 北厅沿 x 20 s | 8.99 m | 8.99 m | 0.01 m | 0.01 m |
  | 北厅向西 20 s（被挡） | 2.12 m | 8.99 m | 0.01 m | 0.05 m |
  | 北厅 z=8.5 沿 x 20 s | 8.99 m | 8.99 m | 0.01 m | 0.01 m |
  | 北厅北墙 45° 滑动 12 s | 4.02 m | 5.39 m | 0.22 m | **0.02 m** |
  | 北厅斜向贴墙滑动 12 s | 3.98 m | 5.39 m | 0.01 m | 0.05 m |
  | 走廊沿 x 20 s（被挡） | 3.35 m | 8.99 m | 0.01 m | 0.01 m |
  | 走廊向西 20 s | 8.99 m | 8.99 m | 0.01 m | 0.01 m |
  | 直行 8 s + 转 90° + 直行 8 s | 1.63 m | 6.61 m | 0.00 m | 0.02 m |
  | 南墙斜向滑动 12 s | 1.75 m | 1.75 m | 0.01 m | 0.03 m |
  | 合计 | | | 0.28 m | **0.21 m** |

  （注：旧列 0.28 m 是「坐标下降但不做切向修正」的对照；R9.13 的旧代码在同样 10 场景下合计 0.72 m，最差 0.38 m。run25 回放 `exp_replay25.py` 含电梯传送不重锚，不能用于跨层比较。）
- 离线验证：`test_r913.py` / `test_r914.py` 通过（ScanOdom 默认 reg 0.40 不变）。

#### R9.16 run26 实测（F4 达成：honest 去真值化 + `--agent` 全流程 `done=True binned=True`）

- 命令（cwd `docs/deploy`）：`python -X utf8 omni_robot_7501.py --headless --honest --fresh --agent --task "去厨房拿厨余垃圾袋丢进绿色厨余桶" --max-explore-steps 80 --max-task-steps 120 --out ..\evidence\honest_runs\run26_floor_gate\evidence_full.json`
- 归档：`docs/evidence/honest_runs/run26_floor_gate/`（`evidence_full.json` / `.jpg` / `.map.txt` / `.svg` / `robot_memory.json`）。

| 项 | 结果 |
|---|---|
| 总览 | 375.3 s；100 次模型调用、156 动作 154 执行、0 失败、0 无效输出、0 stale、893 帧；`done=True binned=True held=[] L1 (-6.704,4.141)` |
| 探索 | 56 步 / 139.3 s，outcome `targets_found`（R9.13 任务驱动探索 + R9.14 分层提前结束）：第 3 步检测器看到厨余垃圾袋 → 第 4 步 note 成功 `(-3.249,0.252)`（真值 odom (-3.25,0.27)）；第 7 步 note 厨房；第 20 步 note 餐桌；第 37 步 note 电梯口 `(-2.00,-6.26)` → 第 38 步乘梯到 L1；第 42 步 note 电梯口、第 51 步 note 1F 电梯口；第 56 步乘梯回 L0 → 起始层目标（厨房/厨余垃圾袋/电梯口且 `source=elevator_ride`）齐全 → 提前结束探索。记忆 L0 46.93 m² + L1 124.79 m² |
| 任务 | 99 步 / 235.8 s，outcome `done`，子任务 7/7：① 去厨房（第 1 步 note 厨房，见下方说明）② 找厨余垃圾袋（按地标 `(-3.249,0.252)` 路由）③ 夹取（第 13–23 步视觉对准：3 行批 `hold D 950 → hold W 790 → hold A 950`、`hold W 610`、`hold W 290`；第 24–33 步 pick 技能 `hold E 1000` → `key 2`/`hold J 2020` → `key 3`/`hold K 1260` → `key 4`/`hold J 160` → `key 6`/`hold K 580` 夹住 `Food waste bag / 06`）④ 去电梯口（第 51 步到 `(-1.78,-5.41)`）⑤ 乘梯换层（第 52 步 `hold W 4000` 开进轿厢 → L1 `(-0.05,0.27)`）⑥ 去绿色厨余桶（第 53–63 步 L1 远前沿扫层 → 第 64 步 note 绿色厨余桶被检测器 5 m 门限拒绝 → 记 `pending_notes`；第 65–90 步扫层/按 `_pending_text` 确认视点靠近，第 91 步检测器看到桶 → note 确认 `(-6.998,3.06)` 并清 pending；第 92–95 步按投放位 `(-6.70,4.10)` 路由到 `(-6.71,4.14)`）⑦ 投放（第 96–98 步 drop 技能 `key 6` / `hold J 540` / `wait`；第 99 步 `hold D 900` 期间落桶 → `done=True binned=True`） |
| 终态地标 | `厨余垃圾袋 L0 (-3.249,0.252) model_vision+detector`、`厨房 L0 (-2.942,0.275) obs=3`、`餐桌 L0 (-2.35,-1.23)`、`电梯口 L0 (-1.949,-6.047) elevator_ride obs=4`、`电梯口 L1 (-0.02,0.106) elevator_ride obs=5`、`绿色厨余桶 L1 (-6.998,3.06) model_vision+detector`；`pending_notes` 为空 |
| 结论 | R9.13–R9.15 的修复全部生效：分层探索（起始层近前沿优先 → 先探厨房/垃圾袋再乘梯）、`_explore_targets_done` 分层提前结束、跨层兜底、`ROOM_FLOOR` 门控、待确认猜测确认流程、贴墙滑动里程修正。L1 终态 odom `(-6.71,4.14)` 与投放位 `(-6.70,4.10)` 误差 0.04 m，投放成功；地标 `(-6.998,3.06)` 与桶真值 odom `(-6.955,2.42)` 差 0.64 m，说明 L1 仍有 ~0.6 m 级漂移但已不影响投放（sim 落桶判定为袋在桶心 ±0.55 m × z∈(7.32,8.32) 内松手） |
| 遗留 | ① 任务第 1 步模型在电梯厅误 `note 厨房`（honest 模式无真值校验被接受），`go_to 厨房` 因机器人在该地标 0.9 m 内立即判完成；随后 `find_object 厨余垃圾袋` 用地标 `(-3.249,0.252)` 正常路由，未影响结果，但房间标签的视觉校验仍是薄弱点（可加「房间标签与地图房间/地标一致性」校验）。② 第 98 步 drop 技能走完后 `held=[]` 且 `done` 尚未置位，简报误触发【换层】「垃圾袋在 L0 层…先坐电梯换层」，模型照做 `hold D 900` 恰好等到落桶完成；后续可在 `trash` 已投/`done` 临界时抑制换层提示。**两条均已在 R9.17 修复（见下）** |

#### R9.17 修复 run26 两个遗留问题（房间标签一致性门控 + drop 状态保持）

- **① 房间标签一致性门控**（`omni_robot_7501.py`：`ROOM_LABELS = ("厨房", "客厅")` + `handle_steps` note 分支，位于 `ROOM_FLOOR` 门控之后）：
  - honest 模式下 note 房间标签前先 `self.hm.update_rooms()`，取 `cur_room = self.hm.room_at(floor, x, z)`；若当前房间已有可信标签 `cur_lbl`（非空且不在 `("房间","未知",name)`）且与新 note 不一致：
    - 支撑地标：`电梯厅` → `电梯口`，其余 → 同名地标；`d_sup = 支撑地标距机器人距离`；
    - `d_sup ≤ 3.0 m` → 拒绝：`当前在「%s」（%s，%s 距这里 %.1fm），不是「%s」；房间标签要和所在房间一致，到真正的%s再 note`；
    - 未标注房间、或旧标签的支撑地标 >3.0 m（旧标签可能过期/漂移）→ 允许纠正。
  - 效果：run26 任务第 1 步在电梯厅 `note 厨房` 被拒（「当前在「电梯厅」（R10，电梯口 距这里 0.4m），不是「厨房」」），模型改为按路线去真正的厨房；厨房房间内 `note 厨房` 接受、`note 客厅` 被拒。
- **② drop 状态保持**（`Supervisor._drop_wait_n` + `_skill_hint` + `brief` agent 分支）：
  - `tel.done` 或 `item.binned` → 清空技能返回 `[]`；
  - `held=[]` 且技能为 `drop`：`idx < len(actions)` 继续剩余 drop 步；`idx ≥ len` 返回「【投放技能】已释放；若画面没有「任务完成」，等 1 秒（wait）再看。」最多 4 次（不再落入 `pick` 分支触发【换层】）；4 次后回退 `pick`（真失败时仍能换层重试）；
  - `brief` agent 分支：`context()` 为空且 `agent.all_done()` 时补「全部子任务已完成：输出 done 任务完成。」。
- 离线验证：`test_r917.py` **13/13 通过**（run26 记忆下电梯厅 note 厨房被拒且不建地标、厨房房间 note 厨房接受、厨房房间 note 客厅被拒、未标注房间 note 厨房接受、旧标签支撑地标 >3 m 可纠正、drop 3/3 释放→wait 提示且无【换层】、done→无提示、drop idx=1→剩余 drop 步、4 次 wait 后回退 pick 换层、agent brief drop 3/3→wait 提示无【换层】、agent brief 全部完成→「全部子任务已完成」无【换层】）；`test_r913.py` / `test_r914.py` 回归通过。

#### R9.18 假完成门控 + 一键演示（`omni_agent_demo.py` / `start_agent_demo.bat`）

- **假完成门控**（`omni_robot_7501.py` `Runner.run_phase`）：机器人模式下 sidecar 对模型 `done` 不做模型验收（「由本地监督器校验世界状态」），但旧 `run_phase` 把模型 `done` 直接当作阶段完成。实测（`--fast` 第一次演示）模型在第 48 步、L1 `(-1.97,2.91)` 还拿着垃圾袋（距桶 5.5 m）就输出 `done 任务完成`，阶段以 `done` 结束但遥测 `done=False binned=False`。修复：honest 模式下模型 `done` 只有在遥测 `done=True` 或 `item.binned=True` 时才接受；否则记 `outcome="false_done"`、日志「模型输出 done 但遥测未完成（held=… binned=… level=…）→ 不结束任务，继续第 N 次尝试」，用 `AGENT_TASK_CONTINUE` 重发任务（`max_attempts=2`）。
- **一键演示**：`docs/deploy/omni_agent_demo.py` + `start_agent_demo.bat`（双击即可）；`omni_demo_7501.ensure_services()` 增加 gpu8 sidecar `:9012` `/health` 检查（`ok`+`encoder_ready`），不可用时 `ssh gpu8` 拉起 vLLM `:9007`（`start_vllm_hi.sh`，`MM_SHORT=262144`）并 `docker restart qwen-27b-sidecar`（失败回退 `start_sidecar_27b.sh`）。默认演示 = 载入 run26 归档记忆 + 跳过探索，可见窗口（左 8787 仿真 FPV · 右 7501 Omni 会话页），证据输出 `docs/evidence/honest_runs/demo_agent_fast/`；`--full` 冷启动探索+任务（输出 `demo_agent_full/`）；`--route` 旧 TASK 02 逐字路线演示。
- **实测（2026-12-27，默认演示，归档 `docs/evidence/honest_runs/demo_agent_fast/`）**：最近一次 `done=True binned=True held=[] L1 (-6.611,3.484)`，任务阶段 58 步 / 114.7 s（演示总耗时 127.4 s），40 次模型调用、58 动作 58 执行 0 失败、0 无效输出、0 stale、369 帧；子任务 7/7（去厨房 → 找厨余垃圾袋 → 夹取（第 21 步 `hold K 580` 夹住 `Food waste bag / 06`）→ 去电梯口（第 37–38 步到 `(-1.74,-5.95)`）→ 乘梯到 L1（第 39 步）→ 去绿色厨余桶（第 50 步到投放位 `(-6.65,4.08)`）→ 投放（第 56–58 步 drop 技能 `key 6` / `hold J 540` / `wait`））；第 58 步模型在袋子下落中提前输出 `done`，遥测 `binned=False` → 监督器判 `false_done` 不结束，第 2 次尝试 0 步时遥测 `done=True` → 阶段 `done`。可见窗口保留最终画面。首次成功实测为 68 步 / 147.3 s（53 次模型调用、477 帧，`L1 (-6.682,3.402)`）。
- 说明：`--full` 冷启动探索阶段有随机性——同日一次 `--full` 实测探索 80 步到 `max_steps`（未到 `targets_found`），模型把「电梯口」误记在 L0 `(4.24,-2.54)`、任务阶段 120 步未完成（`done=False binned=False`，该次失败证据未归档）；因此一键演示默认用 run26 归档记忆（稳定，约 2.5 分钟），`--full` 仅作冷启动演示/回归。

#### R13 / v6.4 `--model-arm`：pick / 收臂 / drop 的机械臂动作由模型闭环输出（2026-12-28）

- 背景：此前 `pick`（17 步）/ `drop`（3 步）由 `_skill_hint` 输出「本步只输出这一行」的标定序列，模型只照抄；用户质疑「机械臂是不是真由模型操作、画面里看不到机械臂、换人也没法控」。
- 改动：`omni_robot_7501.py --model-arm`（`omni_agent_demo.py --model-arm` 透传；不传时保持原照抄行为）：
  - `_arm_lines(kind, tel, pose)`：pick 给 目标点（机器人系前/左/高）+ 误差（目标−尖端）+ 实测（升降/夹爪/手持/选中关节）+ 关节角与限位 +「上一步后」实测增量 + 操作手册 `ARM_HINT_TXT`（`key N` 只选关节不动作；`hold J/K` ±103°/s；`hold Q/E` 升降 0.25 m/s；HOME 构型各关节方向；常见构型参考）；收臂给 目标（升降 0 / J1 0 / J2 −90 / J3 +90 / J4 0）+ 还差角度；drop 给 `key 6` → `hold J 900` → `wait`；要求每步只输出 1 个动作。
  - `_arm_delta_text`：按上一步动作类型说明（`key N` → 「只是切换选中的关节，不会让关节动」；`hold …` → 「限位/方向反了/时长太短」）；修掉首轮 run1 模型在 `key 2/3/4` 间振荡的问题。
  - `_skill_advance` 的 model_arm 分支：记 `skills.log {skill, event:"model_action", by:"model", action}`，`arm_log` 每步记 `{kind, tip, joints, lift, grip, sel, held}`；`_skill_hint` 里 `held && d_p ≤ 0.15` 时若 `_arm_stowed(tel)` 则清技能记 `stowed` 去下一子任务。
  - `robot_backend.py`：遥测增 `tip: {fwd, left, up}`；`_honest_object_pose` 增 `up`。
- 实测（honest + headless + `--agent`，载入 run26 记忆，任务「去厨房拿厨余垃圾袋丢进绿色厨余桶」）：
  - `docs/evidence/honest_runs/demo_agent_fast_arm/`（run2）：120 步 / 294.9 s，`done=False`；模型 16 个臂动作（pick 9：第 33 步 `hold K 600` 夹住 `held=['Food waste bag / 06']`；收臂 7：`hold Q 950` 到位）；子任务 4/7；第 66–120 步在电梯口来回（既有换层提示问题，未修）。
  - `docs/evidence/honest_runs/demo_agent_fast_arm3/`（run3）：**55 步 / 125.5 s `done=True binned=True`**，终态 L1 (−6.705, 3.542)；19 个臂动作全部 `by=model`（pick 9 + 收臂 7 + drop 3）；55 动作 54 执行 0 失败 / 0 无效输出 / 0 stale；子任务 7/7；对比标定照抄基线 `demo_agent_fast_repro`（52 动作 / 103.7 s）多 3 步 / +21.8 s。
- 诚实边界：提示里的「常见构型参考」仍显著约束解空间（run3 基本沿用）；控臂主要靠简报数字闭环，画面（FPV 画中画）是辅助；详见 `docs/omni-3d-sim-task02-v6-autonomy.md` §13.4。
- 离线测试：`docs/evidence/fpv_arm_camera_20261228/test_model_arm.py`（FakeRobot，无需服务/模型）。

## 6. 复现

### 6.1 一键演示（说「演示」就能直接拉起来）

```powershell
# 双击 docs\deploy\start_agent_demo.bat，或命令行（cwd = docs/deploy）：
python -X utf8 omni_agent_demo.py                 # 默认演示：载入 run26 记忆，honest agent 任务阶段（约 2–4 分钟，可见窗口）
python -X utf8 omni_agent_demo.py --full          # 冷启动：探索建图 + 任务（约 6–7 分钟，探索阶段有随机性）
python -X utf8 omni_agent_demo.py --route         # 旧 TASK 02 逐字路线演示（约 1.5 分钟）
python -X utf8 omni_agent_demo.py --headless      # 无头回归（不弹窗）
python -X utf8 omni_agent_demo.py --headless --model-arm   # pick/收臂/drop 由模型闭环操作机械臂（2026-12-28；run3 55 步 / 125.5 s done）
python -X utf8 omni_agent_demo.py --check         # 只检查/拉起服务（8787/9022/7501/gpu8 sidecar），不跑演示
```

`start_agent_demo.bat` 注释为纯 ASCII（cmd.exe 按系统代码页解码 bat，中文注释会乱码并被当成命令执行）；`--check` 实测 `exit=0`、无 cmd 报错。

`omni_agent_demo.py` 会：① 检查 gpu8 sidecar `:9012`（`/health` 的 `ok`+`encoder_ready`），不可用时 `ssh gpu8` 拉起 vLLM `:9007`（`start_vllm_hi.sh`，`MM_SHORT=262144`）并 `docker restart qwen-27b-sidecar`（容器不存在时回退 `start_sidecar_27b.sh`）；② 检查/拉起 8787 仿真页、9022 engine、7501 客户端（`omni_demo_7501.ensure_services()`）；③ 以可见窗口运行 `omni_robot_7501.py --honest --agent --task "去厨房拿厨余垃圾袋丢进绿色厨余桶" --max-explore-steps 80 --max-task-steps 120 --out docs/evidence/honest_runs/demo_agent_fast/evidence_full.json`（`--full` 时 `--fresh` 并输出到 `demo_agent_full/`）：左窗口是隔离 Chrome 里的 8787 仿真 FPV 画面，右窗口是 7501 Omni 会话页（实时帧 + 动作步骤），控制台打印每步日志；④ 结束后保留最终画面并打印证据路径（同名 `.jpg` / `.map.txt` / `.svg`）。

### 6.2 手动复现

```powershell
# 离线：解析 + 工具 + 当前子任务上下文
python -X utf8 docs\deploy\task_agent.py --memory <robot_memory.json> --task "去厨房拿厨余垃圾袋丢掉" --pose=x,z,yaw

# 在线：honest 去真值化 + 任务分解 agent（探索 → 任务）
python -X utf8 docs\deploy\omni_robot_7501.py --headless --honest --fresh --agent ^
  --max-explore-steps 80 --max-task-steps 120 ^
  --out docs\evidence\honest_runs\run8_agent\evidence_full.json
```

## 7. 局限与后续

- 解析是规则式（中文关键词 + 别名表），覆盖本任务族（去某处/找物体/夹取/乘梯/投放）；更开放的任务描述需要 LLM 解析，可把 `parse()` 换成模型调用而保持 `subtasks` 结构不变。
- `update()` 的完成判定只用遥测（`held`/`floor`/`done`/位置），不依赖仿真真值；真实机器人上 `held`/`done` 由桥的 `/telemetry` 提供。
- 子任务上下文里的路线/技能提示仍来自监督器（`sup._skill_hint` / `sup._floor_change_hint`），agent 只负责「现在该做哪一件事」。
