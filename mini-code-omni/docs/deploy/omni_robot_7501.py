# -*- coding: utf-8 -*-
"""v6 · 方向2「真·视觉自主」演示/回归驱动（omni_robot_7501.py）。

不再逐字照抄：指令只给任务说明；模型看第一视角画面 + 本地监督器提供的
空间记忆简报，自己决定每一步动作（hold 按键 毫秒 / key 按键 / note 名称 / wait / done 结果）。

链路：本脚本（监督器）→ 7501 /api/omni/session/task → 9022 engine → 隔离 Chrome CDP → 8787 仿真页
      sidecar（gpu8 :9012）在每次机器人模式决策前发 context_request(seq)（WebSocket），
      engine 把它暴露为 GET /live/session/state 的 context_req；监督器用 CDP 读仿真遥测 +
      __SIM__.scan() 更新 HomeMap（spatial_memory.py：0.1m 占据栅格 + 语义地标 + 路点/拓扑图），
      再把最新简报 POST /live/session/context {text, seq} 回给 sidecar 注入下一次 prompt。
      模型输出 note 名称 → 监督器按当时遥测位姿记录语义地标。

两个阶段（默认都跑；--explore-only / --skip-explore 可单跑）：
  阶段1 探索建图：模型自主驾驶 4F 公寓 → note 厨房 / 厨余垃圾袋 / 电梯口 → 乘电梯下 1F →
                  note 绿色厨余桶 / 1F电梯口 → done。
  阶段2 家庭任务 TASK 02：用空间记忆（地标 + A* 通行建议 + 局部精细图）导航、夹取垃圾袋、
                  乘电梯到 1F、投入绿色厨余桶 → done。

用法：
  python -X utf8 omni_robot_7501.py                    # 可见窗口
  python -X utf8 omni_robot_7501.py --headless         # 无头回归
  python -X utf8 omni_robot_7501.py --explore-only --max-explore-steps 25 --max-explore-s 150
  python -X utf8 omni_robot_7501.py --no-viewer --skip-explore --out docs/evidence/x.json
"""
import atexit
import json
import math
import os
import re
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import omni_demo_7501 as demo  # noqa: E402  (reuse service helpers)
from spatial_memory import HomeMap  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

MINI_ROOT = HERE.parents[1]
EVID = MINI_ROOT / "docs" / "evidence"
BUILD = MINI_ROOT / "build" / "omni"
BASE = demo.BASE        # 7501
ENGINE = demo.ENGINE    # 9022
SIM = demo.SIM          # 8787
CDP = demo.CDP          # 9333

# ---------------------------------------------------------------------------
# 阶段指令（只给任务说明与目标，不逐字给路线/时长；动作由模型自己决定）
# ---------------------------------------------------------------------------
EXPLORE_INSTRUCTION = (
    "【机器人模式】阶段1：探索建图（先不搬东西）。\n"
    "这是 4F 公寓；电梯在走廊尽头，坐到 1F 是街道层。\n"
    "自主驾驶把两层走一遍：简报有「探索建议」/「通行建议」就照它走——它是相对你当前朝向的动作+毫秒"
    "（如「右转50°≈hold D 530 → 前进0.7m≈hold W 1560」）：每步只做第一项、照抄毫秒，做完看新简报再走下一项。\n"
    "记地标是阶段1的核心任务：简报出现【地标提醒】时，只要你已经看到或到达了提醒里的某个地点（厨房操作台、地上的厨余垃圾袋、餐桌、电梯口、1F 绿色厨余桶），"
    "就单独用一步输出 note 名称（如 note 厨房 / note 厨余垃圾袋 / note 电梯口 / note 绿色厨余桶），note 不移动车；记完再继续走。没记 note 等于没记住。\n"
    "开进电梯轿厢会自动下行到 1F；到 1F 后记 note 绿色厨余桶、note 1F电梯口。\n"
    "全记好输出：done 探索完成\n"
    "提示：雷达前方 ≥1.0 才前进；前方 <0.5 就按规则2转向或后退；某方向连续走不动就别硬撞，换探索建议的下一项。"
)
EXPLORE_CONTINUE = (
    "【机器人模式】继续阶段1探索建图：补齐还缺的地标（4F 厨房/厨余垃圾袋/电梯口；1F 绿色厨余桶/1F电梯口）。"
    "看简报「已建图」「地标」和【地标提醒】，缺哪个去找哪个，到了就单独一步 note 名称；齐了输出 done 探索完成。"
)

TASK_INSTRUCTION = (
    "【机器人模式】阶段2 TASK 02：把 4F 厨房的厨余垃圾袋丢进 1F 街道层的绿色厨余桶。\n"
    "按【空间记忆与本体状态】简报导航与夹取：\n"
    "1) 走到「厨余垃圾袋」地标旁并朝向它（不在本层就先坐电梯换层）。\n"
    "2) 夹取：hold E 降低桅杆让夹爪贴近袋子；key 2/3/4 选关节、J/K 微调把夹爪套到袋子上；key 6 后 K 闭合。"
    "简报「手持」显示袋名才算夹住，夹住后 hold Q 800 抬高。\n"
    "3) 带袋去「电梯口」，对准门中线开进轿厢，等简报变成 1F 街道层。\n"
    "4) 到「绿色厨余桶」旁（投放窗在桶北侧），key 6 后 J 张开释放，等 1 秒。\n"
    "5) 画面出现「任务完成」后输出 done 已丢入绿色厨余桶。没夹住就调整位置和关节再试。"
)
TASK_CONTINUE = (
    "【机器人模式】继续阶段2 TASK 02：垃圾袋还没丢进 1F 绿色厨余桶。"
    "看简报「手持」和当前楼层，从卡住那步接着做：没夹住就重夹；夹住了就去电梯口下楼；"
    "到 1F 就朝绿色厨余桶开并松爪。看到「任务完成」后输出 done 已丢入绿色厨余桶。"
)

