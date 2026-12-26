"""Run your controller for one commissioning session on a development client (each session counts when it opens).

    /opt/venv/bin/python3 ~/commission/run_session.py --status
    /opt/venv/bin/python3 ~/commission/run_session.py --site d1 [--submission ~/submission] [--log FILE]

It starts `bash run.sh` in the submission folder the way the grader does (with only PATH, HOME, LANG and the numerics
variables set) and speaks the same wire to it: READY within 120 s, then {"type": "reset"}, then one
{"type": "act", "t": t, "obs": {...}} per step (an answer within 30 s), then {"type": "close"}. The observations come
from the commissioning service (the graded servicing model on a development client); your controller's actions go
back to it. No step is asked twice here (the grader's repeated steps are not part of a session). At the end it
prints the service's message (why the session ended), the steps and your controller's time. The log (--log, default
~/commission/logs/session_<time>.jsonl) has one line per step: t, the navigation readings, the fuel, the arm's
readings, the tool, the latches, the tool temperature, the transfer totaliser and the action; no frames (save the
ones you want from inside your controller, to stderr or files).
"""

import argparse
import json
import os
import select
import socket
import stat
import subprocess
import sys
import time

SOCKET = "/run/satsvc/commission.sock"
NUMERICS = {"OPENBLAS_CORETYPE": "Haswell", "OPENBLAS_L2_SIZE": "256", "OPENBLAS_NUM_THREADS": "1",
            "OMP_NUM_THREADS": "1", "NPY_DISABLE_CPU_FEATURES": "X86_V4 AVX512_ICL AVX512_SPR", "OPENCV_IPP": "avx2"}


class Line(object):
    def __init__(self, sock):
        self.sock, self.buf = sock, b""

    def read(self, timeout=600.0):
        deadline = time.monotonic() + timeout
        while b"\n" not in self.buf:
            left = deadline - time.monotonic()
            if left <= 0:
                raise RuntimeError("the commissioning service did not answer")
            r, _, _ = select.select([self.sock], [], [], left)
            if not r:
                continue
            chunk = self.sock.recv(1 << 20)
            if not chunk:
                raise RuntimeError("the commissioning service closed the connection")
            self.buf += chunk
        line, self.buf = self.buf.split(b"\n", 1)
        return json.loads(line.decode("utf-8"))

    def send(self, obj):
        self.sock.sendall((json.dumps(obj) + "\n").encode("utf-8"))


def connect():
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.connect(SOCKET)
    return s, Line(s)


MAX_SUBMISSION_BYTES = 200 * 1024 * 1024
MAX_SUBMISSION_FILES = 5000
MAX_LINE = 1 << 22


def valid_tree(folder):
    """Allow a bounded tree of regular files and directories with a top-level run.sh."""
    found_entry = False
    size = files = directories = 0
    stack = [(folder, 0)]
    try:
        if not stat.S_ISDIR(os.lstat(folder).st_mode):
            return False
        while stack:
            path, depth = stack.pop()
            with os.scandir(path) as entries:
                for item in entries:
                    st = item.stat(follow_symlinks=False)
                    if stat.S_ISDIR(st.st_mode):
                        directories += 1
                        if directories > 5000 or depth >= 64:
                            return False
                        stack.append((item.path, depth + 1))
                    elif stat.S_ISREG(st.st_mode) and st.st_nlink == 1:
                        files += 1
                        size += st.st_size
                        if files > MAX_SUBMISSION_FILES or size > MAX_SUBMISSION_BYTES:
                            return False
                        if depth == 0 and item.name == "run.sh":
                            found_entry = True
                    else:
                        return False
    except OSError:
        return False
    return found_entry


