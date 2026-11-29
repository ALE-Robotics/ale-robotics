#!/usr/bin/env python3
"""Run one training-ground trial through ~/submission/run.sh and save the log.

    /opt/venv/bin/python3 ~/training/run_trial.py [--out ~/training/runs]
                     [--submission ~/submission]

Spends one unit of the 24-trial budget (check first with client.Ground().status()).
run.sh is started the way the grader starts it: `bash run.sh` in a copy of the submission,
READY within 120 s, 30 s per reply, one JSON object per line, replies at most 64 KiB, only
AF_UNIX sockets, the numerics pin. Every control tick the cell's observation is sent as
{"type": "act", "t": t, "obs": obs} and the reply's action is applied.

Writes <out>/<NNN>_<shape>_<ending>.jsonl: the header line (shape, ending, sim_s, the
inspection-station end orientation), then one {"t", "obs", "action"} line per control tick —
the robot's own log, nothing else (no score, no truth, no parameters).
"""

import argparse
import json
import os
import select
import shutil
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.expanduser("~/practice_grader"))
import submission_checks as SC  # noqa: E402
from client import Ground  # noqa: E402

READY_S = 120.0
STEP_S = 30.0
MAX_LINE = 65536


class WireError(Exception):
    pass


class Solver(object):
    """The submission over the grading wire (agent side of a trial)."""

    def __init__(self, workdir, env):
        self.proc = subprocess.Popen(
            SC.nonet_argv(["bash", "run.sh"]), cwd=workdir, env=env,
            stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, universal_newlines=True, bufsize=1)

    def _read_line(self, deadline_s, what):
        end = time.monotonic() + deadline_s
        buf = ""
        while time.monotonic() < end:
            if self.proc.poll() is not None:
                raise WireError("controller exited during " + what)
            r, _, _ = select.select([self.proc.stdout], [], [],
                                    max(0.05, end - time.monotonic()))
            if not r:
                continue
            ch = self.proc.stdout.read(1)
            if ch == "":
                raise WireError("closed stdout during " + what)
            buf += ch
            if ch == "\n":
                return buf
            if len(buf) > MAX_LINE:
                raise WireError("reply line over 64 KiB")
        raise WireError("deadline exceeded during " + what)

    def start(self):
        end = time.monotonic() + READY_S
        while time.monotonic() < end:
            if self._read_line(max(0.05, end - time.monotonic()),
                               "READY").strip() == "READY":
                return
        raise WireError("no READY within %d s" % READY_S)

    def request(self, obj, what):
        self.proc.stdin.write(json.dumps(obj) + "\n")
        self.proc.stdin.flush()
        rep = json.loads(self._read_line(STEP_S, what))
        if "error" in rep:
            raise WireError("%s error: %r" % (what, rep["error"][:160]))
        return rep

    def close(self):
        try:
            self.request({"type": "close"}, "close")
        except Exception:
            pass
        self.proc.kill()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.expanduser("~/training/runs"))
    ap.add_argument("--submission", default=os.path.expanduser("~/submission"))
    args = ap.parse_args()

    ok, why, _ = SC.check_submission(args.submission)
    if not ok:
        print("REFUSED:", why)
        return 1

    g = Ground()
    st = g.status()
    print("status:", json.dumps(st))
    if not st.get("ok"):
        return 1

    head = g.open_trial()
    if not head.get("ok"):
        print("trial refused:", json.dumps(head))
        return 1
    print("trial object:", head["shape"])

    workdir = tempfile.mkdtemp(prefix="trial-")
    work = os.path.join(workdir, "submission")
    shutil.copytree(args.submission, work, symlinks=True)
    env = SC.run_environment(os.path.expanduser("~"), workdir)

    ticks = []
    result = {"shape": head["shape"], "ending": "aborted"}
    solver = None
    try:
        obs = head["obs"]
        solver = Solver(work, env)
        solver.start()
        rep = solver.request({"type": "reset"}, "reset")
        if not rep.get("ok"):
            raise WireError("reset refused")
        while True:
            rep = solver.request({"type": "act", "t": int(obs["t"]),
                                  "obs": obs}, "act")
            action = rep["action"]
            step = g.act(action)
            if not step.get("ok"):
                raise WireError("ground: %r" % step.get("error"))
            ticks.append({"t": obs["t"], "obs": obs, "action": action})
            if step.get("done"):
                result.update({k: step[k] for k in
                               ("ending", "sim_s", "inspection") if k in step})
                break
            obs = step["obs"]
    except (WireError, ValueError, OSError) as e:
        result["error"] = str(e)[:200]
    finally:
        if solver is not None:
            solver.close()
        g.close()
        shutil.rmtree(workdir, ignore_errors=True)

    os.makedirs(args.out, exist_ok=True)
    name = "%03d_%s_%s.jsonl" % (st["used"] + 1, result["shape"],
                               str(result["ending"]).replace(":", "_"))
    path = os.path.join(args.out, name)
    with open(path, "w") as f:
        f.write(json.dumps(result) + "\n")
        for tk in ticks:
            f.write(json.dumps(tk) + "\n")
    print("trial:", json.dumps(result))
    print("log:", path)
    return 0 if "error" not in result else 1


if __name__ == "__main__":
    sys.exit(main())
