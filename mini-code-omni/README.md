# mini-code-omni · mini_code `omni` 分支源码快照

> **2026-12-27 更新（R9.18c）**：本项目已升级——honest 去真值化 + 分层空间记忆 + 任务分解 agent；一键演示（`docs/deploy/start_agent_demo.bat` / `omni_agent_demo.py`）载入 run26 记忆后约 2 分钟完成 TASK 02（`done=True binned=True`，复现 52 步 / 103.0 s、归档 58 步 / 114.7 s）。
> **下面正文是 2026-12-25 的 v6 快照描述**（其中「TASK 02 未自主完成」「vLLM:9010 / 27B」等已过时）。最新架构、端口、需求验收状态、证据索引、复现与限制请看仓库根目录 [`../HANDOVER.md`](../HANDOVER.md)、[`../REQUIREMENTS.md`](../REQUIREMENTS.md)、[`docs/omni-task-agent.md`](docs/omni-task-agent.md)。

`mini_code_omni` 仓库 **`omni` 分支**（commit `850e00f`，外加当前工作区未提交的 v5/v6 改动：omni 插件、演示驱动与文档）的源码副本，2026-12-25 导出。
原仓库：<https://github.com/zhoujiannan-nb/mini_code/tree/omni>（完整提交历史见那里）。

- **不含** `vendor/`（Go 依赖，约 146 MB；`go mod vendor` 可恢复）与 `build/`（构建产物 + 隔离浏览器 profile）。
- 原仓库的编译说明保留为 [`BUILD.md`](BUILD.md)（Windows `build.bat` / macOS `build_darwin.sh`）。

## 目录导览

| 路径 | 内容 |
|---|---|
| `omni_live.ps1` | omni 实时视觉控制台一键启动脚本（7501 客户端 + 9022 engine + sidecar） |
| `examples/plugins/computer-use/` | computer-use engine（9022）：`engine.py` / `live.py` / `browser_live.py` / `session_live.py` / `input_background.py` / `adapter.py` / `plugin.json` |
| `examples/vision10fps/` | 10 fps 视频推流 + sidecar（gpu8 部署，`session.py` 含机器人自主模式） |
| `web/omni*.go`、`tools/omni*.go`、`session/omni_*.go` | 7501 客户端 `/omni` 页面与 `/api/omni/*` 接口、omni 工具（截屏 / 点击 / 打字 / 图像年龄跟踪等） |
| `docs/` | **文档与资料**（见下） |
| 其余（`agent/` `session/` `desktop/` `web/ui/` …） | mini_code 主体源码（快照完整保留，不含 vendor/build） |

### docs/ 资料

| 文件 | 内容 |
|---|---|
| [`docs/omni-3d-sim-task02-v6-autonomy.md`](docs/omni-3d-sim-task02-v6-autonomy.md) | **v6 交付文档**：方向 2「真·视觉自主」+ 空间记忆（云台/测距接口、空间记忆模块、sidecar 自主模式、监督器两阶段、run1–3 实测、限制与复现） |
| [`docs/omni-3d-sim-task02.md`](docs/omni-3d-sim-task02.md) | **v5 交付文档**：omni 全链路驱动 TASK 02 丢垃圾（拓扑与端口、gpu8 部署、路线、性能优化、154–162 s 实测证据、复现） |
| [`docs/omni-demo.md`](docs/omni-demo.md) | omni 实时视觉控制台使用说明（/omni 页面、/api/omni/*、动作语言与延迟） |
| [`docs/deploy/`](docs/deploy/) | 本机演示 / 部署脚本：`omni_demo_7501.py`（v5 丢垃圾演示）、`omni_robot_7501.py`（v6 自主两阶段 + 监督器）、`spatial_memory.py`（占据栅格 + 语义地标 + 拓扑图 + 简报）、`start_*.bat`、`gpu8/`（sidecar 部署 / 模型启动 / 单测） |
| [`docs/evidence/`](docs/evidence/) | 实测证据：v5 丢垃圾演示截图与 JSON（含 `evidence_v5_task02_demo_rerun.*`，154.0 s 成功）、v6 自主 run1–3 归档（`v6_autonomy_runs/`）、v6 演示截图/地图/简报、空间记忆 JSON |
| [`docs/plugins.md`](docs/plugins.md)、[`docs/dsh-standard-migration.md`](docs/dsh-standard-migration.md) | 原仓库其它文档（插件机制等） |

## 两套机器人任务驱动（docs/deploy/）

**① v5 · 丢垃圾演示（TASK 02 稳定通关）** — `omni_demo_7501.py`

```powershell
# 需先起 8787 仿真页（robot-home-sim/robot_home_sim.html 用静态服务器即可）、9022 engine、7501 客户端；见 start_*.bat
python -X utf8 docs\deploy\omni_demo_7501.py            # 可见窗口演示（仿真 + 7501 观看窗口），约 2.7 min
python -X utf8 docs\deploy\omni_demo_7501.py --headless # 无头回归
```

链路：7501 → 9022 engine → 隔离 Chrome CDP:9333 → gpu8 sidecar:9012 → vLLM:9010（Qwen3.8-27B）。模型按逐字模板输出 base36 简写动作（如 `W9K`）并带闭环航向校正 / 走廊分段，实际完成「抓起 4F 厨余袋 → 电梯到 1F → 投入绿色厨余桶」`done=true, binned=true`。

**② v6 · 真·视觉自主模式 + 空间记忆** — `omni_robot_7501.py`

```powershell
python -X utf8 docs\deploy\omni_robot_7501.py                # 可见窗口
python -X utf8 docs\deploy\omni_robot_7501.py --headless     # 无头回归
```

两个阶段：探索建图 → 任务期自主决策；模型看第一视角画面 + `spatial_memory.py` 生成的简报自己输出 `hold/key/note/wait/done`。实测：能自主驾驶建图（explored 60.9–66.6 m²）并跟随简报指令，但 3 轮均未自发 `note` 地标、TASK 02 未自主完成（详见 v6 文档 §7–§8）。

## 实测要点

| 项 | 结果 |
|---|---|
| v5 TASK 02 可见窗口演示 | **154.0 s / 36 动作全 OK / done=true, binned=true**，模型单步 1.66 s（[`evidence_v5_task02_demo_rerun.json`](docs/evidence/evidence_v5_task02_demo_rerun.json) / [`.jpg`](docs/evidence/evidence_v5_task02_demo_rerun.jpg)） |
| v6 自主 run1 / run2 / run3 | 探索+任务各约 761–765 s；4F 建图 free 42.6–46.2 m²；地标 0；TASK 02 未完成（[`v6_autonomy_runs/`](docs/evidence/v6_autonomy_runs/)） |
| 确定性回归 | `robot-home-sim` 单 HTML `tools/test_v5.py` 29/29 PASS（原工程）；v6 空间记忆 / 路线 / 监督器离线自测见 v6 文档 §6 |
