# 交接文档（HANDOVER）· 2026-12-27（2026-12-28 v6.4 更新见 §0）

> 仓库：<https://github.com/zhoujiannan-nb/xiaozhou-tools>（public）· 交接时 `main` HEAD = `edf3ac3`「R9.18c 默认一键演示复跑（58 步 / 114.7 s，done=True binned=True）」（12-28 前 HEAD = `c9e15d3`「交接：HANDOVER.md + 状态更新 + 一键演示复跑（52 步 / 103.0 s，done=True binned=True）+ headless 清理匹配 mini-code-omni 目录」）
> 本文件写给接手的人/下一个会话：**先读这里，再读 [`REQUIREMENTS.md`](REQUIREMENTS.md)（需求与验收唯一台账）**。
> 本次交接同时提交了：本文件、根 `README.md` / `mini-code-omni/README.md` 的状态更新、复现证据 `mini-code-omni/docs/evidence/honest_runs/demo_agent_fast_repro/`，以及一处省电清理的小修复（见 §7）。

---

## 0. 2026-12-28 更新（v6.4：机械臂可见 + 模型自主闭环控臂 + gpu8 释放前清理）

- **FPV 画中画机械臂相机**（`robot-home-sim/robot_home_sim.html`，2,655,143 B；源码 `D:\project_ai\robot_home_sim`）：
  FPV 主画面右上角叠加第三人称机械臂工作相机（`armCam`，跟随夹爪）画中画 `#armPip` + 读数 `#armPipInfo`（关节/夹爪/手持/升降）；
  `?pip=off` 关、`?view=arm` 全屏机械臂视角、`__SIM__.setPip/pipInfo/armCamInfo/state().pip`。
  人工按键实测 `key 2`+`hold J 500` → J2 −90→−38.4°、`key 3`+`hold K 600` → J3 90→28.1°、`key 4`+`hold J 300` → J4 0→30.9°、
  `key 6`+`hold K` → 夹爪 1.571→0.761、`H` → HOME。证据 `mini-code-omni/docs/evidence/fpv_arm_camera_20261228/`（`probe3.py/json`、`probe4.py/json`、截图）。
- **`--model-arm`：pick / 收臂 / drop 的机械臂动作真正由模型闭环输出**（不再由监督器输出照抄的标定序列）：
  `omni_robot_7501.py`（`omni_agent_demo.py --model-arm` 透传）给模型 目标点 + 本体实测（关节/升降/夹爪/手持/尖端 `fwd,left,up`/选中关节）+
  「上一步后」实测增量 + 操作手册；模型每步只发 1 个 `key N` 或 `hold J/K/Q/E ms`；`skills.log` 记 `by:"model"`。
  实测（honest + headless + `--agent`，载入 run26 记忆）：
  - `docs/evidence/honest_runs/demo_agent_fast_arm/`（run2，**未完成**）：120 步 / 294.9 s，模型 16 个臂动作完成夹取（第 33 步 `hold K 600` → `held=['Food waste bag / 06']`）+ 收臂；第 66–120 步电梯口循环 → `done=False`（既有换层提示问题，未修）。
  - `docs/evidence/honest_runs/demo_agent_fast_arm3/`（run3，**完成**）：**55 步 / 125.5 s `done=True binned=True`**，终态 L1 (−6.705, 3.542)；19 个臂动作全部 `by=model`（pick 9 + 收臂 7 + drop 3），0 失败 / 0 无效输出 / 0 stale，子任务 7/7；对比标定照抄基线 `demo_agent_fast_repro`（52 动作 / 103.7 s）多 3 步 / +21.8 s。
  - 诚实边界：提示里的「常见构型参考」仍显著约束解空间（run3 基本沿用）；控臂主要靠简报数字闭环，画中画是画面辅助。详见 `docs/omni-3d-sim-task02-v6-autonomy.md` §13。
