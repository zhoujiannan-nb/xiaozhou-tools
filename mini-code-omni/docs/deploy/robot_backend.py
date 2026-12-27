# -*- coding: utf-8 -*-
"""Hardware abstraction layer (HAL) for the v6 robot supervisor.

The supervisor (`omni_robot_7501.py`) only talks to a `RobotBackend`; it never
touches `window.__SIM__` directly.  That keeps the same supervisor / spatial
memory / action language usable on a real robot:

  SimBackend       – the three.js robot-home-sim page via CDP + window.__SIM__
                     (telemetry, 2D lidar scan, optional ground truth for QA)
  HttpRobotBackend – a real robot / ROS2 bridge over HTTP:
                       GET  {url}/telemetry  -> telemetry JSON (canonical or
                                                ROS-like, normalized here)
                       POST {url}/reset      -> optional
                     (the engine side additionally uses GET /frame.jpg and
                      POST /action through `robot_live.RobotStream`)
  MockRobotBackend – telemetry read from a JSON file (offline tests)

Canonical telemetry schema (hardware-agnostic, all lengths in metres):
  level: str            floor id ("apt"/"street" in the sim; any configured floor)
  x, z: float           world position (odometry / SLAM)
  yaw: float (rad)      heading, 0 = +Z, +90 deg = +X (same convention as sim)
  odom: float           cumulative odometer (m)
  scan: {angles:[deg], ranges:[m]}   360 deg 2D lidar in the robot frame
  lift: float, liftMm: float          mast lift height
  sel, selName: int/str               selected arm joint
  grip: float           0 = open .. 1 = closed
  jointsDeg: [float]                  arm joint angles
  held: [str]           objects currently held
  trash: bool, done: bool, item: {held, binned, level}
  tilt: float (deg)     camera pitch in world frame (negative = looking down)
  toast: str, toastVisible: bool
  view: str             camera view id ("fpv")
"""
from __future__ import annotations

import json
import math
import random
import time
import urllib.request
from pathlib import Path
from typing import Any

# ---------------------------------------------------------------------------
# Sim backend: CDP telemetry + lidar scan (one evaluate per read)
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
    tip: s.tipLocal ? {fwd: +(+s.tipLocal.z).toFixed(3), left: +(+s.tipLocal.x).toFixed(3), up: +(+s.tipLocal.y).toFixed(3)} : null,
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

# Ground-truth positions used ONLY to verify a model-emitted `note` in the sim
# (the model still has to see and name the place itself).  Real robots do not
# have this; `supports_ground_truth = False` and `--no-gt-verify` skip it.
GT_JS = r"""() => {
  const S = window.__SIM__; if (!S) return null;
  let ps = [];
  try {
    ps = (S.pickables || []).map(p => {
      let g = null; try { g = p.group && p.group.position; } catch (e) {}
      return {n: String(p.name || ''), x: g ? +g.x : null, z: g ? +g.z : null,
              l: String(p.level || ''), held: !!p.heldBy, disp: !!p.disposed};
    });
  } catch (e) {}
  let fb = null;
  try { fb = S.foodBin ? {x: +S.foodBin.x, z: +S.foodBin.z} : null; } catch (e) {}
  return {pickables: ps, foodBin: fb};
}"""


# Object pose perception (sim ground truth stand-in for a real detector).
# Used by the calibrated pick/drop skills to know where the bag / bin is;
# only consulted when gt_verify is on for the sim backend.
OBJ_JS = r"""(name) => {
  const S = window.__SIM__; if (!S) return null;
  try {
    if (name === 'foodBin' || name === '绿色厨余桶') {
      const fb = S.foodBin;
      return fb ? {name: 'foodBin', x: +fb.x, z: +fb.z, floor: 'street'} : null;
    }
    const ps = S.pickables || [];
    for (const p of ps) {
      if (String(p.name || '').indexOf(name) >= 0) {
        const g = p.group && p.group.position;
        if (!g || p.heldBy || p.disposed) return null;
        return {name: String(p.name), x: +g.x, z: +g.z, floor: String(p.level || 'apt')};
      }
    }
  } catch (e) {}
  return null;
}"""


