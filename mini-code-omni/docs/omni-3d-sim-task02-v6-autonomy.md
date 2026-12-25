# Omni × 3D 仿真 TASK 02 交付文档（v6 · 方向2「真·视觉自主」+ 空间记忆）

v5（[`omni-3d-sim-task02.md`](omni-3d-sim-task02.md)）是**逐字动作模板**：监督器把预先标定好的
34 条 `hold 按键 毫秒`（base36 三字符简写）逐条发给模型，模型只做「照抄」。v6 做的是**方向 2
「真·视觉自主模式」**：去掉逐字模板，只给模型**任务说明**，它看**第一视角画面 + 多帧/历史 + 本地
监督器的空间记忆简报**，自己输出动作；并且**强制先探索**：模型自己开 4F / 1F 建户型图、记语义地标
（厨房 / 厨余垃圾袋 / 电梯口 / 绿色厨余桶…），再在任务期用这份空间记忆去做 TASK 02。

v6 新增三块东西（彼此独立、也都能单独测）：

1. **robot_home_sim 单 HTML** 加了「可转 FPV 云台」（`Z/X` 左右、`T/G` 上下）与「2D 测距扫描」接口
   `__SIM__.scan()`，以及 `setFpvCam / fpvRig` 的云台角字段；重建 `dist/robot_home_sim.html`（SHA-256 一致）。
2. **空间记忆模块** `docs/deploy/spatial_memory.py`：0.1 m 占据栅格 + 语义地标 + 路点/拓扑图，三层统一
   持久化成一个 JSON；可渲染成紧凑的 prompt 简报（地标 / A* 通行建议 / 探索建议 / ASCII 平面图 / 统计）。
3. **sidecar 机器人自主模式**（gpu8 `session.py`）+ **本地监督器** `docs/deploy/omni_robot_7501.py`：
   指令带 `【机器人模式】` → 模型输出 `hold / key / note / wait / done`；监督器每步前拉取一次空间
   记忆简报、注入下一次 prompt，并把模型输出的 `note 名称` 按当时遥测位姿记成语义地标。

**实测结论（如实）**：

| 运行 | 内容 | 用时 | 结果 |
|---|---|---|---|
| 离线 dry-run（`probe_dryrun_explore.py`，无模型） | 真实仿真物理 + 同一份 A* / frontier 建议自动驾驶 70 步 | 41.6 s（仿真时间） | 4F 覆盖 free **45.45 m²** / explored **63.98 m²**，18 路点 / 21 边，仅第 48–50 步触发 1 次「卡死→脱困→绕行」 |
| **run1**（16:39–16:52；`docs/evidence/v6_autonomy_runs/run1/`） | 模型自主：探索 41 步 + 任务 40 步 | 761.5 s（两阶段各 380 s 预算用满） | **自主驾驶建图成功**：4F free 46.17 m² / explored 66.55 m²，168 次扫描，轨迹 42.86 m，28 路点 / 40 边；**地标 0 个**（模型 0 次 `note`）；TASK 02 未完成 |
| **run2**（16:53–17:05；`docs/evidence/v6_autonomy_runs/run2/`） | 加【地标提醒】+ 脱困文案后重跑 | 760.8 s | 探索 38 步 timeout（地标 0）、任务 38 步 timeout；4F free 42.64 m² / explored 61.57 m²；模型**执行了**监督器的脱困动作并自行转向脱困，但仍 0 次 `note`；TASK 02 未完成 |
| **run3**（17:08–17:21；`docs/evidence/v6_autonomy_runs/run3/`，最终一轮） | 加 `tilt`（worldPitchDeg）遥测 +【抬头观察】`hold T 300` + 脱困只对驾驶动作计数 | 764.6 s | 探索 38 步 timeout（地标 0）、任务 38 步 timeout；4F free 42.56 m² / explored 60.90 m²；模型**第一步即执行 `hold T 300`**（画面抬到 ≈−17.5° 平视），之后 75 步全按探索建议驾驶、**0 次 `note`**、全程无卡死；TASK 02 未完成 |

> 一句话：**能自主开图、能自主脱困、能照着 A* 建议走**；但模型在 3 轮共 233 个已执行动作里**从未自发输出
> `note`**，语义地标始终为空 → 任务期没有可导航的地标 → **TASK 02 未能自主完成**。这符合 goal 允许的
> 「如实给出实测结果与限制」交付；限制与根因在 §8，不无限重跑。

---

## 0. 需求对照

| # | 需求 | v6 落实 | 验证 |
|---|---|---|---|
| 1 | robot_home_sim 单 HTML 增加可转 FPV 相机 + 2D 测距扫描接口 | FPV 云台 `Z/X`（pan ±75°）/ `T/G`（tilt −25°…+55°，相对 −45° 机位）、`__SIM__.setFpvCam()`、`fpvRig()` 增 `panDeg/tiltDeg/worldYawDeg/worldPitchDeg`；`__SIM__.scan({rays,fovDeg,maxRange,startDeg,yawDeg})` 72 线 360° 6 m 水平射线（碰撞 AABB + 4F 低矮可拾取物）；键位说明 / 底部提示 / meta description 同步 | `index.html` = `dist/robot_home_sim.html`（2,646,801 B，sha256 `36EF38C3AE35D6EB…`）；`tools/test_v5.py` 29/29 PASS；`probe_pt.py` / `probe_sim.py` / `probe_blocked.py` 实测（§2.3） |
| 2 | 空间记忆模块（占据栅格 + 语义地标 + 路点/拓扑图，JSON 持久化，可渲染 prompt 简报） | `docs/deploy/spatial_memory.py`（1335 行）：`FloorGrid`（0.1 m，`integrate` 射线 + 子射线插值）、`HomeMap`（landmarks / places / edges / trajectory / meta，`save/load` JSON，`brief()` 渲染） | `test_routes.py`（3 routes 0.066 s，brief 0.008 s / 1019 字）、`val_frontier.py`、`probe_clear.py`、`probe_pathclear.py`、`test_memory_map.py` 全过（§3） |
| 3 | sidecar / 驱动增加机器人自主模式（去逐字模板，给任务说明 + 多帧/历史 + 可转相机，模型自己输出动作） | `ROBOT_DIRECTIVE_MARKERS`/`ROBOT_SYSTEM`/`ROBOT_GUIDED_REGEX`/parse `note·hold·key·wait·done`；跳过 PLAN 与 stale-drop；`done` 不审计；**每步前 `context_request` 拉取简报**（v6 握手）；`gpu8/sidecar_session.py` 存档并已部署（md5 `ff6fea158d5c9f9d60a14e61f35d2cc3`） | `gpu8/test_sidecar_robot.py`：**37 PASS / 0 FAIL**（解析、robot 判定、跳 PLAN、握手、超时回退、seq、state 暴露）；3 轮真机 run 均 0 invalid / 0 failure |
| 4 | 强制探索：自主探索 4F 建户型图与地标（厨房 / 垃圾袋 / 电梯口），再用记忆做 TASK 02 或如实给结果 | `omni_robot_7501.py` 两阶段：阶段 1 探索建图（`explore_hint`：frontier 探索建议 + 【地标提醒】+ 到达/放弃机制）→ 阶段 2 TASK 02（通行建议 + 局部精细图 + 夹取/电梯/投放说明） | 3 轮 run：自主建图成功（§7），地标 0、TASK 02 未完成（如实） |
| 5 | 文档、证据、清理同步；省电 | 本文档 + v5 文档顶部链接 + robot_home_sim README v6 节；证据 `docs/evidence/evidence_v6_robot_headless.{json,jpg,map.txt}`、`spatial_memory_headless.json`；记忆 `build/omni/robot_memory_headless.json`、日志 `build/omni/robot_run_headless.log`；无头 + 结束即杀 omni Chrome | 见 §9 / §10 |

