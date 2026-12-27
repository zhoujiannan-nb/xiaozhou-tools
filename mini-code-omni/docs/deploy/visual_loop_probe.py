#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""R12 视觉闭环探针（visual_loop_probe.py）

把「取最新动作帧 → 拼 prompt → 模型输出一行动作 → 执行 → 下一帧」这条闭环拆成可测量的部件，
并提供 gpu8 上的对照实验入口。所有子命令只读/只测：不改动 8787/9022/7501/9333/9007/9012 上正在跑的服务。

子命令
------
local   本地组件时延：engine(9022)/demo(7501)/sidecar(9012) HTTP RTT + 空间记忆简报生成耗时
frames  用独立系统 Chrome headless 打开 8787，按 poses.json 采集确定性帧（1280x800 q90），
        同时用 spatial_memory 生成对应简报、期望动作（简报第一条建议）与视觉问答真值
bench   在 gpu8 容器内直连 vLLM(:9007)，跑对照矩阵：分辨率 / 历史帧 / 简报长度 / system prompt /
        max_tokens / guided regex / 纯文本 / streaming TTFT / 前缀缓存 / 动作照抄准确率 / 视觉问答准确率
loop    本地假 engine 通过 WebSocket 直连 gpu8 sidecar(:9012)，复刻完整闭环（推帧→关键帧门控→
        context 握手→模型→动作执行→新帧），从 sidecar 的 steps 读 wait_s/gen_s/ack_s/cycle_s

示例
----
  python visual_loop_probe.py local  --memory robot_memory_run14.json --poses poses.json --out local.json
  python visual_loop_probe.py frames --poses poses.json --memory robot_memory_run14.json --outdir frames/
  scp visual_loop_probe.py gpu8:/tmp/ && ssh gpu8 "docker cp /tmp/visual_loop_probe.py qwen-27b-sidecar:/tmp/"
  ssh gpu8 "docker exec qwen-27b-sidecar python3 /tmp/visual_loop_probe.py bench --frames /tmp/vloop_frames --out /tmp/bench.json"
  python visual_loop_probe.py loop   --frames frames/ --out loop.json