- **gpu8 已于 2026-12-28 03:40–03:43 CST 清理并停掉我们的全部服务**（09:00 CST 释放）：删 6 个容器 / 9 个镜像（`vllm-sm89:0.33.0*`，≈164 GB）/ 4 个 `/data/models/deploy/*` 目录（≈5.4 GB）/ `/tmp` 我们 142 项 / `/opt/download_qwen38_fp8.sh`、`/qwen_run.sh.orig`，清空 `/root/.bash_history`；清理后 8 卡 1 MiB / 0 %、9007/9010/9011/9012 无监听。**08:17 用户追加「gpu8删除到就剩干净系统就行」→ 08:19:37–08:22:33 CST 深度清理（K5）**：再删 `/data/models`（740G）/ `/data/strata`（455G）/ `/data/dsh_bench` / `/data/maya*` / `/data/deploy` / `/data/.ms_cache`、`/ai_data`（60G）、`/tmp` 全部（89G）、`/home` 20 个用户目录、`/home/ai_node/cs`（24G）+ 截断其 logs（2.3G）、`/root` 下除 `.ssh/.bashrc/.profile` 外全部（6.4G）、`/opt/{copt72,Strata}`、`/var/tmp` 残留、`maya*`/`lazymio`/`ai_river`/`cude-env`/`cuda`/`nginx` 容器镜像卷、journal 3.9G、apt 缓存、根下散落文件。**终态**：`/` used **38G（10%）**（前 286G / 69%）、`/data` **60K（1%）**（前 1.2T / 36%）、`docker ps -a` 仅 `dcgm-exporter`/`node-exporter`、镜像仅 `nvidia/dcgm-exporter:latest` + `prom/node-exporter:latest`、无卷；8 卡 1 MiB / 0 %；平台节点代理存活（`ainode_mgr` :9001、`uaibasic-node`、`uai_agent/agent` :9107、`hpot.py` :9000、`node_exporter` :9100、`dcgm-exporter` :9400、`sshd` :22）；保留 OS/驱动、`/data/monitoring-agent`、`/home/ai_node`（节点软件，`cs` 已删）、`/home/ai-servers`、`/home/uai_agent`、`/opt/{hpot,containerd}`、`/root/{.ssh,.bashrc,.profile}`。证据 `mini-code-omni/docs/evidence/gpu8_cleanup_20261228/`（`deep_before.txt`、`deep_stage1_out.txt`、`deep_stage2_out.txt`、`deep_stage3_out.txt`）。
  ⇒ **§2 的 gpu8 链路与 §6 的一键复现现在需要换模型端点（gpu8 已不可用）**；本地 8787/9022/7501 服务也已停（按需 `--check` 拉起），用户自己的 7500 实例未触碰。
- 需求台账已补 **R13 / J1–J5**（机械臂）与 **R14 / K1–K4**（gpu8 清理），见 `REQUIREMENTS.md`。

---

## 1. 一句话现状

| 项 | 状态 |
|---|---|
| 总目标（视觉视频模型驱动的机器人任务线上仿真：探索建图 → 空间记忆 → 任务分解 agent → 完成 TASK 02 丢垃圾） | ✅ **已跑通**，而且是**去真值化（honest）+ 任务分解 agent** 的全流程 `done=True binned=True` |
| 需求台账 R1–R14、验收 A–K | ✅ 全部通过（详见 `REQUIREMENTS.md` §1–§3） |
| 一键演示（默认：载入 run26 归档记忆，honest agent 任务阶段） | ✅ 约 2 分钟稳定通过（12-27 复跑：**52 步 / 103.0 s / done=True binned=True**） |
| 冷启动全流程（`--full`，无预载记忆自己探索再任务） | ✅ 已达成（run26：探索 56 步 / 139.3 s + 任务 99 步 / 235.8 s = 375.3 s），但探索阶段有随机性，不作一键演示默认 |
| 迁移到线下真机 | ⚠️ 架构/HAL/参考桥/文档齐全、mock 离线验证通过；**真机 ROS2 驱动仍是骨架，未在真机上实测** |
| 机械臂（R13 / J1–J5） | ✅ FPV 画中画机械臂相机可见 + 人工按键可控 + `--model-arm` 模型闭环控臂（run3：55 步 / 125.5 s `done=True binned=True`，19 个臂动作全部 `by=model`） |
| gpu8 服务（`115.231.162.180`） | ⛔ **2026-12-28 03:40–03:43 CST 停掉我们的全部容器/镜像/部署目录，08:19–08:22 CST 深度清理到只剩干净系统**（`/` 38G/10%、`/data` 60K、Docker 仅 `dcgm-exporter`+`node-exporter`、平台代理存活、8 卡 1 MiB / 0 %；按计划 09:00 释放）（R14 / K1–K5）；不再可用，复跑需换模型端点 |

