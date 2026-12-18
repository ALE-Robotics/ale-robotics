"""The grader. Runs as ROOT in a fresh verifier sandbox, after the agent is gone.

Pattern: artifact_rollout. The submission is a program. The grader mounts several hidden
instruments, each new and different (plant.random_instrument: cable ratios, coupling, motor
offsets, servo lags and lost motion within the datasheet's tolerances). For each
it records the calibration recording the robot makes after a mount (case.py: two minutes of
stock-firmware motion, the stereo endoscope's video rendered here, the endoscope pose the robot
reports), hands it with a request of hidden trajectories to the program, run once at the
agent's UID (`robotics_grader.deprivileged`), and plays the returned motor-command sequences
through that instrument back to back, in the request's order, from the state the recording left
(nothing re-settles the wrist), each with fresh run-to-run friction and servo variation. It
measures the RMS jaw-tip position error (mm) over all instruments, both jaws and every scored
instant, and the metric is the score that error gives, tip_accuracy_score =
max(0, 1 - rmse / 0.3 mm): 1 for a wrist that goes exactly where it is told, 0 at 0.3 mm or
more. A careful recalibration of the cable relations leaves more than 0.3 mm even with the
servo lag compensated (the datasheet's relations re-fitted by least squares from the true joint
angles of the calibration recording, plus first-order lag inversion: 0.40 mm pooled over 200
instruments, below 0.3 mm in about one set of eight in a million), so the score counts only
what a submission achieves beyond that: the lost motion, and the angles it has to read from
the video.

What keeps the number honest:
* tests/ (this file, the plant, the anchor) is absent while the agent works;
* instruments, trajectories and per-episode variation are drawn from OS entropy in this
  process. Only the current instrument folder is readable during each invocation.
  The token adds the camera transform only to the reference recording.
* the program runs at the agent's UID and cannot read this process or /opt/ale; only the
  motor commands it writes are used, and the error is computed here from the plant's state.

An episode whose commands are missing, malformed or non-finite is charged the error of the
drive's stock firmware (the datasheet's nominal mapping) on that trajectory: never dropped,
so failing an episode never beats trying it.
"""

import hashlib
import hmac
import json
import pwd
import stat
import subprocess
import os
import signal
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import numpy as np  # noqa: E402

import case as C  # noqa: E402
import plant as P  # noqa: E402
import render_frames as RF  # noqa: E402
from robotics_grader import (  # noqa: E402
    deprivileged,
    measured_rewards,
    read_anchor,
    seed_rng,
    stage_config,
    write_verdict,
    zero_verdict,
)
from robotics_grader.account import account_processes, clear_agent_account  # noqa: E402
from robotics_grader.stage import agent_home, agent_user  # noqa: E402

NUMERICS_ENV = {
    "OPENBLAS_NUM_THREADS": "1",
    "OMP_NUM_THREADS": "1",
    "MKL_NUM_THREADS": "1",
    "OPENBLAS_CORETYPE": "Haswell",
}
MAX_RESPONSE_BYTES = 200 * 1024 * 1024
ZERO_SCORE_RMSE_MM = 0.3      # the tip error that scores 0 (instruction.md states it)


def tip_sq_errors(inst, desired_joints, actual_joints, skip):
    d1, d2 = P.jaw_tips(*desired_joints[skip:].T, inst.l1, inst.l2)
    a1, a2 = P.jaw_tips(*actual_joints[skip:].T, inst.l1, inst.l2)
    return np.concatenate([np.sum((d1 - a1) ** 2, axis=1), np.sum((d2 - a2) ** 2, axis=1)])


def make_cases(config, rng):
    """Hidden instruments, their recordings and requests, from 64-bit OS-entropy seeds."""
    return [C.make_case(np.random.default_rng(rng.seed(bits=64)),
                        int(config.get("episodes_per_instrument", 6)),
                        float(config.get("episode_seconds", 20.0)),
                        float(config.get("friction_spread", 0.03)),
                        float(config.get("lag_spread", 0.03)))
            for _ in range(int(config.get("instruments", 4)))]


def _render(args):
    spec, out = args
    RF.render_spec(spec, out)


