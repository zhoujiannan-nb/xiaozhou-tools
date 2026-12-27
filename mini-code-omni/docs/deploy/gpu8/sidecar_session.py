"""Stateful WebSocket control sessions for GUI agents.

The legacy ``/streams`` API is request/response oriented: a caller asks a
question and gets one answer.  A real desktop agent needs a session instead:

* the producer keeps pushing JPEG frames over one WebSocket;
* the sidecar gates keyframes, keeps a short ring and sleeps while there is no
  instruction (the LLM is NOT called for idle frames);
* a text instruction starts a step loop.  Each step sees the current 448-token
  keyframe plus a few *low-resolution* history frames, calls the model once and
  returns one action for the local executor;
* while that call is in flight new frames keep updating the ring.  When the
  result arrives it is discarded if a material change appeared after the
  snapshot ("stale"), then the model sees the newer frame instead;
* after an action result the next step waits for a frame captured after the
  action.  Frames from the old round are never replayed as pending candidates.

Frames use a compact binary WebSocket message: ``!dI`` (capture epoch float,
producer sequence) followed by the JPEG bytes.  Control/channel messages are
JSON text.
"""
from __future__ import annotations

import asyncio
import json
import re
import struct
import time
import uuid
from collections import deque
from typing import Any, Callable

from .runtime import Keyframe, StreamRuntime
from .vllm_client import FrameSpec, ask_with_frames

PROTOCOL_VERSION = 1
FRAME_HEADER = struct.Struct("!dI")

ALLOWED_ACTIONS = (
    '{"action":"click|double_click|right_click","x":整数,"y":整数}',
    '{"action":"drag","x":整数,"y":整数,"x2":整数,"y2":整数}',
    '{"action":"type","text":"要输入的文字"}',
    '{"action":"key","key":"Enter|Tab|Ctrl+A|Win|Esc...","repeat":1}',
    '{"action":"hold","key":"W","ms":800}',
    '{"action":"scroll","x":整数,"y":整数,"dy":整数}',
    '{"action":"wait"}',
    '{"action":"done","summary":"实际完成数量/证据"}',
)

# Compact one-line action grammar for the latency-critical control loop.
# JSON punctuation costs ~17-22 output tokens per click; this grammar costs
# ~9-10, roughly halving decode time.  vLLM 0.33 enforces it through
# structured_outputs.regex (the old guided_regex field is ignored).
# Literal single-action directives (e.g. a supervisor that wants one specific
# key sequence typed verbatim) already are the whole plan.  On a slow 27B model
# the JSON PLAN call costs 20-30 s per task, several times the ~6 s action call
# itself, so such instructions skip it.
LITERAL_DIRECTIVE_MARKERS = ("数字逐位照抄", "只输出这一行", "照抄下面")

# v6 · Robot autonomy mode (direction 2): the instruction carries this marker and
# the local supervisor pushes a live spatial-memory brief with {"type":"context"}.
# The model then drives the home robot from the camera image + memory brief with
# its own actions (no verbatim template), may label landmarks with `note <名称>`,
# skips the planning call and stale-drop, and its `done` is accepted as-is.
ROBOT_DIRECTIVE_MARKERS = ("【机器人模式】", "[机器人模式]")

# Robot mode may batch 1-3 deterministic consecutive actions in one response
# (one action per line, executed in order).  `done` must be the only line.
_ROBOT_ACTION_LINE = (
    r'(?:hold [A-Za-z][A-Za-z0-9+]* [0-9]{1,5}'
    r'|key [A-Za-z0-9+_-]{1,24}(?: [0-9]{1,2})?'
    r'|[A-Z][0-9A-Z]{2}'
    r'|note [^\n]{1,40}'
    r'|wait)'
)
ROBOT_GUIDED_REGEX = (
    r'^(?:' + _ROBOT_ACTION_LINE +
    r'(?:\n' + _ROBOT_ACTION_LINE + r'){0,2}'
    r'|done [^\n]{1,200})'
    r'(?:\nprogress [^\n]{1,80})?$'
)
ROBOT_GUIDED_RE = re.compile(ROBOT_GUIDED_REGEX)


def robot_early_stop(text: str) -> bool:
    """Early-return predicate for streamed robot answers.

    Only stops when the grammar guarantees no further token can change the
    parsed action: a full batch of 3 actions whose last line is ``wait`` or a
    fixed-width 3-char shorthand (``W30``) — neither can be extended by more
    digits.  A ``hold X 50`` line is NOT stopped early because the model may
    still be streaming the remaining digits (``hold X 500``); a ``done`` line is
    NOT stopped early because its summary text is still streaming.
    """
    t = (text or "").strip()
    if not t or not ROBOT_GUIDED_RE.fullmatch(t):
        return False
    actions = parse_compact_actions(t)
    if not actions or len(actions) < 3:
        return False
    if actions[0].get("action") == "done":
        return False
    last = actions[-1]
    if last.get("action") == "wait":
        return True
    last_line = t.splitlines()[-1].strip()
    return bool(re.fullmatch(r"[A-Z][0-9A-Z]{2}", last_line))


ACTION_GUIDED_REGEX = (
    r'^(?:(?:click|double_click|right_click) (?:1000|[0-9]{1,3}) (?:1000|[0-9]{1,3})'
    r'|drag (?:1000|[0-9]{1,3}) (?:1000|[0-9]{1,3}) (?:1000|[0-9]{1,3}) (?:1000|[0-9]{1,3})'
    r'|type [^\n]{1,200}'
    r'|key [A-Za-z0-9+_-]{1,24}(?: [0-9]{1,2})?'
    r'|hold [A-Za-z0-9+_-]{1,24}(?: [0-9]{1,5})?'
    r'|[A-Z][0-9A-Z]{2}'
    r'|scroll (?:1000|[0-9]{1,3}) (?:1000|[0-9]{1,3}) -?[0-9]{1,4}'
    r'|wait'
    r'|done [^\n]{1,200})'
    r'(?:\nprogress [^\n]{1,80})?$'
)

# vLLM guided decoding: keeps the latency-sensitive control loop from failing
# on prose, code fences, XML wrappers or an accidentally unquoted key.
ACTION_JSON_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "action": {"type": "string", "enum": [
            "click", "double_click", "right_click", "drag", "type",
            "key", "hold", "scroll", "wait", "done"]},
        "x": {"type": "integer"},
        "y": {"type": "integer"},
        "x2": {"type": "integer"},
        "y2": {"type": "integer"},
        "text": {"type": "string"},
        "key": {"type": "string"},
        "repeat": {"type": "integer", "minimum": 1, "maximum": 20},
        "ms": {"type": "integer", "minimum": 20, "maximum": 20000},
        "dy": {"type": "integer"},
        "summary": {"type": "string"},
        # The action model's own persistent work log.  It is included in the
        # next prompt so long tasks do not forget which items are already done.
        "progress": {"type": "string"},
        # Optional plan rewrite.  Omitted in normal steps; the controller
        # otherwise keeps the plan established by the first progress update.
        "plan": {"type": "string"},
    },
    "required": ["action"],
    "additionalProperties": False,
}

ACTION_RESPONSE_FORMAT = {
    "type": "json_schema",
    "json_schema": {
        "name": "computer_action",
        "strict": True,
        "schema": ACTION_JSON_SCHEMA,
    },
}

# Generated once at task start.  A plan kept outside the latency-critical
# action loop gives the agent a stable definition of "done" (including counts)
# without making it rewrite that plan in every action response.
PLAN_JSON_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "plan": {"type": "string"},
        "criteria": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["plan", "criteria"],
    "additionalProperties": False,
}

PLAN_RESPONSE_FORMAT = {
    "type": "json_schema",
    "json_schema": {
        "name": "task_plan",
        "strict": True,
        "schema": PLAN_JSON_SCHEMA,
    },
}

PLAN_SYSTEM = (
    "你是电脑操作 Agent 的任务规划器。先看当前屏幕，再为接下来的操作制定短计划。"
    "不要直接操作页面。\n"
    "用户任务里的数量、对象、每一个都要做的动作和验收条件必须写进 criteria；"
    "比如用户要收藏5篇，criteria 必须明确“5篇都收藏完成”，不能只写最后一步成功。"
    "步骤要少而具体，写成接下来可执行的子目标，不要只写“继续”或复述口号。"
    "需要打开某个程序而画面中没有它的窗口时，计划写“按 Win 键打开开始菜单搜索程序名（或 Win+R 输入程序名）再回车”，"
    "不要假设任务栏上一定有该程序图标。"
    "只返回 JSON：{\"plan\":\"不超过120字的计划\",\"criteria\":[\"可核验的完成标准\",...]}。"
)


# A second, stricter model call is made only when the controller proposes
# `done`.  The action model is an optimist; completion needs independent
# evidence.  This schema is deliberately separate from ACTION_JSON_SCHEMA.
AUDIT_JSON_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "verdict": {"type": "string", "enum": ["complete", "incomplete"]},
        "reason": {"type": "string"},
    },
    "required": ["verdict", "reason"],
    "additionalProperties": False,
}

AUDIT_RESPONSE_FORMAT = {
    "type": "json_schema",
    "json_schema": {
        "name": "completion_audit",
        "strict": True,
        "schema": AUDIT_JSON_SCHEMA,
    },
}

COMPLETION_AUDIT_SYSTEM = (
    "你是电脑操作 Agent 的严格验收员。你会收到原始用户任务、Agent 自己维护的进度备忘、"
    "最近的动作记录，以及当前屏幕截图。请独立判断：用户要求的全部动作是否真的已经完成。\n"
    "规则：\n"
    "1. Agent 自称完成、写在 summary 或进度备忘里的结论都不是证据；必须用当前画面和动作记录核对。\n"
    "2. 任务包含数量（如5篇、3个）时，必须逐项核对数量；任务包含每个对象都要处理时，"
    "不能只因为最后一个对象成功就判通过。\n"
    "3. 只找到/只打开/只选中/只完成一部分都不算完成；还需要用户操作但画面仍在过程中的不算完成。\n"
    "4. 只有当前画面和动作记录确实支持全部完成时才判 complete。拿不准或证据不足时判 incomplete，"
    "并在 reason 里具体说明缺什么。\n"
    "5. 不要为了安全无故拒绝明显已经完成的简单任务。\n"
    "只返回一个 JSON 对象：{\"verdict\":\"complete\"或\"incomplete\",\"reason\":\"具体依据或缺口\"}。"
)

SESSION_SYSTEM = (
    "你是屏幕操作 Agent 的视觉控制模块。按时间顺序收到同一屏幕的历史画面，最后一张[当前画面]是唯一执行依据；"
    "历史只用于理解变化，与旧计划冲突时以画面为准。"
    "坐标用 0..1000 归一化整数（左上到右下），给元素中心。"
    "画面上的 VIRTUAL 指针/按键是上步回显，不要点击；NOT EXECUTED 表示上步未成功。\n"
    "只输出一行简短动作，不要 JSON、解释、代码围栏或思考。格式（X/Y 为 0..1000 整数）：\n"
    "click X Y | double_click X Y | right_click X Y | drag X Y X2 Y2 | type 文字 | key 按键 [次数] | hold 按键 毫秒 | scroll X Y DY | wait | done 简短证据\n"
    "有计划和验收条件时逐项执行；progress 默认省略，简单任务不要写；"
    "只有多对象/计数任务完成一个完整子目标时，才在动作下一行写 progress ≤15字。"
    "key 次数可省(1..20)，回车键写 Enter（不要写 Return），如 key Enter、key Ctrl+A。"
    "普通网页 key 是逐次点按；3D 场景/游戏/地图等要持续按住某键时用 hold 按键 毫秒（毫秒 20..20000，缺省 500），"
    "例如 hold W 1000 表示按住 W 键 1 秒（连续行走/转向/转动关节），不要用 key W 20 代替长按。\n"
    "点击前核对目标文字/按钮在画面中的位置，给元素中心；点击后画面无变化就换位置或换方法，不要重复点同一处。"
    "点击输入框/文本区后画面可能无明显变化（只是获得焦点），这是正常的：下一步直接 type 输入，不要反复点击同一输入框。"
    "需要打开画面中不存在的程序时：key Win 打开开始菜单，再 type 程序名（如 记事本 或 notepad），"
    "等画面更新后 key Enter 或点击搜索结果；也可 key Win+R 后 type 程序名 再 key Enter。不要反复点击任务栏上不确定的图标。"
    "计划与当前画面不符或已失败时，以当前画面为准换方法，不要重复旧计划。"
    "只有当前画面和动作结果证明全部完成才 done，done 后写≤15字证据。"
    "加载/等待用 wait；没看到当前画面不要猜。"
)