**最新版比 12-25 那版（v6 自主模式「TASK 02 未自主完成」）强在哪**：去掉了仿真真值注入（R9）、加了分层空间记忆（R8）、任务分解 agent + 工具化子任务上下文（R10）、手机遥控 + 机械臂低成本方案（R11）、视觉闭环改进调研（R12），模型换成 `Qwen3.8-Flash-Next-W4A16-AutoRound`（单步 0.38–0.52 s）。

---

## 2. 系统架构与端口（本地 + gpu8）

> 2026-12-28 起 **gpu8 已释放、上述 9007/9012 不再监听**；下图保留为设计参考（端口只换端点地址即可）。本地 8787/9022/7501 也已停，按需 `--check` 拉起。

```
gpu8 (115.231.162.180)  ← 已清理（12-28），仅作历史参考
┌──────────────────────────────────────┐   ┌──────────────────────────────────────────────────────────┐
│ qwen-vision10fps  vLLM  :9007        │   │ 8787  robot-home-sim/server.mjs  （单 HTML 3D 仿真静态页） │
│  Qwen3.8-Flash-Next-W4A16-AutoRound  │   │ 7501  mini_code_omni.exe web -p 7501（omni 分支 Go 客户端）│
│  MM_SHORT=262144（≈512px 图片预算）  │◄──┤ 9022  examples/plugins/computer-use/engine.py serve      │
│ qwen-27b-sidecar  sidecar :9012      │   │ 9333  隔离 Chrome CDP（profile = build/omni/isolated-…）  │
│  （机器人自主模式提示词/动作解析）   │   │ 7500  ← 用户自己的 main 分支实例，**不要动**              │
└──────────────────────────────────────┘   └──────────────────────────────────────────────────────────┘
```

- 数据流：`omni_robot_7501.py` → 7501 `/api/omni/session/*` → 9022 engine（`browser_live` 用 CDP 打开 8787 `?view=fpv` 并注入按键）→ 隔离 Chrome 9333 → 每步截帧送 gpu8 sidecar 9012 → vLLM 9007 → 模型输出 `hold/key/note/wait/done` → 监督器执行并更新空间记忆。
- 模型与容器：`qwen-vision10fps`（:9007）、`qwen-27b-sidecar`（:9012）；27B 容器 `qwen38-27b-vl` 与 `strata-dsv41` 已停（R7 释放显存）。
- 启动脚本（`mini-code-omni/docs/deploy/`，路径全部相对 `HERE`，克隆到哪都能用）：
  `start_sim_8787.bat`（`node server.mjs 8787`，cwd=`robot-home-sim/`）、
  `start_engine_demo_9022.bat`（可见隔离 Chrome）/ `start_engine_9022.bat`（无头默认）、
  `start_client_7501.bat`（`build\omni\mini_code_omni.exe web -p 7501`，`MINICODE_HOME=build\omni\home7501`）、
  `start_agent_demo.bat`（一键演示入口，纯 ASCII 注释）、`start_demo_7501.bat`（旧 v5 演示）。
- 引擎侧机器人模式：`examples/plugins/computer-use/robot_live.py`（`RobotStream`，从 `robot_bridge` 拉帧/下发动作，`--backend http` 时用）。

---

## 3. 代码导览（`mini-code-omni/docs/deploy/`）

