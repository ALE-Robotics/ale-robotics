"""The grader of toy_car_assembly_from_manual. Runs as root in a separate verifier sandbox, after the agent is gone.

closed_loop: this process owns the cell (toycar_env.py and toycar_manual.py beside this file). It drives the agent's
controller (`/home/user/submission/run.sh`, run at the agent's UID by robotics_grader.Solver) step by step on hidden
seeds.

Per episode: the seed draws a car of the toy family (toycar_env.sample_kit) and renders its picture manual
(toycar_manual.render_manual), which the controller receives with the observation at t = 0 and never again; the
car's parts and the sibling sets lie at fresh random poses, the stand and the overview camera are moved; the
controller builds. The car's numbers exist only in this process. The episode ends when every mate is filled, after MAX_STEPS steps, when the controller's thinking time
for the episode runs out, or when the controller aborts (crash, missed deadline, malformed action). Then:

    episode score = 0.8 * (mates filled by the kit's own part) / 8 + 0.2 * (all 8 mates hold kit parts and the car
                    passes the roll test)

The roll test sets whatever latched on the stand onto a clean table and pushes it (toycar_env.roll_test). The
metric `assembly_score` is the mean over the episodes, and the reward is that number as measured (the kit's
measured_rewards); tests/anchor.json records what the reference controller measures, for review.

Before anything is graded:
  * numerics: tests/numerics_check.py (a short scripted run of the cell and a set of NumPy and SciPy results from a
    Python started as the controller is) must reproduce tests/numerics.json, or the run is a task error. The image's
    .pth pins OpenBLAS's kernels and threads and takes NumPy's AVX-512 loops out (environment/Dockerfile), so that
    the cell and a controller compute the same on every grading host.
  * network: the controller is started through nonet_exec.py (a seccomp filter under which only AF_UNIX sockets can
    be made, inherited by everything it starts; then the agent's account, the environment PATH, HOME and LANG only).
    A start-up self-test runs a probe through the same launcher; if the probe can make an internet socket, or the
    launcher does not work, nothing is graded (a task error): the instruction promises the controller no network.

Only the time exchanging action requests counts toward the controller's 600 seconds per
kit. This includes both requests on a repeated step. The action crossing the limit is
applied before inspection. The engine enforces a separate verifier timeout. A stall in
simulation or rendering cannot award partial credit for a failed evaluation.
"""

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

import numpy as np  # noqa: E402

from robotics_grader import (  # noqa: E402
    ProbeLock,
    Solver,
    SolverAborted,
    SolverMissing,
    measured_rewards,
    read_anchor,
    seed_rng,
    stage_config,
    write_verdict,
    zero_verdict,
)
from robotics_grader.account import clear_agent_account  # noqa: E402
from robotics_grader.stage import agent_home, agent_user, fail, secure_exec_path  # noqa: E402

import toycar_env as E  # noqa: E402

NONET = os.path.join(HERE, "nonet_exec.py")
NUMERICS = os.path.join(HERE, "numerics_check.py")
NUMERICS_REF = os.path.join(HERE, "numerics.json")
NUMERICS_TIMEOUT_S = 900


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
    material = b"wooden-car/probe-pairs/v1/" + seed.to_bytes(8, "big")
    return seed_rng(entropy=int.from_bytes(hashlib.sha256(material).digest(), "big"))


def canonical(action):
    """The solver's action as six finite floats, or a protocol error (the episode aborts)."""
    if not isinstance(action, (list, tuple)) or len(action) != 6:
        raise SolverAborted("malformed action: {!r}".format(action)[:160])
    out = []
    for v in action:
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            raise SolverAborted("malformed action: {!r}".format(action)[:160])
        try:
            v = float(v)
        except OverflowError:                              # an integer too large for a float
            raise SolverAborted("non-finite or huge action value")
        if not math.isfinite(v) or abs(v) > 1e3:
            raise SolverAborted("non-finite or huge action value")
        out.append(v)
    return out


def episode_score(credit, rolls):
    """0.8 for the mates (by kit parts), 0.2 for the roll test of the manual's car: every mate holds a kit part and
    the car rolls."""
    return 0.8 * credit / 8.0 + 0.2 * (1.0 if (rolls and credit == 8) else 0.0)


