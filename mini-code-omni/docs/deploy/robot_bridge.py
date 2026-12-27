# -*- coding: utf-8 -*-
"""Reference robot bridge for the v6 robot stack (real-robot migration).

The supervisor (`omni_robot_7501.py --backend http --robot-url ...`) and the
engine's `RobotStream` only need a tiny HTTP contract:

  GET  /telemetry   -> robot state JSON (canonical or ROS-like; normalized by
                       `robot_backend.normalize_telemetry`)
  GET  /frame.jpg   -> JPEG frame from the robot's FPV camera
  GET  /objects     -> optional object perception for manipulation skills:
                       {"objects":[{"name":"Food waste bag / 06","x":5.05,
                       "z":-1.62,"floor":"apt"}, ...]}  (camera detector + depth
                       or a known map on a real robot; the supervisor only uses
                       it to compute the calibrated pick/drop pose)
  POST /action      -> execute one hardware-agnostic action:
                       {"action":"hold","key":"W","ms":1200}
                       {"action":"key","key":"6"}
                       {"action":"note","text":"厨房"}
                       {"action":"wait"}
                       {"action":"done","summary":"..."}
  POST /reset       -> optional (sim/mock only; a real robot ignores it)

Two drivers are provided:

  --driver mock   A small 2D kinematic mock robot (differential drive, 360 deg
                  lidar, lift/gripper/arm state, synthetic camera frame).  It
                  lets the whole stack run without the three.js sim or real
                  hardware, proving the supervisor/engine path does not depend
                  on `window.__SIM__`.
  --driver ros2   Skeleton for a real ROS2 robot: subscribes /odom, /scan,
                  /joint_states and a camera topic; publishes /cmd_vel and calls
                  arm/gripper/lift services.  Requires `rclpy` on the robot
                  host (not installed on this dev box).

Run:
  python -X utf8 robot_bridge.py --driver mock --port 8790
  python -X utf8 robot_bridge.py --driver ros2 --port 8790 --ros-args ...
"""
from __future__ import annotations

import argparse
import io
import json
import math
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

