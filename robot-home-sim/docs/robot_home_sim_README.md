# HABITAT / 04 — 虹缤之都 · 缤潮户型 115 m² · 东边套（4室2厅2卫 · 真实住宅照片校准 v4 / 单文件操控 v5）· LENEO L–01 单臂移动操作机

**LeNeo 官方单臂 SO-101 配置（裁掉右臂的派生）· 真实住宅照片校准版（v4 东边套 / 原 v3 现实墙色校准保留）。** 一间 115 m² 的四室两厅两卫公寓（东边套，按用户实拍的客餐厅照片校正朝向与软装）、一台按 **LeNeo 官方简化网格 + URDF 关节链**装配的 LENEO L–01 **单臂**移动操作机（只装左侧一只 6-DOF SO-101：上游双臂资产原样保留，载入时裁掉整条右臂链）、一部直通 1F 街角垃圾分类点的私家电梯 —— 全部跑在浏览器里的 three.js 实时场景。v3 找了现实室内照片、量测真实墙面的颜色，把六个机位的墙色 / 白平衡 / 整体色彩校准到现实可解释的范围（见「现实墙色参考与画面色彩校准」）；**v4 进一步按业主上传的真实住宅客餐厅照片，把整套户型从 v3 的“西边套镜像”还原为真实朝向的东边套**：取消全局 X 镜像，地面改浅灰大理石大砖，客厅/餐厅/厨房/窗景/顶面灯槽/线性管灯吊灯/沙发/茶几/电视墙烟熏石/青铜 console/椭圆大理石餐桌全部按照片重建，光照改为中性偏暖的阴天白天（见「v4 真实住宅照片校准」）。场景几何、贴图与 UI 为本项目原创程序化生成；机器人几何为 LeNeo 官方网格的简化派生（Apache-2.0，见「资产与来源」）；**运行时无任何外链**。

![总览剖面：虹缤之都 · 缤潮户型 · 东边套与 LENEO L–01 单臂移动操作机](screenshots/overview.png)

> 六机位 1600×1000 静帧在 [`screenshots/`](screenshots/)：`overview` · `living` · `fpv` · `arm` · `bins` · `sunset`（v4 场景留档；v5 界面只保留其中 3 个机位，见下）。`node server.mjs` 后打开 <http://127.0.0.1:8787>。与上游 LeNeo 的逐项对照见 [`docs/leneo_parity.md`](docs/leneo_parity.md)；墙色参考与校准见 [`docs/color_calibration.md`](docs/color_calibration.md)。

---

## v5 当前版本（单文件交付 · 精简 UI · 默认第一视角 · 驾驶 + 机械臂同控）

v5 在 v4 场景的基础上按演示 / 操控需求改造（**当前 `index.html` 与 `dist/robot_home_sim.html` 逐字节一致，即 v5 单文件**，sha256 见 `tools/test_v5_report.txt`）：

- **单 HTML 交付**：`dist/robot_home_sim.html`（`index.html` 同内容，≈2.58 MB）内联全部 CSS / JS / three.js 与机器人模型 / 网格（`window.__LENEO_EMBED__`），**零外链**，`file://` 双击即可离线运行；仍可 `node server.mjs` 在 8787 提供服务。构建脚本 `tools/build_single.mjs`（esbuild，模板 `index.dev.html` → `index.html` + `dist/`）。
- **UI 精简**：删除左上品牌块 `.brand` 与 `#caption` 文案；视图 tab 只保留 **`01 总览` / `02 第一视角` / `03 垃圾点`**（删除 `02 客厅 / 04 单臂 / 06 黄昏`）；右上环境面板缩为一行 `.env-mini`；左下 dock 的按键说明折叠进 `按键说明`（`<details id="keys-fold">`）；遥测面板的 `J1–J6` 关节列表折叠进 `<details id="joints-fold">`——默认不占位，需要时点开。
- **默认进入第一视角**：无 `?view=` 参数时直接落到 `fpv`（机载前向相机 + FPV HUD，不剖视）。
- **速度 ×3 / ×5**：`LINEAR 0.15→0.45 m/s`、`ANGULAR 0.55→1.65 rad/s`、`LIFT_RATE 0.05→0.25 m/s`、`ARM_RATE 0.6→1.8 rad/s`（实时导出在 `__SIM__.spec`）；`R/F` 单步仍为 ±0.01 m。
- **驾驶 + 机械臂同控**：底盘键与关节键解耦，可一边开一边摆臂（例如按住 `W` 前进同时按 `J` 转当前关节）；`Space` 刹停底盘与升降，关节仍可继续动作；`1–6` 只选关节不切机位；`H / V / C / R / F` 为即时键。
- **TASK 02 路线**：确定性 34 动作路线仿真耗时 **75.5 s**（`tools/test_v5.py` D01–D03，< 180 s 要求）。
- **回归测试**：`tools/test_v5.py`（**29/29 PASS**，报告 `tools/test_v5_report.txt`）；v4 及更早的旧测试 / 报告归档在 [`tools/archive/`](tools/archive/)（`test_leneo.py → test_leneo_v4.py`、`test_report.txt → test_report_v4.txt`）。
- **不变**：v4 的东边套布局 / 软装 / 光照 / 机器人 / 电梯状态机 / 四色桶与入桶判定 / TASK 01 自动演示逻辑全部保留。

> 下文 v4 章节里的旧速度（0.15 / 0.55 / 0.05 / 0.6）、六机位按钮与旧测试命令为历史记录；**当前值以本节、键位表与 `tools/test_v5_report.txt` 为准**。

---

## v4 真实住宅照片校准（东边套 + 客餐厅视觉重建）

业主提供了自家客厅 / 餐厅的手机实拍竖图（`reference/user_home/ref_user_living_dining.jpg`，原图左右镜像，已还原为真实朝向并保留未翻转副本）。v4 以照片为对照做了以下校正：

- **朝向还原**：照片是东边套 —— 面朝北侧落地窗时电视墙在左、餐桌 / 厨房在右。v3 的 `MirrorRoot_WestUnit`（`scale.x = −1`）整体取消，`mirrorRoot` 变为恒等组 `Root_EastUnit`；逻辑坐标全部回到原始东边套画法（`docs/layout_115.md`）。文字贴图不再预翻，碰撞体 / 街景碰撞体不再取反。
- **地面与顶面**：客餐厅由浅橡木地板改为浅灰 / 暖灰大板**大理石地砖**（`T.marbleFloor` / `M.floorMarble`，0.80 m 砖缝）；顶面保留白色平顶并在四周边沿加 **0.30 m 跌级 + 暖白 LED 灯槽线光**（`ceilingGroup` 内，剖视时随顶面隐藏）。
- **客厅**：燕麦色皮直排沙发（分座垫 + 白毛绒长枕 / 赭锈丝绒枕 / 米色枕）；沙发南端新增**青铜拉丝 console 台**（圆盘罩台灯、深棕托盘 + 双瓶、白封面书）；椭圆洞石茶几改**白色灰脉大理石双圆台面 + 古铜鼓形底座**（花艺、茶具托盘、小摆件）；**烟熏石纹电视墙大板 + 古铜细边 + 低柜灯带**；窗下通长**飘窗坐凳**（米灰软垫分段 + 灰褐前脸）、左角小边柜、窗前深古铜小方几（黑色时钟摆件）；落地纱帘 / 灰褐窗帘；象牙底灰褐抽象笔触纹地毯。
- **餐厅**：胡桃木长方桌改**椭圆跑道形白底灰脉大理石台面 + 深古铜 / 胡桃大圆柱鼓形底座**；桌面上餐盘 / 折巾 / 刀叉 / 高脚杯 / 白锥蜡烛 / 花艺 / 近端镜面银球 / 桌旗；**黄铜圆盘天花座 + 细吊丝 + 水平线性暖白管灯**替换三只玻璃球吊灯；餐椅改米灰弧形软包 + 细锥腿。
- **厨房**：深咖 / 炭褐柜体 + 黑色台面 / 背板 + 黑色嵌入式电器，暖米灰墙，浅色吊柜，小黄铜吊灯（均为程序化几何 / 贴图）。
- **窗外**：改为 4F 屋顶露台近景（灰瓷砖铺地 + 左侧金属框架光伏板阵列 + 女儿墙 + 栏板）→ 绿化带 / 行道树 → 灰白 / 米灰现代住宅楼群 → 远处城市与灰蓝阴天天空（`outdoor.js` 的 `T.towersDay`、白天天空穹顶）。
- **光照**：从 v3 的傍晚强暖 GOLDEN HOUR 改为 **中性偏暖的阴天白天**：`world.js` 天空 / 半球光 / 补光 / 日光参数与 `lightbake.js` 的 `skyColors`、`ambBase`、曝光（0.80）同步调整；点光改为暖白。
- **机位与文案**：`VIEWS.living` 重设为**业主照片构图**（fov 68，位于沙发南端 console 后 x 1.08 / z 1.18、眼高 1.56，向北望）；`overview / bins / sunset` 机位随东边套取反；`CAPTIONS` 与 `index.html` meta 改为白天 / 真实住宅叙述。
- **不变的部分**：机器人（单臂 SO-101 · 左装）、TASK 01 轨迹 / 时序（30.92 s / 1855 步）、电梯状态机、四色桶逻辑、碰撞体与可拾取物落点（仅随东边套取符号）均与 v3 相同；当时的 `test_leneo.py`（现归档为 `tools/archive/test_leneo_v4.py`）的期望坐标 / 机位 / FPV 位姿同步更新。

> 对照素材：`reference/user_home/`（业主照片原图 + 还原朝向版本 + 说明）。v4 仍为程序化 three.js 场景，目标是「布局 / 家具 / 材质 / 光线与照片足够相似」，不是照片级 1:1 重建；照片不参与运行时加载。

---

## 这一版改了什么（v2 双臂 → v3 单臂 + 现实墙色校准）

| 面 | v2（双臂，已归档） | v3（当前） |
|---|---|---|
| 机器人 | LeNeo 官方**双臂** SO-101：两条 6 关节臂 + 白色 PP 塔罩 + 铝横梁 + D435 立柱 + 前驱差速轮 + 后万向轮；38 links / 37 joints / 69 个 link-visual 实例（46 个唯一 mesh 资产） | **LeNeo 官方单臂 SO-101（只装左臂）**：上游 dual-arm 资产原样入库，载入时**裁掉整条右 SO-101 链**（右臂 9 + 右腕相机 3 = 12 joints、12 links、18 个 visual 实例）→ **25 joints / 26 links / 51 个 visual mesh 实例**（46 个唯一官方 mesh 资产一个不少；20 links 有视觉件、6 links 为空）；保留横梁、左臂、底盘右轮与右万向轮（6 个轮 / 脚轮实例），右肩上只剩横梁安装位 |
| 运动学 | 官方 URDF 关节链 FK、限位、HOME；TASK 01 的 5 个抓放路点为离线 IK 解（[`src/leneo_demo.js`](src/leneo_demo.js)） | **不变，只用左臂**：左臂 6 关节的限位 / HOME / 速率 / IK 路点与 v2 相同；`model.arms = ['left']`，TASK 01 时序、步数与终态不变 |
| 升降 | 同一行程 **0.60 m**（`−0.23595…+0.36405 m`），`lift_joint` 沿 URDF 轴移动横梁 + 双臂 + 相机 | 不变；`lift_joint` 移动横梁 + **单臂** + 相机 |
| 操控 | LeNeo `control.py` / `window.py` 直控键位：WASD/方向、Space、Q/E、R/F、**Tab 选臂**、1–6 选关节、J/K、H、V、C、Esc | 键位全部不变（WASD/方向、Space、Q/E、R/F、1–6、J/K、H、V、C、Esc）；**`Tab` 不再切臂**：只弹「单臂配置 · 只有 1 只 SO-101 机械臂（左装），无需切换」toast，不写键、不改状态。`?arm=right` 等旧参数与 `setSide('right')` 一律无效（恒左臂） |
| 夹持 | 显式辅助夹持：夹爪合到阈值以下 + 指间容差 → 绑定；张开到阈值 → 释放（无摩擦 / 无力矩仿真） | 不变；只有左臂可夹持（`grasp('right')` / `setArmPose('right', …)` 无效），自动演示与手动路径都走左臂 |
| FPV | D435 光学位 `(0, 0.7075 + lift, 0.172)`、俯 **−45°**、vfov **58°**（**归档假设**，见下）；随升降刚性移动 | 不变；左腕相机结构件保留、右腕相机随右臂链裁掉（不改变 FPV 机位） |
| 任务 | **TASK 01** 橙子→餐桌：自动演示（`runTask(1)` 实测约 **30.9 s**）；**TASK 02** 厨余袋→1F 绿桶：**纯手动任务**，按钮写「手动任务」，点击 = 重置到 4F 初始 + 提示手动 | **不变**（`runTask(1)` 仍为 30.92 s / 1855 步、橙子终态相同）；TASK 02 仍先 reset 再提示手动 |
| 机位 | **04 = 双臂动态工位相机**（fov 42、自动避障 + 平滑）；06 黄昏固定氛围；03/04 无 caption | **04 = 单臂工位相机**（同一动态评分 / 避障 + fov 42，构图按左臂 + 橙子取景）；其余五机位不变；六图按 v3 重拍 |
| 色彩（新） | 沿用 v1 的「look」调色：中性白墙、暖白日照、局部暖光池；墙色未对照现实照片 | **现实墙色校准**：11 张 Pexels 许可的现实室内照 → 量墙面 sRGB / CIELAB 目标区间 → 调墙 / 顶 albedo、木纹贴图、practical 灯、环境光 / 动态半球光、黄昏板；无 HUD raw 墙面 ROI **10/12 → 12/12**、全画面 guide **3/6 → 6/6**；六机位重拍并复核（[`docs/color_calibration.md`](docs/color_calibration.md)） |
| 场景 / 渲染 | 西边套镜像、PBR、CPU 顶点光烘焙、电梯、四色桶 | 户型 / 电梯 / 四色桶 / 烘焙管线沿用；v3 只改单臂与全画面色彩；**v4 取消 X 镜像（东边套）并按真实住宅照片重建客餐厅软装 / 地面 / 灯槽 / 窗景 / 光照**；旧 v1 / v2 回归资产在 [`tools/archive/`](tools/archive/README.md) |