class Grader(object):
    def __init__(self, config, rng):
        self.config = config
        self.privileged = reference_access(os.path.join(agent_home(), "submission"))
        self.rng = rng
        self.lock = ProbeLock(rng, rate=config.get("probe_rate", 0.01),
                              pass_fraction=config.get("probe_pass_fraction", 0.3), canonical=canonical)
        self.results = []
        self.aborted = 0
        self.timed_out = 0

    def measured(self, episodes):
        """Mean episode score, an unplayed episode counting 0."""
        scores = [r["score"] for r in self.results]
        scores += [0.0] * (episodes - len(scores))
        return sum(scores) / float(episodes)

    def run(self, solver, episodes):
        env = E.ToyCarEnv()                                # a car of the family per episode, drawn from its seed
        budget = float(self.config.get("controller_budget_s", 600))
        seeds = panel_seeds(episodes)
        for ep in range(episodes):
            seed = seeds[ep]
            self.lock.rng = self.rng = pair_stream(seed)
            prng = np.random.default_rng([seed, 37])
            obs = env.reset(seed)
            used = 0.0
            how = "built"
            try:
                solver.reset()
                t = 0
                while True:
                    wire = E.to_wire(obs)
                    pert = E.to_wire(env.perturbed_observation(obs, prng)) if self.lock.due() else None
                    if self.privileged:
                        wire["truth"] = {"stand": list(map(float, env.stand))}
                        if pert is not None:
                            pert["truth"] = wire["truth"]
                    t0 = time.monotonic()        # the controller's time starts once the request is ready
                    if pert is not None:
                        action = self.lock.probe(solver, t, wire, perturbed=pert)
                    else:
                        action = solver.act(t, wire)
                    used += time.monotonic() - t0
                    obs, done, _info = env.step(canonical(action))
                    t += 1
                    if done:
                        break
                    if used > budget:
                        how = "thinking time used up"
                        self.timed_out += 1
                        break
            except SolverAborted as exc:
                # A valid JSON reply can fail canonical() after the wire exchange,
                # including during a repeated step. Use the kit's bounded restart path.
                solver._broken = True
                self.aborted += 1
                how = "aborted: {}".format(exc)[:200]
            credit = env.credit()
            roll = env.roll_test()
            score = episode_score(credit, roll["rolls"])
            self.results.append({"score": score, "credit": credit, "rolls": bool(roll["rolls"] and credit == 8),
                                 "car_rolls": bool(roll["rolls"]), "steps": env.t,
                                 "how": how, "fault": env.fault, "damaged": len(getattr(env, "damaged", ()))})
        env.close()


def agent_ids():
    pw = pwd.getpwnam(agent_user())
    return pw.pw_uid, pw.pw_gid


class NoNetSolver(Solver):
    """The kit Solver, started through nonet_exec.py: the agent's account, a seccomp filter that allows only AF_UNIX
    sockets (inherited by everything run.sh starts), the environment PATH, HOME and LANG only. The kit still runs it
    at the lowest CPU priority (its spawn thread is at nice 19) and in its own process group."""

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
        secure_exec_path()               # nothing agent-writable ahead of root's tools, before every start
        uid, gid = agent_ids()
        cmd = [sys.executable, "-I", NONET, "--uid", str(uid), "--gid", str(gid), "--cwd", self.submission,
               "--", "bash", self.entry]
        try:
            return subprocess.Popen(cmd, cwd=self.submission, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                    stderr=subprocess.DEVNULL, universal_newlines=True, bufsize=1,
                                    start_new_session=True, env={"PATH": "/usr/bin:/bin"})
        except OSError as exc:
            raise SolverAborted("solver could not be started: {}".format(exc))

    def _exchange(self, message):
        """The controller must acknowledge each new episode before the first action."""
        reply = super()._exchange(message)
        if message.get("type") == "reset" and reply.get("ok") is not True:
            raise SolverAborted("expected a successful reset acknowledgement")
        return reply


