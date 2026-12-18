---
name: onboard-task
description: >-
  Interactive ROUTER for turning (a robotics problem + a reference implementation that
  solves it) into a runnable Agentic Robotics Benchmark task (on the ALE engine). Ask the contributor a few questions, choose
  the verify pattern, instantiate the template, then drive the build until the benchmark's
  gate (which runs `ale validate`) answers `built`. Owns the shared GIVE-UP rules and the
  admission gate. Use this when a contributor wants to add / onboard a new task.
---

# onboard-task — interactive task-onboarding router

You are guiding a contributor from *(a robotics problem + a reference implementation that
solves it)* to a task the upstream ALE engine accepts. The Agentic Robotics Benchmark runs
its tasks on `AgentsLastExam/ale`: each task drops an autonomous agent into a sandboxed
robotics problem (develop a controller, plan a manipulation sequence, write code-as-policy,
tune a planner, …) and scores the artifact it leaves behind with a hidden grader on hidden
seeds. There is one kind of task; `[metadata].platform` (one of `tasks/platforms.json`) is the
taxonomy axis. The folder shape and the configuration are upstream's (Harbor's task format),
and the pinned engine lives at `vendor/ale`.

Read first: `templates/README.md` (the task contract and what each template file is for —
the source of truth for the layout, the scoring and the gate) and the worked example
`tasks/space/fault_adaptive_spacecraft_docking`, a real closed_loop task.

Two rules shape everything below. **The reward is the task's own metric as measured**, a
number in [0, 1] where 1 is a perfect result: nothing rescales it, and it is not divided by
what the reference solution measures. **The reference solution is review material**: it
shows that the task can be solved, `tests/anchor.json` records what it measured when the
task was reviewed, and no score is computed from that record.

## What you are producing

```
tasks/<platform>/<task>/
├── task.toml          the configuration: [task] name, [metadata] platform, resources and
│                      timeouts — invisible to the agent
├── instruction.md     the prompt — the only thing the agent is told
├── environment/
│   ├── Dockerfile     the image; build context environment/ without setup/; final stage FROM
│   │                  an exact version of an official ALE base
│   └── setup/
│       ├── setup.sh   trusted root, before the agent: stages payload/ into the agent home
│       └── payload/   agent-visible material (practice grader, dev copies)
├── solution/solve.sh  the reference implementation; `ale validate` runs it in place of the agent
└── tests/             test.sh -> verify.py (the grader), the anchor, grader_config.json, and the
                       vendored robotics_grader/ package; ABSENT while the agent works
```

`[task] name` is `grounded-intelligence-initiative/<task>`, and `<task>` is also the folder
name. Every task owns its image. There is no shared image tree and no repository kit: the
Dockerfile is the whole environment, and the shared verify machinery travels inside
`tests/robotics_grader/` (canonical copy at `shared/robotics_grader/`, byte-equality in CI).

## Interaction contract

Work as a wizard: ask, wait, confirm, proceed. Ask only what you cannot infer from what the
contributor gave you; infer the rest and show it back for confirmation. Never silently
assume, and never interrogate.

### Step 0 — gather

1. **The problem.** What the agent is dropped into, in one sentence: the simulator, the robot,
   the objective, and what artifact the agent leaves behind (a live policy, plans on disk, a
   frozen checkpoint). This becomes the first paragraph of `instruction.md`.
2. **A reference implementation + a PINNED commit** — the code `solution/solve.sh` will run.
   No runnable reference is a give-up condition: the reference solution is what shows that
   the task can be solved, and what it measures in a real run is the task's review record.
   It need not score 1.0.