# ---------------------------------------------------------------------------
# Mock 2D robot (no three.js, no __SIM__)
# ---------------------------------------------------------------------------
class MockRobot:
    """Differential-drive 2D robot with a 360 deg lidar and a synthetic camera."""

    SPEED = 0.35          # m/s (hold W/S)
    TURN = 90.0           # deg/s (hold A/D)
    LIFT_SPEED = 0.25     # m/s (hold E/Q)
    TILT_SPEED = 90.0     # deg/s (hold T/G)
    ARM_SPEED = 60.0      # deg/s (hold J/K)
    R_COLL = 0.33

    def __init__(self) -> None:
        self.lock = threading.RLock()
        self.reset()

    def reset(self) -> None:
        with self.lock:
            self.x, self.z, self.yaw = 0.0, 0.0, 0.0     # yaw rad, 0=+Z, +90=+X
            self.odom = 0.0
            self.lift = 0.0
            self.tilt = -45.0
            self.grip = 0.0
            self.sel = 1
            self.joints = [0.0, 0.0, 0.0, 0.0]
            self.held: list[str] = []
            self.done = False
            self.binned = False
            self.toast = ""
            self.toast_t = 0.0
            self.obstacles = [
                # (x0, z0, x1, z1) axis-aligned boxes
                (-3.0, 3.0, 3.0, 3.2),      # wall ahead
                (3.0, -2.0, 3.2, 3.0),      # wall right
                (-3.2, -2.0, -3.0, 3.0),    # wall left
                (1.0, 1.0, 1.6, 1.6),       # box
            ]

    # -- geometry -----------------------------------------------------------
    def _ray_box(self, ox: float, oz: float, dx: float, dz: float,
                 box: tuple[float, float, float, float]) -> float | None:
        x0, z0, x1, z1 = box
        tmin, tmax = 0.0, 1e9
        for o, d, lo, hi in ((ox, dx, x0, x1), (oz, dz, z0, z1)):
            if abs(d) < 1e-9:
                if o < lo or o > hi:
                    return None
                continue
            t1, t2 = (lo - o) / d, (hi - o) / d
            if t1 > t2:
                t1, t2 = t2, t1
            tmin, tmax = max(tmin, t1), min(tmax, t2)
            if tmin > tmax:
                return None
        return tmin if tmin > 0 else None

    def scan(self, rays: int = 72, max_range: float = 6.0) -> dict[str, Any]:
        with self.lock:
            angles, ranges = [], []
            for i in range(rays):
                rel = -180.0 + 360.0 * i / rays
                a = self.yaw + math.radians(rel)
                dx, dz = math.sin(a), math.cos(a)
                best = max_range
                for box in self.obstacles:
                    t = self._ray_box(self.x, self.z, dx, dz, box)
                    if t is not None and t < best:
                        best = t
                angles.append(round(rel, 2))
                ranges.append(round(best, 3))
            return {"angles": angles, "ranges": ranges}

    # -- actions ------------------------------------------------------------
    def act(self, action: dict[str, Any]) -> dict[str, Any]:
        a = str(action.get("action") or "").strip().lower()
        t0 = time.time()
        if a == "hold":
            key = str(action.get("key") or "").upper()
            ms = float(action.get("ms") or 500.0)
            ms = max(20.0, min(20000.0, ms))
            self._hold(key, ms / 1000.0)
            return {"executed": True, "action": a, "key": key, "held_ms": int(ms)}
        if a == "key":
            key = str(action.get("key") or "").upper()
            self._key(key)
            return {"executed": True, "action": a, "key": key}
        if a == "note":
            return {"executed": True, "action": a, "note": str(action.get("text") or "")[:60]}
        if a == "wait":
            time.sleep(0.25)
            return {"executed": True, "action": a, "waited_ms": 250}
        if a == "done":
            with self.lock:
                self.done = True
                self.toast = str(action.get("summary") or "done")
                self.toast_t = time.time()
            return {"executed": True, "action": a, "done": True,
                    "summary": str(action.get("summary") or "")}
        return {"executed": False, "action": a, "error": "unsupported action %r" % a}

    def _hold(self, key: str, sec: float) -> None:
        parts = [p.strip() for p in key.split("+") if p.strip()]
        with self.lock:
            for p in parts:
                if p == "W":
                    self._move(self.SPEED * sec)
                elif p == "S":
                    self._move(-self.SPEED * sec)
                elif p == "A":
                    self.yaw += math.radians(self.TURN * sec)
                elif p == "D":
                    self.yaw -= math.radians(self.TURN * sec)
                elif p == "E":
                    self.lift = max(0.0, self.lift - self.LIFT_SPEED * sec)
                elif p == "Q":
                    self.lift = min(1.2, self.lift + self.LIFT_SPEED * sec)
                elif p == "T":
                    self.tilt = min(20.0, self.tilt + self.TILT_SPEED * sec)
                elif p == "G":
                    self.tilt = max(-80.0, self.tilt - self.TILT_SPEED * sec)
                elif p in ("J", "K"):
                    if self.sel == 5:
                        self.grip = max(0.0, min(1.0, self.grip + (0.5 if p == "K" else -0.5)))
                    else:
                        idx = max(0, min(len(self.joints) - 1, self.sel - 1))
                        self.joints[idx] += (1 if p == "K" else -1) * self.ARM_SPEED * sec
            self.yaw = (self.yaw + math.pi) % (2 * math.pi) - math.pi

    def _move(self, dist: float) -> None:
        nx = self.x + math.sin(self.yaw) * dist
        nz = self.z + math.cos(self.yaw) * dist
        for box in self.obstacles:
            x0, z0, x1, z1 = box
            if x0 - self.R_COLL <= nx <= x1 + self.R_COLL and z0 - self.R_COLL <= nz <= z1 + self.R_COLL:
                return
        self.odom += abs(dist)
        self.x, self.z = nx, nz

    def _key(self, key: str) -> None:
        with self.lock:
            if key.isdigit():
                self.sel = int(key)
            elif key == "K":
                self.grip = 1.0
            elif key == "J":
                self.grip = 0.0

    # -- telemetry ----------------------------------------------------------
    def telemetry(self) -> dict[str, Any]:
        with self.lock:
            return {
                "level": "apt", "x": round(self.x, 3), "z": round(self.z, 3),
                "yaw": round(self.yaw, 5), "odom": round(self.odom, 3),
                "lift": round(self.lift, 3), "liftMm": round(self.lift * 1000.0, 1),
                "sel": self.sel, "selName": "joint%d" % self.sel,
                "grip": round(self.grip, 2),
                "jointsDeg": [round(v, 1) for v in self.joints],
                "held": list(self.held), "trash": bool(self.held),
                "done": bool(self.done),
                "item": {"held": bool(self.held), "binned": bool(self.binned), "level": "apt"},
                "toast": self.toast, "toastVisible": bool(self.toast and time.time() - self.toast_t < 3.0),
                "tilt": round(self.tilt, 1), "view": "fpv",
                "scan": self.scan(),
            }

    # -- object perception (stand-in for a camera detector + depth) ---------
    def objects(self) -> dict[str, Any]:
        with self.lock:
            out = [{"name": "Food waste bag / 06", "x": 5.05, "z": -1.62, "floor": "apt"}]
            if self.held:
                out = [o for o in out if "Food waste bag" not in o["name"]]
            out.append({"name": "foodBin", "x": -3.46, "z": 7.5, "floor": "street"})
            return {"objects": out}

    # -- synthetic camera frame --------------------------------------------
    def frame_jpeg(self) -> bytes:
        from PIL import Image, ImageDraw
        with self.lock:
            x, z, yaw, tilt = self.x, self.z, self.yaw, self.tilt
            scan = self.scan()
        w, h = 640, 480
        im = Image.new("RGB", (w, h), (28, 32, 40))
        d = ImageDraw.Draw(im)
        # sky/floor split follows camera tilt
        horizon = int(h * (0.5 - tilt / 180.0))
        d.rectangle([0, 0, w, max(0, horizon)], fill=(40, 60, 90))
        d.rectangle([0, max(0, horizon), w, h], fill=(70, 70, 70))
        # lidar fan: draw nearest obstacles as vertical bars
        ang = scan["angles"]
        rng = scan["ranges"]
        for a, r in zip(ang, rng):
            if r >= 5.9:
                continue
            rel = ((a + 180.0) % 360.0) - 180.0
            if abs(rel) > 45.0:
                continue
            px = int(w / 2 + (rel / 45.0) * (w / 2))
            bh = int(h * 0.5 * (1.0 - min(1.0, r / 6.0)))
            d.rectangle([px - 3, horizon - bh, px + 3, horizon], fill=(180, 120, 60))
        d.text((8, 8), "MOCK ROBOT  x=%.2f z=%.2f yaw=%.0f tilt=%.0f" % (
            x, z, math.degrees(yaw), tilt), fill=(230, 230, 230))
        d.text((8, 24), "grip=%.2f lift=%.2f held=%s" % (self.grip, self.lift, ",".join(self.held)),
               fill=(200, 220, 200))
        buf = io.BytesIO()
        im.save(buf, format="JPEG", quality=70)
        return buf.getvalue()