# ---------------------------------------------------------------------------
# Honest mode (R9): the simulator is only an actuator + sensor source.
#
# The robot never receives the simulator's world pose (x/z/yaw), pickables or
# foodBin.  It gets what a real robot has:
#   * wheel odometer (cumulative |speed|*dt)  -> distance travelled
#   * gyro yaw-rate integrated by a sampler   -> relative heading (start = 0)
#   * bumper/stall flags (movingBlocked/impact/brake)
#   * 2D lidar ranges (relative angles, no absolute pose)
#   * discrete floor id (mapped to opaque L0/L1)
#   * proprioception (lift/gripper/joints/held/tilt/pan) + task state
# The odometry pose is integrated here in Python (start = (0, 0, 0), yaw = 0
# at the robot's initial heading, i.e. the robot's own odom frame).
#
# R9.1 (odometry drift fix): the simulator's wheel odometer integrates the
# *commanded* speed, so it over-counts whenever the chassis slides along a
# wall (the collision resolver keeps the tangential component of the step).
# A real robot has the same failure mode and fixes it by matching consecutive
# lidar scans.  A page-side sampler therefore records (gyro yaw, signed wheel
# distance, lidar ranges) every ~40 ms; `ScanOdom` below matches each sample
# against the previous one and refines the wheel-odom prediction with a small
# 2D search (regularised towards the prediction so a featureless corridor
# keeps the odometry estimate).  Only lidar + gyro + wheel odom are used.
# ---------------------------------------------------------------------------
SENSOR_JS = r"""() => {
  const S = window.__SIM__; if (!S || !S.robot) return false;
  if (window.__OMNI_SENSOR__ && window.__OMNI_SENSOR__.timer) {
    try { clearInterval(window.__OMNI_SENSOR__.timer); } catch (e) {}
  }
  const g = {yaw: 0, dist: 0, last: performance.now(), timer: null,
             seq: 0, read_seq: 0, samples: [], tick: 0, dirty: false,
             last_rate: 0, last_speed: 0, last_odom: 0};
  window.__OMNI_SENSOR__ = g;
  g.timer = setInterval(() => {
    try {
      const R = S.robot.state;
      const now = performance.now();
      const dt = Math.min(0.25, Math.max(0, (now - g.last) / 1000));
      g.last = now;
      // midpoint rule: a rate that changed since the last tick is assumed to
      // have changed halfway through the interval (removes the systematic
      // half-tick over-count at the start of every turn / drive)
      const rate = R.yawRate || 0;
      const r_eff = (rate === g.last_rate) ? rate : 0.5 * (rate + g.last_rate);
      g.yaw += r_eff * dt;                 // gyro: yaw-rate only, never absolute yaw
      g.last_rate = rate;
      const od = R.odometer || 0;
      const d_od = Math.max(0, od - g.last_odom);
      g.last_odom = od;
      const sp = R.speed || 0;
      const sgn = (sp < -0.001 || (sp === 0 && g.last_speed < -0.001)) ? -1 : 1;
      g.dist += sgn * d_od;                // signed wheel odometry (commanded)
      g.last_speed = sp;
      // R12: only sample while the robot is actually moving.  The sampler used
      // to push a sweep every 32 ms even when parked, so 60-90 idle samples
      // piled up between two supervisor reads and ScanOdom.update (~21 ms per
      // sample) blocked refresh() for 1-2 s — longer than the sidecar's 1.5 s
      // context pull timeout (run9: 162/202 timeouts → 2-step-stale briefs →
      // the pick fine-alignment oscillated forever).  A final sample is still
      // pushed after motion stops (dirty flag) so the last displacement is
      // never lost.
      if (Math.abs(sp) > 0.001 || Math.abs(rate) > 0.001 || d_od > 1e-5) g.dirty = true;
      g.tick += 1;
      if (g.tick % 2 === 0 && g.dirty) {
        let ranges = null;
        try { const sc = S.scan({rays: 72, fovDeg: 360, maxRange: 6.0}); ranges = sc ? sc.ranges : null; } catch (e) { ranges = null; }
        g.seq += 1;
        g.samples.push({s: g.seq, y: +g.yaw.toFixed(5), d: +g.dist.toFixed(5), r: ranges});
        g.dirty = false;
        if (g.samples.length > 3000) g.samples.splice(0, g.samples.length - 3000);
      }
    } catch (e) {}
  }, 16);
  return true;
}"""

SENSOR_RESET_JS = r"""() => {
  if (window.__OMNI_SENSOR__) {
    const g = window.__OMNI_SENSOR__;
    g.yaw = 0; g.dist = 0; g.last = performance.now();
    g.seq = 0; g.read_seq = 0; g.samples = []; g.dirty = false;
    g.last_rate = 0; g.last_speed = 0; g.last_odom = 0;
  }
  return true;
}"""

# R12: lightweight poll used by the supervisor's serve loop between steps.
# Drains only the page-side sensor samples (no scan / state / fpvRig) so the
# scan-matching odometry keeps up with the 31 Hz sampler while the model is
# thinking; refresh() after a step then has ~0-2 samples left to integrate.
POLL_JS = r"""() => {
  const S = window.__SIM__; if (!S || !S.robot) return null;
  const R = S.robot.state;
  const g = window.__OMNI_SENSOR__ || null;
  let samples = [];
  if (g && g.read_seq < g.seq) {
    samples = g.samples.filter(x => x.s > g.read_seq);
    if (samples.length) g.read_seq = samples[samples.length - 1].s;
  }
  return {level: R.level, odometer: R.odometer || 0, gyroYaw: g ? g.yaw : 0,
          samples: samples};
}"""

TEL_JS_HONEST = r"""() => {
  const S = window.__SIM__; if (!S || !S.robot) return null;
  let s = null; try { s = S.state(); } catch (e) { return {err: String(e)}; }
  const R = S.robot.state;
  const g = window.__OMNI_SENSOR__ || null;
  let samples = [];
  if (g && g.read_seq < g.seq) {
    samples = g.samples.filter(x => x.s > g.read_seq);
    if (samples.length) g.read_seq = samples[samples.length - 1].s;
  }
  let sc = null; try { sc = S.scan({rays: 72, fovDeg: 360, maxRange: 6.0}); } catch (e) { sc = null; }
  const rig = (() => { try { return S.fpvRig(); } catch (e) { return {}; } })();
  // NOTE: only sensor / proprioception fields are returned.  The simulator's
  // world pose (R.x / R.z / R.yaw) and object ground truth are NOT included.
  return {view: s.view, level: R.level, phase: (S.liftState && S.liftState.phase) || '',
    odometer: R.odometer || 0, speed: R.speed || 0, yawRate: R.yawRate || 0,
    movingBlocked: !!R.movingBlocked, impact: R.impact || 0, brake: !!R.brake,
    gyroYaw: g ? g.yaw : 0, samples: samples,
    lift: s.liftJoint.pos, liftMm: s.liftJoint.mm,
    sel: s.selected, selName: s.selectedJointName, grip: s.gripper,
    jointsDeg: (s.jointsDeg || []).map(v => +(+v).toFixed(1)),
    tip: s.tipLocal ? {fwd: +(+s.tipLocal.z).toFixed(3), left: +(+s.tipLocal.x).toFixed(3), up: +(+s.tipLocal.y).toFixed(3)} : null,
    held: (s.holding || []).slice(), trash: !!s.trash, done: !!s.trashDone,
    item: {held: !!s.trashItem.held, binned: !!s.trashItem.binned, level: s.trashItem.level},
    toast: s.toast || '', toastVisible: !!s.toastVisible,
    tilt: rig.worldPitchDeg != null ? rig.worldPitchDeg : null,
    pan: rig.panDeg != null ? rig.panDeg : 0,
    scan: sc ? {angles: sc.angles, ranges: sc.ranges, maxRange: sc.maxRange,
                fovDeg: sc.fovDeg, rays: sc.rays} : null};
}"""

try:
    import numpy as _np
except Exception:  # pragma: no cover - numpy is optional
    _np = None


