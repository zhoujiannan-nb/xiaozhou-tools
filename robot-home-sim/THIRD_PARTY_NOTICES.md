# Third-party notices / 第三方声明

HABITAT / 04B 的**自有部分**——本项目的源代码、4F 公寓与 1F 街角场景几何、家具、可拾取物、程序化贴图、UI 与文案——为本项目原创（Copyright © 2026 HABITAT / 04 contributors，MIT；全文见根 [`LICENSE`](LICENSE)，`package.json` 的 `license` 字段为 `MIT`；该 `LICENSE` 文末 scope note 说明 MIT 仅覆盖自有部分、不含下列第三方材料）。

**不属于原创的部分**有三类，均在下面逐项声明：

1. **LENEO L–01 机器人的几何与关节数据（v3 为单臂派生）**：由 **LeNeo** 项目的官方仿真网格与 URDF/config 简化派生（Apache-2.0）。上游资产是**双臂 SO-101** 配置；v3 在载入时裁掉右 SO-101 链得到「只装左臂」的单臂形态（§1.2）。派生文件随本仓库分发，**不是**本项目自绘的「灵感重建」。
2. **现实墙色参考照片（v3，仅证据留档）**：11 张现实室内照片，版权归各摄影师所有，按 **Pexels License** 使用；只用于量测墙面颜色与整体色彩目标，不参与运行时渲染（§7）。
3. **three.js**：运行时唯一的第三方代码，以未修改的本地副本放在 `vendor/three/`（MIT）。

页面运行时只加载 `index.html`、`styles.css`、`src/*.js`、`assets/leneo/*`、`vendor/three/*`。`reference/`（含 `reference/wall_colors/` 的参考照片）、`tools/`、`docs/`、`screenshots/` 不参与运行。

---

## 1. LeNeo — Mobile Lifting Robot（Apache-2.0）

- 项目：<https://github.com/llros007/leneo>
- 快照：`main` 分支 @ `f43deb8`（2026-12-19）
- 版权：Copyright 2026 llros007 and LeNeo contributors
- 许可：Apache License, Version 2.0 — 全文见 [`reference/leneo/LICENSE`](reference/leneo/LICENSE)；上游 NOTICE 原文见 [`reference/leneo/NOTICE`](reference/leneo/NOTICE)（下文照录）
- 证据 / 来源记录：[`reference/leneo/UPSTREAM.md`](reference/leneo/UPSTREAM.md)、[`reference/leneo/upstream/`](reference/leneo/upstream/)；逐项功能对照见 [`docs/leneo_parity.md`](docs/leneo_parity.md)

### 1.1 上游 NOTICE（原文照录）

```
LeNeo — Mobile Lifting Robot
Copyright 2026 llros007 and LeNeo contributors
Project: https://github.com/llros007/leneo

This project includes original LeNeo code and robot simulation design resources.
Original LeNeo contributions are made available under the Apache License, Version 2.0.

Third-party components and assets retain their respective copyright notices,
attributions, and licenses. See simulation/ASSETS.md and the notices and license
files distributed with the relevant resources.

This NOTICE provides attribution information and does not modify the LICENSE
or grant additional rights to third-party materials.
```

### 1.2 使用了什么（衍生作品与修改声明 — Apache-2.0 §4）

以下文件是上游 LeNeo 的仿真资产 / 数据的**修改派生**，按 Apache-2.0 随本仓库分发：

| 本仓库文件 | 大小 | 内容 / 上游来源 |
|---|---|---|
| [`assets/leneo/robot_meshes.bin`](assets/leneo/robot_meshes.bin) | 1,131,822 B | 46 个简化网格资产（上游 dual-arm 原样；v3 运行时 46 个全部仍被引用，共 51 个 visual 实例）的量化数据（小端：位置 u16、法线 i8、索引 u16） |
| [`assets/leneo/robot_meshes.json`](assets/leneo/robot_meshes.json) | 10,161 B | 46 个唯一 mesh 资产的材质键、顶点 / 三角数、bbox、偏移与来源；合计 71,288 三角 / 78,231 顶点（源 668,032 三角）；上游共 69 个 link-visual 实例（v3 运行时 51 个） |
| [`assets/leneo/robot_model.json`](assets/leneo/robot_model.json) | 15,952 B | 由 `urdf/leneo.urdf` 与 `config/*.json` 提取的关节链：38 links / 37 joints / 双臂各 6 关节 / HOME、限位、FPV rig；**文件本身是上游双臂原样**（不含 mass / inertial 字段；本仓库只做运动学 / 视觉复现），v3 运行时在内存里裁为 26 links / 25 joints / 单臂 6 关节 |
| [`src/leneo_demo.js`](src/leneo_demo.js) | — | 用上游 FK/IK 离线解算并固化的 TASK 01 关节路点（位置、lift 档位、夹爪角、残差表） |