def oracle_token_ok(submission):
    """Decide once, before the first invocation. Never follow a submitted token link."""
    try:
        directory = os.open(submission, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            fd = os.open(".oracle_token", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
                         dir_fd=directory)
        finally:
            os.close(directory)
        with os.fdopen(fd, "rb", buffering=0) as f:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or info.st_size > 256:
                return False
            data = f.read(257)
        if len(data) > 256 or len(data.strip()) != 64:
            return False
    except OSError:
        return False
    path = os.path.join(os.path.dirname(__file__), "hidden", "oracle_token.sha256")
    with open(path, encoding="ascii") as f:
        expected = f.read().strip()
    return hmac.compare_digest(hashlib.sha256(data.strip()).hexdigest(), expected)


def stage_cases(work, cases, privileged):
    """Pre-render as root. Keep each instrument private until its own call."""
    from multiprocessing import Pool
    folders = []
    for i, cs in enumerate(cases):
        folder = os.path.join(work, "instrument_{:d}".format(i))
        os.mkdir(folder, 0o700)
        C.write_case(folder, cs)
        if privileged:
            # Never serialize the renderer spec, angles, seeds or future plant variation.
            spec = cs["rec"]["spec"]
            path = os.path.join(folder, "calibration", "endoscope_pose.json")
            with open(path) as f:
                pose = json.load(f)
            pose["oracle_extrinsics"] = {"R_left_camera": spec["R"], "p_left_camera": spec["pos"]}
            with open(path, "w") as f:
                json.dump(pose, f)
        folders.append(folder)
    with Pool(2) as pool:
        pool.map(_render, [(cs["rec"]["spec"], os.path.join(f, "calibration", "endoscope"))
                           for cs, f in zip(cases, folders)])
    for folder in folders:
        for root, dirs, files in os.walk(folder):
            for name in dirs:
                os.chmod(os.path.join(root, name), 0o755)
            for name in files:
                os.chmod(os.path.join(root, name), 0o644)
    os.chmod(work, 0o711)
    return folders


def read_response(resp):
    """Read only a bounded regular file in the dedicated output directory."""
    fd = os.open(resp, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb", buffering=0) as f:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > MAX_RESPONSE_BYTES:
            raise ValueError("invalid response file")
        raw = f.read(MAX_RESPONSE_BYTES + 1)
    if len(raw) > MAX_RESPONSE_BYTES:
        raise ValueError("oversized response")
    data = json.loads(raw)
    return {item["id"]: item.get("motor_cmd") for item in data.get("episodes", [])
            if isinstance(item, dict) and isinstance(item.get("id"), str)}


def run_program(folder, config):
    """Expose exactly one read-only recording and a fresh writable output path."""
    pw = pwd.getpwnam(agent_user())
    # The private parent remains root-owned, so the agent cannot replace the output directory.
    with tempfile.TemporaryDirectory(prefix="wrist-output-", dir="/tmp") as work:
        output = os.path.join(work, "out")
        os.mkdir(output, 0o700)
        os.chown(output, pw.pw_uid, pw.pw_gid)
        os.chmod(work, 0o711)
        os.chmod(folder, 0o755)
        try:
            return invoke(folder, os.path.join(output, "response.json"), config)
        finally:
            os.chmod(folder, 0o700)


def invoke(folder, resp, config):
    home = agent_home()
    submission = os.path.join(home, "submission")
    entry = os.path.join(submission, "run.sh")
    if not os.path.isfile(entry):
        return None, "missing run.sh"
    env = dict(NUMERICS_ENV, HOME=home, PATH=os.environ["PATH"], LANG="C.UTF-8",
               MUJOCO_GL="osmesa", PYOPENGL_PLATFORM="osmesa")
    budget = float(config["program_timeout_s"])
    started = time.monotonic()
    proc = deprivileged(["bash", entry, folder, resp], cwd=submission, env=env,
                        stdin=subprocess.DEVNULL, stdout=sys.stderr, stderr=sys.stderr,
                        start_new_session=True)
    try:
        proc.wait(timeout=budget)
        note = "exited {} after {:.1f} s".format(proc.returncode, time.monotonic() - started)
    except subprocess.TimeoutExpired:
        note = "exceeded its {:.0f} s budget".format(budget)
    finally:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        proc.wait(timeout=10)
    # No surviving agent process may observe the next instrument or alter this reply.
    uid = pwd.getpwnam(agent_user()).pw_uid
    for _ in range(20):
        if not account_processes(uid, keep=0):
            break
        time.sleep(0.05)
    else:
        raise ResidualProcesses("agent processes survived an instrument")
    try:
        return read_response(resp), note
    except (OSError, ValueError, AttributeError, TypeError, RecursionError):
        return {}, note + ", no usable response"


class ResidualProcesses(RuntimeError):
    pass


def as_commands(raw, n):
    """An N x 3 finite float array, or None."""
    # JSON strings and booleans are not numeric motor commands. NumPy would coerce both.
    if not isinstance(raw, list) or len(raw) != n:
        return None
    if any(not isinstance(row, list) or len(row) != 3
           or any(type(v) not in (int, float) for v in row) for row in raw):
        return None
    try:
        arr = np.asarray(raw, dtype=float)
    except (TypeError, ValueError, OverflowError):
        return None
    if arr.shape != (n, 3) or not np.all(np.isfinite(arr)):
        return None
    return arr


def main():
    config = stage_config()
    rng = seed_rng()
    anchor, _ = read_anchor()
    skip = int(round(float(config.get("skip_seconds", 0.25)) / P.DT))
    entry = os.path.join(agent_home(), "submission", "run.sh")
    if not os.path.isfile(entry):
        note = "no /home/user/submission/run.sh"
        write_verdict(zero_verdict(reason=note, anchored=anchor is not None,
                                   extra={"oracle_token": 0.0}), diagnostic=note)
        return
    if not clear_agent_account()["cleared"]:
        raise RuntimeError("verifier failed to clear the agent account")
    privileged = oracle_token_ok(os.path.dirname(entry))
    try:
        with tempfile.TemporaryDirectory(prefix="wrist-grade-", dir="/tmp") as work:
            cases = make_cases(config, rng)
            start = time.monotonic()
            folders = stage_cases(work, cases, privileged)
            staging_s = time.monotonic() - start
            grade(config, anchor, skip, cases, folders, privileged, staging_s)
    except ResidualProcesses as exc:
        write_verdict(zero_verdict(reason=str(exc), anchored=anchor is not None,
                                   extra={"oracle_token": float(privileged)}), diagnostic=str(exc))


def grade(config, anchor, skip, cases, folders, privileged, staging_s):

    sq, bad, clipped, answered, notes, per_inst = [], 0, 0, 0, [], []
    for i, (cs, folder) in enumerate(zip(cases, folders)):
        commands, note = run_program(folder, config)
        commands = commands or {}
        inst_sq = []
        # the episodes run back to back, in the request's order, from where the calibration
        # recording left the wrist: nothing re-settles it in between
        state = cs["rec"]["end"]
        for e in cs["episodes"]:
            joints = P.pyg_to_joints(e["pyg"])
            cmd = as_commands(commands.get(e["id"]), len(joints))
            if cmd is None:
                bad += 1
                cmd = P.nominal_commands(joints)
            else:
                answered += 1
            clipped += int(np.sum(np.abs(cmd) > P.MOTOR_LIMIT))
            actual, _, state = P.simulate(cs["inst"], cmd, e["scale_r"], e["scale_tau"],
                                          start=state, return_state=True)
            inst_sq.append(tip_sq_errors(cs["inst"], joints, actual, skip))
        inst_sq = np.concatenate(inst_sq)
        sq.append(inst_sq)
        per_inst.append(float(np.sqrt(inst_sq.mean())))
        notes.append("instrument {}: program {}, tip RMSE {:.4f} mm".format(i, note, per_inst[-1]))
        print("[grader] " + notes[-1], file=sys.stderr, flush=True)
    measured = float(np.sqrt(np.concatenate(sq).mean()))
    n_eps = sum(len(cs["episodes"]) for cs in cases)
    if answered == 0:
        reason = "no episode had usable commands ({})".format("; ".join(notes))
        write_verdict(zero_verdict(reason=reason, anchored=anchor is not None,
                                   extra={"oracle_token": float(privileged)}), diagnostic=reason)
        return

    # The reward is the score as measured; tests/anchor.json is the record of the reference's
    # own score and is not part of it.
    score = max(0.0, 1.0 - measured / ZERO_SCORE_RMSE_MM)
    verdict = measured_rewards(
        score,
        metric_name="tip_accuracy_score",
        extra=dict(oracle_token=float(privileged), staging_seconds=staging_s,
                   tip_rmse_mm=measured, episodes_invalid=bad, commands_clipped=clipped,
                   worst_instrument_rmse_mm=max(per_inst)),
        anchor_recorded=anchor is not None,
    )
    diagnostic = ("tip RMSE {:.4f} mm over {} instruments, {} episodes ({} invalid), "
                  "score {:.4f}; {}").format(measured, len(cases), n_eps, bad, score,
                                             "; ".join(notes))
    write_verdict(verdict, diagnostic=diagnostic)
    print("[grader] tip_rmse_mm={:.4f} score={:.4f} anchor={} reward={:.3f}".format(
        measured, score, anchor, verdict["rewards"]["reward"]), file=sys.stderr, flush=True)


if __name__ == "__main__":
    main()