| 文件 | 大小 | 作用 |
|---|---|---|
| `omni_agent_demo.py` + `start_agent_demo.bat` | 4.7 KB | **一键演示**：检查/拉起 gpu8 sidecar（必要时 `ssh gpu8` 拉起 vLLM `start_vllm_hi.sh` + `docker restart qwen-27b-sidecar`）与本地 8787/9022/7501，然后跑 `omni_robot_7501.py --honest --agent --task …`。参数：默认（载入 run26 记忆 + `--skip-explore`，任务阶段）、`--full`（`--fresh` 冷启动探索+任务）、`--route`（旧 v5 逐字路线）、`--task "…"`、`--headless`、`--no-viewer`、`--model-arm`（透传给监督器：模型闭环控臂）、`--out FILE`、`--check`（只检查/拉起服务）、`--no-pause`（给 bat 用） |
| `omni_robot_7501.py` | 153 KB | **诚实自主监督器 + 两阶段 Runner**（探索 → 任务）。关键能力：`ScanOdom` 轮式+陀螺积分（扫描匹配 `reg=0.40` + 贴墙滑动投影修正 + 亚厘米收缩坐标下降）、检测器（FOV ±40° / 5 m 门限）、`note/hold/key/wait/done` 动作处理、`_skill_hint`（pick 17 步 / drop 3 步标定技能 + 视觉伺服；`--model-arm` 时不输出标定序列，改给目标点+本体实测+操作手册，由模型逐步输出臂动作、`skills.log` 记 `by:"model"`）、`arm_log`（每步尖端/关节/夹爪/手持）、`_floor_change_hint`（电梯）、`_pending_text`（待确认猜测）、分歧/脱困升级、房间标签一致性门控、drop 状态保持、**假完成门控**（honest 下模型 `done` 需遥测 `done`/`binned` 确认，否则记 `false_done` 并重发任务，`max_attempts=2`）、`--headless` 退出时省电清理。常用参数：`--honest` `--agent` `--task TEXT` `--fresh` `--load-memory FILE` `--skip-explore` `--explore-only` `--max-explore-steps N` `--max-task-steps N` `--headless` `--no-viewer` `--out FILE` `--backend sim\|http\|mock` `--robot-url URL` `--no-gt-verify` `--map-config FILE` `--skills FILE` `--odom-noise/--detect-noise/--detect-max-dist/--detect-half-fov` `--model-arm`（v6.4） |
| `robot_backend.py` | 50 KB | HAL：`RobotBackend` 接口（`read/keep_fpv/ground_truth/reset/close`）；`SimBackend(honest=…)`（只注入 `TEL_JS_HONEST`：odom 位姿、雷达 `Ye.scan`、本体 proprioception、离散楼层 L0/L1）、`HttpRobotBackend`（真机/桥）、`ScanOdom`。诚实模式 `supports_ground_truth=False`，控制回路里不出现 `__SIM__` 真值 |
| `spatial_memory.py` | 107 KB | 分层空间记忆 `HomeMap`：`floors → rooms(编号/标签/面积/质心/bbox) → views(多角度观测) → landmarks(语义地标) → topology(门/通道边)`；占据栅格 `FloorGrid`；A* `route()`（含 `allow_unknown` 小口袋保护）、`frontier_route(prefer_far=…)`、`brief()` 生成 prompt 简报、`export_svg()`、`ascii_map()`、`configure_floors()`/`--map-config`、JSON `save/load`、`pending_notes`/`guesses`/地标强锚点规则 |
| `task_agent.py` | 42 KB | R10 `TaskAgent`：规则式中文任务解析（7 子任务类型）、8 个工具（`list_rooms/where_am_i/route_to/describe_room/find_object/pick/drop/ride_elevator`）、每步子任务独立上下文、遥测驱动子任务完成判定；可独立离线运行（`--memory … --task … --pose=x,z,yaw`） |
| `robot_bridge.py` | 17 KB | 真机桥参考实现（`GET /telemetry` `/frame.jpg`、`POST /action` `/reset`，`--driver mock\|ros2`，ROS2 话题映射注释/骨架） |
| `remote_control.py` | 24 KB | R11 手机遥控 Web（`/` 页面、`/telemetry /frame.jpg /action /mode /reset`，`--driver sim\|mock`，`ControlState` manual/auto 互斥 + 接管） |
| `visual_loop_probe.py` | 56 KB | R12 视觉闭环时延/准确率对照实验脚本 |
| `gpu8/` | — | sidecar 部署：`sidecar_session.py`（108 KB，含机器人自主模式 `ROBOT_SYSTEM`）、`sidecar_vllm_client.py`、`deploy_sidecar.py`、`start_sidecar_27b.sh`、`start_27b*.sh`、单测 |
| `omni_demo_7501.py` | 38 KB | 旧 v5 逐字路线演示 + `ensure_services()`/`ensure_model_service()` 服务检查公共库 |

