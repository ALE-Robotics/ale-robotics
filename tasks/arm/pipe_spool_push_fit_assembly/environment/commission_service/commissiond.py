"""Commissioning service of pipe_spool_push_fit_assembly: development benches the agent may work on before it hands in.

It runs as its own account (`spoolbench`), from a folder the agent's account cannot read (this code, the simulator,
the development units, the ledger), and answers on a UNIX socket with the cell's public wire only: the observation a
controller gets when it is graded, nothing else. No ground truth (no pose of a part, no state of a socket, no word on
whether a pipe has passed an O-ring, whether a joint is home or whether it was made on a support, no unit property),
no credit, no word on how a spool came out. A bench ends by the public rules only (the controller's `"done": true`
followed by HOLD steps in which both arms are commanded still with their hands as they are, an unstable simulation),
never because a job is complete: the credit rule is not in this folder. A bench is not stopped by the cycle time
(CYCLE_STEPS, a graded episode's limit): it runs on, and from that step on every reply says `cycle_time_passed`.

The benches are other batches of the same fittings (bench.json: development units drawn over the documents' ranges,
none of them a scored unit; tests/review/dev_units.py), each with EPISODES development episodes (`episode` 0, 1, 2,
...: the seed is a hash of the unit's id and that number, so asking for the same one again stages the same bench
again; the repository test checks every one of them against the scored episodes).

The window is bench time: WINDOW_STEPS control steps in all, RESET_STEPS charged for staging a bench, at most
MAX_BENCHES connections at a time. The count is kept in state/ledger.json under a lock, so it survives reconnects
and a restart of this service.

Wire: one JSON object per line. Request {"id": ..., "method": ..., "params": {...}}, reply {"id": ..., "result": {...}}
or {"id": ..., "error": code, "detail": text}. Methods: status, reset {unit, episode}, step {action}, look {cams}
(the cameras now, no step; the arms' readings are the last observation's), probe (a perturbed copy of the last
observation, as the grader's repeated requests carry), close.

Commissioning ends when the graded episode starts (the dual mode's rule O13, docs/dual-mode-scoring.md): offline, a
controller is commissioned before it is graded, never during its graded run. The graded episode's service
(environment/setup/online/graded_service.py) writes the flag GRADED_FLAG the moment the agent starts the graded episode
(before anything of it is served), in a directory only that service's account can write. From then on this service
ends every open bench (a bench waiting for its next request looks at the flag at least once a second; the bench's
pending steps are booked) and answers every request but `close`, on an open connection or a new one, with
{"error": "commissioning_closed"}, then closes the connection; commission_status.json says commissioning_closed. A flag
that cannot be checked counts as set.
"""

import fcntl
import hashlib
import json
import os
import resource
import select
import signal
import socket
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import numpy as np  # noqa: E402

import spool_env as E  # noqa: E402
import spool_sim as S  # noqa: E402

SOCK_DIR = "/run/spoolbench"
SOCK = os.path.join(SOCK_DIR, "commission.sock")
STATUS = os.path.join(SOCK_DIR, "commission_status.json")
STATE = os.path.join(HERE, "state")
LEDGER = os.path.join(STATE, "ledger.json")
LOCK = os.path.join(STATE, "ledger.lock")
with open(os.path.join(HERE, "bench.json")) as _f:
    BENCH = json.load(_f)
UNITS = BENCH["units"]
WINDOW_STEPS = int(BENCH["window_steps"])
RESET_STEPS = int(BENCH["reset_steps"])
MAX_BENCHES = int(BENCH["max_benches"])
EPISODES = int(BENCH["episodes"])                 # development episodes per unit: numbers 0 .. EPISODES - 1
CYCLE_STEPS = int(BENCH["cycle_steps"])           # a graded episode's step limit (tests/episode.py)
HOLD = int(BENCH["hold"])
SILENCE_S = float(BENCH["silence_s"])
MAX_LINE = 1 << 16
FLUSH = 50
PUBLIC = ("status", "reset", "step", "look", "probe", "close")
GRADED_FLAG = "/run/spoolbench-graded/flags/started"
FLAG_POLL_S = 1.0
CLOSED = ("the graded episode has started: commissioning has ended for this session (commissioning ends when the "
          "graded episode starts)")


