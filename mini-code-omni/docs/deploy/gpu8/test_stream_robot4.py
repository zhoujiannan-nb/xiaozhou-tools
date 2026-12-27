# -*- coding: utf-8 -*-
"""Probe: 5-segment route with 'output first 2 lines' wording."""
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

R5 = "右转50°≈hold D 530 → 前进0.7m≈hold W 1560 → 左转20°≈hold A 210 → 前进1.2m≈hold W 2670 → 右转10°≈hold D 110"
run("route5_first2", "【夹取位】厨余垃圾袋在 (0.15, 1.37)，夹取位 (0.30, 1.76) 朝南(yaw 180°)：约1.5m：" + R5 + "。请一次输出前 2 行（每行一个动作，照抄毫秒）。")
run("route5_soft", "【夹取位】厨余垃圾袋在 (0.15, 1.37)，夹取位 (0.30, 1.76) 朝南(yaw 180°)：约1.5m：" + R5 + "。可以一次输出前 2~3 行（每行一个动作，照抄毫秒）。")
run("route5_plain", "【夹取位】厨余垃圾袋在 (0.15, 1.37)，夹取位 (0.30, 1.76) 朝南(yaw 180°)：约1.5m：" + R5 + "。")
run("skill_rem2", "【夹取技能】从第 16/17 步开始，一次输出连续 2 步（含第 16 步；每行一个动作，照抄毫秒）：第 16/17 步 key 2\n  后续：hold Q 900\n状态：4F 厨房 (0.15, 1.37) yaw 180° · 手持：厨余垃圾袋 · 夹爪：闭合 · 升降：0.30")
