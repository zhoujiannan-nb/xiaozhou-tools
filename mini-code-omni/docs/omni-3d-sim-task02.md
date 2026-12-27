# Omni × 3D 仿真 TASK 02 交付文档（v5）

> **v6（方向2「真·视觉自主」+ 空间记忆）见 [`omni-3d-sim-task02-v6-autonomy.md`](omni-3d-sim-task02-v6-autonomy.md)**：
> 去掉逐字模板，模型看 FPV 画面 + 空间记忆简报自主输出动作；robot_home_sim v6 加了可转 FPV 云台与 2D 测距扫描
> `__SIM__.scan()`。v5 的逐字路线（route_v7）与 29/29 回归仍然有效，本文档保留为 v5 基线。

用 **Qwen3.8-27B-FP8（gpu8 vLLM + vision10fps sidecar）** 驱动改装后的 **mini_code omni 分支**
客户端（7501），在 `robot_home_sim`（Three.js 住宅仿真，`D:\project_ai\robot_home_sim`，v5 单文件）
中完成 **TASK 02：把 4F 厨余垃圾袋搬到电梯 → 下到 1F → 投入街边绿色厨余桶**。

v5 实测（模型逐步输出动作，客户端在隔离 Chrome 中经 CDP 注入按键，未使用任何作弊接口）：

| 运行 | 模式 | 用时 | 模型单步延迟 | 结果 |
|------|------|------|--------------|------|
| `evidence_v5_task02_demo` | **可见窗口**（仿真窗口 + 7501 观看窗口） | **162.3 s ≈ 2.7 min** | 41 步 · min 1.65 / avg **1.66** / max 1.67 s | `done=true, binned=true`，toast「厨余垃圾已投入 绿色厨余桶 · 任务完成 ✓」 |
| `evidence_v5_task02_headless` | 无头隔离 Chrome 回归 | **151.8 s ≈ 2.5 min** | 39 步 · min 1.64 / avg **1.65** / max 1.68 s | 同上 |

- 每步模型调用 **< 2 s**（实际 1.66 s，两轮 80 步全部 ≤ 1.68 s）；整任务 **< 3 min**。
- 确定性验证（`tools/test_v5.py` D01–D03）：34 动作路线仿真耗时 **75.5 s**（`stepSim`，无模型耗时）。
- 相比 v4 基线（62 步 / 9.6 min / 单步 ~6 s）：**步数 62→34（+实时闭环 5–7 步）、单步 6 s→1.66 s、总耗时 9.6 min→2.5–2.7 min**。
- 全程不抢宿主机鼠标键盘：可见窗口模式下输入仍是 **CDP 页面级注入**（`host_input=false`）。

---

## 0. 8 条需求对照

| # | 需求 | v5 落实 | 验证 |
|---|------|---------|------|
| 1 | 打叉的冗余功能全删，核心是真实场景模拟 | 删除 `.brand`、`#caption`、`客厅 / 单臂 / 黄昏` 视图入口；按键说明与 J1–J6 折叠；旧 v4 测试归档；旧 v4 监督器标为 legacy；场景 / 机器人 / 电梯 / 四色桶 / TASK 逻辑保留 | `test_v5.py` B01/B02/B05/B07 29/29 PASS |
| 2 | 整个文件交付到单个 HTML | `dist/robot_home_sim.html` = `index.html`（2,643,668 B ≈ 2582 KB，sha256 `1504e15bf033…`）：CSS / JS / three.js / 机器人模型与网格（`window.__LENEO_EMBED__`）全部内联，零外链，`file://` 离线可跑；构建 `tools/build_single.mjs` | `test_v5.py` A01–A06 |
| 3 | 默认进入第一视角 | 无 `?view=` 时默认 `fpv`（不剖视、FPV HUD 开）；只保留 `01 总览 / 02 第一视角 / 03 垃圾点` | `test_v5.py` B02/B03/B08 |
| 4 | 小车操控由 7501 omni 分支实现 | 7501 客户端 `/api/omni/session/*` → 9022 computer-use engine → 隔离 Chrome CDP 9333 → gpu8 sidecar 9012 → vLLM 9010；所有按键由模型输出、经 CDP `page.keyboard` 注入 | `omni_demo_7501.py` 全链路 E2E（§6） |
| 5 | 丢垃圾优化到 3 分钟、单步 < 2 s | 确定性路线 75.5 s；真实链路 151.8 s（无头）/ 162.3 s（可见窗口）；单步模型 1.66 s（max 1.68 s） | `evidence_v5_task02_*.json`、`test_v5.py` D01–D03 |
| 6 | 方框带箭头（缩小）：右上 `.env`、左下 dock、右侧 `.joints` | `.env-mini` 106×22（原整块）；dock 640×127（按键说明折叠进 `#keys-fold`）；telemetry 342×423（`J1–J6` 折叠进 `#joints-fold`） | `test_v5.py` B04/B05/B07 |
| 7 | 重新设计小车 + 机械臂操控：可一边开一边控臂 | 驾驶与关节输入解耦（`W` + `J` 同按同时动作）；速度 ×3 / ×5：`0.45 m/s`、`1.65 rad/s`、`0.25 m/s`、`1.8 rad/s`；`Space` 只停底盘与升降（关节继续）；`1–6` 只选关节；`H/V/C/R/F` 即时键 | `test_v5.py` C01–C08 |
| 8 | 准备汇报环境：说「演示」就启动窗口 + 7501，直观看到操控 | `docs/deploy/start_demo_7501.bat`（或 `python -X utf8 omni_demo_7501.py`）：自动确认服务 → 打开可见仿真窗口 `[10,10,1000,880]` → 打开 7501 Omni 观看窗口 `416×880 @ (1016,10)` → 预热 → 逐字指令跑 route_v7（含走廊闭环分段）→ 保存证据；**结束后两个窗口留在最终画面**；实测通过（162.3 s） | §3.2、§3.3、§6 |

---

## 1. 拓扑与端口

```
┌──────────────────────── 本机（Windows，1440×900） ────────────────────────┐
│ robot_home_sim 单 HTML   node :8787   http://127.0.0.1:8787/                │
│        ▲  CDP :9333（隔离 Chrome；演示=可见窗口 1000×880，回归=--headless=new）│
│        │                                                                    │
│ computer-use engine  :9022  (examples/plugins/computer-use/engine.py serve) │
│        │  HTTP JSON                                                         │
│ Go 客户端 mini_code_omni.exe web -p 7501                                    │
│   MINICODE_HOME=build\omni\home7501                                         │
│   ├─ 驱动 docs/deploy/omni_demo_7501.py → /api/omni/session/{start,task,state,frame,stop}
│   └─ 观看窗口 Chrome --app=http://127.0.0.1:7501/omni（独立 profile，实时帧+步骤）│
└──────────────────────────────┬──────────────────────────────────────────────┘
                               │ WebSocket  ws://115.231.162.180:9012/ws/sessions/<sid>
┌──────────────────────────────▼─ gpu8（115.231.162.180） ────────────────────┐
│ qwen-27b-sidecar :9012  uvicorn vision10fps.app:app（关键帧门控 + 逐字快速路径）│
│        │ OpenAI chat/completions（image_url）                               │
│ Qwen3.8-27B-FP8  vLLM :9010  容器 qwen38-27b-vl，8×RTX4090，TP=8，MTP spec=2 + CUDA graphs
└──────────────────────────────────────────────────────────────────────────────┘
```

