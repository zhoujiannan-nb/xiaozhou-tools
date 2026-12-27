# -*- coding: utf-8 -*-
"""Offline check of the --model-arm brief builder (no browser / no sidecar)."""
import sys
sys.path.insert(0, r"D:\mini-code-work\xiaozhou-tools\mini-code-omni\docs\deploy")
import omni_robot_7501 as R
from spatial_memory import HomeMap

class FakeRobot:
    honest = True
    supports_ground_truth = False
    supports_view_switch = False
    def __init__(self):
        self.det = {"name": "Food waste bag / 06", "source": "detector",
                    "fwd": 0.392, "left": 0.148, "up": 0.115}
    def object_pose(self, name):
        return dict(self.det) if ("Food" in name or "bag" in name) else None
    def read(self):
        return None

hm = HomeMap(None)
logs = []
sup = R.Supervisor(FakeRobot(), hm, lambda m: logs.append(m))
sup.model_arm = True
pose = {"x": 4.89, "z": -1.99, "yawDeg": 180.0, "floor": "L0"}

def tel(tip=(0.354, 0.140, 0.647), jd=(-0.0, -90.0, 90.0, 0.0, 2.8, 90.0), lift=0.0,
        grip=1.5708, held=(), sel=0, done=False, binned=False):
    return {"tip": {"fwd": tip[0], "left": tip[1], "up": tip[2]}, "jointsDeg": list(jd),
            "lift": lift, "grip": grip, "held": list(held), "sel": sel,
            "selName": "shoulder_pan", "done": done,
            "item": {"held": bool(held), "binned": binned}}

b = sup._arm_lines("pick", tel(), pose)
print("\n".join(b))
print("=" * 70)
t2 = tel(tip=(0.0, 0.140, 0.574), jd=(0.0, 100.0, 90.0, 0.0, 2.8, 90.0), lift=-0.236, sel=1)
b = sup._arm_lines("pick", t2, pose)
print(b[2])
print(b[4])
print("=" * 70)
t3 = tel(tip=(0.405, 0.148, 0.044), jd=(0.0, 100.0, -40.6, 17.2, 2.8, 30.0), lift=-0.236,
         grip=0.52, held=("Food waste bag / 06",), sel=5)
b = sup._arm_lines("pick", t3, pose)
print("\n".join(b[:5]))
print("stowed t3?", sup._arm_stowed(t3))
t4 = tel(tip=(0.354, 0.140, 0.65), jd=(0.0, -90.0, 90.0, 0.0, 2.8, 30.0), lift=0.0,
         grip=0.52, held=("Food waste bag / 06",), sel=1)
print("stowed t4?", sup._arm_stowed(t4))
b = sup._arm_lines("stow", t4, pose)
print(b[0])
print(b[1])
b = sup._arm_lines("drop", t4, pose)
print(b[0])
print(b[-1])
t5 = tel(held=(), grip=1.7)
b = sup._arm_lines("drop", t5, pose)
print(b)
print("arm_log:", len(sup.arm_log), "| last brief len:", len(sup.last_arm_brief))

# _skill_advance in model-arm mode only logs, never advances the calibrated idx
sup.skill = {"name": "pick", "idx": 0, "target": (4.9, -2.0)}
sup._skill_advance({"action": "hold", "key": "J", "ms": 1840})
sup._skill_advance({"action": "key", "key": "Digit2"})
print("skill idx after model actions:", sup.skill["idx"], "| log:", [x.get("action") for x in sup.skill_log])
# delta text after a key-select (pose unchanged): must explain it was only a selection
sup._arm_prev = None
sup._arm_lines("pick", tel(sel=0), pose)          # primes _arm_prev
sup._skill_advance({"action": "key", "key": "2"})
b = sup._arm_lines("pick", tel(sel=1), pose)
d = [x for x in b if x.startswith("上一步后")][0]
print("delta-after-key:", d)
assert "只是切换选中的关节" in d and "J2" in d
sup._skill_advance({"action": "hold", "key": "K", "ms": 300})
b = sup._arm_lines("pick", tel(sel=1), pose)
d = [x for x in b if x.startswith("上一步后")][0]
print("delta-after-hold-nochange:", d)
assert "没有让姿态变化" in d
print("OK")