> v1 是自绘单臂 5-DOF 旧键位版（已归档）；v2 是 LeNeo 双臂对齐版（测试 / 报告 / 截图归档在 `tools/archive/v2_dual_arm/`）；v3 = LeNeo 单臂派生 + 墙色校准；**v4 当前** = 在 v3 基础上按业主真实住宅照片校正为东边套（取消左右镜像）并重建视觉。对照范围、保留与省略的逐项清单、以及和上游的差异，见 [`docs/leneo_parity.md`](docs/leneo_parity.md)。

---

## 快速开始

```powershell
cd D:\project_ai\robot_home_sim
node server.mjs            # 或: npm start
# 打开 http://127.0.0.1:8787
```

- 需要 **Node 18+**。**不需要 `npm install`**：three.js r188 的 `build/` 与 `addons/` 已在 `vendor/three/`，`index.html` 用 import map 指向本地。
- `node server.mjs 9000` 换端口（也可用 `PORT` / `HOST` 环境变量，默认只监听 `127.0.0.1`）；只做只读静态文件服务。
- 面向桌面宽屏（16:10 基准，1600×1000 出图）。进入后等加载进度条走完（装配 51 个 visual mesh 实例 → CPU 烘焙光影 → 首帧）；点一下画面可确保键盘焦点。
- 回归测试 / 出图需要 Python 3 + `playwright` + 本机 Chrome；脚本顶部的 `CHROME` 默认 `C:\Program Files\Google\Chrome\Application\chrome.exe`，换机器改这一行即可。

### URL 参数

| 参数 | 作用 |
|---|---|
| `?view=overview\|fpv\|bins` | 直达机位（`01 总览` / `02 第一视角` / `03 垃圾点`）；**缺省或非法值 → `fpv`（v5 默认第一视角）** |
| `?view=car` | **旧链接别名**，落到 `fpv`（第一视角） |
| `?arm=right`、`?arm=rightArm`、`?arm=armR` | **单臂版无效兼容参数**：不论传什么（包括 `right`）都仍是左臂（`__SIM__.setSide('right')` 返回 `false`、no-op；`robot.setSide('right')` 不切换并返回 `'left'`；也没有右臂可显示） |
| `?mode=right`、`?device=right` | 旧「选臂」别名，**同样无效**：只作旧链接兼容，任何值都落到左臂（`?mode=drive\|left`、`?device=car` 也一样） |

### 命令

```powershell
python tools\test_v5.py                   # v5 回归 29 项（单文件/精简 UI/默认 FPV/速度/同控/TASK 02 路线/演示服务），报告写入 tools\test_v5_report.txt
python tools\test_v5.py --no-route        # 跳过 TASK 02 确定性路线（更快）
python tools\test_v5.py --file            # 用 file:// 直接打开单文件 index.html（离线校验）
python tools\test_v5.py --url http://127.0.0.1:8787/
python tools\shoot.py                     # 重拍六张 1600×1000 静帧到 screenshots/
python tools\shoot.py --views fpv,bins --out screenshots
```

`test_v5.py` 另有 `--url`、`--report`（默认 `tools/test_v5_report.txt`）等参数；数字不写死，最近一次回归 / 通过数 / 哈希 / 耗时以报告为准。**旧 v4 测试（194 项）已归档**：`tools\archive\test_leneo_v4.py` / `test_report_v4.txt`，不要再用旧报告里的读数对照 v5。

---

## 操作

### 键位表（按物理 `e.code` 识别）

| 键 | 作用 | 行为细节 |
|---|---|---|
| `W` / `S`（或 `↑` / `↓`） | 底盘前进 / 后退 | 按住 **±0.45 m/s**；松键即停；可与 A/D、J/K、Q/E 同时按（边走边转、边开边动臂） |
| `A` / `D`（或 `←` / `→`） | 左转 / 右转 | **±1.65 rad/s**；A = 左转 = yaw 增；第一视角里画面随 yaw 同步转 |
| `Space` | 刹车 | 按住期间底盘线速度 / 角速度与升降为 0；**关节 J/K 仍可继续动作**（v5 驾驶与机械臂解耦）；`halted` 仍锁住全部 |
| `Q` / `R` | 升（朝 +0.36405 m 上限） | 按住 **+0.25 m/s**；`R` 按下瞬间**另加 +0.01 m** 步进，按住后继续匀速升（`F` 同理向下） |
| `E` / `F` | 降（朝 −0.23595 m 下限） | 按住 **−0.25 m/s**；`F` 按下瞬间另加 −0.01 m 步进；到限位钳制 |
| `1`–`6` | 选关节 J1–J6 | `shoulder_pan / shoulder_lift / elbow_flex / wrist_flex / wrist_roll / gripper`；**不切机位** |
| `J` / `K` | 转「所选关节」（唯一一只左臂） | `J` = **+1.8 rad/s**、`K` = **−1.8 rad/s**；对夹爪（J6）`J` 是张开、`K` 是闭合；每个关节按 URDF 限位钳制；可与 WASD 同按 |
| `H` | 折叠 HOME | **单臂** 6 个关节目标 → HOME（夹爪回 1.5708）、lift 目标 → 0、底盘停；**不改**机器人位置与机位 |
| `V` | 跟随 | 切到 `01 总览` 并开启 follow：相机保持当前偏移，track target 每帧移到机器人甲板上方 0.5 m；鼠标拖拽 / 滚轮或再按 `V` 取消 |
| `C` | 透视罩 | 机器人白色 PP 罩 alpha **0.94 ↔ 0.24**（`inspect`）；view 不变 |
| `Esc` | 急停 | 清空按键、`halted = true`、单臂关节与 lift 的目标冻结在当前值、底盘刹停、停止演示、回 `01 总览`；**不关页面**。之后按任一操作键解除 `halted`，重新接管 |

> **`Tab` 不再切臂**：单臂配置只有 1 只 SO-101（左装）。按 `Tab`（或 `__SIM__.setKey('Tab')` / `pressKey('Tab')`）只会弹一条约 1.7 s 的 toast「单臂配置 · 只有 1 只 SO-101 机械臂（左装），无需切换」，不加入按键表、不改 `side`、不打断演示、不切机位；圆盘上只有一个「单臂 SO-101」页签（`#arm-left`），没有 `#arm-right`。

**鼠标 / 机位**

- 顶部 3 个按钮（v5）：`01 总览` / `02 第一视角`（默认） / `03 垃圾点`；也支持 `?view=` 与 `__SIM__.setView(name)`。
- **左键拖动旋转、滚轮缩放**：只在可环绕机位（`01 总览`、`03 垃圾点`）。**右键平移**只在 `01 总览`。`02 第一视角` 是刚性机载视角，不能拖。
- 拖动 / 滚轮会取消 `V` follow。浏览器失焦或切到后台会清空按键。
- 运动都是「按住即动、松开即停」；底盘没有加减速惯性，也没有撞墙回弹。撞到静态体时被挡住并停住（`state().robot.movingBlocked`），可以转向绕开；地面可拾取物另有软停，底盘不会碾过去。

**已取消的 v1 键位**（不要按旧文档操作）：`T` / `G` / `PgUp` / `PgDn` 升降、`Backspace` 复位、`R` 回起点（现在 `R` 是升）、`Shift` 加速、`Z` / `X` 腕滚转、`Space` 辅助夹持；`1`–`6` 切机位、`C` 循环机位、`Tab` 切模式、设备卡与「自动上下文」；`?mode=drive|left` 模式切换。旧链接兼容只剩 `?view=car` → `fpv`，以及 v3 里已无效果的选臂参数（见上，恒左臂）。

### 手动夹持（显式辅助，不是摩擦抓取）

- **抓**：开到物件旁 → `1`–`6` 选关节、`J`/`K` 摆臂（只有左臂一只，无需选臂），让夹爪（J6）合拢。当左臂夹爪角 `< 0.92 rad`，且夹爪锚点在**同楼层**某个可拾取物中心 **`0.05 + 0.45 × 物件半径` m** 容差内时，最近的物件被绑定：HUD 的末端状态变为 `HOLDING · LOCKED`、`PAYLOAD` 显示物件名；物件随夹爪刚性移动（`state().holding`、`state().heldBy`）。
- **放**：`J` 张开夹爪（J6 增大）；一旦 `gripper ≥ 1.00 rad`（`GRIP_RELEASE`）即释放。物件回到当前楼层坐标系，从当前高度按简化重力下落（`vy −= 9.2·dt`）到支撑面：**餐桌 `bar` 台面 0.76 m**（x −3.03…−2.14，z −1.925…0.025）或地面。`restY = 支撑面高度 + 半高`，落地后 `fall = null`；`supportYAt(x, z)` 可查。
- **API 强制夹持**：`__SIM__.grasp(side)` 在 0.12 m 强制半径内绑定（`TASK 01` 自动演示就用它）；`__SIM__.release(side)` 释放；`side` 传 `'left'` 或省略即左臂，传 `'right'` 无效（`grasp('right')` → `false`，`release('right')` → `null`；单臂版没有右臂）。手动路径用接近阈值自动绑定，不需要按 API。
- **边界**：没有手指-物件接触几何、没有摩擦 / 夹持力模型，也不检查臂-塔、臂-家具碰撞（只有一只左臂，不存在臂-臂碰撞）；持物时升到上限也不会掉。可拾取物共 6 件：

| 物件 | 位置（x, z） | 所在面 | 备注 |
|---|---|---|---|
| 橙子 Orange | (−1.95, −2.72) | 4F 地面 | TASK 01 目标；初始在 `PICK ZONE` 贴花上 |
| 牛皮纸包裹 Parcel | (−1.10, −2.55) | 4F 地面 | 自由玩 |
| 备用电池 Spare cell | (−1.55, −2.95) | 4F 地面 | 自由玩 |
| 黄铜罐 Canister | (−2.38, −0.35) | 餐桌 0.76 m | 自由玩；需先升/伸臂 |
| 传感器模块 Sensor | (−2.38, −0.72) | 餐桌 0.76 m | 自由玩 |
| 厨余垃圾袋 Food waste bag | (−5.05, −1.62) | 4F 厨房地面 | TASK 02 目标 |

> 绑定 / 释放是**位置容差 + 夹爪开合阈值**的确定性判定；判定值（0.92 / 1.00 / 0.05 / 0.45 / 0.12）都导出在 `__SIM__.spec` 或 `robots.js` 中。`H`（HOME）只动目标，不会松开已夹住的物件；`Esc` 急停冻结目标，也不会松开已夹住的物件。