# Minimal system prompt for literal single-action directives (latency path):
# the instruction already says exactly what to output, so the long general
# system prompt only adds prefill tokens without changing the answer.
LITERAL_SYSTEM = (
    "你是屏幕操作 Agent 的视觉控制模块。用户要求逐字照抄一行动作时，"
    "只输出那一行动作本身，不要解释、不要 JSON、不要代码围栏、不要思考，也不要输出多余行。"
    "动作格式：hold 按键 毫秒 | 按键+两位时长编码（照抄即可）| key 按键 | wait。"
)

# v6 · Robot autonomy system prompt (direction 2: non-verbatim visual control).
# Kept token-lean: it is the stable prefix of every robot prompt, so vLLM's
# prefix cache makes it nearly free, while every *question* token costs prefill.
ROBOT_SYSTEM = (
    "你是家用移动机器人 LENEO L-01 的视觉自主控制模块。看最后一张[当前画面]（第一视角，云台可转）"
    "和【空间记忆与本体状态】简报（真实位姿/地标/通行建议/雷达/本体状态），输出 1~3 行简短动作（默认 1 行），不要解释。\n"
    "动作：hold 按键 毫秒（例 hold W 1200）；hold 键+键 毫秒 同时按（例 hold W+J 500）；key 按键；"
    "note 地点名；wait；done 简短结果。也可写 3 字符简写：按键+两位 0-9/A-Z（36 进制×20ms，如 W30 = hold W 2160）。\n"
    "按键：W/S 前进/后退 0.45m/s；A/D 左/右转 1.65rad/s（90°≈950ms，30°≈300ms，掉头≈1900ms）；Z/X 镜头左/右；"
    "T/G 镜头上/下（默认俯视地面；hold T 300 一次≈平视看清前方，看到天空/天花板就 hold G 350 低头）；"
    "Q/E 升降桅杆 ±0.25m/s；key 1..6 选关节（1肩转 2肩抬 3肘 4腕俯仰 5腕滚转 6夹爪），"
    "J 正向/K 反向 1.8rad/s（选 6 时 K 闭合夹取、J 张开释放）；H 回 HOME。\n"
    "规则：\n"
    "1) 默认输出 1 个动作；若提示写「一次输出连续 N 步」或「请一次输出前 2 行」，就一次输出 N 行（每行一个动作，最多 3 行），"
    "系统按顺序执行；需要看画面确认结果时只输出 1 行。\n"
    "2) 看简报「雷达[前 左前 左 左后 后 右后 右 右前]」：某方向 <0.5 就是墙/障碍，别往那边前进；前方 ≥1.0 才 hold W。"
    "撞墙或被挡（最近动作显示 未执行 / 画面无明显变化 / 雷达前方<0.5）不要重复原动作：先转向或后退。"
    "前方 <0.5 要转向时：看雷达，转 90°（hold A 950 或 hold D 950）到「左」或「右」显示「空」的一侧；两侧都堵就掉头 hold A 1900。\n"
    "3) 有「通行建议」或「探索建议」就照它走：它是空间记忆按地图 A* 算的路线，已写成相对你当前朝向的动作+毫秒，"
    "格式如「右转50°≈hold D 530 → 前进0.7m≈hold W 1560 → …」。若建议里写「请一次输出前 2 行」，就一次输出前 2 行"
    "（每行一个动作，照抄毫秒）；否则只做第一项（右转50°就输出 hold D 530，前进0.7m 就输出 hold W 1560，照抄毫秒、不用换算），"
    "做完看新简报再走下一项；到达后建议会自动换下一段/下一处。"
    "若执行后简要建议没变（没走动/被挡），别重复原动作：按规则2转向或后退；雷达前方 <0.5 时不前进。"
    "地图 . 可走 # 障碍 ? 未探索：只沿 . 走，不要开进 ?。\n"
    "4) 边走边看：看到可辨认的房间/家具/物体/通道立刻 note 名称（厨房、厨余垃圾袋、餐桌、电梯口、绿色厨余桶、1F电梯口）；"
    "note 不移动车，会把 note 时的小车站位记为地标。\n"
    "5) 电梯：4F 电梯在走廊尽头，靠近时门自动开；对准门中线开进轿厢后自动下行到 1F（约 5 秒），"
    "等简报变成 1F 街道层、画面变成街道再走；出梯后先开出轿厢，离开后再进梯可上行。\n"
    "6) 夹取：开到物体旁，hold E 降低桅杆，key 2/3/4 用 J/K 把夹爪套到物体上，key 6 后 K 闭合；"
    "简报「手持」出现物体名才算夹住；释放 key 6 后 J。\n"
    "7) 只有画面/本体确实证明完成才 done。8) 这是 3D 机器人仿真：不要点击坐标、不要输入文字。"
)


def _clamp_int(value: Any, default: int, lo: int, hi: int) -> int:
    try:
        n = int(value)
    except Exception:
        return default
    return max(lo, min(hi, n))


def _clamp_coord(value: Any) -> int:
    try:
        n = int(value)
    except Exception:
        return 0
    return max(0, min(1000, n))


def _parse_compact_line(first: str) -> dict[str, Any] | None:
    """Parse one compact action line (``click 392 331`` etc.)."""
    first = (first or "").strip()
    if not first:
        return None
    parts = first.split()
    if not parts:
        return None
    # Latency shorthand for literal directives: <KEY><2 base36 chars> where the
    # two chars encode ms/20 (e.g. "WLM" = 15560 ms).  Three output tokens
    # instead of 6-8 for "hold W 15560", so the whole action fits in one
    # speculative decode step on the 27B model.
    if len(parts) == 1:
        m = re.fullmatch(r"([A-Z])([0-9A-Z]{2})", first)
        if m:
            v = int(m.group(2), 36)
            return {"action": "hold", "key": m.group(1),
                    "ms": max(20, min(20000, v * 20))}
    cmd = parts[0].lower()
    obj: dict[str, Any] | None = None
    if cmd in ("click", "double_click", "right_click"):
        if len(parts) >= 3:
            try:
                x, y = int(parts[1]), int(parts[2])
            except Exception:
                return None
            obj = {"action": cmd, "x": _clamp_coord(x), "y": _clamp_coord(y)}
    elif cmd == "drag":
        if len(parts) >= 5:
            try:
                vals = [int(v) for v in parts[1:5]]
            except Exception:
                return None
            obj = {"action": "drag", "x": _clamp_coord(vals[0]), "y": _clamp_coord(vals[1]),
                   "x2": _clamp_coord(vals[2]), "y2": _clamp_coord(vals[3])}
    elif cmd == "type":
        body = first[len(parts[0]):].lstrip(" ")
        if body:
            obj = {"action": "type", "text": body}
    elif cmd == "key":
        if len(parts) >= 2:
            key = parts[1]
            repeat = 1
            if len(parts) >= 3:
                try:
                    repeat = max(1, min(20, int(parts[2])))
                except Exception:
                    repeat = 1
            obj = {"action": "key", "key": key, "repeat": repeat}
    elif cmd == "hold":
        if len(parts) >= 2:
            key = parts[1]
            ms = 500
            if len(parts) >= 3:
                try:
                    ms = max(20, min(20000, int(parts[2])))
                except Exception:
                    ms = 500
            obj = {"action": "hold", "key": key, "ms": ms}
    elif cmd == "note":
        # Robot mode: semantic landmark annotation at the current pose (vision is
        # the model's, the pose comes from odometry on the supervisor side).
        body = first[len(parts[0]):].lstrip(" ")
        if body:
            obj = {"action": "note", "text": body[:60]}
    elif cmd == "scroll":
        if len(parts) >= 4:
            try:
                x, y, dy = int(parts[1]), int(parts[2]), int(parts[3])
            except Exception:
                return None
            obj = {"action": "scroll", "x": _clamp_coord(x), "y": _clamp_coord(y), "dy": dy}
    elif cmd == "wait":
        obj = {"action": "wait"}
    elif cmd == "done":
        body = first[len(parts[0]):].lstrip(" ")
        if body:
            obj = {"action": "done", "summary": body}
    return obj


def parse_compact_actions(text: str, max_actions: int = 3) -> list[dict[str, Any]]:
    """Parse 1..N compact action lines (robot mode batching).

    ``progress`` lines are metadata, not actions; ``done`` is only valid as the
    sole action line (it truncates any batch).  Returns [] when nothing parses.
    """
    t = (text or "").strip()
    if not t:
        return []
    lines = [ln.strip() for ln in t.splitlines() if ln.strip()]
    actions: list[dict[str, Any]] = []
    progress = ""
    for ln in lines:
        low = ln.lower()
        if low.startswith("progress"):
            progress = ln[len("progress"):].strip(" :：\t")
            continue
        obj = _parse_compact_line(ln)
        if obj is None:
            continue
        if obj.get("action") == "done":
            if not actions:
                if progress:
                    obj["progress"] = progress
                return [obj]
            break
        actions.append(obj)
        if len(actions) >= max_actions:
            break
    if actions and progress:
        actions[-1]["progress"] = progress
    return actions


def parse_compact_action(text: str) -> dict[str, Any] | None:
    """Parse the first compact action line (``click 392 331`` etc.)."""
    actions = parse_compact_actions(text)
    return actions[0] if actions else None


def parse_actions(text: str, max_actions: int = 3) -> list[dict[str, Any]]:
    """Parse one or more actions (compact multi-line first, JSON fallback)."""
    actions = parse_compact_actions(text, max_actions=max_actions)
    if actions:
        return actions
    obj = parse_action(text)
    return [obj] if obj is not None else []


def parse_action(text: str) -> dict[str, Any] | None:
    """Parse the compact action line, falling back to a JSON object."""
    compact = parse_compact_action(text)
    if compact is not None:
        return compact
    t = (text or "").strip()
    if t.startswith("```"):
        i = t.find("\n")
        if i >= 0:
            t = t[i + 1 :]
        j = t.rfind("```")
        if j >= 0:
            t = t[:j]

    def extract(s: str) -> dict[str, Any] | None:
        dec = json.JSONDecoder()
        pos = 0
        while True:
            start = s.find("{", pos)
            if start < 0:
                return None
            try:
                obj, end = dec.raw_decode(s, start)
            except Exception:
                pos = start + 1
                continue
            if isinstance(obj, dict):
                action = str(obj.get("action") or "").strip()
                if action:
                    obj["action"] = action
                    return obj
            pos = max(end, start + 1)

    obj = extract(t)
    if obj is not None:
        return obj
    # Recover a common near-JSON form: a bare unquoted key such as
    # ``{"action":"click","x":400, y":300}``. Trailing text/XML after the
    # closing brace is harmless because raw_decode stops at the brace.
    repaired = re.sub(r'([,{]\s*)([A-Za-z_][A-Za-z0-9_-]*)"?\s*:', r'\1"\2":', t)
    repaired = re.sub(r',\s*([}\]])', r'\1', repaired)
    if repaired != t:
        return extract(repaired)
    return None


