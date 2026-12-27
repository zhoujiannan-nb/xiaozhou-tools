# 真实机器人迁移指南（sim → real）

> 对应需求 **R5**（见仓库根 `REQUIREMENTS.md`）：机器人必须可以迁移到线下真实环境。
> 本文说明 v6 机器人栈里**哪些是硬件无关的**、**哪些是仿真专用的**、以及**怎么把同一套
> 监督器 / 空间记忆 / 动作语言接到真实机器人上**。

---

## 1. 原则

1. **监督器核心不碰 `window.__SIM__`**：`omni_robot_7501.py` 只通过 `RobotBackend`
   接口读遥测（位姿 / 2D 激光 / 关节 / 夹爪 / 升降 / 云台）并维护 `HomeMap`；
   仿真真值校验（`__SIM__.pickables` / `foodBin`）是**可关闭的仿真专用 QA 预言机**。
2. **动作语言硬件无关**：模型只输出 `hold / key / note / wait / done`；按键语义
   （`W/S/A/D` 底盘、`J/K` 关节/夹爪、`E/Q` 升降、`T/G` 云台、`1..6` 选关节）由
   机器人桥映射到真实执行器。
3. **仿真专用能力全部隔离在后端/开关里**：`resetWorld`、`setView('fpv')`、真值校验、
   仿真 UI 的 `toast`/`done` 字段。真实后端 `supports_ground_truth=False`、
   `supports_view_switch=False`、`supports_reset=False`，监督器自动跳过它们。

---

## 2. 架构分层（同一套上层，换底层）

```
┌─────────────────────────────────────────────────────────────────────────────┐
│ 模型侧（不变）：gpu8 sidecar :9012（robot autonomy mode + context 拉取握手）  │
│                 → vLLM :9010（Qwen3.8-27B-FP8）                              │
└───────────────────────────────┬─────────────────────────────────────────────┘
                                │ WebSocket /ws/sessions/<sid>
┌───────────────────────────────▼─────────────────────────────────────────────┐
│ 9022 engine（SessionService）                                                │
│   仿真：BrowserStream（隔离 Chrome CDP:9333 → 8787 仿真页）                   │
│   真机：RobotStream（robot_live.py）→ GET /frame.jpg / POST /action          │
└───────────────────────────────┬─────────────────────────────────────────────┘
                                │ HTTP（robot_bridge.py 契约）
┌───────────────────────────────▼─────────────────────────────────────────────┐
│ 监督器 omni_robot_7501.py（硬件无关）                                         │
│   RobotBackend.read() → pose + scan → HomeMap.observe() → brief()            │
│   executed_steps → note 记地标（真机模式不做真值校验）                         │
│   仿真：SimBackend（CDP + __SIM__）                                           │
│   真机：HttpRobotBackend（GET /telemetry）                                    │
└─────────────────────────────────────────────────────────────────────────────┘
```

---

## 3. 接口契约

### 3.1 监督器侧：`RobotBackend`（`docs/deploy/robot_backend.py`）

| 方法 | 说明 | Sim | Http（真机） |
|---|---|---|---|
| `ready(timeout)` | 后端就绪 | `__SIM__` 存在 | `GET /telemetry` 可读 |
| `read()` | 返回规范遥测（见 §3.2） | CDP `evaluate(TEL_JS)` | `GET /telemetry` → `normalize_telemetry()` |
| `keep_fpv()` | 保持第一视角 | `setView('fpv')` | 恒 `True`（相机固定 FPV） |
| `ground_truth()` | 仿真真值（仅 QA 校验） | `__SIM__.pickables/foodBin` | `None` |
| `object_pose(name)` | 物体位姿感知（夹取/投放技能用） | `__SIM__.pickables/foodBin`（仅 `gt_verify` 开时） | `GET /objects`（相机检测+深度/已知地图） |
| `reset()` | 重置世界 | `resetWorld()` | 不调用（`supports_reset=False`） |
| `close()/disconnect()` | 释放连接 | 关 CDP | 无操作 |

`supports_ground_truth` / `supports_view_switch` / `supports_reset` / `supports_object_pose`
能力位决定监督器是否启用仿真专用逻辑；`--no-gt-verify` 可强制关闭真值校验（真机默认关闭）。

> **`object_pose` 的定位**：监督器核心（遥测→地图→路线→动作记录）不需要它；
> 只有「标定技能」（夹取/投放）需要知道物体在哪。仿真里用 `__SIM__` 真值作为
> 感知替身（仅 `gt_verify` 开时），真机上由相机检测 + 深度/已知地图通过
> `GET /objects` 提供同一 schema —— 这是可替换的感知输入，不是仿真专有依赖。
> `--no-gt-verify` 时仿真也不会使用真值物体位姿（技能提示自动关闭）。