文档（`mini-code-omni/docs/`）：`omni-3d-sim-task02-v6-autonomy.md`（v6+R7，77 KB，**只写到 12-26 的 §12**）、`omni-3d-sim-task02.md`（v5）、`omni-task-agent.md`（R10+R9 的 run 记录、复现 §6、局限 §7，61 KB）、`omni-real-robot-migration.md`、`omni-remote-control.md`、`omni-visual-loop-exploration.md`、`qwendive-vs-ours.md`。**R8–R12 的权威记录在 `REQUIREMENTS.md` §2 E–I 与 §4 变更日志（R9.4–R9.18）**。

---

## 4. 需求与验收摘要（详见 `REQUIREMENTS.md`）

| 需求 | 内容 | 结果 |
|---|---|---|
| R1–R6 | 克隆仓库、读懂项目、3D 仿真 + omni 分支、视觉模型线上仿真、gpu8 模型、可迁移真机、台账持久化 | ✅ v5 TASK 02 `done+binned`；HAL/迁移文档完成 |
| R7 | 推理时延（关思考、释放 gpu8、换大模型） | ✅ 单步 7.68 s → 0.38–0.52 s；全流程 836.6 s → 232.6/260.2 s |
| R8 | 无户型图通用分层空间记忆 + 拓扑 + SVG | ✅ E1–E5（run7 等） |
| R9 | 仿真器只当操控器（去真值化：传感器读数而非真值） | ✅ F1–F5；**F4：run26 honest+agent 全流程 `done=True binned=True`** |
| R10 | 任务分解 agent + 工具化子任务上下文 | ✅ G1–G4（run26 子任务 7/7） |
| R11 | 手机 APP 遥控 + 机械臂低成本方案 | ✅ H1–H3（mock + sim 实测） |
| R12 | 视觉闭环短指令改进探索 | ✅ I1–I4（`omni-visual-loop-exploration.md` + `evidence/visual_loop/`） |
| R13 | 机械臂可见 / 可人工操控 / 模型闭环控臂（`--model-arm`） | ✅ J1–J5（`evidence/fpv_arm_camera_20261228/`、`evidence/honest_runs/demo_agent_fast_arm3/`） |
| R14 | gpu8 释放前清理我们的非系统文件并停服务 | ✅ K1–K4（`evidence/gpu8_cleanup_20261228/`） |

**run26（`docs/evidence/honest_runs/run26_floor_gate/`）关键数据**：`--headless --honest --fresh --agent --task "去厨房拿厨余垃圾袋丢进绿色厨余桶"`，总 375.3 s = 探索 56 步/139.3 s `targets_found` + 任务 99 步/235.8 s `done`；100 次模型调用、156 动作 154 执行 0 失败、0 无效、0 stale、893 帧；记忆 L0 46.93 m² + L1 124.79 m²，6 地标（厨余垃圾袋 L0、厨房 L0、餐桌 L0、电梯口 L0/L1 `elevator_ride`、绿色厨余桶 L1）；终态 L1 odom (-6.71, 4.14) 与投放位误差 0.04 m → `binned=True`。该归档的 `robot_memory.json` 就是一键演示默认载入的记忆。

---

## 5. 证据索引（`mini-code-omni/docs/evidence/`）

