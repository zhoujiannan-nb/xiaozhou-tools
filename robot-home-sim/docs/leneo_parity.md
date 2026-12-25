# LeNeo 单臂 SO-101 派生版对齐说明（v4：v3 单臂派生 + v4 真实住宅照片校准）

> **LENEO L–01 × [llros007/leneo](https://github.com/llros007/leneo)「SO-101」配置逐项核对（v3 单臂派生 + 现实墙色校准）**
> 日期：2026-12-24 · 上游快照：`main` @ `f43deb8`（2026-12-19，*Bundle the JH_FOC lift driver for LeNeo*）· 访问日期：2026-12-24 · 上游许可：Apache-2.0

**一句话结论**：v4（在 v3 基础上去掉左右镜像、按业主真实住宅照片重建客餐厅与光照，机器人部分与 v3 完全相同）保留 v2 的**官方 LeNeo 简化网格 + URDF 关节链**，把 LENEO L–01 改成**单臂 SO-101（只装左侧一只）**：上游 dual-arm 资产原样入库，`src/robots.js` 在载入时裁掉整条右 SO-101 链（右臂 9 + 右腕相机 3 = 12 joints / 12 links / 18 个 visual 实例；底盘右轮 / 右万向轮保留）→ **25 joints / 26 links / 51 个 visual mesh 实例**（46 个唯一官方 mesh 资产一个不少；20 links 有视觉件、6 links 为空）。一只左臂 6 关节（5 臂关节 + 夹爪）+ 0.60 m 行程 GX80 升降塔 + 前轮差速 / 后万向轮 + 前向 D435 安装位；键位沿用 LeNeo `control.py` / `window.py` 直控布局（WASD、Q/E、R/F、1–6、J/K、H、C、V、Esc；**`Tab` 不再切臂**，只弹单臂提示），FPV 仍在 URDF 前向相机位（home 0.7075 m、俯 45°、垂直视场 58°），TASK 01 自动演示仍由左臂完成。另按用户要求做**现实墙色校准**：11 张 Pexels 现实室内照片 → 墙面采样目标区间 → 全画面墙色 / 白平衡 / 曝光校准，详见 [`docs/color_calibration.md`](color_calibration.md)。**它不是 LeNeo 物理仿真的等价移植**，差异见 §8。

上游证据归档在 [`reference/leneo/`](../reference/leneo/)（含 `UPSTREAM.md`、URDF、config、许可文本）；运行时派生几何在 [`assets/leneo/`](../assets/leneo/)，由 [`tools/build_leneo_meshes.py`](../tools/build_leneo_meshes.py) 生成；现实墙色参考照片在 [`reference/wall_colors/`](../reference/wall_colors/)（`SOURCES.md` + `metrics.json` + 11 张 Pexels 照片），取景 / 量测 / 校准脚本在 `tools/_color/`。许可与修改声明见 [`THIRD_PARTY_NOTICES.md`](../THIRD_PARTY_NOTICES.md)。

---

## 1. 对齐对象：LeNeo 的 SO-101 配置（上游默认双臂 → v3 单臂左装）

### 1.1 上游是什么

- LeNeo 是「低成本、高强度的轮式移动升降机器人，**支持单臂和双臂配置**」（[README](https://github.com/llros007/leneo/blob/main/README.md) L5；L13 「单臂 / 双臂可选」）；价格表列单臂版 1000+ 元（不含主控）、**双臂版不到 2500 元**（L17–18）。
- 仿真部分：MuJoCo 3.17 与 Isaac Sim 6.2 共用同一套机器人 / 厨房 / 导航 / IK / 拾橙流程；`--demo-pick-orange` 演示「地面拾橙 → 直行靠近吧台 → 升高 → 放置」，**当前采用辅助夹持**（README L34–36，[`simulation/README.md`](https://github.com/llros007/leneo/blob/main/simulation/README.md) L26–43）；演示约 **59 s**（L39）。
- 许可：Apache-2.0（[LICENSE](https://github.com/llros007/leneo/blob/main/LICENSE)）；第三方来源见 [`simulation/ASSETS.md`](https://github.com/llros007/leneo/blob/main/simulation/ASSETS.md) 与 [`leneo_description/LICENSES.md`](https://github.com/llros007/leneo/blob/main/simulation/assets/leneo_description/LICENSES.md)，署名见 [NOTICE](https://github.com/llros007/leneo/blob/main/NOTICE)。

### 1.2 上游默认双臂，v3 为什么裁成单臂

上游硬件支持单臂 / 双臂两种配置（[README](https://github.com/llros007/leneo/blob/main/README.md) L5「支持单臂和双臂配置」、L13「单臂 / 双臂可选」）；本仓库归档的官方资产、URDF 与对外展示 / 演示，全部是**双臂版**：

| 证据 | 说明 |
|---|---|
| [`hardware/leneo.png`](../reference/leneo/hardware_leneo.png) | 硬件图：**两条**浅蓝 SO-101 通过安装座固定在 400 mm 横梁左右两侧，白色 PP 升降塔居中，D435 在前 |
| [`Robot_preview.png`](../reference/leneo/simulation_assets_blender_reference_Robot_preview.png) | Blender 预览同构：两条浅蓝 SO-101、白色塔罩、深灰 D435、两个前驱轮 + 两个后万向轮 |
| MuJoCo / Isaac 演示截图 | 画面里是双臂整机在吧台放橙子（[`docs_images_mujoco_demo_final.png`](../reference/leneo/docs_images_mujoco_demo_final.png)、[`docs_images_isaac_demo_final.png`](../reference/leneo/docs_images_isaac_demo_final.png)） |
| [`home_positions.json`](https://github.com/llros007/leneo/blob/main/simulation/assets/leneo_description/config/home_positions.json) | 同时给出 `left_*` 与 `right_*` 两组臂关节 home（两臂同值：`shoulder_pan ≈ 0`、`shoulder_lift −1.57079`、`elbow_flex 1.57079`、`wrist_flex ≈ 0`、`wrist_roll 0.04868`、`gripper 1.57080`；另有 `lift_joint 0` 与轮 / 万向节 0） |
| [`control.py`](https://github.com/llros007/leneo/blob/main/simulation/common/control.py) L11–12, L69–86 | `ARM_JOINTS` 六项、`{left,right}_{joint}` 目标字典、`Tab` 切换左右臂、1–6 选关节 |
| [`pick_orange.py`](https://github.com/llros007/leneo/blob/main/simulation/common/pick_orange.py) L42–45 | 自动演示明确操作 `right_gripper`（0.51683）与 `sim.grasp(True/False)` |
| [`simulation/README.md`](https://github.com/llros007/leneo/blob/main/simulation/README.md) L39 | 「放置时切**可见双臂**的吧台近景」 |
| [`simulation/README.md`](https://github.com/llros007/leneo/blob/main/simulation/README.md) L116–120 | 左右臂各带腕部相机；`wrist_cameras.json` 列 `left/right_gripper_link` 两个父链接与两套相机名 |

> **v3 的单臂是运行时派生，不是上游另有一套单臂 CAD**：用户的新要求是本沙盒「只装一只 SO-101」。我们保留上游 dual-arm 文件原样，在 `src/robots.js` 的 `pruneToSingleArm()` 里删掉**整条右 SO-101 链**（右臂 9 + 右腕相机 3 = 12 joints / 12 links / 18 个 visual 实例），保留横梁、左臂与底盘右轮 / 右万向轮 → **25 joints / 26 links / 51 个 visual 实例**（46 个唯一资产一个没少，详表见 §3.1 / §3.3）。选**左臂**是因为橙子在机器人左侧（v2/v3 西边套如此；v4 东边套把橙子集群整体放在机器人西侧 0.30 m 的 PICK ZONE，左臂仍够得到），TASK 01 自 v2 起就由左臂完成（上游 `pick_orange.py` 用右臂只是其厨房布局的选择）；两臂的结构、限位、速率完全相同，所以删右留左不改变任何臂的运动学参数。裁后没有右臂可动：`Tab` 只弹提示，`?arm=right` 等深链恒为左臂，`setSide('right')` / `setMode('rightArm')` / `setDevice('right')` 返回 `false`，`grasp('right')` → `false`、`release('right')` → `null`、`setArmPose('right')` → `null`。**上游的硬件图、预览与演示截图仍是双臂**，那些图只证明官方双 SO-101 的外观；单臂形态以本仓库截图 / 运行时为准。

### 1.3 v1 → v2 改版一览（v2 历史）

| 维度 | v1（旧单臂版，见 [`tools/archive/`](../tools/archive/README.md)） | v2（本版，双臂 SO-101 对齐） |
|---|---|---|
| 机器人形态 | 自绘「LENEO L–01」：盒状单臂 5-DOF + 右侧盲板；程序化白色底盘、大轮、细方塔 | 官方 LeNeo 网格简化派生：**SO-101 ×2**、白色 PP 塔罩、横梁 + 相机立柱、D435 外壳、前驱轮 + 后万向轮、腕相机结构件 |
| 几何来源 | 全部程序化自建，无任何外部模型 | 31 个 `meshes/cad` STL + 14 个 `meshes/so101` STL（1.5 mm 聚类简化）+ 1 个程序化前轮胎；46 个网格 / 69 个 visual 条目（§3） |
| 关节 | 单臂 5 关节（base yaw/shoulder/elbow/wrist pitch/roll）+ 夹爪；自定限位与 0.26/0.24/0.15 m 杆长 | URDF 原样：38 links / 37 joints；每臂 6 关节 `shoulder_pan / shoulder_lift / elbow_flex / wrist_flex / wrist_roll / gripper` + 1 个移动副 `lift_joint`；限位、origin、轴、home 来自 `leneo.urdf` |
| 臂展 | 约 0.65 m（旧文） | URDF home 下 tool0 在基座前约 0.251 m、离地 0.6195 m；指尖前伸约 0.35 m，可达前伸约 0.35–0.40 m（§2.2 前向说明） |
| 底盘 | 自建四轮视觉；碰撞半径 0.37；最高 1.05 m/s、倒车 0.55 m/s、Shift 1.55 m/s、转向 1.2 rad/s | 官方布局：**2 前驱轮 Ø85 + 2 后万向轮 Ø50**（不是 4WD，也非 skid-steer 四轮）；差速运动学 track 0.4414；线 0.15 m/s、角 0.55 rad/s（`control.py` 默认值） |
| 升降 | 自建 0–0.60 m 升降，T/G 1:1，任意模式可用 | `lift_joint` 真实限位 −0.23595…+0.36405 m（行程 0.60 m）；Q/R +0.05 m/s、E/F −0.05 m/s、R/F 点按 ±0.01 m；H 回 0；随 lifting 的横梁 / 臂基座 / 相机 / 腕相机均在 URDF 运动链内 |
| 操控 | 设备卡 + 模式切换：底盘 / 单臂两种模式；Tab 切模式；1–6 切机位；C 循环机位；T/G 升降；Space 辅助夹持；Shift 加速；Backspace 复位 | **照抄 LeNeo 键盘**：WASD / 方向键、Space、Q/E、R/F、Tab 选左右臂、1–6 选关节、J/K 转关节、H、C、V、Esc；全部直控、无模式；机位只点顶部按钮（§4） |
| 机位 04 | 「单臂」工作相机 | 「双臂」工位近景，标题 `DUAL ARM · SO-101 ×2` |
| FPV | 虚构机位：高 1.085 m、俯 −9°、FOV 64°、z 0.10 | URDF 前向 D435 光学位：home (0, 0.7075, 0.172) robot 局部、俯 −45°、垂直 FOV 58°（归档假设）、640×480；随 lift 平移（§6） |
| 自动演示 | 无；全部手动键控 | TASK 01 卡片有「▶ 自动演示」（左臂，约 30.9 s，`runTask(1)`）；TASK 02 是**手动任务**，其按钮（文字 `手动任务`）先 reset 再只弹提示（`startDemo(2)` 返回 `false`）；演示中任意操作键接管 / Esc 急停（§5） |
| 夹持 | `Space` 触发「辅助夹持」：自动 IK 伸向目标再夹取 | 手动直控 + **显式绑定**：夹爪闭合时物件在指间容差内即绑定、张开即释放；自动演示同样走显式 `attach`，不是摩擦抓取（§5.4） |
| 测试 / 资产 | `tools/test_interaction.py`（386 项）、全程序化资产 | `tools/test_leneo.py`、`tools/test_report.txt`、`assets/leneo/`；旧测试与旧报告归档到 `tools/archive/`（旧 386 项只属 v1） |

旧键、旧机位快捷键、旧 API 与旧文案（`SINGLE ARM`、`5-DOF`、`BLANKED`、`?mode=drive|left`、`?view=car` 等）已在 v2 从代码、UI 与文档移除。v2 的**双臂专属内容**（`Tab` 切臂、右臂 / 右腕相机、`SO-101 ×2`、`DUAL ARM`、`?arm=right` 预选右臂）也在 v3 移除或变为「恒左臂」的无效兼容（见下）。

### 1.4 v2 → v3 改版一览

| 维度 | v2（双臂，已归档到 `tools/archive/v2_dual_arm/`） | v3（当前） |
|---|---|---|
| 机器人形态 | 官方 LeNeo 双臂 SO-101 ×2；38 links / 37 joints / 69 个 link-visual 实例（46 个唯一 mesh） | 上游资产原样，运行时裁掉右 SO-101 链 → **单臂（左装）**；25 joints / 26 links / 51 个 visual mesh 实例（46 个唯一资产全部仍被引用）；右轮 / 右万向轮与横梁保留 |
| 臂 / 页签 | `Tab` 在 left ↔ right 间切换；可点「左臂 / 右臂」两枚页签；`?arm=right` 预选右臂 | **只有 1 只 SO-101（左装）**：唯一页签 `#arm-left`（文字「单臂 SO-101」），无 `#arm-right`；`Tab` 只弹 toast「单臂配置 · 只有 1 只 SO-101 机械臂（左装），无需切换」（约 1.7 s），不进按键表、不切臂、不打断演示；`?arm=` 等深链恒为左臂；`setSide / setMode / setDevice('right')` → `false` no-op |
| HOME | `H`：左右两臂 + lift 归 0、底盘停 | `H`：**左臂 6 关节** + lift 归 0、底盘停（toast「单臂回 HOME · 升降回 0 · 底盘停止」） |
| 04 机位 | 双臂工位（`DUAL ARM · SO-101 ×2`，fov 42、32 候选） | **04 单臂**（`SINGLE ARM · SO-101 ×1`；同一动态工位相机 / fov 42 / 32 候选，左 / 左前权重略高） |
| 腕相机 / FPV | 左右腕相机结构都在；FPV 用前向 D435 光学位 | 左腕相机结构保留、右腕相机随右臂链删除；FPV 光学位、俯仰 / FOV、随 lift 平移均不变 |
| TASK 01 / 02 | TASK 01 左臂自动演示；TASK 02 手动 | 同一左臂自动演示（轨道 / 相位机不变）；TASK 02 手动流程不变；`heldBy` 只有 `left` 键，`armR` 不再存在 |
| 画面色彩 | v1「look」调色（中性白平衡 + PBR + CPU 光烘焙） | 在 v2 基础上做**现实墙色校准**：11 张 Pexels 现实室内照 → 墙面 CIELAB / sRGB / R/B / 饱和度目标区间 → 调墙面 / 天花 albedo、地板 / 木纹贴图、practical 灯强与暖色、环境光与动态半球光、黄昏板降饱和；读数与参数见 [`color_calibration.md`](color_calibration.md) |
| 回归 / 证据 | 166 / 166（A 62 · B 43 · C 20 · D 28 · E 13；36.4 s；16 张证据图） | **194 / 194 PASS**（A 69 · B 46 · C 22 · D 28 · E 29；0 FAIL，0 SKIP；约 51–52 s；16 张证据图）— 当前 A–E 检查项 + F 报告，见 [`tools/test_report.txt`](../tools/test_report.txt)；六图重拍；v2 的测试 / 报告 / 16 图归档 |

---

## 2. 规格对照：上游值 → 沙盒落值（v3 单臂）

坐标系：上游 URDF 为 **X 前、Y 左、Z 上，原点在底盘中心的地面（驱动轮接地平面）**，单位 m / rad / kg。本沙盒 robot 局部为 **x 左、y 上、z 前**，`local(x, y, z) = URDF(Y, Z, X)`；地面 y = 0。下表的「沙盒」坐标已按此换算（如相机 `(0, 0.7075, 0.172)` 对应 URDF `(0.1720, 0, 0.7075)`）。

除特别注明外，下表「沙盒」列是 **v3 裁剪后的单臂运行时**（25 joints / 26 links / 51 个 visual 实例）；「上游依据」列是上游 dual-arm 原值。被裁的 12 joints / 12 links 与保留的 6 个轮 / 脚轮实例见 §3.1 / §3.3。

### 2.1 整机、底盘、升降塔、相机

| 部件 | 上游依据（URDF / config） | 沙盒落值 |
|---|---|---|
| 底盘铝框 | 2060×2（前后横梁）+ 2020×5 + 2020×2 中撑，z 0.058…0.098 | 官方 `cad/base_link__aluminum` 等简化网格；离地间隙与轮位按 URDF visual origin |
| PP 冷白 deck | 0.480（前后）× 0.400（宽）× 0.003 m，顶面 z = 0.1011 | `deck_link__pp`（alpha 0.94）；冷白 `[0.92, 0.945, 0.965]` 取自 `reference_appearance.json` |
| 驱动轮 ×2 | **Ø85 mm**：r = 0.0425、宽 0.0334、track 0.4414；轮心 URDF x = +0.227、y = ±0.2207、z = 0.0425 | 轮毂 / 联轴器 / 电机 = 官方 STL 简化；**橡胶胎 = 程序化回转体**（r 0.0425、宽 0.0334、44 段），两轮共用 |
| 万向脚轮 ×2 | **Ø50 mm**：r = 0.025、trail 0.008；swivel x = −0.23、y = ±0.17、z = 0.073；轮心 z = 0.025 | 官方 STL 简化（rubber + steel + swivel satin）；**从动，不驱动** |
| 驱动方式 | 前两轮差速 + 后两万向轮从动；`control.py` L52–53：`linear=0.15*(W−S)`、`angular=0.55*(A−D)`；`wheels()` L120–126 速度上限 6 rad/s | 差速运动学：线 ±0.15 m/s、角 ±0.55 rad/s，原地可转；无侧滑；轮子按里程滚转 |
| PP 升降塔罩 | 高 **0.800 m**（z 0.1012 → 0.9012）、宽 0.106、深 0.115；正面两条 10 mm 竖槽（`model_parameters.uncertainties.lift`） | `tower_link__pp` 等官方简化件；C 键把 PP 罩切到 inspection 透明（0.94 ↔ 0.24），便于看内部 GX80 / 丝杆 / 步进电机 |
| 升降 | `lift_joint` 移动副：axis `0 0 1`，origin z 0.3741487305；限位 **−0.23595126947 … +0.36404873053 m**（行程 0.60 m）；home 0；`lift_effort 80 N`、`lift_velocity 0.05 m/s` | 同限位、同轴；Q/R +0.05 m/s、E/F −0.05 m/s、R/F 点按 ±0.01 m；H 归 0。`lift_full600_geometry.json`：在折叠臂姿态下按 10 mm 步长做 516 次布尔检查，0 干涉——**不是**硬件端限或全臂展工作空间认证 |
| 横梁 | 400 mm 2060 铝横梁（高 0.06 × 宽 0.40 × 深 0.02），随 lift；z ≈ 0.4652 + lift | `shoulder_beam_link__*`；悬臂与 lift 同步；两端 x = ±0.14（URDF y = ±0.14）为 SO-101 基座位 |
| 相机立柱 + D435 | 2040 铝立柱 220 mm；D435 深灰盒约 70 × 56 × 93 mm；z 0.472…0.670 + lift；光学系 base (0.1720, 0, 0.7075)，光轴前下 45°（`camera_fixed` rpy `0, 0.7853981634, 0`，optical rpy `−π/2, 0, −π/2`） | `camera_mount_link__*` 六件 + 光学位；FPV 采用该光学位（§6）。**FOV / 分辨率 / 内参上游未给**，取 D435 典型 58° 垂直 FOV、640×480 为假设 |
| 臂安装（上游双 → v3 左） | `{side}_arm_mount_fixed`：shoulder_beam → base，xyz `(−0.0061353, ±0.13999999, 0.01240002)`；基座 URDF (0.1002, ±0.14, 0.4776)，滑台 0 位 | **仅左臂**：左臂原点 x = +0.14（= 上游 y +0.14）、臂基座高 0.4776 + lift；右侧横梁上只剩安装位（`right_arm_mount_fixed` 随右臂链删除）。`so101_direct_mount.json`：上游两侧 `base_on_beam` / `bolt_paths_clear` 为 true，孔距 63.5 mm，每臂 2×M5 + T 型螺母，**额定负载 / 全关节扫描未验证**（文件自述 `rated_load_or_full_joint_sweep_verified: false`） |

### 2.2 SO-101 关节：限位、home、速率

SO-101 每臂 6 个关节（J1–J5 臂关节 + J6 夹爪）；下表 URDF 数值左右臂相同，home 来自 `home_positions.json`，角度为换算值。**v3 只有左臂**，下表就是这唯一一只臂的全部活动关节。

| 键选 | 关节（URDF） | 作用 | 限位（rad → 度） | home（rad → 度） | 网页键 / 速率 |
|---|---|---|---|---|---|
| `1` | `shoulder_pan` | 肩部回转 | ±1.91986 → ±110.0° | ≈ 0 → 0° | `J` +0.6 / `K` −0.6 rad/s |
| `2` | `shoulder_lift` | 肩部抬升 | ±1.74533 → ±100.0° | −1.5707927 → −90.0° | 同上 |
| `3` | `elbow_flex` | 肘部弯曲 | ±1.69000 → ±96.8° | 1.5707927 → +90.0° | 同上 |
| `4` | `wrist_flex` | 腕部俯仰 | ±1.65806 → ±95.0° | −6.88e−5 → ≈ 0° | 同上 |
| `5` | `wrist_roll` | 腕部滚转 | −2.74385 … +2.84121 → −157.2° … +162.8° | 0.0486758 → +2.79° | 同上 |
| `6` | `gripper` | 夹爪（1.5708 = 张开 90°，减小 → 闭合） | −0.174533 … +1.74533 → −10.0° … +100.0° | 1.5707963 → +90.0° | `J` 张开 / `K` 闭合（同一 0.6 rad/s 限速） |
| — | `lift_joint` | 升降（移动副） | −0.23595 … +0.36405 m | 0 m | `Q`/`R` 升、`E`/`F` 降；`R` +0.01 / `F` −0.01 m |
| — | 轮 / 万向节 | 6 个被动 / 驱动 DOF | 无角度限位（URDF 无 limit） | 0 | 由 `W/S/A/D` 运动学驱动；轮速上限 6 rad/s（上游配置） |

补充：

- **杆长 / 臂展**：上臂 / 下臂（前臂）/ 腕链约 **0.116 / 0.135 / 0.064 / 0.098 m**（SO-101 原始 CAD 运动学）；URDF home（折叠搬运姿态：上臂后折、前臂前伸、两指朝前）下 **tool0 在基座前约 0.251 m、离地 0.6195 m**；含 jaw 的指尖前伸约 **0.35 m**，可达前伸约 **0.35–0.40 m**（旧 v1 约 0.65 m，明显高估）。抓取参考点 `GRIP = (−0.0276954, 0, 0.003)`（tool0 局部；上游 `orange_layout.py` 同值）。
- **速率区分**：`model_parameters.json` 的 `arm_velocity_rad_s = 2.0`、`arm_effort_Nm = 1.5` 是**待标定的模型参数上限**；键盘 J/K 的 **0.6 rad/s** 来自 `control.py` L64、L82–84。网页里关节以目标角驱动：键盘 / 自动演示每次最多把目标改 0.6 rad/s 的增量，实际关节以 `ARM_TRACK_RATE = 2.0 rad/s` 追踪目标并钳在 URDF 限位内（`src/robots.js`）；`lift` 目标按 0.05 m/s 连续改（R/F 另 ±0.01 m），实际随动上限 `LIFT_TRACK_RATE = 0.35 m/s`。自动演示同样受这些限位与追踪速率约束（IK 输出被钳制）。
- **home**：H 键把**唯一的左臂 6 关节**目标回 home，同时 `lift_joint = 0`、底盘停（`control.py` L84–86 的网页等价，双臂 → 单臂适配）；不改变机器人位置 / 机位。toast：`单臂回 HOME · 升降回 0 · 底盘停止`。
- **关节总数**：上游整机 37 joints = 12 个臂关节（左右各 6）+ 1 个 `lift_joint` + 6 个轮 / 万向关节（左右各 wheel + caster_swivel + caster_wheel）+ 18 个固定关节（URDF `fixed`，仅参与 FK 树）。**v3 裁后 25 joints** = 6 个左臂关节 + 1 个 lift + 6 个轮 / 万向关节 + 12 个固定关节；被裁的右臂链 12 joints = 6 个右臂活动关节 + 6 个右臂侧固定关节（`right_arm_mount_fixed`、`right_gripper_frame_joint`、`right_tool_fixed` + 右腕相机 3 个固定关节）。网页驱动 6 个左臂关节 + lift；轮按里程转动、万向轮从动；固定关节无自由度。

### 2.3 质量、驱动与「负载」——质量 / 惯量未建模

- **本仓库只做运动学 / 视觉复现，未建模质量 / 惯量**：派生 `assets/leneo/robot_model.json` 不含任何 `inertial` / `mass` 字段，网页既不读取也不展示质量；v3 不给出单臂整机质量（上游 dual-arm 的估算合计不适用于单臂，也不做扣减推算）。负载能力、续航等不在本仿真范围。
- **驱动参数**（上游 `model_parameters.json`，仅作工程起点记录）：wheel effort 1.5 N·m、velocity 6.0 rad/s；lift 80 N、0.05 m/s；arm 1.5 N·m、2.0 rad/s——上游原文注明 `Engineering starting model; dynamics and limits require physical calibration.`（STS3215 / GX80 为暂定保守值）。这些**不是网页 HUD 实测值，也不是仿真输入**。
- **负载**：**上游没有给出整机额定负载、夹持力或真实承载数据**；`so101_direct_mount.json` 明确 `rated_load_or_full_joint_sweep_verified: false`。本沙盒同样不宣称负载能力；网页中的「PAYLOAD」只是夹持物件名。请不要把上游估算当作真机规格。

### 2.4 相机

| 相机 | 上游 | 沙盒 |
|---|---|---|
| 前向 D435（FPV） | `camera_fixed` 装在 2040 立柱顶（`camera_mount_fixed` xyz 0.0201, 0, 0.01；`camera_fixed` xyz 0.0455777, 0, 0.2323223，rpy 0, 0.7853981634, 0）；光学位 URDF (0.1720, 0, 0.7075)。**仓库未给 FOV / 内参 / RGB** | FPV 用该光学位：robot 局部 `(0, 0.7075, 0.172)`，俯 pitch −45°，垂直 FOV **58°**、640×480（**归档假设**：按参考页截图比例推得，**不是上游实测**）；`pitchDeg −45`、`vfov 58`、`lookDistance 2.0` 写入 `assets/leneo/robot_model.json` 的 `fpv` 并由 `__SIM__.fpvRig()` 暴露 |
| 腕相机（上游左右 ×2） | 安装座 `wrist_roll_follower_so101_camera_mount.stl` + 相机体固定在 `{left,right}_gripper_link` 的固定分支（不随活动夹指开合，随 `wrist_roll`），参数来自 MuJoCo Menagerie `robotstudio_so101`；fovy **61°**、640×480、质量 12 g；`wrist_cameras.json` 自述参考参数、未实机标定；`simulation/README.md` L116–120 | **v3 只有左腕相机结构**（左腕支架、相机体、光学 frame 随左腕运动）；右腕相机 3 个固定关节 / 对应 link 随右臂链裁掉。**不渲染腕相机画面**；61° / 640×480 仅作随件参考信息，不参与 FPV（FPV 是前向 D435，不受影响） |

---

## 3. 几何：从官方 STL 到 `assets/leneo/`

### 3.1 输入

- 上游 [`simulation/assets/leneo_description/urdf/leneo.urdf`](https://github.com/llros007/leneo/blob/main/simulation/assets/leneo_description/urdf/leneo.urdf)：**38 links / 37 joints**，**69 个带网格的 visual 条目**（分布在 **28 个 link**；另有 10 个无网格的 tool frame / camera frame / optical frame），`{left,right}_wrist_camera_*` 也在树里。**v3 运行时裁掉右 SO-101 链后：26 links / 25 joints / 51 个 visual 实例**（20 个 link 有视觉件、6 个为空，见下）；上游文件本身不改。
- 上游 `meshes/cad/`（31 个 STL，约 16.4 MB）与 `meshes/so101/`（14 个 STL，约 15.5 MB）：URDF visual 引用的网格。`meshes/collision/`（13 个简化的凸碰撞件）**未使用**。
- 例外：前驱轮橡胶胎在上游只有约 13.2 MB 的 `.obj`（左右各一，共约 26 MB），不走 STL 管线；`tower_link__steel.obj` 缺失（或未随快照提供）——**跳过**，塔的其余件照常生成。`meshes/so101` 的 14 个件被左右臂复用，因此 46 个网格对应 69 个 visual 条目；**v3 裁后 51 条，46 个唯一资产仍全部被引用**（被删的 18 个右臂实例里，14 个实例的 mesh key 与左臂 / 底盘复用；`robot_meshes.json` 不变）。

### 3.2 处理管线（`tools/build_leneo_meshes.py`）

```
--src <上游 checkout>：meshes/{cad,so101}/*.stl + simulation/assets/leneo_description/{urdf/leneo.urdf,config/*.json}
   │
   ├─ 读二进制 STL（float32 三角）
   ├─ 顶点聚类简化：1.5 mm 网格（--cell-mm 可调）→ 每格合并为均值顶点
   ├─ 重算平滑法线：42° 角度阈值（--angle 可调）→ 按 (位置, 法线) 去重成渲染顶点
   ├─ 量化：位置 u16（每 mesh bbox 线性映射）、法线 i8、索引 u16（小端）
   ├─ 材质键：按文件名后缀 __<material> 与 so101 前缀归 12 类（alu/satin/servo/white/arm/dark/lens/milky/pcb/steel/pp/rubber）
   ├─ 特殊情况：前驱轮胎用 44 段回转体程序化生成（r = 0.0252…0.0425 m、宽 0.0334 m，与 URDF / BOM 一致，1144 tris），两轮共用一个 mesh
   └─ 输出 robot_meshes.bin + robot_meshes.json + robot_model.json
```

### 3.3 输出（实测数值）

先看**资产文件（上游 dual-arm 原样）** 与 **v3 运行时模型（`pruneToSingleArm` 之后）** 的差别：

| 项 | 上游资产 / 文件 | v3 运行时 |
|---|---|---|
| links | 38 | **26** |
| joints | 37（12 臂 + 1 lift + 6 轮 / 万向 + 18 固定） | **25**（左臂 6 + 1 lift + 6 轮 / 万向 + 12 固定） |
| arms（活动臂） | `left`, `right`（每臂 6 关节） | **`['left']`**（6 关节；右臂 6 个活动关节已删） |
| 有视觉件的 links | 28 | **20** |
| 无视觉件的 links | 10 | **6**：`left_gripper_frame_link`、`left_tool0`、`camera_link`、`camera_optical_frame`、`left_wrist_camera_link`、`left_wrist_camera_optical_frame` |
| link-visual 实例 | 69 | **51**（删 18） |
| 唯一 mesh 资产 | 46 | **46（全部仍被引用，一个没少）** |
| 右轮 / 右万向轮视觉实例 | 6 | **6（保留，属底盘）**：`right_drive_wheel_link` 3（轮毂、电机、程序化轮胎）+ `right_caster_swivel_link` 1 + `right_caster_wheel_link` 2 |

> 说明：`right_wheel_joint` / `right_caster_swivel_joint` / `right_caster_wheel_joint` 及其 link 属底盘，不在裁剪集合里；裁剪只删 `RIGHT_ARM_JOINTS` / `RIGHT_ARM_LINKS` 列出的右 SO-101 链（§1.2）。`__SIM__.rightArm === null`、`__SIM__.leftArm === arms.left`；`state()` 没有 `armR` 键。

| 指标 | 数值 |
|---|---|
| 网格数 | **46** = 31 个 `cad/` STL（26 类实体 / 材质分组）+ 14 个 `so101/` STL + 1 个程序化前轮胎（`proc:drive_tyre`，左右前轮共用） |
| 三角形 | 官方 STL 原始 **668,032**；加程序化轮胎 1,144 → 简化前 **669,176**；简化后 **71,288**（约 10.6%） |
| 顶点 | **78,231**（已按位置+法线去重） |
| 二进制 | `robot_meshes.bin` **1,131,822 B**（≈ 1.13 MB）；`robot_meshes.json` 10,161 B；`robot_model.json` 15,952 B |
| 材质键 | 12 类：`alu` 5、`satin` 4、`servo` 7、`white` 1、`arm` 11、`dark` 2、`lens` 1、`milky` 2、`pcb` 1、`steel` 7、`pp` 2、`rubber` 3（按 mesh 计，合计 46） |
| manifest 字段 | 每 mesh：`key / mat / v / t / bbox / po / no / io / src / rawTris`；顶层 `meta / meshes / bytes / tris / sourceTris` |
| `robot_model.json` | `meta`（robot、config、source、license、simplification、单位、up/forward/left）+ `links`（**文件里 38**，每 link 的 `{mesh, xyz, rpy}`）+ `joints`（**文件里 37**，`name/type/parent/child/xyz/rpy/axis/limit/home`）+ `arms` + `armJoints` + `grip` + `params`（`model_parameters` 数值）+ `fpv`。**文件是上游原样**；v3 载入后 `pruneToSingleArm` 把内存模型改成 26 links / 25 joints / `arms ['left']`，并把 `meta.config` 设为 `'single SO-101 (left arm only)'`、加 `meta.derivation='LeNeo dual-arm URDF with the right SO-101 chain pruned at load (12 joints / 12 links / 18 meshes removed)'` |

**运行时装配**（`src/robots.js`）：**先 `pruneToSingleArm(model)` 再建树**——按裁后 `links` 的 parent/child 建立 THREE.Group 链；`joints` 的 xyz / rpy 为关节 origin，`axis` + `limit` + `home` 即 FK 的转轴、钳制范围与初始姿态；`lift_joint` 是 prismatic，随 lift 平移整条上身链（横梁、单臂、相机、左腕相机）；轮 / 万向节按关节顺序随运动学转动。几何以 `robot_meshes.bin` 的量化数据重建为 `BufferGeometry`（位置由每 mesh `bbox` 反量化，法线由 i8 归一化），按 12 个材质键设材质（PP 用 `transparent + opacity`，C 键在 0.94 ↔ 0.24 间切换，透视时关 `depthWrite`）。**运行时不再读取任何 STL / OBJ**。对 `robot.root` 遍历名称含 `:` 的 `isMesh` 得 51 个实例（其中 6 个是右轮 / 脚轮，属底盘）。

### 3.4 保留 / 近似 / 不模拟

| 项 | 处理 | 程度 |
|---|---|---|
| 全部 45 个上游 STL 件的形状 | 1.5 mm 顶点聚类 + 42° 平滑法线，原始拓扑丢弃 | **简化派生**：大轮廓、轮、塔槽、夹爪、相机罩、D435 外形保留；螺纹/倒角/小孔会变钝或消失 |
| 前驱轮胎 | 回转型近似（R 0.0425 / 宽 0.0334 / 44 段 / 14 环） | **近似**（上游为 13 MB OBJ，未直接使用）；轮毂、联轴器、电机均为官方 STL |
| 缺失的 `tower_link__steel.obj` | 跳过 | 塔钢件局部视觉缺一块，不影响运动链 |
| 材质外观 | 12 类按上游材质后缀 + `reference_appearance.json` 映射为 PBR 近似；PP 半透用 alpha 0.94（inspection 0.24），**非**物理 SSS | 外观近似；参数来自未标定照片的自述（`reference_appearance.json`） |
| URDF 关节 / 限位 / home / origin / 轴 | 原样写入 `robot_model.json`，FK 逐关节执行 | **一致**（仅单位/坐标系按 §2 换算） |
| 腕相机 | v3 仅左腕：支架 + 相机体 + 光学 frame 随左腕运动；右腕相机随右臂链删除 | **只做结构**，不出图像 |
| D435 | 外壳 + 安装位 + 45° 光学位 | 没有 RGB / 深度纹理；FPV 为从该光学位渲染的普通三维视图（FOV 58° 为归档假设，非上游实测） |
| 动力学 / 碰撞 / 摩擦 | 无物理引擎；夹持为显式绑定；单臂与塔、家具 / 门框 / 电梯壁无碰撞检查（单臂不存在臂–臂） | **不模拟**（与上游「未验证手臂碰撞、纯摩擦抓取、整机负载或真机动力学」一致） |
| 驱动 / 万向轮 | 差速运动学 + 轮子滚转视觉；万向轮从动；无滑移 / 无悬挂 | 运动学近似 |

---

## 4. 操控对照：LeNeo → 网页

### 4.1 键位总表

| 操作 | LeNeo（MuJoCo 窗口） | 本沙盒 | 备注 |
|---|---|---|---|
| 前进 / 后退 | `W` / `S` 或 `↑` / `↓`；`linear = 0.15*(W−S)` | 同；按住 0.15 m/s，松键停 | `control.py` L52–53；`window.py` L26–35 方向键别名 |
| 左 / 右转 | `A` / `D` 或 `←` / `→`；`angular = 0.55*(A−D)`（A 左、D 右） | 同；0.55 rad/s，可前后 + 转向组合 | 同上；网页「A 左转为 yaw 增」 |
| 刹车 | `Space`：清速度并 return；按住期间不响应其它 | 同；按住 Space 期间 linear = angular = 0（含 `W+Space`） | `control.py` L52–61 |
| 升降（连续） | `Q` / `E` 或 `R` / `F`：`((Q∨R)−(E∨F))*0.05*dt` | 同：Q/R 升、E/F 降，±0.05 m/s；限位钳制 −0.23595…+0.36405 | `control.py` L62–63 |
| 升降（步进） | `R` / `F` keydown 额外 ±0.01 m（只在非 MuJoCo 路径的 `key()` 生效；MuJoCo 窗口靠 held 连续） | R/F 按下即 +0.01 / −0.01 m 步进，同时按住仍以 0.05 m/s 连续 | `control.py` L69–86；网页按键事件模拟了「按下步进 + 按住连续」 |
| 左右臂 | `Tab` 切换，打印当前臂 | **v3 单臂只有左臂**：按 `Tab` 只弹 toast「单臂配置 · 只有 1 只 SO-101 机械臂（左装），无需切换」（约 1.7 s），不加入按键表、不改 `side`、不打断演示；唯一页签 `#arm-left`（「单臂 SO-101」），无 `#arm-right` | `control.py` L69–86（上游双臂语义）；v3 `src/main.js` `SINGLE_ARM_TOAST` / `setKey('Tab')`；`index.html` 仅 `#arm-left` |
| 选关节 | `1`–`6` → `ARM_JOINTS[0..5]` | 同；1 shoulder_pan、2 shoulder_lift、3 elbow_flex、4 wrist_flex、5 wrist_roll、6 gripper | `control.py` L11, L69–86 |
| 转所选关节 | `J` / `K`：`(J−K)*0.6*dt`；非 MuJoCo 路径另有 ±0.05 步进 | J +0.6 rad/s、K −0.6 rad/s（J = 正 / 张开，K = 负 / 闭合），钳制 URDF 限位；HUD 同 | `control.py` L64–67, L82–84；以 `control.py` 与上述实测为准（v2 早期记录曾把符号写成「−/+」，属笔误） |
| 回 home | `H`：所有目标回 HOME、停车 | H：**左臂 6 关节 + lift** 目标回 HOME，底盘停；位置 / 机位不变；toast「单臂回 HOME · 升降回 0 · 底盘停止」 | `control.py` L84–86 + 网页扩展为 lift；v3 单臂适配 |
| 跟随视角 | `V`：切 follow；follow 时 `camera.lookat = qpos[:3]+[0,0,.5]` | V：follow 开关；lookat = 机器人中心上方 0.5 m；**鼠标左拖 / 右拖 / 滚轮会取消 follow** | `window.py` L27–44, L59 |
| PP 罩透明 | `C`：切 `geomgroup[3]`（PP 罩透视） | C：PP 罩 alpha 0.94 ↔ 0.24；机位不变 | `window.py` L27–35 |
| 退出 / 停机 | `Esc` 关窗口 | Esc：清键、停机、退出 FPV / 工位回总览；**不关浏览器标签页** | `control.py` L71；网页语义适配 |
| 鼠标 | 左拖 rotate、右拖 pan、滚轮 zoom（关 follow） | 同；仅总览 / 客厅 / 垃圾点可环绕（右键平移仅总览），单臂 / 黄昏 / FPV 固定不可拖；手动操作取消 follow | `window.py` L36–51 |
| JSON 速度文件 | `--command-file`：`{linear, angular, joints}`，linear ±0.25、angular ±0.8；0.5 s 未更新停车；关节目标保持 | **未移植**（网页无此通道；自动演示是任务脚本而非速度文件） | `control.py` L96–126；`simulation/README.md` L64–74 |
| 机位切换 | 上游无 6 机位；相机由 `DemoCamera` / 鼠标控制 | 仅顶部 6 个按钮：01 总览 / 02 客厅 / 03 第一视角 / 04 **单臂** / 05 垃圾点 / 06 黄昏；`?view=overview|living|fpv|arm|bins|sunset` 与 `__SIM__.setView(name)` 可用 | 网页特有；`?view=car` 仍作为 `fpv` 的旧别名保留；`?view=` 其它值回落 `overview`；无 `?mode=drive|left` 模式切换；`?arm=` / `?mode=` / `?device=` 在 v3 为无效兼容参数（恒左臂，见下） |

### 4.2 与 v1 相比取消的键 / 行为

| 旧 v1 | 现状 |
|---|---|
| `Tab` 切「底盘 / 单臂」模式、设备卡切换 | **取消**；v2 的 Tab 只切左右臂 → **v3 单臂下 Tab 只弹提示**（不切臂、不进按键表、不打断演示） |
| `Shift+W` 加速、1.05 / 1.55 m/s、1.2 rad/s、起步 / 滑行加速度、碰撞回弹 | **取消**；恒速 0.15 m/s、0.55 rad/s 的按住即走 / 松手即停（LeNeo 原生语义）；撞墙 / 家具不再回弹而是阻挡或软停 |
| `T` / `G`（或 PgUp/PgDn）升降 | **取消**；改用 Q/E 与 R/F |
| 单臂键 `Q/E`（J1）、`W/S`（J2）、`A/D`（J3）、`R/F`（J4）、`Z/X`（J5）、`Space` 夹持 | **全部取消**；改 1–6 + J/K（v2 还要先 Tab 选臂；v3 只有左臂，无需选臂）；Space 现在是刹车 |
| `Backspace` 复位设备 / `R` 回起点 | **取消**；H 回 home（不改变机器人位置） |
| `1`–`6` 切机位、`C` 循环机位 | **取消**；1–6 只选关节，C 只切 PP 罩，机位点顶部按钮 |
| 「自动上下文」：在观景机位按臂键 / 底盘键自动切机位 | **取消**；保持当前机位，观景视角下照常操控 |
| `?mode=drive|left` 模式切换、`?view=car` 旧链接 | 模式切换**取消**；`?view=` 六个现行机位，`?view=car` 别名仍落到 `fpv`。`?mode=` / `?device=` / `?arm=` 在 v3 为**无效兼容参数**：不论传什么（含 `right` / `rightArm` / `armR`）都仍是左臂；`__SIM__.setSide('right')` / `setMode('rightArm')` / `setDevice('right')` 返回 `false`（no-op），`robot.setSide('right')` 不切换并返回 `'left'`，`cycleMode()` 恒为 `'left'` |
| 自动辅助夹持（`Space`） | **取消**；手动直控 + 显式绑定（§5.4）；自动演示走任务按钮 |

> 网页与 MuJoCo 的差异：网页没有 `--command-file`、没有 `--demo-pick-orange` 的 DemoCamera 导演切镜（`startDemo()` 只在开始时 `setView('arm')`，全程不切镜）、没有 Isaac 的 `B` 重置视角 / 中键平移；`Esc` 不退出页面。

### 4.3 自动演示与取消

- **只有 TASK 01 自动**：点 `#demo-task1`「▶ 自动演示」→ `startDemo(1)`：先 `resetWorld({silent:true})`（回起点 / 复位橙子与杂物 / lift 回 4F / 电梯门关），切到 `04 单臂` 工位机位，再用 `stepTask1` 相位机驱动左臂与底盘（约 30.9 s）。运行中按钮变「■ 停止演示」，再点即 `stopDemo('button')`。`#demo-task2`（按钮文字 `手动任务`）**不会**启动自动：`startDemo(2)` 先 `resetWorld({silent:true})` + 清键 / 解除 `halted`，只弹 toast「TASK 02 … 为手动任务 · 先试 TASK 01 自动演示」并返回 `false`（重置语义、不改机位）。
- **同一输入通道**：自动演示每帧构造与键盘相同的 `input`（`drive.linear/angular/brake`、`lift.target`、锁存），由 `robot.update()` 执行；底盘仍 ≤0.15 m/s、≤0.55 rad/s；lift 直接下发绝对目标，由 `LIFT_TRACK_RATE=0.35 m/s` 追踪；左臂直接写关节目标（`aimArm` 把 IK 角 clamp 到 URDF 限位），由 `ARM_TRACK_RATE=2.0 rad/s` 追踪；→ 不是瞬移，也不经过 0.6 rad/s 的键盘目标增量。
- **取消与接管**：演示途中按任意操作键 → `stopDemo('manual')` 结束演示并**立即由该键接管**（不叠加旧演示输入）；`Tab` 在 v3 不是操作键，只弹单臂提示、不打断演示。按 `Esc` → `emergencyStop()`：清键、`halted=true`、臂/ lift 目标冻结在当前值、底盘停、回 `01 总览`；`__SIM__.stopDemo()` / `cancelDemo()` 也可停（保留当前位姿）。再点 TASK 01 按钮会重新 reset 后从头跑。**手动按键与自动演示互斥**。
- `__SIM__.runTask(1)` 同步快进同一套 `simulate()` 循环（不渲染，上限 180 s），返回 `{task, done, success, seconds, phase, message, mission, heldBy, orange}`；`runTask(2)` 先经 `startDemo(2)` 做同样的 reset（不推进 `simulate`），再返回 `{done:false, success:false, seconds:0, phase:'manual', message:'TASK 02 is a manual task — auto demo only covers TASK 01', mission}`。回归里也用 `stepSim(dt)` 确定性步进；真实 rAF 同样可跑。

---

## 5. 自动演示、显式夹持与任务

### 5.1 上游 `--demo-pick-orange`（MuJoCo / Isaac，约 59 s）

来源：[`simulation/README.md`](https://github.com/llros007/leneo/blob/main/simulation/README.md) L26–43、[`pick_orange.py`](https://github.com/llros007/leneo/blob/main/simulation/common/pick_orange.py)、[`robot_ik.py`](https://github.com/llros007/leneo/blob/main/simulation/common/robot_ik.py)、[`orange_layout.py`](https://github.com/llros007/leneo/blob/main/simulation/common/orange_layout.py)、[`demo_camera.py`](https://github.com/llros007/leneo/blob/main/simulation/common/demo_camera.py)。

| # | 动作（`pick_orange.py` L14–18） | 关键值 / 说明 |
|---|---|---|
| 1 | `pregrasp(ORANGE + [0,0,.10])` | IK 到橙子上方 10 cm；橙子 (−0.95, 0.30, 0.0232)、`TABLE_TOP 0.90804`、`PLACE (−0.95, 0.96, 0.942)`、`GRIP (−0.0276954, 0, 0.003)`（上游场景坐标，与网页无关） |
| 2 | `floor-grasp(ORANGE)` | 降到地面抓取位（tool 朝下，`robot_ik.py` L56–68：5 臂关节 + lift 的最小二乘，多 seed，目标含 tool Z 轴朝下） |
| 3 | 夹爪闭合到 **0.51683** + `sim.grasp(True)` | 显式辅助绑定（§5.4） |
| 4 | `lift-orange(+0.18)` | 抬 0.18 m |
| 5 | `joints`：双臂收 HOME + `lift +0.05` + `right_gripper 0.51683` | 收臂搬运姿态，持橙 |
| 6 | `drive approach-bar(−1.25, 0.50, π/2, False)` | 直行约 36 cm 靠近吧台，车头朝吧台 |
| 7 | `joints`：HOME + `lift +0.36404873`（即 lift 上限）+ `right_gripper 0.51683` | 升到最高 |
| 8 | `above-bar(PLACE + [0,0,.10])` → `place(PLACE)` | IK 到吧台上方 10 cm → 放置位 |
| 9 | `release` → `grip open 1.45` → `retract(+0.14)` → 等 3 s 稳定 | 松手、张爪、抬 14 cm |
| 10 | 结果校验（`pick_orange.py` L68–71） | 橙子落桌 ±0.06 m、z ±0.012、速度 < 0.03；report 标记 `assisted_grasp=True` |

- IK 失败阈值：`> 0.008 m` 报错（`pick_orange.py` L21–25）；成功判定同上。
- **相机**：`DemoCamera` 在 `PICK_PHASES = {floor-grasp, close, grasp, lift-orange}` 切抓取近景、在 `PLACE_PHASES = {above-bar, place, release, open, retract, settle, complete}` 切放置近景，过渡约 **0.65 s**；鼠标手动后可被下个 cue 接管（`simulation/README.md` L39；`demo_camera.py`）。
- 全演示约 **59 s**；`--quality fast` 机器人约 **72 万**三角面（这是上游 MuJoCo 的完整机器人网格量；本沙盒用简化派生 71,288 三角，见 §3）。

### 5.2 网页 TASK 01 自动演示（左臂）

同一个任务、同一套动作语法，落在本沙盒东边套（v4）的坐标里（PICK ZONE 橙子 (1.65, −2.72)，餐桌 `bar` 台面高 0.76 m；`runTask(1)` 一次实测：约 **30.9 s**、橙子落点约 **(2.26, 0.805, −1.083)**，以 `tools/test_report.txt` 为准）：

| 步 | 网页动作（`#demo-task1`） | 对应上游阶段 |
|---|---|---|
| 1 | 起点 (1.80, −1.35, yaw π) 直行到 `pickStand` **(1.80, −2.31, yaw π)** | 接近地面橙子 |
| 2 | `lift` 降到下限 **−0.23595 m**（此刻相机/横梁随之降到最低，便于地面抓取） | `floor-grasp` 前降低升降台 |
| 3 | **左臂 IK**（离线解算，结果写入 `src/leneo_demo.js`）：`pickAbove` 目标 (fwd 0.41, left 0.15, up 0.150) → `pick` (0.41, 0.15, 0.045)，URDF base 系、tool 朝下；残差 0.0 / 1.2 mm | `floor-grasp(ORANGE)` |
| 4 | 夹爪从 home 合到 **0.51683** → 显式绑定橙子（同一 `attach` 通道） | `close` + `sim.grasp(True)` |
| 5 | 提 **+0.18 m**；收臂 HOME 并升到 `liftCarry` **+0.05 m** | `lift-orange(+.18)` → `joints` 收臂搬运 |
| 6 | 倒车到 `backStand` **(1.80, −1.00, yaw π)** → 原地转向到 `placeStand` **(1.78, −1.00, yaw +π/2)** | 驶向餐桌 / 吧台 |
| 7 | `lift` 升到 `liftPlace` **+0.30 m** → 左臂 IK `placeAbove` (0.46, 0.06, 0.930) → `place` (0.46, 0.06, 0.805)；残差 0.49 / 0.21 mm | `raise-to-bar` → `above-bar` → `place` |
| 8 | 松爪到 **1.45**（`gripper ≥ 1.00` 即释放；等夹爪 ≥ 1.36 且 `!holding`）→ `retract` (0.42, 0.06, 0.950) → 收臂 HOME、lift 回 0 | `open` → `retract` → `settle` |
| 9 | 收臂 + lift HOME 后再等 1.2 s → `computeMission()` 判定 `bar` 支撑且无 `fall` → `mission = done`（否则 `finishDemo(false)`） | 结果校验 |

- **为什么是左臂**：上游演示用右臂（`right_gripper`）是因为它的橙子在机器人右侧；本沙盒橙子在机器人**左侧**（robot 局部 +x），所以 v2 起就用左臂。v3 单臂只保留左臂，TASK 01 仍由这唯一的左臂完成（轨迹、相位机、夹持通道与 v2 相同）；左右臂关节表、限位、速率完全相同，留左裁右不改任何运动学参数。这不是「上游没有的能力」，只是场景侧向 + 用户单臂配置的结果。
- 路点、各阶段关节角（`pickAbove / pick / placeAbove / place / retract`）、lift 与夹爪角都定义在 [`src/leneo_demo.js`](../src/leneo_demo.js)（`TASK1`、`TASK1_IK_ERRORS`，由离线 FK/IK 脚本生成）；运行时由自动演示状态机按顺序下发目标，再由 `src/robots.js` 的追踪速率与 URDF 限位执行（`ARM_TRACK_RATE 2.0 rad/s`、`LIFT_TRACK_RATE 0.35 m/s`）。
- 与上游的差别：没有 MuJoCo 的物理吸附 / 500 Hz 接触求解，也没有 DemoCamera 导演切镜；自动演示只在开始时 `setView('arm')`，之后全程停在该工位机位。落地后等待时间 / 成功判定由网页状态机（`SUPPORT_SURFACES` / 支撑面支撑）给出。
- **演示用时**：相位机超时 150 s（单相位 40 s）即失败；本机 `runTask(1)` 实测约 30.9 s。**时长以 `tools/test_report.txt` 的实测为准。**
- 取消 / 接管：演示途中按任意操作键 → 退出演示并由该键接管；`Esc` → 急停并回总览；`stopDemo()` / 再次点按钮亦可停。再次点 TASK 01 按钮会先 `resetWorld` 再重跑。

### 5.3 网页 TASK 02：手动任务（厨余袋 → 1F 绿色厨余桶；网页特有扩展）

- **TASK 02 是手动任务，没有自动演示**。上游 LeNeo 没有「电梯 + 分类桶」这一流程，它是本沙盒在 115 m² 复式场景里新增的扩展。`#demo-task2` 按钮仍在 TASK 02 卡片上（按钮文字 `手动任务`），但点击**不会**启动自动：`startDemo(2)` 会先 `resetWorld({silent:true})`（回 4F 起点、复位物件与任务、清键、`halted=false`，不改机位）再弹 toast「TASK 02 · 厨余垃圾袋 → 1F 绿色厨余桶 为**手动任务** · 先试 TASK 01 自动演示」并返回 `false`；`runTask(2)` 也先走这条 reset 路径，然后返回 `{task:2, done:false, success:false, seconds:0, phase:'manual', message:'TASK 02 is a manual task — auto demo only covers TASK 01', mission}`（`src/main.js` `startDemo()` L1380–1399 / `runTask()`；按钮点击在 `#demo-task2` 监听里）。**所以手动搬运途中不要点 TASK 02 按钮或调 `runTask(2)`**。
- **手动流程**（全程键盘；详见 README「TASK 02」）：从起点开到厨房厨余袋前站位 `(−5.05, −2.10, yaw 0)`（袋在 `(−5.05, −1.62)`）→ 1–6 选关节（单臂只有左臂，无需选臂）、J/K 摆臂到袋两侧 → 合爪（`gripper < 0.92`）显式绑定 → 持袋原路退出厨房、回客厅 → 向西南进玄关（4F：`x < −2.10 && z > 2.55` 时电梯门自动开）→ 驶入轿厢（`−3.84 < x < −3.16`、`4.92 < z < 5.42`）自动下行（`closing 0.78 s → moving 2.38 s → opening 0.85 s`；到站机位切 `05 垃圾点`）→ 驶出到人行道、向东到绿色厨余桶 `(3.46, 7.50)`（机器人距桶心 2.05 m 内桶盖自动掀开；手工停位参考约 `(4.01, 8.39, yaw π)` 时袋悬在桶口上方）→ 张开夹爪（`gripper ≥ 1.00`）松手。
- **入桶判定看袋子的世界位置**：松手时 `level === 'street'` 且 `|x − 3.46| < 0.55`、`7.32 < z < 8.32` → 触发 `startBinDrop()`：0.66 s smoothstep 缓动到桶心 `(3.46, 0.99, 7.50)`、袋子倾转并渐隐 → `binned=true`、`trashDone=true`、TASK 02 → `done`。不满足条件则袋子落到 1F 地面，可重新夹起再投。`computeTrash()`：被持有或正在落桶 → `carry`；已 `binned` → `done`；否则 `todo`。
- 上游没有可对照的自动 demo；这里不写任何自动路点或自动耗时。TASK 02 的手动路线是网页任务，不是 LeNeo 官方流程。

### 5.4 显式夹持（LeNeo `sim.grasp` ↔ 网页 `attach`）

| | 上游 LeNeo | 本沙盒 |
|---|---|---|
| 绑定条件 | MuJoCo：两指**相对**（opposition cos < −0.5）且**指面间隙均 < 4 mm** 才允许 weld；Isaac：kinematic 刚体随夹爪局部运动（`simulation/README.md` L41；`robot_ik.py` L70–82 `measure`：`between_fingers`） | **显式辅助**：手动时夹爪合到 `gripper < 0.92 rad`，在夹爪锚点容差 `0.05 + 0.45 × 物件半径` m 内取最近的可拾取物绑定到唯一臂（左臂，`tryAttach`）；张开到 `gripper ≥ 1.00 rad` 自动释放（`GRIP_RELEASE`）。自动演示则在合爪时刻调用同一绑定通道（或 `sim.grasp(side)` 强制绑定） |
| 松开后 | 橙子以 500 Hz 求重力、接触，落到桌面 / 地面（`simulation/README.md` L41） | 物件交回所在楼层系；支撑面（`bar` 0.76 m / 地面）求 restY，自由落下并静止；厨余袋在 1F 绿桶口上方松手 → 0.66 s 缓动入桶（§5.3） |
| 物理真实性 | 也是**显式辅助**（weld / kinematic），不是纯摩擦抓取；报告 `assisted_grasp=True` | 同样是显式辅助；且比上游更简：不做指面三角几何间隙测量，不做接触 / 摩擦 / 抓取力；只有位置容差 + 夹爪开合判定 |
| 手动 | 上游无「手动抓橙」演示；靠 IK 指令 + `sim.grasp` | 全程手控：1–6 选关节 → J/K 把夹爪移到物件两侧 → 合爪绑定（v3 只有左臂，无需选臂）；或使用任务卡自动演示 |

因此 README / 文案都写「**显式辅助夹持**」，不写「物理抓取」「摩擦夹持」。

> 单臂 API：`__SIM__.grasp(side)` / `release(side)` 传 `'left'` 或省略生效；传 `'right'` 时 `grasp` 返回 `false`、`release` 返回 `null`（`sim.grasp='right'` 也会走 `robot.grasp` → `tryAttach('right')` → `false`）。内部 `heldBy` 只有 `{ left: null | {…} }`；`state().holding` 来自 robot 遥测，元素带 `{ side: 'left', name }`。

---

## 6. FPV 校正

旧 FPV 机位是虚构的「塔顶前置相机」：高度 1.085 m、俯 −9°、FOV 64°。本版改成 URDF 里 D435 的真实光学位，并随 lift 平移。

| 项 | v1（旧） | v2（校正后） | 依据 |
|---|---|---|---|
| 局部位置 (x 左, y 上, z 前) | (0, 1.085, 0.10) | **(0, 0.7075, 0.172)**（home，lift = 0） | `camera_fixed` + `camera_optical_joint` 的 FK：base → camera_mount (0.0201, 0, 0.01) → camera_fixed (0.0455777, 0, 0.2323223) → optical `−π/2, 0, −π/2` ⇒ URDF (0.1720, 0, 0.7075) |
| 随 lift | 固定（相机不随 lift） | **y = 0.7075 + lift**：−0.23595 → **0.4715 m**；+0.36405 → **1.0715 m** | 相机挂在 shoulder_beam 上，随 `lift_carriage_link` 移动 |
| 俯仰 | −9° | **−45°**（`pitchDeg −45`，光轴前下 45°） | `camera_fixed` rpy pitch `+0.7853981634` |
| 垂直视场 | 64° | **58°**（`vfov 58`，640×480） | **归档假设**：按参考页截图比例推得，**不是上游实测**；上游未给（§2.4） |
| 前视距离 | 2.0 m | 2.0 m（`lookDistance 2.0`） | 构视图用（非传感器参数） |
| API / 入口 | 内部变量 `FPV_RIG` | `FPV_RIG = {x:0, z:0.172, yBase:0.7075, pitchDeg:−45, fov:58, vfov:58, lookDistance:2.0, width:640, height:480}`；`__SIM__.fpvRig()` 动态返回 `{x:0, y:0.7075+lift, z:0.172, pitchDeg:−45, vfov:58, lookDistance:2.0, width:640, height:480}`；`state().fpv` 另含 `{fov, world, look}`；`?view=fpv`、顶部 03 按钮 | `assets/leneo/robot_model.json → fpv`；HUD `#fpvSpec` 是**静态**文案「LENEO L–01 · CAM H 0.71 M · −45° · 58° VFOV」（不随 lift 改写）；`?view=fpv` 的朝向 / 位置按 `state()` / camera 实测 |
| 世界变换 | robot 位置 + yaw 旋转 | `pos = robotPos + R(yaw)·(0, 0.7075 + lift, 0.172)`；`dir = (sin yaw·cos p, sin p, cos yaw·cos p)`，p = −45° | QA C02 断言（与 `state().camera` 对拍） |
| 画面 | 深度相机取景框 + 虚拟扫描线 | 同一取景框 chrome（`#fpvHud`）；**不是** RGB / 深度图，只是从真实光学位渲染的三维视野；腕相机无画面 | HUD 文案 `机载前向深度相机 · 取景随升降` |

- 「相机高度 1.085 / fov 64 / −9°」已从代码、HUD、README 删除；`?view=car` 仅作为落到 `fpv` 的旧链接别名保留。6 机位里 `03` 仍是 FPV；`04` 在 v2 是双臂工位、**v3 为单臂工位**（仍用同一动态工位相机：fov 42、`WORK_CAM_POOL` 32 个候选、左 / 左前权重略高；标题 `SINGLE ARM · SO-101 ×1`），不是 v1 的旧单臂机位。FPV 仍是前向 D435 光学位，不是腕相机；v3 右腕相机结构已裁、左腕保留，FPV 不受影响。
- 升降时 FPV 高度精确跟 `lift_joint` 平移（+0.364 m 行至 1.07 m 量级），水平位置 / yaw 仍跟 robot。

---

## 7. 来源、许可与复现

### 7.1 上游引用（均访问于 2026-12-24，`main` @ `f43deb8`）

| 用途 | 上游文件 |
|---|---|
| 项目说明、许可、配置依据 | [`README.md`](https://github.com/llros007/leneo/blob/main/README.md) · [`LICENSE`](https://github.com/llros007/leneo/blob/main/LICENSE) · [`NOTICE`](https://github.com/llros007/leneo/blob/main/NOTICE) |
| 仿真说明（59 s、辅助夹持、键位、默认速度、腕相机等） | [`simulation/README.md`](https://github.com/llros007/leneo/blob/main/simulation/README.md) |
| 资产来源 / 第三方许可 | [`simulation/ASSETS.md`](https://github.com/llros007/leneo/blob/main/simulation/ASSETS.md) · [`simulation/assets/leneo_description/LICENSES.md`](https://github.com/llros007/leneo/blob/main/simulation/assets/leneo_description/LICENSES.md) · [`sources/SO101_LICENSE.txt`](https://github.com/llros007/leneo/blob/main/simulation/assets/leneo_description/sources/SO101_LICENSE.txt) |
| 机器人定义（唯一运动学/限位/home 来源） | [`urdf/leneo.urdf`](https://github.com/llros007/leneo/blob/main/simulation/assets/leneo_description/urdf/leneo.urdf) · [`config/home_positions.json`](https://github.com/llros007/leneo/blob/main/simulation/assets/leneo_description/config/home_positions.json) · [`config/model_parameters.json`](https://github.com/llros007/leneo/blob/main/simulation/assets/leneo_description/config/model_parameters.json) · [`config/lift_full600_geometry.json`](https://github.com/llros007/leneo/blob/main/simulation/assets/leneo_description/config/lift_full600_geometry.json) · [`config/so101_direct_mount.json`](https://github.com/llros007/leneo/blob/main/simulation/assets/leneo_description/config/so101_direct_mount.json) · [`config/wrist_cameras.json`](https://github.com/llros007/leneo/blob/main/simulation/assets/leneo_description/config/wrist_cameras.json) · [`config/reference_appearance.json`](https://github.com/llros007/leneo/blob/main/simulation/assets/leneo_description/config/reference_appearance.json) |
| 键位 / 操控语义 | [`simulation/common/control.py`](https://github.com/llros007/leneo/blob/main/simulation/common/control.py) · [`simulation/mujoco/window.py`](https://github.com/llros007/leneo/blob/main/simulation/mujoco/window.py) |
| 自动演示 / IK / 橙子布局 / 导演相机 | [`simulation/common/pick_orange.py`](https://github.com/llros007/leneo/blob/main/simulation/common/pick_orange.py) · [`simulation/common/robot_ik.py`](https://github.com/llros007/leneo/blob/main/simulation/common/robot_ik.py) · [`simulation/common/orange_layout.py`](https://github.com/llros007/leneo/blob/main/simulation/common/orange_layout.py) · [`simulation/common/demo_camera.py`](https://github.com/llros007/leneo/blob/main/simulation/common/demo_camera.py) |
| SO-101 原始上游 | [TheRobotStudio/SO-ARM100](https://github.com/TheRobotStudio/SO-ARM100) · [Simulation/SO101](https://github.com/TheRobotStudio/SO-ARM100/tree/main/Simulation/SO101)（Apache-2.0，LeNeo 使用的版本 2026-09-24） |
| 腕相机参考 | MuJoCo Menagerie `robotstudio_so101`（The Robot Studio；Menagerie SO101 描述由 I2RT Robotics 整理，Apache-2.0） |

### 7.2 本仓库内的证据与许可文件

- [`reference/leneo/`](../reference/leneo/)：4 张官方参考图、`simulation_README.md`（上游 `simulation/README.md`）、`LICENSE`、`NOTICE`。
- [`reference/leneo/UPSTREAM.md`](../reference/leneo/UPSTREAM.md)：归档清单、来源、SHA-256、未归档内容。
- [`reference/leneo/upstream/`](../reference/leneo/upstream/)：`ASSETS.md`、`LICENSES.md`、`SO101_MATCHING_README.md`、`SO101_LICENSE.txt`；`leneo_description/{urdf/leneo.urdf, config/*.json, README.md}`（从 `main@f43deb8` 逐字节复制，哈希见 UPSTREAM.md）。
- [`reference/wall_colors/`](../reference/wall_colors/)：11 张 Pexels 现实室内参考照片（`ref01…ref11`）、[`SOURCES.md`](../reference/wall_colors/SOURCES.md)（逐张作者 / 来源页 / 许可 / 下载日期 / 取样角色）、[`metrics.json`](../reference/wall_colors/metrics.json)（墙面采样目标区间 + 六机位 before / after 读数）；取景 / 量测 / 校准脚本在 [`tools/_color/`](../tools/_color/)，结论与参数清单见 [`docs/color_calibration.md`](color_calibration.md)。
- [`reference/wall_colors/evidence/`](../reference/wall_colors/evidence/)：无 HUD raw 证据帧（before / after 各 6 张 + r1–r3 迭代帧 15 张）、单视角对比条（`compare/`）、ROI 预览（`roi/`）与 r1–r3 中间 metrics；[`calibration_before_after.jpg`](../reference/wall_colors/calibration_before_after.jpg) 是六视角 ×（校准前 raw / 校准后 raw / 校准后 HUD）的对比总览。
- 许可声明、Apache-2.0 §4 修改说明、SO-101 / SO-ARM100 / Menagerie 署名：[`THIRD_PARTY_NOTICES.md`](../THIRD_PARTY_NOTICES.md)。
- 运行时派生几何：[`assets/leneo/robot_meshes.bin`](../assets/leneo/robot_meshes.bin)、[`assets/leneo/robot_meshes.json`](../assets/leneo/robot_meshes.json)、[`assets/leneo/robot_model.json`](../assets/leneo/robot_model.json)。

### 7.3 复现

```powershell
# 1) 从上游完整 checkout 重新生成派生几何（Python 3 + numpy）
python tools\build_leneo_meshes.py --src D:\path\to\leneo --out assets\leneo
#    --cell-mm 1.5 --angle 42 可调；需要 <src>\meshes\{cad,so101}\*.stl 与
#    <src>\simulation\assets\leneo_description\{urdf/leneo.urdf,config\*.json}

# 2) 现实墙色：下载参考照（可选；仓库已带 11 张）→ 量测参考照 → 采 raw → 重拍六图 → 量测渲染 → 量测二级表面 → 对比图
#    在 robot_home_sim 根目录执行；完整命令、默认路径与 before 基线说明见 docs\color_calibration.md §8
python tools\_color\fetch_refs.py
python tools\_color\measure_refs.py
python tools\_color\capture.py --views overview,living,fpv,arm,bins,sunset --mode raw --tag after --out reference\wall_colors\evidence\raw
python tools\shoot.py
python tools\_color\measure_render.py --tag after --raw reference/wall_colors/evidence/raw --shots screenshots
python tools\_color\measure_secondary.py
python tools\_color\make_compare.py

# 3) 启动静态服务器后跑 v3 回归（以 tools\test_report.txt 为准）
node server.mjs 8787
python tools\test_leneo.py
```

- 派生资产的检查：`robot_meshes.json` 的 `tris` = 71,288、`bytes` = 1,131,822、46 条 `meshes`；`robot_model.json`（上游原样）的 38 links / 37 joints、`lift_joint.limit`、`gripper.limit`、`fpv` 与 §2–§3 一致；运行时 `window.__SIM__.model` 是裁剪后的 **26 links / 25 joints / 51 个 visual 实例 / `arms ['left']`**。
- **注意**：`reference/leneo/upstream/` 不含 STL / OBJ 源网格，重建需自行取上游完整仓库；上游后续提交不在 `f43deb8` 快照范围。

---

## 8. 已知差异与未做

1. **不是物理仿真**：没有 MuJoCo / Isaac、刚体动力学、接触 / 摩擦、500 Hz 接触求解、重力 / 惯性 / 电机动力学；底盘是运动学差速，手臂是限位 + 速率钳制的 FK / IK。不能用于验证负载、稳定性或抓取力。
2. **夹持比上游更简**：显式绑定靠「夹爪闭合 + 物件在指间容差」；不做上游那样的两指相对 / 指面间隙 < 4 mm 几何测量；没有纯摩擦抓取。上游自身也是辅助夹持（weld / kinematic），不是纯物理抓取。
3. **无臂碰撞**：单臂与塔、家具 / 门框 / 电梯壁均无碰撞检查（v3 只有一只臂，不存在臂–臂）；只有底盘包络与场景碰撞体（以及可拾取物的软停）在约束移动。请按 README 的路线手动 / 自动演示，随意大范围挥臂可能穿模。
4. **几何简化**：1.5 mm 聚类 + 42° 法线；小孔 / 螺纹 / 倒角可能消失；前轮胎是程序化近似（非上游 13 MB OBJ）；`tower_link__steel.obj` 缺失跳过；`meshes/collision` 未用。
5. **材质与色彩近似**：12 类键 + PBR 近似；PP 半透是 alpha 近似（0.94 / 检查 0.24），不是物理 SSS；没有烘焙官方 PBR 贴图（上游也未随仓库附带完整纹理）。v3 的墙面 / 天花 albedo、木纹贴图、practical 光、环境光与动态半球光按 11 张 Pexels 现实照片的墙面 / 地板采样校准（见 [`color_calibration.md`](color_calibration.md)），但仍是**显示参考的近似**：不是分光光度测量，也不是对照片的逐像素复刻；验收带是为排除冷灰白 / 过黄 / 过饱和而设的区间（见 §8 第 13 条）。
6. **D435 FOV / 内参未标定**：58° 垂直 FOV、640×480 是归档假设（按参考页截图比例推得，**不是上游实测**）；`camera_optical` 位姿来自 CAD 镜头圆柱；FPV 不是深度数据流。腕相机只有结构件，没有画面（fovy 61° 仅参考）。
7. **演示场景不同**：上游厨房 / 橙子 / 台面坐标不用于网页；网页的 TASK 01 按东边套（v4，真实住宅朝向）布局重排（左臂自动演示），TASK 02（电梯 + 分类桶）是网页新增的**手动任务**，上游无对应。
8. **未移植 / 主动放弃的上游能力**：`--command-file` 速度文件、`--quality full`、MuJoCo / Isaac 全套、DemoCamera 的自动切镜、`wrist_cameras` 图像流、上游的双臂整机与双臂同时控制（v3 主动裁掉右 SO-101 链，属有意差异，见第 12 条）、上游的现代厨房 / 橙子 / 客厅资产、JSON 报告输出。上游硬件支持单臂 / 双臂两种配置，但本仓库未使用上游任何单臂专用控制代码或单臂场景。
9. **未标定 / 未验证**：上游 `model_parameters.json` 中的质量估算与 effort / velocity 全部是 engineering starting values；本仓库只做运动学 / 视觉复现，`robot_model.json` 不含 `mass` / `inertial` 字段，不读取也不给出单臂整机质量。`lift_full600_geometry.json` 只验证折叠臂姿态 600 mm 平移的几何干涉，不是端限或全臂展认证；`so101_direct_mount.json` 明示未验证额定负载 / 全关节扫描；所有数字都不能当作真机规格或安全保证。
10. **网页交互差异**：Esc 只停机 / 回总览，不关页面；机位只能点顶部按钮或 `?view=` / `setView`；浏览器窗口失焦 / 页面隐藏会清空按键（`src/main.js` L1008–1009），没有上游那种显式停车逻辑；`V` 跟随用网页 OrbitControls 的目标实现，不读取 MuJoCo 的 `qpos` 相机；没有 `B` 重置视角 / 中键平移。TASK 02 无自动演示（`startDemo(2)` 返回 `false`）。
11. **存档**：v1 旧单臂（旧键位 / 5-DOF）与 v2 双臂的测试、报告、截图只在 [`tools/archive/`](../tools/archive/README.md)；当前主线是 **v4 单臂 SO-101 派生 + 现实墙色校准 + 真实住宅照片校准（东边套）**，旧 386 项（v1）与 166 项（v2）结果都不代表本版。
12. **单臂派生局限**：上游官方资产、URDF、硬件图与演示全部是双臂；v3 的「单臂」是本地在 `src/robots.js` 运行时裁掉右 SO-101 链得到的形态（12 joints / 12 links / 18 个 visual 实例；右腕相机与右臂本体不显示；横梁与右侧安装位保留；右轮 / 右万向轮保留），不是上游另发的单臂 CAD，也不宣称通过官方单臂整机认证。只有左臂可动；`Tab` 只提示，`?arm=` 等深链与 `robot.setSide('right')` 恒为左臂，`__SIM__.setSide('right')` / `setMode('rightArm')` / `setDevice('right')` 返回 `false`，`grasp('right')` → `false`、`release('right')` → `null`、`setArmPose('right')` → `null`；`H` 只回左臂 + lift；TASK 01 使用左臂（上游自动演示用右臂，是厨房布局的侧向选择）。
13. **色彩校准局限**：目标是「把画面墙色校准到现实颜色」，依据是 11 张 Pexels 现实室内照（6 张 target、3 张 cool、2 张 warm）中手工圈定的 14 个干净墙面区域的统计，不是对某一间真实房间的复刻。验收带 L 66.5–93.8、a −0.9…4.8、b 0.5…8.0、R/B 0.961…1.142、sat ≤ 0.143；其中 b* 下限刻意从 target 实测的 −3.18 收紧到 +0.5（本项目房间均为傍晚暖光 + 暖白漆，要求微暖方向，排除冷灰白），所以「落入区间」不等于「和某张照片一样」。**权威验收用无 HUD raw 帧**：墙面 ROI 10/12 → 12/12，全画面 guide 3/6 → 6/6（before：fpv / arm 全局因过黄、过饱和、偏暗失败，sunset 因过饱和与高光不足失败）；`screenshots/` 的带 HUD afterShot 只作 informational（未遮挡的 8 块墙 ROI 8/8，整帧不判）。残余偏差：浅橡木地板 a* 偏低（约 1.8–2.2，参考 3.5–6.8）、深胡桃木餐桌仍比参考木桌暖（R:B 1.85 对 1.52）、arm 全局 P50 与 sunset P95 余量很小（.426 对下界 .42、.56 对下界 .55）；室外 bins / sunset 只检查全局白平衡、饱和度、亮度分布与剪切，不套室内墙区间。全部读数、guide 放宽理由与局限见 [`docs/color_calibration.md`](color_calibration.md)；不同显示器、色域、视角 / 曝光设置仍会改变观感，未做 ICC 管理或光谱标定。

---

## 9. 验证与可追溯

| 检查 | 位置 / 命令 | 说明 |
|---|---|---|
| 新版回归 | `python tools\test_leneo.py`（先起 `node server.mjs`）→ [`tools/test_report.txt`](../tools/test_report.txt)、`tools/test_shots/` | v3 自包含脚本（249,129 B，mtime 19:40:24）：A 启动 + 静态结构、B 键位 / 操控（真实键盘 + `stepSim`）、C 机位 / FPV / 单臂动态相机 / 深链、D 任务 E2E（TASK 01 自动演示、TASK 02 手动 / 夹持 / 入桶）、E 交付物 / 证据 / 色准回归 / 文档 / 卫生、F 报告；项数 / 通过数 / FPS / 耗时以报告为准（快照见下） |
| 关键断言 | 测试脚本的 A14–A15 / A30 / A32、B02–B10 / B17–B19、C01–C08、D02–D07、E13b–E13c | 25 joints / 26 links / 51 visual 实例 / 46 unique / 20 links with visuals、无右臂关节；键位速率（0.15 / 0.55 / 0.05 / 0.6）、刹车、升降限位、H 单臂 HOME、Tab 仅提醒、`setSide` 守卫；FPV rig / 相机世界位姿 / `?view=fpv`；TASK 01 30.92 s / 1855 步、橙子在 bar 上 restY 0.805，30 fps 940 步 / 31.33 s；TASK 02 纯手动；after raw 墙面 12/12、全局 6/6 |
| 墙色复核 | `python tools\_color\measure_render.py --no-write --out <临时 JSON>` → [`color_calibration.md`](color_calibration.md) §8 | 只读独立复测最终 raw + `screenshots/`：after raw 墙面 ROI 12/12（overview 3/3、living 6/6、fpv 1/1、arm 2/2）、全局 6/6；afterShot 为 informational（HUD-clean 8/8）；与 `metrics.json` 逐项一致 |
| 交付静帧 | `python tools\shoot.py` → `screenshots/{overview,living,arm,bins,fpv,sunset}.png` | 1600×1000；旧 `car.png` 已删；v3 六图 19:21:21–19:22:09（arm 为 staged 单臂工位，fpv 到 `toPickStand` t=4.6 s） |
| 资产再生成 | `python tools\build_leneo_meshes.py --src … --out assets\leneo` | 46 mesh / 71,288 tris / 1,131,822 B 等数字应复现 |
| 证据兜底 | `reference/leneo/upstream/` + `UPSTREAM.md` 的 SHA-256 | 上游 URDF / config / 许可文本可按哈希核对 |
| 旧版对照 | [`tools/archive/README.md`](../tools/archive/README.md) | v1 归档范围、归档原因（用户要求与 `llros007/leneo` 外形核对、操控 / 结构一样） |

**交付快照（2026-12-24 晚间最终全量，报告见 [`tools/test_report.txt`](../tools/test_report.txt)）**：**194 / 194 PASS**（A 69 · B 46 · C 22 · D 28 · E 29；F 只生成报告、不计入检查项数），0 FAIL，0 SKIP，exit 0，耗时**约 51–52 s**；Chrome 159.0.8154.113 · ANGLE (Intel Graphics D3D11) · 1600×1000 headless；启动约 7 s；真实 rAF 约 117 fps（仅记录不设阈值；准确读数以报告为准）；`calls 218 / tris 1,250,703`（geometries 200 / textures 57）；pageerror / console error / requestfailed / warning 0；`tools/test_shots/` 16 张证据图（A 1 + B 3 + C 7 = 六机位 + `C_view_arm_lift`；D 5）。被测版本：`index.html` 18:42:00、`styles.css` 18:51:29、`src/main.js` 18:46:10、`src/robots.js` 18:41:10；screenshots 六图 19:21:21–19:22:09；`metrics.json` 19:36:19（`viewsUpdatedAt` 19:36:18）。脚本 249,129 B，mtime 19:40:24。这是一次机器上的现场读数，重跑会变；报告顶部的运行时间、耗时与交付索引（大小 / mtime）以生成当时的盘面为准。

> 说明：`tools/test_report.txt` 与 `tools/test_shots/`（16 张）由 QA 在文档定稿后的最终全量重跑生成，即上述快照；若文档中的描述与报告不一致，以报告与实现为准，并回改本文档。脚本支持 `--only A,B`、`--no-shots`、`--probe`、`--headed`、`--url` / `--report` / `--out` / `--timeout`；重跑会覆盖报告与证据图。
