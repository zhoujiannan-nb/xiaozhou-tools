# 需求与验收标准（持久化台账）

> **本文件是用户需求的唯一持久化台账。**
> 规则：
> 1. 每次开始工作前先读本文件，确认当前要满足哪些要求、哪些还没做到。
> 2. 用户每提出一条新要求，立即追加到「§1 需求清单」，并转成「§2 验收标准」里可检验的条目。
> 3. 每完成一个里程碑 / 每次实测后，更新「§3 状态」与「§4 变更日志」。
> 4. 定期整理：合并重复、修正过时描述、把已验收的条目标注证据文件。
> 5. 本文件随代码一起提交，不放进临时目录。

最后整理时间：2026-12-27

---

## §1 需求清单（用户原话 / 直接诉求）

| # | 日期 | 来源 | 要求 | 状态 |
|---|------|------|------|------|
| R1 | 2026-12-25 | 用户 | 把 `https://github.com/zhoujiannan-nb/xiaozhou-tools` 克隆到 `project_ai` 下并读懂项目用途 | ✅ 已完成 |
| R2 | 2026-12-25 | 用户 | 主要接 **3D 模拟** + **minicode 的 omni 分支** 继续工作 | ✅ 已完成（robot-home-sim + mini-code-omni 已跑通） |
| R3 | 2026-12-25 | 用户 | 实现**基于视觉视频模型的机器人任务线上仿真环境**（模型看画面自主决策，完成机器人任务） | ✅ v5 已跑通 TASK 02；v6 自主模式进行中 |
| R4 | 2026-12-25 | 用户 | 先跑一下、试一下，定位并解决现有问题；需要模型就用 `ssh gpu80`（实际机器名 `gpu8`，115.231.162.180） | ✅ 已用 gpu8 的 vLLM:9010 + sidecar:9012 |
| R5 | 2026-12-25 | 用户 | **机器人必须可以迁移到线下真实环境**（不能只依赖仿真专有能力） | ✅ 架构/实现/文档已完成（HAL + 真实部署模式 + 参考桥 + 迁移文档）；真机 ROS2 驱动为骨架，待真机实测 |
| R6 | 2026-12-25 | 用户 | **把要求/验收标准持久化记录到一个文档里，定时整理并读取**，避免做着做着忘记前面要求 | ✅ 本文件 |
| R7 | 2026-12-26 | 用户 | **解决推理时延**：每一步除图片处理外还有模型「思考」耗时导致机器人卡顿；可通过关思考 / 换更强模型解决；gpu8 所有卡可调度，ds4.1 量化部署（strata-dsv41）可关掉腾资源；确认是否有更大的 Qwen3.8 模型可用 | ✅ 已完成（见 D1–D5） |
| R8 | 2026-12-26 | 用户 | **无户型图 / 陌生环境的通用空间记忆**：机器人被拉到陌生房间先自主探索，把 3D 空间信息转成它能读懂的分层空间存储——楼层 → 房间编号（1号/2号/3号…）→ 多角度观测 → 房间关系（拓扑）→ 存档；必要时生成示意图（SVG/平面图） | 🔄 进行中（见 E1–E5） |
| R9 | 2026-12-26 | 用户 | **仿真器只当操控器，不向机器人暴露空间真值**：目前把仿真坐标系（x/z/yaw/floor/scan/物体真值）直接给机器人是有问题的——现实中机器人没有这些注入，空间信息必须靠机器人自己探索得到；仿真器只负责执行动作 + 回传相机/传感器读数 | 🔄 进行中（见 F1–F5） |
| R10 | 2026-12-26 | 用户 | **任务分解 agent + 工具化子任务注入**：执行新任务时，先把任务拆成需要拼接的子任务/工具调用（去某房间、找物体、夹取、乘梯、投放…），每个子任务用独立上下文注入、专注干一件事；通过调取工具或展开压缩信息知道「现在在哪个房间、要去哪个房间」 | 🔄 进行中（见 G1–G4） |
| R11 | 2026-12-26 | 用户 | **通用操控（模型自主 + 手机 APP 遥控）**：仿真环境既能由模型自主操控，也能由手机 APP 遥控（前后左右、云台翻转、机械臂拿取、升降）；机械臂走低成本摄像头方案（类似遥控挖机/遥控机器人），不依赖训练专用垂直模型 | 🔄 进行中（见 H1–H3） |
| R12 | 2026-12-26 | 用户 | **视觉闭环短指令改进探索（独立任务）**：当前「取最新动作帧 → 输出短指令」的环，探索模型层面/架构层面有没有更好的改进方案（GPU8 今明两天可用） | 🔄 进行中（见 I1–I4） |

---

## §2 验收标准（可检验）

### A. 线上仿真链路（R2/R3/R4）

- [x] **A1 服务链路可启动**：`8787` 仿真页（`robot-home-sim/server.mjs`）→ `7501` Go 客户端 → `9022` computer-use engine → 隔离 Chrome CDP `9333` → gpu8 sidecar `9012` → vLLM `9010`（Qwen3.8-27B-FP8）。
- [x] **A2 v5 逐字模式完成 TASK 02**：`omni_demo_7501.py` 在 4F 厨房夹取厨余垃圾袋 → 乘电梯下 1F → 投入绿色厨余桶，`done=True, binned=True`。
  - 证据：`docs/evidence/evidence_v5_task02_fix2.json`（161.9s，44 步，模型单步 avg 1.66s）。
- [x] **A3 v5 街道段修复**：`REF_YAW` 校正窗口 ±1.9°、`street_west_run` 分段闭环 + 车道 z=8.78，解决卡在街道小柱 collider 的问题。
- [x] **A4 v6 自主模式完成 TASK 02**：`omni_robot_7501.py` 在无逐字路线指令下，模型看 FPV 画面 + 空间记忆简报，自主完成探索建图 + TASK 02。
  - 证据：`docs/evidence/v6_autonomy_runs/run9_full/`（**run9 全流程无预载记忆**：探索 38 步 / 360.5 s timeout，任务 58 步 / 476.1 s `done`，总 836.6 s，`done=True binned=True`，终态 street (−3.16, 8.55) yaw −180°，96 动作 0 失败 / 0 无效输出，地标 3 个，记忆 35.1 KB）；`run14_bigmodel_512_done/`（大模型 512px，探索 40 步 / 69.4 s + 任务 92 步 / 190.0 s = 260.2 s，`done=True binned=True`，132 动作 0 失败 / 0 无效输出）；`run11_bigmodel/`（256px，232.6 s，done+binned）。另有 run6（载入 run5 记忆，54 步 / 480 s）首次完成。
- [x] **A5 v6 强制视觉问答（v6.1）有效**：模型在强制 `note` 步骤能正确识别地点，且被拒绝的误报不污染地标。
  - 证据：run4（6 次触发 6/6 输出 `note`，接受 3 拒绝 3）；run9 探索 8 次触发接受 5（客厅×2、走廊×3）拒绝 3（电梯口/餐桌/走廊 位置不符），任务期 3 次触发接受 1（绿色厨余桶 @ 1.09 m）拒绝 2（厨房/绿色厨余桶 5.64 m 不符）；run14（大模型 512px）asked 15 / accepted 8 / rejected 20（认出厨余垃圾袋、绿色厨余桶）；run11（256px）asked 11 / accepted 3 / rejected 19。`docs/evidence/v6_autonomy_runs/run4_qa/`、`run9_full/`、`run11_bigmodel/`、`run14_bigmodel_512_done/`。

### B. 可迁移到线下真实环境（R5）