---

## 两条任务

HUD 左侧是 `TASK 01` 与 `TASK 02` 两张任务卡，各自带一个状态标签，取值为 `完成 ✓ · DONE` / `搬运中 · IN TRANSIT` / `待取 · TO PICK`（`state().mission`、`state().trash`）。**只有 TASK 01 有自动演示。**

### TASK 01 — 橙子 → 餐桌（左臂自动演示，约 30.9 s）

- 卡片 `TASK 01`：「把橙子从 PICK ZONE 送到餐桌 SERVE RING」+ `▶ 自动演示` 按钮 `#demo-task1`。
- 点按钮 → `startDemo(1)`：先 `resetWorld({silent:true})`（清演示/持有物/任务状态、复位机器人到 4F 起点、可拾取物回初始位）→ 进入阶段机（单臂版唯一可动的就是**左臂**）→ 切到 `02 第一视角`（`fpv`，v5；不再切到已删除的 `04 单臂` 机位）。**演示全程不切镜头**（没有 DemoCamera 导演切镜）。
- 运行中按钮变 `■ 停止演示`，再点即 `stopDemo('button')`；按任意操作键会 `stopDemo('manual')` 后由该键接管；`Esc` 走急停；`__SIM__.stopDemo()` / `cancelDemo()` 也可停。再次点 TASK 01 会先 `resetWorld` 再从头开始。

| 阶段（`state().demo.phase`） | 做什么 | 关键值 / 判据 |
|---|---|---|
| `toPickStand` | 从起点 `(−1.80, −1.35, yaw π)` 驶到橙前 `pickStand (−1.80, −2.31, yaw π)` | 到位容差 0.018 m |
| `liftDown` | 升降降到抓取高度，左臂回 HOME5、夹爪回 HOME | `liftPick = −0.23595`；`|lift − liftPick| < 0.0015` 且 HOME 位姿到位（0.02） |
| `pickAbove` → `pickDown` | 左臂按离线 IK 解降到橙子上方、再降到抓取位 | 工具点目标 `(forward 0.41, left 0.15, up 0.150) → (…, 0.045)`；IK 残差 0.0 / 1.2 mm；到位容差 0.012 / 0.008 |
| `closeGrip` | 夹爪目标合到 `gripClose = 0.51683 rad`；夹到 `≤ gripClose + 0.06` 时调 `robot.grasp('left')` 绑定橙子；抓住后等夹爪到位再提 | `!holding && gripper ≤ gripClose + 0.002` → 失败 `未抓住橙子` |
| `liftUp` | 保持抓取位姿，把 lift 升 0.18 m | 目标 `liftPick + 0.18 = −0.05595`；误差 < 0.002 |
| `fold` | 左臂带着橙子收拢到 HOME5（夹爪保持闭合） | 到位容差 0.02 |
| `liftCarry` | lift 升到搬运高度并保持收臂 | `liftCarry = +0.05`；误差 < 0.002 |
| `backUp` → `turnPlace` | 倒车到 `backStand (−1.80, −1.00, yaw π)`；原地转向到 `yaw −π/2`（面向 −X 的餐桌） | 位置容差 0.018；转向容差 0.012 rad |
| `liftPlace` | lift 升到摆盘高度 | `liftPlace = +0.30`；误差 < 0.002 |
| `placeAbove` → `placeDown` | 左臂伸到餐桌上方再到落点 | 工具点 `(0.46, 0.06, 0.930) → (0.46, 0.06, 0.805)`；IK 残差 0.49 / 0.21 mm；到位容差 0.012 / 0.006 |
| `openGrip` | 夹爪目标张到 `gripOpen = 1.45`；松到 `≥ 1.00` 自动释放，再等 `!holding && gripper ≥ 1.36` | 橙子落到餐桌 `bar`，`restY = 0.805` |
| `retract` → `finish` | 左臂退到 `(0.42, 0.06, 0.950)`（IK 残差 0.36 mm）→ 单臂回 HOME、夹爪回 HOME、lift 回 0 → **等 1.2 s** → `computeMission()` | `mission === 'done'` 才成功：橙子 `surface === 'bar'` 且无 `fall` 且 `|y − restY| < 0.02` |

- **一次实测**（v4 基线：`sim.runTask(1)`，确定性 `stepSim` 推进；数值四舍五入，精确值以归档的 [`tools/archive/test_report_v4.txt`](tools/archive/test_report_v4.txt) 和页面读数为准；v5 速度提高后逻辑未变、未在 v5 回归里单独复测）：

| 返回字段 | 值 |
|---|---|
| `task` / `done` / `success` | `1` / `true` / `true` |
| `seconds` | ≈ **30.9** s |
| `phase` / `message` | `'finish'` / `'橙子已放上餐桌'` |
| `mission` | `'done'` |
| `heldBy` | `{ left: null }`（单臂版没有 `right` 键） |
| `orange` | `{ x: ≈2.26, y: 0.805, z: ≈−1.083, surface: 'bar', restY: 0.805 }` |

  落点在餐桌 `bar` 范围内（x 2.14…3.03、z −1.925…0.025）；成功时 toast `<em>TASK 01 完成 ✓</em> · 橙子已放上餐桌`，`demo.done = true`。
- **取消 / 超时**：`stopDemo(reason)` 置 `active=false, done=true, success=false, message='stopped:'+reason`、toast「演示已停止 · 可随时接管操控」；总时长超 **150 s** 或单相位超 **40 s** → `finishDemo(false, 'stuck at <phase>')`，toast「演示结束 · …」。`runTask(1)` 的推进上限是 180 s。
- **速率说明**：自动演示与键盘共用同一 `robot.update()` 输入通道——底盘受 v5 的 `LINEAR = 0.45 m/s`、`ANGULAR = 1.65 rad/s` 限制（v4 为 0.15 / 0.55）；升降直接下发绝对目标，由 `LIFT_TRACK_RATE = 0.35 m/s` 追踪；左臂直接下发绝对关节目标，由 `ARM_TRACK_RATE = 2.0 rad/s` 追踪（**不是** v5 键盘增量的 1.8 rad/s，也不是瞬移）。夹爪目标由 `aimArm` 一并写入。
- 这套自动演示是**网页版适配**：上游 MuJoCo/Isaac 的 `--demo-pick-orange` 约 59 s、右臂在厨房台面抓橙；本地在 v2 就改成左臂、在客厅餐桌上摆橙（v4 东边套：橙子集群在机器人西侧 0.30 m 的 PICK ZONE，左臂仍够得到；落点在餐桌东沿内侧），夹具用显式辅助夹持替代上游的焊接/接触夹持；v3 裁掉右臂后自动演示完全不变（只动左臂），v4 仅把站位/落点坐标随东边套还原（时序、步数、关节角不变）。差异清单见 [`docs/leneo_parity.md`](docs/leneo_parity.md) §5.2。

### TASK 02 — 厨余垃圾袋 → 1F 绿色厨余桶（**手动任务**，网页特有扩展）

- 卡片 `TASK 02`：「把厨余垃圾袋 带下楼，投进 1F 绿色厨余桶」。**它没有自动演示**：点 `#demo-task2`（按钮文字为 `手动任务`，`title` 为「TASK 02 为手动任务 · 厨余袋 → 电梯下 1F → 绿色厨余桶（点击查看提示）」）**会先 `resetWorld({silent:true})`（机器人/物件/电梯/任务/桶袋回 4F 初始、清键、`halted=false`、不改机位），再弹** toast `TASK 02 · 厨余垃圾袋 → 1F 绿色厨余桶 为手动任务 · 先试 TASK 01 自动演示`，`startDemo(2)` 返回 `false`。也就是说这个按钮等价于「重置到初始状态 + 提示手动」——**正在手动搬运时不要点它**，否则进度会被清掉。
- `__SIM__.runTask(2)` 同样先经 `startDemo(2)` 做上述重置，随后立即返回 `{ task: 2, done: false, success: false, seconds: 0, phase: 'manual', message: 'TASK 02 is a manual task — auto demo only covers TASK 01', mission }`——**不推进模拟，但会重置世界**（`mission` 为重置后的值）。
- 手动通关步骤（`state().trash` / `state().trashDone` 跟踪）：

  1. **到厨房袋前**：从起点 `(1.80, −1.35)` 绕过餐桌北侧/东侧到东侧厨房（X 4.20…6.40），经 X = 4.20 的大开口进入，停到袋前参考位 `(5.05, −2.10, yaw 0)`。袋子在 `(5.05, −1.62)` 的厨房地面上（东柜与北柜之间的自由地面）。
  2. **夹袋**：`1`–`6` 选关节、`J`/`K` 把左臂夹爪降到袋子两侧 → `J6` 合拢（`gripper < 0.92` 时由容差自动绑定；单臂版无需选臂）。HUD 末端状态变为 `HOLDING · LOCKED`、`PAYLOAD` 显示「厨余垃圾袋」，TASK 02 状态 `state().trash` 变为 `carry`（`搬运中 · IN TRANSIT`）。
  3. **原路带回玄关**：倒车/转向退出厨房，穿过客餐厅向东南到入户；4F 电梯门在 `x > 2.10 且 z > 2.55` 时自动打开。电梯井/轿厢在 `3.16 < x < 3.84、4.92 < z < 5.42` 内——**开进去就自动发车**（轿厢内同时清空按键、刹停）。持袋也可以，袋子随夹爪到 1F。
  4. **自动下楼**：`closing` 0.78 s → `moving`（1.12 s 时 `switchFloor()`：换层、机器人移到 1F `(3.495, 5.08, yaw 0)`、机位切到 `03 垃圾点`）→ `opening` 0.85 s → `idle`；`needExit` 要求先驶出轿厢才能再乘。1F 出梯后门区为 `x 1.90…5.0、z 5.0…8.9`。下行全程不用按任何键。
  5. **到绿桶前**：出梯沿人行道向西，四色桶在 `z ≈ 7.50`：**厨余 −3.46（绿色）**、可回收 −2.14、有害 −0.82、其他 +0.50。机器人离绿桶桶心 `(−3.46, 7.50)` **< 2.05 m**、且 `liftState.phase === 'idle'` 时绿色桶盖自动打开（离开即缓关）。
  6. **悬袋、松爪、入桶**：把袋子悬到绿桶口上方，张开夹爪到 `gripper ≥ 1.00` 释放。若松手瞬间袋子在 1F 且在入桶窗口内（`|x + 3.46| < 0.55` 且 `7.32 < z < 8.32`）→ `startBinDrop()`：袋子隐藏、0.66 s smoothstep 从松手点缓动到桶心 `(−3.46, 0.99, 7.50)` → 标记 `binned`、`disposed`、`trashDone = true`，toast「厨余垃圾已投入 绿色厨余桶 · 任务完成 ✓」。HUD TASK 02 转为完成。
  7. **没投准怎么办**：袋子落在别处就只是 4F/1F 的普通落地物，可重新夹起再试；扔在 4F 或未到 1F 都不会入桶。`trash` 状态据袋位实时计算：`binned → done`、`heldBy 或正在入桶 → carry`、否则 `todo`。实测参考停位约 `(−2.91, 8.39, yaw π)`（朝北时袋子位于机身左侧 = 世界 −X 侧，停在桶的东侧正好悬在桶口）。
  8. **重来**：入桶后袋子不再可拾取；`__SIM__.resetWorld()`、重开页面、或点一次 TASK 01 / TASK 02 按钮（两者都会先 reset；TASK 02 还只弹提示）会把袋子和任务状态还原。

- **注意**：`runTask(2)` 返回 `manual` 是**有意设计**，不是回归失败；TASK 02 的端到端验证要用真实键盘 / `setKey` + `stepSim` 手动走完（`1–6`、`J/K`、`WASD`、`Q/E`）。上游 LeNeo 没有「厨余袋下楼」任务，这是网页特有为把电梯、四色桶与单臂串起来而加的。
- **v5 确定性通关路线（34 动作）**：`tools/test_v5.py` 的 `ROUTE` 用 `setKey` + `stepSim` 在 20 ms 级网格上走完全程（取厨房袋 → 折叠 → 进电梯 → 1F → 绿桶投放），仿真耗时 **75.5 s**，终态 `trashDone=true, binned=true`、toast「厨余垃圾已投入 绿色厨余桶 · 任务完成 ✓」（D01–D03）。给 omni 视觉模型逐步执行的 20 ms 网格版（base36 简写）在 `D:\project_ai\mini_code_omni\docs\deploy\task02_route_v7.txt`。

