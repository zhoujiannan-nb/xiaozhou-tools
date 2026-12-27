# R11 手机遥控证据

对应文档：`docs/omni-remote-control.md`；代码：`docs/deploy/remote_control.py`。

| 文件 | 生成方式 | 内容 |
|---|---|---|
| `mock_test.txt` | `remote_control.py --driver mock --host 127.0.0.1 --port 8791` + `test_remote.py` | 无仿真：页面 8022 bytes（含 W/T/J/Q/6 控件）、health、telemetry、hold/key 执行、auto 拒绝遥控、manual 恢复、events 含 release/takeover |
| `sim_test.json` | `remote_control.py --driver sim --host 127.0.0.1 --port 8791` + `test_remote_sim.py` | 真实 8787 仿真页：reset 后逐步 hold W/A/T/Z/Q、key 6、hold J、key 1、hold K，每步记录 before/after 遥测；auto 拒绝 / manual 接管；`/frame.jpg` 字节数与 JPEG 魔数；`/events` |

## 复现

```powershell
# 终端 1：启动遥控服务（仿真页需 8787 + CDP 9333 在线）
python -X utf8 docs\deploy\remote_control.py --driver sim --host 127.0.0.1 --port 8791
# 终端 2：跑测试脚本（见 sim_test.json 的 steps）
python -X utf8 <test_remote_sim.py>
```
