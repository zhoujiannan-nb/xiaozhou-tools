# -*- coding: utf-8 -*-
"""Probe: batching wording that includes the current step."""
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

STATE = "\n状态：4F 厨房 (0.15, 1.37) yaw 180° · 手持：无 · 夹爪：张开 · 升降：0.00"
run("skill_from1_3", "【夹取技能】从第 1/17 步开始，一次输出连续 3 步（含第 1 步；每行一个动作，照抄毫秒）：第 1/17 步 hold E 780\n  后续：key 6 → hold J 500 → hold Q 900 → hold W 300" + STATE)
run("skill_3lines", "【夹取技能】请一次输出下面 3 行（每行一个动作，照抄毫秒）：\nhold E 780\nkey 6\nhold J 500\n（后续：hold Q 900 → hold W 300）" + STATE)
run("skill_2lines", "【夹取技能】请一次输出下面 2 行（每行一个动作，照抄毫秒）：\nhold E 780\nkey 6\n（后续：hold J 500 → hold Q 900）" + STATE)
run("route_2lines", "探索建议：右转50°≈hold D 530 → 前进0.7m≈hold W 1560。请一次输出这两行（每行一个动作，照抄毫秒）。")
run("route_3lines", "探索建议：右转50°≈hold D 530 → 前进0.7m≈hold W 1560 → 左转20°≈hold A 210。请一次输出这三行（每行一个动作，照抄毫秒）。")
