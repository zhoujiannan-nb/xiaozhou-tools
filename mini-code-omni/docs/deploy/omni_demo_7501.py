# -*- coding: utf-8 -*-
"""TASK 02 演示 / 端到端驱动：7501 omni 分支 → 9022 engine → 隔离 Chrome（可见窗口）→ gpu8 sidecar → vLLM。

默认（演示模式）：
  1. 确认 8787 仿真页、9022 engine、7501 客户端在线（缺哪个就用 docs/deploy 里的 bat 拉起）；
  2. 通过 7501 启动一个「可见窗口」隔离 Chrome 会话（browser_headless=false）打开单文件仿真页；
  3. 打开 7501 的 Omni 观看窗口（/omni 页面，实时帧 + 动作步骤）；
  4. 重置世界 → 逐条发送「逐字照抄」指令，由 27B 视觉模型输出动作、engine 以 CDP 注入按键，
     不抢宿主机鼠标键盘；
  5. 打印每步耗时/模型延迟，结束时保存证据 JSON 与截图到 docs/evidence/。

用法：
  python omni_demo_7501.py                 # 可见窗口演示
  python omni_demo_7501.py --headless      # 无头回归（不弹窗）
  python omni_demo_7501.py --no-viewer     # 不打开 7501 观看窗口
  python omni_demo_7501.py --route-file X  # 自定义路线；--out FILE 证据输出
"""
import json
import os
import re
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

HERE = Path(__file__).resolve().parent
MINI_ROOT = HERE.parents[1]
SIM_ROOT = MINI_ROOT.parent / "robot_home_sim"
EVID = MINI_ROOT / "docs" / "evidence"
BASE = "http://127.0.0.1:7501"
ENGINE = "http://127.0.0.1:9022"
SIM = "http://127.0.0.1:8787/"
CDP = "http://127.0.0.1:9333"
CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
# Visible demo layout on a 1440x900 screen: sim window on the left, 7501
# viewer on the right (no overlap, nothing pulsing/resizing).
SIM_RECT = [10, 10, 1000, 880]
TEMPLATE = "照抄下面这一行作为你的全部输出（不要解释、不要加字、不要换行）：\n%s"
# TASK 02 route (34 actions). Hold durations are rounded to 20 ms so each one
# fits the 3-character shorthand <KEY><base36(ms/20)> (e.g. WLM = 15560 ms):
# the model then emits only 3-4 tokens, i.e. one speculative decode step.
DEFAULT_ROUTE = """W:2160 D:960 W:6880 D:940 W:620 E:780 K:20 Digit2 J:2020
Digit3 K:1260 Digit4 J:160 Digit6 K:580 Q:780 Digit2 K:2020
Digit3 J:1280 Digit4 K:160 D:960 W:3340 A:960
W:15560 RIDE
W:8040 D:960 W:13340
W:1500 D:960 W:540 Digit6 J:540 WAIT:1.2"""
B36 = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
# Deterministic reference heading (deg) after each translation token.  In real
# time each held rotation varies by about +-1.5 deg (frame quantisation), so the
# supervisor re-aims the chassis before long straight runs and the lift approach.
# Token 26 (the 15.56 s straight in the 4F dining corridor) is handled by
# corridor_apt_straight() instead of a fixed reference.
REF_YAW = {1: -180.0, 3: 88.6, 5: 0.4, 24: -91.0, 28: 0.0,
           30: -90.0, 31: -90.0, 33: 177.2}


