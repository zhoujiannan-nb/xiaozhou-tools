# -*- coding: utf-8 -*-
"""R11: phone / tablet remote control for the robot-home-sim (and real robots).

The same action language as the autonomous stack is used on the wire:

    {"action": "hold", "key": "W", "ms": 250}     base / gimbal / lift / arm
    {"action": "key",  "key": "6"}                select joint / gripper
    {"action": "wait"}
    {"action": "done", "summary": "..."}

Two control sources share one environment (H2):
  * mode=auto   – the model autonomy owns the robot; remote actions are
                  rejected with 409 (the page disables the controls).
  * mode=manual – the human owns the robot; the bridge first aborts the
                  running autonomy task (engine /live/session/abort) so the
                  model does not fight the joystick, then executes actions.

Drivers:
  --driver sim    robot-home-sim page over CDP (9333); opens an FPV page if
                  none is open.  Telemetry comes from `window.__SIM__.state()`,
                  the camera frame from the engine's session frame (or a CDP
                  screenshot fallback).
  --driver mock   the 2D mock robot from robot_bridge.py (no sim needed).

Run:
  python -X utf8 remote_control.py --driver sim --host 0.0.0.0 --port 8791
  # phone on the same Wi-Fi: http://<pc-ip>:8791/
"""
from __future__ import annotations

import argparse
import io
import json
import math
import queue
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

SIM_URL = "http://127.0.0.1:8787/?view=fpv"
ENGINE = "http://127.0.0.1:9022"
BASE7501 = "http://127.0.0.1:7501"
CDP_URL = "http://127.0.0.1:9333"

# key → (label, group) used by the page and by the sim driver
HOLD_KEYS = {
    "W": "base", "S": "base", "A": "base", "D": "base",
    "T": "gimbal", "G": "gimbal", "Z": "gimbal", "X": "gimbal",
    "Q": "lift", "E": "lift",
    "J": "arm", "K": "arm",
}
KEY_CODES = {
    "W": "KeyW", "S": "KeyS", "A": "KeyA", "D": "KeyD",
    "T": "KeyT", "G": "KeyG", "Z": "KeyZ", "X": "KeyX",
    "Q": "KeyQ", "E": "KeyE", "J": "KeyJ", "K": "KeyK",
    "1": "Digit1", "2": "Digit2", "3": "Digit3",
    "4": "Digit4", "5": "Digit5", "6": "Digit6",
}


def _http_json(url: str, body: dict[str, Any] | None = None, timeout: float = 4.0) -> dict[str, Any]:
    data = None if body is None else json.dumps(body).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8", "replace") or "{}")
    except Exception as e:
        return {"err": repr(e)}


# ---------------------------------------------------------------------------
# sim driver (CDP + window.__SIM__)
# ---------------------------------------------------------------------------
class _PwWorker:
    """Owns the Playwright sync objects on ONE dedicated thread.

    Playwright's sync API is bound to the thread that created it; the HTTP
    server dispatches requests on worker threads, so every Playwright call
    must be marshalled back to this thread (otherwise: "Cannot switch to a
    different thread").
    """

    def __init__(self, cdp_url: str, sim_url: str):
        self.sim_url = sim_url
        self._q: "queue.Queue" = queue.Queue()
        self._t = threading.Thread(target=self._run, args=(cdp_url, sim_url), daemon=True)
        self._t.start()

    def _run(self, cdp_url: str, sim_url: str) -> None:
        self.pw = None
        self.b = None
        self.pg = None
        try:
            from playwright.sync_api import sync_playwright
            self.pw = sync_playwright().start()
            self.b = self.pw.chromium.connect_over_cdp(cdp_url, timeout=15000)
            self._find_page(sim_url)
        except Exception as e:
            self.err = repr(e)
        while True:
            fn, args, box = self._q.get()
            try:
                box["res"] = fn(self, *args)
            except Exception as e:
                box["err"] = repr(e)
            box["ev"].set()

    def _find_page(self, sim_url: str) -> None:
        for ctx in self.b.contexts:
            for page in ctx.pages:
                if "8787" in page.url:
                    self.pg = page
                    return
        try:
            ctx = self.b.contexts[0] if self.b.contexts else self.b.new_context()
            self.pg = ctx.new_page()
            self.pg.goto(sim_url, wait_until="domcontentloaded", timeout=30000)
        except Exception:
            self.pg = None

    def call(self, fn, *args, timeout: float = 25.0):
        box: dict[str, Any] = {"ev": threading.Event()}
        self._q.put((fn, args, box))
        if not box["ev"].wait(timeout):
            return {"err": "playwright worker timeout"}
        if "err" in box:
            return {"err": box["err"]}
        return box["res"]


