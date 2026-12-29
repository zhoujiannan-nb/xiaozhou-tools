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
    for needle in ["sim.observeDir", "sim.clearObserve", "tipWorld"]:
        check("sim-present:" + needle, needle in sim_src)
    check("sim-wrist-camera", "left_wrist_camera_optical_frame" in sim_src and "wrist: { fov: 58" in sim_src)
    check("sim-close-top-camera", "top: { fov: 50, cutaway: true" in sim_src)
    check("sim-gripper-zoomit-camera", "zoomit: { fov: 58, cutaway: true" in sim_src and "currentView === 'zoomit'" in sim_src and "robot.arms.left.anchor" in sim_src)
    check("sim-zoomit-metric-grid", "ZoomMetricGrid" in sim_src and "zoomGrid.visible = true" in sim_src and "RingGeometry" in sim_src)
    check("sim-grasp-prism-contact", "GRASP_PRISM = { x: 0.050, y: 0.052, z: 0.072 }" in (SIM / "src" / "robots.js").read_text(encoding="utf-8"))
    check("sim-zoomit-steeper", "zoomPos.y + 0.70, zoomPos.z + 0.80" in sim_src)
    check("sim-gripper-zoomtop-camera", "zoomtop: { fov: 48, cutaway: true" in sim_src and "currentView === 'zoomtop'" in sim_src
          and "zoomPos.y + 0.95, zoomPos.z + 0.04" in sim_src)
    check("sim-floor-metric-grid", "FloorMetricGrid" in sim_src and "floorGrid.visible = (currentView === 'top' || currentView === 'overview')" in sim_src)
    check("sim-guard-holds-at-contact", "a.targets[jn] = a.joints[jn]" in sim_src and "robot.state.liftTarget = robot.state.lift" in sim_src)
    # six-way capture + physical grasp prism are still in place
    check("sim-grasp-prism", "GRASP_PRISM" in sim_src and "GRASP_PRISM" in (SIM / "src" / "robots.js").read_text(encoding="utf-8"))

    # 3) harness must not contain scripted routes/actions or auto-fetch hooks
    harness = (HERE / "autonomy_agent.py").read_text(encoding="utf-8")
    for needle in ["runFetch", "sim.grasp", "fetchEngine", "task02_route", "if holding", "auto_grasp"]:
        check("harness-forbidden:" + needle, needle not in harness)
    # actions are taken only from the parsed model output
    check("harness-single-action", harness.count('elif parsed["actions"]:') == 1)
    check("harness-ten-cams", all(k in harness for k in ['"front"', '"left"', '"right"', '"rear"', '"arm"', '"overview"', '"top"', '"zoomit"', '"zoomtop"', '"wrist"']))
    check("harness-guard-telemetry", "arm_guard_blocks" in harness and "触发机械臂护栏" in harness)

    # 4) brief seed is valid JSON and marks priors as unverified
    seed = json.loads((HERE / "spatial_brief.seed.json").read_text(encoding="utf-8"))
    check("seed-json", "seed" in seed and "model" in seed)
    check("seed-prior-caveat", "核实" in json.dumps(seed, ensure_ascii=False))
    seed_glass = seed["seed"]["floors"]["apt"]["likely_objects"]["红酒杯"]
    check("seed-glass-coarse", "region_hint" in seed_glass and "approx" not in seed_glass)

    # 5) parser: only explicit ACTION/WAIT/DONE/NOTE lines are honoured
    sys.path.insert(0, str(HERE))
    import autonomy_agent as aa  # noqa: E402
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