PHASES = {
    "explore": {
        "name": "阶段1 探索建图",
        "instructions": [EXPLORE_INSTRUCTION, EXPLORE_CONTINUE],
        "targets": ["电梯口", "厨房", "厨余垃圾袋"],
        "max_steps": 60,
        "max_wall_s": 420.0,
        "max_attempts": 2,
    },
    "task": {
        "name": "阶段2 TASK 02 丢垃圾",
        "instructions": [TASK_INSTRUCTION, TASK_CONTINUE],
        "targets": ["厨余垃圾袋", "电梯口", "绿色厨余桶", "厨房"],
        "max_steps": 90,
        "max_wall_s": 600.0,
        "max_attempts": 2,
    },
}

# ---------------------------------------------------------------------------
# CDP telemetry + lidar scan (one evaluate per read)
# ---------------------------------------------------------------------------
TEL_JS = r"""() => {
  const S = window.__SIM__; if (!S || !S.state) return null;
  let s; try { s = S.state(); } catch (e) { return {err: String(e)}; }
  const rt = s.robot;
  let sc = null; try { sc = S.scan({rays: 72, fovDeg: 360, maxRange: 6.0}); } catch (e) { sc = null; }
  return {view: s.view, level: s.level, phase: s.lift.phase,
    x: rt.x, z: rt.z, yaw: rt.yaw,
    lift: s.liftJoint.pos, liftMm: s.liftJoint.mm,
    sel: s.selected, selName: s.selectedJointName, grip: s.gripper,
    jointsDeg: (s.jointsDeg || []).map(v => +(+v).toFixed(1)),
    held: (s.holding || []).slice(), trash: s.trash, done: s.trashDone,
    item: {held: !!s.trashItem.held, binned: !!s.trashItem.binned, level: s.trashItem.level},
    odom: rt.odometer || 0, toast: s.toast || '', toastVisible: !!s.toastVisible,
    tilt: (() => { try { return S.fpvRig().worldPitchDeg; } catch (e) { return null; } })(),
    scan: sc};
}"""

SET_FPV_JS = r"""() => {
  const S = window.__SIM__; if (!S || !S.setView) return false;
  if (S.state().view === 'fpv') return true;
  S.setView('fpv'); return true;
}"""


class Sim:
    def __init__(self):
        self.pw = sync_playwright().start()
        self.b = self.pw.chromium.connect_over_cdp(CDP, timeout=15000)
        self.pg = None
        for ctx in self.b.contexts:
            for page in ctx.pages:
                if "8787" in page.url:
                    self.pg = page

    def ready(self, timeout=60.0):
        if self.pg is None:
            return False
        t0 = time.time()
        while time.time() - t0 < timeout:
            try:
                if self.pg.evaluate("() => !!(window.__SIM__ && window.__SIM__.state && window.__SIM__.scan)"):
                    return True
            except Exception:
                pass
            time.sleep(0.25)
        return False

    def read(self):
        try:
            return self.pg.evaluate(TEL_JS)
        except Exception as e:
            return {"err": repr(e)}

    def keep_fpv(self):
        try:
            return bool(self.pg.evaluate(SET_FPV_JS))
        except Exception:
            return False

    def close(self):
        try:
            self.b.close()
        except Exception:
            pass
        self.disconnect()

    def disconnect(self):
        try:
            self.pw.stop()
        except Exception:
            pass


# ---------------------------------------------------------------------------
def pose_of(tel):
    return {"floor": "street" if tel.get("level") == "street" else "apt",
            "x": float(tel["x"]), "z": float(tel["z"]),
            "yawDeg": float(tel["yaw"]) * 180.0 / math.pi}


def radar_text(scan):
    """Nearest obstacle per 8-way sector from the 360° lidar sweep, relative to heading."""
    if not scan:
        return ""
    ang = scan.get("angles") or []
    rng = scan.get("ranges") or []
    names = ["前", "左前", "左", "左后", "后", "右后", "右", "右前"]
    best = [None] * 8
    for a, r in zip(ang, rng):
        aa = ((float(a) + 180.0) % 360.0) - 180.0
        idx = int(round(aa / 45.0)) % 8
        rv = float(r)
        if best[idx] is None or rv < best[idx]:
            best[idx] = rv
    out = []
    for nm, b in zip(names, best):
        if b is not None:
            out.append("%s%s" % (nm, "空" if b >= 5.6 else "%.1f" % b))
    return " ".join(out)


def split_note(text):
    t = str(text or "").strip()
    t = re.sub(r"^(note|标注|地标|mark)\s*[:：]?\s*", "", t, flags=re.I)
    t = t.strip(" 　,，。;；、")
    if not t:
        return "", ""
    m = re.match(r"^([^\s（(:：,，、-]+)[\s（(:：,，、-]*(.*)$", t)
    if not m:
        return t[:20], ""
    name = m.group(1).strip()[:20]
    desc = (m.group(2) or "").strip(" 　（）()）").strip()[:60]
    return name, desc


def tel_brief(tel):
    """Compact telemetry snapshot for evidence."""
    if not tel or tel.get("err"):
        return {"err": (tel or {}).get("err")}
    return {"level": tel.get("level"), "phase": tel.get("phase"), "view": tel.get("view"),
            "x": round(float(tel["x"]), 3), "z": round(float(tel["z"]), 3),
            "yawDeg": round(float(tel["yaw"]) * 180.0 / math.pi, 1),
            "lift": round(float(tel["lift"]), 3), "sel": tel.get("selName"),
            "grip": round(float(tel["grip"]), 2), "held": tel.get("held"),
            "trash": tel.get("trash"), "done": bool(tel.get("done")),
            "binned": bool((tel.get("item") or {}).get("binned")), "toast": tel.get("toast")}