class SimRobot:
    """Remote-control driver for the three.js robot-home-sim page."""

    def __init__(self, cdp_url: str = CDP_URL, sim_url: str = SIM_URL):
        self.cdp_url = cdp_url
        self.sim_url = sim_url
        self._w = _PwWorker(cdp_url, sim_url)
        self._lock = threading.RLock()

    def _eval(self, js: str, arg: Any = None):
        def _do(w, js, arg):
            if w.pg is None:
                w._find_page(w.sim_url)
            if w.pg is None:
                return {"err": "no sim page"}
            return w.pg.evaluate(js, arg) if arg is not None else w.pg.evaluate(js)
        return self._w.call(_do, js, arg)

    def ready(self) -> bool:
        r = self._eval("() => !!(window.__SIM__ && window.__SIM__.state)")
        return bool(r) and not (isinstance(r, dict) and r.get("err"))

    def telemetry(self) -> dict[str, Any]:
        raw = self._eval("""() => {
            const S = window.__SIM__; if (!S) return null;
            const st = S.state(); const r = st.robot || {};
            const rig = S.fpvRig ? S.fpvRig() : {};
            return {x: r.x, z: r.z, yaw: r.yaw, yawDeg: (r.yaw||0)*180/Math.PI,
                    lift: r.lift, speed: r.speed, odometer: r.odometer,
                    level: st.level || r.level || '',
                    tilt: rig.worldPitchDeg, pan: rig.panDeg,
                    grip: st.gripper, held: st.holding || [], sel: st.selectedJointName,
                    joints: st.jointsDeg, trash: st.trash, done: st.trashDone,
                    toast: st.toast || '', view: st.view || ''};
        }""")
        if not isinstance(raw, dict) or raw.get("err"):
            return {"ok": False, "err": (raw or {}).get("err") if isinstance(raw, dict) else "no sim page"}
        raw["ok"] = True
        return raw

    def frame_jpeg(self) -> bytes:
        # 1) the engine's live FPV frame (same camera the model sees)
        try:
            with urllib.request.urlopen(BASE7501 + "/api/omni/session/frame", timeout=2.5) as r:
                jpg = r.read()
            if jpg[:2] == b"\xff\xd8":
                return jpg
        except Exception:
            pass
        # 2) fallback: CDP screenshot of the sim page (PNG → JPEG)
        def _shot(w):
            if w.pg is None:
                return b""
            png = w.pg.screenshot(type="png")
            from PIL import Image
            im = Image.open(io.BytesIO(png)).convert("RGB")
            im.thumbnail((960, 720))
            buf = io.BytesIO()
            im.save(buf, format="JPEG", quality=70)
            return buf.getvalue()
        r = self._w.call(_shot, timeout=15.0)
        return r if isinstance(r, (bytes, bytearray)) else b""

    def act(self, action: dict[str, Any]) -> dict[str, Any]:
        kind = str(action.get("action") or "").lower()
        if kind == "hold":
            key = str(action.get("key") or "").upper()
            ms = int(action.get("ms") or 250)
            ms = max(20, min(ms, 8000))
            codes = [KEY_CODES.get(k.strip(), k.strip()) for k in key.replace("+", " ").split() if k.strip()]
            if not codes:
                return {"executed": False, "error": "empty key"}
            with self._lock:
                for c in codes:
                    self._eval("(c) => window.__SIM__.pressKey(c)", c)
                time.sleep(ms / 1000.0)
                for c in codes:
                    self._eval("(c) => window.__SIM__.releaseKey(c)", c)
            return {"executed": True, "action": "hold", "key": key, "ms": ms}
        if kind == "key":
            key = str(action.get("key") or "").upper().replace("DIGIT", "")
            code = KEY_CODES.get(key, key)
            with self._lock:
                self._eval("(c) => window.__SIM__.pressKey(c)", code)
                time.sleep(0.06)
                self._eval("(c) => window.__SIM__.releaseKey(c)", code)
            return {"executed": True, "action": "key", "key": key}
        if kind == "wait":
            time.sleep(float(action.get("ms") or 500) / 1000.0)
            return {"executed": True, "action": "wait"}
        if kind == "reset":
            self._eval("() => window.__SIM__.resetWorld && window.__SIM__.resetWorld()")
            return {"executed": True, "action": "reset"}
        return {"executed": False, "error": "unsupported action: %s" % kind}

    def reset(self) -> None:
        self.act({"action": "reset"})

    def objects(self) -> dict[str, Any]:
        return {"objects": []}


