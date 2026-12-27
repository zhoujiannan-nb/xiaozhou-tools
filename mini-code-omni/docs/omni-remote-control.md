# 通用操控：模型自主 + 手机 APP 遥控（R11）

> 对应需求：`REQUIREMENTS.md` R11 / H1–H3。
> 代码：`docs/deploy/remote_control.py`（`SimRobot` / `ControlState` / `PAGE_HTML` / HTTP 服务）。
> 证据：`docs/evidence/remote_control/`（`mock_test.txt`、`sim_test.json`）。

## 1. 目标

用户原话（R11）：通用机械臂，「通过摄像头的方式……类似于像操控遥控挖机这种感觉……去进行一个抓取的遥控……整个模拟的仿真环境理论上是可以通过机器人去操控，也可以通过遥控器操控……手机 APP 遥控……遥控它的摄像头的翻转，然后遥控它的机械臂的拿取」。

落地为三件事：

1. **H1 手机 APP 遥控页面**：移动端友好的 Web 页面（`GET /`），含实时相机画面 + 遥测 HUD + 按钮组：底盘（W/A/S/D）、云台（T/G 俯仰、Z/X 左右）、升降（Q/E）、机械臂关节选择（1–6，6=夹爪）、关节 −/+（J/K）、夹爪合/开（6+J / 6+K）。
2. **H2 双控制源**：同一仿真环境既可由模型自主（`mode=auto`）也可由人工遥控（`mode=manual`），动作走**同一套动作语言**（`hold/key/wait/done`）；切到 manual 时先 `POST 9022/live/session/abort` 让模型任务停下（接管），auto 模式下拒绝遥控动作。
3. **H3 机械臂低成本方案**：不训练专用垂直模型——夹取靠「摄像头画面 + 标定技能序列（`SKILLS_HONEST`：pick 17 步 / drop 3 步）+ 监督器逐步提示」，遥控时靠「相机画面 + 关节/夹爪按钮」人工视觉伺服。

## 2. 架构

```
手机浏览器 ──HTTP──> remote_control.py :8791
                      ├─ GET  /            手机页面（PAGE_HTML）
                      ├─ GET  /telemetry   位姿/升降/云台/夹爪/关节/手持/楼层
                      ├─ GET  /frame.jpg   相机帧（优先 7501 会话帧，回退 CDP 截图）
                      ├─ GET  /mode /health /events
                      ├─ POST /action      {action: hold|key|wait|reset, key, ms}
                      ├─ POST /mode        {mode: manual|auto}
                      └─ POST /reset
                            │
                            ├─ --driver sim  → CDP 9333 → 8787 仿真页 window.__SIM__
                            │                  pressKey/releaseKey（KeyW…Digit6）
                            └─ --driver mock → robot_bridge.MockRobot（无仿真）
```

- **动作语言一致**：页面按住按钮时每 260 ms 发一次 `{"action":"hold","key":"W","ms":260}`，与模型输出的 `hold W 260` 完全同构；关节选择发 `{"action":"key","key":"6"}`。
- **接管语义**（`ControlState.set_mode`）：
  - `manual → auto`：记录 `release` 事件；
  - `auto → manual`：`POST 9022/live/session/abort`（停掉模型正在跑的任务），记录 `takeover` 事件；
  - `auto` 下 `source=remote` 的动作被拒绝（`executed:false, error:"auto mode: remote control disabled (take over first)"`）；
  - `manual` 下 `source=auto` 的动作被拒绝（`error:"manual mode: autonomy paused"`）。
- **遥测**（`SimRobot.telemetry`）：`x/z/yaw/yawDeg/lift/speed/odometer/level/tilt/pan/grip/held/sel/joints/trash/done/toast/view`，全部来自 `window.__SIM__.state()`（遥控端是操作者界面，允许读仿真状态；机器人自主链路仍走 `RobotBackend` 去真值化接口，见 R9）。

## 3. 页面（H1）

`PAGE_HTML`（约 8 KB，单文件内联 CSS/JS，无外部依赖）：

| 区域 | 控件 | 动作 |
|---|---|---|
| 顶部相机 | `<img src="/frame.jpg">` 每 220 ms 刷新 + HUD（坐标/朝向/楼层/升降/夹爪/手持） | — |
| 模式栏 | 「遥控」「自主」两个按钮 | `POST /mode` |
| 底盘 | ▲前进 W、◀左转 A、▼后退 S、▶右转 D | `hold` |
| 云台 | ▲抬头 T、◀左看 Z、▼低头 G、▶右看 X | `hold` |
| 升降 | 升 Q、降 E | `hold` |
| 机械臂 | 关节 1–6（6=夹爪）、关节− J、关节+ K | `key` / `hold` |
| 夹爪 | 夹爪合（6+J）、夹爪开（6+K） | `key 6` + `hold J/K` |

移动端适配：`viewport` 禁止缩放、按钮 `min-height:58px`、`touch-action:none`、`pointerdown/up/cancel/leave` 处理按住/松开；窄屏 2 列、宽屏 3 列。

## 4. 实测

### 4.1 mock 驱动（无仿真）