---

## 1. 链路与 v6 握手时序

```
本机 Windows
┌──────────────────────────────────────────────────────────────────────────────┐
│ omni_robot_7501.py（监督器 / 驱动）                                            │
│   ├─ Playwright connect_over_cdp :9333 → 隔离 Chrome 里的 8787 仿真页          │
│   │    TEL_JS：state() + fpvRig().worldPitchDeg + __SIM__.scan({rays:72,...})  │
│   │    → pose_of()/radar_text() → HomeMap.observe()（0.1m 栅格积分 + 轨迹/路点） │
│   ├─ 每步：GET 9022 /live/session/state → executed_steps（note → 地标）+      │
│   │        context_req{seq,step} → 读遥测 → brief() → POST /live/session/context│
│   └─ POST 7501 /api/omni/session/task {instruction}（只含任务说明）             │
│                 ↓                                                             │
│ Go 客户端 7501 → 9022 engine（OMNI_SIDECAR=115.231.162.180:9012，headless）    │
│                 ↓ 浏览器会话（CDP 注入按键，host_input=false）                  │
│ 隔离 Chrome（profile build\omni\isolated-browser-profile）→ 8787 仿真页        │
└──────────────────────────────┬───────────────────────────────────────────────┘
                               │ WebSocket /ws/sessions/<sid>
gpu8 sidecar :9012（vision10fps / session.py · robot autonomy mode）
   每步决策前：emit {"type":"context_request","task_id":T,"seq":N,"step":M}
              等 {"type":"context",...}（seq 匹配）最长 1.5 s（超时沿用旧简报）
              prompt = ROBOT_SYSTEM（前缀缓存）+ 任务说明 + 最新空间记忆简报 + 当前 FPV 画面
              输出一行：hold W 1200 / hold T 300 / key 6 / note 厨房 / wait / done 结果
                               ↓ OpenAI chat/completions（image_url）
vLLM :9010 Qwen3.8-27B-FP8（qwen38-27b-vl 容器，TP=8，MTP spec=2）
```

**握手（拉取式，保证简报是「决策前一刻」的）**

1. sidecar 在处理第 M 步前 `_pull_robot_context(tid)`：`self._robot_ctx_seq += 1` → 发
   `{"type":"context_request","task_id","seq","step"}` → `await asyncio.wait_for(fut, 1.5s)`。
2. engine 把它暴露成 `GET /live/session/state` 的 `context_req`（含 `seq/task_id/step`；`executed_steps`
   是 `deque(maxlen=240)`）。监督器 `serve()` 先 `handle_steps`（积分扫描、`note` 记地标）再
   `handle_context`（`seq > served_seq` 才处理：`refresh()` → `brief(step=req.step)` →
   `POST /live/session/context {"text","seq"}`）。
3. engine 把 `{"text","seq"}` 转给 sidecar 的 `handle_context`：`seq ≥ _robot_ctx_applied` 才更新
   `_robot_context`，并 resolve 等待中的 future；**旧 seq 被忽略**（防止乱序覆盖新简报）。
4. 超时 1.5 s 未到 → 沿用上次简报（`last_context_wait_s` 记录实测等待，run1 0.45 s / run2 0.21 s）。
5. 任务发起前监督器还会先 `push_proactive()` 推一份不带 seq 的简报（首步就有地图/地标可看）。

---

## 2. robot_home_sim v6 接口（单 HTML）

文件：`D:\project_ai\robot_home_sim\src\main.js`（改动）、`index.html` / `dist/robot_home_sim.html`（重建，
两者 SHA-256 相同）、`README.md`（新增「v6 · 可转 FPV 云台与 2D 测距扫描」小节）。

### 2.1 可转 FPV 云台

| 项 | 值 |
|---|---|
| 键 | `Z` 左 / `X` 右（pan）、`T` 上仰 / `G` 下俯（tilt）；可同时与其他键（`CAM_KEYS` 并入 `HOLD_KEYS`） |
| 速率 | `FPV_CAM_RATE = 1.6 rad/s ≈ 91.7°/s`（与 `A/D` 1.65 rad/s、`W/S` 0.45 m/s 同一套 `simulate(dt)` 积分） |
| 限幅 | pan **±75°**（相对车头）；tilt **−25° … +55°**（相对 −45° 安装角） |
| 默认 | pan 0 / tilt 0 → 世界俯仰 −45°（与 v5 完全一致，旧测试不受影响）；`resetWorld()` 归零 |
| 相机朝向 | pan：`robot.yaw + pan`；pitch：`−45° + tilt`（`computeFpvTargets` 用 `fpvCam` 算 look 点） |
| 新 API | `__SIM__.setFpvCam(panDeg, tiltDeg)` → 钳制后返回 `fpvRig()` |
| `fpvRig()` 新字段 | `panDeg`、`tiltDeg`、`panLimitDeg:75`、`tiltMinDeg:-25`、`tiltMaxDeg:55`、`worldYawDeg`、`worldPitchDeg`（`state().fpv` 同样带） |
| 键位说明 / 提示 | `#keys` 增「镜头 左/右 PAN ±75°」「镜头 仰/俯 TILT −25°..+55°」；`#bb-left` FPV 提示加 `Z/X 镜头左右 · T/G 镜头仰俯`；`meta description` 同步 |

