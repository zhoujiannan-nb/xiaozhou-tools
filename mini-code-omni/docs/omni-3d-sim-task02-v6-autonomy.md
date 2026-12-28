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

> **v6.1 增补（2026-12-25）**：
> - **强制视觉问答**：模型在 3 轮里从不自发 `note`，监督器改为在到达新区域/移动 ≥0.8 m 后**停掉驾驶建议一步**，
>   强制问「画面里最主要的地点/物体是 A–H 哪个？本步只输出一行 `note <名称>`」，答案经词表归一化 + 位姿校验
>   才记地标（`_qa_due/_qa_brief/_normalize_note/_verify_note`，`--qa-every N` / `--no-qa`）。实测见 §7.4。
> - **真实机器人迁移（R5）**：监督器核心改为只依赖 `RobotBackend` 接口（`robot_backend.py`：`SimBackend` /
>   `HttpRobotBackend` / `MockRobotBackend`）；新增 engine `RobotStream`（`robot_live.py`）、参考机器人桥
>   （`robot_bridge.py`：`GET /telemetry`、`GET /frame.jpg`、`POST /action`）、`--backend http|sim|mock`、
>   `--no-gt-verify`（真实部署关闭 `__SIM__` 真值校验）、`--map-config`（自定义楼层边界）。
>   详见 [`omni-real-robot-migration.md`](omni-real-robot-migration.md)。
>
> **v6.2 增补（2026-12-26）**：
> - **覆盖式探索**：`frontier_route` 把「frontier（未探明边界）」与「coverage（激光已看到是 FREE、但小车从没走到过的格子）」
>   两类候选合并排序（`COVERAGE_W=0.5`、`COVERAGE_DT_MIN=1.2`、`COVERAGE_DT_CAP=2.0`、`COVERAGE_CLEAR_MIN=4`），
>   解决「厨房被 6 m 激光扫成 FREE 后没有 frontier，机器人永远不进厨房」的问题（run5）。
> - **标定技能（calibrated skills）**：任务期监督器不再让模型自由发挥夹取/投放，而是把 v5 标定好的夹取序列（17 步）
>   与投放序列（3 步）拆成「**本步只输出这一行**」的逐字提示（`SKILLS_DEFAULT` / `--skills skills.json`），
>   模型只负责照抄；监督器只做「到夹取位 → 逐步提示 → 校验动作 → 手持/投放后切换」。
>   夹取位/投放位由 `object_pose(name)` 给出（仿真 `__SIM__.pickables`/`foodBin`；真机 `GET /objects`），
>   换层由 `ELEVATOR_DOOR`（4F 轿厢入口 (3.495, 5.15) 朝北）提示。
> - **细对准稳定化**：距标定姿态 <0.6 m 时先按**标定朝向**转（不再用毫米级方位角 `atan2`，run5 在 3 mm 处
>   提示「右转 62°」导致模型原地振荡），再沿朝向 `hold W/S` 贴住；技能/细对准步骤用**极简报**（约 110–150 字，
>   无地图/无探索文字），避免 850 字长简报把技能行淹没。
> - **未探明区域寻路回退**：`HomeMap.route(..., allow_unknown=True)` / `astar(allow_unknown=True)`：目标还在未知区
>   （如刚到 1F 时 6.7 m 外的绿桶）时允许路径穿过 UNKNOWN（×3 代价），每步随扫描重算。
> - **完成即停**：遥测 `done=True`（仿真任务状态 / 真机桥 `done`/`task_done`）时阶段立即结束（run6 在 54 步完成，
>   不再空转到 70 步）；夹取序列走完（举升/收臂 7 步）才切到投放路线。
> - **实测**：run5 覆盖式探索 45 步（4F free 28.04 m² / explored 39.8 m²，地标 2）；**run6 任务期（载入 run5 记忆）
>   完成 TASK 02：`done=True binned=True`，54 步 / 480 s**（§7.6）；run7 全流程（探索 + 任务，无预载记忆）见 §7.7。
>
> **v6.3 增补（2026-12-26，R7 推理时延 / 更强模型）**：
> - **时延根因**：27B 旧配置（`MEM_UTIL 0.13`、`--cpu-offload-gb 1.2`、`max-num-batched-tokens 256`、`max_pixels 87808`、
>   `max-model-len 4096`）长简报（~2000 prompt tokens + 图）单步 **7.68 s**；且模板默认 `enable_thinking` 未定义 = 开思考
>   （`reasoning_effort=xhigh`），实测开思考 11.24 s / 64 tok 且推理文字混进 content，关思考 1.28 s / 7 tok。
> - **释放 gpu8**：停 `strata-dsv41`（ds4.1 量化部署）释放 17–20 GB/卡；27B 满显存重配（`start_27b_full.sh`：
>   `MEM_UTIL 0.85`、无 offload、`MAXPIX 200704`、`MAX_LEN 8192`、`MAX_BATCH 2048`、MTP spec=2）→ 单步 3.1–3.7 s
>   （固定开销 ~1.3 s + ~0.15 s/tok）。
> - **换更大模型**：gpu8 上 `Qwen3.8-Flash-Next-W4A16-AutoRound`（Qwen4Exp MoE，169 GB，TP4×PP2+EP，MTP spec=1，
>   KV fp8 + CPU KV offload 64 GB，`--enable-mm-embeds --enable-prompt-embeds`，`--reasoning-parser qwen3`）部署为
>   `qwen3.8-flash-next` @ **:9007**（`start_vllm.sh` / `start_vllm_hi.sh`，`MM_SHORT` 控制图片预算）；sidecar
>   `start_sidecar_27b.sh` 默认 `VLLM_URL=:9007` / `VLLM_MODEL=qwen3.8-flash-next`。实测单步 **0.38–0.52 s**
>   （prompt 1400–2300 tok + 图，completion 7–8 tok，无 reasoning 输出）。
> - **机器人模式 `note` 免重复守卫**：sidecar `sidecar_session.py` 在 `_is_robot()` 时 `note` 不参与「连续 3 次同一/相邻
>   区域无效动作」守卫（run10 探索 27 步被 `stopped` 即因模型反复 `note 厨房` 被位姿校验拒绝）；监督器新增
>   `_note_reject`：被拒后下一步注入【标注被拒】并跳过【地标提醒】/强制问答一步。sidecar 单测 37 PASS。
> - **实测**：run10（大模型 65536，修前）探索 27 步被 `stopped`、任务 69 步完成（总 195.8 s）；run11（修后，65536）
>   探索 40 步 / 74.0 s + 任务 70 步 / 157.5 s = **232.6 s，`done=True binned=True`**（run9 为 836.6 s，**3.6× 提速**）；
>   run12（`MM_SHORT=262144` ≈512px）QA 接受率明显改善（asked 12 / accepted 12 / rejected 15，能认出厨房/厨余垃圾袋/
>   绿色厨余桶），但任务期在桶边绕行 70 步用满（距桶 1.07 m，`done=False`）；run13（512px + 任务 90 步预算）走到投放位
>   并执行到投放第 2/3 步（`hold J 540` 松爪，第 90 步预算用满，差 1 步 `wait 1.2`）；run14（512px + 任务 100 步）见 §12。
>
> **v6.4 增补（2026-12-28，机械臂可见 + 模型自主闭环控臂 + gpu8 释放前清理）**：
> - **FPV 画中画机械臂相机**（仿真 `robot_home_sim`，重建单 HTML 2,655,143 B）：用户反馈「FPV 画面里看不到机械臂，
>   换我上我都控制不了」——根因是 FPV 云台相机装在机身上方，机械臂在视锥之外，且没有关节/夹爪读数。现在新增第三人称
>   机械臂工作相机 `armCam`（跟随夹爪、随关节姿态实时更新），在 FPV 主画布右上角用 scissor 做第二次渲染画**画中画**
>   （`#armPip` + `#armPipInfo` 关节角/夹爪/手持/升降读数；1280×800 下 `rect=[951,79,319,239]`，1000×880 → `[630,504,360,270]`，
>   1600×1000 → `[1088,186,360,270]`；`?pip=off` 关闭；`?view=arm` 全屏机械臂视角；`__SIM__.setPip/pipInfo/armCamInfo/state().pip`）。
>   人工按键实测（真实 `pressKey/releaseKey`）：`key 2`+`hold J 500` J2 −90→−38.4°、`key 3`+`hold K 600` J3 90→28.1°、
>   `key 4`+`hold J 300` J4 0→30.9°、`key 6`+`hold K` 夹爪 1.571→0.761、`H` 回 HOME；画面/读数同步。`test_v5.py` 27/29 PASS
>   （E03/E04 因服务未启动预期 FAIL）。证据 `docs/evidence/fpv_arm_camera_20261228/`（`probe3.json` / `probe4.json` / 截图）。
> - **`--model-arm`：pick / 收臂 / drop 的机械臂动作真正由模型闭环输出**（不再由监督器输出「本步只输出这一行」的标定照抄）：
>   `omni_robot_7501.py` 在 `--model-arm` 下给模型：目标点（机器人坐标三轴）、本体实测（关节角/升降/夹爪/手持/尖端
>   `fwd/left/up`、选中关节）、**每步「上一步后」的实测增量**、操作手册（`key 1..6` 选关节 / `hold J` 正转 / `hold K` 反转 /
>   `hold Q/E` 升降的方向与速度，来自 `probe4` 实测）、抓地上物体的常见构型参考；要求每步只输出 1 个 `key N` 或 `hold J/K/Q/E ms`；
>   `_skill_advance` 记录 `by=model`，收臂到位自动切下一子任务；`robot_backend.py` 遥测增 `tip`、`object_pose` 增 `up`。
>   修复「选关节后无变化」误导文案（`_arm_delta_text` 按上一步 `key`/`hold` 分支说明）后：run2（`demo_agent_fast_arm`）
>   模型自主 16 个臂动作完成夹取+收臂（`held=['Food waste bag / 06']`），但电梯口 55 步循环 120 步用满 `done=False`（如实归档）；
>   run3（`demo_agent_fast_arm3`）**55 步 / 125.5 s `done=True binned=True`**，19 个臂动作全部 `by=model`（pick 9 + 收臂 7 + drop 3），
>   0 失败 / 0 无效输出 / 0 stale，对比同任务标定照抄基线 `demo_agent_fast_repro`（52 动作 / 103.7 s）多 3 步、+21.8 s。
>   详见 §13。
> - **gpu8 释放前清理（2026-12-28 03:40–03:43 CST，距 09:00 释放约 5 h）**：停删我们的 6 个容器、9 个镜像
>   （`vllm-sm89:0.33.0*`，≈164 GB）、4 个 `/data/models/deploy/*` 目录（≈5.4 GB）、`/tmp` 我们 142 项文件、`/opt/download_qwen38_fp8.sh`、
>   `/qwen_run.sh.orig`，清空 `/root/.bash_history`；清理后 8 卡 1 MiB / 0 % 无计算进程、9007/9010/9011/9012 无监听、
>   `docker ps -a`/`images` 只剩机器既有的监控与 `maya-*`；开源模型权重与既有他人文件未动。证据
>   `docs/evidence/gpu8_cleanup_20261228/`。

