# -*- coding: utf-8 -*-
"""一键演示：honest 去真值化 + 任务分解 agent 全流程（探索 → 任务）。

一条命令拉起整条链路并开始演示：
  1. 检查/拉起 gpu8 sidecar :9012（必要时 ssh gpu8 拉起 vLLM :9007 / 重启 sidecar 容器）；
  2. 检查/拉起 8787 仿真页、9022 computer-use engine、7501 omni 客户端；
  3. 以可见窗口运行 omni_robot_7501.py --honest --agent：
       左：隔离 Chrome 里的 8787 仿真 FPV 画面；右：7501 Omni 会话页（实时帧 + 动作步骤）；
  4. 结束后保留最终画面，并打印证据文件位置。

默认（推荐演示）：载入 run26 归档记忆 + 跳过探索，直接演示任务阶段（约 2–4 分钟，稳定）。
  python -X utf8 omni_agent_demo.py                 # 默认：honest agent 任务阶段（run26 记忆）
  python -X utf8 omni_agent_demo.py --full          # 冷启动：探索建图 + 任务（约 6–7 分钟，探索有随机性）
  python -X utf8 omni_agent_demo.py --route         # 旧 TASK 02 逐字路线演示（约 1.5 分钟）
  python -X utf8 omni_agent_demo.py --task "去厨房拿厨余垃圾袋丢进绿色厨余桶"
  python -X utf8 omni_agent_demo.py --headless      # 无头回归（不弹窗）
  python -X utf8 omni_agent_demo.py --no-viewer     # 不打开 7501 观看窗口
  python -X utf8 omni_agent_demo.py --out FILE      # 自定义证据 JSON 路径
  python -X utf8 omni_agent_demo.py --check         # 只检查/拉起服务，不跑演示
  python -X utf8 omni_agent_demo.py --no-pause      # 忽略（给 start_agent_demo.bat 用）
"""
import os
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import omni_demo_7501 as demo  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

MINI_ROOT = HERE.parents[1]
EVID = MINI_ROOT / "docs" / "evidence"
RUN26_MEM = EVID / "honest_runs" / "run26_floor_gate" / "robot_memory.json"
DEFAULT_TASK = "去厨房拿厨余垃圾袋丢进绿色厨余桶"


def main():
    args = sys.argv[1:]
    headless = "--headless" in args
    no_viewer = "--no-viewer" in args
    full = "--full" in args
    route = "--route" in args
    check = "--check" in args
    task = DEFAULT_TASK
    if "--task" in args:
        task = args[args.index("--task") + 1]
    out_path = None
    if "--out" in args:
        out_path = Path(args[args.index("--out") + 1]).resolve()

    print("=" * 78, flush=True)
    print("LENEO L-01 · 一键演示 · %s" % (
        "旧 TASK 02 逐字路线" if route else
        ("honest agent 全流程（冷启动探索 → 任务）" if full else "honest agent 任务阶段（载入 run26 记忆）")),
        flush=True)
    print("任务：%s" % task, flush=True)
    print("=" * 78, flush=True)

    if not demo.ensure_services():
        print("[演示] 服务未就绪，退出。", flush=True)
        return 2
    if check:
        print("[演示] 服务检查通过（--check，不跑演示）。", flush=True)
        return 0

    if route:
        cmd = [sys.executable, "-X", "utf8", str(HERE / "omni_demo_7501.py")]
        for a in args:
            if a not in ("--route", "--no-pause"):
                cmd.append(a)
        rc = subprocess.run(cmd, cwd=str(HERE)).returncode
        print("[演示] 结束（rc=%s）。" % rc, flush=True)
        return rc

    if out_path is None:
        out_path = EVID / "honest_runs" / ("demo_agent_full" if full else "demo_agent_fast") / "evidence_full.json"
    cmd = [sys.executable, "-X", "utf8", str(HERE / "omni_robot_7501.py"),
           "--honest", "--agent", "--task", task,
           "--max-explore-steps", "80", "--max-task-steps", "120",
           "--out", str(out_path)]
    if full:
        cmd += ["--fresh"]
    else:
        if not RUN26_MEM.is_file():
            print("[演示] 找不到 run26 归档记忆：%s" % RUN26_MEM, flush=True)
            return 2
        cmd += ["--load-memory", str(RUN26_MEM), "--skip-explore"]
    if headless:
        cmd.append("--headless")
    if no_viewer:
        cmd.append("--no-viewer")
    if "--model-arm" in args:
        # v6.1: 机械臂由模型自己用按键闭环操作（不给标定关节序列）
        cmd.append("--model-arm")

    t0 = time.time()
    rc = subprocess.run(cmd, cwd=str(HERE)).returncode
    dt = time.time() - t0
    print("-" * 78, flush=True)
    print("[演示] 结束 rc=%s · 用时 %.1fs" % (rc, dt), flush=True)
    print("[演示] 证据：%s（同名 .jpg / .map.txt / .svg）" % out_path, flush=True)
    if not headless:
        print("[演示] 可见窗口保留在最终画面：左 8787 仿真 FPV · 右 7501 Omni 会话页；看完直接关闭窗口即可。", flush=True)
    return rc


if __name__ == "__main__":
    sys.exit(main())