---

## 场景：4F 东边套（真实住宅朝向）+ 1F 街角

v4 起场景按**业主上传的真实住宅客餐厅照片**校正：照片是竖图手机实拍，原图被水平翻转，还原后的真实朝向就是原始图纸的**东边套** —— 因此 v4 **取消 v3 的全局 X 镜像**，世界坐标 = [`docs/layout_115.md`](docs/layout_115.md) 的原始画法：站在客厅面朝北侧落地窗（−Z）时，电视墙 / 电视柜在左侧（−X），餐桌 / 开放厨房在右侧（+X），沙发背在 X≈1.35 朝 −X，电梯塔在东南角，主卧套与 L 形阳台在西侧（−X）。照片校正后的软装 / 地面 / 灯槽 / 窗景 / 光照重建见下文「v4 真实住宅照片校准」。灯光 / 材质 / 烘焙的 v1 调色工程记录见 [`docs/lighting_pbr_report.md`](docs/lighting_pbr_report.md)；v3 的现实墙色参考与全画面色彩校准另见 [`docs/color_calibration.md`](docs/color_calibration.md)。

### 4F 房间表（东边套坐标 = 原始图纸坐标）

| 房间 | X 范围 | Z 范围 | 名义面积 | 位置与要点（东边套） |
|---|---|---|---|---|
| 客餐厅 | −1.90…4.20 | −3.50…1.40 | 29.9 ㎡ | 北侧 Z=−3.50 整面落地窗（X −1.68…4.00）+ 窗下通长飘窗坐凳；客厅在西半（TV 墙 X≈−1.82、沙发背 X=1.35）、餐厅在东半（餐桌中心 x≈2.62，长轴沿 Z） |
| 厨房 | 4.20…6.40 | −3.50…−1.00 | 5.5 ㎡ | 东侧；L 型深咖色柜 + 黑色台面 + 嵌入式黑色电器 + 冰箱；西侧 X=4.20 大开口（Z −3.25…−1.00） |
| 书房（第 4 室） | 4.20…7.20 | −1.00…1.40 | 7.2 ㎡ | 书桌贴东窗、2.3 m 书架、休闲椅；门在 X=4.20 |
| 次卧 2 | 4.20…7.20 | 1.40…4.20 | 8.4 ㎡ | 床 + 衣柜 + 梳妆台；门在 X=4.20 朝入户 |
| 入户 | 2.40…4.20 | 1.40…4.20 | 5.0 ㎡ | 与客餐厅在 Z=1.40 敞开；鞋柜 / 换鞋凳 / 挂镜；电梯门在 Z=4.20（**东南角**） |
| 客卫 | 0.50…2.40 | 1.40…3.40 | 3.8 ㎡ | 门在 X=2.40 朝入户；马桶、台盆镜柜、淋浴玻璃 |
| 主卫 | −1.70…0.50 | 1.40…3.40 | 4.4 ㎡ | 门在 X=−1.70 朝主卧 |
| 走廊 | −3.10…−1.90 | 0.10…1.40 | 1.6 ㎡ | 东端开口通客餐厅；南墙主卧门、北墙次卧 1 门 |
| 主卧 | −6.30…−1.70 | 0.10…3.40（扣走廊） | 13.4 ㎡ | 西侧；双人床朝南窗、通顶衣柜、斗柜 / 台灯 / 挂镜；西端推拉门留 0.9 m 开启扇 → 阳台 A |
| 次卧 1 | −5.80…−1.90 | −2.90…0.10 | 11.7 ㎡ | 床朝北窗、衣柜、南墙斗柜、橡皮树；西端推拉门（关闭）→ 阳台 B |
| 阳台 A / B | A −7.30…−6.30 / B −7.30…−5.80 | A 0.10…3.40 / B −2.90…0.10 | 7.8 ㎡ | L 形木塑铺装、玻璃栏板 h≈1.05、绿植、休闲椅、洗烘；A 段可驶出，B 段只到角上 (−6.85, −0.60) |
| 设备平台 | 6.40…7.20 | −3.50…−1.00 | — | 室外，小格栅 / 空调外机，不可进入 |

**关键坐标（东边套）**

| 项 | 值 |
|---|---|
| 4F 起点 / 自动演示起点 | `(1.80, −1.35, yaw π)` |
| 橙子 / PICK ZONE | 橙子 `(1.65, −2.72)` 地面；TASK 01 取件位 `(1.80, −2.31, yaw π)` |
| 餐桌 `bar` | 台面高 0.76 m；x 2.14…3.03、z −1.925…0.025；TASK 01 实测落点约 `(2.26, 0.805, −1.083)` |
| 厨余袋 / 参考站位 | 袋 `(5.05, −1.62)` 厨房地面；站位参考 `(5.05, −2.10, yaw 0)` |
| 4F 电梯门 / 开门区 | 门洞 x 2.85…4.14 @ z=4.20；`x > 2.10 且 z > 2.55` 时 4F 门开 |
| 电梯轿厢 / 进梯区 | `3.16 < x < 3.84、4.92 < z < 5.42`；驶入自动发车 |
| 1F 出梯 / 1F 门区 | 出梯位 `(3.495, 5.08, yaw 0)`；门区 x 1.90…5.0、z 5.0…8.9 |
| 四色桶（z ≈ 7.50） | 厨余 **−3.46** / 可回收 −2.14 / 有害 −0.82 / 其他 +0.50 |
| 绿桶入桶窗口 | 袋心 `|x + 3.46| < 0.55` 且 `7.32 < z < 8.32`、在 1F；松手后 0.66 s 缓动到 `(−3.46, 0.99, 7.50)` |
| 绿桶桶盖 | 机器人距 `(−3.46, 7.50)` < 2.05 m 且 lift 电梯 idle、机器人在 1F 时打开 |

- **动线实测**（几何净宽未变，来自 v1 场景阶段、v4 按 X 取反换算，v4 未重测）：走廊口 @x=−1.90 → z 0.54…0.93（0.39 m 净带）；门洞可通行带：走廊→主卧 @z=1.40 0.22 m、走廊→次卧 1 @z=0.10 0.17 m、玄关→次卧 2 @x=4.20 0.27 m、玄关→客卫 @x=2.40 0.14 m、主卧→主卫 @x=−1.70 0.22 m、主卧→阳台 A @x=−6.30 0.32 m、阳台 A/B 角 @z=0.10 0.14 m；大开口：客厅→厨房 @x=4.20 1.04 m（z −2.48…−1.44）、客厅→书房 @x=4.20 0.44 m（z −0.36…0.08）。客卫门内只有 0.14 m 小口袋 → **只能停在门口**；主卫 0.22 m 可进；阳台 B 只到角上。
- **1F 街角**：虹缤之都底商立面、门楣与楼牌、四色分类桶与「垃圾分类投放点 / SORTING POINT · GROUND FLOOR」立牌、路缘、路灯、棕榈、林荫大道、城市天际线与海湾。1F 起点（`STREET_START` / 街道层 `reset()`）是 `(3.495, 6.95, yaw 0)`。
- **私家电梯**（[`src/elevator.js`](src/elevator.js) + `main.js` 状态机）：塔楼 x 2.69…4.30、z 4.22…5.90；`closing 0.78 s → moving 2.38 s → opening 0.85 s → idle`（到站后再等 0.85 s 冷却）；1.12 s 处换层。轿厢里清键、刹停、锁定升降/臂输入；`needExit` 保证到站先出梯。换层时机位：到 1F → `bins`（v5 为 `03 垃圾点`）；回 4F → `fpv`（`02 第一视角`）。移动段有楼层过渡遮罩 `#liftFade`（`1F` / `下行 · 街道层 · STREET LEVEL` 或 `4F` / `上行 · 公寓层 · FOURTH FLOOR`，`state()` 不带该字段，`__SIM__.liftInfo().fade` 可查）。旁路调试用 `__SIM__.setLevel('apt'|'street', x, z, yaw)`。
- **无镜像结构**：`world.mirrorRoot` 保留属性名（工具 / 测试仍读 `__SIM__.mirrorRoot`），实际是恒等组 `Root_EastUnit`（无 scale），挂 `apt`、`outdoor`、`elevator`、远景 / 黄昏天幕；不再有 Canvas 文字预翻、不再对 `colliders` / `streetColliders` 取反；主光 `sunDir = (0.69, 0.215, 0.57)`、补光位 `(1.5, 24, −30)`。`docs/layout_115.md` 是原始东边套画法，与当前世界坐标一致。

### 渲染与烘焙（沿用 v1 场景管线）

- three.js r188（WebGL2，ACES 色调映射、曝光 / 环境光 / 白平衡由光烘焙与 v3 色彩校准设定、antialias、`pixelRatio = min(dpr, 1)`）；v5 首屏为 `fpv`（不剖视）；点 `01 总览`（或 `?view=overview`）才启用剖视（隐藏天花板）。**没有**后处理 / Bloom 管线、**没有**阴影贴图——氛围与遮蔽来自 CPU 烘焙。v3 的色彩参数与六机位前后读数见 [`docs/color_calibration.md`](docs/color_calibration.md)。
- 启动时由 [`src/lightbake.js`](src/lightbake.js) 做一次 **CPU 顶点光烘焙 + 静态合批**：静态大件烘焙成顶点色 `MeshBasicMaterial`、透明玻璃合批、保留的动态件（机器人、可拾取物等）转为轻量 `MeshLambertMaterial`；烘焙报告在 `window.__BAKE__`。烘焙耗时、合并批次、三角数随机器不同，**以 `__BAKE__` 与浏览器实测为准**。
- 运行时每帧一次前向渲染，`state().render = { calls, triangles }`、`state().fps`、HUD 的 `#bb-fps` 为现场读数；历史数字不要跨机器比较。
- 贴图全部 Canvas 2D 现画（木纹、大理石、砖、布、瓷砖、灰泥墙、标签、告示、屏幕等）；运行时的场景几何、贴图、UI 无外部图片 / 字体 / HDRI / 音频文件。v3 的现实墙色参考照片只作量测依据与证据留档（`reference/wall_colors/`），**不参与加载、不贴进场景**。

---

## 机位与 FPV

> **v5 界面只保留 3 个机位**：`01 总览 overview` / `02 第一视角 fpv`（默认） / `03 垃圾点 bins`；tab 已无 `客厅 / 单臂 / 黄昏`。下表是 v4 六机位的历史留档，其中 `living / arm / sunset` 仅供旧截图对照，v5 不再提供入口。

| # | 机位（`?view=`） | 相机 | 可拖拽？ | caption | 说明 |
|---|---|---|---|---|---|
| 01 | 总览 `overview` | fov 34，cutaway | 左键旋转 + 右键平移 + 滚轮 | 有 | 街角 3/4 俯拍，四楼天花板隐藏，看全 115 m² 与 1F 街面；v5 默认首屏改为 `fpv` |
| 02 | 客厅 `living`（v5 无入口） | **fov 68**，人眼高（站立于沙发南端青铜 console 之后，约 x 1.08 / z 1.18 / 眼高 1.56） | 左键旋转 + 滚轮（**不可平移**） | 有 | **按业主实拍照片复现的构图**：向北越过沙发 / 茶几望落地窗，右侧餐桌 + 开放厨房、左侧烟熏石电视墙、顶部灯槽与线性管灯 |
| 02 | 第一视角 `fpv`（v5 默认） | fov 58（vfov），机载 D435 光学位 | 否（刚体跟随） | 无（改用 FPV HUD） | 取景随机器人位姿与升降；`#fpvHud` 只在 FPV 显示 |
| 04 | 单臂 `arm`（v5 无入口） | fov 42，动态工位相机 | 否（自动取景） | 无 | 在机器人周围 `WORK_CAM_POOL` 的 32 个候选点中筛掉穿墙 / 遮挡 / 餐桌杂物的，取分最高者；只随机器人位姿 / lift 与遮挡条件变化 |
| 03 | 垃圾点 `bins` | fov 44 | 左键旋转 + 滚轮（不可平移） | 无（v5 已删 `#caption`） | 1F 街角：门楣、四色桶、投放点立牌；电梯到站自动切到此机位 |
| 06 | 黄昏 `sunset`（v5 无入口） | fov 52，固定 | **否**（`orbit:false`） | 有 | 西侧主卧阳台 A 朝西南望海湾 / 天际线 / 落日，专用黄昏天幕；氛围镜头 |