class ScanOdom:
    """Lidar scan-matching odometry (robot-side, no simulator ground truth).

    Each sensor sample carries the gyro heading, the signed wheel distance and
    one 360 deg lidar sweep.  The wheel prediction is refined by a small 2D
    search over the displacement box spanned by the prediction (the collision
    resolver either moves the full step, the x component only, the z component
    only, or nothing), minimising the truncated point-to-point distance to the
    previous sweep.  A weak prior towards the wheel prediction keeps the
    estimate stable where the scan is featureless (corridor walls).
    """

    def __init__(self, max_range: float = 6.0, trunc: float = 0.35,
                 reg: float = 0.40, step: float = 0.015, margin: float = 0.06,
                 stride: int = 2):
        self.max_range = float(max_range)
        self.trunc = float(trunc)
        self.reg = float(reg)
        self.step = float(step)
        self.margin = float(margin)
        self.stride = max(1, int(stride))
        self.x = 0.0
        self.z = 0.0
        self.yaw = 0.0
        self._prev_dist: float | None = None
        self._prev_segs = None
        self.matched = 0
        self.fallback = 0
        self.last_d = 0.0

    def reset(self) -> None:
        self.x = self.z = self.yaw = 0.0
        self._prev_dist = None
        self._prev_segs = None
        self.matched = 0
        self.fallback = 0
        self.last_d = 0.0

    def drop_scan(self) -> None:
        """Forget the previous sweep (floor change / teleport)."""
        self._prev_segs = None

    def _robot_pts(self, ranges, angles_deg):
        if not ranges or not angles_deg or len(ranges) != len(angles_deg):
            return None
        pts = []
        mr = self.max_range - 0.05
        for i in range(0, len(ranges), self.stride):
            try:
                r = float(ranges[i])
                a = float(angles_deg[i])
            except Exception:
                continue
            if r <= 0.05 or r >= mr:
                continue
            ar = math.radians(a)
            pts.append((r * math.sin(ar), r * math.cos(ar)))
        if len(pts) < 6:
            return None
        return _np.asarray(pts, dtype=float) if _np is not None else pts

    def _segments(self, ranges, angles_deg, x, z, yaw):
        """World-frame surface segments from one sweep (skip range jumps)."""
        if not ranges or not angles_deg or len(ranges) != len(angles_deg):
            return None
        mr = self.max_range - 0.05
        pts = []
        for i in range(len(ranges)):
            try:
                r = float(ranges[i])
                a = float(angles_deg[i])
            except Exception:
                continue
            if r <= 0.05 or r >= mr:
                pts.append(None)
                continue
            ar = math.radians(a)
            pts.append((r * math.sin(ar), r * math.cos(ar), r))
        c, s = math.cos(yaw), math.sin(yaw)
        segs = []
        n = len(pts)
        for i in range(n):
            p = pts[i]
            q = pts[(i + 1) % n]
            if p is None or q is None:
                continue
            if abs(p[2] - q[2]) > max(0.35, 0.18 * min(p[2], q[2])):
                continue
            ax = x + p[0] * c + p[1] * s
            az = z - p[0] * s + p[1] * c
            bx = x + q[0] * c + q[1] * s
            bz = z - q[0] * s + q[1] * c
            segs.append((ax, az, bx, bz))
        if len(segs) < 6:
            return None
        return _np.asarray(segs, dtype=float) if _np is not None else segs

    @staticmethod
    def _to_world(pts, x, z, yaw):
        c, s = math.cos(yaw), math.sin(yaw)
        if _np is not None:
            out = _np.empty_like(pts)
            out[:, 0] = x + pts[:, 0] * c + pts[:, 1] * s
            out[:, 1] = z - pts[:, 0] * s + pts[:, 1] * c
            return out
        return [(x + px * c + pz * s, z - px * s + pz * c) for px, pz in pts]

    def _contact_bearing(self, ranges, angles_deg):
        """R9.15: bearing (deg, robot frame) of the wall normal the chassis is
        pressed against in the front hemisphere, or None.

        The simulator's collision resolver slides the robot along a wall at
        the full commanded speed component while the wheel odometer still
        counts the full commanded distance (`R.odometer += |R.speed|*W`), so
        a 20 s wall slide over-counts by up to 1/sin(angle).  The lidar sees
        the wall the chassis is touching: the nearest rays in the front
        hemisphere are at range ~R_COLL (0.33 m) when in contact.  The normal
        is fitted to the contact patch (PCA over the rays within 3 cm of the
        closest range) instead of using the nearest ray alone — the 5 deg ray
        grid would otherwise bias the slide direction by up to 2.5 deg
        (0.02 m/s sideways drift while fully blocked).
        """
        if not ranges or not angles_deg or len(ranges) != len(angles_deg):
            return None
        pts = []
        rmin = None
        amin = None
        for a, r in zip(angles_deg, ranges):
            try:
                fa, fr = float(a), float(r)
            except Exception:
                continue
            if fr <= 0.05 or fr >= self.max_range - 0.05:
                continue
            # front hemisphere only: heading must point into the wall
            if math.cos(math.radians(fa)) <= 0.25:
                continue
            pts.append((fr, fa))
            if rmin is None or fr < rmin:
                rmin, amin = fr, fa
        if rmin is None or rmin > 0.33 + 0.05:
            return None
        cp = []
        for fr, fa in pts:
            if fr <= rmin + 0.03:
                ar = math.radians(fa)
                cp.append((fr * math.sin(ar), fr * math.cos(ar)))
        if len(cp) >= 2:
            if _np is not None:
                arr = _np.asarray(cp, dtype=float)
                arr = arr - arr.mean(0)
                w, v = _np.linalg.eigh(arr.T @ arr)
                nx, nz = float(v[0, 0]), float(v[1, 0])
            else:
                (x1, z1), (x2, z2) = cp[0], cp[-1]
                nx, nz = -(z2 - z1), (x2 - x1)
            mx = sum(p[0] for p in cp) / len(cp)
            mz = sum(p[1] for p in cp) / len(cp)
            if nx * mx + nz * mz < 0:
                nx, nz = -nx, -nz
            return math.degrees(math.atan2(nx, nz))
        return amin

    def update(self, yaw: float, dist: float, ranges, angles_deg) -> tuple[float, float, float]:
        y1 = float(yaw)
        if self._prev_dist is None:
            self._prev_dist = float(dist)
            self.yaw = y1
            self._prev_segs = self._segments(ranges, angles_deg, self.x, self.z, y1)
            return self.x, self.z, self.yaw
        d = float(dist) - self._prev_dist
        self._prev_dist = float(dist)
        self.last_d = d
        y0 = self.yaw
        mid = 0.5 * (y0 + y1)
        pred_x = math.sin(mid) * d
        pred_z = math.cos(mid) * d
        # R9.15: wall-slide correction — when the chassis is pressed against a
        # wall in front (contact at bearing b), the collision resolver moves
        # the robot along the wall tangent at the heading's tangent component
        # (|sin b| * d), not the full wheel distance.  Project the prediction
        # onto the tangent so the odometer does not over-count long slides.
        cb = self._contact_bearing(ranges, angles_deg)
        if cb is not None and d > 1e-6:
            br = math.radians(cb)
            sb, cbr = math.sin(br), math.cos(br)
            dxr = -sb * cbr * d
            dzr = (sb * sb) * d
            cm, sm = math.cos(mid), math.sin(mid)
            pred_x = dxr * cm + dzr * sm
            pred_z = -dxr * sm + dzr * cm
        q = self._robot_pts(ranges, angles_deg)
        if _np is None or q is None or self._prev_segs is None or len(self._prev_segs) < 6:
            self.x += pred_x
            self.z += pred_z
            self.yaw = y1
            self._prev_segs = self._segments(ranges, angles_deg, self.x, self.z, y1)
            self.fallback += 1
            return self.x, self.z, self.yaw
        c, s = math.cos(y1), math.sin(y1)
        rot = _np.empty_like(q)
        rot[:, 0] = q[:, 0] * c + q[:, 1] * s
        rot[:, 1] = -q[:, 0] * s + q[:, 1] * c
        seg = self._prev_segs
        ax = seg[:, 0]
        az = seg[:, 1]
        abx = seg[:, 2] - ax
        abz = seg[:, 3] - az
        ab2 = abx * abx + abz * abz + 1e-9
        x0, z0 = self.x, self.z
        dx_lo = min(0.0, pred_x) - self.margin
        dx_hi = max(0.0, pred_x) + self.margin
        dz_lo = min(0.0, pred_z) - self.margin
        dz_hi = max(0.0, pred_z) + self.margin
        best = None
        trunc = self.trunc

        def _score(dx: float, dz: float) -> float:
            px = rot[:, 0] + (x0 + dx)
            pz = rot[:, 1] + (z0 + dz)
            apx = px[:, None] - ax[None, :]
            apz = pz[:, None] - az[None, :]
            t = (apx * abx[None, :] + apz * abz[None, :]) / ab2[None, :]
            _np.clip(t, 0.0, 1.0, out=t)
            ddx = apx - t * abx[None, :]
            ddz = apz - t * abz[None, :]
            dmin = _np.sqrt(ddx * ddx + ddz * ddz).min(1)
            return float(_np.minimum(dmin, trunc).mean()) + self.reg * math.hypot(dx - pred_x, dz - pred_z)

        for dx in _np.arange(dx_lo, dx_hi + 1e-9, self.step):
            for dz in _np.arange(dz_lo, dz_hi + 1e-9, self.step):
                sc = _score(float(dx), float(dz))
                if best is None or sc < best[0]:
                    best = (sc, float(dx), float(dz))
        # R9.15: sub-centimetre refinement by shrinking coordinate descent
        # around the coarse optimum.  The old fixed 3 mm fine grid could not
        # represent the predicted displacement (e.g. 10.6 mm per sample on a
        # 45 deg wall slide) and snapped to the nearest grid point, biasing
        # every sample by ~1 mm (0.2 m over a 12 s slide).
        bx, bz, bs = best[1], best[2], best[0]
        fstep = self.step
        for _lvl in range(4):
            fstep *= 0.25
            for _it in range(6):
                moved = False
                for ddx, ddz in ((fstep, 0.0), (-fstep, 0.0), (0.0, fstep), (0.0, -fstep)):
                    nx, nz = bx + ddx, bz + ddz
                    if nx < dx_lo - 1e-9 or nx > dx_hi + 1e-9 or nz < dz_lo - 1e-9 or nz > dz_hi + 1e-9:
                        continue
                    sc = _score(nx, nz)
                    if sc < bs - 1e-12:
                        bs, bx, bz = sc, nx, nz
                        moved = True
                if not moved:
                    break
        self.x = x0 + bx
        self.z = z0 + bz
        self.yaw = y1
        self._prev_segs = self._segments(ranges, angles_deg, self.x, self.z, y1)
        self.matched += 1
        return self.x, self.z, self.yaw