3. **Headline metric.** It must be an outcome, hardware-invariant, and **the task's score**:
   a number in [0, 1] where 1 is a perfect result and higher is better — a success rate,
   the fraction of the work done. The reward of a run is that number as measured. Not ms /
   FPS / throughput / frequency: those measure the machine. If the natural headline is a
   time, recast it as a pass/fail real-time threshold. If the natural quantity is a cost, a
   count or a gain in points (an ATE in metres, a reward that is minus a distance, a
   collision count), define the score in the grader: one minus the error over the error of
   doing nothing, the fraction of episodes inside a tolerance, the count over what there is
   to do. The kit does not rescale or clamp: it refuses a measured value outside [0, 1] and
   a lower-is-better quantity as task errors.
4. **Large assets** — weights, datasets, maps. Fetchable from a stable public URL with a
   pinned sha256 at build time, or retrainable in the oracle? If neither, give up.

### Step 1 — the image (do this before writing anything)

Start from the template's `environment/Dockerfile` and keep its two load-bearing idioms:

* the final stage derives **directly** from an official ALE base at an exact version
  (`ghcr.io/agentslastexam/container-ubuntu22-base:0.1.1`) — `ale lint` refuses `latest`
  and an untagged base;
* a **py3.12 `/opt/venv`** whose interpreter every account can traverse
  (`UV_PYTHON_INSTALL_DIR=/opt/uv-python`), because the engine stages its `ale_verify`
  package into whatever answers `python3` (else `python3.12`) and refuses anything older
  than 3.12 — and an
  **agent-UID import self-check** at the end. The single most common failure is a venv the
  agent account cannot traverse, which surfaces at solve time as a misleading
  `ModuleNotFoundError`.

Install the simulator and every stable dependency at pinned versions; strip the reference
implementation's own recipe in the *same* layer that clones it — an image that ships the
exact training script hands the agent the answer. A prebuilt stack can instead name
`[environment].docker_image = "<registry>/<image>:<tag>"` in `task.toml` and delete the
Dockerfile.

### Step 2 — choose the verify pattern (an authoring choice, not a task.toml field)

There is one template. The pattern only decides what `tests/verify.py` does:

| Pattern | Use when | tests/verify.py |
|---|---|---|
| **open_loop** | a planner or one-shot solver: the agent produces whole plans offline | read the agent's answers, re-simulate them under your own dynamics, reject any answer that does not start from the state it claims |
| **closed_loop** | a reactive policy: the action depends on the current observation | `Solver` + `ProbeLock` — the grader owns the sim and steps the agent's policy |
| **artifact_rollout** | a frozen checkpoint/config the grader runs itself (batched sim, a whole ROS launch) | load the artifact inside `deprivileged`, roll out on hidden seeds; no wire, so no probe lock |

Load the matching mode skill — `onboard-open-loop`, `onboard-closed-loop`,
`onboard-artifact-rollout` — with `{task, platform, metric, image, task_dir}`.

### Step 3 — instantiate

```bash
uv run python -m harness.ale_onboard <spec>.yaml --no-gate
```

The spec is small: `task`, `platform` (one of `tasks/platforms.json`), `metric: {name}`
(written into `tests/anchor.json`; a `direction` other than `higher` is refused, because a
metric is a score), and an optional prebuilt `image` ref. It fills
those and nothing else — the environment, the
oracle and the grader's physics are yours to write, and inventing them is the one failure
this pipeline exists to prevent.

### Step 4 — the gate

```bash
uv run python -m harness.ale_onboard --gate-only tasks/<platform>/<task> --json
```

That is the benchmark's gate: it runs `ale lint` over `tasks/` and `templates/`, then
`ale validate` on the task folder, both from the pinned engine. Validate runs the task TWICE — an untouched sandbox, then the oracle in place of the
agent — and the gate (`harness/ale_onboard.py`) reads the run records and returns one of:

* **`built`** — the untouched pass completed with `reward` 0.0, the oracle pass completed,
  and the reference solution scored at or above the task's **review line**: `value` x
  `full_at` of `tests/anchor.json`, compared with the unrounded reward (or its reward is
  1.00 after rounding). The task is valid; next, measure its
  difficulty with frontier models (`ale run`, target `reward` roughly below 0.5;
  `docs/contributing-a-task.md` §7), then open the pull request.
  Never read `ale validate`'s own output or exit status as the verdict. The engine asks
  every reference solution for a `reward` of 1.00 after rounding, so for one that measures
  below 0.995 it prints `FAIL`, reports `oracle_not_full` and exits 2, although the task is
  sound; the gate's detail says so. `untouched_nonzero` and an episode that does not
  complete are failures for both.