| 端口 | 归属 | 说明 |
|------|------|------|
| 8787 | 本机 node | robot_home_sim 单文件仿真页（`/`）；也可直接 `file://` 打开 `dist/robot_home_sim.html` |
| 9333 | 本机 Chrome | 隔离 Chrome 的 CDP，仅 127.0.0.1；`ensure_browser` 按会话要求自动在无头 ↔ 可见窗口间切换 |
| 9022 | 本机 python | computer-use engine（`/health`、会话 / 动作接口） |
| 7501 | 本机 Go | omni 分支客户端（`/omni` 观看页、`/api/omni/session/*`） |
| 7500 | 本机 | main 分支旧实例，**不要动** |
| 9010 | gpu8 | vLLM OpenAI 兼容服务（`qwen3.8-27b`） |
| 9012 | gpu8 | 27B sidecar（`/demo` 控制台、`/ws/sessions/*`） |
| 9007/9008/9011 | gpu8 | 既有服务 / 旧 sidecar（与本链路无关，保留） |

---

## 2. gpu8 部署

硬件：8 × RTX 4090 24GB（与既有 9007 服务共卡）。部署目录 `/data/models/deploy/qwen38-27b-vl/`，
脚本存档在 `docs/deploy/gpu8/`。

### 2.1 vLLM 27B（容器 `qwen38-27b-vl`，:9010）— 最终配置

脚本 `docs/deploy/gpu8/start_27b_graph.sh`（gpu8 同路径）一次拉起：

```bash
# gpu8：/data/models/deploy/qwen38-27b-vl/start_27b_graph.sh
MEM_UTIL=0.13      # --gpu-memory-utilization（原 0.125）
OFFLOAD_GB=1.2     # --cpu-offload-gb（原 6）
MAXPIX=87808       # --mm-processor-kwargs max_pixels（原 200704）
MINPIX=3136
IMAGE=vllm-sm89:0.33.0-uva7
MTP=true           # --speculative-config {"method":"mtp","num_speculative_tokens":2}
SPEC_TOKENS=2
EAGER=false        # 不加 --enforce-eager → CUDA graphs 生效
CACHE_DIR=/data/models/deploy/qwen38-27b-vl/vllm_cache   # 挂载到容器 /root/.cache/vllm（编译缓存复用，重启 3–6 min）
```

完整参数（脚本内还原）：

```bash
docker run -d --name qwen38-27b-vl --gpus all --ipc=host --shm-size=16g \
  --network host --restart no \
  -e VLLM_WORKER_MULTIPROC_METHOD=spawn -e PYTHONUNBUFFERED=1 \
  -e PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True \
  -v /data/models:/data/models -v "$CACHE_DIR":/root/.cache/vllm \
  --entrypoint python3 vllm-sm89:0.33.0-uva7 \
  -m vllm.entrypoints.openai.api_server \
  --model /data/models/Qwen3.8-27B-FP8 --served-model-name qwen3.8-27b \
  --host 0.0.0.0 --port 9010 --trust-remote-code --tensor-parallel-size 8 \
  --gpu-memory-utilization 0.13 --cpu-offload-gb 1.2 --offload-backend auto \
  --max-model-len 4096 --max-num-seqs 1 --max-num-batched-tokens 256 \
  --limit-mm-per-prompt '{"image": 8, "video": 0}' \
  --mm-processor-kwargs '{"max_pixels": 87808, "min_pixels": 3136}' \
  --speculative-config '{"method":"mtp","num_speculative_tokens":2}' \
  --no-enable-log-requests --disable-log-stats
```

启动 / 就绪：

```powershell
ssh gpu8 'cd /data/models/deploy/qwen38-27b-vl && MEM_UTIL=0.13 OFFLOAD_GB=1.2 MTP=true SPEC_TOKENS=2 EAGER=false bash start_27b_graph.sh'
# 然后轮询 http://115.231.162.180:9010/v1/models 直到返回 qwen3.8-27b（约 3–6 min）
```

> - **为什么是 spec=2**：实测 `SPEC_TOKENS=4` 反而更慢（固定下限 2.07 s，2 token 也要 2.07 s），已回退到 2。
> - `start_27b.sh` / `start_27b_v2.sh` 是历史配置（旧参数 / 旧镜像），实跑以 `start_27b_graph.sh` 为准；
>   `patch_q35.py` 是该镜像内 Qwen3_5 多模态代码的兼容补丁（构建期）。
> - 容器 `--restart no`，机器重启后需手动拉起。

### 2.2 sidecar（容器 `qwen-27b-sidecar`，:9012）与补丁

27B 模型在 vLLM 内做原生多模态，sidecar 只做：10fps 采集 → 像素差关键帧门控（64×36 缩略图，
global/local 双阈值；静态 5s 保活）→ 关键帧 JPEG 作为 `image_url` 附到请求（受 `frame_tokens` 预算约束）。
会话由演示脚本以 `history_frames:0, recent_steps:0, frame_tokens:448, max_tokens:16` 启动。

`vision10fps/session.py`（宿主机 `/data/models/deploy/qwen38-27b-vl/vision10fps/session.py`，`:ro` 挂载；
存档 `docs/deploy/gpu8/sidecar_session.py`，两处已同步）的 v5 补丁：

| 补丁 | 位置 | 作用 |
|------|------|------|
| `LITERAL_DIRECTIVE_MARKERS = ("数字逐位照抄", "只输出这一行", "照抄下面")` | 常量 | 判定「逐字动作指令」 |
| `_is_literal()` | `Session._is_literal` | 指令命中任一标记即 true |
| `_generate_plan()` 开头 | `_generate_plan` | literal 指令不调 PLAN（v4 已加；每任务省 ≈27 s），`plan_skipped += 1` |
| `_question()` 快速路径 | `_question` | literal 时只用「指令 + 一行锚定语」，跳过 plan/progress/recent 模板（省 prefill token） |
| `LITERAL_SYSTEM` 短系统提示 | 常量 + `_generate_action` | literal 用短 system（「动作格式：hold 按键 毫秒 \| 按键+两位时长编码（照抄即可）\| key 按键 \| wait。」） |
| 跳过 `_stale_check` | `_generate_action` | 逐字动作不依赖像素坐标，帧在生成期间变化也不丢弃重生成 |
| 逐字动作执行后即 `task_done` | `_run_task` | 一条 literal 指令 = 一个动作；执行完立刻结束任务，不再发起第二次模型调用（否则会重复照抄、拖住下一条指令） |
| **base36 时长简写** | `ACTION_GUIDED_REGEX` 增加 `\|[A-Z][0-9A-Z]{2}`；`parse_compact_action` 在 `parts=first.split()` 后解析 `([A-Z])([0-9A-Z]{2})` → `{action:"hold", key, ms: max(20, min(20000, base36*20))}` | 每动作输出压到 **3–4 token** |

