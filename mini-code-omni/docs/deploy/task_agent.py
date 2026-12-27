# -*- coding: utf-8 -*-
"""R10: task decomposition agent + tool-based subtask context (task_agent.py).

A natural-language task is parsed into an ordered list of subtasks
(``go_to`` / ``find_object`` / ``pick`` / ``ride_elevator`` / ``drop``).
Every subtask is executed with its OWN compact context: the agent calls a
small tool set against the robot's spatial memory (``HomeMap``) and the live
telemetry, and only the information relevant to the current subtask is put
into the prompt.  The main context keeps just a one-line progress summary.

The agent never drives the robot: like the supervisor it only produces text
hints for the model, which still emits every action itself (hold/key/note/
wait/done).  Tools return compressed dicts / short strings so the caller can
expand only what it needs.

Tools (G2):
    list_rooms()            rooms with id / floor / label / area / landmarks
    where_am_i(pose)        current floor / room / pose
    route_to(pose, target)  A* route (legs + text) to a landmark / room / (x,z)
    describe_room(room_id)  landmarks / views / neighbours of one room
    find_object(name, pose) remembered object landmark (+ distance/bearing)
    pick(obj) / drop(obj)   calibrated skill profile for the object
    ride_elevator(pose)     elevator landmark + floor-change hint

CLI (offline self-test on a saved memory JSON):
    python -X utf8 task_agent.py --memory robot_memory.json --task "去厨房拿厨余垃圾袋丢掉"
"""
from __future__ import annotations

import argparse
import json
import math
import re
import sys
import time
from typing import Any