def commissioning_closed():
    """True once the graded episode has started (GRADED_FLAG exists); a flag that cannot be checked counts as set."""
    try:
        os.stat(GRADED_FLAG)
        return True
    except FileNotFoundError:
        return False
    except OSError:
        return True


def episode_seed(unit, number):
    """The 64-bit seed of development episode `number` of `unit` (never a scored episode's: tests check)."""
    h = hashlib.blake2b(("pipe_spool_push_fit_assembly commissioning|%s|%d" % (unit, int(number))).encode(),
                        digest_size=8)
    return int.from_bytes(h.digest(), "little")


def hold_action(obs, action):
    """The hold after the action that says done, as a graded episode holds (tests/episode.py): each arm a joint step to
    the joint angles of the observation after that action, each gripper at that action's command."""
    act = {"cams": 0}
    for s in ("l", "r"):
        a = action[s]
        grip = float(a[7] if len(a) == 8 else a[6])
        act[s] = [float(x) for x in obs[s]["q"]] + [float(min(1.0, max(-1.0, grip)))]
    return act


def ledger(delta_steps=0, delta_resets=0):
    """Add to the ledger under its lock; returns the totals."""
    with open(LOCK, "a+") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        try:
            with open(LEDGER) as f:
                led = json.load(f)
        except (OSError, ValueError):
            led = {"steps_used": 0, "resets": 0}
        led["steps_used"] = int(led["steps_used"]) + int(delta_steps)
        led["resets"] = int(led["resets"]) + int(delta_resets)
        tmp = LEDGER + ".tmp"
        with open(tmp, "w") as f:
            json.dump(led, f)
        os.replace(tmp, LEDGER)
        return led


def write_status(open_benches):
    led = ledger()
    tmp = STATUS + ".tmp"
    with open(tmp, "w") as f:
        json.dump({"window_steps": WINDOW_STEPS, "steps_used": led["steps_used"],
                   "steps_left": max(0, WINDOW_STEPS - led["steps_used"]), "resets": led["resets"],
                   "reset_steps": RESET_STEPS, "max_benches": MAX_BENCHES, "benches_open": open_benches,
                   "units": sorted(UNITS), "episodes": EPISODES, "cycle_steps": CYCLE_STEPS,
                   "commissioning_closed": commissioning_closed()}, f)
    os.chmod(tmp, 0o644)
    os.replace(tmp, STATUS)