### 3.2 规范遥测 schema（`normalize_telemetry` 兼容 ROS 风格字段）

| 字段 | 含义 | 单位 | 真机来源（ROS2 示例） |
|---|---|---|---|
| `level` | 楼层 id（`apt`/`street` 或配置的任意名） | — | 楼层估计 / 电梯状态 / 地图匹配 |
| `x, z` | 世界坐标 | m | `/odom` 或 SLAM `/amcl_pose` |
| `yaw` | 航向（0=+Z，+90°=+X，与仿真同约定） | rad | `/odom` quaternion → yaw |
| `odom` | 累计里程 | m | `/odom` |
| `scan` | `{angles:[deg], ranges:[m]}` 360° 2D 激光 | deg / m | `/scan`（`angle_min/angle_increment/ranges` 自动换算） |
| `lift`, `liftMm` | 桅杆高度 | m / mm | 升降电机编码器 |
| `jointsDeg` | 机械臂关节角 | deg | `/joint_states` |
| `sel`, `selName` | 当前选中关节 | — | 控制端状态 |
| `grip` | 夹爪 0=张开..1=闭合 | — | 夹爪编码器/电流 |
| `held` | 手持物体名列表 | — | 夹爪状态 + 物体检测（真机需自行判定） |
| `tilt` | 相机世界俯仰（负=朝下） | deg | 云台编码器 |
| `done` / `item.binned` | 任务完成 | bool | 真机需传感器/人工确认（见 §6） |
| `toast` / `view` | 仿真 UI 字段 | — | 真机可留空/默认 `fpv` |

### 3.3 机器人桥 HTTP 契约（`docs/deploy/robot_bridge.py`）

| 端点 | 方法 | 说明 |
|---|---|---|
| `/telemetry` | GET | 返回遥测 JSON（规范或 ROS 风格，`normalize_telemetry` 归一化） |
| `/frame.jpg` | GET | 机器人 FPV 相机 JPEG 帧（engine `RobotStream` 轮询） |
| `/objects` | GET | 可选：物体位姿感知 `{"objects":[{"name":"Food waste bag / 06","x":5.05,"z":-1.62,"floor":"apt"},...]}`（夹取/投放技能用；真机由检测器+深度提供） |
| `/action` | POST | 执行一个动作：`{"action":"hold","key":"W","ms":1200}` / `{"action":"key","key":"6"}` / `{"action":"note","text":"厨房"}` / `{"action":"wait"}` / `{"action":"done","summary":"..."}` |
| `/reset` | POST | 可选（仅 mock/仿真；真机忽略） |

### 3.4 engine 侧：`RobotStream`（`examples/plugins/computer-use/robot_live.py`）

启动会话时把 `browser: true, browser_url: ...` 换成：

```json
{"robot": true, "robot_url": "http://<robot-host>:8790", "fps": 8, "max_side": 896,
 "grid": false, "jpeg_quality": 62, "history_frames": 0, "recent_steps": 4,
 "max_tokens": 32, "frame_tokens": 448, "post_settle_s": 0.0, "fresh_timeout_s": 3.5}
```

`RobotStream` 实现与 `BrowserStream` 相同的接口（`start/stop/state/current_jpeg/
lookup_meta/frame_with_meta/execute_action/set_action_overlay`），`virtual_input=True`，
`state().kind == "robot"`。`SessionService._handle_action` 的 `virtual_input` 分支直接
调用 `stream.execute_action(action, meta)` → `POST {robot_url}/action`。

---

## 4. 动作语言 → 真实执行器映射

| 模型输出 | 仿真语义 | 真机映射（建议） |
|---|---|---|
| `hold W ms` / `hold S ms` | 前进 / 后退 | `/cmd_vel.linear.x = ±v`（限速，如 0.3 m/s），`ms` 后归零 |
| `hold A ms` / `hold D ms` | 左转 / 右转 | `/cmd_vel.angular.z = ±ω`（限速，如 1.5 rad/s） |
| `hold E ms` / `hold Q ms` | 降 / 升桅杆 | 升降电机速度指令（限位保护） |
| `hold T ms` / `hold G ms` | 云台上仰 / 下俯 | 云台 pitch 速度（限幅） |
| `hold Z ms` / `hold X ms` | 云台左 / 右 | 云台 yaw 速度（限幅） |
| `hold J ms` / `hold K ms` | 关节减 / 增（选中夹爪时开 / 合） | 选中关节速度 / 夹爪开合 |
| `key 1..6` | 选关节（6=夹爪） | 控制端选中通道 |
| `note 名称` | 语义地标（不移动） | 监督器按遥测位姿记入 `HomeMap` |
| `wait` | 等 250 ms | 原地等待 |
| `done 摘要` | 任务结束 | 结束会话（真机建议二次确认） |

