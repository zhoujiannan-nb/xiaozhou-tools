#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Model-autonomous robot loop for robot_home_sim.

This is NOT a task script.  It has no route, no waypoints, no planner, no
fetch/grasp engine and no action fallback.  It only:
  * opens the real simulator page in a real (visible) Chrome window,
  * captures six camera directions from the simulator,
  * sends task + structured brief + telemetry + six images to Qwen4,
  * executes the raw low-level key action the model wrote,
  * applies the model's own NOTE/SET commands to the spatial brief,
  * records every prompt, image, raw response, telemetry and action.

Read AUTONOMY.md before changing anything here.
"""
import argparse
import base64
import io
import json
import math
import os
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone, timedelta
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps
from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
TZ = timezone(timedelta(hours=8))
MODEL_ID = os.environ.get("STRATA_MODEL", "qwen4-35b-a3b-compact")
BASE_URL = os.environ.get("STRATA_BASE_URL", "http://127.0.0.1:18080/v1").rstrip("/")
API_KEY = os.environ.get("STRATA_API_KEY", "")

KEY_MAP = {
    "W": "KeyW", "A": "KeyA", "S": "KeyS", "D": "KeyD",
    "Q": "KeyQ", "E": "KeyE", "R": "KeyR", "F": "KeyF",
    "J": "KeyJ", "K": "KeyK", "Z": "KeyZ", "X": "KeyX",
    "T": "KeyT", "G": "KeyG", "H": "KeyH", "SPACE": "Space",
    "1": "Digit1", "2": "Digit2", "3": "Digit3",
    "4": "Digit4", "5": "Digit5", "6": "Digit6",
}
JOINT_NAMES = ["shoulder_pan", "shoulder_lift", "elbow_flex", "wrist_flex", "wrist_roll", "gripper"]
DIR_CAMS = [
    ("front", "前视（机器人正前方，平视）", 0, 38),
    ("left", "左视（机器人左侧）", 90, 38),
    ("right", "右视（机器人右侧）", -90, 38),
    ("rear", "后视（机器人后方）", 180, 38),
]
CAM_ORDER = ["front", "left", "right", "rear", "arm", "overview"]

CLEAN_CSS = (
    "body > *:not(#app):not(script):not(style):not(link){display:none !important;}"
)

SYSTEM_PROMPT = """你是 LENEO L-01 单臂移动操作机器人的唯一决策者。你通过多方向摄像头看真实物理仿真，自己维护结构化空间简报，并自己输出底层按键动作完成用户任务。

硬性要求：没有脚本路线、没有自动规划、没有自动取物、没有夹持辅助、没有安全兜底。每一步的方向、时长、关节和夹爪操作都必须由你自己决定；执行器只会按你写的键和毫秒数真实按键。

【控制键】每轮只执行一个动作；按下时长为你写的毫秒数。
- W / S：底盘前进 / 后退，0.45 m/s（800ms 约移动 0.33m，起停有加减速，以遥测为准）
- A / D：原地左转 / 右转，1.65 rad/s ≈ 94.5°/s（A 使 yaw 增大；800ms 约转 70°，以遥测为准）
- Q / E：升降台上升 / 下降，0.25 m/s；R / F：升降 +1cm / -1cm 微调
- 1~6：选择关节（1 shoulder_pan, 2 shoulder_lift, 3 elbow_flex, 4 wrist_flex, 5 wrist_roll, 6 gripper）
- J / K：所选关节角度增加 / 减少，1.8 rad/s ≈ 103°/s；选 6 后 J 张开夹爪、K 闭合夹爪
- H：机械臂回 HOME、升降归零、底盘停止；Space：刹车
- Z/X/T/G 是机载云台观察键；本任务每一步已自动给你六路画面，通常不需要用它们。

夹爪遥测：gripper_rad 张开≈1.57，闭合≈0.52；夹持成功显示 holding=<物品名>。夹爪必须在真实空间里套住物品并闭合才会夹住；不存在磁吸、半径吸附或自动对准。松开夹爪：选 6，按 J 让夹爪张开超过约 1.0 弧度，物品会落到下方表面。

【坐标系与朝向】x 向东、z 向南（米）。朝向只以遥测 heading_deg 为准（罗盘：0=北，90=东，180=南，270=西；facing 是文字方向）。D 是右转，使 heading_deg 增大；A 是左转，使 heading_deg 减小；转速约 94.5°/秒。要从当前朝向转到目标罗盘方向 B，先算 diff=(B-heading_deg+540)%360-180；diff>0 用 D（右转），diff<0 用 A（左转），毫秒≈|diff|/0.0945（以执行后的新遥测为准）。楼层：apt=4F 公寓，street=1F 街面。tip_local / tip_world 是夹爪中心相对底盘和世界的位置；joints_deg 给出六个关节当前角度。