- v5 已删除 `#caption` 文案块（`updateCaption` 置空）；首屏默认 `fpv`（不剖视），点 `01 总览` 才启剖视。切机位只点顶部按钮 / `setView`；`1–6` 已不切机位。
- `V`：`setFollow(true)` 会先切到 `overview` 并设轨道 target 为 `(robot.x, (level==='street' ? 0 : FLOOR) + 0.5, robot.z)`；相机保持相对偏移跟随。拖拽 / 滚轮触发 OrbitControls `start` → `follow = false`；再按 `V` 或 `setFollow(false)` 关闭。
- `C`：只切 PP 罩 `inspect`（0.94 ↔ 0.24），不改视图、不改其他材质。

### FPV（02 第一视角 · v5 默认机位）

- 机位常量（`FPV_RIG` / `robot.fpvPose()` / `__SIM__.fpvRig()` / `state().fpv`，两侧字段一致）：

  ```
  x = 0, z = 0.172, yBase = 0.7075, pitchDeg = −45, vfov = 58, lookDistance = 2.0, width = 640, height = 480
  ```

- **世界位姿**（`computeFpvTargets`，无缓动、无避障、无平滑）：位置 = 机器人世界位姿 × 本地 `(0, 0.7075 + lift, 0.172)`；朝向 = 机器人 yaw + pitch −45°；每帧硬拷贝到 `camera`。因此：

  - 4F 静止时相机世界 y = `FLOOR + 0.7075 + lift`；1F 时 = `0.7075 + lift`。
  - `lift` 从 −0.23595 → +0.36405 m 时，相机相对甲板高 **0.47155 → 1.07155 m** 连续变化；相机光轴始终俯 45°，水平位置不随升降改变。
  - A/D 转向时画面随 yaw 同步；下梯 / 上梯换层时自动切到 / 切离 `fpv`（取决于到站楼层，见电梯节）。
- **假设声明**：相机**光学位** `(0, 0.7075, 0.172)`、俯 **−45°** 来自上游 URDF `camera_fixed` 与 `camera_mount_fixed` 的几何推导；**垂直 FOV 58°、640×480 是归档假设**——按参考页截图比例推算，不是上游实测标定值；上游并未给出 D435 的 FOV / 内参 / 分辨率。本文与页面 HUD 均按此假设展示，请勿当作硬件标定。
- FPV 显示的是**从该光学位渲染的普通三维视野**（无后处理 / 景深 / 运动模糊），**不是** RGB / 深度数据流，没有深度图、点云或图像话题；HUD `#fpvSpec`（`LENEO L–01 · CAM H 0.71 M (0.7075 + LIFT) · −45° · 58° VFOV`）与「机载前向深度相机 · 取景随升降」是**静态文案**，不随 lift 数值实时改写。左腕相机（`left_wrist_camera` 支架 / 镜头结构件）保留，右腕相机随右臂链一起裁掉；腕相机只保留结构，**不出画面**，也不改变 FPV 机位。
- `state().fpv` = `{…fpvRig, world:{x,y,z}, look:{x,y,z}, lookDistance, vfov, fov, heading}`；`__SIM__.fpvRig()` 只返回 rig 常量（**没有** `world / fov / look` 字段）；`state().camera` 是实际渲染相机读数。

### v6 · 可转 FPV 云台（`Z/X/T/G`）与 2D 测距扫描（`__SIM__.scan`）

**云台（第一视角机位角）**：FPV 相机在固定安装角（俯 −45°）之外多了一个二自由度云台，`#keys` 按键说明与 `#bb-left` 提示里已列出：

| 键 | 轴 | 速率 | 限幅 | 说明 |
|---|---|---|---|---|
| `Z` / `X` | pan（左 / 右） | `FPV_CAM_RATE = 1.6 rad/s`（≈91.7°/s） | **±75°**（相对车头） | 与 `A/D` 车体转向独立；相机朝向 = 车体 yaw + pan |
| `T` / `G` | tilt（仰 / 俯） | 同上 | **−25° … +55°**（相对 −45° 安装角） | 世界俯仰 = −45° + tilt：默认 −45° 只看地面，`hold T` 约 300 ms ≈ −17° 平视，最大 +10° |

- `__SIM__.setFpvCam(panDeg, tiltDeg)` 直接设角（度，越界钳制），返回 `fpvRig()`；`resetWorld()` 把 pan / tilt 归零。
- `__SIM__.fpvRig()` 在 v5 常量外新增：`panDeg`、`tiltDeg`（相对安装角）、`panLimitDeg`、`tiltMinDeg`、`tiltMaxDeg`、`worldYawDeg`（车体 yaw + pan 的朝向）、`worldPitchDeg`（−45° + tilt）。`state().fpv` 同样带这些字段（`heading` 仍是车体朝向；`world/look` 按含云台角的实际相机方向计算）。
- 云台只影响画面取景，不改碰撞、位姿或车体转向（`A/D` 后画面按新的车体 yaw 重新定向）。`hold T 300` 这类动作在真实 rAF 推进下与 `stepSim` 一致。

**2D 测距扫描（车载激光）**：`__SIM__.scan(opts)` 在 XZ 水平面上从底盘中心做射线求交，返回最近障碍距离。

```js
const s = window.__SIM__.scan({ rays: 72, fovDeg: 360, maxRange: 6.0 });
// → { level:'apt', x, z, yaw, fovDeg, startDeg, rays, maxRange,
//     angles:[… deg，0=正前、+左 −右，相对车头], ranges:[… m] }
```

- 参数：`rays` 1–360（默认 72）、`fovDeg` 5–360（默认 360，从 `startDeg` 起，默认 `−fov/2` 对称分布）、`maxRange` 0.1–20 m（默认 6）、可选 `startDeg`、`yawDeg`（基准朝向偏移）。
- 求交对象：4F 用 `world.colliders`（墙 / 门框 / 玻璃 / 家具 AABB，与底盘 `blocked()` 同一批），1F 用 `world.streetColliders`；4F 另加**地面低矮可拾取物**（未手持 / 未入桶 / 未掉落、`level==='apt'`、`p.x/p.y/p.z` 的 `p.y ≤ 0.3`），按 `max(0.06, item.blockR)` 半径的方形碰撞体（与 `pickBlocked` 的软碰撞半径一致）。
- 无噪声、无遮挡高度（2D 切片：高处的墙 / 低处都算）；未命中返回 `maxRange`。输出数值分别四舍五入到 0.01° / 0.001 m。用于建图 / 导航的示例见 `D:\project_ai\mini_code_omni\docs\deploy\spatial_memory.py` 与 `D:\project_ai\mini_code_omni\docs\omni-3d-sim-task02-v6-autonomy.md`。

---

## 架构

```
robot_home_sim/
├─ index.html · styles.css · server.mjs · package.json
├─ src/
│  ├─ main.js         入口：渲染器 / 场景装配、6 机位与 OrbitControls、FPV、HUD、键位、
│  │                  电梯状态机、TASK 01 自动演示与 TASK 02 判定、window.__SIM__
│  ├─ robots.js       LENEO L–01 单臂 SO-101：载入上游 dual-arm URDF 后裁掉右臂链（25 joints /
│  │                  26 links / 51 个 visual mesh 实例）、URDF 关节链 FK、装配、升降追踪、显式辅助夹持、
│  │                  支撑面 / 下落、底盘差速（TRACK 0.4414、WHEEL_R 0.0425）与碰撞、遥测
│  ├─ leneo_demo.js   TASK 01 的站位、lift 档位、夹爪角、5 个离线 IK 路点与残差（自动生成）
│  ├─ world.js        4F 公寓外壳 / 房间 / 灯 / 地板（客餐厅浅灰大理石大砖）/ 顶面周边跌级灯槽 / 窗景；恒等根 Root_EastUnit（保留 mirrorRoot 属性名）
│  ├─ interior.js     东边套家具与内饰（v4 按真实住宅照片重建客餐厅 / 厨房软装）；outdoor.js 1F 街角 / 四色桶 / 街景 / 屋顶露台近景
│  ├─ elevator.js     私家电梯塔楼、轿厢与门；textures.js Canvas 贴图；builders.js 通用建模；
│  └─ lightbake.js    CPU 顶点光烘焙 + 静态合批 + 动态材质降级
├─ assets/leneo/      robot_meshes.bin · robot_meshes.json · robot_model.json（派生几何，见下）
├─ vendor/three/      three.js r188 未修改本地副本（build/ + addons/ + LICENSE）
├─ reference/leneo/   上游证据与许可留档（不加载进页面）：UPSTREAM.md、upstream/、4 图、LICENSE、NOTICE
├─ reference/wall_colors/  v3 现实墙色参考照片（11 张 Pexels，仅量测证据，不加载进页面）+ SOURCES.md + metrics.json
├─ reference/user_home/   v4 业主真实住宅客餐厅照片（对照参考，不加载进页面）
├─ docs/              leneo_parity.md（上游逐项对照）· color_calibration.md（v3 墙色参考与画面校准）·
│                     layout_115.md（图纸）· lighting_pbr_report.md（v1 调色工程记录，顶部有 v3 注）
├─ tools/             test_v5.py（v5 回归 29 项）· test_v5_report.txt · shoot.py · build_single.mjs · build_leneo_meshes.py
│  ├─ _color/         墙色量测 / 参考图下载 / 六机位抓取脚本（v3 色彩校准证据）
│  └─ archive/        v1 旧单臂（386 项）· v2 双臂（166 项，v2_dual_arm/）· v4 单臂 194 项（test_leneo_v4.py / test_report_v4.txt）归档；v5 当前回归在 tools 主目录
├─ screenshots/       六张 1600×1000 交付静帧
└─ README.md · LICENSE · THIRD_PARTY_NOTICES.md
```

- `robots.js` 先读上游原样的 `robot_model.json`（38 links / 37 joints，双臂）与 `robot_meshes.json` + `.bin`（46 个唯一 mesh 资产），随后 `pruneToSingleArm(model)` **在载入时裁掉整条右 SO-101 链**：`right_arm_mount_fixed`、`right_shoulder_pan/lift`、`right_elbow_flex`、`right_wrist_flex/roll`、`right_gripper`、`right_gripper_frame_joint`、`right_tool_fixed`、`right_wrist_camera_mount_fixed`、`right_wrist_camera_fixed`、`right_wrist_camera_optical_fixed` 共 **12 joints**，对应 12 links、18 个 visual mesh 实例（其中 14 个实例引用的 mesh key 与左臂 / 底盘复用，所以 46 个唯一资产一个没少）；**保留**底盘右轮与右万向轮（`right_wheel_joint`、`right_caster_swivel_joint`、`right_caster_wheel_joint`、`right_drive_wheel_link`、`right_caster_*`）。结果 `model.arms = ['left']`、`meta.config = 'single SO-101 (left arm only)'`、**25 joints / 26 links / 51 个 visual mesh 实例**（46 个唯一官方 mesh 资产、20 个 link 有视觉件、6 个 link 为空：`left_gripper_frame_link` / `left_tool0` / `camera_link` / `camera_optical_frame` / `left_wrist_camera_link` / `left_wrist_camera_optical_frame`）。对 `robot.root` 遍历 name 含 `:` 的 `isMesh` 得 **51**，其中 6 个是右轮 / 脚轮实例（属底盘）；左肩上方仍有一小段横梁安装位（只是没有右臂本体）。之后用裁后的树建 `THREE.Object3D` 层级并装配几何；左臂 6 关节 target 以 `ARM_TRACK_RATE = 2.0 rad/s` 向目标追踪并受 URDF 限位钳制；`lift_joint` 以 `LIFT_TRACK_RATE = 0.35 m/s` 追踪目标（键盘 Q/E 则改目标、R/F 是直接 10 mm nudge；到限位钳制）。**运行时没有 IK 求解器**——TASK 01 的路点是离线解好的绝对关节角（`TASK1_IK_ERRORS` 记录 FK 复算残差）。
- `main.js` 每帧 `simulate(dt)`：按键 → 输入（自动演示时输入由阶段机给出）→ `robot.update` → 电梯 / 桶盖 / 入桶 → 相机 → HUD。`dt` 在 `update` 内钳到 0…0.05 s。`__SIM__.stepSim(sec, dt=1/60)` 走完全相同的 `simulate()`（不渲染），因此测试与真实 rAF 共用逻辑、且不依赖帧率。
- **碰撞**：4F 墙体 / 门框 / 玻璃 / 家具 + 1F 街面立面 / 四色桶 / 招牌 / 花槽等静态碰撞体；底盘按半径 0.33 m 圆（`ROBOT.R_COLL`）求解阻挡，撞上即停；地面可拾取物另有软停。只有底盘参与静态碰撞。
- **可测试性**：`window.__SIM__` 在启动早期就暴露 `world / robot / arms / leftArm / rightArm / singleArm / pickables / renderer / scene / camera / controls / keys / THREE / lift / liftState / outdoor / homeApt / homeStreet / mirrorRoot` 等；单臂版 **`sim.rightArm === null`**、`sim.leftArm === arms.left`、`sim.singleArm === true`；`window.__BAKE__` 是烘焙报告；`window.__SIM_READY__ = true` + `sim-ready` 事件标志首帧就绪。