**v3 单臂运行时裁剪（Apache-2.0 §4(b) 修改声明）**：`assets/leneo/*` 三个文件均为**上游 dual-arm 原样**，v3 没有改写它们；[`src/robots.js`](src/robots.js) 在载入后调用 `pruneToSingleArm(model)` 删掉整条右 SO-101 链：

- **删除 12 joints**：右臂 9 个 —— `right_arm_mount_fixed`、`right_shoulder_pan`、`right_shoulder_lift`、`right_elbow_flex`、`right_wrist_flex`、`right_wrist_roll`、`right_gripper`、`right_gripper_frame_joint`、`right_tool_fixed`；右腕相机 3 个 —— `right_wrist_camera_mount_fixed`、`right_wrist_camera_fixed`、`right_wrist_camera_optical_fixed`。
- **删除 12 links**：`right_base_link`、`right_shoulder_link`、`right_upper_arm_link`、`right_lower_arm_link`、`right_wrist_link`、`right_gripper_link`、`right_gripper_frame_link`、`right_moving_jaw_so101_v1_link`、`right_tool0`、`right_wrist_camera_mount_link`、`right_wrist_camera_link`、`right_wrist_camera_optical_frame`；对应 **18 个 link-visual 实例**（原 69 → 51）。
- **保留底盘右轮与右万向轮**（属底盘，不是臂）：`right_wheel_joint`、`right_caster_swivel_joint`、`right_caster_wheel_joint`、`right_drive_wheel_link`、`right_caster_*`（含 6 个轮 / 脚轮 mesh 实例）；保留横梁 `shoulder_beam_link` 与左臂安装位，右侧横梁上只剩安装位、没有右臂本体。左腕相机结构保留，右腕相机结构随右臂链删除；两者均不输出画面。
- **结果（实测）**：`model.links` **26**、`model.joints` **25**、`model.arms = ['left']`、`armJoints` 6、**51 个 visual mesh 实例**；46 个唯一官方 mesh 资产**一个没少**（被删的 18 个实例中，14 个实例引用的 mesh key 与左臂 / 底盘复用，prune 后 46 个 unique key 全部仍被引用）。26 个 link 中 20 个有视觉件、6 个为空：`left_gripper_frame_link`、`left_tool0`、`camera_link`、`camera_optical_frame`、`left_wrist_camera_link`、`left_wrist_camera_optical_frame`。对 `robot.root` 遍历名称含 `:` 的 `isMesh` 得 51。
- **模型元数据**：`meta.robot='LENEO L-01'`、`meta.config='single SO-101 (left arm only)'`、`meta.derivation='LeNeo dual-arm URDF with the right SO-101 chain pruned at load (12 joints / 12 links / 18 meshes removed)'`、`meta.license='Apache-2.0'`、`meta.source='https://github.com/llros007/leneo'`（其中 `18 meshes removed` 指 18 个 visual 实例，不是 18 个唯一资产）。

**来源**：上游 `meshes/cad/*.stl`（31 个）+ `meshes/so101/*.stl`（14 个）+ 本项目新增的 1 个程序化前轮橡胶胎（`proc:drive_tyre`，回转体 r=0.0425 m / w=0.0334 m）＝ 46 个 mesh。上游 `simulation/assets/leneo_description/{urdf/leneo.urdf, config/*.json}` 被读取以生成关节链与常量。上游源 STL / OBJ **没有**复制进本仓库；`reference/leneo/upstream/` 仅归档文本证据（URDF、7 个 config、上游 README 与许可文本）。v3 运行时仍是这 46 个唯一 mesh 资产、51 个实例（见上），不新增也不删除唯一资产。

**主要修改**（相对上游源文件）：

1. 几何简化：1.50 mm 顶点聚类 + 42° 平滑法线重算；位置量化为 u16、法线 i8、索引 u16。
2. 按 12 个材质桶合并 / 去重（`arm / servo / steel / alu / satin / rubber / dark / milky / pp / white / lens / pcb`），丢弃上游材质贴图、collision 网格与非机器人资产。
3. 前驱轮橡胶胎由上游 OBJ 改为程序化回转体（左右前轮共用）；上游 `tower_link__steel.obj` 缺失，该小件跳过未建。
4. 机器人装配、升降与驱动运动学、显式辅助夹持、TASK 01 自动演示路点为本项目重写（v2 的装配是双臂；v3 在载入时裁为单臂，见下）；夹持不移植上游 MuJoCo / Isaac 的物理夹持。
5. **v3 单臂裁剪**：`pruneToSingleArm()` 删除右 SO-101 链 12 joints / 12 links / 18 个 visual 实例并令 `arms = ['left']`，保留底盘右轮 / 右万向轮、横梁与左臂安装位；详情、清单与实测计数见本节上方「v3 单臂运行时裁剪」。这是对上游双 SO-101 资产的运行时修改派生（Apache-2.0 §4(b)），上游资产文件本身保持原样。