> 安全：真实机器人桥必须在 `/action` 里做**限速、限位、超时归零、急停/看门狗**；
> `hold` 的 `ms` 上限（仿真 20 s）在真机上应更短，且任何通信中断都必须让底盘停住。

### 4.1 标定技能（机器人档案，`--skills skills.json`）

夹取/投放这类需要精确关节时序的动作，监督器**不执行**，只在简报里告诉模型
「下一步该输出哪一行」（和路线提示一样），动作仍由模型自己输出。技能参数是
**机器人档案**（硬件相关），不是监督器逻辑：

```json
{
  "pick": {"object": "Food waste bag", "offset": [-0.151, -0.387], "yaw": 0.0,
           "actions": [["hold","E",780], ["hold","K",20], ["key","2"], ["hold","J",2020], ...]},
  "drop": {"object": "foodBin", "offset": [0.299, 1.044], "yaw": 180.0,
           "actions": [["key","6"], ["hold","J",540], ["wait",1.2]]}
}
```

- `offset`/`yaw`：技能起始位姿相对物体（`object_pose` 给出的 `x,z,floor`）的偏移与朝向；
  仿真默认值来自 v5 标定路线（夹取位 (4.899, −2.007) yaw 0°；投放位 (−3.161, 8.544) yaw 180°）。
- `actions`：标定好的关节/夹爪时序（`hold 键 毫秒` / `key 关节` / `wait`）。
- 真机：用 `--skills` 传入本机标定结果（或换成自己的抓取技能）；没有 `object_pose`
  时技能提示自动关闭，模型仍可按通用规则（系统提示词第 6 条）手动操作。
- 换层：`ELEVATOR_DOOR` / `ELEVATOR_ENTER_YAW`（`omni_robot_7501.py`）是仿真电梯门坐标，
  真机应改为电梯口地标或 `--map-config` 提供。

---

## 5. 真实部署步骤

1. **机器人主机**：实现/适配 `robot_bridge.py`（`--driver ros2` 骨架已给出话题映射：
   `/odom`、`/scan`、`/joint_states`、相机、`/cmd_vel`、机械臂/夹爪/升降/云台），
   或按 §3.3 契约写一个厂商 SDK 适配器；启动后 `GET /telemetry`、`GET /frame.jpg` 可访问。
2. **地图配置**（可选）：`--map-config floors.json`，格式：
   ```json
   {"floors": {"floor1": {"label": "1F", "x0": -10, "z0": -10, "res": 0.1, "w": 200, "h": 200}},
    "aliases": {"1f": "floor1", "2f": "floor2"}}
   ```
   `spatial_memory.configure_floors()` 会替换/扩展默认的仿真楼层边界（`apt`/`street`）。