def shorthand(key, ms):
    """<KEY><2 base36 chars> encoding ms/20 (20 ms grid); sidecar parses it as hold."""
    v = max(1, min(1295, int(round(int(ms) / 20.0))))
    return "%s%s%s" % (key, B36[v // 36], B36[v % 36])


def get(path, timeout=15, base=None):
    with urllib.request.urlopen((base or BASE) + path, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def post(path, body, timeout=60, base=None):
    req = urllib.request.Request((base or BASE) + path, data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def http_ok(url, timeout=4):
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return r.status == 200
    except Exception:
        return False


def launch_bat(name):
    bat = str(HERE / name)
    subprocess.run([sys.executable, str(HERE / "launch_detached.py"), bat],
                   capture_output=True, text=True, timeout=60)


# gpu8 model side (Qwen3.8-Flash-Next vision10fps sidecar :9012 -> vLLM :9007).
# Override with OMNI_SIDECAR / OMNI_GPU8_SSH / OMNI_GPU8_SIDECAR_CT / OMNI_GPU8_VLLM_CT.
SIDECAR = os.environ.get("OMNI_SIDECAR", "http://115.231.162.180:9012")
GPU8_SSH = os.environ.get("OMNI_GPU8_SSH", "gpu8")
GPU8_SIDECAR_CT = os.environ.get("OMNI_GPU8_SIDECAR_CT", "qwen-27b-sidecar")
GPU8_VLLM_CT = os.environ.get("OMNI_GPU8_VLLM_CT", "qwen-vision10fps")
GPU8_VLLM_START = os.environ.get(
    "OMNI_GPU8_VLLM_START",
    "/data/models/deploy/Qwen3.8-Flash-Next-W4A16-AutoRound-server-vision10fps/start_vllm_hi.sh")


def sidecar_health(timeout=4):
    """Return the sidecar /health dict when ok+encoder_ready, else None."""
    try:
        with urllib.request.urlopen(SIDECAR.rstrip("/") + "/health", timeout=timeout) as r:
            d = json.loads(r.read().decode("utf-8", "replace"))
        return d if (d.get("ok") and d.get("encoder_ready")) else None
    except Exception:
        return None


def _ssh(cmd, timeout=30):
    try:
        p = subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8", GPU8_SSH, cmd],
                           capture_output=True, text=True, timeout=timeout)
        return p.returncode, ((p.stdout or "") + (p.stderr or "")).strip()
    except Exception as e:
        return 1, repr(e)


def ensure_model_service():
    """Check gpu8 sidecar :9012; if down, try to bring vLLM :9007 + sidecar back via ssh gpu8."""
    h = sidecar_health()
    if h:
        print("[服务] gpu8 sidecar %s: 在线（model=%s, vllm=%s）" % (
            SIDECAR, h.get("model"), h.get("vllm_url")), flush=True)
        return True
    print("[服务] gpu8 sidecar %s 未就绪 → 尝试 ssh %s 拉起" % (SIDECAR, GPU8_SSH), flush=True)
    rc, out = _ssh("curl -s -m 4 http://127.0.0.1:9007/v1/models")
    if '"qwen3.8-flash-next"' not in out:
        print("[服务] gpu8 vLLM :9007 未就绪 → 启动 %s（MM_SHORT=262144，约 1–3 分钟）" % GPU8_VLLM_CT, flush=True)
        rc, out = _ssh("MM_SHORT=262144 bash %s" % GPU8_VLLM_START, timeout=60)
        print("[服务] start_vllm: rc=%s %s" % (rc, out[:200]), flush=True)
        t0 = time.time()
        while time.time() - t0 < 240:
            rc, out = _ssh("curl -s -m 4 http://127.0.0.1:9007/v1/models")
            if '"qwen3.8-flash-next"' in out:
                break
            time.sleep(3)
        else:
            print("[服务] gpu8 vLLM 启动超时（240s）", flush=True)
            return False
    rc, out = _ssh("docker restart %s" % GPU8_SIDECAR_CT, timeout=60)
    print("[服务] docker restart %s: rc=%s %s" % (GPU8_SIDECAR_CT, rc, out[:120]), flush=True)
    if rc != 0:
        rc, out = _ssh("bash /data/models/deploy/qwen38-27b-vl/start_sidecar_27b.sh", timeout=60)
        print("[服务] start_sidecar_27b.sh: rc=%s %s" % (rc, out[:200]), flush=True)
    t0 = time.time()
    while time.time() - t0 < 90:
        h = sidecar_health()
        if h:
            print("[服务] gpu8 sidecar 已就绪（%.0fs）" % (time.time() - t0), flush=True)
            return True
        time.sleep(2)
    print("[服务] gpu8 sidecar 重启后仍不可用：请检查 ssh %s 'docker logs --tail 50 %s'" % (
        GPU8_SSH, GPU8_SIDECAR_CT), flush=True)
    return False


def ensure_services():
    ok = True
    if not http_ok(SIM):
        print("[服务] 8787 未启动 → 拉起 start_sim_8787.bat", flush=True)
        launch_bat("start_sim_8787.bat")
        t0 = time.time()
        while time.time() - t0 < 20 and not http_ok(SIM):
            time.sleep(0.4)
        ok = ok and http_ok(SIM)
    print("[服务] 仿真页 8787: %s" % ("在线" if http_ok(SIM) else "离线"), flush=True)
    if not http_ok(ENGINE + "/health"):
        print("[服务] 9022 engine 未启动 → 拉起 start_engine_demo_9022.bat", flush=True)
        launch_bat("start_engine_demo_9022.bat")
        t0 = time.time()
        while time.time() - t0 < 40 and not http_ok(ENGINE + "/health"):
            time.sleep(0.5)
    print("[服务] Engine 9022: %s" % ("在线" if http_ok(ENGINE + "/health") else "离线"), flush=True)
    if not http_ok(BASE + "/api/omni/session/state"):
        print("[服务] 7501 客户端未启动 → 拉起 start_client_7501.bat", flush=True)
        launch_bat("start_client_7501.bat")
        t0 = time.time()
        while time.time() - t0 < 40 and not http_ok(BASE + "/api/omni/session/state"):
            time.sleep(0.5)
    print("[服务] 7501 客户端: %s" % ("在线" if http_ok(BASE + "/api/omni/session/state") else "离线"), flush=True)
    ok = ok and ensure_model_service()
    return ok and http_ok(BASE + "/api/omni/session/state")


def close_old_viewers():
    """Close a viewer window left over from a previous demo (same profile)."""
    try:
        import ctypes
        u = ctypes.windll.user32
        proc = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
        found = []

        def cb(h, _l):
            if u.IsWindowVisible(h):
                n = u.GetWindowTextLengthW(h)
                if n > 0:
                    buf = ctypes.create_unicode_buffer(n + 1)
                    u.GetWindowTextW(h, buf, n + 1)
                    if buf.value.startswith("MiniCode Omni"):
                        found.append(h)
                        u.PostMessageW(h, 0x0010, 0, 0)  # WM_CLOSE
            return True

        u.EnumWindows(proc(cb), 0)
        if found:
            time.sleep(0.8)
            print("[窗口] 关闭旧观看窗口 %d 个" % len(found), flush=True)
    except Exception:
        pass


def open_viewer():
    """Open the 7501 Omni page in its own small Chrome app window next to the sim.

    Launched through WMI Win32_Process.Create (like launch_detached.py) so the
    window is NOT a child of this script's shell and stays on screen after the
    demo finishes (the shell reaps its own process tree when a command returns).
    """
    sw, sh = 1440, 900
    try:
        import ctypes
        u = ctypes.windll.user32
        sw, sh = int(u.GetSystemMetrics(0)), int(u.GetSystemMetrics(1))
    except Exception:
        pass
    sim_left, sim_top, sim_w, sim_h = SIM_RECT
    vx = sim_left + sim_w + 6
    vw = min(max(sw - vx - 8, 360), 520)
    vy, vh = sim_top, min(sim_h, sh - sim_top - 8)
    prof = MINI_ROOT / "build" / "omni" / "demo-viewer-profile"
    prof.mkdir(parents=True, exist_ok=True)
    close_old_viewers()
    args = [CHROME,
            "--user-data-dir=%s" % prof,
            "--app=%s/omni" % BASE,
            "--window-position=%d,%d" % (vx, vy),
            "--window-size=%d,%d" % (vw, vh),
            "--no-first-run", "--no-default-browser-check",
            "--disable-session-crashed-bubble", "--hide-crash-restore-bubble",
            "--disable-background-timer-throttling",
            "--disable-backgrounding-occluded-windows"]
    cmdline = subprocess.list2cmdline(args)
    ps = ("$r = [wmiclass]'Win32_Process'; "
          "$x = $r.Create('%s'); "
          "Write-Output ('ret=' + $x.ReturnValue + ' pid=' + $x.ProcessId)" % cmdline.replace("'", "''"))
    try:
        out = subprocess.run(["powershell", "-NoProfile", "-Command", ps],
                             capture_output=True, text=True, timeout=60)
        print("[窗口] 已打开 7501 Omni 观看窗口 %s/omni（%dx%d @ %d,%d）%s" % (
            BASE, vw, vh, vx, vy, out.stdout.strip()), flush=True)
    except Exception as e:
        print("[窗口] 打开观看窗口失败: %r" % (e,), flush=True)


SIM_JS = r"""() => {
  const S = window.__SIM__; if (!S || !S.state) return {err:'no sim'};
  const s = S.state(), rt = s.robot;
  return {view:s.view, level:s.level, phase:s.lift.phase,
    x:+(+rt.x).toFixed(3), z:+(+rt.z).toFixed(3), yawDeg:+((+rt.yaw)*180/Math.PI).toFixed(2),
    liftMm:rt.liftMm, sel:rt.selected, selName:rt.selectedJoint, grip:+(+rt.gripper).toFixed(3),
    jointsDeg: rt.jointsDeg.map(v=>+v.toFixed(1)),
    held:(s.holding||[]).join(','), trash:s.trash, done:s.trashDone,
    item:{held:s.trashItem.held, binned:s.trashItem.binned, level:s.trashItem.level},
    odom:+(+rt.odometer).toFixed(2), toast:s.toast};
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

    def state(self):
        return self.pg.evaluate(SIM_JS)

    def close(self):
        # connect_over_cdp + browser.close() also shuts the isolated Chrome down
        # (that is what we want for headless regression runs).
        try:
            self.b.close()
        except Exception:
            pass
        self.disconnect()

    def disconnect(self):
        # pw.stop() alone only drops the CDP link; the visible sim window and the
        # 7501 session keep running so the final frame stays on screen.
        try:
            self.pw.stop()
        except Exception:
            pass


def session_state():
    s = get("/api/omni/session/state")
    rem = s.get("remote") or {}
    task = rem.get("task") or {}
    return {"active": task.get("active"), "busy": task.get("busy"), "id": task.get("id"),
            "steps": rem.get("steps") or [], "last_error": rem.get("last_error") or "",
            "stats": rem.get("stats") or {}, "events": rem.get("events") or [],
            "stream": s.get("stream") or {}}


def start_session(headless, max_tokens=16):
    try:
        post("/api/omni/session/stop", {})
    except Exception:
        pass
    body = {"browser": True, "browser_url": SIM + "?t=%d" % int(time.time() * 1000),
            "browser_headless": bool(headless), "fps": 15, "max_side": 1080,
            "grid": True, "jpeg_quality": 72,
            "history_frames": 0, "recent_steps": 0, "max_tokens": max_tokens,
            "frame_tokens": 448, "post_settle_s": 0.0}
    if not headless:
        body["browser_rect"] = SIM_RECT
    t0 = time.time()
    r = post("/api/omni/session/start", body)
    if not r.get("ok"):
        print("启动会话失败:", json.dumps(r, ensure_ascii=False)[:400], flush=True)
        return False
    print("[会话] %s target=%s" % (r.get("session_id"), json.dumps(r.get("target"), ensure_ascii=False)), flush=True)
    while time.time() - t0 < 60:
        st = get("/api/omni/session/state")
        stream = st.get("stream") or {}
        if stream.get("ready"):
            w = stream.get("window") or {}
            print("[会话] 视频流就绪 %.1fs · %s" % (time.time() - t0, json.dumps(
                {"title": w.get("title"), "url": w.get("url"), "chromeless": headless}, ensure_ascii=False)), flush=True)
            return True
        time.sleep(0.25)
    print("视频流未就绪:", json.dumps(get("/api/omni/session/state"), ensure_ascii=False)[:400], flush=True)
    return False


LAST_TID = 0


def run_action(sim, line, timeout=60.0, allow_wait=False):
    global LAST_TID
    st = session_state()
    for attempt in (1, 2):
        t_send = time.time()
        r = post("/api/omni/session/task", {"instruction": TEMPLATE % line})
        if not r.get("ok", True):
            print("  send failed:", r, flush=True)
            time.sleep(0.5)
            continue
        t0 = time.time()
        tid = None
        while time.time() - t0 < timeout:
            st = session_state()
            if tid is None and st["id"] != LAST_TID:
                tid = st["id"]
            if tid is None:
                time.sleep(0.08)
                continue
            mine = [rec for rec in st["steps"] if rec.get("task_id") == tid]
            for rec in mine:
                act = rec.get("action") or {}
                if str(act.get("action")) == "wait" and not allow_wait:
                    continue
                if ("executed" in rec) or rec.get("error"):
                    LAST_TID = tid
                    return act, rec, round(time.time() - t_send, 2), st
            if st["active"] is False and not mine and time.time() - t0 > 3.0:
                print("  task ended without action:", str(st["last_error"])[:120], flush=True)
                break
            time.sleep(0.08)
        else:
            print("  TIMEOUT waiting for action '%s'" % line, flush=True)
            return None, None, round(time.time() - t0, 2), st
    return None, None, 0.0, st


def wrap_deg(d):
    return ((d + 180.0) % 360.0) - 180.0


def literal_action(sim, records, key, ms, kind=None, tok=None):
    """One literal shorthand hold through the model: returns (ok, s, dt, line)."""
    line = shorthand(key, ms)
    act, rec, dt, _st = run_action(sim, line)
    s = sim.state()
    ok = bool(act and act.get("action") == "hold" and str(act.get("key")).upper() == key.upper()
              and int(act.get("ms") or 0) == int(round(int(ms) / 20.0)) * 20)
    out = {"line": line, "wall_s": dt, "latency_s": (rec or {}).get("latency_s"),
           "exec": (rec or {}).get("exec") or {}, "action": act, "ok": ok, "sim": s,
           "answer": str((rec or {}).get("answer") or "")[:80]}
    if kind:
        out["kind"] = kind
    if tok:
        out["tok"] = tok
    records.append(out)
    return ok, s, dt, line


def aim_yaw(sim, records, target, lo, hi, label, attempts=3, kind="corridor_aim"):
    """Closed-loop heading: pulse A/D via literal shorthand until yaw is in [lo, hi]."""
    s = sim.state()
    for k in range(attempts):
        y = s["yawDeg"]
        if lo <= y <= hi:
            return True, s
        err = wrap_deg(target - y)
        key = "A" if err > 0 else "D"
        cms = int(round(abs(err) * 3.141592653589793 / 180.0 / 1.65 * 1000.0 / 20.0)) * 20
        cms = max(20, min(2000, cms))
        ok, s2, dt, line = literal_action(sim, records, key, cms, kind=kind)
        records[-1]["err_deg"] = round(err, 2)
        records[-1]["window"] = [round(lo, 2), round(hi, 2)]
        print("   [%s %d] 航向 %+.1f° → 目标 %+.1f° (允许 %+.1f..%+.1f°) · %s (%.0f ms) 步=%.2fs %s -> yaw=%+.1f°" % (
            label, k + 1, y, target, lo, hi, line, cms, dt, "OK" if ok else "MISMATCH", s2["yawDeg"]), flush=True)
        s = s2
        if not ok:
            return False, s
    y = s["yawDeg"]
    return (lo <= y <= hi), s


def corridor_apt_straight(sim, records):
    """Closed-loop replacement for token 26 (W:15560) in the 4F dining corridor.

    Real-time held rotations land anywhere within about +-1.5 deg of the requested
    heading (frame quantisation), and the corridor between the dining table
    (X <= 3.03 -> robot centre must keep X >= 3.36) and the sideboard
    (X >= 3.77, Z 0.445..1.355 -> centre must keep X <= 3.44) leaves only ~4 cm of
    lateral room over the 7 m run.  A single blind hold therefore ends on a wall as
    soon as the heading is off by ~1 deg.  Drive it in three short segments, each
    re-aimed from the live pose, and give each segment a heading window derived from
    those clearances:
      seg1 Z -2.04 -> 0.24  (past the table corner; may slide along the table face)
      seg2 Z  0.24 -> 1.75  (past the sideboard; heading capped so X(1.355) <= 3.42)
      seg3 Z  1.75 -> 4.96  (open run into the lift car; X(4.92) kept in 3.24..3.62)
    """
    import math
    deg = math.degrees
    s = sim.state()
    if s["level"] != "apt":
        return True, s
    print("   [走廊分段] 起点 (%.3f, %.3f) yaw=%+.1f°" % (s["x"], s["z"], s["yawDeg"]), flush=True)
    # --- segment 1: Z -> 0.24 ---
    ok, s = aim_yaw(sim, records, -0.8, -4.5, 1.8, "走廊对准1")
    if not ok:
        print("   [走廊分段] seg1 对准失败 yaw=%+.1f°" % s["yawDeg"], flush=True)
        return False, s
    ms1 = int(round(((0.24 - s["z"]) / 0.45 * 1000.0) / 20.0)) * 20
    ms1 = max(200, ms1)
    ok, s, dt, line = literal_action(sim, records, "W", ms1, kind="segment", tok="W:15560#1")
    print("   [走廊分段 1/3] %s (%.0f ms) 步=%.2fs -> (%.3f, %.3f) yaw=%+.1f°" % (
        line, ms1, dt, s["x"], s["z"], s["yawDeg"]), flush=True)
    if not ok or not (3.29 <= s["x"] <= 3.50) or abs(s["z"] - 0.24) > 0.07:
        print("   [走廊分段] seg1 终点异常", flush=True)
        return False, s
    # --- segment 2: Z -> 1.75 (sideboard pinch) ---
    x1, z1 = s["x"], s["z"]
    lo2 = -4.0
    hi2 = deg(math.atan2(3.42 - x1, 1.355 - z1))
    want2 = deg(math.atan2(3.41 - x1, 1.75 - z1))
    target2 = max(lo2 + 0.3, min(want2, hi2 - 0.9))
    ok, s = aim_yaw(sim, records, target2, lo2, hi2, "走廊对准2")
    if not ok and not (lo2 - 0.6 <= s["yawDeg"] <= hi2 + 0.2):
        print("   [走廊分段] seg2 对准失败 yaw=%+.1f° (允许 %+.1f..%+.1f°)" % (s["yawDeg"], lo2, hi2), flush=True)
        return False, s
    ms2 = int(round(((1.75 - s["z"]) / 0.45 * 1000.0) / 20.0)) * 20
    ms2 = max(200, ms2)
    ok, s, dt, line = literal_action(sim, records, "W", ms2, kind="segment", tok="W:15560#2")
    print("   [走廊分段 2/3] %s (%.0f ms) 步=%.2fs -> (%.3f, %.3f) yaw=%+.1f°" % (
        line, ms2, dt, s["x"], s["z"], s["yawDeg"]), flush=True)
    if not ok or not (3.24 <= s["x"] <= 3.47) or abs(s["z"] - 1.75) > 0.09:
        print("   [走廊分段] seg2 终点异常", flush=True)
        return False, s
    # --- segment 3: Z -> 4.96 (into the lift car) ---
    x2, z2 = s["x"], s["z"]
    lo3 = max(deg(math.atan2(3.30 - x2, 3.97 - z2)),
              deg(math.atan2(3.20 - x2, 3.31 - z2)),
              deg(math.atan2(3.24 - x2, 4.92 - z2)))
    hi3 = deg(math.atan2(3.62 - x2, 4.92 - z2))
    want3 = deg(math.atan2(3.43 - x2, 4.95 - z2))
    target3 = max(lo3 + 0.4, min(want3, hi3 - 0.4))
    ok, s = aim_yaw(sim, records, target3, lo3, hi3, "走廊对准3")
    if not ok and not (lo3 - 0.3 <= s["yawDeg"] <= hi3 + 0.3):
        print("   [走廊分段] seg3 对准失败 yaw=%+.1f° (允许 %+.1f..%+.1f°)" % (s["yawDeg"], lo3, hi3), flush=True)
        return False, s
    ms3 = int(round(((4.96 - s["z"]) / 0.45 * 1000.0) / 20.0)) * 20
    ms3 = max(200, ms3)
    ok, s, dt, line = literal_action(sim, records, "W", ms3, kind="segment", tok="W:15560#3")
    print("   [走廊分段 3/3] %s (%.0f ms) 步=%.2fs -> (%.3f, %.3f) yaw=%+.1f° phase=%s" % (
        line, ms3, dt, s["x"], s["z"], s["yawDeg"], s["phase"]), flush=True)
    if not ok or s["z"] < 4.80:
        print("   [走廊分段] seg3 终点异常 (z=%.3f)" % s["z"], flush=True)
        return False, s
    return True, s


def street_west_run(sim, records, target_x=-2.50, z_lane=8.78):
    """Closed-loop replacement for token 30 (W:13340) on the 1F sidewalk.

    The 1F sidewalk is only ~0.9 m wide between the bollard row (colliders at
    z 8.12..8.32, e.g. (2.06, 8.22, .1, .1)) and the north wall (z 10.61).  The
    chassis radius is R_COLL=0.33 m, so the robot centre must stay at
    z >= 8.32 + 0.33 = 8.65 m while passing the bollards; the old blind
    13.34 s hold started at z=8.699 with yaw -92.26 deg and drifted south to
    z=8.648 -> wedged on the bollard at x=2.198 (0.002 m short of the 0.33 m
    clearance).  Drive it as short re-aimed segments along a lane at
    z=8.78 m, steering at the waypoint each segment so lateral drift is
    corrected instead of accumulating.
    """
    import math
    s = sim.state()
    if s["level"] != "street":
        return True, s
    print("   [街道西行] 起点 (%.3f, %.3f) yaw=%+.1f°" % (s["x"], s["z"], s["yawDeg"]), flush=True)
    # 1) make sure the lane is north of the bollard clearance line (z >= 8.65)
    if s["z"] < z_lane - 0.05:
        ok, s = aim_yaw(sim, records, 0.0, -1.9, 1.9, "街道对准北")
        if not ok:
            print("   [街道西行] 对准北失败 yaw=%+.1f°" % s["yawDeg"], flush=True)
            return False, s
        ms = int(round((z_lane - s["z"]) / 0.45 * 1000.0 / 20.0)) * 20
        ms = max(40, min(1200, ms))
        ok, s, dt, line = literal_action(sim, records, "W", ms, kind="segment", tok="street_lane")
        print("   [街道西行] 抬到车道 %s (%.0f ms) 步=%.2fs -> (%.3f, %.3f) yaw=%+.1f°" % (
            line, ms, dt, s["x"], s["z"], s["yawDeg"]), flush=True)
        if not ok:
            return False, s
    # 2) west in <=1.6 m segments, re-aimed at the waypoint each time
    seg = 0
    while seg < 8:
        dx = target_x - s["x"]
        dz = z_lane - s["z"]
        dist = math.hypot(dx, dz)
        if dx >= -0.06:
            break
        seg += 1
        want = math.degrees(math.atan2(dx, dz))
        # The sim runs at ~30 fps, so the shortest A/D pulse (20 ms) turns
        # ~2.9 deg: a +-1.2 deg window can be unreachable and oscillate.
        # +-1.9 deg is always reachable and still keeps the 1.6 m segment
        # lateral drift <= 0.05 m (lane z=8.78 -> z >= 8.73 > 8.65).
        ok, s = aim_yaw(sim, records, want, want - 1.9, want + 1.9,
                        "街道对准%d" % seg, attempts=3)
        if not ok:
            print("   [街道西行] seg%d 对准失败 yaw=%+.1f° (目标 %+.1f°)" % (seg, s["yawDeg"], want), flush=True)
            return False, s
        step = min(1.6, max(0.15, dist))
        ms = int(round(step / 0.45 * 1000.0 / 20.0)) * 20
        ms = max(200, ms)
        x0, z0 = s["x"], s["z"]
        ok, s, dt, line = literal_action(sim, records, "W", ms, kind="segment", tok="street_west#%d" % seg)
        print("   [街道西行 %d] %s (%.0f ms) 步=%.2fs -> (%.3f, %.3f) yaw=%+.1f°" % (
            seg, line, ms, dt, s["x"], s["z"], s["yawDeg"]), flush=True)
        if not ok:
            return False, s
        if math.hypot(s["x"] - x0, s["z"] - z0) < 0.05:
            print("   [街道西行] seg%d 未移动（被挡）" % seg, flush=True)
            return False, s
    return True, s


def main():
    global LAST_TID
    args = sys.argv[1:]
    headless = "--headless" in args
    route = DEFAULT_ROUTE
    if "--route-file" in args:
        route = Path(args[args.index("--route-file") + 1]).read_text(encoding="utf-8")
    out_path = None
    if "--out" in args:
        out_path = Path(args[args.index("--out") + 1])
    tokens = route.split()
    if "--token" in args:
        tokens = tokens[:int(args[args.index("--token") + 1])]

    print("=" * 78, flush=True)
    print("LENEO L-01 · TASK 02 丢垃圾 · 7501 omni 分支驱动 · %s" % ("无头回归" if headless else "可见窗口演示"), flush=True)
    print("=" * 78, flush=True)
    if not ensure_services():
        print("服务未就绪，退出。", flush=True)
        return 2
    if not headless and "--no-viewer" not in args:
        open_viewer()
    if not start_session(headless):
        return 2
    t_ready = time.time()
    time.sleep(0.8)
    sim = Sim()
    if sim.pg is None:
        print("找不到 8787 仿真页", flush=True)
        return 2
    t0 = time.time()
    while time.time() - t0 < 60:
        try:
            if sim.pg.evaluate("() => !!(window.__SIM__ && window.__SIM__.state)"):
                break
        except Exception:
            pass
        time.sleep(0.25)
    # Warm-up step: a literal "wait" action costs one short model call and
    # pays the first-request warm-up so the real actions run at steady latency.
    st0 = session_state()
    LAST_TID = int(st0["id"] or 0)
    try:
        w_act, w_rec, w_dt, _ = run_action(sim, "wait", timeout=30.0, allow_wait=True)
        print("[预热] wait 动作 %.2fs (模型 %s s)" % (
            w_dt, (w_rec or {}).get("latency_s") if w_rec else "?"), flush=True)
    except Exception as e:
        print("[预热] 跳过: %r" % (e,), flush=True)
    sim.pg.evaluate("() => window.__SIM__ && window.__SIM__.resetWorld && window.__SIM__.resetWorld()")
    time.sleep(1.0)
    st0 = session_state()
    LAST_TID = int(st0["id"] or 0)
    s = sim.state()
    print("起点 (%.3f, %.3f) yaw=%.1f° lift=%dmm [%s] 视角=%s" % (
        s["x"], s["z"], s["yawDeg"], s["liftMm"], s["selName"], s["view"]), flush=True)

    t_all = time.time()
    records = []
    bad = 0
    for i, tok in enumerate(tokens, 1):
        if tok == "RIDE":
            # Closed-loop: in real time the robot can stop a few cm short of the
            # lift-car entry zone; nudge forward with short literal W steps until
            # the ride starts (or the robot is blocked).
            s = sim.state()
            for k in range(6):
                if s["level"] != "apt" or s["phase"] != "idle":
                    break
                if 3.16 < s["x"] < 3.84 and 4.92 < s["z"] < 5.42:
                    break
                z0 = s["z"]
                nline = shorthand("W", 200)
                nact, nrec, ndt, _ = run_action(sim, nline)
                s = sim.state()
                records.append({"kind": "nudge", "line": nline, "wall_s": ndt,
                                "latency_s": (nrec or {}).get("latency_s"), "sim": s,
                                "answer": str((nrec or {}).get("answer") or "")[:80]})
                print("   [补步 %d] %s -> (%.3f, %.3f) phase=%s 层=%s" % (
                    k + 1, nline, s["x"], s["z"], s["phase"], s["level"]), flush=True)
                if s["z"] <= z0 + 0.004:
                    break
            t_ride = time.time()
            while time.time() - t_ride < 18:
                s = sim.state()
                if s["level"] == "street" and s["phase"] == "idle":
                    break
                time.sleep(0.25)
            s = sim.state()
            if not (s["level"] == "street" and s["phase"] == "idle"):
                print("%2d/%-2d %-9s 失败: 电梯未到 1F（层=%s phase=%s 位置=(%.3f, %.3f)）—— 中止，不在 4F 盲跑后续路线" % (
                    i, len(tokens), "RIDE", s["level"], s["phase"], s["x"], s["z"]), flush=True)
                records.append({"tok": tok, "wall_s": round(time.time() - t_ride, 2), "sim": s,
                                "error": "ride failed"})
                bad += 1
                break
            print("%2d/%-2d %-9s 电梯到达 (%.3f, %.3f) 层=%s 视角=%s 手持=[%s]" % (
                i, len(tokens), "RIDE", s["x"], s["z"], s["level"], s["view"], s["held"]), flush=True)
            records.append({"tok": tok, "wall_s": round(time.time() - t_ride, 2), "sim": s})
            continue
        if tok.startswith("WAIT:"):
            time.sleep(float(tok.split(":")[1]))
            s = sim.state()
            print("%2d/%-2d %-9s 投递完成=%s 桶内=%s 手持=[%s] 提示=%s" % (
                i, len(tokens), tok, s["done"], s["item"]["binned"], s["held"], s["toast"][:46]), flush=True)
            records.append({"tok": tok, "sim": s})
            continue
        if i == 26 and tok.startswith("W:") and sim.state()["level"] == "apt":
            # The single blind 15.56 s straight through the 4F dining corridor is
            # too tight for real-time heading quantisation: drive it as three
            # short, re-aimed segments instead (see corridor_apt_straight).
            ok_corr, s_corr = corridor_apt_straight(sim, records)
            if not ok_corr:
                print("STOP after corridor split: 走廊分段失败 (%.3f, %.3f) yaw=%+.1f°" % (
                    s_corr["x"], s_corr["z"], s_corr["yawDeg"]), flush=True)
                bad += 1
                break
            continue
        if i == 30 and tok.startswith("W:") and sim.state()["level"] == "street":
            # The blind 13.34 s west hold on the 1F sidewalk drifts into the
            # bollard row (collider (2.06, 8.22, .1, .1), clearance 0.33 m);
            # drive it as short re-aimed segments along a safe lane instead.
            ok_west, s_west = street_west_run(sim, records)
            if not ok_west:
                print("STOP after street split: 街道西行失败 (%.3f, %.3f) yaw=%+.1f°" % (
                    s_west["x"], s_west["z"], s_west["yawDeg"]), flush=True)
                bad += 1
                break
            continue
        if tok.startswith("W:") and i in REF_YAW:
            ref = REF_YAW[i]
            ok_aim, s_aim = aim_yaw(sim, records, ref, ref - 1.8, ref + 1.8, "校正", attempts=3, kind="correction")
            if not ok_aim and abs(wrap_deg(s_aim["yawDeg"] - ref)) > 2.6:
                print("   [校正] 动作不符，继续按路线执行 (yaw=%+.1f°)" % s_aim["yawDeg"], flush=True)
        if tok.startswith("Digit"):
            line = "key " + tok[5:]
        else:
            # Literal shorthand action: W:2160 -> W30 (base36 of 2160/20);
            # 3-4 output tokens instead of 7-8 for "hold W 2160".
            line = shorthand(tok.split(":")[0], tok.split(":")[1])
        act, rec, dt, st = run_action(sim, line)
        if act is None:
            print("STOP after '%s': no action executed" % line, flush=True)
            bad += 1
            break
        ok = True
        if line.startswith("key "):
            _, k = line.split()
            ok = (act.get("action") == "key"
                  and str(act.get("key")).upper().replace("DIGIT", "") == k.upper().replace("DIGIT", ""))
        else:
            tok_key, tok_ms = tok.split(":")
            want_ms = int(round(int(tok_ms) / 20.0)) * 20
            ok = (act.get("action") == "hold" and str(act.get("key")).upper() == tok_key.upper()
                  and int(act.get("ms") or 0) == want_ms)
        ex = rec.get("exec") or {}
        s = sim.state()
        lat = rec.get("latency_s")
        records.append({"line": line, "tok": tok, "ok": ok, "action": act, "wall_s": dt,
                        "latency_s": lat, "exec": ex, "sim": s,
                        "answer": str(rec.get("answer") or "")[:80]})
        print("%2d/%-2d %-15s %s 步=%.2fs 模型=%s 执行=%sms -> (%.3f, %.3f) yaw=%.1f° 关节=%s 持=[%s]%s" % (
            i, len(tokens), line, "OK" if ok else "MISMATCH(%s)" % json.dumps(act, ensure_ascii=False)[:48],
            dt, ("%.2f" % lat) if isinstance(lat, (int, float)) else "?",
            ex.get("held_ms", ex.get("exec_ms", "")), s["x"], s["z"], s["yawDeg"],
            s["selName"], s["held"], (" 垃圾=%s" % s["trash"])), flush=True)
        if not ok:
            print("STOP: 模型输出与预期不符。", flush=True)
            bad += 1
            break

    st = session_state()
    s = sim.state()
    elapsed = round(time.time() - t_all, 1)
    lats = [r["latency_s"] for r in records if isinstance(r.get("latency_s"), (int, float))]
    lats_route = [r["latency_s"] for r in records if "tok" in r and isinstance(r.get("latency_s"), (int, float))]
    n_corr = sum(1 for r in records if r.get("kind") in ("correction", "corridor_aim"))
    n_seg = sum(1 for r in records if r.get("kind") == "segment")
    n_nudge = sum(1 for r in records if r.get("kind") == "nudge")
    print("-" * 78, flush=True)
    print("结果: 用时 %.1fs · 成功=%s · 目标=%s · done=%s · binned=%s · 手持=[%s] · 层=%s" % (
        elapsed, bad == 0, s["toast"][:50], s["done"], s["item"]["binned"], s["held"], s["level"]), flush=True)
    if lats:
        print("模型单步延迟: 共 %d 步 · 最小 %.2fs · 平均 %.2fs · 最大 %.2fs" % (
            len(lats), min(lats), sum(lats) / len(lats), max(lats)), flush=True)
    if lats_route:
        print("  其中路线动作 %d 步 · 最小 %.2fs · 平均 %.2fs · 最大 %.2fs · 闭环校正 %d 步 · 走廊分段 %d 步 · 进梯补步 %d 步" % (
            len(lats_route), min(lats_route), sum(lats_route) / len(lats_route), max(lats_route),
            n_corr, n_seg, n_nudge), flush=True)
    print("统计: actions_executed=%s prompt_calls=%s stale_drops=%s plan_skipped=%s" % (
        (st["stats"] or {}).get("actions_executed"), (st["stats"] or {}).get("prompt_calls"),
        (st["stats"] or {}).get("stale_drops"), (st["stats"] or {}).get("plan_skipped")), flush=True)

    # evidence
    if not out_path:
        EVID.mkdir(parents=True, exist_ok=True)
        out_path = EVID / ("evidence_v5_task02_%s.json" % ("headless" if headless else "demo"))
    out_path.write_text(json.dumps({
        "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "mode": "headless" if headless else "visible-window",
        "pipeline": "7501 (omni Go client) -> 9022 engine -> isolated Chrome CDP:9333 -> gpu8 sidecar:9012 -> vLLM:9010 (Qwen3.8-27B-FP8, MTP spec=2 + CUDA graphs)",
        "action_language": "<KEY><base36(ms/20)> shorthand (e.g. WLM = hold W 15560 ms); key N for joints",
        "session_id": get("/api/omni/session/state").get("session_id"),
        "elapsed_s": elapsed, "bad": bad,
        "loop_closed": {"corrections": n_corr, "corridor_segments": n_seg, "lift_nudges": n_nudge},
        "latency": {"n": len(lats), "min": min(lats) if lats else None,
                    "avg": round(sum(lats) / len(lats), 3) if lats else None,
                    "max": max(lats) if lats else None},
        "final": {"done": s["done"], "binned": s["item"]["binned"], "held": s["held"],
                  "level": s["level"], "x": s["x"], "z": s["z"], "toast": s["toast"]},
        "stats": st.get("stats"), "records": records,
    }, ensure_ascii=False, indent=1), encoding="utf-8")
    print("证据:", out_path, flush=True)
    try:
        with urllib.request.urlopen(BASE + "/api/omni/session/frame", timeout=15) as r:
            jpg = r.read()
        shot = out_path.with_suffix(".jpg")
        shot.write_bytes(jpg)
        print("截图:", shot, flush=True)
    except Exception as e:
        print("截图失败:", repr(e), flush=True)
    if headless:
        sim.close()
    else:
        sim.disconnect()
        print("[保留] 可见窗口留在最终画面（左：仿真 8787 · 右：7501 Omni 会话页）—— 看完直接关闭窗口即可。", flush=True)
    return 0 if (bad == 0 and s["done"]) else 1


if __name__ == "__main__":
    sys.exit(main())