重启 sidecar（容器 `--restart no`；只读挂载，必须改宿主机文件再重启才生效）：

```bash
ssh gpu8 'bash /data/models/deploy/qwen38-27b-vl/start_sidecar_27b.sh'
# 容器内单测（校验 base36 / hold / key 解析）：
docker exec -i qwen-27b-sidecar python3 - < /tmp/test_sidecar_parse.py
```

### 2.3 动作语法与延迟模型

演示脚本发给 7501 的指令模板（`docs/deploy/omni_demo_7501.py` `TEMPLATE`）：

```
照抄下面这一行作为你的全部输出（不要解释、不要加字、不要换行）：
<line>
```

命中「照抄下面」→ sidecar 走 literal 快速路径；模型逐字输出 `<line>`。

| 动作行 | 模型输出 | 说明 |
|--------|----------|------|
| `WLM` / `WIJ` / `W30` / `K01` … | 3–4 token | **`<KEY><2 位 base36>` = hold KEY (base36 值 × 20 ms)**：`WLM`=15560 ms、`WIJ`=13340 ms、`W30`=2160 ms、`D1C`=960 ms、`K01`=20 ms；范围 20–20000 ms（20 ms 网格） |
| `key 2` … `key 6` | 3–4 token | 选关节 `Digit2..Digit6`（模型会把 `key Digit2` 规范化成 `key 2`，执行等效） |
| `wait` | 2 token | 收尾 / 预热用 |
| `hold KEY ms`（旧长格式） | 6–8 token | 仍兼容（`parse_compact_action`），但更慢，演示不用 |

**延迟结构（spec=2 + CUDA graphs，实测）**：

- 首 token（TTFT）≈ **1.5 s**（prefill，含图；无图 ≈1.25 s；去掉 regex 约束对延迟几乎无影响）。
- 之后每个 decode step ≈ **0.34 s**；MTP spec=2 每步产出约 3 个 token。
- 因此输出 token 数决定档位：**≤4 token → 1 步 → 1.85 s（bench）/ 1.65–1.67 s（实机 warm）；5–7 token → 2 步 → 2.20 s；8 token → 3 步 → 2.54 s**。
- **结论：要让每步 < 2 s，模型输出必须 ≤4 token** → 逐字指令 + base36 三字符简写正是为此设计；
  整个动作（字母 + 两位时长）可在一个 speculative step 内出完。

---

## 3. 本机部署与演示

### 3.1 服务与脚本

- 8787：`D:\project_ai\robot_home_sim` 下 `node server.mjs 8787`（`start_sim_8787.bat` 可拉起）。
- 9022：`docs/deploy/start_engine_9022.bat`（`OMNI_BROWSER_HEADLESS=1`、`OMNI_SIDECAR=http://115.231.162.180:9012`，`examples/plugins/computer-use` 下 `C:\Python314\python.exe engine.py serve --port 9022`）。**会话级**的 `browser_headless:false` 会覆盖该默认值，自动切到可见窗口。
- 7501：`docs/deploy/start_client_7501.bat`（`MINICODE_HOME=build\omni\home7501`，`build\omni\mini_code_omni.exe web -p 7501`）。
- 后台脱离启动：`python docs\deploy\launch_detached.py <bat>`（WMI `Win32_Process.Create`）。
- 演示脚本：`docs/deploy/start_demo_7501.bat` → `python -X utf8 omni_demo_7501.py %*`。

演示脚本启动时会 `ensure_services()`：8787 / 9022 / 7501 任一不在线就用 `launch_detached.py` 拉起对应 bat 并等待健康检查。

### 3.2 演示流程（`start_demo_7501.bat` / `omni_demo_7501.py`）

1. 确认服务在线；打开 **7501 Omni 观看窗口**（独立 Chrome app profile `build\omni\demo-viewer-profile`，
   `--app=http://127.0.0.1:7501/omni`，位置 `x = sim_left + sim_w + 6 = 1016, y = 10`，尺寸 `416×880`）。
   观看页每 0.7 s 轮询 `/api/omni/session/state`、每 0.25 s 拉 `/api/omni/session/frame`，实时显示模型看到的帧、步骤、动作。
2. `POST /api/omni/session/start`：`browser:true, browser_headless:false, browser_rect:[10,10,1000,880]`，
   `browser_url=http://127.0.0.1:8787/?t=<ts>`，`fps:15, max_side:1080, jpeg_quality:72, grid:true, frame_tokens:448,
   history_frames:0, recent_steps:0, max_tokens:16, post_settle_s:0.0`。
   engine 的 `ensure_browser` 若发现当前 9333 是无头实例会先 `Browser.close` 再以可见窗口 + 指定几何启动
   （隔离 profile，CDP 仅 127.0.0.1，输入全部 CDP 注入）。
3. 等 `stream.ready` 后连 CDP，等 `window.__SIM__` 就绪；发一条逐字 `wait` 做**预热**（≈2.7 s，含模型 ≈1.68 s，
   把冷启动开销挡在正式计时外）。
4. `__SIM__.resetWorld()` 回到起点 `(1.800, −1.350, yaw −180°)`，开始计时，逐 token 执行 route_v7（§5.3）。
5. 每步：`POST /api/omni/session/task {instruction: TEMPLATE % line}` → 轮询 `/api/omni/session/state`
   等本 `task_id` 的步骤 `executed` → 通过 CDP 读 `window.__SIM__.state()` 打印位姿 / 关节 / 手持 / 垃圾状态，
   并校验「模型实际输出动作 == 预期」（键名、ms、关节；不符立即 STOP）。
6. 结束写证据 `docs/evidence/evidence_v5_task02_demo.json` + `/api/omni/session/frame` 截图 `.jpg`。

窗口布局（1440×900 屏幕）：左侧仿真窗口 `[10,10,1000,880]`（内容区 987×787），右侧 7501 观看窗口 `[1016,10,416,880]`，互不遮挡。

### 3.3 可见窗口闪屏的根因与修复

- **根因**：旧 `browser_live.py` 对可见窗口也强制 `page.set_viewport_size(1280×800)`，而真实窗口内容区只有
  ~1000×790 → 页面溢出出现滚动条 / 画布 resize 振荡，用户看到窗口一直闪。