**实测结论（如实）**：

| 运行 | 内容 | 用时 | 结果 |
|---|---|---|---|
| 离线 dry-run（`probe_dryrun_explore.py`，无模型） | 真实仿真物理 + 同一份 A* / frontier 建议自动驾驶 70 步 | 41.6 s（仿真时间） | 4F 覆盖 free **45.45 m²** / explored **63.98 m²**，18 路点 / 21 边，仅第 48–50 步触发 1 次「卡死→脱困→绕行」 |
| **run1**（16:39–16:52；`docs/evidence/v6_autonomy_runs/run1/`） | 模型自主：探索 41 步 + 任务 40 步 | 761.5 s（两阶段各 380 s 预算用满） | **自主驾驶建图成功**：4F free 46.17 m² / explored 66.55 m²，168 次扫描，轨迹 42.86 m，28 路点 / 40 边；**地标 0 个**（模型 0 次 `note`）；TASK 02 未完成 |
| **run2**（16:53–17:05；`docs/evidence/v6_autonomy_runs/run2/`） | 加【地标提醒】+ 脱困文案后重跑 | 760.8 s | 探索 38 步 timeout（地标 0）、任务 38 步 timeout；4F free 42.64 m² / explored 61.57 m²；模型**执行了**监督器的脱困动作并自行转向脱困，但仍 0 次 `note`；TASK 02 未完成 |
| **run3**（17:08–17:21；`docs/evidence/v6_autonomy_runs/run3/`，最终一轮） | 加 `tilt`（worldPitchDeg）遥测 +【抬头观察】`hold T 300` + 脱困只对驾驶动作计数 | 764.6 s | 探索 38 步 timeout（地标 0）、任务 38 步 timeout；4F free 42.56 m² / explored 60.90 m²；模型**第一步即执行 `hold T 300`**（画面抬到 ≈−17.5° 平视），之后 75 步全按探索建议驾驶、**0 次 `note`**、全程无卡死；TASK 02 未完成 |
| **run4**（v6.1 强制视觉问答；`run4_qa/`） | 强制 `note` 问答 + 词表归一化 + 位姿校验 | 764 s | 地标 3 个（客厅/餐桌/走廊），6/6 次问答都输出 `note`，误报被拒；厨房/垃圾袋/电梯口/绿桶识别不出；TASK 02 未完成 |
| **run5**（v6.2 覆盖式探索；`run5_cov_explore/`） | `frontier_route` 合并 coverage 候选 | 45 步 | 4F free 28.04 m² / explored 39.8 m²，地标 2；任务期在夹取位 3 mm 处振荡（细对准用 `atan2` 噪声主导） |
| **run6**（标定技能任务期；`run6_skill_task/`） | 载入 run5 记忆 + 17 步夹取 / 3 步投放技能 | 54 步 / 480 s | **TASK 02 完成**：`done=True binned=True`（首次自主完成） |
| **run7**（全流程；`run7_full/`） | 无预载记忆：探索 + 任务 | 39 步 + 40 步 | 探索 2 地标；任务期第 40 步监督器崩溃（`ascii_map` 越界 `TypeError`）→ 已修（`legs_hint` 阈值随腿长收紧 / `ascii_map` 越界保护 / 街道栅格 h=66） |
| **run8**（全流程重跑；`run8_fine_align/`） | 验证 run7 修复 | 38 步 + 48 步 | 探索 3 地标；任务期第 18–48 步在夹取位旁 0.14 m 处原地振荡（`_skill_hint` 细对准两提示矛盾）→ 已修（`d>0.12` 按方位角 / `d≤0.12` 按标定朝向） |
| **run9**（全流程；`run9_full/`） | 验证 run8 修复，**无预载记忆** | 38 步 / 360.5 s + 58 步 / 476.1 s = **836.6 s** | **TASK 02 完成**：`done=True binned=True`，终态 street (−3.16, 8.55) yaw −180°，96 个动作 0 失败 / 0 无效输出，地标 3 个（客厅/走廊/绿色厨余桶），记忆 35.1 KB（places 23 / edges 33 / 轨迹 27.8 m） |
| **run10**（大模型 65536，修前；`run10_bigmodel/`） | 切 `qwen3.8-flash-next` @ :9007（0.44 s/步） | 探索 27 步 / 49.7 s（`stopped`）+ 任务 69 步 / 145.2 s = 195.8 s | 探索被 sidecar 重复动作守卫停（模型反复 `note 厨房` 被拒，`repeat_stops=1`）；任务期 **`done=True binned=True`**；QA asked 15 / accepted 4 / rejected 19 |
| **run11**（大模型 65536，修后；`run11_bigmodel/`） | sidecar `note` 免重复守卫 + 监督器 `_note_reject` | 40 步 / 74.0 s + 70 步 / 157.5 s = **232.6 s** | **TASK 02 完成**：`done=True binned=True`，110 动作 0 失败 / 0 无效输出，`repeat_stops=0`，地标 3 个（餐桌/厨余垃圾袋×2），记忆 34.2 KB；QA asked 11 / accepted 3 / rejected 19（视觉仍弱） |
| **run12**（大模型 512px；`run12_bigmodel_512/`） | `MM_SHORT=262144`（≈512px 图片预算） | 40 步 / 70.2 s + 70 步 / 146.5 s = 217.9 s | QA 明显改善：asked 12 / **accepted 12** / rejected 15（认出厨房、厨余垃圾袋、绿色厨余桶）；任务期在桶边绕行 70 步用满，距桶 1.07 m，`done=False` |
| **run13**（大模型 512px，任务 90 步） | 512px + `--max-task-steps 90` | 40 步 / 69.6 s + 90 步 / 182.0 s = 252.8 s | 走到投放位 (−3.16, 8.55) 并执行投放 1/3、2/3（`key 6` → `hold J 540` 松爪），第 90 步预算用满，差 1 步 `wait 1.2` → `done=False`（toast「松手 · 厨余垃圾袋 正落入绿色厨余桶 …」）；QA asked 15 / accepted 6 / rejected 21 |
| **run14**（大模型 512px，任务 100 步；`run14_bigmodel_512_done/`） | 512px + `--max-task-steps 100` | 40 步 / 69.4 s + 92 步 / 190.0 s = **260.2 s** | **TASK 02 完成**：`done=True binned=True`，终态 street (−3.16, 8.55) yaw −179°，132 动作 0 失败 / 0 无效输出 / 0 stale，`repeat_stops=0`，地标 2 个（厨余垃圾袋、绿色厨余桶），记忆 34.8 KB；QA asked 15 / accepted 8 / rejected 20（认出厨余垃圾袋、绿色厨余桶） |
| **demo_agent_fast_arm**（v6.4 `--model-arm` 首轮；`honest_runs/demo_agent_fast_arm/`） | honest + agent，任务期，载入 run26 记忆；pick/收臂由模型闭环操作 | 120 步 / 294.9 s（max_steps） | **臂成功、任务未完成**：模型自主 16 个臂动作完成夹取（第 33 步 `hold K 600` → `held=['Food waste bag / 06']`）+ 收臂到位；子任务 4/7；第 66–120 步在电梯口来回（`hold W 4000/1500 → hold S 1000 …`），`ride_elevator` 一直 pending → `done=False`（如实归档） |
| **demo_agent_fast_arm3**（v6.4 `--model-arm` 复跑；`honest_runs/demo_agent_fast_arm3/`） | 同上 | 55 步 / 125.5 s | **TASK 02 完成**：`done=True binned=True`，终态 L1 (−6.705, 3.542)；19 个臂动作全部 `by=model`（pick 9 + 收臂 7 + drop 3），55 动作 54 执行 0 失败 / 0 无效输出 / 0 stale，子任务 7/7；对比标定照抄基线 `demo_agent_fast_repro`（52 动作 / 103.7 s）多 3 步、+21.8 s |

> 一句话：**能自主开图、能自主脱困、能照着 A* 建议走，并已自主完成 TASK 02**（run9 27B 836.6 s；run14 大模型 512px
> 260.2 s；v6.4 `--model-arm` 下臂动作由模型闭环输出，run3 55 步 / 125.5 s，均 `done=True binned=True`）。剩余瓶颈是**视觉语义识别**（512px 下 QA 接受 8/15，仍会误报）、
> **自由驾驶绕行**（512px 任务期 92 步）与**电梯口候选验证**（run2 在电梯口 55 步循环）；限制与根因在 §8，时延与模型升级在 §12，机械臂与清理在 §13。

---

## 0. 需求对照