> `hold T 300`：`300 ms × 91.7°/s ≈ 27.5°` → 世界俯仰 ≈ **−17.5°**（画面垂直范围 ≈ −46.5°…+11.5°，能看到墙面、
> 台面、家具上沿与灯具）；再 `hold T 300` → ≈ +10°（贴上限）。默认 −45° 时垂直范围 ≈ −74°…−16°，**只看到地面**——
> 这就是 run1/run2 模型认不出房间的直接原因（§8）。

### 2.2 2D 测距扫描 `__SIM__.scan(opts)`

```js
const s = window.__SIM__.scan({ rays: 72, fovDeg: 360, maxRange: 6.0 });
// { level, x, z, yaw, fovDeg, startDeg, rays, maxRange,
//   angles:[0..71 步进 5°，0=正前、+左 −右、相对车头], ranges:[m] }
```

- `rays` 1–360（默认 72）；`fovDeg` 5–360（默认 360，`startDeg` 默认 `−fov/2`）；`maxRange` 0.1–20（默认 6.0）；
  可选 `startDeg`、`yawDeg`（基准朝向偏移）。
- 射线在 XZ 平面与 **AABB** 求交（slab 法，`t∈(0.02, best)`）：4F 用 `world.colliders`（墙/门框/玻璃/家具，
  与底盘 `blocked()` 同一批），1F 用 `world.streetColliders`；4F 另把**低矮可拾取物**（未手持、未入桶、
  `level==='apt'`、未掉落、世界 `y ≤ 0.3`）以 `max(0.06, blockR)` 为半边的方形加入（与 `pickBlocked`
  软碰撞半径一致：Orange 0.06 / Parcel 0.06 / SpareCell 0.06 / FoodWasteBag 0.085）。
- 不做高度遮挡（2D 切片，近地面以上的墙与家具同视）、无噪声；未命中 = `maxRange`。
- 与真实按键同一套 `simulate(dt)`/`stepSim`，`TEL_JS` 每次 `evaluate` 同时取遥测 + 扫描（一次 CDP 往返）。

### 2.3 回归

- `python -X utf8 tools\test_v5.py`：**29/29 PASS**（含 TASK 02 确定性路线 75.5 s、`--file` 离线单文件校验）。
- 离屏探针（临时目录 `_work_20261227_spatial` 下的 `probe_sim.py` 等，交付前已删）：`fpv_pan30_tilt-10.png` 确认云台转动画面变化；
  `probe_blocked.py` / `probe_pt.py` 确认 `scan` 的最近障碍距离与 `blocked()` / `pickBlocked()` 的阻挡一致。

---

## 3. 空间记忆模块 `docs/deploy/spatial_memory.py`

三层表示，一个 JSON 文档（`version: 2`）：

| 层 | 数据结构 | 说明 |
|---|---|---|
| 度量层 | `FloorGrid`（`apt`: x∈[−8,8), z∈[−4,6.4), 160×104 格；`street`: x∈[−8,8), z∈[4.2,9.8), 160×56；res 0.10 m） | 0=未知 `?` / 1=可走 `.` / 2=障碍 `#`；`integrate(x,z,yaw,angles,ranges,maxRange)`：每条射线沿 `r−0.17`（命中）或 `r−0.08`（未命中）以 0.05 m 步长把 UNKNOWN→FREE，命中处 `r−0.03` 标 OCC（机器人所在格永不被墙化）；相邻射线按间隙插值 ≤24 条子射线（消除扇形空隙造成的假 frontier） |
| 语义层 | `landmarks[]` | `name / aliases / category（房间·家具·容器·设施…）/ floor / x / z / yawDeg / desc / confidence / source('model_vision') / first_step / last_step / observations`；`note_landmark()` 合并同名（≤0.9 m 视为同一地标，观测次数 +1）；`find_landmark()` 支持别名/子串（如「厨余垃圾袋」「垃圾袋」「厨房」） |
| 拓扑层 | `places[] / edges[] / trajectory[]` | `observe()`：移动 >0.9 m 记新路点（含 floor/x/z/step + 最近地标名）；相邻路点边 `path`；同层可行走（`line_clear`）且 ≤1.3 m 的短边 `near`；轨迹按 >0.35 m 抽稀；`meta.total_travelled_m` 里程累计 |

**JSON 持久化**：`save()/load()`；`cells` 每行一个 `?/./#` 字符串（紧凑、人可读）；
`meta`：`exploration{scans_integrated,total_travelled_m,max_step_seen,frontier_done[]}`；另有 `landmarks/places/edges/trajectory`。
`avoid` 区是瞬态（不序列化）。工具：`python -X utf8 spatial_memory.py --memory <json> --ascii`。

**A*（`FloorGrid.astar`，v6 调过）**

- 只走 `FREE`，8 邻域，对角不切角；代价 = 步长 × `cell_cost`（离障碍 ≤4 格时 ×1.0–4.2，越贴墙越贵）。
- **`min_clear` 默认 4**（=0.4 m）：底盘半径 `R_COLL=0.33 m`、低矮物阻挡半径 `R_COLL+blockR`，而 OCC 在障碍表面、
  栅格量化误差 ≤0.05 m → 3 格（0.3 m）的「可走」格实际会蹭家具/卡住（v6 前 dry-run 的卡死根因）；
  4→3→2→1 逐级回退，保证已陷在窄处的机器人也能算出脱困路。`path_min_clear()` 给 frontier 排序筛选。
