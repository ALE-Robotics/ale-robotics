"""The grader. Runs as ROOT in the verify stage, after the agent is gone.

This is the closed_loop pattern: the grader owns the simulator and drives the agent's
policy step by step. The three properties that make the resulting number trustworthy:

* `tests/` is absent from the sandbox while the agent works, so nothing here — this file,
  the anchor, the config — was ever readable by the agent.
* The solver runs at the AGENT's UID (`robotics_grader.Solver` spawns it through
  `runuser`), so the agent's code cannot read this process, its environment, or /opt/ale,
  and cannot write the verdict.
* Seeds are drawn from OS entropy inside this process and never touch disk, and the metric
  is computed from this process's own simulator state. Nothing the solver prints is an
  input to the score.

To turn this into your task: replace `TemplateReach` with your environment (imported from
the image), and adjust `run_episodes` to your task's stepping and to your metric. Leave the
structure alone — the abort handling, the probe lock, and the verdict through the kit are
the parts that must not vary.

The reward is the task's metric itself (`measured_rewards`): a number in [0, 1] where 1 is
a perfect result. `tests/anchor.json` records what the reference solution measured when
the task was reviewed; it is read here only to say in the verdict whether that record
exists, and no score is computed from it.

The wire is keyed by the step index `t`, which this loop owns. A probed step is asked
twice with the same `t` (`lock.probe`) — real and perturbed, in a hidden order — and only
the real reply reaches the simulator; nothing on the wire marks the probe.

For the other two patterns:

* **open_loop** — delete the `Solver`. The agent's problems and answers already exist on
  disk from the agent phase; read its answers, re-simulate them under your own dynamics,
  and reject any answer that does not match the state it claims to start from.
* **artifact_rollout** — delete the `Solver` too. Load the agent's frozen artifact inside
  `robotics_grader.deprivileged` (deserializing as root hands the grader over), then roll
  it out yourself on hidden seeds. No wire means no probe lock is needed.
"""

import math
import os
import sys

# Sibling files — env.py and the vendored robotics_grader/ package — import from this
# stage folder (tests/, staged at /opt/ale/tests). The canonical robotics_grader lives at
# the repo root (shared/); the copy here is byte-identical, CI-checked, and travels with
# the task, because the engine stages exactly this folder and nothing else.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from env import TemplateReach  # noqa: E402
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


def run_episodes(config, rng):
    """Drive the agent's solver through every scored episode.

    Returns each episode's goal progress — a SCORE in [0, 1], where 1 is perfect: at every
    step the fraction of the starting distance to the goal that has been closed (0 at the
    start or farther away, 1 on the goal), averaged over the episode's steps. The
    environment's own reward is the negative distance to the goal, a cost in the
    environment's units. A cost is not a score, and the kit refuses to guess a scale for
    one, so the grader turns it into a score here: against what doing nothing costs.

    An episode that aborts (solver crash, stalled step, protocol violation, malformed
    action) scores what standing still scores: 0. Dropping it instead would let a weak
    policy abort the episodes it would do badly in and average only the ones it does well
    in; scored like this, aborting can never beat trying.
    """
    episodes = int(config.get("episodes", 10))
    lock = ProbeLock(
        rng,
        rate=config.get("probe_rate", 0.1),
        pass_fraction=config.get("probe_pass_fraction", 0.5),
        dims=2,  # perturb the position components of [x, y, vx, vy, gx, gy]
    )

    env = TemplateReach()
    scores, aborted = [], 0
    # Raises SolverMissing (no run.sh) or SolverAborted (it never comes up); main() scores both 0.
    solver = Solver(step_timeout=config.get("step_timeout_s", 30))
    try:
        for episode in range(episodes):
            # Hidden, in memory only. 64 bits: the agent holds a copy of this simulator, and
            # a 31-bit seed can be brute-forced from the first observation. (Here the seed
            # decides only what that observation already shows; in a task with hidden
            # parameters it decides everything.)
            seed = rng.seed(bits=64)
            total, steps = 0.0, 0
            obs = env.reset(seed)
            # The starting distance, by the environment's own formula: a policy that never
            # moves then measures exactly 0 (another formula can differ in the last bit).
            start = math.sqrt((obs[0] - obs[4]) ** 2 + (obs[1] - obs[5]) ** 2)
            try:
                solver.reset()
                for t in range(env.max_steps):
                    if lock.due():
                        # Ask this step twice with the same t — the real observation and
                        # a perturbed copy, in a hidden order — and apply only the real
                        # reply; the perturbed one is compared and thrown away. On the
                        # wire the probe is indistinguishable from any repeated query.
                        action = lock.probe(solver, t, obs)
                    else:
                        action = solver.act(t, obs)
                    obs, reward, done = env.step(_two_numbers(action))
                    total += _progress(-reward, start)   # reward is the negative distance
                    steps += 1
                    if done:
                        break
            except SolverAborted as exc:
                aborted += 1
                scores.append(0.0)
                print("[grader] episode {} aborted ({}); scored 0".format(episode, exc),
                      file=sys.stderr, flush=True)
                continue
            score = total / steps if steps else 0.0
            scores.append(score)
            print("[grader] episode {}: goal_progress={:.4f}".format(episode, score),
                  file=sys.stderr, flush=True)
    finally:
        solver.close()

    return scores, aborted, lock