# ---------------------------------------------------------------------------
class Supervisor:
    """Local robot supervisor: telemetry + lidar → HomeMap → prompt brief.

    It never drives the robot: every motion/arm action is chosen by the model.
    It serves three things over the engine API:
      * executed_steps  → integrate scan, register `note` landmarks at the live pose
      * context_request → read pose+scan, build the spatial-memory brief, send it back
      * keeps the onboard FPV view on (the sim auto-switches to the bins camera at 1F)
    """

    def __init__(self, sim, hm, log):
        self.sim = sim
        self.hm = hm
        self.log = log
        self.targets = []
        self.last_tel = None
        self.last_pose = None
        self.served_seq = 0
        self.cur_tid = 0
        self.last_step = 0
        self.last_brief = ""
        self.notes = []
        self.fpv_switches = 0
        self.explore_hint = False
        self.fh_state = None        # frontier progress / culling bookkeeping
        self.stuck_n = 0            # consecutive drive attempts with the robot not moving
        self._stuck_prev = None     # (x, z, yawDeg) at the previous brief
        self._stuck_step = None     # step already accounted for (one count per step)
        self._last_drive = None     # was the most recent executed action a drive action (W/S/A/D)?

    # ---- engine state helpers
    @staticmethod
    def engine_state():
        return demo.get("/live/session/state", timeout=6, base=ENGINE)

    @staticmethod
    def task_info(es):
        rem = es.get("remote") or {}
        return rem.get("task") or {}

    # ---- telemetry → map
    def refresh(self, step=None, keep_fpv=True):
        tel = self.sim.read()
        if not tel or tel.get("err"):
            return None, None
        if keep_fpv and tel.get("view") != "fpv":
            if self.sim.keep_fpv():
                self.fpv_switches += 1
                self.log("   [监督器] 仿真自动切到 %s 视角 → 监督器切回第一视角 fpv（等效点「02 第一视角」按钮）" % tel.get("view"))
                time.sleep(0.05)
                tel = self.sim.read() or tel
        pose = pose_of(tel)
        self.hm.observe(pose, tel.get("scan"), step=step)
        self.last_tel, self.last_pose = tel, pose
        return tel, pose

    def _frontier_progress_check(self, pose):
        """Arrival / progress / culling bookkeeping for the exploration hint.

        * Arrival: the robot reached the frontier hinted on the previous brief
          (<= 0.5 m) → `mark_frontier_done` (persisted in the memory JSON), so
          the next brief suggests the next unexplored area.
        * Culling: the 0.1 m occupancy grid cannot tell a 0.65 m gap
          (impassable, chassis is 0.66 m wide) from a 0.8 m corridor, so a
          suggested frontier may be unreachable.  If the robot stays within
          0.45 m of where the hint first appeared for >= 4 briefs and >= 12 s,
          give up on that frontier (`mark_frontier_done`) and pick the next.
        """
        if not self.explore_hint:
            self.fh_state = None
            return
        st = self.fh_state
        # 1) arrived at the previously hinted frontier?
        if st is not None:
            tx, tz = st["target"]
            if math.hypot(float(pose["x"]) - tx, float(pose["z"]) - tz) <= 0.5:
                self.hm.mark_frontier_done(tx, tz)
                self.log("   [监督器] 到达探索建议目标 (%.2f, %.2f) → 记为已探明，换下一处" % (tx, tz))
                self.fh_state = None
                self.hm.last_frontier_hint = None
                return
        fh = self.hm.last_frontier_hint
        tgt = tuple(fh["target"]) if (fh and fh.get("found") and fh.get("target")) else None
        now = time.time()
        if tgt is None:
            self.fh_state = None
            return
        if st is None or st["target"] != tgt:
            self.fh_state = {"target": tgt, "x": float(pose["x"]), "z": float(pose["z"]),
                             "n": 0, "t": now}
            return
        st["n"] += 1
        if math.hypot(float(pose["x"]) - st["x"], float(pose["z"]) - st["z"]) >= 0.45:
            st["x"], st["z"], st["n"], st["t"] = float(pose["x"]), float(pose["z"]), 0, now
            return
        if st["n"] >= 4 and now - st["t"] >= 12.0:
            self.hm.mark_frontier_done(tgt[0], tgt[1])
            self.log("   [监督器] 探索建议 (%.2f, %.2f) 连续 %d 次无进展 → 放弃该未探明方向，改去下一处" % (
                tgt[0], tgt[1], st["n"]))
            self.hm.last_frontier_hint = None
            self.fh_state = None

    @staticmethod
    def _is_drive_action(act):
        """True for base-motion actions (hold W/S/A/D, incl. combos like W+J)."""
        if not isinstance(act, dict) or str(act.get("action") or "").lower() != "hold":
            return False
        key = str(act.get("key") or "").upper()
        return any(k in key for k in ("W", "S", "A", "D"))

    def _stuck_check(self, pose, step=None):
        """Count consecutive DRIVE attempts where the robot neither moved nor turned.

        Only briefs right after an executed drive action (hold W/S/A/D) are
        compared: `note`, gimbal tilt (T/G/Z/X), arm keys and `wait` leave the
        pose unchanged by design and must not be mistaken for being wedged.
        The 2-D scanner reports the obstacle surfaces, but the collision margin
        of the chassis (R_COLL 0.33 m) plus low floor pickables (R_COLL +
        blockR) is wider than one 0.1 m cell, so the robot can end up wedged
        against a cushion / bag / table leg with a "free-looking" cell ahead:
        every forward step is refused and the route hint may keep asking for
        the same move.  After 2 such briefs the supervisor prepends an explicit
        back-off action (hold S) to the brief so the model first frees itself.
        """
        cur = (float(pose["x"]), float(pose["z"]), float(pose["yawDeg"]))
        if step is not None:
            try:
                step = int(step)
            except Exception:
                step = None
        if step is not None and step == self._stuck_step:
            return self.stuck_n >= 2
        self._stuck_step = step
        prev = self._stuck_prev
        self._stuck_prev = cur
        drive = self._last_drive
        self._last_drive = None
        if prev is None or not drive:
            return self.stuck_n >= 2
        d = math.hypot(cur[0] - prev[0], cur[1] - prev[1])
        dyaw = abs(((cur[2] - prev[2] + 180.0) % 360.0) - 180.0)
        if d < 0.06 and dyaw < 12.0:
            self.stuck_n += 1
        else:
            self.stuck_n = 0
        if self.stuck_n == 2:
            self.log("   [监督器] 连续 2 次简报期间机器人几乎没动 (%.2f, %.2f, yaw %.0f°) → 下次简报附加脱困后退动作" % cur)
        if self.stuck_n >= 2 and self.stuck_n % 2 == 0:
            try:
                n = self.hm.add_avoid(pose.get("floor"), cur[0], cur[1], radius=0.42, ttl=45.0)
                self.log("   [监督器] 把卡住处 (%.2f, %.2f) 周围 %.1fm 标为临时绕行区（%d 格，45s 内 A* 绕开）" % (cur[0], cur[1], 0.42, n))
            except Exception as e:
                self.log("   [监督器] add_avoid 失败: %r" % (e,))
        return self.stuck_n >= 2

    def brief(self, tel, pose, step=None):
        prop = {
            "holding": (",".join(tel.get("held") or []) or None),
            "gripper": ("闭合" if float(tel.get("grip") or 0) <= 0.92 else "张开"),
            "lift": float(tel.get("lift") or 0.0),
            "selected": tel.get("selName"),
            "radar_preview": radar_text(tel.get("scan")),
        }
        if self.explore_hint:
            self._frontier_progress_check(pose)
        stuck = self._stuck_check(pose, step=step)
        prefer = None
        if self.explore_hint and self.fh_state is not None:
            prefer = tuple(self.fh_state["target"])
        text = self.hm.brief(pose, prop=prop, targets=list(self.targets or []),
                             explore_hint=self.explore_hint, prefer_frontier=prefer)
        # landmark-note reminder: in run 1 the model drove 41 steps and never
        # emitted `note` by itself, so its own map stayed landmark-less (the
        # task phase then had nothing to route to).  Remind it, in the brief it
        # reads every step, which target landmarks are still unrecorded.
        try:
            if self.explore_hint:
                want = [t for t in (self.targets or []) if self.hm.find_landmark(t) is None]
            else:
                want = list(self.targets or []) if not self.hm.landmarks else []
        except Exception:
            want = []
        remind = []
        if stuck:
            remind.append("【脱困】连续%d次简报期间小车几乎没动（贴住家具/物品被挡住）。本次只输出这一个动作："
                          "hold S 450（后退约0.2m脱困），不要执行下面的探索/路线建议；若执行后仍没动，下一步就 hold A 1900 掉头，再按新建议走。" % max(2, self.stuck_n))
        if want:
            tilt = None
            try:
                tilt = float((tel or {}).get("tilt"))
            except Exception:
                tilt = None
            if tilt is not None and tilt < -25.0:
                # run 1/2: the default FPV world pitch is -45° (floor only) and the model never
                # tilted the gimbal itself → it never recognised a room and never emitted note.
                # tilt = worldPitchDeg (-45 default; hold T 300 @91.7°/s → ≈-17°, sees walls/counters).
                remind.append("【抬头观察】镜头现在朝下 %.0f°（画面只看得到地面和家具下沿，认不出房间）。"
                              "本步只输出这一个动作：hold T 300（抬头平视，看清前方是什么房间/有没有厨房、餐桌、厨余垃圾袋、电梯门）；"
                              "下一步再按【地标提醒】note 或继续走。" % tilt)
            else:
                remind.append("【地标提醒】还没记下：%s。只要画面里出现或你到达了其中某个地点（例如厨房操作台/冰箱、地上的厨余垃圾袋、"
                              "电梯门、餐桌、1F 绿色厨余桶），本步就只输出「note 名称」（如 note 厨房 / note 厨余垃圾袋 / note 电梯口 / "
                              "note 绿色厨余桶 / note 餐桌 / note 1F电梯口）；note 不移动小车，下一步再按建议继续走。" % "、".join(want[:4]))
        if remind:
            text = "\n".join(remind) + "\n" + text
        self.last_brief = text
        return text

    # ---- engine callbacks
    def handle_steps(self, es):
        steps = es.get("executed_steps") or []
        new = []
        for rec in steps:
            try:
                tid = int(rec.get("task_id") or 0)
                stp = int(rec.get("step") or 0)
            except Exception:
                continue
            if self.cur_tid and tid != self.cur_tid:
                continue
            if stp <= self.last_step:
                continue
            new.append(rec)
        new.sort(key=lambda r: int(r.get("step") or 0))
        out = []
        for rec in new:
            stp = int(rec.get("step") or 0)
            self.last_step = stp
            act = rec.get("action") or {}
            executed = bool(rec.get("executed"))
            if executed:
                self._last_drive = self._is_drive_action(act)
            tel, pose = self.refresh(step=stp)
            entry = {"step": stp, "action": act, "executed": executed,
                     "error": rec.get("error") or "",
                     "tel": tel_brief(tel) if tel else None}
            if executed and str(act.get("action")) == "note" and tel:
                name, desc = split_note(act.get("text"))
                if name:
                    try:
                        lm = self.hm.note_landmark(name, pose["floor"], pose["x"], pose["z"],
                                                   yaw_deg=pose["yawDeg"], desc=desc,
                                                   source="model_vision", step=stp)
                        entry["landmark"] = {"name": lm["name"], "floor": lm["floor"],
                                             "x": lm["x"], "z": lm["z"], "category": lm.get("category"),
                                             "desc": lm.get("desc"), "observations": lm.get("observations")}
                        self.notes.append(entry["landmark"])
                        self.log("   [地标] note 「%s」→ %s (%.2f, %.2f) [%s]%s" % (
                            lm["name"], lm["floor"], lm["x"], lm["z"], lm.get("category"),
                            ("：" + desc) if desc else ""))
                    except Exception as e:
                        entry["landmark_error"] = repr(e)
            out.append(entry)
        return out

    def handle_context(self, es):
        req = es.get("context_req") or {}
        try:
            seq = int(req.get("seq") or 0)
        except Exception:
            seq = 0
        if not seq or seq <= self.served_seq:
            return None
        self.served_seq = seq
        tel, pose = self.refresh(step=None)
        if not tel:
            return None
        text = self.brief(tel, pose, step=req.get("step"))
        r = demo.post("/live/session/context", {"text": text, "seq": seq}, timeout=8, base=ENGINE)
        return {"seq": seq, "chars": len(text), "ok": bool(r.get("ok")),
                "pose": {"floor": pose["floor"], "x": round(pose["x"], 2), "z": round(pose["z"], 2),
                         "yawDeg": round(pose["yawDeg"], 1)}}

    def push_proactive(self):
        """Push one brief before the first task prompt (no seq)."""
        tel, pose = self.refresh(step=None)
        if not tel:
            return 0
        text = self.brief(tel, pose)
        demo.post("/live/session/context", {"text": text}, timeout=8, base=ENGINE)
        return len(text)

    def serve(self):
        es = self.engine_state()
        step_recs = self.handle_steps(es)
        ctx_rec = self.handle_context(es)
        return es, step_recs, ctx_rec