- 启发/展开上限 40000 次、采样上限 30000 节点；路径先 `_snap` 到最近可走格（起点半径 10 格 / 终点 16 格），
  再 `_string_pull`（线段每 0.08 m 采样，必须 FREE 且 `clear ≥ min_clear`；**避开 `avoid` 区**，起点 0.35 m 豁免）
  + `simplify_path(min_turn 12°, min_seg 0.25 m)` → 几段直线 + 转向。
- **`add_avoid(floor,x,z,radius=0.42,ttl=45s)`**：把卡死点周围格子写进 `g.avoid`（过期时间）；A* 对 avoid 格
  代价 ×25、`_seg_ok` 禁止拉直穿过 → 下次路线自然绕开卡点。

**探索建议 `frontier_route(pose, prefer_target)`**

- frontier = `FREE` 格且邻接「深未知」格（5×5 邻域里 ≥17/25 是 UNKNOWN，滤掉射线缝隙/家具边薄条），并要求
  `clear ≥ 3`；0.5 m 聚类去重（同簇取最大连通块 / 最大 clearance）。
- 深未知按 8 邻域 flood-fill 求连通块大小 `sz`；候选排序分 = `距离 − 0.05·sqrt(sz)`（近的优先，但通向大未探明区
  的稍远 frontier 胜出——这才会沿走廊走向厨房而不是拐进旁边小凹槽）；**sticky**：`prefer_target`（上一份简报
  的建议点，0.6 m 内）仍在候选里就置顶，避免连续两步来回改主意。
- 已达到（≤0.5 m）→ `mark_frontier_done`（写入 `meta.frontier_done`，0.8 m 内不再提示）；监督器对「连续 4 次
  简报（≥12 s）都在 0.45 m 内没进展」的 frontier 也记 done 换下一个。
- 对前 14 个候选逐个 A*；总长 <0.6 m 跳过；**`path_min_clear < 4` 的只留作 fallback**（所有 frontier 都只能挤过去
  时才用）；都不行则返回「附近没有可到达的未探索区域」。

**`brief(pose, prop, targets, explore_hint, prefer_frontier, …)`**（每 100 prompt token ≈ 0.5 s prefill，故刻意精简）：

```
[空间记忆｜已建图：4F 公寓｜0.1m栅格]
位置：4F 公寓 (1.80, -1.35) 朝向南(180°)｜手持：无 夹爪：张开 升降0.00m 选中shoulder_pan 雷达[前… 右前…]
地标(方位0°=正前 +左−右；位置=note时小车站位)：        ← 本层地标按距离排序（≤8 个，最近的先）
- 1.2m 右前35° 「厨余垃圾袋」 desc…                      │ 无地标：「本层暂无地标（看到可辨认的地点/物体就 note 名称）」
其他楼层：「绿色厨余桶」@1F 街道层 …                      ← 跨层地标最多 3 条
通行建议（按记忆地图 A*）：                               ← targets 中已记到地标的（≤3 条）
- 去「厨余垃圾袋」：约3.4m：左转50°≈hold A 530 → 前进0.7m≈hold W 1560 → …
探索建议（去未探明区域，按记忆地图 A*）：约2.6m：…（去未探明区域）   ← 阶段1（explore_hint）
  或（任务期无任何通行建议时）探索建议（目标地标还没记到，先去未探明区域找）：…
平面图 0.75m/格 北↑西←东 .=可走 #=障碍 ?=未知 @=小车：     ← 裁剪到已探索包围盒 + 2 m，≤~20 行
局部 0.25m/格：                                           ← 车周 ±1.5 m 精细图
统计：4F 公寓 已探索61.6m² 轨迹32.0m 地标0 扫描158
```

**建议文字格式 `legs_hint()`**：逐段把几何换算成**相对当前朝向**的「转向°≈hold A/D ms → 前进 m≈hold W ms」：
`A/D ms = |Δyaw°| × 1000/94.5`、`W/S ms = 距离 m × 1000/0.45`（`move_ok` 阈值：<5° / <0.12 m 的段省略）；
每份简报最多给 4 段（`max_segments=4`），模型**照抄毫秒**即可，不用自己算。

**测试**：`test_routes.py`（`3 routes in 0.066s; brief 0.008s chars=1019`）、`val_frontier.py`（frontier 排序 /
sticky / 放弃 / 深未知）、`probe_clear.py`、`probe_pathclear.py`、`test_memory_map.py`、`val_supervisor.py`（brief
注入 / 卡死计数 / note 解析）均通过。

---

## 4. sidecar 机器人自主模式（gpu8 `session.py`）

存档：`docs/deploy/gpu8/sidecar_session.py`（2094 行；md5 `ff6fea158d5c9f9d60a14e61f35d2cc3`，已 `cp` 到
`/data/models/deploy/qwen38-27b-vl/vision10fps/session.py` 并 `bash start_sidecar_27b.sh` 重启）。

| 项 | 实现 |
|---|---|
| 判定 | 指令含 `【机器人模式】` / `[机器人模式]` → `_is_robot()`；robot 模式跳过 PLAN 调用（`plan_skipped`）、跳过 stale 画面丢弃、`done` 不触发完成审计（`completion_audits=0`，由监督器事后按仿真状态核对） |
| 系统提示 | `ROBOT_SYSTEM`（稳定前缀，吃 vLLM prefix cache）：角色 = LENEO L-01 视觉自主控制模块；动作语法；按键与速度；8 条规则（一次一个动作；看雷达、<0.5 不前进、撞了先转/退；有通行/探索建议就照它走、每步只做第一项、照抄毫秒；边走边 `note`；电梯流程；夹取流程；只有确证完成才 done） |
| 动作语法（`ROBOT_GUIDED_REGEX`） | `hold 键 [ms]`（键可 `W+J` 组合）、`key 键 [repeat]`、`note 名称`（≤40 字，可带描述）、`wait`、`done 结果`（≤200 字），可带 `进度\nprogress …`；3 字符简写 `键+两位 base36`（×20 ms）仍支持；`note` 在 `browser_live` 是**成功 no-op 动作**（不碰页面），位姿由监督器按当时遥测记 |
| context 注入 | `_question_robot()` = 去掉 marker 的任务说明 + `【空间记忆与本体状态】` 简报（`_robot_context`） |
| 拉取握手 | `_pull_robot_context(tid)`：自增 `seq`，发 `context_request{task_id,seq,step}`，`wait_for(fut, robot_context_timeout_s=1.5)`；`handle_context` 只接受 `seq ≥ _robot_ctx_applied`；`state()` 暴露 `robot_mode / robot_context_chars / robot_ctx_seq / robot_ctx_applied` |
| 校验 | `note` 通过 `browser_live` 的 no-op 适配（`hold`→`page.keyboard.down/up` 真实按住 ms；`key`→`press`；其余照旧）；失败会以 `{"error": …}` 返回并计入 `action_failures` |