### `window.__SIM__` API（摘要）

| 类别 | 成员 |
|---|---|
| 状态 | `state()`（见下）、`demo`（getter）、`fpvRig()`、`supportYAt(x,z)`、`trashInfo()`、`liftInfo()`、`model`、`manifest`、`assetsMeta`、`robotStart`、`streetStart`、`foodBin`、`spec`、`perf` |
| 推进 / 输入 | `stepSim(seconds=1, step=1/60)`、`setKey(code, down=true)`、`pressKey(code)`、`releaseKey(code)`、`clearKeys()`、`setSide(side)`（单臂下恒为 `'left'`、不切换；返回的是「是否发生了切换」，任何参数都是 `false`）、`selectJoint(i)` |
| 机位 / 相机 | `setView(name, opts)`、`toggleView()`、`snapCamera()`、`setCutaway(v)`、`setFollow(v)`、`toggleFollow()`、`setInspect(v)` / `toggleTransparent()`、`updateHUD()`、`showToast(html, ms)`、`setFpvCam(panDeg, tiltDeg)`（v6 云台）、`scan(opts)`（v6 2D 测距，见下） |
| 机器人指令 | `setLevel(level, x, z, yaw)`、`teleport(x, z, yaw)`（`setPose` 同义）、`setLift(v)`、`setLiftTarget(v)`、`setArmPose(side, values)`（仅 `'left'` / 省略；`'right'` → `null`）、`grasp(side)`（`'right'` → `false`）、`release(side)`（`'right'` → `null`） |
| 任务 | `startDemo(task=1)`、`stopDemo(reason='api')`、`cancelDemo(reason)`、`resetWorld(opts)`（`reset` 同义）、`runTask(task=1)` |
| 兼容别名 | `setMode(name)` / `setDevice(name)` → `setSide('left')`（无视参数、恒左臂，恒返回 `false`）；`cycleMode()` → 状态不变并返回 `'left'`；`setLevel` 等均为调试旁路，和键盘真实流程不同 |

`state()` 主要字段：`view`、`singleArm`（`true`）、`side / activeArm / mode / device`（恒 `'left'`，`modeLabel` = `单臂 · SINGLE ARM`）、`selected`（关节下标）、`selectedJoint / selectedJointName`、`follow`、`inspect`、`ppOpacity`、`mission`（`'todo' | 'carry' | 'done'`，别名 `missionState`）、`level / floor`、`lift`（**私家电梯** `{phase, dir, open4, open1}`；注意不是桅杆！）、`liftJoint`（`{pos, target, min, max, mm, pct, rate, step}`）、`trash`、`trashDone`、`trashItem`、`robot`（遥测：位姿、关节、速度、lift、碰撞等）、`arms:{ left }`（**没有 `right` 键**）、`arm` / `armL`（**没有 `armR` / `right` 键**）、`joints / jointsDeg / targets`、`tipLocal / toolLocal`、`gripper`、`holding`（名字数组，元素 `{side:'left', name}` 由 `robot.state.holding` 提供）、`heldBy:{ left }`（**没有 `right` 键**）、`demo`（`demoSummary()`）、`fpv`、`camera:{x,y,z,fov,look}`、`render:{calls,triangles}`、`fps`、`memory`、`keys`、`toast / toastVisible`、`loader`、`cutaway`、`tabs`（仅 `['left']`）、`captionVisible`、`robotOnBar` 等。

`runTask(task=1)`：同步循环 `simulate(1/60)`（上限 180 s）直到演示结束，返回 `{task, done, success, seconds, phase, message, mission, heldBy, orange}`（`heldBy` 为 `{ left: null }`）；TASK 02 立即返回 `manual` 对象（见 §TASK 02）。`resetWorld()` 清：演示、持物、电梯状态、桶盖、`trashDone`、任务状态、可拾取物位姿 / 状态、`keys`、`halted`、`follow`、`demo`，机器人 `robot.reset()`（4F 起点 / 或当前 1F 起点、唯一左臂、HOME、lift 0、PP 罩恢复）；**不改当前机位**（`startDemo` 之后自己切 `arm`）。

---

## 资产与来源

### 上游与归档

- **LeNeo — Mobile Lifting Robot**：<https://github.com/llros007/leneo>，`main` @ **`f43deb8`**（2026-12-19），Apache License 2.0；Copyright 2026 llros007 and LeNeo contributors；NOTICE 原文保留在 [`reference/leneo/NOTICE`](reference/leneo/NOTICE)。
- [`reference/leneo/`](reference/leneo/) 是**参考与许可留档，页面运行时不加载**：`UPSTREAM.md`（来源、上游文件 SHA-256、没有归档什么、怎么重建）、`upstream/`（`leneo_description/urdf/leneo.urdf`、`config/` 7 个 json + README、`ASSETS.md`、`LICENSES.md`、`SO101_MATCHING_README.md`、`SO101_LICENSE.txt`）、`simulation_README.md`、`LICENSE`、`NOTICE`、4 张上游硬件 / 仿真参考图。
- **没有归档进本仓库**：上游机器人源 STL / OBJ、`meshes/collision/`、上游 MuJoCo / Isaac 代码与控制器、厨房 `modern_kitchen.glb`、leisaac 橙子、Blender 参考场景、柏林客厅扫描等；它们仍在上游。上游 `ASSETS.md` 说明这些第三方场景资产有各自来源 / 许可（有些未记录）；本项目**一样都没有使用**——本仓库的 4F 室内、1F 街景、可拾取物、贴图、UI 均为原创程序化几何 / Canvas 纹理。
- 上游 `LICENSES.md` 对 LeNeo CAD 有一句来源说明（"LeNeo CAD 几何来自用户提供的本地项目，原所有权及许可不在本次工作中变更；本包不替用户授予其 CAD 的对外再分发许可"）；本仓库按上游仓库整体声明的 Apache-2.0 对**派生仿真网格**署名并保留 NOTICE / LICENSE，不对上游 CAD 原件主张任何额外权利；若上游权利人另有说明，以其原始声明为准。完整声明见 [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md)。

### 本仓库的派生机器人几何（修改声明，Apache-2.0 §4）

| 文件 | 大小 | 内容 |
|---|---|---|
| [`assets/leneo/robot_meshes.bin`](assets/leneo/robot_meshes.bin) | 1,131,822 B | 46 个唯一 mesh 资产的量化顶点 / 法线 / 索引（u16 / i8 / u16，小端）；v3 运行时 51 个 visual 实例 |
| [`assets/leneo/robot_meshes.json`](assets/leneo/robot_meshes.json) | 10,161 B | 各 mesh 的材质键、顶点 / 三角数、bbox、字节偏移、来源文件、原始三角数；合计 `tris 71,288`、`verts 78,231`、`sourceTris 668,032` |
| [`assets/leneo/robot_model.json`](assets/leneo/robot_model.json) | 15,952 B | `links 38`、`joints 37`、`arms ['left','right']`、`armJoints 6`、`grip`、`params`、`fpv`；由 `leneo.urdf` 与 config 生成。**文件是上游双臂原样**；v3 载入后由 `pruneToSingleArm` 裁成 26 links / 25 joints / `arms ['left']` |
| [`src/leneo_demo.js`](src/leneo_demo.js) | — | TASK 01 的 IK 路点（用上游 FK/IK 离线解算后固化为关节目标；残差表随附） |

- **注意（v3 单臂）**：上面三项 `assets/leneo/*` 是**上游 dual-arm 资产原样**（46 个唯一 mesh / 38 links / 37 joints，`meta.config='dual SO-101'`、`arms ['left','right']`）；v3 不改资产文件，而是在 `src/robots.js` **载入后裁掉整条右 SO-101 链**（12 joints / 12 links / 18 个 visual 实例），运行时得到 **`links 26`、`joints 25`、`arms ['left']`、51 个 visual mesh 实例**（46 个唯一官方 mesh 资产全部仍被引用、一个不少；20 个 link 有视觉件、6 个为空）。`model.meta.config='single SO-101 (left arm only)'`、`derivation='LeNeo dual-arm URDF with the right SO-101 chain pruned at load (12 joints / 12 links / 18 meshes removed)'`——其中 `18 meshes removed` 指 **18 个 visual 实例**（14 个实例与左臂 / 底盘复用同一 mesh key），不是删掉了 18 个唯一资产。保留横梁 `shoulder_beam_link` 与左臂安装位，以及底盘右轮 / 右万向轮（6 个轮 / 脚轮实例仍在）；右侧横梁上不再有右臂本体。重建 / 重新生成资产后仍是 46 mesh 的 dual-arm 文件，裁剪逻辑不变。
- **来源**：上游 `meshes/cad/*.stl` **31** 个 + `meshes/so101/*.stl` **14** 个 + **1** 个程序化前轮胎 `proc:drive_tyre`（回转体，r=0.0425 m、w=0.0334 m、704 顶点 / 1,144 三角，左右前轮共用；上游轮胎 OBJ 未直接使用）= **46 个 mesh**（46 个唯一官方资产；v3 运行时全部仍被引用，共 51 个 visual 实例）；上游挂在 38 links 中的 28 个 link 上（69 条 visual 条目；10 个 link 无网格）；v3 运行时 26 links 中 20 个有视觉件、6 个为空。
- **修改**：1.50 mm 顶点聚类 + 42° 平滑法线重算；位置 u16、法线 i8、索引 u16 量化；按 12 个材质桶归并（`arm / servo / steel / alu / satin / rubber / dark / milky / pp / white / lens / pcb`）；只取机器人本体，丢弃 collision 网格、纹理与非机器人资产；前轮橡胶胎改为程序化回转体；上游 `tower_link__steel.obj` 缺失，该小件跳过（塔内钢件未建模）。原 STL 未入库。
- **v3 单臂裁剪（运行时修改声明）**：`pruneToSingleArm(model)` 删除右臂 9 个关节（`right_arm_mount_fixed`、`right_shoulder_pan`、`right_shoulder_lift`、`right_elbow_flex`、`right_wrist_flex`、`right_wrist_roll`、`right_gripper`、`right_gripper_frame_joint`、`right_tool_fixed`）+ 右腕相机 3 个关节（`right_wrist_camera_mount_fixed`、`right_wrist_camera_fixed`、`right_wrist_camera_optical_fixed`），以及对应 12 links / **18 个 visual 实例**；这是对 Apache-2.0 衍生几何的运行时删减，上游资产文件仍原样随仓库保留（见 [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md) §1）。
- **重建**：取上游完整 checkout（至少含 `meshes/{cad,so101}/*.stl`、`simulation/assets/leneo_description/{urdf,config}`），然后

  ```powershell
  python tools\build_leneo_meshes.py --src D:\path\to\leneo --out assets\leneo
  ```

  默认参数 `--src ..\_tmp_leneo`、`--out assets\leneo`、`--cell-mm 1.5`、`--angle 42`。`..\_tmp_leneo` 只是构建时的临时工作目录（上游 checkout 的本地副本），**交付前已清理，不属于交付内容**；重建时用 `--src` 指向上游 checkout 即可。脚本与 `reference/leneo/UPSTREAM.md` 记录了输入 / 输出与 SHA-256。生成后页面自动读取新 manifest，无需改代码。

### 第三方组件与许可（摘要；全文见 [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md)）

