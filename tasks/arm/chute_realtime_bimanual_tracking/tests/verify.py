"""The grader. Runs as root in the verify stage, in a sandbox the agent never touched.

It owns the simulator (cell_server.py under the simulator's interpreter) and drives the agent's controller over the
kit's stdio wire through nonet_exec.py (AF_UNIX-only seccomp + PR_SET_NO_NEW_PRIVS), one hidden shift per simulator
process. The metric, part_pickup_score, comes from the simulator's own state; nothing the controller prints is a
scoring input.

Wire, per step t: obs = {"t", "proprio"[61], "odometry"[3], "cameras": {name: {rgb_png, depth_mm_u16, shape, K, pos_base,
rot_base}}}; reply = {"action": [26 numbers]}: the robot's 23, then one flag per camera for the next observation. Every
frame asked for costs a fixed 0.1 s of simulated time inside the cell.
"""
import json
import math
import os
import pwd
import shutil
import stat
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from robotics_grader import (  # noqa: E402
    ProbeLock,
    Solver,
    SolverAborted,
    SolverMissing,
    VerifierDeadline,
    agent_user,
    ratio_rewards,
    read_anchor,
    seed_rng,
    stage_config,
    write_verdict,
    zero_verdict,
)
from robotics_grader.stage import agent_home, fail, secure_exec_path  # noqa: E402
from sim_client import SimClient, SimError  # noqa: E402
from cpu_meter import CpuMeter  # noqa: E402

CAMERAS = ("head", "left_wrist", "right_wrist")
STATION = "track"
NONET = os.path.join(HERE, "nonet_exec.py")
MAX_LINE = 1 << 16
MAX_ACTION_ABS = 1e6
MAX_TOKEN_BYTES = 128


def _agent_ids():
    pw = pwd.getpwnam(agent_user())
    return pw.pw_uid, pw.pw_gid


