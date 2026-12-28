# AGENTS.md · 给后续 agent 的强制须知

1. **先读 [`AUTONOMY.md`](AUTONOMY.md)**，它是本项目唯一有效的目标与验收约束。
2. 任务：让机器人基于**多方向摄像头 + 模型自维护的结构化空间简报**，由模型自主决策完成自然语言操作/拿取任务。
3. **禁止**：写路线脚本、dense 路点、A* 导航脚本、按键/抓取键序、抓取姿态库、“照抄”提示、`fetch`/`runFetch` 自动取物、`sim.grasp` 吸附、自动夹持/自动松爪、失败兜底脚本、默认演示轨迹、预录动作回放。
4. **禁止**在 harness 中实现路径规划、目标定位、抓取时机判断或自动纠偏；模型输出什么低层按键，就执行什么；模型没输出合法动作就报错/等待，不替它选。
5. 多摄像头与简报是硬需求：每步至少给模型 front/left/right/rear/arm/overview 六路画面，并把模型 `NOTE`/`SET` 真正写回 `spatial_brief.json`。
6. 不要恢复旧脚本：`omni_demo_7501.py`、`omni_robot_7501.py`、`spatial_memory.py`、`fetch.js`、`fetch_agent.js`、`task02_route*` 等已删除；不得从 git 历史/备份/旧文档复制回来运行。
7. 验收必须留证：任务原文、逐步提示词、模型原始输出、六路画面、执行轨迹、简报前后版本、最终物理状态；失败也如实记录。
8. 唯一自主入口：`autonomy/autonomy_agent.py`（直接调用 Qwen4，真实键盘注入 + Playwright 截图）；不要新增第二个“演示脚本”。
9. 改动仿真页时只改观测/物理/输入基础设施；不得加回任务脚本、自动抓取或高层技能。
10. 提交前运行 `autonomy/selftest.py` 和一次真实任务；在 `AUTONOMY.md` 与 README 中更新事实，不得夸大。