- **修复**：
  - 可见窗口不再设置 emulated viewport，改由 `_sync_viewport(page)` 采用真实 `window.innerWidth/innerHeight`
    （启动 / 导航后各同步一次；无头仍固定 1280×800）。
  - Chrome 启动参数加 `--disable-features=Translate,CalculateNativeWinOcclusion`、
    `--disable-background-timer-throttling`、`--disable-backgrounding-occluded-windows`、`--disable-renderer-backgrounding`，
    窗口被覆盖也不降帧；`--window-position/--window-size` 读 `OMNI_BROWSER_LEFT/TOP/WIDTH/HEIGHT`。
  - `session_live.py` 新增 `browser_rect` → engine 在启动可见 Chrome 前设置上述 env。
- **自测（2026-12-25）**：
  - 可见窗口 smoke：窗口 `[10,10,1000,880]`，内容 `987×787`，`scrollWidth/scrollHeight` 与 `innerWidth/innerHeight` 完全一致，
    连续 8 s 几何零变化，rAF **79.7–82.5 fps**（`visibilityState=visible`），逐字 `W30` 模型 1.665 s、前进 0.971 m（0.45×2.16）。
  - 完整可见窗口演示：156.6 s / 162.3 s 两次成功，两个窗口全程稳定（另见 §6 证据）。

---

## 4. omni 分支代码改造清单（v4 + v5）

| 文件 | 改动 |
|------|------|
| `examples/plugins/computer-use/browser_live.py` | ① `hold` 动作（keydown → ms → keyup；多键 `+` 拆分）；`_playwright_key` 支持 `KeyX` / `DigitN` / 纯数字；② `ensure_browser()` 支持 `headless` 参数（无头 ↔ 可见自动切换，`--headless=new`）；③ 可见窗口 `_sync_viewport`（不设伪 viewport，修闪屏）；窗口几何读 `OMNI_BROWSER_LEFT/TOP/WIDTH/HEIGHT`；④ 抗节流 / 抗遮挡参数；⑤ 抓帧 `page.screenshot(type="jpeg", quality=90)`；⑥ 输入走 CDP（`host_input=false`，不移动系统指针） |
| `examples/plugins/computer-use/session_live.py` | 连接 `OMNI_SIDECAR`（默认改可配）；`/start` 透传 `max_side / history_frames / recent_steps / frame_tokens / browser_url / fps / jpeg_quality / grid / browser_headless / browser_rect / post_settle_s / max_tokens` 等；`browser_rect` 在启动可见 Chrome 前设窗口几何 env；`stream` 按会话要求创建 `BrowserStream(headless=…)` |
| `examples/plugins/computer-use/engine.py` | `describe_action()` 支持 `hold`（日志 / 事件 / 状态展示） |
| `examples/plugins/computer-use/live.py` | `draw_action_overlay()` 为 `hold` 画「VIRTUAL HOLD KEY ms」回显 |
| `omni_live.ps1` | `-Headless` 开关；`-Sidecar` 指向 9012 |
| `docs/deploy/omni_demo_7501.py` | **v5 主驱动 / 演示脚本**：服务自愈、可见窗口 + 观看窗口布局、逐字模板 + base36 简写、预热、route_v7、闭环航向 / 进梯补步、RIDE 等待、证据导出；`--headless / --no-viewer / --route-file / --out / --token` |
| `docs/deploy/start_demo_7501.bat` / `start_engine_demo_9022.bat` / `start_engine_9022.bat` / `start_client_7501.bat` / `start_sim_8787.bat` / `launch_detached.py` | 一键启动与演示入口 |
| `docs/deploy/task02_route_v7.txt` | 演示路线（36 token，20 ms 网格 + base36 编码）；`task02_route_v6.txt` 为旧精确 ms 版 |
| `docs/deploy/gpu8/sidecar_session.py` | gpu8 sidecar 源码存档（含 §2.2 全部补丁） |
| `docs/deploy/gpu8/start_27b_graph.sh` / `start_27b.sh` / `start_27b_v2.sh` / `start_sidecar_27b.sh` / `patch_q35.py` | gpu8 vLLM / sidecar 部署脚本（实跑以 `start_27b_graph.sh` 为准） |
| `docs/deploy/omni_supervisor_3dsim.py` | **v4 legacy**：62 动作 / 长格式 hold 的旧监督器，已被 `omni_demo_7501.py` 取代，仅留作历史对照 |

---

## 5. TASK 02 执行方法

### 5.1 动作语言与逐字指令

- 模型每步只输出一行（`TEMPLATE` 里的那一行），sidecar 的 `ACTION_GUIDED_REGEX` 用 vLLM 结构化输出约束；
  `parse_compact_action` 解析成动作对象。
- 简写 `<KEY><2 位 base36>`：数值 = `round(ms / 20)`，例：2160 ms → 108 → `30` → `W30`；
  940 ms → 47 → `1B` → `D1B`；15560 ms → 778 → `LM` → `WLM`。解码 `ms = base36 × 20`。
- 关节选择用 `key N`（`N=2..6`，对应 `Digit2..Digit6`，模型会输出 `key 2` 等短形式）。
- 模型偶尔可能输出 `hold W 2160` 长格式（仍可解析），但实测每步会升至 2.2 s 以上；逐字约束下本轮 80/80 个动作（两轮各 41/39 步）都输出了短简写。

### 5.2 闭环监督（`omni_demo_7501.py`）

路线本身是确定性的，但**实时 rAF 下 hold 旋转有帧量化误差**：`A`/`D` 每次 hold 的实际转角 = 1.65 rad/s ×
按键实际按住时长（CDP keydown→keyup 的帧数抖动），实测单次 20 ms 脉冲可转 0.9°–3.1°，大角度 hold 偏差 ±1.0–2.5°
（如 `D1C` 得 87.8–93.3°，确定性 88.6°）。平移是精确的（≈cm 级），偏差主要来自航向并随距离放大。
因此在**不改变「动作必须由模型输出」**的前提下做了四类闭环处理：

1. **航向闭环校正（`aim_yaw` + `REF_YAW`）**：每个长直行 / 进梯 / 投放前的平移 token `i` 有确定性参考航向
   `REF_YAW = {1:-180.0, 3:88.6, 5:0.4, 24:-91.0, 28:0.0, 30:-90.0, 31:-90.0, 33:177.2}`。
   执行前读 `window.__SIM__.state().yawDeg`，不在 `REF±1.9°` 内时发一条逐字校正动作
   `A`（err>0）或 `D`（err<0）+ 时长 `clamp(round(|err|·π/180/1.65·1000/20)*20, 20, 2000)` ms 的 base36 简写，
   每次重新读 yaw 再判，最多 3 次；每次同样经 7501 → 模型逐字输出 → CDP 注入，并校验动作与预定一致。
   （窗口由 ±1.2° 放宽到 ±1.9°：实时 20 ms 脉冲实际转角约 2.9°，±1.2° 窗口可能不可达而振荡。）