【六路摄像头】每步同一时刻的图，按顺序附在文字后：front 前视、left 左视、right 右视、rear 后视、arm 机械臂夹爪近景、overview 当前楼层俯视总览。arm 画面最适合对准夹爪与目标；overview 适合确认房间位置；四向机载画面适合看路和门。不要凭空猜测，用画面核对。

【机械臂操作的关键提醒】
- ACTION 2 800 只是选中 2 号关节（选关节只需 80~120ms），不会转动任何关节！选中后必须再输出 ACTION J <ms> 或 ACTION K <ms> 才会真的转动；每轮只有一个动作，所以流程是：ACTION 2 100 → 下一轮 ACTION J 400（或 K）。
- 关节限位/方向可通过遥测 joints_deg 观察；每次 J/K 后看角度变化，判断该关节该用 J 还是 K。
- 夹爪：ACTION 6 100 选中夹爪 → 下一轮 ACTION K 300~600 闭合（角度下降，套住物品才可能夹住）→ 看 holding 是否出现；放下时 ACTION 6 100 → ACTION J 300~600 张开（角度升过约 1.0 物品会落向下方表面），再看 holding 是否为空。
- 关节与夹爪转动时不要同时按底盘键；每轮一个 ACTION 即可。夹爪/手臂动作后等下一轮遥测和 arm 画面再判断下一步。

【空间简报】输入会给出当前简报 JSON：seed 是仓库提供的粗略先验（明确“待核实”）；model 是你自己维护的内容。你必须用下面的行记录/修正你实际探索到的空间知识（可与动作同一轮输出）：
NOTE room:<房间名> = <补充观察/修正>
NOTE object:<物品名> = <位置、外观、拿取状态等>
NOTE link:<连接名> = <实际可通行的连接/门/通道>
NOTE hazard = <障碍、窄门、易卡点>
NOTE task = <任务进展/下一步计划>
NOTE summary = <当前空间结论>
NOTE <自由观察>
SET room:<房间名> = <覆盖原内容>
SET object:<物品名> = <覆盖原内容>
SET link:<连接名> = <覆盖原内容>
SET hazard = <覆盖该层A hazard列表>
SET summary = <覆盖总结>
运行器只解析并存储你的 NOTE/SET，不替你写空间内容。发现 seed 与实际不符时请用 SET 修正；每到一个区域、看到门/通道/物品/障碍，都应尽快记入。不要重复写已有的相同 NOTE；只有新发现或修正时才写。

【输出格式】只输出下列行，不要解释、不要 Markdown 代码块、不要编号：
[可选若干行 NOTE/SET]
ACTION <KEY> <毫秒>     或     WAIT <毫秒>     或     DONE <说明>
KEY 只能是：W A S D Q E R F J K Z X T G H 1 2 3 4 5 6 SPACE。毫秒范围 80~3000（选关节/回 HOME 用 80~150ms；H 会回 HOME 并停底盘）。
示例（仅格式）：
NOTE object:红酒杯 = 在餐桌上，透明高脚杯
ACTION A 700