- [x] **B1 监督器不依赖仿真真值**：核心逻辑（遥测→空间记忆→简报→动作记录）不调用 `__SIM__` 真值；`ground_truth()` 校验可通过 `--no-gt-verify` 关闭，真实部署默认关闭。
- [x] **B2 硬件抽象层（HAL）**：监督器只依赖 `RobotBackend` 接口（`read/keep_fpv/ground_truth/reset/close`）；提供 `SimBackend`（CDP/`__SIM__`）与 `HttpRobotBackend`（真实机器人/ROS2 桥 HTTP）。
- [x] **B3 引擎侧机器人视频源**：`9022` engine 支持 `robot` 目标（`RobotStream`：从机器人桥拉相机帧、把 `hold/key/note/wait/done` 动作下发到机器人桥），不再只支持浏览器/窗口。
- [x] **B4 真实机器人桥参考实现**：`robot_bridge.py` 提供 `GET /telemetry`、`GET /frame.jpg`、`POST /action`、`POST /reset` 契约，并给出 ROS2 话题映射（`/scan`、`/odom`、`/joint_states`、相机、`/cmd_vel`、夹爪/升降）。
- [x] **B5 空间记忆可配置地图边界**：`spatial_memory.py` 支持通过配置替换/扩展楼层边界（`configure_floors()` + `--map-config`，不再写死仿真 `apt/street` 坐标）。
- [x] **B6 动作语言硬件无关**：`hold/key/note/wait/done` 与按键语义（W/S/A/D 底盘、J/K 关节、6 夹爪、E/Q 升降、T/G 云台）在真实机器人上有明确映射表，sidecar 提示词不依赖仿真。
- [x] **B7 真实部署文档**：`docs/omni-real-robot-migration.md` 说明接口契约、传感器/执行器映射、标定项、安全限制（急停/限速/看门狗）、与仿真差异。
- [x] **B8 离线验证**：用 `MockRobotBackend` / 本地 mock 桥在无仿真、无真机条件下跑通 `--backend http --no-gt-verify` 的监督器路径（证明不触碰 `__SIM__`）。证据 `docs/evidence/real_robot_migration/`。

### C. 文档与证据（R6）

- [x] **C1 需求台账**：本文件存在、随进展更新。
- [x] **C2 v5 文档更新**：`docs/omni-3d-sim-task02.md` 补充街道段修复（§5.2 第 5 条、§6.4、§8）与最新证据。
- [x] **C3 v6 文档更新**：`docs/omni-3d-sim-task02-v6-autonomy.md` 补充 v6.1 强制视觉问答实测（§7.4）与真实迁移章节（§11）。
- [x] **C4 证据归档**：`docs/evidence/evidence_v5_task02_fix2.*`、`docs/evidence/v6_autonomy_runs/run1|run2|run3|run4_qa|run5_cov_explore|run6_skill_task|run7_full|run8_fine_align|run9_full|run10_bigmodel|run11_bigmodel|run12_bigmodel_512|run13_bigmodel_512_90|run14_bigmodel_512_done/`、`docs/evidence/real_robot_migration/`（未覆盖历史证据）。
- [x] **C5 临时目录清理**：`_work_20261225_omni_run` 已删除；`_work_20261226_v6probe` 在 run9 证据归档后删除（证据已归档到 `docs/evidence/`）。

### D. 推理时延与模型能力（R7）

- [x] **D1 释放 gpu8 资源**：停掉 `strata-dsv41`（ds4.1 量化部署，原占 17–20 GB/卡），8 卡空闲显存 ≥ 20 GB/卡。
  - 证据：已停 `strata_control.runtime` / `serve.server` / `strata-dsv41`，8 卡各释放 17–20 GB；27B 容器 `qwen38-27b-vl` 已停。
- [x] **D2 关思考**：确认 vLLM 请求带 `chat_template_kwargs: {"enable_thinking": false}`（模板默认 `enable_thinking` 未定义 = 开思考、`reasoning_effort=xhigh`，实测会多花 ~10 s 并把推理文字混进 content）；实测关闭后 completion tokens 与单步时延。
  - 证据：`vllm_client.py` 已带 `enable_thinking: false`；27B 实测关思考 1.28 s / 7 tok，开思考 `reasoning_effort=low` 1.75 s / 4 tok（答错），默认开思考 11.24 s / 64 tok 且推理文字混进 content；大模型 `--reasoning-parser qwen3` + `enable_thinking=false` 无 reasoning 输出，completion 7–8 tok。
- [x] **D3 27B 满显存重配**：`gpu-memory-utilization 0.13 → 0.85`、去掉 `--cpu-offload-gb 1.2`、`max-num-batched-tokens 256 → 2048`、`max_pixels 87808 → 200704`、`max-model-len 4096 → 8192`；实测长简报（~2000 prompt tokens + 图）单步时延对比。
  - 证据：`start_27b_full.sh`（另加 MTP spec=2）；实测 prompt 419–1315 tok → 3.1–3.7 s（warm），text-only 211 tok → 2.08 s，1 tok → 1.32 s（固定开销 ~1.3 s + ~0.15 s/tok）；旧配置 7.68 s。
- [x] **D4 评估更大模型**：gpu8 上有 `Qwen3.8-Flash-Next-W4A16-AutoRound`（Qwen4Exp MoE，169 GB，部署目录 `Qwen3.8-Flash-Next-W4A16-AutoRound-server-vision10fps`，9007 vLLM + 9011 sidecar）；实测其单步时延与动作行照抄准确率，决定是否切换。
  - 证据：已切到 `qwen3.8-flash-next` @ :9007（TP4×PP2+EP，MTP spec=1，KV fp8 + CPU KV offload 64 GB，`--enable-mm-embeds --enable-prompt-embeds`，`--reasoning-parser qwen3`）；单步 0.38–0.52 s（prompt 472–2375 tok + 图，completion 7–8 tok）；动作行照抄准确率 100%（run10–run14 共 0 失败 / 0 无效输出 / 0 stale）。新增 `start_vllm_hi.sh`（`MM_SHORT` 图片预算，默认 262144 ≈512px）；sidecar `start_sidecar_27b.sh` 默认改指 :9007。
- [x] **D5 复跑验证**：用新配置复跑 v6 全流程（探索 + TASK 02），确认 `done=True binned=True` 且单步时延明显下降；证据归档。
  - 证据：`docs/evidence/v6_autonomy_runs/run11_bigmodel/`（256px，探索 40 步 / 74.0 s + 任务 70 步 / 157.5 s = **232.6 s**，`done=True binned=True`，单步模型 0.52 s）；`run14_bigmodel_512_done/`（512px，探索 40 步 / 69.4 s + 任务 92 步 / 190.0 s = **260.2 s**，`done=True binned=True`，QA asked 15 / accepted 8 / rejected 20）；另有 run10（修前 stopped）、run12/run13（512px 未完成）归档。对比 run9（27B 旧配置 836.6 s / 单步 7.68 s）：**总用时 3.2–3.6× 提速，单步模型时延 15–20× 提速**。

### E. 分层空间记忆与无户型图探索（R8）

- [x] **E1 房间发现与编号**：探索后自动把自由空间分割成房间（R1..Rn），每间有编号、语义标签（模型 note 或默认）、楼层、边界/面积。
  - 证据：run7（honest 探索 80 步）`rooms` 4 个（R4 厨房 6.11 m²、R5 房间 4.45 m²、R6 厨房 7.22 m²、R7 客厅 9.67 m²），每间含 `id/floor/label/label_source/area_m2/centroid/bbox/landmarks/views/neighbors/first_seen/last_seen`；run6 同样 5 间。`docs/evidence/honest_runs/run7_scanodom/evidence_explore.json`、`build/omni/robot_memory_headless_honest.json`。
- [x] **E2 多视角存储**：每个房间记录多个观测视角（位姿 + 朝向 + 时间 + 可选截图），地标归属到房间。
  - 证据：run7 `views` 44 条（`t/step/floor/x/z/yaw`），房间 `views` 字段归属（R4 16 条、R6 2 条、R7 16 条），地标 `observations/steps` 记录多步观测；`views` 触发条件 移动≥0.6 m / 转≥30° / 15 步。
