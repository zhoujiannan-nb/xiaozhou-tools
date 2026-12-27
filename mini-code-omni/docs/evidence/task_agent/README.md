# R10 任务分解 agent 证据

## 文件

| 文件 | 说明 |
|------|------|
| `offline_test.json` | 离线自测（不连模型/仿真）：4 条自然语言任务解析、8 个工具调用返回、子任务推进自测 |

## offline_test.json 内容

- `memory`：测试用的空间记忆文件（`build/omni/robot_memory_headless_honest.json`，honest 探索 run7 产物）。
- `tasks`：4 条任务 → 子任务序列
  - 「去厨房拿厨余垃圾袋丢掉」→ 7 个子任务（go_to 厨房 → find_object 厨余垃圾袋 → pick → go_to 电梯口 → ride_elevator L1 → go_to 绿色厨余桶 → drop）
  - 「把厨余垃圾袋扔进绿色厨余桶」→ 6 个子任务（把字句规则补出 pick）
  - 「去客厅看看」→ 1 个子任务
  - 「回厨房」→ 1 个子任务
- `tools`：`list_rooms` / `where_am_i` / `route_to` / `describe_room` / `find_object` / `pick` / `drop` / `ride_elevator` 的返回（压缩信息，按需展开）。
- `progression`：`TaskAgent.update()` 推进自测（idx 0→2→3→4→5）；`all_done=False` 是因为测试记忆里还没有「绿色厨余桶」地标（run7 探索未到街道）。

## 复现

```powershell
python -X utf8 docs\deploy\task_agent.py --memory build\omni\robot_memory_headless_honest.json --task "去厨房拿厨余垃圾袋丢掉" --pose=-2.0,-0.5,0
```

在线实测（run8，honest 全流程 + `--agent`）见 `docs/omni-task-agent.md` §5.2 与 `docs/evidence/honest_runs/run8_agent/`。