| # | 需求 | v6 落实 | 验证 |
|---|---|---|---|
| 1 | robot_home_sim 单 HTML 增加可转 FPV 相机 + 2D 测距扫描接口 | FPV 云台 `Z/X`（pan ±75°）/ `T/G`（tilt −25°…+55°，相对 −45° 机位）、`__SIM__.setFpvCam()`、`fpvRig()` 增 `panDeg/tiltDeg/worldYawDeg/worldPitchDeg`；`__SIM__.scan({rays,fovDeg,maxRange,startDeg,yawDeg})` 72 线 360° 6 m 水平射线（碰撞 AABB + 4F 低矮可拾取物）；键位说明 / 底部提示 / meta description 同步 | `index.html` = `dist/robot_home_sim.html`（2,646,801 B，sha256 `36EF38C3AE35D6EB…`）；`tools/test_v5.py` 29/29 PASS；`probe_pt.py` / `probe_sim.py` / `probe_blocked.py` 实测（§2.3） |
| 2 | 空间记忆模块（占据栅格 + 语义地标 + 路点/拓扑图，JSON 持久化，可渲染 prompt 简报） | `docs/deploy/spatial_memory.py`（1335 行）：`FloorGrid`（0.1 m，`integrate` 射线 + 子射线插值）、`HomeMap`（landmarks / places / edges / trajectory / meta，`save/load` JSON，`brief()` 渲染） | `test_routes.py`（3 routes 0.066 s，brief 0.008 s / 1019 字）、`val_frontier.py`、`probe_clear.py`、`probe_pathclear.py`、`test_memory_map.py` 全过（§3） |
| 3 | sidecar / 驱动增加机器人自主模式（去逐字模板，给任务说明 + 多帧/历史 + 可转相机，模型自己输出动作） | `ROBOT_DIRECTIVE_MARKERS`/`ROBOT_SYSTEM`/`ROBOT_GUIDED_REGEX`/parse `note·hold·key·wait·done`；跳过 PLAN 与 stale-drop；`done` 不审计；**每步前 `context_request` 拉取简报**（v6 握手）；`gpu8/sidecar_session.py` 存档并已部署（md5 `ff6fea158d5c9f9d60a14e61f35d2cc3`） | `gpu8/test_sidecar_robot.py`：**37 PASS / 0 FAIL**（解析、robot 判定、跳 PLAN、握手、超时回退、seq、state 暴露）；3 轮真机 run 均 0 invalid / 0 failure |
| 4 | 强制探索：自主探索 4F 建户型图与地标（厨房 / 垃圾袋 / 电梯口），再用记忆做 TASK 02 或如实给结果 | `omni_robot_7501.py` 两阶段：阶段 1 探索建图（`explore_hint`：frontier+coverage 探索建议 +【地标提醒】+ 到达/放弃机制）→ 阶段 2 TASK 02（通行建议 + 局部精细图 + 标定技能 + 电梯/投放说明） | **run9 全流程（无预载记忆）完成 TASK 02**：`done=True binned=True`，探索 38 步 / 任务 58 步 / 836.6 s（§7.9）；**run14（大模型 512px）**：探索 40 步 / 任务 92 步 / 260.2 s，`done=True binned=True`（§12）；run6 载入记忆 54 步完成（§7.6） |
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

### 7.4 run4（v6.1 强制视觉问答；`docs/evidence/v6_autonomy_runs/run4_qa/`）

公共设置：`--headless --max-explore-steps 45 --max-explore-s 360 --explore-attempts 1
--max-task-steps 45 --max-task-s 360 --task-attempts 1 --qa-every 5`；总用时 720.6 s。

| 项 | 探索建图 | TASK 02 |
|---|---|---|
| 步数 / 用时 | 39 步 / 360.3 s（timeout） | 38 步 / 360.3 s（timeout） |
| 强制问答 | 触发 6 次：**接受 3**（客厅 @ (1.80,−1.35)、餐桌 @ (2.35,−2.45)、走廊 @ (3.45,0.25)）；**拒绝 3**（走廊 @ (3.84,−1.58)、走廊 @ (4.95,0.34)、其他 @ (1.97,2.24)） | 未触发（任务期 `explore_hint=False`） |
| 地标 | **3 个**（客厅 / 餐桌 / 走廊） | 仍 3 个 |
| 终态 | — | `done=false binned=false held=[] level=apt (−2.55, 1.55)` |

- 记忆：4F `free 38.37 m² / occ 16.74 m² / explored 55.11 m²`，`scans 160`，`travelled 26.63 m`，
  `places 17 / edges 19`，street 0 格（未下 1F）。
- **关键观察**：
  1. 强制问答**确实让模型输出了 `note`**（6 次全部是 `note` 动作，`miss=0`），且词表归一化/位姿校验
     把 3 个误报（2 次「走廊」位置不符、1 次「其他」）挡在地图之外——**地标从 0 变成 3 个**。
  2. 但模型识别能力有限：在厨房/电梯口附近仍答「走廊」或「其他」，**厨房 / 厨余垃圾袋 / 电梯口 / 绿色厨余桶
     始终没被记下**；探索轨迹仍在客厅/走廊/餐桌一带往返，未到厨房、未进电梯。
  3. 任务期因缺目标地标退化为探索（与 run1–3 相同），TASK 02 未完成。
  4. 结论：v6.1 解决了「模型不输出 note」的**动作层**问题，但**视觉识别层**（低分辨率 FPV 画面 → 语义标签）
     仍是瓶颈；后续方向是提高输入分辨率/多视角、或加轻量语义检测器，而不是继续加提醒。

### 7.5 run5（覆盖式探索 + 标定技能首版；`docs/evidence/v6_autonomy_runs/run5_cov_explore/`）

公共设置：`--headless --max-explore-steps 45 --max-explore-s 420 --explore-attempts 1
--max-task-steps 60 --max-task-s 600 --task-attempts 1 --qa-every 5`；总用时 904.2 s。

| 项 | 探索建图 | TASK 02 |
|---|---|---|
| 步数 / 用时 | 45 步 / 416.9 s（max_steps） | 60 步 / 487.3 s（max_steps） |
| 强制问答 | 触发 9 次：**接受 3**（客厅 ×2、走廊 ×1）；**拒绝 6**（电梯口/厨房/走廊×3/客厅 位置不符） | 未触发（任务期有技能提示） |
| 地标 | **2 个**（客厅 / 走廊） | 仍 2 个 |
| 终态 | — | `done=false binned=false held=[] level=apt (4.91, −2.02)` |

- **覆盖式探索生效**：轨迹走遍东侧走廊（5.35,−0.47 → 6.44,0.56 → 5.05,0.73）、客厅/餐桌区（3.26,0.47 → 2.85,1.65 → 2.34,0.76 → 2.09,2.15），
  4F `free 28.04 m² / occ 11.76 m² / explored 39.8 m²`、`scans 214`；厨房被 6 m 激光扫成 FREE（地图里可见），
  但模型在厨房附近仍答「走廊/其他」，**厨房/垃圾袋/电梯口/绿桶仍未被记为地标**。
- **任务期（关键进展）**：`_skill_hint` 用 `object_pose`（仿真真值）给出夹取位 (4.90, −2.01) 朝北，
  模型**按 A* 路线 14 步走到夹取位**（(2.09,2.15) → (4.85,−2.05)），证明「模型照抄路线提示」在任务期同样有效。
- **失败点（已修）**：到夹取位后细对准提示用「到目标点的方位角」`atan2(dx,dz)`，在距目标 3 mm 时方位角被毫米级噪声
  主导（提示「右转 62°」），模型在 (4.90,−2.01) 原地 `hold D/A 1900` + `hold W 110` 振荡 46 步，**未进入夹取序列**。
  修复：距标定姿态 <0.6 m 时先按**标定朝向**转（`rel = wrap(pyaw − yaw)`），再沿朝向 `hold W/S` 贴住；
  技能/细对准步骤改用约 110–150 字的极简报（run6 验证）。

### 7.6 run6（标定技能任务期；`docs/evidence/v6_autonomy_runs/run6_skill_task/`）—— **TASK 02 完成**

设置：`--headless --skip-explore --load-memory run5 记忆 --max-task-steps 70 --max-task-s 720 --task-attempts 1 --qa-every 5`；
总用时 586.9 s（任务期 70 步 / 586.8 s，其中**第 54 步已 `done=True`**，之后 16 步是修复前的空转）。

| 项 | 结果 |
|---|---|
| 终态 | **`done=True binned=True held=[] level=street (4.75, 8.26)`**，toast「厨余垃圾已投入 绿色厨余桶 · 任务完成 ✓」 |
| 路线 → 夹取位 | 第 1–8 步：模型照抄 A* 路线（W 1560 / D 570 / W 1510 / D 420 / W 4000 / W 1690），到 (4.91,−2.28) 后细对准 `hold D 910`（yaw −1°）→ `hold W 610` → (4.90,−2.01) |
| 夹取技能 | 第 9–18 步：模型**逐条照抄** `hold E 780 → hold K 20 → key 2 → hold J 2020 → key 3 → hold K 1260 → key 4 → hold J 160 → key 6 → hold K 580`，第 10 步（`hold K 580` 合爪）后遥测 `held=[Food waste bag / 06]` |
| 换层 | 第 19–31 步：持物按【换层】路线 8 段走到 4F 轿厢入口 (3.50, 5.32) → 自动乘梯到 1F（仿真自动切 bins 视角，监督器切回 fpv） |
| 1F 街道 | 第 32–50 步：沿街道走到投放位附近（(3.50,8.38) → (2.05,8.74) → 绕小柱 → (−3.05,8.77)）；`allow_unknown` 回退让刚到 1F 时也能朝 6.7 m 外的绿桶方向走 |
| 投放技能 | 第 51–54 步：`hold D 980`（yaw −180°）→ `hold W 510` → 到 (−3.05, 8.54)（距投放位 0.11 m）→ `key 6 → hold J 540` 松爪 → **`done=True binned=True`** |
| 技能日志 | `pick start → 10 步 step → drop start → key 6 → hold J 540`（`supervisor.skills.log` 14 条） |

- **确定性验证**（不耗模型）：`_work_20261226_v6probe/test_skill_sim.py` 用仿真 `pressKey/stepSim(秒)/releaseKey`
  在标定姿态 (4.899,−2.007,0°) 重放 17 步夹取 → 第 10 步 `held=[Food waste bag / 06]`；再 `setLevel('street')`
  到 (−3.161, 8.544, 180°) 重放 3 步投放 → `held=[] done=True`。**技能序列本身正确**。
