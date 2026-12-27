# -*- coding: utf-8 -*-
"""Probe: which wording makes the model batch 2-3 actions under guided regex."""
import sys, time, json
sys.path.insert(0, "/app")
from vision10fps import session as S
from vision10fps import vllm_client as V

def run(name, user, system=None, max_tokens=64):
    msgs = [
        {"role": "system", "content": system or S.ROBOT_SYSTEM},
        {"role": "user", "content": user},
    ]
    t0 = time.perf_counter()
    raw = V.chat_text(msgs, max_tokens=max_tokens, temperature=0.0,
                      guided_regex=S.ROBOT_GUIDED_REGEX, timeout=60.0,
                      stream=True, early_stop=S.robot_early_stop)
    dt = time.perf_counter() - t0
    ans = ((raw.get("choices") or [{}])[0].get("message") or {}).get("content") or ""
    acts = S.parse_actions(ans)
    print("== %s  %.3fs early=%s n=%d answer=%r" % (name, dt, raw.get("_stopped_early"), len(acts), ans))
    return ans, acts

SKILL = "【夹取技能】一次输出接下来的 3 步（每行一个动作，照抄毫秒；不足 3 步就输出剩余全部）：第 1/17 步 hold E 780\n  后续：key 6 → hold J 500 → hold Q 900 → hold W 300\n状态：4F 厨房 (0.15, 1.37) yaw 180° · 手持：无 · 夹爪：张开 · 升降：0.00"
run("skill_explicit3", SKILL)
run("skill_explicit3_nosys", SKILL, system="你是机器人驾驶助手，按提示输出动作。")
ROUTE = "探索建议：右转50°≈hold D 530 → 前进0.7m≈hold W 1560。请一次输出这两行（每行一个动作，照抄毫秒）。"
run("route_explicit2", ROUTE)
ROUTE2 = "探索建议：右转50°≈hold D 530 → 前进0.7m≈hold W 1560。可以一次输出 1~3 行连续动作（每行一个、照抄毫秒），系统按顺序执行；需要看画面确认时只输出 1 行。"
run("route_soft", ROUTE2)
SYS2 = S.ROBOT_SYSTEM.replace(
    "1) 默认输出 1 个动作；若接下来 2~3 个动作是确定的连续动作（如 转向+前进、下降+选关节+闭合夹爪、note+前进），可一次输出多行（每行一个动作，最多 3 个），系统按顺序执行；需要看画面确认结果时只输出 1 个。",
    "1) 简报/技能给出连续步骤（如「第 1/17 步 … 后续：…」或「A → B」路线）时，一次输出接下来的 2~3 行（每行一个动作，最多 3 个），系统按顺序执行；只有需要看画面确认结果时才只输出 1 行。")
run("skill_explicit3_sys2", SKILL, system=SYS2)
run("route_soft_sys2", ROUTE2, system=SYS2)