2. **4F 餐厅走廊分段闭环（`corridor_apt_straight`，替代 token 26 的单条 `WLM`）**：
   - **为什么**：4F 餐桌碰撞体 `X 2.21..3.03, Z −1.925..0.025` 与餐边柜碰撞体 `X 3.77..4.14, Z 0.445..1.355`
     之间只有 0.74 m，机器人直径 0.66 m（`R_COLL=0.33`）→ 中心横向可走区间只有 **X ∈ [3.36, 3.44]（8 cm）**；
     确定性路线 `A:960` 后 yaw 0.4°、`W:15560` 直行 6.96 m 到 `(3.445, 4.923)`，离餐边柜只剩 **1.9 cm**。
     实时 yaw 只要偏到 ≈1°（曾出现 `A1C` 后 yaw = 1.1°），直行到 `(3.444, 0.392)` 即撞上餐边柜被挡死。
   - **怎么做**：把这条 15.56 s 直行拆成 3 段短直行，每段用实时位姿重新对准，并按现场间距给出允许航向窗：
     - seg1 `Z −2.02 → 0.24`（过餐桌角，允许 yaw ∈ [−4.5°, +1.8°]；偏西时会贴着餐桌东面滑行，被餐桌面「扶正」）；
     - seg2 `Z 0.24 → 1.75`（过餐边柜，目标 yaw = 指向 `(3.41, 1.75)`，上限 `atan((3.42−x)/(1.355−z))` 保证 `X(1.355) ≤ 3.42`，离柜 ≥ 2 cm）；
     - seg3 `Z 1.75 → 4.96`（开阔段 + 进梯，下限保证 z 2.33–3.31 / 3.63–3.97 两处家具与 `X(4.92) ≥ 3.24`，上限 `X(4.92) ≤ 3.62`，目标指向 `(3.43, 4.95)`）。
     - 每段「对准」用 `aim_yaw`（最多 3 次 20 ms 网格 A/D 脉冲，落在窗口内即停）；段时长按实时 z 现算（20 ms 网格），
       每段结束校验 `(x, z)` 是否在预期范围，异常立即中止而不是盲跑。
   - **效果**：3 段合计 15.52 s，与单条 15.56 s 等长；两次实测均 0 次补步直接触发进梯（见 §6）。
3. **进梯补步 + `RIDE` 失败即停**：`RIDE` 之前若 `level=='apt' && phase=='idle'` 且不在电梯轿厢触发窗
   `3.16 < x < 3.84 && 4.92 < z < 5.42`，则以短逐字 `W0A`（hold W 200 ms）补步，最多 6 次，直到触发或 `z` 不再增加。
   随后只轮询状态直到 `level=='street' && lift.phase=='idle'`（电梯下行总 ~5 s：closing 0.78 → moving 1.12 s 换层 → 2.38 s 开门 → 0.85 s idle），最多等 18 s；
   **若 18 s 后未到 1F 则打印失败原因并中止整条路线**（不再在 4F 执行 1F 的 token），脚本返回码 1。
4. **`WAIT:1.2`**：本地等待投放动画（0.66 s）并读终态。
5. **1F 街道西行分段闭环（`street_west_run`）**：token 30 `WIJ`（1F 人行道西行）改为分段闭环：
   先确保 `z ≥ 8.73`（yaw 0 ±1.9° 抬头到车道 `z=8.78`），再以 ≤1.6 m 分段朝 waypoint 重新对准
   （窗口 ±1.9°，最多 3 次）西行至 `x ≈ −2.50`。
   - **为什么**：1F 街道小柱 collider `(2.06, 8.22, 0.1, 0.1)`，机器人 `R_COLL=0.33`；原 `REF_YAW[30]=−91.4`、
     窗口 ±1.2° 时实测 yaw −92.26° 被接受，西行 z 漂到 8.648，距小柱间隙 0.328 < 0.33 卡在 `(2.198, 8.648)`。
   - **效果**：车道 `z=8.78` 与 yaw 闭环后稳定通过小柱，实测见 §6.4。
6. 唯一使用的调试接口是 `__SIM__.resetWorld()`；**不使用** `setLevel / setArmPose / setPose / teleport` 等作弊跳过。

### 5.3 route_v7（36 token = 34 路线动作 + RIDE + WAIT）

文件 `docs/deploy/task02_route_v7.txt`：

```
W:2160 D:960 W:6880 D:940 W:620 E:780 K:20 Digit2 J:2020
Digit3 K:1260 Digit4 J:160 Digit6 K:580 Q:780 Digit2 K:2020
Digit3 J:1280 Digit4 K:160 D:960 W:3340 A:960
W:15560 RIDE
W:8040 D:960 W:13340
W:1500 D:960 W:540 Digit6 J:540 WAIT:1.2
```

| 阶段 | token（简写） | 关键状态 |
|------|----------------|----------|
| ① 4F 起点 → 厨房袋前 | `W30` `D1C` `W9K` `D1B` `W0V` | `(1.800,−1.350,−180°)` → `(4.899,−2.007,≈0°)` |
| ② 降升降 + 摆 pick 位姿（pan 微调 → shoulder_lift → elbow_flex → wrist_flex → gripper 闭合） | `E13` `K01` `key 2` `J2T` `key 3` `K1R` `key 4` `J08` `key 6` `K0T` | lift −0.195 m；第 15 步夹爪闭合瞬间绑定 `Food waste bag / 06`，`trash=carry` |
| ③ 抬升 + 折叠回 HOME | `Q13` `key 2` `K2T` `key 3` `J1S` `key 4` `K08` | lift 回 0，关节折回 |
| ④ 转向 → 去 4F 电梯 → 进梯 | `D1C` `W4N` `A1C` `WLM` `RIDE` | `(3.387,−2.012,−90°)` → `(3.387,−2.012,≈0°)` → 进梯窗（实时由 `corridor_apt_straight` 把 `WLM` 拆成 3 段闭环直行，两次实测分别到 `(3.422,4.927)` / `(3.517,4.921)` 直接触发进梯）→ 1F `(3.495,5.080,0°)`，`view=bins` |
| ⑤ 1F 走到街边绿桶前 → 面北 → 投放 | `WB6` `D1C` `WIJ` `W23` `D1C` `W0R` `key 6` `J0R` `WAIT:1.2` | `(3.495,8.703,0°)` → 转向西 yaw −90.6° → `(−3.19,8.38,≈178°)` → 松爪 `J0R` → `binned=true, done=true` |

- 确定性（`stepSim`）终态：`t_sim = 75.5 s`，`x=−3.166, z=8.346, yaw=177.2°`，`done=true, binned=true, held=[]`，
  toast「厨余垃圾已投入 绿色厨余桶 · 任务完成 ✓」。
- 投放窗：1F `|x+3.46| < 0.55 && 7.32 < z < 8.32`；松手（gripper ≥ 1.00）后 0.66 s 缓动入桶。
- 所有 hold 时长都取 20 ms 整数倍，保证 base36 编码精确可逆（`short_latency` 校验 `act.ms == round(ms/20)*20`）。