**prompt 预算与延迟（gpu8 vLLM 实测）**：`last_prompt_tokens ≈ 1940–2074`（system + 任务说明 + 900–1160 字简报 +
1 帧 448-token 图），模型单步 ≈ **6.8–7.7 s**，整步（简报拉取 + 模型 + 按键执行）≈ **8.3–9.6 s**；输出 8 token
（`hold T 300` / `hold W 890` 一类），3 轮 run 的 `invalid_outputs=0`、`action_failures=0`、`stale_drops=0`。

---

## 5. 监督器 / 驱动 `docs/deploy/omni_robot_7501.py`（985 行）

**职责**：只做「遥测 + 扫描 → 地图 → 简报 → 回填」与两阶段编排；**从不替模型开车**（每个动作都由模型输出、
经 7501→9022→隔离 Chrome CDP 注入按键）。

- `TEL_JS`（一次 CDP evaluate）：`state()` 的位姿/楼层/电梯 phase/升降/选中关节/夹爪/关节角/手持/trash/done/
  toast/odometer + `tilt = fpvRig().worldPitchDeg` + `scan({rays:72, fovDeg:360, maxRange:6.0})`。
- `refresh()`：`hm.observe(pose, scan)`（积分扫描 + 轨迹/路点）；若仿真自动切走 FPV 视角（1F 到站会切 `bins`）
  则 `keep_fpv()` 切回（`fpv_view_switches`）。
- `radar_text(scan)`：360° 扫描按 45° 扇区取最近障碍 → 8 向「前 左前 左 左后 后 右后 右 右前」（≥5.6 m 显示「空」），
  进简报 `雷达[…]`。
- `handle_steps()`：按 `executed_steps` 增量处理（按 task_id/step 去重）；执行成功的 `note` → `split_note()` →
  `hm.note_landmark(name, floor, x, z, yaw_deg, desc, source='model_vision', step)`，写日志
  `[地标] note 「厨房」→ apt (x, z) [房间]`。
- `handle_context()`：`seq > served_seq` 才处理 → `refresh()` → `brief()` → `POST /live/session/context`。
- **`brief()` 顶部注入（按顺序）**——针对 3 轮 run 实测暴露的模型行为做的「显式单步指令」：
  1. `【脱困】`：`_stuck_check()` 在**连续 2 次「驾驶动作后位姿没变」**（位移 <0.06 m 且 |Δyaw|<12°）时触发 → 简报
     最前面写「本次只输出这一个动作：`hold S 450`（后退约 0.2 m 脱困），不要执行下面的探索/路线建议；若执行后仍没动，
     下一步就 `hold A 1900` 掉头」。每次触发同时 `hm.add_avoid(卡点, 半径 0.42 m, ttl 45 s)`，A* 改绕行。
     **只有 `hold W/S/A/D`（含 `W+J` 组合）才计数**：`note`、云台 `T/G/Z/X`、关节键、`wait` 不动是设计使然，不算卡死。
  2. `【抬头观察】`：`explore_hint`（或任意阶段有待找地标）且 `tilt(worldPitchDeg) < −25°` 时，简报最前面写
     「镜头现在朝下 −45°（画面只看得到地面和家具下沿，认不出房间）。本步只输出这一个动作：`hold T 300`（抬头平视…）；
     下一步再按【地标提醒】note 或继续走」。（run1/run2 没有 tilt 遥测也没抬头 → 画面全是地面。）
  3. `【地标提醒】`：目标地标里还没记下的（阶段 1：`电梯口/厨房/厨余垃圾袋` 缺失项；阶段 2：无任何地标时全部 4 个）→
     「还没记下：…。只要画面里出现或你到达了其中某个地点…本步就只输出「note 名称」（如 note 厨房 / note 厨余垃圾袋 /
     note 电梯口 / note 绿色厨余桶 / note 餐桌 / note 1F电梯口）；note 不移动小车，下一步再按建议继续走」。
- `_frontier_progress_check()`：到达上一份探索建议点（≤0.5 m）→ `mark_frontier_done` 换下一处；连续 4 次简报
  （≥12 s）都在 0.45 m 内没进展 → 放弃该 frontier 换下一处。
- **两阶段**（`PHASES`，命令行可覆盖）：

  | 阶段 | 指令要点（只给任务说明，无逐字路线） | targets | 默认预算 |
  |---|---|---|---|
  | 阶段1 探索建图 | 「4F 公寓；电梯在走廊尽头，坐到 1F 是街道层…有探索建议/通行建议就照它走（每步只做第一项、照抄毫秒）…**记地标是阶段1的核心任务**：简报出现【地标提醒】时…单独用一步输出 `note 名称`…没记 note 等于没记住…全记好输出 done 探索完成」 | 电梯口、厨房、厨余垃圾袋 | 60 步 / 420 s，2 次尝试 |
  | 阶段2 TASK 02 | 「把 4F 厨房的厨余垃圾袋丢进 1F 绿色厨余桶：1) 走到『厨余垃圾袋』旁并朝向它（不在本层先坐电梯）2) 夹取：`hold E` 降桅杆、`key 2/3/4` + `J/K` 套住袋子、`key 6` 后 `K` 闭合；简报「手持」显示袋名才算夹住，`hold Q 800` 抬高 3) 带到『电梯口』进轿厢等简报变成 1F 4) 到『绿色厨余桶』旁 `key 6` 后 `J` 松开 5) 画面出现任务完成 → `done`」 | 厨余垃圾袋、电梯口、绿色厨余桶、厨房 | 90 步 / 600 s，2 次尝试 |

