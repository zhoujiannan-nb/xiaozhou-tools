# -*- coding: utf-8 -*-
"""Probe v6.1: arm camera inset (PiP) in the FPV feed — visibility, layout, human control."""
import json
import os
import subprocess
import time
import urllib.request

from playwright.sync_api import sync_playwright

HERE = os.path.dirname(os.path.abspath(__file__))
SIM_DIR = r"D:\mini-code-work\xiaozhou-tools\robot-home-sim"
port = 8787

PICK = [("hold", "KeyE", 1000), ("hold", "KeyK", 20), ("key", "Digit2"), ("hold", "KeyJ", 2020),
        ("key", "Digit3"), ("hold", "KeyK", 1260), ("key", "Digit4"), ("hold", "KeyJ", 160),
        ("key", "Digit6"), ("hold", "KeyK", 580), ("hold", "KeyQ", 780), ("key", "Digit2"),
        ("hold", "KeyK", 2020), ("key", "Digit3"), ("hold", "KeyJ", 1280), ("key", "Digit4"),
        ("hold", "KeyK", 160)]

HELPER = """() => {
    const S = window.__SIM__;
    window.__pip = () => {
        const s = S.state();
        const info = s.pip;
        const rect = info.rect || [0, 0, 0, 0];
        let tipNdc = null, tipScreen = null, toolNdc = null, inPip = false;
        if (info.rect) {
            const cam = new S.THREE.PerspectiveCamera(info.fov, info.aspect, 0.03, 40);
            cam.position.set(info.pos.x, info.pos.y, info.pos.z);
            cam.lookAt(new S.THREE.Vector3(info.look.x, info.look.y, info.look.z));
            cam.updateMatrixWorld(true);
            const tip = S.robot.armWorldTip('left').clone().project(cam);
            const tool = S.robot.linkGroups['left_tool0'].getWorldPosition(new S.THREE.Vector3()).project(cam);
            tipNdc = [+tip.x.toFixed(2), +tip.y.toFixed(2), +tip.z.toFixed(3)];
            toolNdc = [+tool.x.toFixed(2), +tool.y.toFixed(2), +tool.z.toFixed(3)];
            tipScreen = [Math.round(rect[0] + (tip.x * 0.5 + 0.5) * rect[2]), Math.round(rect[1] + (1 - (tip.y * 0.5 + 0.5)) * rect[3])];
            inPip = Math.abs(tip.x) <= 0.92 && Math.abs(tip.y) <= 0.88 && tip.z < 1;
        }
        const q = (sel) => { const el = document.querySelector(sel); if (!el) return null; const r = el.getBoundingClientRect(); return [Math.round(r.left), Math.round(r.top), Math.round(r.right), Math.round(r.bottom)]; };
        const dom = {};
        for (const [k, sel] of [['views', '.views'], ['env', '.env-mini'], ['dock', '.dock'], ['tele', '.telemetry'], ['fpvTop', '.fpv-top'], ['fpvFoot', '.fpv-foot'], ['bottom', '.bottombar'], ['armPip', '#armPip']]) dom[k] = q(sel);
        const pipEl = document.querySelector('#armPip');
        const overlap = [];
        if (info.visible && info.rect) {
            const r = info.rect;
            for (const [k, sel] of [['views', '.views'], ['env', '.env-mini'], ['dock', '.dock'], ['tele', '.telemetry'], ['fpvTop', '.fpv-top'], ['fpvFoot', '.fpv-foot'], ['bottom', '.bottombar'], ['topbar', '.topbar']]) {
                const b = q(sel);
                if (!b) continue;
                if (b[2] - b[0] < 4 || b[3] - b[1] < 4) continue;
                if (r[0] < b[2] && r[0] + r[2] > b[0] && r[1] < b[3] && r[1] + r[3] > b[1]) overlap.push(k);
            }
        }
        return {
            view: s.view, pip: info, cls: pipEl ? pipEl.className : null,
            pipDom: dom.armPip, dom, overlap, tipNdc, toolNdc, tipScreen, inPip,
            jointsDeg: s.arm.jointsDeg.map(v => +v.toFixed(1)), grip: +s.arm.gripper.toFixed(3),
            tipLocal: [+s.tipLocal.x.toFixed(3), +s.tipLocal.y.toFixed(3), +s.tipLocal.z.toFixed(3)],
            lift: +s.liftJoint.pos.toFixed(3), holding: s.holding, pipText: (document.querySelector('#armPipInfo') || {}).textContent,
        };
    };
}"""


