"""The grader of conveyor_precision_kitting. Runs as ROOT in a fresh verifier sandbox, after the agent is gone.

closed_loop: this process owns the kitting cell (cpk_env.py beside this file, a byte copy of the practice cell's)
and drives the agent's controller (`/home/user/submission/run.sh`, at the agent's UID) one control step at a time on
hidden shifts from the same fixed panel for each controller. The
credit is computed from this process's simulator state; nothing the controller prints is a scoring input.

The cell does not wait for the controller ("the world keeps moving"): each control step the controller has
REPLY_BUDGET_S of the grader's clock (time.monotonic, from the moment the observation is sent until its reply is
read) to answer. A reply that takes longer is applied at the step it arrives in: the cell runs the steps in between
on a hold command (no motion, the gripper as last commanded, no images, no turnover request), as many as the reply
spent whole budgets, and the controller never sees their observations (its next observation's `t` skips them).
A reply later than `step_timeout_s` (or none at all) aborts the shift. Only the controller's own reply time counts:
the per-reply clock runs from writing the encoded request through reading the reply line.
The cumulative exchange budget also counts READY, resets, duplicate queries and JSON conversion.
The duplicate query has the same hard deadline but does not add hold steps.

Metric: `parts_seated_fraction`, the pockets holding their own part fully seated, key aligned and undamaged at the
end of each shift, over all pockets of all graded shifts (6 per shift). Higher is better. A shift whose controller
aborts or triggers a speed stop keeps the parts seated at that moment. A missing model or non-finite
simulation state invalidates the measurement.

No network for the controller (docs/security-model.md, "Network during verify"): the verifier sandbox has an open
network, so the controller is started through nonet_exec.py (beside this file, the launcher of the tasks on main): a
seccomp filter under which only AF_UNIX sockets can be created (loopback TCP/UDP included in the refusal), inherited
by everything run.sh starts, then the drop to the agent's account and `bash run.sh` with a fixed environment: the
launcher's PATH, HOME and LANG, USER and LOGNAME, and the image's own settings (CONTROLLER_ENV), as in the agent's
session. The launcher
acts once, before exec; no step pays for it. Before any shift a probe started the same way must fail to open an
internet socket and succeed with a Unix one; if it does not, the run ends as a task error (`fail`), never ungraded
with the network open.
"""

import hashlib
import hmac
import json
import stat
import os
import pwd
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import cpk_env as K  # noqa: E402
from robotics_grader.stage import agent_home, secure_exec_path  # noqa: E402
from robotics_grader import (  # noqa: E402
    ProbeLock,
    Solver,
    SolverAborted,
    SolverMissing,
    agent_user,
    fail,
    ratio_rewards,
    read_anchor,
    seed_rng,
    stage_config,
    write_verdict,
    zero_verdict,
)


STAGE = os.path.dirname(os.path.abspath(__file__))
NONET = os.path.join(STAGE, "nonet_exec.py")
# The image's ENV the controller keeps (environment/Dockerfile; the values as this process has them, else the image's).
# The numerics pins are also set for every /opt/venv Python by the image's cpk_numerics_pin.pth.
CONTROLLER_ENV = (("VIRTUAL_ENV", "/opt/venv"), ("PYTHONNOUSERSITE", "1"), ("MUJOCO_GL", "egl"),
                  ("PYOPENGL_PLATFORM", "egl"), ("MPLBACKEND", "Agg"), ("OMP_NUM_THREADS", "1"),
                  ("LP_NUM_THREADS", "1"), ("OPENBLAS_CORETYPE", "Haswell"), ("OPENBLAS_L2_SIZE", "256"))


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
        with open(os.path.join(STAGE, "hidden", "oracle_token.sha256"), "rb") as stream:
            expected = stream.read().strip()
        return hmac.compare_digest(hashlib.sha256(token).hexdigest().encode("ascii"), expected)
    except (OSError, ValueError):
        return False