- [x] **E3 拓扑关系**：房间之间 / 房间与走廊 / 电梯的连接关系（门/通道边）可查询、可存档。
  - 证据：run7 `topology` 4 条（R5–R6、R6–R4、R4–R7、R6–R7，含 `kind: door`、门位置 `x/z`、`width_m`），`places` 12、`edges` 17；`HomeMap.route()` A* 与 `brief()` 的「通行建议」直接查询该拓扑。
- [x] **E4 存档与可读图**：`robot_memory.json` 含分层结构（floors → rooms → landmarks/views → topology），并导出 SVG 平面图（房间编号/地标/轨迹/机器人）。
  - 证据：`robot_memory_headless_honest.json` 顶层 `floors/landmarks/places/edges/rooms/topology/views/trajectory/exploration`；`run7_scanodom/evidence_explore.svg`（258 KB）、`run6_scanodom/evidence_explore.svg`（238 KB）、`run7_scanodom/evidence_explore.map.txt`（ASCII 图）。
- [x] **E5 无户型图冷启动**：`--fresh`（空记忆）探索后生成上述结构；`--load-memory` 复用。
  - 证据：run6/run7 均为 `--fresh` 冷启动（无预载记忆）生成完整分层结构；`--load-memory` 复用见 `docs/evidence/v6_autonomy_runs/run6_skill_task/`（载入 run5 记忆）与 `run8_agent`（`--fresh` 全流程 + agent）。

### F. 仿真器只当操控器 / 去真值化（R9）

- [x] **F1 传感器接口**：监督器只从 `RobotBackend` 拿传感器数据（相机帧、轮式里程计、可选激光、本体 proprioception、离散楼层号）；不读 `__SIM__.state().robot.x/z/yaw`、`pickables`、`foodBin` 等真值。
  - 证据：`robot_backend.py` `SimBackend(honest=True)` 只注入 `TEL_JS_HONEST`（`x/z/yaw` 由 `ScanOdom` 积分、`scan` 来自 `Ye.scan` 相对距离、楼层号 L0/L1、proprioception），`supports_ground_truth=False`；run7 证据 `backend.sensors` 列出 7 类传感器、`hardware_agnostic: "no __SIM__ in the control loop"`。
- [x] **F2 里程计自估计**：位姿由执行动作积分（轮式里程计模型，可加噪声/漂移），坐标系为机器人自身 odom 帧（起点 (0,0,0)），不是仿真世界坐标。
  - 证据：`ScanOdom` 用轮式里程计 + 陀螺 yaw-rate 积分（`--odom-noise` 可加噪声/漂移）；odom 帧换算 `x_odom=1.8-x_sim, z_odom=-1.35-z_sim, yaw_odom=yaw_sim-π`；run7 起点 (0,0,0) yaw 0，`odom_frame` 字段记录 robot-centric 约定。
- [x] **F3 物体感知**：`object_pose` 改为受限检测器（相机 FOV/距离内、带噪声），不是全局真值。
  - 证据：`SimBackend._honest_object_pose` 按 FOV/距离门控 + 噪声（`--detect-noise --detect-max-dist --detect-half-fov`）；run7 日志「note 厨余垃圾袋 → 与当前位姿不符（检测器当前没看到）→ 不记地标」，仅检测器看到才记 `source: model_vision+detector`。