def _progress(distance, start):
    """The fraction of the starting distance to the goal that is closed at `distance`: 1 on
    the goal, 0 at the starting distance or farther away. Always in [0, 1]."""
    return max(0.0, 1.0 - distance / max(start, 1e-9))


def _two_numbers(action):
    """The solver's action as two finite floats, or a protocol error (the episode aborts;
    a malformed reply must never crash the grader into a task error)."""
    try:
        ax, ay = (float(value) for value in action)
    except (TypeError, ValueError, OverflowError):
        raise SolverAborted("malformed action: {!r}".format(action)[:160])
    if not (math.isfinite(ax) and math.isfinite(ay)):
        raise SolverAborted("non-finite action")
    return [ax, ay]


def main():
    config = stage_config()
    rng = seed_rng()
    # The task's record of its reference solution. No score is computed from it: the
    # verdict only says whether its value is recorded, which the benchmark's gate reads.
    # (A missing or unreadable file is a task error.)
    anchor, _ = read_anchor()

    try:
        scores, aborted, lock = run_episodes(config, rng)
    except (SolverMissing, SolverAborted) as exc:
        # An untouched sandbox is a real, gradeable outcome: validation fails the run
        # unless it scores reward 0.0, so a missing submission scores 0 instead of
        # crashing. So does a submission that never comes up (no READY, or it exits
        # at once): `Solver(...)` raises SolverAborted before the first episode.
        # A crash here would read as a broken task, which this is not.
        write_verdict(zero_verdict(reason=str(exc), anchored=anchor is not None))
        return

    # The task's metric, and so its score: the mean of the episodes' goal progress.
    measured = sum(scores) / len(scores) if scores else 0.0

    verdict = measured_rewards(
        measured,
        metric_name="mean_goal_progress",       # the name tests/anchor.json declares
        locks_ok=lock.ok,                       # a failed match lock scores 0
        extra=dict(lock.rewards(), episodes_aborted=aborted),
        anchor_recorded=anchor is not None,
    )
    # Through the engine's ale_verify.write: /logs/verifier/reward.json gets `reward`
    # (the engine rounds it to two decimals), verification.json beside it the metrics.
    write_verdict(verdict)
    print("[grader] mean_goal_progress={:.4f} reward={:.4f} lock={} aborted={}".format(
        measured, verdict["rewards"]["reward"], lock.ok, aborted), file=sys.stderr, flush=True)


if __name__ == "__main__":
    main()
