# -*- coding: utf-8 -*-
"""Probe: skill hint formats at step 8/17 (the step the model skipped in run13)."""
import sys, time
sys.path.insert(0, "/app")
from vision10fps import session as S
from vision10fps import vllm_client as V

def run(name, user, max_tokens=64):
    msgs = [{"role": "system", "content": S.ROBOT_SYSTEM},
            {"role": "user", "content": user}]
    t0 = time.perf_counter()
    raw = V.chat_text(msgs, max_tokens=max_tokens, temperature=0.0,
                      guided_regex=S.ROBOT_GUIDED_REGEX, timeout=60.0,
                      stream=True, early_stop=S.robot_early_stop)
    dt = time.perf_counter() - t0
    ans = ((raw.get("choices") or [{}])[0].get("message") or {}).get("content") or ""
    acts = S.parse_actions(ans)
    print("== %s  %.3fs early=%s n=%d answer=%r" % (name, dt, raw.get("_stopped_early"), len(acts), ans))

STATE = "\n状态：L0 层 (-3.15, 0.69) yaw 1260° · 手持：无 · 夹爪：闭合 · 升降：-0.20"
PREFIX = "任务进度 3/7：✓1.去厨房 ✓2.找厨余垃圾袋 ▶3.夹取厨余垃圾袋 ·4.去电梯口 ·5.乘电梯换层 ·6.去绿色厨余桶 ·7.投放绿色厨余桶\n【子任务 3/7】夹取「厨余垃圾袋」｜现在在 L0「房间」 (-3.15, 0.69)\n"

run("old_step8", PREFIX + "【夹取技能】从第 8/17 步开始，一次输出连续 3 步（含第 8 步；每行一个动作，照抄毫秒）：hold J 160\n  后续：key 6 → hold K 580 → hold Q 780 → key 2" + STATE)
run("lines_step8", PREFIX + "【夹取技能】请一次输出下面 3 行（每行一个动作，照抄毫秒）：\nhold J 160\nkey 6\nhold K 580\n（后续：hold Q 780 → key 2 → hold K 2020）" + STATE)
run("lines_step1", PREFIX + "【夹取技能】请一次输出下面 3 行（每行一个动作，照抄毫秒）：\nhold E 1000\nhold K 20\nkey 2\n（后续：hold J 2020 → key 3 → hold K 1260）" + STATE)
run("lines_step15", PREFIX + "【夹取技能】请一次输出下面 3 行（每行一个动作，照抄毫秒）：\nhold J 1280\nkey 4\nhold K 160\n（后续：无）" + STATE)
run("lines_step16", PREFIX + "【夹取技能】请一次输出下面 2 行（每行一个动作，照抄毫秒）：\nkey 4\nhold K 160" + STATE)