def parse_json_object(text: str) -> dict[str, Any] | None:
    """Extract a JSON object from a guided/JSON answer (audit responses)."""
    t = (text or "").strip()
    if t.startswith("```"):
        i = t.find("\n")
        if i >= 0:
            t = t[i + 1 :]
        j = t.rfind("```")
        if j >= 0:
            t = t[:j]
    dec = json.JSONDecoder()
    pos = 0
    while True:
        start = t.find("{", pos)
        if start < 0:
            return None
        try:
            obj, end = dec.raw_decode(t, start)
        except Exception:
            pos = start + 1
            continue
        if isinstance(obj, dict):
            return obj
        pos = max(end, start + 1)


def describe_action(action: dict[str, Any] | None) -> str:
    a = str((action or {}).get("action") or "")
    if a in ("click", "double_click", "right_click"):
        return "%s @ (%s,%s)" % (a, action.get("x"), action.get("y"))
    if a == "drag":
        return "drag (%s,%s)→(%s,%s)" % (
            action.get("x"), action.get("y"), action.get("x2"), action.get("y2"))
    if a == "type":
        text = str(action.get("text") or "")
        return "type %r" % (text[:80])
    if a == "key":
        try:
            repeat = max(1, min(20, int(action.get("repeat", 1))))
        except Exception:
            repeat = 1
        return "key %s%s" % (action.get("key"), (" x%d" % repeat) if repeat > 1 else "")
    if a == "hold":
        try:
            ms = max(20, min(20000, int(action.get("ms", 500))))
        except Exception:
            ms = 500
        return "hold %s %dms" % (action.get("key"), ms)
    if a == "scroll":
        return "scroll @ (%s,%s) dy=%s" % (action.get("x"), action.get("y"), action.get("dy"))
    if a == "wait":
        return "wait"
    if a == "note":
        return "note %s" % str(action.get("text") or "")[:40]
    if a == "done":
        return "done: %s" % str(action.get("summary") or "")[:120]
    return a or "(empty)"


def action_signature(action: dict[str, Any] | None) -> str:
    """Stable comparison key for repeated-action detection."""
    # `progress` is model bookkeeping, not part of the gesture.  Keep it out of
    # the signature or a self-note changing every step would bypass the repeat
    # and no-progress guards.
    payload = {k: v for k, v in (action or {}).items()
               if k not in ("progress", "plan")}
    return json.dumps(payload, sort_keys=True, ensure_ascii=False,
                      separators=(",", ":"), default=str)


def near_click(action: dict[str, Any] | None,
               prev: dict[str, Any] | None, radius: float = 30.0) -> bool:
    """True for the same mouse gesture nudged a few pixels after no change."""
    if not isinstance(action, dict) or not isinstance(prev, dict):
        return False
    name = str(action.get("action") or "")
    if name == "wait" or name != str(prev.get("action") or ""):
        return False
    if name not in ("click", "double_click", "right_click"):
        return False
    try:
        dx = float(action.get("x")) - float(prev.get("x"))
        dy = float(action.get("y")) - float(prev.get("y"))
    except (TypeError, ValueError):
        return False
    return (dx * dx + dy * dy) ** 0.5 <= radius