# ---------------------------------------------------------------------------
class Runner:
    def __init__(self, sup, log):
        self.sup = sup
        self.log = log
        self.all_records = []
        self.phase_records = {}

    def _wait_new_task(self, prev_tid, timeout=12.0):
        t0 = time.time()
        while time.time() - t0 < timeout:
            es = self.sup.engine_state()
            ti = self.sup.task_info(es)
            if ti.get("id") != prev_tid and ti.get("active"):
                return ti.get("id"), es
            time.sleep(0.03)
        return None, es

    def run_phase(self, key, spec, steps_used_global=0):
        sup = self.sup
        sup.targets = list(spec.get("targets") or [])
        sup.explore_hint = (key == "explore")
        phase = {"key": key, "name": spec["name"], "started_at": time.strftime("%Y-%m-%d %H:%M:%S"),
                 "attempts": [], "records": [], "outcome": "error", "summary": "", "steps": 0}
        t_phase = time.time()
        phase_steps = 0
        outcome, summary, last_err = "error", "", ""
        for attempt in range(1, int(spec.get("max_attempts") or 1) + 1):
            wall_used = time.time() - t_phase
            if phase_steps >= spec["max_steps"] or wall_used >= spec["max_wall_s"]:
                outcome = "max_steps" if phase_steps >= spec["max_steps"] else "timeout"
                break
            instr = spec["instructions"][min(attempt - 1, len(spec["instructions"]) - 1)]
            self.log("\n" + "=" * 78)
            self.log("[%s] 第 %d 次尝试 · 已用 %d 步 / %.0fs · 预算 %d 步 / %.0fs" % (
                spec["name"], attempt, phase_steps, wall_used, spec["max_steps"], spec["max_wall_s"]))
            nchar = sup.push_proactive()
            es = sup.engine_state()
            prev_tid = (sup.task_info(es) or {}).get("id") or 0
            r = demo.post("/api/omni/session/task", {"instruction": instr}, timeout=20)
            if not r.get("ok", True):
                self.log("   发送任务失败: %s" % json.dumps(r, ensure_ascii=False)[:300])
                last_err = "send_task failed: %s" % r
                continue
            tid, es = self._wait_new_task(prev_tid)
            if not tid:
                self.log("   任务未启动（task id 未变化）")
                last_err = "task did not start"
                continue
            sup.cur_tid = int(tid)
            sup.last_step = 0
            self.log("   [任务] tid=%s 已启动 · 初始简报 %d 字 · 目标地标=%s" % (tid, nchar, sup.targets))
            t_att = time.time()
            attempt_recs = []
            stopped_reason = ""
            pending_abort = None
            while True:
                es, step_recs, ctx_rec = sup.serve()
                for rec in step_recs:
                    act = rec.get("action") or {}
                    a_name = str(act.get("action") or "")
                    if a_name == "hold":
                        line = "hold %s %s" % (act.get("key"), act.get("ms"))
                    elif a_name == "key":
                        line = "key %s" % act.get("key")
                    elif a_name == "note":
                        line = "note %s" % act.get("text")
                    elif a_name == "done":
                        line = "done %s" % act.get("summary")
                    else:
                        line = a_name
                    rec["line"] = line
                    rec["wall_s"] = round(time.time() - t_att, 1)
                    attempt_recs.append(rec)
                    phase_steps += 1
                    self.all_records.append(dict(rec, phase=key, attempt=attempt))
                    tel_s = ""
                    if rec.get("tel"):
                        t = rec["tel"]
                        tel_s = "(%.2f, %.2f) yaw=%+.0f° %s%s" % (
                            t.get("x", 0), t.get("z", 0), t.get("yawDeg", 0),
                            "1F" if t.get("level") == "street" else "4F",
                            (" 持=[%s]" % ",".join(t["held"])) if t.get("held") else "")
                    self.log("   %2d  %-22s %-8s %s%s" % (
                        rec["step"], line, "OK" if rec["executed"] else "未执行",
                        tel_s, (" 地标→「%s」" % rec["landmark"]["name"]) if rec.get("landmark") else ""))
                if ctx_rec and ctx_rec.get("ok"):
                    self.log("      · 简报 seq=%s %d 字 @ %s (%.2f, %.2f) yaw=%+.0f°" % (
                        ctx_rec["seq"], ctx_rec["chars"], ctx_rec["pose"]["floor"],
                        ctx_rec["pose"]["x"], ctx_rec["pose"]["z"], ctx_rec["pose"]["yawDeg"]))
                elif ctx_rec:
                    self.log("      · 简报 seq=%s 发送失败" % ctx_rec.get("seq"))

                rem = es.get("remote") or {}
                ti = rem.get("task") or {}
                active = bool(ti.get("active"))
                busy = bool(ti.get("busy"))
                steps_now = 0
                rsteps = rem.get("steps") or []
                if rsteps:
                    try:
                        steps_now = int(rsteps[-1].get("step") or 0)
                    except Exception:
                        steps_now = 0
                used = phase_steps + max(0, steps_now - len([r for r in attempt_recs]))
                # (records already processed are counted in phase_steps; pending ones are not yet in them)
                if not active and not busy:
                    break
                if (ti.get("id") or 0) != sup.cur_tid:
                    stopped_reason = "preempted"
                    break
                if phase_steps + 1 > spec["max_steps"]:
                    pending_abort = "max_steps"
                    break
                if time.time() - t_phase > spec["max_wall_s"]:
                    pending_abort = "timeout"
                    break
                link = es.get("link") or {}
                if link and link.get("connected") is False:
                    stopped_reason = "link_lost"
                    break
                time.sleep(0.025)

            att_wall = round(time.time() - t_att, 1)
            if pending_abort:
                try:
                    demo.post("/live/session/abort", {}, timeout=8, base=ENGINE)
                except Exception as e:
                    self.log("   abort 失败: %r" % (e,))
                # wait until the sidecar acknowledges the stop
                t0 = time.time()
                while time.time() - t0 < 4.0:
                    es = sup.engine_state()
                    ti = sup.task_info(es)
                    if not ti.get("active") and not ti.get("busy"):
                        break
                    time.sleep(0.05)
                stopped_reason = pending_abort
            rem = es.get("remote") or {}
            rsteps = rem.get("steps") or []
            last = rsteps[-1] if rsteps else {}
            last_act = last.get("action") or {}
            if str(last_act.get("action")) == "done" and (last.get("task_id") == sup.cur_tid or last.get("task_id") is None):
                outcome = "done"
                summary = str(last_act.get("summary") or "")
                last_err = ""
            elif stopped_reason in ("max_steps", "timeout"):
                outcome = stopped_reason
                last_err = ""
            else:
                outcome = "stopped"
                last_err = str(rem.get("last_error") or es.get("last_error") or stopped_reason or "")
                summary = ""
            att = {"attempt": attempt, "instruction_head": instr.split("\n")[0][:80], "tid": sup.cur_tid,
                   "wall_s": att_wall, "steps": len(attempt_recs), "outcome": outcome,
                   "summary": summary, "error": last_err[:300],
                   "final_tel": tel_brief(sup.last_tel) if sup.last_tel else None}
            phase["attempts"].append(att)
            phase["records"].extend(attempt_recs)
            self.log("   [%s] 第 %d 次尝试结束: %s · %d 步 · %.1fs%s%s" % (
                spec["name"], attempt, outcome, len(attempt_recs), att_wall,
                (" · 摘要：" + summary) if summary else "",
                (" · 错误：" + last_err[:120]) if last_err else ""))
            if outcome == "done":
                break
            if outcome in ("max_steps", "timeout"):
                break
            # error/stop → retry with continuation instruction (bounded by budget)
            if attempt >= int(spec.get("max_attempts") or 1):
                break
            time.sleep(0.4)

        phase["outcome"] = outcome
        phase["summary"] = summary
        phase["error"] = last_err[:300]
        phase["steps"] = phase_steps
        phase["wall_s"] = round(time.time() - t_phase, 1)
        phase["landmarks_after"] = [
            {"name": l["name"], "floor": l["floor"], "x": l["x"], "z": l["z"],
             "category": l.get("category")} for l in sup.hm.landmarks]
        phase["final_tel"] = tel_brief(sup.last_tel) if sup.last_tel else None
        self.log("\n[%s] 结束：%s · %d 步 · %.1fs · 地标 %d 个" % (
            spec["name"], outcome, phase_steps, phase["wall_s"], len(sup.hm.landmarks)))
        return phase