def panel_seeds(count):
    with open(os.path.join(STAGE, "hidden", "episodes.json")) as stream:
        seeds = json.load(stream)["seeds"]
    if (not isinstance(seeds, list) or len(seeds) != count
            or any(type(v) is not int or not 0 <= v < 2**64 for v in seeds)
            or len(set(seeds)) != count):
        raise ValueError("invalid fixed evaluation panel")
    return seeds


def pair_stream(seed):
    material = b"precision-kitting/probe-pairs/v1/" + seed.to_bytes(8, "big")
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
    with open(os.path.join(STAGE, "numerics_check.py"), "rb") as stream:
        program = stream.read()
    with open(os.path.join(STAGE, "numerics.json"), encoding="utf-8") as stream:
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


class TimedSolver(Solver):
    """The controller's replies are timed against the cell's clock, so it runs at normal priority (the kit's default,
    nice 19, is for graders that do not measure the solver's speed); the grader itself waits while it thinks."""
    lowest_priority = False


class GuardedSolver(TimedSolver):
    """TimedSolver started through the no-network launcher instead of the kit's `runuser` (the kit stays unchanged; it
    still clears the agent's account before the first start and owns the wire and the process group)."""

    def _send(self, text, deadline, budget, what="step"):
        if what == "step":
            self.write_started = time.monotonic()
        return super()._send(text, deadline, budget, what)

    def _readline(self, deadline, budget, what="step"):
        line = super()._readline(deadline, budget, what)
        if what == "step":
            self.reply_read = time.monotonic()
        return line

    def checked_action(self, action):
        """Apply the wire contract to both replies before the pair is counted."""
        try:
            return seven_numbers(action)
        except SolverAborted:
            # Solver.reset() restarts a broken wire and enforces the shared restart limit.
            self._broken = True
            raise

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
        uid, gid = agent_ids()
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


def seven_numbers(action):
    """The controller's action as seven finite floats, or a protocol error (the shift aborts)."""
    try:
        K.parse_action(action)  # shared length, numeric type, magnitude and mask bounds
    except (K.ActionError, OverflowError) as exc:
        raise SolverAborted("invalid action") from exc
    if abs(action[5] - round(action[5])) > 1e-6:
        raise SolverAborted("the camera mask must be an integer from 0 to 7")
    return action


def timed_act(solver, t, wire):
    action = solver.act(t, wire)
    return solver.checked_action(action), solver.reply_read - solver.write_started


