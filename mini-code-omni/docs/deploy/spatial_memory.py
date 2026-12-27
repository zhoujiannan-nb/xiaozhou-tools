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
    "street": {"label": "1F 街道层", "x0": -8.0, "z0": 4.2, "res": 0.10, "w": 160, "h": 66},
}
FLOOR_ALIASES = {"apt": "apt", "4f": "apt", "apartment": "apt", "4": "apt",
                 "street": "street", "1f": "street", "ground": "street", "1": "street"}

UNKNOWN, FREE, OCC = 0, 1, 2
_CELL_CHARS = {UNKNOWN: "?", FREE: ".", OCC: "#"}
_CHAR_CELLS = {"?": UNKNOWN, ".": FREE, "#": OCC, " ": UNKNOWN}


def norm_floor(name: Any) -> str:
    s = str(name or "").strip().lower()
    if s in FLOOR_ALIASES:
        return FLOOR_ALIASES[s]
    if s in FLOOR_DEFS:
        return s
    for k in FLOOR_DEFS:
        if str(k).lower() == s:
            return k
    # generic fallback: the first configured floor (keeps the sim default
    # "apt" when it is present, and works for opaque floor ids like L0/L1)
    if "apt" in FLOOR_DEFS:
        return "apt"
    return next(iter(FLOOR_DEFS), "apt")