**重建**：`python tools\build_leneo_meshes.py --src <上游完整 checkout> --out assets\leneo`（默认 `--src ..\_tmp_leneo`、`--out assets\leneo`；`--cell-mm 1.5 --angle 42`）。脚本需要上游 `meshes/{cad,so101}/*.stl` 与 `simulation/assets/leneo_description/{urdf,config}`。

### 1.3 没有使用什么

- 没有复制、导入或运行 LeNeo 的控制器 / 仿真代码（`control.py`、`window.py`、MuJoCo / Isaac 场景、任务脚本等）；没有移植 DemoCamera、腕相机数据流、`--command-file`、`--quality full` 等。上游 README 说明硬件**支持单臂和双臂两种配置**；本仓库的 v3 单臂是出于用户「只买单臂」的需求，在本地把已入库的 dual-arm 资产于运行时裁出左臂形态（§1.2），不是照搬上游某个单臂场景或单臂控制代码；上游的硬件图、预览与演示截图仍是双臂。
- 没有使用上游的第三方场景 / 物体资产：`modern_kitchen.glb`、leisaac 的橙子、Blender 参考场景、柏林客厅扫描等（上游 `ASSETS.md` / `LICENSES.md` 说明这些资产有各自来源与许可，其中部分未记录）。本仓库的 4F 公寓、1F 街景、四色桶、家具、6 件可拾取物、贴图与 UI 均为本项目原创程序化生成。
- 上游 `reference/leneo/` 中的 4 张硬件 / 仿真图片只作参考与证据留档，不被页面加载。`LENEO L–01`、`PICK ZONE`、`SERVE RING` 等名称 / 贴花为本项目对上游设计的参考与致敬，不代表上游出品。

### 1.4 上游对 CAD 的说明与本项目的处理

上游 `simulation/assets/leneo_description/LICENSES.md` 写有：「LeNeo CAD 几何来自用户提供的本地项目，原所有权及许可不在本次工作中变更；本包不替用户授予其 CAD 的对外再分发许可。」同仓库的 `LICENSE` / `NOTICE` 声明 LeNeo 的原创贡献以 Apache-2.0 提供。本仓库据此对**派生仿真网格**署名、保留 `LICENSE` / `NOTICE` 并在此写明修改；本仓库不包含上游 CAD 原件（STEP / 制造文件），也不对上游 CAD 原件主张任何额外许可。上游的 `meshes/cad` 是仿真用简化网格（上游 `ASSETS.md` 说明其不含完整制造 CAD，硬件 STEP 为占位文件）。若上游权利人对再分发另有说明，应以其原始声明为准。

本项目是独立作品，与 LeNeo 项目及其贡献者**无隶属关系，未获其赞助或背书**；"LeNeo" 等名称仅用于署名、来源说明与兼容性描述。

---

## 2. SO-101 / SO-ARM100（Apache-2.0）

- 原作：**TheRobotStudio / SO-ARM100** — <https://github.com/TheRobotStudio/SO-ARM100>（`Simulation/SO101` 子目录）
- 上游使用的版本：与 SO101 CAD 同批下载的版本（2026-09-24），不是网页当时最新版本；来源与修改见 [`reference/leneo/upstream/SO101_MATCHING_README.md`](reference/leneo/upstream/SO101_MATCHING_README.md) 与 [`upstream/LICENSES.md`](reference/leneo/upstream/LICENSES.md)
- 许可：Apache License 2.0 — 全文随附于 [`reference/leneo/upstream/SO101_LICENSE.txt`](reference/leneo/upstream/SO101_LICENSE.txt)（11,558 B）
- 与本仓库的关系：上游 14 个 `meshes/so101/*.stl`（SO-101 的臂段、夹爪、STS3215 舵机、`wrist_roll_follower_so101_camera_mount` 等）已由 LeNeo 加左右前缀、修改显示色 / 起始 effort-velocity / 阻尼等，再经本项目 1.5 mm 聚类 + 42° 法线 + 量化简化，包含在 `assets/leneo/robot_meshes.*` 中；各 mesh 的 `src` 字段保留 `so101/<name>.stl` 来源标记。上游修改说明见 `upstream/LICENSES.md` 第 1、8 行；本项目修改见 §1.2。v3 只裁掉右臂链的运行时实例（§1.2），46 个唯一官方 mesh 资产仍全部被引用，左右 SO-101 共用的网格资产未删除。
- SO101 的原始 URDF / STL / 惯量来自 SO-ARM100；其许可全文随附如上。LeNeo 对其自有 CAD 的来源说明见 §1.4。

