"""Static / unit self-test for the autonomy harness (no task execution).

Checks the red lines from AUTONOMY.md: the simulator page and harness must not
reintroduce scripted routes, fetch/auto-grasp helpers, or hard-coded task actions.
Also exercises the model-output parser and the model-authored brief storage.

Run:  python -X utf8 autonomy/selftest.py
Exit code 0 = all checks passed.
"""
import io
import json
import re
import sys
from contextlib import redirect_stdout
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
SIM = REPO / "robot-home-sim"

FAILS = []
PASSES = []


def check(name, ok, detail=""):
    (PASSES if ok else FAILS).append(name)
    print(("PASS " if ok else "FAIL ") + name + ((" :: " + detail) if detail else ""))


def main():
    # 1) forbidden files must stay gone
    for rel in ["robot-home-sim/src/fetch.js", "robot-home-sim/src/fetch_agent.js",
                "mini-code-omni/docs/deploy/omni_demo_7501.py",
                "mini-code-omni/docs/deploy/task_agent.py",
                "mini-code-omni/docs/deploy/spatial_memory.py"]:
        check("removed:" + rel, not (REPO / rel).exists())

    # 2) forbidden simulator APIs / implementation strings
    sim_src = ""
    for p in list((SIM / "src").glob("*.js")) + [SIM / "index.dev.html"]:
        sim_src += p.read_text(encoding="utf-8", errors="ignore")
    for needle in ["sim.grasp", "runFetch", "createFetchEngine", "fetchEngine", "fetch_agent",
                   "sim.fetch", "searchFetch", "fetchable("]:
        check("sim-forbidden:" + needle, needle not in sim_src)
    # no force/prefer parameters left on the physical grasp helper
    check("sim-no-force-attach", "tryAttach(side, force" not in sim_src and "tryAttach(side, false" not in sim_src)
    # required observation + telemetry APIs exist
    for needle in ["sim.clearObserve", "tipWorld"]:
        check("sim-present:" + needle, needle in sim_src)
    # three-camera suite: front (driving), rear (reversing / cross-check), arm (work view)
    main_js = (SIM / "src" / "main.js").read_text(encoding="utf-8")
    robots_js = (SIM / "src" / "robots.js").read_text(encoding="utf-8")
    html = (SIM / "index.dev.html").read_text(encoding="utf-8")
    check("sim-driving-cams",
          "fpv: { fov: 70, cutaway: false, orbit: false }" in main_js
          and "rear: { fov: 70, cutaway: false, orbit: false }" in main_js
          and "function computeRearTargets" in main_js
          and "currentView === 'rear'" in main_js)
    check("sim-fpv-high-wide-fixed",
          "y: 1.42, z: 0.30, pitchDeg: -20, vfov: 70, lookDistance: 4.0" in robots_js)
    check("sim-arm-fixed-work-cam",
          "localToWorldPoint(0, 1.72, -0.25, outPos)" in main_js
          and "localToWorldPoint(0, 0.80, 0.55, outLook)" in main_js
          and "arm: { fov: 62, cutaway: false, orbit: false }" in main_js)
    check("sim-topbar-three-views",
          'data-view="fpv"' in html and 'data-view="rear"' in html and 'data-view="arm"' in html
          and 'data-view="overview"' not in html and 'data-view="bins"' not in html)
    # fixed force clamp levels and coarse contact prism
    check("sim-force-levels", "GRIP_FORCE_LEVELS = [1, 2, 5, 10]" in robots_js and "GRIP_FORCE_DEFAULT = 2" in robots_js)
    check("sim-grasp-prism-contact", "GRASP_PRISM = { x: 0.070, y: 0.085, z: 0.110 }" in robots_js)
    check("sim-fixed-force-clamp", "function gripSpecFor(it)" in robots_js and "function clampGrip(forceN)" in robots_js
          and "GRASP_CLOSE_ANGLE = 0.78" in robots_js and "function tryAttach(side)" in robots_js)
    check("sim-force-keys", "FORCE_KEYS = { Digit7: 1, Digit8: 2, Digit9: 5, Digit0: 10 }" in main_js
          and "robot.clampGrip(FORCE_KEYS[code])" in main_js)
    check("sim-guard-holds-at-contact", "a.targets[jn] = a.joints[jn]" in sim_src and "robot.state.liftTarget = robot.state.lift" in sim_src)

    # 3) harness must not contain scripted routes/actions or auto-fetch hooks
    harness = (HERE / "autonomy_agent.py").read_text(encoding="utf-8")
    for needle in ["runFetch", "sim.grasp", "fetchEngine", "task02_route", "if holding", "auto_grasp"]:
        check("harness-forbidden:" + needle, needle not in harness)
    # actions are taken only from the parsed model output
    check("harness-single-action", harness.count('elif parsed["actions"]:') == 1)
    check("harness-three-cams",
          'CAM_ORDER = ["front", "rear", "arm"]' in harness
          and '("front", "DRIVE_FRONT 驾驶前视", "fpv")' in harness
          and '("rear", "DRIVE_REAR 驾驶后视", "rear")' in harness
          and '("arm", "ARM 机械臂工作视", "arm")' in harness
          and "for name, label, view in CAM_SPECS:" in harness)
    check("harness-grip-actions",
          "GRIP_FORCE_KEYS = {1: \"Digit7\", 2: \"Digit8\", 5: \"Digit9\", 10: \"Digit0\"}" in harness
          and 'key == "GRIP"' in harness and 'key == "OPEN"' in harness
          and 'action.get("force"' in harness and 'action.get("force", action["ms"])' in harness)
    sys.path.insert(0, str(HERE))
    import autonomy_agent as aa  # noqa: E402
    sp = aa.SYSTEM_PROMPT
    check("harness-prompt-three-text",
          "三路" in sp and "GRIP" in sp and "OPEN" in sp and "文字空间记忆" in sp
          and "十路" not in sp and "zoomit" not in sp and "zoomtop" not in sp
          and "overview" not in sp and "全屋俯视" not in sp)
    check("harness-prompt-no-floorplan",
          "主卧 x≈" not in sp and "走廊 x≈" not in sp and "approx_bounds" not in sp
          and "seed 里的户型" not in sp)
    check("harness-guard-telemetry", "arm_guard_blocks" in harness and "触发机械臂护栏" in harness)

    # 4) brief seed is valid JSON and marks priors as unverified
    seed = json.loads((HERE / "spatial_brief.seed.json").read_text(encoding="utf-8"))
    check("seed-json", "seed" in seed and "model" in seed)
    check("seed-prior-caveat", "核实" in json.dumps(seed, ensure_ascii=False))
    seed_glass = seed["seed"]["floors"]["apt"]["likely_objects"]["红酒杯"]
    check("seed-glass-note", "note" in seed_glass and "红酒杯" in seed_glass["note"] and "1N" in seed_glass["note"])
    seed_txt = json.dumps(seed, ensure_ascii=False)
    check("seed-no-map-priors",
          "region_hint" not in seed_txt and "approx_bounds" not in seed_txt
          and "landmarks" not in seed_txt and "approx" not in seed_txt
          and "expected_furniture" not in seed_txt and "likely_rooms" not in seed_txt
          and set(seed["seed"]["floors"]["apt"].keys()) == {"likely_objects"})

    # 5) parser: only explicit ACTION/WAIT/DONE/NOTE lines are honoured
    out = ("NOTE room:客厅 = 有沙发\nSET summary = 测试\n"
           "NOTE task = 找杯子\nACTION D 800\n")
    p = aa.parse_output(out)
    check("parse-actions", p["actions"] == [("D", 800)], repr(p["actions"]))
    check("parse-notes", len(p["notes"]) == 3, repr(p["notes"]))
    bad = aa.parse_output("我去拿杯子\n")
    check("parse-rejects-chatter", not bad["actions"] and not bad["dones"] and not bad["notes"])
    done = aa.parse_output("DONE 已放到主卧\n")
    check("parse-done", done["dones"] and done["dones"][0].startswith("已放到主卧"))
    check("parse-no-extra-action", len(aa.parse_output("ACTION W 500\nACTION D 500\n")["actions"]) == 2)
    p2 = aa.parse_output("ACTION GRIP 2\nACTION OPEN 500\n")
    check("parse-grip-open", p2["actions"] == [("GRIP", 2), ("OPEN", 500)], repr(p2["actions"]))
    p3 = aa.parse_output("ACTION 2 J 1800\n")
    check("parse-select-move-compact", p3["actions"] == [("2+J", 1800)], repr(p3["actions"]))
    fb_c = aa.action_feedback({"key": "2+J", "ms": 1800}, {},
                              {"joints_deg": {"shoulder_lift": 95.0}, "tip_world": {"x": 1.0, "y": 9.5, "z": 0.0},
                               "tip_height_above_floor_m": 0.5, "holding": None})
    check("feedback-select-move-compact", "先选中 2 号关节" in fb_c and "joints_deg" in fb_c)
    fb_g = aa.action_feedback({"key": "GRIP", "force": 2, "ms": 120}, {},
                              {"grip_result": "已用2N夹住 红酒杯 B", "holding": "红酒杯 B", "gripper_rad": 0.3})
    fb_o = aa.action_feedback({"key": "OPEN", "ms": 500}, {"holding": "红酒杯 B"}, {"holding": None, "gripper_rad": 1.5})
    check("feedback-grip-open", "2N" in fb_g and "已用2N夹住" in fb_g and "夹爪已张开" in fb_o and "holding=None" in fb_o)

    # 6) storage: model text lands in the brief; duplicates are dropped, nothing is rewritten
    brief = json.loads((HERE / "spatial_brief.seed.json").read_text(encoding="utf-8"))
    tele = {"level": "apt", "x": 1.0, "z": 2.0, "heading_deg": 90.0, "facing": "东"}
    r1 = aa.apply_note(brief, tele, 1, "room", "客厅", "沙发在东侧", False)
    r2 = aa.apply_note(brief, tele, 2, "room", "客厅", "沙发在东侧", False)
    check("note-stored-verbatim", r1 is not None and brief["model"]["floors"]["apt"]["rooms"]["客厅"][-1]["text"] == "沙发在东侧")
    check("note-dedup", r2 is None)
    check("note-has-pose", brief["model"]["floors"]["apt"]["rooms"]["客厅"][-1]["pose"]["heading_deg"] == 90.0)

    # 7) compass mapping used by the prompt
    check("compass-north", aa.compass(0) == "北")
    check("compass-east", aa.compass(90) == "东")
    check("compass-south", aa.compass(180) == "南")
    check("compass-west", aa.compass(270) == "西")

    print("\n%d passed, %d failed" % (len(PASSES), len(FAILS)))
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