- **LeNeo** — Apache-2.0（`reference/leneo/LICENSE`、`NOTICE`）；本仓库的机器人几何为其仿真网格的修改派生，按 Apache-2.0 保留版权 / 许可 / 修改声明。
- **SO-101 / SO-ARM100** — TheRobotStudio，<https://github.com/TheRobotStudio/SO-ARM100>（`Simulation/SO101`，上游使用的版本 2026-09-24）；Apache-2.0；全文 [`reference/leneo/upstream/SO101_LICENSE.txt`](reference/leneo/upstream/SO101_LICENSE.txt)；来源与修改见 `upstream/SO101_MATCHING_README.md`、`upstream/LICENSES.md`。本仓库 14 个 `so101/` 网格即经 LeNeo 加前缀 / 修改后的 SO-101 部件，再由本项目简化。
- **MuJoCo Menagerie `robotstudio_so101` 腕相机** — The Robot Studio；Menagerie SO101 描述由 I2RT Robotics 整理；Apache-2.0。上游仅将**支架 / 镜头安装参数**（fovy 61°、640×480、12 g，参考非标定）用于腕相机结构件；v3 只保留**左腕相机**结构（右腕相机随右臂链裁掉），不出腕相机画面。上游归档未随附 Menagerie 许可证文件（在上游 `sources/SO101_MENAGERIE_LICENSE.txt`），`upstream/LICENSES.md` 有来源记录。
- **three.js r188** — MIT，Copyright © 2010-2026 three.js authors；未修改副本在 `vendor/three/`，全文 `vendor/three/LICENSE`。运行时实际引用 `three`、`OrbitControls`、`Sky`、`RoundedBoxGeometry`、`BufferGeometryUtils` 及其传递依赖。
- **现实墙色参考照片（v3，仅证据留档、不进运行时）** — 11 张 Pexels 照片，**Pexels License**（可免费使用、无需署名，作者已记录）；逐张文件 / 作者 / 来源页 / 下载日期 / 用途见 `reference/wall_colors/SOURCES.md`，许可与署名清单见 [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md) §7。照片只用于量测现实墙面颜色与整体色彩目标，不贴进场景、不被页面加载，也不表示作者认可本项目。
- **开发工具**（不随页面运行）：Python 3、Playwright（Apache-2.0）、Google Chrome、NumPy（离线网格导出 `build_leneo_meshes.py`）、esbuild（单文件打包 `build_single.mjs`，仅在构建时需要）；回归 / 出图脚本 `tools/test_v5.py`、`tools/shoot.py`。
- **运行时加载范围**：v5 单文件 `index.html` / `dist/robot_home_sim.html` 把 `styles.css`、`src/*.js`、`assets/leneo/*`、`vendor/three/*` 全部内联（机器人模型 / 网格在 `window.__LENEO_EMBED__`），页面运行时不请求任何外部文件；`reference/`、`tools/`、`docs/`、`screenshots/` 不参与运行；无 CDN、无字体 / 图片 / HDRI / 音频外链。

---

## 现实墙色参考与画面色彩校准（v3）

v3 的另一项改动是把六机位画面的墙色、白平衡与明暗校准到现实室内照片量测出的范围——不是凭感觉加暖，也不是把照片贴进场景。完整方法、参考照片逐张清单、ROI 坐标、改动参数与全部读数在 [`docs/color_calibration.md`](docs/color_calibration.md)；机器可读数据在 [`reference/wall_colors/metrics.json`](reference/wall_colors/metrics.json)；六视角「旧 × 新」对比总览见 [`calibration_before_after.jpg`](reference/wall_colors/calibration_before_after.jpg)；参考照作者 / 来源 / 许可在 [`SOURCES.md`](reference/wall_colors/SOURCES.md) 与 [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md) §7。

### 参考照片与验收区间

- **11 张 Pexels 现实室内照**（[`reference/wall_colors/`](reference/wall_colors/)，1600 px 长边 JPEG，2026-12-24 下载）：`target` 6 张（ref01 / 03 / 05 / 07 / 08 / 10，日光下中性偏暖的白墙，作校准目标）；`cool` 3 张（ref02 / 04 / 06，冷灰 / 灰米色墙，作「偏冷、偏灰」的上下文）；`warm` 2 张（ref09 / 11，钨丝灯下的暖墙，作「过暖、过黄」的上下文与黄昏氛围参考）。全部按 **Pexels License** 仅作证据留档，**不加载进页面、不贴进场景**。
- 在 6 张 target 照片上手工圈定 **14 个**干净墙面 / 天花 ROI（避开家具、灯罩、高光与深影），量出 sRGB、CIELAB(D65)、R:B 与 HSV 饱和度。落到渲染上的验收带（`metrics.json → acceptance.interval`）：

| 指标 | 验收区间 | 说明 |
|---|---|---|
| L*（明度） | 66.5 – 93.8 | 覆盖 target ROI 从偏暗的暖白到亮白；容许 LDR / ACES 的近似 |
| a*（绿 ↔ 红） | −0.9 … +4.8 | 近中性；不偏绿，略偏红可接受 |
| b*（蓝 ↔ 黄） | +0.5 … +8.0 | 参考 target 的 b* 为 −3.18…+6.48（负值来自 ref01 的冷日光白）；本项目所有房间是傍晚暖光 + 暖白漆，下限**刻意收紧到 +0.5**，要求微暖方向——偏蓝 / 冷灰不算命中 |
| R/B | 0.961 – 1.142 | 与 b* 呼应的色温约束 |
| 饱和度 | ≤ 0.143 | 现实白墙是低彩度表面 |

> 验收带是从真实照片量测推得的**区间**，不是某个单值：落入区间表示「像现实中的一面白 / 米色墙」，不表示等于某一张照片。`metrics.json → target` 保留 14 个 ROI 的原始分布与 6 张 target 照各自的均值；cool / warm 照片的读数只作对照，不进入验收带。**浅橡木地板**另有一组参考：target 5 块地板 ROI 均值 L 66.5 / a* 4.8 / b* 9.9、R:B 1.231、sat .191，guide 取 L 60–75、b 7–14、R:B 1.16–1.31、sat ≤ .24；地板 / 木色 / 机械臂等 9 个二级表面的前后读数在 `metrics.json → secondarySurfaces`（不参与墙色判定）。

### 六机位：校准前 → 校准后

**判定用无 HUD 的 raw 画面**（`tools/_color/capture.py --mode raw` 采的原始画布：只留 WebGL 画布，HUD、暗角、颗粒、扫描线都暂时隐藏）。[`screenshots/`](screenshots/) 成品六图是**带 HUD 的展示图**：HUD 的黑底 scrim 与面板会改变整帧统计，所以 `metrics.views.<view>.afterShot` 只作 informational，不用于判 FAIL；其中 HUD 未遮挡的墙 ROI（总览 3/3、客厅 4/4、FPV 1/1，共 8/8）仍全部落带，arm 的两块墙/顶被左上 logo 与标题遮住、不评（arm 的墙色只由 raw 证明）。

**室内四机位的墙面 ROI**（共 12 个检查区；每格为「中位 L* / a* / b*；b* 范围」）：

| 机位 | 检查区 | 校准前 | 校准后 | 通过 |
|---|---|---|---|---|
| 01 总览 | 3 | 75.2 / +0.6 / +4.4；+3.1 … +11.9 | 77.0 / +0.5 / +4.7；+4.3 … +6.6 | 2/3 → **3/3** |
| 02 客厅 | 6 | 82.5 / +0.6 / +2.8；+0.1 … +4.2 | 83.9 / +0.5 / +3.3；+2.6 … +4.1 | 5/6 → **6/6** |
| 03 FPV | 1 | 85.2 / +0.2 / +2.4 | 86.1 / +0.2 / +3.3 | 1/1 → **1/1** |
| 04 单臂 | 2 | 87.8 / +0.3 / +4.4；+3.8 … +5.1 | 88.3 / +0.2 / +4.4；+3.3 … +5.4 | 2/2 → **2/2** |

校准前只有两处墙区出带：总览一面墙过黄（b* 最高 +11.9，超过 +8.0），客厅一面墙偏冷（b* 最低 +0.1，低于 +0.5）。校准后 12 个区的 L* / a* / b* / R:B / 饱和度全部落带，四个室内机位的墙色中位值也更靠拢（总览 b* 范围 +4.3…+6.6、客厅 +2.6…+4.1、FPV +3.3、单臂 +3.3…+5.4）。

**全画面色彩验收**（六机位；`overview` 取 luma>0.06 的 active mask 排除夜间街景，覆盖约 59% 画面；其余为整帧；室外 bins / sunset 不套室内墙区间，只查白平衡、饱和度、亮度分布与高光 / 暗部剪切）：

| 机位 | 全局验收（前 → 后） | 饱和度均值 | 亮度 P50 | 亮度 P95 | R/G · B/G |
|---|---|---|---|---|---|
| 01 总览 | PASS → **PASS** | .184 → **.167** | .507 → **.539** | .841 → **.850** | 1.043→**1.033** · .896→**.905** |
| 02 客厅 | PASS → **PASS** | .190 → **.160** | .695 → **.720** | .885 → **.892** | 1.050→**1.037** · .934→**.941** |
| 03 FPV | FAIL → **PASS** | .337 → **.175** | .476 → **.616** | .746 → **.767** | 1.147→**1.046** · .780→**.896** |
| 04 单臂 | FAIL → **PASS** | .256 → **.204** | .400 → **.426** | .865 → **.869** | 1.094→**1.062** · .883→**.902** |
| 05 外景 / 四色桶 | PASS → **PASS** | .252 → **.242** | .567 → **.586** | .860 → **.868** | .995→**.990** · .931→**.933** |
| 06 黄昏 | FAIL → **PASS** | .624 → **.587** | .065 → **.065** | .548 → **.560** | 1.266→**1.220** · 1.113→**1.092** |

- 校准前：FPV 与单臂工位整体过黄、过饱和且偏暗（FPV 饱和度 .337、B/G .780、P50 .476；单臂 .256 / .883 / .400），黄昏过饱和（.624，验收 .30–.60）且高光不足（P95 .548，验收 .55–.92）；总览与客厅全局本来就在带内，但总览仍有一面墙 b* 出带。
- 校准后：**四个室内机位的墙面 ROI 12/12、六机位全局验收 6/6 全部通过**（`metrics.json → views.*.{before,after}`；`afterShot` 为带 HUD 的 informational 读数）。
- 二级表面也被带动：FPV 的主色偏——浅橡木地板——从 L 51.2 / b* 20.6 / R:B 1.642 / sat .395（橙红）变为 L 64.3 / b* 9.8 / R:B 1.201 / sat .168，落进地板参考范围；单臂白色外壳 R:B 1.106 → 1.048、sat .181 → .125（不再被暖光染橙）；深胡桃木餐桌 R:B 2.56 → 1.85（仍比参考木桌 1.52 暖，属文档化残余）。

### 调了什么、没动什么

- **色彩相关**（逐项旧值 → 新值见 [`docs/color_calibration.md`](docs/color_calibration.md) §6）：墙 / 顶 albedo 由冷白改暖白（`0xfffbf4` / `0xfff9f0`）；地板、橡木、胡桃木三组木纹降饱和并提亮（`textures.js`）；practical 点光增益 .60→.56、暖色上限 [1.0,.76,.56]→[1.0,.81,.65]；环境光总增益 1.16→**1.40**、基色去冷偏改中性暖白 [.272,.271,.272]；动态半球光 1.0→1.08；黄昏板画布按亮度向灰混 10%（`outdoor.js`）。**曝光 0.90、日光 / 补光 / 天空 / ACES 均未改**；`world.js`、`interior.js`、`robots.js`、`main.js`、HTML/CSS 未动。
- **没有动**：户型、家具、碰撞体、电梯、四色桶、可拾取物与任务逻辑；v3 的另外两项（单臂裁剪、6 机位）与色彩校准互不依赖。场景几何与光照烘焙管线沿用，六图只是按最终灯光重拍。
- **不是物理光照 / 色度计标定**：参考照来自公开授权的现代公寓，不是本户型实拍，也不保证同一涂料 / 相机白平衡；屏幕、ACES 色调映射与程序化贴图都会带来差异。校的是「照片参考下的可解释区间」，不是分光光度读数。参考照不参与运行时渲染。
- **复现 / 复核**：量测工具在 [`tools/_color/`](tools/_color/)（`fetch_refs.py` 下载并转存参考照 → `measure_refs.py` 量目标 → `capture.py` 取 raw → `shoot.py` 重拍 HUD 六图 → `measure_render.py` 量墙 / 顶 ROI、整帧与 afterShot → `measure_secondary.py` 量地板 / 木色 / 机械臂等 9 个二级表面 → `make_compare.py` 生成对比图）；完整命令与默认路径见 [`docs/color_calibration.md`](docs/color_calibration.md) §8。**raw 证据帧**（before / after 各 6 张 + r1–r3 迭代帧）与单视角对比条随交付归档在 [`reference/wall_colors/evidence/`](reference/wall_colors/evidence/)；核对前后读数直接看 [`metrics.json`](reference/wall_colors/metrics.json) 的 `views`、`secondarySurfaces`。