# ---------------------------------------------------------------------------
# mode / takeover state
# ---------------------------------------------------------------------------
class ControlState:
    def __init__(self, robot: Any, driver: str):
        self.robot = robot
        self.driver = driver
        self.mode = "manual"          # manual | auto
        self.lock = threading.RLock()
        self.last_action = None
        self.last_action_t = 0.0
        self.events: list[dict[str, Any]] = []

    def set_mode(self, mode: str) -> dict[str, Any]:
        mode = "auto" if str(mode).lower().startswith("auto") else "manual"
        with self.lock:
            old = self.mode
            self.mode = mode
            if mode == "manual" and old != "manual":
                # takeover: stop the model's running task so it does not fight
                # the human joystick (same action language, one owner at a time)
                try:
                    _http_json(ENGINE + "/live/session/abort", {}, timeout=3.0)
                except Exception:
                    pass
                self.events.append({"t": time.time(), "event": "takeover"})
            elif mode == "auto" and old != "auto":
                self.events.append({"t": time.time(), "event": "release"})
        return {"ok": True, "mode": self.mode}

    def act(self, body: dict[str, Any]) -> dict[str, Any]:
        src = str(body.get("source") or "remote").lower()
        with self.lock:
            if self.mode == "auto" and src == "remote":
                return {"executed": False, "error": "auto mode: remote control disabled (take over first)",
                        "mode": self.mode}
            if self.mode == "manual" and src == "auto":
                return {"executed": False, "error": "manual mode: autonomy paused", "mode": self.mode}
        res = self.robot.act(body)
        with self.lock:
            self.last_action = body
            self.last_action_t = time.time()
            if len(self.events) < 200:
                self.events.append({"t": round(time.time(), 2), "src": src, "action": body,
                                    "executed": bool(res.get("executed"))})
        return res