# Camera + depth detector (honest mode): returns the object's position in the
# ROBOT frame (forward/left, metres) plus range/bearing.  The Python side
# applies the FOV / max-range gate, optional noise and the odom transform.
DETECT_JS = r"""(name) => {
  const S = window.__SIM__; if (!S || !S.robot) return null;
  const R = S.robot.state;
  let obj = null;
  try {
    if (name === 'foodBin' || name === '绿色厨余桶') {
      const fb = S.foodBin;
      if (fb) obj = {name: 'foodBin', x: +fb.x, z: +fb.z, floor: 'street'};
    } else {
      const ps = S.pickables || [];
      for (const p of ps) {
        if (String(p.name || '').indexOf(name) >= 0) {
          const g = p.group && p.group.position;
          if (!g || p.heldBy || p.disposed) break;
          obj = {name: String(p.name), x: +g.x, z: +g.z, floor: String(p.level || 'apt')};
          // v6.1 model-arm: object centre height above the floor (proprioception
          // / depth for the gripper reach target; no world pose is exposed).
          try { obj.up = +(+g.y).toFixed(3); } catch (e) {}
          break;
        }
      }
    }
  } catch (e) {}
  if (!obj) return null;
  const dx = obj.x - R.x, dz = obj.z - R.z;
  const yaw = R.yaw;
  const forward = dx * Math.sin(yaw) + dz * Math.cos(yaw);
  const left = dx * Math.cos(yaw) - dz * Math.sin(yaw);
  return {name: obj.name, floor: obj.floor, forward: forward, left: left,
          dist: Math.hypot(dx, dz), bearingDeg: Math.atan2(left, forward) * 180 / Math.PI};
}"""