- [ ] **F4 去真值化后仍能完成**：`--honest` 模式下跑通探索 + TASK 02（`done=True binned=True`），证据归档。
  - 现状（2026-12-27，未达成）：run15（honest + `--agent`）探索 80 步 / 179.6 s、任务 120 步 / 145.2 s，pick 17/17 跑了 3 次均未夹住（odom 漂移 0.2–0.3 m），子任务 3/7 pending，200 次工具调用，终态 `done=False binned=False held=[] level=L0 (-3.08,0.56)`；模型把「电梯口」记在 (-0.94,-2.6)（真实门 odom ≈(-1.7,-6.5)）。**R9.4 修复**：`_visual_servo` 改为纯机器人系误差 `(ef,el)`（不再按 dpsi 旋转、不再用 odom 目标点转向），前向 `hold W/S`、横向用 3 行批 `hold A/D 950 → hold W <ms> → hold D/A 950`（±40° 检测 FOV 下转 90° 会丢目标），`aligned` 仅要求物体在机器人系标定点 `(fwd_des=0.387, left_des=0.151)`；`held` 分支与 skill 启动改用 `pose0`/容差 0.15 m。离线 `test_servo.py` 7/7 漂移用例通过（baseline 1 步、too_close_0.25 4 步、too_far_0.25 2 步、lateral_0.20 2 步、yaw_±15 2–4 步、combo 3 步，全部 `held=['Food waste bag / 06']`，输出 `_work_20261226_honest/test_servo_out3.txt`）。**run16（R9.4 实测）**：探索 80 步 / 147.4 s（L0 已探明 74.83 m²、5 房间 6 边）+ 任务 120 步 / 281.0 s；**pick 成功**（3 行横向批 `hold D 950 → hold W 230 → hold A 950` 后 17 步技能，第 10 步 `hold K 580` 夹住 `held=['Food waste bag / 06']`），子任务 4/7（去厨房 ✓ 找厨余垃圾袋 ✓ 夹取 ✓ 去电梯口 ✓）；未完成原因：模型把「电梯口」记在客厅/厨房/东侧房间（错误候选），唯一靠谱的候选 (-1.30,-3.56) 朝南（真实门在 2.9 m 外）在 `hold W 4000` 两次后因机器人停在电梯走廊东侧 0.1 m 处被墙挡住、旧 `_elev_try` 以「离开 >1.2 m」误判为失败并标坏；终态 `done=False binned=False held=['Food waste bag / 06'] L0 (8.98,-2.72)`。**R9.5 修复**：`_door_shift_hint`（地图 ±0.3 m 车体宽度检查前方 1.2 m 是否可通行；被挡则找左/右 0.4–0.8 m 的可行横向偏移并输出 3 行批「转 90°→前进偏移→转回」）+ `_elev_try` 改为「沿 pyaw 前进算接近、被挡（已试过横向偏移）或离开门朝向才算失败」；`task_agent.context()` 在 `held` 且 pick 技能未走完时继续提示剩余收臂步骤（run16 第 26 步模型直接按路线开走、机械臂没收）。离线 `test_elev_shift.py` 在 run16 记忆上验证：step60 输出 `hold A 950 / hold W 890 / hold D 950`，平移后前方畅通；`test_stow_hint.py` 验证收臂提示。**run17（R9.5 实测）**：探索 80 步 / 169.7 s + 任务 120 步 / 298.6 s；**电梯口被模型自己找到并乘梯验证**（探索中乘梯 3 次：L0→L1→L0→L1；记忆 `电梯口 L0 (-2.29,-5.91) source=elevator_ride obs=10`、`L1 (-0.15,0.59) source=elevator_ride obs=7`；任务第 5 步乘梯回 L0）；子任务 1/7（去厨房 ✓，找厨余垃圾袋 pending）；未完成原因：**厨余垃圾袋地标没记上**——探索第 12 步机器人距袋 1.49 m、袋在检测器 ±40° FOV 内（rel -24°）但模型没 note，第 15 步模型在 rel 114° 时 note 厨余垃圾袋被检测器拒绝；任务阶段模型在公寓东侧反复 note 厨余垃圾袋（均被拒），从未回西侧厨房；终态 `done=False binned=False held=[] L0 (4.94,-3.25)`。**R9.6 修复**：`_detector_note_line`（honest 模式下相机检测器当前看到「厨余垃圾袋」/「绿色厨余桶」且该层未记录或记录位置距检测位置 >1.0 m 时，简报直接提示「本步只输出 note 厨余垃圾袋」；agent 路径插在子任务上下文之后、探索路径加入 remind）；离线 `test_det_note.py` 5 例通过。**run18（R9.6 实测）**：探索 80 步 / 164.6 s（L0 已探明 44.96 m²、5 房间 5 边，探索中未到南侧电梯走廊）+ 任务 120 步 / 382.0 s；**R9.6 生效**（探索第 4/10/53 步检测器看到厨余垃圾袋 → 模型 note 被接受，`厨余垃圾袋 L0 (-3.30,0.31) source=model_vision+detector`）；**R9.5 收臂提示生效**（pick 17/17 完整走完含收臂，第 10 步 `hold K 580` 夹住 `held=['Food waste bag / 06']`）；子任务 4/7（去厨房 ✓ 找厨余垃圾袋 ✓ 夹取 ✓ 去电梯口 ✓）；未完成原因：模型把「电梯口」记在厨房西北角 (-3.51,0.78)（错误候选），机器人到 (-3.83,0.99) 被墙挡住（along=0.38 < 0.4 且地图无可行横向偏移、`_door_shift_hint` 返回 None），旧 `_elev_try` 的「被挡」条件要求 `along>=0.4 且 shift>=1` 永不成立 → 候选一直没被标坏，任务第 26–120 步在角落反复 `hold W 2000/4000`、`hold S 450`、转向（脱困 5 次）；终态 `done=False binned=False held=['Food waste bag / 06'] L0 (-3.85,0.96)`；147 次模型调用、201 动作 200 执行、0 失败/0 无效。**R9.7 修复**：`_elev_try` 被挡判定改为「W 动作且 moved<0.06 且（along>=0.15 或 dd<=1.0）」即计一次失败（不再要求 shift>=1），横向位移 dlat>0.15 m 才重置计数（后退不重置）；`_skill_hint` 在 pick 序列已走完（17/17）时清空 skill 并返回 []（不再落到 drop 分支导致简报重复输出两条【换层】）；离线 `test_r97.py` 通过（run18 错误候选 2 次被挡即标坏并隐藏；run16 好候选 1.5 m 前进 + 被挡 1 次 + 横向平移重置 + 换层清空，不误标坏）。**run19（R9.7 实测）**：探索 80 步 / 159.4 s（L0 已探明 71.09 m²、3 房间 1 边，未记下电梯口）+ 任务 120 步 / 293.9 s；子任务 2/7（去厨房 ✓（东侧房间被模型误标厨房，room label 捷径）、找厨余垃圾袋 ✓（`厨余垃圾袋 L0 (-3.79,0.06) source=model_vision+detector`））；未完成原因：机器人在东侧房间被挡（地图显示 0.6 m 窄口/家具为可通行、A* 在 clearance 3 放行），模型循环「`hold W` 被挡 → 转 45° → 转回 → `hold W` 被挡」，转向把 `stuck_n` 清零导致脱困从未触发，任务第 40–120 步困在东侧房间；终态 `done=False binned=False held=[] L0 (4.03,-3.35)`；106 次模型调用、202 动作 200 执行、0 失败/0 无效。**R9.8 修复**：`_stuck_check` 单独统计「W 动作且位移 <0.06 m」的连续被挡次数 `blocked_n`（转向不重置，只有真实位移 ≥0.06 m 才重置）；`blocked_n>=2` 时把前方 0.5 m、半径 0.45 m 标为 60 s 临时绕行区（`add_avoid`）并附加脱困 `hold S 450`；`handle_steps` 记录 `_last_key`；离线 `test_r98.py` 通过（W 被挡→转 45°→转回→W 被挡 → 触发脱困 + 前方绕行区；真实位移后计数清零）。**run20（R9.8 实测）**：探索 80 步 / 173.5 s（L0+L1 均建图，L1 已探明 89.46 m²、7 房间 8 边；**模型自己找到电梯并乘梯 L0→L1**）+ 任务 120 步 / 134.1 s；**120 步全部 `wait`**——探索中模型多次 `note 电梯口`（source=model_vision）把 `elevator_ride` 锚点从轿厢中心 (0,0) 平均到门口 (0.22,0.80)，任务开始时机器人恰在 (0.21,0.86)（距该地标 0.06 m），旧 `_floor_change_hint` 的 `d_door<=0.25 && elevator_ride → wait` 分支误判「已在轿厢内」并连续 120 步要求 `wait`，而电梯实际 `phase=idle`（机器人离轿厢中心 0.88 m，不在触发区）；子任务 1/7，终态 `done=False binned=False held=[] L1 (0.206,0.857)`；162 次模型调用、201 动作 200 执行、0 失败/0 无效。**R9.9 修复**：`note_landmark` 强锚点（`elevator_ride`/`detector`/`model_vision+detector`）在 `d<=1.2 m` 时不被裸 `model_vision` note 平均（只累加 observations/`position_spread_m`），`d>1.2 m` 记入 `guesses`，`elevator_ride` 的 yaw 不被 `model_vision` 覆盖；`_floor_change_hint` 在轿厢中心先看 `last_tel["phase"]`（`closing/moving/opening` → `wait`；`idle` → 按地标 yaw（出轿厢朝向）先转向再 `hold W 1500` 开出轿厢、下一步再开回来；未知 phase → `wait`）；`_on_floor_change` 的 `电梯口` 地标 yaw 统一存「出轿厢朝向」（旧层 = 进轿厢朝向 + 180°，新层 = 到达朝向）；离线 `test_r99.py` 通过（锚点不被拖拽、门口差 36° 转向、面向轿厢 `hold W 4000`、中心 idle `hold W 1500`、运行中 `wait`、面向轿厢内转 180°、未知 phase `wait`、L0 出轿厢朝向）。**run21（R9.9 实测）**：探索 80 步 / 170.3 s（L0 49.1 m² + L1 122.44 m²、5 房间 6 边；模型自己乘梯 L0→L1→L0）+ 任务 120 步 / 265.0 s；**5/7 子任务完成**（去厨房 ✓、找厨余垃圾袋 ✓、**夹取 ✓** `held=['Food waste bag / 06']`、去电梯口 ✓、**乘电梯换层 ✓**（第 47 步 `hold W 1500` 进轿厢 → 第 48 步 `wait`（moving）→ 第 49 步 `hold A 230`（opening 被锁吞）→ 第 50 步 `hold W 2200` 出轿厢到 L1））；未完成原因：L1「绿色厨余桶」没记到——探索阶段在 L1 只待 7 步就按「通行建议 去电梯口」回 L0，任务阶段在 L1 东侧探索 72 步（x 0→9.8）从未往西（桶在 (-7.06,2.23) 一带），且其中约 30 步浪费在原地转向（`task_agent._frontier_text` 每步重选最近前沿，两个分数接近的候选随朝向互换：第 73–78 步简报交替「左转19°/右转42°/左转41°/右转40°/左转124°/右转76°」）；终态 `done=False binned=False held=['Food waste bag / 06'] L1 (5.394,-0.428)`；141 次模型调用、201 动作 200 执行、0 失败/0 无效。**R9.10 修复**：`TaskAgent._frontier_text` 前沿目标粘性（记录 `_fr_target`/`_fr_state`，把上次目标作为 `prefer_target` 传入 `frontier_route`；到达 ≤0.85 m → `mark_frontier_done` 换下一个；原地 0.45 m 内连续 ≥4 次简报且 ≥12 s 无进展 → 放弃换下一个；`start()` 重置）；离线 `test_r910.py` 通过（run21 记忆 (4.96,0.97) 连续 6 个朝向目标恒为 (4.95,2.25)；到达标 done 换新目标；原地 4 次/12 s 放弃）；**run22（R9.10 实测）**：探索 80 步 / 220.1 s（L0 50.56 m² + L1 92.3 m²，R9 电梯厅 72.9 m²；模型自己乘梯 L0→L1→L0）+ 任务 120 步 / 280.3 s；**5/7 子任务完成**（去厨房 ✓、找厨余垃圾袋 ✓、**夹取 ✓** 第 29 步 `hold K 580` 夹住 `held=['Food waste bag / 06']`、去电梯口 ✓、**乘电梯换层 ✓** 第 47 步 `hold W 4000` → opening → L1，第 48 步 `hold W 1800` 出轿厢到 (-0.02,1.32)）；**R9.10 生效**：机器人从电梯向西探索，第 64 步检测器看到「绿色厨余桶」（前方 4.6 m、左 -1.2 m）→ note 成功，地标 `绿色厨余桶 L1 (-7.02,2.97) model_vision+detector obs=2 steps=[64,81]`；未完成原因：① go_to 目标点选错——桶地标记在桶中心（桶本身是障碍，桶内 0.83 m² 是 UNKNOWN 小口袋），`route()` 用已知 FREE 格第 80–120 步全部 `routable=False`，`tool_route_to` 回退 `allow_unknown=True` 后路线从桶与桶之间缝隙钻进桶内，机器人照走被挡 → `_stuck_check` 3 次 `hold S 450` + `add_avoid`，在 (-7.84,2.15)/(-7.77,2.15) 振荡约 10 步，又被 allow_unknown 路线带去东侧长绕行（第 100–106 步 x -6.04→-2.08）再折返，120 步耗尽；② 第 119 步简报误报「绿色厨余桶」还没记到位置（地标存在但不可路由时 `context()` 也输出该句）；③ 实际投放位 = 桶 + offset [0.299,1.044] = (-6.72,4.02)（朝 yaw 180°），`route(pose, 投放位)` 在 run22 各姿态下全部 `routable=True`（终态约 3.0 m 直线），但 go_to 从未路由到它；终态 `done=False binned=False held=['Food waste bag / 06'] L1 (-3.727, 4.06) yaw -9.0`，142 次模型调用、201 动作 200 执行、0 失败 / 0 无效 / 0 repeat_block。**R9.11 修复**：① `SKILLS_HONEST` 增加 `landmark` 字段（pick→厨余垃圾袋，drop→绿色厨余桶），`TaskAgent._skill_for_landmark` / `_approach_pose` 用「地标 + offset」算接近位（投放位 (-6.72,4.02) yaw 180°）；② `context()` go_to 目标有技能时先路由到接近位并输出「地标在 (x,z)；投放位在 (ax,az) 朝 yaw…（物体本身是障碍，走到投放位即可）」+ 路线，接近位不可路由再退回地标路由；③ `update()` go_to 除 `<=0.9 m` 到地标外，到达接近位 `<=0.8 m` 也算完成（随后 drop 子任务用视觉伺服对准）；④ `spatial_memory.FloorGrid.unknown_component_size()` + `route(allow_unknown=True)`：目标格是 UNKNOWN 且其 UNKNOWN 连通块 < 250 格（2.5 m²）时拒绝走未知区（桶内 83 格；真正未探明区域数千格不受影响）；⑤ `context()` go_to 地标在本层但不可路由 → 「「X」记在 (x, z)，但地图上还没有可通行路径（入口未探明或被挡）：先探索过去」+ 探索路线；离线 `test_r911.py` 通过（run22 终态记忆：桶中心 allow_unknown 被拒；go_to 简报给出投放位 (-6.72,4.02) 路线「约3.0m：右转82°≈hold D 870 → 前进3.0m≈hold W 6640」；到达投放位 → go_to 完成并切到 drop；无技能时输出「记在 (-7.02,2.97)…还没有可通行路径」；清空 L1 外围后 allow_unknown 仍可路由到远处目标）；run23 验证中。证据 `docs/evidence/honest_runs/run8_agent/`、`run15_odom_fix/`、`run16_servo/`、`run17_elev_shift/`、`run18_det_note/`、`run19_elev_verify/`、`run20_stuck_avoid/`、`run21_elev_idle/`、`run22_sticky_frontier/`。**run23（R9.11 验证未覆盖）**：探索 80 步 / 157.3 s（L0 49.47 m² + L1 121.92 m²；第 63–65 步乘梯到 L1，只待 8 步就被电梯带回 L0）+ 任务 120 步 / 254.9 s；5/7 子任务（夹取 ✓、乘梯 ✓，第 60 步到 L1 (-0.10,0.45)）；**没找到绿色厨余桶**——探索阶段 L1 西侧没探，任务阶段 `frontier_route` 最近前沿在东侧 (2.6,2.0) 4.0 m → 第 62–97 步一路向东探到 x=9.8，第 98–120 步折返到 x=2.06 步数耗尽，全程没进过 x<0 的 L1 区域，检测器从未看到桶，R9.11 的接近位逻辑没被触发；终态 `done=False binned=False held=['Food waste bag / 06'] L1 (2.063,3.335)`，142 次模型调用、201 动作 200 执行、0 失败 / 0 无效 / 0 repeat_block，归档 `docs/evidence/honest_runs/run23_approach_pose/`（含 `robot_memory.json`）。**R9.12 修复**：`HomeMap.frontier_route(..., prefer_far=True)` 把候选按 `(-min(d, FAR_CAP=10.0), 原分数)` 排序（远前沿扫层：长路线一趟穿过整层，沿途激光/相机扫过所有物体，≥10 m 用原分数打破平局避免两端摆动）；`task_agent._frontier_text`、`omni_robot_7501._skill_hint` 的「找%s」分支、`spatial_memory.brief` 的探索建议都传 `prefer_far=True`；离线 `test_r912.py` 通过（run23 终态记忆：从 (2.06,3.33) 最近前沿 1.2 m / 远前沿 10.1 m；agent 取远目标且粘性保持；合成 20 m 大厅近 1.5 m / 远 7.5 m）；run24 验证中。