def wait_http(url, timeout=20):
    t0 = time.time()
    while time.time() - t0 < timeout:
        try:
            with urllib.request.urlopen(url, timeout=2) as r:
                if r.status == 200:
                    return True
        except Exception:
            time.sleep(0.3)
    return False


def summarize(info):
    return {
        "pip": {"mode": info["pip"]["mode"], "vis": info["pip"]["visible"], "rect": info["pip"]["rect"], "pick": info["pip"]["pick"]},
        "cls": info["cls"], "overlap": info["overlap"], "tipNdc": info["tipNdc"], "toolNdc": info["toolNdc"],
        "tipScreen": info["tipScreen"], "inPip": info["inPip"], "jointsDeg": info["jointsDeg"], "grip": info["grip"],
        "tipLocal": info["tipLocal"], "lift": info["lift"], "holding": info["holding"], "view": info["view"],
    }


def act(page, a):
    if a[0] == "key":
        page.evaluate("(c) => { window.__SIM__.setKey(c, true); window.__SIM__.setKey(c, false); }", a[1])
    else:
        page.evaluate("""([c, ms]) => {
            const S = window.__SIM__;
            S.setKey(c, true); S.stepSim(ms / 1000.0, 1 / 60); S.setKey(c, false);
            S.stepSim(0.05, 1 / 60);
        }""", [a[1], a[2]])


