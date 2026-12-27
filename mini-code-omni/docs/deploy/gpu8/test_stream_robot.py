# -*- coding: utf-8 -*-
"""Live check: streaming + early_stop + multi-action regex against gpu8 vLLM."""
import sys, time, json
sys.path.insert(0, "/app")
from vision10fps import session as S
from vision10fps import vllm_client as V

def run(name, user, max_tokens=64, system=None):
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
    print("== %s  %.3fs  streamed=%s early=%s finish=%s" % (
        name, dt, raw.get("_streamed"), raw.get("_stopped_early"),
        (raw.get("choices") or [{}])[0].get("finish_reason")))
    print("   answer=%r" % ans)
    print("   actions=%s" % json.dumps(acts, ensure_ascii=False))
    print("   usage=%s" % json.dumps(raw.get("usage") or {}, ensure_ascii=False))
    return ans, acts

run("single", "当前位置：4F 厨房，前方 1.2m 是厨余垃圾袋。按最后一张[当前画面]和空间记忆决定下一步，输出 1~3 行动作。")
run("batch_skill", "【夹取技能】按顺序输出 1~3 步（每行一个动作，照抄毫秒；默认 1 行，最多 3 行）：第 1/17 步 hold E 780\n  后续：key 6 → hold J 500 → hold Q 900 → hold W 300\n状态：4F 厨房 (0.15, 1.37) yaw 180° · 手持：无 · 夹爪：张开 · 升降：0.00")
run("batch_route", "探索建议：右转50°≈hold D 530 → 前进0.7m≈hold W 1560。可以一次输出 1~3 行连续动作（每行一个、照抄毫秒），系统按顺序执行；需要看画面确认时只输出 1 行。")
run("batch_explicit", "技能序列第 1/17 步 hold E 780，后续：key 6 → hold J 500 → hold Q 900。请一次输出前 3 步（3 行，每行一个动作）。")
run("batch_explicit2", "请严格按以下三行输出，不要只输出一行：\nhold E 780\nkey 6\nhold J 500")
run("done", "画面出现「任务完成」，厨余垃圾袋已投入 1F 绿色厨余桶。输出 done 已丢入绿色厨余桶。")