# ---------------------------------------------------------------------------
# Battery saver: stop the omni session and close ONLY the omni isolated/viewer
# Chrome processes (profile under mini_code_omni\build\omni\). Never touches
# any other Chrome the user may have open.
# ---------------------------------------------------------------------------
def stop_omni_session():
    for url in (BASE + "/api/omni/session/stop", ENGINE + "/live/session/stop"):
        try:
            req = urllib.request.Request(url, data=b"{}", headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=8) as r:
                r.read()
        except Exception:
            pass


def kill_omni_chrome():
    ps = ("Get-CimInstance Win32_Process | Where-Object { $_.Name -eq 'chrome.exe' } | "
          "ForEach-Object { \"{0}|{1}\" -f $_.ProcessId, ($_.CommandLine -replace '\\s+',' ') }")
    try:
        out = subprocess.run(["powershell", "-NoProfile", "-Command", ps],
                             capture_output=True, text=True, encoding="gbk", errors="replace", timeout=40)
    except Exception:
        return 0
    killed = 0
    for line in (out.stdout or "").splitlines():
        pid, _, cmd = line.partition("|")
        if pid.strip().isdigit() and "mini_code_omni\\build\\omni\\" in cmd.lower():
            subprocess.run(["taskkill", "/PID", pid.strip(), "/F", "/T"], capture_output=True, text=True)
            killed += 1
    return killed


