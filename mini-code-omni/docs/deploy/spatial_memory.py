# -*- coding: utf-8 -*-
"""空间记忆模块（Spatial Memory）for LENEO L-01 / HABITAT 04.

三层表示，统一持久化为一个 JSON 文档：

  1. 度量层（metric）   —— 每个楼层一张 0.10 m 占据栅格，由车载 2D 测距
     （`__SIM__.scan()`）沿里程计位姿逐条射线积分：0=未知 / 1=可走 / 2=障碍。
  2. 语义层（semantic） —— 地标列表：名称/别名/类别/楼层/坐标/朝向/描述/置信度/
     来源/首次与最近观测步；来源 `model_vision` 表示由模型看图后主动输出
     `note <名称>` 记录（里程计只提供位姿，语义来自视觉）。
  3. 拓扑层（topological）—— 机器人实际走过的路点图（>0.9 m 记一个新节点）、
     相邻路点边与可行走范围内 1.3 m 的短边；另有抽稀后的轨迹日志。

`brief(pose, ...)` 把记忆渲染成紧凑的中文 prompt 简报：
当前位姿/朝向/本体状态 → 已知地标（相对方位 + 距离）→ 去目标地标的
A* 网格通路提示（逐段方向/距离/转角，注明途经地标）→ 粗略 ASCII 平面图
→ 局部精细 ASCII 图 → 探索统计。任务阶段每步都可调用，注入 sidecar。

用法（独立运行）：python -X utf8 spatial_memory.py --memory <json> --ascii
"""
from __future__ import annotations

import argparse
import heapq
import json
import math
import os
import re
import time
from typing import Any, Iterable

# --------------------------------------------------------------------------- geometry

FLOOR_DEFS: dict[str, dict[str, Any]] = {
    "apt": {"label": "4F 公寓", "x0": -8.0, "z0": -4.0, "res": 0.10, "w": 160, "h": 104},
    "street": {"label": "1F 街道层", "x0": -8.0, "z0": 4.2, "res": 0.10, "w": 160, "h": 56},
}
FLOOR_ALIASES = {"apt": "apt", "4f": "apt", "apartment": "apt", "4": "apt",
                 "street": "street", "1f": "street", "ground": "street", "1": "street"}

UNKNOWN, FREE, OCC = 0, 1, 2
_CELL_CHARS = {UNKNOWN: "?", FREE: ".", OCC: "#"}
_CHAR_CELLS = {"?": UNKNOWN, ".": FREE, "#": OCC, " ": UNKNOWN}


def norm_floor(name: Any) -> str:
    s = str(name or "apt").strip().lower()
    return FLOOR_ALIASES.get(s, "apt")


def wrap_deg(d: float) -> float:
    d = (float(d) + 180.0) % 360.0 - 180.0
    return d


def compass_word(yaw_deg: float) -> str:
    """世界朝向 → 8 向中文（yaw 0=+Z 南，+90=+X 东，±180=−Z 北，−90=−X 西）。"""
    y = wrap_deg(yaw_deg)
    if abs(y) <= 22.5:
        return "南"
    if 22.5 < y <= 67.5:
        return "东南"
    if 67.5 < y <= 112.5:
        return "东"
    if 112.5 < y <= 157.5:
        return "东北"
    if abs(y) > 157.5:
        return "北"
    if -67.5 < y <= -22.5:
        return "西南"
    if -112.5 < y <= -67.5:
        return "西"
    return "西北"


def relative_word(rel_deg: float) -> str:
    """相对当前朝向的方位词（+ 为左）。"""
    r = wrap_deg(rel_deg)
    if abs(r) <= 20.0:
        return "正前"
    if 20.0 < r <= 65.0:
        return "左前"
    if 65.0 < r <= 115.0:
        return "左侧"
    if 115.0 < r <= 160.0:
        return "左后"
    if abs(r) > 160.0:
        return "正后"
    if -65.0 <= r < -20.0:
        return "右前"
    if -115.0 <= r < -65.0:
        return "右侧"
    return "右后"


def bearing_deg(pose: dict[str, Any], x: float, z: float) -> tuple[float, float]:
    """(距离 m, 相对朝向的方位角 deg, + 左 / − 右)。"""
    dx = float(x) - float(pose["x"])
    dz = float(z) - float(pose["z"])
    dist = math.hypot(dx, dz)
    yaw_to = math.degrees(math.atan2(dx, dz))
    rel = wrap_deg(yaw_to - float(pose.get("yawDeg") or 0.0))
    return dist, rel


# --------------------------------------------------------------------------- landmarks

ROOM_WORDS = ("厨房", "客厅", "餐厅", "卧室", "主卧", "次卧", "书房", "卫生间", "浴室", "厕所",
              "玄关", "阳台", "走廊", "过道", "走廊口", "楼梯间", "电梯厅", "饭厅", "儿童房")
OBJECT_WORDS = ("垃圾桶", "绿桶", "厨余桶", "其他垃圾", "可回收", "有害垃圾", "垃圾袋", "厨余垃圾",
                "冰箱", "灶台", "灶具", "水槽", "微波炉", "烤箱", "餐桌", "餐边柜", "沙发", "电视",
                "床", "书桌", "洗衣机", "柜子", "门")
PASSAGE_WORDS = ("电梯", "电梯口", "电梯门", "走廊", "过道", "玄关", "入口", "出口", "楼梯",
                 "大门", "门厅", "通道", "拐角", "路口")


def guess_category(name: str) -> str:
    n = str(name or "")
    if any(w in n for w in ("电梯", "走廊", "过道", "玄关", "出口", "入口", "楼梯", "通道", "拐角", "路口", "门")):
        return "passage"
    if any(w in n for w in ("厨房", "客厅", "餐厅", "卧室", "书房", "卫生间", "浴室", "阳台", "饭厅", "儿童房")):
        return "room"
    if any(w in n for w in OBJECT_WORDS):
        return "object"
    return "place"


# --------------------------------------------------------------------------- floor grid

