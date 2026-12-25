# -*- coding: utf-8 -*-
"""Deploy sidecar_session.py + run sidecar robot unit tests on gpu8.

v6 存档（原在临时工作目录，交付时移入 docs/deploy/gpu8/）：
  * 上传 docs/deploy/gpu8/sidecar_session.py → gpu8 /tmp/session_new.py → /data/models/deploy/qwen38-27b-vl/vision10fps/session.py
  * 重启 sidecar（start_sidecar_27b.sh），等 /health
  * 把同目录 test_sidecar_robot.py 送进容器跑 robot 自主模式单测（37 断言）
用法：python -X utf8 docs\deploy\gpu8\deploy_sidecar.py [--test-only]
"""
import hashlib
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
LOCAL = os.path.join(HERE, "sidecar_session.py")
TEST = os.path.join(HERE, "test_sidecar_robot.py")
HOST = "/data/models/deploy/qwen38-27b-vl/vision10fps/session.py"
CONT = "qwen-27b-sidecar"


def run(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", **kw)


def ssh(cmd, timeout=240):
    r = run(["ssh", "gpu8", cmd], timeout=timeout)
    return r.returncode, (r.stdout or "") + (r.stderr or "")


test_only = "--test-only" in sys.argv[1:]

if not test_only:
    md5 = hashlib.md5(open(LOCAL, "rb").read()).hexdigest()
    print("local md5:", md5)
    r = run(["scp", "-q", LOCAL, "gpu8:/tmp/session_new.py"])
    if r.returncode:
        print("scp session failed", r.stderr)
        sys.exit(1)

    # NOTE: /app/vision10fps is a read-only bind mount of the host dir, so copying
    # to the host path is enough; no docker cp needed (and docker cp is refused).
    rc, out = ssh("cp /tmp/session_new.py %s && md5sum %s /tmp/session_new.py && "
                  "docker exec %s python3 -c \"import sys; sys.path.insert(0,'/app'); "
                  "import vision10fps.session as S; print('import ok ROBOT_SYSTEM chars', len(S.ROBOT_SYSTEM))\""
                  % (HOST, HOST, CONT))
    print("upload:", out.strip())
    if rc:
        print("UPLOAD FAILED")
        sys.exit(1)

    rc, out = ssh("bash /data/models/deploy/qwen38-27b-vl/start_sidecar_27b.sh", timeout=240)
    print("restart:", (out or "").strip()[-600:])
    if rc:
        print("RESTART FAILED")
        sys.exit(1)

    # wait for sidecar health
    for _ in range(30):
        rc, out = ssh("curl -s -m 5 http://127.0.0.1:9012/health || true", timeout=30)
        if "ok" in out.lower():
            print("health:", out.strip()[:200])
            break
        time.sleep(2)
    else:
        print("health check not ok:", out[:200])

r = run(["scp", "-q", TEST, "gpu8:/tmp/test_sidecar_robot.py"])
if r.returncode:
    print("scp test failed", r.stderr)
    sys.exit(1)
rc, out = ssh("docker cp /tmp/test_sidecar_robot.py %s:/tmp/test_sidecar_robot.py && "
              "docker exec -i %s python3 - < /tmp/test_sidecar_robot.py" % (CONT, CONT), timeout=300)
print("---- unit test rc", rc, "----")
sys.stdout.flush()
print(out[-5000:])
