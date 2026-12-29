"""Authoritative MuJoCo closed-loop evaluation on hidden randomized layouts."""

import hashlib
import json
import os
from pathlib import Path
import pwd
from secrets import compare_digest
import stat
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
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
    stage_dir,
    write_verdict,
    zero_verdict,
)
from robotics_grader.stage import agent_home, fail, secure_exec_path  # noqa: E402

NONET = os.path.join(HERE, "nonet_exec.py")

def write_verdict_hook(verdict, **kwargs):
    out = os.environ.get("ARB_OFFLINE_VERDICT")
    if out:
        write_verdict(verdict, path=out, **kwargs)
    else:
        write_verdict(verdict, **kwargs)

MAX_LINE = 1 << 16


def _agent_ids():
    pw = pwd.getpwnam(agent_user())
    return pw.pw_uid, pw.pw_gid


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
    """Kit Solver spawned through the AF_UNIX-only seccomp launcher, with a reply-line cap."""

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
                env={
                    "PATH": "/opt/venv/bin:/usr/bin:/bin",
                    "PYTHONPATH": "/opt/curtain",
                    "HOME": agent_home(),
                    "OPENBLAS_NUM_THREADS": "1",
                    "OMP_NUM_THREADS": "1",
                    "MKL_NUM_THREADS": "1",
                    "OPENBLAS_CORETYPE": "Haswell",
                    "NPY_DISABLE_CPU_FEATURES": "X86_V4 AVX512_ICL AVX512_SPR",
                },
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


