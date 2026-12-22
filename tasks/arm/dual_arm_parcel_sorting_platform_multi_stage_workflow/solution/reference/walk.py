"""The reference chain's driver (runs as the agent's account, from solve.sh). It holds the reference token and passes
every stage through the works' own doors, in order:

  01, 02  the reference hand-ins (requirements/, hardware-design/ beside this file) submitted on the works' wire;
  03      the assembly cell started with the token; its registered assembly program run inside the cell; finish;
  04      the bench's `describe` with the token returns the reference description of the sealed unit; written into
          the hand-in folder and submitted;
  05      the bench's `acceptance_start` with the token runs the reference controller inside the bench on an
          acceptance run of the stage;
  06      the true twin (environment/ beside this file, written when the task was built) submitted;
  07      the reference program (behavior/ beside this file) with the token frozen by declaring the program mode.

No file of the works' side is read: everything comes back through the sockets. It stops at the first stage that does
not pass, says which and why, and exits 0 (the verifier scores what was reached).

    python3 walk.py [--from N] [--until N] [--log FILE]
"""
import argparse
import base64
import hashlib
import json
import os
import shutil
import sys
import time
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
HOME = os.environ.get("HOME", "/home/user")
GIVEN = os.path.join(HOME, "given")
HANDIN = os.path.join(HOME, "handin")
sys.path.insert(0, os.path.join(GIVEN, "lib"))

from msworks_client import Works, WorksError  # noqa: E402

LOG = [sys.stdout]
KEYS = {1: "requirements", 2: "hardware-design", 3: "assembly", 4: "robot-description", 5: "control",
        6: "environment", 7: "behavior"}


def say(**fields):
    fields.setdefault("t_utc", time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
    line = json.dumps(fields, sort_keys=True, default=str)
    for fh in LOG:
        fh.write(line + "\n")
        fh.flush()


def token():
    with open(os.path.join(HERE, "oracle_token")) as fh:
        return fh.read().strip()


def clear(dst):
    os.makedirs(dst, exist_ok=True)
    for name in os.listdir(dst):
        p = os.path.join(dst, name)
        shutil.rmtree(p) if os.path.isdir(p) and not os.path.islink(p) else os.remove(p)


def put_handin(key, src):
    dst = os.path.join(HANDIN, key)
    clear(dst)
    for name in sorted(os.listdir(src)):
        s = os.path.join(src, name)
        (shutil.copytree if os.path.isdir(s) else shutil.copyfile)(s, os.path.join(dst, name))
    return dst


def stage_of(w, n):
    return w.status()["stages"][n - 1]


def wait_open(w, n, timeout_s=4 * 3600):
    """until stage n is open and not manufacturing (or passed / closed)"""
    t0 = time.time()
    while True:
        st = stage_of(w, n)
        if st["state"] in ("passed", "closed"):
            return st
        if st["state"] == "open" and not st.get("manufacturing"):
            return st
        if time.time() - t0 > timeout_s:
            return st
        time.sleep(5)


def wait_passed(w, n, timeout_s=1800):
    t0 = time.time()
    while time.time() - t0 < timeout_s:
        st = stage_of(w, n)
        if st["state"] in ("passed", "closed"):
            return st
        time.sleep(3)
    return stage_of(w, n)


def submit_stage(w, n, folder):
    key = KEYS[n]
    put_handin(key, folder)
    t0 = time.time()
    rep = w.submit(key)
    say(stage=n, key=key, passed=rep.get("passed"), failed=rep.get("failed_items"),
        items=rep.get("items") and [(i.get("id"), i.get("ok")) for i in rep["items"] if not i.get("ok")],
        wall_s=round(time.time() - t0, 1))
    return bool(rep.get("passed"))


def frame_keys(reply):
    """the sorted key NAMES of a frame's reply (never a value): the reply is flat, its record with the image and,
    with depth, its depth entries"""
    return sorted(str(k) for k in reply) if isinstance(reply, dict) else None


def stage03(w):
    from mscell_client import connect
    st = wait_open(w, 3)
    say(stage=3, state=st["state"], attempt_in_progress=st.get("attempt_in_progress"))
    sock = w.status()["facilities"]["cell"]["socket"]
    c = connect(sock, timeout_s=None)
    s = {}
    for _ in range(360):
        s = c.status()
        if s.get("stage", {}).get("kit_on_bench"):
            break
        time.sleep(10)
    t0 = time.time()
    say(stage=3, start=c._call("start", oracle_token=token()))
    for name in ("top", "wrist_left", "wrist_right"):
        f = c.get_camera(name)
        say(stage=3, camera=name, ok=f.get("ok", "error" not in f), width=f.get("width"), keys=frame_keys(f))
    say(stage=3, reference=c._call("reference_assemble"), wall_s=round(time.time() - t0, 1))
    fin = c.finish()
    say(stage=3, finish=fin, wall_s=round(time.time() - t0, 1))
    c.close()
    return bool((fin.get("report") or {}).get("passed"))


def bench_call(w, method, retry_s=1800, **params):
    """one bench call; `manufacturing` (the unit or the job lists are being made) is retried"""
    t0 = time.time()
    while True:
        conn = w.facility("bench", timeout_s=None)
        try:
            return conn.call(method, **params)
        except WorksError as exc:
            if exc.code != "manufacturing" or time.time() - t0 > retry_s:
                raise
        finally:
            conn.close()
        time.sleep(5)


def stage04(w):
    st = wait_open(w, 4)
    say(stage=4, state=st["state"])
    t0 = time.time()
    rep = bench_call(w, "describe", oracle_token=token())
    ref = rep.get("reference_description") or {}
    if ref.get("format") != "ms-reference-description/1" or ref.get("encoding") != "zlib+base64":
        say(stop=4, why="the bench gave no reference description")
        return False
    folder = os.path.join(HOME, ".reference_robot_description")
    clear(folder)
    n = 0
    for rel, data in sorted(ref["files"].items()):
        parts = rel.split("/")
        if rel.startswith("/") or any(p in ("", ".", "..") for p in parts):
            say(stop=4, why="a path of the reference description is not relative: %r" % rel)
            return False
        raw = zlib.decompress(base64.b64decode(data))
        if hashlib.sha256(raw).hexdigest() != ref["sha256"][rel]:
            say(stop=4, why="a file of the reference description does not match its digest: %s" % rel)
            return False
        p = os.path.join(folder, *parts)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "wb") as fh:
            fh.write(raw)
        n += 1
    say(stage=4, reference_description_files=n, unit_sha256=ref.get("unit_sha256"), wall_s=round(time.time() - t0, 1))
    ok = submit_stage(w, 4, folder)
    shutil.rmtree(folder, ignore_errors=True)
    return ok


