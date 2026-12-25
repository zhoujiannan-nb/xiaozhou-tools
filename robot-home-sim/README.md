# robot-home-sim · HABITAT / 04 单文件 3D 家居仿真

**LENEO L–01 单臂移动操作机**（LeNeo 官方单臂 SO-101 配置派生）在一套 115 m² 四室两厅两卫东边套公寓里的 three.js 实时仿真，含 4F 公寓 → 私家电梯 → 1F 街角垃圾分类点完整场景，可驾驶、摆臂、夹取、坐电梯、投放垃圾。

## 快速开始

直接双击 **`robot_home_sim.html`** 即可离线运行（单文件，零外链，≈2.6 MB；three.js / 贴图 / 机器人网格全部内联）。
也可以放进任意静态服务器：`node server.mjs` 或 `npx serve`，打开 `http://127.0.0.1:8787/`。

- 文件：`robot_home_sim.html`（= 原工程 `dist/robot_home_sim.html`，sha256 `36EF38C3AE35D6EB92C1C9EF19D22F73794FDB40D4F2D393067D39465C3FFEB6`）
- URL 参数：`?view=overview|fpv|bins`（默认 `fpv` 第一视角）、`?level=street` 等
- 第三方声明见 [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md)

## 玩法与键位（v5/v6）

| 键 | 作用 |
|---|---|
| `W` / `S` | 前进 / 后退（0.45 m/s） |
| `A` / `D` | 左转 / 右转（1.65 rad/s） |
| `Q` / `E` | 升降升 / 降（0.25 m/s） |
| `1`–`6` | 选左臂关节（shoulder_pan / shoulder_lift / elbow_flex / wrist_flex / wrist_roll / gripper） |
| `J` / `K` | 当前关节 张开/顺时针 / 闭合/逆时针（1.8 rad/s） |
| `H` | 机械臂回 HOME；`Space` 刹停底盘与升降 |
| `Z` / `X` | FPV 云台 pan 左 / 右（±75°） |
| `T` / `G` | FPV 云台 tilt 上 / 下（相对机位 −25°…+55°） |
| `R` / `F` | 升降步进 ±0.01 m |
| `V` / `C` | 切换机位 / 视角 |

- **TASK 01**：橙子 → 餐桌（自动演示，约 31 s）。
- **TASK 02**：4F 厨余垃圾袋 → 搬运 → 乘电梯下 1F → 投入街边绿色厨余桶（手动 / 模型驱动；完整路线与实测见 [`../mini-code-omni/docs/omni-3d-sim-task02.md`](../mini-code-omni/docs/omni-3d-sim-task02.md)）。
- **v6 脚本接口**（`window.__SIM__`）：`state()` 遥测、`resetWorld()`、`scan(opts)` 2D 测距射线（XZ 平面 AABB，返回 `angles[] / ranges[]`）、`setFpvCam(panDeg, tiltDeg)`、`fpvRig()`（含 `panDeg / tiltDeg / worldYawDeg / worldPitchDeg`）等；详见 [`docs/robot_home_sim_README.md`](docs/robot_home_sim_README.md) 的 v6 小节。

## 资料索引（docs/）

| 文件 | 内容 |
|---|---|
| [`docs/robot_home_sim_README.md`](docs/robot_home_sim_README.md) | 原工程 README 全文：v1–v6 版本记录、场景/机器人/校准细节、键位表、`__SIM__` API 表 |
| [`docs/layout_115.md`](docs/layout_115.md) | 115 m² 东边套户型/房间/家具与坐标布局 |
| [`docs/color_calibration.md`](docs/color_calibration.md) | 现实墙色参考取色与画面色彩校准 |
| [`docs/leneo_parity.md`](docs/leneo_parity.md) | 与上游 LeNeo 官方仿真资产的逐项对照 |
| [`docs/lighting_pbr_report.md`](docs/lighting_pbr_report.md) | 光照 / PBR / 烘焙报告 |

omni 侧的文档、部署脚本与实测证据（截图 / JSON / ASCII 地图 / 日志）在 [`../mini-code-omni/docs/`](../mini-code-omni/docs/)：
- [`omni-3d-sim-task02.md`](../mini-code-omni/docs/omni-3d-sim-task02.md) — v5：omni 全链路驱动 TASK 02 丢垃圾（154–162 s 完成，`done=true, binned=true`）
- [`omni-3d-sim-task02-v6-autonomy.md`](../mini-code-omni/docs/omni-3d-sim-task02-v6-autonomy.md) — v6：模型自主探索建图 + 空间记忆 + 任务期自主模式（实测结果与限制）
- [`omni-demo.md`](../mini-code-omni/docs/omni-demo.md) — omni 实时视觉控制台使用说明
- [`deploy/`](../mini-code-omni/docs/deploy/) — 演示 / 部署脚本；[`evidence/`](../mini-code-omni/docs/evidence/) — 实测证据

## 来源

从 `D:\project_ai\robot_home_sim` 工程导出：单文件 HTML + 说明文档（场景源码 `src/`、构建脚本、`reference/` 原始参考素材留在原工程）。
