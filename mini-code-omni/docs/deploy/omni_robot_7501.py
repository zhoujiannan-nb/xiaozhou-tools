# -*- coding: utf-8 -*-
"""v6 · 方向2「真·视觉自主」演示/回归驱动（omni_robot_7501.py）。

不再逐字照抄：指令只给任务说明；模型看第一视角画面 + 本地监督器提供的
空间记忆简报，自己决定每一步动作（hold 按键 毫秒 / key 按键 / note 名称 / wait / done 结果）。

链路：本脚本（监督器）→ 7501 /api/omni/session/task → 9022 engine → 隔离 Chrome CDP → 8787 仿真页
      sidecar（gpu8 :9012）在每次机器人模式决策前发 context_request(seq)（WebSocket），
      engine 把它暴露为 GET /live/session/state 的 context_req；监督器通过 RobotBackend
      （robot_backend.py：仿真=CDP + __SIM__；真机=HTTP 机器人桥）读遥测 + 2D 激光更新 HomeMap
      （spatial_memory.py：0.1m 占据栅格 + 语义地标 + 路点/拓扑图），
      再把最新简报 POST /live/session/context {text, seq} 回给 sidecar 注入下一次 prompt。
      模型输出 note 名称 → 监督器按当时遥测位姿记录语义地标（仿真用真值校验；真机 --no-gt-verify 关闭）。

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
  # 真实机器人（R5 迁移）：后端换 http，关闭仿真真值校验
  python -X utf8 omni_robot_7501.py --backend http --robot-url http://<robot-host>:8790 --no-gt-verify
  # 离线（无仿真/无真机）：mock 遥测文件
  python -X utf8 omni_robot_7501.py --backend mock --mock-telemetry telemetry.json --no-gt-verify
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
    "（如「右转50°≈hold D 530 → 前进0.7m≈hold W 1560」）：建议里写「请一次输出前 2 行」时就一次输出 2 行（每行一个动作、照抄毫秒），系统按顺序执行；否则只输出 1 行。\n"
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
    "1) 简报出现【夹取位】/【夹取技能】/【投放位】/【投放技能】/【换层】时，照它走："
    "【夹取位】/【投放位】/【换层】给的是路线（提示写「请一次输出前 2 行」时一次输出 2 行，照抄毫秒）；"
    "【夹取技能】/【投放技能】按提示一次输出连续 1~3 步（每行一个动作，照抄提示里的按键和毫秒，不要自己改）。\n"
    "2) 夹取：走到夹取位后按【夹取技能】逐步输出；简报「手持」显示袋名才算夹住，夹住后按【投放位】/【换层】继续。\n"
    "3) 带袋去电梯口，对准门中线开进轿厢，等简报变成 1F 街道层。\n"
    "4) 到【投放位】后按【投放技能】逐步输出，等 1 秒。\n"
    "5) 画面出现「任务完成」后输出 done 已丢入绿色厨余桶。没夹住就按提示后退重试。"
)
TASK_CONTINUE = (
    "【机器人模式】继续阶段2 TASK 02：垃圾袋还没丢进 1F 绿色厨余桶。"
    "看简报「手持」和当前楼层，从卡住那步接着做：没夹住就按【夹取位】/【夹取技能】重夹；夹住了就去电梯口下楼；"
    "到 1F 就按【投放位】/【投放技能】开并松爪。看到「任务完成」后输出 done 已丢入绿色厨余桶。"
)

# R10: task decomposition agent instructions (--agent): the brief is built per
# subtask from tool calls; the model only sees the current subtask's context.
AGENT_TASK_INSTRUCTION = (
    "【机器人模式】任务：%s\n"
    "简报会按【子任务】一步步给出当前只该做的一件事（去某处/找物体/夹取/乘电梯/投放）。\n"
    "每步只看简报的【子任务】和路线/技能提示，输出 1~3 行动作（默认 1 行；确定的连续动作可一次给出多行），照抄毫秒，不要自己改。\n"
    "子任务完成后简报会自动切到下一个子任务；全部完成后输出 done 任务完成。"
)
AGENT_TASK_CONTINUE = (
    "【机器人模式】继续当前任务：按简报【子任务】的提示做，输出 1~3 行动作（默认 1 行）；"
    "全部子任务完成后输出 done 任务完成。"
)
# v6.1 (--model-arm): the arm is operated by the model itself.  The route lines
# are still copied; the arm briefs (目标/误差/关节角/操作手册/上一步后) are NOT a
# script — the model picks the joint, direction and hold time itself.
AGENT_TASK_INSTRUCTION_ARM = (
    "【机器人模式】任务：%s\n"
    "简报会按【子任务】一步步给出当前只该做的一件事（去某处/找物体/夹取/乘电梯/投放）。\n"
    "路线类提示（【夹取位】/【投放位】/【换层】/子任务里的「路线…」）写「照抄毫秒」时按它走；\n"
    "机械臂完全由你自己操作（【夹取技能·机械臂由你操作】/【收臂·机械臂由你操作】/【投放技能·机械臂由你操作】）："
    "看简报的目标点、误差、关节角、尖端位置和「上一步后」的实测变化，按操作手册自己决定选哪个关节(key N)、"
    "转多久(hold J/K ms)、升降多久(hold Q/E ms)、何时闭合/张开夹爪(key 6 + hold K/J)；不要照抄任何固定序列，边做边按反馈修正。\n"
    "子任务完成后简报会自动切到下一个子任务；全部完成后输出 done 任务完成。"
)
AGENT_TASK_CONTINUE_ARM = (
    "【机器人模式】继续当前任务：按简报【子任务】的提示做，输出 1 个动作（默认 1 行）；"
    "机械臂由你自己按键操作（key N 选关节 / hold J/K ms 转关节 / hold Q/E ms 升降 / key 6 选夹爪 / hold J 张开）；"
    "全部子任务完成后输出 done 任务完成。"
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
# Forced visual QA (v6.1): the model never emitted `note` on its own in 3 runs
# (233 executed actions, 0 notes) because it always copied the A* driving
# suggestion.  When the robot reaches a new area the supervisor now stops the
# driving suggestion for ONE step and asks a forced-choice visual question
# ("本步只输出一行 note <名称>"); the answer is verified against the robot's
# actual location before it becomes a landmark.  The model still does the
# seeing/naming; the supervisor only decides *when* to ask and rejects a note
# that contradicts the live pose.
# ---------------------------------------------------------------------------
QA_VOCAB = ["厨房", "厨余垃圾袋", "电梯口", "餐桌", "客厅", "绿色厨余桶", "走廊", "其他"]
QA_LETTERS = {"A": "厨房", "B": "厨余垃圾袋", "C": "电梯口", "D": "餐桌",
              "E": "客厅", "F": "绿色厨余桶", "G": "走廊", "H": "其他"}
# R9.14: room labels that only exist on the apartment floor (L0).  run25: the
# model noted 厨房 twice on the street floor (L1) and the task agent's
# go_to(厨房) was marked done there.  A note for these on L1 is rejected with
# the reason so the model goes back to L0 instead of poisoning the memory.
ROOM_FLOOR = {"厨房": "L0", "客厅": "L0", "餐桌": "L0"}
# R9.17: room labels (category `room`) must match the room the robot is in.
# run26 task step 1: the model noted 厨房 while standing in the 电梯厅 (the
# room was already labelled 电梯厅 by the 电梯口 landmark); honest mode has no
# ground-truth oracle, accepted the note, and go_to(厨房) completed on the
# spot.  The gate below rejects a room-label note when the current room has a
# trustworthy different label (its supporting landmark is within 3 m).
ROOM_LABELS = ("厨房", "客厅")
QA_QUESTION = (
    "【视觉标注·本步唯一任务】只看最后一张[当前画面]，判断画面里最主要的地点/物体，"
    "从下面选项里选一个，本步只输出一行：note <名称>（名称用选项里的词，如 note 厨房），"
    "不要输出 hold/key/wait/done，不要解释：\n"
    "A 厨房（橱柜/操作台/冰箱）\n"
    "B 厨余垃圾袋（地上的绿色袋子）\n"
    "C 电梯口（电梯门/电梯厅）\n"
    "D 餐桌（桌子/椅子）\n"
    "E 客厅（沙发/电视/窗）\n"
    "F 绿色厨余桶（1F 街道的绿色桶）\n"
    "G 走廊（过道/门洞）\n"
    "H 其他\n"
    "优先选画面里最具体的物体：看到地上的绿色袋子就选 B 厨余垃圾袋（不要选 A 厨房）；"
    "看到 1F 街道上的绿色大桶就选 F 绿色厨余桶（不要选 B）；只有橱柜/操作台/冰箱才选 A 厨房。\n"
    "note 不移动小车，下一步再继续按建议走。"
)

# ---------------------------------------------------------------------------
# Calibrated manipulation skills (robot profile, NOT supervisor logic).
#
# The supervisor never executes these: it only tells the model which calibrated
# step comes next (the same way a route hint tells it which way to drive), and
# the model still emits every action itself.  The numbers are specific to the
# LENEO L-01 arm in the sim (validated by the v5 route); a real robot supplies
# its own profile via --skills <json> (same schema) or a different skill set.
#   pick: pose = object + offset (m), heading yaw (deg); actions = calibrated
#         arm sequence that closes the gripper on the object from that pose.
#   drop: pose = bin + offset, heading yaw; actions = release sequence.
# ---------------------------------------------------------------------------
SKILLS_DEFAULT = {
    "pick": {
        "object": "Food waste bag",
        "offset": [-0.151, -0.387],
        "yaw": 0.0,
        "actions": [
            ["hold", "E", 1000], ["hold", "K", 20], ["key", "2"], ["hold", "J", 2020],
            ["key", "3"], ["hold", "K", 1260], ["key", "4"], ["hold", "J", 160],
            ["key", "6"], ["hold", "K", 580], ["hold", "Q", 780], ["key", "2"],
            ["hold", "K", 2020], ["key", "3"], ["hold", "J", 1280], ["key", "4"],
            ["hold", "K", 160],
        ],
    },
    "drop": {
        "object": "foodBin",
        "offset": [0.299, 1.044],
        "yaw": 180.0,
        "actions": [["key", "6"], ["hold", "J", 540], ["wait", 1.2]],
    },
}

# Elevator door / car entry on each floor (sim map; a real deployment overrides
# this with the elevator landmark recorded by the model or --map-config).
ELEVATOR_DOOR = {"apt": (3.495, 5.15), "street": (3.495, 6.95)}
ELEVATOR_ENTER_YAW = {"apt": 0.0, "street": 180.0}

# ---------------------------------------------------------------------------
# R9 honest mode: the simulator is only an actuator + sensor source.
#
# The robot starts at its own odom frame origin (0, 0, 0): x/z in metres,
# yaw 0 = the robot's initial heading.  It only knows opaque floor ids L0/L1
# (mapped by the backend from the simulator's level sensor) and builds its
# map from wheel odometry + gyro + 2D lidar.  The map bounds below are in the
# robot's odom frame (the sim's apartment/street world rotated by the start
# heading and shifted by the start position).
# ---------------------------------------------------------------------------
HONEST_FLOORS = {
    "L0": {"label": "L0 层", "x0": -7.0, "z0": -8.0, "res": 0.10, "w": 170, "h": 110},
    # R9.2: the L1 frame is anchored at the elevator arrival (origin = car
    # centre, yaw 0 = facing the street door); the street extends toward +z.
    "L1": {"label": "L1 层", "x0": -10.0, "z0": -4.0, "res": 0.10, "w": 200, "h": 180},
}
HONEST_ALIASES = {"l0": "L0", "l1": "L1", "0": "L0", "1": "L1"}

# Calibrated arm skills expressed in the robot's odom frame (same physical
# poses as SKILLS_DEFAULT, rotated by the start heading: the sim robot starts
# facing -Z, i.e. odom yaw 0 = world yaw 180 deg).
SKILLS_HONEST = {
    "pick": {
        "object": "Food waste bag",
        # R9.11: the landmark name the task agent records for this object; the
        # go_to subtask routes to the skill's approach pose (landmark + offset)
        # instead of the object centre (which is inside the object collider).
        "landmark": "厨余垃圾袋",
        "floor": "L0",
        "offset": [0.151, 0.387],
        "yaw": 180.0,
        "actions": SKILLS_DEFAULT["pick"]["actions"],
    },
    "drop": {
        "object": "foodBin",
        "landmark": "绿色厨余桶",
        "floor": "L1",
        # R9.2: the L1 frame is anchored at the elevator arrival (origin = car
        # centre, yaw 0 = facing the street door).  The bin is at (-6.96, 2.42)
        # in that frame; the calibrated drop pose is 0.30 m right / 1.04 m
        # behind the bin, facing it (yaw 180°).
        "offset": [0.299, 1.044],
        "yaw": 180.0,
        "actions": SKILLS_DEFAULT["drop"]["actions"],
    },
}

# ---------------------------------------------------------------------------
# Hardware abstraction: the supervisor only talks to a RobotBackend
# (robot_backend.py).  SimBackend = CDP + window.__SIM__; HttpRobotBackend =
# real robot / ROS2 bridge over HTTP; MockRobotBackend = offline JSON file.
# ---------------------------------------------------------------------------
from robot_backend import (  # noqa: E402
    RobotBackend, SimBackend, HttpRobotBackend, MockRobotBackend, make_backend,
)
from spatial_memory import (  # noqa: E402
    HomeMap, norm_floor, configure_floors, legs_hint, wrap_deg, MS_PER_DEG, MS_PER_M,
    FREE, OCC, UNKNOWN,
)
from task_agent import TaskAgent  # noqa: E402  (R10: task decomposition agent)

Sim = SimBackend  # backwards-compatible alias


# ---------------------------------------------------------------------------
def pose_of(tel):
    return {"floor": norm_floor(tel.get("level") or tel.get("floor")),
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

    def __init__(self, robot, hm, log, gt_verify=None):
        self.robot = robot
        self.sim = robot            # legacy alias
        self.hm = hm
        self.log = log
        # Sim-only QA oracle (__SIM__ ground truth).  Auto: on for the sim
        # backend, OFF for a real robot (HttpRobotBackend/MockRobotBackend).
        # `--no-gt-verify` forces it off; `--gt-verify` forces it on.
        self.gt_verify = bool(getattr(robot, "supports_ground_truth", False)
                              if gt_verify is None else gt_verify)
        self.targets = []
        self.last_tel = None
        self.last_pose = None
        self.served_seq = 0
        self.ctx_stale = 0          # R12: context pulls served before the step record was processed
        self.cur_tid = 0
        self.last_step = 0
        self.last_brief = ""
        self.notes = []
        self.fpv_switches = 0
        self.explore_hint = False
        self.fh_state = None        # frontier progress / culling bookkeeping
        self.stuck_n = 0            # consecutive drive attempts with the robot not moving
        self.blocked_n = 0          # R9.8: consecutive W actions that did not move the robot
        self._stuck_prev = None     # (x, z, yawDeg) at the previous brief
        self._stuck_step = None     # step already accounted for (one count per step)
        self._last_drive = None     # was the most recent executed action a drive action (W/S/A/D)?
        self._last_key = ""         # R9.8: key of the most recent executed drive action
        self._escape_state = None   # R9.13: escalating stuck-escape bookkeeping {x,z,t,n,step}
        self._drop_wait_n = 0       # R9.17: consecutive briefs waiting for the released bag to land
        # forced visual QA bookkeeping
        self.qa_enabled = True
        self.qa_every = 5           # ask at most once per N steps
        self.qa_min_move = 0.8      # ... and only after moving this far
        self.qa = {"pending": False, "last_step": -99, "last_xy": None, "arrived": False,
                   "asked": 0, "accepted": 0, "rejected": 0, "miss": 0, "log": []}
        # v6.3: last rejected `note` (pose mismatch / unmapped).  The next brief
        # tells the model not to repeat it and drops the 【地标提醒】 nudge for
        # one step (run10: the stronger model kept answering `note 厨房` on every
        # step → the sidecar repeat guard stopped the explore phase).
        self._note_reject = None
        # R12: last proactively pushed brief (no seq).  The sidecar's
        # context_request(seq) often arrives in a LATER serve() iteration than
        # the step record; without this cache handle_context() would call
        # refresh()+brief() a second time, losing one-shot state (_note_reject,
        # frontier progress, agent.update) and blowing the 1.5 s pull timeout.
        self._last_push = None
        # calibrated manipulation skills (robot profile; see SKILLS_DEFAULT)
        self.skills = dict(SKILLS_DEFAULT)
        self.skill = {"name": None, "idx": 0, "target": None}
        self.skill_log = []
        # R9.3: close-range visual servo / object search bookkeeping
        self._servo_n = 0
        self._search_n = 0
        # R9 honest mode: no simulator ground truth; the robot only knows its
        # own odom frame and opaque floor ids (L0/L1).
        self.honest = bool(getattr(robot, "honest", False))
        self.start_floor = None
        self._prev_floor = None
        # R9 honest mode: after a `note` the next brief must push a driving
        # action (no ground-truth rejection exists to break a note loop).
        self._last_action_kind = None
        self._last_note_step = -99
        self._last_note_name = None
        # R9: honest-mode elevator candidate verification.  A model-vision
        # `电梯口` note is only a guess; when the robot is told to drive into
        # the car and the floor does not change (and it leaves the spot or is
        # wedged), the guess is marked bad after 2 failed attempts so the task
        # phase stops circling a phantom lift door.
        self._elev_try = None
        self._last_note_xy = None
        # R10: task decomposition agent (optional, --agent).  When set, the
        # task phase brief is built per subtask from tool calls instead of the
        # monolithic spatial-memory brief.
        self.agent = None
        # v6.1 (--model-arm): the model operates the arm itself (see _arm_lines)
        self.model_arm = False
        self._arm_prev = None
        self._arm_last_action = ""
        self.arm_log = []
        self.last_arm_brief = ""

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
        tel = self.robot.read()
        if not tel or tel.get("err"):
            return None, None
        if keep_fpv and getattr(self.robot, "supports_view_switch", False) and tel.get("view") != "fpv":
            if self.robot.keep_fpv():
                self.fpv_switches += 1
                self.log("   [监督器] 仿真自动切到 %s 视角 → 监督器切回第一视角 fpv（等效点「02 第一视角」按钮）" % tel.get("view"))
                time.sleep(0.05)
                tel = self.robot.read() or tel
        pose = pose_of(tel)
        if self.start_floor is None:
            self.start_floor = pose["floor"]
        if self._prev_floor is not None and pose["floor"] != self._prev_floor:
            self._on_floor_change(self._prev_floor, self.last_pose, pose)
        self._prev_floor = pose["floor"]
        self.hm.observe(pose, tel.get("scan"), step=step)
        if step is not None and int(step) % 10 == 0:
            try:
                self.hm.update_rooms()
            except Exception:
                pass
        self.last_tel, self.last_pose = tel, pose
        return tel, pose

    def _on_floor_change(self, old_floor, old_pose, new_pose):
        """Honest mode: riding the elevator is how the robot discovers it.

        The floor sensor changes while the robot is inside the car, so the
        pose at the transition is the car entry on the old floor and the car
        exit on the new floor.  Record an `电梯口` landmark on both floors
        (source=elevator_ride) so the task phase can route back to the lift
        without any simulator ground truth.
        """
        if not self.honest:
            return
        self._elev_try = None
        self._last_note_xy = None
        try:
            if old_pose:
                # R9.9: the stored yaw of an elevator_ride landmark is the
                # heading that leads OUT of the car (the R9.9 "lift is idle at
                # the car centre → leave the car, then re-enter" hint turns to
                # it before driving out).  On the OLD floor the robot was
                # driving INTO the car when the floor changed, so the exit
                # heading is the opposite of old_pose yaw; on the NEW floor the
                # arrival heading already points out of the car.
                old_out = wrap_deg(float(old_pose.get("yawDeg") or 0.0) + 180.0)
                self.hm.note_landmark("电梯口", old_floor, old_pose["x"], old_pose["z"],
                                      yaw_deg=old_out,
                                      desc="乘梯处（自动记录）", source="elevator_ride",
                                      step=self.last_step)
            self.hm.note_landmark("电梯口", new_pose["floor"], new_pose["x"], new_pose["z"],
                                  yaw_deg=new_pose.get("yawDeg"),
                                  desc="乘梯处（自动记录）", source="elevator_ride",
                                  step=self.last_step)
            self.log("   [电梯] 楼层变化 %s → %s：已在两层记录「电梯口」地标 (%.2f, %.2f)" % (
                old_floor, new_pose["floor"], float(new_pose["x"]), float(new_pose["z"])))
        except Exception as e:
            self.log("   [电梯] 记录电梯口地标失败: %r" % (e,))

    def _frontier_progress_check(self, pose):
        """Arrival / progress / culling bookkeeping for the exploration hint.

        * Arrival: the robot reached the frontier hinted on the previous brief
          (<= 0.85 m) → `mark_frontier_done` (persisted in the memory JSON), so
          the next brief suggests the next unexplored area.  The radius MUST be
          larger than the candidate exclusion radius in `frontier_route`
          (0.8 m for coverage cells, 0.6 m for frontier cells): with the old
          0.5 m threshold the hinted cell was dropped from the candidate list
          as soon as the robot got within 0.8 m, so arrival could never fire,
          a new target was picked behind the robot and it oscillated in place
          (run6 honest: 60 steps, 10 m travelled, 34 m² explored).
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
            if math.hypot(float(pose["x"]) - tx, float(pose["z"]) - tz) <= 0.85:
                self.hm.mark_frontier_done(tx, tz)
                self.log("   [监督器] 到达探索建议目标 (%.2f, %.2f) → 记为已探明，换下一处" % (tx, tz))
                self.fh_state = None
                self.hm.last_frontier_hint = None
                self.qa["arrived"] = True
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
            return self.stuck_n >= 2 or int(getattr(self, "blocked_n", 0) or 0) >= 2
        self._stuck_step = step
        prev = self._stuck_prev
        self._stuck_prev = cur
        drive = self._last_drive
        self._last_drive = None
        key = str(getattr(self, "_last_key", "") or "").upper()
        if prev is None or not drive:
            return self.stuck_n >= 2 or int(getattr(self, "blocked_n", 0) or 0) >= 2
        d = math.hypot(cur[0] - prev[0], cur[1] - prev[1])
        dyaw = abs(((cur[2] - prev[2] + 180.0) % 360.0) - 180.0)
        if d < 0.06 and dyaw < 12.0:
            self.stuck_n += 1
        else:
            self.stuck_n = 0
        # R9.8: a forward (W) action that does not move the robot means the
        # cell ahead is physically blocked although the map says FREE (run19:
        # the robot stood in the east room facing a 0.6 m gap that the A*
        # accepted at clearance 3; the model looped W (blocked) → turn 45° →
        # turn back → W (blocked), and the turn reset stuck_n every time so
        # the stuck escape never fired).  Count blocked W actions separately
        # from turns, mark the cell AHEAD as a temporary avoid zone so the
        # next route goes around, and prepend the back-off action.
        if "W" in key and d < 0.06:
            self.blocked_n = int(getattr(self, "blocked_n", 0) or 0) + 1
        elif d >= 0.06:
            self.blocked_n = 0
        if self.blocked_n == 2:
            self.log("   [监督器] 连续 2 次前进都被挡住 (%.2f, %.2f, yaw %.0f°) → 把前方 0.5m 标为临时绕行区并附加脱困后退" % cur)
        if self.blocked_n >= 2 and self.blocked_n % 2 == 0:
            try:
                yr = math.radians(cur[2])
                ax = cur[0] + 0.5 * math.sin(yr)
                az = cur[1] + 0.5 * math.cos(yr)
                n = self.hm.add_avoid(pose.get("floor"), ax, az, radius=0.45, ttl=60.0)
                self.log("   [监督器] 把前方被挡处 (%.2f, %.2f) 周围 0.45m 标为临时绕行区（%d 格，60s 内 A* 绕开）" % (ax, az, n))
            except Exception as e:
                self.log("   [监督器] add_avoid 失败: %r" % (e,))
        if self.stuck_n == 2:
            self.log("   [监督器] 连续 2 次简报期间机器人几乎没动 (%.2f, %.2f, yaw %.0f°) → 下次简报附加脱困后退动作" % cur)
        if self.stuck_n >= 2 and self.stuck_n % 2 == 0:
            try:
                n = self.hm.add_avoid(pose.get("floor"), cur[0], cur[1], radius=0.42, ttl=45.0)
                self.log("   [监督器] 把卡住处 (%.2f, %.2f) 周围 %.1fm 标为临时绕行区（%d 格，45s 内 A* 绕开）" % (cur[0], cur[1], 0.42, n))
            except Exception as e:
                self.log("   [监督器] add_avoid 失败: %r" % (e,))
        return self.stuck_n >= 2 or int(getattr(self, "blocked_n", 0) or 0) >= 2

    def _stuck_escape_text(self, pose, step=None):
        """R9.13: escalating escape instruction when the robot is wedged.

        Level 1: back off 450 ms.  If the robot is still within 0.6 m of the
        same spot when the next stuck escape is due (it drove back into the
        same corner), level 2 backs off further, turns 90 deg and drives away;
        level 3 turns around.  run24: the robot wedged on a box corner
        alternated `hold W 4000` (refused) and `hold S 450` for 120 steps
        because the escape never changed the approach.
        """
        x, z = float(pose.get("x") or 0.0), float(pose.get("z") or 0.0)
        now = time.time()
        st = self._escape_state
        if st is not None and step is not None and st.get("step") == step:
            n = int(st.get("n") or 1)
        elif st is not None and math.hypot(x - float(st.get("x") or 0.0), z - float(st.get("z") or 0.0)) <= 0.6 \
                and now - float(st.get("t") or 0.0) <= 40.0:
            n = int(st.get("n") or 1) + 1
        else:
            n = 1
        self._escape_state = {"x": x, "z": z, "t": now, "n": n, "step": step}
        cnt = max(2, int(self.stuck_n or 0), int(getattr(self, "blocked_n", 0) or 0))
        if n >= 3:
            self.log("   [监督器] 脱困升级 L3（同一处第 %d 次被挡）：hold S 900 → hold A 1900 → hold W 1200" % n)
            return ("【脱困】连续%d次简报期间小车几乎没动（贴住家具/物品被挡住），后退后又被挡回同一处。"
                    "本次只输出这 3 行（每行一个动作，照抄毫秒）：\nhold S 900\nhold A 1900\nhold W 1200\n"
                    "（后退约0.4m → 掉头180° → 前进约0.5m离开；不要执行下面的动作，执行完按新简报重新规划）" % cnt)
        if n == 2:
            self.log("   [监督器] 脱困升级 L2（同一处第 %d 次被挡）：hold S 700 → hold A 950 → hold W 900" % n)
            return ("【脱困】连续%d次简报期间小车几乎没动（贴住家具/物品被挡住），后退后又被挡回同一处。"
                    "本次只输出这 3 行（每行一个动作，照抄毫秒）：\nhold S 700\nhold A 950\nhold W 900\n"
                    "（后退约0.3m → 左转90° → 前进约0.4m离开角落；不要执行下面的动作，执行完按新简报重新规划）" % cnt)
        return ("【脱困】连续%d次简报期间小车几乎没动（贴住家具/物品被挡住）。本次只输出这一个动作："
                "hold S 450（后退约0.2m脱困），不要执行下面的动作；若执行后仍没动，下一步会要求后退+转向离开。" % cnt)

    # ---- forced visual QA (v6.1)
    def _qa_due(self, pose, step, want, stuck, tel):
        if not self.qa_enabled or stuck:
            return False
        if self.qa["pending"]:
            return True
        # R12: in honest exploration keep asking at every NEW frontier arrival
        # even after all target landmarks were recorded — run8 recorded a wrong
        # living-room `电梯口` early, `want` became empty and the real elevator
        # door was never looked at again.  The QA is the only moment the model
        # is forced to name what it sees.
        if not want and not (self.honest and self.explore_hint and self.qa["arrived"]):
            return False
        try:
            tilt = float((tel or {}).get("tilt"))
        except Exception:
            tilt = None
        if tilt is not None and tilt < -25.0:
            return False            # still looking at the floor: ask to tilt up first
        try:
            stp = int(step)
        except Exception:
            return False
        if self.qa["arrived"]:
            return True             # just reached a new spot: ask right away
        if stp - int(self.qa["last_step"]) < int(self.qa_every):
            return False
        x, z = float(pose["x"]), float(pose["z"])
        if self.qa["last_xy"] is None:
            return True
        lx, lz = self.qa["last_xy"]
        return math.hypot(x - lx, z - lz) >= float(self.qa_min_move)

    def _qa_brief(self, tel, pose, want):
        prop = {
            "holding": (",".join(tel.get("held") or []) or None),
            "gripper": ("闭合" if float(tel.get("grip") or 0) <= 0.92 else "张开"),
            "lift": float(tel.get("lift") or 0.0),
            "selected": tel.get("selName"),
            "radar_preview": radar_text(tel.get("scan")),
        }
        # No exploration/route suggestion here: the model must answer the
        # visual question instead of copying a driving action.
        body = self.hm.brief(pose, prop=prop, targets=[], explore_hint=False)
        return QA_QUESTION + "\n" + body

    @staticmethod
    def _normalize_note(text):
        """Map the model's note text to one of QA_VOCAB (or '' if unusable)."""
        t = str(text or "").strip()
        t = re.sub(r"^(note|标注|地标|mark)\s*[:：]?\s*", "", t, flags=re.I).strip()
        if not t:
            return ""
        # rambling / uncertain answers are rejected rather than guessed
        if any(ch in t for ch in "？?") or any(w in t for w in ("让我", "画面", "可能", "不确定", "选项")):
            return ""
        m = re.match(r"^([A-Ha-h])(?:[\s.、:：)）]|$)", t)
        if m:
            return QA_LETTERS.get(m.group(1).upper(), "")
        # longest vocabulary word contained in the answer wins
        hits = [w for w in QA_VOCAB if w in t]
        if hits:
            hits.sort(key=len, reverse=True)
            return hits[0]
        return ""

    def _verify_note(self, name, pose):
        """Check a model-emitted note against the robot's actual location.

        Sim deployment: verified against `__SIM__` ground truth (the model still
        has to see and name the place itself; a note that contradicts the live
        pose is rejected instead of poisoning the memory map).
        Real deployment (`--no-gt-verify` / HttpRobotBackend): no ground-truth
        oracle exists, so the note is accepted once it maps to the QA vocabulary
        (the model's own vision is the only source of semantics, exactly as on a
        real robot).  "其他" is still rejected.
        """
        if name == "其他":
            return False, "其他/无法验证"
        if not self.gt_verify or not getattr(self.robot, "supports_ground_truth", False):
            return True, "真实部署模式：未启用仿真真值校验（仅模型视觉 + 词表归一化）"
        x, z, fl = float(pose["x"]), float(pose["z"]), pose["floor"]
        gt = self.robot.ground_truth() or {}
        bag = next((p for p in (gt.get("pickables") or [])
                    if "Food waste bag" in str(p.get("n") or "")), None)
        fb = gt.get("foodBin")
        if name == "厨余垃圾袋":
            if fl != "apt" or not bag or bag.get("x") is None:
                return False, "不在 4F 或找不到垃圾袋"
            d = math.hypot(x - float(bag["x"]), z - float(bag["z"]))
            return d <= 2.2, "距垃圾袋 %.2fm" % d
        if name == "厨房":
            ok = fl == "apt" and 3.9 <= x <= 6.6 and -3.7 <= z <= -0.8
            return ok, "位置 (%.2f, %.2f)" % (x, z)
        if name == "电梯口":
            if fl == "street":
                d = math.hypot(x - 3.495, z - 6.95)
                return d <= 2.6, "距1F电梯口 %.2fm" % d
            d = math.hypot(x - 3.495, z - 4.2)
            return fl == "apt" and d <= 2.6, "距电梯门 %.2fm" % d
        if name == "餐桌":
            ok = fl == "apt" and 1.2 <= x <= 3.6 and -2.6 <= z <= 0.8
            return ok, "位置 (%.2f, %.2f)" % (x, z)
        if name == "客厅":
            ok = fl == "apt" and -1.5 <= x <= 3.2 and -3.2 <= z <= 1.5
            return ok, "位置 (%.2f, %.2f)" % (x, z)
        if name == "绿色厨余桶":
            if fl != "street" or not fb:
                return False, "不在 1F 街道层"
            d = math.hypot(x - float(fb["x"]), z - float(fb["z"]))
            return d <= 2.6, "距绿色厨余桶 %.2fm" % d
        if name == "走廊":
            ok = fl == "apt" and 2.8 <= x <= 4.3 and -0.5 <= z <= 4.3
            return ok, "位置 (%.2f, %.2f)" % (x, z)
        return False, "其他/无法验证"

    # ---- calibrated manipulation skills (task phase)
    def _object_pose(self, name):
        """Perceived object pose {'x','z','floor'} or None.

        Sim (legacy): __SIM__.pickables / foodBin (ground truth) — only when
        gt_verify is on.  Honest sim: FOV/range-gated detector in the odom
        frame; if the object is not currently visible, fall back to the
        robot's own remembered landmark (recorded from the model's vision).
        Real robot: the bridge's /objects (camera detector + depth).
        """
        if getattr(self.robot, "supports_ground_truth", False) and not self.gt_verify:
            return None
        try:
            obj = self.robot.object_pose(name)
        except Exception:
            obj = None
        if obj:
            return obj
        if self.honest:
            lm_name = {"Food waste bag": "厨余垃圾袋", "foodBin": "绿色厨余桶"}.get(name, name)
            lm = self.hm.find_landmark(lm_name)
            if lm is not None:
                return {"name": lm_name, "x": lm["x"], "z": lm["z"],
                        "floor": lm["floor"], "source": "memory"}
        return None

    @staticmethod
    def _skill_action_text(act):
        kind = str(act[0])
        if kind == "hold":
            return "hold %s %d" % (act[1], int(act[2]))
        if kind == "key":
            return "key %s" % act[1]
        if kind == "wait":
            return "wait"
        return " ".join(str(a) for a in act)

    def _skill_hint_lines(self, label, acts, idx, miss=0):
        """Hint lines for the calibrated skill sequence.

        Explicit 3-line list format: the model copies the lines verbatim
        (run13 measured: the "从第 x 步开始…后续：…" wording made the model skip
        the first step at 8/17 and then loop on the 后续 steps forever; the
        explicit list was copied correctly in every probe).  After 2 mismatches
        fall back to a single-line hint so a skipped step cannot loop.
        """
        if miss >= 2:
            return ["【%s·本步只输出这一行】%s（第 %d/%d 步，照抄；不要输出其他动作）" % (
                label, self._skill_action_text(acts[idx]), idx + 1, len(acts))]
        n_batch = min(3, len(acts) - idx)
        lines = ["【%s】请一次输出下面 %d 行（每行一个动作，照抄毫秒）：" % (label, n_batch)]
        for a in acts[idx: idx + n_batch]:
            lines.append(self._skill_action_text(a))
        nxt = acts[idx + n_batch: idx + n_batch + 3]
        if nxt:
            lines.append("（后续：" + " → ".join(self._skill_action_text(a) for a in nxt) + "）")
        return lines

    def _route_to_pose_text(self, pose, px, pz, pyaw, max_segments=5):
        """A* route to (px,pz) + a final turn to heading pyaw (deg)."""
        r = self.hm.route(pose, (px, pz))
        if not r.get("found") or not r.get("routable"):
            # target still in unexplored space (e.g. the 1F bin 6.7 m away right
            # after the lift arrives): head toward it through unknown cells; the
            # route is recomputed every step as the lidar fills the map in.
            r2 = self.hm.route(pose, (px, pz), allow_unknown=True)
            if r2.get("found") and r2.get("routable"):
                r = r2
        if not r.get("found") or not r.get("routable"):
            return None, r
        legs = r.get("legs") or []
        last_h = float(legs[-1]["heading"]) if legs else float(pose.get("yawDeg") or 0.0)
        parts = legs_hint(legs, pose, max_segments=max_segments)
        d = wrap_deg(float(pyaw) - last_h)
        if abs(d) >= 12.0:
            tms = int(round(abs(d) * MS_PER_DEG / 10.0) * 10)
            parts += " → %s%.0f°≈hold %s %d" % ("左转" if d > 0 else "右转", abs(d),
                                               "A" if d > 0 else "D", tms)
        if r.get("via_unknown"):
            parts += "（前方尚未探明，边走边扫）"
        return parts, r

    @staticmethod
    def _yaw_word(yaw):
        y = wrap_deg(float(yaw))
        if abs(y) < 45.0:
            return "北"
        if abs(wrap_deg(y - 180.0)) < 45.0:
            return "南"
        if abs(wrap_deg(y - 90.0)) < 45.0:
            return "东"
        return "西"

    def _door_shift_hint(self, pose, pyaw, grid):
        """R9.5: at the lift door but the straight approach is blocked in the map.

        run16: the model noted `电梯口` at the corridor entrance facing south
        (a good guess — the car is 2.9 m further along), the hint said
        `hold W 4000`, the robot drove 1.5 m and stopped 0.1 m EAST of the
        0.8 m wide lift corridor (its odom drifted ~0.4 m), the second
        `hold W 4000` was refused by the corridor wall and the candidate was
        marked bad — even though the car was 1.5 m away through the free
        corridor cell just to its left.

        Check the map along the entry heading; if the straight path is
        blocked, look for a free lateral offset (left/right 0.4–0.8 m) from
        which the forward path is clear and emit a 3-line batch:
        turn 90° / drive the offset / turn back.  Returns None when the
        straight path is clear (normal `hold W 4000`).
        """
        if grid is None:
            return None
        x, z = float(pose["x"]), float(pose["z"])
        fwd = (math.sin(math.radians(pyaw)), math.cos(math.radians(pyaw)))
        left = (math.cos(math.radians(pyaw)), -math.sin(math.radians(pyaw)))
        # the chassis is ~0.33 m in radius: a path is only drivable when the
        # cells within ±0.3 m of its centre line are free (run16: the robot at
        # x=-1.30 stood on a "free" cell 0.1 m from the corridor wall at x=-1.0
        # and every forward step was refused).
        swath = (-0.3, -0.15, 0.0, 0.15, 0.3)

        def clear(px, pz, dist=1.2):
            # 1.2 m is enough to tell "the corridor ahead is drivable" from
            # "the wall is right in front": the car is a dead end (~1.8 m to
            # its back wall), so a longer check would always report blocked.
            t = 0.3
            while t <= dist + 1e-6:
                for o in swath:
                    if grid.cell_at(px + fwd[0] * t + left[0] * o,
                                    pz + fwd[1] * t + left[1] * o) == OCC:
                        return False
                t += 0.2
            return True

        if clear(x, z):
            return None
        t90 = int(round(90.0 * MS_PER_DEG / 10.0) * 10)
        for side, sgn in (("A", 1.0), ("D", -1.0)):
            for off in (0.4, 0.6, 0.8):
                ok = True
                t = 0.1
                while t <= off + 1e-6:
                    for o in swath:
                        if grid.cell_at(x + left[0] * sgn * t + fwd[0] * o,
                                        z + left[1] * sgn * t + fwd[1] * o) == OCC:
                            ok = False
                            break
                    if not ok:
                        break
                    t += 0.1
                if not ok:
                    continue
                px = x + left[0] * sgn * off
                pz = z + left[1] * sgn * off
                if not clear(px, pz):
                    continue
                wms = int(round(off * MS_PER_M / 10.0) * 10)
                back = "D" if side == "A" else "A"
                return [
                    "【换层·对准轿厢】已到电梯口但正前方被挡住（地图显示前方是墙）：请一次输出下面 3 行（每行一个动作，照抄毫秒）：",
                    "hold %s %d" % (side, t90),
                    "hold W %d" % max(50, wms),
                    "hold %s %d" % (back, t90),
                ]
        return None

    def _floor_change_hint(self, pose, target_floor, what):
        floor = pose.get("floor")
        fl = self.hm.floors.get(target_floor)
        cur_fl = self.hm.floors.get(floor)
        unverified = False
        if self.honest:
            # R9: no ELEVATOR_DOOR ground truth — use the robot's own
            # `电梯口` landmark (recorded by the model's note or automatically
            # when it rode the lift).
            lm = self.hm.find_landmark("电梯口", floor=floor)
            if lm is None:
                msg = ("【换层】%s在%s，当前在%s：还没记下电梯口。先在当前层探索找到电梯"
                       "（看到电梯门就 note 电梯口；开进轿厢乘梯会自动记录），再坐电梯换层。" % (
                           what, fl.label if fl else target_floor,
                           cur_fl.label if cur_fl else floor))
                try:
                    fr = self.hm.frontier_route(pose)
                    if fr.get("found"):
                        msg += "探索路线：" + str(fr.get("text") or "")
                except Exception:
                    pass
                return [msg]
            door = (float(lm["x"]), float(lm["z"]))
            src = str(lm.get("source") or "")
            unverified = src != "elevator_ride"
            if src == "elevator_ride":
                # R12: the auto-recorded landmark is the car CENTRE (the pose at
                # the floor change), and its stored yaw is the arrival heading —
                # on the street floor that points OUT of the car, and the gyro
                # does not see the teleport so the yaw can be tens of degrees
                # off (run12: L1 landmark yaw 227° while the car is at +z).
                # The way into the car is always toward the car centre from
                # wherever the robot currently stands.
                pyaw = math.degrees(math.atan2(door[0] - float(pose["x"]),
                                               door[1] - float(pose["z"])))
            else:
                pyaw = float(lm.get("yaw") if lm.get("yaw") is not None
                             else (pose.get("yawDeg") or 0.0))
        else:
            door = ELEVATOR_DOOR.get(floor)
            if not door:
                return []
            pyaw = float(ELEVATOR_ENTER_YAW.get(floor, 0.0))
            src = ""
        tail = "开进轿厢后等简报楼层变化（约10秒）。"
        if unverified:
            # R9: a model-vision `电梯口` guess is only a candidate; if the
            # robot gets there and sees no lift door, keep exploring.
            tail += "这个电梯口是之前看画面记下的（还没乘梯验证）：如果到了那里没看到电梯门，说明记错了，" \
                    "继续探索找真正的电梯门，看到后 note 电梯口（会更新位置）。"
            try:
                fr = self.hm.frontier_route(pose)
                if fr.get("found"):
                    tail += "备选探索路线：" + str(fr.get("text") or "")
            except Exception:
                pass
        d_door = math.hypot(float(pose["x"]) - door[0], float(pose["z"]) - door[1])
        dyaw_door = abs(wrap_deg(float(pose.get("yawDeg") or 0.0) - pyaw))
        if src == "elevator_ride":
            # car-centre landmark: "at the lift" = within ~0.9 m of the centre
            # (the car is ~1.3 m × 1.5 m); no along/lateral corridor needed.
            near_door = d_door <= 0.9
        else:
            # "in front of the door along the entry heading" (the landmark is the
            # spot where the lift was seen; the car is further along pyaw)
            fwd = (math.sin(math.radians(pyaw)), math.cos(math.radians(pyaw)))
            vx, vz = float(pose["x"]) - door[0], float(pose["z"]) - door[1]
            along = vx * fwd[0] + vz * fwd[1]
            lateral = abs(vx * fwd[1] - vz * fwd[0])
            near_door = (d_door <= 0.7 or (0.0 <= along <= 4.5 and lateral <= 0.7))
        if near_door and d_door <= 0.25 and src == "elevator_ride":
            # R9.9: the landmark is the car centre (the pose at the floor
            # change; model notes no longer drag it).  Being at the centre is
            # NOT enough to ride: the lift only triggers when the robot ENTERS
            # the car zone after having left it (needExit), and the lift phase
            # tells us whether it is actually running.  run20: the robot stood
            # at the door landmark, the brief said "已在轿厢内 → wait" and it
            # waited 120 steps while the lift stayed idle.
            phase = str((self.last_tel or {}).get("phase") or "").lower()
            if phase in ("closing", "moving", "opening"):
                return ["【换层】电梯正在运行（%s）：本步只输出 wait"
                        "（等电梯门开/楼层变化，约10秒；简报楼层变了再继续）。%s" % (phase, tail)]
            if phase == "idle":
                out_yaw = float(lm.get("yaw") if lm.get("yaw") is not None
                                else (pose.get("yawDeg") or 0.0))
                d_out = wrap_deg(out_yaw - float(pose.get("yawDeg") or 0.0))
                if abs(d_out) > 25.0:
                    tms = int(round(abs(d_out) * MS_PER_DEG / 10.0) * 10)
                    return ["【换层】已在电梯轿厢内（距中心 %.2fm）但电梯没在运行：先转向轿厢门"
                            "（本步只输出 hold %s %d，%s转%.0f° 朝 yaw %.0f°），下一步 hold W 1500 开出轿厢再重新开进去。%s" % (
                                d_door, "A" if d_out > 0 else "D", tms,
                                "左" if d_out > 0 else "右", abs(d_out), out_yaw, tail)]
                return ["【换层】已在电梯轿厢内（距中心 %.2fm）但电梯没在运行（需要先离开轿厢再进入才会再次运行）："
                        "本步只输出 hold W 1500（开出轿厢约0.7m），下一步再开回来。%s" % (d_door, tail)]
            return ["【换层】已在电梯轿厢内（距中心 %.2fm）：本步只输出 wait"
                    "（等电梯门开/楼层变化，约10秒；简报楼层变了再继续）。%s" % (d_door, tail)]
        if near_door and dyaw_door <= 25.0:
            if unverified:
                # R9: remember that we are about to try this unverified lift
                # door; handle_steps() checks whether the floor actually
                # changes and marks the guess bad after 2 failed attempts.
                if (self._elev_try is None
                        or abs(self._elev_try["x"] - door[0]) > 0.6
                        or abs(self._elev_try["z"] - door[1]) > 0.6):
                    self._elev_try = {"x": door[0], "z": door[1], "floor": floor,
                                      "n": 0, "yaw": pyaw, "shift": 0, "last_xy": None}
            # R9.5: if the straight approach is blocked in the map, shift
            # laterally to the free side first (3-line batch) instead of
            # driving into the corridor wall and marking a good guess bad.
            shift_hint = self._door_shift_hint(pose, pyaw, self.hm.floors.get(norm_floor(floor)))
            if shift_hint:
                if self._elev_try is not None:
                    self._elev_try["shift"] = int(self._elev_try.get("shift") or 0) + 1
                return shift_hint
            return ["【换层】已到电梯口（%.2f, %.2f）朝%s(yaw %.0f°)：本步只输出 hold W 4000"
                    "（沿当前朝向前进开进电梯轿厢；被挡住就再 hold W 2000），%s" % (
                        door[0], door[1], self._yaw_word(pyaw), pyaw, tail)]
        if near_door and dyaw_door > 25.0:
            # R12: at the door but facing the wrong way (run10 step 53: the
            # robot stood 0.43 m from the L1 lift door facing 164° away; the
            # route to the door failed because the door cell is mapped
            # occupied → the brief lost the 换层 hint entirely and the model
            # wandered for 60+ steps).  Turn toward the door heading first.
            d = wrap_deg(pyaw - float(pose.get("yawDeg") or 0.0))
            tms = int(round(abs(d) * MS_PER_DEG / 10.0) * 10)
            return ["【换层】已到电梯口附近（距门 %.2fm），但朝向差 %.0f°：本步只输出 hold %s %d"
                    "（%s转%.0f° 朝%s yaw %.0f°），下一步再 hold W 4000 开进轿厢。%s" % (
                        d_door, abs(d), "A" if d > 0 else "D", tms,
                        "左" if d > 0 else "右", abs(d), self._yaw_word(pyaw), pyaw, tail)]
        parts, r = self._route_to_pose_text(pose, door[0], door[1], pyaw)
        if parts is None:
            # R12: no routable path to the door (the door cell is often mapped
            # occupied on the street floor) → fall back to a direct bearing
            # hint instead of returning [] (an empty hint leaves the model
            # with no instruction at all).
            dx, dz = door[0] - float(pose["x"]), door[1] - float(pose["z"])
            b = math.degrees(math.atan2(dx, dz))
            rel = wrap_deg(b - float(pose.get("yawDeg") or 0.0))
            if abs(rel) > 10.0:
                tms = int(round(abs(rel) * MS_PER_DEG / 10.0) * 10)
                return ["【换层】%s在%s，当前在%s：电梯口 (%.2f, %.2f) 距你 %.2fm（%s），地图上没有可通行路径："
                        "本步只输出 hold %s %d（%s转%.0f° 朝电梯口），下一步再 hold W 前进。%s" % (
                            what, fl.label if fl else target_floor,
                            cur_fl.label if cur_fl else floor,
                            door[0], door[1], d_door, self._yaw_word(b),
                            "A" if rel > 0 else "D", tms, "左" if rel > 0 else "右", abs(rel), tail)]
            wms = int(round(d_door * MS_PER_M / 10.0) * 10)
            return ["【换层】%s在%s，当前在%s：电梯口 (%.2f, %.2f) 距你 %.2fm，地图上没有可通行路径："
                    "本步只输出 hold W %d 朝它前进（被挡住就停下，再按新简报走）。%s" % (
                        what, fl.label if fl else target_floor,
                        cur_fl.label if cur_fl else floor,
                        door[0], door[1], d_door, max(50, wms), tail)]
        batch_note = ""
        if parts and "→" in parts:
            batch_note = "请一次输出前 2 行（每行一个动作，照抄毫秒）。"
        return ["【换层】%s在%s，当前在%s：先坐电梯换层。电梯轿厢入口 (%.2f, %.2f) 朝%s(yaw %.0f°)：约%.1fm：%s；%s%s" % (
            what, fl.label if fl else target_floor,
            cur_fl.label if cur_fl else floor,
            door[0], door[1], self._yaw_word(pyaw), pyaw,
            float(r.get("distance_m") or 0.0), parts, tail, batch_note)]

    def _live_detector(self, name):
        """Live camera detector result in the ROBOT frame (honest mode only).

        Returns the backend's detector dict (with `fwd`/`left` in metres) or
        None when the object is not currently visible (FOV/range gated) or the
        backend has no detector.
        """
        if not self.honest:
            return None
        try:
            det = self.robot.object_pose(name)
        except Exception:
            det = None
        if not det or det.get("source") != "detector":
            return None
        if det.get("fwd") is None or det.get("left") is None:
            return None
        return det

    def _detector_note_line(self, pose):
        """R9.6: proactive note nudge from the live camera detector.

        run17: the robot passed 1.5 m from the bag with it inside the ±40°
        detector FOV (explore step 12, rel -24°) but the model did not note
        it; at step 15 it noted 厨余垃圾袋 while facing 114° away → the
        detector rejected it.  The bag landmark was never recorded and the
        task phase could not find it.  When the detector currently sees a
        target object that is not recorded on this floor (or is recorded
        >1 m away from where the detector sees it), tell the model to note it.
        """
        if not self.honest:
            return ""
        fl = norm_floor(pose.get("floor"))
        out = []
        for det_name, lm_name in (("Food waste bag", "厨余垃圾袋"), ("foodBin", "绿色厨余桶")):
            det = self._live_detector(det_name)
            if det is None:
                continue
            lm = self.hm.find_landmark(lm_name, floor=fl)
            if lm is not None:
                try:
                    if math.hypot(float(lm["x"]) - float(det["x"]),
                                  float(lm["z"]) - float(det["z"])) <= 1.0:
                        continue
                except Exception:
                    pass
            out.append("【相机检测】正看到「%s」（前方 %.1fm、左 %.1fm）：本步只输出 note %s"
                       "（note 不移动车，下一步再走）。" % (
                           lm_name, float(det.get("fwd") or 0.0),
                           float(det.get("left") or 0.0), lm_name))
        return "\n".join(out)

    def _pending_note_line(self, pose):
        """R9.13: remind the model of an unconfirmed object sighting.

        run24 step 73: the model noted `绿色厨余桶` from 6.0 m (just past the
        detector's 5 m gate) and the note was rejected; the sighting is kept as
        a pending guess so the robot knows where to go closer instead of
        having no record of the bin at all.
        """
        if not self.honest:
            return ""
        fl = norm_floor(pose.get("floor"))
        out = []
        try:
            pend = list(self.hm.pending_notes or [])
        except Exception:
            pend = []
        for p in pend:
            if p.get("floor") != fl:
                continue
            nm = str(p.get("name") or "")
            if nm not in ("厨余垃圾袋", "绿色厨余桶"):
                continue
            if self.hm.find_landmark(nm, floor=fl) is not None:
                continue
            try:
                d = math.hypot(float(pose["x"]) - float(p["x"]), float(pose["z"]) - float(p["z"]))
            except Exception:
                d = 0.0
            out.append("【待确认】第 %s 步你说看到「%s」在 (%.2f, %.2f) 附近（当时检测器没看到，未确认）；"
                       "现在距那里 %.1fm。靠近到 5m 内、画面里看到它时再输出 note %s 确认（不要凭猜测 note）。" % (
                           p.get("step") if p.get("step") is not None else "?",
                           nm, float(p["x"]), float(p["z"]), d, nm))
        return "\n".join(out)

    def _visual_servo(self, name, sk, pose, pyaw):
        """R9.3/R9.4: drift-immune close-range alignment from the live detector.

        The odom frame drifts (wheel odom + gyro integration): a landmark
        recorded 1.5 m away can be 0.2-0.3 m off when the robot arrives, which
        is outside the pick skill's ~0.10 m / 12 deg tolerance (run15: the
        17-step pick ran 3x at the odom "calibrated" pose and never grabbed).
        The detector gives the object's position in the ROBOT frame
        (forward/left, metres) — immune to odom drift.  The calibrated arm
        skill reaches a fixed point in the ROBOT frame, so the alignment goal
        is simply "object at (fwd_des, left_des) in the robot frame"; the
        chassis heading does not matter for the arm.

        Returns (state, hint):
          "invisible" – object not in the camera → caller searches for it
          "move"      – visible but position residual > 0.05 m → hint drives
                        the base by the robot-frame error (W/S, or a 3-line
                        turn-90° / drive / turn-back batch for a lateral error)
          "aligned"   – object at the calibrated point in the robot frame
        """
        det = self._live_detector(sk.get("object") or "")
        if det is None:
            return "invisible", None
        off = sk.get("offset") or [0.0, 0.0]
        yaw_r = math.radians(pyaw)
        # object relative to the skill pose, in the robot frame at yaw = pyaw
        fwd_des = -float(off[0]) * math.sin(yaw_r) - float(off[1]) * math.cos(yaw_r)
        left_des = -float(off[0]) * math.cos(yaw_r) + float(off[1]) * math.sin(yaw_r)
        ef = float(det["fwd"]) - fwd_des
        el = float(det["left"]) - left_des
        label = "夹取位" if name == "pick" else "投放位"
        if math.hypot(ef, el) > 0.05:
            # R9.4: move by the robot-frame error (ef, el).  The old code turned
            # to face the odom target point: when the robot was 0.2-0.3 m too
            # close (odom drift) the target was BEHIND it → "turn 180°" → the
            # object left the ±40° detector FOV → the stale landmark said "at
            # the pose" → "turn back 180°" → infinite oscillation (test_servo:
            # too_close / lateral / yaw cases).  Now: W/S for the forward
            # component, and a 3-line batch (turn 90° toward the error side,
            # drive |el|, turn back 90°) for the lateral component — the object
            # leaves the ±40° FOV during the 90° turn, so the whole manoeuvre
            # is emitted at once and the next brief re-acquires the detector.
            if abs(ef) > 0.05:
                if ef > 0:
                    wms = int(round(min(ef, 0.6) * MS_PER_M / 10.0) * 10)
                    return "move", ["【%s·视觉对准】位置偏了：本步只输出 hold W %d（前进 %.2fm 贴住），下一步再对准。" % (
                        label, max(50, wms), min(ef, 0.6))]
                sms = int(round(min(-ef, 0.5) * MS_PER_M / 10.0) * 10)
                return "move", ["【%s·视觉对准】位置偏了：本步只输出 hold S %d（后退 %.2fm 回到标定距离），下一步再对准。" % (
                    label, max(50, sms), min(-ef, 0.5))]
            side = "A" if el > 0 else "D"
            back = "D" if el > 0 else "A"
            t90 = int(round(90.0 * MS_PER_DEG / 10.0) * 10)
            wms = int(round(min(abs(el), 0.5) * MS_PER_M / 10.0) * 10)
            return "move", [
                "【%s·视觉对准】位置偏了（横向 %.2fm）：请一次输出下面 3 行（每行一个动作，照抄毫秒）：" % (
                    label, abs(el)),
                "hold %s %d" % (side, t90),
                "hold W %d" % max(50, wms),
                "hold %s %d" % (back, t90),
            ]
        return "aligned", None

    # ------------------------------------------------------------------
    # v6.1 (--model-arm): the MODEL operates the arm itself.
    # The supervisor only reports proprioception (gripper-tip position in the
    # robot frame from forward kinematics, joint angles, gripper/lift, held
    # item, selected joint) and the key manual; which joint to move, in which
    # direction and for how long is the model's own closed-loop decision — no
    # calibrated joint sequence or per-step hold time is handed out.
    # ------------------------------------------------------------------
    ARM_JOINTS_TXT = ("key 1..6 选关节：1肩转J1 2肩俯J2 3肘J3 4腕俯J4 5腕转J5 6夹爪J6；"
                      "hold J=正转(+角) / hold K=反转(−角)，103°/s（hold 500≈52°，hold 1000≈103°）；"
                      "hold Q=升降升 / hold E=升降降，0.25m/s（hold 1000≈0.25m），升降只改「高」。")
    ARM_SIGN_TXT = ("作用（HOME 构型实测；构型不同方向可能反转，以每步「上一步后」实测为准）："
                    "J1 正转(J)尖端向右、反转(K)向左；J2 正转(J)尖端下摆降低、反转(K)抬起；"
                    "J3 正转(J)收拢(尖端后收/上抬)、反转(K)小臂前伸(尖端前移下探)；"
                    "J4 正转(J)腕下压、反转(K)上抬（小幅微调）；"
                    "夹爪：key 6 后 hold K 闭合（≤0.92rad 合上并尝试夹住）、hold J 张开（≥1.0rad 松手）。")
    ARM_HINT_TXT = ("抓地上物体时的常见构型（参考，不是必须）：先 hold E 1000 把升降降到底（−236mm；若简报显示升降已 ≈−236 说明到底了，"
                    "hold E 也不变，直接下一步）→ key 2 + hold J 约 1800ms 把 J2 从 −90° 正转到 +100° 附近 → key 3 + hold K 约 1250ms 把 J3 从 +90° 反转到 −40° 附近"
                    "（小臂前伸下探到地面）→ key 4 + hold J 约 150ms 小幅下压 → key 6 + hold K 约 500ms 闭合夹爪。"
                    "每步看「上一步后」实测：方向反了/不够就改方向或加时长，多退少补。")
    ARM_LIMITS_TXT = "J1 ±110° · J2 ±100° · J3 ±97° · J4 ±95° · J6 −10..100°"

    @staticmethod
    def _arm_joints(tel):
        jd = []
        for v in (tel.get("jointsDeg") or []):
            try:
                jd.append(float(v))
            except Exception:
                jd.append(0.0)
        while len(jd) < 6:
            jd.append(0.0)
        return jd

    @staticmethod
    def _arm_sel_name(tel):
        try:
            i = int(tel.get("sel"))
            if 0 <= i < 6:
                return "J%d" % (i + 1)
        except Exception:
            pass
        nm = {"shoulder_pan": "J1", "shoulder_lift": "J2", "elbow_flex": "J3",
              "wrist_flex": "J4", "wrist_roll": "J5", "gripper": "J6"}.get(
                  str(tel.get("selName") or ""))
        return nm or "?"

    @staticmethod
    def _arm_grip_word(grip):
        g = float(grip or 0.0)
        return "合" if g < 0.92 else ("半合" if g < 1.45 else "开")

    def _arm_delta_text(self, tel):
        """Proprioceptive feedback: what changed since the previous arm brief."""
        jd = self._arm_joints(tel)
        tip = tel.get("tip") or {}
        lift = float(tel.get("lift") or 0.0)
        grip = float(tel.get("grip") or 0.0)
        cur = {"jd": jd,
               "tip": (float(tip.get("fwd") or 0.0), float(tip.get("left") or 0.0),
                       float(tip.get("up") or 0.0)),
               "lift": lift, "grip": grip}
        prev = self._arm_prev
        self._arm_prev = cur
        if prev is None:
            return "上一步后：无（刚开始操作）"
        last = str(getattr(self, "_arm_last_action", "") or "").strip()
        parts = []
        for i in range(5):
            d = jd[i] - prev["jd"][i]
            if abs(d) >= 0.8:
                parts.append("J%d %+.0f°(现 %+.0f°)" % (i + 1, d, jd[i]))
        dl = (lift - prev["lift"]) * 1000.0
        if abs(dl) >= 3.0:
            parts.append("升降 %+.0fmm(现 %.0fmm)" % (dl, lift * 1000.0))
        dg = grip - prev["grip"]
        if abs(dg) >= 0.03:
            parts.append("夹爪 %.2f→%.2frad" % (prev["grip"], grip))
        dt = [cur["tip"][k] - prev["tip"][k] for k in range(3)]
        if max(abs(dt[0]), abs(dt[1]), abs(dt[2])) >= 0.004:
            parts.append("尖端 Δ前%+.3f Δ左%+.3f Δ高%+.3f" % (dt[0], dt[1], dt[2]))
        if not parts:
            if last.startswith("key "):
                return ("上一步后：上一步是「%s」——只是切换选中的关节，不会让关节转动（所以姿态没变）；"
                        "现在选中的是 %s，要让它动就发 hold J ms / hold K ms。" % (
                            last, self._arm_sel_name(tel)))
            if last.startswith("hold "):
                return ("上一步后：上一步「%s」没有让姿态变化（可能该关节已到限位，或方向反了/时长太短）；"
                        "当前选中 %s，可换另一方向或另一关节。" % (last, self._arm_sel_name(tel)))
            return "上一步后：本体状态没有可见变化。"
        return "上一步后：" + "；".join(parts)

    def _arm_stowed(self, tel):
        """Carry posture: lift ≈ 0, J1 0, J2 −90, J3 +90, J4 0 (gripper stays closed)."""
        jd = self._arm_joints(tel)
        lift = float(tel.get("lift") or 0.0)
        return (-0.04 <= lift <= 0.06 and abs(jd[0]) <= 12.0
                and abs(jd[1] + 90.0) <= 8.0 and abs(jd[2] - 90.0) <= 8.0
                and abs(jd[3]) <= 8.0)

    def _arm_lines(self, kind, tel, pose):
        """Model-operated arm brief (--model-arm): goal + state + manual only."""
        self._skill_short = True
        try:
            self.arm_log.append({"t": round(time.time(), 1), "kind": kind,
                                 "tip": tel.get("tip"), "joints": tel.get("jointsDeg"),
                                 "lift": tel.get("lift"), "grip": tel.get("grip"),
                                 "sel": tel.get("sel"), "held": tel.get("held")})
        except Exception:
            pass
        jd = self._arm_joints(tel)
        tip = tel.get("tip") or {}
        tf = float(tip.get("fwd") or 0.0)
        tl = float(tip.get("left") or 0.0)
        tu = float(tip.get("up") or 0.0)
        lift = float(tel.get("lift") or 0.0)
        grip = float(tel.get("grip") or 0.0)
        held = [str(h) for h in (tel.get("held") or [])]
        sel = self._arm_sel_name(tel)
        changed = self._arm_delta_text(tel)
        state = "尖端 前 %.3f · 左 %.3f · 高 %.3f（升降 %.0fmm）｜夹爪 %.2f rad（%s）｜手持：%s｜选中 %s" % (
            tf, tl, tu, lift * 1000.0, grip, self._arm_grip_word(grip),
            (",".join(held) if held else "无"), sel)
        joints = "关节：J1 %+.0f° · J2 %+.0f° · J3 %+.0f° · J4 %+.0f° · J6 %+.0f°（限位 %s）" % (
            jd[0], jd[1], jd[2], jd[3], jd[5], self.ARM_LIMITS_TXT)
        out = []
        if kind == "pick" and not held:
            det = self._live_detector("Food waste bag")
            if det is None:
                self._arm_prev = None
                return ["【夹取技能·机械臂由你操作】相机没看到「厨余垃圾袋」：本步只输出 hold A 330（原地左转找它，看到后简报会重新对准）。"]
            tf_t = float(det["fwd"])
            tl_t = float(det["left"])
            tu_t = float(det.get("up") or 0.115)
            out.append("【夹取技能·机械臂由你操作】目标：把夹爪尖移到「厨余垃圾袋」中心（三轴误差 ≤0.06m）后闭合夹爪夹住它；「手持」出现 Food waste bag 才算夹住。")
            out.append("目标点（袋心，机器人坐标）：前 %.3f · 左 %.3f · 高 %.3f　误差（目标−尖端）：前 %+.3f · 左 %+.3f · 高 %+.3f" % (
                tf_t, tl_t, tu_t, tf_t - tf, tl_t - tl, tu_t - tu))
            out.append(state)
            out.append(joints)
            out.append(changed)
            out.append("操作手册：" + self.ARM_JOINTS_TXT)
            out.append(self.ARM_SIGN_TXT)
            out.append(self.ARM_HINT_TXT)
            out.append("要求：本步只输出 1 个动作（key N 或 hold J/K/Q/E ms）。注意：key N 只是切换选中关节、不会让关节动；选中后下一步必须发 hold J ms / hold K ms 才会转。"
                       "尖端正对袋心后：key 6 再 hold K 600 闭合（看「手持」：没夹住就 hold J 900 张开重来或继续微调）。")
        elif kind == "stow" or (kind == "pick" and held):
            tgt = (0.0, -90.0, 90.0, 0.0)
            out.append("【收臂·机械臂由你操作】已夹住垃圾袋：把机械臂收回搬运姿态（夹爪保持闭合：不要选 6、不要张开）；全部到位后自动去下一个子任务。")
            out.append("收臂目标：升降 0mm · J1 0° · J2 −90° · J3 +90° · J4 0°　还差（目标−当前）：升降 %+.0fmm · J1 %+.0f° · J2 %+.0f° · J3 %+.0f° · J4 %+.0f°（容差 ±8°，升降 −40..+60mm）" % (
                -lift * 1000.0, tgt[0] - jd[0], tgt[1] - jd[1], tgt[2] - jd[2], tgt[3] - jd[3]))
            out.append(state)
            out.append(joints)
            out.append(changed)
            out.append("操作手册：" + self.ARM_JOINTS_TXT)
            out.append(self.ARM_SIGN_TXT)
            out.append("要求：本步只输出 1 个动作（key N 选关节 / hold J/K ms 转关节 / hold Q/E ms 升降）；全部到位后输出 wait。")
        else:  # drop
            if held:
                out.append("【投放技能·机械臂由你操作】已到绿色厨余桶旁：张开夹爪把垃圾袋丢进桶里（「手持」变无、状态 binned/「任务完成」即成功）。")
                out.append(state)
                out.append(joints)
                out.append(changed)
                out.append("操作手册：key 6 选夹爪；hold J 张开（≥1.0rad 自动松手）→ 例 hold J 900。")
                out.append("要求：本步只输出 1 个动作（key 6 或 hold J 900）；张开后看下一步简报。")
            else:
                out.append("【投放技能】夹爪已张开，垃圾袋已落入桶中；本步只输出 wait（看是否出现「任务完成」）。")
        self.last_arm_brief = "\n".join(out)
        return out

    def _skill_hint(self, tel, pose):
        """Next calibrated pick/drop step (or the route to its start pose).

        The supervisor never executes the skill: it only tells the model which
        calibrated step comes next, and the model emits every action itself.
        """
        if not self.skills:
            return []
        self._skill_short = False
        held = [str(h) for h in (tel.get("held") or [])]
        floor = pose.get("floor")
        # R9.17: task already complete → no skill hint at all (the old code fell
        # through to `pick` because held=[] and asked to go back to L0).
        if tel.get("done") or (tel.get("item") or {}).get("binned"):
            self.skill = {"name": None, "idx": 0, "target": None}
            return []
        if self.model_arm and self.skill.get("name") == "drop" and not held:
            # v6.1: the model opened the gripper; wait a few briefs for the bag
            # to land in the bin, else fall through and pick it up again.
            self._drop_wait_n = int(self._drop_wait_n or 0) + 1
            if self._drop_wait_n <= 4:
                return self._arm_lines("drop", tel, pose)
            self._drop_wait_n = 0
            self.skill = {"name": None, "idx": 0, "target": None}
            self._arm_prev = None
        if held or self.skill.get("name") != "drop":
            self._drop_wait_n = 0
        # R9.17: the drop sequence released the bag (held=[]) — keep the drop
        # state until the bag is binned instead of falling through to `pick`
        # (run26 step 98: drop 3/3 had just run, the bag was still falling into
        # the bin, and the brief emitted 【换层】垃圾袋在L0 层…先坐电梯换层).
        if not held and self.skill.get("name") == "drop":
            sk_drop = self.skills.get("drop") or {}
            acts_d = sk_drop.get("actions") or []
            idx_d = int(self.skill.get("idx") or 0)
            if idx_d < len(acts_d):
                self._skill_short = True
                return self._skill_hint_lines("投放技能", acts_d, idx_d,
                                              int(self.skill.get("miss") or 0))
            self._drop_wait_n = int(self._drop_wait_n or 0) + 1
            if self._drop_wait_n <= 4:
                self._skill_short = True
                return ["【投放技能】已释放；若画面没有「任务完成」，等 1 秒（wait）再看。"]
            # the bag did not land in the bin after several waits → fall back
            # to picking it up again (the drop clearly failed)
            self._drop_wait_n = 0
            self.skill = {"name": None, "idx": 0, "target": None}
        # Finish the pick sequence (raise lift / stow arm) even after the bag is
        # already in the gripper: switching to the drop route mid-sequence would
        # leave the arm extended while driving (run 6: held at pick 10/17, the
        # remaining 7 steps were skipped and the arm drove to 1F unfolded).
        if held and self.skill.get("name") == "pick":
            sk_pick = self.skills.get("pick") or {}
            acts_p = sk_pick.get("actions") or []
            idx_p = int(self.skill.get("idx") or 0)
            p0 = self.skill.get("pose0")
            if idx_p < len(acts_p) and p0 is not None:
                # R9.4: compare against the pose where the skill STARTED (the
                # odom target is drifted by the servo alignment, so the old
                # `d_p <= 0.12 and dy_p <= 8` check reset the skill right after
                # the bag was grabbed and drove off with the arm extended).
                d_p = math.hypot(float(pose["x"]) - float(p0[0]),
                                 float(pose["z"]) - float(p0[1]))
                dy_p = abs(wrap_deg(float(pose["yawDeg"]) - float(p0[2])))
                if d_p <= 0.15 and dy_p <= 15.0:
                    self._skill_short = True
                    if self.model_arm:
                        if self._arm_stowed(tel):
                            self.skill = {"name": None, "idx": 0, "target": None}
                            self._arm_prev = None
                            self.skill_log.append({"skill": "pick", "event": "stowed",
                                                   "by": "model", "joints": tel.get("jointsDeg"),
                                                   "lift": tel.get("lift")})
                            self.log("   [机械臂·模型操作] 收臂完成（关节 %s · 升降 %.0fmm）→ 去下一子任务" % (
                                tel.get("jointsDeg"), float(tel.get("lift") or 0.0) * 1000.0))
                            return []
                        return self._arm_lines("stow", tel, pose)
                    return self._skill_hint_lines("夹取技能", acts_p, idx_p,
                                                  int(self.skill.get("miss") or 0))
                self.skill = {"name": None, "idx": 0, "target": None}
            else:
                # R9.7: the pick sequence is complete (17/17) — nothing left to
                # stow.  Do NOT fall through to the drop skill here: the caller
                # (task_agent stow block) would get a second 【换层】 hint and
                # the brief duplicated the floor-change instruction (run18).
                self.skill = {"name": None, "idx": 0, "target": None}
                return []
        name = "drop" if held else "pick"
        sk = self.skills.get(name)
        if not sk:
            return []
        what = "垃圾袋" if name == "pick" else "绿色厨余桶"
        obj = self._object_pose(sk.get("object") or "")
        if not obj:
            if not self.honest:
                return []
            # R9 honest mode: the object has not been seen/remembered yet.  The
            # task profile says which floor it belongs to (pick: L0, drop: L1);
            # change floors first, then explore this floor until the detector
            # sees it and the model notes it.
            tgt_floor = sk.get("floor")
            if tgt_floor and norm_floor(tgt_floor) != floor:
                return self._floor_change_hint(pose, norm_floor(tgt_floor), what)
            fr = self.hm.frontier_route(pose, prefer_far=True)
            hint = ("【找%s】还没看到/记下%s的位置：先在本层探索（看到就 note %s；"
                    "物体需要相机检测器看到才会记录）。" % (what, what, what))
            if fr.get("found"):
                hint += "探索路线：" + str(fr.get("text") or "")
            return [hint]
        ofloor = norm_floor(obj.get("floor") or obj.get("level"))
        if ofloor != floor:
            return self._floor_change_hint(pose, ofloor, what)
        ox, oz = float(obj["x"]), float(obj["z"])
        off = sk.get("offset") or [0.0, 0.0]
        px, pz = ox + float(off[0]), oz + float(off[1])
        pyaw = float(sk.get("yaw") or 0.0)
        d = math.hypot(float(pose["x"]) - px, float(pose["z"]) - pz)
        dyaw = abs(wrap_deg(float(pose["yawDeg"]) - pyaw))
        acts = sk.get("actions") or []
        tgt = (round(px, 2), round(pz, 2))
        label = "夹取位" if name == "pick" else "投放位"
        # R9.3: close-range visual alignment (drift-immune).  The odom pose can
        # be 0.2-0.3 m off after a long drive (run15: the 17-step pick ran 3x
        # at the odom "calibrated" pose and never grabbed the bag).  When the
        # object is visible in the camera: align the heading to the calibrated
        # bearing and start the skill only when the detector confirms the
        # position; when it is NOT visible at the odom skill pose, turn in
        # place to search for it instead of running the skill blind.
        aligned = False
        servo_state = None
        if self.honest and d < 1.2 and name in ("pick", "drop"):
            servo_state, servo_hint = self._visual_servo(name, sk, pose, pyaw)
            if servo_state == "move":
                self._skill_short = True
                self.skill = {"name": None, "idx": 0, "target": None}
                return servo_hint
            if servo_state == "aligned":
                aligned = True
                self._search_n = 0
        if aligned or (d <= 0.06 and dyaw <= 6.0 and servo_state != "move"):
            if (not aligned and self.honest and name in ("pick", "drop")
                    and self._live_detector(sk.get("object") or "") is None):
                # the camera does not see the object at the odom "skill pose"
                # → the odom pose is stale (drift): turn in place to find it
                self._search_n = int(self._search_n or 0) + 1
                if self._search_n <= 10:
                    self._skill_short = True
                    self.skill = {"name": None, "idx": 0, "target": None}
                    return ["【%s·找%s】已到标定位置但相机没看到%s（里程计可能有偏差）：本步只输出 hold A 400（原地左转约38°找%s），看到后简报会重新对准。" % (
                        label, what, what, what)]
                self._search_n = 0
            self._skill_short = True
            cur = self.skill
            tgt_old = cur.get("target")
            if (cur.get("name") != name or tgt_old is None
                    or math.hypot(float(tgt_old[0]) - px, float(tgt_old[1]) - pz) > 0.15):
                self.skill = {"name": name, "idx": 0, "target": tgt,
                              "pose0": (float(pose["x"]), float(pose["z"]),
                                        float(pose["yawDeg"]))}
                self.skill_log.append({"skill": name, "event": "start", "target": tgt})
                self._arm_prev = None
                self._arm_last_action = ""
                if self.model_arm:
                    self.log("   [机械臂·模型操作] %s 由模型自己操作夹爪（supervisor 只给目标/本体反馈/操作手册）" % name)
            idx = int(self.skill.get("idx") or 0)
            if idx < len(acts):
                label = "夹取技能" if name == "pick" else "投放技能"
                if self.model_arm:
                    return self._arm_lines(name, tel, pose)
                return self._skill_hint_lines(label, acts, idx,
                                              int(self.skill.get("miss") or 0))
            if name == "pick":
                return ["【夹取技能】标定序列已走完但「手持」仍为无（没夹住）：先 hold S 350 后退一点，"
                        "再按【夹取位】重新贴住袋子重试。"]
            return ["【投放技能】已释放；若画面没有「任务完成」，等 1 秒（wait）再看。"]
        # not at the skill pose yet: reset progress and route there
        self.skill = {"name": None, "idx": 0, "target": None}
        if d < 0.6:
            # Very close to the calibrated pose.  Two sub-cases:
            #  * d > 0.12 m: not on the pose yet → drive to the point: turn to
            #    its bearing (meaningful at >12 cm) then creep forward.  The
            #    old code only handled |lateral| <= 0.12 m and fell back to the
            #    A* route otherwise: the route said "turn 78° to the point" and
            #    the next step's fine-align said "turn back 78° to the
            #    calibrated heading" → the model oscillated forever at 0.14 m
            #    lateral offset (run 8, steps 18-48).
            #  * d <= 0.12 m: on the pose → align to the calibrated heading
            #    (rel = wrap(pyaw - yaw)); never use the bearing here: within a
            #    few cm it is dominated by millimetre noise and flips by ±90°
            #    between steps (run 5: "turn 62°" at 3 mm → oscillation).
            self._skill_short = True
            yaw = float(pose["yawDeg"])
            dx, dz = px - float(pose["x"]), pz - float(pose["z"])
            if d > 0.06:
                b = math.degrees(math.atan2(dx, dz))
                rel = wrap_deg(b - yaw)
                if abs(rel) > 10.0:
                    tms = int(round(abs(rel) * MS_PER_DEG / 10.0) * 10)
                    return ["【%s】还差 %.2fm：本步只输出 hold %s %d（%s转%.0f° 朝目标点），下一步再前进贴住。" % (
                        label, d, "A" if rel > 0 else "D", tms,
                        "左" if rel > 0 else "右", abs(rel))]
                wms = int(round(d * MS_PER_M / 10.0) * 10)
                return ["【%s】还差 %.2fm：本步只输出 hold W %d 前进贴住（被挡住停下即可），到位后按技能序列做。" % (
                    label, d, max(50, wms))]
            rel = wrap_deg(pyaw - yaw)
            if abs(rel) > 6.0:
                tms = int(round(abs(rel) * MS_PER_DEG / 10.0) * 10)
                return ["【%s】位置还差 %.2fm，朝向差 %.0f°：本步只输出 hold %s %d（%s转%.0f° 对准朝%s yaw %.0f°），下一步再前进贴住。" % (
                    label, d, abs(rel), "A" if rel > 0 else "D", tms,
                    "左" if rel > 0 else "右", abs(rel), self._yaw_word(pyaw), pyaw)]
            return ["【%s】还差 %.2fm：本步只输出 hold W 60 微调贴住。" % (label, d)]
        parts, r = self._route_to_pose_text(pose, px, pz, pyaw)
        if parts is None:
            # R9.2: no routable path to the skill pose (target still in
            # unexplored space, or the map has no corridor yet).  Explore
            # toward the target instead of driving straight into a wall: the
            # old fallback said "hold W 8430 朝它前进" and run14 rammed the
            # dead-end wall for 60+ steps (the robot kept re-issuing hold W
            # 8400 / turn 180° until max_steps).
            fr = None
            try:
                fr = self.hm.frontier_route(pose, bias_target=(px, pz))
            except Exception:
                fr = None
            if fr and fr.get("found"):
                return ["【%s】%s在 (%.2f, %.2f)，%s (%.2f, %.2f) 朝%s(yaw %.0f°)：约%.1fm，地图上还没有可通行路径（前方未探明）："
                        "先探索过去：%s。走到新区域后简报会重新规划路线。" % (
                            label, what, ox, oz, label, px, pz, self._yaw_word(pyaw), pyaw, d,
                            str(fr.get("text") or ""))]
            dx, dz = px - float(pose["x"]), pz - float(pose["z"])
            b = math.degrees(math.atan2(dx, dz))
            rel = wrap_deg(b - float(pose.get("yawDeg") or 0.0))
            if abs(rel) > 10.0:
                tms = int(round(abs(rel) * MS_PER_DEG / 10.0) * 10)
                return ["【%s】%s在 (%.2f, %.2f)，%s (%.2f, %.2f) 朝%s(yaw %.0f°)：约%.1fm，地图上还没有可通行路径（前方未探明）："
                        "本步只输出 hold %s %d（%s转%.0f° 朝它），下一步再 hold W 前进，边走边扫。" % (
                            label, what, ox, oz, label, px, pz, self._yaw_word(pyaw), pyaw, d,
                            "A" if rel > 0 else "D", tms, "左" if rel > 0 else "右", abs(rel))]
            wms = int(round(min(d, 1.0) * MS_PER_M / 10.0) * 10)
            return ["【%s】%s在 (%.2f, %.2f)，%s (%.2f, %.2f) 朝%s(yaw %.0f°)：约%.1fm，地图上还没有可通行路径（前方未探明）："
                    "本步只输出 hold W %d 朝它前进（最多1m，被挡住就停下，再按新简报走），边走边扫。" % (
                        label, what, ox, oz, label, px, pz, self._yaw_word(pyaw), pyaw, d,
                        max(50, wms))]
        batch_note = ""
        if parts and "→" in parts:
            batch_note = "请一次输出前 2 行（每行一个动作，照抄毫秒）。"
        return ["【%s】%s在 (%.2f, %.2f)，%s (%.2f, %.2f) 朝%s(yaw %.0f°)：约%.1fm：%s。%s" % (
            label, what, ox, oz, label, px, pz, self._yaw_word(pyaw), pyaw,
            float(r.get("distance_m") or 0.0), parts, batch_note)]

    def _skill_advance(self, act):
        """Advance the calibrated skill when the model emitted the expected step."""
        sk = self.skill
        if getattr(self, "model_arm", False):
            # v6.1: no calibrated sequence — the model emits every key itself.
            kind = str(act.get("action") or "").lower()
            if sk and sk.get("name") and kind in ("key", "hold", "wait"):
                if kind == "wait":
                    txt = "wait"
                elif kind == "key":
                    txt = "key %s" % act.get("key")
                else:
                    try:
                        txt = "hold %s %d" % (act.get("key"), int(act.get("ms") or 0))
                    except Exception:
                        txt = "hold %s" % act.get("key")
                self.skill_log.append({"skill": sk["name"], "event": "model_action",
                                       "by": "model", "action": txt})
                self._arm_last_action = txt
                self.log("   [机械臂·模型操作] %s → %s" % (sk["name"], txt))
            return
        if not sk or not sk.get("name"):
            return
        skill = (self.skills or {}).get(sk["name"])
        if not skill:
            return
        acts = skill.get("actions") or []
        idx = int(sk.get("idx") or 0)
        if idx >= len(acts):
            return

        def _match(exp, a):
            kind = str(a.get("action") or "").lower()
            if exp[0] == "hold":
                try:
                    return (kind == "hold" and str(a.get("key") or "").upper() == str(exp[1]).upper()
                            and abs(int(a.get("ms") or 0) - int(exp[2])) <= 40)
                except Exception:
                    return False
            if exp[0] == "key":
                return (kind == "key" and str(a.get("key") or "").upper().replace("DIGIT", "") == str(exp[1]).upper())
            if exp[0] == "wait":
                return kind == "wait"
            return False

        exp = acts[idx]
        if _match(exp, act):
            sk["idx"] = idx + 1
            sk["miss"] = 0
            self.skill_log.append({"skill": sk["name"], "event": "step", "idx": idx + 1,
                                   "action": self._skill_action_text(exp)})
            self.log("   [技能] %s %d/%d 完成：%s" % (
                sk["name"], idx + 1, len(acts), self._skill_action_text(exp)))
            return
        # R9.2: the model sometimes skips a step (run13: it copied the "后续"
        # line and skipped hold J 160, then the skill never advanced and the
        # sequence looped).  If the emitted action matches one of the next 3
        # steps, jump the index there so the skill keeps progressing.
        for k in range(1, 4):
            if idx + k < len(acts) and _match(acts[idx + k], act):
                sk["idx"] = idx + k + 1
                sk["miss"] = 0
                self.skill_log.append({"skill": sk["name"], "event": "skip", "idx": idx + k + 1,
                                       "skipped": k, "action": self._skill_action_text(acts[idx + k])})
                self.log("   [技能] %s 跳过 %d 步 → %d/%d：%s" % (
                    sk["name"], k, idx + k + 1, len(acts), self._skill_action_text(acts[idx + k])))
                return
        sk["miss"] = int(sk.get("miss") or 0) + 1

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
        # R10: task decomposition agent — in the task phase the brief is built
        # per subtask from tool calls (list_rooms / where_am_i / route_to /
        # describe_room / find_object / pick / drop / ride_elevator); the main
        # context only keeps the one-line progress summary.
        if self.agent is not None and self.agent.started and not self.explore_hint:
            try:
                self.agent.update(pose, tel)
            except Exception as e:
                self.log("   [任务agent] update 失败: %r" % (e,))
            try:
                actx = self.agent.context(pose, tel, sup=self)
            except Exception as e:
                actx = ""
                self.log("   [任务agent] context 失败: %r" % (e,))
            if not actx and self.agent.all_done():
                # R9.17: all subtasks done → context() returns "" (current() is
                # None); do NOT fall through to the generic skill/explore brief
                # (it would emit a stale 【换层】/pick hint after the task ended).
                actx = self.agent.progress() + "\n全部子任务已完成：输出 done 任务完成。"
            if actx:
                # R12: stuck detection also in agent mode (run11: the robot was
                # wedged against a wall for 60+ steps doing hold E/S/A and the
                # brief never told it to back off, because the agent branch
                # returned before the stuck check).
                stuck = self._stuck_check(pose, step=step)
                fl = norm_floor(pose.get("floor"))
                fl_label = self.hm.floors[fl].label if fl in self.hm.floors else str(fl)
                state = "状态：%s (%.2f, %.2f) yaw %.0f° · 手持：%s · 夹爪：%s · 升降：%.2f" % (
                    fl_label, float(pose["x"]), float(pose["z"]), float(pose["yawDeg"]),
                    (",".join(str(h) for h in (tel.get("held") or [])) or "无"),
                    ("闭合" if float(tel.get("grip") or 0) <= 0.92 else "张开"),
                    float(tel.get("lift") or 0.0))
                text = actx + "\n" + state
                try:
                    det_line = self._detector_note_line(pose)
                except Exception:
                    det_line = ""
                try:
                    pend_line = self._pending_note_line(pose)
                except Exception:
                    pend_line = ""
                extra = "\n".join([x for x in (det_line, pend_line) if x])
                if extra:
                    text = actx + "\n" + extra + "\n" + state
                if stuck:
                    text = self._stuck_escape_text(pose, step=step) + "\n" + text
                self.last_brief = text
                return text
        # calibrated pick/drop skill hint (task phase only): the supervisor
        # tells the model which calibrated step comes next; the model emits it.
        skill_lines = []
        if not self.explore_hint:
            try:
                skill_lines = self._skill_hint(tel, pose)
            except Exception as e:
                self.log("   [技能] 提示失败: %r" % (e,))
                skill_lines = []
        if skill_lines and getattr(self, "_skill_short", False):
            # Calibrated skill / fine-alignment step: the model only has to copy
            # ONE literal action line.  Keep the brief minimal (no map, no
            # exploration text): run 5 showed that an 850-char brief buries the
            # skill line and the model wanders off (hold W 110 / 180° turns at
            # the pick pose).  While the calibrated sequence is executing the
            # arm/gripper steps do not move the base, so the stuck detector must
            # not fire; while only aligning/routing to the pose it stays active.
            if self.skill.get("name"):
                self.stuck_n = 0
                self._stuck_prev = (float(pose["x"]), float(pose["z"]), float(pose["yawDeg"]))
                self._last_drive = None
            else:
                stuck = self._stuck_check(pose, step=step)
                if stuck:
                    skill_lines = [self._stuck_escape_text(pose, step=step)]
            fl = norm_floor(pose.get("floor"))
            fl_label = self.hm.floors[fl].label if fl in self.hm.floors else str(fl)
            state = "状态：%s (%.2f, %.2f) yaw %.0f° · 手持：%s · 夹爪：%s · 升降：%.2f" % (
                fl_label, float(pose["x"]), float(pose["z"]), float(pose["yawDeg"]),
                (",".join(str(h) for h in (tel.get("held") or [])) or "无"),
                ("闭合" if float(tel.get("grip") or 0) <= 0.92 else "张开"),
                float(tel.get("lift") or 0.0))
            text = "\n".join(skill_lines) + "\n" + state
            self.last_brief = text
            return text
        stuck = self._stuck_check(pose, step=step)
        rej = self._note_reject
        self._note_reject = None
        # landmark-note reminder: in run 1 the model drove 41 steps and never
        # emitted `note` by itself, so its own map stayed landmark-less (the
        # task phase then had nothing to route to).  Remind it, in the brief it
        # reads every step, which target landmarks are still unrecorded.
        try:
            if self.honest:
                # floor-aware: on the start floor look for the apartment
                # targets; on another floor only the street-side targets.
                if pose.get("floor") == self.start_floor:
                    want = [t for t in (self.targets or [])
                            if t != "绿色厨余桶"
                            and self.hm.find_landmark(t, floor=pose["floor"]) is None]
                else:
                    want = [t for t in ("绿色厨余桶", "电梯口")
                            if self.hm.find_landmark(t, floor=pose["floor"]) is None]
            else:
                want = [t for t in (self.targets or []) if self.hm.find_landmark(t) is None]
                if pose.get("floor") == "street" and self.hm.find_landmark("绿色厨余桶") is None:
                    want.append("绿色厨余桶")
        except Exception:
            want = []
        # v6.1 forced visual QA: for ONE step drop the driving suggestion and
        # ask a forced-choice visual question; the model must answer `note`.
        if not rej and self._qa_due(pose, step, want, stuck, tel):
            text = self._qa_brief(tel, pose, want)
            if not self.qa["pending"]:
                self.qa["asked"] += 1
                self.qa["pending"] = True
                try:
                    self.qa["last_step"] = int(step)
                except Exception:
                    pass
                self.qa["last_xy"] = (float(pose["x"]), float(pose["z"]))
                self.qa["arrived"] = False
                self.log("   [视觉标注] 第 %s 步触发强制视觉问答（缺地标：%s）→ 本步只输出 note" % (
                    step, "、".join(want[:4])))
            self.last_brief = text
            return text
        prefer = None
        if self.explore_hint and self.fh_state is not None:
            prefer = tuple(self.fh_state["target"])
        # R9.14: on the start floor explore near-first (the far frontier is the
        # lift corridor — run25 skipped the kitchen/bag and rode to L1 at step
        # 10); on other floors keep far-first (reaches the street-side bin).
        prefer_far = True
        if self.explore_hint and self.start_floor is not None:
            prefer_far = (norm_floor(pose.get("floor")) != norm_floor(self.start_floor))
        text = self.hm.brief(pose, prop=prop,
                             targets=([] if skill_lines else list(self.targets or [])),
                             explore_hint=self.explore_hint, prefer_frontier=prefer,
                             prefer_far=prefer_far)
        remind = []
        if skill_lines:
            remind.extend(skill_lines)
        if stuck:
            remind.append(self._stuck_escape_text(pose, step=step))
        if rej:
            remind.append("【标注被拒】刚才 note「%s」被拒绝（%s）。位置不对时不要 note；本步不要输出 note，"
                          "按下面的路线/探索建议只输出一个驾驶动作（hold ...）。" % (
                              rej.get("name") or "?", rej.get("why") or "位置不符"))
        if self.explore_hint and not rej:
            try:
                det_line = self._detector_note_line(pose)
            except Exception:
                det_line = ""
            if det_line:
                remind.append(det_line)
            try:
                pend_line = self._pending_note_line(pose)
            except Exception:
                pend_line = ""
            if pend_line:
                remind.append(pend_line)
            tilt = None
            try:
                tilt = float((tel or {}).get("tilt"))
            except Exception:
                tilt = None
            if want and tilt is not None and tilt < -25.0:
                # run 1/2: the default FPV world pitch is -45° (floor only) and the model never
                # tilted the gimbal itself → it never recognised a room and never emitted note.
                # tilt = worldPitchDeg (-45 default; hold T 300 @91.7°/s → ≈-17°, sees walls/counters).
                remind.append("【抬头观察】镜头现在朝下 %.0f°（画面只看得到地面和家具下沿，认不出房间）。"
                              "本步只输出这一个动作：hold T 300（抬头平视，看清前方是什么房间/有没有厨房、餐桌、厨余垃圾袋、电梯门）；"
                              "下一步再按【地标提醒】note 或继续走。" % tilt)
            elif self.honest and self._last_action_kind == "note":
                # R9: in honest mode every note is accepted (no ground-truth
                # oracle), so the 【地标提醒】 "only output note" nudge would
                # repeat forever and the model never drives (run1: 20× note 厨房
                # in a row).  After a note, force one driving action instead.
                # R12: this must NOT be gated on `want` — run8 recorded all
                # target landmarks early (one wrong `电梯口`), `want` became
                # empty and the model looped on `note` for 50+ steps because
                # the brief no longer said "don't note, drive".
                remind.append("【继续探索】上一步已记录地标（%s）。本步不要输出 note，只输出一个驾驶动作"
                              "（hold W/S/A/D ...），按下面的探索建议继续走；看到新的地标再 note。"
                              % (self._last_note_name or "已记录"))
            elif want:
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
            prev_kind = self._last_action_kind
            if executed:
                self._last_drive = self._is_drive_action(act)
                self._last_key = str(act.get("key") or "").upper()
                self._skill_advance(act)
                self._last_action_kind = str(act.get("action") or "").lower()
                # R9: let the backend integrate the executed action into its
                # wheel odometry before we read the new sensor frame.
                if hasattr(self.robot, "on_action"):
                    try:
                        self.robot.on_action(act)
                    except Exception:
                        pass
            tel, pose = self.refresh(step=stp)
            # R9: verify an unverified `电梯口` guess by actually trying to ride
            # the lift: if the robot drives away from the spot (or stays put)
            # and the floor does not change, count a failed attempt; after 2
            # the guess is marked bad so the task phase stops circling it.
            if self.honest and self._elev_try and executed and self._is_drive_action(act) and pose:
                if pose["floor"] != self._elev_try["floor"]:
                    self._elev_try = None
                else:
                    et = self._elev_try
                    dd = math.hypot(float(pose["x"]) - et["x"], float(pose["z"]) - et["z"])
                    # R9.5: the candidate is the spot where the lift was SEEN
                    # (the robot's pose at note time); the car is further along
                    # the entry heading pyaw.  Driving forward along pyaw is the
                    # approach, not a failed attempt (run16: the robot drove
                    # 1.5 m toward the car and the old "dd > 1.2" rule marked
                    # the good candidate bad).  Count a failure only when the
                    # robot is blocked at the door area (after a lateral shift
                    # was tried) or moves away from the door heading.
                    pyaw = float(et.get("yaw") if et.get("yaw") is not None
                                 else (pose.get("yawDeg") or 0.0))
                    fwd = (math.sin(math.radians(pyaw)), math.cos(math.radians(pyaw)))
                    vx, vz = float(pose["x"]) - et["x"], float(pose["z"]) - et["z"]
                    along = vx * fwd[0] + vz * fwd[1]
                    lateral = abs(vx * fwd[1] - vz * fwd[0])
                    prev_xy = et.get("last_xy")
                    moved = (None if prev_xy is None else
                             math.hypot(float(pose["x"]) - prev_xy[0], float(pose["z"]) - prev_xy[1]))
                    dlat = (0.0 if prev_xy is None else
                            abs((float(pose["x"]) - prev_xy[0]) * math.cos(math.radians(pyaw))
                                - (float(pose["z"]) - prev_xy[1]) * math.sin(math.radians(pyaw))))
                    et["last_xy"] = (float(pose["x"]), float(pose["z"]))
                    # R9.7: a lateral shift (the 3-line batch) that actually
                    # moves the robot sideways is progress, not a failed
                    # attempt — reset the counter.  Backing off (hold S) does
                    # NOT reset it (run18: the stuck-escape hold S 450 reset
                    # nothing, but a lateral shift in run16 must not be counted
                    # against a good candidate).
                    if dlat > 0.15:
                        et["n"] = 0
                    key = str(act.get("key") or "").upper()
                    is_fwd = any(k in key for k in ("W", "S"))
                    is_w = "W" in key
                    failed, why = False, ""
                    if along > 4.5:
                        failed, why = True, "开过了电梯口"
                    elif along < -0.5 or lateral > 1.2:
                        failed, why = True, "离开了电梯口"
                    elif (is_w and moved is not None and moved < 0.06
                          and (along >= 0.15 or dd <= 1.0)):
                        # R9.7: blocked while driving forward at the candidate.
                        # run18: the model noted 电梯口 in the kitchen corner;
                        # the robot stopped 0.38 m from it (along=0.38 < 0.4 and
                        # no shift hint was ever emitted) → the old rule never
                        # counted a failure and the robot looped for 60+ steps.
                        failed, why = True, "在电梯口被挡住"
                    if failed:
                        et["n"] = int(et.get("n") or 0) + 1
                        self.log("   [电梯] 在候选电梯口 (%.2f, %.2f) 尝试乘梯未换层（%s，第 %d 次）" % (
                            et["x"], et["z"], why, et["n"]))
                        if et["n"] >= 2:
                            lm = self.hm.mark_landmark_bad(
                                "电梯口", et["floor"],
                                et["x"], et["z"], radius=1.2,
                                why="到了这里没找到电梯门（尝试乘梯 2 次楼层未变）")
                            if lm is not None:
                                self.log("   [电梯] 候选电梯口 (%.2f, %.2f) 两次尝试均未换层 → 标记为错误候选，继续探索找真正的电梯门" % (
                                    et["x"], et["z"]))
                            self._elev_try = None
            entry = {"step": stp, "action": act, "executed": executed,
                     "error": rec.get("error") or "",
                     "tel": tel_brief(tel) if tel else None}
            if self.qa["pending"] and executed:
                self.qa["pending"] = False
                self.qa["last_step"] = stp
                if tel:
                    self.qa["last_xy"] = (float(pose["x"]), float(pose["z"]))
                if str(act.get("action")) != "note":
                    self.qa["miss"] = int(self.qa.get("miss") or 0) + 1
                    if self.qa["miss"] < 2:
                        self.log("   [视觉标注] 第 %d 步模型未输出 note（输出 %s）→ 下一步重问" % (
                            stp, str(act.get("action") or "?")))
                        self.qa["pending"] = True
                    else:
                        self.log("   [视觉标注] 第 %d 步仍未输出 note → 放弃本次问答，恢复驾驶" % stp)
                        self.qa["miss"] = 0
                else:
                    self.qa["miss"] = 0
            if executed and str(act.get("action")) == "note" and tel:
                raw_text = str(act.get("text") or "")
                name = self._normalize_note(raw_text)
                _, desc = split_note(raw_text)
                if not name:
                    self.qa["rejected"] += 1
                    self._note_reject = {"name": raw_text[:20], "why": "无法映射到词表", "step": stp}
                    entry["note_rejected"] = {"text": raw_text[:60], "why": "无法映射到词表/含不确定词"}
                    self.qa["log"].append({"step": stp, "text": raw_text[:60], "name": "",
                                           "accepted": False, "why": "unmapped"})
                    self.log("   [视觉标注] note 「%s」无法映射到词表 → 不记地标" % raw_text[:40])
                elif self.honest and prev_kind == "note":
                    # R9: consecutive notes without moving — reject the repeat so
                    # the next brief forces a driving action.
                    self.qa["rejected"] += 1
                    self._note_reject = {"name": name, "why": "连续 note（小车未移动，已记录过地标）", "step": stp}
                    entry["note_rejected"] = {"text": raw_text[:60], "name": name, "why": "连续 note"}
                    self.qa["log"].append({"step": stp, "text": raw_text[:60], "name": name,
                                           "accepted": False, "why": "consecutive_note"})
                    self.log("   [视觉标注] note 「%s」→ 连续 note（未移动）→ 不重复记地标，下一步必须驾驶" % name)
                else:
                    ok_v, why = self._verify_note(name, pose)
                    if ok_v and self.honest and name in ROOM_FLOOR:
                        # R9.14: apartment-only room labels must not be noted on
                        # the street floor (run25: bogus 厨房 on L1 satisfied
                        # go_to(厨房) and the task agent moved on).
                        exp_fl = ROOM_FLOOR[name]
                        cur_fl = norm_floor(pose.get("floor"))
                        if cur_fl in ("L0", "L1") and cur_fl != exp_fl:
                            ok_v, why = False, "「%s」在 %s 层（公寓内），当前在 %s 层（街道），这里不是%s" % (
                                name, exp_fl, cur_fl, name)
                    if ok_v and self.honest and name in ROOM_LABELS:
                        # R9.17: a room label must match the room the robot is
                        # actually in.  run26 task step 1: the model noted 厨房
                        # while standing in the 电梯厅 (already labelled 电梯厅
                        # by the 电梯口 landmark); honest mode accepted it and
                        # go_to(厨房) completed on the spot.  Only reject when
                        # the current room's label is trustworthy (its
                        # supporting landmark is within 3 m), so a stale
                        # far-away label can still be corrected by a new note.
                        try:
                            self.hm.update_rooms()
                        except Exception:
                            pass
                        cur_room = self.hm.room_at(pose["floor"], pose["x"], pose["z"])
                        if cur_room is not None:
                            cur_lbl = str(cur_room.get("label") or "")
                            if cur_lbl and cur_lbl not in ("房间", "未知", name):
                                sup_name = "电梯口" if cur_lbl == "电梯厅" else cur_lbl
                                sup_lm = self.hm.find_landmark(sup_name, floor=pose["floor"])
                                d_sup = (math.hypot(float(sup_lm["x"]) - float(pose["x"]),
                                                    float(sup_lm["z"]) - float(pose["z"]))
                                         if sup_lm is not None else 99.0)
                                if d_sup <= 3.0:
                                    ok_v, why = False, (
                                        "当前在「%s」（%s，%s 距这里 %.1fm），不是「%s」；"
                                        "房间标签要和所在房间一致，到真正的%s再 note" % (
                                            cur_lbl, cur_room.get("id"), sup_name, d_sup,
                                            name, name))
                    if ok_v and self.honest:
                        if name == "电梯口":
                            bad = self.hm.find_bad_landmark("电梯口", pose["floor"],
                                                            pose["x"], pose["z"], radius=1.2)
                            if bad is not None:
                                ok_v, why = False, "这个位置之前验证过不是电梯口（没有电梯门）"
                        if ok_v and self._last_note_name == name and self._last_note_xy is not None:
                            if math.hypot(float(pose["x"]) - self._last_note_xy[0],
                                          float(pose["z"]) - self._last_note_xy[1]) < 0.35:
                                ok_v, why = False, "原地重复（同一位置已记过「%s」）" % name
                    det = None
                    pending_why = ""
                    if ok_v and self.honest and name in ("厨余垃圾袋", "绿色厨余桶"):
                        # R9 honest mode: the object landmark is only recorded
                        # when the robot's own camera detector actually sees the
                        # object (FOV/range gated); a bare model guess from
                        # somewhere else must not create a phantom object.
                        det_name = "Food waste bag" if name == "厨余垃圾袋" else "foodBin"
                        try:
                            det = self.robot.object_pose(det_name)
                        except Exception:
                            det = None
                        if not det or norm_floor(det.get("floor")) != pose["floor"]:
                            ok_v, why = False, "检测器当前没看到「%s」（只记亲眼检测到的物体）" % name
                            pending_why = why
                    if not ok_v:
                        self.qa["rejected"] += 1
                        self._note_reject = {"name": name, "why": why, "step": stp}
                        entry["note_rejected"] = {"text": raw_text[:60], "name": name, "why": why}
                        self.qa["log"].append({"step": stp, "text": raw_text[:60], "name": name,
                                               "accepted": False, "why": why})
                        self.log("   [视觉标注] note 「%s」→ 与当前位姿不符（%s）→ 不记地标" % (name, why))
                        if pending_why:
                            # R9.13: keep the sighting as an UNCONFIRMED guess so
                            # the brief can point the robot back / closer; the
                            # landmark itself is still only created by a
                            # detector-confirmed note.
                            try:
                                pg = self.hm.note_pending(name, pose["floor"], pose["x"], pose["z"],
                                                          yaw_deg=pose.get("yawDeg"), desc=desc,
                                                          step=stp, why=pending_why)
                                entry["pending_note"] = {"name": pg["name"], "floor": pg["floor"],
                                                         "x": pg["x"], "z": pg["z"]}
                                self.log("   [视觉标注] note 「%s」→ 记为待确认猜测 (%.2f, %.2f)（靠近后检测器看到时再 note 确认）" % (
                                    name, float(pg["x"]), float(pg["z"])))
                            except Exception as e:
                                self.log("   [视觉标注] note_pending 失败: %r" % (e,))
                    else:
                        try:
                            lm_name = name
                            if name == "电梯口" and not self.honest and pose["floor"] == "street":
                                lm_name = "1F电梯口"
                            lm_x, lm_z = pose["x"], pose["z"]
                            lm_src = "model_vision"
                            if det is not None:
                                lm_x, lm_z = float(det["x"]), float(det["z"])
                                lm_src = "model_vision+detector"
                            lm = self.hm.note_landmark(lm_name, pose["floor"], lm_x, lm_z,
                                                       yaw_deg=pose["yawDeg"], desc=desc,
                                                       source=lm_src, step=stp)
                            try:
                                self.hm.clear_pending(lm["name"], pose["floor"])
                            except Exception:
                                pass
                            entry["landmark"] = {"name": lm["name"], "floor": lm["floor"],
                                                 "x": lm["x"], "z": lm["z"], "category": lm.get("category"),
                                                 "desc": lm.get("desc"), "observations": lm.get("observations")}
                            self.notes.append(entry["landmark"])
                            self.qa["accepted"] += 1
                            self._last_note_step = stp
                            self._last_note_name = lm["name"]
                            self._last_note_xy = (float(pose["x"]), float(pose["z"]))
                            self.qa["log"].append({"step": stp, "text": raw_text[:60], "name": name,
                                                   "accepted": True, "why": why})
                            self.log("   [地标] note 「%s」→ %s (%.2f, %.2f) [%s]（%s）%s" % (
                                lm["name"], lm["floor"], lm["x"], lm["z"], lm.get("category"), why,
                                ("：" + desc) if desc else ""))
                        except Exception as e:
                            entry["landmark_error"] = repr(e)
            out.append(entry)
        return out

    def handle_context(self, es, cached=None):
        req = es.get("context_req") or {}
        try:
            seq = int(req.get("seq") or 0)
        except Exception:
            seq = 0
        if not seq or seq <= self.served_seq:
            return None
        self.served_seq = seq
        # R12: the sidecar asks for the brief right before deciding step N+1 and
        # sends `step` = N (the step just executed).  If the supervisor has not
        # processed that step record yet, the brief would describe the pose
        # BEFORE the action → the model acts on a stale pose.  Track it.
        try:
            req_step = int(req.get("step") or 0)
        except Exception:
            req_step = 0
        if req_step and req_step != self.last_step:
            self.ctx_stale = int(getattr(self, "ctx_stale", 0)) + 1
            self.log("   [简报] 收到 seq=%s 请求时监督器只处理到第 %s 步（请求 step=%s）→ 简报可能滞后" % (
                seq, self.last_step, req_step))
        if cached is None:
            # R12: the proactive push (no seq) happened right after the step;
            # the sidecar's pull request usually arrives in a later serve()
            # iteration.  Reuse that pushed brief as long as no newer step was
            # processed since (same last_step) — avoids a second refresh()/
            # brief() (which lost one-shot reminders and blew the 1.5 s pull).
            lp = getattr(self, "_last_push", None)
            if lp and lp.get("text") and lp.get("step") == self.last_step \
                    and time.time() - float(lp.get("t") or 0.0) < 60.0:
                cached = lp
        if cached and cached.get("text"):
            # R12 P0: the brief was already built + pushed proactively right
            # after the step; reuse it instead of recomputing (avoids a second
            # refresh()/brief() and the frontier double-count).
            text = cached["text"]
            pose = cached["pose"]
        else:
            tel, pose = self.refresh(step=None)
            if not tel:
                return None
            text = self.brief(tel, pose, step=req.get("step"))
        try:
            with open(str(BUILD / ("briefs_%s.log" % ("honest" if self.honest else "sim"))),
                      "a", encoding="utf-8") as f:
                f.write("\n===== seq=%s step=%s @ %s (%.2f, %.2f) yaw=%.0f =====\n%s\n" % (
                    seq, req.get("step"), pose["floor"], pose["x"], pose["z"],
                    pose["yawDeg"], text))
        except Exception:
            pass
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
        self._last_push = {"text": text, "pose": pose, "step": self.last_step, "t": time.time()}
        try:
            demo.post("/live/session/context", {"text": text}, timeout=8, base=ENGINE)
        except Exception:
            pass
        return len(text)

    def _push_brief(self):
        """R12 P0: push the brief proactively right after a step (no seq).

        Honest mode: refresh() + brief() takes longer than the sidecar's 1.5 s
        pull timeout (run8: 135/203 context_request timeouts), so the model
        kept running on a stale brief.  Pushing the brief as soon as the step
        record arrives means the sidecar's `_robot_context` is already fresh
        when it asks; the pull handshake then only has to ack the seq.
        Reuses the telemetry/pose just refreshed by handle_steps().
        """
        tel, pose = self.last_tel, self.last_pose
        if not tel or not pose:
            return None
        text = self.brief(tel, pose)
        cached = {"text": text, "pose": pose, "step": self.last_step, "t": time.time()}
        self._last_push = cached
        try:
            demo.post("/live/session/context", {"text": text}, timeout=8, base=ENGINE)
        except Exception:
            pass
        return cached

    def serve(self):
        es = self.engine_state()
        step_recs = self.handle_steps(es)
        cached = None
        if step_recs:
            try:
                cached = self._push_brief()
            except Exception:
                cached = None
        ctx_rec = self.handle_context(es, cached=cached)
        if not step_recs and not ctx_rec:
            # R12: keep the scan-matching odometry current between steps so a
            # whole action's samples never pile up and block refresh() past the
            # sidecar's context pull timeout (run9: 162/202 timeouts → the
            # model acted on a 2-step-stale brief and oscillated).
            try:
                self.robot.poll()
            except Exception:
                pass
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

    def _explore_targets_done(self, sup, pose=None):
        """R9.13/R9.14: task-driven exploration — stop the explore phase once
        the targets relevant to the CURRENT floor are recorded AND the lift
        has been verified by an actual ride.

        run24: 厨房 / 厨余垃圾袋 / 电梯口 were all recorded by explore step 22,
        but the phase kept sweeping L1 for 58 more steps (and never found the
        bin); the task phase then started on L1 and had to come back.  A bare
        model-vision `电梯口` note is often at the wrong spot (run24 step 22
        noted it at (-1.69,-1.77); only the ride at step 50 re-anchored it to
        the real car at (-1.87,-6.45)), so the lift must be ride-verified
        before the explore phase hands over to the task phase.

        R9.14: floor-aware.  run25: explore rode to L1 at step 10 before
        厨房/厨余垃圾袋 were noted on L0, found 绿色厨余桶 on L1 at step 16 and
        then kept sweeping L1 to max_steps because the L0 targets were still
        missing.  On the start floor the targets are the apartment targets
        (everything except 绿色厨余桶); on any other floor they are 绿色厨余桶 +
        电梯口.  Once the current floor has nothing left to find, hand over to
        the task phase — the task agent's cross-floor fallback (R9.14) sends
        the robot back to the floor where the next target lives.
        """
        try:
            targets = list(sup.targets or [])
            if not targets:
                return False
            fl = norm_floor((pose or {}).get("floor") or sup.start_floor)
            if fl == norm_floor(sup.start_floor):
                want = [t for t in targets if t != "绿色厨余桶"]
            else:
                want = ["绿色厨余桶", "电梯口"]
            if not want:
                return False
            for t in want:
                lm = sup.hm.find_landmark(t, floor=fl)
                if lm is None:
                    return False
                if t == "电梯口" and str(lm.get("source") or "") != "elevator_ride":
                    return False
            return True
        except Exception:
            return False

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
            done_by_tel = False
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
                        fl = t.get("level") or ""
                        fl_label = (self.sup.hm.floors[fl].label
                                    if fl in self.sup.hm.floors else fl)
                        tel_s = "(%.2f, %.2f) yaw=%+.0f° %s%s" % (
                            t.get("x", 0), t.get("z", 0), t.get("yawDeg", 0), fl_label,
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

                # task completion reported by the robot telemetry (sim: task
                # state; real robot: bridge `done`/`task_done`): stop the phase
                # as soon as the robot reports the task is complete, instead of
                # letting the model wander until max_steps (run 6: the bag was
                # binned at step 54 but the phase ran on to step 70).
                if sup.last_tel and sup.last_tel.get("done"):
                    done_by_tel = True
                    break
                if key == "explore" and self._explore_targets_done(sup, pose=sup.last_pose):
                    pending_abort = "targets_found"
                    self.log("   [探索] 本层任务所需地标已全部记录且电梯已乘梯验证 → 提前结束探索，进入任务阶段")
                    break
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
            if done_by_tel:
                outcome = "done"
                summary = str((sup.last_tel or {}).get("toast") or "任务完成（遥测 done=True）")
                last_err = ""
            elif pending_abort:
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
            if done_by_tel:
                pass  # outcome/summary already set from telemetry
            elif str(last_act.get("action")) == "done" and (last.get("task_id") == sup.cur_tid or last.get("task_id") is None):
                tel_now = sup.last_tel or {}
                tel_done = bool(tel_now.get("done")) or bool((tel_now.get("item") or {}).get("binned"))
                if sup.honest and not tel_done:
                    # R9.18: robot mode accepts the model's `done` without a model
                    # audit (the supervisor is supposed to verify the world state).
                    # demo fast run: the model claimed done at L1 (-1.97,2.91) while
                    # still holding the bag 5.5 m from the bin -> do not end the
                    # phase; retry with the continuation instruction.
                    outcome = "false_done"
                    summary = str(last_act.get("summary") or "")
                    last_err = "模型输出 done 但遥测未完成（held=%s binned=%s level=%s）" % (
                        tel_now.get("held") or [], (tel_now.get("item") or {}).get("binned"),
                        tel_now.get("level"))
                    self.log("   [监督器] %s → 不结束任务，继续第 %d 次尝试" % (last_err, attempt + 1))
                else:
                    outcome = "done"
                    summary = str(last_act.get("summary") or "")
                    last_err = ""
            elif stopped_reason in ("max_steps", "timeout", "targets_found"):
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
            if outcome in ("max_steps", "timeout", "targets_found"):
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
# Chrome processes (profile under mini_code_omni\build\omni\ or the
# xiaozhou-tools clone layout mini-code-omni\build\omni\). Never touches any
# other Chrome the user may have open.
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
        low = cmd.lower()
        if pid.strip().isdigit() and ("mini_code_omni\\build\\omni\\" in low
                                      or "mini-code-omni\\build\\omni\\" in low):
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
def start_session(headless, out_log, robot_url=None):
    try:
        demo.post("/api/omni/session/stop", {})
    except Exception:
        pass
    if robot_url:
        # Real robot: the engine's RobotStream pulls camera frames from the
        # robot bridge and dispatches hold/key/note/wait/done to it.
        body = {"robot": True, "robot_url": robot_url, "fps": 8, "max_side": 896,
                "grid": False, "jpeg_quality": 62,
                "history_frames": 0, "recent_steps": 4, "max_tokens": 32,
                "frame_tokens": 448, "post_settle_s": 0.0, "fresh_timeout_s": 3.5}
    else:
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
    honest = "--honest" in args
    odom_noise = 0.0
    if "--odom-noise" in args:
        odom_noise = float(args[args.index("--odom-noise") + 1])
    detect_noise = 0.0
    if "--detect-noise" in args:
        detect_noise = float(args[args.index("--detect-noise") + 1])
    detect_max_dist = 5.0
    if "--detect-max-dist" in args:
        detect_max_dist = float(args[args.index("--detect-max-dist") + 1])
    detect_half_fov = 40.0
    if "--detect-half-fov" in args:
        detect_half_fov = float(args[args.index("--detect-half-fov") + 1])
    load_mem = None
    if "--load-memory" in args:
        load_mem = args[args.index("--load-memory") + 1]
    fresh = "--fresh" in args          # R8/E5: explicit cold start (default when no --load-memory)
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
    qa_every = None
    if "--qa-every" in args:
        qa_every = int(args[args.index("--qa-every") + 1])
    qa_enabled = "--no-qa" not in args
    # Hardware backend: sim (CDP + __SIM__) | http (real robot / ROS2 bridge) | mock (offline JSON)
    backend_kind = "sim"
    if "--backend" in args:
        backend_kind = str(args[args.index("--backend") + 1]).strip().lower()
    robot_url = None
    if "--robot-url" in args:
        robot_url = args[args.index("--robot-url") + 1]
    mock_tel = None
    if "--mock-telemetry" in args:
        mock_tel = args[args.index("--mock-telemetry") + 1]
    map_config = None
    if "--map-config" in args:
        map_config = args[args.index("--map-config") + 1]
    skills_file = None
    if "--skills" in args:
        skills_file = args[args.index("--skills") + 1]
    gt_verify = None
    if "--no-gt-verify" in args:
        gt_verify = False
    elif "--gt-verify" in args:
        gt_verify = True
    # R10: task decomposition agent (per-subtask context from tool calls)
    use_agent = "--agent" in args
    # v6.1: the model operates the arm itself (no calibrated joint sequence)
    model_arm = "--model-arm" in args
    task_text = None
    if "--task" in args:
        task_text = args[args.index("--task") + 1]

    BUILD.mkdir(parents=True, exist_ok=True)
    log_path = BUILD / ("robot_run_%s%s.log" % (mode, "_honest" if honest else ""))
    log_f = open(log_path, "w", encoding="utf-8")
    try:
        (BUILD / ("briefs_%s.log" % ("honest" if honest else "sim"))).write_text("", encoding="utf-8")
    except Exception:
        pass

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
    if not start_session(headless, log, robot_url=(robot_url if backend_kind in ("http", "robot", "real") else None)):
        return 2
    if headless:
        atexit.register(cleanup_headless, "(atexit)")
    time.sleep(0.6)
    try:
        sim = make_backend(backend_kind, url=robot_url, mock_file=mock_tel,
                           honest=honest)
    except Exception as e:
        log("创建机器人后端失败: %r" % (e,))
        return 2
    if honest and backend_kind == "sim":
        try:
            sim.odom_noise = odom_noise
            sim.detect_noise = detect_noise
            sim.detect_max_dist = detect_max_dist
            sim.detect_half_fov = detect_half_fov
        except Exception:
            pass
    if backend_kind == "sim" and getattr(sim, "pg", None) is None:
        log("找不到 8787 仿真页")
        return 2
    if not sim.ready(60):
        log("机器人后端未就绪 (%s)" % backend_kind)
        return 2

    # fresh world, fresh memory (sim only; a real robot is never reset)
    if getattr(sim, "supports_reset", False):
        try:
            sim.reset()
        except Exception as e:
            log("resetWorld 失败: %r" % (e,))
        time.sleep(0.8)

    if honest:
        # R9: opaque floor ids L0/L1 + map bounds in the robot's odom frame
        configure_floors(HONEST_FLOORS, HONEST_ALIASES, replace=True)
        log("[地图] honest 模式：楼层=%s（机器人 odom 帧，起点 (0,0,0)，yaw 0=初始朝向）" % (
            "、".join(HONEST_FLOORS.keys())))
    if map_config:
        try:
            cfg = json.loads(Path(map_config).read_text(encoding="utf-8"))
            configure_floors(cfg.get("floors") or {}, cfg.get("aliases") or {})
            log("[地图] 载入楼层配置 %s：%s" % (map_config, "、".join((cfg.get("floors") or {}).keys())))
        except Exception as e:
            log("载入地图配置失败: %r" % (e,))
    if load_mem and not fresh:
        hm = HomeMap.load(load_mem)
        log("[记忆] 载入 %s（地标 %d 个，房间 %d 个，扫描 %s 次）" % (
            load_mem, len(hm.landmarks), len(hm.rooms), hm.meta.get("scans_integrated")))
    else:
        hm = HomeMap(None)
        if fresh:
            log("[记忆] --fresh 冷启动：空记忆（无户型图/无历史地图，靠探索自建）")
    mem_path = str(BUILD / ("robot_memory_%s%s.json" % (mode, "_honest" if honest else "")))
    hm.path = mem_path
    if honest and gt_verify is None:
        gt_verify = False
    sup = Supervisor(sim, hm, log, gt_verify=gt_verify)
    if honest and not skills_file:
        sup.skills = dict(SKILLS_HONEST)
    if skills_file:
        try:
            sk = json.loads(Path(skills_file).read_text(encoding="utf-8"))
            if isinstance(sk, dict) and sk:
                sup.skills = sk
                log("[技能] 载入机器人技能配置 %s：%s" % (skills_file, "、".join(sk.keys())))
        except Exception as e:
            log("载入技能配置失败: %r" % (e,))
    log("[后端] %s · honest=%s · 真值校验=%s · 硬件无关监督器（仅用遥测/雷达/关节/夹爪/升降）" % (
        backend_kind, "开" if honest else "关", "开" if sup.gt_verify else "关"))
    if use_agent:
        sup.agent = TaskAgent(hm, skills=sup.skills, log=log,
                              start_floor=("L0" if honest else None))
        log("[任务agent] 已启用（R10）：任务=%s" % (task_text or "（默认 TASK 02 描述）"))
    sup.qa_enabled = qa_enabled
    if qa_every is not None:
        sup.qa_every = qa_every
    sup.model_arm = bool(model_arm)
    if sup.model_arm:
        log("[机械臂] --model-arm：夹取/收臂/投放的机械臂动作全部由模型用 key/hold 自己闭环操作（只给目标点/本体反馈/操作手册）")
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
        if key == "task" and sup.agent is not None:
            tt = task_text or "去厨房拿厨余垃圾袋丢进绿色厨余桶"
            sup.agent.start(tt)
            if sup.model_arm:
                PHASES["task"]["instructions"] = [AGENT_TASK_INSTRUCTION_ARM % tt, AGENT_TASK_CONTINUE_ARM]
            else:
                PHASES["task"]["instructions"] = [AGENT_TASK_INSTRUCTION % tt, AGENT_TASK_CONTINUE]
        ph = runner.run_phase(key, PHASES[key])
        phases_run.append(ph)
        try:
            hm.update_rooms()
            hm.save(mem_path)
        except Exception as e:
            log("保存记忆失败: %r" % (e,))
        log("[记忆] 已保存 %s（%.1f KB）· 房间 %d 个 · 拓扑边 %d 条" % (
            mem_path, os.path.getsize(mem_path) / 1024.0, len(hm.rooms), len(hm.topology)))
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
    try:
        hm.update_rooms()
    except Exception as e:
        log("房间分割失败: %r" % (e,))
    hm.save(mem_path)
    map_ascii = {}
    for fname, g in hm.floors.items():
        if g.stats()["free_cells"]:
            map_ascii[fname] = g.ascii_map(cell=0.4, robot=(
                float(sup.last_pose["x"]), float(sup.last_pose["z"]), float(sup.last_pose["yawDeg"]))
                if sup.last_pose and sup.last_pose["floor"] == fname else None)
    if not out_path:
        out_path = EVID / ("evidence_v6_robot_%s%s.json" % (mode, "_honest" if honest else ""))
    EVID.mkdir(parents=True, exist_ok=True)
    ev = {
        "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "mode": mode,
        "honest": bool(honest),
        "backend": {"kind": backend_kind,
                    "honest": bool(honest),
                    "supports_ground_truth": bool(getattr(sim, "supports_ground_truth", False)),
                    "gt_verify": bool(sup.gt_verify),
                    "odom_frame": ("robot-centric: origin at start pose, yaw 0 = initial heading; "
                                   "pose integrated from wheel odometer + gyro; floor ids L0/L1"
                                   if honest else "sim world frame (legacy)"),
                    "sensors": (["camera frames (engine)", "wheel odometer", "gyro yaw-rate",
                                 "2D lidar ranges (relative)", "floor id L0/L1",
                                 "proprioception (lift/gripper/joints/held/tilt/pan)",
                                 "FOV/range-gated object detector"]
                                if honest else ["sim telemetry (pose/scan/joints/gripper/lift/held)"]),
                    "hardware_agnostic": "supervisor core only uses RobotBackend telemetry (pose/lidar/joints/gripper/lift/held); no __SIM__ in the control loop"},
        "pipeline": "omni_robot_7501.py (supervisor: RobotBackend telemetry + 2D lidar → HomeMap; backend=%s) ↔ 7501 → 9022 engine → %s → gpu8 sidecar:9012 (robot autonomy mode, context pull) → vLLM (%s)" % (
            backend_kind, ("robot bridge " + str(robot_url)) if backend_kind in ("http", "robot", "real") else "isolated Chrome CDP:9333",
            os.environ.get("OMNI_MODEL_NOTE", "qwen3.8-flash-next @ gpu8:9007 (Qwen3.8-Flash-Next-W4A16-AutoRound, TP4xPP2+EP, MTP, enable_thinking=false)")),
        "autonomy": "non-verbatim: instruction = task description only; model sees FPV frame + spatial-memory brief and emits hold/key/note/wait/done itself",
        "model_arm": bool(sup.model_arm),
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
                       "model_arm": bool(sup.model_arm),
                       "arm_log": (sup.arm_log[-60:] if sup.model_arm else []),
                       "notes": sup.notes,
                       "qa": sup.qa,
                       "agent": (sup.agent.summary() if sup.agent is not None else None),
                       "skills": {"names": sorted((sup.skills or {}).keys()),
                                  "log": sup.skill_log},
                       "brief_chars_last": len(sup.last_brief or ""),
                       "context_requests_served": sup.served_seq,
                       "context_stale": sup.ctx_stale},
        "stats": (st7501 or {}).get("stats") or {},
        "records": runner.all_records,
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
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
    # R8: readable floor-plan SVG (rooms / landmarks / trajectory / robot)
    try:
        svg_path = out_path.with_suffix(".svg")
        hm.export_svg(str(svg_path), pose=sup.last_pose)
        log("平面图 SVG: %s" % svg_path)
    except Exception as e:
        log("导出 SVG 失败: %r" % (e,))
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