`python -X utf8 docs\deploy\remote_control.py --driver mock --host 127.0.0.1 --port 8791`，测试脚本 `docs/evidence/remote_control/mock_test.txt`：

- `GET /` → 8022 bytes，页面含 `data-hold="W"`、`data-hold="T"`、`data-hold="J"`、`data-hold="Q"`、`data-key="6"`；
- `GET /health` → `{"ok": true, "driver": "mock", "mode": "manual"}`；
- `POST /action {"action":"hold","key":"W","ms":200}` → `executed:true`；`{"action":"key","key":"6"}` → `executed:true`；
- `POST /mode {"mode":"auto"}` → 遥控动作被拒（`executed:false, error:"auto mode: remote control disabled (take over first)"`）；
- `POST /mode {"mode":"manual"}` → 遥控动作恢复 `executed:true`，`/events` 出现 `release` / `takeover` 事件。

### 4.2 sim 驱动（真实 8787 仿真页）

`python -X utf8 docs\deploy\remote_control.py --driver sim --host 127.0.0.1 --port 8791`，测试脚本 `test_remote_sim.py`，结果 `docs/evidence/remote_control/sim_test.json`（每步记录 before/after 遥测）：

| 步骤 | 动作 | before → after |
|---|---|---|
| reset | `POST /reset` | 机器人回到起点 (1.8, −1.35) yaw −180°，`held=[]`，`trash=todo` |
| 底盘前进 | `hold W 700` | z −1.35 → −1.666（前进 0.32 m，yaw 不变） |
| 底盘左转 | `hold A 500` | yaw −180° → −132.4°（+47.6°） |
| 云台俯仰 | `hold T 500` | tilt −45° → +1.1° |
| 云台左右 | `hold Z 500` | pan 0° → +46.1° |
| 升降 | `hold Q 600` | lift 0 → 0.150 m |
| 选夹爪 | `key 6` | `sel` shoulder_pan → gripper |
| 夹爪合 | `hold J 400` | grip 1.571 → 1.745 rad，joint6 90° → 100° |
| 选关节 1 | `key 1` | `sel` → shoulder_pan |
| 关节 1 + | `hold K 400` | joint1 0° → −41.3° |
| 切自主 | `POST /mode auto` | 遥控动作被拒：`executed:false, error:"auto mode: remote control disabled (take over first)"` |
| 切回遥控 | `POST /mode manual` | 记录 `release` → `takeover` 事件；遥控动作恢复执行（x 1.80 → 1.70，z −1.67 → −1.76） |
| 相机帧 | `GET /frame.jpg` | 41992 bytes，JPEG 魔数 `FF D8` 正确 |

> 修复记录：`SimRobot` 最初在 HTTP 服务线程里直接调用 Playwright 同步 API，报 `Cannot switch to a different thread`（telemetry 全 `ok:false`）。已改为 `_PwWorker` 单线程队列（所有 Playwright 调用 marshal 回创建线程），mock 与 sim 两种驱动均通过。

## 5. 机械臂低成本方案（H3）

- **自主夹取**：不训练专用抓取模型。`SKILLS_HONEST` 给出标定好的夹取序列（pick 17 步：细对准到夹取位 `offset [0.151, 0.387]`、朝向 180°、L0 层；drop 3 步：投放位 `offset [-0.299, -1.044]`、朝向 0°、L1 层），监督器 `_skill_hint` 逐步把「下一步只输出这一行」告诉模型，模型照抄执行；夹爪开合/升降/关节由 `key 6` + `hold J/K`、`hold Q/E` 完成。run14（非 honest，512px）用该方案完成 TASK 02（`done=True binned=True`）。
- **人工遥控**：手机页面实时显示相机画面，操作者用关节 1–6 选择 + J/K 微调 + 夹爪合/开完成抓取，即「摄像头视觉伺服」——和遥控挖机一样靠画面判断，不需要额外模型。
- **与模型自主共用同一套动作语言**：`hold/key` 的键位语义（W/S/A/D、T/G/Z/X、Q/E、J/K、1–6）在仿真、真实机器人桥（`robot_bridge.py` ROS2 映射）与手机页面三处一致。

## 6. 复现

```powershell
# 手机遥控（仿真页，需 8787 + 9333 在线）
python -X utf8 docs\deploy\remote_control.py --driver sim --host 0.0.0.0 --port 8791
# 手机与 PC 同一 Wi-Fi：浏览器打开 http://<pc-ip>:8791/

# 无仿真自测
python -X utf8 docs\deploy\remote_control.py --driver mock --host 127.0.0.1 --port 8791
```

## 7. 局限与后续

- `--driver sim` 直接读 `window.__SIM__.state()` 做 HUD 遥测（操作者界面）；若要接真机，把 `SimRobot` 换成 `HttpRobotBackend`/`robot_bridge` 的 `/telemetry`、`/frame.jpg`、`/action` 即可（接口同构）。
- 页面按住按钮是「重复短 hold」而非长按单次 hold，网络抖动时可能略滞后；后续可改为服务端定时器保持按键。
- 云台/机械臂的精细抓取仍依赖标定参数（`SKILLS_HONEST` 的 offset/yaw），换机器人需要重新标定（见 `docs/omni-real-robot-migration.md` 标定项）。