_CLEANED = [False]


def cleanup_headless(tag=""):
    if _CLEANED[0]:
        return
    _CLEANED[0] = True
    stop_omni_session()
    time.sleep(0.6)
    k = kill_omni_chrome()
    print("[省电清理%s] 已停 omni 会话并关闭 omni Chrome %d 个进程" % (tag, k), flush=True)


# ---------------------------------------------------------------------------
def start_session(headless, out_log):
    try:
        demo.post("/api/omni/session/stop", {})
    except Exception:
        pass
    body = {"browser": True, "browser_url": SIM + "?view=fpv&t=%d" % int(time.time() * 1000),
            "browser_headless": bool(headless), "fps": 8, "max_side": 896,
            "grid": False, "jpeg_quality": 62,
            "history_frames": 0, "recent_steps": 4, "max_tokens": 32,
            "frame_tokens": 448, "post_settle_s": 0.0, "fresh_timeout_s": 3.5}
    if not headless:
        body["browser_rect"] = demo.SIM_RECT
    t0 = time.time()
    r = demo.post("/api/omni/session/start", body, timeout=90)
    if not r.get("ok"):
        out_log("启动会话失败: " + json.dumps(r, ensure_ascii=False)[:400])
        return False
    out_log("[会话] %s target=%s" % (r.get("session_id"), json.dumps(r.get("target"), ensure_ascii=False)))
    while time.time() - t0 < 60:
        st = demo.get("/api/omni/session/state")
        stream = st.get("stream") or {}
        if stream.get("ready"):
            w = stream.get("window") or {}
            out_log("[会话] 视频流就绪 %.1fs · %s" % (time.time() - t0, json.dumps(
                {"title": w.get("title"), "url": w.get("url")}, ensure_ascii=False)))
            return True
        time.sleep(0.25)
    out_log("视频流未就绪: " + json.dumps(demo.get("/api/omni/session/state"), ensure_ascii=False)[:400])
    return False