def _harden_sim_dirs():
    """Remove world/group write permissions on simulator caches/apps before launching agent code."""
    targets = (
        "/opt/sim/lib/python3.12/site-packages/omni/cache",
        "/opt/sim/lib/python3.12/site-packages/isaacsim/apps",
        "/opt/venv/.lock",
        "/opt/sim/.lock",
    )
    for path in targets:
        if not os.path.exists(path):
            continue
        try:
            subprocess.run(["chmod", "-R", "go-w", path], check=False,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError:
            pass


def egress_self_test(uid, gid):
    """Verify nonet_exec.py blocks internet sockets and permits AF_UNIX."""
    probe = (
        "import socket,sys\n"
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
        "sys.exit(3 if bad else 0)\n"
    )
    try:
        r = subprocess.run(
            [sys.executable, "-I", NONET, "--uid", str(uid), "--gid", str(gid),
             "--cwd", "/", "--", sys.executable, "-I", "-c", probe],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=60,
            env={"PATH": "/usr/bin:/bin"},
        )
        return r.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


class GuardedSolver(Solver):
    """The kit Solver, spawned through the AF_UNIX-only seccomp launcher, with a reply-line cap."""

    def _spawn(self):
        secure_exec_path()
        uid, gid = _agent_ids()
        cmd = [sys.executable, "-I", NONET, "--uid", str(uid), "--gid", str(gid),
               "--cwd", self.submission, "--", "bash", self.entry]
        try:
            return subprocess.Popen(
                cmd, cwd=self.submission, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL, universal_newlines=True, bufsize=1,
                start_new_session=True,
                env={"PATH": "/opt/venv/bin:/usr/local/bin:/usr/bin:/bin", "HOME": agent_home()},
            )
        except OSError as exc:
            raise SolverAborted("solver could not be started: {}".format(exc))

    @staticmethod
    def _pump(proc, lines):
        while True:
            try:
                line = proc.stdout.readline(MAX_LINE + 1)
            except (ValueError, OSError, UnicodeDecodeError):
                break
            if not line:
                break
            if len(line) > MAX_LINE and not line.endswith("\n"):
                break
            lines.put(line)
        lines.put(None)


def parse_reply(action):
    """-> (command[23], cameras) or SolverAborted. The kit hands over the reply's "action": 26 numbers, the robot's 23
    followed by one flag per camera (head, left_wrist, right_wrist; above 0.5 = send that frame with the next observation).
    A malformed reply aborts the shift; it must never crash the grader."""
    if not isinstance(action, list) or len(action) != 26:
        raise SolverAborted("action must be 26 finite numbers")
    a = []
    for v in action:
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            raise SolverAborted("malformed action")
        try:
            fv = float(v)
        except (TypeError, ValueError, OverflowError):
            raise SolverAborted("malformed action")
        if not math.isfinite(fv) or abs(fv) >= MAX_ACTION_ABS:
            raise SolverAborted("action must be 26 finite numbers")
        a.append(fv)
    return a[:23], [c for c, f in zip(CAMERAS, a[23:]) if f > 0.5]


def oracle_token():
    """Safely read .oracle_token before launching the solver (no symlinks, FIFOs, or oversize files)."""
    path = os.path.join(agent_home(), "submission", ".oracle_token")
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError:
        return ""
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_size == 0 or info.st_size > MAX_TOKEN_BYTES:
            return ""
        raw = os.read(fd, MAX_TOKEN_BYTES + 1)
        if len(raw) > MAX_TOKEN_BYTES:
            return ""
        return raw.decode("utf-8", "strict").strip()
    except (OSError, UnicodeDecodeError):
        return ""
    finally:
        try:
            os.close(fd)
        except OSError:
            pass


def perturbed(obs, lock):
    """Probe copy: the joint readings shifted a little. A controller that ignores its observation answers both alike."""
    p = json.loads(json.dumps(obs))
    vals = p["proprio"]
    p["proprio"] = lock.perturb(vals)
    return p


def run_shift(sim, solver, lock, config, seed, salt=0, token=None, agent_uid=None, deadline=None):
    """One shift under strictly physical grasping."""
    parts = int(config.get("events_per_shift", 20))
    horizon = int(config.get("max_steps_per_shift", 30000))
    slack = float(config.get("program_slack_s", 10.0))
    pace = float(config.get("program_time_per_sim_time", 1.0))
    wall_budget_s = float(config.get("shift_wall_budget_s", 1400.0))
    if token is None:
        token = oracle_token()
    obs = sim.reset(STATION, seed, parts, cameras=CAMERAS, salt=salt, token=token)
    if token:
        try:
            obs["truth"] = sim.truth(token)
        except SimError:
            token = ""
    reply_deadline = float(config.get("reply_deadline_s", 0.1))
    allowed = int(config.get("late_replies_allowed", 3))
    grace = float(config.get("first_reply_grace_s", 5.0))
    wall_cap = float(config.get("reply_wall_cap_s", 10.0))
    solver.reset()
    t = 0
    program = 0.0
    t0 = int(obs["t"])
    shift_t0 = time.monotonic() if deadline is not None else None
    behind = False
    late = 0
    slowest = 0.0
    pgid = os.getpgid(solver.proc.pid)
    meter = CpuMeter(pgid, uid=agent_uid) if agent_uid is not None else CpuMeter(pgid)
    cpu0 = meter.seconds()
    while not obs["done"] and t < horizon:
        if deadline is not None:
            if deadline.expired:
                raise SolverAborted("verifier deadline reached")
            if (time.monotonic() - shift_t0) > wall_budget_s:
                raise SolverAborted("shift wall-clock budget exceeded")
        probed = lock.due()
        tic = time.monotonic()
        reply = lock.probe(solver, t, obs, perturbed(obs, lock)) if probed else solver.act(t, obs)
        wall = (time.monotonic() - tic) / (2.0 if probed else 1.0)
        cpu1 = meter.seconds()
        took = max(0.0, cpu1 - cpu0) / (2.0 if probed else 1.0)
        cpu0 = cpu1
        if wall > wall_cap:
            took = max(took, wall)
        program += took
        if t > 0 or took > grace:
            slowest = max(slowest, took)
            if took > (reply_deadline if t > 0 else grace):
                late += 1
        if late > allowed or program > pace * (int(obs["t"]) - t0) / 30.0 + slack:
            behind = True
            break
        action, cams = parse_reply(reply)
        obs = sim.step(action, cams)
        t += 1
        if token:
            try:
                obs["truth"] = sim.truth(token)
            except SimError:
                token = ""
    s = sim.summary()
    s["blind"] = bool(
        not token
        and int(s.get("frames_charged", 0)) == 0
        and (int(s.get("placed", 0)) + int(s.get("held_only", 0))) > 0
    )
    if s["blind"]:
        s["score"] = 0.0
    s["program_time_s"] = round(program, 2)
    s["simulated_time_s"] = round((int(obs["t"]) - t0) / 30.0, 2)
    s["fell_behind"] = bool(behind)
    s["late_replies"] = int(late)
    s["slowest_reply_s"] = round(slowest, 4)
    return s


def main():
    config = stage_config()
    anchor, meta = read_anchor()
    rng = seed_rng()

    def _on_expire(elapsed_s):
        write_verdict(zero_verdict(
            reason="verifier deadline reached after {:.0f} s".format(elapsed_s),
            anchored=anchor is not None,
        ))

    with VerifierDeadline(float(config.get("verifier_deadline_s", 9600.0)), _on_expire) as deadline:
        _run_main(config, anchor, meta, rng, deadline)


def _run_main(config, anchor, meta, rng, deadline):
    hidden = json.load(open(os.path.join(HERE, "hidden", "shifts.json")))
    shifts = hidden["seeds"][: int(config.get("shifts", 6))]
    salt = int(hidden.get("salt", 0))
    lock = ProbeLock(
        rng,
        rate=config.get("probe_rate", 0.01),
        pass_fraction=config.get("probe_pass_fraction", 0.1),
        dims=61,
    )

    uid, gid = _agent_ids()
    _harden_sim_dirs()
    token = oracle_token()
    if not egress_self_test(uid, gid):
        fail("egress self-test failed: seccomp launcher did not block internet sockets")

    scores, aborted, details = [], 0, []
    try:
        solver = GuardedSolver(step_timeout=config.get("step_timeout_s", 30))
    except (SolverMissing, SolverAborted) as exc:
        write_verdict(zero_verdict(reason=str(exc), anchored=anchor is not None))
        return

    token_sha = open(os.path.join(HERE, "oracle_token.sha256")).read().strip()
    try:
        for k, seed in enumerate(shifts):
            if deadline.expired:
                aborted += 1
                scores.append(0.0)
                details.append({"aborted": "verifier deadline reached"})
                continue
            private = tempfile.mkdtemp(prefix="cell-grader-")
            os.chmod(private, 0o700)
            env = dict(
                os.environ,
                CELL_TOKEN_SHA256=token_sha,
                TMPDIR=private,
                OMNIGIBSON_APPDATA_PATH=os.path.join(private, "og-appdata"),
                OPENBLAS_NUM_THREADS="1",
                OMP_NUM_THREADS="1",
                OPENBLAS_CORETYPE="Haswell",
                NPY_DISABLE_CPU_FEATURES="X86_V4 AVX512_ICL AVX512_SPR",
            )
            s = None
            last_sim_err = None
            for attempt in range(2):
                log_path = os.path.join(private, "cell-sim-{}-{}.log".format(k, attempt))
                sim = SimClient(
                    os.path.join(HERE, "cell_server.py"),
                    log_path=log_path,
                    env=env,
                )
                try:
                    s = run_shift(sim, solver, lock, config, seed, salt, token=token, agent_uid=uid, deadline=deadline)
                    last_sim_err = None
                    break
                except SolverAborted as exc:
                    aborted += 1
                    scores.append(0.0)
                    details.append({"aborted": str(exc)[:160]})
                    last_sim_err = None
                    break
                except SimError as exc:
                    last_sim_err = exc
                    tail = ""
                    try:
                        tail = open(log_path, "r", errors="replace").read()[-600:]
                    except OSError:
                        pass
                    print(
                        "[grader] shift {} attempt {} SimError: {} | log tail: {}".format(
                            k, attempt, exc, tail.replace("\n", " | ")
                        ),
                        file=sys.stderr,
                        flush=True,
                    )
                    if attempt == 0 and not deadline.expired and "reset" in str(exc):
                        continue
                    raise
                finally:
                    sim.close()
            shutil.rmtree(private, ignore_errors=True)
            if last_sim_err is not None:
                raise last_sim_err
            if s is not None:
                scores.append(float(s["score"]))
                details.append({
                    k2: s[k2]
                    for k2 in (
                        "score", "placed", "held_only", "bystanders_moved",
                        "score_first_third", "score_last_third", "steps",
                        "frames_charged", "program_time_s", "simulated_time_s",
                        "fell_behind", "late_replies", "slowest_reply_s", "blind",
                    )
                })
            print("[grader] shift {}: {}".format(k, details[-1]), file=sys.stderr, flush=True)
    except SimError as exc:
        raise SystemExit("task error: {}".format(exc))
    finally:
        solver.close()

    measured = sum(scores) / len(scores) if scores else 0.0
    flat = {
        "shift{}_{}".format(k, key): float(d[key])
        for k, d in enumerate(details)
        for key in (
            "score", "placed", "score_first_third", "score_last_third",
            "program_time_s", "simulated_time_s", "fell_behind",
            "late_replies", "slowest_reply_s", "blind",
        )
        if key in d
    }
    verdict = ratio_rewards(
        measured, anchor, cap=config.get("scoring_cap", 1.5), higher_is_better=True,
        metric_name=meta.get("metric", "part_pickup_score"),
        locks_ok=lock.ok, extra=dict(lock.rewards(), shifts_aborted=aborted, **flat),
        full_at=meta.get("full_at", 1.0),
    )
    verdict["diagnostic"] = json.dumps({"shifts": details})[:4000]
    write_verdict(verdict)


if __name__ == "__main__":
    main()