3. **启动监督器（真机模式）**：
   ```powershell
   python -X utf8 docs\deploy\omni_robot_7501.py --backend http `
     --robot-url http://<robot-host>:8790 --no-gt-verify `
     --map-config floors.json --out docs\evidence\real_run.json
   ```
   `--backend http` 时 `gt_verify` 自动为关；`--no-gt-verify` 可显式强制关闭。
4. **engine 会话**：`omni_robot_7501.py` 在 `--backend http` 时自动用
   `{"robot": true, "robot_url": ...}` 启动会话（`start_session`），无需改 7501/9022 代码。
5. **标定项**（真机必做）：
   - 相机内参 / 安装外参（FPV 画面与车体坐标一致）；
   - 激光安装角与量程（`scan.angles` 以车头 0°、+左 −右 为约定）；
   - 轮距 / 里程计比例（`hold W ms` 的位移与仿真 0.45 m/s 对齐，或改桥的 `SPEED`）；
   - 云台零位与 `tilt` 世界俯仰换算（仿真默认 −45°）；
   - 夹爪开合 `grip` 0..1 与 `held` 判定。
6. **安全**：急停按钮、底盘限速、动作超时归零、通信看门狗、人工旁路；
   真机模式不做 `resetWorld`，`done` 需人工/传感器确认。

---

## 6. 与仿真的差异 / 已知限制（如实）

| 项 | 仿真 | 真机 | 影响 |
|---|---|---|---|
| 语义地标校验 | `__SIM__` 真值校验（位姿与地标距离/区域） | **无真值**：词表归一化后接受（`--no-gt-verify`） | 真机误报可能进地图；建议加二次 VLM 确认或人工确认 |
| 任务完成判定 | `trashDone` / `item.binned` / `toast` | 需传感器或人工确认 | 真机 `done` 不能只信模型 |
| 楼层切换 | 进电梯轿厢自动下行 | 需真实乘梯/楼层估计 | `level` 由机器人桥提供 |
| 相机视角 | 仿真会自动切到垃圾桶视角，监督器切回 fpv | 相机固定 FPV | `supports_view_switch=False` |
| 世界重置 | `resetWorld()` | 无 | `supports_reset=False` |
| v5 逐字路线 | 标定好的 34 条按键序列（`route_v7`） | **不可直接迁移** | 真机用 v6 自主模式 + 空间记忆 |
| 地图边界 | 写死 `apt`/`street` | `--map-config` 配置 | 见 §5.2 |
| 模型延迟 | ~6.8–7.7 s/步（v6） | 同（模型在 gpu8） | 真机需更低频/本地模型或缩短预算 |

---

## 7. 离线验证记录（不依赖 `__SIM__`）

| 测试 | 内容 | 结果 |
|---|---|---|
| `test_real_backend.py` | `HttpRobotBackend` + `Supervisor(gt_verify=None)` + `RobotStream` + `normalize_telemetry` | `supports_ground_truth=False`、`ground_truth()=None`、`gt_verify_auto=False`；`note 厨房` 在真机模式被接受（理由「真实部署模式：未启用仿真真值校验」）、`note 其他` 被拒；`RobotStream` 0.9 s 收 8 帧、`kind=robot`、`virtual_input=True`；`hold W 600` 位移 0.21 m（0.35 m/s × 0.6 s）；ROS 风格遥测归一化正确（`yaw_deg 90 → yaw 1.5708`、`scan` 3 线、`lift 0.4`、`grip 0.8`、`tilt -10`、`odom 12.3`） |
| `test_robot_stream_engine.py` | 7501 → 9022 → `RobotStream` → mock 桥 | 会话 `target={"robot":true,"kind":"robot","url":"http://127.0.0.1:8790"}`、`input_mode="robot"`、`stream_ready=true`、`stream_kind="robot"`、2.5 s 捕获 22 帧 / 推送 21 帧、`/api/omni/session/frame` 返回 16009 B JPEG、stop 后 `active=false` |
| `omni_robot_7501.py --backend http --no-gt-verify --skip-explore --max-task-steps 3` | 监督器真机模式跑 mock 桥（模型仍走 gpu8） | 会话 `target={"robot":true,...}`、`[后端] http · 真值校验=关`；3 步 `hold T 300 / hold A 260 / hold D 270` 全部执行，遥测 yaw 0°→+23°→−1°，简报 959–1089 字，扫描积分 9 次，证据 `v6_real_backend.json` |
| `omni_robot_7501.py --headless --skip-explore --max-task-steps 1`（sim 后端冒烟） | 重构后 SimBackend 回归 | 见 `v6_sim_smoke.json`（会话 target browser、`[后端] sim · 真值校验=开`） |

> 证据文件在 `_work_20261225_omni_run/`（临时目录，收尾清理）；关键结论已写入本文档。

---

## 8. 文件清单

| 文件 | 说明 |
|---|---|
| `docs/deploy/robot_backend.py` | HAL：`RobotBackend` / `SimBackend` / `HttpRobotBackend` / `MockRobotBackend` / `normalize_telemetry` / `make_backend` |
| `docs/deploy/robot_bridge.py` | 参考机器人桥：`GET /telemetry`、`GET /frame.jpg`、`POST /action`、`POST /reset`；`--driver mock`（2D 运动学 mock）与 `--driver ros2`（骨架） |
| `examples/plugins/computer-use/robot_live.py` | engine `RobotStream`（相机帧轮询 + 动作下发） |
| `examples/plugins/computer-use/session_live.py` | `SessionService.start` 支持 `robot: true` / `target: "robot"` |
| `docs/deploy/omni_robot_7501.py` | 监督器：`--backend sim|http|mock`、`--robot-url`、`--no-gt-verify`、`--gt-verify`、`--map-config`、`--mock-telemetry` |
| `docs/deploy/spatial_memory.py` | `configure_floors()` + `norm_floor()` 支持自定义楼层 |
| `REQUIREMENTS.md` | 需求与验收台账（R5 / B1–B8） |
