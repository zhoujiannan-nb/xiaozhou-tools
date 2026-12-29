"""Static / unit self-test for the simulator + (legacy) autonomy harness (no task execution).

Checks the red lines from AUTONOMY.md: the simulator page and harness must not
reintroduce scripted routes, fetch/auto-grasp helpers, or hard-coded task actions.
Also checks the current single on-body camera + manual-teleop contract and exercises
the model-output parser / model-authored brief storage that a re-adapted runner will use.

Run:  python -X utf8 autonomy/selftest.py
Exit code 0 = all checks passed.
"""
import io
import json
import re
import sys
from contextlib import redirect_stdout, redirect_stderr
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
    # single real on-body camera (D435 on the rear-left observation boom) + manual teleop UI
    main_js = (SIM / "src" / "main.js").read_text(encoding="utf-8")
    robots_js = (SIM / "src" / "robots.js").read_text(encoding="utf-8")
    html = (SIM / "index.dev.html").read_text(encoding="utf-8")
    check("sim-single-real-camera-onbody",
          "CAMERA_HOME: [0.14, 1.38 - LIFT_MAX, -0.28]" in robots_js
          and "CAMERA_PITCH: -28" in robots_js
          and "CAMERA_VFOV: 58" in robots_js
          and "return { x: ROBOT.CAMERA_HOME[0], y: ROBOT.CAMERA_HOME[1] + state.lift, z: ROBOT.CAMERA_HOME[2], pitchDeg: ROBOT.CAMERA_PITCH, vfov: ROBOT.CAMERA_VFOV, lookDistance: 2.0, width: 640, height: 480 };" in robots_js
          and "robot.setLift(0.364)" in main_js
          and "fpv: { fov: 58, cutaway: false, orbit: false }" in main_js
          and "yBase: 1.0159512694720901, z: -0.28, pitchDeg: -28, vfov: 58" in main_js
          and "y: 0.7075 + state.lift" not in robots_js
          and "yBase: 0.7075" not in main_js)
    # The stock URDF mount visual must not block the relocated feed: hidden and cloned onto
    # the lift carriage, with the visible D435 and support mast actually moved.
    check("sim-camera-visual-relocated",
          "camSrc.visible = false;" in robots_js
          and "camClone.name = 'camera_mount_observation_boom';" in robots_js
          and "camCarriage.add(camClone);" in robots_js
          and "boom.name = 'camera_observation_mast';" in robots_js)
    check("sim-single-camera-only",
          "const firstView = 'fpv';" in main_js
          and "ARM_PIP.mode = 'off';" in main_js
          and "name = 'fpv';" in main_js
          and "views: ['fpv']" in main_js
          and "armCam: { disabled: true" in main_js
          and "sim.setPip = () => 'off';" in main_js)
    check("sim-no-thirdperson-cam-ui",
          "data-view=" not in html
          and 'id="armPip"' not in html
          and 'id="fpvHud"' not in html
          and "<kbd>" not in html
          and "第三人称" not in html
          and "画中画" not in html)
    check("sim-manual-teleop-ui",
          all(s in html for s in [
              'id="joy-drive"', 'id="joy-arm"',
              'data-hold="liftUp"', 'data-hold="liftDown"',
              'data-hold="elbowExt"', 'data-hold="elbowFold"',
              'data-hold="wristUp"', 'data-hold="wristDown"',
              'data-hold="rollCCW"', 'data-hold="rollCW"',
              'data-grip="1"', 'data-grip="2"', 'data-grip="5"', 'data-grip="10"',
              'data-action="open"', 'data-action="home"', 'data-action="estop"']))
    check("sim-manual-teleop-wiring",
          "function teleopReset()" in main_js and "function teleopTakeControl()" in main_js
          and "setPointerCapture(pid)" in main_js and "pointerdown" in main_js
          and "robot.clampGrip(f)" in main_js and "teleop.openUntil" in main_js
          and "addRate('elbow_flex', -ARM_RATE)" in main_js
          and "addRate('shoulder_pan', ARM_RATE * tp.joy.arm.x)" in main_js
          and "robot.state.liftTarget = keepLift" in main_js)
    check("sim-manual-estop",
          "function emergencyStop()" in main_js and "halted = true" in main_js
          and "teleop.held.clear()" in main_js
          and "robot.state.speed = 0; robot.state.yawRate = 0" in main_js)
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
    check("harness-grip-actions",
          "GRIP_FORCE_KEYS = {1: \"Digit7\", 2: \"Digit8\", 5: \"Digit9\", 10: \"Digit0\"}" in harness
          and 'key == "GRIP"' in harness and 'key == "OPEN"' in harness
          and 'action.get("force"' in harness and 'action.get("force", action["ms"])' in harness)
    sys.path.insert(0, str(HERE))
    import autonomy_agent as aa  # noqa: E402
    # The 2026-12-29 user redirect paused the three-camera autonomous task.  The old
    # runner must say so and fail fast instead of silently running against the new sim.
    check("harness-legacy-notice",
          "未适配当前单路车载相机手动遥控版" in harness
          and "自主端到端任务已按用户要求暂缓" in harness)
    _buf = io.StringIO()
    with redirect_stdout(_buf), redirect_stderr(_buf):
        _rc = aa.main()
    check("harness-disabled-until-readapted",
          _rc == 2 and "未适配当前单路车载相机手动遥控版" in _buf.getvalue())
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