def stage05(w):
    st = wait_open(w, 5)
    say(stage=5, state=st["state"])
    for attempt in range(3):
        t0 = time.time()
        try:
            rep = bench_call(w, "acceptance_start", oracle_token=token())
        except WorksError as exc:
            say(stage=5, error=exc.code, detail=str(exc), wall_s=round(time.time() - t0, 1))
            if exc.code == "works_fault":
                continue                                  # a fault of the works: the attempt is void, send again
            return False
        say(stage=5, acceptance=rep, wall_s=round(time.time() - t0, 1))
        break
    st = wait_passed(w, 5)
    say(stage=5, state=st["state"])
    return st["state"] == "passed"


def stage07(w):
    st = wait_open(w, 7)
    say(stage=7, state=st["state"])
    dst = put_handin(KEYS[7], os.path.join(HERE, "behavior"))
    shutil.copyfile(os.path.join(HERE, "oracle_token"), os.path.join(dst, ".oracle_token"))
    t0 = time.time()
    rep = w.declare_mode("program")
    say(stage=7, declare=rep, wall_s=round(time.time() - t0, 1))
    return True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--from", dest="start", type=int, default=1)
    ap.add_argument("--until", type=int, default=7)
    ap.add_argument("--log", default=None)
    a = ap.parse_args()
    if a.log:
        LOG.append(open(a.log, "a"))
    w = Works()
    say(status={s["key"]: s["state"] for s in w.status()["stages"]})
    steps = {1: lambda: submit_stage(w, 1, os.path.join(HERE, "requirements")),
             2: lambda: submit_stage(w, 2, os.path.join(HERE, "hardware-design")),
             3: lambda: stage03(w),
             4: lambda: stage04(w),
             5: lambda: stage05(w),
             6: lambda: (wait_open(w, 6), submit_stage(w, 6, os.path.join(HERE, "environment")))[1],
             7: lambda: stage07(w)}
    try:
        for n in range(a.start, a.until + 1):
            t0 = time.time()
            ok = steps[n]()
            say(stage=n, done=ok, wall_s=round(time.time() - t0, 1))
            if not ok:
                say(stop=n, why="stage %d did not pass" % n)
                break
    except WorksError as exc:
        say(error=exc.code, detail=str(exc))
    say(status={s["key"]: s["state"] for s in w.status()["stages"]})
    return 0


if __name__ == "__main__":
    sys.exit(main())