def run_shifts(config, rng, deadline):
    shifts = int(config.get("shifts", 12))
    budget = float(config.get("reply_budget_s", 0.1))
    lock = ProbeLock(rng, rate=config.get("probe_rate", 0.01), pass_fraction=config.get("probe_pass_fraction", 0.1),
                     tolerance=1e-4)
    seated, offered, aborted, faults, per_shift = 0, 0, 0, 0, []
    late_replies, late_steps, replies, slowest = 0, 0, 0, 0.0
    seeds = panel_seeds(shifts)
    privileged = reference_access(os.path.join(agent_home(), "submission"))
    solver = GuardedSolver(clock=deadline, step_timeout=config.get("step_timeout_s", 5))
    try:
        for ep in range(shifts):
            if deadline.expired():
                aborted += shifts - ep
                offered += (shifts - ep) * len(K.POCKETS)
                per_shift.extend([0] * (shifts - ep))
                break
            env = K.CellEnv(render=True)
            seed = seeds[ep]
            lock.rng = rng = pair_stream(seed)
            try:
                obs = env.reset(seed)
                if env.model is None:
                    raise RuntimeError("station reset did not produce a model")
                if deadline.expired():
                    raise SolverAborted("controller budget exhausted")
                solver.reset()
                done = False
                grip = -1.0
                while not done:
                    if deadline.expired():
                        raise SolverAborted("controller budget exhausted")
                    wire = K.to_wire(obs)
                    if privileged:
                        wire["truth"] = {"pockets": [list(map(float, p)) for p in env.pockets]}
                    t = int(obs["t"])
                    if lock.due():
                        other = K.to_wire(env.perturbed_observation(obs, rng))
                        if privileged:
                            other["truth"] = wire["truth"]
                        if rng.random() < 0.5:
                            probe = solver.checked_action(solver.act(t, other))
                            action, spent = timed_act(solver, t, wire)
                        else:
                            action, spent = timed_act(solver, t, wire)
                            probe = solver.checked_action(solver.act(t, other))
                        lock.record(probe, action)
                    else:
                        action, spent = timed_act(solver, t, wire)
                    replies += 1
                    slowest = max(slowest, spent)
                    # the world kept moving while the controller thought: whole budgets spent run on a hold command
                    n_late = int(spent // budget)
                    if n_late > 0:
                        late_replies += 1
                        late_steps += n_late
                        for _ in range(n_late):
                            obs, done, info = env.step([0.0, 0.0, 0.0, 0.0, grip, 0, 0])
                            if done:
                                break
                        if done:
                            break
                    grip = float(min(1.0, max(-1.0, action[4])))
                    obs, done, info = env.step(action)
                if env.fault is not None:
                    if env.fault not in ("robot joint speed", "part speed"):
                        raise RuntimeError("invalid station state")
                    faults += 1
            except (SolverAborted, K.ActionError):
                aborted += 1
            kit = env.inspect_kit()
            credit = sum(1 for item in kit if item == "seated")
            env.close()
            seated += credit
            offered += len(K.POCKETS)
            per_shift.append(credit)
    finally:
        solver.close()
    timing = {"privileged": privileged, "replies": replies, "late_replies": late_replies, "late_steps": late_steps, "slowest_s": slowest}
    return seated, offered, aborted, faults, per_shift, lock, timing


def main():
    t0 = time.monotonic()
    config = stage_config()
    rng = pair_stream(panel_seeds(int(config["shifts"]))[0])
    anchor, meta = read_anchor()
    deadline = ControllerBudget(config["controller_budget_s"])
    secure_exec_path()  # the custom launcher does not call stage.deprivileged
    uid, gid = agent_ids()
    if not egress_self_test(uid, gid):
        fail("the no-network launcher failed its self-test (tests/nonet_exec.py); the controller is not started with "
             "the network open")
    print("[grader] egress guard: seccomp (only AF_UNIX sockets)", file=sys.stderr, flush=True)
    check_arithmetic(uid, gid)
    try:
        seated, offered, aborted, faults, per_shift, lock, timing = run_shifts(config, rng, deadline)
    except (SolverMissing, SolverAborted):
        write_verdict(zero_verdict(reason="controller unavailable", anchored=anchor is not None))
        return
    measured = seated / offered if offered else 0.0
    verdict = ratio_rewards(
        measured, anchor, cap=config.get("scoring_cap", 1.5), higher_is_better=meta.get("direction", "higher") == "higher",
        metric_name="parts_seated_fraction", locks_ok=lock.ok,
        extra=dict(lock.rewards(), parts_seated=float(seated), pockets_offered=float(offered),
                   shifts_aborted=float(aborted), shifts_faulted=float(faults),
                   privileged=float(timing["privileged"]),
                   late_replies=float(timing["late_replies"]), late_steps=float(timing["late_steps"]),
                   slowest_reply_s=float(timing["slowest_s"]), controller_seconds=deadline.used,
                   budget_exhausted=float(deadline.expired()), numerics_ok=1.0, egress_guard_seccomp=1.0),
        full_at=meta.get("full_at", 1.0))
    text = ("parts seated {}/{} ({:.3f}), aborted {}, faults {}, lock {}; replies {}, late {} ({} steps), "
            "slowest {:.3f}s; {:.0f}s").format(
        seated, offered, measured, aborted, faults, lock.ok, timing["replies"], timing["late_replies"],
        timing["late_steps"], timing["slowest_s"], time.monotonic() - t0)
    write_verdict(verdict, diagnostic=text)
    print("[grader] " + text, file=sys.stderr, flush=True)


if __name__ == "__main__":
    main()
