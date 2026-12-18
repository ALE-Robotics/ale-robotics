---
name: onboard-open-loop
description: >-
  Build an OPEN_LOOP task for the Agentic Robotics Benchmark (on the ALE engine): the agent produces whole answers offline (plans,
  trajectories, one-shot solutions) and the verify stage RE-SIMULATES every one of them under
  its own dynamics, rejecting any answer that does not start where it claims, teleports between
  states, or breaks the declared constraints. Loaded by onboard-task with its spec payload.
  Drives environment/Dockerfile → solution → tests/verify.py on the vendored robotics_grader
  package → practice grader → the record of the reference solution from a REAL run → a
  `built` answer of the benchmark's gate.
---

# onboard-open-loop — build an open_loop task

Loaded by **onboard-task** with `{task, platform, metric, image, task_dir}`. Ask
only what this pattern needs, then drive the build.

The shape: the agent's work product is **answers**, not a policy. By the time the verify stage
runs they are already on disk, under a path the task declared in `task.toml`'s `artifacts` —
the agent wrote them during its own phase, and `tests/` was not in the sandbox while it did. So
there is no solver process, no wire, and no `ProbeLock`. What `tests/verify.py` does instead is
arithmetic on those answers **under its own dynamics**, plus a structural check that they are
answers to the questions that were asked.

Recomputation is the whole pattern. A number the agent printed next to its answer is not
evidence, it is a claim by the party being measured — and a plan file is the easiest artifact in
robotics to write without solving anything. Read the raw answer, step your own model, let your
own state produce the metric.

Template: `templates/task/` — its `tests/verify.py` is the closed_loop pattern, and
its module docstring says exactly what to delete for this one. Shared machinery: the vendored
`tests/robotics_grader/` package (canonical copy at `shared/robotics_grader/`, byte-equality
enforced in CI). Audited trust boundary: `docs/evidence/isolation-audit.md`.

## Mode-specific questions

1. **What is one problem instance?** A start and a goal, an obstacle field, an initial state, a
   scene. Say it precisely enough that two people would generate the same thing.
2. **Who owns the authoritative copy of the instances?** Two arrangements work, and both rest on
   the agent being unable to move the goalposts:
   * **Grader-owned, with a visible copy.** The instances the metric is computed over live in
     `tests/` (or are generated there from a fixed definition), and `environment/setup/payload/`
     carries the copy the agent works from. If the agent edits its copy it simply answers the
     wrong questions — the same argument the template makes for `tests/env.py` versus
     `environment/setup/payload/template_env.py`.
   * **Handed out per run by `environment/setup/setup.sh`.** Runs before the agent, as root —
     so `chown` whatever the agent must read or rewrite, or your own oracle hits the wall first.
     The generator's per-run seed must stay inside `/opt/ale`, which is `drwx------ root:root`
     and untraversable for the agent's UID, and `tests/verify.py` re-derives from it the exact
     instances that were handed out. Keep it in setup's own `/opt/ale/setup` (the engine
     clears `/opt/ale/tests` before it uploads `tests/`), and keep verification shared (the
     default): a separate verifier starts from a fresh sandbox that holds only the declared
     artifacts. A seed on an agent-stattable path turns "solve the task" into "memorize the
     evaluation".
3. **What is one answer, byte for byte, and at exactly which path?** The engine uses
   `instruction.md` verbatim, with no templating and no path rewriting, so write the paths
   literally; the task chose them and the image is fixed.
4. **How do you re-simulate one answer?** Integrator, timestep, collision model, tolerances. The
   dynamics the grader uses must live in `tests/`, imported from there or from the image —
   never from a file in the agent's workspace.
5. **What does a missing or unparseable answer score?** Zero for that instance, counted in the
   denominator. Dropping it lets an agent that answered three of fifty problems average its way
   to a good score. And score it as a zero, not with `require`/`fail`: those end the run as a
   *task error*, which says your task is broken rather than that the agent failed.

## The match lock is structural — spell it out

There is no probe to fire here, so the lock is a set of checks on the answer itself. At minimum
your grader rejects an answer that:

* **does not start from the state it claims** (start-echo: the classic no-op answer is the
  problem's own initial state, echoed back and dressed as a solution);
* **teleports** — two consecutive states further apart than the dynamics permit in one step,
  which is how a "path" that was interpolated rather than planned gives itself away;
* **violates the declared constraints** — leaves the arena, sweeps through an obstacle,
  exceeds an actuation or velocity bound.

Reject per answer, inside the metric: that instance is a failure. Reserve
`measured_rewards(..., locks_ok=False)` — which zeroes the whole run — for a run-level
finding, the
case where the number was not produced by solving the task at all (every answer identical, every
answer a start-echo). Pass the outcome along in `extra=` including a `match_lock_ok` key, since
the gate reads that key back and reports it.

Say all of this in `instruction.md` too. The lock exists to make fabrication worthless, not to
ambush a contributor working in good faith, and an honest solver loses nothing by being told the
rules.

## Build steps

1. **`environment/Dockerfile`.** Start from the template's: final stage directly FROM the
   official ALE base at an exact version, py3.12 `/opt/venv` with a world-traversable
   interpreter, and the agent-UID import self-check at the end. Add the simulator or planning
   library at a pinned commit, with the reference implementation's own recipe stripped in the
   *same* layer that clones it.
2. **`solution/solve.sh`** — the reference implementation, as it is, run in place of the agent
   by `ale validate` as the same unprivileged account and inside `[agent].timeout_sec`. It
   leaves its answers exactly where `instruction.md` tells the agent to leave them; what it
   scores in a real run is recorded in `tests/anchor.json`, and it need not be 1.0.
3. **`tests/verify.py`** — a plain script, no base class, no hooks. Import from
   `robotics_grader`: `seed_rng()` for anything sampled at verify time (OS entropy, in memory
   only), `stage_config()` for knobs, `read_anchor()`, `measured_rewards(...)`,
   `write_verdict(...)`, and `require(...)` **only** for your own preconditions — the anchor
   file, the simulator import. Read each answer, re-simulate it, apply the lock, aggregate
   into the task's score: a number in [0, 1] where 1 is a perfect result (the share of
   instances solved, not a path cost in metres). That number, as measured, is the reward.
   Leave the vendored `tests/robotics_grader/` untouched.
4. **`tests/grader_config.json`** — instance count, tolerances, step bounds
   (`config.json` is overwritten by the engine at verify time). Not `task.toml`: it has no
   parameters, its `[metadata]` has no runtime behavior, and an unknown key fails lint.
5. **`environment/setup/payload/practice_grader/grade.py`** — `environment/setup/payload/` is
   the visible-material channel; `environment/setup/setup.sh` stages it into the agent's home.
   The practice grader re-simulates on *visible* instances and prints the raw metric only:
   nothing from the anchor, nothing relative to the reference solution, nothing labelled a
   score, no import from `tests/`. It should apply the same structural
   checks, so the agent learns the rules while working instead of at scoring time.
6. **`tests/anchor.json`** — the task's review record of its reference solution; no score is
   computed from it. Leave `value` null, and make sure the metric is the task's score, a
   number in [0, 1] where 1 is a perfect result (the package fails the run on a measured
   value outside [0, 1] and on a lower-is-better quantity). Gate once, take the measured
   value off the answer, record it as `value` with its `source`, set `full_at` (the fraction
   of `value` a later re-validation must still reach), gate again. Never a published figure:
   other hardware, other seeds, usually a kinder evaluation — `value` is the reference
   solution's own measured value.
   Name the metric something that is not one of the framework's bookkeeping keys (`reward`,
   `ratio`, `anchor_recorded`, `match_lock_ok`, `probes_total`, `probes_passed`,
   `episodes_aborted`), or the gate cannot tell it apart from its own (and the package
   refuses `ratio`).
7. **The gate.**
   ```bash
   uv run python -m harness.ale_onboard --gate-only tasks/<platform>/<task> --json
   uv run python scripts/lint_domain.py
   ```
   The gate (`harness/ale_onboard.py`) runs `ale lint` over `tasks/` and `templates/` and
   `ale validate` on the task folder, and reads the run
   records. `needs_anchor` on the first pass is expected and carries the measurement: record
   it. `built` means the untouched sandbox scored `reward` 0.0 and the reference solution
   scored at or above the task's review line, `value` x `full_at` of `tests/anchor.json` (or
   1.00 after rounding). `ale validate` by itself is not the verdict: the engine asks every
   reference solution for a `reward` of 1.00, so for one that measures below 0.995 it
   reports `oracle_not_full` (exit 2) although the task is sound, and the gate's detail says
   so. Catch the missing-answers case with `zero_verdict(...)`, and size `full_at` from
   measured spread.
8. **Prove the lock bites.** Replace the oracle's answers with the cheapest fake your format
   admits — the start state echoed back, or a straight line from start to goal through the
   obstacles — re-gate, and confirm it scores 0. A lock nobody has watched fail is a lock nobody
   has tested.

## Give-up rules

The router's shared aborts apply. The one specific to this pattern: **if the metric cannot be
recomputed without trusting the agent's own numbers, open_loop does not apply.** That happens
when the reference measurement is only defined by the code that produced it, or when the
dynamics are non-deterministic enough that re-simulating an answer diverges from the run that
produced it — then a step-feasibility check has no threshold to use. Move the task to
closed_loop or artifact_rollout, where the grader owns the rollout, or say honestly that it
cannot be scored fairly. Never fabricate a reference value or a green run.