class RobotBackend:
    """Interface the supervisor needs from a robot (sim or real)."""

    name = "base"
    supports_ground_truth = False   # sim-only QA oracle
    supports_view_switch = False    # sim auto-switches camera; real camera is fixed
    supports_reset = False          # sim world reset; real robot never resets
    supports_object_pose = False    # perception: object pose (x, z, floor) for skills

    def ready(self, timeout: float = 60.0) -> bool:
        raise NotImplementedError

    def read(self) -> dict[str, Any] | None:
        """Return canonical telemetry (see module docstring) or {'err': ...}."""
        raise NotImplementedError

    def poll(self) -> None:
        """Optional cheap between-step sensor drain (default: nothing).

        Backends whose odometry integrates buffered sensor samples (sim honest
        mode) override this so the supervisor's serve loop can keep the pose
        current while the model is thinking; real robots integrate on-board.
        """
        return None

    def keep_fpv(self) -> bool:
        return True

    def ground_truth(self) -> dict[str, Any] | None:
        return None

    def object_pose(self, name: str) -> dict[str, Any] | None:
        """Perceived pose of a named object: {'name','x','z','floor'} or None.

        This is the perception input the manipulation skills need (where the
        bag / bin is).  Sim: __SIM__.pickables / foodBin (ground truth, only
        used when gt_verify is on).  Real robot: the bridge's GET /objects
        (camera detector + depth / known map), same schema.
        """
        return None

    def reset(self) -> bool:
        return False

    def close(self) -> None:
        pass

    def disconnect(self) -> None:
        pass