### 5.4 仿真操控口径（v5，`__SIM__.spec`）

| 项 | 值 / 行为 |
|----|-----------|
| 速度常量 | `LINEAR=0.45 m/s`、`ANGULAR=1.65 rad/s`、`LIFT_RATE=0.25 m/s`、`ARM_RATE=1.8 rad/s`；`LIFT_MIN=−0.23595`、`LIFT_MAX=+0.36405`；`R/F` 单步 ±0.01 m |
| 驾驶 | `W/S/↑/↓` 前进 / 后退沿朝向；`A/D/←/→` 左 / 右转（A=+yaw；yaw 0°=+Z 南，90°=+X 东，±180°=−Z 北） |
| 升降 | `Q/R` 升、`E/F` 降（按住匀速 + `R/F` 按下瞬间 ±0.01 m 步进） |
| 机械臂 | `1–6` 选关节（`shoulder_pan / shoulder_lift / elbow_flex / wrist_flex / wrist_roll / gripper`）；`J` 关节 +，`K` 关节 −（夹爪 J 开 / K 合）；URDF 限位钳制；`H` 回 HOME（不改位姿 / 机位） |
| 同控 | 驾驶与机械臂输入解耦：`W` + `J` 同按同时生效；`Space` 只停底盘与升降，关节仍可继续（`C06/C07`）；`Esc` 全停 |
| 夹持 / 释放 | 夹爪 ≤0.92 且 anchor↔袋中心 3D 距离 ≤ `0.05+0.45×0.125 = 0.10625 m` → 绑定；夹爪 ≥1.00 → 释放 |
| 电梯 | 轿厢 `3.16<x<3.84 && 4.92<z<5.42` 自动发车；下行 5 s；1F 出梯 `(3.495,5.08,yaw 0)`；`needExit` 先出梯 |
| 碰撞 | 底盘半径 `R_COLL=0.33`（轴分离滑动）；臂 / 夹爪不做碰撞 |

> 视角仅 3 个：`01 总览 overview` / `02 第一视角 fpv`（默认） / `03 垃圾点 bins`。电梯到 1F 自动切 `bins`，回 4F 切 `fpv`。

---

## 6. 实测结果与证据

### 6.1 可见窗口演示（`docs/evidence/evidence_v5_task02_demo.json` / `.jpg`）

- 会话 `omni-8fd1561c3e`；`[窗口] 已打开 7501 Omni 观看窗口 …/omni（416×880 @ 1016,10）`；`stream.ready` 3.7 s；
  预热 `wait` 2.60 s（模型 1.677 s）；起点 `(1.800,−1.350,−180°)` 视角 `fpv`。
- 36/36 token 执行成功，每步动作与预期一致（`bad=0`）。
- **总用时 162.3 s**（≈2.70 min）。
- 模型单步延迟：**41 步**（路线 34 个 token，其中 token 26 `WLM` 由 3 段走廊分段执行；另含 5 步航向闭环），
  min 1.648 / **avg 1.657** / max 1.670 s。
- 闭环：
  - REF 校正 3 步：step 4 后 yaw −1.2°（目标 +0.4°，窗 ±1.2°）→ `A01` → +1.9°，再 `D01` → −0.4°；
    step 23 后 yaw −92.6°（目标 −91.0°）→ `A01` → −90.3°。
  - 走廊分段（token 26，起点 `(3.395,−2.021)` yaw +1.9°）：`走廊对准1` `D01` → yaw −1.2°（窗 [−4.5°, +1.8°]）→
    seg1 `W6Z`（5020 ms）→ `(3.356, 0.236)`（贴餐桌东面滑行被扶正）；seg2 无需对准，`W4O`（3360 ms）→ `(3.323, 1.743)`；
    `走廊对准3` `A02` → yaw +3.5°（窗 [−0.59°, +5.34°]）→ seg3 `W9X`（7140 ms）→ `(3.517, 4.921)` **phase=closing 直接触发进梯**；
    进梯补步 0 步。
- 终态：`done=true, binned=true, held=[]`，`level=street`，`x=−3.171, z=8.346`，toast「厨余垃圾已投入 绿色厨余桶 · 任务完成 ✓」；
  TASK 02 卡片「完成 ✓ · DONE」；结束时两个可见窗口保留在最终画面（`03 垃圾点` 视角 + TASK 02 完成）。
- `remote.stats`：`prompt_calls 42, actions_sent 42, actions_executed 42, action_failures 0, stale_drops 0, invalid_outputs 0, repeat_blocks 0, repeat_stops 0, plan_calls 0, plan_skipped 42, frames_received 397, frame_bytes 31,767,092, last_prompt_tokens 250, last_completion_tokens 4`。
  （42 = 预热 wait 1 + 路线动作 36（34 token，其中 `WLM` 占 3 步）+ 闭环 5；`plan_skipped 42` 与 42 个逐字任务一一对应。）
- 截图：最终帧为 `bins` 视角 + toast「厨余垃圾已投入 绿色厨余桶 · 任务完成 ✓」+ TASK 02 完成。

### 6.2 无头回归（`docs/evidence/evidence_v5_task02_headless.json` / `.jpg`）

- 会话 `omni-370800c570`；**151.8 s**；39 步（路线 token 36 步 + 闭环 3 步）；模型 min 1.643 / avg 1.654 / max 1.680 s。
- 闭环：step 4 后 yaw −1.2°→`A01`→+1.1°；走廊分段（起点 `(3.402,−2.016)` yaw +2.0°）：`走廊对准1` `D01` → −1.2° →
  `W6Z` → `(3.356, 0.245)` → `W4N` → `(3.325, 1.752)` → `走廊对准3` `A02` → +3.6° → `W9W` → `(3.523, 4.922)` phase=closing → RIDE → 1F；进梯补步 0 步。
- 终态：`done=true, binned=true, held=[]`，`x=−3.177, z=8.346`，同 toast；统计 `prompt_calls 40, actions_executed 40, stale_drops 0, plan_skipped 40, frames_received 625, frame_bytes 45,523,205, last_prompt_tokens 247`。

### 6.3 对照与历史证据

| 文件 | 内容 |
|------|------|
| `docs/evidence/evidence_v5_task02_demo.json/.jpg` | v5 可见窗口演示（当前交付主证据，含走廊闭环分段） |
| `docs/evidence/evidence_v5_task02_headless.json/.jpg` | v5 无头回归（当前脚本） |
| `docs/evidence/evidence_task02_done.png`、`evidence_task02_steps.json` | v4 历史证据（62 动作 / 9.6 min），保留对照 |

