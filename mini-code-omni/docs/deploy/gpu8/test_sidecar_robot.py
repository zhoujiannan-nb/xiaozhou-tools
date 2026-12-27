# -*- coding: utf-8 -*-
import sys, types, importlib

sys.path.insert(0, "/app")
from vision10fps import session as S

ok = True
def check(name, cond, detail=""):
    global ok
    print(("PASS " if cond else "FAIL ") + name + (("  " + str(detail)) if detail else ""))
    if not cond:
        ok = False

# ---- parse_compact_action / parse_action
a = S.parse_compact_action("hold W 1200")
check("parse hold W 1200", a == {"action": "hold", "key": "W", "ms": 1200}, a)
a = S.parse_compact_action("hold W+J 500")
check("parse hold W+J 500", a == {"action": "hold", "key": "W+J", "ms": 500}, a)
a = S.parse_compact_action("W30")
check("parse shorthand W30", a == {"action": "hold", "key": "W", "ms": 2160}, a)
a = S.parse_compact_action("note 厨房")
check("parse note 厨房", a == {"action": "note", "text": "厨房"}, a)
a = S.parse_compact_action("key 2")
check("parse key 2", a == {"action": "key", "key": "2", "repeat": 1}, a)
a = S.parse_compact_action("done 探索完成")
check("parse done", a == {"action": "done", "summary": "探索完成"}, a)
a = S.parse_compact_action("hold T 350\nprogress 抬头看走廊")
check("parse hold+progress", a == {"action": "hold", "key": "T", "ms": 350, "progress": "抬头看走廊"}, a)
check("describe note", S.describe_action({"action": "note", "text": "厨电"}) == "note 厨电")
check("describe hold", S.describe_action({"action": "hold", "key": "W", "ms": 1200}) == "hold W 1200ms")

# ---- guided regex
import re
rx = re.compile(S.ROBOT_GUIDED_REGEX)
for s, want in [("hold W 1200", True), ("hold W+J 500", True), ("key 1", True), ("W30", True),
                ("note 厨房", True), ("note 绿色厨余桶", True), ("wait", True),
                ("done 已投入绿桶", True), ("hold W 1200\nprogress 已到厨房门口", True),
                ("hold W 1200\nhold A 300", True),
                ("hold W 1200\nhold A 300\nkey 6", True),
                ("hold W 1200\nhold A 300\nkey 6\nhold J 500", False),
                ("done 完成\nhold W 500", False),
                ("click 100 200", False), ("hold 1200", False), ("hold W", False),
                ("note ", False), ("", False)]:
    got = bool(rx.match(s))
    check("regex %r -> %s" % (s, want), got == want, got)

# ---- multi-action parsing (batching)
acts = S.parse_compact_actions("hold W 1200\nhold A 300")
check("parse_compact_actions 2 lines", acts == [
    {"action": "hold", "key": "W", "ms": 1200},
    {"action": "hold", "key": "A", "ms": 300}], acts)
acts = S.parse_compact_actions("hold W 1200\nhold A 300\nkey 6\nhold J 500")
check("parse_compact_actions caps at 3", len(acts) == 3 and acts[2] == {"action": "key", "key": "6", "repeat": 1}, acts)
acts = S.parse_compact_actions("hold W 1200\nhold A 300\nprogress 到门口")
check("parse_compact_actions progress attaches to last",
      acts[-1].get("progress") == "到门口" and len(acts) == 2, acts)
acts = S.parse_compact_actions("done 已投入绿桶\nhold W 500")
check("parse_compact_actions done truncates batch", acts == [{"action": "done", "summary": "已投入绿桶"}], acts)
acts = S.parse_actions("hold W 1200\nhold A 300")
check("parse_actions multi", len(acts) == 2 and acts[1]["key"] == "A", acts)
acts = S.parse_actions('{"action":"click","x":10,"y":20}')
check("parse_actions json fallback", acts == [{"action": "click", "x": 10, "y": 20}], acts)
check("parse_compact_action still returns first",
      S.parse_compact_action("hold W 1200\nhold A 300") == {"action": "hold", "key": "W", "ms": 1200})
# ---- streaming early stop predicate (only when the grammar cannot extend)
check("early_stop done not early (summary still streaming)", S.robot_early_stop("done 已") is False)
check("early_stop 3 actions ending hold not early (digits may stream)", S.robot_early_stop("hold W 1200\nhold A 300\nhold J 50") is False)
check("early_stop 3 actions ending wait", S.robot_early_stop("hold W 1200\nhold A 300\nwait") is True)
check("early_stop 3 actions ending shorthand", S.robot_early_stop("hold W 1200\nhold A 300\nW30") is True)
check("early_stop single action not early", S.robot_early_stop("hold W 1200") is False)
check("early_stop partial not early", S.robot_early_stop("hold W 12") is False)
check("early_stop 2 actions not early", S.robot_early_stop("hold W 1200\nhold A 300") is False)

