"""The grader of dexterous_tool_catch_and_regrasp. Runs as ROOT in a fresh verifier sandbox, after the agent is gone.

closed_loop: this process owns the catching cell (cell.py beside this file, the same cell as the practice cell's) and
drives the agent's controller (`/home/user/submission/run.sh`, at the agent's UID) one control step at a time, over
hidden runs of throws. A fixed file supplies the same ordered runs to all controllers.
The credit is computed from this process's simulator state; nothing the controller prints is a scoring input.

The world keeps moving: the cell advances at its control rate (50 Hz) whether or not the controller has answered.
Each step the controller's reply is timed on this process's monotonic clock, from the moment the observation is
handed to the wire until the reply has been read (only that time: the cell's own physics and rendering are not
charged). A reply within one control period acts at this step. A reply that takes longer acts at the step it would
have arrived at: ceil(elapsed / period) - 1 steps run first with the previous action held, and the controller then
sees the observation of the step after its action (the steps in between are never shown). A reply later than
`late_limit_periods` periods is discarded as missed: that many steps run with the previous action held. On top of
that the cell's fixed sensing/actuation latency applies (cell.LATENCY steps between an observation and the step its
reply acts at). Probe-lock queries (the same `t` asked twice, real and perturbed, in a hidden order) charge only the
real query's time against the cell clock. The shared exchange budget covers both queries, READY, resets
and JSON conversion.

Metric: `mean_throw_credit`, the mean over all graded throws of each throw's credit (cell.ThrowJudge: 0 for a
dropped or not-held tool, otherwise catch credit plus the functional-grasp credit). Higher is better. A run whose
controller aborts (crash, a missed hard step deadline, a malformed action) keeps the throws it finished and earns
nothing for the rest of that run.

No network for the controller (docs/security-model.md, "Network during verify"): the verifier sandbox has an open
network, so the controller is started through nonet_exec.py (beside this file, the launcher of the tasks on main): a
seccomp filter under which only AF_UNIX sockets can be created (loopback TCP/UDP included in the refusal), inherited
by everything run.sh starts, then the drop to the agent's account and `bash run.sh` with a fixed environment: the
launcher's PATH, HOME and LANG, USER and LOGNAME, and the image's own settings (CONTROLLER_ENV), as in the agent's
session. It runs at
the kit's lowest priority as before. The launcher acts once, before exec; no step pays for it. Before any run a probe
started the same way must fail to open an internet socket and succeed with a Unix one; if it does not, the run ends
as a task error (`fail`), never ungraded with the network open.
"""

import collections
import hashlib
import hmac
import json
import stat
import math
import os
import pwd
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
os.environ.setdefault("ALLEGRO_XML", os.path.join(HERE, "wonik_allegro", "right_hand.xml"))
os.environ.setdefault("PANDA_XML", os.path.join(HERE, "franka_emika_panda", "panda_nohand.xml"))

import numpy as np  # noqa: E402

import cell as C  # noqa: E402
import wire as W  # noqa: E402
from robotics_grader import (  # noqa: E402
    ProbeLock,
    Solver,
    SolverAborted,
    SolverMissing,
    agent_user,
    fail,
    measured_rewards,
    read_anchor,
    seed_rng,
    stage_config,
    write_verdict,
    zero_verdict,
)
from robotics_grader.account import clear_agent_account  # noqa: E402
from robotics_grader.stage import agent_home, secure_exec_path  # noqa: E402


NONET = os.path.join(HERE, "nonet_exec.py")
# The image's ENV the controller keeps (environment/Dockerfile; the values as this process has them, else the image's).
# OMP_NUM_THREADS=1 keeps the controller's BLAS on one thread, as in the agent's session and the practice runs.
CONTROLLER_ENV = (("VIRTUAL_ENV", "/opt/venv"), ("PYTHONNOUSERSITE", "1"), ("MUJOCO_GL", "egl"),
                  ("PYOPENGL_PLATFORM", "egl"), ("MPLBACKEND", "Agg"), ("OMP_NUM_THREADS", "1"),
                  ("LP_NUM_THREADS", "1"))


