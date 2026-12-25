# -*- coding: utf-8 -*-
"""LEGACY (v4) — superseded by ``omni_demo_7501.py`` (v5: base36 shorthand,
per-step ~1.66 s, visible-window demo + 7501 viewer, 151.7 s / 154.9 s E2E).

Old v4 closed-loop supervisor for the omni vision agent (mini_code client :7501).
Kept for historical reference only: it uses the slow long-form ``hold KEY ms``
actions and the 62-action v4 route (9.6 min baseline).

Sends ONE literal action line per task (the 27B vision model copies it verbatim;
the sidecar skips its slow PLAN call for these instructions), waits for the
client to execute it, verifies the executed action against the intended one and
prints the real simulator state read over CDP (:9333).

Usage:
  python drive.py W:5000 W:1470 D:2856 RIDE ...
  tokens: W/D/A/S ms | K/J ms | E/Q ms | Digit2 (key tap) | RIDE (wait for lift)
"""
import json, os, sys, time, urllib.request
from playwright.sync_api import sync_playwright

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

BASE = "http://127.0.0.1:7501"
CDP = "http://127.0.0.1:9333"
TEMPLATE = "只输出这一行，数字逐位照抄不要改：\n%s\n下一步只输出 wait，不要重复，不要 done。"


def get(path, timeout=15):
    with urllib.request.urlopen(BASE + path, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def post(path, body, timeout=30):
    req = urllib.request.Request(BASE + path, data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


SIM_JS = r"""() => {
  const S = window.__SIM__; if (!S || !S.state) return {err:'no sim'};
  const s = S.state(), rt = s.robot;
  return {view:s.view, level:s.level, phase:s.lift.phase,
    x:+(+rt.x).toFixed(3), z:+(+rt.z).toFixed(3), yawDeg:+((+rt.yaw)*180/Math.PI).toFixed(2),
    liftMm:rt.liftMm, sel:rt.selected, selName:rt.selectedJoint, grip:+(+rt.gripper).toFixed(3),
    jointsDeg: rt.jointsDeg.map(v=>+v.toFixed(1)),
    held:(s.holding||[]).join(','), trash:s.trash, done:s.trashDone,
    item:{held:s.trashItem.held, binned:s.trashItem.binned, level:s.trashItem.level},
    odom:+(+rt.odometer).toFixed(2), toast:s.toast};
}"""


class Sup:
    def __init__(self):
        self.pw = sync_playwright().start()
        self.b = self.pw.chromium.connect_over_cdp(CDP, timeout=15000)
        self.pg = None
        for ctx in self.b.contexts:
            for page in ctx.pages:
                if "8787" in page.url:
                    self.pg = page

    def sim(self):
        return self.pg.evaluate(SIM_JS)

    def close(self):
        try:
            self.b.close()
        except Exception:
            pass
        try:
            self.pw.stop()
        except Exception:
            pass

    def state(self):
        s = get("/api/omni/session/state")
        rem = s.get("remote") or {}
        task = rem.get("task") or {}
        return {"active": task.get("active"), "busy": task.get("busy"), "id": task.get("id"),
                "steps": rem.get("steps") or [], "last_error": rem.get("last_error") or "",
                "stats": rem.get("stats") or {}, "events": rem.get("events") or []}


def fmt(ans):
    return str(ans or "").replace("\n", " ")[:100]


LAST_TID = 0


def run_action(sup, line, timeout=60.0):
    """Send one literal action, wait for this task's acked action step.
    Returns (act, rec, dt, state)."""
    global LAST_TID
    st = sup.state()
    for attempt in (1, 2):
        r = post("/api/omni/session/task", {"instruction": TEMPLATE % line})
        if not r.get("ok", True):
            print("  send failed:", r); time.sleep(0.5); continue
        t0 = time.time()
        tid = None
        while time.time() - t0 < timeout:
            st = sup.state()
            if tid is None and st["id"] != LAST_TID:
                tid = st["id"]
            if tid is None:
                time.sleep(0.1); continue
            mine = [rec for rec in st["steps"] if rec.get("task_id") == tid]
            for rec in mine:
                act = rec.get("action") or {}
                if str(act.get("action")) == "wait":
                    continue
                if ("executed" in rec) or rec.get("error"):
                    LAST_TID = tid
                    return act, rec, round(time.time() - t0, 2), st
            if st["active"] is False and not mine and time.time() - t0 > 3.0:
                # task stopped before any action (error) -> retry once
                print("  task ended without action:", fmt(st["last_error"]))
                break
            time.sleep(0.12)
        else:
            print("  TIMEOUT waiting for action '%s'" % line)
            return None, None, round(time.time() - t0, 2), st
    return None, None, 0.0, st


def main():
    global LAST_TID
    tokens = sys.argv[1:]
    sup = Sup()
    if sup.pg is None:
        print("no sim page"); return 1
    st0 = sup.state()
    LAST_TID = int(st0["id"] or 0)
    s = sup.sim()
    print("START x=%.3f z=%.3f yaw=%.1f lift=%d sel=%s grip=%.3f held=[%s] trash=%s lvl=%s" % (
        s["x"], s["z"], s["yawDeg"], s["liftMm"], s["selName"], s["grip"], s["held"], s["trash"], s["level"]))
    bad = 0
    for tok in tokens:
        if tok == "RIDE":
            t0 = time.time()
            while time.time() - t0 < 18:
                s = sup.sim()
                if s["view"] == "bins" and s["phase"] == "idle":
                    break
                time.sleep(0.25)
            s = sup.sim()
            print("RIDE  %.3f,%.3f yaw=%.1f lvl=%s phase=%s view=%s held=[%s]" % (
                s["x"], s["z"], s["yawDeg"], s["level"], s["phase"], s["view"], s["held"]))
            continue
        if tok.startswith("WAIT:"):
            time.sleep(float(tok.split(":")[1]))
            s = sup.sim()
            print("WAIT  x=%.3f z=%.3f yaw=%.1f held=[%s] trash=%s done=%s binned=%s toast=%s" % (
                s["x"], s["z"], s["yawDeg"], s["held"], s["trash"], s["done"], s["item"]["binned"], s["toast"][:40]))
            continue
        if tok.startswith("Digit"):
            line = "key " + tok[5:]
        else:
            line = "hold %s %s" % (tok.split(":")[0], tok.split(":")[1])
        act, rec, dt, st = run_action(sup, line)
        s = sup.sim()
        if act is None:
            print("STOP after '%s': no action executed" % line)
            print("  sim:", json.dumps(s, ensure_ascii=False)[:400])
            bad += 1
            break
        # compare intended
        ok = True
        if line.startswith("hold "):
            _, k, ms = line.split()
            ok = (act.get("action") == "hold" and str(act.get("key")).upper() == k.upper()
                  and int(act.get("ms") or 0) == int(ms))
        else:
            _, k = line.split()
            ok = (act.get("action") == "key"
                  and str(act.get("key")).upper().replace("DIGIT", "") == k.upper().replace("DIGIT", ""))
        print("%-16s %s %5.1fs -> x=%.3f z=%.3f yaw=%.1f lift=%d sel=%-13s grip=%.3f j=%s held=[%s] trash=%s%s" % (
            line, "OK " if ok else "MISMATCH(%s)" % json.dumps(act, ensure_ascii=False)[:60],
            dt, s["x"], s["z"], s["yawDeg"], s["liftMm"], s["selName"], s["grip"], s["jointsDeg"], s["held"], s["trash"],
            (" done=%s binned=%s" % (s["done"], s["item"]["binned"])) if s["done"] else ""))
        if not ok:
            print("STOP: model output differs from intended; inspect and correct.")
            bad += 1
            break
    print("END   x=%.3f z=%.3f yaw=%.1f lift=%d sel=%s grip=%.3f held=[%s] trash=%s done=%s binned=%s lvl=%s toast=%s" % (
        s["x"], s["z"], s["yawDeg"], s["liftMm"], s["selName"], s["grip"], s["held"], s["trash"], s["done"],
        s["item"]["binned"], s["level"], s["toast"][:40]))
    sup.close()
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