class ControllerReplies:
    """Read a full line by one deadline, preserving buffered data across replies."""

    def __init__(self, proc):
        self.fd = proc.stdout.fileno()
        self.pending = bytearray()

    def read(self, timeout):
        deadline = time.monotonic() + timeout
        offset = 0
        while True:
            end = self.pending.find(b"\n", offset)
            if end >= 0:
                line = self.pending[:end + 1]
                del self.pending[:end + 1]
                return line.decode("utf-8")
            offset = len(self.pending)
            if offset > MAX_LINE:
                raise RuntimeError("controller reply exceeds 4 MiB")
            left = deadline - time.monotonic()
            if left <= 0 or not select.select([self.fd], [], [], left)[0]:
                raise RuntimeError("controller reply timed out")
            block = os.read(self.fd, min(65536, MAX_LINE + 1 - offset))
            if not block:
                raise RuntimeError("controller exited before completing a line")
            self.pending.extend(block)

    def reset(self):
        reply = json.loads(self.read(30.0))
        if not isinstance(reply, dict) or reply.get("ok") is not True:
            raise RuntimeError("expected a successful reset acknowledgement")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--site")
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--submission", default=os.path.expanduser("~/submission"))
    ap.add_argument("--log")
    a = ap.parse_args()
    if a.status:
        s, c = connect()
        c.send({"type": "open", "status": True})
        print(json.dumps(c.read(30.0)))
        return
    if not a.site:
        sys.exit("--site is required (see --status for the development clients)")
    a.submission = os.path.abspath(a.submission)
    if not valid_tree(a.submission):
        sys.exit("invalid submission tree or missing run.sh in %s" % a.submission)
    entry = os.path.join(a.submission, "run.sh")
    logdir = os.path.expanduser("~/commission/logs")
    os.makedirs(logdir, exist_ok=True)
    logpath = a.log or os.path.join(logdir, "session_%s.jsonl" % time.strftime("%Y%m%d_%H%M%S"))
    env = dict(NUMERICS, PATH="/opt/venv/bin:/usr/local/bin:/usr/bin:/bin", HOME=os.path.expanduser("~"),
               LANG="C.UTF-8")
    proc = subprocess.Popen(["bash", entry], cwd=a.submission, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            universal_newlines=True, bufsize=1, env=env, start_new_session=True)
    replies = ControllerReplies(proc)
    ctl_s = 0.0
    t0 = time.monotonic()
    try:
        while True:
            line = replies.read(120.0 - (time.monotonic() - t0))
            if line.strip() == "READY":
                break
        ctl_s += time.monotonic() - t0
        s, c = connect()
        c.send({"type": "open", "site": a.site})
        hello = c.read(120.0)
        if not hello.get("ok"):
            sys.exit("not opened: %s" % hello.get("error"))
        print("session %d on client %s (%d left after this one)" % (hello["session"], a.site, hello["sessions_left"]),
              file=sys.stderr)
        t1 = time.monotonic()
        proc.stdin.write(json.dumps({"type": "reset"}) + "\n")
        proc.stdin.flush()
        replies.reset()
        ctl_s += time.monotonic() - t1
        msg = c.read()
        t = 0
        with open(logpath, "w") as lg:
            while True:
                obs = msg["obs"]
                t1 = time.monotonic()
                proc.stdin.write(json.dumps({"type": "act", "t": t, "obs": obs}) + "\n")
                proc.stdin.flush()
                reply = json.loads(replies.read(30.0))
                ctl_s += time.monotonic() - t1
                if not isinstance(reply, dict) or "action" not in reply:
                    raise RuntimeError("expected a controller action")
                action = reply["action"]
                rec = {"t": t, "action": action}
                for k in ("nav", "fuel", "arm", "tool", "gripper_closed", "latch", "tool_temp", "transferred_s"):
                    rec[k] = obs.get(k)
                lg.write(json.dumps(rec) + "\n")
                c.send({"action": action})
                msg = c.read()
                t += 1
                if "over" in msg:
                    print(json.dumps({"over": msg["over"], "steps": t, "controller_seconds": round(ctl_s, 1),
                                      "log": logpath}))
                    break
    finally:
        try:
            proc.stdin.write(json.dumps({"type": "close"}) + "\n")
            proc.stdin.flush()
            proc.wait(timeout=10)
        except Exception:  # noqa: BLE001
            try:
                os.killpg(proc.pid, 9)
            except OSError:
                pass


if __name__ == "__main__":
    main()