# ---------------------------------------------------------------------------
# mobile web page
# ---------------------------------------------------------------------------
PAGE_HTML = r"""<!doctype html>
<html lang="zh-CN"><head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, maximum-scale=1, user-scalable=no">
<title>LENEO L-01 遥控</title>
<style>
:root { --bg:#0f172a; --panel:#1e293b; --btn:#334155; --btn2:#475569; --ok:#22c55e; --warn:#f59e0b; --bad:#ef4444; --txt:#e2e8f0; }
* { box-sizing:border-box; -webkit-tap-highlight-color:transparent; user-select:none; }
body { margin:0; background:var(--bg); color:var(--txt); font-family:system-ui,-apple-system,"Microsoft YaHei",sans-serif; }
#cam { position:relative; width:100%; background:#000; }
#cam img { display:block; width:100%; aspect-ratio:4/3; object-fit:contain; background:#000; }
#hud { position:absolute; left:8px; top:8px; right:8px; display:flex; justify-content:space-between; font-size:12px; text-shadow:0 1px 2px #000; pointer-events:none; }
#hud .pill { background:rgba(15,23,42,.72); padding:3px 8px; border-radius:999px; }
#bar { display:flex; align-items:center; gap:8px; padding:8px 10px; background:var(--panel); }
#bar .mode { flex:1; font-size:13px; }
#bar button { border:0; border-radius:10px; padding:10px 14px; font-size:14px; font-weight:600; color:#fff; background:var(--btn2); }
#bar button.on { background:var(--ok); }
#bar button.auto { background:var(--warn); }
#pad { display:grid; grid-template-columns:1fr 1fr; gap:10px; padding:10px; }
.card { background:var(--panel); border-radius:14px; padding:10px; }
.card h3 { margin:0 0 8px; font-size:12px; font-weight:600; color:#94a3b8; letter-spacing:.05em; }
.dpad { display:grid; grid-template-columns:repeat(3,1fr); gap:8px; }
.dpad .sp { visibility:hidden; }
button.k { border:0; border-radius:12px; background:var(--btn); color:#fff; font-size:18px; font-weight:700; min-height:58px; touch-action:none; }
button.k:active, button.k.down { background:#0ea5e9; transform:scale(.97); }
button.k small { display:block; font-size:10px; font-weight:400; color:#cbd5e1; }
.row { display:grid; grid-template-columns:repeat(4,1fr); gap:8px; margin-top:8px; }
.row.two { grid-template-columns:repeat(2,1fr); }
.row.six { grid-template-columns:repeat(6,1fr); }
.row.six button.k { min-height:44px; font-size:14px; }
button.k.sel { background:#0ea5e9; }
#log { padding:0 10px 16px; font-size:11px; color:#94a3b8; white-space:pre-wrap; }
@media (min-width:760px) { #pad { grid-template-columns:1fr 1fr 1fr; } #cam { max-width:760px; margin:0 auto; } }
</style></head><body>
<div id="cam">
  <img id="frame" alt="camera">
  <div id="hud"><span class="pill" id="hudL">连接中…</span><span class="pill" id="hudR"></span></div>
</div>
<div id="bar">
  <span class="mode" id="modeTxt">模式：遥控（人工）</span>
  <button id="btnManual" class="on">遥控</button>
  <button id="btnAuto">自主</button>
</div>
<div id="pad">
  <div class="card"><h3>底盘（前进/后退/转向）</h3>
    <div class="dpad">
      <span class="sp"></span><button class="k" data-hold="W">▲<small>前进</small></button><span class="sp"></span>
      <button class="k" data-hold="A">◀<small>左转</small></button>
      <button class="k" data-hold="S">▼<small>后退</small></button>
      <button class="k" data-hold="D">▶<small>右转</small></button>
    </div>
  </div>
  <div class="card"><h3>云台（俯仰/左右）</h3>
    <div class="dpad">
      <span class="sp"></span><button class="k" data-hold="T">▲<small>抬头</small></button><span class="sp"></span>
      <button class="k" data-hold="Z">◀<small>左看</small></button>
      <button class="k" data-hold="G">▼<small>低头</small></button>
      <button class="k" data-hold="X">▶<small>右看</small></button>
    </div>
  </div>
  <div class="card"><h3>升降 / 机械臂 / 夹爪</h3>
    <div class="row two">
      <button class="k" data-hold="Q">升<small>Q</small></button>
      <button class="k" data-hold="E">降<small>E</small></button>
    </div>
    <div class="row six" id="joints">
      <button class="k" data-key="1">1</button><button class="k" data-key="2">2</button>
      <button class="k" data-key="3">3</button><button class="k" data-key="4">4</button>
      <button class="k" data-key="5">5</button><button class="k" data-key="6">6</button>
    </div>
    <div class="row two">
      <button class="k" data-hold="J">关节−<small>J</small></button>
      <button class="k" data-hold="K">关节+<small>K</small></button>
    </div>
    <div class="row two">
      <button class="k" data-hold="J" data-grip="close">夹爪合<small>6+J</small></button>
      <button class="k" data-hold="K" data-grip="open">夹爪开<small>6+K</small></button>
    </div>
  </div>
</div>
<div id="log"></div>
<script>
const $ = s => document.querySelector(s);
let mode = 'manual';
let busy = false;
async function post(path, body) {
  try {
    const r = await fetch(path, {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(body||{})});
    return await r.json();
  } catch(e) { return {err:String(e)}; }
}
async function act(a) {
  const r = await post('/action', Object.assign({source:'remote'}, a));
  if (r && r.executed === false) log('拒绝: ' + (r.error||''));
  return r;
}
function log(s) { const el=$('#log'); el.textContent = (new Date().toLocaleTimeString()+' '+s+'\n'+el.textContent).slice(0,1200); }

// press-and-hold → repeated short `hold` actions (same action language as the model)
function bindHold(btn) {
  let timer = null, active = false;
  const key = btn.dataset.hold;
  const grip = btn.dataset.grip;
  const ms = 260;
  async function tick() {
    if (!active) return;
    if (mode !== 'manual') { stop(); return; }
    if (grip) {
      await act({action:'key', key:'6'});
      await act({action:'hold', key:key, ms:ms});
    } else {
      await act({action:'hold', key:key, ms:ms});
    }
  }
  function start(ev) {
    ev.preventDefault();
    if (mode !== 'manual') { log('自主模式中：先点「遥控」接管'); return; }
    active = true; btn.classList.add('down');
    tick();
    timer = setInterval(tick, ms);
  }
  function stop() {
    active = false; btn.classList.remove('down');
    if (timer) { clearInterval(timer); timer = null; }
  }
  btn.addEventListener('pointerdown', start);
  btn.addEventListener('pointerup', stop);
  btn.addEventListener('pointercancel', stop);
  btn.addEventListener('pointerleave', stop);
  btn.addEventListener('contextmenu', e => e.preventDefault());
}
document.querySelectorAll('[data-hold]').forEach(bindHold);
document.querySelectorAll('[data-key]').forEach(btn => {
  btn.addEventListener('click', async () => {
    if (mode !== 'manual') { log('自主模式中：先点「遥控」接管'); return; }
    document.querySelectorAll('#joints button').forEach(b => b.classList.remove('sel'));
    btn.classList.add('sel');
    await act({action:'key', key:btn.dataset.key});
  });
});
async function setMode(m) {
  const r = await post('/mode', {mode:m});
  if (r && r.ok) { mode = r.mode; paintMode(); log('模式 → ' + (mode==='manual'?'遥控（人工）':'自主（模型）')); }
}
function paintMode() {
  $('#btnManual').classList.toggle('on', mode==='manual');
  $('#btnAuto').classList.toggle('auto', mode==='auto');
  $('#modeTxt').textContent = '模式：' + (mode==='manual' ? '遥控（人工）' : '自主（模型）');
}
$('#btnManual').onclick = () => setMode('manual');
$('#btnAuto').onclick = () => setMode('auto');

// camera + telemetry polling
let lastFrame = 0;
function refreshFrame() {
  const img = $('#frame');
  const t = Date.now();
  img.src = '/frame.jpg?t=' + t;
}
setInterval(refreshFrame, 220);
async function poll() {
  try {
    const r = await fetch('/telemetry');
    const t = await r.json();
    if (t && t.ok) {
      $('#hudL').textContent = `(${t.x.toFixed(2)}, ${t.z.toFixed(2)}) 朝向 ${Math.round(t.yawDeg)}° · ${t.level||''}`;
      $('#hudR').textContent = `升降 ${Number(t.lift||0).toFixed(2)} · 夹爪 ${t.grip==null?'-':Number(t.grip).toFixed(2)} · 持 ${(t.held||[]).join(',')||'无'}`;
    } else {
      $('#hudL').textContent = '未连接仿真';
    }
  } catch(e) { $('#hudL').textContent = '离线'; }
  setTimeout(poll, 350);
}
fetch('/mode').then(r=>r.json()).then(r=>{ if(r && r.mode){ mode=r.mode; paintMode(); } }).catch(()=>{});
refreshFrame(); poll();
</script></body></html>
"""