"""
from __future__ import annotations

import argparse
import asyncio
import base64
import io
import json
import math
import os
import re
import statistics
import struct
import sys
import time
import urllib.error
import urllib.request
import uuid

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

FRAME_HEADER = struct.Struct("!dI")

# ---------------------------------------------------------------------------
# 与 gpu8 sidecar 部署版（session.py md5 0081a054…）保持一致的常量
# ---------------------------------------------------------------------------
ROBOT_SYSTEM = (
    "你是家用移动机器人 LENEO L-01 的视觉自主控制模块。看最后一张[当前画面]（第一视角，云台可转）"
    "和【空间记忆与本体状态】简报（真实位姿/地标/通行建议/雷达/本体状态），只输出一行简短动作，不要解释。\n"
    "动作：hold 按键 毫秒（例 hold W 1200）；hold 键+键 毫秒 同时按（例 hold W+J 500）；key 按键；"
    "note 地点名；wait；done 简短结果。也可写 3 字符简写：按键+两位 0-9/A-Z（36 进制×20ms，如 W30 = hold W 2160）。\n"
    "按键：W/S 前进/后退 0.45m/s；A/D 左/右转 1.65rad/s（90°≈950ms，30°≈300ms，掉头≈1900ms）；Z/X 镜头左/右；"
    "T/G 镜头上/下（默认俯视地面；hold T 300 一次≈平视看清前方，看到天空/天花板就 hold G 350 低头）；"
    "Q/E 升降桅杆 ±0.25m/s；key 1..6 选关节（1肩转 2肩抬 3肘 4腕俯仰 5腕滚转 6夹爪），"
    "J 正向/K 反向 1.8rad/s（选 6 时 K 闭合夹取、J 张开释放）；H 回 HOME。\n"
    "规则：\n"
    "1) 每次只输出一个动作，等新画面再决定。\n"
    "2) 看简报「雷达[前 左前 左 左后 后 右后 右 右前]」：某方向 <0.5 就是墙/障碍，别往那边前进；前方 ≥1.0 才 hold W。"
    "撞墙或被挡（最近动作显示 未执行 / 画面无明显变化 / 雷达前方<0.5）不要重复原动作：先转向或后退。"
    "前方 <0.5 要转向时：看雷达，转 90°（hold A 950 或 hold D 950）到「左」或「右」显示「空」的一侧；两侧都堵就掉头 hold A 1900。\n"
    "3) 有「通行建议」或「探索建议」就照它走：它是空间记忆按地图 A* 算的路线，已写成相对你当前朝向的动作+毫秒，"
    "格式如「右转50°≈hold D 530 → 前进0.7m≈hold W 1560 → …」。每步只做第一项（右转50°就输出 hold D 530，"
    "前进0.7m 就输出 hold W 1560，照抄毫秒、不用换算），做完看新简报再走下一项；到达后建议会自动换下一段/下一处。"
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

SHORT_SYSTEM = (
    "你是家用移动机器人的视觉控制模块。看最后一张[当前画面]和【空间记忆与本体状态】简报，只输出一行动作，不要解释。\n"
    "动作：hold 按键 毫秒 | key 按键 | note 地点名 | wait | done 结果。\n"
    "有「通行建议」/「探索建议」就照它走：每步只做第一项，照抄动作和毫秒。"
    "看到可辨认的地点就 note 名称。只有确实完成才 done。"
)

ROBOT_GUIDED_REGEX = (
    r'^(?:hold [A-Za-z][A-Za-z0-9+]*(?: [0-9]{1,5})?'
    r'|key [A-Za-z0-9+_-]{1,24}(?: [0-9]{1,2})?'
    r'|[A-Z][0-9A-Z]{2}'
    r'|note [^\n]{1,40}'
    r'|wait'
    r'|done [^\n]{1,200})'
    r'(?:\nprogress [^\n]{1,80})?$'
)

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

TASK_INSTRUCTION = (
    "【机器人模式】阶段2 TASK 02：把 4F 厨房的厨余垃圾袋丢进 1F 街道层的绿色厨余桶。\n"
    "按【空间记忆与本体状态】简报导航与夹取：\n"
    "1) 简报出现【夹取位】/【夹取技能】/【投放位】/【投放技能】/【换层】时，照它走："
    "【夹取位】/【投放位】/【换层】给的是路线（每步只做第一项、照抄毫秒）；"
    "【夹取技能】/【投放技能】每步只输出它给的那一行动作（如 hold E 780 或 key 2），照抄毫秒，不要自己改。\n"
    "2) 夹取：走到夹取位后按【夹取技能】逐步输出；简报「手持」显示袋名才算夹住，夹住后按【投放位】/【换层】继续。\n"
    "3) 带袋去电梯口，对准门中线开进轿厢，等简报变成 1F 街道层。\n"
    "4) 到【投放位】后按【投放技能】逐步输出，等 1 秒。\n"
    "5) 画面出现「任务完成」后输出 done 已丢入绿色厨余桶。没夹住就按提示后退重试。"
)

QA_VOCAB = ["厨房", "厨余垃圾袋", "电梯口", "餐桌", "客厅", "绿色厨余桶", "走廊", "其他"]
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
# 小工具
# ---------------------------------------------------------------------------
def _now() -> float:
    return time.perf_counter()


def _r1(x: float) -> float:
    return round(float(x), 1)


def _r3(x: float) -> float:
    return round(float(x), 3)


def http_get(url: str, timeout: float = 8.0) -> tuple[bytes, float]:
    t0 = _now()
    with urllib.request.urlopen(url, timeout=timeout) as r:
        body = r.read()
    return body, (_now() - t0) * 1000.0


def http_post(url: str, obj: dict, timeout: float = 20.0) -> dict:
    req = urllib.request.Request(url, data=json.dumps(obj).encode("utf-8"),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def rtt_stats(url: str, n: int = 20, timeout: float = 8.0) -> dict:
    ts: list[float] = []
    size = 0
    for _ in range(n):
        try:
            body, ms = http_get(url, timeout=timeout)
            ts.append(ms)
            size = len(body)
        except Exception as e:  # noqa: BLE001
            return {"url": url, "error": "%s: %s" % (type(e).__name__, e)}
        time.sleep(0.02)
    ts.sort()
    return {"url": url, "n": len(ts), "bytes": size,
            "min_ms": _r1(ts[0]), "median_ms": _r1(statistics.median(ts)),
            "p95_ms": _r1(ts[max(0, int(len(ts) * 0.95) - 1)]), "max_ms": _r1(ts[-1])}


def load_memory(path: str):
    from spatial_memory import HomeMap
    return HomeMap.load(path)


def brief_for(hm, pose: dict, phase: str, tel: dict | None = None) -> str:
    tel = tel or {}
    prop = {
        "holding": (tel.get("held") or None),
        "gripper": "闭合" if float(tel.get("grip") or 0) <= 0.92 else "张开",
        "lift": float(tel.get("lift") or 0.0),
        "selected": tel.get("sel") or "shoulder_pan",
    }
    targets = (["电梯口", "厨房", "厨余垃圾袋"] if phase == "explore"
               else ["厨余垃圾袋", "电梯口", "绿色厨余桶", "厨房"])
    return hm.brief(pose, prop=prop, targets=targets, explore_hint=(phase == "explore"))


_ACTION_RE = re.compile(r"(hold [A-Za-z][A-Za-z0-9+]*(?: \d{1,5})?|key [A-Za-z0-9+_-]{1,24}(?: \d{1,2})?|note [^\n→（]{1,20}|wait|done [^\n→]{1,30})")


def first_suggestion_action(brief: str) -> str:
    """简报里第一条建议的第一个动作（期望动作）。"""
    for line in brief.splitlines():
        if "≈" not in line:
            continue
        m = _ACTION_RE.search(line)
        if m:
            return m.group(1).strip()
    return ""


def norm_action(text: str) -> str:
    """把模型输出归一成 'hold W 1510' / 'key 6' / 'note 厨房' 形式。"""
    t = (text or "").strip().splitlines()[0].strip() if (text or "").strip() else ""
    t = t.strip("`\"' ")
    m = re.match(r"^(hold|key|note|wait|done)\b\s*(.*)$", t)
    if not m:
        return t
    verb, rest = m.group(1), m.group(2).strip()
    if verb == "hold":
        parts = rest.split()
        if len(parts) == 1 and re.fullmatch(r"[A-Z][0-9A-Z]{2}", parts[0]):
            # 3 字符简写：按键 + 两位 36 进制 × 20ms
            key, code = parts[0][0], parts[0][1:]
            ms = int(code, 36) * 20
            return "hold %s %d" % (key, ms)
        if len(parts) >= 2 and parts[1].isdigit():
            return "hold %s %d" % (parts[0], int(parts[1]))
        if len(parts) == 1:
            return "hold %s 500" % parts[0]
        return "hold " + " ".join(parts)
    if verb == "key":
        return "key " + " ".join(rest.split()[:2])
    if verb == "note":
        return "note " + rest.replace(" ", "")
    if verb == "done":
        return "done " + rest
    return verb


def action_match(got: str, want: str, ms_tol: float = 0.15) -> tuple[bool, bool]:
    """返回 (完全匹配, 动作+按键匹配)。hold 的毫秒允许 ±ms_tol。"""
    g, w = norm_action(got), norm_action(want)
    if not w:
        return False, False
    gp, wp = g.split(), w.split()
    if gp[:2] != wp[:2]:
        return False, False
    if wp[0] == "hold" and len(wp) >= 3 and len(gp) >= 3:
        try:
            gm, wm = int(gp[2]), int(wp[2])
        except ValueError:
            return g == w, True
        ok = abs(gm - wm) <= max(60, ms_tol * wm)
        return ok, True
    return g == w, True


# ---------------------------------------------------------------------------
# local：本地组件时延
# ---------------------------------------------------------------------------
def cmd_local(args) -> int:
    out: dict = {"generated_at": time.strftime("%Y-%m-%d %H:%M:%S"), "rtt": {}, "brief": {}}
    for name, url in (("engine_state", args.engine.rstrip("/") + "/live/session/state"),
                      ("demo_state", args.demo.rstrip("/") + "/api/omni/state"),
                      ("sidecar_health", args.sidecar.rstrip("/") + "/health"),
                      ("sidecar_sessions", args.sidecar.rstrip("/") + "/sessions"),
                      ("sim_page", args.sim.rstrip("/") + "/")):
        out["rtt"][name] = rtt_stats(url, n=args.n)
    if args.memory and os.path.exists(args.memory):
        hm = load_memory(args.memory)
        poses = json.load(open(args.poses, encoding="utf-8")) if args.poses else []
        if not poses:
            poses = [{"floor": "apt", "x": 1.8, "z": -1.35, "yawDeg": -180.0, "phase": "explore"}]
        times, chars = [], []
        for _ in range(args.n):
            for p in poses:
                t0 = _now()
                b = brief_for(hm, p, p.get("phase") or "explore", p.get("tel"))
                times.append((_now() - t0) * 1000.0)
                chars.append(len(b))
        times.sort()
        out["brief"] = {"n": len(times), "chars_mean": round(statistics.mean(chars), 1),
                        "chars_min": min(chars), "chars_max": max(chars),
                        "ms_mean": _r1(statistics.mean(times)), "ms_median": _r1(statistics.median(times)),
                        "ms_p95": _r1(times[max(0, int(len(times) * 0.95) - 1)]), "ms_max": _r1(times[-1])}
    print(json.dumps(out, ensure_ascii=False, indent=2))
    if args.out:
        json.dump(out, open(args.out, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    return 0


# ---------------------------------------------------------------------------
# frames：确定性帧采集（独立系统 Chrome headless，不碰 9333 的隔离 Chrome）
# ---------------------------------------------------------------------------
def cmd_frames(args) -> int:
    from PIL import Image
    from playwright.sync_api import sync_playwright

    poses = json.load(open(args.poses, encoding="utf-8"))
    if args.limit:
        poses = poses[:args.limit]
    hm = load_memory(args.memory) if args.memory else None
    os.makedirs(args.outdir, exist_ok=True)
    out_entries: list[dict] = []
    shot_ms: list[float] = []
    enc_ms: list[float] = []
    with sync_playwright() as p:
        b = p.chromium.launch(channel="chrome", headless=True, args=[
            "--disable-features=Translate,CalculateNativeWinOcclusion",
            "--disable-background-timer-throttling",
            "--disable-backgrounding-occluded-windows",
            "--disable-renderer-backgrounding",
        ])
        pg = b.new_page(viewport={"width": 1280, "height": 800})
        t0 = time.time()
        pg.goto(args.url, wait_until="domcontentloaded", timeout=60000)
        pg.wait_for_function("() => !!(window.__SIM__ && window.__SIM__.state && window.__SIM__.scan)", timeout=60000)
        print("[frames] sim ready %.1fs" % (time.time() - t0), flush=True)
        for i, pz in enumerate(poses):
            floor = pz.get("floor") or "apt"
            yaw_rad = math.radians(float(pz.get("yawDeg") or 0.0))
            pg.evaluate(
                """(a) => { const S = window.__SIM__;
                     try { S.setView('fpv'); } catch (e) {}
                     try { S.setLevel(a.floor); } catch (e) {}
                     try { S.setFpvCam(0, 27.5); } catch (e) {}
                     S.teleport(a.x, a.z, a.yaw); }""",
                {"floor": floor, "x": float(pz["x"]), "z": float(pz["z"]), "yaw": yaw_rad})
            pg.wait_for_timeout(args.settle_ms)
            ts = _now()
            raw = pg.screenshot(type="jpeg", quality=args.quality, timeout=15000)
            shot_ms.append((_now() - ts) * 1000.0)
            st = pg.evaluate("""() => { const s = window.__SIM__.state();
                return {view: s.view, level: s.level, x: s.robot.x, z: s.robot.z, yaw: s.robot.yaw,
                        pitch: s.fpv && s.fpv.worldPitchDeg}; }""")
            # engine 侧编码（max_side 896 + q62）耗时
            te = _now()
            im = Image.open(io.BytesIO(raw)).convert("RGB")
            w, h = im.size
            if max(w, h) > args.max_side:
                sc = args.max_side / float(max(w, h))
                im = im.resize((int(round(w * sc)), int(round(h * sc))), Image.BILINEAR)
            buf = io.BytesIO()
            im.save(buf, "JPEG", quality=args.jpeg_quality)
            enc_ms.append((_now() - te) * 1000.0)
            fid = "f%02d" % (i + 1)
            fn = os.path.join(args.outdir, fid + ".jpg")
            open(fn, "wb").write(raw)
            entry = {"id": fid, "file": fid + ".jpg", "bytes": len(raw),
                     "pose": {"floor": floor, "x": float(pz["x"]), "z": float(pz["z"]),
                              "yawDeg": float(pz.get("yawDeg") or 0.0)},
                     "phase": pz.get("phase") or "explore",
                     "sim_state": st, "tel": pz.get("tel")}
            if hm is not None:
                brief = brief_for(hm, entry["pose"], entry["phase"], pz.get("tel"))
                entry["brief"] = brief
                entry["brief_chars"] = len(brief)
                entry["expected_action"] = first_suggestion_action(brief)
                # 视觉问答真值：只在本层最近地标 ≤2.0m 且朝向大致对着它时给真值
                best, bestd = None, 1e9
                for lm in hm.landmarks:
                    if str(lm.get("floor")) != floor:
                        continue
                    d = math.hypot(float(lm["x"]) - entry["pose"]["x"], float(lm["z"]) - entry["pose"]["z"])
                    if d < bestd:
                        best, bestd = lm, d
                entry["nearest_landmark"] = ({"name": best["name"], "dist_m": round(bestd, 2)} if best else None)
                entry["qa_truth"] = best["name"] if (best and bestd <= args.qa_radius) else None
            out_entries.append(entry)
            print("[frames] %s %s (%.2f,%.2f) yaw=%+.0f° shot=%.0fms bytes=%d brief=%d exp=%s" % (
                fid, floor, entry["pose"]["x"], entry["pose"]["z"], entry["pose"]["yawDeg"],
                shot_ms[-1], len(raw), entry.get("brief_chars", 0), entry.get("expected_action", "")), flush=True)
        b.close()
    meta = {"generated_at": time.strftime("%Y-%m-%d %H:%M:%S"), "url": args.url,
            "viewport": [1280, 800], "quality": args.quality,
            "screenshot_ms_median": _r1(statistics.median(shot_ms)),
            "engine_encode_ms_median": _r1(statistics.median(enc_ms)),
            "frames": out_entries}
    json.dump(meta, open(os.path.join(args.outdir, "poses.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=2)
    print("[frames] %d frames → %s (shot %.0f ms, engine encode %.0f ms)" % (
        len(out_entries), args.outdir, statistics.median(shot_ms), statistics.median(enc_ms)))
    return 0


# ---------------------------------------------------------------------------
# bench：容器内直连 vLLM 的对照矩阵
# ---------------------------------------------------------------------------
def _vllm_post(base: str, path: str, body: dict, timeout: float = 180.0) -> dict:
    url = base.rstrip("/") + path
    req = urllib.request.Request(url, data=json.dumps(body).encode("utf-8"),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def _vllm_stream(base: str, body: dict, timeout: float = 180.0) -> dict:
    """SSE 流式：返回 TTFT / 总耗时 / 文本。"""
    url = base.rstrip("/") + "/v1/chat/completions"
    req = urllib.request.Request(url, data=json.dumps(body).encode("utf-8"),
                                 headers={"Content-Type": "application/json"})
    t0 = _now()
    ttft = None
    chunks: list[str] = []
    usage: dict = {}
    with urllib.request.urlopen(req, timeout=timeout) as r:
        for raw in r:
            line = raw.decode("utf-8", "replace").strip()
            if not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if data == "[DONE]":
                break
            try:
                obj = json.loads(data)
            except Exception:  # noqa: BLE001
                continue
            if obj.get("usage"):
                usage = obj["usage"]
            for ch in obj.get("choices") or []:
                delta = ch.get("delta") or {}
                piece = delta.get("content") or ""
                if piece:
                    if ttft is None:
                        ttft = _now() - t0
                    chunks.append(piece)
    return {"ttft_s": ttft, "total_s": _now() - t0, "text": "".join(chunks), "usage": usage}


def _prep_image(jpeg: bytes, max_side: int, quality: int) -> bytes:
    from PIL import Image
    im = Image.open(io.BytesIO(jpeg)).convert("RGB")
    w, h = im.size
    if max(w, h) > max_side:
        sc = max_side / float(max(w, h))
        im = im.resize((int(round(w * sc)), int(round(h * sc))), Image.LANCZOS)
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=quality)
    return buf.getvalue()


def compress_brief(brief: str, mode: str = "full") -> str:
    """简报压缩：nomap 去掉 ASCII 平面图/局部图（保留统计），compact 只留位置/地标/建议。"""
    if mode == "full" or not brief:
        return brief
    lines = brief.splitlines()
    out: list[str] = []
    skip = False
    for ln in lines:
        if ln.startswith("平面图") or ln.startswith("局部"):
            skip = True
            continue
        if skip:
            if ln.startswith("统计："):
                skip = False
                if mode == "nomap":
                    out.append(ln)
            continue
        out.append(ln)
    return "\n".join(out)


def _build_messages(sample: dict, frames_dir: str, *, image_max_side: int, image_quality: int,
                    n_history: int = 0, history_max_side: int = 768, brief_chars: int = -1,
                    system: str = "robot", text_only: bool = False, instruction: str = "",
                    qa: bool = False, history_frames: list[dict] | None = None,
                    nonce: str = "", brief_mode: str = "full") -> list[dict]:
    brief = sample.get("brief") or ""
    brief = compress_brief(brief, brief_mode)
    if brief_chars >= 0:
        brief = brief[:brief_chars]
    if qa:
        question = QA_QUESTION + "\n" + "状态：%s (%.2f, %.2f) yaw %.0f° · 手持：无 · 夹爪：张开 · 升降：0.00" % (
            sample["pose"]["floor"], sample["pose"]["x"], sample["pose"]["z"], sample["pose"]["yawDeg"])
    else:
        lines = ["任务：" + instruction]
        lines.append("【空间记忆与本体状态】（监督器按激光地图/地标/里程计生成，是真实位姿；按它导航）\n" + brief)
        lines.append("最近动作（后新）：\n- 1 hold W 1500；已执行\n- 2 hold D 330；已执行")
        lines.append("按最后一张[当前画面]和空间记忆决定下一步，只输出一行动作。")
        question = "\n".join(lines)
    content: list[dict] = [{"type": "text", "text": "以下是从实时视频流抽取的关键帧（按时间顺序）："}]
    hist = (history_frames or [])[-n_history:] if n_history > 0 else []
    for h in hist:
        jpg = open(os.path.join(frames_dir, h["file"]), "rb").read()
        content.append({"type": "text", "text": "[动作前画面 t=-%.2fs 变化=0.05]" % (1.0 + 0.5 * len(hist))})
        if not text_only:
            b64 = base64.b64encode(_prep_image(jpg, history_max_side, image_quality)).decode()
            content.append({"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + b64}})
    content.append({"type": "text", "text": "[当前画面（最新，执行依据） t=0.00s 变化=0.05]"})
    if not text_only:
        jpg = open(os.path.join(frames_dir, sample["file"]), "rb").read()
        b64 = base64.b64encode(_prep_image(jpg, image_max_side, image_quality)).decode()
        content.append({"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + b64}})
    content.append({"type": "text", "text": "问题：" + question})
    sys_prompt = {"robot": ROBOT_SYSTEM, "short": SHORT_SYSTEM, "none": ""}.get(system, ROBOT_SYSTEM)
    if nonce:
        # 前缀缓存击穿：把 nonce 放在 system 最前面，让整段 prompt 都变成未缓存（公平对比冷启动）
        sys_prompt = ("【实验批次 %s】" % nonce) + sys_prompt
    msgs = []
    if sys_prompt:
        msgs.append({"role": "system", "content": sys_prompt})
    msgs.append({"role": "user", "content": content})
    return msgs


def _call(base: str, model: str, messages: list[dict], max_tokens: int, regex: bool,
          stream: bool = False) -> dict:
    body: dict = {"model": model, "messages": messages, "max_tokens": max_tokens,
                  "temperature": 0.0, "chat_template_kwargs": {"enable_thinking": False}}
    if regex:
        body["structured_outputs"] = {"regex": ROBOT_GUIDED_REGEX}
    if stream:
        body["stream"] = True
        body["stream_options"] = {"include_usage": True}
        r = _vllm_stream(base, body)
        usage = r.get("usage") or {}
        details = usage.get("prompt_tokens_details") or {}
        mm = details.get("multimodal_tokens") or {}
        return {"answer": r["text"].strip(), "latency_s": r["total_s"], "ttft_s": r["ttft_s"],
                "prompt_tokens": int(usage.get("prompt_tokens") or 0),
                "multimodal_tokens": sum(int(v) for v in mm.values()) if isinstance(mm, dict) else 0,
                "cached_tokens": int(details.get("cached_tokens") or 0),
                "completion_tokens": int(usage.get("completion_tokens") or 0)}
    t0 = _now()
    raw = _vllm_post(base, "/v1/chat/completions", body)
    lat = _now() - t0
    choice = (raw.get("choices") or [{}])[0]
    ans = ((choice.get("message") or {}).get("content") or "").strip()
    usage = raw.get("usage") or {}
    details = usage.get("prompt_tokens_details") or {}
    mm = details.get("multimodal_tokens") or {}
    return {"answer": ans, "latency_s": lat,
            "prompt_tokens": int(usage.get("prompt_tokens") or 0),
            "multimodal_tokens": sum(int(v) for v in mm.values()) if isinstance(mm, dict) else 0,
            "cached_tokens": int(details.get("cached_tokens") or 0),
            "completion_tokens": int(usage.get("completion_tokens") or 0)}


def cmd_bench(args) -> int:
    meta = json.load(open(os.path.join(args.frames, "poses.json"), encoding="utf-8"))
    samples = meta["frames"]
    if args.limit:
        samples = samples[:args.limit]
    out: dict = {"generated_at": time.strftime("%Y-%m-%d %H:%M:%S"), "vllm": args.vllm,
                 "model": args.model, "frames": args.frames, "n_samples": len(samples),
                 "variants": [], "qa": [], "stream": [], "prefix_cache": [], "text_only": []}

    def run_variant(name: str, **kw) -> dict:
        rows = []
        nonce = "%s-%d" % (name, int(time.time() * 1000) % 100000)
        for i, s in enumerate(samples):
            nh = int(kw.get("n_history", 0))
            hist = samples[max(0, i - nh):i] if nh > 0 else []
            msgs = _build_messages(
                s, args.frames, instruction=kw.get("instruction", TASK_INSTRUCTION),
                history_frames=hist, nonce=nonce,
                **{k: v for k, v in kw.items()
                   if k in ("image_max_side", "image_quality", "n_history", "history_max_side",
                            "brief_chars", "system", "text_only")})
            r = _call(args.vllm, args.model, msgs, kw.get("max_tokens", 32), kw.get("regex", True))
            want = s.get("expected_action") or ""
            exact, key_ok = action_match(r["answer"], want) if want else (False, False)
            rows.append({"id": s["id"], "answer": r["answer"][:120], "want": want,
                         "exact": exact, "key_ok": key_ok, "latency_s": _r3(r["latency_s"]),
                         "prompt_tokens": r["prompt_tokens"], "mm_tokens": r["multimodal_tokens"],
                         "cached_tokens": r["cached_tokens"], "completion_tokens": r["completion_tokens"]})
        lat = sorted(x["latency_s"] for x in rows)
        n_eval = sum(1 for x in rows if x["want"]) or 1
        res = {"name": name, "knobs": {k: v for k, v in kw.items() if k != "instruction"},
               "n": len(rows), "n_eval": n_eval,
               "latency_mean_s": _r3(statistics.mean(lat)), "latency_median_s": _r3(statistics.median(lat)),
               "latency_p90_s": _r3(lat[max(0, int(len(lat) * 0.9) - 1)]), "latency_max_s": _r3(lat[-1]),
               "prompt_tokens_mean": round(statistics.mean(x["prompt_tokens"] for x in rows), 1),
               "mm_tokens_mean": round(statistics.mean(x["mm_tokens"] for x in rows), 1),
               "cached_tokens_mean": round(statistics.mean(x["cached_tokens"] for x in rows), 1),
               "completion_tokens_mean": round(statistics.mean(x["completion_tokens"] for x in rows), 1),
               "exact_rate": round(sum(1 for x in rows if x["exact"]) / n_eval, 3),
               "key_rate": round(sum(1 for x in rows if x["key_ok"]) / n_eval, 3),
               "rows": rows}
        out["variants"].append(res)
        print("[bench] %-26s lat=%.3fs p90=%.3f prompt=%.0f mm=%.0f cached=%.0f comp=%.1f exact=%.2f key=%.2f" % (
            name, res["latency_mean_s"], res["latency_p90_s"], res["prompt_tokens_mean"],
            res["mm_tokens_mean"], res["cached_tokens_mean"], res["completion_tokens_mean"],
            res["exact_rate"], res["key_rate"]), flush=True)
        return res

    base = dict(image_max_side=768, image_quality=82, n_history=0, history_max_side=768,
                brief_chars=-1, system="robot", text_only=False, max_tokens=32, regex=True)
    # 1) 基线（= run14 部署配置：768x480 q82 单帧 + ROBOT_SYSTEM + 简报全文 + max_tokens 32 + regex）
    run_variant("baseline", **base)
    # 2) 分辨率扫描（vLLM MM_SHORT=262144 会把 <262144px 的图上采样，token 有下限）
    for ms in (1280, 1024, 512, 384, 256):
        run_variant("res_%d" % ms, **dict(base, image_max_side=ms))
    # 3) 历史帧（部署版 encoder 对历史帧同样缩到 ≤768 → 每帧 360 visual tokens）
    for nh in (1, 2, 4):
        run_variant("hist_%d" % nh, **dict(base, n_history=nh))
    # 4) 简报长度
    for bc in (0, 300, 1000, 1500):
        run_variant("brief_%d" % bc, **dict(base, brief_chars=bc))
    # 5) system prompt
    run_variant("system_short", **dict(base, system="short"))
    run_variant("system_none", **dict(base, system="none"))
    # 6) max_tokens / regex
    for mt in (16, 64):
        run_variant("max_tokens_%d" % mt, **dict(base, max_tokens=mt))
    run_variant("no_regex", **dict(base, regex=False))
    # 7) 纯文本（无图）
    run_variant("text_only", **dict(base, text_only=True))
    # 8) 流式 TTFT（冷启动：每步换 nonce）
    for i, s in enumerate(samples):
        msgs = _build_messages(s, args.frames, instruction=TASK_INSTRUCTION, nonce="stream-%d" % i,
                               image_max_side=768, image_quality=82)
        r = _call(args.vllm, args.model, msgs, 32, True, stream=True)
        out["stream"].append({"id": s["id"], "ttft_s": _r3(r["ttft_s"] or 0), "total_s": _r3(r["latency_s"]),
                              "answer": r["answer"][:80], "completion_tokens": r["completion_tokens"]})
    if out["stream"]:
        tt = sorted(x["ttft_s"] for x in out["stream"])
        print("[bench] stream ttft median=%.3fs total median=%.3fs" % (
            statistics.median(tt), statistics.median(x["total_s"] for x in out["stream"])), flush=True)
    # 9) 前缀缓存：真实循环里 system prompt 稳定、简报/画面每步变
    s0 = samples[0]
    for tag, nonce in (("cold", "pc-cold"), ("warm_same", ""), ("warm_new_brief", "")):
        s_use = s0 if tag != "warm_new_brief" else dict(s0, brief=(samples[1].get("brief") or s0["brief"]))
        msgs = _build_messages(s_use, args.frames, instruction=TASK_INSTRUCTION, nonce=nonce,
                               image_max_side=768, image_quality=82)
        r = _call(args.vllm, args.model, msgs, 32, True)
        out["prefix_cache"].append({"tag": tag, "latency_s": _r3(r["latency_s"]),
                                    "prompt_tokens": r["prompt_tokens"], "cached_tokens": r["cached_tokens"]})
    print("[bench] prefix_cache %s" % json.dumps(out["prefix_cache"], ensure_ascii=False), flush=True)
    # 10) 视觉问答（强制选项）
    for s in samples:
        if not s.get("qa_truth"):
            continue
        msgs = _build_messages(s, args.frames, instruction=QA_QUESTION, qa=True, nonce="qa-%s" % s["id"],
                               image_max_side=768, image_quality=82)
        r = _call(args.vllm, args.model, msgs, 32, True)
        got = norm_action(r["answer"]).replace("note ", "")
        out["qa"].append({"id": s["id"], "truth": s["qa_truth"], "answer": r["answer"][:80],
                          "got": got, "ok": got == s["qa_truth"], "latency_s": _r3(r["latency_s"]),
                          "mm_tokens": r["multimodal_tokens"]})
    if out["qa"]:
        print("[bench] qa %d/%d ok" % (sum(1 for x in out["qa"] if x["ok"]), len(out["qa"])), flush=True)
    json.dump(out, open(args.out, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    print("[bench] → %s" % args.out)
    return 0


def strip_suggestions(brief: str) -> str:
    """去掉通行/探索建议（强制视觉问答时监督器就是这么做的：targets=[]）。"""
    out = []
    skip = False
    for ln in brief.splitlines():
        if ln.startswith("通行建议") or ln.startswith("探索建议"):
            skip = True
            continue
        if skip:
            if ln.startswith("- 去「") or "≈" in ln or ln.startswith("探索建议"):
                continue
            skip = False
        if "≈" in ln:
            continue
        out.append(ln)
    return "\n".join(out)


# ---------------------------------------------------------------------------
# qa：强制视觉问答对照（run14 里 28 次 note 只有 8 次被监督器接受）
# ---------------------------------------------------------------------------
def cmd_qa(args) -> int:
    meta = json.load(open(os.path.join(args.frames, "poses.json"), encoding="utf-8"))
    samples = [s for s in meta["frames"] if s.get("qa_truth")]
    out: dict = {"generated_at": time.strftime("%Y-%m-%d %H:%M:%S"), "variants": []}
    variants = [
        ("qa_state_only_768", "state", 768, "robot"),
        ("qa_fullbrief_768", "full", 768, "robot"),
        ("qa_fullbrief_1280", "full", 1280, "robot"),
        ("qa_fullbrief_512", "full", 512, "robot"),
        ("qa_fullbrief_768_short_sys", "full", 768, "short"),
    ]
    for name, mode, ms, sysname in variants:
        rows = []
        for s in samples:
            s2 = dict(s)
            if mode == "full":
                s2["brief"] = strip_suggestions(s.get("brief") or "")
            else:
                s2["brief"] = ""
            msgs = _build_messages(s2, args.frames, instruction=QA_QUESTION, qa=True,
                                   nonce="qa-%s-%s" % (name, s["id"]), image_max_side=ms,
                                   image_quality=82, system=sysname)
            r = _call(args.vllm, args.model, msgs, 32, True)
            got = norm_action(r["answer"]).replace("note ", "")
            rows.append({"id": s["id"], "truth": s["qa_truth"], "answer": r["answer"][:60],
                         "got": got, "ok": got == s["qa_truth"], "latency_s": _r3(r["latency_s"]),
                         "prompt_tokens": r["prompt_tokens"], "mm_tokens": r["multimodal_tokens"]})
        ok = sum(1 for x in rows if x["ok"])
        out["variants"].append({"name": name, "n": len(rows), "ok": ok,
                                "acc": round(ok / max(1, len(rows)), 3),
                                "latency_mean_s": _r3(statistics.mean(x["latency_s"] for x in rows)),
                                "prompt_tokens_mean": round(statistics.mean(x["prompt_tokens"] for x in rows), 1),
                                "mm_tokens_mean": round(statistics.mean(x["mm_tokens"] for x in rows), 1),
                                "rows": rows})
        print("[qa] %-28s %d/%d acc=%.2f lat=%.3f prompt=%.0f mm=%.0f" % (
            name, ok, len(rows), ok / max(1, len(rows)),
            statistics.mean(x["latency_s"] for x in rows),
            statistics.mean(x["prompt_tokens"] for x in rows),
            statistics.mean(x["mm_tokens"] for x in rows)), flush=True)
    json.dump(out, open(args.out, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    print("[qa] → %s" % args.out)
    return 0


# ---------------------------------------------------------------------------
# ab：交错重复的 A/B（降噪），比较 prompt 压缩方案
# ---------------------------------------------------------------------------
AB_VARIANTS = [
    ("A_baseline", dict(system="robot", brief_mode="full", image_max_side=768, n_history=0)),
    ("B_short_sys", dict(system="short", brief_mode="full", image_max_side=768, n_history=0)),
    ("C_short_nomap", dict(system="short", brief_mode="nomap", image_max_side=768, n_history=0)),
    ("D_short_compact", dict(system="short", brief_mode="compact", image_max_side=768, n_history=0)),
    ("E_short_nomap_hist1", dict(system="short", brief_mode="nomap", image_max_side=768, n_history=1)),
    ("F_short_nomap_512", dict(system="short", brief_mode="nomap", image_max_side=512, n_history=0)),
]


def cmd_ab(args) -> int:
    meta = json.load(open(os.path.join(args.frames, "poses.json"), encoding="utf-8"))
    samples = meta["frames"]
    if args.limit:
        samples = samples[:args.limit]
    out: dict = {"generated_at": time.strftime("%Y-%m-%d %H:%M:%S"), "vllm": args.vllm,
                 "repeats": args.repeats, "variants": []}
    acc: dict[str, list[dict]] = {n: [] for n, _ in AB_VARIANTS}
    for rep in range(args.repeats):
        for name, knobs in AB_VARIANTS:
            for i, s in enumerate(samples):
                nh = int(knobs.get("n_history", 0))
                hist = samples[max(0, i - nh):i] if nh > 0 else []
                msgs = _build_messages(s, args.frames, instruction=TASK_INSTRUCTION, history_frames=hist,
                                       nonce="ab-%s-%d-%d" % (name, rep, i), image_quality=82,
                                       **knobs)
                r = _call(args.vllm, args.model, msgs, 32, True)
                want = s.get("expected_action") or ""
                exact, key_ok = action_match(r["answer"], want) if want else (False, False)
                acc[name].append({"rep": rep, "id": s["id"], "latency_s": r["latency_s"], "want": want,
                                  "answer": r["answer"][:100], "exact": exact, "key_ok": key_ok,
                                  "prompt_tokens": r["prompt_tokens"], "mm_tokens": r["multimodal_tokens"],
                                  "cached_tokens": r["cached_tokens"]})
            rows = acc[name]
            lat = sorted(x["latency_s"] for x in rows)
            print("[ab] rep%d %-22s n=%d lat_mean=%.3f med=%.3f p90=%.3f prompt=%.0f mm=%.0f exact=%.2f" % (
                rep, name, len(rows), statistics.mean(lat), statistics.median(lat),
                lat[max(0, int(len(lat) * 0.9) - 1)],
                statistics.mean(x["prompt_tokens"] for x in rows),
                statistics.mean(x["mm_tokens"] for x in rows),
                sum(1 for x in rows if x["exact"]) / max(1, sum(1 for x in rows if x["want"]))), flush=True)
    for name, knobs in AB_VARIANTS:
        rows = acc[name]
        lat = sorted(x["latency_s"] for x in rows)
        n_eval = sum(1 for x in rows if x["want"]) or 1
        out["variants"].append({
            "name": name, "knobs": knobs, "n": len(rows),
            "latency_mean_s": _r3(statistics.mean(lat)), "latency_median_s": _r3(statistics.median(lat)),
            "latency_p90_s": _r3(lat[max(0, int(len(lat) * 0.9) - 1)]),
            "prompt_tokens_mean": round(statistics.mean(x["prompt_tokens"] for x in rows), 1),
            "mm_tokens_mean": round(statistics.mean(x["mm_tokens"] for x in rows), 1),
            "exact_rate": round(sum(1 for x in rows if x["exact"]) / n_eval, 3),
            "key_rate": round(sum(1 for x in rows if x["key_ok"]) / n_eval, 3),
            "rows": rows})
    json.dump(out, open(args.out, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    print("[ab] → %s" % args.out)
    return 0


# ---------------------------------------------------------------------------
# loop：假 engine 直连 gpu8 sidecar，复刻闭环
# ---------------------------------------------------------------------------
async def _loop_once(args, cfg: dict, frames: list[bytes], briefs: list[str], idx: int) -> dict:
    import websockets

    sid = "vloop-%s-%d" % (uuid.uuid4().hex[:6], idx)
    ws_url = args.sidecar.rstrip("/") + "/ws/sessions/" + sid
    fps = float(cfg.get("fps", 8.0))
    ctx_delay = float(cfg.get("context_delay_s", 0.12))
    ctx_mode = cfg.get("context_mode", "pull")
    steps_target = int(cfg.get("steps", 6))
    opts = dict(cfg.get("options") or {})
    opts.setdefault("frame_tokens", 448)
    opts.setdefault("history_frames", 0)
    opts.setdefault("history_tokens", 64)
    opts.setdefault("history_span_s", 30.0)
    opts.setdefault("max_tokens", 32)
    opts.setdefault("recent_steps", 4)
    opts.setdefault("post_settle_s", 0.0)
    opts.setdefault("post_change_thresh", 0.012)
    opts.setdefault("fresh_timeout_s", 3.5)
    opts.setdefault("fresh_grace_s", 0.0)

    rec = {"config": cfg, "session": sid, "steps": [], "t0": time.time()}
    state = {"frame_idx": 0, "action_ms": 0.0, "ctx_seq": 0, "done": False, "brief_i": 0}
    t_start = _now()
    # 每轮给简报加一个唯一前缀，保证 vLLM 前缀缓存不会命中（否则重复跑同一序列会变快，失真）
    nonce = "【闭环实验 %s】" % sid
    briefs = [nonce + b for b in briefs]

    async with websockets.connect(ws_url, max_size=None, ping_interval=None) as ws:
        hello = json.loads(await ws.recv())
        rec["hello"] = hello.get("type")
        await ws.send(json.dumps({
            "type": "hello", "client": "visual_loop_probe", "protocol": 1, "options": opts,
            "target": {"robot": True, "kind": "robot", "url": "probe://sim"}}))
        ready = None
        while True:
            m = json.loads(await ws.recv())
            if m.get("type") == "ready":
                ready = m
                break
            if m.get("type") == "error":
                rec["error"] = m.get("error")
                return rec
        rec["ready_config"] = (ready or {}).get("config")

        async def pusher():
            seq = 0
            period = 1.0 / fps
            while not state["done"]:
                jpg = frames[state["frame_idx"] % len(frames)]
                try:
                    await ws.send(FRAME_HEADER.pack(time.time(), seq) + jpg)
                except Exception:  # noqa: BLE001
                    return
                seq += 1
                await asyncio.sleep(period)

        push_task = asyncio.create_task(pusher())
        await asyncio.sleep(0.35)  # 让 runtime 先收到几帧
        await ws.send(json.dumps({"type": "task", "instruction": cfg.get("instruction") or TASK_INSTRUCTION}))

        t_step = {}
        while not state["done"]:
            try:
                raw = await asyncio.wait_for(ws.recv(), timeout=cfg.get("timeout_s", 40.0))
            except asyncio.TimeoutError:
                rec["timeout"] = True
                break
            if isinstance(raw, bytes):
                continue
            m = json.loads(raw)
            typ = m.get("type")
            if typ == "context_request":
                seq = m.get("seq")
                state["ctx_seq"] = seq
                t_req = _now()
                if ctx_mode == "push" and state.get("pushed_brief"):
                    await ws.send(json.dumps({"type": "context", "text": state["pushed_brief"], "seq": seq}))
                    rec.setdefault("ctx_wait_local", []).append(_r3(_now() - t_req))
                else:
                    await asyncio.sleep(ctx_delay)
                    brief = briefs[state["brief_i"] % len(briefs)]
                    state["pushed_brief"] = brief
                    await ws.send(json.dumps({"type": "context", "text": brief, "seq": seq}))
                    rec.setdefault("ctx_wait_local", []).append(_r3(_now() - t_req))
            elif typ == "action":
                t_recv = _now()
                act = m.get("action") or {}
                name = str(act.get("action") or "")
                if name == "hold":
                    ms = float(act.get("ms") or 500)
                elif name == "wait":
                    ms = 1000.0
                elif name == "note":
                    ms = 20.0
                elif name == "key":
                    ms = 60.0
                else:
                    ms = 20.0
                await asyncio.sleep(ms / 1000.0)
                await ws.send(json.dumps({
                    "type": "action_result", "action_id": m.get("action_id"), "executed": True,
                    "error": "", "action_ts": time.time(),
                    "exec": {"ms": ms, "exec_ms": _r1((_now() - t_recv) * 1000.0)}}))
                rec["steps"].append({"step": m.get("step"), "action": act,
                                     "exec_ms": _r1((_now() - t_recv) * 1000.0),
                                     "latency_s": m.get("latency_s"),
                                     "window_tokens": m.get("window_tokens"),
                                     "history_frames": m.get("history_frames")})
                state["frame_idx"] += 1
                state["brief_i"] += 1
                if name == "done" or len(rec["steps"]) >= steps_target:
                    state["done"] = True
                    await asyncio.sleep(0.15)
                    break
                if ctx_mode == "push":
                    # 监督器在动作完成后立刻推一份新简报（不等 sidecar 的 context_request）
                    state["pushed_brief"] = briefs[state["brief_i"] % len(briefs)]
                    await ws.send(json.dumps({"type": "context", "text": state["pushed_brief"]}))
            elif typ == "state":
                st = m.get("state") or {}
                rec["sidecar_stats"] = st.get("stats")
                rec["sidecar_steps"] = st.get("steps")
            elif typ == "error":
                rec.setdefault("errors", []).append(m.get("error"))
        state["done"] = True
        push_task.cancel()
        try:
            await ws.send(json.dumps({"type": "stop"}))
        except Exception:  # noqa: BLE001
            pass
        await asyncio.sleep(0.1)
        # 收尾：读一次 state 拿完整 steps
        try:
            body, _ = http_get(args.sidecar.rstrip("/") + "/sessions", timeout=8.0)
            for s in (json.loads(body).get("sessions") or []):
                if s.get("session_id") == sid:
                    rec["final_steps"] = s.get("steps")
                    rec["final_stats"] = s.get("stats")
        except Exception as e:  # noqa: BLE001
            rec["final_error"] = repr(e)
    rec["wall_s"] = _r3(_now() - t_start)
    return rec


def cmd_loop(args) -> int:
    meta = json.load(open(os.path.join(args.frames, "poses.json"), encoding="utf-8"))
    frames = [open(os.path.join(args.frames, f["file"]), "rb").read() for f in meta["frames"]]
    briefs = [f.get("brief") or "" for f in meta["frames"] if f.get("brief")]
    if not briefs:
        briefs = ["（无简报）"]
    configs = json.load(open(args.config, encoding="utf-8")) if args.config else [
        {"name": "baseline", "fps": 8.0, "context_delay_s": 0.12, "context_mode": "pull", "steps": args.steps},
    ]
    out = {"generated_at": time.strftime("%Y-%m-%d %H:%M:%S"), "sidecar": args.sidecar,
           "frames": args.frames, "runs": []}
    for rep in range(args.repeats):
        for i, cfg in enumerate(configs):
            if args.steps and "steps" not in cfg:
                cfg["steps"] = args.steps
            r = asyncio.run(_loop_once(args, cfg, frames, briefs, rep * 100 + i))
            r["repeat"] = rep
            steps = r.get("final_steps") or r.get("sidecar_steps") or []
            r["steps_summary"] = [{"step": s.get("step"), "action": s.get("action"),
                                   "wait_s": s.get("wait_s"), "gen_s": s.get("gen_s"),
                                   "ack_s": s.get("ack_s"), "cycle_s": s.get("cycle_s"),
                                   "latency_s": s.get("latency_s"), "exec": s.get("exec"),
                                   "prompt_tokens": s.get("prompt_tokens"),
                                   "multimodal_tokens": s.get("multimodal_tokens"),
                                   "history_frames": s.get("history_frames")} for s in steps]
            cyc = [s["cycle_s"] for s in r["steps_summary"] if s.get("cycle_s")]
            if cyc:
                r["summary"] = {"n": len(cyc), "cycle_mean_s": _r3(statistics.mean(cyc)),
                                "cycle_median_s": _r3(statistics.median(cyc)),
                                "wait_mean_s": _r3(statistics.mean(s["wait_s"] or 0 for s in r["steps_summary"])),
                                "gen_mean_s": _r3(statistics.mean(s["gen_s"] or 0 for s in r["steps_summary"])),
                                "ack_mean_s": _r3(statistics.mean(s["ack_s"] or 0 for s in r["steps_summary"])),
                                "model_latency_mean_s": _r3(statistics.mean(s["latency_s"] or 0 for s in r["steps_summary"])),
                                "gen_overhead_mean_s": _r3(statistics.mean(
                                    (s["gen_s"] or 0) - (s["latency_s"] or 0) for s in r["steps_summary"]))}
            out["runs"].append(r)
            print("[loop] rep%d %-18s %s" % (rep, cfg.get("name"), json.dumps(r.get("summary") or {}, ensure_ascii=False)), flush=True)
    json.dump(out, open(args.out, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    print("[loop] → %s" % args.out)
    return 0


# ---------------------------------------------------------------------------
def main() -> int:
    ap = argparse.ArgumentParser(description="R12 视觉闭环探针")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("local")
    p.add_argument("--engine", default="http://127.0.0.1:9022")
    p.add_argument("--demo", default="http://127.0.0.1:7501")
    p.add_argument("--sidecar", default="http://115.231.162.180:9012")
    p.add_argument("--sim", default="http://127.0.0.1:8787")
    p.add_argument("--memory", default="")
    p.add_argument("--poses", default="")
    p.add_argument("--n", type=int, default=20)
    p.add_argument("--out", default="")
    p.set_defaults(func=cmd_local)

    p = sub.add_parser("frames")
    p.add_argument("--url", default="http://127.0.0.1:8787/?view=fpv")
    p.add_argument("--poses", required=True)
    p.add_argument("--memory", default="")
    p.add_argument("--outdir", required=True)
    p.add_argument("--quality", type=int, default=90)
    p.add_argument("--max-side", type=int, default=896)
    p.add_argument("--jpeg-quality", type=int, default=62)
    p.add_argument("--settle-ms", type=int, default=450)
    p.add_argument("--qa-radius", type=float, default=2.0)
    p.add_argument("--limit", type=int, default=0)
    p.set_defaults(func=cmd_frames)

    p = sub.add_parser("bench")
    p.add_argument("--frames", required=True)
    p.add_argument("--vllm", default="http://127.0.0.1:9007")
    p.add_argument("--model", default="qwen3.8-flash-next")
    p.add_argument("--out", default="bench.json")
    p.add_argument("--limit", type=int, default=0)
    p.set_defaults(func=cmd_bench)

    p = sub.add_parser("qa")
    p.add_argument("--frames", required=True)
    p.add_argument("--vllm", default="http://127.0.0.1:9007")
    p.add_argument("--model", default="qwen3.8-flash-next")
    p.add_argument("--out", default="qa.json")
    p.set_defaults(func=cmd_qa)

    p = sub.add_parser("ab")
    p.add_argument("--frames", required=True)
    p.add_argument("--vllm", default="http://127.0.0.1:9007")
    p.add_argument("--model", default="qwen3.8-flash-next")
    p.add_argument("--out", default="ab.json")
    p.add_argument("--repeats", type=int, default=3)
    p.add_argument("--limit", type=int, default=0)
    p.set_defaults(func=cmd_ab)

    p = sub.add_parser("loop")
    p.add_argument("--frames", required=True)
    p.add_argument("--sidecar", default="ws://115.231.162.180:9012")
    p.add_argument("--config", default="")
    p.add_argument("--steps", type=int, default=6)
    p.add_argument("--repeats", type=int, default=1)
    p.add_argument("--out", default="loop.json")
    p.set_defaults(func=cmd_loop)

    args = ap.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
