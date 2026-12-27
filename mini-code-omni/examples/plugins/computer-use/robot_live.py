#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Robot camera/action stream for the computer-use engine (real-robot target).

Drop-in alternative to `BrowserStream` / `SessionStream` when the Omni session
targets a real robot instead of a browser window.  It talks to a small robot
bridge (see `docs/deploy/robot_bridge.py`) over HTTP:

  GET  {url}/frame.jpg   -> JPEG frame from the robot's FPV camera
  POST {url}/action      -> execute one action JSON:
                            {"action":"hold","key":"W","ms":1200}
                            {"action":"key","key":"6"}
                            {"action":"note","text":"厨房"}
                            {"action":"wait"}
                            {"action":"done","summary":"..."}
  GET  {url}/telemetry   -> robot state (used by the supervisor, not here)

The action language is the same hardware-agnostic language the sidecar emits
for the sim; the bridge maps keys to base velocity / arm joints / gripper /
lift / gimbal on the real robot.
"""
from __future__ import annotations

import json
import threading
import time
import urllib.request
from collections import deque
from typing import Any, Callable


def _http_json(url: str, body: dict[str, Any] | None = None, timeout: float = 5.0) -> dict[str, Any]:
    data = None
    headers = {}
    if body is not None:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers,
                                 method="POST" if body is not None else "GET")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = r.read().decode("utf-8", "replace")
    return json.loads(raw) if raw.strip() else {}


class RobotStream:
    """Capture the robot camera at ~fps and dispatch actions to the bridge."""

    virtual_input = True
    input_mode = "robot"

    def __init__(self, url: str = "", *, fps: float = 8.0, max_side: int = 896,
                 jpeg_quality: int = 62, grid: bool = False,
                 on_frame: Callable[[float, int, bytes], None] | None = None,
                 on_fatal: Callable[[str], None] | None = None,
                 timeout: float = 5.0) -> None:
        self.url = str(url or "").rstrip("/")
        self.fps = max(1.0, min(20.0, float(fps or 8.0)))
        self.max_side = int(max_side or 896)
        self.jpeg_quality = int(jpeg_quality or 62)
        self.grid = bool(grid)
        self.on_frame = on_frame
        self.on_fatal = on_fatal
        self.timeout = float(timeout)
        self._stop = threading.Event()
        self._lock = threading.RLock()
        self._thread: threading.Thread | None = None
        self._jpeg: bytes | None = None
        self._ts = 0.0
        self._seq = 0
        self.metas: deque[dict[str, Any]] = deque(maxlen=2000)
        self.win: dict[str, Any] = {
            "hwnd": 0, "title": "机器人第一视角相机", "proc": "robot",
            "class": "RobotCamera", "rect": [0, 0, 640, 480], "w": 640, "h": 480,
        }
        self.frame_size: list[int] | None = None
        self.captured = 0
        self.pushed = 0
        self.cap_ms_ema = 0.0
        self.push_ms_ema = 0.0
        self.fps_ema = 0.0
        self.ready = False
        self.error = ""
        self.push_error = ""
        self.started_at = 0.0
        self.capture_backend = "robot-http"
        self.commands = 0
        self.last_action_ms = 0.0
        self._action_overlay: dict[str, Any] | None = None
        self.telemetry: dict[str, Any] = {}

    # -- lifecycle ----------------------------------------------------------
    def start(self) -> None:
        if not self.url:
            raise RuntimeError("RobotStream 需要 robot_url")
        jpg = self._fetch_frame()
        if not jpg:
            raise RuntimeError("机器人相机无画面: %s/frame.jpg" % self.url)
        self._ingest(jpg)
        self.started_at = time.time()
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, daemon=True,
                                        name="omni-robot-capture")
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        t = self._thread
        if t is not None and t.is_alive() and t is not threading.current_thread():
            t.join(timeout=1.0)

    # -- capture ------------------------------------------------------------
    def _fetch_frame(self) -> bytes:
        with urllib.request.urlopen(self.url + "/frame.jpg", timeout=self.timeout) as r:
            return r.read()

    def _ingest(self, jpg: bytes) -> None:
        w, h = 640, 480
        try:
            from PIL import Image
            import io
            im = Image.open(io.BytesIO(jpg))
            w, h = im.size
        except Exception:
            pass
        ts = time.time()
        with self._lock:
            self._seq += 1
            self._jpeg = jpg
            self._ts = ts
            self.frame_size = [int(w), int(h)]
            self.win["w"], self.win["h"] = int(w), int(h)
            self.win["rect"] = [0, 0, int(w), int(h)]
            self.metas.append({"ts": ts, "seq": self._seq, "frame": [int(w), int(h)],
                               "rect": [0, 0, int(w), int(h)], "hwnd": 0,
                               "screen": False, "backend": "robot"})
            self.ready = True
            self.error = ""
            self.captured += 1

    def _loop(self) -> None:
        while not self._stop.is_set():
            t0 = time.time()
            try:
                jpg = self._fetch_frame()
                if jpg:
                    self._ingest(jpg)
                    cb = self.on_frame
                    if cb is not None:
                        ts, seq = self._ts, self._seq
                        cb(ts, seq, jpg)
                        with self._lock:
                            self.pushed += 1
                else:
                    with self._lock:
                        self.error = "机器人相机返回空帧"
            except Exception as e:
                with self._lock:
                    self.error = "%s: %s" % (type(e).__name__, e)
            dt = time.time() - t0
            self.cap_ms_ema = (dt * 1000.0 if self.cap_ms_ema == 0
                               else 0.9 * self.cap_ms_ema + 0.1 * dt * 1000.0)
            self.fps_ema = 0.9 * self.fps_ema + 0.1 * self.fps if self.fps_ema else self.fps
            self._stop.wait(max(0.01, 1.0 / self.fps - dt))

    # -- actions ------------------------------------------------------------
    def execute_action(self, action: dict[str, Any], meta: dict[str, Any],
                       timeout: float = 30.0) -> dict[str, Any]:
        t0 = time.time()
        body = dict(action or {})
        try:
            res = _http_json(self.url + "/action", body, timeout=max(self.timeout, timeout))
        except Exception as e:
            res = {"executed": False, "action": str(body.get("action") or ""),
                   "error": "%s: %s" % (type(e).__name__, e)}
        if "executed" not in res:
            res["executed"] = bool(res.get("ok", False))
        elapsed = int(round((time.time() - t0) * 1000))
        res.setdefault("exec_ms", elapsed)
        with self._lock:
            self.commands += 1
            self.last_action_ms = float(elapsed)
        return res

    # -- observation --------------------------------------------------------
    def lookup_meta(self, ts: float) -> dict[str, Any] | None:
        with self._lock:
            for m in reversed(self.metas):
                if abs(float(m["ts"]) - float(ts)) < 0.0005:
                    return dict(m)
        return None

    def latest_meta(self) -> dict[str, Any] | None:
        with self._lock:
            return dict(self.metas[-1]) if self.metas else None

    def current_window(self):
        with self._lock:
            return dict(self.win)

    def current_jpeg(self) -> bytes | None:
        with self._lock:
            return self._jpeg

    def set_action_overlay(self, action: dict[str, Any], executed: bool = True) -> None:
        with self._lock:
            self._action_overlay = {"action": dict(action or {}),
                                    "executed": bool(executed), "at": time.time()}

    def frame_with_meta(self):
        with self._lock:
            return self._jpeg, self._ts, self._seq

    def state(self) -> dict[str, Any]:
        with self._lock:
            ts = self._ts
            return {
                "ready": bool(self.ready),
                "screen": False,
                "window": dict(self.win),
                "frame": self.frame_size,
                "snapshot_ts": ts,
                "snapshot_seq": self._seq,
                "fps": round(min(self.fps_ema, self.fps), 2) if self.fps_ema else 0.0,
                "captured": self.captured,
                "pushed": self.pushed,
                "cap_ms": round(self.cap_ms_ema, 1),
                "push_ms": round(self.push_ms_ema, 1),
                "frame_age_s": round(time.time() - ts, 3) if ts else None,
                "grid": self.grid,
                "action_overlay": dict(self._action_overlay) if self._action_overlay else None,
                "capture_backend": self.capture_backend,
                "input_mode": self.input_mode,
                "allow_system_input": False,
                "wgc": {"available": False, "error": "", "size": None, "frame_age_s": None},
                "window_gone": False,
                "error": self.error,
                "push_error": self.push_error,
                "meta_frames": len(self.metas),
                "kind": "robot",
                "target_kind": "robot",
                "virtual_input": True,
                "host_input": False,
                "robot": {"url": self.url, "commands": self.commands,
                          "last_action_ms": self.last_action_ms,
                          "telemetry": dict(self.telemetry)},
            }