# ---------------------------------------------------------------------------
# ROS2 driver skeleton (real robot)
# ---------------------------------------------------------------------------
class Ros2Robot:
    """Adapter skeleton for a real ROS2 robot.

    Topics expected (remap via CLI/env on the robot host):
      /odom            nav_msgs/Odometry          -> x, z, yaw
      /scan            sensor_msgs/LaserScan      -> 2D lidar
      /joint_states    sensor_msgs/JointState     -> arm joints, gripper, lift
      /camera/fpv/...  sensor_msgs/Image          -> JPEG frame (or compressed)
    Commands published:
      /cmd_vel         geometry_msgs/Twist        <- hold W/S/A/D
      /arm/joint_cmd   ...                        <- hold J/K, key 1..5
      /gripper/cmd     ...                        <- key 6 + J/K
      /lift/cmd        ...                        <- hold E/Q
      /gimbal/tilt     ...                        <- hold T/G
    """

    def __init__(self) -> None:
        try:
            import rclpy  # type: ignore
        except Exception as e:
            raise RuntimeError("rclpy 未安装：真实机器人上请先 source ROS2 环境（%s）" % e)
        self._rclpy = rclpy
        self._node = None
        self._state: dict[str, Any] = {}
        self._frame: bytes | None = None
        self._lock = threading.RLock()

    def start(self) -> None:
        raise NotImplementedError(
            "ROS2 驱动需在机器人主机上按实际话题/服务名补全订阅与发布（见类文档字符串）")

    def telemetry(self) -> dict[str, Any]:
        with self._lock:
            return dict(self._state)

    def frame_jpeg(self) -> bytes:
        with self._lock:
            return self._frame or b""

    def act(self, action: dict[str, Any]) -> dict[str, Any]:
        return {"executed": False, "error": "ROS2 驱动未实现动作下发"}

    def reset(self) -> None:
        pass


# ---------------------------------------------------------------------------
# HTTP bridge
# ---------------------------------------------------------------------------
def make_handler(robot: Any):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt, *args):  # quiet
            pass

        def _send(self, code: int, body: bytes, ctype: str) -> None:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _json(self, code: int, obj: Any) -> None:
            self._send(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"),
                       "application/json; charset=utf-8")

        def do_GET(self):
            path = self.path.split("?")[0]
            if path == "/telemetry":
                try:
                    self._json(200, robot.telemetry())
                except Exception as e:
                    self._json(500, {"error": repr(e)})
            elif path in ("/frame.jpg", "/frame"):
                try:
                    jpg = robot.frame_jpeg()
                    self._send(200, jpg, "image/jpeg")
                except Exception as e:
                    self._json(500, {"error": repr(e)})
            elif path == "/health":
                self._json(200, {"ok": True})
            elif path == "/objects":
                try:
                    fn = getattr(robot, "objects", None)
                    self._json(200, fn() if fn else {"objects": []})
                except Exception as e:
                    self._json(500, {"error": repr(e)})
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
                try:
                    self._json(200, robot.act(body if isinstance(body, dict) else {}))
                except Exception as e:
                    self._json(500, {"executed": False, "error": repr(e)})
            elif path == "/reset":
                try:
                    robot.reset()
                    self._json(200, {"ok": True})
                except Exception as e:
                    self._json(500, {"ok": False, "error": repr(e)})
            else:
                self._json(404, {"error": "not found"})

    return Handler


def main() -> int:
    ap = argparse.ArgumentParser(description="v6 robot bridge (mock / ROS2)")
    ap.add_argument("--driver", choices=["mock", "ros2"], default="mock")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8790)
    args = ap.parse_args()
    if args.driver == "mock":
        robot: Any = MockRobot()
    else:
        robot = Ros2Robot()
        robot.start()
    srv = ThreadingHTTPServer((args.host, args.port), make_handler(robot))
    print("[robot_bridge] %s driver on http://%s:%d  (GET /telemetry /frame.jpg /objects, POST /action /reset)" % (
        args.driver, args.host, args.port), flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
