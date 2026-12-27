# -*- coding: utf-8 -*-
"""Probe: per-joint effect on the gripper tip (robot-local fwd/left/up) at a few arm poses."""
import json
import os
import subprocess
import time
import urllib.request

from playwright.sync_api import sync_playwright

HERE = os.path.dirname(os.path.abspath(__file__))
SIM_DIR = r"D:\mini-code-work\xiaozhou-tools\robot-home-sim"
port = 8771

JS = """() => {
  const S = window.__SIM__;
  const D = Math.PI / 180;
  const rad = (d) => d * D;
  const JN = ['shoulder_pan', 'shoulder_lift', 'elbow_flex', 'wrist_flex', 'wrist_roll', 'gripper'];
  const tip = () => { const t = S.state().tipLocal; return [ +t.z.toFixed(3), +t.x.toFixed(3), +t.y.toFixed(3) ]; }; // fwd,left,up
  const setPose = (arr) => {
    const v = {}; for (let i = 0; i < 6; i++) v[JN[i]] = rad(arr[i]);
    S.setArmPose('left', v); S.stepSim(1.4, 1/60);
  };
  const poses = {
    HOME: [-0, -90, 90, 0, 2.8, 90],
    B_J2p100: [0, 100, 90, 0, 2.8, 90],
    C_grasp: [-1.7, 100, -40.6, 17.2, 2.8, 90],
  };
  const out = {};
  S.resetWorld();
  S.teleport(4.89, -1.99, 0.0);
  S.stepSim(0.2, 1/60);
  for (const k of Object.keys(poses)) {
    out[k] = {};
    for (let j = 0; j < 6; j++) {
      out[k][j + 1] = {};
      for (const key of ['J', 'K']) {
        setPose(poses[k]);
        const a = tip(), ja = S.state().arm.jointsDeg[j];
        S.setKey('Digit' + (j + 1), true); S.setKey('Digit' + (j + 1), false);
        S.setKey('Key' + key, true); S.stepSim(0.2, 1/60); S.setKey('Key' + key, false);
        S.stepSim(0.12, 1/60);
        const b = tip(), jb = S.state().arm.jointsDeg[j];
        out[k][j + 1][key] = { dFwd: +(b[0] - a[0]).toFixed(3), dLeft: +(b[1] - a[1]).toFixed(3), dUp: +(b[2] - a[2]).toFixed(3), dDeg: +(jb - ja).toFixed(1) };
      }
    }
    setPose(poses[k]);
    out[k].tip = tip();
  }
  // lift effect at HOME
  setPose(poses.HOME);
  const a0 = tip(); S.setKey('KeyE', true); S.stepSim(0.4, 1/60); S.setKey('KeyE', false); S.stepSim(0.1, 1/60);
  const b0 = tip();
  out.liftE = { dFwd: +(b0[0]-a0[0]).toFixed(3), dLeft: +(b0[1]-a0[1]).toFixed(3), dUp: +(b0[2]-a0[2]).toFixed(3), lift: S.state().liftJoint.pos };
  S.resetWorld();
  return out;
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


node = subprocess.Popen(["node", "server.mjs", str(port)], cwd=SIM_DIR,
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
try:
    assert wait_http("http://127.0.0.1:%d/" % port)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", headless=True, args=["--enable-unsafe-swiftshader"])
        page = browser.new_page(viewport={"width": 1280, "height": 800})
        page.goto("http://127.0.0.1:%d/?view=fpv" % port, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_function("window.__SIM_READY__ === true", timeout=120000)
        page.wait_for_timeout(1200)
        res = page.evaluate(JS)
        print(json.dumps(res, ensure_ascii=False, indent=1))
        open(os.path.join(HERE, "probe4.json"), "w", encoding="utf-8").write(json.dumps(res, ensure_ascii=False, indent=1))
        browser.close()
finally:
    node.terminate()
    try:
        node.wait(timeout=5)
    except Exception:
        node.kill()