class Bench(object):
    """One connection: one bench at a time, staged by `reset`, stepped by `step`."""

    def __init__(self, conn):
        self.conn = conn
        self.buf = b""
        self.env = None
        self.unit = None
        self.obs = None
        self.done = True
        self.pending = 0
        self.rng = np.random.default_rng()

    # -- the wire
    def read(self):
        deadline = time.monotonic() + SILENCE_S
        while b"\n" not in self.buf:
            if self.env is not None and commissioning_closed():
                self.end_bench()                # O13: the graded episode has started; the open bench ends now
            left = deadline - time.monotonic()
            if left <= 0:
                return None
            ready, _, _ = select.select([self.conn], [], [], min(left, FLAG_POLL_S))
            if not ready:
                continue
            chunk = self.conn.recv(65536)
            if not chunk or len(self.buf) + len(chunk) > MAX_LINE:
                return None
            self.buf += chunk
        line, self.buf = self.buf.split(b"\n", 1)
        try:
            msg = json.loads(line.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            return None
        return msg if isinstance(msg, dict) else None

    def send(self, rid, result=None, error=None, detail=None):
        msg = {"id": rid, "result": result} if error is None else {"id": rid, "error": error, "detail": detail}
        self.conn.sendall((json.dumps(msg) + "\n").encode("utf-8"))

    # -- the bench
    def wire(self, obs):
        w = E.to_wire(obs)
        w["unit"] = self.unit
        return w

    def flush(self, force=False):
        if self.pending and (force or self.pending >= FLUSH):
            ledger(delta_steps=self.pending)
            self.pending = 0

    def left(self):
        return max(0, WINDOW_STEPS - ledger()["steps_used"] - self.pending)

    def end_bench(self):
        """O13: the bench ends where it stands (its steps booked, its render process closed); no request reaches it."""
        self.flush(force=True)
        if self.env is not None:
            self.env.close()
        self.env = None
        self.done = True

    def passed(self):
        return bool(self.env is not None and self.env.t >= CYCLE_STEPS)

    def reset(self, params):
        unit, number = params.get("unit"), params.get("episode", 0)
        if unit not in UNITS or isinstance(number, bool) or not isinstance(number, int) or not 0 <= number < EPISODES:
            return None, "bad_params", "unit is one of {} and episode an integer from 0 to {}".format(
                sorted(UNITS), EPISODES - 1)
        self.flush(force=True)
        if self.left() < RESET_STEPS + 1:
            return None, "commissioning_window_used", "no bench time is left"
        ledger(delta_steps=RESET_STEPS, delta_resets=1)
        if self.env is not None:
            self.env.close()
        self.unit = unit
        self.env = E.SpoolEnv(UNITS[unit], unit, render=True)
        self.obs = self.env.reset(episode_seed(unit, number))
        self.done = False
        return {"obs": self.wire(self.obs), "unit": unit, "episode": number, "steps_left": self.left(),
                "cycle_time_passed": False}, None, None

    def step(self, params):
        if self.env is None or self.done:
            return None, "no_episode", "stage a bench with reset first (the last episode is over)"
        action = params.get("action")
        try:
            a = E.check_action(action)
        except (ValueError, TypeError, KeyError, OverflowError):
            return None, "malformed_action", ('{"l": [...], "r": [...], "cams": 0-31, "done": true or false}: each '
                                              'arm 7, 14 or 8 finite numbers')
        if self.left() < 1:
            self.done = True
            return None, "commissioning_window_used", "no bench time is left"
        self.obs = self.env.step(action)
        self.pending += 1
        ended = None
        if self.env.unstable():
            ended = "unstable simulation (it would score the episode 0)"
        elif a["done"]:
            # as a graded episode ends: both arms commanded still, their hands as they are, for HOLD steps (charged),
            # then the bench is over
            hold = hold_action(self.obs, a)
            for _ in range(min(HOLD, max(0, self.left()))):
                self.obs = self.env.step(hold)
                self.pending += 1
                if self.env.unstable():
                    break
            ended = "unstable simulation (it would score the episode 0)" if self.env.unstable() else "done"
        self.done = ended is not None
        self.flush(force=self.done)
        return {"obs": self.wire(self.obs), "done": self.done, "ended": ended, "steps_left": self.left(),
                "cycle_time_passed": self.passed()}, None, None

    def look(self, params):
        cams = params.get("cams", S.ALL_CAMS)
        if self.env is None or isinstance(cams, bool) or not isinstance(cams, int) or not 0 <= cams <= S.ALL_CAMS:
            return None, "no_episode" if self.env is None else "bad_params", "stage a bench first; cams is 0-31"
        # the cameras now, their noise from this bench's own stream (the episode's stays as a graded run's); the arms'
        # readings are the last observation's, not read again
        obs = dict(self.obs)
        for cam in E.CAMS:
            if cams & S.CAMERA_BITS[cam]:
                obs[cam] = S.render(self.env.w, cam, self.rng, self.env.renderers)
            else:
                obs[cam] = np.zeros((0, 0, 3), np.uint8)
        return {"obs": self.wire(obs), "cycle_time_passed": self.passed()}, None, None

    def probe(self):
        if self.env is None or self.obs is None:
            return None, "no_episode", "stage a bench with reset first"
        other = self.env.perturbed_observation(self.obs, np.random.default_rng(int(self.rng.integers(2 ** 63))))
        return {"obs": self.wire(other), "cycle_time_passed": self.passed()}, None, None

    def serve(self):
        try:
            while True:
                msg = self.read()
                if msg is None:
                    break
                rid, method, params = msg.get("id"), msg.get("method"), msg.get("params") or {}
                if method not in PUBLIC or not isinstance(params, dict):
                    self.send(rid, error="forbidden", detail="methods: " + ", ".join(PUBLIC))
                    continue
                if method == "close":
                    self.send(rid, result={"closed": True})
                    break
                if commissioning_closed():      # O13: no request is served once the graded episode has started
                    self.end_bench()
                    self.send(rid, error="commissioning_closed", detail=CLOSED)
                    break
                if method == "status":
                    led = ledger()
                    self.send(rid, result={"window_steps": WINDOW_STEPS,
                                           "steps_left": max(0, WINDOW_STEPS - led["steps_used"] - self.pending),
                                           "resets": led["resets"], "reset_steps": RESET_STEPS,
                                           "max_benches": MAX_BENCHES, "units": sorted(UNITS),
                                           "episodes": EPISODES, "cycle_steps": CYCLE_STEPS})
                    continue
                try:
                    result, error, detail = (self.reset(params) if method == "reset" else
                                             self.step(params) if method == "step" else
                                             self.look(params) if method == "look" else self.probe())
                except Exception:  # noqa: BLE001 - the bench's own fault: no cause is told
                    self.done = True
                    result, error, detail = None, "bench_fault", "the bench stopped; stage it again"
                if error is None:
                    self.send(rid, result=result)
                else:
                    self.send(rid, error=error, detail=detail)
        except (OSError, ValueError):
            pass
        finally:
            self.flush(force=True)
            if self.env is not None:
                self.env.close()


def main():
    os.umask(0o077)
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    os.makedirs(STATE, exist_ok=True)
    try:
        os.unlink(SOCK)
    except OSError:
        pass
    srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    srv.bind(SOCK)
    os.chmod(SOCK, 0o666)
    srv.listen(16)
    children = set()
    closers = set()                             # O13: connections answered commissioning_closed (never a bench)
    write_status(0)
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    while True:
        ready, _, _ = select.select([srv], [], [], 2.0)
        for pids in (children, closers):
            for pid in list(pids):
                try:
                    if os.waitpid(pid, os.WNOHANG)[0] == pid:
                        pids.discard(pid)
                except ChildProcessError:
                    pids.discard(pid)
        write_status(len(children))
        if not ready:
            continue
        conn, _ = srv.accept()
        closed = commissioning_closed()         # O13: such a connection is answered (by a child) and not counted
        if not closed and len(children) >= MAX_BENCHES:
            time.sleep(0.5)                     # a bench that has just been closed frees its place
            for pid in list(children):
                try:
                    if os.waitpid(pid, os.WNOHANG)[0] == pid:
                        children.discard(pid)
                except ChildProcessError:
                    children.discard(pid)
        if not closed and len(children) >= MAX_BENCHES:
            try:
                conn.sendall((json.dumps({"id": None, "error": "busy", "detail": "{} benches are in use".format(
                    MAX_BENCHES)}) + "\n").encode("utf-8"))
            except OSError:
                pass
            conn.close()
            continue
        pid = os.fork()
        if pid == 0:
            srv.close()
            signal.signal(signal.SIGTERM, signal.SIG_DFL)
            try:
                Bench(conn).serve()
            finally:
                try:
                    conn.close()
                except OSError:
                    pass
                os._exit(0)
        conn.close()
        (closers if closed else children).add(pid)


if __name__ == "__main__":
    main()