| 路径 | 说明 |
|---|---|
| `evidence_v5_task02_fix2.json/.jpg`、`evidence_v5_task02_demo*.{json,jpg}` | v5 逐字路线 TASK 02（154–162 s） |
| `v6_autonomy_runs/run1…run14/` | v6 自主模式：run9（27B 旧配置 836.6 s）、run11（大模型 256px 232.6 s）、**run14（大模型 512px 260.2 s，done+binned）** |
| `honest_runs/run1_explore … run26_floor_gate/` | R8/R9 全部诚实模式 run；**run26 = F4 达成**（`evidence_full.json/.jpg/.map.txt/.svg` + `robot_memory.json`） |
| `honest_runs/demo_agent_fast/` | R9.18c 归档的默认一键演示：58 步 / 114.7 s（总 127.4 s），`done=True binned=True`，40 次模型调用、369 帧 |
| `honest_runs/demo_agent_fast_repro/` | 本次交接 12-27 23:31–23:33 复跑（见 §6） |
| `honest_runs/demo_agent_fast_arm/`、`honest_runs/demo_agent_fast_arm3/` | **R13 模型闭环控臂**：run2（120 步 / 294.9 s，夹住垃圾袋+收臂，第 66–120 步电梯口循环 → 未完成）、**run3（55 步 / 125.5 s，done=True binned=True，19 个臂动作全部 `by=model`）** |
| `fpv_arm_camera_20261228/` | R13 仿真 PiP 改造证据：`probe3/4.py/json`（画中画几何/遮挡/视角切换/人工按键）、`test_model_arm.py`、`test_v5_report.txt`、`v61_*.png` 与 `crop_*.png` |
| `gpu8_cleanup_20261228/` | R14 gpu8 清理前后清单：`clean_out.txt`、`s6_out.txt`、`s8_out.txt`、`README.md` |
| `task_agent/offline_test.json`、`remote_control/`、`real_robot_migration/`、`visual_loop/` | R10/R11/R5/R12 离线与 mock 证据 |

---

## 6. 本次复现（2026-12-27 23:31–23:33，本机）

条件：电池 100% 且接交流电（`BatteryStatus=2`）；全程 **`--headless`**（无可见窗口）；gpu8 sidecar/vLLM 已在运行（`/health ok+encoder_ready`）。

```powershell
# 0) 克隆仓库（本次 clone --depth 20，HEAD edf3ac3）
# 1) 补 build（仓库不含 build/）：把 omni 分支的 7501 客户端 exe 放到 mini-code-omni/build/omni/
#    （本次从 D:\project_ai\mini_code_omni\build\omni\ 拷入 mini_code_omni.exe 22,009,856 B 12-25 03:53 与 home7501/）
# 2) 服务检查/拉起
cd D:\mini-code-work\xiaozhou-tools\mini-code-omni
python -X utf8 docs\deploy\omni_agent_demo.py --check
# 3) 复跑默认一键演示（无头，证据另存不覆盖归档）
python -X utf8 docs\deploy\omni_agent_demo.py --headless --out docs\evidence\honest_runs\demo_agent_fast_repro\evidence_full.json
```

结果（`docs/evidence/honest_runs/demo_agent_fast_repro/evidence_full.json`）：

| 指标 | 归档 R9.18c（`demo_agent_fast`） | 本次复跑（`demo_agent_fast_repro`） |
|---|---|---|
| 任务阶段 | 任务尝试 1：58 步 / 113.8 s `false_done` → 尝试 2：0 步 `done` | 任务尝试 1：**52 步 / 103.0 s `done`**（无 false_done） |
| 演示总用时（`omni_agent_demo` 计时） | 127.4 s | **124.4 s**（含 ~15 s 拉起会话/加载记忆） |
| 终态 | `done=True binned=True held=[] L1 (-6.611, 3.484)` | `done=True binned=True held=[] L1 (-6.664, 3.547) yaw=-179.8°`，toast「厨余垃圾已投入 绿色厨余桶 · 任务完成 ✓」 |
| 模型调用 / 动作 / 帧 | 40 / 58 发 58 执行 0 失败 / 369 | 35 / 52 发 51 执行 0 失败 / 327；0 无效输出、0 stale |
| 模型单步时延（最后一次） | 0.463 s | 0.489 s（prompt 1915 tok，completion 13 tok，streamed+早停） |
| honest 标志 | `honest=true, backend.kind=sim, supports_ground_truth=false, gt_verify=false` | 同左 |
| 关键步骤 | 夹取第 21 步 `hold K 580`；乘梯 L0→L1 第 37 步后 | 第 11–28 步 pick 17 步技能（第 21 步夹住 `Food waste bag / 06`）；第 36 步后自动切 L1；第 47 步到投放位 (-6.66, 4.12)；第 48–52 步 drop（`D 980 → W 1270 → key 6 → hold J 540 → wait`） |