def reference_access(submission):
    """Check a single bounded regular file before launching any controller."""
    try:
        fd = os.open(os.path.join(submission, ".oracle_token"),
                     os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as stream:
            info = os.fstat(stream.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_size > 66:
                return False
            token = stream.read(67).strip()
        if len(token) != 64 or any(v not in b"0123456789abcdef" for v in token):
            return False
        with open(os.path.join(HERE, "hidden", "oracle_token.sha256"), "rb") as stream:
            expected = stream.read().strip()
        return hmac.compare_digest(hashlib.sha256(token).hexdigest().encode("ascii"), expected)
    except (OSError, ValueError):
        return False


def panel_seeds(count):
    with open(os.path.join(HERE, "hidden", "episodes.json")) as stream:
        seeds = json.load(stream)["seeds"]
    if (not isinstance(seeds, list) or len(seeds) != count
            or any(type(v) is not int or not 0 <= v < 2**64 for v in seeds)
            or len(set(seeds)) != count):
        raise ValueError("invalid fixed evaluation panel")
    return seeds


def pair_stream(seed):
    material = b"catch-regrasp/probe-pairs/v1/" + seed.to_bytes(8, "big")
    return seed_rng(entropy=int.from_bytes(hashlib.sha256(material).digest(), "big"))


def agent_ids():
    pw = pwd.getpwnam(agent_user())
    return pw.pw_uid, pw.pw_gid


def nonet_command(uid, gid, cwd, argv):
    """argv as the agent's account, without network, with the launcher's environment plus CONTROLLER_ENV."""
    env = ["{}={}".format(k, os.environ.get(k, v)) for k, v in CONTROLLER_ENV]
    env += ["USER=" + agent_user(), "LOGNAME=" + agent_user()]       # as `runuser` set them
    return ([sys.executable, "-I", NONET, "--uid", str(uid), "--gid", str(gid), "--cwd", cwd, "--", "/usr/bin/env"]
            + env + list(argv))


def check_arithmetic(uid, gid):
    """Verify arithmetic in a clean non-networked Python, before reading any controller."""
    with open(os.path.join(HERE, "numerics_check.py"), "rb") as stream:
        program = stream.read()
    with open(os.path.join(HERE, "numerics.json"), encoding="utf-8") as stream:
        expected = json.load(stream)
    command = nonet_command(uid, gid, "/", [sys.executable, "-I", "-B", "-"])
    try:
        completed = subprocess.run(command, input=program, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                   timeout=60, env={"PATH": "/usr/bin:/bin"}, check=True)
        actual = json.loads(completed.stdout)
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        fail("controller arithmetic check could not complete ({})".format(type(exc).__name__))
        return
    if actual != expected:
        fail("controller arithmetic differs from the recorded environment")
    print("[grader] controller arithmetic reproduced", file=sys.stderr, flush=True)


def egress_self_test(uid, gid):
    """True if a probe started through the launcher runs as the agent and can open a Unix socket and no other."""
    probe = ("import os,socket,sys\n"
             "bad=0 if os.getuid()=={} else 1\n"
             "for fam in (socket.AF_INET, socket.AF_INET6, socket.AF_PACKET, 40):\n"
             "    try:\n"
             "        socket.socket(fam, socket.SOCK_STREAM if fam != socket.AF_PACKET else socket.SOCK_RAW).close(); bad=1\n"
             "    except OSError:\n"
             "        pass\n"
             "try:\n"
             "    socket.socket(socket.AF_UNIX, socket.SOCK_STREAM).close()\n"
             "except OSError:\n"
             "    bad=1\n"
             "sys.exit(3 if bad else 0)\n").format(uid)
    try:
        r = subprocess.run(nonet_command(uid, gid, "/", [sys.executable, "-I", "-c", probe]),
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=60, env={"PATH": "/usr/bin:/bin"})
        return r.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


class GuardedSolver(Solver):
    """The kit's Solver started through the no-network launcher instead of the kit's `runuser` (the kit stays
    unchanged; it still clears the agent's account before the first start, sets the lowest priority around this spawn
    and owns the wire and the process group)."""

    def _send(self, text, deadline, budget, what="step"):
        if what == "step":
            self.write_started = time.monotonic()
        return super()._send(text, deadline, budget, what)

    def _readline(self, deadline, budget, what="step"):
        line = super()._readline(deadline, budget, what)
        if what == "step":
            self.reply_read = time.monotonic()
        return line

    @staticmethod
    def _pump(proc, lines):
        """Keep a bounded UTF-8 reply and at most eight pending lines."""
        try:
            while lines.qsize() < 8:
                raw = proc.stdout.buffer.readline((1 << 20) + 1)
                if not raw or len(raw) > 1 << 20:
                    break
                lines.put(raw.decode("utf-8"))
        except (OSError, ValueError):
            pass
        finally:
            lines.put(None)

    def _spawn(self):
        secure_exec_path()               # before every start, as the kit's own launcher did: nothing agent-writable
        uid, gid = agent_ids()           # ahead of root's tools on root's PATH
        try:
            return subprocess.Popen(nonet_command(uid, gid, self.submission, ["bash", self.entry]), cwd=self.submission,
                                    stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                    universal_newlines=True, bufsize=1, start_new_session=True,
                                    env={"PATH": "/usr/bin:/bin"})
        except OSError as exc:
            raise SolverAborted("solver could not be started: {}".format(exc))

    def __init__(self, *args, clock=None, **kwargs):
        self.clock = clock
        super().__init__(*args, **kwargs)

    def _await_ready(self):
        if self.clock is None:
            return super()._await_ready()
        return self.clock.call(super()._await_ready)

    def _exchange(self, message):
        """The controller must acknowledge each new episode before the first action."""
        if getattr(self, "clock", None) is None:
            reply = super()._exchange(message)
        else:
            reply = self.clock.call(super()._exchange, message)
        if message.get("type") == "reset" and reply.get("ok") is not True:
            raise SolverAborted("expected a successful reset acknowledgement")
        return reply


class ControllerBudget:
    """Share one clock across READY, resets, actions and duplicate queries."""

    def __init__(self, seconds):
        self.limit = float(seconds)
        self.used = 0.0

    def expired(self):
        return self.used >= self.limit

    def call(self, fn, *args):
        if self.expired():
            raise SolverAborted("controller budget exhausted")
        start = time.monotonic()
        try:
            reply = fn(*args)
        finally:
            self.used += time.monotonic() - start
        if self.expired():
            raise SolverAborted("controller budget exhausted")
        return reply


def checked(action):
    """The controller's action, or a protocol error (the run aborts)."""
    try:
        C.parse_action(action)
    except (C.ActionError, TypeError, KeyError, ValueError, OverflowError) as exc:
        raise SolverAborted("malformed action: {}".format(exc)[:200])
    return action


def canonical(action):
    """The numbers the probe lock compares: wrist position, wrist rotation vector, finger targets."""
    checked(action)
    return action["wrist_pos"] + action["wrist_rotvec"] + action["fingers"]


def perturbed_copy(wire_obs, rng):
    """The probe's copy of an observation: the hand's reported pose and finger angles moved a little, the touch and
    wrist force/torque readings perturbed by sensor-noise-sized amounts and both camera images shifted by a pixel or
    two, as if the step had been sensed a moment apart."""
    other = dict(wire_obs)
    other["wrist_pos"] = [v + rng.uniform(-0.03, 0.03) for v in wire_obs["wrist_pos"]]
    other["finger_q"] = [v + rng.uniform(-0.05, 0.05) for v in wire_obs["finger_q"]]
    q = np.array(wire_obs["wrist_quat"], float) + np.array([0.0] + [rng.uniform(-0.03, 0.03) for _ in range(3)])
    other["wrist_quat"] = (q / np.linalg.norm(q)).tolist()
    # the channels an honest controller reads after the catch: link touch forces and the wrist force/torque sensor
    other["touch"] = [max(0.0, v * rng.uniform(0.9, 1.1) + rng.uniform(-0.05, 0.05)) for v in wire_obs["touch"]]
    other["ft_force"] = [v + rng.uniform(-0.2, 0.2) for v in wire_obs["ft_force"]]
    other["ft_torque"] = [v + rng.uniform(-0.01, 0.01) for v in wire_obs["ft_torque"]]
    du, dv = rng.choice([-2, -1, 1, 2]), rng.choice([-2, -1, 1, 2])
    for k in wire_obs:
        if k.startswith("img_"):
            img = W.decode_image(wire_obs[k])
            other[k] = W.encode_image(np.roll(np.roll(img, dv, axis=0), du, axis=1))
    return other


def timed_act(solver, t, wire_obs):
    action = solver.act(t, wire_obs)
    return action, solver.reply_read - solver.write_started


def run_all(config, rng, deadline):
    episodes = int(config.get("episodes", 4))
    throws = int(config.get("throws_per_episode", 12))
    period = float(config.get("control_period_s", C.CONTROL_DT))
    late_limit = int(config.get("late_limit_periods", 5))
    lock = ProbeLock(rng, rate=config.get("probe_rate", 0.01), pass_fraction=config.get("probe_pass_fraction", 0.1),
                     tolerance=1e-4, canonical=canonical)
    stats = collections.Counter()
    reply_times = []
    results = []          # one dict per graded throw (aborted throws: credit 0)
    seeds = panel_seeds(episodes)
    stats["privileged"] = int(reference_access(os.path.join(agent_home(), "submission")))
    solver = GuardedSolver(clock=deadline, step_timeout=config.get("step_timeout_s", 10))
    try:
        for ep in range(episodes):
            if deadline.expired():
                stats["aborted_runs"] += episodes - ep
                results.extend({"score": 0.0, "caught": False, "tool": "unthrown", "zone": None}
                               for _ in range((episodes - ep) * throws))
                break
            seed = seeds[ep]
            lock.rng = rng = pair_stream(seed)
            env = C.Episode(seed, n_throws=throws, render=True)
            reason = "ok"
            done_throws = []
            try:
                obs = env.reset()
                if deadline.expired():
                    raise SolverAborted("controller budget exhausted")
                solver.reset()
                prev = env.hold_action()   # the action in force; before the first reply, the home pose, open fingers
                k = 0
                done = False
                while not done:
                    if deadline.expired():
                        raise SolverAborted("controller budget exhausted")
                    wire_obs = W.to_wire(obs)
                    if stats["privileged"]:
                        cell = env.cell
                        wire_obs["truth"] = {
                            "mass": float(cell.m.body_mass[cell.tool_bid]),
                            "com_x": float(cell.m.body_ipos[cell.tool_bid, 0]),
                            "scale": float(cell.throw["scale"]),
                        }
                    if lock.due():
                        other = perturbed_copy(wire_obs, rng)
                        if rng.random() < 0.5:
                            a_probe = solver.act(k, other)
                            action, el = timed_act(solver, k, wire_obs)
                        else:
                            action, el = timed_act(solver, k, wire_obs)
                            a_probe = solver.act(k, other)
                        lock.record(a_probe, action)
                    else:
                        action, el = timed_act(solver, k, wire_obs)
                    action = checked(action)
                    reply_times.append(el)
                    late = max(0, int(math.ceil(el / period - 1e-9)) - 1)
                    if late >= late_limit:
                        stats["missed"] += 1
                        steps = [prev] * late_limit
                    else:
                        if late:
                            stats["late"] += 1
                            stats["late_steps"] += late
                        steps = [prev] * late + [action]
                        prev = action
                    for a in steps:
                        obs, done, info = env.step(a)
                        k += 1
                        if "throw_result" in info:
                            done_throws.append(info["throw_result"])
                        if done:
                            break
            except (SolverAborted, C.ActionError) as exc:
                # Validation failures outside Solver.request also require a restart.
                solver._broken = True
                stats["aborted_runs"] += 1
                reason = "aborted: {}".format(exc)
            env.close()
            results.extend(done_throws)
            for _ in range(throws - len(done_throws)):
                results.append({"score": 0.0, "caught": False, "tool": "unthrown", "zone": None})
    finally:
        solver.close()
    return results, stats, reply_times, lock


def main():
    t0 = time.monotonic()
    config = stage_config()
    rng = pair_stream(panel_seeds(int(config["episodes"]))[0])
    anchor, _meta = read_anchor()
    deadline = ControllerBudget(config["controller_budget_s"])
    # The kit's clearing of the agent's account (its supervisord programs off, its processes killed until none comes
    # back), before anything runs as the agent; outside the verify stage it is skipped, inside it must say `cleared`.
    cleared = clear_agent_account()
    if not cleared.get("cleared") and not cleared.get("skipped"):
        fail("the agent's account could not be cleared before grading ({} process(es) keep coming back: {}); the "
             "controller's confinement cannot be relied on in this sandbox".format(
                 len(cleared.get("left", [])), "; ".join(cleared.get("left", []))[:300] or "?"))
    uid, gid = agent_ids()
    if not egress_self_test(uid, gid):
        fail("the no-network launcher failed its self-test (tests/nonet_exec.py); the controller is not started with "
             "the network open")
    print("[grader] egress guard: seccomp (only AF_UNIX sockets)", file=sys.stderr, flush=True)
    check_arithmetic(uid, gid)
    try:
        results, stats, reply_times, lock = run_all(config, rng, deadline)
    except (SolverMissing, SolverAborted):
        write_verdict(zero_verdict(reason="controller unavailable", anchored=anchor is not None))
        return
    credits = [float(r["score"]) for r in results]
    measured = float(np.mean(credits)) if credits else 0.0
    caught = sum(bool(r.get("caught")) for r in results)
    rt = np.array(reply_times) if reply_times else np.zeros(1)
    extra = dict(lock.rewards(), throws=float(len(results)), throws_caught=float(caught),
                 privileged=float(stats["privileged"]),
                 functional_throws=float(sum(c > 0.9 for c in credits)),
                 replies_late=float(stats["late"]), replies_missed=float(stats["missed"]),
                 runs_aborted=float(stats["aborted_runs"]),
                 reply_p50_s=float(np.percentile(rt, 50)), reply_p99_s=float(np.percentile(rt, 99)),
                 controller_seconds=deadline.used, budget_exhausted=float(deadline.expired()),
                 numerics_ok=1.0, egress_guard_seccomp=1.0, agent_account_cleared=1.0 if cleared.get("cleared") else 0.0)
    verdict = measured_rewards(measured, metric_name="mean_throw_credit", locks_ok=lock.ok, extra=extra,
                               anchor_recorded=anchor is not None)
    text = ("mean throw credit {:.3f} over {} throws; caught {}; functional {}; late replies {} "
            "(+{} steps), missed {}, aborted runs {}; reply time p50 {:.1f} ms p99 {:.1f} ms max {:.1f} ms; "
            "lock {} ({}/{}); {:.0f}s").format(
        measured, len(results), caught, sum(c > 0.9 for c in credits),
        stats["late"], stats["late_steps"], stats["missed"], stats["aborted_runs"],
        1e3 * np.percentile(rt, 50), 1e3 * np.percentile(rt, 99), 1e3 * rt.max(), lock.ok, lock.passed, lock.total,
        time.monotonic() - t0)
    write_verdict(verdict, diagnostic=text)
    print("[grader] " + text, file=sys.stderr, flush=True)


if __name__ == "__main__":
    main()