- [x] **F5 真机一致性**：同一套传感器接口在 `HttpRobotBackend`（真机桥）上可用；`--no-gt-verify`。
  - 证据：`robot_bridge.py --driver mock --port 8790` + `omni_robot_7501.py --backend http --robot-url http://127.0.0.1:8790 --no-gt-verify --skip-explore --max-task-steps 4` → `docs/evidence/real_robot_migration/v6_http_honest.json`（backend kind=http、`supports_ground_truth=false`、`gt_verify=false`、4 步全部执行、0 失败/0 无效、遥测来自桥 `(0,0)→(0.38,0.45)`、帧来自桥 `frames_received=31`）；早前 `v6_real_backend.json` 同样通过。

### G. 任务分解 agent 与工具化上下文（R10）

- [ ] **G1 任务解析**：自然语言任务 → 子任务序列（如 `go_to(厨房)` → `pick(厨余垃圾袋)` → `go_to(电梯口)` → `ride_elevator` → `go_to(绿色厨余桶)` → `drop`）。
- [ ] **G2 工具集**：`list_rooms` / `where_am_i` / `route_to` / `describe_room` / `find_object` / `pick` / `drop` 等可调用工具，返回压缩信息（按需展开）。
- [ ] **G3 子任务独立上下文**：每个子任务只注入相关空间信息 + 技能提示（agent 式），主上下文只保留任务进度摘要。
- [x] **G4 实测**：用新任务（如「去厨房拿厨余垃圾袋丢掉」）跑通或给出实测结果。
  - 证据：`docs/evidence/honest_runs/run8_agent/`（honest 去真值化 + `--agent`，任务「去厨房拿厨余垃圾袋丢进绿色厨余桶」→ 7 个子任务）：探索 80 步 / 254.1 s（max_steps）+ 任务 120 步 / 416.7 s（max_steps）；agent 推进 4/7（去厨房 → 找厨余垃圾袋 → **夹取厨余垃圾袋成功**（`held=['Food waste bag / 06']`）→ 去电梯口），200 次工具调用（`route_to`/`where_am_i`/`ride_elevator`），200 动作 0 失败 / 0 无效；未完成原因：模型把「电梯口」记在错误位置（(-0.88,0.86)），乘梯子任务无法完成，最终 `done=False binned=False`。`docs/omni-task-agent.md` §5.2。

### H. 通用操控（R11）