- 结束动作：`abort`（engine `/live/session/abort`）→ 写证据 JSON（`phases/records/final/memory/supervisor/stats`）
  → 最后帧 `.jpg`、`evidence_*.map.txt`（summary + 0.4 m ASCII 图 + 最后一次简报全文）→ 复制记忆到
  `docs/evidence/spatial_memory_headless.json`。
- 启动选项：`--headless`（无头回归，默认写 `*_headless.*`；不带则可见窗口 `*_demo.*` + 观看窗口 `/omni`）、
  `--explore-only` / `--skip-explore`、`--load-memory <json>`、`--max-explore-steps/-s`、`--max-task-steps/-s`、
  `--explore-attempts` / `--task-attempts`、`--no-viewer`、`--out`。

---

## 6. 离线验证（不耗模型 / 电池）

| 项 | 结果 |
|---|---|
| `probe_dryrun_explore.py`（无模型，真实 8787 仿真 + `stepSim` 语义一致，镜像监督器的 frontier/卡死/avoid 逻辑 + 真实按键式驾驶） | 70 步、仿真 41.6 s：4F free **45.45 m²**、occ 18.53 m²、explored **63.98 m²**（修前 120 步仅 30.68 m²）；18 路点 / 21 边 / 35 轨迹点、轨迹 29.0 m；第 48–50 步在 W1 墙端卡住 1 次 → 脱困 + avoid 绕行后继续走完；`frontier_done` 2 处（(3.85,2.65)、(−6.15,−1.35)） |
| 根因探针 `probe_blocked.py` / `probe_pt.py` | 卡死点距墙 0.3276 m < `R_COLL` 0.33；`clearance 3`（0.3 m）的格子实际不可走；`pickBlocked` 软半径使袋子/橙子周围 0.39–0.415 m 才真正可走 |
| `gpu8/test_sidecar_robot.py`（gpu8 容器内 37 断言） | **37 PASS / 0 FAIL**：`_is_robot`、parse `hold/key/note/wait/done` + 简写、robot 跳过 PLAN、`done` 不审计、`_pull_robot_context` 发 `context_request{seq,step}`、简报 resolve 后进入下一次 question、超时回退旧简报、proactive push + 旧 seq 忽略、`state()` 暴露 `robot_ctx_seq/applied` |
| `val_frontier.py` / `val_supervisor.py` / `test_routes.py` / `test_memory_map.py` | 全过（brief 1019 字 0.008 s；3 条 routes 0.066 s） |
| `robot_home_sim tools/test_v5.py` | 29/29 PASS（含 `--file` 离线单文件） |

---

## 7. 真机 run（Qwen3.8-27B + vLLM + gpu8 sidecar，全部无头、CDP 注入按键）

公共设置：`--headless --max-explore-steps 50 --max-explore-s 380 --explore-attempts 1 --max-task-steps 50
--max-task-s 380 --task-attempts 1`；每轮 `resetWorld()` + 全新 `HomeMap`；证据/记忆/日志落
`docs/evidence/evidence_v6_robot_headless.*`、`build/omni/robot_memory_headless.json`、`build/omni/robot_run_headless.log`
（run1 / run2 / run3 全部归档在 `docs/evidence/v6_autonomy_runs/run1|run2|run3/`，每轮 5–6 个文件：
`evidence_v6_robot_headless.{json,jpg,map.txt}`、`robot_memory_headless.json`、`robot_run_headless.log`；
`docs/evidence/` 下的同名文件与 `build/omni/robot_memory_headless.json` 是最终轮 run3 的）。

### 7.1 run1（16:39:45–16:52:32，761.5 s）

| 项 | 探索建图 | TASK 02 |
|---|---|---|
| 步数 / 用时 | 41 步 / 381.1 s（timeout） | 40 步 / 380.3 s（timeout） |
| 动作类型 | 41 × `hold`（`W/S/A/D`） | 40 × `hold` |
| `note` / 地标 | **0 / 0** | 0 / 0 |
| 终态 | — | `done=false binned=false held=[] level=apt (−4.45,−0.47)` |

记忆：4F `free 46.17 m² / occ 20.38 m² / explored 66.55 m²`（总 166.4 m²，即 40%），`scans 168`，`travelled 42.86 m`，
`places 28 / edges 40 / trajectory 44`，landmarks 0，street 0 格（没下到 1F）。
sidecar 统计：`prompt_calls 83 / actions_sent 83 / actions_executed 81`（另 2 个在 380 s 到点 abort 边界未执行）、
`invalid_outputs 0 / action_failures 0 / stale_drops 0 / plan_skipped 2 / completion_audits 0`；
`last_prompt_tokens 1940`、`last_latency_s 6.84`、`context_requests_served 83`、`last_context_wait_s 0.45`；
`frames_received 3184`、`fpv_view_switches 0`。
FPV 末帧（`evidence_v6_robot_headless.jpg`）：默认 −45° 画面只见地面、花盆/柜子下沿与 HUD → 模型认不出房间。

### 7.2 run2（16:53:08–17:05:55，760.8 s；加【地标提醒】+ 脱困）

| 项 | 探索建图 | TASK 02 |
|---|---|---|
| 步数 / 用时 | 38 步 / 380.3 s（timeout） | 38 步 / 380.4 s（timeout） |
| `note` / 地标 | **0 / 0** | 0 / 0 |
| 监督器事件 | — | 16:59:45 连续 2 次简报未动（恰在 4F 走廊口 (2.10, 2.15, yaw −90°)，贴住门框/家具）→ 简报顶部注入【脱困】`hold S 450` + `add_avoid` 57 格（45 s 绕行区）→ 模型**执行了** `hold S 450`（该点后方也堵，位移 0）→ 随后模型**自行** `D/A` 转向 + `hold D 1470` + `hold W 2910` 脱困，17:00:56 起恢复移动（(3.09,1.30)→(1.98,0.80)→…） |