# ---- robot mode question / detection (no runtime needed: construct session with dummy encoder)
class Dummy: pass
sess = S.ActionSession("test", Dummy())
sess.instruction = "【机器人模式】阶段2：把厨余垃圾袋丢到 1F 绿色厨余桶"
sess._robot_context = "当前位置：4F 公寓 (1.8,-1.35) 朝向 北\n- 2.0m 右前 「厨房」"
check("is_robot", sess._is_robot() is True)
check("not literal", sess._is_literal() is False)
q = sess._question()
check("question has brief", "【空间记忆与本体状态】" in q and "当前位置：4F 公寓" in q, q[:120].replace("\n", " | "))
check("question strips marker", "任务：阶段2" in q and "【机器人模式】" not in q)
check("question asks robot action", "输出 1~3 行动作" in q and "按最后一张[当前画面]和空间记忆决定下一步" in q)
sess.instruction = "普通屏幕任务：点开设置"
check("robot flag off", sess._is_robot() is False and "空间记忆" not in sess._question())
# context message handling is async but simple; verify method presence/state fields
check("config_payload has no robot ctx", "robot_context_chars" not in sess.config_payload())
st = sess.snapshot_state()
check("state exposes robot mode", "robot_mode" in (st.get("task") or {}), (st.get("task") or {}).get("robot_mode"))
# robot mode plan skip (uses _event only; no runtime needed)
sess.instruction = "【机器人模式】探索"
sess._robot_context = "brief"
import asyncio
asyncio.run(sess._generate_plan(0))
check("robot plan skipped", sess._plan == "【机器人模式】探索" and int(sess.stats.get("plan_skipped", 0)) == 1,
      (sess._plan, sess.stats.get("plan_skipped")))

# ---- v6 pull handshake: context_request / context(seq)
class FakeWS:
    def __init__(self):
        self.sent = []
    async def send_text(self, s):
        self.sent.append(s)

async def _pull_ok():
    s = S.ActionSession("pull1", Dummy())
    s.instruction = "【机器人模式】x"
    s.ws = FakeWS()
    t = asyncio.create_task(s._pull_robot_context(7))
    await asyncio.sleep(0.05)
    seq = s._robot_ctx_seq
    await s._on_control({"type": "context", "text": "新简报", "seq": seq})
    await asyncio.wait_for(t, 1.0)
    return s, seq

s2, seq2 = asyncio.run(_pull_ok())
check("pull emits context_request", any('"context_request"' in x and ('"seq":%d' % seq2) in x for x in s2.ws.sent),
      s2.ws.sent)
check("pull resolved with fresh brief", s2._robot_context == "新简报" and s2._robot_ctx_applied == seq2
      and s2.stats.get("last_context_wait_s") is not None, (s2._robot_context, s2._robot_ctx_applied, s2.stats.get("last_context_wait_s")))
check("pull brief in next question", "新简报" in s2._question())

async def _pull_timeout():
    s = S.ActionSession("pull2", Dummy())
    s.instruction = "【机器人模式】x"
    s.ws = FakeWS()
    s._robot_context = "旧简报"
    s.robot_context_timeout_s = 0.1
    t0 = __import__("time").perf_counter()
    await s._pull_robot_context(8)
    return s, __import__("time").perf_counter() - t0

s3, dt3 = asyncio.run(_pull_timeout())
check("pull timeout falls back to old brief", s3._robot_context == "旧简报" and int(s3.stats.get("context_timeouts", 0)) == 1 and dt3 >= 0.09,
      (dt3, s3.stats.get("context_timeouts")))

async def _stale_seq():
    s = S.ActionSession("pull3", Dummy())
    s.instruction = "【机器人模式】x"
    s.ws = FakeWS()
    await s._on_control({"type": "context", "text": "proactive"})
    await s._on_control({"type": "context", "text": "new", "seq": 3})
    await s._on_control({"type": "context", "text": "old", "seq": 2})
    return s

s4 = asyncio.run(_stale_seq())
check("proactive push + stale seq ignored", s4._robot_context == "new" and s4._robot_ctx_applied == 3,
      (s4._robot_context, s4._robot_ctx_applied))
check("state exposes ctx seq", "robot_ctx_seq" in sess.snapshot_state()["task"])
print("===== %s =====" % ("ALL PASS" if ok else "SOME FAILED"))
sys.exit(0 if ok else 1)