* **`needs_anchor`** — `value` is still null; the result carries the **measured value**.
  Write it into `tests/anchor.json` as `value`, with its `source`, and re-gate. This is the
  normal second-to-last step, not a failure. The file is the task's review record of its
  reference solution; no score is computed from it.
  ⚠ **Before you accept that number, check how much your metric moves between runs.** The
  value comes from ONE run, and the next run draws fresh hidden seeds. Run the gate a few
  times and compare; raise `tests/grader_config.json` episodes until the spread is small,
  and set `full_at` (the fraction of `value` a later re-validation must still reach) below
  the lowest run divided by the recorded value. Too high and a sound reference solution
  misses its own record by luck; too low and one that has stopped solving the task still
  passes. (The template's reference measured between 0.893 and 0.898 in 100 runs of 60
  episodes, which is why it ships 60 episodes and `full_at: 0.98`.)
* **`needs_input`** — lint rejected it, the run exceeded its deadline, no verdict came back,
  the sandbox side failed (`env_error`), the untouched pass did not
  score an honest zero (a grader that crashes on a missing submission instead of writing
  `zero_verdict(...)`), the oracle pass did not complete, the reference solution scored
  below its review line, or a grader that uses the kit does not report the metric
  `tests/anchor.json` declares (`metric_name=`; a grader that writes its own verdict,
  reporting metrics but not that name, is accepted only at a reward of 1.00). The detail
  says which.
* **`gave_up`** — the task cannot be scored fairly (a hardware-dependent metric, a metric
  that is not a score). Say why, and what would unblock it.

Also run the domain's own lints, which enforce the policies upstream's generic linter does not
know about: `uv run python scripts/lint_domain.py`.

## GIVE-UP rules (an honest abort beats a broken task)

Stop and say exactly what is missing when any of these hold:

* **A required blob cannot be hosted** — no stable public URL to fetch at build time, and no
  feasible retrain in the oracle. Never commit a 100 MB+ checkpoint, and never bake one into
  the image.
* **No runnable reference implementation**, or it does not run at the pinned commit.
* **A licence forbids** baking a required asset into the image and no synthetic fixture
  substitutes. EULA-encumbered payloads (Isaac Gym, Isaac Sim, CARLA assets) go behind a
  build-time acceptance ARG in the task's own Dockerfile, never in anything published.
* **The metric is inherently hardware-dependent** and cannot be recast, or the task's
  outcome cannot be expressed as a score in [0, 1] where 1 is a perfect result.

On abort, say why and what would unblock it ("give me a public URL + sha256 for the
checkpoint", "point me at a fork that runs"). The contribution stays unmerged.

**Never fabricate a reference value, a measurement, or a green run.** `built` comes from a
real verdict or not at all.

## Trust boundary (never violate)

* The anchor (the record of the reference solution) and the grader are hidden from the
  tested agent by **timing**: `tests/` reaches the sandbox only when the verify stage runs.
  Nothing in `environment/setup/payload/` or `instruction.md` may restate what the reference
  solution measured, and the practice grader reports the raw metric it measured on its
  practice seeds only — nothing relative to the reference solution, nothing it labels a
  score or a reward.
* `instruction.md` tells the agent what is measured and that this number, between 0 and 1,
  is its reward. It does not say that the result is compared with a reference solution's:
  it is not.
* Do not print the anchor number into a contributor-facing summary.
* The repository is public and a task folder travels whole, `tests/` and `solution/`
  included: the anchor is hidden from the tested agent by stage timing, not from people.
  What must never happen is the anchor reaching `instruction.md` or
  `environment/setup/payload/`.