- **run6 暴露并已修的两点**：
  1. 夹取第 10 步 `held` 一非空，`_skill_hint` 立刻切到投放（换层）路线，**夹取序列后 7 步（举升/收臂）被跳过**，
     机器人伸着胳膊开到 1F。修复：`held` 且 `skill.name=="pick"` 且序列未走完时继续提示剩余夹取步骤，走完再切投放。
  2. 阶段只在模型输出 `done` 时结束，`done=True` 后仍空转 16 步。修复：遥测 `done=True` 即结束阶段（outcome=done）。
- **1F 街道段仍偏慢**：第 32–50 步共 19 步，其中 (2.05, 8.74) 附近绕小柱用了 6 步（`hold W 510`/`hold D 300` 小步），
  模型偶尔输出 `hold G 350`（低头）再自行恢复；不影响完成。

### 7.7 run7（全流程：探索 + 任务，无预载记忆；`docs/evidence/v6_autonomy_runs/run7_full/`）

设置：`--headless --max-explore-steps 40 --max-explore-s 360 --explore-attempts 1 --max-task-steps 70 --max-task-s 720 --task-attempts 1 --qa-every 5`。
**探索 39 步 timeout（2 地标：客厅、餐桌）→ 任务期 40 步时监督器崩溃**（`ascii_map` TypeError），未跑完。

| 项 | 探索建图 | TASK 02 |
|---|---|---|
| 步数 / 用时 | 39 步 / 361.8 s（timeout） | 40 步 / 323 s（崩溃） |
| 强制问答 | 触发 10 次：接受 2（客厅、餐桌）；拒绝 8（厨房/走廊×3/餐桌×3/客厅 位置不符） | 未触发（技能提示） |
| 地标 | **2 个**（客厅、餐桌） | 仍 2 个 |
| 终态 | — | 崩溃前 `held=[Food waste bag / 06]`、1F 街道 (−2.88, 10.07) |

- **任务期全流程几乎跑通**：第 1–2 步细对准到夹取位 (4.94,−2.02) → 第 3–19 步**逐条照抄 17 步夹取技能**
  （第 12 步 `hold K 580` 后 `held=[Food waste bag / 06]`，第 13–19 步举升/收臂也全部走完）→ 第 20–35 步持物按【换层】路线
  8 段走到 4F 轿厢入口 (3.48, 4.92) → 自动乘梯到 1F（监督器切回 fpv）→ 第 36–39 步沿街道走到 (2.05, 8.75)。
- **崩溃根因（已修）**：第 39 步机器人在 (2.05, 8.75) yaw −75°，到投放位 (−3.16, 8.54) 的 A* 路线是
  「前进 5.2 m（航向 −92.3°）」，与当前朝向差 **17.3°**；`legs_hint` 原来只在 `|Δ|≥20°` 时给转向提示，
  17° 被忽略 → 模型照抄 `hold W 11330` 沿 −75° 直行 5.1 m，横向漂移 1.5 m 到 (−2.88, 10.07)（z 超出当时街道栅格
  z 4.2..9.8）→ 下一步 `brief()` 里 `ascii_map` 对越界机器人 `_idx()` 返回 `(None, None)`，`min(minx, None)` 抛
  `TypeError`。**三处修复**（`spatial_memory.py`）：
  1. `legs_hint` 转向阈值随腿长收紧：`L<1m → 20°`、`L<2.5m → 12°`、`L≥2.5m → 8°`（5.2 m 腿 17° 现在会先提示
     `右转17°≈hold D 180`，再 `前进5.2m≈hold W 11600`）；
  2. `ascii_map` 机器人越界时跳过 min/max 合并（不再抛异常）；
  3. 街道栅格 `h 56 → 66`（z 4.2..10.8，覆盖到北墙 z=10.7）。
  离线复现（`probe_street_route.py`，用仿真在 (3.50,5.32)/(3.50,8.37)/(2.05,8.75) 重放扫描）确认修复后提示为
  「约5.2m：右转17°≈hold D 180 → 前进5.2m≈hold W 11600」，且越界机器人 `ascii_map` 不再抛异常。

### 7.8 run8（全流程重跑；`docs/evidence/v6_autonomy_runs/run8_fine_align/`）—— 细对准振荡（已修）

设置同 run7。**探索 38 步 timeout（3 地标：客厅、餐桌、走廊）**；任务期第 1–17 步模型照抄 A* 路线从
(2.25, 1.98) 走到夹取位旁 (4.76, −2.04)（yaw 122°），**第 18 步起在夹取位旁 0.14 m 处原地振荡**（第 18–48 步
`hold A 1310` ↔ `hold D 1310`，yaw −1° ↔ +124°），被手动终止。

- **根因（已修）**：`_skill_hint` 的细对准分支（`d < 0.6 m`）只处理 `|横向偏差| ≤ 0.12 m`；run8 到 (4.76, −2.04)
  时距夹取位 (4.899, −2.007) 为 **0.143 m**，横向偏差 0.14 m > 0.12 m → 落到 A* 路线提示（长简报，934 字）：
  「左转 78° 朝目标点」→ 模型 `hold A 840` 转到 +79° → 下一步细对准（短简报，125 字）说「右转 79° 对准朝北 yaw 0°」
  → 模型 `hold D 830` 转回 0° → 又落到 A* 路线 → **死循环**（两个提示互相矛盾，谁都不前进）。
- **修复**（`omni_robot_7501.py` `_skill_hint`）：`d < 0.6 m` 时按距离分两种：
  - `d > 0.12 m`（还没到点）：按**到目标点的方位角**转（此时 0.14 m 的方位角是稳定的）→ `hold A/D`，对准后
    `hold W` 前进 `d` 米贴住；
  - `d ≤ 0.12 m`（已到点）：按**标定朝向**转（`rel = wrap(pyaw − yaw)`，阈值 8°）→ 进入技能序列。
  离线验证（`test_fine_align.py`，不耗模型）：从 (4.76, −2.04) yaw 122° 出发，4 步收敛到夹取技能第 1/17 步
  （`hold D 480` → `hold W 320` → `hold D 810` → `hold E 780`）。

### 7.9 run9（全流程重跑，无预载记忆；`docs/evidence/v6_autonomy_runs/run9_full/`）—— **TASK 02 自主完成**

设置同 run7/run8：`--headless --max-explore-steps 40 --max-explore-s 360 --explore-attempts 1 --max-task-steps 70 --max-task-s 720 --task-attempts 1 --qa-every 5`。
**探索 38 步 timeout（2 地标：客厅、走廊）→ 任务期 58 步 `done`：`done=True binned=True`**，总用时 **836.6 s（13.9 min）**。

| 项 | 探索建图 | TASK 02 |
|---|---|---|
| 步数 / 用时 | 38 步 / 360.5 s（timeout） | **58 步 / 476.1 s（done）** |
| 强制问答 | 触发 8 次：接受 5（客厅×2、走廊×3）；拒绝 3（电梯口 6.74 m 不符、餐桌不符、走廊不符） | 触发 3 次：接受 1（第 58 步「绿色厨余桶」距 1.09 m）；拒绝 2（第 43 步厨房不符、第 50 步绿色厨余桶 5.64 m 不符） |
| 地标 | 2 个（客厅、走廊） | **3 个**（+ 绿色厨余桶 @ street (−3.16, 8.55)） |
| 终态 | apt (5.01, 1.85) yaw −37° | **street (−3.16, 8.55) yaw −180°，`held=[]`，toast「厨余垃圾已投入 绿色厨余桶 · 任务完成」** |

**任务期过程（58 步）**：
- 第 1–16 步：从 (5.01, 1.85) 按 A* 路线 16 步走到夹取位旁 (4.85, −2.05)（yaw 119° → 0° 由第 17 步 `hold D 1260` 细对准完成）；
- 第 18–34 步：**逐条照抄 17 步夹取技能**（第 27 步 `hold K 580` 后 `held=[Food waste bag / 06]`，第 28–34 步举升/收臂全部走完）；
- 第 35–45 步：持物按【换层】路线 11 步走到 4F 轿厢入口 (3.52, 4.92)；
- 第 46–47 步：自动乘梯到 1F（监督器切回 fpv）→ 沿街道走到 (3.50, 8.37)；
- 第 48–55 步：街道段 7 个驾驶动作 + 1 次 `note`（被拒）：`hold D 800` → `hold W 3310` → `hold D 140` → `hold W 10670` → `hold D 260` → `hold W 980` → `hold D 690`，到投放位 (−3.16, 8.55) yaw −180°；
- 第 56–58 步：投放技能 3 步（`key 6` → `hold J 540` → `wait 1.2`），第 57 步松爪后 `held=[]`，遥测 `done=True` 即停。

**统计**：98 次 prompt 调用 / 96 个动作全部执行成功（0 失败 / 0 无效输出 / 0 stale 丢弃）；收到 5817 帧（213 MB）；
空间记忆 35.1 KB：4F free 27.95 m² / explored 40.7 m²（172 次扫描）、street free 62.54 m² / explored 68.33 m²（26 次扫描），
places 23 / edges 33 / 轨迹 27.8 m。**单步时延仍 ~8.2 s**（模型 6.8–7.7 s + 画面/按键/握手），是下一步优化目标（R7，见 §12）。

---

## 8. 限制与根因（如实）

1. **语义地标识别仍是瓶颈（但任务期已不依赖它）**：模型从不自发 `note`（run1–run3 共 233 个动作 0 次），
   强制视觉问答（v6.1）后 6/6–10/10 都会输出 `note`，但只认得出「客厅 / 餐桌 / 走廊」，**厨房 / 厨余垃圾袋 / 电梯口 /
   绿色厨余桶仍识别不出**（答「走廊」「其他」或位置不符被拒）。v6.2 起任务期不再依赖地标：`_skill_hint` 用
   `object_pose(name)`（仿真 `__SIM__.pickables`/`foodBin` 真值；真机 `GET /objects` 检测器）+ A* 占位图给出
   「夹取位 / 投放位 / 换层」路线与标定技能提示，模型只负责照抄动作行。**即动作层已解决，视觉语义层仍是瓶颈**。