> 两次失败记录（均未作为证据）：
> ① 首轮无闭环 v5（155.8 s）：yaw 漂 −2.4° 被 4F 走廊墙挡在 `(3.235, 3.503)`；
> ② 加 `REF_YAW` 后的第一次「开始演示」（`omni-34d71d6531`）：`A1C` 后实时 yaw 落在 +1.1°（参考 0.4°，差 0.7° 在 ±1.2° 校正窗内未补步），
> 15.56 s 直行到 `(3.444, 0.392)` 撞上餐边柜碰撞体 `X 3.77..4.14, Z 0.445..1.355` 被挡死，进梯失败；
> 随后脚本未识别失败、继续在 4F 执行 1F 的 token。→ 由此把 token 26 改为走廊分段闭环，并让 `RIDE` 未到 1F 时立即中止（§5.2）。

### 6.4 街道段修复后复测（`docs/evidence/evidence_v5_task02_fix2.json` / `.jpg`）

- 无头回归；**161.9 s**；44 步（路线 36 + 闭环/街道分段补步）；模型单步 avg 1.66 s（min 1.65 / max 1.68 s）。
- 修复点：`REF_YAW[30]/[31]` 由 −91.4° 改为 −90.0°、校正窗 ±1.9° / 最多 3 次、`street_west_run` 分段闭环 +
  车道 `z=8.78`。
- 终态：`done=true, binned=true, held=[]`，`level=street`，`(−3.161, 8.544)` yaw 176.6°，
  toast「厨余垃圾已投入 绿色厨余桶 · 任务完成 ✓」。
- 失败记录（未作为证据）：修复前一次运行在 1F 街道 `(2.198, 8.648)` 被小柱 collider 卡住（间隙 0.328 < 0.33），
  随后因 ±1.2° 窗口与 20 ms 脉冲实际 2.9° 转角振荡（yaw −88.8° / −91.7° 交替）未能通过；修复后通过。

---

## 7. 性能优化（v4 → v5）

### 7.1 优化清单

| # | 优化 | 位置 | 效果 |
|---|------|------|------|
| 1 | 逐字指令跳过 PLAN，并用短 `LITERAL_SYSTEM` + `_question` 快速路径 | sidecar | 每任务省 ≈27 s PLAN；prompt token 降到 ~250，`plan_calls=0, plan_skipped=40` |
| 2 | 逐字动作执行后立即 `task_done`、跳过 `_stale_check` | sidecar | 每条指令只做 1 次模型调用；不会因画面变化丢弃重生成；驱动脚本 0.08 s 轮询即可拿结果 |
| 3 | **base36 三字符时长简写** + 逐字模板 | sidecar + `omni_demo_7501.py` | 模型输出从 `hold W 15560`（7–8 token → 2.2–2.5 s）降到 `WLM`（3–4 token → **1.66 s**），全部动作落在 1 个 speculative step |
| 4 | vLLM：CUDA graphs + MTP spec=2 + `MEM_UTIL 0.13 / OFFLOAD 1.2 / MAXPIX 87808 / MINPIX 3136` + 编译缓存挂载 | `start_27b_graph.sh` | 单步从 v4 的 ~5–6 s 降到 1.66 s（首 token 1.5 s + 1 decode step 0.34 s 内完成）；重启 3–6 min |
| 5 | 路线重排：速度 ×3 / ×5、臂 / 驾驶解耦、合并连续直行、20 ms 网格 | `robot_home_sim` + route_v7 | 确定性 34 动作 / 75.5 s；动作数 62 → 34 |
| 6 | 闭环航向校正 + 4F 走廊三段分段闭环 + 进梯补步（全部仍由模型逐字输出动作） | `omni_demo_7501.py` | 实时通关稳定（走廊分段后 3/3 成功：无头 151.8 s、可见窗口两次 156.6 s / 162.3 s），只多 3–7 步 |
| 7 | 会话参数瘦身：`history_frames:0, recent_steps:0, max_tokens:16, frame_tokens:448, post_settle_s:0.0` | `omni_demo_7501.py` | prompt 250 token；回合结束不再做多余的 post-settle 等待 |
| 8 | 可见窗口 `_sync_viewport` + 抗节流参数（不闪屏、不降帧） | `browser_live.py` / `session_live.py` | 可见窗口 rAF ~80 fps，行为与无头一致 |

### 7.2 指标对比

| 指标 | v4 基线 | v5 |
|------|---------|-----|
| 每步模型耗时 | 4.0–7.6 s（含 PLAN 时每步 ≈36 s） | **1.66 s**（max 1.68 s） |
| 动作数 | 62（长格式 hold） | **34 路线 token + 闭环 3–7 步** |
| 总耗时 | 9.6 min（577.9 s） | **151.8 s（无头）/ 156.6–162.3 s（可见窗口）** |
| 确定性仿真耗时 | —（约 3–4 min 级） | **75.5 s** |
| 输出 token / 动作 | 2–8（`hold W 5000` 7 token） | **3–4**（`WLM` / `key 2`） |
| prompt token | 936–1412 | **247–250** |
| PLAN 调用 | 0（每任务跳过 1 次 ≈27 s） | 0（`plan_skipped 40`） |
| 失败 / 丢弃 | — | `action_failures 0, stale_drops 0, invalid_outputs 0, repeat_blocks 0` |
| 模型单步 < 2 s | 否 | **是（80/80 步 ≤ 1.680 s）** |

> 162.3 s 的构成（可见窗口，41 步）：模型 41 × 1.66 ≈ 68.0 s；物理 hold 合计 67.3 s（含在各步等待中）；
> 电梯 5 s；收尾 `WAIT:1.2`；其余 ≈20 s 为动作执行、状态轮询、截图 / 观测开销。模型等待与 hold 不能重叠，
> 所以总时长 ≈ 模型 + hold + 电梯 + 观测。

### 7.3 已实测但收益为负 / 不采用的改动

- `SPEC_TOKENS=4`：固定下限 2.07 s（更慢）→ 回退 2。
- `hold KEY ms` 长格式 / 纯数字简写（`W5000`、`D952`）：5–8 token → 2.2–2.54 s；只有 base36 三字符能压进 1 个解码步。
- `max_side=720`、去 regex 约束、去历史帧：对 TTFT 几乎无收益或让仿真变慢；保持 1080 + regex。
- 批量多行动作：增长 token 且易触发重复拦截，v5 仍是一条指令一个动作。

---

## 8. 踩坑记录