- [x] **H1 手机 APP 遥控页面**：移动端友好的 Web 页面（摇杆/按钮），可控制底盘前后左右、云台 pan/tilt、机械臂关节/夹爪、升降。
  - 证据：`remote_control.py` `PAGE_HTML`（8340 bytes，单文件内联 CSS/JS，viewport 禁缩放、按钮 58px、pointer 按住/松开）；`docs/omni-remote-control.md` §3 控件表；`docs/evidence/remote_control/mock_test.txt`（页面含 W/T/J/Q/6 控件）、`sim_test.json`（`GET /` 8340 bytes、`/frame.jpg` 41992 bytes JPEG）。
- [x] **H2 双控制源**：同一仿真环境支持模型自主与人工遥控（可切换/接管），动作走同一套动作语言。
  - 证据：`ControlState`（manual|auto；auto 拒绝 remote 动作、manual 拒绝 auto 动作；auto→manual 先 `POST 9022/live/session/abort` 接管）；`sim_test.json` 实测：`hold W/A/T/Z/Q`、`key 6/1`、`hold J/K` 在 8787 仿真页全部生效（位姿/云台/升降/关节/夹爪遥测变化），auto 拒绝、manual 接管后恢复执行，`/events` 含 `release`/`takeover`。
- [x] **H3 机械臂低成本方案**：摄像头视觉伺服/标定技能 + 遥控夹取，不依赖训练专用模型（记录方案与实测）。
  - 证据：`docs/omni-remote-control.md` §5：自主夹取 = `SKILLS_HONEST` 标定序列（pick 17 步 / drop 3 步）+ 监督器逐步提示（run14 完成 TASK 02；run8 honest 夹取成功 `held=['Food waste bag / 06']`）；人工遥控 = 页面相机画面 + 关节 1–6 / J/K / 夹爪合开（`sim_test.json` 实测 `key 6` + `hold J` 夹爪 1.571→1.745 rad、`key 1` + `hold K` joint1 0→−41.3°）。

### I. 视觉闭环短指令改进探索（R12，独立任务）

- [x] **I1 现状梳理**：当前「取最新动作帧 → 输出短指令」的环（sidecar/engine/模型）瓶颈分析。
  - 证据：`docs/omni-visual-loop-exploration.md` §1（链路与角色、一次决策的代码级时序、run14 参数、一帧的 token 数、时延分解：模型 0.38–0.52 s 已不是瓶颈，瓶颈在 wait/ack 往返、context 拉取与帧推送节奏）+ `run14_breakdown.json`。
- [x] **I2 改进方案调研**：模型层面（提示/思考/历史帧/动作块/视觉编码分辨率/量化/投机解码）与架构层面（多帧、差分、关键帧、闭环频率、动作分块、VLA 短指令等）。
  - 证据：`docs/omni-visual-loop-exploration.md` §2（感知侧 / 决策控制侧 / 推理侧 + 按收益/成本/风险排序的方案对比表）。
- [x] **I3 实验验证**：在 gpu8 上做对照实验（时延/准确率/成功率），给出推荐方案。
  - 证据：`docs/omni-visual-loop-exploration.md` §3–§4：`bench.json` 19 变体 × 21 样本冷启动时延矩阵；`ab.json` 交错 A/B 6 变体 × 21 样本 × 3 轮（C_short_nomap 相对 baseline -0.171 s/步 -35%、exact 0.75→0.85）；`qa.json` 5 变体（短 system 4/5、0.285 s）；`loop.json` 闭环复刻 6 配置 × 2 轮（context 主动推送 -0.124 s/步）；推荐 P0（短 system + 去 ASCII 图 + context 主动推送，预计 -15%）/ P1（动作分块、QA 提准、直执模式）/ P2（观察项）。
- [x] **I4 文档产出**：`docs/omni-visual-loop-exploration.md` + 证据。
  - 证据：`docs/omni-visual-loop-exploration.md`（439 行，6 章）+ `docs/evidence/visual_loop/README.md` + `docs/deploy/visual_loop_probe.py`。

---

## §3 当前状态快照

- **v5 逐字模式**：✅ 通过（`evidence_v5_task02_fix2.json`，161.9s / 44 步 / done+binned）。
- **v6 自主模式**：✅ 通过。run9（27B 旧配置，无预载记忆）探索 38 步 / 360.5 s + 任务 58 步 / 476.1 s = 836.6 s，`done=True binned=True`；**run14（大模型 `qwen3.8-flash-next` 512px，无预载记忆）探索 40 步 / 69.4 s + 任务 92 步 / 190.0 s = 260.2 s，`done=True binned=True`**，单步模型时延 0.38–0.52 s（run9 为 7.68 s）。run11（256px）232.6 s 也完成。视觉语义识别仍弱于动作层：512px 下 QA asked 15 / accepted 8 / rejected 20（能认厨余垃圾袋、绿色厨余桶），256px 下 accepted 3 / rejected 19。
- **推理时延（R7）**：✅ 已解决。关思考（`enable_thinking=false`）+ 释放 gpu8（停 `strata-dsv41`）+ 27B 满显存（3.1–3.7 s）+ 换 `Qwen3.8-Flash-Next-W4A16-AutoRound`（:9007，0.38–0.52 s）；v6 全流程 836.6 s → 232.6 s（256px）/ 260.2 s（512px）。
- **真实迁移**：✅ 架构/实现/文档完成：`robot_backend.py`（HAL）+ `robot_live.py`（engine RobotStream）+ `robot_bridge.py`（参考桥 mock/ROS2 骨架）+ `--backend http --no-gt-verify` + `--map-config` + `docs/omni-real-robot-migration.md`；离线验证通过（`docs/evidence/real_robot_migration/`）。真机 ROS2 驱动为骨架，待真机实测。
- **服务状态**：本地 8787/9022/7501 在线；gpu8 大模型 vLLM `qwen-vision10fps` :9007（512px，`MM_SHORT=262144`）+ sidecar `qwen-27b-sidecar` :9012 在线；27B 容器 `qwen38-27b-vl` 已停；`strata-dsv41` 已停；mock 桥 8790 仅测试时启动。
- **新方向（R8–R12，2026-12-26 追加）**：🔄 进行中，本轮进展：
  - **R8 分层空间记忆**：✅ E1–E5 通过。run7（honest + ScanOdom，80 步 / 262.9 s）rooms 4 / views 44 / topology 4 / landmarks 4 / SVG 258 KB；`HomeMap` 支持 `configure_floors`/`--map-config`、`load/save` 存档、`ascii_map`/`export_svg`、坏地标标记与过滤、前沿/覆盖探索、A* 路线。
  - **R9 去真值化**：🔄 F1–F3、F5 通过；**F4 未达成**。honest 模式（`ScanOdom` 扫描匹配 + 里程计 + 检测噪声）可探索建图并多次夹起厨余垃圾袋，但未跑通全流程（`done=False binned=False`，原因见 F4 现状）；R9.4 视觉伺服（`test_servo.py` 7/7）+ run16 pick 成功；R9.5 电梯对准（`test_elev_shift.py` / `test_stow_hint.py`）+ run17 电梯口乘梯验证；R9.6 检测器提示（`test_det_note.py` 5/5）+ run18 垃圾袋地标与 pick 17/17 收臂成功；R9.7 候选电梯口被挡判定与重复提示修复（`test_r97.py` 通过）+ run19 实测（东侧房间被挡循环，2/7）；R9.8 前进被挡计数 + 前方绕行区（`test_r98.py` 通过）+ run20 实测（120 步全 wait，电梯锚点被拖拽）；R9.9 电梯锚点不被拖拽 + 轿厢内 idle 判定（`test_r99.py` 通过）+ run21 实测（5/7，L1 只探 7 步、任务阶段约 30 步原地转向）；R9.10 任务阶段前沿目标粘性（`test_r910.py` 通过）+ run22 实测（5/7，已夹住垃圾袋、乘梯到 L1、找到并记录 L1 绿色厨余桶地标，go_to 路由到桶中心不可达）；R9.11 go_to 物体地标路由到技能接近位 + allow_unknown 小口袋保护 + 地标存在但不可路由的诚实提示（`test_r911.py` 通过）+ run23 实测（5/7，没找到桶：最近前沿扫层只扫完 L1 东半边，R9.11 未被触发）；R9.12 找目标时远前沿扫层 `prefer_far=True`（`test_r912.py` 通过）+ run24 实测（探索 L1 143.96 m²、第 50 步乘梯到 L1，但无「绿色厨余桶」地标；任务 0/7：L1 odom 漂移 1.96 m 导致卡在北厅箱体角上 120 步）；F5 `--backend http` 实测通过（`v6_http_honest.json`，4 步全执行 0 失败，`supports_ground_truth=false`）。
  - **R10 任务分解 agent**：✅ G1–G4 通过。`task_agent.py`（4 任务解析 7/6/1/1、8 工具、推进自测）+ `omni-task-agent.md`；run8 v1/v2 接入监督器，agent 4/7，200 次工具调用 0 失败；修复 `pick` 完成判定（`tel["trash"]` 误判 → `held/item.held`）。
  - **R11 手机 APP 遥控 + 机械臂**：✅ H1–H3 通过。`remote_control.py`（HTTP 页面 + `/telemetry /frame.jpg /action /mode /reset`，`--driver sim|mock`）；mock 与 sim 实测通过（`_PwWorker` 修复 Playwright 跨线程）；`omni-remote-control.md`。
  - **R12 视觉闭环短指令改进**：✅ I1–I4 通过。`omni-visual-loop-exploration.md` + `evidence/visual_loop/`；P0-3 context 主动推送已落地（`_push_brief`，无 seq 覆盖 `_robot_context`）；run8 v2 `context_timeouts=128/202` 未降，根因 `ScanOdom.update` ≈21 ms/样本，下一步优化 `_honest_read` 采样批处理。