HERE = __import__("os").path.dirname(__import__("os").path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from spatial_memory import (  # noqa: E402
    HomeMap, norm_floor, bearing_deg, relative_word, wrap_deg, legs_hint,
)

# ---------------------------------------------------------------------------
# vocabulary
# ---------------------------------------------------------------------------
PLACES = ["厨房", "客厅", "餐桌", "电梯口", "走廊", "绿色厨余桶", "厨余垃圾袋"]
OBJECTS = ["厨余垃圾袋", "绿色厨余桶"]
OBJECT_ALIASES = {
    "垃圾袋": "厨余垃圾袋", "厨余袋": "厨余垃圾袋", "厨余垃圾": "厨余垃圾袋",
    "湿垃圾": "厨余垃圾袋", "厨余": "厨余垃圾袋",
    "厨余桶": "绿色厨余桶", "垃圾桶": "绿色厨余桶", "绿色桶": "绿色厨余桶",
    "垃圾": "厨余垃圾袋",
}
PLACE_ALIASES = {
    "厨房": "厨房", "灶台": "厨房", "操作台": "厨房", "橱柜": "厨房",
    "客厅": "客厅", "沙发": "客厅",
    "餐桌": "餐桌", "餐厅": "餐桌", "桌子": "餐桌",
    "电梯口": "电梯口", "电梯": "电梯口", "电梯门": "电梯口", "电梯厅": "电梯口",
    "走廊": "走廊", "过道": "走廊",
    "绿色厨余桶": "绿色厨余桶", "厨余桶": "绿色厨余桶", "垃圾桶": "绿色厨余桶",
}

# floor on which each target is expected (used to decide whether a lift ride
# is needed; the memory's own landmark floor wins when it is known)
DEFAULT_FLOOR = {
    "厨房": "L0", "客厅": "L0", "餐桌": "L0", "厨余垃圾袋": "L0", "走廊": "L0",
    "电梯口": "L0", "绿色厨余桶": "L1",
}

_VERB_GO = r"(?:去|到|前往|走到|走到|回到|走到|抵达|进入|进)"
_VERB_PICK = r"(?:拿|夹|抓|取|捡|拾|夹起|拿起|抓起)"
_VERB_DROP = r"(?:丢|扔|投放|倒|放)"
_VERB_FIND = r"(?:找|寻找|找到|寻|搜)"
_VERB_RIDE = r"(?:乘|坐|搭|开进|进入)?"


def _match_any(text: str, table: dict[str, str]) -> list[tuple[int, str]]:
    """All (position, canonical) matches of alias words in text, longest first."""
    hits: list[tuple[int, str]] = []
    for alias in sorted(table.keys(), key=len, reverse=True):
        start = 0
        while True:
            i = text.find(alias, start)
            if i < 0:
                break
            hits.append((i, table[alias]))
            start = i + len(alias)
    hits.sort(key=lambda t: (t[0], -len(t[1])))
    return hits


class TaskAgent:
    """Task decomposition + per-subtask tool context (R10 / G1-G3)."""

    def __init__(self, hm: HomeMap, skills: dict[str, Any] | None = None,
                 log=None, start_floor: str | None = None):
        self.hm = hm
        self.skills = dict(skills or {})
        self.log = log or (lambda m: None)
        self.task_text = ""
        self.subtasks: list[dict[str, Any]] = []
        self.idx = 0
        self.started = False
        self.start_floor = norm_floor(start_floor) if start_floor else None
        self.tool_calls: list[dict[str, Any]] = []
        self.history: list[dict[str, Any]] = []
        # R9.10: sticky frontier target for the task-phase "target not known →
        # explore" hint (see _frontier_text)
        self._fr_target: tuple[float, float] | None = None
        self._fr_state: dict[str, Any] | None = None

    # ------------------------------------------------------------------ G1
    def parse(self, text: str) -> list[dict[str, Any]]:
        """Natural-language task → ordered subtask list.

        Recognised intents (Chinese):
          go_to(place)     去/到/前往 <place>
          find_object(obj) 找/寻找 <object>
          pick(obj)        拿/夹/抓/取 <object>
          drop(obj)        丢/扔/投放/倒 <object>
          ride_elevator    乘/坐电梯、下楼、换层
        Implied steps are inserted: a pick needs the object located first
        (find_object), and a drop on another floor needs go_to(电梯口) +
        ride_elevator + go_to(bin) before the drop itself.
        """
        t = re.sub(r"\s+", "", str(text or ""))
        raw: list[dict[str, Any]] = []
        # 1) explicit elevator intent
        for m in re.finditer(r"(?:乘|坐|搭)?电梯|下楼|上楼|换层|下到1[fF]|到1[fF]|到一楼|下一层", t):
            raw.append({"pos": m.start(), "kind": "ride_elevator", "target": None})
        # 2) verb + target patterns (scan left to right, longest target first)
        targets = sorted(set(list(PLACE_ALIASES.keys()) + list(OBJECT_ALIASES.keys())),
                         key=len, reverse=True)
        tgt_re = "|".join(re.escape(x) for x in targets)
        for m in re.finditer(r"(%s)(?:起|掉|进|入|到|了|一下)?(%s)" % (
                _VERB_GO + "|" + _VERB_PICK + "|" + _VERB_DROP + "|" + _VERB_FIND, tgt_re), t):
            verb, word = m.group(1), m.group(2)
            canon = PLACE_ALIASES.get(word) or OBJECT_ALIASES.get(word) or word
            if re.match(_VERB_GO, verb):
                raw.append({"pos": m.start(), "kind": "go_to", "target": canon})
            elif re.match(_VERB_PICK, verb):
                raw.append({"pos": m.start(), "kind": "pick", "target": canon})
            elif re.match(_VERB_DROP, verb):
                raw.append({"pos": m.start(), "kind": "drop", "target": "绿色厨余桶"})
            elif re.match(_VERB_FIND, verb):
                raw.append({"pos": m.start(), "kind": "find_object", "target": canon})
        # 3) bare "丢掉/扔了/倒掉" without an explicit object
        if not any(r["kind"] == "drop" for r in raw) and re.search(r"丢|扔|倒掉|投放", t):
            raw.append({"pos": len(t), "kind": "drop", "target": "绿色厨余桶"})
        # 3b) "把 <object> 扔/丢/放进 <place>" (把-construction): the object is
        #     picked up first even though no pick verb precedes it.
        for m in re.finditer(r"把(%s)" % tgt_re, t):
            word = m.group(1)
            canon = OBJECT_ALIASES.get(word) or PLACE_ALIASES.get(word) or word
            if canon in OBJECTS and not any(
                    r["kind"] == "pick" and r["target"] == canon for r in raw):
                raw.append({"pos": m.start(), "kind": "pick", "target": canon})
        # 4) bare object mention after a pick/drop verb already handled; dedupe
        raw.sort(key=lambda r: r["pos"])
        seen: set[tuple[str, Any]] = set()
        intents: list[dict[str, Any]] = []
        for r in raw:
            key = (r["kind"], r["target"])
            if key in seen:
                continue
            seen.add(key)
            intents.append(r)
        if not intents:
            return []
        # 5) expand implied steps
        subs: list[dict[str, Any]] = []
        for it in intents:
            kind, target = it["kind"], it["target"]
            if kind == "go_to":
                subs.append({"kind": "go_to", "target": target})
            elif kind == "find_object":
                subs.append({"kind": "find_object", "target": target})
            elif kind == "pick":
                if not any(s["kind"] == "find_object" and s["target"] == target for s in subs):
                    subs.append({"kind": "find_object", "target": target})
                subs.append({"kind": "pick", "target": target})
            elif kind == "ride_elevator":
                subs.append({"kind": "ride_elevator", "target": None})
            elif kind == "drop":
                bin_name = target or "绿色厨余桶"
                cur_fl = self._expected_floor(subs)
                bin_fl = self._floor_of(bin_name)
                if cur_fl and bin_fl and cur_fl != bin_fl:
                    if not any(s["kind"] == "go_to" and s["target"] == "电梯口" for s in subs):
                        subs.append({"kind": "go_to", "target": "电梯口"})
                    if not any(s["kind"] == "ride_elevator" for s in subs):
                        subs.append({"kind": "ride_elevator", "target": bin_fl})
                if not any(s["kind"] == "go_to" and s["target"] == bin_name for s in subs):
                    subs.append({"kind": "go_to", "target": bin_name})
                subs.append({"kind": "drop", "target": bin_name})
        for i, s in enumerate(subs):
            s["id"] = i + 1
            s["status"] = "pending"
        return subs

    def _floor_of(self, target: str | None) -> str | None:
        if not target:
            return None
        lm = self.hm.find_landmark(target)
        if lm is not None:
            return norm_floor(lm.get("floor"))
        r = next((r for r in self.hm.rooms if r.get("label") == target), None)
        if r is not None:
            return norm_floor(r.get("floor"))
        return DEFAULT_FLOOR.get(target)

    def _expected_floor(self, subs: list[dict[str, Any]]) -> str | None:
        fl = self.start_floor
        for s in subs:
            if s["kind"] == "ride_elevator":
                fl = s.get("target") or ("L1" if fl == "L0" else "L0")
            elif s["kind"] in ("go_to", "find_object", "pick", "drop"):
                f = self._floor_of(s.get("target"))
                if f:
                    fl = f
        return fl

    def start(self, text: str) -> list[dict[str, Any]]:
        self.task_text = str(text or "")
        self.subtasks = self.parse(self.task_text)
        self.idx = 0
        self.started = bool(self.subtasks)
        self.history = []
        self._fr_target = None
        self._fr_state = None
        self.log("[任务agent] 解析任务「%s」→ %d 个子任务：%s" % (
            self.task_text[:40], len(self.subtasks),
            " → ".join(self.sub_label(s) for s in self.subtasks)))
        return self.subtasks

    # ------------------------------------------------------------------ G2 tools
    def _log_tool(self, name: str, args: dict[str, Any], out: Any) -> Any:
        self.tool_calls.append({"tool": name, "args": args,
                                "out": (str(out)[:160] if out is not None else None)})
        if len(self.tool_calls) > 200:
            self.tool_calls = self.tool_calls[-200:]
        return out

    def tool_list_rooms(self) -> list[dict[str, Any]]:
        out = [{"id": r["id"], "floor": r["floor"], "label": r.get("label") or "房间",
                "area_m2": r.get("area_m2"), "landmarks": list(r.get("landmarks") or []),
                "neighbors": list(r.get("neighbors") or [])} for r in self.hm.rooms]
        return self._log_tool("list_rooms", {}, out)

    def tool_where_am_i(self, pose: dict[str, Any]) -> dict[str, Any]:
        fl = norm_floor(pose.get("floor"))
        r = self.hm.room_at(fl, float(pose["x"]), float(pose["z"]))
        out = {"floor": fl, "x": round(float(pose["x"]), 2), "z": round(float(pose["z"]), 2),
               "yawDeg": round(float(pose.get("yawDeg") or 0.0), 1),
               "room": (r["id"] if r else None),
               "room_label": (r.get("label") if r else None)}
        return self._log_tool("where_am_i", {"floor": fl}, out)

    def tool_route_to(self, pose: dict[str, Any], target: Any) -> dict[str, Any]:
        r = self.hm.route(pose, target)
        if not r.get("found") or not r.get("routable"):
            r2 = self.hm.route(pose, target, allow_unknown=True)
            if r2.get("found") and r2.get("routable"):
                r = r2
        out = {"found": bool(r.get("found")), "routable": bool(r.get("routable")),
               "name": r.get("name"), "distance_m": r.get("distance_m"),
               "text": r.get("text"), "via_unknown": bool(r.get("via_unknown")),
               "legs": r.get("legs") or []}
        return self._log_tool("route_to", {"target": str(target)}, out)

    def tool_describe_room(self, room_id: str) -> dict[str, Any] | None:
        r = next((x for x in self.hm.rooms if x.get("id") == room_id), None)
        if r is None:
            return self._log_tool("describe_room", {"room": room_id}, None)
        out = {"id": r["id"], "floor": r["floor"], "label": r.get("label") or "房间",
               "area_m2": r.get("area_m2"), "centroid": r.get("centroid"),
               "landmarks": list(r.get("landmarks") or []),
               "views": len(r.get("views") or []),
               "neighbors": list(r.get("neighbors") or [])}
        return self._log_tool("describe_room", {"room": room_id}, out)

    def tool_find_object(self, name: str, pose: dict[str, Any] | None = None) -> dict[str, Any] | None:
        lm = self.hm.find_landmark(name)
        if lm is None:
            return self._log_tool("find_object", {"name": name}, None)
        out: dict[str, Any] = {"name": lm["name"], "floor": lm["floor"],
                               "x": lm["x"], "z": lm["z"], "source": lm.get("source")}
        if pose is not None and norm_floor(pose.get("floor")) == norm_floor(lm.get("floor")):
            d, rel = bearing_deg(pose, lm["x"], lm["z"])
            out["dist_m"] = round(d, 2)
            out["rel_deg"] = round(rel, 1)
        return self._log_tool("find_object", {"name": name}, out)

    def tool_pick(self, obj: str = "厨余垃圾袋") -> dict[str, Any] | None:
        sk = (self.skills or {}).get("pick")
        if not sk:
            return self._log_tool("pick", {"obj": obj}, None)
        out = {"skill": "pick", "object": sk.get("object"), "floor": sk.get("floor"),
               "offset": sk.get("offset"), "yaw": sk.get("yaw"),
               "steps": len(sk.get("actions") or [])}
        return self._log_tool("pick", {"obj": obj}, out)

    def tool_drop(self, obj: str = "绿色厨余桶") -> dict[str, Any] | None:
        sk = (self.skills or {}).get("drop")
        if not sk:
            return self._log_tool("drop", {"obj": obj}, None)
        out = {"skill": "drop", "object": sk.get("object"), "floor": sk.get("floor"),
               "offset": sk.get("offset"), "yaw": sk.get("yaw"),
               "steps": len(sk.get("actions") or [])}
        return self._log_tool("drop", {"obj": obj}, out)

    def tool_ride_elevator(self, pose: dict[str, Any]) -> dict[str, Any]:
        fl = norm_floor(pose.get("floor"))
        lm = self.hm.find_landmark("电梯口", floor=fl)
        out = {"floor": fl, "landmark": None}
        if lm is not None:
            out["landmark"] = {"x": lm["x"], "z": lm["z"], "yaw": lm.get("yaw"),
                               "source": lm.get("source"),
                               "verified": str(lm.get("source") or "") == "elevator_ride"}
            d, rel = bearing_deg(pose, lm["x"], lm["z"])
            out["dist_m"] = round(d, 2)
            out["rel_deg"] = round(rel, 1)
        return self._log_tool("ride_elevator", {"floor": fl}, out)

    # R9.11: object landmarks are recorded at the object centre, which is
    # inside the object collider.  A go_to to such a landmark must route to the
    # skill's approach pose (landmark + offset), not to the centre: run22
    # routed go_to(绿色厨余桶) through the gaps between bins into the bin
    # interior and the robot was wedged against the bin for 40 steps.
    OBJECT_LANDMARK = {"Food waste bag": "厨余垃圾袋", "foodBin": "绿色厨余桶"}

    def _skill_for_landmark(self, target: Any) -> tuple[str | None, dict[str, Any] | None]:
        for name, sk in (self.skills or {}).items():
            if not isinstance(sk, dict):
                continue
            lm_name = sk.get("landmark") or self.OBJECT_LANDMARK.get(str(sk.get("object") or ""))
            if lm_name and str(lm_name) == str(target):
                return str(name), sk
        return None, None

    def _approach_pose(self, target: Any) -> dict[str, Any] | None:
        """Approach (skill) pose for an object landmark: landmark + skill offset."""
        name, sk = self._skill_for_landmark(target)
        if not sk:
            return None
        lm = self.hm.find_landmark(target)
        if lm is None:
            return None
        off = sk.get("offset") or [0.0, 0.0]
        try:
            ox, oz = float(off[0]), float(off[1])
        except Exception:
            ox, oz = 0.0, 0.0
        return {"x": float(lm["x"]) + ox, "z": float(lm["z"]) + oz,
                "yaw": float(sk.get("yaw") or 0.0), "skill": name,
                "floor": lm.get("floor")}

    def call(self, tool: str, **kw: Any) -> Any:
        """Dispatch a tool by name (for tests / external callers)."""
        fn = getattr(self, "tool_" + str(tool), None)
        if fn is None:
            raise KeyError("unknown tool: %s" % tool)
        return fn(**kw)

    # ------------------------------------------------------------------ G3 context
    def sub_label(self, s: dict[str, Any]) -> str:
        k = s.get("kind")
        t = s.get("target")
        if k == "go_to":
            return "去%s" % t
        if k == "find_object":
            return "找%s" % t
        if k == "pick":
            return "夹取%s" % t
        if k == "ride_elevator":
            return "乘电梯换层"
        if k == "drop":
            return "投放%s" % t
        return str(k)

    def current(self) -> dict[str, Any] | None:
        if not self.subtasks:
            return None
        return self.subtasks[min(self.idx, len(self.subtasks) - 1)]

    def progress(self) -> str:
        if not self.subtasks:
            return "任务：%s（未解析出子任务）" % (self.task_text[:40] or "无")
        parts = []
        for i, s in enumerate(self.subtasks):
            mark = "✓" if s["status"] == "done" else ("▶" if i == self.idx else "·")
            parts.append("%s%d.%s" % (mark, i + 1, self.sub_label(s)))
        return "任务进度 %d/%d：%s" % (min(self.idx + 1, len(self.subtasks)), len(self.subtasks),
                                      " ".join(parts))

    def context(self, pose: dict[str, Any], tel: dict[str, Any] | None = None,
                sup=None) -> str:
        """Compact context for the CURRENT subtask only (agent style)."""
        if not self.subtasks:
            return ""
        s = self.current()
        if s is None:
            return ""
        if s["status"] == "done":
            return self.progress() + "\n全部子任务已完成：输出 done 任务完成。"
        kind, target = s["kind"], s.get("target")
        here = self.tool_where_am_i(pose)
        lines = [self.progress()]
        where = "%s%s" % (here["floor"], ("「%s」" % here["room_label"]) if here.get("room_label") else "")
        if kind == "go_to":
            lines.append("【子任务 %d/%d】去「%s」｜现在在 %s (%.2f, %.2f)" % (
                self.idx + 1, len(self.subtasks), target, where, here["x"], here["z"]))
            cur_fl = norm_floor(pose.get("floor"))
            ap = self._approach_pose(target)
            r = None
            if ap is not None and norm_floor(ap.get("floor")) == cur_fl:
                # R9.11: route to the skill's approach pose (the object itself
                # is a collider; its centre is not walkable)
                r = self.tool_route_to(pose, (ap["x"], ap["z"]))
                if r.get("found") and r.get("routable"):
                    label = "夹取位" if ap.get("skill") == "pick" else "投放位"
                    lm = self.hm.find_landmark(target)
                    lines.append("「%s」在 (%.2f, %.2f)；%s在 (%.2f, %.2f) 朝 yaw %.0f°（物体本身是障碍，走到%s即可）：" % (
                        target, float(lm["x"]), float(lm["z"]), label,
                        ap["x"], ap["z"], ap["yaw"], label))
                    lines.append("路线（每步只做第一项、照抄毫秒）：" + str(r.get("text") or ""))
                    if r.get("via_unknown"):
                        lines.append("（目标还没完全探明，边走边扫）")
            if r is None or not (r.get("found") and r.get("routable")):
                r = self.tool_route_to(pose, target)
                if r.get("found") and r.get("routable"):
                    lines.append("路线（每步只做第一项、照抄毫秒）：" + str(r.get("text") or ""))
                    if r.get("via_unknown"):
                        lines.append("（目标还没完全探明，边走边扫）")
                else:
                    lm = self.hm.find_landmark(target)
                    lm_fl = norm_floor(lm.get("floor")) if lm is not None else None
                    if lm is not None and lm_fl and lm_fl != cur_fl:
                        # R12: the target is already known on another floor (run10:
                        # the robot started the task on L1 while 厨房 is on L0; the
                        # brief said "还没记到位置：先探索" and the model wandered on
                        # L1, noted a bogus 厨房 there and the agent marked go_to
                        # done).  Tell it to change floors instead.
                        lines.append("「%s」记在 %s 层，当前在 %s 层：先坐电梯换层。" % (
                            target, lm_fl, cur_fl))
                        if sup is not None:
                            try:
                                hint = sup._floor_change_hint(pose, lm_fl, target)
                            except Exception:
                                hint = []
                            if hint:
                                lines.extend(hint)
                    elif lm is not None and lm_fl == cur_fl:
                        # R9.11: the landmark IS remembered on this floor, but
                        # the map has no walkable path to it (entrance not yet
                        # explored / blocked).  run22 step 119 said "还没记到位置"
                        # although the bin was noted at (-7.02, 2.97).
                        lines.append("「%s」记在 (%.2f, %.2f)，但地图上还没有可通行路径（入口未探明或被挡）：先探索过去。%s" % (
                            target, float(lm["x"]), float(lm["z"]), self._frontier_text(pose)))
                    else:
                        pend = self._pending_text(pose, target)
                        if pend:
                            lines.append(pend)
                        else:
                            # R9.14: the landmark has never been recorded, but
                            # the task vocabulary knows which floor it belongs
                            # to (DEFAULT_FLOOR).  run25: explore ended on L1
                            # before 厨房/厨余垃圾袋 were noted on L0; the task
                            # phase said "还没记到位置：先探索" and the robot
                            # swept L1 for 120 steps.  If the target's default
                            # floor is not the current floor, tell the model to
                            # ride the lift first and search there.
                            tgt_fl = self._floor_of(target)
                            if tgt_fl and tgt_fl != cur_fl:
                                lines.append("「%s」还没记到位置（通常在 %s 层），当前在 %s 层：先坐电梯换层，到 %s 层再探索找它。" % (
                                    target, tgt_fl, cur_fl, tgt_fl))
                                if sup is not None:
                                    try:
                                        hint = sup._floor_change_hint(pose, tgt_fl, target)
                                    except Exception:
                                        hint = []
                                    if hint:
                                        lines.extend(hint)
                            else:
                                lines.append("「%s」还没记到位置：先探索。%s" % (
                                    target, self._frontier_text(pose)))
        elif kind == "find_object":
            lines.append("【子任务 %d/%d】找「%s」｜现在在 %s (%.2f, %.2f)" % (
                self.idx + 1, len(self.subtasks), target, where, here["x"], here["z"]))
            obj = self.tool_find_object(target, pose)
            if obj is not None:
                lines.append("「%s」已记在 %s (%.2f, %.2f)，距你 %.1fm %s：%s" % (
                    obj["name"], obj["floor"], obj["x"], obj["z"],
                    obj.get("dist_m", 0.0), relative_word(obj.get("rel_deg", 0.0)),
                    self._route_text(pose, target)))
                lm_fl = norm_floor(obj.get("floor"))
                cur_fl = norm_floor(pose.get("floor"))
                if lm_fl and lm_fl != cur_fl:
                    lines.append("「%s」在 %s 层，当前在 %s 层：先坐电梯换层。" % (target, lm_fl, cur_fl))
                    if sup is not None:
                        try:
                            hint = sup._floor_change_hint(pose, lm_fl, target)
                        except Exception:
                            hint = []
                        if hint:
                            lines.extend(hint)
            else:
                pend = self._pending_text(pose, target)
                if pend:
                    lines.append(pend)
                else:
                    # R9.14: same cross-floor fallback as go_to (see above).
                    cur_fl = norm_floor(pose.get("floor"))
                    tgt_fl = self._floor_of(target)
                    if tgt_fl and tgt_fl != cur_fl:
                        lines.append("「%s」还没记到位置（通常在 %s 层），当前在 %s 层：先坐电梯换层，到 %s 层再探索找它（看到就 note %s）。" % (
                            target, tgt_fl, cur_fl, tgt_fl, target))
                        if sup is not None:
                            try:
                                hint = sup._floor_change_hint(pose, tgt_fl, target)
                            except Exception:
                                hint = []
                            if hint:
                                lines.extend(hint)
                    else:
                        lines.append("还没记下「%s」的位置：先探索找它（看到就 note %s）。%s" % (
                            target, target, self._frontier_text(pose)))
        elif kind == "pick":
            lines.append("【子任务 %d/%d】夹取「%s」｜现在在 %s (%.2f, %.2f)" % (
                self.idx + 1, len(self.subtasks), target, where, here["x"], here["z"]))
            sk = self.tool_pick(target)
            if sup is not None:
                try:
                    hint = sup._skill_hint(tel or {}, pose)
                except Exception:
                    hint = []
                if hint:
                    lines.extend(hint)
            elif sk is not None:
                lines.append("夹取技能：%d 步（%s 层，偏移 %s，朝向 %.0f°）" % (
                    sk["steps"], sk.get("floor"), sk.get("offset"), float(sk.get("yaw") or 0)))
        elif kind == "ride_elevator":
            lines.append("【子任务 %d/%d】乘电梯换层｜现在在 %s (%.2f, %.2f)" % (
                self.idx + 1, len(self.subtasks), where, here["x"], here["z"]))
            ev = self.tool_ride_elevator(pose)
            if sup is not None:
                try:
                    tgt_fl = target or ("L1" if here["floor"] == "L0" else "L0")
                    hint = sup._floor_change_hint(pose, tgt_fl, "目标楼层")
                except Exception:
                    hint = []
                if hint:
                    lines.extend(hint)
            elif ev.get("landmark") is None:
                lines.append("还没记下电梯口：先探索找电梯门。%s" % self._frontier_text(pose))
            else:
                lm = ev["landmark"]
                lines.append("电梯口在 (%.2f, %.2f)，距你 %.1fm %s%s" % (
                    lm["x"], lm["z"], ev.get("dist_m", 0.0),
                    relative_word(ev.get("rel_deg", 0.0)),
                    "" if lm.get("verified") else "（还没乘梯验证）"))
        elif kind == "drop":
            lines.append("【子任务 %d/%d】投放「%s」｜现在在 %s (%.2f, %.2f)" % (
                self.idx + 1, len(self.subtasks), target, where, here["x"], here["z"]))
            sk = self.tool_drop(target)
            if sup is not None:
                try:
                    hint = sup._skill_hint(tel or {}, pose)
                except Exception:
                    hint = []
                if hint:
                    lines.extend(hint)
            elif sk is not None:
                lines.append("投放技能：%d 步（%s 层，偏移 %s，朝向 %.0f°）" % (
                    sk["steps"], sk.get("floor"), sk.get("offset"), float(sk.get("yaw") or 0)))
        # R9.5: the pick subtask is marked done as soon as the bag is in the
        # gripper (step 10/17), but the calibrated sequence still has the arm
        # stow steps (11-17).  run16: the agent moved to go_to(电梯口) and the
        # model drove off with the arm extended.  While the robot is still at
        # the pick pose, keep hinting the remaining stow steps.
        if kind != "pick" and sup is not None and (tel or {}).get("held"):
            try:
                sk = sup.skill or {}
                if sk.get("name") == "pick":
                    hint = sup._skill_hint(tel or {}, pose)
                    if hint:
                        if getattr(sup, "model_arm", False):
                            lines.append("（手里已夹住垃圾袋：先把机械臂收回搬运姿态再走——机械臂由你自己按键操作，按下面【收臂】简报收好）")
                        else:
                            lines.append("（手里已夹住垃圾袋：先把机械臂收好再走，照抄下面动作）")
                        lines.extend(hint)
            except Exception:
                pass
        return "\n".join(lines)

    def _pending_text(self, pose: dict[str, Any], target: Any) -> str:
        """R9.13: task-driven search from an UNCONFIRMED sighting.

        run24 step 73: the model noted `绿色厨余桶` from 6.0 m (just past the
        detector's 5 m gate) while facing west; the note was rejected and the
        robot had no record of the bin.  The pending note keeps that sighting:
        instead of sweeping the whole floor, route to a viewpoint 2.5 m ahead
        of the sighting along the heading the robot had when it saw it (the
        object was in front of the camera), so the detector can confirm it.
        Returns "" when there is no pending sighting on this floor.
        """
        try:
            fl = norm_floor(pose.get("floor"))
            pend = self.hm.find_pending(target, floor=fl)
            if pend is None:
                return ""
            px, pz = float(pose["x"]), float(pose["z"])
            sx, sz = float(pend["x"]), float(pend["z"])
            d = math.hypot(px - sx, pz - sz)
            yaw = pend.get("yaw")
            vx, vz = sx, sz
            if yaw is not None:
                yr = math.radians(float(yaw))
                vx = sx + 2.5 * math.sin(yr)
                vz = sz + 2.5 * math.cos(yr)
            lines = ["第 %s 步你说看到「%s」在 (%.2f, %.2f) 附近（当时检测器没看到，未确认）；现在距那里 %.1fm。"
                     "先靠近到 5m 内、画面里看到它时再 note %s 确认（不要凭猜测 note）。" % (
                         pend.get("step") if pend.get("step") is not None else "?",
                         target, sx, sz, d, target)]
            r = self.tool_route_to(pose, (vx, vz))
            if r.get("found") and r.get("routable"):
                lines.append("去确认的路线（每步只做第一项、照抄毫秒）：" + str(r.get("text") or ""))
                return "\n".join(lines)
            lines.append("（去 (%.2f, %.2f) 的路线暂时不可走）%s" % (vx, vz, self._frontier_text(pose)))
            return "\n".join(lines)
        except Exception:
            return ""

    def _frontier_text(self, pose: dict[str, Any]) -> str:
        """R9.10: frontier exploration hint for the task phase, with a STICKY target.

        run21 task steps 73-78: the robot stood at (4.96, 0.97) and the brief
        alternated 左转19° / 右转42° / 左转41° / 右转40° / 左转124° / 右转76° —
        `frontier_route()` picked the nearest candidate every step and two
        nearly-equal candidates swapped places as the robot turned, so it
        turned in place for 6 steps (≈30 of the 72 L1 steps were wasted
        turning).  Keep the previously hinted target while it is still a valid
        candidate; drop it when the robot reaches it (<=0.85 m) or stays
        within 0.45 m of where the hint first appeared for >=4 briefs and
        >=12 s (blocked / unreachable), then pick the next one.
        """
        try:
            px, pz = float(pose["x"]), float(pose["z"])
            now = time.time()
            pref = self._fr_target
            if pref is not None:
                if math.hypot(px - pref[0], pz - pref[1]) <= 0.85:
                    self.hm.mark_frontier_done(pref[0], pref[1])
                    self._fr_target = None
                    self._fr_state = None
                    pref = None
                else:
                    st = self._fr_state
                    if st is None or st.get("target") != pref:
                        self._fr_state = {"target": pref, "x": px, "z": pz, "n": 0, "t": now}
                    else:
                        st["n"] = int(st.get("n") or 0) + 1
                        if math.hypot(px - st["x"], pz - st["z"]) >= 0.45:
                            st["x"], st["z"], st["n"], st["t"] = px, pz, 0, now
                        elif st["n"] >= 4 and now - st["t"] >= 12.0:
                            self.hm.mark_frontier_done(pref[0], pref[1])
                            self.log("   [任务agent] 探索目标 (%.2f, %.2f) 连续 %d 次无进展 → 放弃，改去下一处" % (
                                pref[0], pref[1], st["n"]))
                            self._fr_target = None
                            self._fr_state = None
                            pref = None
            # R9.14: prefer_far only OFF the start floor.  On the start floor
            # (L0 apartment) the far frontier is the lift corridor, so
            # prefer_far skipped the kitchen/bag (run25: L0 explored only 10
            # steps, straight to the lift, 厨房/厨余垃圾袋 never noted).  On
            # other floors (L1 street) far-first is what reaches the bin.
            cur_fl = norm_floor(pose.get("floor"))
            prefer_far = (self.start_floor is None) or (cur_fl != self.start_floor)
            fr = self.hm.frontier_route(pose, prefer_target=pref, prefer_far=prefer_far)
            if fr.get("found"):
                t = fr.get("target")
                if t:
                    self._fr_target = (float(t[0]), float(t[1]))
                return "探索路线：" + str(fr.get("text") or "")
            self._fr_target = None
            self._fr_state = None
        except Exception:
            pass
        return ""

    def _route_text(self, pose: dict[str, Any], target: Any) -> str:
        r = self.tool_route_to(pose, target)
        if r.get("found") and r.get("routable"):
            return str(r.get("text") or "")
        return "暂时没有可走路线"

    # ------------------------------------------------------------------ G3 advance
    def update(self, pose: dict[str, Any], tel: dict[str, Any] | None = None) -> list[dict[str, Any]]:
        """Advance the subtask pointer from live telemetry; returns finished subtasks."""
        done: list[dict[str, Any]] = []
        if not self.started or not self.subtasks:
            return done
        tel = tel or {}
        fl = norm_floor(pose.get("floor"))
        x, z = float(pose["x"]), float(pose["z"])
        held = [str(h) for h in (tel.get("held") or [])]
        item = tel.get("item") or {}
        for _ in range(len(self.subtasks) + 1):
            s = self.current()
            if s is None or s["status"] == "done":
                break
            kind, target = s["kind"], s.get("target")
            ok = False
            if kind == "go_to":
                lm = self.hm.find_landmark(target)
                if lm is not None and norm_floor(lm.get("floor")) == fl:
                    if math.hypot(x - float(lm["x"]), z - float(lm["z"])) <= 0.9:
                        ok = True
                if not ok:
                    # R9.11: an object landmark's centre is inside the object
                    # collider (the bin is 1.03 m deep, the drop pose is 1.09 m
                    # from its centre) → also accept reaching the skill's
                    # approach pose.
                    ap = self._approach_pose(target)
                    if ap is not None and norm_floor(ap.get("floor")) == fl:
                        if math.hypot(x - float(ap["x"]), z - float(ap["z"])) <= 0.8:
                            ok = True
                if not ok and (lm is None or norm_floor(lm.get("floor")) == fl):
                    # R12: the room-label shortcut must not fire when the
                    # landmark is known on ANOTHER floor (run10: a bogus 厨房
                    # note on L1 labelled the street room 厨房 and satisfied
                    # go_to(厨房) while the real kitchen is on L0).
                    r = self.hm.room_at(fl, x, z)
                    if r is not None and r.get("label") == target:
                        ok = True
            elif kind == "find_object":
                lm = self.hm.find_landmark(target)
                ok = lm is not None
            elif kind == "pick":
                # NOTE: tel["trash"] is the sim's trash-task state (always true
                # once the task is armed), NOT "holding the item".  Use the
                # gripper-held list / item.held only.
                ok = bool(held) or bool(item.get("held"))
            elif kind == "ride_elevator":
                if s.get("_floor0") is None:
                    s["_floor0"] = fl
                ok = fl != s.get("_floor0")
            elif kind == "drop":
                ok = bool(tel.get("done")) or bool(item.get("binned"))
            if not ok:
                break
            s["status"] = "done"
            s["done_at"] = {"floor": fl, "x": round(x, 2), "z": round(z, 2)}
            done.append(s)
            self.history.append({"id": s["id"], "label": self.sub_label(s),
                                 "done_at": s["done_at"]})
            self.idx += 1
            self.log("[任务agent] 子任务完成：%s（%s %.2f, %.2f）" % (
                self.sub_label(s), fl, x, z))
        return done

    def all_done(self) -> bool:
        return bool(self.subtasks) and self.idx >= len(self.subtasks)

    def summary(self) -> dict[str, Any]:
        return {"task": self.task_text, "subtasks": [
            {"id": s["id"], "kind": s["kind"], "target": s.get("target"),
             "label": self.sub_label(s), "status": s["status"],
             "done_at": s.get("done_at")} for s in self.subtasks],
            "idx": self.idx, "done": self.all_done(),
            "tool_calls": len(self.tool_calls),
            "tools_used": sorted(set(t["tool"] for t in self.tool_calls))}


# ---------------------------------------------------------------------------
def main() -> None:
    ap = argparse.ArgumentParser(description="R10 task agent offline self-test")
    ap.add_argument("--memory", required=True, help="spatial memory JSON (HomeMap)")
    ap.add_argument("--task", default="去厨房拿厨余垃圾袋丢掉")
    ap.add_argument("--pose", default="0,0,0", help="x,z,yawDeg in the memory frame")
    ap.add_argument("--skills", default=None, help="skills JSON (pick/drop profile)")
    ap.add_argument("--out", default=None)
    a = ap.parse_args()
    raw = json.loads(open(a.memory, encoding="utf-8").read())
    # adopt the memory's own floor ids/bounds (e.g. L0/L1 in honest mode)
    from spatial_memory import configure_floors
    defs, aliases = {}, {}
    for fname, spec in (raw.get("floors") or {}).items():
        if isinstance(spec, dict):
            defs[fname] = {k: spec[k] for k in ("label", "x0", "z0", "res", "w", "h")
                           if k in spec}
            aliases[fname.lower()] = fname
    configure_floors(defs, aliases, replace=True)
    hm = HomeMap(raw)
    skills = {}
    if a.skills:
        skills = json.loads(open(a.skills, encoding="utf-8").read())
    ag = TaskAgent(hm, skills=skills, log=print)
    ag.start(a.task)
    x, z, yaw = [float(v) for v in a.pose.split(",")]
    pose = {"floor": "L0", "x": x, "z": z, "yawDeg": yaw}
    print("\n--- 工具 ---")
    print("list_rooms:", json.dumps(ag.call("list_rooms"), ensure_ascii=False))
    print("where_am_i:", json.dumps(ag.call("where_am_i", pose=pose), ensure_ascii=False))
    print("\n--- 当前子任务上下文 ---")
    print(ag.context(pose, {}))
    print("\n--- 进度 ---")
    print(ag.progress())
    if a.out:
        open(a.out, "w", encoding="utf-8").write(json.dumps(
            {"summary": ag.summary(), "context": ag.context(pose, {}),
             "tool_calls": ag.tool_calls}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