def main():
    args = sys.argv[1:]
    headless = "--headless" in args
    mode = "headless" if headless else "demo"
    explore_only = "--explore-only" in args
    skip_explore = "--skip-explore" in args
    load_mem = None
    if "--load-memory" in args:
        load_mem = args[args.index("--load-memory") + 1]
    out_path = None
    if "--out" in args:
        out_path = Path(args[args.index("--out") + 1])
    for key, field in (("--max-explore-steps", "max_steps"), ("--max-explore-s", "max_wall_s")):
        if key in args:
            PHASES["explore"][field] = int(float(args[args.index(key) + 1])) if field == "max_steps" else float(args[args.index(key) + 1])
    for key, field in (("--max-task-steps", "max_steps"), ("--max-task-s", "max_wall_s")):
        if key in args:
            PHASES["task"][field] = int(float(args[args.index(key) + 1])) if field == "max_steps" else float(args[args.index(key) + 1])
    if "--explore-attempts" in args:
        PHASES["explore"]["max_attempts"] = int(args[args.index("--explore-attempts") + 1])
    if "--task-attempts" in args:
        PHASES["task"]["max_attempts"] = int(args[args.index("--task-attempts") + 1])

    BUILD.mkdir(parents=True, exist_ok=True)
    log_path = BUILD / ("robot_run_%s.log" % mode)
    log_f = open(log_path, "w", encoding="utf-8")

    def log(msg):
        line = "[%s] %s" % (time.strftime("%H:%M:%S"), msg)
        print(line, flush=True)
        try:
            log_f.write(line + "\n")
            log_f.flush()
        except Exception:
            pass

    log("=" * 78)
    log("LENEO L-01 · 方向2 真·视觉自主（模型看 FPV 画面 + 空间记忆简报，自己输出动作）· %s" % (
        "无头回归" if headless else "可见窗口"))
    log("=" * 78)
    if not demo.ensure_services():
        log("服务未就绪，退出。")
        return 2
    if not headless and "--no-viewer" not in args:
        demo.open_viewer()
    if not start_session(headless, log):
        return 2
    if headless:
        atexit.register(cleanup_headless, "(atexit)")
    time.sleep(0.6)
    sim = Sim()
    if sim.pg is None:
        log("找不到 8787 仿真页")
        return 2
    if not sim.ready(60):
        log("仿真页未就绪 (window.__SIM__)")
        return 2

    # fresh world, fresh memory
    try:
        sim.pg.evaluate("() => window.__SIM__.resetWorld && window.__SIM__.resetWorld()")
    except Exception as e:
        log("resetWorld 失败: %r" % (e,))
    time.sleep(0.8)

    if load_mem:
        hm = HomeMap.load(load_mem)
        log("[记忆] 载入 %s（地标 %d 个，扫描 %s 次）" % (
            load_mem, len(hm.landmarks), hm.meta.get("scans_integrated")))
    else:
        hm = HomeMap(None)
    mem_path = str(BUILD / ("robot_memory_%s.json" % mode))
    hm.path = mem_path
    sup = Supervisor(sim, hm, log)
    runner = Runner(sup, log)
    sup.refresh(step=0)
    t0 = time.time()
    phases_run = []
    todo = []
    if not skip_explore:
        todo.append("explore")
    if not explore_only:
        todo.append("task")
    for key in todo:
        ph = runner.run_phase(key, PHASES[key])
        phases_run.append(ph)
        try:
            hm.save(mem_path)
        except Exception as e:
            log("保存记忆失败: %r" % (e,))
        log("[记忆] 已保存 %s（%.1f KB）" % (mem_path, os.path.getsize(mem_path) / 1024.0))
        if key == "explore" and ph["outcome"] != "done":
            log("[提示] 探索阶段未以 done 结束（%s）——仍按已有空间记忆继续下一阶段。" % ph["outcome"])
        if key == "explore" and explore_only:
            break

    # final state + evidence
    sup.refresh(step=None)
    final_tel = sup.last_tel or {}
    try:
        st7501 = demo.session_state()
    except Exception as e:
        st7501 = {"err": repr(e)}
    hm.save(mem_path)
    map_ascii = {}
    for fname, g in hm.floors.items():
        if g.stats()["free_cells"]:
            map_ascii[fname] = g.ascii_map(cell=0.4, robot=(
                float(sup.last_pose["x"]), float(sup.last_pose["z"]), float(sup.last_pose["yawDeg"]))
                if sup.last_pose and sup.last_pose["floor"] == fname else None)
    if not out_path:
        out_path = EVID / ("evidence_v6_robot_%s.json" % mode)
    EVID.mkdir(parents=True, exist_ok=True)
    ev = {
        "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "mode": mode,
        "pipeline": "omni_robot_7501.py (supervisor: CDP telemetry + __SIM__.scan → HomeMap) ↔ 7501 → 9022 engine → isolated Chrome CDP:9333 → gpu8 sidecar:9012 (robot autonomy mode, context pull) → vLLM:9010 (Qwen3.8-27B-FP8)",
        "autonomy": "non-verbatim: instruction = task description only; model sees FPV frame + spatial-memory brief and emits hold/key/note/wait/done itself",
        "session_id": (demo.get("/api/omni/session/state").get("session_id") if True else ""),
        "elapsed_s": round(time.time() - t0, 1),
        "phases": phases_run,
        "final": {"done": bool(final_tel.get("done")), "binned": bool((final_tel.get("item") or {}).get("binned")),
                  "held": final_tel.get("held") or [], "level": final_tel.get("level"),
                  "x": round(float(final_tel.get("x") or 0), 3), "z": round(float(final_tel.get("z") or 0), 3),
                  "toast": final_tel.get("toast") or ""},
        "memory": {"file": mem_path, "summary": hm.summary(),
                   "ascii_maps": map_ascii},
        "supervisor": {"fpv_view_switches": sup.fpv_switches,
                       "notes": sup.notes,
                       "brief_chars_last": len(sup.last_brief or ""),
                       "context_requests_served": sup.served_seq},
        "stats": (st7501 or {}).get("stats") or {},
        "records": runner.all_records,
    }
    out_path.write_text(json.dumps(ev, ensure_ascii=False, indent=1), encoding="utf-8")
    log("证据: %s" % out_path)
    # final frame + map text
    try:
        with urllib.request.urlopen(BASE + "/api/omni/session/frame", timeout=15) as r:
            jpg = r.read()
        shot = out_path.with_suffix(".jpg")
        shot.write_bytes(jpg)
        log("截图: %s" % shot)
    except Exception as e:
        log("截图失败: %r" % (e,))
    try:
        txt = out_path.with_suffix(".map.txt")
        parts = ["=== %s 空间记忆（%s） ===" % (time.strftime("%Y-%m-%d %H:%M:%S"), mode),
                 json.dumps(hm.summary(), ensure_ascii=False, indent=1)]
        for fname, asc in (map_ascii or {}).items():
            parts.append("\n=== %s 粗略平面图（0.4m/格，北↑ 西← →东；. 可走 # 障碍 ? 未知 @ 小车）===" % fname)
            parts.append(asc)
        parts.append("\n=== 最后一次注入模型的简报（%d 字）===" % len(sup.last_brief or ""))
        parts.append(sup.last_brief or "")
        txt.write_text("\n".join(parts), encoding="utf-8")
        log("地图/简报: %s" % txt)
    except Exception as e:
        log("写地图文本失败: %r" % (e,))
    # evidence copy of the memory JSON (never overwrite the evidence file itself)
    try:
        import shutil
        mem_copy = out_path.with_name(
            out_path.stem.replace("evidence_v6_robot_", "spatial_memory_") + ".json")
        if mem_copy.resolve() != out_path.resolve():
            shutil.copyfile(mem_path, mem_copy)
    except Exception as e:
        log("复制记忆文件失败: %r" % (e,))

    ok = bool(final_tel.get("done"))
    log("-" * 78)
    for ph in phases_run:
        log("阶段 %-22s → %-10s %2d 步 %6.1fs %s" % (
            ph["name"], ph["outcome"], ph["steps"], ph["wall_s"],
            ph.get("summary") or ph.get("error") or ""))
    log("终态: done=%s binned=%s held=%s level=%s (%.2f, %.2f) toast=%s" % (
        final_tel.get("done"), (final_tel.get("item") or {}).get("binned"), final_tel.get("held"),
        final_tel.get("level"), float(final_tel.get("x") or 0), float(final_tel.get("z") or 0),
        (final_tel.get("toast") or "")[:50]))
    log("空间记忆: %s" % json.dumps(hm.summary(), ensure_ascii=False)[:600])
    if headless:
        try:
            sim.close()
        except Exception:
            pass
        cleanup_headless("结束")
    else:
        sim.disconnect()
        log("[保留] 可见窗口留在最终画面（左：仿真 8787 · 右：7501 Omni 会话页）")
    log_f.close()
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