---

## 已知限制

**机器人 / 仿真**

1. **不是物理仿真**：没有 MuJoCo / Isaac、刚体动力学、接触求解、摩擦或电机模型；运动是运动学驱动 + 简化重力下落。不保证稳定性、真实抓取或承载；本仓库只做运动学 / 视觉复现，**未建模质量 / 惯量**（派生 `assets/leneo/robot_model.json` 不含 `mass` / `inertial` 字段），因此不给出单臂整机质量；上游 `model_parameters` 中的 effort / velocity 等只是 *engineering starting values*（起始估计），不是实测规格；本页面也不宣称负载能力、夹持力或续航。
2. **夹持是显式辅助**：位置容差 + 夹爪阈值绑定 / 释放，没有指面间隙、抓取力、抗滑移或跌落动力学；物件贴身刚性跟随；`sim.grasp` 可在 0.12 m 内强制绑定。它只服务演示与手动玩法，不能当作抓取策略评估平台。
3. **碰撞范围有限**：只有底盘（半径 0.33 m 圆）对静态场景与可拾取物的阻挡；单臂与塔、单臂与家具 / 门框 / 电梯壁、夹爪与物件互撞均未检测，可能出现穿模（v3 只有一只臂，不存在臂–臂）；`H` / 自动演示不会因路径中有轻小物件而失败（仅有软停）。
4. **几何是派生 + 简化**：1.5 mm 聚类、42° 法线、u16/i8 量化、12 材质桶、PP 罩 alpha 0.94（透视 0.24）为近似；前轮胎为程序化回转体、塔内钢件 `tower_link__steel` 缺失；collision 几何与纹理未带入。外观颜色 / 材质不应当作工业设计定稿或实物标定。
   **v3 单臂**不是上游另有一套单臂 CAD：它是在运行时把官方 dual-arm 树裁掉右 SO-101 链的派生（25 joints / 26 links / 51 个 visual mesh 实例，46 个唯一官方 mesh 资产），右肩上保留横梁安装位；上游资产文件未改；只有左臂可操控，`Tab` 只提示，`?arm=right` / `setSide('right')` / `grasp('right')` / `setArmPose('right', …)` 均无效。

**相机 / 任务**

5. **FPV 的 58° / 640×480 是假设**（按参考页截图比例推出）；D435 光学位与 −45° 俯角来自 URDF 几何。真机 FOV / 内参 / 深度未标定；页面 FPV 是普通 3D 渲染，不提供深度流；腕相机（v3 仅左腕结构）无画面；FPV HUD 的相机规格是静态文字，不随 lift 变化。
6. **TASK 02 只能手动**，没有上游对应；`runTask(2)` 返回 `manual`。TASK 01 自动演示是网页端左臂适配（约 30.9 s，以报告为准），不是上游 MuJoCo `--demo-pick-orange` 的复刻；上游 DemoCamera 导演切镜、腕相机流、双 SO-101 并行控制、现代厨房 / leisaac 橙子场景、`--command-file`、`--quality full` 等均未移植（逐项见 `docs/leneo_parity.md`）。
7. **静态文案**：HUD 的 FPV 规格（`#fpvSpec`）、`data-*` 提示是静态字符串，不随 lift 实时改写；控制说明以本文与代码为准。
8. **自动演示的假设**：超时 150 s（单相位 40 s）；依赖橙子 / 餐桌 / 电梯几何与初始位姿；若手动模式下先把橙子拿走或放到别处，演示会先 `resetWorld` 还原。演示中外部改状态可能使其卡住并失败（会如实报告 `stuck at <phase>`）。

**场景 / 渲染 / 验证边界**

9. **场景 v4 按真实住宅照片重建**：v4 取消 v3 的 X 镜像（恢复原始东边套朝向），客餐厅地面改浅灰大理石大砖、顶面加周边跌级灯槽 + 暖白 LED 线光、餐桌上方改黄铜线性管灯、沙发换燕麦色皮直排 + 3 靠垫、新增沙发南端青铜 console、茶几改白大理石双圆 + 古铜鼓座、电视墙换烟熏石大板 + 古铜边 + 低柜灯带、餐桌改椭圆白灰脉大理石 + 古铜鼓形底座 + 餐椅、厨房改深咖柜体 + 黑色台面 / 嵌入式电器、窗下加通长飘窗坐凳 + 左角边柜 + 窗前小方几、窗外改屋顶露台 + 灰白住宅楼群、光照改中性偏暖的阴天白天（曝光 0.80、日光 / 补光 / 天空 / 环境基色随 v4 调整）。**colliders 与可拾取物落点保持原几何位置不变**（仅随东边套取符号），因此导航 / TASK 01 / TASK 02 逻辑与 v3 相同。表中净宽 / 动线仍是 v1 场景阶段实测（v4 仅按 X 取反换算），未重测。光照 / PBR 是视觉近似，是「照片风格近似」而非逐像素重建；CPU 烘焙让启动需要数秒且随机器变化。
10. **墙色校准是「照片级参考」，不是色度计标定**：参考照片来自公开授权的现实室内（Pexels，现代公寓 / 客厅 / 餐厅 / 走廊 / 卧室，多为自然光），**不是本户型实拍**，也不保证是同一涂料 / 相机白平衡；量测对象是照片中无遮挡、非高光、非深影的墙面区域，得到的是 sRGB / CIELAB 目标区间。**验收以无 HUD raw 为准**：校准后 4 个室内机位的 12 个墙 / 顶 ROI 全过（before 10/12），六机位全画面 guide 6/6（before 3/6）；带 HUD 的成品六图只作 informational（未遮挡的 8 块墙 ROI 8/8）。仍有残余偏差：地板 a* 偏低、深胡桃木仍比参考木桌暖、arm 的 P50 与 sunset 的 P95 余量很小；屏幕、ACES、程序化贴图与参考照片的相机响应差异仍在，参考照片不参与运行时渲染。详见 [`docs/color_calibration.md`](docs/color_calibration.md) 的「局限」。
11. **性能随机器与负载波动**：FPS、draw calls、三角形数、加载与烘焙耗时以现场 `tools/test_v5_report.txt`、`window.__BAKE__`、`state()` 为准；旧版本数字（v4 的 194 项；v1 的 386 项；v2 双臂的 166 项 / 1,288,361 tris / 114.6 fps 等）只属于各自历史快照，不再代表当前 v5（旧报告已移入 `tools/archive/`）。
12. **交互范围**：桌面 Chrome（WebGL2）为主；未做移动端 / 触屏适配；没有 `B` 复位视角、没有中键平移；`Esc` 不关闭页面；浏览器失焦 / 隐藏会清键。`?arm=right` / `?mode=right` 等选臂旧参数在 v3 是无效果的兼容输入（恒左臂），已由回归核对，未在多浏览器上逐一验证。
13. **测试证据**：v5 回归脚本与报告（`tools/test_v5_report.txt`）是交付时快照；`tools/_color/` 与 `screenshots/` 可能因重跑而更新。若本文与 `tools/test_v5_report.txt` 或代码冲突，以**代码与报告**为准，并请报一个 issue。

---

## 自动化验证

### v5 回归（当前）

[`tools/test_v5.py`](tools/test_v5.py) 用 Playwright 驱动本机无头 Chrome，对 8787（或 `--file` 直接 `file://` 打开单文件 `index.html`）跑 **29 项检查**：

| 段 | 覆盖 |
|---|---|
| A 单文件交付（A01–A06） | `index.html` 非空；`dist/robot_home_sim.html` 与 `index.html` 逐字节一致（sha256）；无外链样式 / 脚本 / importmap；机器人模型与网格内嵌 `__LENEO_EMBED__`；无 JS 运行时错误；`file://` 离线直开可运行（默认 `fpv`） |
| B UI 精简（B01–B08） | `.brand` 与 `#caption` 已删；视图仅 3 项 `01 总览 / 02 第一视角 / 03 垃圾点`；默认 `fpv`（不剖视、FPV HUD 开）；`.env-mini`；按键说明折叠进 `#keys-fold`（dock ≤150 px 高）；按键文案与新速度一致；关节列表折叠进 `#joints-fold`；点 `01 总览` 进剖视、再点 `02 第一视角` 回 `fpv` |
| C 速度与同控（C01–C08） | `spec`：`LINEAR 0.45 m/s · ANGULAR 1.65 rad/s · LIFT_RATE 0.25 m/s · ARM_RATE 1.8 rad/s`；W 0.5 s = 0.225 m；A/D 0.5 s = ±0.825 rad；Q/E 0.4 s = ±0.10 m；J/K 0.5 s = ±0.9 rad；**W + J 同按** 0.5 s → 前进 0.225 m 且 J2 +0.9 rad；**Space 只停底盘与升降**（0.3 s 位移 0，J2 仍 +0.54 rad）；Digit6 夹爪 K 合 / J 开（±0.72 rad） |
| D TASK 02 路线（D01–D03） | 34 个动作（`setKey` + `stepSim` 确定性推进）完成取袋 → 折叠 → 进电梯 → 1F → 投绿桶：`trashDone=true, binned=true`、手上清空；仿真耗时 **75.5 s**（< 180 s）；toast「厨余垃圾已投入 绿色厨余桶 · 任务完成 ✓」 |
| E 演示服务（E01–E04） | `mini_code_omni/docs/deploy` 演示脚本齐全；8787 仿真页 / 9022 engine / 7501 客户端在线 |

**当前结果（2026-12-25）：29 / 29 PASS**（详见 [`tools/test_v5_report.txt`](tools/test_v5_report.txt)；`index.html` 与 `dist/robot_home_sim.html` 均为 2,643,668 B ≈ 2582 KB，`sha256 1504e15bf033…`；`file://` 离线打开通过）。

### v4 回归（归档，仅历史对照）

旧 194 项 v4 测试已移至 [`tools/archive/test_leneo_v4.py`](tools/archive/test_leneo_v4.py)，报告 [`tools/archive/test_report_v4.txt`](tools/archive/test_report_v4.txt)（v4 场景 / 六机位 / 墙色校准复核 / TASK 01 30.92 s 自动演示等）。v5 删除了 `客厅 / 单臂 / 黄昏` 入口并改了速度与键位，旧脚本不再适用于当前版本，读数不要与 v5 混用。

> 说明：`python tools\test_v5.py` 需先启动 `node server.mjs`（默认 `127.0.0.1:8787`），除非用 `--file`；重跑会覆盖 `tools/test_v5_report.txt`。v1 的 386 项旧脚本 / 报告与 v2 双臂的 166 项归档在 [`tools/archive/`](tools/archive/README.md)，仅作历史对照，**不代表当前版本**。

---

## 许可与声明

- 本项目自有代码、场景几何、程序化贴图、UI 与文案：Copyright © 2026 HABITAT / 04 contributors，MIT——全文见根 [`LICENSE`](LICENSE)，`package.json` 的 `license` 字段同为 `MIT`。根 `LICENSE` 的 scope note 与本文一致：MIT **不含**第三方材料——`assets/leneo/` 的机器人派生网格按 Apache-2.0 及上游 NOTICE 提供（见 [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md)），`vendor/three/` 为 three.js 的 MIT 副本（`vendor/three/LICENSE`）。
- 本项目是独立作品，与 LeNeo 项目及其作者、TheRobotStudio、I2RT Robotics 等**无隶属关系，也未获其背书**；"LeNeo"、"SO-101" 等名称仅用于署名、来源说明与兼容性描述。
- 完整第三方组件、版权、许可全文与修改声明见 [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md)；上游证据归档见 [`reference/leneo/UPSTREAM.md`](reference/leneo/UPSTREAM.md)；逐项功能对齐见 [`docs/leneo_parity.md`](docs/leneo_parity.md)。