---

## §4 变更日志

- **2026-12-25** 创建本台账；录入 R1–R6、验收标准 A1–C5；记录 v5 通过、v6 现状、真实迁移待办。
- **2026-12-25** 完成真实迁移（R5/B1–B8）：新增 `robot_backend.py`、`robot_live.py`、`robot_bridge.py`、`omni-real-robot-migration.md`；监督器支持 `--backend http|sim|mock`、`--no-gt-verify`、`--map-config`；离线验证通过并归档 `docs/evidence/real_robot_migration/`；更新 v5/v6 文档（C2/C3/C4）；v6.1 run4 结果归档 `docs/evidence/v6_autonomy_runs/run4_qa/`。
- **2026-12-26** 完成 R7（D1–D5）：停 `strata-dsv41` 释放 gpu8；确认关思考；27B 满显存 `start_27b_full.sh`（3.1–3.7 s）；切大模型 `Qwen3.8-Flash-Next-W4A16-AutoRound` @ :9007（0.38–0.52 s），新增 `start_vllm_hi.sh`（`MM_SHORT` 图片预算），sidecar 默认改指 :9007；修 sidecar 机器人模式 `note` 免重复守卫（md5 `0081a054946f44df142a0a6c409e54a9`，37 PASS）+ 监督器 `_note_reject`；run10–run14 实测并归档 `docs/evidence/v6_autonomy_runs/run10_bigmodel|run11_bigmodel|run12_bigmodel_512|run13_bigmodel_512_90|run14_bigmodel_512_done/`；v6 文档新增 §12 并更新头部实测表/§8/§10；A4/A5 证据补 run14。
- **2026-12-26** 录入 R8–R12 与验收 E1–E5 / F1–F5 / G1–G4 / H1–H3 / I1–I4（用户语音追加：分层空间记忆、去真值化、任务分解 agent、手机 APP 遥控、视觉闭环改进探索）；GPU8 今明两天可用。
- **2026-12-27** 调研 QwenDive（千跃，`SSS-Sunshine/QwenDive`）全双工实现并与我们的机器人链路对比：`docs/qwendive-vs-ours.md`（未改模型；Qwen4-35B-A3B-FP8 3B 激活 + 关思考 + XGrammar + 前缀缓存 + 流式早返回 + 事件驱动新鲜帧 + 端侧语音/本地快捷键；我们单步模型 0.47 s 已同级，端到端慢在物理动作时长 ~1.7–2.0 s/步占 70%、非流式、10 fps JPEG 传输、无语音全双工）。用户要求先汇报对比、终止任务，由用户决策下一步方向。
- **2026-12-27** R9.4 视觉伺服修复（honest 全流程 pick 对齐）：`_visual_servo` 改为纯机器人系误差 `(ef,el)`（不再按 dpsi 旋转、不再用 odom 目标点转向），前向 `hold W/S`、横向 3 行批 `hold A/D 950 → hold W <ms> → hold D/A 950`；`_skill_hint` 的 `held` 分支与 skill 启动改用 `pose0`/0.15 m 容差；`test_servo.py` 7/7 漂移用例通过（`_work_20261226_honest/test_servo_out3.txt`）；run15 结果（pick 3 次未夹住、odom 漂移 0.2–0.3 m、电梯口记错）归档 `docs/evidence/honest_runs/run15_odom_fix/`；run16 全流程实测（探索 80 步 / 147.4 s + 任务 120 步 / 281.0 s）：**pick 成功**（3 行横向批 + 17 步技能，第 10 步夹住 `held=['Food waste bag / 06']`），子任务 4/7，电梯口候选 (-1.30,-3.56) 因机器人停在电梯走廊东侧 0.1 m 被墙挡住、旧 `_elev_try` 误判标坏，终态 `done=False binned=False`，归档 `docs/evidence/honest_runs/run16_servo/`。
- **2026-12-27** R9.5 电梯对准修复：新增 `_door_shift_hint`（地图 ±0.3 m 车体宽度检查前方 1.2 m；被挡则找左/右 0.4–0.8 m 可行横向偏移并输出 3 行批「转 90°→前进偏移→转回」）；`_elev_try` 改为「沿 pyaw 前进算接近、被挡（已试过横向偏移）或离开门朝向才算失败」；`task_agent.context()` 在 `held` 且 pick 技能未走完时继续提示剩余收臂步骤；离线 `test_elev_shift.py` 在 run16 记忆上验证通过（step60 输出 `hold A 950 / hold W 890 / hold D 950`，平移后前方畅通），`test_stow_hint.py` 验证收臂提示；run17 全流程实测（探索 80 步 / 169.7 s + 任务 120 步 / 298.6 s）：**电梯口由模型自己找到并乘梯验证**（探索中乘梯 3 次，`电梯口 L0 (-2.29,-5.91) / L1 (-0.15,0.59)` 均 `source=elevator_ride`），但厨余垃圾袋地标未记上（探索第 12 步袋在检测器 FOV 内模型没 note、第 15 步不在 FOV 时 note 被拒），任务阶段 1/7、终态 `done=False binned=False`，归档 `docs/evidence/honest_runs/run17_elev_shift/`。
- **2026-12-27** R9.6 检测器主动提示：`_detector_note_line`（相机检测器当前看到「厨余垃圾袋」/「绿色厨余桶」且该层未记录或记录位置距检测位置 >1.0 m 时，简报直接提示「本步只输出 note …」；agent 路径插在子任务上下文之后、探索路径加入 remind）；离线 `test_det_note.py` 5 例通过；run18 实测：探索 80 步 / 164.6 s + 任务 120 步 / 382.0 s，检测器提示生效（`厨余垃圾袋 L0 (-3.30,0.31) source=model_vision+detector`）、pick 17/17 含收臂成功（`held=['Food waste bag / 06']`）、子任务 4/7，但模型把「电梯口」记在厨房西北角 (-3.51,0.78)，机器人在 (-3.83,0.99) 被墙挡住且旧 `_elev_try` 被挡条件（`along>=0.4 且 shift>=1`）永不成立 → 候选未标坏、任务阶段 26–120 步在角落反复尝试，终态 `done=False binned=False`，归档 `docs/evidence/honest_runs/run18_det_note/`。
- **2026-12-27** R9.7 候选电梯口验证与重复提示修复：`_elev_try` 被挡判定改为「W 动作且 moved<0.06 且（along>=0.15 或 dd<=1.0）」即计一次失败（不再要求 shift>=1），横向位移 dlat>0.15 m 才重置计数（后退不重置）；`_skill_hint` 在 pick 序列已走完（17/17）时清空 skill 并返回 []（不再落到 drop 分支导致简报重复输出两条【换层】）；离线 `test_r97.py` 通过（run18 错误候选 2 次被挡即标坏并隐藏；run16 好候选 1.5 m 前进 + 被挡 1 次 + 横向平移重置 + 换层清空，不误标坏）；run19 实测：探索 80 步 / 159.4 s + 任务 120 步 / 293.9 s，子任务 2/7（去厨房 ✓、找厨余垃圾袋 ✓），机器人在东侧房间被挡循环（`hold W` 被挡 → 转 45° → 转回 → 被挡，转向清零 `stuck_n` 使脱困不触发）第 40–120 步困住，终态 `done=False binned=False held=[] L0 (4.03,-3.35)`，归档 `docs/evidence/honest_runs/run19_elev_verify/`。
- **2026-12-27** R9.8 前进被挡计数 + 前方绕行区：`_stuck_check` 单独统计「W 动作且位移 <0.06 m」的连续被挡次数 `blocked_n`（转向不重置，真实位移 ≥0.06 m 才重置）；`blocked_n>=2` 时把前方 0.5 m、半径 0.45 m 标为 60 s 临时绕行区（`add_avoid`）并附加脱困 `hold S 450`；`handle_steps` 记录 `_last_key`；离线 `test_r98.py` 通过；run20 实测：探索 80 步 / 173.5 s（L0+L1 建图，模型自己乘梯 L0→L1）+ 任务 120 步 / 134.1 s，120 步全部 `wait`（`电梯口 L1` 锚点被 model_vision note 从轿厢中心 (0,0) 平均到门口 (0.22,0.80)，旧 `_floor_change_hint` 误判「已在轿厢内」），子任务 1/7，终态 `done=False binned=False held=[] L1 (0.206,0.857)`，归档 `docs/evidence/honest_runs/run20_stuck_avoid/`。
- **2026-12-27** R9.9 电梯锚点不被拖拽 + 轿厢内 idle 判定：`spatial_memory.note_landmark` 强锚点（`elevator_ride`/`detector`/`model_vision+detector`）在 `d<=1.2 m` 时不被裸 `model_vision` note 平均、`d>1.2 m` 记入 `guesses`、`elevator_ride` yaw 不被覆盖；`_floor_change_hint` 在轿厢中心按 `last_tel["phase"]` 区分（运行中 `wait`；`idle` 先转向出轿厢朝向再 `hold W 1500` 开出轿厢、下一步再开回来；未知 phase `wait`）；`_on_floor_change` 的 `电梯口` yaw 统一存「出轿厢朝向」（旧层 = 进轿厢 + 180°，新层 = 到达朝向）；离线 `test_r99.py` 通过；run21 验证中。
- **2026-12-27** R9.10 任务阶段前沿目标粘性：`TaskAgent` 记录 `_fr_target` / `_fr_state`，`_frontier_text` 把上次目标作为 `prefer_target` 传入 `frontier_route`（到达 ≤0.85 m → `mark_frontier_done` 换下一个；原地 0.45 m 内连续 ≥4 次简报且 ≥12 s 无进展 → 放弃换下一个；`start()` 重置）；离线 `test_r910.py` 通过；run22 实测：探索 80 步 / 220.1 s + 任务 120 步 / 280.3 s，5/7 子任务（夹取 ✓、乘梯 ✓），R9.10 生效（第 64 步检测器看到绿色厨余桶 → note 成功，`绿色厨余桶 L1 (-7.02,2.97) obs=2`），未完成原因：go_to 路由到桶中心（桶内 UNKNOWN 小口袋）不可达、allow_unknown 回退路线钻进桶内被挡、第 119 步误报「还没记到位置」，终态 `done=False binned=False held=['Food waste bag / 06'] L1 (-3.727,4.06)`，归档 `docs/evidence/honest_runs/run22_sticky_frontier/`。
- **2026-12-27** R9.11 go_to 物体地标路由到技能接近位 + allow_unknown 小口袋保护 + 诚实提示：`SKILLS_HONEST` 增加 `landmark` 字段；`TaskAgent._skill_for_landmark` / `_approach_pose`（地标 + offset）；`context()` go_to 先路由到接近位（输出地标/投放位/朝向 + 路线），不可路由再退回地标路由；`update()` go_to 到达接近位 ≤0.8 m 也算完成；`spatial_memory.FloorGrid.unknown_component_size()` + `route(allow_unknown=True)` 拒绝 <250 格的 UNKNOWN 小口袋；`context()` go_to 地标在本层但不可路由时输出「记在 (x,z)，但地图上还没有可通行路径（入口未探明或被挡）：先探索过去」；离线 `test_r911.py` 通过；run23 验证中。
- **2026-12-27** R9.12 找目标时远前沿扫层：`HomeMap.frontier_route(..., prefer_far=True)` 按 `(-min(d, FAR_CAP=10.0), 原分数)` 排序（远前沿优先，≥10 m 用原分数打破平局）；`task_agent._frontier_text`、`omni_robot_7501._skill_hint`「找%s」分支、`spatial_memory.brief` 探索建议传 `prefer_far=True`；离线 `test_r912.py` 通过；run23 实测归档 `docs/evidence/honest_runs/run23_approach_pose/`（5/7，没找到桶：最近前沿扫层只扫完 L1 东半边，R9.11 未被触发）；run24 实测归档 `docs/evidence/honest_runs/run24_far_sweep/`（探索 80 步 / 157 次模型调用 / 201 动作 0 失败，L0 42.72 m² + L1 143.96 m²，第 50 步乘梯到 L1、第 57 步一趟到西端；第 73 步 note 绿色厨余桶被检测器 5 m 门限拒绝；任务 0/7：L1 odom 漂移 1.96 m，机器人卡在北厅箱体角上 120 步，`held=[] done=False binned=False`）；定位漂移根因：回放实验显示北厅沿 x 长直线（20 s）时 `ScanOdom` 扫描匹配被平行墙孔径问题拉回约 1.2 m（轮式里程 9.0 m 与真值一致），run24 多次长直线累积 ~1.8 m；下一步 R9.13 扫描匹配接受门控 + 脱困重规划 + 任务驱动探索。
- **2026-12-26** R8–R12 第一轮推进：修 `_frontier_progress_check` 到达阈值 0.5→0.85 m（消除 run6 探索振荡）；`brief()` 过滤 `distance_m<0.3` 退化路线；`task_agent.py` 三处修复（`call(tool=)` 参数冲突、把字句解析补 pick、`pick` 完成判定改 `held/item.held`）+ 离线测试 `evidence/task_agent/`；`remote_control.py` 新增 `_PwWorker` 修 Playwright 跨线程 + mock/sim 实测 `evidence/remote_control/`；honest run7（探索建图）与 run8 v1/v2（agent 全流程，v1 归档 `run8_agent/v1/`）归档 `evidence/honest_runs/`；F5 `--backend http` 实测 `evidence/real_robot_migration/v6_http_honest.json`；R12 P0-3 context 主动推送落地（`_push_brief`）并记录 run8 v2 `context_timeouts=128/202` 根因；新建 `docs/omni-task-agent.md`、`docs/omni-remote-control.md`、`docs/omni-visual-loop-exploration.md` §4.1；勾选 E1–E5 / F1–F3 / F5 / G1–G4 / H1–H3 / I1–I4，F4 未达成并写明现状与下一步。