def egress_self_test(uid, gid):
    """True if a probe started through the launcher, as the agent, can make an AF_UNIX socket and no internet one."""
    probe = ("import socket,sys\n"
             "bad=0\n"
             "for fam in (socket.AF_INET, socket.AF_INET6, 40):\n"
             "    try:\n"
             "        socket.socket(fam, socket.SOCK_STREAM).close(); bad=1\n"
             "    except OSError:\n"
             "        pass\n"
             "try:\n"
             "    socket.socket(socket.AF_UNIX, socket.SOCK_STREAM).close()\n"
             "except OSError:\n"
             "    bad=1\n"
             "sys.exit(3 if bad else 0)\n")
    try:
        r = subprocess.run([sys.executable, "-I", NONET, "--uid", str(uid), "--gid", str(gid), "--cwd", "/",
                            "--", sys.executable, "-I", "-c", probe],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=120,
                           env={"PATH": "/usr/bin:/bin"})
        return r.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def check_numerics():
    """Run numerics_check.py in a fresh interpreter and compare its fingerprint with tests/numerics.json. A machine
    that does not reproduce it would run the cell, or a controller's own arithmetic, along another trajectory, so it
    must not grade: a task error that names the part that differs."""
    with open(NUMERICS_REF) as fh:
        want = json.load(fh)["fingerprint"]
    try:
        proc = subprocess.run([sys.executable, "-I", NUMERICS], cwd=HERE, stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL, timeout=NUMERICS_TIMEOUT_S, env=dict(os.environ))
        report = json.loads(proc.stdout.decode("utf-8", "replace").strip().splitlines()[-1])
        got = str(report["fingerprint"])
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, IndexError) as exc:
        fail("the numerics check did not run: {}: {}".format(type(exc).__name__, str(exc)[:200]))
    if got != want:
        fail("this machine does not reproduce the recorded numerics (tests/numerics.json): got {}, recorded {}; "
             "differs: {}. Grading here would run the cell and the controller along other trajectories".format(
                 got[:16], want[:16], ",".join(report.get("differs", [])) or "?"))


def main():
    config = stage_config()
    rng = pair_stream(panel_seeds(int(config["episodes"]))[0])
    anchor, _meta = read_anchor()
    episodes = int(config.get("episodes", 6))
    grader = Grader(config, rng)

    # The kit's clearing of the agent's account (its supervisord programs off, its processes killed until none comes
    # back), called here before anything runs as the agent, and its report read: outside the engine's verify stage it
    # is skipped (a maintainer's tool), inside it must say `cleared`, or the no-network promise cannot be relied on.
    # Solver.__init__ calls it again and gets this report back at once.
    cleared = clear_agent_account()
    if not cleared.get("cleared") and not cleared.get("skipped"):
        fail("the agent's account could not be cleared before grading ({} process(es) keep coming back: {}); the "
             "controller's confinement cannot be relied on in this sandbox".format(
                 len(cleared.get("left", [])), "; ".join(cleared.get("left", []))[:300] or "?"))
    check_numerics()                     # a task error on a machine that computes differently
    uid, gid = agent_ids()
    if not egress_self_test(uid, gid):   # fail closed: the instruction promises the controller no network
        fail("the controller's network filter (nonet_exec.py) did not pass its self-test; nothing is graded")
    print("[grader] numerics reproduced; network filter self-test passed", file=sys.stderr, flush=True)

    def verdict():
        measured = grader.measured(episodes)
        extra = dict(grader.lock.rewards(), episodes_aborted=grader.aborted, episodes_timed_out=grader.timed_out,
                     privileged=float(grader.privileged),
                     episodes_played=len(grader.results),
                     mates_by_kit_parts=sum(r["credit"] for r in grader.results),
                     cars_that_roll=sum(1 for r in grader.results if r["rolls"]),
                     parts_damaged=sum(r.get("damaged", 0) for r in grader.results),
                     numerics_ok=1.0, egress_guard_seccomp=1.0,
                     agent_account_cleared=1.0 if cleared.get("cleared") else 0.0)
        v = measured_rewards(measured, metric_name="assembly_score", locks_ok=grader.lock.ok, extra=extra,
                             anchor_recorded=anchor is not None)
        v["diagnostic"] = "assembly_score={:.4f} over {} kits, {} completed".format(
            measured, episodes, len(grader.results))
        return v

    try:
        solver = NoNetSolver(step_timeout=config.get("step_timeout_s", 30))
    except (SolverMissing, SolverAborted):
        write_verdict(zero_verdict(reason="controller unavailable", anchored=anchor is not None))
        return
    try:
        grader.run(solver, episodes)
    finally:
        solver.close()
    v = verdict()
    write_verdict(v)
    print("[grader] assembly_score={:.4f} anchor={} reward={:.3f} lock={}".format(
        grader.measured(episodes), anchor, v["rewards"]["reward"], grader.lock.ok), file=sys.stderr, flush=True)


if __name__ == "__main__":
    main()