def configure_floors(defs: dict[str, dict[str, Any]] | None = None,
                     aliases: dict[str, str] | None = None,
                     replace: bool = False) -> None:
    """Real-robot deployment: replace/extend the floor map bounds.

    The defaults in FLOOR_DEFS are the robot-home-sim world bounds.  A real
    deployment passes its own floor definitions (label/x0/z0/res/w/h) and
    aliases (e.g. {"1f": "floor1", "2f": "floor2"}) before creating HomeMap.
    `replace=True` drops the sim defaults first (used by --honest, where the
    robot only knows opaque floor ids L0/L1 and its own odom frame).
    """
    if replace:
        FLOOR_DEFS.clear()
        FLOOR_ALIASES.clear()
    for k, v in (defs or {}).items():
        if not isinstance(v, dict):
            continue
        base = dict(FLOOR_DEFS.get(k) or {})
        base.update(v)
        FLOOR_DEFS[str(k)] = base
    for k, v in (aliases or {}).items():
        FLOOR_ALIASES[str(k).strip().lower()] = str(v)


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
        base = dict(FLOOR_DEFS.get(floor) or next(iter(FLOOR_DEFS.values()), {}))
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

    def clear_disc(self, x: float, z: float, radius: float = 0.15) -> int:
        """R9.2: the robot's own footprint is free space.

        A drifted scan (or a grazing ray) can mark the cell the robot stands
        in / just drove through as OCC; run14 ended with the robot's whole
        trajectory walled off and A* unable to leave the start cell.  Clearing
        the disc under the robot is a physical fact, not ground truth.
        """
        ix0, iz0 = self._idx(x, z)
        if ix0 is None:
            return 0
        r = max(1, int(math.ceil(float(radius) / self.res)))
        n = 0
        for dz in range(-r, r + 1):
            for dx in range(-r, r + 1):
                if dx * dx + dz * dz > r * r:
                    continue
                jx, jz = ix0 + dx, iz0 + dz
                if 0 <= jx < self.w and 0 <= jz < self.h:
                    if self.cells[jz][jx] != FREE:
                        self.cells[jz][jx] = FREE
                        n += 1
        if n:
            self._version += 1
        return n

    def clear_segment(self, x0: float, z0: float, x1: float, z1: float,
                      radius: float = 0.12) -> int:
        """Clear the cells the robot drove through between two poses."""
        L = math.hypot(x1 - x0, z1 - z0)
        n = max(1, int(L / max(0.02, self.res * 0.5)))
        cleared = 0
        for k in range(n + 1):
            t = k / float(n)
            cleared += self.clear_disc(x0 + (x1 - x0) * t, z0 + (z1 - z0) * t, radius)
        return cleared

    # ---- scan integration
    def _trace_ray(self, x: float, z: float, yaw_rad: float, adeg: float,
                   r: float, max_range: float, step: float = 0.05,
                   mark_occ: bool = True) -> int:
        hit = bool(mark_occ) and r < (float(max_range) - 0.05)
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

        Bridging only marks OCCUPIED when both rays hit the *same* surface
        (ranges agree within 25 cm / 12 %); otherwise a short hit next to a far
        ray (a chair leg beside an open doorway) would paint a false wall arc
        at the short range — the main source of map clutter in honest runs.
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
            mr = float(max_range)
            for (a1, r1), (a2, r2) in pairs:
                gap = a2 - a1
                if gap <= 0.05 or gap > 60.0:
                    continue
                rm = min(r1, r2, mr)
                lat = math.radians(min(gap, 30.0)) * rm
                if lat <= 0.07:
                    continue
                k = min(24, int(math.ceil(lat / 0.07)))
                both_hit = (r1 < mr - 0.05) and (r2 < mr - 0.05)
                same_surface = both_hit and abs(r1 - r2) <= max(0.25, 0.12 * rm)
                for j in range(1, k):
                    ad = a1 + gap * j / float(k)
                    self._trace_ray(x, z, yaw_rad, ad, rm, max_range,
                                    mark_occ=same_surface)
        self.scan_count += 1
        self._version += 1
        return n

    # ---- room segmentation (R8: layered spatial memory)
    def segment_rooms(self, erode_cells: int = 4, min_core_cells: int = 12) -> tuple[list[bytearray], list[dict[str, Any]]]:
        """Split the free space into rooms by eroding narrow passages.

        A free cell is a *core* cell when every cell within `erode_cells`
        (0.4 m at 0.1 m/cell) is free, so doorways / narrow corridors break
        the connectivity.  Each connected component of the core becomes a room
        seed and is grown back over the full free space (multi-source BFS);
        leftover thin free cells are absorbed by the nearest room.  Returns
        (labels, rooms): labels[iz][ix] = room index (255 = not a room),
        rooms[i] = {index, area_m2, centroid:[x,z], bbox:[x0,z0,x1,z1],
        cells: [[ix,iz],...]} (cells kept in memory only, not serialized).
        """
        cache = getattr(self, "_rooms_cache", None)
        ckey = (self._version, int(erode_cells), int(min_core_cells))
        if cache is not None and getattr(self, "_rooms_ver", None) == ckey:
            return cache
        h, w = self.h, self.w
        cells = self.cells
        # integral image of free cells → O(1) "all free in square" test
        integ = [[0] * (w + 1) for _ in range(h + 1)]
        for iz in range(h):
            row = cells[iz]
            acc = 0
            prev = integ[iz]
            cur = integ[iz + 1]
            for ix in range(w):
                if row[ix] == FREE:
                    acc += 1
                cur[ix + 1] = prev[ix + 1] + acc
        r = max(0, int(erode_cells))
        core = [bytearray(w) for _ in range(h)]
        for iz in range(r, h - r):
            z0, z1 = iz - r, iz + r + 1
            row = core[iz]
            for ix in range(r, w - r):
                x0, x1 = ix - r, ix + r + 1
                s = integ[z1][x1] - integ[z0][x1] - integ[z1][x0] + integ[z0][x0]
                if s == (2 * r + 1) * (2 * r + 1):
                    row[ix] = 1
        # connected components of the core (8-neighbourhood)
        labels = [bytearray([255]) * w for _ in range(h)]
        rooms: list[dict[str, Any]] = []
        for iz in range(h):
            row = core[iz]
            for ix in range(w):
                if not row[ix] or labels[iz][ix] != 255:
                    continue
                comp: list[tuple[int, int]] = []
                stack = [(ix, iz)]
                labels[iz][ix] = 254
                while stack:
                    cx, cz = stack.pop()
                    comp.append((cx, cz))
                    for dx in (-1, 0, 1):
                        for dz in (-1, 0, 1):
                            nx, nz = cx + dx, cz + dz
                            if 0 <= nx < w and 0 <= nz < h and core[nz][nx] and labels[nz][nx] == 255:
                                labels[nz][nx] = 254
                                stack.append((nx, nz))
                if len(comp) < min_core_cells:
                    for cx, cz in comp:
                        labels[cz][cx] = 255
                    continue
                idx = len(rooms)
                for cx, cz in comp:
                    labels[cz][cx] = idx
                rooms.append({"index": idx, "core": comp})
        # grow the seeds over the free space (multi-source BFS)
        from collections import deque
        dq: deque[tuple[int, int]] = deque()
        for iz in range(h):
            for ix in range(w):
                if labels[iz][ix] < 250:
                    dq.append((ix, iz))
        while dq:
            cx, cz = dq.popleft()
            lab = labels[cz][cx]
            for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                nx, nz = cx + dx, cz + dz
                if 0 <= nx < w and 0 <= nz < h and labels[nz][nx] == 255 and cells[nz][nx] == FREE:
                    labels[nz][nx] = lab
                    dq.append((nx, nz))
        # (free pockets not connected to any room seed stay unassigned = 255)
        # room stats
        out: list[dict[str, Any]] = []
        for idx, rm in enumerate(rooms):
            pts: list[tuple[int, int]] = []
            sx = sz = 0.0
            for iz in range(h):
                row = labels[iz]
                for ix in range(w):
                    if row[ix] == idx:
                        pts.append((ix, iz))
                        cx, cz = self.cell_center(ix, iz)
                        sx += cx
                        sz += cz
            if not pts:
                continue
            n = len(pts)
            xs = [self.cell_center(ix, iz)[0] for ix, iz in pts]
            zs = [self.cell_center(ix, iz)[1] for ix, iz in pts]
            out.append({
                "index": idx,
                "area_m2": round(n * self.res * self.res, 2),
                "centroid": [round(sx / n, 2), round(sz / n, 2)],
                "bbox": [round(min(xs), 2), round(min(zs), 2), round(max(xs), 2), round(max(zs), 2)],
                "cells": pts,
            })
        # renumber compactly (0..n-1) in case a seed produced no cells
        remap = {rm["index"]: i for i, rm in enumerate(out)}
        for rm in out:
            rm["index"] = remap[rm["index"]]
        for iz in range(h):
            row = labels[iz]
            for ix in range(w):
                v = row[ix]
                if v < 250:
                    row[ix] = remap.get(v, 255)
        self._rooms_cache = (labels, out)
        self._rooms_ver = ckey
        return labels, out

    def room_at(self, x: float, z: float, erode_cells: int = 4) -> int | None:
        ix, iz = self._idx(x, z)
        if ix is None:
            return None
        labels, _ = self.segment_rooms(erode_cells=erode_cells)
        v = labels[iz][ix]
        return None if v >= 250 else int(v)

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
    def unknown_component_size(self, ix: int, iz: int, cap: int = 250) -> int:
        """Size (cells) of the UNKNOWN connected component containing (ix, iz).

        Stops counting once `cap` is reached (only "small pocket vs large
        unexplored region" matters).  Returns 0 when the cell is not UNKNOWN.
        """
        if not (0 <= ix < self.w and 0 <= iz < self.h) or self.cells[iz][ix] != UNKNOWN:
            return 0
        seen = {(ix, iz)}
        stack = [(ix, iz)]
        while stack:
            cx, cz = stack.pop()
            for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                nx, nz = cx + dx, cz + dz
                if 0 <= nx < self.w and 0 <= nz < self.h and (nx, nz) not in seen \
                        and self.cells[nz][nx] == UNKNOWN:
                    seen.add((nx, nz))
                    if len(seen) >= cap:
                        return len(seen)
                    stack.append((nx, nz))
        return len(seen)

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
              min_clear: int = 4, allow_unknown: bool = False) -> list[tuple[float, float]] | None:
        """A* over the occupancy grid; cells closer than `min_clear` cells
        (0.1 m each) to an obstacle are avoided.  The chassis radius is 0.33 m
        and low floor pickables block at R_COLL + blockR from their centre, so
        an OCC cell (at the obstacle surface) must stay >= 4 cells (0.4 m)
        away for the route to be physically walkable; clearance 3 still lets
        the robot graze furniture and get wedged.  If no path exists at 4 the
        margin relaxes step by step (4 → 3 → 2 → 1) to get out of tight spots
        the robot is already standing in.

        ``allow_unknown=True`` lets the path cross UNKNOWN cells at
        ``unknown_cost`` × cost and accepts a goal cell that is still
        unexplored: used only as a fallback to *head toward* a known target
        (e.g. the 1F bin 6.7 m away right after the lift arrives, before the
        lidar has mapped the street) — the route is recomputed every step as
        the scan fills the map in.
        """
        six, siz = self._idx(*start_xy)
        gix, giz = self._idx(*goal_xy)
        # R9.2: the robot is physically at start_xy → its cell is free space
        # (a drifted scan may have marked it OCC, boxing the start cell in).
        if six is not None and siz is not None:
            self.clear_disc(start_xy[0], start_xy[1], 0.12)
        s = self._snap(six, siz, 10) if six is not None and siz is not None else None
        if allow_unknown and gix is not None and giz is not None \
                and self.cells[giz][gix] != OCC:
            g = (gix, giz)
        else:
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
                                        unknown_cost, mc, max_expand, avoid=avoid,
                                        allow_unknown=allow_unknown)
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
                    avoid: set[int] | None = None,
                    allow_unknown: bool = False) -> list[tuple[float, float]] | None:
        w, h = self.w, self.h
        cells = self.cells
        avoid = avoid or ()

        def cell_cost(ix: int, iz: int) -> float:
            cl = clear[iz][ix]
            base = 1.0
            if cells[iz][ix] == UNKNOWN:
                base *= max(1.0, float(unknown_cost))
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
                # (unless allow_unknown: heading toward a known far target)
                if cells[nz][nx] != FREE:
                    if not (allow_unknown and cells[nz][nx] == UNKNOWN):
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
        pts = self._string_pull(pts, clear, min_clear=max(2, min_clear),
                                allow_unknown=allow_unknown)
        return simplify_path(pts, min_turn_deg=12.0, min_seg=0.25)

    def _seg_ok(self, a: tuple[float, float], b: tuple[float, float],
                clear: list[bytearray], min_clear: int = 2,
                allow_unknown: bool = False) -> bool:
        dist = math.hypot(b[0] - a[0], b[1] - a[1])
        steps = max(1, int(dist / 0.08))
        avoid = getattr(self, "_avoid", None)
        for k in range(1, steps):
            t = k / float(steps)
            ix, iz = self._idx(a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)
            if ix is None:
                return False
            if self.cells[iz][ix] != FREE:
                if not (allow_unknown and self.cells[iz][ix] == UNKNOWN):
                    return False
            if clear[iz][ix] < min_clear:
                return False
            # never straighten a segment across a recent wedge spot (the first
            # 0.35 m from the start are exempt: the robot may be standing in it)
            if avoid and dist * t > 0.35 and (iz * self.w + ix) in avoid:
                return False
        return True

    def _string_pull(self, pts: list[tuple[float, float]], clear: list[bytearray],
                     min_clear: int = 2, allow_unknown: bool = False) -> list[tuple[float, float]]:
        if len(pts) <= 2:
            return list(pts)
        out = [pts[0]]
        i = 0
        n = len(pts)
        while i < n - 1:
            picked = None
            for j in range(n - 1, i + 1, -1):
                if self._seg_ok(pts[i], pts[j], clear, min_clear, allow_unknown):
                    picked = j
                    break
            if picked is None:
                # fall back to a lower clearance requirement for tight doorways
                for j in range(min(n - 1, i + 8), i, -1):
                    if self._seg_ok(pts[i], pts[j], clear, max(1, min_clear - 1), allow_unknown):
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
                if rx0 is not None and rz0 is not None:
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
        self.pending_notes: list[dict[str, Any]] = [dict(p) for p in (data.get("pending_notes") or []) if isinstance(p, dict)]
        self.places: list[dict[str, Any]] = [dict(p) for p in (data.get("places") or []) if isinstance(p, dict)]
        self.edges: list[dict[str, Any]] = [dict(e) for e in (data.get("edges") or []) if isinstance(e, dict)]
        self.rooms: list[dict[str, Any]] = [dict(r) for r in (data.get("rooms") or []) if isinstance(r, dict)]
        self.topology: list[dict[str, Any]] = [dict(e) for e in (data.get("topology") or []) if isinstance(e, dict)]
        self.views: list[dict[str, Any]] = [dict(v) for v in (data.get("views") or []) if isinstance(v, dict)]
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
            "pending_notes": self.pending_notes,
            "places": self.places,
            "edges": self.edges,
            "rooms": self.rooms,
            "topology": self.topology,
            "views": self.views,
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
        # R9.2: the robot physically occupies this cell and drove the segment
        # from its previous pose: clear OCC/UNKNOWN cells under that path so
        # odometry drift or a grazing scan can never wall the robot's own
        # trajectory off (run14: the whole path was marked OCC and A* could
        # not leave the start cell).
        prev = None
        for t in reversed(self.trajectory):
            if norm_floor(t.get("floor")) == floor:
                prev = (float(t["x"]), float(t["z"]))
                break
        if prev is not None:
            d_prev = math.hypot(x - prev[0], z - prev[1])
            if 0.0 < d_prev <= 2.0:
                g.clear_segment(prev[0], prev[1], x, z, radius=0.12)
        g.clear_disc(x, z, 0.15)
        if scan and scan.get("ranges"):
            try:
                scan_yaw = scan.get("yaw")
                if scan_yaw is None:
                    # honest mode: the scan carries no absolute yaw; the robot's
                    # own odometry heading (pose yawDeg) is the sensor frame.
                    scan_yaw = math.radians(yaw_deg)
                g.integrate(x, z, float(scan_yaw),
                            scan.get("angles") or [], scan.get("ranges") or [],
                            float(scan.get("maxRange") or 6.0))
                self.meta["scans_integrated"] = int(self.meta.get("scans_integrated") or 0) + 1
            except Exception:
                pass
        if step is not None:
            self.meta["max_step_seen"] = max(int(self.meta.get("max_step_seen") or 0), int(step))
        self._add_trajectory(floor, x, z, yaw_deg, step, travel_guard)
        self._add_place(floor, x, z, step)
        self._add_view(floor, x, z, yaw_deg, step)

    def _add_view(self, floor: str, x: float, z: float, yaw_deg: float, step: int | None) -> None:
        """R8: keep multi-viewpoint observations (pose + heading + time) per room.

        A new view is stored when the robot moved >= 0.6 m, turned >= 30 deg or
        15 steps passed since the last stored view; capped at 400 views.
        """
        views = self.views
        last = views[-1] if views else None
        if last and last.get("floor") == floor:
            d = math.hypot(x - float(last["x"]), z - float(last["z"]))
            dy = abs(wrap_deg(yaw_deg - float(last.get("yaw") or 0.0)))
            ds = (int(step) - int(last.get("step") or 0)) if step is not None else 0
            if d < 0.6 and dy < 30.0 and ds < 15:
                return
        views.append({"t": round(time.time(), 1), "step": step, "floor": floor,
                      "x": round(x, 3), "z": round(z, 3), "yaw": round(yaw_deg, 1)})
        if len(views) > 400:
            self.views = views[:40] + views[40::2]
            self.views = self.views[-400:]

    # ---- R8: rooms / topology / SVG
    def update_rooms(self, erode_cells: int = 4, min_area_m2: float = 0.8) -> list[dict[str, Any]]:
        """Re-segment every floor into rooms and refresh labels/views/topology.

        Room ids are stable across updates: a new segment inherits the id of
        the previous room on the same floor whose centroid is closest (<= 1.2 m),
        otherwise it gets the next free `R<n>` id.  Semantic labels come from
        the model's `note` landmarks inside the room (category `room`), else
        `电梯厅` when the room holds the `电梯口` landmark, else `房间`.
        """
        old_rooms = list(self.rooms)
        used: set[str] = set()
        next_n = 1
        for r in old_rooms:
            m = re.match(r"^R(\d+)$", str(r.get("id") or ""))
            if m:
                next_n = max(next_n, int(m.group(1)) + 1)
        new_rooms: list[dict[str, Any]] = []
        seg_by_floor: dict[str, tuple[list[bytearray], list[dict[str, Any]]]] = {}
        for fname, g in self.floors.items():
            if g.stats()["free_cells"] < 20:
                continue
            labels, segs = g.segment_rooms(erode_cells=erode_cells)
            segs = [s for s in segs if s["area_m2"] >= min_area_m2]
            seg_by_floor[fname] = (labels, segs)
            for s in segs:
                cx, cz = s["centroid"]
                best, bd = None, 9e9
                for r in old_rooms:
                    if r.get("floor") != fname or r.get("id") in used:
                        continue
                    try:
                        d = math.hypot(float(r["centroid"][0]) - cx, float(r["centroid"][1]) - cz)
                    except Exception:
                        continue
                    if d < bd:
                        best, bd = r, d
                if best is not None and bd <= 1.2:
                    rid = str(best["id"])
                else:
                    rid = "R%d" % next_n
                    next_n += 1
                used.add(rid)
                new_rooms.append({
                    "id": rid, "floor": fname, "seg_index": s["index"],
                    "area_m2": s["area_m2"], "centroid": s["centroid"], "bbox": s["bbox"],
                    "label": (best.get("label") if best else None) or "",
                    "label_source": (best.get("label_source") if best else None) or "default",
                    "landmarks": [], "views": [], "neighbors": [],
                    "first_seen": (best.get("first_seen") if best else None) or time.strftime("%Y-%m-%d %H:%M:%S"),
                    "last_seen": time.strftime("%Y-%m-%d %H:%M:%S"),
                })
        # index rooms by (floor, seg_index)
        by_seg = {(r["floor"], int(r["seg_index"])): r for r in new_rooms}

        def room_of(fname: str, x: float, z: float) -> dict[str, Any] | None:
            if fname not in seg_by_floor:
                return None
            labels, _ = seg_by_floor[fname]
            g = self.floors[fname]
            ix, iz = g._idx(x, z)
            if ix is not None:
                v = labels[iz][ix]
                if v < 250:
                    r = by_seg.get((fname, int(v)))
                    if r is not None:
                        return r
            # nearest room centroid within 2.0 m
            best, bd = None, 2.0
            for r in new_rooms:
                if r["floor"] != fname:
                    continue
                d = math.hypot(float(r["centroid"][0]) - x, float(r["centroid"][1]) - z)
                if d < bd:
                    best, bd = r, d
            return best

        # landmarks → rooms (+ semantic labels)
        label_votes: dict[str, dict[str, int]] = {}
        for lm in self.landmarks:
            if lm.get("bad"):
                lm.pop("room", None)
                continue
            fl = norm_floor(lm.get("floor"))
            r = room_of(fl, float(lm["x"]), float(lm["z"]))
            if r is None:
                lm.pop("room", None)
                continue
            lm["room"] = r["id"]
            if lm["name"] not in r["landmarks"]:
                r["landmarks"].append(lm["name"])
            if str(lm.get("category") or "") == "room" and str(lm.get("source") or "") != "elevator_ride":
                votes = label_votes.setdefault(r["id"], {})
                votes[lm["name"]] = votes.get(lm["name"], 0) + 1
            if lm["name"] == "电梯口":
                r.setdefault("_has_elevator", True)
        for r in new_rooms:
            votes = label_votes.get(r["id"]) or {}
            if votes:
                r["label"] = max(votes.items(), key=lambda kv: kv[1])[0]
                r["label_source"] = "model_vision"
            elif r.get("_has_elevator"):
                r["label"] = "电梯厅"
                r["label_source"] = "landmark"
            elif not r.get("label"):
                r["label"] = "房间"
                r["label_source"] = "default"
            r.pop("_has_elevator", None)

        # views → rooms (multi-viewpoint storage)
        for v in self.views:
            fl = norm_floor(v.get("floor"))
            r = room_of(fl, float(v["x"]), float(v["z"]))
            if r is None:
                continue
            vs = r["views"]
            if len(vs) < 16:
                vs.append({"x": v["x"], "z": v["z"], "yaw": v.get("yaw"),
                           "step": v.get("step"), "t": v.get("t")})
            else:
                # keep the 16 most spread-out views: replace the one closest to another view
                vs.sort(key=lambda q: float(q.get("step") or 0))
                vs[0] = {"x": v["x"], "z": v["z"], "yaw": v.get("yaw"),
                         "step": v.get("step"), "t": v.get("t")}

        # topology: room-room boundaries (doors / passages) + elevator links
        edges: list[dict[str, Any]] = []
        for fname, (labels, segs) in seg_by_floor.items():
            g = self.floors[fname]
            h, w = g.h, g.w
            pairs: dict[tuple[int, int], list[tuple[int, int]]] = {}
            for iz in range(h):
                row = labels[iz]
                for ix in range(w):
                    a = row[ix]
                    if a >= 250:
                        continue
                    for dx, dz in ((1, 0), (0, 1)):
                        nx, nz = ix + dx, iz + dz
                        if nx >= w or nz >= h:
                            continue
                        b = labels[nz][nx]
                        if b >= 250 or b == a:
                            continue
                        key = (min(a, b), max(a, b))
                        pairs.setdefault(key, []).append((ix, iz))
            for (a, b), cells_ in pairs.items():
                width = len(cells_) * g.res
                if width < 0.3:
                    continue
                ra, rb = by_seg.get((fname, a)), by_seg.get((fname, b))
                if ra is None or rb is None:
                    continue
                mx = sum(g.cell_center(ix, iz)[0] for ix, iz in cells_) / len(cells_)
                mz = sum(g.cell_center(ix, iz)[1] for ix, iz in cells_) / len(cells_)
                edges.append({"a": ra["id"], "b": rb["id"], "floor": fname, "kind": "door",
                              "x": round(mx, 2), "z": round(mz, 2), "width_m": round(width, 2)})
                if rb["id"] not in ra["neighbors"]:
                    ra["neighbors"].append(rb["id"])
                if ra["id"] not in rb["neighbors"]:
                    rb["neighbors"].append(ra["id"])
        # elevator links: rooms holding 电梯口 on different floors
        elev_rooms = {}
        for lm in self.landmarks:
            if lm["name"] == "电梯口" and lm.get("room"):
                elev_rooms[norm_floor(lm.get("floor"))] = lm["room"]
        fls = sorted(elev_rooms.keys())
        for i in range(len(fls)):
            for j in range(i + 1, len(fls)):
                a, b = elev_rooms[fls[i]], elev_rooms[fls[j]]
                if a != b:
                    edges.append({"a": a, "b": b, "floor": "%s↔%s" % (fls[i], fls[j]),
                                  "kind": "elevator", "x": None, "z": None, "width_m": None})
                    for r in new_rooms:
                        if r["id"] == a and b not in r["neighbors"]:
                            r["neighbors"].append(b)
                        if r["id"] == b and a not in r["neighbors"]:
                            r["neighbors"].append(a)
        self.rooms = new_rooms
        self.topology = edges
        return new_rooms

    def room_at(self, floor: Any, x: float, z: float) -> dict[str, Any] | None:
        fl = norm_floor(floor)
        if not self.rooms:
            return None
        g = self.floors.get(fl)
        if g is None:
            return None
        idx = g.room_at(x, z)
        if idx is not None:
            for r in self.rooms:
                if r.get("floor") == fl and int(r.get("seg_index", -1)) == idx:
                    return r
        best, bd = None, 2.0
        for r in self.rooms:
            if r.get("floor") != fl:
                continue
            d = math.hypot(float(r["centroid"][0]) - x, float(r["centroid"][1]) - z)
            if d < bd:
                best, bd = r, d
        return best

    def room_line(self, r: dict[str, Any]) -> str:
        lm = "、".join(r.get("landmarks") or []) or "无地标"
        return "%s「%s」%.1fm² 地标:%s 视角%d" % (
            r["id"], r.get("label") or "房间", float(r.get("area_m2") or 0), lm, len(r.get("views") or []))

    def export_svg(self, path: str, pose: dict[str, Any] | None = None, scale: float = 10.0) -> str:
        """R8: export a readable floor-plan SVG (rooms, landmarks, trajectory, robot)."""
        palette = ["#dbeafe", "#dcfce7", "#fef3c7", "#fce7f3", "#e0e7ff", "#ccfbf1", "#fee2e2", "#f3e8ff"]
        panels = []
        for fname, g in self.floors.items():
            if g.stats()["free_cells"] < 20:
                continue
            panels.append((fname, g))
        if not panels:
            return ""
        pad = 16.0
        title_h = 28.0
        pw = max(g.w * g.res * scale for _, g in panels)
        ph = sum(g.h * g.res * scale + title_h + pad for _, g in panels) + pad
        parts = ['<svg xmlns="http://www.w3.org/2000/svg" width="%.0f" height="%.0f" viewBox="0 0 %.0f %.0f" font-family="Microsoft YaHei, sans-serif">' % (
            pw + 2 * pad, ph, pw + 2 * pad, ph)]
        parts.append('<rect width="100%" height="100%" fill="#ffffff"/>')
        y_off = pad
        for fname, g in panels:
            parts.append('<text x="%.1f" y="%.1f" font-size="16" font-weight="bold" fill="#111">%s（%s）房间 %d 个 · 已探索 %.1fm²</text>' % (
                pad, y_off + 18, g.label, fname,
                len([r for r in self.rooms if r.get("floor") == fname]), g.stats()["explored_m2"]))
            ox, oy = pad, y_off + title_h
            cw = g.res * scale

            def px(x):
                return ox + (float(x) - g.x0) * scale

            def pz(z):
                return oy + (float(z) - g.z0) * scale

            # cells: free (room tint or light gray), occupied dark
            room_color = {}
            for i, r in enumerate([r for r in self.rooms if r.get("floor") == fname]):
                room_color[int(r.get("seg_index", -1))] = palette[i % len(palette)]
            labels, _ = g.segment_rooms()
            for iz in range(g.h):
                row = g.cells[iz]
                lrow = labels[iz]
                for ix in range(g.w):
                    c = row[ix]
                    if c == UNKNOWN:
                        continue
                    if c == OCC:
                        fill = "#4b5563"
                    else:
                        fill = room_color.get(int(lrow[ix]), "#e5e7eb")
                    parts.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" fill="%s"/>' % (
                        ox + ix * cw, oy + iz * cw, cw + 0.3, cw + 0.3, fill))
            # room labels
            for r in self.rooms:
                if r.get("floor") != fname:
                    continue
                cx, cz = r["centroid"]
                parts.append('<text x="%.1f" y="%.1f" font-size="13" font-weight="bold" fill="#1f2937" text-anchor="middle">%s %s</text>' % (
                    px(cx), pz(cz), r["id"], r.get("label") or "房间"))
                parts.append('<text x="%.1f" y="%.1f" font-size="10" fill="#4b5563" text-anchor="middle">%.1fm²</text>' % (
                    px(cx), pz(cz) + 13, float(r.get("area_m2") or 0)))
            # trajectory
            pts = [(px(t["x"]), pz(t["z"])) for t in self.trajectory if t.get("floor") == fname]
            if len(pts) >= 2:
                parts.append('<polyline fill="none" stroke="#2563eb" stroke-width="1.6" stroke-opacity="0.7" points="%s"/>' % (
                    " ".join("%.1f,%.1f" % p for p in pts)))
            # landmarks
            for lm in self.landmarks:
                if norm_floor(lm.get("floor")) != fname:
                    continue
                lx, lz = px(lm["x"]), pz(lm["z"])
                parts.append('<circle cx="%.1f" cy="%.1f" r="4" fill="#dc2626" stroke="#fff" stroke-width="1"/>' % (lx, lz))
                parts.append('<text x="%.1f" y="%.1f" font-size="11" fill="#991b1b">%s</text>' % (
                    lx + 6, lz - 4, str(lm["name"])))
            # robot
            if pose and norm_floor(pose.get("floor")) == fname:
                rx, rz = px(pose["x"]), pz(pose["z"])
                yaw = math.radians(float(pose.get("yawDeg") or 0.0))
                # yaw 0 = +z (south on the map); screen y grows with z
                fx, fz = math.sin(yaw), math.cos(yaw)
                lx_, lz_ = math.cos(yaw), -math.sin(yaw)
                tri = [(rx + fx * 10, rz + fz * 10),
                       (rx - fx * 6 + lx_ * 6, rz - fz * 6 + lz_ * 6),
                       (rx - fx * 6 - lx_ * 6, rz - fz * 6 - lz_ * 6)]
                parts.append('<polygon points="%s" fill="#16a34a" stroke="#fff" stroke-width="1"/>' % (
                    " ".join("%.1f,%.1f" % p for p in tri)))
            y_off += g.h * g.res * scale + title_h + pad
        parts.append("</svg>")
        svg = "\n".join(parts)
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(svg)
        return path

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
        existing = self.find_landmark(nm, floor=fl, exact=True, include_bad=True)
        if existing is not None:
            d = math.hypot(float(existing["x"]) - x, float(existing["z"]) - z)
            if existing.get("bad") and source != "elevator_ride":
                # R9: a landmark that was already tried and found wrong (e.g. a
                # model-vision `电梯口` guess with no lift door there) must not
                # be revived by another bare guess at the SAME spot.
                # R12: a sighting far from the bad guess (> 1.2 m) is a NEW
                # candidate (run8: the wrong living-room `电梯口` was marked bad
                # and then blocked the real elevator door from ever being
                # recorded).  Move the landmark there and let the supervisor
                # verify it again (elevator ride / _elev_try).
                if d <= 1.2:
                    return existing
                existing["bad"] = False
                existing.pop("bad_why", None)
                existing.pop("bad_at", None)
                existing["x"], existing["z"] = round(float(x), 3), round(float(z), 3)
                existing["source"] = source
                existing["observations"] = 1
                existing["last_seen"] = now
                if yaw_deg is not None:
                    existing["yaw"] = round(float(yaw_deg), 1)
                if step is not None:
                    existing["steps"] = [step]
                return existing
            if existing.get("bad") and source == "elevator_ride":
                # re-verified by riding the lift: replace the bad guess
                existing["bad"] = False
                existing.pop("bad_why", None)
                existing["x"], existing["z"] = round(float(x), 3), round(float(z), 3)
                existing["source"] = source
                existing["observations"] = 1
                existing["last_seen"] = now
                if yaw_deg is not None:
                    existing["yaw"] = round(float(yaw_deg), 1)
                return existing
            existing["last_seen"] = now
            existing["observations"] = int(existing.get("observations") or 1) + 1
            if step is not None:
                refs = existing.setdefault("steps", [])
                if step not in refs:
                    refs.append(step)
                    existing["steps"] = refs[-12:]
            strong = str(existing.get("source") or "") in (
                "elevator_ride", "model_vision+detector", "detector")
            if d <= 1.2:
                # R9.9: a strong anchor (elevator ride = car centre, detector =
                # object position) must NOT be dragged by a bare model-vision
                # note nearby.  run20: the L1 `电梯口` anchor was created at the
                # car centre (0, 0) by the ride, then model notes at the door
                # (0.22, 0.80) averaged it 0.83 m away from the trigger zone →
                # the brief thought the robot at the door was "inside the car"
                # and told it to wait for 120 steps.
                if not (strong and source == "model_vision"):
                    n = int(existing["observations"])
                    existing["x"] = round((float(existing["x"]) * (n - 1) + x) / n, 3)
                    existing["z"] = round((float(existing["z"]) * (n - 1) + z) / n, 3)
                existing["position_spread_m"] = round(max(float(existing.get("position_spread_m") or 0.0), d), 2)
            elif strong and source == "model_vision":
                # R9 honest mode: a high-confidence record (elevator ride /
                # detector anchor) is not overwritten by a bare model-vision
                # guess from somewhere else (run2: `note 电梯口` at random
                # spots kept dragging the landmark away from the lift).
                guesses = existing.setdefault("guesses", [])
                guesses.append({"x": round(float(x), 3), "z": round(float(z), 3),
                                "step": step, "source": source})
                existing["guesses"] = guesses[-6:]
            else:
                # seen from a new spot: the latest observation wins, keep a short trail
                trail = existing.setdefault("moved_trail", [])
                trail.append({"x": existing["x"], "z": existing["z"]})
                existing["moved_trail"] = trail[-4:]
                existing["x"], existing["z"] = round(float(x), 3), round(float(z), 3)
                if yaw_deg is not None:
                    existing["yaw"] = round(float(yaw_deg), 1)
                if source and source != "model_vision":
                    existing["source"] = source
            if source and source != "model_vision":
                rank = {"model_vision": 0, "model_vision+detector": 1, "detector": 1, "elevator_ride": 2}
                if rank.get(source, 0) > rank.get(str(existing.get("source") or ""), 0):
                    existing["source"] = source
            if yaw_deg is not None and (existing.get("yaw") is None or
                                        (d <= 1.2 and source == "model_vision"
                                         and str(existing.get("source") or "") != "elevator_ride")):
                # R9.9: the elevator_ride yaw is the arrival heading (pointing
                # OUT of the car); a model-vision note must not overwrite it.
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

    def note_pending(self, name: str, floor: Any, x: float, z: float,
                     yaw_deg: float | None = None, desc: str = "",
                     step: int | None = None, why: str = "") -> dict[str, Any]:
        """R9.13: remember a model `note` that could not be confirmed yet.

        run24 step 73: the model noted `绿色厨余桶` from 6.0 m away, just past
        the detector's 5 m range gate, so the note was rejected and the robot
        had no record of the bin at all.  A pending note keeps the sighting as
        an UNCONFIRMED guess (never used as a landmark for routing) so the
        brief can say "you saw X near (x,z) earlier — get closer and note it
        again when the camera detector sees it".
        """
        nm = re.sub(r"\s+", "", str(name or ""))[:24]
        if not nm:
            raise ValueError("empty pending note name")
        fl = norm_floor(floor)
        now = time.strftime("%Y-%m-%d %H:%M:%S")
        for p in self.pending_notes:
            if p.get("name") == nm and p.get("floor") == fl:
                if math.hypot(float(p.get("x") or 0.0) - x, float(p.get("z") or 0.0) - z) <= 2.0:
                    p["x"], p["z"] = round(float(x), 3), round(float(z), 3)
                    if yaw_deg is not None:
                        p["yaw"] = round(float(yaw_deg), 1)
                    p["last_seen"] = now
                    p["observations"] = int(p.get("observations") or 1) + 1
                    if step is not None:
                        p["step"] = step
                    if why:
                        p["why"] = why[:80]
                    if desc:
                        p["desc"] = desc[:120]
                    return p
        p = {"name": nm, "floor": fl, "x": round(float(x), 3), "z": round(float(z), 3),
             "yaw": (round(float(yaw_deg), 1) if yaw_deg is not None else None),
             "desc": desc[:120], "why": why[:80], "step": step,
             "first_seen": now, "last_seen": now, "observations": 1}
        self.pending_notes.append(p)
        self.pending_notes = self.pending_notes[-8:]
        return p

    def find_pending(self, name: str, floor: Any = None) -> dict[str, Any] | None:
        """Most recent unconfirmed note for `name` (optionally on `floor`)."""
        nm = re.sub(r"\s+", "", str(name or ""))
        fl = norm_floor(floor) if floor else None
        best = None
        for p in self.pending_notes:
            if p.get("name") != nm:
                continue
            if fl is not None and p.get("floor") != fl:
                continue
            best = p
        return best

    def clear_pending(self, name: str, floor: Any = None) -> None:
        """Drop pending notes for `name` once the landmark is confirmed."""
        nm = re.sub(r"\s+", "", str(name or ""))
        fl = norm_floor(floor) if floor else None
        self.pending_notes = [p for p in self.pending_notes
                              if not (p.get("name") == nm and (fl is None or p.get("floor") == fl))]

    def find_landmark(self, query: str, floor: Any = None, exact: bool = False,
                      include_bad: bool = False) -> dict[str, Any] | None:
        q = re.sub(r"\s+", "", str(query or ""))
        if not q:
            return None
        ql = q.lower()
        fl = norm_floor(floor) if floor else None
        pool = [l for l in self.landmarks
                if (fl is None or l.get("floor") == fl)
                and (include_bad or not l.get("bad"))]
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

    def mark_landmark_bad(self, name: str, floor: Any, x: float, z: float,
                          radius: float = 1.2, why: str = "") -> dict[str, Any] | None:
        """R9: mark a landmark as tried-and-wrong (e.g. a `电梯口` guess where
        the robot found no lift door).  Bad landmarks are hidden from
        `find_landmark` / the brief / room labels until re-verified by an
        actual elevator ride."""
        fl = norm_floor(floor)
        for l in self.landmarks:
            if l.get("floor") != fl or l.get("name") != name:
                continue
            if math.hypot(float(l["x"]) - x, float(l["z"]) - z) <= radius:
                l["bad"] = True
                l["bad_why"] = why[:80]
                l["bad_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
                return l
        return None

    def find_bad_landmark(self, name: str, floor: Any, x: float, z: float,
                          radius: float = 1.2) -> dict[str, Any] | None:
        fl = norm_floor(floor)
        for l in self.landmarks:
            if l.get("floor") == fl and l.get("name") == name and l.get("bad"):
                if math.hypot(float(l["x"]) - x, float(l["z"]) - z) <= radius:
                    return l
        return None

    def landmark_line(self, lm: dict[str, Any], pose: dict[str, Any] | None = None) -> str:
        fl = self.floors.get(norm_floor(lm.get("floor")))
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
              floor: Any = None, max_segments: int = 7,
              allow_unknown: bool = False) -> dict[str, Any]:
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
        if allow_unknown:
            # R9.11: the unknown-space fallback must only head into a genuinely
            # unexplored region, not into a small UNKNOWN pocket enclosed by
            # obstacles.  run22: the bin landmark sits at the bin centre; the
            # lidar mapped only the bin's outer faces → 0.83 m² of UNKNOWN
            # inside the bin; the allow_unknown route sneaked through the gaps
            # between bins and wedged the robot against the bin for 40 steps.
            gix, giz = g._idx(tx, tz)
            if gix is not None and giz is not None and g.cells[giz][gix] == UNKNOWN \
                    and g.unknown_component_size(gix, giz, cap=250) < 250:
                return {"name": tname, "found": True, "same_floor": True, "routable": False,
                        "distance_m": round(dist_straight, 1),
                        "text": "「%s」直线距离 %.1fm（%s），但目标在未探明的小区域里（可能是物体内部/被挡），地图上没有可通行路径" % (
                            tname, dist_straight, relative_word(rel))}
        path = g.astar((float(pose["x"]), float(pose["z"])), goal,
                       allow_unknown=allow_unknown)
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
                "legs": legs, "path": path, "passed": passed, "text": text,
                "via_unknown": bool(allow_unknown)}

    # ---- frontier exploration (spatial-memory driven exploration suggestion)
    def mark_frontier_done(self, x: float, z: float) -> None:
        """Remember that the robot reached the hinted frontier (don't hint it again)."""
        done = self.meta.setdefault("frontier_done", [])
        if not any(math.hypot(float(b[0]) - x, float(b[1]) - z) < 0.5 for b in done):
            done.append([round(float(x), 2), round(float(z), 2)])
            if len(done) > 80:
                del done[:20]

    FRONTIER_SIZE_W = 0.02   # ranking bonus per sqrt(unexplored component size, cells)
    COVERAGE_W = 0.5         # ranking bonus per metre away from the travelled trajectory
    COVERAGE_DT_MIN = 1.2    # free cells closer than this to the trajectory count as seen
    COVERAGE_DT_CAP = 2.0    # beyond this, "far from trajectory" stops mattering
    COVERAGE_CLEAR_MIN = 4   # only suggest coverage cells with >= 0.4 m clearance
    FAR_CAP = 10.0           # R9.12: prefer_far saturates at this many metres

    def frontier_route(self, pose: dict[str, Any], max_segments: int = 4,
                       prefer_target: tuple[float, float] | None = None,
                       bias_target: tuple[float, float] | None = None,
                       prefer_far: bool = False) -> dict[str, Any]:
        """Route hint to the nearest *unexplored* spot of the current floor.

        R9.12: with ``prefer_far=True`` the ranking is inverted — the FARTHEST
        candidate (capped at ``FAR_CAP``) wins instead of the nearest one.
        Nearest-first exploration moves in ~1.2 m hops along the boundary of
        the explored blob, so a large hall (run23: L1 street hall 20 m x 6 m)
        takes 50+ steps to cross and the robot ran out of task steps before
        reaching the other half.  Far-first gives long multi-leg routes: the
        robot drives to the far end of the floor, the lidar sweeps everything
        on the way, and the next far candidate is the other end — the whole
        floor is covered in ~25 steps instead of 60+.

        Two candidate families are merged and ranked together:

        (F) *frontier*: a free cell touching a genuinely unexplored region — an
            UNKNOWN cell with >= 17 of its 5x5 neighbours UNKNOWN ("deep
            unknown").  Thin '?' slivers (ray gaps, furniture edges) do not pass
            that test.  Frontier cells need >= 0.3 m clearance from obstacles.
            Ranked by ``distance - FRONTIER_SIZE_W * sqrt(component size)``: a
            frontier opening onto a *large* unexplored region beats a small
            pocket of almost-equal distance.

        (C) *coverage*: a free cell with >= 0.4 m clearance that is >= 1.2 m
            away from every point the robot has already travelled on this floor
            (0.5 m clusters).  This is what finds rooms the lidar already sees
            as free space but the robot never drove into (e.g. the kitchen
            behind the dining table): such rooms have no "deep unknown" frontier
            left, so the frontier-only hint kept pointing at unreachable slivers
            and the robot never got there.  Ranked by ``distance - COVERAGE_W *
            min(dt, COVERAGE_DT_CAP)`` where dt is the distance to the
            trajectory (a small weight: nearby unvisited free space is visited
            before far-away corridors, so the kitchen is reached early).

        Both families skip targets already reached or given up on
        (``meta.frontier_done``).  ``prefer_target`` keeps the previously hinted
        target (sticky) while it is still a valid candidate, so consecutive
        briefs do not zig-zag.  Paths that would squeeze through clearance < 4
        are kept only as a last-resort fallback.
        """
        floor = norm_floor(pose.get("floor"))
        g = self.grid(floor)
        cells, w, h = g.cells, g.w, g.h
        UNK, FR = UNKNOWN, FREE
        clear = g.clearance()
        px, pz = float(pose["x"]), float(pose["z"])
        done = self.meta.get("frontier_done") or []
        cands: list[tuple[float, float, float, float, int, str]] = []

        # (F) frontiers of genuinely unexplored space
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
        if deep:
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
            for (cx, cz, _cl, sz) in seen.values():
                if any(math.hypot(cx - float(b[0]), cz - float(b[1])) < 0.8 for b in done):
                    continue
                d = math.hypot(cx - px, cz - pz)
                if d < 0.6:
                    continue
                score = d - self.FRONTIER_SIZE_W * math.sqrt(float(sz))
                if bias_target is not None:
                    # R9.2: prefer frontiers that make progress toward the
                    # target (used when a skill pose has no route yet)
                    dtg = math.hypot(cx - float(bias_target[0]), cz - float(bias_target[1]))
                    score -= 0.35 * max(0.0, d - dtg)
                cands.append((score, d, cx, cz, sz, "F"))

        # (C) coverage: free cells the robot has never been near
        traj = [(float(t["x"]), float(t["z"])) for t in self.trajectory
                if norm_floor(t.get("floor")) == floor]
        traj.append((px, pz))
        cov_seen: dict[tuple[int, int], tuple[float, float, float, float]] = {}
        for iz in range(h):
            row = cells[iz]
            crow = clear[iz]
            for ix in range(w):
                if row[ix] != FR or crow[ix] < self.COVERAGE_CLEAR_MIN:
                    continue
                key = (ix // 5, iz // 5)
                if key in cov_seen:
                    continue
                cx, cz = g.cell_center(ix, iz)
                dt = min(math.hypot(cx - tx, cz - tz) for tx, tz in traj)
                if dt < self.COVERAGE_DT_MIN:
                    continue
                d = math.hypot(cx - px, cz - pz)
                if d < 0.8:
                    continue
                if any(math.hypot(cx - float(b[0]), cz - float(b[1])) < 0.8 for b in done):
                    continue
                cov_seen[key] = (d - self.COVERAGE_W * min(dt, self.COVERAGE_DT_CAP), d, cx, cz, dt)
        for (sc, d, cx, cz, _dt) in cov_seen.values():
            if bias_target is not None:
                dtg = math.hypot(cx - float(bias_target[0]), cz - float(bias_target[1]))
                sc -= 0.35 * max(0.0, d - dtg)
            cands.append((sc, d, cx, cz, 0, "C"))

        if not cands:
            self.last_frontier_hint = None
            if not deep:
                return {"found": False, "text": "本层已无明显未探索区域"}
            return {"found": False, "text": "附近没有可到达的未探索区域"}

        cands.sort()
        if prefer_far:
            # R9.12: far-first sweep — farthest candidate (capped) wins; among
            # candidates at/over the cap keep the original (nearest-first) score
            # as the tie-break so the robot does not zig-zag between two far ends.
            cands.sort(key=lambda c: (-min(float(c[1]), self.FAR_CAP), c[0]))
        sticky = None
        if prefer_target is not None:
            for cand in cands:
                if math.hypot(cand[2] - float(prefer_target[0]),
                              cand[3] - float(prefer_target[1])) <= 0.6:
                    if sticky is None or cand[0] < sticky[0]:
                        sticky = cand
            if sticky is not None:
                cands = [sticky] + [c for c in cands if c is not sticky]

        fallback = None
        for _score, _d, cx, cz, _sz, kind in cands[:16]:
            path = g.astar((px, pz), (cx, cz))
            if not path:
                continue
            legs = path_to_legs(path)
            total = sum(l["len"] for l in legs)
            if total < 0.6:
                continue
            hint = {"found": True, "distance_m": round(total, 1),
                    "target": (round(cx, 2), round(cz, 2)), "legs": legs,
                    "kind": kind,
                    "text": "约%.1fm：%s（%s）" % (
                        total, legs_hint(legs, pose, max_segments=max_segments),
                        "去未探明区域" if kind == "F" else "去还没走到过的区域")}
            if g.path_min_clear(path, clear) < 4:
                # reachable only through/near a gap the chassis might squeeze
                # through or graze (clearance 3 = 0.3 m < R_COLL 0.33 m); keep
                # it as a last resort in case every candidate is like that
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
              prefer_frontier: tuple[float, float] | None = None,
              prefer_far: bool = True) -> str:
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
        lms_here = [l for l in self.landmarks
                    if norm_floor(l.get("floor")) == floor and not l.get("bad")]
        lms_here.sort(key=lambda l: math.hypot(float(l["x"]) - x, float(l["z"]) - z))
        if lms_here:
            lines.append("地标(方位0°=正前 +左−右；位置=记录时位置)：")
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
        other = [l for l in self.landmarks
                 if norm_floor(l.get("floor")) != floor and not l.get("bad")]
        if other:
            lines.append("其他楼层：" + "；".join(
                "「%s」@%s%s" % (l["name"],
                                (self.floors.get(norm_floor(l.get("floor"))).label
                                 if norm_floor(l.get("floor")) in self.floors else str(l.get("floor"))),
                                (" " + str(l.get("desc") or "")[:14]) if l.get("desc") else "")
                for l in other[:3]))
        # R8: layered room memory (rooms → landmarks/views → topology)
        rooms_here = [r for r in self.rooms if r.get("floor") == floor]
        if rooms_here:
            cur = self.room_at(floor, x, z)
            lines.append("房间（分层记忆）：当前在 %s" % (
                ("%s「%s」" % (cur["id"], cur.get("label") or "房间")) if cur else "未分区"))
            for r in sorted(rooms_here, key=lambda r: str(r.get("id")))[:8]:
                lines.append("- " + self.room_line(r))
            rel = []
            for e in self.topology:
                if e.get("floor") == floor:
                    rel.append("%s↔%s(%s %.1fm)" % (
                        e["a"], e["b"], e.get("kind") or "门", float(e.get("width_m") or 0)))
            if rel:
                lines.append("房间关系：" + "；".join(rel[:8]))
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
                # already standing on the landmark: the 0.0 m route ("hold W 0")
                # is noise the model copies verbatim (run6 honest: 通行建议
                # showed "去「电梯口」约0.0m：前进0.0m≈hold W 0" and the model
                # stopped driving).  The landmark list already says 0.0m.
                if r.get("routable") and float(r.get("distance_m") or 0.0) < 0.3:
                    continue
                seen.add(r["name"])
                hints.append("- 去「%s」：%s%s" % (r["name"], r["text"], _batch_note(r["text"])))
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
                lines.append("探索建议（目标地标还没记到，先去未探明区域找）：" + fr["text"]
                             + _batch_note(fr["text"]))
        if explore_hint:
            fr = self.frontier_route(pose, prefer_target=prefer_frontier, prefer_far=prefer_far)
            if fr.get("found"):
                lines.append("探索建议（去未探明/还没走到过的区域，按记忆地图 A*）：" + fr["text"]
                             + _batch_note(fr["text"]))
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
            float(self.meta.get("total_travelled_m") or 0.0),
            len([l for l in self.landmarks if not l.get("bad")]),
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
                           "bad": bool(l.get("bad")), "steps": l.get("steps")}
                          for l in self.landmarks],
            "places": len(self.places), "edges": len(self.edges),
            "rooms": [{"id": r["id"], "floor": r["floor"], "label": r.get("label"),
                       "area_m2": r.get("area_m2"), "centroid": r.get("centroid"),
                       "landmarks": r.get("landmarks"), "views": len(r.get("views") or []),
                       "neighbors": r.get("neighbors")} for r in self.rooms],
            "topology": self.topology,
            "views": len(self.views),
            "trajectory_points": len(self.trajectory),
            "scans_integrated": self.meta.get("scans_integrated"),
            "total_travelled_m": self.meta.get("total_travelled_m"),
        }


# --------------------------------------------------------------------------- helpers

def move_ok(d: float) -> bool:
    return 0.0 < d <= 3.0


def _batch_note(text: str) -> str:
    """Imperative batching hint for multi-segment route texts.

    The model only batches when told explicitly ("请一次输出前 2 行"); a soft
    "可以一次输出 1~3 行" wording was measured to still produce 1 line.
    """
    if "→" in (text or ""):
        return "；请一次输出前 2 行（每行一个动作，照抄毫秒）"
    return ""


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
        L = float(leg["len"])
        # a heading error that is harmless on a 0.5 m nudge becomes a large
        # lateral drift on a long straight leg (run 7: 17 deg ignored on a
        # 5.2 m leg -> 1.5 m drift off the lane and off the map grid), so the
        # turn threshold tightens as the leg gets longer.
        thr = 20.0 if L < 1.0 else (12.0 if L < 2.5 else 8.0)
        seg = ""
        if abs(d) >= thr:
            tms = int(round(abs(d) * MS_PER_DEG / 10.0) * 10)
            seg += "%s%.0f°%s → " % ("左转" if d > 0 else "右转", abs(d),
                                     ("≈hold %s %d" % ("A" if d > 0 else "D", tms)) if ms else "")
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