class ActionSession:
    """One isolated screen/application session."""

    def __init__(self, session_id: str, encoder: Any) -> None:
        self.session_id = session_id
        self.encoder = encoder
        self.ws: Any = None
        self.runtime: StreamRuntime | None = None
        self._closed = False
        self._send_lock = asyncio.Lock()
        self._wake = asyncio.Event()
        self._driver: asyncio.Task | None = None
        self._state_task: asyncio.Task | None = None

        # options, replaced by the client's hello message
        self.frame_tokens = 448
        # Defaults for callers that use raw hello options.  The normal MiniCode
        # hello also sends these values explicitly (see SessionService.start).
        self.history_frames = 4
        self.history_tokens = 64
        self.history_span_s = 30.0
        self.max_tokens = 64
        self.recent_steps = 4
        self.max_stale_retries = 5
        self.stale_thresh = 0.03
        self.stale_global_thresh = 0.06
        self.stale_tile_thresh = 0.20
        # No unconditional delay after an action: the runtime's next fresh
        # keyframe wakes the loop. Callers may still opt into a grace window.
        self.fresh_grace_s = 0.0
        self.fresh_timeout_s = 2.0
        self.action_timeout_s = 30.0
        # Upper bound for the event-driven post-action settle after a non-wait
        # action: return at the first materially changed keyframe, wait no
        # longer than this only when the screen really does not repaint.
        self.post_settle_s = 0.2
        # Compare the action snapshot with the current frame directly.  The
        # gate's own reason compares against its last encoded frame, which may
        # already include a repaint that happened before action_ts.
        self.post_change_thresh = 0.012
        self.post_global_thresh = 0.05
        self.post_tile_thresh = 0.04

        # session/task state
        self.target: dict[str, Any] = {}
        self.task_id = 0
        self.instruction = ""
        self.task_active = False
        self.busy = False
        self.epoch = 0
        self.steps: list[dict[str, Any]] = []
        self.last_error = ""
        self.last_action_ts = 0.0
        self.last_action_before: Keyframe | None = None
        # One low-res anchor from each action decision, not every captured
        # animation frame.  This is what makes visual memory span multiple
        # steps; the runtime's 16-frame ring only spans the last ~1-2 seconds.
        self._step_history: deque[Keyframe] = deque(maxlen=24)
        self._task_initial: Keyframe | None = None
        self._repeat_note = ""
        self._invalid_note = ""
        self._progress = ""
        self._plan = ""
        self._plan_criteria: list[str] = []
        self._plan_ready = False
        self._audit_note = ""
        self._audit_rejections = 0
        self._await_fresh_after = 0.0
        self._pending_future: asyncio.Future | None = None
        self._pending_action: dict[str, Any] | None = None
        # v6 · latest spatial-memory / proprioception brief pushed by the local
        # robot supervisor ({"type":"context"}); only used in robot mode.
        self._robot_context = ""
        self._robot_context_ts = 0.0
        # v6 · pull handshake: right before each robot-mode decision the
        # sidecar emits {"type":"context_request","seq":N} and waits briefly
        # for {"type":"context","seq":N} so the prompt describes the pose and
        # map AFTER the last executed action (not one action stale).
        self._robot_ctx_seq = 0
        self._robot_ctx_applied = 0
        self._robot_ctx_fut: asyncio.Future | None = None
        # R12: 1.5 s was too tight for the honest supervisor (scan-matching
        # odometry + map brief); a timeout makes the model act on the previous
        # brief (2-step-stale → pick fine-alignment oscillated, run9: 162/202
        # timeouts).  The supervisor now drains sensor samples between steps so
        # the ack normally arrives in < 0.2 s; 3.0 s is only a safety net.
        self.robot_context_timeout_s = 3.0

        self.events: deque[dict[str, Any]] = deque(maxlen=160)
        self._event_seq = 0
        self.stats: dict[str, Any] = {
            "prompt_calls": 0,
            "stale_drops": 0,
            "invalid_outputs": 0,
            "actions_sent": 0,
            "actions_executed": 0,
            "action_failures": 0,
            "frames_received": 0,
            "frame_bytes": 0,
            "last_latency_s": None,
            "last_prompt_tokens": None,
            "last_multimodal_tokens": None,
            "last_completion_tokens": None,
            "last_history_frames": None,
            "last_history_tokens": None,
            "repeat_stops": 0,
            "repeat_blocks": 0,
            "completion_audits": 0,
            "done_rejections": 0,
            "last_audit_latency_s": None,
            "plan_calls": 0,
            "plan_skipped": 0,
            "last_plan_latency_s": None,
        }
        self._invalid_streak = 0
        self._exec_failure_streak = 0
        self._stale_streak = 0
        self._server_started = time.time()

    # ------------------------------------------------------------------ events
    def _event(self, kind: str, text: str, **extra: Any) -> dict[str, Any]:
        self._event_seq += 1
        ev = {"seq": self._event_seq, "ts": round(time.time(), 3),
              "kind": kind, "text": text}
        ev.update(extra)
        self.events.append(ev)
        return ev

    async def _emit(self, obj: dict[str, Any]) -> None:
        if self.ws is None:
            return
        try:
            async with self._send_lock:
                await self.ws.send_text(json.dumps(obj, ensure_ascii=False,
                                                   separators=(",", ":")))
        except Exception as e:
            # The receiver loop will close the session; do not kill the driver
            # with a secondary exception.
            self.last_error = "send: %s: %s" % (type(e).__name__, e)

    # ------------------------------------------------------------------ setup
    def _read_options(self, msg: dict[str, Any]) -> None:
        opts = msg.get("options") or {}
        self.frame_tokens = _clamp_int(opts.get("frame_tokens"), 448, 32, 1024)
        self.history_frames = _clamp_int(opts.get("history_frames"), 4, 0, 8)
        self.history_tokens = _clamp_int(opts.get("history_tokens"), 64, 16, 256)
        try:
            self.history_span_s = max(0.0, min(300.0, float(
                opts.get("history_span_s", 30.0))))
        except Exception:
            self.history_span_s = 30.0
        self.max_tokens = _clamp_int(opts.get("max_tokens"), 64, 16, 512)
        self.recent_steps = _clamp_int(opts.get("recent_steps"), 4, 0, 20)
        self.max_stale_retries = _clamp_int(opts.get("max_stale_retries"), 5, 0, 20)
        try:
            self.stale_thresh = max(0.0, float(opts.get("stale_thresh", 0.03)))
        except Exception:
            self.stale_thresh = 0.03
        # A pointer action is stale only when the screen changed where the
        # action lands (or the whole screen changed a lot, e.g. navigation).
        # A carousel/spinner elsewhere must not discard a valid action.
        try:
            self.stale_global_thresh = max(0.0, min(1.0, float(
                opts.get("stale_global_thresh", 0.06))))
        except Exception:
            self.stale_global_thresh = 0.06
        try:
            self.stale_tile_thresh = max(0.0, min(1.0, float(
                opts.get("stale_tile_thresh", 0.20))))
        except Exception:
            self.stale_tile_thresh = 0.20
        try:
            self.fresh_grace_s = max(0.0, min(3.0, float(opts.get("fresh_grace_s", 0.0))))
        except Exception:
            self.fresh_grace_s = 0.0
        try:
            self.fresh_timeout_s = max(0.3, min(30.0, float(opts.get("fresh_timeout_s", 2.0))))
        except Exception:
            self.fresh_timeout_s = 2.0
        try:
            self.action_timeout_s = max(3.0, min(180.0, float(opts.get("action_timeout_s", 30.0))))
        except Exception:
            self.action_timeout_s = 30.0
        # Upper bound, not an unconditional sleep: after a non-wait action the
        # loop returns as soon as a new keyframe shows a material change.
        try:
            self.post_settle_s = max(0.0, min(3.0, float(opts.get("post_settle_s", 0.2))))
        except Exception:
            self.post_settle_s = 0.2
        try:
            self.post_change_thresh = max(0.0, min(0.2, float(
                opts.get("post_change_thresh", 0.012))))
        except Exception:
            self.post_change_thresh = 0.012
        try:
            self.post_global_thresh = max(0.0, min(1.0, float(
                opts.get("post_global_thresh", 0.05))))
        except Exception:
            self.post_global_thresh = 0.05
        try:
            self.post_tile_thresh = max(0.0, min(1.0, float(
                opts.get("post_tile_thresh", 0.04))))
        except Exception:
            self.post_tile_thresh = 0.04

    def config_payload(self) -> dict[str, Any]:
        return {
            "frame_tokens": self.frame_tokens,
            "history_frames": self.history_frames,
            "history_tokens": self.history_tokens,
            "history_span_s": self.history_span_s,
            "max_tokens": self.max_tokens,
            "recent_steps": self.recent_steps,
            "max_stale_retries": self.max_stale_retries,
            "stale_thresh": self.stale_thresh,
            "stale_global_thresh": self.stale_global_thresh,
            "stale_tile_thresh": self.stale_tile_thresh,
            "fresh_grace_s": self.fresh_grace_s,
            "fresh_timeout_s": self.fresh_timeout_s,
            "action_timeout_s": self.action_timeout_s,
            "post_settle_s": self.post_settle_s,
            "post_change_thresh": self.post_change_thresh,
            "post_global_thresh": self.post_global_thresh,
            "post_tile_thresh": self.post_tile_thresh,
        }

    def _start_runtime(self) -> None:
        if self.runtime is not None:
            return
        rt = StreamRuntime(
            stream_id="ws-" + self.session_id,
            kind="push",
            target_fps=15.0,
            frame_tokens=self.frame_tokens,
            window=1,
            max_window_tokens=max(1024, self.frame_tokens * 2),
            window_span=0.0,
            max_encode_fps=12.0,
            static_thresh=0.012,
            change_thresh=0.04,
            max_interval=0.20,
            narration_interval=0.0,
            keep_keyframes=16,
            record_events=False,
            encoder=self.encoder,
            prefetch_lowres_tokens=self.history_tokens if self.history_frames > 0 else 0,
        )
        rt.start()
        self.runtime = rt

    # ------------------------------------------------------------------ wire
    async def run(self, ws: Any) -> None:
        self.ws = ws
        self._driver = asyncio.create_task(self._drive_loop())
        self._state_task = asyncio.create_task(self._state_loop())
        await self._emit({"type": "hello_ack", "session_id": self.session_id,
                          "protocol": PROTOCOL_VERSION, "need": "hello"})
        try:
            while not self._closed:
                msg = await ws.receive()
                if msg.get("type") == "websocket.disconnect":
                    break
                if msg.get("bytes") is not None:
                    self._on_binary(msg["bytes"])
                elif msg.get("text") is not None:
                    try:
                        obj = json.loads(msg["text"])
                    except Exception:
                        self._event("error", "收到非 JSON 控制消息")
                        continue
                    await self._on_control(obj)
        except Exception as e:
            # Includes WebSocketDisconnect and send failures.
            if not self._closed and not isinstance(e, (ConnectionError, OSError)):
                self.last_error = "%s: %s" % (type(e).__name__, e)
        finally:
            await self.close()

    def _on_binary(self, data: bytes) -> None:
        if self.runtime is None:
            return
        if len(data) <= FRAME_HEADER.size:
            self._event("error", "空帧/帧头不完整")
            return
        try:
            ts, _seq = FRAME_HEADER.unpack(data[:FRAME_HEADER.size])
            jpeg = data[FRAME_HEADER.size:]
            self.runtime.push_jpeg(jpeg, ts=float(ts) if ts > 0 else None)
            self.stats["frames_received"] += 1
            self.stats["frame_bytes"] += len(jpeg)
        except Exception as e:
            self.last_error = "frame: %s: %s" % (type(e).__name__, e)

    async def _on_control(self, msg: dict[str, Any]) -> None:
        typ = str(msg.get("type") or "")
        if typ == "hello":
            if self.runtime is not None:
                await self._emit({"type": "error", "error": "hello already completed"})
                return
            self._read_options(msg)
            if isinstance(msg.get("target"), dict):
                self.target = dict(msg["target"])
            try:
                self._start_runtime()
            except Exception as e:
                self.last_error = "runtime: %s: %s" % (type(e).__name__, e)
                await self._emit({"type": "error", "error": self.last_error})
                return
            self._event("session", "WebSocket 会话就绪（帧只在有指令时送 LLM）")
            await self._emit({
                "type": "ready",
                "session_id": self.session_id,
                "protocol": PROTOCOL_VERSION,
                "config": self.config_payload(),
            })
            return
        if typ in ("task", "instruction"):
            self._start_task(str(msg.get("instruction") or msg.get("text") or "").strip())
            return
        if typ == "stop":
            self._stop_task("用户中止")
            return
        if typ == "action_result":
            fut = self._pending_future
            pa = self._pending_action or {}
            if (fut is not None and not fut.done()
                    and (not msg.get("action_id") or msg.get("action_id") == pa.get("action_id"))):
                fut.set_result(msg)
            return
        if typ == "client_error":
            self.last_error = str(msg.get("error") or "client error")[:500]
            if msg.get("fatal"):
                self._stop_task("客户端错误: " + self.last_error)
            else:
                self._event("error", self.last_error)
            return
        if typ == "ping":
            await self._emit({"type": "pong", "t": time.time()})
            return
        if typ == "context":
            # v6 · live spatial-memory brief from the robot supervisor (robot mode).
            # seq is absent for proactive pushes, or equals the newest
            # context_request the sidecar is waiting for (pull handshake).
            text = str(msg.get("text") or "")[:8000]
            seq: int | None = None
            try:
                if msg.get("seq") is not None:
                    seq = int(msg["seq"])
            except Exception:
                seq = None
            if seq is None or seq >= self._robot_ctx_applied:
                self._robot_context = text
                self._robot_context_ts = time.time()
                if seq is not None:
                    self._robot_ctx_applied = seq
                self._event("context", "收到空间记忆简报 %d 字%s" % (
                    len(text), "" if seq is None else " (seq=%d)" % seq))
            if seq is not None and seq == self._robot_ctx_seq:
                fut = self._robot_ctx_fut
                if fut is not None and not fut.done():
                    fut.set_result(seq)
            return
        await self._emit({"type": "error", "error": "unknown message type: %s" % typ})

    # ------------------------------------------------------------------ task lifecycle
    def _start_task(self, instruction: str) -> None:
        if self.runtime is None:
            self._event("error", "会话尚未 hello，指令被忽略")
            return
        if not instruction:
            self._event("error", "空指令被忽略")
            return
        self.task_id += 1
        self.instruction = instruction[:2000]
        self.task_active = True
        self.instruction_started = time.time()
        self.steps = []
        self.epoch += 1
        self.last_action_ts = 0.0
        self.last_action_before = None
        self._step_history.clear()
        self._task_initial = None
        self._repeat_note = ""
        self._invalid_note = ""
        self._progress = ""
        self._plan = ""
        self._plan_criteria = []
        self._plan_ready = False
        self._audit_note = ""
        self._audit_rejections = 0
        self._await_fresh_after = 0.0
        self._invalid_streak = 0
        self._exec_failure_streak = 0
        self._stale_streak = 0
        self._event("task", "开始指令: " + self.instruction[:160], task_id=self.task_id)
        fut = self._pending_future
        if fut is not None and not fut.done():
            fut.set_result({"preempted": True})
        self._wake.set()

    def _stop_task(self, reason: str = "用户中止") -> None:
        self.task_active = False
        self.busy = False
        self.task_id += 1
        self.epoch += 1
        self._event("stopped", reason)
        fut = self._pending_future
        if fut is not None and not fut.done():
            fut.set_result({"preempted": True})
        cfut = self._robot_ctx_fut
        if cfut is not None and not cfut.done():
            cfut.set_result(-1)
        self._wake.set()

    # ------------------------------------------------------------------ frames / staleness
    def _keyframes(self) -> list[Keyframe]:
        rt = self.runtime
        if rt is None:
            return []
        with rt._lock:
            return list(rt._keyframes)

    async def _wait_for_any_keyframe(self, tid: int, timeout: float = 3.0) -> Keyframe | None:
        deadline = time.time() + timeout
        while not self._closed and self.task_id == tid and time.time() < deadline:
            kfs = self._keyframes()
            if kfs:
                return kfs[-1]
            await asyncio.sleep(0.01)
        return None

    async def _wait_for_fresh_keyframe(self, tid: int, after_ts: float) -> Keyframe | None:
        want = float(after_ts) + self.fresh_grace_s
        deadline = time.time() + self.fresh_timeout_s
        while not self._closed and self.task_id == tid and time.time() < deadline:
            kfs = self._keyframes()
            if kfs and kfs[-1].ts > want:
                return kfs[-1]
            await asyncio.sleep(0.01)
        return None

    @staticmethod
    def _gray_thumb(k: Keyframe):
        """Small grayscale thumbnail for action-snapshot comparison."""
        cached = getattr(k, "_gray_thumb", None)
        if cached is not None:
            return cached
        if not k.jpeg:
            return None
        try:
            import cv2
            import numpy as np
            arr = cv2.imdecode(np.frombuffer(k.jpeg, np.uint8), cv2.IMREAD_GRAYSCALE)
            if arr is None:
                return None
            arr = cv2.resize(arr, (64, 36), interpolation=cv2.INTER_AREA).astype(
                np.float32) / 255.0
            setattr(k, "_gray_thumb", arr)
            return arr
        except Exception:
            return None

    @staticmethod
    def _action_region(action: dict[str, Any] | None):
        """Normalized (x0, y0, x1, y1) around the action's target, or None.

        The box is +/-10% of the width and +/-12% of the height around the
        click/scroll point (or the drag segment's bounding box).  A pointer
        action's effect is expected inside this box; changes outside it are
        usually unrelated animation and must not invalidate the action.
        """
        if not action:
            return None
        name = str(action.get("action") or "")
        pts: list[tuple[Any, Any]] = []
        if name in ("click", "double_click", "right_click", "scroll"):
            pts = [(action.get("x"), action.get("y"))]
        elif name == "drag":
            pts = [(action.get("x"), action.get("y")),
                   (action.get("x2"), action.get("y2"))]
        xs = [float(p[0]) for p in pts if p[0] is not None]
        ys = [float(p[1]) for p in pts if p[1] is not None]
        if not xs or not ys:
            return None
        x0 = max(0.0, min(xs) / 1000.0 - 0.10)
        x1 = min(1.0, max(xs) / 1000.0 + 0.10)
        y0 = max(0.0, min(ys) / 1000.0 - 0.12)
        y1 = min(1.0, max(ys) / 1000.0 + 0.12)
        return (x0, y0, x1, y1)

    def _delta_metrics(self, before: Keyframe | None, after: Keyframe,
                       action: dict[str, Any] | None = None) -> dict[str, float | None] | None:
        """Grayscale-thumbnail difference metrics between two keyframes.

        ``global`` is the whole-frame mean, ``tile`` the strongest 8x6 tile
        mean, and ``region`` the mean inside the action's target box (None
        for non-pointer actions).  Deliberately not based on ``after.reason``:
        the gate may have already encoded the repaint (with a ts before
        ``action_ts``), making the first frame after the action a keepalive
        even though the screen changed.
        """
        if before is None:
            return None
        a = self._gray_thumb(before)
        b = self._gray_thumb(after)
        if a is None or b is None or a.shape != b.shape:
            return None
        try:
            import numpy as np
            diff = np.abs(a - b)
            h, w = diff.shape
            th, tw = max(1, h // 6), max(1, w // 8)
            tiles = diff[:th * 6, :tw * 8].reshape(6, th, 8, tw).mean(axis=(1, 3))
            out: dict[str, float | None] = {
                "global": float(diff.mean()),
                "tile": float(tiles.max()),
                "region": None,
            }
            reg = self._action_region(action)
            if reg is not None:
                x0 = int(reg[0] * w)
                x1 = max(x0 + 1, int(round(reg[2] * w)))
                y0 = int(reg[1] * h)
                y1 = max(y0 + 1, int(round(reg[3] * h)))
                out["region"] = float(diff[y0:y1, x0:x1].mean())
            return out
        except Exception:
            return None

    def _post_delta_score(self, before: Keyframe | None, after: Keyframe,
                          action: dict[str, Any] | None = None) -> float | None:
        """Action-relevant difference score between the action snapshot and a later frame."""
        m = self._delta_metrics(before, after, action)
        if m is None:
            return None
        name = str((action or {}).get("action") or "")
        if name in ("type", "key"):
            return max(float(m["global"] or 0.0), float(m["tile"] or 0.0))
        if m["region"] is not None:
            return max(float(m["region"]), float(m["global"] or 0.0))
        return max(float(m["global"] or 0.0), float(m["tile"] or 0.0))

    def _did_action_change_screen(self, k: Keyframe,
                                  action: dict[str, Any] | None = None) -> bool:
        m = self._delta_metrics(self.last_action_before, k, action)
        if m is not None:
            name = str((action or {}).get("action") or "")
            g = float(m["global"] or 0.0)
            tile = float(m["tile"] or 0.0)
            if name in ("type", "key"):
                return (g >= self.post_global_thresh or
                        tile >= self.post_tile_thresh)
            if m["region"] is not None:
                return (float(m["region"]) >= self.post_change_thresh or
                        g >= self.post_global_thresh)
            return (g >= self.post_global_thresh or
                    tile >= self.post_tile_thresh)
        # Old frames without JPEG: fall back to the gate's own label.
        return k.reason in ("change", "moderate")

    async def _wait_for_post_settle(self, tid: int, first: Keyframe,
                                    action: dict[str, Any] | None = None) -> Keyframe:
        """Event-driven post-action settle with a bounded fallback.

        Return on the first new keyframe that materially differs from the
        action snapshot.  Only a screen that really does not repaint costs the
        full ``post_settle_s`` upper bound (the gate's max_interval produces a
        keepalive in that case).  This applies to non-wait actions; a wait
        returns as soon as the next fresh keyframe is available.
        """
        if self.post_settle_s <= 0:
            return first
        k = first
        deadline = time.monotonic() + self.post_settle_s
        while not self._closed and self.task_id == tid and time.monotonic() < deadline:
            await asyncio.sleep(0.01)
            kfs = self._keyframes()
            if kfs and kfs[-1].ts > k.ts:
                k = kfs[-1]
                if self._did_action_change_screen(k, action):
                    break
        return k

    def _stale_check(self, snapshot: Keyframe,
                     action: dict[str, Any] | None = None):
        """Return (stale, metrics) for the *current* screen vs the action snapshot.

        Compare the two images directly instead of trusting a gate frame's
        reason/score: one reason compares against the gate's previous encoded
        frame, not against the frame the model actually saw.  The comparison
        is action-aware: a pointer action is stale only when its target
        region changed materially or the whole screen changed a lot; a
        carousel/spinner elsewhere on the page must not discard a valid
        action.  ``wait``/``done`` are never stale (done is audited against
        the latest frame anyway).
        """
        kfs = self._keyframes()
        if not kfs or kfs[-1].ts <= snapshot.ts + 1e-6:
            return False, None
        name = str((action or {}).get("action") or "")
        if name in ("wait", "done"):
            return False, None
        m = self._delta_metrics(snapshot, kfs[-1], action)
        if m is not None:
            g = float(m["global"] or 0.0)
            tile = float(m["tile"] or 0.0)
            if name in ("type", "key"):
                stale = (g >= self.stale_global_thresh or
                         tile >= self.stale_tile_thresh)
            elif m["region"] is not None:
                stale = (float(m["region"]) >= self.stale_thresh or
                         g >= self.stale_global_thresh)
            else:
                stale = (g >= self.stale_global_thresh or
                         tile >= self.stale_tile_thresh)
            return stale, m
        # Old frames without JPEG: fall back to the gate label of each frame.
        for k in kfs:
            if k.ts <= snapshot.ts + 1e-6:
                continue
            if k.reason in ("change", "moderate") and k.score >= self.stale_thresh:
                return True, None
        return False, None

    def _is_stale(self, snapshot: Keyframe,
                  action: dict[str, Any] | None = None) -> bool:
        return self._stale_check(snapshot, action)[0]

    # ------------------------------------------------------------------ context/model
    def _get_lowres(self, kf: Keyframe):
        # The runtime's low-resolution worker normally filled this while the
        # frame was sitting in the ring.  Reading it is just a reference copy.
        if getattr(kf, "low_emb", None) is not None:
            return (kf.low_emb, kf.low_grid or [], int(kf.low_tokens), float(kf.low_ms))
        if not kf.jpeg:
            return None
        try:
            emb, grid, ms = self.encoder.encode_pil_bytes(kf.jpeg, self.history_tokens)
        except Exception:
            return None
        kf.low_emb, kf.low_grid, kf.low_tokens, kf.low_ms = emb, grid, len(emb), float(ms)
        return (emb, grid, len(emb), float(ms))

    def _select_context(self):
        """Return FrameSpecs (oldest first) + small metadata for one LLM step."""
        kfs = self._keyframes()
        if not kfs:
            return None
        latest = kfs[-1]
        hist: list[Keyframe] = []
        if self.history_frames > 0:
            def add_anchor(k: Keyframe | None) -> bool:
                if k is None or k.ts >= latest.ts - 1e-6:
                    return False
                if any(abs(k.ts - h.ts) < 1e-6 for h in hist):
                    return False
                if len(hist) >= self.history_frames:
                    return False
                hist.append(k)
                return True

            # The immediate pre-action state is the most useful comparison.
            # The first decision snapshot is the task's starting state and is
            # kept even for long tasks; raw recent animation frames used to
            # crowd both out because their span was only ~1.2 seconds.
            add_anchor(self.last_action_before)
            add_anchor(self._task_initial)
            left = self.history_frames - len(hist)
            if left > 0:
                candidates: list[Keyframe] = []
                for k in reversed(self._step_history):
                    if latest.ts - k.ts > self.history_span_s:
                        continue
                    if k.ts >= latest.ts - 1e-6:
                        continue
                    if any(abs(k.ts - h.ts) < 1e-6 for h in hist):
                        continue
                    if any(abs(k.ts - c.ts) < 1e-6 for c in candidates):
                        continue
                    candidates.append(k)  # newest first, then reverse below
                candidates.reverse()  # chronological for an even spread
                if len(candidates) > left:
                    # Spread the remaining slots across the recent window,
                    # biased toward the newest end (1/left .. 1.0).
                    n = len(candidates)
                    picked: list[int] = []
                    for i in range(left):
                        idx = int(round((i + 1) / float(left) * (n - 1)))
                        while idx in picked and idx > 0:
                            idx -= 1
                        picked.append(idx)
                    candidates = [candidates[i] for i in sorted(picked)]
                hist.extend(candidates)
            hist.sort(key=lambda k: k.ts)
        specs: list[FrameSpec] = []
        hist_tokens = 0
        for k in hist:
            low = self._get_lowres(k)
            if low is None:
                continue
            age = max(0.0, latest.ts - k.ts)
            if k is self.last_action_before:
                role = "动作前画面"
            elif k is self._task_initial:
                role = "任务起点"
            else:
                role = "历史步快照"
            specs.append(FrameSpec(
                ts=-age, emb=low[0], grid=low[1],
                label="%s t=-%.2fs 变化=%.2f" % (role, age, k.score),
            ))
            hist_tokens += int(low[2])
        specs.append(FrameSpec(
            ts=0.0, emb=latest.emb, grid=latest.grid,
            label="当前画面（最新，执行依据） t=0.00s 变化=%.2f" % latest.score,
        ))
        return specs, latest, {
            "history_sent": len(specs) - 1,
            "history_tokens": hist_tokens,
            "current_tokens": int(latest.tokens),
            "window_tokens": hist_tokens + int(latest.tokens),
            "history_prefetched": sum(1 for k in hist if getattr(k, "low_emb", None) is not None),
        }

    def _is_literal(self) -> bool:
        ins = self.instruction or ""
        return any(m in ins for m in LITERAL_DIRECTIVE_MARKERS)

    def _is_robot(self) -> bool:
        ins = self.instruction or ""
        return any(m in ins for m in ROBOT_DIRECTIVE_MARKERS)

    def _question_robot(self) -> str:
        """Robot autonomy prompt: task + spatial-memory brief + recent actions."""
        ins = (self.instruction or "").replace("【机器人模式】", "").replace("[机器人模式]", "").strip()
        lines = ["任务：" + ins]
        if self._robot_context:
            lines.append("【空间记忆与本体状态】（监督器按激光地图/地标/里程计生成，是真实位姿；按它导航）\n"
                         + self._robot_context)
        else:
            lines.append("【空间记忆与本体状态】暂无简报（还没有地图/位姿数据）")
        if self._progress and self._progress != self._plan:
            lines.append("进度备忘：" + self._progress)
        if self._repeat_note:
            lines.append("拦截：" + self._repeat_note)
        if self._invalid_note:
            lines.append(self._invalid_note)
        recent = self.steps[-self.recent_steps:] if self.recent_steps else []
        if recent:
            lines.append("最近动作（后新）：")
            for st in recent:
                line = "- %d %s" % (st.get("step", 0), describe_action(st.get("action")))
                if st.get("executed") is False:
                    line += "；未执行:" + str(st.get("error") or "unknown")
                elif st.get("executed") is True:
                    if st.get("post_changed") is False:
                        line += "；已执行·画面无明显变化（可能被挡）"
                    else:
                        line += "；已执行"
                lines.append(line)
        lines.append("按最后一张[当前画面]和空间记忆决定下一步，输出 1~3 行动作（默认 1 行；确定的连续动作可一次给出多行，每行一个动作）。")
        return "\n".join(lines)

    def _question(self) -> str:
        if self._is_robot():
            return self._question_robot()
        if self._is_literal():
            # Fast path: the whole prompt is the literal directive plus one
            # short anchoring line; skips plan/progress/recent boilerplate.
            return (self.instruction or "").strip() + "\n只输出上面那一行动作本身，不要解释。"
        lines = ["用户任务：" + self.instruction]
        if self.target.get("screen"):
            lines.append(
                "当前目标是整个桌面：先看清画面里各窗口的标题和内容，确认哪个窗口属于任务；"
                "目标窗口不在画面中时，用 key Win 打开开始菜单搜索程序名（或 key Win+R 输入程序名）打开它；"
                "被遮挡时用任务栏或 Alt+Tab 切换；不要点击其他窗口；坐标是整个桌面的 0..1000 归一化坐标。")
        elif self.target.get("hwnd") or self.target.get("kind") == "window":
            lines.append("当前目标是单个窗口：坐标是该窗口画面内的 0..1000 归一化坐标。")
        if self._plan:
            lines.append("计划（仅作参考；与当前画面不符或已失败时按画面换方法）：" + self._plan)
            if self._plan_criteria:
                lines.append("完成标准：" + "；".join(
                    str(c).strip() for c in self._plan_criteria))
        if self._progress and self._progress != self._plan:
            lines.append("上轮进度（按当前画面核对）：" + self._progress)
        elif self._plan:
            lines.append("进度：未更新。简单任务不要写 progress；只有多对象/计数任务完成完整子目标时，才在动作下一行写 progress ≤15字。")
        else:
            lines.append("进度：规划未生成。先用简短 progress 写目标数量和完成条件，不要只写“继续”。")
        if self._repeat_note:
            lines.append("拦截：" + self._repeat_note)
        if self._invalid_note:
            lines.append(self._invalid_note)
        if self._audit_note:
            lines.append("验收：" + self._audit_note)
        recent = self.steps[-self.recent_steps:] if self.recent_steps else []
        if recent:
            lines.append("最近动作（后新）：")
            for st in recent:
                line = "- 第%d步 %s" % (st.get("step", 0), describe_action(st.get("action")))
                if st.get("executed") is False:
                    line += "；未执行:" + str(st.get("error") or "unknown")
                elif st.get("executed") is True:
                    line += "；已执行"
                    changed = st.get("post_changed")
                    if changed is None:
                        changed = st.get("post_reason") in ("change", "moderate")
                    if changed is False:
                        act_name = str((st.get("action") or {}).get("action") or "")
                        if act_name == "wait":
                            line += "，无明显变化"
                        elif act_name in ("click", "double_click", "right_click"):
                            line += ("，无明显变化（若点击的是输入框/文本区，可能只是获得焦点："
                                     "下一步直接 type 输入，不要反复点击；若点击的是按钮/链接且"
                                     "没出现预期界面，再换位置或换方法）")
                        else:
                            line += "，无明显变化：不要原样重复；核对目标，或换控件/滚动/返回/换策略"
                    elif changed is True:
                        delta = st.get("post_delta")
                        if delta is not None:
                            line += "，画面变化=%s" % delta
                        else:
                            line += "，画面变化=%s" % st.get("post_score")
                lines.append(line)
        lines.extend([
            "按最后一张[当前画面]决定下一步，只输出一行简短动作（如 click X Y 或 done 总结）；用户要求全部完成才 done。",
        ])
        return "\n".join(lines)

    async def _generate_action(self, tid: int) -> dict[str, Any]:
        # Low-resolution history embeddings are computed only now.  Keep that
        # (and the blocking HTTP model call) off the WebSocket event loop so
        # frames/instructions continue to arrive while the model is thinking.
        gen_started = time.perf_counter()
        ctx = await asyncio.to_thread(self._select_context)
        select_s = round(time.perf_counter() - gen_started, 3)
        self.stats["last_select_s"] = select_s
        if ctx is None:
            return {"kind": "no_frames"}
        specs, snap, ctxmeta = ctx
        if self.runtime is not None and self.history_frames > 0:
            # This snapshot may be offered as history on the next step.  Encode
            # its low-res copy in the background while the model call runs, so
            # the next _select_context() does not touch the visual encoder.
            self.runtime.request_lowres(snap)
        question = self._question()
        self.stats["prompt_calls"] += 1
        t0 = time.perf_counter()
        if self._is_literal():
            system_prompt, guided_regex = LITERAL_SYSTEM, ACTION_GUIDED_REGEX
        elif self._is_robot():
            system_prompt, guided_regex = ROBOT_SYSTEM, ROBOT_GUIDED_REGEX
        else:
            system_prompt, guided_regex = SESSION_SYSTEM, ACTION_GUIDED_REGEX
        is_robot = self._is_robot()
        try:
            if is_robot:
                # Robot mode: stream tokens and return early once the answer is
                # a complete terminal response (done / full 3-action batch).
                res = await asyncio.to_thread(
                    ask_with_frames, question, specs,
                    system_prompt=system_prompt,
                    max_tokens=self.max_tokens,
                    guided_regex=guided_regex, timeout=120.0,
                    stream=True, early_stop=robot_early_stop,
                )
            else:
                res = await asyncio.to_thread(
                    ask_with_frames, question, specs,
                    system_prompt=system_prompt,
                    max_tokens=self.max_tokens,
                    guided_regex=guided_regex, timeout=120.0,
                )
        except Exception as e:
            self.last_error = "model: %s: %s" % (type(e).__name__, e)
            return {"kind": "error", "error": self.last_error}
        latency = time.perf_counter() - t0
        if self.task_id != tid:
            return {"kind": "preempted"}
        raw = getattr(res, "raw", None) or {}
        self.stats["last_latency_s"] = round(latency, 3)
        self.stats["last_prompt_tokens"] = int(getattr(res, "prompt_tokens", 0) or 0)
        self.stats["last_multimodal_tokens"] = int(getattr(res, "multimodal_tokens", 0) or 0)
        self.stats["last_completion_tokens"] = int(getattr(res, "completion_tokens", 0) or 0)
        self.stats["last_streamed"] = bool(raw.get("_streamed"))
        self.stats["last_stopped_early"] = bool(raw.get("_stopped_early"))
        self.stats["last_history_frames"] = ctxmeta["history_sent"]
        self.stats["last_history_tokens"] = ctxmeta["history_tokens"]
        self.stats["last_history_prefetched"] = ctxmeta.get("history_prefetched", 0)
        answer = getattr(res, "answer", "")
        if is_robot:
            actions = parse_actions(answer)
            action = actions[0] if actions else None
        else:
            actions = []
            action = parse_action(answer)
        if action is None:
            return {"kind": "invalid", "answer": answer,
                    "latency": latency, "snap": snap}
        # Literal directives copy a fixed line and do not depend on pixel
        # positions, so a frame that changed while the model was thinking
        # must not discard the answer (re-generating costs a full model call).
        stale, metrics = ((False, None) if (self._is_literal() or is_robot)
                          else self._stale_check(snap, action))
        if stale:
            return {"kind": "stale", "snap": snap, "latency": latency,
                    "answer": answer, "action": action,
                    "metrics": metrics}
        return {
            "kind": "action", "action": action,
            "actions": actions if is_robot else [action],
            "answer": answer,
            "latency": latency, "select_s": select_s, "snap": snap, "ctx": ctxmeta,
            "prompt_tokens": int(getattr(res, "prompt_tokens", 0) or 0),
            "multimodal_tokens": int(getattr(res, "multimodal_tokens", 0) or 0),
            "completion_tokens": int(getattr(res, "completion_tokens", 0) or 0),
        }

    async def _generate_plan(self, tid: int) -> None:
        """Make the plan once, before the first action.

        Progress made per action is intentionally free-form and optional in
        normal action responses.  This one-time call keeps the explicit
        requirements (especially counts like "5 articles") in every later
        action prompt without paying for it in the action loop.
        """
        if self._plan_ready:
            return
        self._plan_ready = True
        if (any(m in (self.instruction or "") for m in LITERAL_DIRECTIVE_MARKERS)
                or self._is_robot()):
            self._plan = (self.instruction or "").strip()[:200]
            self._plan_criteria = []
            self.stats["plan_skipped"] = int(self.stats.get("plan_skipped", 0)) + 1
            why = "机器人自主模式" if self._is_robot() else "逐字动作指令"
            self._event("plan", why + "，跳过任务规划调用：" + self._plan.replace("\n", " ")[:140])
            return
        ctx = await asyncio.to_thread(self._select_context)
        if self.task_id != tid:
            return
        if ctx is None:
            self._event("error", "还没有当前画面，无法生成任务计划；先按用户原话执行")
            return
        specs, _snap, _ctxmeta = ctx
        self.stats["plan_calls"] = int(self.stats.get("plan_calls", 0)) + 1
        self.stats["prompt_calls"] += 1
        q = (
            "用户任务：" + self.instruction + "\n"
            "请先根据当前屏幕确定完成标准，再给出可执行计划。"
            "用户任务中明确的数量和对象必须出现在 criteria 中；"
            "数量任务必须把“全部完成”作为可核验条目，而不是用最终页面出现某个按钮代替。"
        )
        t0 = time.perf_counter()
        try:
            res = await asyncio.to_thread(
                ask_with_frames, q, specs, system_prompt=PLAN_SYSTEM,
                max_tokens=220, response_format=PLAN_RESPONSE_FORMAT, timeout=120.0,
            )
        except Exception as e:
            self._event("error", "任务规划调用失败：%s: %s" % (type(e).__name__, e))
            self.last_error = "plan: %s: %s" % (type(e).__name__, e)
            return
        if self.task_id != tid:
            return
        self.stats["last_plan_latency_s"] = round(time.perf_counter() - t0, 3)
        obj = parse_json_object(getattr(res, "answer", ""))
        if not isinstance(obj, dict):
            self._event("error", "任务规划返回无效 JSON；先按用户原话执行")
            return
        plan = str(obj.get("plan") or "").strip()
        raw_criteria = obj.get("criteria") or []
        if isinstance(raw_criteria, str):
            raw_criteria = [raw_criteria]
        criteria = []
        if isinstance(raw_criteria, list):
            for item in raw_criteria:
                text = str(item).strip()
                if text:
                    criteria.append(text[:240])
        criteria = criteria[:8]
        if not plan and not criteria:
            self._event("error", "任务规划没有返回内容；先按用户原话执行")
            return
        self._plan = plan[:800]
        self._plan_criteria = criteria
        display = self._plan
        if criteria:
            display += "\n完成标准：\n" + "\n".join("- " + c for c in criteria)
        self._event("plan", "任务计划：" + display[:900])

    async def _audit_completion(self, tid: int, summary: str,
                                proposed_progress: str) -> dict[str, Any] | None:
        """Strict second-opinion audit before accepting a model's ``done``.

        The normal action prompt is optimised for moving the agent forward.  It
        has repeatedly cut multi-item tasks short (one bookmarked article out of
        five).  Only the terminal decision pays for this extra call, so the
        per-action latency is unchanged.  Any uncertainty or absence of enough
        evidence means incomplete.
        """
        if self.task_id != tid:
            return None
        self.stats["completion_audits"] = int(self.stats.get("completion_audits", 0)) + 1
        trace = self.steps[-16:]
        lines = [
            "原始用户任务：" + self.instruction,
            "Agent 开局计划：" + (self._plan or "(无)"),
            "Agent 当前过程备忘：" + (proposed_progress or self._progress or "(无)"),
            "Agent 现在宣称完成：" + str(summary or "(无 summary)"),
            "最近 %d 步真实动作记录（越靠后越新）：" % len(trace),
        ]
        if self._plan_criteria:
            lines.insert(2, "开局验收条件：" + "；".join(self._plan_criteria))
        for st in trace:
            lines.append("- 第%s步：%s；%s" % (
                st.get("step", "?"), describe_action(st.get("action")),
                ("已执行" if st.get("executed") else
                 ("未执行：" + str(st.get("error") or "unknown") if st.get("executed") is False
                  else "状态未知"))))
            changed = st.get("post_changed")
            if changed is True:
                lines.append("  动作后画面有变化。")
            elif changed is False:
                lines.append("  动作后画面无明显变化。")
        lines.extend([
            "请严格验收：用户要求的每一件事、每一个对象、任务中明确的数量是否全部完成？",
            "不要接受“已完成”的自述；只有当前画面和上述动作记录确实支持全部完成才判 complete。",
            "如果只完成一部分、只打开但没有后续处理、数量不足、还需要操作、或证据不足，判 incomplete，"
            "并具体说明还缺什么。",
        ])
        ctx = await asyncio.to_thread(self._select_context)
        if self.task_id != tid:
            return None
        if ctx is None:
            return {"verdict": "incomplete", "reason": "当前没有可用画面，无法验收"}
        specs, _snap, _ctxmeta = ctx
        self.stats["prompt_calls"] += 1
        t0 = time.perf_counter()
        try:
            res = await asyncio.to_thread(
                ask_with_frames, "\n".join(lines), specs,
                system_prompt=COMPLETION_AUDIT_SYSTEM, max_tokens=160,
                response_format=AUDIT_RESPONSE_FORMAT, timeout=120.0,
            )
        except Exception as e:
            self.last_error = "audit: %s: %s" % (type(e).__name__, e)
            return {"verdict": "incomplete", "reason": "验收模型调用失败：" + self.last_error}
        latency = time.perf_counter() - t0
        if self.task_id != tid:
            return None
        self.stats["last_audit_latency_s"] = round(latency, 3)
        obj = parse_json_object(getattr(res, "answer", ""))
        if not isinstance(obj, dict) or obj.get("verdict") not in ("complete", "incomplete"):
            return {"verdict": "incomplete",
                    "reason": "验收输出无效：%s" % str(getattr(res, "answer", ""))[:200]}
        return {
            "verdict": str(obj.get("verdict")),
            "reason": str(obj.get("reason") or "").strip()[:500],
            "latency": round(latency, 3),
        }

    # ------------------------------------------------------------------ driver
    async def _drive_loop(self) -> None:
        while not self._closed:
            if not self.task_active:
                self._wake.clear()
                try:
                    await self._wake.wait()
                except asyncio.CancelledError:
                    raise
                continue
            tid = self.task_id
            try:
                await self._run_task(tid)
            except asyncio.CancelledError:
                raise
            except Exception as e:
                self.last_error = "driver: %s: %s" % (type(e).__name__, e)
                self._event("error", self.last_error)
                if self.task_id == tid:
                    self.task_active = False
                    self.busy = False

    async def _pull_robot_context(self, tid: int) -> None:
        """Robot mode: ask the supervisor for a fresh spatial-memory brief.

        Emits {"type":"context_request","seq":N,"step":...} and waits (bounded)
        for the matching {"type":"context","seq":N}.  On timeout the previous
        brief is reused and stats.context_timeouts is incremented.
        """
        if not self._is_robot() or self.ws is None:
            return
        self._robot_ctx_seq += 1
        seq = self._robot_ctx_seq
        fut: asyncio.Future = asyncio.get_running_loop().create_future()
        self._robot_ctx_fut = fut
        await self._emit({"type": "context_request", "task_id": tid,
                          "seq": seq, "step": len(self.steps)})
        t0 = time.perf_counter()
        try:
            await asyncio.wait_for(fut, timeout=self.robot_context_timeout_s)
            self.stats["last_context_wait_s"] = round(time.perf_counter() - t0, 3)
        except asyncio.TimeoutError:
            self.stats["context_timeouts"] = int(self.stats.get("context_timeouts", 0)) + 1
        except asyncio.CancelledError:
            raise
        finally:
            if self._robot_ctx_fut is fut:
                self._robot_ctx_fut = None

    async def _run_task(self, tid: int) -> None:
        self.busy = True
        stale = 0
        invalid = 0
        exec_fail = 0
        last_action_key = ""
        last_action_name = ""
        last_action_obj: dict[str, Any] | None = None
        last_exec_action: dict[str, Any] | None = None
        no_change_streak = 0
        action_was_repeat = False
        repeat_blocked = 0
        try:
            while (not self._closed and self.task_id == tid and self.task_active):
                t_cycle = time.perf_counter()
                k = await self._wait_for_any_keyframe(tid)
                if self.task_id != tid:
                    return
                if k is None:
                    self._task_error(tid, "还没有收到关键帧（请检查画面是否在变化/是否发送了帧）")
                    return
                if self._await_fresh_after:
                    k = await self._wait_for_fresh_keyframe(tid, self._await_fresh_after)
                    if self.task_id != tid:
                        return
                    if k is None:
                        self._task_error(tid, "动作后 %.1fs 内没有新的关键帧（窗口可能被关闭/最小化/遮挡）"
                                         % self.fresh_timeout_s)
                        return
                    changed = self._did_action_change_screen(k, last_exec_action)
                    delta = self._post_delta_score(self.last_action_before, k,
                                                   last_exec_action)
                    metrics = self._delta_metrics(self.last_action_before, k,
                                                  last_exec_action)
                    # Event-driven post-action settle: don't blindly sleep for
                    # the full window.  A later keyframe with a material
                    # change wakes this wait immediately; post_settle_s is
                    # only the upper bound for a genuinely unchanged screen.
                    if not changed and last_action_name != "wait":
                        k = await self._wait_for_post_settle(tid, k, last_exec_action)
                        if self.task_id != tid:
                            return
                        changed = self._did_action_change_screen(k, last_exec_action)
                        delta = self._post_delta_score(self.last_action_before, k,
                                                       last_exec_action)
                        metrics = self._delta_metrics(self.last_action_before, k,
                                                      last_exec_action)
                    self._await_fresh_after = 0.0
                    if self.steps:
                        prev = self.steps[-1]
                        prev["post_reason"] = k.reason
                        prev["post_score"] = round(float(k.score), 4)
                        prev["post_delta"] = None if delta is None else round(delta, 4)
                        if metrics is not None:
                            prev["post_global"] = round(float(metrics["global"] or 0.0), 4)
                            prev["post_tile"] = round(float(metrics["tile"] or 0.0), 4)
                            prev["post_region"] = (None if metrics["region"] is None
                                                   else round(float(metrics["region"]), 4))
                        prev["post_changed"] = bool(changed)
                        if changed:
                            no_change_streak = 0
                            repeat_blocked = 0
                        elif last_action_name == "wait":
                            pass
                        elif last_action_name == "note" and self._is_robot():
                            # v6.3: a robot `note` is a pure labelling action; it
                            # never moves the base, so it must not arm the repeat
                            # guard for the next step (run10: note 厨房 → blocked).
                            pass
                        elif action_was_repeat:
                            no_change_streak += 1
                        else:
                            # The action just executed was a fresh gesture that
                            # produced no visible change.  Allow one alternative
                            # gesture, but do not let the model retry the same
                            # spot (or its immediate neighbour) indefinitely.
                            no_change_streak = 1

                if not self._plan_ready:
                    await self._generate_plan(tid)
                    if self.task_id != tid:
                        return
                t_wait_done = time.perf_counter()
                if self._is_robot():
                    # v6 · fresh pose + map brief right before this decision.
                    await self._pull_robot_context(tid)
                    if self.task_id != tid:
                        return
                out = await self._generate_action(tid)
                t_gen_done = time.perf_counter()
                kind = out.get("kind")
                if kind == "preempted" or self.task_id != tid:
                    return
                if kind in ("error", "no_frames"):
                    invalid += 1
                    self._event("error", "模型调用失败: %s" % out.get("error", kind))
                    if invalid > 2:
                        self._task_error(tid, "模型连续调用失败")
                        return
                    await asyncio.sleep(0.2)
                    continue
                if kind == "stale":
                    self.stats["stale_drops"] += 1
                    stale += 1
                    # A material change appeared while the model was thinking,
                    # so a previous keepalive is not evidence of no progress.
                    no_change_streak = 0
                    repeat_blocked = 0
                    m = out.get("metrics") or {}
                    self.stats["last_stale_global"] = round(
                        float(m.get("global") or 0.0), 4)
                    self.stats["last_stale_tile"] = round(
                        float(m.get("tile") or 0.0), 4)
                    self.stats["last_stale_region"] = (
                        None if m.get("region") is None
                        else round(float(m["region"]), 4))
                    if stale <= self.max_stale_retries:
                        self._event("stale", "画面仍在变化，丢弃本次结果；等待后按最新画面重试")
                        await asyncio.sleep(0.05)
                        continue
                    self._task_error(tid, "画面持续变化，已丢弃过期动作；请稍后重新发送指令")
                    return
                if kind == "invalid":
                    self.stats["invalid_outputs"] += 1
                    invalid += 1
                    self._event("error", "模型没有返回合法动作 JSON: %s"
                                % str(out.get("answer") or "")[:240])
                    self._invalid_note = (
                        "系统提示：你上一次的输出不是合法动作 JSON（%s）。"
                        "请只输出一个纯 JSON 对象，所有键名都用双引号，不要输出 XML 标签或代码围栏。"
                        % str(out.get("answer") or "").replace("\n", " ")[:180]
                    )
                    if invalid > 2:
                        self._task_error(tid, "模型连续没有返回合法 JSON")
                        return
                    continue
                if kind != "action":
                    return

                # a fresh, non-stale action from here on
                stale = 0
                invalid = 0
                self._invalid_note = ""
                actions_list = out.get("actions") or [out["action"]]
                if not isinstance(actions_list, list) or not actions_list:
                    actions_list = [out["action"]]
                snap = out["snap"]
                batch_size = len(actions_list)
                for batch_idx, action in enumerate(actions_list):
                    if self.task_id != tid or not self.task_active:
                        return
                    step_no = len(self.steps) + 1
                    if action.get("action") == "done":
                        proposed_progress = str(action.get("progress") or "").strip()[:800]
                        summary = str(action.get("summary") or "已完成")
                        if self._is_robot():
                            # Robot autonomy mode: `done` closes the phase immediately.
                            # The local supervisor checks the real world state (telemetry),
                            # not the model's claim; no second model call is paid here.
                            if proposed_progress:
                                self._progress = proposed_progress
                            self.steps.append({
                                "step": step_no, "task_id": tid,
                                "action": action, "action_id": uuid.uuid4().hex[:12],
                                "answer": out.get("answer", "")[:600],
                                "latency_s": round(float(out.get("latency", 0.0)), 3),
                                "prompt_tokens": out.get("prompt_tokens"),
                                "multimodal_tokens": out.get("multimodal_tokens"),
                                "completion_tokens": out.get("completion_tokens"),
                                "history_frames": out["ctx"].get("history_sent"),
                                "window_tokens": out["ctx"].get("window_tokens"),
                                "snapshot_ts": round(snap.ts, 3),
                                "audit_reason": "robot-mode: accepted without model audit (supervisor verifies world state)",
                            })
                            self._event("done", summary)
                            self.task_active = False
                            self.busy = False
                            await self._emit({"type": "task_done", "task_id": tid,
                                              "summary": summary, "steps": len(self.steps)})
                            return
                        audit = await self._audit_completion(tid, summary, proposed_progress)
                        if self.task_id != tid or audit is None:
                            return
                        if audit.get("verdict") != "complete":
                            self.stats["done_rejections"] = int(
                                self.stats.get("done_rejections", 0)) + 1
                            self._audit_rejections += 1
                            reason = str(audit.get("reason") or "没有通过完成验收")
                            self._audit_note = (
                                "你刚才提交的 done 没有生效，验收未通过。"
                                "缺少/问题：" + reason +
                                " 请继续操作补齐。只有把用户要求的全部动作和数量都完成后才能再次 done；"
                                "不要只重复 done，也不要把部分完成说成完成。"
                            )
                            self._event("done_rejected",
                                        "完成验收未通过（%d/3）：%s"
                                        % (self._audit_rejections, reason))
                            if self._audit_rejections >= 3:
                                self._task_error(
                                    tid, "Agent 连续 3 次宣布完成但未通过验收：%s" % reason)
                                return
                            await asyncio.sleep(0.15)
                            continue
                        if proposed_progress:
                            if not self._plan:
                                self._plan = proposed_progress
                            self._progress = proposed_progress
                        proposed_plan = str(action.get("plan") or "").strip()[:800]
                        if proposed_plan:
                            self._plan = proposed_plan
                        self._audit_note = ""
                        self._event("audit", "完成验收通过：" +
                                    str(audit.get("reason") or ""))
                        self.steps.append({
                            "step": step_no, "task_id": tid,
                            "action": action, "action_id": uuid.uuid4().hex[:12],
                            "answer": out.get("answer", "")[:600],
                            "latency_s": round(float(out.get("latency", 0.0)), 3),
                            "prompt_tokens": out.get("prompt_tokens"),
                            "multimodal_tokens": out.get("multimodal_tokens"),
                            "completion_tokens": out.get("completion_tokens"),
                            "history_frames": out["ctx"].get("history_sent"),
                            "window_tokens": out["ctx"].get("window_tokens"),
                            "snapshot_ts": round(snap.ts, 3),
                            "audit_reason": str(audit.get("reason") or "")[:500],
                        })
                        self._event("done", summary)
                        self.task_active = False
                        self.busy = False
                        await self._emit({"type": "task_done", "task_id": tid,
                                          "summary": summary,
                                          "steps": len(self.steps)})
                        return

                    action_id = uuid.uuid4().hex[:12]
                    action_name = str(action.get("action") or "")
                    action_key = action_signature(action)
                    if action_name != "wait" and not (action_name == "note" and self._is_robot()):
                        same_gesture = action_key == last_action_key
                        nearby = near_click(action, last_action_obj)
                        if (same_gesture or nearby) and no_change_streak >= 1:
                            repeat_blocked += 1
                            self.stats["repeat_blocks"] = int(self.stats.get("repeat_blocks", 0)) + 1
                            self._event("repeat_rejected",
                                        "重复/邻近动作未执行（%d/3）：%s"
                                        % (repeat_blocked, describe_action(action)),
                                        action_id=action_id)
                            what = ("与上一步完全相同" if same_gesture
                                    else "与上一步几乎点在同一个区域")
                            if self._is_robot():
                                self._repeat_note = (
                                    "你刚才的 %s 与上一步相同且画面无明显变化，已被拦截、没有执行（不是任务完成）。"
                                    "多半是撞到墙/家具被挡住了：改用 A 或 D 转向（约 0.2~0.3 秒 ≈ 20~30°）再走，"
                                    "或用 S 后退、换别的按键；不要重复同一动作。"
                                    % describe_action(action))
                            else:
                                self._repeat_note = (
                                    "你刚才提出的 %s %s，且上一步执行后画面没有明显变化；"
                                    "这次动作已被系统拦截、没有执行（不是任务完成）。"
                                    "如果刚才点击的是输入框/文本区（只是获得焦点、画面无明显变化），"
                                    "下一步直接 type 输入文字，不要反复点击；"
                                    "需要等页面加载就用 wait；否则请重新核对目标，换控件/动作或滚动/返回，"
                                    "不要只挪几个像素再点同一区域。"
                                    "不要再次提交同一个/相邻坐标的同一动作。"
                                    % (describe_action(action), what)
                                )
                            if repeat_blocked >= 3:
                                self.stats["repeat_stops"] = int(self.stats.get("repeat_stops", 0)) + 1
                                self._event("repeat_stopped",
                                            "模型连续 3 次提交同一个/相邻的无效动作，已停止本轮任务")
                                self._task_error(tid, "模型连续 3 次提交同一个/相邻区域的无效动作，已停止本轮任务；"
                                                      "任务尚未完成，请重新发送指令或换个说法")
                                return
                            await asyncio.sleep(0.15)
                            break
                        repeat_blocked = 0
                        self._repeat_note = ""
                        action_was_repeat = action_key == last_action_key
                        if not action_was_repeat:
                            no_change_streak = 0
                        last_action_key = action_key
                        last_action_name = action_name
                        last_action_obj = dict(action)
                    else:
                        action_was_repeat = False
                        last_action_name = "wait"
                        self._repeat_note = ""
                    proposed_progress = str(action.get("progress") or "").strip()[:800]
                    if proposed_progress:
                        if not self._plan:
                            self._plan = proposed_progress
                        self._progress = proposed_progress
                    proposed_plan = str(action.get("plan") or "").strip()[:800]
                    if proposed_plan:
                        self._plan = proposed_plan
                    rec = {
                        "step": step_no, "task_id": tid, "action_id": action_id,
                        "action": action, "answer": out.get("answer", "")[:600],
                        "latency_s": round(float(out.get("latency", 0.0)), 3),
                        "wait_s": round(t_wait_done - t_cycle, 3) if batch_idx == 0 else 0.0,
                        "gen_s": round(t_gen_done - t_wait_done, 3) if batch_idx == 0 else 0.0,
                        "select_s": out.get("select_s"),
                        "batch_index": batch_idx,
                        "batch_size": batch_size,
                        "prompt_tokens": out.get("prompt_tokens"),
                        "multimodal_tokens": out.get("multimodal_tokens"),
                        "completion_tokens": out.get("completion_tokens"),
                        "history_frames": out["ctx"].get("history_sent"),
                        "window_tokens": out["ctx"].get("window_tokens"),
                        "snapshot_ts": round(snap.ts, 3),
                        "progress": proposed_progress,
                    }
                    self.steps.append(rec)
                    self.stats["actions_sent"] += 1

                    fut = asyncio.get_running_loop().create_future()
                    self._pending_future = fut
                    self._pending_action = {"action_id": action_id, "snapshot": snap,
                                            "step": rec, "task_id": tid}
                    t_emit = time.perf_counter()
                    await self._emit({
                        "type": "action", "task_id": tid, "step": step_no,
                        "action_id": action_id, "action": action,
                        "snapshot_ts": snap.ts, "latency_s": rec["latency_s"],
                        "window_tokens": rec["window_tokens"],
                        "history_frames": rec["history_frames"],
                        "batch_index": batch_idx, "batch_size": batch_size,
                    })
                    try:
                        result = await asyncio.wait_for(fut, timeout=self.action_timeout_s)
                    except asyncio.TimeoutError:
                        rec["executed"] = False
                        rec["error"] = "等待本地执行结果超时"
                        self._task_error(tid, "等待本地执行结果超时")
                        return
                    finally:
                        self._pending_future = None
                        self._pending_action = None
                    if self.task_id != tid or result.get("preempted"):
                        return
                    rec["executed"] = bool(result.get("executed"))
                    rec["error"] = str(result.get("error") or "")
                    rec["action_ts"] = result.get("action_ts")
                    if result.get("exec") is not None:
                        rec["exec"] = result.get("exec")
                        self.stats["actions_executed"] += int(bool(result.get("executed")))
                    if result.get("executed"):
                        self._exec_failure_streak = 0
                        last_exec_action = dict(action)
                        if snap is not None:
                            if self._task_initial is None:
                                self._task_initial = snap
                            if batch_idx == 0:
                                self._step_history.append(snap)
                        self._last_action_before = snap
                        self.last_action_before = snap
                        self.last_action_ts = float(result.get("action_ts") or time.time())
                        self._await_fresh_after = self.last_action_ts
                        if self.runtime is not None:
                            # Even an unchanged screen must produce a post-action
                            # keyframe so the next decision sees an explicit
                            # action result, rather than waiting for the gate's
                            # keepalive interval to happen to fire.
                            self.runtime.request_keyframe(
                                self.last_action_ts + self.fresh_grace_s)
                        self.epoch += 1
                        self._event("action", "执行: %s" % describe_action(action),
                                    action_id=action_id)
                    else:
                        self.stats["action_failures"] += 1
                        exec_fail += 1
                        no_change_streak = 0
                        self._event("error", "本地未执行: %s"
                                    % (result.get("error") or describe_action(action)))
                        if exec_fail >= 3:
                            self._task_error(tid, "连续 3 次动作没有执行成功")
                            return
                        await asyncio.sleep(0.1)
                        break
                    rec["ack_s"] = round(time.perf_counter() - t_emit, 3)
                    rec["cycle_s"] = round(time.perf_counter() - t_cycle, 3)
                    if result.get("executed") and self._is_literal() and not self._is_robot():
                        # A literal directive is exactly ONE action: once it has
                        # executed the task is complete.  Do not start another
                        # model call (it would only copy the same line again and
                        # keep the driver busy, delaying the next instruction).
                        self.task_active = False
                        self.busy = False
                        self._event("done", "逐字动作已执行: " + describe_action(action),
                                    action_id=action_id)
                        await self._emit({"type": "task_done", "task_id": tid,
                                          "summary": "已执行 " + describe_action(action),
                                          "steps": len(self.steps)})
                        return
        finally:
            if self.task_id == tid:
                self.busy = False

    def _task_error(self, tid: int, text: str) -> None:
        if self.task_id != tid:
            return
        self.task_active = False
        self.busy = False
        self.last_error = text[:500]
        self._event("error", text)

    # ------------------------------------------------------------------ state
    def _compact_stream(self) -> dict[str, Any]:
        rt = self.runtime
        if rt is None:
            return {"ready": False}
        st = rt.state()
        kf = st.get("keyframe") or {}
        return {
            "ready": bool(st.get("running")),
            "capture": st.get("capture"),
            "keyframe": {k: kf.get(k) for k in (
                "encoded", "skipped", "change", "moderate", "keepalive", "fresh", "encode_fps",
                "encode_ms_ema", "encode_lag_ms_ema", "stored", "last",
                "tokens_last", "window_tokens")},
            "lowres": st.get("lowres"),
            "worker_errors": st.get("worker_errors"),
            "last_error": st.get("last_error"),
        }

    def snapshot_state(self) -> dict[str, Any]:
        kfs = self._keyframes()
        last = kfs[-1] if kfs else None
        return {
            "session_id": self.session_id,
            "protocol": PROTOCOL_VERSION,
            "config": self.config_payload(),
            "task": {
                "id": self.task_id,
                "instruction": self.instruction,
                "active": self.task_active,
                "busy": self.busy,
                "epoch": self.epoch,
                "last_action_ts": self.last_action_ts,
                "progress": self._progress,
                "plan": self._plan,
                "plan_criteria": self._plan_criteria,
                "audit_rejections": self._audit_rejections,
                "robot_mode": self._is_robot(),
                "robot_context_chars": len(self._robot_context or ""),
                "robot_ctx_seq": self._robot_ctx_seq,
                "robot_ctx_applied": self._robot_ctx_applied,
            },
            "stream": self._compact_stream(),
            "latest": last.to_dict() if last else None,
            "age_s": round(time.time() - last.ts, 3) if last else None,
            "ring_frames": len(kfs),
            "stats": dict(self.stats),
            "steps": self.steps[-20:],
            "events": list(self.events)[-60:],
            "last_error": self.last_error,
            "uptime_s": round(time.time() - self._server_started, 1),
        }

    async def _state_loop(self) -> None:
        try:
            while not self._closed:
                await self._emit({"type": "state", "state": self.snapshot_state()})
                await asyncio.sleep(0.4)
        except asyncio.CancelledError:
            pass

    async def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        self.task_active = False
        fut = self._pending_future
        if fut is not None and not fut.done():
            fut.set_result({"preempted": True})
        cfut = self._robot_ctx_fut
        if cfut is not None and not cfut.done():
            cfut.set_result(-1)
        self._wake.set()
        for t in (self._state_task, self._driver):
            if t is not None and not t.done():
                t.cancel()
        await asyncio.gather(*(t for t in (self._state_task, self._driver) if t is not None),
                             return_exceptions=True)
        if self.runtime is not None:
            try:
                self.runtime.close()
            except Exception:
                pass
        self.ws = None


class SessionManager:
    """Maps WebSocket paths to isolated sessions for the FastAPI app."""

    def __init__(self, encoder_getter: Callable[[], Any], max_keep: int = 0) -> None:
        self.encoder_getter = encoder_getter
        self.sessions: dict[str, ActionSession] = {}

    async def run(self, ws: Any, session_id: str) -> None:
        old = self.sessions.pop(session_id, None)
        if old is not None:
            try:
                await old.close()
            except Exception:
                pass
        try:
            encoder = self.encoder_getter()
        except Exception as e:
            try:
                await ws.send_text(json.dumps({"type": "error",
                    "error": "encoder unavailable: %s: %s" % (type(e).__name__, e)}))
            finally:
                try:
                    await ws.close(code=1011)
                except Exception:
                    pass
            return
        sess = ActionSession(session_id, encoder)
        self.sessions[session_id] = sess
        try:
            await sess.run(ws)
        finally:
            if self.sessions.get(session_id) is sess:
                self.sessions.pop(session_id, None)

    def states(self) -> list[dict[str, Any]]:
        return [s.snapshot_state() for s in self.sessions.values()]