---

## 3. 腕部相机支架与安装参数 — MuJoCo Menagerie `robotstudio_so101`

- 来源：**MuJoCo Menagerie** 的 `robotstudio_so101` 模型（模型源自 **The Robot Studio**；Menagerie 的 SO101 描述由 **I2RT Robotics** 整理），采用 **Apache-2.0**。上游经 `mujoco_playground` 依赖定位，本地缓存版本 `370c43965323`。
- 上游记录：[`reference/leneo/upstream/LICENSES.md`](reference/leneo/upstream/LICENSES.md) §「SO101 腕部相机」。
- 许可文件说明：上游仓库的 Menagerie 许可证保存在其 `sources/SO101_MENAGERIE_LICENSE.txt`，**未随本次证据归档复制进本仓库**；如再分发 Menagerie 的原始文件，请向 MuJoCo Menagerie 获取其许可证原文。
- 本仓库的修改与用途：上游将腕相机复制到左右夹爪固定分支、转换为 URDF 相机体与光学坐标系，保留支架、PCB、镜头与简化碰撞体；相机的位置 / 朝向 / 61° 视场沿用参考模型（参考值，非实机标定），图像尺寸由 320×240 调到 640×480，支架总成 12 g 为估计。本仓库的 `so101/wrist_roll_follower_so101_camera_mount.stl` 即该支架网格，经 LeNeo 纳入 SO-101 网格包后由本项目简化；v2 左右腕相机结构都在，**v3 右腕相机随右臂链裁掉，只保留左腕相机结构**（左腕相机支架仍用该共享网格）；网页只保留腕相机**结构**，**不输出腕相机画面**，也未使用 Menagerie 的 MJCF / 代码本身。

---

## 4. three.js r188（0.188.0）

- 上游：<https://threejs.org> · <https://github.com/mrdoob/three.js>
- 未修改副本：`vendor/three/build/`（`three.module.js`、`three.core.js` 等）与 `vendor/three/addons/`（上游 `examples/jsm` 模块；本页面实际 import `OrbitControls`、`Sky`、`RoundedBoxGeometry`、`BufferGeometryUtils` 及其传递依赖）。
- 许可：MIT — 全文随附在 [`vendor/three/LICENSE`](vendor/three/LICENSE)，并照录于下。
- Copyright © 2010-2026 three.js authors

```
The MIT License

Copyright © 2010-2026 three.js authors

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in
all copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN
THE SOFTWARE.
```

---

## 5. 开发 / 构建工具（不随页面运行）

- **Python 3**、**NumPy** — 离线网格构建 `tools/build_leneo_meshes.py` 使用（NumPy 按 BSD-3-Clause 许可，由使用者自行安装；其源码与许可证未随本仓库分发）。
- **Playwright**（Python，Apache-2.0）与 **Google Chrome** — 仅用于 `tools/test_leneo.py` 回归、`tools/shoot.py` 出图；不随页面运行，也未随仓库附带。
- 其它工具与库的许可证由各工具自身分发。

---

## 6. 资产边界小结

| 类别 | 来源 | 运行时是否加载 |
|---|---|---|
| 页面代码、场景几何、家具、可拾取物、程序化 Canvas 贴图、UI 文案 | 本项目原创（MIT，根 [`LICENSE`](LICENSE)） | 是（`src/`、`styles.css`、`index.html`） |
| LENEO L–01 机器人派生网格与关节数据（v3 运行时裁为单臂：25 joints / 26 links / 51 个 visual 实例） | LeNeo / SO-101 / Menagerie 腕相机（Apache-2.0），见 §1–§3 | 是（`assets/leneo/robot_meshes.*`、`robot_model.json`；裁剪在 `src/robots.js`） |
| three.js r188 | three.js authors（MIT） | 是（`vendor/three/`） |
| 上游参考图、URDF / config、`LICENSE` / `NOTICE` 等证据 | LeNeo 等（见 §1–§3） | 否（`reference/` 仅留档） |
| 现实墙色参考照片（v3，11 张 Pexels 照片） | 各摄影师（Pexels License），见 §7 | 否（`reference/wall_colors/` 仅量测证据与留档） |
| Playwright / Chrome / NumPy | 各自作者 | 否（仅开发 / 测试 / 离线构建） |