def oracle_authorized(submission):
    """Recognize the reference artifact without opening a link, blocking on a pipe, or crashing on hostile paths."""
    token_path = Path(submission) / ".oracle_token"
    try:
        fd = os.open(token_path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError:
        return False
    try:
        with os.fdopen(fd, "rb") as token:
            info = os.fstat(token.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_size != 65:
                return False
            digest = hashlib.sha256(token.read(66)).hexdigest()
    except OSError:
        return False
    expected = (Path(stage_dir()) / "oracle_token.sha256").read_text().strip()
    return compare_digest(digest, expected)


def checked_action(env, value):
    try:
        return env.clip_action(value).tolist()
    except (TypeError, ValueError, OverflowError) as error:
        raise SolverAborted(str(error)) from error


def perturbed_obs(obs, lock):
    """Return a shallow copy of obs with the 14 arm joint angles gently perturbed for ProbeLock."""
    rs = list(obs["robot_state"])
    arm = rs[4:11] + rs[12:19]
    shifted = lock.perturb(arm)
    rs[4:11] = shifted[:7]
    rs[12:19] = shifted[7:14]
    copy_obs = dict(obs)
    copy_obs["robot_state"] = rs
    return copy_obs


def run_episode(env, solver, lock, *, steps, settle_steps, privileged, deadline,
                episode_wall_budget_s, controller_wall_budget_s):
    from eval_scene import encode_observation

    ack = solver.request({"type": "reset"})
    if not isinstance(ack, dict) or ack.get("ok") is not True:
        raise SolverAborted("reset requires a true acknowledgment")
    ep_start = time.monotonic()
    ctrl_wall = 0.0
    steps_taken = 0
    stop_reason = None
    with env.rgbd_cameras(privileged=privileged) as capture:
        for t in range(steps):
            if deadline.expired or (time.monotonic() - ep_start) > episode_wall_budget_s:
                raise SolverAborted("episode wall-clock budget exceeded")
            obs = encode_observation(capture())
            tic = time.monotonic()
            if lock.due():
                p_obs = perturbed_obs(obs, lock)
                if lock.rng.random() < 0.5:
                    r_probe = solver.request({"type": "act", "t": t, "obs": p_obs})
                    r_real = solver.request({"type": "act", "t": t, "obs": obs})
                else:
                    r_real = solver.request({"type": "act", "t": t, "obs": obs})
                    r_probe = solver.request({"type": "act", "t": t, "obs": p_obs})
                ctrl_wall += (time.monotonic() - tic) * 0.5
                if not isinstance(r_real, dict):
                    raise SolverAborted("reply must be a JSON object")
                if r_real.get("done") is True:
                    stop_reason = r_real.get("reason")
                    break
                if (isinstance(r_probe, dict) and "action" in r_probe
                        and "action" in r_real):
                    lock.record(r_probe["action"], r_real["action"])
                reply = r_real
            else:
                reply = solver.request({"type": "act", "t": t, "obs": obs})
                ctrl_wall += time.monotonic() - tic
            if ctrl_wall > controller_wall_budget_s:
                raise SolverAborted("cumulative controller wall-clock budget exceeded")
            if not isinstance(reply, dict):
                raise SolverAborted("reply must be a JSON object")
            if reply.get("done") is True:
                stop_reason = reply.get("reason")
                break
            if "action" not in reply:
                raise SolverAborted("solver error: {}".format(reply.get("error", "no action")))
            action = checked_action(env, reply["action"])
            try:
                env.apply_action(action)
            except RuntimeError as exc:
                raise SolverAborted("simulation warning under controller action: {}".format(exc)) from exc
            steps_taken = t + 1

    # Mandatory passive settling window so transient contact ticks cannot claim installation.
    try:
        env.settle(steps=settle_steps)
    except RuntimeError as exc:
        raise SolverAborted("simulation warning during settling: {}".format(exc)) from exc
    out = env.measure()
    out["steps"] = steps_taken
    if stop_reason is not None:
        out["stop_reason"] = str(stop_reason)[:160]
    return out


def main():
    config = stage_config()
    anchor, meta = read_anchor(os.environ.get("ARB_OFFLINE_ANCHOR", "anchor.json"))
    rng = seed_rng()

    def _on_expire(elapsed_s):
        write_verdict_hook(zero_verdict(
            reason="verifier deadline reached after {:.0f} s".format(elapsed_s),
            anchored=anchor is not None,
        ))

    with VerifierDeadline(float(config.get("verifier_deadline_s", 8400.0)), _on_expire) as deadline:
        _run_main(config, anchor, meta, rng, deadline)


def _run_main(config, anchor, meta, rng, deadline):
    submission = Path(agent_home()) / "submission"
    uid, gid = _agent_ids()
    privileged = oracle_authorized(submission)
    if not egress_self_test(uid, gid):
        fail("egress self-test failed: seccomp launcher did not block internet sockets")

    hidden = json.loads((Path(HERE) / "hidden" / "episodes.json").read_text())
    episodes = hidden["episodes"]
    lock = ProbeLock(
        rng,
        rate=float(config.get("probe_rate", 0.005)),
        pass_fraction=float(config.get("probe_pass_fraction", 0.1)),
        magnitude=0.40,
        dims=14,
    )

    try:
        solver = GuardedSolver(step_timeout=config.get("step_timeout_s", 8), submission=str(submission))
    except (SolverMissing, SolverAborted) as error:
        write_verdict_hook(zero_verdict(reason=str(error), anchored=anchor is not None))
        return

    from eval_scene import EvalCurtainScene

    scores = []
    threading_scores = []
    installation_scores = []
    aborted = 0
    details = []
    try:
        for idx, ep in enumerate(episodes):
            if deadline.expired:
                aborted += 1
                scores.append(0.0)
                threading_scores.append(0.0)
                installation_scores.append(0.0)
                details.append({"episode": idx, "aborted": "verifier deadline reached"})
                continue
            env = EvalCurtainScene(ep, robot=True)
            try:
                res = run_episode(
                    env,
                    solver,
                    lock,
                    steps=int(config.get("max_steps", 7200)),
                    settle_steps=int(config.get("settle_steps", 40)),
                    privileged=privileged,
                    deadline=deadline,
                    episode_wall_budget_s=float(config.get("episode_wall_budget_s", 4000.0)),
                    controller_wall_budget_s=float(config.get("controller_wall_budget_s", 1800.0)),
                )
                scores.append(float(res["score"]))
                threading_scores.append(float(res["threading_score"]))
                installation_scores.append(float(res["installation_score"]))
                det = {
                    "episode": idx,
                    "score": float(res["score"]),
                    "threading_score": float(res["threading_score"]),
                    "installation_score": float(res["installation_score"]),
                    "correct_eyelets": len(res["correct_eyelets"]),
                    "rod_on_both_brackets": bool(res["rod_on_both_brackets"]),
                    "installed": bool(res["installed"]),
                    "steps": int(res.get("steps", 0)),
                }
                if res.get("stop_reason"):
                    det["stop_reason"] = res["stop_reason"]
                details.append(det)
            except SolverAborted as error:
                aborted += 1
                scores.append(0.0)
                threading_scores.append(0.0)
                installation_scores.append(0.0)
                details.append({"episode": idx, "aborted": str(error)[:160]})
            finally:
                env.close()
            print("[grader] episode {}: {}".format(idx, details[-1]), file=sys.stderr, flush=True)
    finally:
        solver.close()

    measured = sum(scores) / len(scores) if scores else 0.0
    extra = dict(
        lock.rewards(),
        privileged_mode=1.0 if privileged else 0.0,
        episodes_aborted=float(aborted),
        mean_threading_score=sum(threading_scores) / len(threading_scores) if threading_scores else 0.0,
        mean_installation_score=sum(installation_scores) / len(installation_scores) if installation_scores else 0.0,
    )
    for d in details:
        if "score" in d:
            extra["episode{}_score".format(d["episode"])] = float(d["score"])
    verdict = ratio_rewards(
        measured,
        anchor,
        higher_is_better=True,
        metric_name=meta["metric"],
        locks_ok=lock.ok,
        full_at=meta["full_at"],
        extra=extra,
    )
    verdict["diagnostic"] = json.dumps({"episodes": details})[:4000]
    write_verdict_hook(verdict)


if __name__ == "__main__":
    main()