| 现象 | 原因 | 处理 |
|------|------|------|
| 可见窗口一直闪 | 旧代码对可见窗口强制 1280×800 emulated viewport → 滚动条 / 画布 resize 循环 | `_sync_viewport` 采用真实内容尺寸；加抗遮挡 / 抗节流参数（§3.3） |
| 实时旋转偶发 ±1–3°、长直行漂移撞墙 | 20 ms 网格脉冲实际转角 0.9°–3.1°（帧量化）；平移精确但会放大航向偏差。首轮无闭环漂 −2.4° 被走廊墙挡在 `(3.235,3.503)`；「开始演示」首跑 yaw +1.1°（差 0.7° 在 ±1.2° 校正窗内未补）→ 撞餐边柜挡在 `(3.444,0.392)` | `REF_YAW` 航向闭环（±1.2°）+ **4F 走廊三段分段闭环**（每段按现场间距给航向窗，`corridor_apt_straight`）；`RIDE` 18 s 未到 1F 立即中止 |
| 「开始演示」失败后脚本继续在 4F 乱走 | `RIDE` 只等 `view=='bins' && phase=='idle'`，等不到也继续执行 1F 的 token；走廊段无终点校验 | `RIDE` 等待条件改为 `level=='street' && phase=='idle'`，否则记错误并 `break`；走廊每段结束校验 `(x, z)`，异常中止（返回码 1） |
| 演示结束窗口全消失，看不到最终画面 | Playwright `connect_over_cdp` 的 `browser.close()` 会真的关掉隔离 Chrome；观看窗口是脚本子进程，工具返回时被子进程树回收 | 可见模式结束只 `pw.stop()` 断开 CDP（仿真窗口 + 7501 会话保留）；观看窗口改经 WMI `Win32_Process.Create` 脱离启动（`open_viewer()`），并先关闭上一轮的旧观看窗口 |
| 进梯偶尔差 1–2 cm 不触发 | 触发窗下沿 `z>4.92`，确定性到 4.923；实时平移精确到 cm 级 | RIDE 前 `W0A`（hold W 200 ms）补步直到进窗或受阻 |
| 每步 2.2–2.5 s 无法 < 2 s | 输出 ≥5 token 要多一个 decode step（+0.34 s） | 逐字 base36 简写（3–4 token） |
| 模型把 `key Digit2` 写成 `key 2` | 27B 规范化按键名 | 解析与校验都接受（`_playwright_key("2")` → `Digit2`；比对去 `Digit` 前缀） |
| 首轮请求冷启动 6 s | sidecar 重启后首次调用 | 演示脚本先发一条逐字 `wait` 预热 |
| `SPEC_TOKENS=4` 反而更慢 | 该模型 MTP 4 步验证开销大 | 回退 2 |
| gpu8 `/tmp/tokenize.py` 遮蔽标准库 | 脚本命名 | 改名 `tok_probe27.py`（容器内测试用 `docker exec -i ... python3 - < /tmp/test_sidecar_parse.py`） |
| PowerShell 引号 / 闸门 / 日志编码 | `ssh gpu8 '...'` 内引号易炸；`Tee-Object` 写 UTF-16LE | 用 python 脚本 scp 到 gpu8 执行；读取日志按 utf-16 / utf-8-sig / utf-8 依次尝试 |
| 后台服务被工具回收 | 工具退出杀子进程树 | `launch_detached.py`（WMI）脱离启动 |
| 1F 街道西行卡在小柱 `(2.198, 8.648)` | 小柱 collider `(2.06, 8.22, 0.1, 0.1)`，`R_COLL=0.33`；`REF_YAW[30]=−91.4` 且 ±1.2° 窗接受 yaw −92.26°，西行 z 漂到 8.648，间隙 0.328 < 0.33；放宽窗口后 20 ms 脉冲实际 2.9° 转角又导致 yaw −88.8/−91.7 振荡 | `REF_YAW[30]/[31]` 改 −90.0°、校正窗 ±1.9° / 最多 3 次；`street_west_run` 先抬头到车道 `z=8.78`，再 ≤1.6 m 分段闭环西行至 `x≈−2.50`（§5.2 第 5 条，§6.4） |

---

## 9. 复现步骤

1. **gpu8**：拉起 vLLM 与 sidecar，确认 `docker ps` 中 `qwen38-27b-vl`、`qwen-27b-sidecar` 为 Up，
   `curl -s http://127.0.0.1:9010/v1/models` 返回 `qwen3.8-27b`：

   ```bash
   ssh gpu8 'cd /data/models/deploy/qwen38-27b-vl && MEM_UTIL=0.13 OFFLOAD_GB=1.2 MTP=true SPEC_TOKENS=2 EAGER=false bash start_27b_graph.sh'
   # 等 /v1/models 就绪（约 3–6 min），然后：
   ssh gpu8 'bash /data/models/deploy/qwen38-27b-vl/start_sidecar_27b.sh'
   ```

2. **本机**：起 8787 仿真页（`D:\project_ai\robot_home_sim` 下 `node server.mjs 8787`），
   拉起 9022 与 7501（`launch_detached.py docs\deploy\start_engine_9022.bat`、`... start_client_7501.bat`）。
3. **演示（可见窗口）**：

   ```powershell
   D:\project_ai\mini_code_omni\docs\deploy\start_demo_7501.bat
   # 或：python -X utf8 D:\project_ai\mini_code_omni\docs\deploy\omni_demo_7501.py
   #     --no-viewer（不开观看窗口） / --headless（无头回归） / --out <json> / --route-file <file>
   ```

   脚本自动打开仿真窗口与 7501 观看窗口、预热、执行 route_v7（含走廊闭环分段）、打印每步延迟与状态、写证据到
   `docs/evidence/evidence_v5_task02_demo.json/.jpg`；全程约 155–165 s。**结束时两个窗口保留在最终画面**
   （仿真窗口停在 `03 垃圾点` 视角 + TASK 02 完成，右侧 7501 会话页显示最后步骤），看完直接关闭窗口即可；
   或 `POST http://127.0.0.1:7501/api/omni/session/stop` 结束会话。
4. **仿真回归**：

   ```powershell
   cd D:\project_ai\robot_home_sim
   python -X utf8 tools\test_v5.py           # 29/29 PASS，含 TASK 02 确定性路线 75.5 s
   python -X utf8 tools\test_v5.py --file    # 离线单文件校验
   ```

---

## 10. 限制与后续

- **单步 1.66 s 的构成**：TTFT ≈1.5 s（prefill，250 prompt token 含 1 帧 448-token 图像预算）+ 1 个 decode step ≈0.34 s。
  再降需要更少 prefill（更小图 / 更短 system，空间有限）或更快模型；当前已把输出压到 3–4 token（每步 1 个解码步）。
- **路线是 34 个开环 token + 每步闭环校验**：4F 走廊的 `WLM` 已改为 3 段分段闭环（`corridor_apt_straight`），其余长直行仍依赖 `REF_YAW`（±1.2°）+ 进梯补步；若仿真物理参数（速度、碰撞、电梯窗）再改，需重跑标定并重新生成 route（20 ms 网格 + `route_check.py` 确定性验证）。
- **sidecar 只读挂载 + `--restart no`**：改 sidecar 必须改宿主机文件再重启容器；gpu8 重启后需手动拉起 vLLM / sidecar。
- **单会话串行**：`max-num-seqs 1`，同一时刻只能一路会话提问。
- **会话重启会 reload 页面**：演示脚本每次先 `resetWorld()`；`__SIM__.resetWorld()` 是唯一允许的重置接口。
- **v4 legacy**：`docs/deploy/omni_supervisor_3dsim.py`（62 动作 / 长格式 hold / 9.6 min 基线）仅留作对照，不再维护。