**运行时没有外链**：无 CDN、无外部 3D 模型下载、无外部贴图 / HDRI / 字体 / 音频文件请求。`screenshots/` 与 `docs/` 是交付文档；`reference/` 是证据留档，均不由页面加载。

---

## 7. 现实墙色参考照片（v3，仅证据留档）

v3 为「把画面墙色校准到现实颜色」，另引入 **11 张现实室内照片** 作为墙面颜色、白平衡与整体明暗的量测目标与对照。它们**不是**本项目原创，版权归各摄影师所有；全部来自 [Pexels](https://www.pexels.com/)，按 [Pexels License](https://www.pexels.com/license/) 使用（可免费使用、可修改、无需署名；不得原样转售、不得暗示摄影师或 Pexels 对本项目的背书）。本项目仅把照片留档为证据、量测其中的墙面像素统计并在文档中引用；**不把照片或其局部贴入场景、不随页面加载、不再许可给第三方**。

文件位于 [`reference/wall_colors/`](reference/wall_colors/)（1600 px 长边 JPEG、无 EXIF，下载日期均为 **2026-12-24**）；逐张作者、来源页、尺寸、取样区域与颜色读数见 [`SOURCES.md`](reference/wall_colors/SOURCES.md) 与 [`metrics.json`](reference/wall_colors/metrics.json)。角色：`target` = 日光 / 中性暖白墙（校准目标，6 张）；`cool` = 冷灰 / 灰米色墙（反例 / 上下文，3 张）；`warm` = 暖光下的傍晚墙（黄昏氛围参照，2 张）。

| 文件（`reference/wall_colors/` 下） | 作者 | 来源页 | 角色 |
|---|---|---|---|
| `ref01_pexels-4915566_wooden-table-white-wall-living.jpg` | Maria Orlova | <https://www.pexels.com/photo/wooden-table-near-white-wall-4915566/> | target |
| `ref02_pexels-6920444_minimal-bedroom-wood-accents.jpg` | Max Vakhtbovych | <https://www.pexels.com/photo/6920444/> | cool |
| `ref03_pexels-8143670_bright-hallway-white-walls-wood-floor.jpg` | Max Vakhtbovych | <https://www.pexels.com/photo/8143670/> | target |
| `ref04_pexels-20237190_dining-room-pendant-lamps-wood.jpg` | Alex Tyson | <https://www.pexels.com/photo/lamps-over-wooden-table-and-chairs-in-house-20237190/> | cool |
| `ref05_pexels-19878541_bright-living-room-wood-floor.jpg` | Lisa Anna | <https://www.pexels.com/photo/bright-spacious-interior-with-small-windows-19878541/> | target |
| `ref06_pexels-8146318_minimal-room-wood-floor-large-window.jpg` | Max Vakhtbovych | <https://www.pexels.com/photo/8146318/> | cool |
| `ref07_pexels-8146331_empty-hallway-white-walls.jpg` | Max Vakhtbovych | <https://www.pexels.com/photo/an-empty-hallway-with-white-walls-8146331/> | target |
| `ref08_pexels-10827409_empty-modern-dining-room.jpg` | Curtis Adams | <https://www.pexels.com/photo/empty-modern-room-10827409/> | target |
| `ref09_pexels-8288962_bright-living-room-wood-floor.jpg` | Allyson Salness | <https://www.pexels.com/photo/8288962/> | warm |
| `ref10_pexels-31728399_minimal-bedroom-natural-light.jpg` | Dau Photograph | <https://www.pexels.com/photo/31728399/> | target |
| `ref11_pexels-34569488_cozy-modern-living-room.jpg` | Alef Morais | <https://www.pexels.com/photo/cozy-modern-living-room-with-elegant-decor-34569488/> | warm |

以上照片仅以文件形式留档在仓库中（下载时由 `tools/_color/fetch_refs.py` 转为 1600 px 长边 JPEG），不进入 `assets/`、`src/` 或任何页面请求路径。本项目不主张对照片的版权；Pexels License 不要求署名，此处记录作者与来源页作为来源说明。若未来要再分发照片本身，请自行核对 Pexels 当前许可条款。

---

*本文件随资产与实现更新；最后核对：2026-12-24，与根 `LICENSE`、`README.md`、`docs/leneo_parity.md`、`reference/leneo/UPSTREAM.md`、`assets/leneo/robot_meshes.json` 的声明显式一致。*
