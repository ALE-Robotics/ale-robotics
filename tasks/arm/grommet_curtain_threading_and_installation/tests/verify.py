"""Authoritative MuJoCo closed-loop evaluation."""

import errno
import hashlib
import os
from pathlib import Path
from secrets import compare_digest
import stat

from robotics_grader import ProbeLock, Solver, SolverAborted, SolverMissing, stage_dir
from robotics_grader import ratio_rewards, read_anchor, seed_rng, stage_config, write_verdict, zero_verdict
from robotics_grader.stage import agent_home


def oracle_authorized(submission):
    """Recognize the reference artifact without opening a link or blocking on a pipe."""
    token_path = Path(submission) / ".oracle_token"
    try:
        fd = os.open(token_path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError as error:
        if error.errno in (errno.ENOENT, errno.ELOOP, errno.EACCES):
            return False
        raise
    with os.fdopen(fd, "rb") as token:
        info = os.fstat(token.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_size != 65:
            return False
        digest = hashlib.sha256(token.read(66)).hexdigest()
    expected = (Path(stage_dir()) / "oracle_token.sha256").read_text().strip()
    return compare_digest(digest, expected)


def checked_action(env, value):
    try:
        return env.clip_action(value).tolist()
    except (TypeError, ValueError, OverflowError) as error:
        raise SolverAborted(str(error)) from error


def probe_observation(obs, rng):
    from mujoco_scene import ARM_SLICES

    state = obs["robot_state"].copy()
    for arm in ARM_SLICES:
        state[arm] = [q + rng.uniform(-.025, .025) for q in state[arm]]
    return {**obs, "robot_state": state}


def run_episode(env, solver, *, steps, lock, rng, privileged=False):
    from mujoco_scene import encode_observation

    solver.reset()
    with env.rgbd_cameras(privileged=privileged) as capture:
        for t in range(steps):
            obs = encode_observation(capture())
            if lock.due():
                action = lock.probe(solver, t, obs, perturbed=probe_observation(obs, rng))
            else:
                action = solver.act(t, obs)
            env.apply_action(checked_action(env, action))
    return env.measure()


def main():
    config = stage_config()
    rng = seed_rng()
    anchor, meta = read_anchor()
    submission = Path(agent_home()) / "submission"
    privileged = oracle_authorized(submission)
    try:
        solver = Solver(step_timeout=config["step_timeout_s"], submission=str(submission))
    except (SolverMissing, SolverAborted) as error:
        write_verdict(zero_verdict(reason=str(error), anchored=anchor is not None))
        return

    try:
        from mujoco_scene import CurtainScene

        env = CurtainScene(robot=True, seed=rng.seed(bits=64))
        lock = ProbeLock(rng, rate=config["probe_rate"], pass_fraction=config["probe_pass_fraction"],
                         canonical=lambda value: checked_action(env, value))
        try:
            score = run_episode(env, solver, steps=config["max_steps"], lock=lock, rng=rng, privileged=privileged)
        except SolverAborted as error:
            verdict = zero_verdict(reason=str(error), anchored=anchor is not None)
        else:
            directions = score["threading_counts_by_direction"]
            verdict = ratio_rewards(
                score["score"], anchor, higher_is_better=True, metric_name=meta["metric"],
                locks_ok=lock.ok, full_at=meta["full_at"],
                extra={
                    **lock.rewards(),
                    "privileged_mode": privileged,
                    "threading_score": score["threading_score"],
                    "installation_score": score["installation_score"],
                    "correct_eyelets": len(score["correct_eyelets"]),
                    "threading_from_negative_end": directions[0],
                    "threading_from_positive_end": directions[1],
                    "rod_on_both_brackets": score["rod_on_both_brackets"],
                },
            )
        write_verdict(verdict)
    finally:
        solver.close()


if __name__ == "__main__":
    main()