class SimBackend(RobotBackend):
    """robot-home-sim page over CDP (Playwright connect_over_cdp).

    `honest=True` (R9) turns the simulator into a pure actuator + sensor
    source: the supervisor only receives odometry (integrated here from the
    wheel odometer + gyro), lidar ranges, opaque floor ids (L0/L1),
    proprioception and a FOV/range-limited object detector.  The simulator's
    world pose (x/z/yaw), pickables and foodBin are never exposed.
    """

    name = "sim"
    supports_ground_truth = True
    supports_view_switch = True
    supports_reset = True
    supports_object_pose = True

    def __init__(self, cdp_url: str = "http://127.0.0.1:9333", honest: bool = False,
                 odom_noise: float = 0.0, detect_max_dist: float = 5.0,
                 detect_half_fov: float = 40.0, detect_noise: float = 0.0):
        from playwright.sync_api import sync_playwright
        self.cdp_url = cdp_url
        self.honest = bool(honest)
        if self.honest:
            # no ground-truth oracle in honest mode: notes are accepted on the
            # model's own vision (vocabulary only), exactly like a real robot
            self.supports_ground_truth = False
        self.odom_noise = float(odom_noise or 0.0)
        self.detect_max_dist = float(detect_max_dist or 5.0)
        self.detect_half_fov = float(detect_half_fov or 40.0)
        self.detect_noise = float(detect_noise or 0.0)
        # robot odom frame: origin at the start pose, yaw 0 at the start heading
        self.odom_x = 0.0
        self.odom_z = 0.0
        self.odom_yaw = 0.0
        self._last_odom: float | None = None
        self._pending_action: dict[str, Any] | None = None
        self._level_map: dict[str, str] = {}
        self._cur_level: str | None = None
        self._last_pan = 0.0
        self._gyro_ok = False
        self.scan_odom = ScanOdom()
        self._odom_level: str | None = None
        self._scan_angles: list[float] | None = None
        # R9.2: per-floor odom yaw re-anchoring (elevator teleport) + the last
        # lidar sweep seen, used to locate the teleport inside a sample batch.
        self._yaw_offset = 0.0
        self._last_sample_ranges: list[float] | None = None
        self._floor_anchors: dict[str, dict[str, float]] = {}
        self.pw = sync_playwright().start()
        self.b = self.pw.chromium.connect_over_cdp(cdp_url, timeout=15000)
        self.pg = None
        for ctx in self.b.contexts:
            for page in ctx.pages:
                if "8787" in page.url:
                    self.pg = page

    def ready(self, timeout: float = 60.0) -> bool:
        if self.pg is None:
            return False
        t0 = time.time()
        while time.time() - t0 < timeout:
            try:
                if self.pg.evaluate("() => !!(window.__SIM__ && window.__SIM__.state && window.__SIM__.scan)"):
                    if self.honest:
                        self._ensure_gyro()
                    return True
            except Exception:
                pass
            time.sleep(0.25)
        return False

    def _ensure_gyro(self) -> bool:
        if self._gyro_ok:
            return True
        try:
            self._gyro_ok = bool(self.pg.evaluate(SENSOR_JS))
        except Exception:
            self._gyro_ok = False
        return self._gyro_ok

    def on_action(self, act: dict[str, Any] | None) -> None:
        """Tell the backend which action was just executed (odom integration)."""
        if self.honest:
            self._pending_action = act if isinstance(act, dict) else None

    def read(self) -> dict[str, Any] | None:
        if self.honest:
            return self._honest_read()
        try:
            return self.pg.evaluate(TEL_JS)
        except Exception as e:
            return {"err": repr(e)}

    @staticmethod
    def _scan_jump(r1, r2) -> bool:
        """True when two consecutive lidar sweeps are from different places.

        Used to locate the elevator teleport inside a sample batch: the gyro
        never sees the teleport, but the sweep changes completely (the car on
        the other floor).  A normal motion step changes only a few rays.
        """
        if not r1 or not r2 or len(r1) != len(r2):
            return False
        n = 0
        big = 0
        for a, b in zip(r1, r2):
            if a is None or b is None:
                continue
            try:
                fa, fb = float(a), float(b)
            except Exception:
                continue
            n += 1
            if abs(fa - fb) > 0.8:
                big += 1
        return n >= 10 and big >= 0.5 * n

    @staticmethod
    def _door_rel(angles, ranges):
        """Direction of the elevator door relative to the robot heading (deg).

        Inside the car the closed walls are ~0.55-0.9 m away on three sides and
        the open door side is >= 1.5 m (the lobby / the street).  The circular
        mean of the long-range directions is the door side.
        """
        if not angles or not ranges or len(angles) != len(ranges):
            return None
        sx = sz = 0.0
        n = 0
        for a, r in zip(angles, ranges):
            try:
                fa, fr = float(a), float(r)
            except Exception:
                continue
            if fr >= 1.5:
                ar = math.radians(fa)
                sx += math.sin(ar)
                sz += math.cos(ar)
                n += 1
        if n == 0:
            return None
        return math.degrees(math.atan2(sx, sz))

    def _leave_floor(self, old_level: str, last_ranges) -> None:
        """R9.2: remember the old floor's frame before the elevator teleport.

        The car centre in the old floor's frame is the pose where the robot
        left it; the door direction is the robot's heading plus the open side
        seen in the last sweep on that floor (so the next arrival can restore
        the exact heading, not just "yaw 0").
        """
        yaw_old = float(self.scan_odom.yaw)
        dr = self._door_rel(self._scan_angles, last_ranges)
        if dr is None:
            dr = 180.0
        door = ((math.degrees(yaw_old) + float(dr) + 180.0) % 360.0) - 180.0
        self._floor_anchors[old_level] = {
            "x": float(self.scan_odom.x), "z": float(self.scan_odom.z),
            "door": door, "yaw_offset": float(self._yaw_offset),
        }

    def _enter_floor(self, new_level: str, gyro_yaw: float) -> None:
        """R9.2: re-anchor the odom frame on the new floor after the teleport.

        The elevator teleports the robot into the car on the new floor and
        snaps its heading to face the door.  The gyro only integrates yaw-rate,
        so it never sees that snap: the yaw carried over from the old floor is
        wrong by the entry misalignment (run14: 16 deg after one round trip),
        and every scan integrated afterwards painted phantom walls across the
        map.  A floor's frame is therefore anchored at the elevator car: the
        first arrival defines the frame (car centre = origin, yaw 0 = facing
        the door); later arrivals restore the saved car centre + door heading.
        """
        anc = self._floor_anchors.get(new_level)
        if anc is None:
            anc = {"x": 0.0, "z": 0.0, "door": 0.0}
            self._floor_anchors[new_level] = anc
        door = float(anc.get("door") or 0.0)
        self._yaw_offset = float(gyro_yaw) - math.radians(door)
        self.odom_x = float(anc.get("x") or 0.0)
        self.odom_z = float(anc.get("z") or 0.0)
        self.odom_yaw = math.radians(door)
        self.scan_odom.drop_scan()
        self.scan_odom._prev_dist = None
        self.scan_odom._prev_segs = None
        self.scan_odom.x = self.odom_x
        self.scan_odom.z = self.odom_z
        self.scan_odom.yaw = self.odom_yaw

    def _integrate_samples(self, raw: dict[str, Any]) -> str:
        """Integrate page-side sensor samples into the odom (shared by read/poll)."""
        lvl_raw = str(raw.get("level") or "apt")
        if lvl_raw not in self._level_map:
            self._level_map[lvl_raw] = "L%d" % len(self._level_map)
        level = self._level_map[lvl_raw]
        self._cur_level = level
        # gyro heading (rad, relative to the start heading)
        gyro = float(raw.get("gyroYaw") or 0.0)
        # wheel odometer delta -> forward distance travelled
        odom = float(raw.get("odometer") or 0.0)
        if self._last_odom is None:
            self._last_odom = odom
        self._last_odom = odom
        # R9.1: integrate the page-side sensor samples (gyro + signed wheel
        # distance + lidar sweep) with scan matching, so wall-slide odometry
        # over-counting is corrected by the robot's own lidar.
        floor_changed = self._odom_level is not None and level != self._odom_level
        reanchored = False
        samples = raw.get("samples") or []
        prev_r = self._last_sample_ranges
        for smp in samples:
            try:
                y = float(smp.get("y"))
                d = float(smp.get("d"))
            except Exception:
                continue
            rng = smp.get("r")
            if floor_changed and not reanchored and self._scan_jump(prev_r, rng):
                # the teleport happened at this sample: save the old floor's
                # frame from the last sweep before it, then enter the new one
                self._leave_floor(self._odom_level, prev_r)
                self._enter_floor(level, y)
                reanchored = True
            prev_r = rng
            self.scan_odom.update(y - self._yaw_offset, d, rng, self._scan_angles)
            if self.odom_noise > 0.0 and abs(d) > 0.0:
                self.scan_odom.x += random.gauss(0.0, self.odom_noise * abs(d))
                self.scan_odom.z += random.gauss(0.0, self.odom_noise * abs(d))
        if samples:
            self._last_sample_ranges = prev_r
        if floor_changed and not reanchored:
            # teleport between batches (or no clear scan jump): re-anchor now
            self._leave_floor(self._odom_level, self._last_sample_ranges)
            self._enter_floor(level, gyro)
        self._odom_level = level
        if samples:
            self.odom_x = self.scan_odom.x
            self.odom_z = self.scan_odom.z
            self.odom_yaw = self.scan_odom.yaw
        else:
            self.odom_yaw = gyro - self._yaw_offset
        return level

    def poll(self) -> None:
        """R12: drain page-side sensor samples into the odom without a full read.

        The supervisor's serve loop calls this between steps so the scan
        matching keeps up with the 31 Hz sampler; otherwise a whole step's
        samples pile up and refresh() blocks for 1-2 s (longer than the
        sidecar's context pull timeout → stale briefs).
        """
        if not self.honest or self._scan_angles is None:
            return
        try:
            raw = self.pg.evaluate(POLL_JS)
        except Exception:
            return
        if not raw or raw.get("err"):
            return
        self._integrate_samples(raw)

    def _honest_read(self) -> dict[str, Any] | None:
        self._ensure_gyro()
        try:
            raw = self.pg.evaluate(TEL_JS_HONEST)
        except Exception as e:
            return {"err": repr(e)}
        if not raw or raw.get("err"):
            return raw
        self._last_pan = float(raw.get("pan") or 0.0)
        scan = raw.get("scan")
        if scan and not self._scan_angles:
            self._scan_angles = list(scan.get("angles") or [])
        level = self._integrate_samples(raw)
        odom = float(raw.get("odometer") or 0.0)
        if scan:
            scan = {"angles": scan.get("angles") or [], "ranges": scan.get("ranges") or [],
                    "maxRange": scan.get("maxRange") or 6.0,
                    "fovDeg": scan.get("fovDeg"), "rays": scan.get("rays"),
                    "yaw": self.odom_yaw}
        item = raw.get("item") or {}
        return {
            "level": level, "x": self.odom_x, "z": self.odom_z, "yaw": self.odom_yaw,
            "odom": odom, "lift": raw.get("lift"), "liftMm": raw.get("liftMm"),
            "sel": raw.get("sel"), "selName": raw.get("selName"), "grip": raw.get("grip"),
            "jointsDeg": raw.get("jointsDeg") or [], "held": raw.get("held") or [],
            "tip": raw.get("tip"),
            "trash": bool(raw.get("trash")), "done": bool(raw.get("done")),
            "item": {"held": bool(item.get("held")), "binned": bool(item.get("binned")),
                     "level": self._level_map.get(str(item.get("level") or ""), level)},
            "toast": raw.get("toast") or "", "toastVisible": bool(raw.get("toastVisible")),
            "tilt": raw.get("tilt"), "pan": raw.get("pan"), "view": raw.get("view") or "fpv",
            "phase": raw.get("phase") or "", "scan": scan,
            "movingBlocked": bool(raw.get("movingBlocked")),
            "impact": float(raw.get("impact") or 0.0), "brake": bool(raw.get("brake")),
            "speed": float(raw.get("speed") or 0.0), "yawRate": float(raw.get("yawRate") or 0.0),
            "honest": True,
        }

    def keep_fpv(self) -> bool:
        try:
            return bool(self.pg.evaluate(SET_FPV_JS))
        except Exception:
            return False

    def ground_truth(self) -> dict[str, Any] | None:
        if self.honest:
            return None
        try:
            return self.pg.evaluate(GT_JS)
        except Exception:
            return None

    def object_pose(self, name: str) -> dict[str, Any] | None:
        if self.honest:
            return self._honest_object_pose(name)
        try:
            return self.pg.evaluate(OBJ_JS, str(name))
        except Exception:
            return None

    def _honest_object_pose(self, name: str) -> dict[str, Any] | None:
        """FOV / max-range gated detector in the robot's odom frame."""
        try:
            det = self.pg.evaluate(DETECT_JS, str(name))
        except Exception:
            return None
        if not det:
            return None
        lvl = self._level_map.get(str(det.get("floor") or ""))
        if lvl is None or self._cur_level is None or lvl != self._cur_level:
            return None
        dist = float(det.get("dist") or 0.0)
        if dist > self.detect_max_dist:
            return None
        bearing = float(det.get("bearingDeg") or 0.0)
        rel = ((bearing - float(self._last_pan or 0.0) + 180.0) % 360.0) - 180.0
        if abs(rel) > self.detect_half_fov:
            return None
        fwd = float(det.get("forward") or 0.0)
        left = float(det.get("left") or 0.0)
        if self.detect_noise > 0.0:
            fwd += random.gauss(0.0, self.detect_noise)
            left += random.gauss(0.0, self.detect_noise)
        yaw = self.odom_yaw
        ox = self.odom_x + fwd * math.sin(yaw) + left * math.cos(yaw)
        oz = self.odom_z + fwd * math.cos(yaw) - left * math.sin(yaw)
        return {"name": str(det.get("name") or name), "x": round(ox, 3), "z": round(oz, 3),
                "floor": self._cur_level, "source": "detector",
                "dist": round(dist, 2), "bearingDeg": round(bearing, 1),
                # R9.3: robot-frame relative vector (drift-immune) for the
                # close-range visual servo in the supervisor
                "fwd": round(fwd, 3), "left": round(left, 3),
                # v6.1 model-arm: object centre height above the floor (m)
                "up": round(float(det.get("up") or 0.0), 3)}

    def reset(self) -> bool:
        try:
            self.pg.evaluate("() => window.__SIM__.resetWorld && window.__SIM__.resetWorld()")
            if self.honest:
                try:
                    self.pg.evaluate(SENSOR_RESET_JS)
                except Exception:
                    pass
                self.odom_x = 0.0
                self.odom_z = 0.0
                self.odom_yaw = 0.0
                self._last_odom = None
                self._pending_action = None
                self._level_map = {}
                self._cur_level = None
                self._last_pan = 0.0
                self.scan_odom.reset()
                self._odom_level = None
                self._scan_angles = None
                self._yaw_offset = 0.0
                self._last_sample_ranges = None
                self._floor_anchors = {}
            return True
        except Exception:
            return False

    def close(self) -> None:
        try:
            self.b.close()
        except Exception:
            pass
        self.disconnect()

    def disconnect(self) -> None:
        try:
            self.pw.stop()
        except Exception:
            pass