记忆：4F `free 42.64 m² / occ 18.93 m² / explored 61.57 m²`，`scans 159`，`travelled 32.04 m`，`places 22 / edges 25 /
trajectory 39`，landmarks 0，street 0。终态 `done=false binned=false held=[] level=apt (−4.37,0.49)`。
sidecar：`prompt_calls 79 / actions_sent 77 / actions_executed 76`、`invalid 0 / failures 0 / stale 0 / repeat_blocks 1`、
`last_prompt_tokens 2074`、`last_latency_s 7.67`、`context_requests_served 79`、`last_context_wait_s 0.21`、`frames 3301`。
**观察**：简报 1051–1165 字已含【地标提醒】，模型仍 0 次 `note`；脱困动作被精确照抄、但因后方亦堵无效时模型能自行
转向脱困（「【脱困】…仍没动就 `hold A 1900` 掉头」因此写进文案）。

### 7.3 run3（17:08:49–17:21:47，764.6 s；最终一轮：tilt 遥测 +【抬头观察】+ 脱困只计驾驶动作）

> 首启（17:06:37）时 `tilt` 遥测取的是 `fpvRig().tiltDeg`（**相对安装角**，默认 0）→ 条件 `tilt < −5` 永不成立、
> 简报与 run2 完全相同（963 字）→ 立即终止、改为发射 `worldPitchDeg`（默认 −45）且阈值 −25°，并把卡死计数限定为
> 驾驶动作后重启（未浪费整轮时间）。

| 项 | 探索建图 | TASK 02 |
|---|---|---|
| 步数 / 用时 | 38 步 / 384.1 s（timeout） | 38 步 / 380.4 s（timeout） |
| 动作类型 | 38 × `hold`（含第 1 步 `hold T 300`） | 38 × `hold` |
| `note` / 地标 | **0 / 0** | 0 / 0 |
| 监督器事件 | 1 次【抬头观察】（seq=1 简报 891 字）→ 模型执行后简报转为【地标提醒】（seq=2 963 字）；无卡死、无到达/放弃 | 无（仅最后 1 步 `hold W 1710` 被挡、一步后到点；未连续 2 次，不触发脱困） |

- 轨迹范围：探索期在 4F 东侧 x 1.76…4.84、z −2.43…3.13（走廊 / 电梯厅一带）；任务期继续开进西侧
  x −4.37…3.62、z −2.42…2.12（客厅 / 厨房 / 餐桌一侧）。
- 记忆：apt `free 42.56 m² / occ 18.34 m² / explored 60.90 m²`；`scans 158`；`travelled 37.35 m`；
  `places 24 / edges 29 / trajectory 41`；landmarks 0；street 0。
- sidecar：`prompt_calls 78 / actions_sent 77 / actions_executed 76`、`invalid 0 / failures 0 / stale 0 /
  repeat_blocks 0 / plan_skipped 2`、`last_prompt_tokens 2072`、`last_latency_s 7.67`、`context_requests_served 78`、
  `last_context_wait_s 0.34`、`frames 3232`、`fpv_view_switches 0`。终态 `done=false binned=false held=[] level=apt (−2.65, 0.32)`。
- **关键观察**：模型第一步**精确照抄了**【抬头观察】的 `hold T 300`（tilt 0 → ≈+27.5°，世界俯仰 −45° → ≈−17.5°，
  画面已平视），简报随即从【抬头观察】切成【地标提醒】；此后 75 步全部是按探索建议的驾驶动作，**再没动过云台、0 次 `note`**。
  即「抬头」这一显式单步指令能被执行，但「从画面认出房间 / 垃圾袋并输出 `note`」这一步没有发生。
- 三轮合计 v6 已执行的自主动作 233 个（81+76+76，均 `hold`；另 2 个在 abort 边界未执行），`note` 0 个；
  4F 覆盖 free 42.6–46.2 m² / explored 60.9–66.6 m²（全层 166.4 m² 的 37–40%），最远走遍东侧走廊 + 西侧客厅/厨房区，
  **始终未进电梯到 1F**（street 层 0 格）。

---

## 8. 限制与根因（如实）

1. **模型从不自发 `note` → 语义地标 0 个 → 任务期无可导航目标**（3 轮、共 233 个已执行动作、0 次）。
   已尝试并验证无效/部分有效的手段：① 系统提示写「看到可辨认的地点立刻 note」（run1）→ 0 次；
   ② 简报顶部【地标提醒】明列缺哪些地标 + 示例 + 「本步只输出 note 名称」（run2）→ 0 次；
   ③ 加 `worldPitchDeg` 遥测 +【抬头观察】`hold T 300`（run3）：模型**照抄执行了** `hold T 300`（第一步即执行，
   画面由 −45° 抬到 ≈−17.5° 平视），但随后仍优先执行「探索建议」的驾驶动作、75 步内再没动云台，也未输出 `note`。
   推断：27B 在「有 A* 建议可照抄」时倾向继续驾驶；且它无法把低分辨率 FPV 画面里的家具/门洞稳健对应到
   「厨房 / 厨余垃圾袋 / 电梯口」这些语义标签（起点附近是客厅，确实还不该 note；但走完 4F 东侧走廊 + 西侧客厅/厨房也没 note）。
   若要继续，方向应是「到达 frontier 后强制停一步做视觉问答/分类（由监督器触发 `note` 候选）」或给语义检测器，
   而不是继续加长提醒。
2. **没有地标时任务期退化为探索**：阶段 2 简报无通行建议时监督器会加「探索建议（目标地标还没记到，先去未探明区域找）」，
   所以 run1/run2 的任务期实际仍在 4F 开图（这也是 4F 覆盖能到 42–46 m² 的一部分原因），而不是去夹垃圾袋。
   TASK 02 的**夹取 / 乘梯 / 投放全流程在自主模式下均未被触发**（`held=[]`、未到 1F），只在 v5 逐字路线（`route_v7`）里验证过。
3. **FPV 默认朝下**：−45° 机位是 v5 标定的（只看地面），云台 `T/G` 范围 −25°…+55°（世界 −70°…+10°）。
   `hold T 300` 一步到 ≈−17.5°，模型能按【抬头观察】照抄（run3 第 1 步），但**自己不会想到去转云台 / 左右看**
   （3 轮里 `Z/X/G` 0 次、`T` 仅 run3 的 1 次；`fpv_view_switches 0`），只能靠监督器在简报里显式要求。