2. **探索阶段仍以建占位图为主**：run5/run7 探索 39–45 步 timeout、地标 2 个（客厅/餐桌），但 4F 占位图
   （free 28 m² / explored 40–42 m²）已足够让 A* 从任意起点路由到夹取位、电梯口；1F 街道在乘梯后边走边扫即可。
   若没有探索记忆（`--skip-explore` 且无 `--load-memory`），任务期从空图开始会先走 `allow_unknown` 回退。
3. **FPV 默认朝下**：−45° 机位是 v5 标定的（只看地面），云台 `T/G` 范围 −25°…+55°（世界 −70°…+10°）。
   模型能按【抬头观察】照抄 `hold T 300`（run3 第 1 步），但**自己不会想到去转云台 / 左右看**
   （run1–run3 里 `Z/X/G` 0 次、`T` 仅 1 次），只能靠监督器在简报里显式要求。
4. **栅格量化 / 贴墙卡死**：0.1 m 栅格的 OCC 标在障碍表面（量化误差 ≤0.05 m），`clearance 3`（0.3 m）< `R_COLL 0.33 m`，
   且 4F W1 墙端 2 cm 薄墙垛会造成 0.3276 m 的楔形死锁 → 已用 `min_clear≥4` 回退、`add_avoid` 绕行、驾驶动作
   卡死计数 +【脱困】`hold S 450` 缓解；run2 的脱困点后方也是堵的，最终靠模型自行转向，说明**单一「后退」不一定够**。
5. **步时**：run9 时 ~8.2 s（27B 旧配置 7.68 s + 画面/按键/握手）→ R7 后 **~2.1–2.2 s**（大模型 0.38–0.52 s + 画面/按键/握手，
   见 §12）；整轮两阶段 836.6 s → 232.6 s（256px）/ 260.2 s（512px）。模型照抄 `hold W 11600` 这类长按数值时会近似
   （run7 输出 11330），长腿末端有 ~0.1–0.2 m 误差，靠细对准/技能的 `d≤0.12 m` 窗口吸收。
   大模型 512px 下视觉问答明显变好，但自由驾驶时更容易在目标附近绕行（run12–run14 任务期 70–92 步），需给足步数预算（100 步）。
6. **单会话串行**（vLLM `max-num-seqs 1`）；gpu8 重启后需手动拉起 vLLM/sidecar。大模型 vLLM 启动约 4–6 min（CUDA graph / flashinfer JIT），
   容器名 `qwen-vision10fps`；`start_vllm_hi.sh` 重跑前若报容器名冲突需先 `docker container rm --force qwen-vision10fps`。
7. v5 逐字路线能力不受影响（route_v7 仍 2.5–2.7 min 完成 TASK 02，`test_v5.py` 29/29 PASS）；v6 与 v5 是两套模式：
   v6 指令不带逐字 marker、带 `【机器人模式】`。
8. **真实机器人迁移（R5）**：监督器核心只依赖 `RobotBackend` 接口（`--backend sim|http|mock`、`--no-gt-verify`），
   但真机 `robot_bridge.py --driver ros2` 仍是骨架（无 `rclpy`/真机实测）；真机没有 `__SIM__` 真值，`object_pose`
   需由真机相机检测器 + 深度提供（`GET /objects`），`note` 只做词表归一化。详见
   [`omni-real-robot-migration.md`](omni-real-robot-migration.md)。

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
| `docs\deploy\spatial_memory.py` | 空间记忆模块（1439 行；占据栅格 / 语义地标 / 拓扑图 / A*（含 `allow_unknown`）/ frontier+coverage / brief / JSON / CLI；v6.2：街道栅格 z 4.2..10.8、`legs_hint` 转向阈值随腿长收紧、`ascii_map` 越界保护） |
| `docs\deploy\omni_robot_7501.py` | v6 监督器 + 两阶段驱动（1535 行；遥测/scan → HomeMap → 简报；note→地标；强制视觉问答；标定技能 `SKILLS_DEFAULT`/`--skills`；细对准；脱困/抬头/地标提醒；遥测 `done` 即停；证据；省电清理；v6.3 `_note_reject` 被拒后跳过地标提醒/QA 一步；证据 `pipeline` 可用 `OMNI_MODEL_NOTE` 覆盖） |
| `docs\deploy\robot_backend.py` | HAL（430 行）：`RobotBackend` 接口 + `SimBackend` / `HttpRobotBackend` / `MockRobotBackend` + `normalize_telemetry` + `object_pose` |
| `docs\deploy\robot_bridge.py` | 参考机器人桥（402 行）：`GET /telemetry`、`GET /frame.jpg`、`GET /objects`、`POST /action`、`POST /reset`；`--driver mock|ros2` |
| `docs\deploy\omni_demo_7501.py` | v5 逐字模式驱动（731 行；`route_v7` 仍 2.5–2.7 min 完成 TASK 02） |
| `docs\deploy\gpu8\sidecar_session.py` | sidecar 存档（含 robot 自主模式与 context 拉取握手；v6.3 机器人模式 `note` 免重复守卫；md5 `0081a054946f44df142a0a6c409e54a9`；已部署 gpu8） |
| `docs\deploy\gpu8\start_sidecar_27b.sh` | sidecar 启动脚本（v6.3 默认 `VLLM_URL=:9007` / `VLLM_MODEL=qwen3.8-flash-next` / `MODEL_DIR=Qwen3.8-Flash-Next-W4A16-AutoRound`） |
| gpu8 `/data/models/deploy/Qwen3.8-Flash-Next-W4A16-AutoRound-server-vision10fps/start_vllm_hi.sh` | 大模型 vLLM 启动脚本（`MM_SHORT` 控制图片预算，默认 262144 ≈512px；`start_vllm.sh` 为 65536 原版） |
| gpu8 `/data/models/deploy/qwen38-27b-vl/start_27b_full.sh` | 27B 满显存配置（`MEM_UTIL 0.85`、无 offload、`MAXPIX 200704`、`MAX_LEN 8192`、`MAX_BATCH 2048`、MTP spec=2；单步 3.1–3.7 s） |
| `docs\deploy\gpu8\deploy_sidecar.py` · `test_sidecar_robot.py` | sidecar 部署/重启/单测脚本（37 断言，`--test-only` 可单跑） |
| `docs\evidence\evidence_v6_robot_headless.json/.jpg/.map.txt` | run3 证据：两阶段记录、记忆摘要、ASCII 图、末帧、最后简报全文 |
| `docs\evidence\v6_autonomy_runs\run1|run2|run3|run4_qa|run5_cov_explore|run6_skill_task|run7_full|run8_fine_align|run9_full\` | 各轮 v6 run 归档（run5 覆盖式探索、run6 技能任务期完成、run7 全流程崩溃、run8 细对准振荡；run9 见 §7.9） |
| `docs\evidence\v6_autonomy_runs\run10_bigmodel|run11_bigmodel|run12_bigmodel_512|run13_bigmodel_512_90|run14_bigmodel_512_done\` | R7 大模型 run 归档（run10 修前 stopped、run11 256px 完成、run12/13 512px 未完成、run14 512px 完成；见 §12） |
| `docs\evidence\spatial_memory_headless.json` · `build\omni\robot_memory_headless.json` | 空间记忆 JSON（可 `--load-memory` 复用） |
| `build\omni\robot_run_headless.log` | 逐行日志（每步动作、位姿、简报 seq/字数、监督器事件、地标） |
| `docs\omni-3d-sim-task02-v6-autonomy.md` | 本文档；`docs\omni-3d-sim-task02.md` 顶部加 v6 链接 |
| `docs\omni-real-robot-migration.md` | 真实机器人迁移文档（接口契约、传感器/执行器映射、标定技能、安全限制） |

**省电**：所有 run 全部 `--headless`（无可见窗口，`browser_headless=true`），每次会话结束即停 7501/9022 会话并只杀
omni profile 的 Chrome；gpu8 侧只在调用期间有负载；单轮两阶段最多 ~15 min，每轮只加一处有针对性的修正
（run5 覆盖式探索 → run6 标定技能 → run7 转向阈值/越界保护 → run8 细对准分情况 → run9 全流程）。

---

## 11. 真实机器人迁移（R5）

> 完整接口契约、传感器/执行器映射、部署步骤与安全要求见
> [`omni-real-robot-migration.md`](omni-real-robot-migration.md)。这里只列改动与验证结论。

**改动**

| 文件 | 内容 |
|---|---|
| `docs/deploy/robot_backend.py`（新） | HAL：`RobotBackend` 接口 + `SimBackend`（CDP/`__SIM__`）+ `HttpRobotBackend`（`GET /telemetry`）+ `MockRobotBackend`（离线 JSON）+ `normalize_telemetry()`（兼容 ROS 风格字段）+ `make_backend()` |
| `docs/deploy/omni_robot_7501.py` | 监督器只依赖 `RobotBackend`；`Supervisor(robot, hm, log, gt_verify=None)`；`--backend sim|http|mock`、`--robot-url`、`--no-gt-verify` / `--gt-verify`、`--map-config`、`--mock-telemetry`；`--backend http` 时 `start_session` 用 `{"robot": true, "robot_url": ...}`；证据增 `backend{kind,supports_ground_truth,gt_verify,hardware_agnostic}` |
| `docs/deploy/spatial_memory.py` | `configure_floors()` 替换/扩展楼层边界；`norm_floor()` 支持自定义楼层名 |
| `examples/plugins/computer-use/robot_live.py`（新） | engine `RobotStream`：轮询 `GET /frame.jpg` → `on_frame`，`execute_action` → `POST /action`，`state().kind="robot"`、`virtual_input=True` |
| `examples/plugins/computer-use/session_live.py` | `SessionService.start` 支持 `robot: true` / `target: "robot"`（`RobotStream`），target payload `{"robot":true,"kind":"robot","url":...}` |
| `docs/deploy/robot_bridge.py`（新） | 参考机器人桥：`GET /telemetry`、`GET /frame.jpg`、`POST /action`、`POST /reset`；`--driver mock`（2D 运动学 mock，无 `__SIM__`）与 `--driver ros2`（骨架） |

**离线验证（不依赖 `__SIM__`，证据 `docs/evidence/real_robot_migration/`）**

| 测试 | 结果 |
|---|---|
| `test_real_backend.py` | `HttpRobotBackend.supports_ground_truth=False`、`ground_truth()=None`、`gt_verify_auto=False`；真机模式下 `note 厨房` 被接受（理由「真实部署模式：未启用仿真真值校验」）、`note 其他` 被拒；`RobotStream` 0.9 s 收 8 帧、`kind=robot`、`virtual_input=True`；`hold W 600` 位移 0.21 m；ROS 风格遥测归一化正确 |
| `test_robot_stream_engine.py` | 7501 → 9022 → `RobotStream` → mock 桥：会话 `target={"robot":true,...}`、`input_mode="robot"`、`stream_ready=true`、`stream_kind="robot"`、2.5 s 捕获 22 帧 / 推送 21 帧、`/api/omni/session/frame` 返回 16009 B JPEG、stop 后 `active=false` |
| `omni_robot_7501.py --backend http --no-gt-verify --skip-explore --max-task-steps 3` | 会话 `target={"robot":true,...}`、`[后端] http · 真值校验=关`；3 步 `hold T 300 / hold A 260 / hold D 270` 全部执行，遥测 yaw 0°→+23°→−1°，简报 959–1089 字，扫描积分 9 次，证据 `v6_real_backend.json` |
| `omni_robot_7501.py --headless --skip-explore --max-task-steps 1`（sim 冒烟） | 重构后 SimBackend 正常：`backend.kind=sim`、`gt_verify=true`、1 步 `hold T 300` 执行（`v6_sim_smoke.json`） |

**真机仍需补齐（如实）**：`robot_bridge.py --driver ros2` 只是话题/服务映射骨架（本机无 `rclpy`/真机，未实测）；
真机无 `__SIM__` 真值，`note` 只做词表归一化（建议加二次 VLM 确认或人工确认）；`done`/`held`/楼层切换需真机传感器
或人工确认；v5 逐字路线是仿真标定的，**不可直接迁移**，真机走 v6 自主模式 + 空间记忆。

---

## 12. 推理时延与模型升级（R7，2026-12-26）

> 用户诉求：每一步除了处理图片，还要等模型「思考」，机器人卡顿；可通过关思考 / 换更强模型解决；
> gpu8 所有卡可调度，ds4.1 量化部署（`strata-dsv41`）可关掉腾资源；确认是否有更大的 Qwen3.8 模型。

### 12.1 问题定位（实测）

| 项 | 实测 | 结论 |
|---|---|---|
| 27B 旧配置（run9 期间） | 长简报 2084 prompt tokens + 图 → **7.68 s**（sidecar `last_latency_s`） | 单步 ~8.2 s，360 s 探索预算只够 39–45 步 |
| 27B 旧配置参数 | `MEM_UTIL 0.13`、`--cpu-offload-gb 1.2`、`max-num-batched-tokens 256`、`max_pixels 87808`、`max-model-len 4096` | 显存几乎没用、权重/激活反复 offload，是慢的主因之一 |
| 思考开关（`chat_template.jinja`） | 模板 `enable_thinking` 未定义 = **开思考**（`reasoning_effort` 默认 `xhigh`）；sidecar `vllm_client.py` 已带 `chat_template_kwargs: {"enable_thinking": false}` | 关思考已生效，但**仅关思考不够** |
| 27B 开/关思考对比（同一请求） | 关思考 1.28 s / 7 tok；开思考 `reasoning_effort=low` 1.75 s / 4 tok（答错）；默认开思考 **11.24 s / 64 tok** 且推理文字混进 content | 开思考会多 ~10 s；关思考是必要项 |
| 27B 满显存（`start_27b_full.sh`） | prompt 419–1315 tok → **3.1–3.7 s**（warm）；text-only 211 tok → 2.08 s；1 tok → 1.32 s | 固定开销 ~1.3 s + ~0.15 s/tok，27B 单步下限 ~2–3 s |
| 大模型 `qwen3.8-flash-next`（:9007） | prompt 472–1400 tok + 图 → **0.38–0.52 s**（冷启动首请求 5.9–6.1 s）；completion 7–8 tok，无 reasoning 输出 | 单步时延降一个数量级 |

### 12.2 做了什么

1. **释放 gpu8**：停 `strata_control.runtime` / `serve.server` / `strata-dsv41`（ds4.1 量化部署），8 卡各释放 17–20 GB；
   27B 容器 `qwen38-27b-vl` 停掉（不再需要）。
2. **27B 满显存重配**（`/data/models/deploy/qwen38-27b-vl/start_27b_full.sh`，本地存档 `_work` 已删）：
   `MEM_UTIL 0.85`、去掉 `--cpu-offload-gb`、`MAXPIX 200704`、`MAX_LEN 8192`、`MAX_BATCH 2048`、MTP spec=2。
   单步 7.68 s → 3.1–3.7 s，但固定开销 ~1.3 s 决定了 27B 无法做到 <1 s。
3. **换更大模型**：gpu8 上已有 `Qwen3.8-Flash-Next-W4A16-AutoRound`（Qwen4Exp MoE，169 GB，hidden 2560 / 48 层 /
   27 层 ViT），部署目录 `/data/models/deploy/Qwen3.8-Flash-Next-W4A16-AutoRound-server-vision10fps/`：
   - vLLM `:9007`，`--served-model-name qwen3.8-flash-next`，TP4×PP2+EP，MTP spec=1，KV fp8 + CPU KV offload 64 GB/rank，
     `--enable-mm-embeds --enable-prompt-embeds`，`--reasoning-parser qwen3`，`--limit-mm-per-prompt '{"image": {"count": 64, "width": 1024, "height": 1024}, "video": 0}'`；
   - `start_vllm.sh` 原 `shortest_edge 65536`（≈256px）；新增 `start_vllm_hi.sh`（`MM_SHORT` 环境变量，默认 262144 ≈512px）；
   - sidecar `start_sidecar_27b.sh` 默认改为 `VLLM_URL=http://127.0.0.1:9007`、`VLLM_MODEL=qwen3.8-flash-next`、
     `MODEL_DIR=/data/models/Qwen3.8-Flash-Next-W4A16-AutoRound`（sidecar 仍跑在 `:9012`，engine 的 `OMNI_SIDECAR` 不变）。