node = subprocess.Popen(["node", "server.mjs", str(port)], cwd=SIM_DIR,
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
out = {}
try:
    assert wait_http("http://127.0.0.1:%d/" % port), "server did not come up"
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", headless=True,
                                     args=["--enable-unsafe-swiftshader"])
        page = browser.new_page(viewport={"width": 1280, "height": 800})
        page.goto("http://127.0.0.1:%d/?view=fpv" % port, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_function("window.__SIM_READY__ === true", timeout=120000)
        page.wait_for_timeout(1800)
        page.evaluate(HELPER)
        info = page.evaluate("() => window.__pip()")
        out["home"] = summarize(info)
        out["home"]["dom"] = info["dom"]
        print("HOME:", json.dumps(out["home"], ensure_ascii=False))
        page.screenshot(path=os.path.join(HERE, "v61_fpv_home.png"))

        # --- human control test (1-6 select, J/K turn, H home) ---
        page.evaluate("""() => {
            const S = window.__SIM__;
            S.resetWorld();
            S.teleport(4.89, -1.99, 0.0);
            S.stepSim(0.3, 1 / 60);
        }""")
        page.wait_for_timeout(400)
        out["manual"] = []
        j0 = page.evaluate("() => window.__pip()")
        out["manual"].append({"label": "before", **summarize(j0)})
        page.screenshot(path=os.path.join(HERE, "v61_manual_0_before.png"))
        for label, seq in [
            ("J2+500ms", [("key", "Digit2"), ("hold", "KeyJ", 500)]),
            ("J3-600ms", [("key", "Digit3"), ("hold", "KeyK", 600)]),
            ("J4+300ms", [("key", "Digit4"), ("hold", "KeyJ", 300)]),
            ("J6close", [("key", "Digit6"), ("hold", "KeyK", 450)]),
        ]:
            for a in seq:
                act(page, a)
            page.wait_for_timeout(350)
            inf = page.evaluate("() => window.__pip()")
            out["manual"].append({"label": label, **summarize(inf)})
            print("MANUAL %-9s -> %s" % (label, json.dumps(summarize(inf), ensure_ascii=False)))
            page.screenshot(path=os.path.join(HERE, "v61_manual_%s.png" % label))
        act(page, ("key", "KeyH"))
        page.evaluate("() => window.__SIM__.stepSim(2.4, 1/60)")
        page.wait_for_timeout(350)
        inf = page.evaluate("() => window.__pip()")
        out["manual"].append({"label": "HOME(H)", **summarize(inf)})
        print("MANUAL HOME -> ", json.dumps(summarize(inf), ensure_ascii=False))
        page.screenshot(path=os.path.join(HERE, "v61_manual_5_home.png"))

        # --- scripted pick skill: is the gripper in the inset through the whole pick? ---
        page.evaluate("""() => {
            const S = window.__SIM__;
            S.resetWorld();
            S.teleport(4.89, -1.99, 0.0);
            S.stepSim(0.3, 1 / 60);
        }""")
        page.wait_for_timeout(300)
        out["pick"] = []
        for i, a in enumerate(PICK):
            act(page, a)
            page.wait_for_timeout(150)
            inf = page.evaluate("() => window.__pip()")
            res = {"step": i + 1, "act": a, **summarize(inf)}
            out["pick"].append(res)
            print("PICK %2d %-5s %-7s %5s -> tipNdc=%s inPip=%s holding=%s grip=%.2f tipLocal=%s" % (
                i + 1, a[0], a[1], a[2] if len(a) > 2 else "", res["tipNdc"], res["inPip"], res["holding"], res["grip"], res["tipLocal"]))
            if i + 1 in (1, 4, 6, 9, 10, 11, 13, 16, 17):
                page.screenshot(path=os.path.join(HERE, "v61_pick_%02d.png" % (i + 1)))

        # --- street level: inset still renders on 1F ---
        page.evaluate("""() => {
            const S = window.__SIM__;
            S.setLevel('street', -3.2, 6.85, 0.0);
            S.stepSim(0.3, 1 / 60);
        }""")
        page.wait_for_timeout(500)
        inf = page.evaluate("() => window.__pip()")
        out["street"] = summarize(inf)
        print("STREET:", json.dumps(out["street"], ensure_ascii=False))
        page.screenshot(path=os.path.join(HERE, "v61_fpv_street.png"))

        # --- ?view=arm full screen ---
        page2 = browser.new_page(viewport={"width": 1280, "height": 800})
        page2.goto("http://127.0.0.1:%d/?view=arm" % port, wait_until="domcontentloaded", timeout=60000)
        page2.wait_for_function("window.__SIM_READY__ === true", timeout=120000)
        page2.wait_for_timeout(1800)
        page2.evaluate(HELPER)
        page2.evaluate("""() => { const S = window.__SIM__; S.resetWorld(); S.teleport(4.89, -1.99, 0.0); S.stepSim(0.3, 1/60); }""")
        page2.wait_for_timeout(400)
        out["view_arm"] = summarize(page2.evaluate("() => window.__pip()"))
        print("VIEW=ARM:", json.dumps(out["view_arm"], ensure_ascii=False))
        page2.screenshot(path=os.path.join(HERE, "v61_view_arm.png"))
        page2.close()

        # --- ?pip=off ---
        page3 = browser.new_page(viewport={"width": 1280, "height": 800})
        page3.goto("http://127.0.0.1:%d/?view=fpv&pip=off" % port, wait_until="domcontentloaded", timeout=60000)
        page3.wait_for_function("window.__SIM_READY__ === true", timeout=120000)
        page3.wait_for_timeout(1600)
        page3.evaluate(HELPER)
        out["pip_off"] = summarize(page3.evaluate("() => window.__pip()"))
        print("PIP=OFF:", json.dumps(out["pip_off"], ensure_ascii=False))
        page3.screenshot(path=os.path.join(HERE, "v61_fpv_pipoff.png"))
        page3.close()

        # --- 1000x880 (the visible-window size used by the demo) ---
        page4 = browser.new_page(viewport={"width": 1000, "height": 880})
        page4.goto("http://127.0.0.1:%d/?view=fpv" % port, wait_until="domcontentloaded", timeout=60000)
        page4.wait_for_function("window.__SIM_READY__ === true", timeout=120000)
        page4.wait_for_timeout(1800)
        page4.evaluate(HELPER)
        page4.evaluate("""() => { const S = window.__SIM__; S.resetWorld(); S.teleport(4.89, -1.99, 0.0); S.stepSim(0.3, 1/60); }""")
        page4.wait_for_timeout(500)
        inf4 = page4.evaluate("() => window.__pip()")
        out["vp_1000x880"] = summarize(inf4)
        out["vp_1000x880"]["dom"] = inf4["dom"]
        print("1000x880:", json.dumps(out["vp_1000x880"], ensure_ascii=False))
        page4.screenshot(path=os.path.join(HERE, "v61_fpv_1000x880.png"))
        page4.close()

        # --- 1600x1000 ---
        page5 = browser.new_page(viewport={"width": 1600, "height": 1000})
        page5.goto("http://127.0.0.1:%d/?view=fpv" % port, wait_until="domcontentloaded", timeout=60000)
        page5.wait_for_function("window.__SIM_READY__ === true", timeout=120000)
        page5.wait_for_timeout(1800)
        page5.evaluate(HELPER)
        inf5 = page5.evaluate("() => window.__pip()")
        out["vp_1600x1000"] = summarize(inf5)
        out["vp_1600x1000"]["dom"] = inf5["dom"]
        print("1600x1000:", json.dumps(out["vp_1600x1000"], ensure_ascii=False))
        page5.screenshot(path=os.path.join(HERE, "v61_fpv_1600x1000.png"))
        page5.close()

        page.close()
        browser.close()
    with open(os.path.join(HERE, "probe3.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
finally:
    node.terminate()
    try:
        node.wait(timeout=5)
    except Exception:
        node.kill()