【何时 DONE】只有当你确认：目标物品被你实际夹住并带到目标房间、已放到安全表面/地面、夹爪已松开且 holding 为空、画面里物品确实在目标房间，才输出 DONE。未完成不要 DONE；诚实继续尝试，或把遇到的困难写入简报。"""


def now_iso():
    return datetime.now(TZ).isoformat(timespec="seconds")


def log(msg, out_dir=None, fh=None):
    line = "[%s] %s" % (datetime.now(TZ).strftime("%H:%M:%S"), msg)
    print(line, flush=True)
    if fh:
        fh.write(line + "\n")
        fh.flush()


def http_json(url, body, timeout=180.0, headers=None):
    data = json.dumps(body, ensure_ascii=False).encode("utf-8")
    h = {"Content-Type": "application/json"}
    if headers:
        h.update(headers)
    req = urllib.request.Request(url, data=data, headers=h, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def qwen4(messages, max_tokens=360, timeout=180.0):
    if not API_KEY:
        raise RuntimeError("STRATA_API_KEY is not set (env); refusing to call the model without auth")
    body = {
        "model": MODEL_ID,
        "messages": messages,
        "max_tokens": max_tokens,
        "temperature": 0,
        "chat_template_kwargs": {"enable_thinking": False},
        "reasoning_effort": "none",
    }
    t0 = time.time()
    r = http_json(BASE_URL + "/chat/completions", body, timeout=timeout,
                  headers={"Authorization": "Bearer " + API_KEY})
    dt = time.time() - t0
    msg = r.get("choices", [{}])[0].get("message", {})
    content = msg.get("content") or ""
    if isinstance(content, list):
        content = "\n".join(str(x.get("text", "")) for x in content if isinstance(x, dict))
    return content.strip(), dt, r.get("usage", {}), r


def compass(heading_deg):
    names = ["北", "东北", "东", "东南", "南", "西南", "西", "西北"]
    idx = int(round(((heading_deg % 360) / 45.0))) % 8
    return names[idx]


def read_telemetry(page):
    raw = page.evaluate("() => window.__SIM__.state()")
    r = raw.get("robot", {})
    yaw = float(r.get("yaw", 0.0))
    deg = math.degrees(yaw)
    heading = (180.0 - deg) % 360.0
    holding = r.get("holding") or None
    if not holding:
        hs = raw.get("holding") or []
        holding = hs[0] if hs else None
    joints = r.get("jointsDeg") or raw.get("jointsDeg") or []
    joints_d = {}
    for i, nm in enumerate(JOINT_NAMES):
        if i < len(joints):
            joints_d[nm] = round(float(joints[i]), 1)
    tip = r.get("tipLocal") or raw.get("tipLocal") or {}
    tel = {
        "floor": raw.get("floor"),
        "level": raw.get("level"),
        "x": round(float(r.get("x", 0.0)), 3),
        "z": round(float(r.get("z", 0.0)), 3),
        "heading_deg": round(heading, 1),
        "yaw_deg": round(deg, 1),
        "facing": compass(heading),
        "speed": round(float(r.get("speed", 0.0)), 3),
        "impact": round(float(r.get("impact", 0.0)), 2),
        "moving_blocked": bool(r.get("movingBlocked", False)),
        "lift_mm": raw.get("liftJoint", {}).get("mm"),
        "selected": "%d:%s" % (int(r.get("selected", 0)) + 1, r.get("selectedJoint", "")),
        "joints_deg": joints_d,
        "gripper_rad": round(float(r.get("gripper", 0.0)), 3),
        "holding": holding,
        "tip_local": {k: round(float(tip.get(k, 0.0)), 3) for k in ("x", "y", "z")} if tip else None,
        "tip_world": raw.get("tipWorld") or None,
        "toast": ((raw.get("toast") or "")[:200] if raw.get("toastVisible") else ""),
    }
    return tel, raw


def clean_css(page):
    page.evaluate("""() => {
      let el = document.getElementById('__autonomy_clean');
      if (!el) {
        el = document.createElement('style');
        el.id = '__autonomy_clean';
        el.textContent = %s;
        document.head.appendChild(el);
      }
    }""" % json.dumps(CLEAN_CSS))


def shoot(page, out_dir, step, cams_dir):
    """Capture six real camera frames from the simulator, same robot state."""
    cams_dir.mkdir(parents=True, exist_ok=True)
    clean_css(page)
    captured = {}
    sheet_tiles = []
    for name, label, pan, tilt in DIR_CAMS:
        page.evaluate(
            "([p,t]) => { const S=window.__SIM__; S.observeDir(p,t); S.setView('fpv',{instant:true,force:true}); }",
            [pan, tilt],
        )
        page.wait_for_timeout(160)
        png = page.locator("canvas").screenshot(type="png")
        im = Image.open(io.BytesIO(png)).convert("RGB")
        captured[name] = im
    page.evaluate("() => { const S=window.__SIM__; S.clearObserve(); S.setView('arm',{instant:true,force:true}); }")
    page.wait_for_timeout(220)
    captured["arm"] = Image.open(io.BytesIO(page.locator("canvas").screenshot(type="png"))).convert("RGB")
    page.evaluate("() => { const S=window.__SIM__; S.clearObserve(); S.setView('overview',{instant:true,force:true}); }")
    page.wait_for_timeout(750)
    captured["overview"] = Image.open(io.BytesIO(page.locator("canvas").screenshot(type="png"))).convert("RGB")
    # restore a clean forward FPV for the visible window
    page.evaluate("() => { const S=window.__SIM__; S.observeDir(0,38); S.setView('fpv',{instant:true,force:true}); }")
    page.wait_for_timeout(120)

    model_items = []
    meta = {}
    for name in CAM_ORDER:
        im = captured[name]
        full = ImageOps.fit(im, (640, 480), method=Image.LANCZOS)
        small = ImageOps.fit(im, (512, 384), method=Image.LANCZOS)
        p_full = cams_dir / ("step_%03d_%s.jpg" % (step, name))
        full.save(p_full, quality=82)
        buf = io.BytesIO()
        small.save(buf, format="JPEG", quality=78)
        b64 = base64.b64encode(buf.getvalue()).decode("ascii")
        model_items.append({"name": name, "image_url": "data:image/jpeg;base64," + b64})
        meta[name] = {"file": str(p_full), "width": full.width, "height": full.height}
        sheet_tiles.append((name, small))
    # 3x2 contact sheet for evidence / human review
    try:
        font = ImageFont.truetype(r"C:\Windows\Fonts\msyh.ttc", 22)
        font_small = ImageFont.truetype(r"C:\Windows\Fonts\msyh.ttc", 16)
    except Exception:
        font = ImageFont.load_default()
        font_small = font
    labels = {"front": "FRONT 前视", "left": "LEFT 左视", "right": "RIGHT 右视",
              "rear": "REAR 后视", "arm": "ARM 夹爪近景", "overview": "OVERVIEW 俯视"}
    sheet = Image.new("RGB", (3 * 512, 2 * 416), (14, 13, 12))
    d = ImageDraw.Draw(sheet)
    for i, (name, im) in enumerate(sheet_tiles):
        x = (i % 3) * 512
        y = (i // 3) * 416
        sheet.paste(im, (x, y + 28))
        d.rectangle([x, y, x + 511, y + 28], fill=(14, 13, 12))
        d.text((x + 10, y + 2), labels.get(name, name), font=font, fill=(240, 220, 190))
    sheet_path = cams_dir / ("step_%03d_multicam.jpg" % step)
    sheet.save(sheet_path, quality=84)
    meta["multicam"] = str(sheet_path)
    return model_items, meta


def apply_note(brief, tele, step, kind, name, text, replace):
    """Store a model-authored NOTE/SET.  Harness never invents content."""
    ts = now_iso()
    floor = tele.get("level") or "apt"
    m = brief.setdefault("model", {})
    fls = m.setdefault("floors", {})
    fl = fls.setdefault(floor, {"rooms": {}, "objects": {}, "links": {}, "hazards": [], "notes": []})
    # storage-level de-duplication of identical model notes (no content rewriting)
    if not replace:
        if kind in ("room", "object", "link") and name:
            km = {"room": "rooms", "object": "objects", "link": "links"}[kind]
            prev = fl.get(km, {}).get(name) or []
            if prev and prev[-1].get("text") == text:
                return None
        elif kind == "hazard":
            if fl.get("hazards") and fl["hazards"][-1].get("text") == text:
                return None
        elif kind == "task":
            if m.get("task") and m["task"][-1].get("text") == text:
                return None
        elif kind == "summary":
            if text in m.get("summary", ""):
                return None
        elif kind == "note":
            if fl.get("notes") and fl["notes"][-1].get("text") == text:
                return None
    entry = {
        "text": text,
        "step": step,
        "pose": {"x": tele.get("x"), "z": tele.get("z"), "heading_deg": tele.get("heading_deg"), "facing": tele.get("facing")},
        "floor": floor,
        "ts": ts,
    }
    if kind in ("room", "object", "link"):
        keymap = {"room": "rooms", "object": "objects", "link": "links"}
        bucket = fl.setdefault(keymap[kind], {})
        if name:
            if replace:
                bucket[name] = [entry]
            else:
                bucket.setdefault(name, []).append(entry)
        else:
            fl.setdefault("notes", []).append({"text": "[%s] %s" % (kind, text), **{k: entry[k] for k in ("step", "pose", "floor", "ts")}})
    elif kind == "hazard":
        if replace:
            fl["hazards"] = [entry]
        else:
            fl.setdefault("hazards", []).append(entry)
    elif kind == "task":
        if replace:
            m["task"] = [entry]
        else:
            m.setdefault("task", []).append(entry)
    elif kind == "summary":
        m["summary"] = text if replace else ((m.get("summary", "") + " " + text).strip())
    elif kind == "note":
        fl.setdefault("notes", []).append({"text": text, **{k: entry[k] for k in ("step", "pose", "floor", "ts")}})
    else:
        fl.setdefault("notes", []).append({"text": "[%s] %s" % (kind, text), **{k: entry[k] for k in ("step", "pose", "floor", "ts")}})
    brief["updated_at"] = ts
    brief.setdefault("run", {})["updated_at"] = ts
    return {"kind": kind, "name": name or "", "text": text, "replace": bool(replace)}


def parse_output(text):
    raw_lines = [ln.rstrip() for ln in (text or "").splitlines()]
    lines = []
    for ln in raw_lines:
        s = ln.strip()
        if not s or s.startswith("```"):
            continue
        s = re.sub(r"^(?:[-*•]|\d+[.)、])\s*", "", s)
        lines.append(s)
    notes, actions, waits, dones, unknown = [], [], [], [], []
    for s in lines:
        s2 = s.rstrip("。.;；")
        m = re.match(r"^(ACTION|HOLD)\s+([A-Za-z0-9]+)\s+(\d+)\s*(?:ms)?$", s2, re.I)
        if m:
            actions.append((m.group(2).upper(), int(m.group(3))))
            continue
        m = re.match(r"^WAIT\s+(\d+)\s*(?:ms)?$", s2, re.I)
        if m:
            waits.append(int(m.group(1)))
            continue
        m = re.match(r"^DONE\b[:：\s]*(.*)$", s2, re.I)
        if m:
            dones.append(m.group(1).strip())
            continue
        m = re.match(r"^(NOTE|SET)\s+(room|object|link|hazard|task|summary)(?:\s*:\s*([^=]+?))?\s*=\s*(.+)$", s, re.I)
        if m:
            notes.append((m.group(1).upper(), m.group(2).lower(), (m.group(3) or "").strip(), m.group(4).strip()))
            continue
        m = re.match(r"^(NOTE|SET)\s+(.+)$", s, re.I)
        if m:
            notes.append((m.group(1).upper(), "note", "", m.group(2).strip()))
            continue
        unknown.append(s[:200])
    return {"notes": notes, "actions": actions, "waits": waits, "dones": dones, "unknown": unknown}


def action_feedback(action, before, after):
    """Plain execution feedback for the next prompt (no planning, no hints about what to choose)."""
    if not action or "key" not in action:
        return ""
    k = action["key"]
    ms = action["ms"]
    if k in "123456":
        idx = int(k) - 1
        extra = "（选关节用了 %dms；选关节只需 80~120ms，之后才能按 J/K）" % ms if ms > 250 else ""
        return "你只是选中了 %d 号关节 %s（选关节本身不会转动它！）%s；下一步请 ACTION J <ms> 或 ACTION K <ms>。" % (
            int(k), JOINT_NAMES[idx], extra)
    if k == "H":
        return "已回 HOME：机械臂归位、升降归零、底盘停止。"
    if k in ("J", "K"):
        sel = after.get("selected", "")
        jd = after.get("joints_deg", {})
        hold = after.get("holding")
        return "所选 %s；动作后 joints_deg=%s，gripper_rad=%s，holding=%s。" % (
            sel, json.dumps(jd, ensure_ascii=False), after.get("gripper_rad"), hold)
    if k in ("W", "S", "A", "D"):
        return "动作后：x=%.2f z=%.2f heading_deg=%.1f（%s），speed=%.2f，moving_blocked=%s，impact=%s。" % (
            after.get("x", 0), after.get("z", 0), after.get("heading_deg", 0), after.get("facing", ""),
            after.get("speed", 0), after.get("moving_blocked"), after.get("impact"))
    if k in ("Q", "E", "R", "F"):
        return "动作后 lift_mm=%s。" % after.get("lift_mm")
    if k == "SPACE":
        return "已刹车。"
    return ""


def prompt_for(step, max_steps, budget_s, elapsed, tel, brief, history, last_feedback, invalid_streak, task):
    brief_txt = json.dumps(brief, ensure_ascii=False, indent=1)
    if len(brief_txt) > 18000:
        brief_txt = brief_txt[:18000] + "\n...（简报过长已截断）"
    hist = "\n".join(history[-10:]) if history else "（无）"
    tel_prompt = {k: v for k, v in tel.items() if k not in ("yaw_deg", "keys")}
    text = (
        "【任务】%s\n"
        "【步数】第 %d / %d 步；已用 %.0fs／预算 %.0fs；连续无效输出 %d 次\n"
        "【当前遥测（朝向看 heading_deg，不要用内部 yaw）】%s\n"
        "【上一轮执行结果】%s\n"
        "【最近动作历史】\n%s\n"
        "【当前空间简报 JSON（seed 是先验，model 是你自己维护的内容）】\n%s\n"
        "【六路画面】依次为 front 前视、left 左视、right 右视、rear 后视、arm 机械臂近景、overview 俯视总览；画面与上面的遥测来自同一时刻。\n"
        "请用画面核对位置，维护简报，然后只输出 NOTE/SET 行和一行 ACTION/WAIT/DONE。"
    ) % (
        task, step, max_steps, elapsed, budget_s, invalid_streak,
        json.dumps(tel_prompt, ensure_ascii=False),
        last_feedback or "（首步，无）",
        hist, brief_txt,
    )
    content = [{"type": "text", "text": text}]
    return text, content


def open_page(playwright, headless, url, out_dir):
    profile = HERE / (".chrome-profile-headless" if headless else ".chrome-profile")
    if headless:
        browser = playwright.chromium.launch(
            executable_path=r"C:\Program Files\Google\Chrome\Application\chrome.exe",
            headless=True,
            args=["--enable-unsafe-swiftshader", "--ignore-gpu-blocklist", "--disable-background-timer-throttling"],
        )
        ctx = browser.new_context(viewport={"width": 1180, "height": 860})
        page = ctx.new_page()
        return browser, ctx, page
    ctx = playwright.chromium.launch_persistent_context(
        str(profile),
        executable_path=r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        headless=False,
        viewport={"width": 1180, "height": 860},
        args=[
            "--window-position=40,40", "--window-size=1220,920",
            "--no-first-run", "--no-default-browser-check", "--disable-features=Translate",
        ],
    )
    page = ctx.pages[0] if ctx.pages else ctx.new_page()
    return None, ctx, page


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--task", required=True, help="natural-language task given to the model")
    ap.add_argument("--brief", default=str(HERE / "spatial_brief.json"))
    ap.add_argument("--seed", default=str(HERE / "spatial_brief.seed.json"))
    ap.add_argument("--fresh-brief", action="store_true", help="reset brief from seed before running")
    ap.add_argument("--out", default=str(HERE / "runs" / datetime.now(TZ).strftime("run-%Y%m%d-%H%M%S")))
    ap.add_argument("--url", default="http://127.0.0.1:8787/?view=fpv")
    ap.add_argument("--headless", action="store_true")
    ap.add_argument("--max-steps", type=int, default=120)
    ap.add_argument("--max-seconds", type=int, default=900)
    ap.add_argument("--max-invalid", type=int, default=6)
    ap.add_argument("--save-every", type=int, default=1)
    ap.add_argument("--keep-open", action="store_true")
    args = ap.parse_args()

    out_dir = Path(args.out).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    cams_dir = out_dir / "cams"
    cams_dir.mkdir(parents=True, exist_ok=True)
    run_fh = open(out_dir / "run.log", "a", encoding="utf-8")
    task = args.task.strip()
    (out_dir / "task.txt").write_text(task, encoding="utf-8")
    (out_dir / "prompt_system.txt").write_text(SYSTEM_PROMPT, encoding="utf-8")

    brief_path = Path(args.brief)
    if args.fresh_brief or not brief_path.exists():
        brief = json.loads(Path(args.seed).read_text(encoding="utf-8"))
    else:
        brief = json.loads(brief_path.read_text(encoding="utf-8"))
    brief["active_task"] = task
    brief.setdefault("run", {})["model"] = MODEL_ID
    brief["run"]["started_at"] = now_iso()
    brief["run"]["steps"] = 0
    brief["updated_at"] = now_iso()
    brief_path.write_text(json.dumps(brief, ensure_ascii=False, indent=1), encoding="utf-8")
    (out_dir / "brief_initial.json").write_text(json.dumps(brief, ensure_ascii=False, indent=1), encoding="utf-8")

    log("START task=%s model=%s headless=%s out=%s" % (task, MODEL_ID, args.headless, out_dir), out_dir, run_fh)
    trace_fh = open(out_dir / "trace.jsonl", "a", encoding="utf-8")

    def close_all():
        try:
            if not args.keep_open:
                ctx.close()
        except Exception:
            pass
        try:
            if browser:
                browser.close()
        except Exception:
            pass
        trace_fh.close()
        run_fh.close()

    browser = None
    ctx = None
    pw = sync_playwright().start()
    try:
        browser, ctx, page = open_page(pw, args.headless, args.url, out_dir)
        page.on("pageerror", lambda e: log("PAGEERROR %s" % e, out_dir, run_fh))
        page.goto(args.url, wait_until="domcontentloaded", timeout=120000)
        ready = False
        for _ in range(140):
            time.sleep(1.0)
            try:
                if page.evaluate("() => !!(window.__SIM__ && window.__SIM__.state)"):
                    ready = True
                    break
            except Exception:
                pass
        if not ready:
            raise RuntimeError("simulator page did not become ready within 140s")
        for _ in range(60):
            try:
                if not page.evaluate("() => !!document.querySelector('#loader') && getComputedStyle(document.querySelector('#loader')).display !== 'none'"):
                    break
            except Exception:
                pass
            time.sleep(0.5)
        page.bring_to_front()
        page.evaluate("() => { const S=window.__SIM__; S.setPip('off'); S.setView('fpv',{instant:true,force:true}); }")
        time.sleep(1.0)
        t_start = time.time()
        history = []
        last_feedback = "（首步，无）"
        invalid_streak = 0
        done = False
        done_text = ""
        steps_run = 0
        for step in range(1, args.max_steps + 1):
            elapsed = time.time() - t_start
            if elapsed > args.max_seconds:
                last_feedback = "TIMEUP: 超过 %.0fs 预算，停止。" % args.max_seconds
                break
            # 1) real multi-direction observation
            cam_items, cam_meta = shoot(page, out_dir, step, cams_dir)
            tel, raw_state = read_telemetry(page)
            # 2) build prompt from task + brief + telemetry + real frames
            user_text, content = prompt_for(
                step, args.max_steps, args.max_seconds, elapsed, tel, brief,
                history, last_feedback, invalid_streak, task,
            )
            for it in cam_items:
                content.append({"type": "text", "text": "【%s】" % it["name"]})
                content.append({"type": "image_url", "image_url": {"url": it["image_url"]}})
            messages = [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": content}]
            (out_dir / ("prompt_step_%03d.txt" % step)).write_text(user_text, encoding="utf-8")
            # 3) model decides
            try:
                text, dt, usage, full = qwen4(messages, max_tokens=360, timeout=180.0)
            except Exception as e:
                log("MODEL ERROR step=%d: %r" % (step, e), out_dir, run_fh)
                last_feedback = "MODEL_ERROR: %r" % (e,)
                invalid_streak += 1
                time.sleep(2.0)
                if invalid_streak >= args.max_invalid:
                    break
                continue
            parsed = parse_output(text)
            (out_dir / ("model_step_%03d.txt" % step)).write_text(text, encoding="utf-8")
            (out_dir / ("model_step_%03d.json" % step)).write_text(
                json.dumps({"model": MODEL_ID, "latency_s": round(dt, 2), "usage": usage, "raw": text, "parsed": parsed},
                           ensure_ascii=False, indent=1), encoding="utf-8")
            log("STEP %03d model %.1fs | %s" % (step, dt, text.replace("\n", " ⏎ ")[:300]), out_dir, run_fh)
            # 4) apply only the model's own brief edits
            applied_notes = []
            for op, kind, name, txt in parsed["notes"]:
                try:
                    r = apply_note(brief, tel, step, kind, name, txt, op == "SET")
                    if r is not None:
                        applied_notes.append(r)
                except Exception as e:
                    log("NOTE parse error: %r (%r)" % (e, (op, kind, name, txt)), out_dir, run_fh)
            if applied_notes:
                brief["run"]["steps"] = step
                brief_path.write_text(json.dumps(brief, ensure_ascii=False, indent=1), encoding="utf-8")
                (out_dir / ("brief_step_%03d.json" % step)).write_text(json.dumps(brief, ensure_ascii=False, indent=1), encoding="utf-8")
                log("BRIEF +%d entries" % len(applied_notes), out_dir, run_fh)
            # 5) execute the model's raw low-level action
            action = None
            result = ""
            before = tel
            if parsed["dones"]:
                done = True
                done_text = parsed["dones"][0]
                result = "DONE: " + done_text
            elif parsed["actions"]:
                key, ms = parsed["actions"][0]
                if len(parsed["actions"]) > 1:
                    result += "（忽略了多余的 ACTION 行）"
                if key not in KEY_MAP:
                    result = "INVALID_KEY %r；只允许 W A S D Q E R F J K Z X T G H 1 2 3 4 5 6 SPACE" % key
                    invalid_streak += 1
                elif not (60 <= ms <= 4000):
                    result = "INVALID_MS %r；毫秒需在 80~3000（本步未执行）" % ms
                    invalid_streak += 1
                else:
                    action = {"key": key, "ms": ms}
                    code = KEY_MAP[key]
                    try:
                        page.bring_to_front()
                        page.keyboard.down(code)
                        time.sleep(ms / 1000.0)
                        page.keyboard.up(code)
                        page.wait_for_timeout(180)
                        invalid_streak = 0
                        result = "executed ACTION %s %dms" % (key, ms)
                    except Exception as e:
                        result = "EXEC_ERROR %r" % (e,)
                        invalid_streak += 1
            elif parsed["waits"]:
                ms = max(80, min(4000, parsed["waits"][0]))
                page.wait_for_timeout(ms)
                action = {"wait": ms}
                invalid_streak = 0
                result = "executed WAIT %dms" % ms
            elif parsed["notes"]:
                page.wait_for_timeout(200)
                action = {"wait": 200}
                result = "only NOTE/SET in this turn; harness waited 200ms"
                invalid_streak = 0
            else:
                result = "NO_ACTION: 输出必须有 ACTION/WAIT/DONE，且 KEY/格式合法；本步未执行。"
                invalid_streak += 1
                page.wait_for_timeout(300)
            # 6) observe result
            after, _ = read_telemetry(page)
            if action and "key" in action:
                fb = action_feedback(action, before, after)
                if fb:
                    result = result + " | " + fb
            rec = {
                "step": step, "ts": now_iso(), "task": task, "model": MODEL_ID,
                "model_latency_s": round(dt, 2), "usage": usage,
                "raw": text, "parsed": parsed, "notes_applied": applied_notes,
                "action": action, "result": result,
                "before": before, "after": after, "cams": cam_meta,
                "done": done, "done_text": done_text if done else "",
            }
            trace_fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
            trace_fh.flush()
            steps_run = step
            brief["run"]["steps"] = step
            log("     -> %s | pose (%.2f, %.2f) yaw=%.1f hold=%s" % (
                result, after["x"], after["z"], after["yaw_deg"], after["holding"]), out_dir, run_fh)
            if after["toast"]:
                log("        toast: %s" % after["toast"], out_dir, run_fh)
            history.append("step %d: %s | -> %s" % (step, text.replace("\n", " / ")[:200], result))
            last_feedback = result + (" | toast=" + after["toast"] if after["toast"] else "")
            if done:
                break
            if invalid_streak >= args.max_invalid:
                last_feedback = "连续无效输出 %d 次，停止（没有脚本兜底）。" % invalid_streak
                break
            if not args.headless and step % max(1, args.save_every) == 0:
                pass
        # final evidence
        elapsed_total = time.time() - t_start
        brief["run"]["steps"] = steps_run
        brief["run"]["finished_at"] = now_iso()
        brief["run"]["done"] = bool(done)
        brief["run"]["done_text"] = done_text
        brief_path.write_text(json.dumps(brief, ensure_ascii=False, indent=1), encoding="utf-8")
        (out_dir / "brief_final.json").write_text(json.dumps(brief, ensure_ascii=False, indent=1), encoding="utf-8")
        final = page.evaluate("""() => {
          const S = window.__SIM__; const out = {state: S.state(), items: [], catalog: []};
          try { out.catalog = S.physics.catalog(); } catch (e) { out.catalog_error = String(e); }
          try { out.items = (S.physics.items || []).map(it => ({
            id: it.id, name: it.name, room: it.room,
            x: +it.group.position.x.toFixed(3), y: +it.group.position.y.toFixed(3), z: +it.group.position.z.toFixed(3),
            heldBy: it.heldBy || null, level: it.level, surface: it.surface || null, visible: it.group.visible
          })); } catch (e) { out.items_error = String(e); }
          return out;
        }""")
        (out_dir / "final_snapshot.json").write_text(json.dumps(final, ensure_ascii=False, indent=1), encoding="utf-8")
        summary = {
            "task": task, "model": MODEL_ID, "headless": bool(args.headless),
            "started_at": brief["run"].get("started_at"), "finished_at": now_iso(),
            "steps": steps_run, "elapsed_s": round(elapsed_total, 1),
            "model_done": bool(done), "done_text": done_text,
            "final_pose": read_telemetry(page)[0],
            "note": "model_done is the model's own claim; physical verification is in final_snapshot.json and the run report.",
        }
        (out_dir / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
        log("END steps=%d elapsed=%.1fs done=%s text=%r" % (steps_run, elapsed_total, done, done_text), out_dir, run_fh)
        close_all()
        return 0
    except Exception as e:
        log("FATAL %r" % (e,), out_dir, run_fh)
        try:
            if ctx:
                (out_dir / "fatal_state.json").write_text(json.dumps(read_telemetry(page)[1], ensure_ascii=False, indent=1), encoding="utf-8")
        except Exception:
            pass
        close_all()
        return 1


if __name__ == "__main__":
    sys.exit(main())