4. **机器人模式 `note` 免重复守卫**（`gpu8/sidecar_session.py`，md5 `0081a054946f44df142a0a6c409e54a9`，37 PASS）：
   run10 探索 27 步被 sidecar「连续 3 次同一/相邻区域无效动作」守卫 `stopped`（模型反复 `note 厨房` 被位姿校验拒绝）。
   改为 `_is_robot()` 时 `note` 不计入重复守卫；监督器 `omni_robot_7501.py` 新增 `_note_reject`：被拒后下一步注入
   【标注被拒】并跳过【地标提醒】/强制问答一步。
5. **图片预算对比**：`MM_SHORT=65536`（run10/run11）vs `262144`（run12–run14）。512px 下 QA 接受率明显提高
   （run11 asked 11 / accepted 3 / rejected 19 → run14 asked 15 / accepted 8 / rejected 20，能认出厨余垃圾袋、绿色厨余桶），
   但模型在桶边绕行步数更多（70 → 92 步），因此 512px 需要 `--max-task-steps 100`。

### 12.3 实测对比（同一 v6 全流程，无预载记忆）

| run | 模型 / 图片预算 | 探索 | 任务 | 总用时 | 结果 | 单步模型时延 |
|---|---|---|---|---|---|---|
| run9 | 27B 旧配置 / 87808 px | 38 步 / 360.5 s | 58 步 / 476.1 s | **836.6 s** | done+binned | 7.68 s |
| run10 | Flash-Next / 256px（修前） | 27 步 / 49.7 s（stopped） | 69 步 / 145.2 s | 195.8 s | done+binned | 0.44 s |
| run11 | Flash-Next / 256px（修后） | 40 步 / 74.0 s | 70 步 / 157.5 s | **232.6 s** | done+binned | 0.52 s |
| run12 | Flash-Next / 512px | 40 步 / 70.2 s | 70 步 / 146.5 s（max_steps） | 217.9 s | 未完成（距桶 1.07 m） | 0.52 s |
| run13 | Flash-Next / 512px，任务 90 步 | 40 步 / 69.6 s | 90 步 / 182.0 s（max_steps） | 252.8 s | 差 1 步（投放 2/3） | 0.44 s |
| run14 | Flash-Next / 512px，任务 100 步 | 40 步 / 69.4 s | 92 步 / 190.0 s | **260.2 s** | **done+binned** | 0.52 s |

**结论**：
- 单步模型时延 **7.68 s → 0.38–0.52 s（约 15–20×）**；v6 全流程总用时 **836.6 s → 232.6 s（256px）/ 260.2 s（512px），约 3.2–3.6×**。
- 关思考（`enable_thinking=false`）已确认生效；但 27B 即使满显存也有 ~1.3 s 固定开销，**换更大模型才是数量级改善**。
- 推荐配置：`qwen3.8-flash-next` @ gpu8:9007 + `MM_SHORT=262144` + `--max-task-steps 100`（run14：`done=True binned=True`，260.2 s）；
  若只求最快，`MM_SHORT=65536` + `--max-task-steps 70`（run11：232.6 s）也可完成，但视觉问答弱。
- 证据：`docs/evidence/v6_autonomy_runs/run10_bigmodel/`、`run11_bigmodel/`、`run12_bigmodel_512/`、
  `run13_bigmodel_512_90/`、`run14_bigmodel_512_done/`（各含 `evidence_v6_full_runN.json`、`final_frame_runN.jpg`、
  `map_brief_runN.txt`；run11/run14 另含 `robot_memory_runN.json`，run14 含 `robot_run_headless.log`）。

### 12.4 复现（gpu8 侧）