> 说明：两次结果略有差异（52 vs 58 步、无 false_done）属于仿真+模型随机性；均通过。`--full` 冷启动未在本次复跑（耗时 6–7 分钟且探索有随机性，12-27 曾有一次 `--full` 失败：模型把电梯口误记在 L0 (4.24,-2.54)，失败证据未归档）。

**清理**：运行结束已停掉本次拉起的 7501/9022/8787 服务并只结束 `xiaozhou-tools\mini-code-omni\build\omni\` profile 的隔离 Chrome（用户的 7500 实例未触碰）。当前这些服务均为停止状态，复现时 `--check`/`ensure_services()` 会自动拉起。

---

## 7. 本次交接顺手做的事

1. **省电清理修复**（`omni_robot_7501.py` `kill_omni_chrome()`）：原来只匹配 `mini_code_omni\build\omni\`（下划线目录），在 `xiaozhou-tools` 克隆的 `mini-code-omni\build\omni\`（连字符）下匹配不到 → `--headless` 退出时报「关闭 omni Chrome 0 个进程」，隔离 Chrome（CDP:9333）会一直留着。现同时匹配两种目录名；离线单测（伪造进程表）确认下划线/连字符 profile 均被杀、用户 Chrome 不动。
2. 根 `README.md` 索引与 `mini-code-omni/README.md` 顶部加了最新状态指引（原 README 是 12-25 v6 快照描述，写着「TASK 02 未自主完成」，已过时）。
3. 新证据归档 `docs/evidence/honest_runs/demo_agent_fast_repro/`（未覆盖 `demo_agent_fast/` 与 `run26_floor_gate/`）。

---

## 8. 已知限制与坑（如实）

- **真机**：`robot_bridge.py` 的 ROS2 驱动是骨架，只在 mock 桥 / `--backend http --no-gt-verify` 下验证过（`evidence/real_robot_migration/v6_http_honest.json`）；未上真机。真机需提供相机、里程计/雷达、（可选）楼层号、`held`/`done` 遥测。
- **定位漂移**：honest 模式靠轮式里程 + 扫描匹配；run26 中 L1 仍有 ~0.6 m 级漂移（不影响投放）；L1 终态与投放位误差 0.04 m。run25 曾因长直线撞墙滑动累积 6.6 m 漂移，R9.13–R9.15 已把它压到可接受范围，但非零。
- **探索随机性**：`--full` 冷启动探索不保证每次成功（见 §6 说明）；默认一键演示载入 run26 记忆是「任务阶段复现」，不是「冷启动复现」。
- **任务解析**是规则式中文关键词（覆盖去某处/找物体/夹取/乘梯/投放任务族），更开放的任务需换 LLM 解析。
- **视觉语义仍弱于动作**：模型对物体的 `note` 依赖检测器门控（±40° FOV、5 m），被拒的 `note` 进 `pending_notes` 待确认；地标位置有 0.4–0.6 m 误差。
- **gpu8 依赖（2026-12-28 起已释放）**：原依赖 `ssh gpu8` 免密 + `115.231.162.180:9012/9007`；12-28 03:40–03:43 CST 已清掉我们的容器/镜像/部署目录并停服务，gpu8 不再可用。当前无模型端点时只有离线自测（`task_agent.py`、`spatial_memory.py`）和 mock 桥可跑；要复跑 `--model-arm` / 一键演示需把 `omni_agent_demo.py`/`qwen-27b-sidecar` 指向新端点。公开仓库里含该地址（沿用之前做法）。
- **R13 控臂诚实边界**：(1) `--model-arm` 提示中的「常见构型参考」显著约束解空间，run3 基本沿用该构型，准确表述是「模型看每步反馈执行/微调参考构型」；(2) 模型控臂主要靠简报数字（尖端/关节/夹爪/手持/「上一步后」增量）闭环，画中画/`?view=arm` 首要是人能看见/接管/取证；(3) 每步 1 动作使 `--model-arm` 比标定照抄基线多 3 步 / +21.8 s（55 步 125.5 s vs 52 步 103.7 s）；(4) run2 第 66–120 步电梯口循环是既有换层提示问题（run13–25 同位置常失败），未修；(5) `omni_agent_demo.py` 子进程 UTF-8 解码有 cosmetic 报错（退出码 1，证据已写出），未修。
- **仓库缺 `build/`**（`.gitignore` 忽略 `*.exe`、`build/`）：新克隆必须自备 `mini-code-omni/build/omni/mini_code_omni.exe`（omni 分支 `build.bat` 编译，或从 `D:\project_ai\mini_code_omni\build\omni\` 拷贝），否则 `start_client_7501.bat` 起不来。
- **本机旧 worktree 不是最新代码**：`D:\project_ai\mini_code_omni`（omni 分支 `850e00f` + 12-25 v6 本地改动）和 `D:\project_ai\mini_code`（main `3a2bb45`，带更新版上游 `window_watch.py`/tests）都**没有** R8–R12 代码；R8–R18c 的代码只在 `xiaozhou-tools` 仓库 `mini-code-omni/` 快照里（仓库快照比本地 omni worktree 多了 `computer-use/robot_live.py` 与更新的 `session_live.py`）。上游 main 的 `a0f6943`（background 输入默认 + `window_watch.py` + 插件 tests）也**没有**合进这份 omni 快照——如需要可另行合并。
- **端口 7500** 是用户自己的 main 分支 MiniCode 实例，任何清理脚本都不要碰；只处理 7501 与 `build/omni/` profile 的 Chrome。
- 小瑕疵：`omni_demo_7501.py` 顶部 `SIM_ROOT = MINI_ROOT.parent / "robot_home_sim"`（下划线）在仓库布局下不存在，但该常量目前未被引用（bat 用 `%HERE%..\..\..\robot-home-sim`），不影响运行。
- 文档分散：`omni-3d-sim-task02-v6-autonomy.md` 只到 R7（12-26）；R8–R12 的状态/变更在 `REQUIREMENTS.md`，任务 agent 细节在 `omni-task-agent.md`。

---

## 9. 建议的下一步

1. **合并上游**：把 `origin/main` 的 `a0f6943`（computer-use 默认 background 输入 + `window_watch.py` + 插件测试）合进 omni 快照，避免两套 computer-use 分叉越来越大。
2. **把 R8–R12 整理进正式交付文档**（可基于 `REQUIREMENTS.md` §2–§4 与 `omni-task-agent.md` §5.3 补一份 honest 自主模式文档），并同步 `mini-code-omni/README.md`。
3. **提高 `--full` 冷启动稳定性**（探索阶段电梯口/地标误记问题；可考虑多次采样或更稳的电梯口验证），让不带归档记忆的一键演示也可靠。
4. **真机实测**：按 `omni-real-robot-migration.md` 接 ROS2 桥，先离线 `--backend http`（mock）→ 实机低速试跑；补齐手眼标定与安全限制（急停/限速/看门狗）。
5. 若要继续做时延/交互：参考 `qwendive-vs-ours.md`（我们单步模型 0.47 s 已同级；端到端慢在物理动作 ~1.7–2.0 s/步占 70%）与 `omni-visual-loop-exploration.md` 的 P0/P1 建议。

---

## 10. 一键复现速查（TL;DR）

```powershell
cd <clone>\mini-code-omni
python -X utf8 docs\deploy\omni_agent_demo.py --check          # 只检查/拉起 8787/9022/7501/gpu8 sidecar
python -X utf8 docs\deploy\omni_agent_demo.py --headless --out docs\evidence\honest_runs\<新目录>\evidence_full.json   # 无头复跑（省电）
python -X utf8 docs\deploy\omni_agent_demo.py                  # 可见窗口演示（左 8787 FPV + 右 7501 Omni 页），或直接双击 start_agent_demo.bat
python -X utf8 docs\deploy\omni_agent_demo.py --full           # 冷启动探索+任务（约 6–7 分钟，有随机性）
python -X utf8 docs\deploy\omni_agent_demo.py --route          # 旧 v5 逐字路线演示（约 1.5 分钟）
python -X utf8 docs\deploy\omni_agent_demo.py --headless --model-arm --out docs\evidence\honest_runs\<新目录>\evidence_full.json   # v6.4：模型闭环控臂（需模型端点）
```

> ⚠️ 以上演示均需模型端点；gpu8 已于 12-28 清理释放，复跑前先换端点。