class FloorGrid:
    def __init__(self, floor: str, spec: dict[str, Any] | None = None,
                 cells: list[bytearray] | None = None):
        base = dict(FLOOR_DEFS.get(floor) or FLOOR_DEFS["apt"])
        if spec:
            base.update(spec)
        self.floor = floor
        self.label = str(base.get("label") or floor)
        self.res = float(base["res"])
        self.x0 = float(base["x0"])
        self.z0 = float(base["z0"])
        self.w = int(base["w"])
        self.h = int(base["h"])
        self.cells = cells if cells is not None else [bytearray(self.w) for _ in range(self.h)]
        self.scan_count = 0
        self._version = 0
        # transient "avoid" zones: cell index -> expiry timestamp (time.time()).
        # Filled by the supervisor when the robot gets wedged (physically blocked
        # although the map cell is FREE); A* strongly penalises these cells so
        # the next route takes a wider berth.  Never serialized.
        self.avoid: dict[int, float] = {}
        self._avoid: set[int] | None = None

    # ---- serialization
    def to_json(self) -> dict[str, Any]:
        return {
            "label": self.label, "res": self.res, "x0": self.x0, "z0": self.z0,
            "w": self.w, "h": self.h,
            "cells": ["".join(_CELL_CHARS[c] for c in row) for row in self.cells],
            "scan_count": self.scan_count,
        }

    @classmethod
    def from_json(cls, floor: str, obj: dict[str, Any]) -> "FloorGrid":
        rows = obj.get("cells") or []
        g = cls(floor, obj)
        g.scan_count = int(obj.get("scan_count") or 0)
        for iz in range(min(g.h, len(rows))):
            row = rows[iz]
            for ix in range(min(g.w, len(row))):
                g.cells[iz][ix] = _CHAR_CELLS.get(row[ix], UNKNOWN)
        return g

    # ---- indexing
    def _idx(self, x: float, z: float) -> tuple[int, int]:
        ix = int(math.floor((float(x) - self.x0) / self.res))
        iz = int(math.floor((float(z) - self.z0) / self.res))
        if ix < 0 or iz < 0 or ix >= self.w or iz >= self.h:
            return None, None
        return ix, iz

    def cell_center(self, ix: int, iz: int) -> tuple[float, float]:
        return (self.x0 + (ix + 0.5) * self.res, self.z0 + (iz + 0.5) * self.res)

    def cell_at(self, x: float, z: float) -> int:
        ix, iz = self._idx(x, z)
        if ix is None:
            return UNKNOWN
        return self.cells[iz][ix]

    # ---- scan integration
    def _trace_ray(self, x: float, z: float, yaw_rad: float, adeg: float,
                   r: float, max_range: float, step: float = 0.05) -> int:
        hit = r < (float(max_range) - 0.05)
        r_free = max(0.0, (r - 0.17) if hit else (min(r, float(max_range)) - 0.08))
        a = float(yaw_rad) + math.radians(float(adeg))
        sx, sz = math.sin(a), math.cos(a)
        steps = int(r_free / step)
        cells = self.cells
        for k in range(1, steps + 1):
            d = k * step
            ix, iz = self._idx(x + sx * d, z + sz * d)
            if ix is None:
                continue
            if cells[iz][ix] == UNKNOWN:
                cells[iz][ix] = FREE
        if hit:
            ix, iz = self._idx(x + sx * (r - 0.03), z + sz * (r - 0.03))
            if ix is not None:
                # never wall-in the cell the robot itself stands in
                ox, oz = self._idx(x, z)
                if (ix, iz) != (ox, oz):
                    cells[iz][ix] = OCC
        return 1

    def integrate(self, x: float, z: float, yaw_rad: float,
                  angles_deg: Iterable[float], ranges: Iterable[float],
                  max_range: float = 6.0) -> int:
        """Add one 360° lidar sweep as free/occupied cells.

        Adjacent rays are bridged with interpolated sub-rays (up to the shorter
        of the two ranges) so the free region is a contiguous area instead of a
        fan of thin spokes — otherwise every wedge between rays looks like
        unexplored space (false frontiers) once the range grows.
        """
        n = 0
        rays: list[tuple[float, float]] = []
        for adeg, r in zip(angles_deg, ranges):
            try:
                r = float(r)
            except Exception:
                continue
            if r <= 0.02:
                continue
            rays.append((float(adeg), r))
            n += self._trace_ray(x, z, yaw_rad, float(adeg), r, max_range)
        if len(rays) >= 2:
            rays.sort(key=lambda t: t[0])
            pairs = [(rays[i], rays[i + 1]) for i in range(len(rays) - 1)]
            pairs.append((rays[-1], (rays[0][0] + 360.0, rays[0][1])))
            for (a1, r1), (a2, r2) in pairs:
                gap = a2 - a1
                if gap <= 0.05 or gap > 60.0:
                    continue
                rm = min(r1, r2, float(max_range))
                lat = math.radians(min(gap, 30.0)) * rm
                if lat <= 0.07:
                    continue
                k = min(24, int(math.ceil(lat / 0.07)))
                for j in range(1, k):
                    self._trace_ray(x, z, yaw_rad, a1 + gap * j / float(k), rm, max_range)
        self.scan_count += 1
        self._version += 1
        return n

    # ---- stats
    def stats(self) -> dict[str, Any]:
        free = occ = unk = 0
        for row in self.cells:
            free += row.count(FREE)
            occ += row.count(OCC)
            unk += row.count(UNKNOWN)
        area = (free + occ) * self.res * self.res
        return {
            "free_cells": free, "occ_cells": occ, "unknown_cells": unk,
            "free_m2": round(free * self.res * self.res, 2),
            "occ_m2": round(occ * self.res * self.res, 2),
            "explored_m2": round(area, 2),
            "total_m2": round(self.w * self.h * self.res * self.res, 2),
            "scan_count": self.scan_count,
        }

    # ---- clearance (distance to nearest occupied cell, capped at 6 cells)
    def clearance(self) -> list[bytearray]:
        cached = getattr(self, "_clear_cache", None)
        if cached is not None and getattr(self, "_clear_ver", None) == self._version:
            return cached
        h, w = self.h, self.w
        dist = [bytearray([255]) * w for _ in range(h)]
        dq: list[tuple[int, int]] = []
        cells = self.cells
        for iz in range(h):
            row = cells[iz]
            drow = dist[iz]
            for ix in range(w):
                if row[ix] == OCC:
                    drow[ix] = 0
                    dq.append((ix, iz))
        head = 0
        while head < len(dq):
            ix, iz = dq[head]
            head += 1
            d = dist[iz][ix]
            if d >= 6:
                continue
            nd = d + 1
            for jx, jz in ((ix + 1, iz), (ix - 1, iz), (ix, iz + 1), (ix, iz - 1)):
                if 0 <= jx < w and 0 <= jz < h and dist[jz][jx] > nd:
                    dist[jz][jx] = nd
                    dq.append((jx, jz))
        self._clear_cache = dist
        self._clear_ver = self._version
        return dist

    # ---- A*
    def _snap(self, ix: int, iz: int, radius: int = 14) -> tuple[int, int] | None:
        """Nearest walkable (FREE) cell within `radius` cells; None if none."""
        if 0 <= ix < self.w and 0 <= iz < self.h and self.cells[iz][ix] == FREE:
            return ix, iz
        best = None
        best_cost = 1e9
        for dz in range(-radius, radius + 1):
            for dx in range(-radius, radius + 1):
                jx, jz = ix + dx, iz + dz
                if not (0 <= jx < self.w and 0 <= jz < self.h):
                    continue
                if self.cells[jz][jx] != FREE:
                    continue
                d = math.hypot(dx, dz)
                if d > radius:
                    continue
                if d < best_cost:
                    best_cost = d
                    best = (jx, jz)
        return best

    def path_min_clear(self, path: list[tuple[float, float]], clear: list[bytearray],
                       trim_start: float = 0.15, trim_end: float = 0.25) -> int:
        """Lowest obstacle clearance (cells) along a polyline, trimmed at both ends."""
        total = sum(math.hypot(path[i + 1][0] - path[i][0], path[i + 1][1] - path[i][1])
                    for i in range(len(path) - 1))
        done = 0.0
        mc = 6
        for i in range(len(path) - 1):
            ax, az = path[i]
            bx, bz = path[i + 1]
            L = math.hypot(bx - ax, bz - az)
            if L < 1e-9:
                continue
            for k in range(int(L / 0.08) + 1):
                d = done + L * k / max(1, int(L / 0.08))
                if d < trim_start or d > total - trim_end:
                    continue
                t = k / max(1, int(L / 0.08))
                ix, iz = self._idx(ax + (bx - ax) * t, az + (bz - az) * t)
                if ix is None:
                    return 0
                if self.cells[iz][ix] == OCC:
                    return 0
                mc = min(mc, clear[iz][ix])
            done += L
        return mc

    def astar(self, start_xy: tuple[float, float], goal_xy: tuple[float, float],
              max_expand: int = 40000, unknown_cost: float = 3.0,
              min_clear: int = 4) -> list[tuple[float, float]] | None:
        """A* over the occupancy grid; cells closer than `min_clear` cells
        (0.1 m each) to an obstacle are avoided.  The chassis radius is 0.33 m
        and low floor pickables block at R_COLL + blockR from their centre, so
        an OCC cell (at the obstacle surface) must stay >= 4 cells (0.4 m)
        away for the route to be physically walkable; clearance 3 still lets
        the robot graze furniture and get wedged.  If no path exists at 4 the
        margin relaxes step by step (4 → 3 → 2 → 1) to get out of tight spots
        the robot is already standing in."""
        six, siz = self._idx(*start_xy)
        gix, giz = self._idx(*goal_xy)
        s = self._snap(six, siz, 10) if six is not None and siz is not None else None
        g = self._snap(gix, giz, 16) if gix is not None and giz is not None else None
        if s is None or g is None:
            return None
        clear = self.clearance()
        if self.cells[g[1]][g[0]] == OCC:
            return None
        now = time.time()
        avoid = {ci for ci, exp in self.avoid.items() if exp > now}
        self._avoid = avoid or None
        try:
            for mc in range(max(1, min_clear), 0, -1):
                path = self._astar_core(s, g, start_xy, goal_xy, clear,
                                        unknown_cost, mc, max_expand, avoid=avoid)
                if path:
                    self.last_route_min_clear = mc
                    return path
            return None
        finally:
            self._avoid = None

    def _astar_core(self, s: tuple[int, int], g: tuple[int, int],
                    start_xy: tuple[float, float], goal_xy: tuple[float, float],
                    clear: list[bytearray], unknown_cost: float, min_clear: int,
                    max_expand: int = 40000,
                    avoid: set[int] | None = None) -> list[tuple[float, float]] | None:
        w, h = self.w, self.h
        cells = self.cells
        avoid = avoid or ()

        def cell_cost(ix: int, iz: int) -> float:
            cl = clear[iz][ix]
            base = 1.0
            # prefer walking down the middle of corridors / away from furniture
            if cl <= 4:
                base *= 1.0 + (5 - cl) * 0.8
            if iz * w + ix in avoid:
                base *= 25.0        # recent wedge spot → take a wider berth
            return base

        openh: list[tuple[float, int, int]] = []
        gscore: dict[int, float] = {}
        parent: dict[int, int] = {}
        sidx = s[1] * w + s[0]
        gidx = g[1] * w + g[0]
        gscore[sidx] = 0.0
        heapq.heappush(openh, (0.0, sidx, 0))
        came: dict[int, int] = {}
        found = False
        expansions = 0
        while openh:
            f, cur, _ = heapq.heappop(openh)
            if cur in came:
                continue
            came[cur] = parent.get(cur, -1)
            if cur == gidx:
                found = True
                break
            expansions += 1
            if expansions > max_expand:
                break
            cx, cz = cur % w, cur // w
            for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (1, -1), (-1, 1), (-1, -1)):
                nx, nz = cx + dx, cz + dz
                if nx < 0 or nz < 0 or nx >= w or nz >= h:
                    continue
                # never route through unexplored (UNKNOWN) cells: a path that
                # crosses unknown space is a path through walls/occluded areas
                if cells[nz][nx] != FREE:
                    continue
                if clear[nz][nx] < min_clear and (nx, nz) != g and (nx, nz) != s:
                    continue
                if dx and dz and (cells[cz][nx] == OCC or cells[nz][cx] == OCC):
                    continue  # no corner cutting
                nidx = nz * w + nx
                if nidx in came:
                    continue
                step_len = 1.41421 if (dx and dz) else 1.0
                cost = gscore[cur] + step_len * cell_cost(nx, nz)
                if cost < gscore.get(nidx, 1e18):
                    gscore[nidx] = cost
                    parent[nidx] = cur
                    hh = math.hypot(nx - g[0], nz - g[1])
                    heapq.heappush(openh, (cost + hh, nidx, 0))
                    if len(came) > 30000:
                        break
        if not found:
            return None
        path_idx: list[int] = []
        cur = gidx
        while cur != -1:
            path_idx.append(cur)
            cur = parent.get(cur, -1)
            if len(path_idx) > 4000:
                break
        path_idx.reverse()
        pts: list[tuple[float, float]] = [(float(start_xy[0]), float(start_xy[1]))]
        for ci in path_idx:
            pts.append(self.cell_center(ci % w, ci // w))
        pts.append((float(goal_xy[0]), float(goal_xy[1])))
        # string-pulling: replace grid staircases by straight walkable lines with clearance
        pts = self._string_pull(pts, clear, min_clear=max(2, min_clear))
        return simplify_path(pts, min_turn_deg=12.0, min_seg=0.25)

    def _seg_ok(self, a: tuple[float, float], b: tuple[float, float],
                clear: list[bytearray], min_clear: int = 2) -> bool:
        dist = math.hypot(b[0] - a[0], b[1] - a[1])
        steps = max(1, int(dist / 0.08))
        avoid = getattr(self, "_avoid", None)
        for k in range(1, steps):
            t = k / float(steps)
            ix, iz = self._idx(a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)
            if ix is None:
                return False
            if self.cells[iz][ix] != FREE:
                return False
            if clear[iz][ix] < min_clear:
                return False
            # never straighten a segment across a recent wedge spot (the first
            # 0.35 m from the start are exempt: the robot may be standing in it)
            if avoid and dist * t > 0.35 and (iz * self.w + ix) in avoid:
                return False
        return True

    def _string_pull(self, pts: list[tuple[float, float]], clear: list[bytearray],
                     min_clear: int = 2) -> list[tuple[float, float]]:
        if len(pts) <= 2:
            return list(pts)
        out = [pts[0]]
        i = 0
        n = len(pts)
        while i < n - 1:
            picked = None
            for j in range(n - 1, i + 1, -1):
                if self._seg_ok(pts[i], pts[j], clear, min_clear):
                    picked = j
                    break
            if picked is None:
                # fall back to a lower clearance requirement for tight doorways
                for j in range(min(n - 1, i + 8), i, -1):
                    if self._seg_ok(pts[i], pts[j], clear, max(1, min_clear - 1)):
                        picked = j
                        break
            if picked is None:
                picked = i + 1
            out.append(pts[picked])
            i = picked
        return out

    # ---- ASCII render
    def ascii_map(self, cell: float = 0.4, robot: tuple[float, float, float] | None = None,
                  window: tuple[float, float, float, float] | None = None,
                  crop_pad: float | None = None) -> str:
        """Row 0 = min z (north) on top, columns = x increasing (west → east).

        crop_pad: crop the map to the explored bounding box grown by this many
        metres (keeps the prompt short; unknown space is still rendered as ``?``).
        """
        k = max(1, int(round(float(cell) / self.res)))
        if window is not None:
            wx0, wz0, wx1, wz1 = window
            ix0 = max(0, int((wx0 - self.x0) / self.res))
            ix1 = min(self.w, int(math.ceil((wx1 - self.x0) / self.res)))
            iz0 = max(0, int((wz0 - self.z0) / self.res))
            iz1 = min(self.h, int(math.ceil((wz1 - self.z0) / self.res)))
        elif crop_pad is not None:
            minx = minz = 10 ** 9
            maxx = maxz = -1
            for iz in range(self.h):
                row = self.cells[iz]
                for ix in range(self.w):
                    if row[ix] != UNKNOWN:
                        if ix < minx:
                            minx = ix
                        if ix > maxx:
                            maxx = ix
                        if iz < minz:
                            minz = iz
                        if iz > maxz:
                            maxz = iz
            if robot is not None:
                rx0, rz0 = self._idx(robot[0], robot[1])
                minx, maxx = min(minx, rx0), max(maxx, rx0)
                minz, maxz = min(minz, rz0), max(maxz, rz0)
            if maxx < 0:
                return "(尚未扫描到任何区域)"
            pad = int(round(float(crop_pad) / self.res))
            ix0 = max(0, minx - pad - (minx % k))
            ix1 = min(self.w, maxx + pad + 1)
            iz0 = max(0, minz - pad - (minz % k))
            iz1 = min(self.h, maxz + pad + 1)
            # snap to the cell grid so blocks stay aligned with full-map rendering
            ix0 -= ix0 % k
            iz0 -= iz0 % k
        else:
            ix0, iz0, ix1, iz1 = 0, 0, self.w, self.h
        rx = rz = None
        if robot is not None:
            rx, rz = self._idx(robot[0], robot[1])
        lines: list[str] = []
        for bz in range(iz0, iz1, k):
            chars: list[str] = []
            for bx in range(ix0, ix1, k):
                free = occ = unk = 0
                for jz in range(bz, min(bz + k, iz1)):
                    row = self.cells[jz]
                    for jx in range(bx, min(bx + k, ix1)):
                        c = row[jx]
                        if c == FREE:
                            free += 1
                        elif c == OCC:
                            occ += 1
                        else:
                            unk += 1
                total = max(1, free + occ + unk)
                ch = "?"
                if occ >= 3 and occ >= free * 0.45:
                    ch = "#"
                elif free >= 2 and occ <= max(2, free // 2):
                    ch = "."
                elif occ >= 2 and occ > free:
                    ch = "#"
                elif free >= 1 and occ < 2:
                    ch = "."
                elif occ >= 1 and free == 0 and unk <= 1:
                    ch = "#"
                chars.append(ch)
            line = "".join(chars)
            if rx is not None and rz is not None and bz <= rz < bz + k:
                col = int((rx - ix0) / k)
                if 0 <= col < len(line):
                    line = line[:col] + "@" + line[col + 1:]
            lines.append(line)
        return "\n".join(lines)


def simplify_path(pts: list[tuple[float, float]], min_turn_deg: float = 12.0,
                  min_seg: float = 0.25) -> list[tuple[float, float]]:
    """Keep endpoints and only the points where the heading changes materially."""
    if len(pts) <= 2:
        return list(pts)
    out: list[tuple[float, float]] = [pts[0]]
    for i in range(1, len(pts) - 1):
        ax, az = pts[i][0] - out[-1][0], pts[i][1] - out[-1][1]
        bx, bz = pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1]
        la, lb = math.hypot(ax, az), math.hypot(bx, bz)
        if la < 1e-6 or lb < 1e-6:
            continue
        ang_a = math.degrees(math.atan2(ax, az))
        ang_b = math.degrees(math.atan2(bx, bz))
        turn = abs(wrap_deg(ang_b - ang_a))
        if turn >= min_turn_deg and la >= min_seg:
            out.append(pts[i])
    out.append(pts[-1])
    return out


# --------------------------------------------------------------------------- HomeMap

class HomeMap:
    def __init__(self, data: dict[str, Any] | None = None, path: str | None = None):
        self.path = path
        data = data or {}
        self.version = 2
        self.floors: dict[str, FloorGrid] = {}
        floors = data.get("floors") or {}
        for fname in FLOOR_DEFS:
            if fname in floors and isinstance(floors[fname], dict) and floors[fname].get("cells"):
                self.floors[fname] = FloorGrid.from_json(fname, floors[fname])
            else:
                self.floors[fname] = FloorGrid(fname)
        self.landmarks: list[dict[str, Any]] = [dict(l) for l in (data.get("landmarks") or []) if isinstance(l, dict)]
        self.places: list[dict[str, Any]] = [dict(p) for p in (data.get("places") or []) if isinstance(p, dict)]
        self.edges: list[dict[str, Any]] = [dict(e) for e in (data.get("edges") or []) if isinstance(e, dict)]
        self.trajectory: list[dict[str, Any]] = [dict(t) for t in (data.get("trajectory") or []) if isinstance(t, dict)]
        self.meta: dict[str, Any] = dict(data.get("exploration") or {})
        self.meta.setdefault("scans_integrated", 0)
        self.meta.setdefault("total_travelled_m", 0.0)
        self.meta.setdefault("max_step_seen", 0)
        self._created = time.time()
        for g in self.floors.values():
            if g.scan_count:
                self.meta["scans_integrated"] = max(int(self.meta.get("scans_integrated") or 0),
                                                    sum(x.scan_count for x in self.floors.values()))
        self.updated_at = str(data.get("updated_at") or "")
        self.last_frontier_hint: dict[str, Any] | None = None

    # ---- persistence
    @classmethod
    def load(cls, path: str) -> "HomeMap":
        if path and os.path.exists(path):
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            obj = cls(data, path=path)
            return obj
        return cls(None, path=path)

    def to_json(self) -> dict[str, Any]:
        return {
            "version": self.version,
            "updated_at": self.updated_at or time.strftime("%Y-%m-%d %H:%M:%S"),
            "cell_res": 0.10,
            "floors": {k: g.to_json() for k, g in self.floors.items()},
            "landmarks": self.landmarks,
            "places": self.places,
            "edges": self.edges,
            "trajectory": self.trajectory,
            "exploration": self.meta,
        }

    def save(self, path: str | None = None) -> str:
        target = path or self.path
        if not target:
            raise ValueError("no path for HomeMap.save()")
        self.updated_at = time.strftime("%Y-%m-%d %H:%M:%S")
        os.makedirs(os.path.dirname(os.path.abspath(target)), exist_ok=True)
        tmp = target + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.to_json(), f, ensure_ascii=False, separators=(",", ":"))
        os.replace(tmp, target)
        self.path = target
        return target

    def grid(self, floor: Any) -> FloorGrid:
        return self.floors[norm_floor(floor)]

    # ---- observation (lidar + odometry)
    def observe(self, pose: dict[str, Any], scan: dict[str, Any] | None = None,
                step: int | None = None, travel_guard: bool = True) -> None:
        floor = norm_floor(pose.get("floor") or scan.get("level") if scan else pose.get("floor"))
        x = float(pose["x"])
        z = float(pose["z"])
        yaw_deg = float(pose.get("yawDeg") if pose.get("yawDeg") is not None else pose.get("yaw", 0.0))
        g = self.grid(floor)
        if scan and scan.get("ranges"):
            try:
                g.integrate(x, z, float(scan.get("yaw", 0.0)),
                            scan.get("angles") or [], scan.get("ranges") or [],
                            float(scan.get("maxRange") or 6.0))
                self.meta["scans_integrated"] = int(self.meta.get("scans_integrated") or 0) + 1
            except Exception:
                pass
        if step is not None:
            self.meta["max_step_seen"] = max(int(self.meta.get("max_step_seen") or 0), int(step))
        self._add_trajectory(floor, x, z, yaw_deg, step, travel_guard)
        self._add_place(floor, x, z, step)

    def _add_trajectory(self, floor: str, x: float, z: float, yaw_deg: float,
                        step: int | None, travel_guard: bool) -> None:
        traj = self.trajectory
        moved = 0.0
        if traj:
            last = traj[-1]
            if last.get("floor") == floor:
                moved = math.hypot(x - float(last["x"]), z - float(last["z"]))
                if moved < 0.15 and len(traj) > 0:
                    last["yaw"] = round(yaw_deg, 1)
                    if step is not None:
                        last["step"] = step
                    return
                if move_ok(moved):
                    self.meta["total_travelled_m"] = round(float(self.meta.get("total_travelled_m") or 0.0) + moved, 2)
        traj.append({"t": round(time.time(), 1), "step": step, "floor": floor,
                     "x": round(x, 3), "z": round(z, 3), "yaw": round(yaw_deg, 1)})
        if len(traj) > 900:
            # thin oldest half, keep recent detail
            keep = traj[:60] + traj[60::2]
            self.trajectory = keep[-900:]

    def _add_place(self, floor: str, x: float, z: float, step: int | None) -> None:
        places = [p for p in self.places if p.get("floor") == floor]
        last = self.places[-1] if self.places else None
        if last and last.get("floor") == floor and math.hypot(x - last["x"], z - last["z"]) < 0.9:
            last["visits"] = int(last.get("visits") or 1)
            return
        if len(self.places) >= 90:
            return
        pid = "p_%03d" % (len(self.places) + 1)
        node = {"id": pid, "floor": floor, "x": round(x, 2), "z": round(z, 2),
                "name": "", "visits": 1, "first_step": step}
        self.places.append(node)
        # trail edge to previous node on the same floor
        if last and last.get("floor") == floor:
            dist = round(math.hypot(x - last["x"], z - last["z"]), 2)
            if dist <= 12.0:
                self._add_edge(last["id"], pid, floor, dist, "trail")
        # short free-space hops to other nearby nodes
        g = self.grid(floor)
        for p in places:
            if p["id"] == pid:
                continue
            dist = math.hypot(x - p["x"], z - p["z"])
            if 0.9 <= dist <= 1.6 and not any(
                    (e.get("a") == p["id"] and e.get("b") == pid) or (e.get("a") == pid and e.get("b") == p["id"])
                    for e in self.edges):
                if line_clear(g, p["x"], p["z"], x, z):
                    self._add_edge(p["id"], pid, floor, round(dist, 2), "hop")

    def _add_edge(self, a: str, b: str, floor: str, dist: float, kind: str) -> None:
        for e in self.edges:
            if e.get("floor") == floor and ((e.get("a") == a and e.get("b") == b) or (e.get("a") == b and e.get("b") == a)):
                return
        self.edges.append({"a": a, "b": b, "floor": floor, "dist": dist, "kind": kind})
        if len(self.edges) > 260:
            self.edges = [e for e in self.edges if e.get("kind") != "hop"][-260:]

    # ---- landmarks
    def note_landmark(self, name: str, floor: Any, x: float, z: float,
                      yaw_deg: float | None = None, desc: str = "",
                      source: str = "model_vision", confidence: float = 0.8,
                      step: int | None = None, category: str | None = None,
                      aliases: list[str] | None = None) -> dict[str, Any]:
        nm = re.sub(r"\s+", "", str(name or ""))[:24]
        if not nm:
            raise ValueError("empty landmark name")
        fl = norm_floor(floor)
        now = time.strftime("%Y-%m-%d %H:%M:%S")
        existing = self.find_landmark(nm, floor=fl, exact=True)
        if existing is not None:
            d = math.hypot(float(existing["x"]) - x, float(existing["z"]) - z)
            existing["last_seen"] = now
            existing["observations"] = int(existing.get("observations") or 1) + 1
            if step is not None:
                refs = existing.setdefault("steps", [])
                if step not in refs:
                    refs.append(step)
                    existing["steps"] = refs[-12:]
            if d <= 1.2:
                n = int(existing["observations"])
                existing["x"] = round((float(existing["x"]) * (n - 1) + x) / n, 3)
                existing["z"] = round((float(existing["z"]) * (n - 1) + z) / n, 3)
                existing["position_spread_m"] = round(max(float(existing.get("position_spread_m") or 0.0), d), 2)
            else:
                # seen from a new spot: the latest observation wins, keep a short trail
                trail = existing.setdefault("moved_trail", [])
                trail.append({"x": existing["x"], "z": existing["z"]})
                existing["moved_trail"] = trail[-4:]
                existing["x"], existing["z"] = round(float(x), 3), round(float(z), 3)
            if yaw_deg is not None and not existing.get("yaw"):
                existing["yaw"] = round(float(yaw_deg), 1)
            if desc and desc not in str(existing.get("desc") or ""):
                existing["desc"] = (str(existing.get("desc") or "") + "；" + desc).strip("；")[:120]
            existing["confidence"] = round(max(float(existing.get("confidence") or 0.0), float(confidence)), 2)
            return existing
        lid = "lm_%03d" % (len(self.landmarks) + 1)
        lm: dict[str, Any] = {
            "id": lid, "name": nm, "aliases": list(aliases or []),
            "category": category or guess_category(nm), "floor": fl,
            "x": round(float(x), 3), "z": round(float(z), 3),
            "yaw": (round(float(yaw_deg), 1) if yaw_deg is not None else None),
            "desc": desc[:120], "confidence": round(float(confidence), 2),
            "source": source, "first_seen": now, "last_seen": now, "observations": 1,
            "steps": ([step] if step is not None else []),
            "place": self._nearest_place_id(fl, x, z),
        }
        self.landmarks.append(lm)
        return lm

    def _nearest_place_id(self, floor: str, x: float, z: float) -> str | None:
        best, bd = None, 9e9
        for p in self.places:
            if p.get("floor") != floor:
                continue
            d = math.hypot(float(p["x"]) - x, float(p["z"]) - z)
            if d < bd:
                best, bd = p["id"], d
        return best if bd <= 2.5 else None

    def find_landmark(self, query: str, floor: Any = None, exact: bool = False) -> dict[str, Any] | None:
        q = re.sub(r"\s+", "", str(query or ""))
        if not q:
            return None
        ql = q.lower()
        fl = norm_floor(floor) if floor else None
        pool = [l for l in self.landmarks if fl is None or l.get("floor") == fl]
        if exact:
            for l in pool:
                if l["name"] == q or ql == str(l["name"]).lower():
                    return l
                if any(q == str(a) or ql == str(a).lower() for a in (l.get("aliases") or [])):
                    return l
            return None
        # scored fuzzy match: exact name > containment > char overlap
        best, best_score = None, 0.0
        for l in pool:
            names = [l["name"]] + list(l.get("aliases") or [])
            for nm in names:
                n = re.sub(r"\s+", "", str(nm)).lower()
                if not n:
                    continue
                score = 0.0
                if ql == n:
                    score = 100.0
                elif ql in n:
                    score = 60.0 + len(ql) / max(1, len(n)) * 10
                elif n in ql:
                    score = 55.0 + len(n) / max(1, len(ql)) * 10
                else:
                    common = sum(1 for ch in set(ql) if ch in n)
                    if common >= 2 and common >= 0.6 * min(len(set(ql)), len(set(n))):
                        score = 20.0 + common * 5
                if score > best_score:
                    best_score, best = score, l
        return best if best_score >= 20.0 else None

    def landmark_line(self, lm: dict[str, Any], pose: dict[str, Any] | None = None) -> str:
        fl = self.floors.get(lm.get("floor") or "apt")
        flabel = fl.label if fl else str(lm.get("floor"))
        desc = str(lm.get("desc") or "")
        line = "「%s」(%s) %s: %s" % (lm["name"], flabel, (round(lm["x"], 2), round(lm["z"], 2)),
                                       desc or lm.get("category") or "地标")
        if pose is not None and norm_floor(pose.get("floor")) == norm_floor(lm.get("floor")):
            dist, rel = bearing_deg(pose, lm["x"], lm["z"])
            line = "%.1fm %s %s" % (dist, relative_word(rel), line)
        return line

    # ---- transient wedge-avoidance zones
    def add_avoid(self, floor: Any, x: float, z: float, radius: float = 0.42,
                  ttl: float = 45.0) -> int:
        """Penalise a disc around (x, z) for the next `ttl` seconds.

        Called by the supervisor when the robot is physically blocked although
        the map cell is FREE (0.1 m grid quantisation / chassis margin).  A*
        takes a wider berth next time; nothing is persisted to JSON.
        """
        g = self.grid(norm_floor(floor))
        now = time.time()
        exp = now + max(1.0, float(ttl))
        n = 0
        r = max(0.1, float(radius))
        ix0, iz0 = g._idx(x, z)
        if ix0 is None or iz0 is None:
            return 0
        k = int(math.ceil(r / g.res))
        for dz in range(-k, k + 1):
            for dx in range(-k, k + 1):
                if math.hypot(dx, dz) * g.res > r + 1e-6:
                    continue
                jx, jz = ix0 + dx, iz0 + dz
                if 0 <= jx < g.w and 0 <= jz < g.h:
                    g.avoid[jz * g.w + jx] = exp
                    n += 1
        return n

    # ---- routing
    def route(self, pose: dict[str, Any], target: dict[str, Any] | str | tuple[float, float],
              floor: Any = None, max_segments: int = 7) -> dict[str, Any]:
        """A* over the free-space grid → turn-by-turn Chinese route hint."""
        if isinstance(target, dict):
            tx, tz = float(target["x"]), float(target["z"])
            tfloor = norm_floor(target.get("floor") or pose.get("floor"))
            tname = str(target.get("name") or "目标")
        elif isinstance(target, (tuple, list)):
            tx, tz = float(target[0]), float(target[1])
            tfloor = norm_floor(floor or pose.get("floor"))
            tname = "目标点"
        else:
            lm = self.find_landmark(str(target), floor=floor or pose.get("floor"))
            if lm is None:
                # maybe on the other floor
                lm = self.find_landmark(str(target))
            if lm is None:
                return {"name": str(target), "found": False, "text": "尚无「%s」的地标记忆" % target}
            tx, tz = float(lm["x"]), float(lm["z"])
            tfloor = norm_floor(lm.get("floor") or pose.get("floor"))
            tname = str(lm["name"])
        pfloor = norm_floor(pose.get("floor"))
        dist_straight, rel = bearing_deg(pose, tx, tz)
        if pfloor != tfloor:
            fl = self.floors.get(tfloor)
            flabel = fl.label if fl else tfloor
            return {"name": tname, "found": True, "same_floor": False, "distance_m": round(dist_straight, 1),
                    "text": "「%s」在%s，不在当前楼层（当前位置 %s）；需先乘电梯/走楼梯换层" % (
                        tname, flabel, self.floors[pfloor].label)}
        g = self.grid(pfloor)
        # target cell may be inside a furniture collider (e.g. bin): A* snaps to the nearest walkable cell
        goal = (tx, tz)
        path = g.astar((float(pose["x"]), float(pose["z"])), goal)
        if not path:
            return {"name": tname, "found": True, "same_floor": True, "routable": False,
                    "distance_m": round(dist_straight, 1),
                    "text": "「%s」直线距离 %.1fm（%s），但地图上没有可通行路径（区域未探索或被挡）" % (
                        tname, dist_straight, relative_word(rel))}
        legs = path_to_legs(path)
        total = sum(l["len"] for l in legs)
        # annotate landmarks passed on the way (excluding the target itself)
        passed: list[str] = []
        for lm in self.landmarks:
            if lm is target or lm.get("floor") != pfloor or lm.get("name") == tname:
                continue
            for i in range(len(path) - 1):
                if point_seg_dist(float(lm["x"]), float(lm["z"]), path[i], path[i + 1]) <= 0.55:
                    if lm["name"] not in passed:
                        passed.append(lm["name"])
                    break
        parts = legs_hint(legs, pose, max_segments=max_segments)
        text = "约%.1fm：%s" % (total, parts)
        if passed:
            text += "（途经：%s）" % "、".join(passed[:4])
        return {"name": tname, "found": True, "same_floor": True, "routable": True,
                "distance_m": round(total, 1), "straight_m": round(dist_straight, 1),
                "legs": legs, "path": path, "passed": passed, "text": text}

    # ---- frontier exploration (spatial-memory driven exploration suggestion)
    def mark_frontier_done(self, x: float, z: float) -> None:
        """Remember that the robot reached the hinted frontier (don't hint it again)."""
        done = self.meta.setdefault("frontier_done", [])
        if not any(math.hypot(float(b[0]) - x, float(b[1]) - z) < 0.5 for b in done):
            done.append([round(float(x), 2), round(float(z), 2)])
            if len(done) > 80:
                del done[:20]

    FRONTIER_SIZE_W = 0.05   # ranking bonus per sqrt(unexplored component size, cells)

    def frontier_route(self, pose: dict[str, Any], max_segments: int = 4,
                       prefer_target: tuple[float, float] | None = None) -> dict[str, Any]:
        """Route hint to the nearest *unexplored frontier* of the current floor.

        A frontier is a free cell touching a genuinely unexplored region: an
        UNKNOWN cell with >= 17 of its 5x5 neighbours UNKNOWN ("deep unknown").
        Thin '?' slivers (ray gaps, furniture edges) do not pass that test, so
        the hint keeps pointing at real unexplored space.  Frontier cells need
        >= 0.3 m clearance from obstacles so the corners of already-mapped
        furniture do not look like unexplored space.  Frontiers the robot
        already reached (``meta.frontier_done``) are skipped, so exploration
        keeps moving on.

        Candidates are ranked by ``distance - FRONTIER_SIZE_W * sqrt(component
        size)``: closer is better, but a frontier that opens onto a *large*
        unexplored region beats a small pocket of almost-equal distance (this
        is what sends the robot down a long corridor towards the kitchen
        instead of into the nook next to it).  ``prefer_target`` keeps the
        previously hinted frontier (sticky target) while it is still a valid
        candidate, so consecutive briefs do not zig-zag between two frontiers.
        """
        floor = norm_floor(pose.get("floor"))
        g = self.grid(floor)
        cells, w, h = g.cells, g.w, g.h
        UNK, FR = UNKNOWN, FREE
        deep: set[tuple[int, int]] = set()
        for iz in range(2, h - 2):
            row = cells[iz]
            for ix in range(2, w - 2):
                if row[ix] != UNK:
                    continue
                cnt = 0
                for dz in (-2, -1, 0, 1, 2):
                    r2 = cells[iz + dz]
                    for dx in (-2, -1, 0, 1, 2):
                        if r2[ix + dx] == UNK:
                            cnt += 1
                if cnt >= 17:
                    deep.add((ix, iz))
        if not deep:
            self.last_frontier_hint = None
            return {"found": False, "text": "本层已无明显未探索区域"}
        # connected components of deep-unknown space (8-neighbour flood fill)
        comp: dict[tuple[int, int], tuple[int, int]] = {}
        sizes: dict[tuple[int, int], int] = {}
        for cell in deep:
            if cell in comp:
                continue
            stack = [cell]
            comp[cell] = cell
            n = 0
            while stack:
                cx0, cz0 = stack.pop()
                n += 1
                for ddx in (-1, 0, 1):
                    for ddz in (-1, 0, 1):
                        nb = (cx0 + ddx, cz0 + ddz)
                        if nb in deep and nb not in comp:
                            comp[nb] = cell
                            stack.append(nb)
            sizes[cell] = n
        clear = g.clearance()
        done = self.meta.get("frontier_done") or []
        seen: dict[tuple[int, int], tuple[float, float, int, int]] = {}
        for (ix, iz) in deep:
            sz = sizes[comp[(ix, iz)]]
            for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                jx, jz = ix + dx, iz + dz
                if not (0 <= jx < w and 0 <= jz < h):
                    continue
                if cells[jz][jx] != FR or clear[jz][jx] < 3:
                    continue
                key = (jx // 5, jz // 5)          # 0.5 m clusters
                cl = clear[jz][jx]
                cur = seen.get(key)
                if cur is None or sz > cur[3] or (sz == cur[3] and cl > cur[2]):
                    cx, cz = g.cell_center(jx, jz)
                    seen[key] = (cx, cz, cl, sz)
        px, pz = float(pose["x"]), float(pose["z"])
        cands: list[tuple[float, float, float, float, int]] = []
        sticky: tuple[float, float, float, float, int] | None = None
        for (cx, cz, _cl, sz) in seen.values():
            if any(math.hypot(cx - float(b[0]), cz - float(b[1])) < 0.8 for b in done):
                continue
            d = math.hypot(cx - px, cz - pz)
            if d < 0.6:
                continue
            score = d - self.FRONTIER_SIZE_W * math.sqrt(float(sz))
            cand = (score, d, cx, cz, sz)
            if prefer_target is not None and math.hypot(cx - float(prefer_target[0]),
                                                         cz - float(prefer_target[1])) <= 0.6:
                if sticky is None or score < sticky[0]:
                    sticky = cand
            cands.append(cand)
        cands.sort()
        if sticky is not None:
            cands = [sticky] + [c for c in cands if c is not sticky]
        fallback = None
        for _score, _d, cx, cz, _sz in cands[:14]:
            path = g.astar((px, pz), (cx, cz))
            if not path:
                continue
            legs = path_to_legs(path)
            total = sum(l["len"] for l in legs)
            if total < 0.6:
                continue
            hint = {"found": True, "distance_m": round(total, 1),
                    "target": (round(cx, 2), round(cz, 2)), "legs": legs,
                    "text": "约%.1fm：%s（去未探明区域）" % (
                        total, legs_hint(legs, pose, max_segments=max_segments))}
            if g.path_min_clear(path, clear) < 4:
                # reachable only through/near a gap the chassis might squeeze
                # through or graze (clearance 3 = 0.3 m < R_COLL 0.33 m); keep
                # it as a last resort in case every frontier is like that
                if fallback is None:
                    fallback = hint
                continue
            self.last_frontier_hint = hint
            return hint
        if fallback is not None:
            self.last_frontier_hint = fallback
            return fallback
        self.last_frontier_hint = None
        return {"found": False, "text": "附近没有可到达的未探索区域"}

    # ---- prompt brief (token-lean: every 100 prompt tokens ≈ 0.5 s prefill)
    def brief(self, pose: dict[str, Any], prop: dict[str, Any] | None = None,
              targets: list[str] | None = None, include_map: bool = True,
              include_local: bool = True, max_landmarks: int = 8,
              local_half: float = 1.5, coarse_cell: float = 0.75,
              crop_pad: float = 2.0, explore_hint: bool = False,
              prefer_frontier: tuple[float, float] | None = None) -> str:
        floor = norm_floor(pose.get("floor"))
        g = self.grid(floor)
        yaw = float(pose.get("yawDeg") or 0.0)
        x, z = float(pose["x"]), float(pose["z"])
        lines: list[str] = []
        explored_floors = [fg.label for fg in self.floors.values() if fg.stats()["free_cells"] > 40]
        lines.append("[空间记忆｜已建图：%s｜0.1m栅格]" % (
            "、".join(explored_floors) if explored_floors else "无"))
        head = "位置：%s (%.2f, %.2f) 朝向%s(%.0f°)" % (g.label, x, z, compass_word(yaw), wrap_deg(yaw))
        if prop:
            bits = ["手持：" + (str(prop["holding"]) if prop.get("holding") else "无")]
            if prop.get("gripper"):
                bits.append("夹爪：" + str(prop["gripper"]))
            if prop.get("lift") is not None:
                bits.append("升降%.2fm" % float(prop["lift"]))
            if prop.get("selected"):
                bits.append("选中" + str(prop["selected"]))
            if prop.get("radar_preview"):
                bits.append("雷达[" + str(prop["radar_preview"]) + "]")
            head += "｜" + " ".join(bits)
        lines.append(head)
        # landmarks on this floor (nearest first), then other floors
        lms_here = [l for l in self.landmarks if norm_floor(l.get("floor")) == floor]
        lms_here.sort(key=lambda l: math.hypot(float(l["x"]) - x, float(l["z"]) - z))
        if lms_here:
            lines.append("地标(方位0°=正前 +左−右；位置=note时小车站位)：")
            for lm in lms_here[:max_landmarks]:
                dist, rel = bearing_deg(pose, lm["x"], lm["z"])
                desc = str(lm.get("desc") or "")
                s = "- %.1fm %s%s 「%s」" % (
                    dist, relative_word(rel), ("%d°" % round(rel)) if abs(rel) > 20 else "",
                    lm["name"])
                if desc:
                    s += " " + desc[:24]
                lines.append(s)
            if len(lms_here) > max_landmarks:
                lines.append("(另有%d个更远地标)" % (len(lms_here) - max_landmarks))
        else:
            lines.append("本层暂无地标（看到可辨认的地点/物体就 note 名称）")
        other = [l for l in self.landmarks if norm_floor(l.get("floor")) != floor]
        if other:
            lines.append("其他楼层：" + "；".join(
                "「%s」@%s%s" % (l["name"], self.floors[norm_floor(l.get("floor"))].label,
                                (" " + str(l.get("desc") or "")[:14]) if l.get("desc") else "")
                for l in other[:3]))
        # route hints
        have_route = False
        if targets:
            hints = []
            seen = set()
            for q in targets:
                r = self.route(pose, q)
                if r.get("found") is False:
                    continue
                if r["name"] in seen:
                    continue
                seen.add(r["name"])
                hints.append("- 去「%s」：%s" % (r["name"], r["text"]))
                if len(hints) >= 3:
                    break
            if hints:
                have_route = True
                lines.append("通行建议（按记忆地图 A*）：")
                lines.extend(hints)
        if (not explore_hint) and targets and not have_route:
            # task mode with no remembered target landmark yet: keep exploring
            fr = self.frontier_route(pose)
            if fr.get("found"):
                lines.append("探索建议（目标地标还没记到，先去未探明区域找）：" + fr["text"])
        if explore_hint:
            fr = self.frontier_route(pose, prefer_target=prefer_frontier)
            if fr.get("found"):
                lines.append("探索建议（去未探明区域，按记忆地图 A*）：" + fr["text"])
            else:
                lines.append("探索建议：" + str(fr.get("text") or "附近没有未探索区域") + "；可以把已建图区域再走一遍")
        if include_map:
            st = g.stats()
            if st["free_cells"] > 20:
                lines.append("平面图 %gm/格 北↑西←东 .=可走 #=障碍 ?=未知 @=小车：" % coarse_cell)
                lines.append(g.ascii_map(cell=coarse_cell, robot=(x, z, yaw), crop_pad=crop_pad))
                if include_local:
                    lines.append("局部 %.2fm/格：" % 0.25)
                    lines.append(g.ascii_map(cell=0.25, robot=(x, z, yaw),
                                             window=(x - local_half, z - local_half,
                                                     x + local_half, z + local_half)))
            else:
                lines.append("(本层还没有激光地图)")
        st = g.stats()
        lines.append("统计：%s 已探索%.1fm² 轨迹%.1fm 地标%d 扫描%d" % (
            g.label, st["explored_m2"],
            float(self.meta.get("total_travelled_m") or 0.0), len(self.landmarks),
            int(st.get("scan_count") or 0)))
        return "\n".join(lines)

    # ---- misc
    def summary(self) -> dict[str, Any]:
        return {
            "version": self.version, "updated_at": self.updated_at,
            "floors": {k: g.stats() for k, g in self.floors.items()},
            "landmarks": [{"name": l["name"], "floor": l["floor"], "x": l["x"], "z": l["z"],
                           "category": l.get("category"), "desc": l.get("desc"),
                           "source": l.get("source"), "observations": l.get("observations"),
                           "steps": l.get("steps")} for l in self.landmarks],
            "places": len(self.places), "edges": len(self.edges),
            "trajectory_points": len(self.trajectory),
            "scans_integrated": self.meta.get("scans_integrated"),
            "total_travelled_m": self.meta.get("total_travelled_m"),
        }


# --------------------------------------------------------------------------- helpers

def move_ok(d: float) -> bool:
    return 0.0 < d <= 3.0


def line_clear(g: FloorGrid, x0: float, z0: float, x1: float, z1: float) -> bool:
    dist = math.hypot(x1 - x0, z1 - z0)
    steps = max(1, int(dist / 0.1))
    for i in range(steps + 1):
        t = i / steps
        if g.cell_at(x0 + (x1 - x0) * t, z0 + (z1 - z0) * t) == OCC:
            return False
        if i > 0 and i < steps and g.cell_at(x0 + (x1 - x0) * t, z0 + (z1 - z0) * t) == UNKNOWN:
            return False
    return True


def path_to_legs(path: list[tuple[float, float]]) -> list[dict[str, Any]]:
    legs: list[dict[str, Any]] = []
    prev_heading = None
    for i in range(len(path) - 1):
        ax, az = path[i]
        bx, bz = path[i + 1]
        dx, dz = bx - ax, bz - az
        L = math.hypot(dx, dz)
        if L < 1e-6:
            continue
        h = math.degrees(math.atan2(dx, dz))
        if legs and abs(wrap_deg(h - prev_heading)) < 8.0:
            legs[-1]["len"] += L
            legs[-1]["end"] = (round(bx, 2), round(bz, 2))
        else:
            turn = None if prev_heading is None else wrap_deg(h - prev_heading)
            legs.append({"len": L, "heading": round(h, 1), "turn": turn,
                         "start": (round(ax, 2), round(az, 2)), "end": (round(bx, 2), round(bz, 2))})
        prev_heading = h
    for l in legs:
        l["len"] = round(l["len"], 2)
        if l.get("turn") is not None:
            l["turn"] = round(l["turn"], 1)
    return legs


MS_PER_DEG = 1000.0 / 94.5      # chassis yaw rate 1.65 rad/s ≈ 94.5 °/s  → hold A/D ms
MS_PER_M = 1000.0 / 0.45        # chassis speed 0.45 m/s                  → hold W ms


def legs_hint(legs: list[dict[str, Any]], pose: dict[str, Any], max_segments: int = 4,
              ms: bool = True) -> str:
    """Turn-by-turn text *relative to the current heading*, with the equivalent
    key-hold times so a model can act on it directly (one item per step):
    `右转50°≈hold D 530 → 前进0.7m≈hold W 1560 → …`"""
    yaw = float(pose.get("yawDeg") or 0.0)
    parts: list[str] = []
    rest = 0.0
    for i, leg in enumerate(legs):
        if i >= max_segments:
            rest += float(leg["len"])
            continue
        h = float(leg["heading"])
        d = wrap_deg(h - yaw)
        seg = ""
        if abs(d) >= 20.0:
            tms = int(round(abs(d) * MS_PER_DEG / 10.0) * 10)
            seg += "%s%.0f°%s → " % ("左转" if d > 0 else "右转", abs(d),
                                     ("≈hold %s %d" % ("A" if d > 0 else "D", tms)) if ms else "")
        L = float(leg["len"])
        wms = int(round(L * MS_PER_M / 10.0) * 10)
        seg += "前进%.1fm%s" % (L, ("≈hold W %d" % wms) if ms else "")
        parts.append(seg)
        yaw = h
    if rest > 0.05:
        parts.append("再走约%.1fm" % rest)
    return " → ".join(parts)


def point_seg_dist(px: float, pz: float, a: tuple[float, float], b: tuple[float, float]) -> float:
    ax, az = a
    bx, bz = b
    dx, dz = bx - ax, bz - az
    L2 = dx * dx + dz * dz
    if L2 < 1e-12:
        return math.hypot(px - ax, pz - az)
    t = max(0.0, min(1.0, ((px - ax) * dx + (pz - az) * dz) / L2))
    return math.hypot(px - (ax + t * dx), pz - (az + t * dz))


# --------------------------------------------------------------------------- CLI

def main() -> None:
    ap = argparse.ArgumentParser(description="Spatial memory inspector")
    ap.add_argument("--memory", default=os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                                     "..", "evidence", "home_memory.json"))
    ap.add_argument("--ascii", action="store_true", help="print ASCII floor maps")
    ap.add_argument("--brief-pose", nargs=3, metavar=("FLOOR", "X", "Z"), default=None)
    ap.add_argument("--yaw", type=float, default=0.0)
    args = ap.parse_args()
    hm = HomeMap.load(os.path.abspath(args.memory))
    print(json.dumps(hm.summary(), ensure_ascii=False, indent=1))
    if args.ascii:
        for name, g in hm.floors.items():
            st = g.stats()
            if st["free_cells"]:
                print("--- %s (%s) ---" % (g.label, name))
                print(g.ascii_map(cell=0.4))
    if args.brief_pose:
        pose = {"floor": args.brief_pose[0], "x": float(args.brief_pose[1]),
                "z": float(args.brief_pose[2]), "yawDeg": args.yaw}
        print(hm.brief(pose))


if __name__ == "__main__":
    main()