```bash
# 1) 释放资源（ds4.1 量化部署）
docker stop strata-dsv41 strata_control.runtime serve.server 2>/dev/null || true
# 2) 大模型 vLLM（512px 图片预算；首次启动约 4–6 min）
MM_SHORT=262144 bash /data/models/deploy/Qwen3.8-Flash-Next-W4A16-AutoRound-server-vision10fps/start_vllm_hi.sh
# 3) sidecar（默认已指向 :9007 / qwen3.8-flash-next）
bash /data/models/deploy/qwen38-27b-vl/start_sidecar_27b.sh
# 4) 本地（mini-code-omni 目录）
python -X utf8 docs\deploy\omni_robot_7501.py --headless --max-explore-steps 40 --max-explore-s 360 --explore-attempts 1 \
  --max-task-steps 100 --max-task-s 720 --task-attempts 1 --qa-every 5 --out <证据.json>
```

> 注：`start_vllm_hi.sh` 里 `docker stop` 后紧接 `docker rm` 在容器仍处于运行态时可能失败（run12 前遇到
> `Conflict. The container name "/qwen-vision10fps" is already in use`），重跑前先 `docker container rm --force qwen-vision10fps`。

---

## 13. v6.4（2026-12-28）：FPV 机械臂画中画 + 模型自主闭环控臂（`--model-arm`）+ gpu8 释放前清理

### 13.1 问题：FPV 画面里看不到机械臂，pick/drop 此前也不是模型决策的

用户质疑（2026-12-28）：「机械臂的操作，是不是真的由模型来操作的？因为我发现画面上看不到机械臂，换我上我都控制不了」。核查后两点都成立：

1. **画面里看不到机械臂**：默认 FPV 云台相机装在机身上方（第一视角），机械臂在视锥之外（只有俯仰/转向时才可能扫到）；
   画面上也没有夹爪/关节/手持/升降读数 —— 人看着画面无法判断机械臂在干什么，也无法对着画面操作它。
2. **pick/收臂/drop 不是模型决策的**：v6.2 起这三个动作由监督器把 v5 标定序列拆成「本步只输出这一行」的逐字提示
   （`SKILLS_DEFAULT`，pick 17 步 + drop 3 步），模型只做「照抄」。也就是说 TASK 02 的机械臂动作是预先写好的脚本，
   模型负责的是驾驶（探索/导航/换层/对准）。

机械臂本身是可以用同一套按键操作的（`key 1..6` 选关节、`hold J/K` 转动、`hold Q/E` 升降、`H` 回位、选 6 后 `J/K`
开合夹爪；run20/run26 的按键执行都是真的），缺的是「看得见 + 模型自己在闭环里决定怎么动」。

### 13.2 仿真改造（`robot_home_sim` → 画中画机械臂相机）

- 源码 `D:\project_ai\robot_home_sim`：`src/main.js`、`styles.css`、`index.dev.html`；重建单文件
  `robot-home-sim/robot_home_sim.html`（**2,655,143 B**）。
- 第二相机 `armCam`：第三人称**机械臂工作相机**（跟随夹爪，姿态随关节角实时更新；`ARM_PIP.pick` 在候选机位里挑夹爪/腕部
  在画面中最居中的那个）。FPV 主画布每帧用 scissor 做第二次 `renderer.render(scene, armCam)` 画进右上角**画中画**；
  DOM `#armPip` 与画中画对齐，`#armPipInfo` 显示关节角 / 夹爪 / 手持 / 升降。
- 开关：`?pip=off`（或 `__SIM__.setPip('off')`）关画中画；`?view=arm` 全屏机械臂视角（人工调试）；
  `__SIM__.pipInfo()` / `armCamInfo()` / `state().pip` 读回状态（`{mode, visible, rect, pick}` 等）。
- 实测（`probe3.json`，隔离 Chrome，1280×800）：`pip={mode:'arm', vis:true, rect:[951,79,319,239], pick:2}`，
  `tipScreen=[1110,196]` 落在画中画内（`inPip:true`），`overlap:[]`（与 views/env/dock/tele 无重叠）；
  视口自适应 1000×880 → `rect:[630,504,360,270]`，1600×1000 → `[1088,186,360,270]`；`?view=arm` → `view:'arm'`、pip 隐藏；
  `?pip=off` → `mode:'off'`、`vis:false`。
- 人工按键（真实 `pressKey/releaseKey`，`probe3.json → manual`）：

  | 操作 | 关节（J1..J6，°） | 夹爪 rad |
  |---|---|---|
  | before | 0, −90, 90, 0, 2.8, 90 | 1.571 |
  | `key 2` + `hold J 500` | 0, **−38.4**, 90, 0, 2.8, 90 | 1.571 |
  | `key 3` + `hold K 600` | 0, −38.4, **28.1**, 0, 2.8, 90 | 1.571 |
  | `key 4` + `hold J 300` | 0, −38.4, 28.1, **30.9**, 2.8, 90 | 1.571 |
  | `key 6` + `hold K` | 0, −38.4, 28.1, 30.9, 2.8, **43.6** | **0.761** |
  | `H` | 0, −90, 90, 0, 2.8, 90 | 1.571 |

  ⇒ 人工按 `1..6` 选关节、`J/K` 转、`Q/E` 升降、`H` 回位，画面（画中画 / `?view=arm`）与读数同步变化。
- 回归：`test_v5.py` **27/29 PASS**（`test_v5_report.txt`；E03/E04 因 8787 服务未启动而预期 FAIL）。
- 证据：`docs/evidence/fpv_arm_camera_20261228/`（`probe3.py/json`、`probe4.py/json`、`test_model_arm.py`、
  `v61_fpv_home.png`、`v61_fpv_pipoff.png`、`v61_view_arm.png`、`crop_v61_fpv_home|fpv_street|manual_J2+500ms|pick_10|pick_13.png`）。

### 13.3 遥测与 `--model-arm`（模型自主闭环控臂）

- `robot_backend.py`：`TEL_JS` / `TEL_JS_HONEST` 增 `tip: {fwd, left, up}`（`tipLocal`：夹爪尖端在机器人系的位置）；
  `DETECT_JS` 的 pickables 增 `up`；`_honest_read` 增 `tip`；`_honest_object_pose` 增 `up`。
- `omni_robot_7501.py --model-arm`（`supervisor.model_arm`；`omni_agent_demo.py --model-arm` 透传；不传时行为不变）：
  - **pick**：给模型 目标点（机器人系三轴：前/左/高）+ 误差（目标−尖端）+ 实测（升降 / 夹爪 / 手持 / 选中关节）+
    关节角与限位 + **「上一步后」实测增量**（按上一步是 `key` 还是 `hold` 给不同说明）+ 操作手册 `ARM_HINT_TXT`
    （`key N` 只选关节不动作；`hold J` 正转 / `hold K` 反转 103°/s；`hold Q/E` 升降 0.25 m/s；HOME 构型下各关节方向
    （来自 `probe4.json` 实测）；「抓地上物体常见构型参考」）；要求**每步只输出 1 个动作**（`key N` 或 `hold J/K/Q/E ms`）。
  - **收臂**（`held && d_p ≤ 0.15`）：输出 目标（升降 0 / J1 0 / J2 −90 / J3 +90 / J4 0）+ 还差角度 + 要求；
    满足 `_arm_stowed`（`-0.04 ≤ lift ≤ 0.06`、`|J1|≤12`、`|J2+90|≤8`、`|J3−90|≤8`、`|J4|≤8`）自动记 `stowed` 并清技能去下一子任务。
  - **drop**：`key 6` → `hold J 900` → `wait`（看 `binned` /「任务完成」）。
  - 记录：`skills.log` 每条 `{skill, event:"model_action", by:"model", action}`；`arm_log` 每步 `{kind, tip, joints, lift, grip, sel, held}`；
    `evidence_full.json` 带 `model_arm`、`supervisor.model_arm`、`supervisor.arm_log`（末 60 条）。
  - 修复：`_arm_delta_text` 在「上一步是 `key N`」且姿态没变时不再误报「无变化（关节可能已到限位 / 没选中）」，
    而是明确「key N 只是切换选中的关节、不会让关节动；现在选中的是 J2，要让它动就发 hold J ms / hold K ms」；
    只有上一步是 `hold …` 且无变化时才提示「限位 / 方向反了 / 时长太短」。离线 `test_model_arm.py`（FakeRobot）通过。

### 13.4 实测（honest + headless + `--agent`，载入 run26 记忆，任务「去厨房拿厨余垃圾袋丢进绿色厨余桶」）

| 运行 | 臂动作（全部 `by=model`） | 步数 / 用时 | 结果 |
|---|---|---|---|
| 首轮（run1，`exec-aae3135a`，未归档） | 模型在 `key 2/3/4` 间反复选关节、从不 `hold` | — | 根因：选关节后简报误报「无变化（关节可能已到限位）」→ 已修 delta 文案 + 要求行写明「key N 只是选关节」 |
| **`demo_agent_fast_arm`**（run2，`honest_runs/demo_agent_fast_arm/`） | 16 个：pick 9（第 25–33 步，第 33 步 `hold K 600` → `grip=0.48`、`held=['Food waste bag / 06']`）+ 收臂 7（第 34–40 步 `hold Q 950` → lift 0.004 到位） | 120 步 / 294.9 s（max_steps） | **臂成功、任务未完成**：子任务 4/7；第 66–120 步在电梯口来回（`hold W 4000/1500 → hold S 1000 → …`），`ride_elevator` 一直 pending → `done=False`；120 动作 0 失败 / 0 无效 / 0 stale |
| **`demo_agent_fast_arm3`**（run3，`honest_runs/demo_agent_fast_arm3/`） | 19 个：pick 9 + 收臂 7 + drop 3 | **55 步 / 125.5 s** | **`done=True` `binned=True`**：终态 L1 (−6.705, 3.542)，子任务 7/7；55 动作 54 执行、0 失败 / 0 无效输出 / 0 stale；52 次 prompt；`stats.last_latency_s=0.441` |