# ---------------------------------------------------------------------------
# HTTP robot bridge backend (real robot / ROS2 bridge)
# ---------------------------------------------------------------------------
def _http_json(url: str, body: dict[str, Any] | None = None, timeout: float = 3.0) -> dict[str, Any]:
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


def _num(v: Any, default: float | None = None) -> float | None:
    try:
        if v is None:
            return default
        return float(v)
    except Exception:
        return default


def normalize_telemetry(raw: dict[str, Any] | None) -> dict[str, Any]:
    """Normalize a real-robot bridge telemetry payload to the canonical schema.

    Accepts either the canonical keys (x/z/yaw/scan/lift/grip/...) or a
    ROS-like payload:
      {floor, pose:{x,y|z,yaw|yaw_deg}, scan:{angle_min,angle_increment,ranges}
       | scan:{angles,ranges}, lift_m, gripper, joints_deg, held,
       camera_tilt_deg, odom_m, task_done, toast, item}
    """
    raw = raw if isinstance(raw, dict) else {}
    out: dict[str, Any] = {}
    pose = raw.get("pose") if isinstance(raw.get("pose"), dict) else {}
    x = _num(raw.get("x"), _num(pose.get("x"), 0.0))
    z = _num(raw.get("z"), _num(pose.get("z"), _num(pose.get("y"), 0.0)))
    yaw_deg = _num(raw.get("yaw_deg"), _num(pose.get("yaw_deg")))
    if yaw_deg is not None:
        yaw = math.radians(yaw_deg)
    else:
        yaw = _num(raw.get("yaw"), _num(pose.get("yaw"), 0.0))
    out["x"], out["z"], out["yaw"] = float(x), float(z), float(yaw)
    out["level"] = str(raw.get("level") or raw.get("floor") or "apt")
    out["odom"] = _num(raw.get("odom"), _num(raw.get("odom_m"), 0.0))
    out["lift"] = _num(raw.get("lift"), _num(raw.get("lift_m"), 0.0))
    out["liftMm"] = _num(raw.get("liftMm"), _num(raw.get("lift_mm"), out["lift"] * 1000.0))
    out["sel"] = raw.get("sel", raw.get("selected", 0))
    out["selName"] = raw.get("selName", raw.get("selected_joint_name", ""))
    out["grip"] = _num(raw.get("grip"), _num(raw.get("gripper"), 0.0))
    out["jointsDeg"] = raw.get("jointsDeg") or raw.get("joints_deg") or []
    out["held"] = list(raw.get("held") or [])
    out["trash"] = bool(raw.get("trash", False))
    out["done"] = bool(raw.get("done", raw.get("task_done", False)))
    item = raw.get("item") if isinstance(raw.get("item"), dict) else {}
    out["item"] = {"held": bool(item.get("held", bool(out["held"]))),
                   "binned": bool(item.get("binned", False)),
                   "level": item.get("level", out["level"])}
    out["toast"] = str(raw.get("toast") or "")
    out["toastVisible"] = bool(raw.get("toastVisible", bool(out["toast"])))
    out["tilt"] = _num(raw.get("tilt"), _num(raw.get("camera_tilt_deg")))
    out["view"] = str(raw.get("view") or "fpv")
    out["phase"] = raw.get("phase", "")
    scan = raw.get("scan") if isinstance(raw.get("scan"), dict) else None
    if scan:
        angles = scan.get("angles")
        ranges = scan.get("ranges") or []
        if angles is None and scan.get("angle_min") is not None:
            a0 = float(scan.get("angle_min") or 0.0)
            inc = float(scan.get("angle_increment") or 0.0)
            angles = [math.degrees(a0 + i * inc) for i in range(len(ranges))]
        out["scan"] = {"angles": [float(a) for a in (angles or [])],
                       "ranges": [float(r) for r in ranges]}
    else:
        out["scan"] = None
    return out


