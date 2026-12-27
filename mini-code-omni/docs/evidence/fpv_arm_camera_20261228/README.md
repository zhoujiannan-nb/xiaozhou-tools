# FPV 机械臂相机（画中画 PiP）与人工按键可控证据（2026-12-28）

对应需求 `REQUIREMENTS.md` R13 / J1–J2。解决的问题：用户反馈「FPV 画面里看不到机械臂，换我上我都控制不了」。
根因：仿真默认视角是 FPV 云台相机（装在机身上方），机械臂在相机视锥之外；此前没有任何「看机械臂/操作机械臂」的画面与读数，模型只能盲发 `key/hold`。

## 改动（仿真源码 `D:\project_ai\robot_home_sim`，重建 `robot-home-sim/robot_home_sim.html` 2,655,143 B）

- `src/main.js` / `styles.css` / `index.dev.html`：
  - 新增**机械臂工作相机** `armCam`（第三人称跟随夹爪，随关节姿态实时更新）与 `ARM_PIP` 布局状态；与主 FPV 共用同一个场景，每帧用 scissor 做第二次 `renderer.render(scene, armCam)` 画进主画布；
  - FPV 模式下默认在画布右上角渲染**画中画**（`#armPip` DOM 与 canvas 内画中画对齐；`#armPipInfo` 读数：关节角 / 夹爪开合 / 手持 / 升降）；
  - `?pip=off`（或 `__SIM__.setPip('off')`）关闭画中画；`?view=arm` 切到全屏机械臂视角（人工调试）；`__SIM__.pipInfo()` / `armCamInfo()` / `state().pip` 可读回画中画状态；
  - 相机候选自动挑选（`ARM_PIP.pick`：在多个候选机位中取夹爪/腕部在画面中最居中的那个）。
- `tools/test_v5.py`：27/29 PASS（E03/E04 因当时 8787 服务未启动而预期 FAIL），报告见 `test_v5_report.txt`。

## 实测 `probe3.json`（本机 `127.0.0.1:8787`，隔离 Chrome CDP；按键走真实 `pressKey/releaseKey`）

| 场景 | 结果 |
|---|---|
| `home`（1280×800，FPV） | `pip={mode:'arm', vis:true, rect:[951,79,319,239], pick:2}`，`cls='is-on'`，`overlap:[]`（与 views/env/dock/tele 无重叠）；夹爪尖端屏幕投影 `tipScreen=[1110,196]` 落在画中画内（`inPip:true`）；DOM `armPip=[951,79,1270,318]` 与 `pip.rect` 一致 |
| `street`（携袋 `holding:['Food waste bag / 06']`） | 画中画仍在（`rect:[951,79,319,239]`, `pick:7`），读数显示夹爪 0.521 rad（合） |
| `view_arm`（`?view=arm`） | `view:'arm'`、`pip.vis:false`（全屏机械臂视角，不再叠画中画） |
| `pip_off`（`?pip=off`） | `mode:'off'`、`vis:false` |
| `vp_1000x880` | `rect:[630,504,360,270]`（自适应缩放） |
| `vp_1600x1000` | `rect:[1088,186,360,270]` |

### 人工按键（`probe3.json` → `manual`）

| 操作 | 关节（J1..J6，度） | 夹爪 rad | 尖端 (left,up,fwd) m |
|---|---|---|---|
| before | 0, −90, 90, 0, 2.8, 90 | 1.571 | 0.14, 0.647, 0.354 |
| J2 +500 ms（`key 2` → `hold J 500`） | 0, **−38.4**, 90, 0, 2.8, 90 | 1.571 | 0.14, 0.483, 0.326 |
| J3 −600 ms（`key 3` → `hold K 600`） | 0, −38.4, **28.1**, 0, 2.8, 90 | 1.571 | 0.14, 0.778, 0.409 |
| J4 +300 ms（`key 4` → `hold J 300`） | 0, −38.4, 28.1, **30.9**, 2.8, 90 | 1.571 | 0.14, 0.69, 0.412 |
| J6 闭合（`key 6` → `hold K`） | 0, −38.4, 28.1, 30.9, 2.8, **43.6** | **0.761** | 0.14, 0.69, 0.412 |
| HOME（按 `H`） | 0, −90, 90, 0, 2.8, 90 | 1.571 | 0.14, 0.647, 0.354 |

⇒ 人工按 `1..6` 选关节、`hold J/K` 转动、`Q/E` 升降、`H` 回位，关节读数与画面（画中画 / `?view=arm` 全屏）同步变化；对应截图 `v61_fpv_home.png`、`crop_v61_fpv_home.png`、`v61_manual_*.png`、`v61_view_arm.png`、`v61_fpv_pipoff.png`。

### 标定 pick 序列在仿真里的真实按键轨迹（`probe3.json` → `pick`，17 步）

`step 1 hold E 1000` → lift −0.236；`step 4 hold J 2020` → J2 +100；`step 6 hold K 1260` → J3 −40.6；`step 8 hold J 160` → J4 17.2；`step 10 hold K 580` → 夹爪 0.521、`holding:['Food waste bag / 06']`；`step 11 hold Q 780` → lift −0.04；`step 13 hold K 2020` → J2 −100；`step 15 hold J 1280` → J3 91.7；`step 17 hold K 160` → J4 0。
截图 `crop_v61_pick_10.png`（夹住瞬间，画中画里可见夹爪夹着袋）、`crop_v61_pick_13.png`（收臂中）。

## `probe4.json`（方向手册实测）

在 HOME 构型下逐个关节 `hold J/K 200ms`（≈20°），记录夹爪尖端 `(fwd,left,up)` 位移；另测 `J2=+100°`（`B_J2p100`）与抓取构型（`C_grasp`）。用于 `omni_robot_7501.py` `ARM_HINT_TXT` 的「作用」行（J2 J 压低 / K 抬高；J3 K 前伸下探；J4 J 下压…），并说明「构型不同方向可能反转，以每步『上一步后』实测为准」。

## 文件

- `probe3.py` / `probe3.json`：画中画布局、视口自适应、`?view=arm` / `?pip=off`、人工按键、pick 序列的逐项实测。
- `probe4.py` / `probe4.json`：各关节方向 + 尖端位移实测。
- `test_model_arm.py`：监督器 `--model-arm` 离线简报测试（FakeRobot，无需服务/模型）。
- `v61_*.png` / `crop_v61_*.png`：截图（全幅 1280×800 / 1000×880 / 1600×1000；crop 为画中画+读数区域裁切）。
- `test_v5_report.txt`：`robot_home_sim/tools/test_v5.py` 回归报告（27/29 PASS）。

> 局限：PiP 是主画布内第二次渲染（无独立 WebGL 上下文），在 1280×800 视口约 319×239 px；`?view=arm` 只会显示机械臂视角（无驾驶 FPV），仅用于人工调试；被遮挡/低分辨率下夹爪细部仍可能看不清，读数（`#armPipInfo` / `state().pip` / `tel.tip`）已在简报里以数字形式同步给模型。