run3 的臂轨迹（`records` + `arm_log`）：第 11 步 `hold E 1000` 升降 0→−0.236 m；第 13 步 `hold J 1800` J2 −90→+96.5°；
第 15 步 `hold K 1250` J3 90→−40.6°（尖端 fwd −0.02→0.466 / up 0.326→0.086）；第 17 步 `hold J 150` J4 0→15.5°；
第 19 步 `hold K 600` J6 90→27.3°、夹爪 1.571→0.476 rad、`held=['Food waste bag / 06']`；
第 20–26 步收臂（J2→−90°、J3→90.9°、J4→−1.7°、升降→0.004 m）→ `stowed`；第 53 步 `key 6`、第 54 步 `hold J 900`
夹爪→1.745 rad 松手（toast「松手 · 厨余垃圾袋 正落入绿色厨余桶 …」）、第 55 步 `wait` → `done=True binned=True`。

- 对比基线：同任务、同记忆、同模型配置下，标定照抄 `docs/evidence/honest_runs/demo_agent_fast_repro/` 为 52 动作 / 103.7 s
  （`skills.log` 全是 `pick/step` / `drop/step`）；`--model-arm` 为 55 步 / 125.5 s（**+3 步 / +21.8 s**）。
  run2 与 run3 的模型自定时长并不相同（`hold J 1260 / hold K 160 / hold Q 950` vs `hold J 1270 / hold K 150 / hold Q 950`），
  动作是模型逐步输出的，不是固定序列。

**诚实边界**：

1. 操作手册里给了「常见构型参考」（E 1000 → J2 1800 → J3 K 1250 → J4 J 150 → 夹爪 K 600），run3 基本沿用了这一参考；
   所以准确说法是「**模型看每步反馈执行/微调一个参考构型**」，不是「从零探索出抓取策略」。首轮振荡 + run2/run3 时长差异
   说明动作确实由模型逐步输出，但提示仍显著约束了解空间。
2. 模型控臂主要靠简报里的**数字**（尖端 / 关节 / 手持 /「上一步后」增量）闭环，画中画是画面辅助（512px 图片预算下它只占主画面
   右上角一小块）；画中画 / `?view=arm` 首要解决的是**人**能看见、能按键接管、能调试与取证。
3. 每步 1 个动作 + `key N` 只选关节：一个 pick 至少 9 个动作（+ 收臂 7 + drop 3），`--model-arm` 比照抄多花 3 步 / ~22 s。
4. run2 的电梯口 55 步循环是**既有**换层提示问题（非 `--model-arm` 引入；run13–run25 在同一位置常失败，run26 / arm3 通过），本轮未修。
5. `--model-arm` 依赖 gpu8 sidecar（`:9012`）+ vLLM（`:9007`）；gpu8 已于 2026-12-28 09:00 CST 释放并清理（§13.5），之后复跑需换模型端点。
6. `omni_agent_demo.py` 结束时子进程输出解码偶发 `UnicodeDecodeError`（退出码 1，证据文件已写出）——既有 cosmetic 问题，未修。

### 13.5 gpu8 释放前清理（2026-12-28 03:40–03:43 CST）

用户要求：gpu8（`115.231.162.180`）今早 **09:00 CST** 释放，之前清理「我们的」非系统文件（代码 / 临时文件 / 容器 / 镜像），
开源模型权重可留。

- **删除**：我们的容器 6 个（`qwen-vision10fps`（首次 `docker rm -f` 报 `PID 2682533 is zombie and can not be killed`，
  随后 shim 退出为 `Exited (137)`，再 `docker rm -f` 成功）、`qwen-27b-sidecar`、`qwen38-27b-vl`、`qwen-vision10fps-sidecar`、
  `vllm-qwen38`、`qwen9007w4a16`）；镜像 9 个（`vllm-sm89:0.33.0-uva2` … `-uva9` + `vllm-sm89:0.33.0`，≈164 GB）；
  `/data/models/deploy/{qwen38-27b-vl, Qwen3.8-Flash-Next-W4A16-AutoRound-server-vision10fps,
  Qwen3.8-Flash-Next-W4A16-AutoRound-server, Qwen3.8-Flash-Next-AWQ-INT4-server}`（≈5.4 GB）；`/tmp` 我们 142 项（`left=0`）；
  `/opt/download_qwen38_fp8.sh`、`/qwen_run.sh.orig`；清空 `/root/.bash_history`（原 29,880 B）。
- **清理后复查**（`s8_out.txt`，03:42:56）：`nvidia-smi` 8 卡 **1 MiB / 0 %**、无计算进程；9007 / 9010 / 9011 / 9012 无监听
  （仅系统既有 `9000` hpot.py、`9001` ainode_mgr）；`docker ps -a` 只剩 `dcgm-exporter` / `node-exporter`（Up 7 weeks）与
  3 周前已停的 `maya-*`；`docker images` 只剩机器既有（`maya*` / `lazymio/vllm-backport` / 监控 / `ai_river` / `cude-env` / `cuda` / `nginx`）；
  `/data/models/deploy/` 只剩 11-08 既有的 `…-cvec`（664 K）；`/tmp` 12-25 之后新增仅 `/tmp/__pycache__`（1.4 KB，非本次会话）。
- **未动**（不是我们的 / 用户说可留）：`/data/models/` 下的开源权重（`Qwen3.8-Flash-Next-AWQ-INT4` 180G、`…-FP8` 173G、
  `…-W4A16-AutoRound` 169G、`GLM-5.3-Flash-*`、`Qwen3.8-27B-*` 等）；`/tmp` 10 月的大目录（`moeref` 48G、`mtp1..4`、`strata_mtp*`、
  `rr_*` 等）；12-24 的 miniredis 测试残留；`/home/mini-work/*`（12-08～12-16）；`/root/mini-work`；`/var/tmp/strata-dsv4-ctx`；
  `/opt/{copt72,hpot,Strata}`；`maya-*` 容器/镜像。
- **本地**：8787 / 9022 / 7501 / 9333 的 detached 演示服务已停（端口无监听）；隔离 Chrome 0 个；用户自己的 Chrome / 7500 实例（PID 13540）未触碰。
- **证据**：`docs/evidence/gpu8_cleanup_20261228/`（`clean_out.txt`、`s6_out.txt`、`s8_out.txt`、`README.md`）。
- **追加：深度清理到「只剩干净系统」**（用户 08:17：「gpu8删除到就剩干净系统就行」；08:19:37–08:22:33 CST，K5，`deep_*.txt`）：
  ① Docker 删 `maya-b/a/router/glm53flash` 容器、`maya`×2 / `lazymio/vllm-backport` / `ai_river` / `cude-env` / `cuda`（2 tag）/ `nginx` 镜像、`maya*`×4 卷（保留 `dcgm-exporter`、`node-exporter`）；
  ② 删 `/data/models`（740G 开源权重，含 11-08 的 `…-cvec`）、`/data/strata`（455G）、`/data/dsh_bench`、`/data/maya*`、`/data/deploy`、`/data/.ms_cache`、`/tmp` 全部（原 89G）、`/var/tmp/{strata-dsv4-ctx,srv147.py}`、`/opt/{copt72,Strata}`、`/home` 20 个用户目录（`mini-work`/`boht`/`ldk`/`deploy-v4`/`ai_work`/`chongxin`/`qzx` 等）、`/root` 下除 `.ssh/.bashrc/.profile` 外全部（`.cache` 4.1G、`.debug` 1.2G、`.cursor-server` 545M、`.npm` 380M 等）；
  ③ 删 `/ai_data`（60G 业务 dispatch 数据集）、根下散落 `/tmp_{sha,sz}_{gpu8,n5}.txt` 与 `/eval /out /patch /res /scripts /models`、`journalctl --vacuum-size=50M`（释放 3.9G）、`apt-get clean`、`docker builder prune -a -f` + `docker system prune -a -f`（回收 0B）；
  ④ 删 `/home/ai_node/cs`（24G 各城市 dispatch 实验产物）+ 截断 `/home/ai_node/logs/{cron.log,mgr.log,panic.out}`（原 2.3G，保留文件供 cron/watchdog 追加）。
  **终态**（`deep_stage3_out.txt`，08:22:33）：`/` used **38G（10%）**（清理前 286G / 69%）、`/data` **60K（1%）**（前 1.2T / 36%）；
  `docker ps -a` 仅 `dcgm-exporter`、`node-exporter`（Up 7 weeks），镜像仅 `nvidia/dcgm-exporter:latest` 170MB + `prom/node-exporter:latest` 26MB，无卷、无 build cache；
  8 卡 1 MiB / 0 % 无计算进程；平台代理存活：`ainode_mgr`（:9001）、`uaibasic-node`、`uai_agent/agent`（:9107）、`hpot.py`（:9000/…）、`node_exporter`（:9100）、`dcgm-exporter`（:9400）、`sshd`（:22）。
  保留 = 干净系统 + 平台节点件：OS/驱动（`/usr` 17G 含 CUDA 13.0 4.4G、`/boot` 573M、`/var` 11G 其中 `/var/lib/docker` 9.9G —— `docker system df` 只显示 195.9MB 镜像 + 1.03GB 容器，overlay2 里 7.0G+370M 两个 `cache-id` 层 prune 回收 0B，未手工动 docker 内部目录）、`/data/monitoring-agent`、`/home/ai_node`（1.4G 节点软件，`mgr` 运行中）、`/home/ai-servers`、`/home/uai_agent`、`/opt/{hpot,containerd}`、`/root/{.ssh,.bashrc,.profile}`、`/home/{docker,home,opt}`（≈0.3M）。用户 Chrome/7500 PID 13540 未触碰。

### 13.6 复现

```powershell
# 仿真链路（8787 + 9022 + 7501）与 sidecar 在跑时：
cd D:\mini-code-work\xiaozhou-tools\mini-code-omni\docs\deploy
python -X utf8 omni_agent_demo.py --headless --model-arm --out ..\evidence\honest_runs\demo_agent_fast_arm3\evidence_full.json
# 离线简报测试（无需服务/模型）：
python -X utf8 ..\evidence\fpv_arm_camera_20261228\test_model_arm.py
# 画中画 / 人工按键探针（需 8787 仿真页）：
python -X utf8 ..\evidence\fpv_arm_camera_20261228\probe3.py
```