class HttpRobotBackend(RobotBackend):
    """Real robot / ROS2 bridge over HTTP (see `robot_bridge.py` for the contract)."""

    name = "http"
    supports_ground_truth = False
    supports_view_switch = False
    supports_reset = False
    supports_object_pose = True

    def __init__(self, url: str, timeout: float = 3.0):
        self.url = str(url or "").rstrip("/")
        self.timeout = float(timeout)

    def ready(self, timeout: float = 60.0) -> bool:
        t0 = time.time()
        while time.time() - t0 < timeout:
            t = self.read()
            if t and not t.get("err"):
                return True
            time.sleep(0.25)
        return False

    def read(self) -> dict[str, Any] | None:
        try:
            raw = _http_json(self.url + "/telemetry", timeout=self.timeout)
            return normalize_telemetry(raw)
        except Exception as e:
            return {"err": repr(e)}

    def keep_fpv(self) -> bool:
        return True

    def ground_truth(self) -> dict[str, Any] | None:
        return None

    def object_pose(self, name: str) -> dict[str, Any] | None:
        """Real perception: GET {url}/objects -> {'objects': [{name,x,z,floor}]}."""
        try:
            raw = _http_json(self.url + "/objects", timeout=self.timeout)
        except Exception:
            return None
        objs = raw.get("objects") if isinstance(raw, dict) else raw
        want = str(name or "").strip().lower()
        for o in (objs or []):
            if not isinstance(o, dict):
                continue
            nm = str(o.get("name") or o.get("class") or "")
            if want and want not in nm.lower() and nm.lower() not in want:
                continue
            try:
                return {"name": nm, "x": float(o["x"]), "z": float(o["z"]),
                        "floor": str(o.get("floor") or o.get("level") or "apt")}
            except Exception:
                continue
        return None

    def reset(self) -> bool:
        try:
            _http_json(self.url + "/reset", body={}, timeout=self.timeout)
            return True
        except Exception:
            return False


class MockRobotBackend(RobotBackend):
    """Offline test backend: telemetry is read from a JSON file on every call."""

    name = "mock"
    supports_ground_truth = False
    supports_view_switch = False
    supports_reset = False

    def __init__(self, path: str):
        self.path = str(path)

    def ready(self, timeout: float = 60.0) -> bool:
        return Path(self.path).exists()

    def read(self) -> dict[str, Any] | None:
        try:
            raw = json.loads(Path(self.path).read_text(encoding="utf-8"))
            return normalize_telemetry(raw)
        except Exception as e:
            return {"err": repr(e)}

    def object_pose(self, name: str) -> dict[str, Any] | None:
        try:
            raw = json.loads(Path(self.path).read_text(encoding="utf-8"))
        except Exception:
            return None
        objs = raw.get("objects") if isinstance(raw, dict) else None
        want = str(name or "").strip().lower()
        for o in (objs or []):
            if not isinstance(o, dict):
                continue
            nm = str(o.get("name") or "")
            if want and want not in nm.lower() and nm.lower() not in want:
                continue
            try:
                return {"name": nm, "x": float(o["x"]), "z": float(o["z"]),
                        "floor": str(o.get("floor") or o.get("level") or "apt")}
            except Exception:
                continue
        return None


def make_backend(kind: str = "sim", url: str | None = None,
                 mock_file: str | None = None, honest: bool = False) -> RobotBackend:
    k = str(kind or "sim").strip().lower()
    if k == "sim":
        return SimBackend(honest=honest)
    if k in ("http", "robot", "real"):
        if not url:
            raise ValueError("--backend http requires --robot-url http://host:port")
        return HttpRobotBackend(url)
    if k == "mock":
        if not mock_file:
            raise ValueError("--backend mock requires --mock-telemetry file.json")
        return MockRobotBackend(mock_file)
    raise ValueError("unknown backend %r (use sim|http|mock)" % kind)