4. **栅格量化 / 贴墙卡死**：0.1 m 栅格的 OCC 标在障碍表面（量化误差 ≤0.05 m），`clearance 3`（0.3 m）< `R_COLL 0.33 m`，
   且 4F W1 墙端 2 cm 薄墙垛会造成 0.3276 m 的楔形死锁 → 已用 `min_clear≥4` 回退、`add_avoid` 绕行、驾驶动作
   卡死计数 +【脱困】`hold S 450` 缓解；run2 的脱困点后方也是堵的，最终靠模型自行转向，说明**单一「后退」不一定够**。
5. **步时 ~8.5–9.6 s**（模型 6.8–7.7 s + 画面/按键/握手）→ 380 s 预算只够 38–41 步；整轮两阶段 13 min。
6. **单会话串行**（vLLM `max-num-seqs 1`）；gpu8 重启后需手动拉起 vLLM/sidecar。
7. v5 逐字路线能力不受影响（route_v7 仍 2.5–2.7 min 完成 TASK 02，`test_v5.py` 29/29 PASS）；v6 与 v5 是两套模式：
   v6 指令不带逐字 marker、带 `【机器人模式】`。

---

## 9. 复现步骤

前置：7501 / 9022 / 8787 在线（`omni_demo_7501.ensure_services()` 自检），gpu8 vLLM + sidecar 在线
（v5 文档 §2）。sidecar 改动在 `docs/deploy/gpu8/sidecar_session.py`（存档），部署与单测：
`python -X utf8 docs\deploy\gpu8\deploy_sidecar.py`（scp → `start_sidecar_27b.sh` 重启 → 容器内跑
`gpu8/test_sidecar_robot.py`；`--test-only` 只跑单测）。

```powershell
# 0) 省电：先看电池（充电中再跑；BatteryStatus=2 表示接交流电）
(Get-CimInstance Win32_Battery | Select-Object EstimatedChargeRemaining, BatteryStatus)

# 1) 无头自主两阶段（默认预算：探索 60 步/420s + 任务 90 步/600s，约 18–20 min；可用参数压缩）
python -X utf8 D:\project_ai\mini_code_omni\docs\deploy\omni_robot_7501.py --headless `
  --max-explore-steps 50 --max-explore-s 380 --explore-attempts 1 `
  --max-task-steps 50 --max-task-s 380 --task-attempts 1

# 2) 只探索 50 步（约 8 min）
python -X utf8 D:\project_ai\mini_code_omni\docs\deploy\omni_robot_7501.py --headless --explore-only `
  --max-explore-steps 50 --max-explore-s 380 --explore-attempts 1

# 3) 可见窗口演示（仿真窗口 + 7501 观看窗口，结束时保留最终画面）
python -X utf8 D:\project_ai\mini_code_omni\docs\deploy\omni_robot_7501.py

# 4) 离线：空间记忆 / 路线 / 监督器自测（不耗模型）
python -X utf8 D:\project_ai\mini_code_omni\docs\deploy\spatial_memory.py --memory build\omni\robot_memory_headless.json --ascii
cd D:\project_ai\robot_home_sim; python -X utf8 tools\test_v5.py
```

输出：`docs/evidence/evidence_v6_robot_headless.{json,jpg,map.txt}`、`docs/evidence/spatial_memory_headless.json`、
`build/omni/robot_memory_headless.json`、`build/omni/robot_run_headless.log`。
无头模式在 `atexit` 里 `stop_omni_session()` + `kill_omni_chrome()`：**只杀**命令行含 `mini_code_omni\build\omni\`
的 Chrome（隔离浏览器 profile / 观看窗口），绝不碰用户自己的 Chrome。

---

## 10. 文件清单与省电说明

| 文件 | 说明 |
|---|---|
| `D:\project_ai\robot_home_sim\src\main.js` | v6：FPV 云台（`Z/X/T/G`、`fpvCam`、`setFpvCam`、`fpvRig` 新字段）、`__SIM__.scan()`、键位/提示/meta |
| `D:\project_ai\robot_home_sim\index.html` · `dist\robot_home_sim.html` | 重建单 HTML（2,646,801 B，sha256 `36EF38C3AE35D6EB…`，两者相同；含 `scan`/`setFpvCam` 与云台键位） |
| `D:\project_ai\robot_home_sim\README.md` | 新增「v6 · 可转 FPV 云台与 2D 测距扫描」小节 + API 表行 |
| `docs\deploy\spatial_memory.py` | 空间记忆模块（1335 行；占据栅格 / 语义地标 / 拓扑图 / A* / frontier / brief / JSON / CLI） |
| `docs\deploy\omni_robot_7501.py` | v6 监督器 + 两阶段驱动（985 行；遥测/scan → HomeMap → 简报；note→地标；脱困/抬头/地标提醒；证据；省电清理） |
| `docs\deploy\gpu8\sidecar_session.py` | sidecar 存档（含 robot 自主模式与 context 拉取握手；已部署 gpu8） |
| `docs\deploy\gpu8\deploy_sidecar.py` · `test_sidecar_robot.py` | sidecar 部署/重启/单测脚本（37 断言，`--test-only` 可单跑） |
| `docs\evidence\evidence_v6_robot_headless.json/.jpg/.map.txt` | 最终轮（run3）证据：两阶段记录、记忆摘要、ASCII 图、末帧、最后简报全文 |
| `docs\evidence\v6_autonomy_runs\run1|run2|run3\` | 三轮 v6 run 的完整归档（每轮 5–6 个文件；run3 含 `spatial_memory_headless.json`） |
| `docs\evidence\spatial_memory_headless.json` · `build\omni\robot_memory_headless.json` | 同一份空间记忆 JSON（可 `--load-memory` 复用） |
| `build\omni\robot_run_headless.log` | 逐行日志（每步动作、位姿、简报 seq/字数、监督器事件、地标） |
| `docs\omni-3d-sim-task02-v6-autonomy.md` | 本文档；`docs\omni-3d-sim-task02.md` 顶部加 v6 链接 |

**省电**：3 轮 run 全部 `--headless`（无可见窗口，`browser_headless=true`），每次会话结束即停 7501/9022 会话并只杀
omni profile 的 Chrome；gpu8 侧只在调用期间有负载；单轮两阶段最多 ~13 min，不重跑已失败轮次（run1 → run2 → run3
各只加一处有针对性的修正）。