def make_handler(state: ControlState):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt, *args):
            pass

        def _send(self, code: int, body: bytes, ctype: str) -> None:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, code: int, obj: Any) -> None:
            self._send(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"),
                       "application/json; charset=utf-8")

        def do_GET(self):
            path = self.path.split("?")[0]
            if path in ("/", "/remote", "/index.html"):
                self._send(200, PAGE_HTML.encode("utf-8"), "text/html; charset=utf-8")
            elif path == "/telemetry":
                try:
                    t = state.robot.telemetry()
                    t["mode"] = state.mode
                    self._json(200, t)
                except Exception as e:
                    self._json(500, {"ok": False, "error": repr(e)})
            elif path in ("/frame.jpg", "/frame"):
                try:
                    self._send(200, state.robot.frame_jpeg(), "image/jpeg")
                except Exception as e:
                    self._json(500, {"error": repr(e)})
            elif path == "/mode":
                self._json(200, {"ok": True, "mode": state.mode})
            elif path == "/health":
                self._json(200, {"ok": True, "driver": state.driver, "mode": state.mode})
            elif path == "/events":
                self._json(200, {"events": state.events[-50:], "mode": state.mode})
            else:
                self._json(404, {"error": "not found"})

        def do_POST(self):
            path = self.path.split("?")[0]
            n = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(n) if n else b"{}"
            try:
                body = json.loads(raw.decode("utf-8", "replace") or "{}")
            except Exception:
                body = {}
            if path == "/action":
                self._json(200, state.act(body if isinstance(body, dict) else {}))
            elif path == "/mode":
                self._json(200, state.set_mode((body or {}).get("mode") or "manual"))
            elif path == "/reset":
                try:
                    state.robot.reset()
                    self._json(200, {"ok": True})
                except Exception as e:
                    self._json(500, {"ok": False, "error": repr(e)})
            else:
                self._json(404, {"error": "not found"})

    return Handler


def main() -> int:
    ap = argparse.ArgumentParser(description="R11 phone remote control (sim / mock)")
    ap.add_argument("--driver", choices=["sim", "mock"], default="sim")
    ap.add_argument("--host", default="0.0.0.0")
    ap.add_argument("--port", type=int, default=8791)
    ap.add_argument("--cdp", default=CDP_URL)
    args = ap.parse_args()
    if args.driver == "sim":
        robot: Any = SimRobot(cdp_url=args.cdp)
        if not robot.ready():
            print("[remote] 警告：没找到 8787 仿真页（CDP %s）；请先启动仿真页/omni 会话" % args.cdp, flush=True)
    else:
        from robot_bridge import MockRobot
        robot = MockRobot()
    state = ControlState(robot, args.driver)
    srv = ThreadingHTTPServer((args.host, args.port), make_handler(state))
    print("[remote] %s driver on http://%s:%d/  (phone: http://<pc-ip>:%d/)" % (
        args.driver, args.host, args.port, args.port), flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
