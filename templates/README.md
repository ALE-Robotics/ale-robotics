# The task template

`task/` is a complete robotics task. It passes `ale lint` and runs under `ale validate` as
shipped. What its reference solution measures is not recorded yet (`tests/anchor.json`
`value` is null), so the benchmark's gate answers `needs_anchor` with the measured value
until it is. Copy it from a checkout of this repository, rename it, and change one thing at
a time from a state you know is green.

The folder contract is upstream's, in Harbor's task format (`task.toml`, `environment/`,
`tests/`, `solution/`):
https://github.com/AgentsLastExam/ale/blob/main/docs/specs/task-authoring.md (the engine is
pinned at `vendor/ale`, and `vendor/ale/docs/specs/` holds the specs of the pinned version).
This file says what each piece in the template is for and what to change.

This README lives outside `task/` on purpose. `ale lint` admits only `task.toml`,
`instruction.md`, `environment/`, `tests/`, `solution/` and `.ale-cache` at a task's top
level (a top-level `tools/` fails it), and the template must itself lint clean.

## The files

```
task/
├── task.toml            strict: an unknown key fails. [task].name is
│                        "grounded-intelligence-initiative/<slug>"; [metadata].platform;
│                        resources, budgets, network, artifacts. No admission bar in here.
├── instruction.md       the prompt. The only thing the tested agent is told.
├── environment/         the agent's machine
│   ├── Dockerfile       the image, built from environment/ without setup/: FROM the ALE
│   │                    base at an exact version, py3.12 /opt/venv, agent-UID import self-check
│   ├── requirements.txt the one list of Python dependencies; the Dockerfile installs it
│   └── setup/           not in the image; uploaded to /opt/ale/setup when setup runs
│       ├── setup.sh     trusted root, before the agent: stages everything under payload/
│       │                into the agent home (no file names in the script)
│       └── payload/
│           ├── template_env.py   the agent's own copy of the environment (byte-identical
│           │                     to tests/env.py; a test holds the two together)
│           └── practice_grader/  a self-test on visible seeds; prints the metric it measured
│                                 there, nothing else
├── tests/               the grader. Absent while the agent works; uploaded root-only to
│   │                    /opt/ale/tests at verify time
│   ├── test.sh            `exec "${ALE_VERIFY_PYTHON:-python3}" verify.py`
│   ├── verify.py          computes the metric under the grader's own physics, writes the verdict
│   ├── env.py             the authoritative environment copy the grader imports
│   ├── anchor.json        the metric's name, and the task's record of its reference solution:
│   │                      what it measured at review (`value`) and the tolerance of a
│   │                      re-validation (`full_at`)
│   ├── grader_config.json grader knobs: episodes, probe_rate, step_timeout_s
│   └── robotics_grader/   the vendored kit (canonical copy: ../shared/; byte-equality in CI)
└── solution/            the reference solution. `ale validate` uploads it to ~/.ale-solution and
    │                    runs it in place of the agent: same unprivileged user, timeout and network
    ├── solve.sh           leaves the reference submission in /home/user/submission/
    └── solver.py          the reference controller that solve.sh copies there
```

The template uses no assets, no MCP servers and no Skills. Add them if your task needs
them; the authoring spec says how.

- Large agent-visible files (photo sets, scans, meshes) come from the benchmark's Hugging
  Face dataset while the image builds: `environment/assets.sha256` pins them and the
  vendored `environment/fetch_assets.py` fetches them
  ([`docs/task-assets.md`](../docs/task-assets.md)). This repository does not use
  upstream's `ale assets` folders (`environment/assets/`, `tests/assets/`,
  `solution/assets/`).
- An MCP server is a program the image installs, declared in `task.toml` as
  `[[environment.mcp_servers]]` (`name`, `transport`, `command`, `args`). There is no `cwd`
  or environment key: a server that needs either starts through a wrapper script in the
  image.
- Skills are built into the image, and `[environment].skills_dir` names their folder.

## What the engine provides at verify time

Verification runs in a **separate** sandbox, the recommended default this template ships
(`[verifier] environment_mode = "separate"`): once the agent is done, the engine releases
the agent's sandbox, provisions a fresh verifier from the task image that the agent never
touched, restores only the declared `artifacts` into it, uploads `tests/` to
`/opt/ale/tests` (root-only, like all of `/opt/ale`) and runs `bash test.sh` there as root,
with that folder as cwd and the network open. Shared verification (omit the key) instead
runs `test.sh` in the agent's own sandbox, where a program the agent planted on root's PATH
(the base image leaves `/usr/local/bin` agent-writable and ahead of `/usr/bin`) would run
as root before the grader and bypass it; separate verification closes that, so prefer it for
every task. Two consequences of the fresh sandbox: `environment/setup/setup.sh` does **not**
run in the verifier, and nothing the agent left outside the declared `artifacts` is there —
so anything verify reads must be staged by the task (in `tests/`, or a declared artifact),
not assumed from setup. Before the script starts, the engine

- stages its own `ale_verify` package into the first interpreter that is Python 3.12 or
  newer, `python3`, else `python3.12`, and names that interpreter in `ALE_VERIFY_PYTHON`.
  Tasks neither declare nor vendor the package. `tests/test.sh` runs
  `exec "${ALE_VERIFY_PYTHON:-python3}" verify.py`; in the template's image the interpreter is the
  `/opt/venv` `python3`, first on `PATH`. An image with neither fails every verify stage
  before the grader starts, which is why the venv is 3.12;
- sets `ALE_STAGE_DIR` (`/opt/ale/tests`), `ALE_HOME` (the agent's home, `/home/user`),
  `ALE_EPISODE_ID` and, when the verify phase has a deadline, `ALE_VERIFY_DEADLINE_SECONDS`
  (the seconds left in it);
- writes its own files into `tests/`, replacing any file the task ships under the same
  name: `config.json` (the Judge settings, `ALE_VERIFY_CONFIG_PATH`; this is why the
  grader's knobs live in `grader_config.json`), `instruction.md`
  (`ALE_TASK_INSTRUCTION_PATH`) and `trajectory.json` (the agent's trajectory,
  `ALE_TRAJECTORY_PATH`, when there is one). The Judge tools log to `llm-judge.jsonl` and
  `agent-judge.jsonl` in the same folder, which the engine collects afterwards. Never ship
  your own file under any of these names.

The result is Harbor's: `/logs/verifier/reward.json` holds `{"reward": x}` with `x` a
finite number in [0, 1], and `verification.json` beside it holds the complete result, with
the same `reward`. The engine empties `/logs/verifier` before every attempt and gives it to
the framework alone. It reads only `reward`, rounded half-up to two decimals (`0.994`
becomes `0.99`, `0.995` becomes `1.0`), and keeps `verification.json` in the episode's run
folder. A nonzero exit, an exception or a timeout fails verification even after a result
was written: the episode then has no score, which is not the same as a zero.

Everything else the grader needs travels inside `tests/`. The vendored `robotics_grader`
package is the shared machinery: the solver wire and agent-UID spawn (`Solver`), hidden
seeds (`seed_rng`), the probe lock (`ProbeLock`), the reward from what the task measured
(`measured_rewards`), the honest zero (`zero_verdict`) and the verdict (`write_verdict`). In
the engine,
`write_verdict(verdict, diagnostic=text)` hands the verdict to `ale_verify.write`, which
writes both files: `reward` at the top, the verdict's `metrics` beside it (with the
unrounded reward as `reward_exact`), and the diagnostic text when there is one.
`write_verdict(verdict, path=local_file)` writes the kit's plain envelope to that file
instead, for a run outside the engine (a host-side dry run, the kit's selftest);
`os.environ.get("ALE_VERIFY_PYTHON")` tells the two cases apart.

## The closed_loop wire

`Solver` speaks one JSON object per line to the agent's `run.sh`, launched as `bash run.sh`
with cwd `/home/user/submission` at the agent's UID. Before the first launch the kit clears
the agent's account (`clear_agent_account`): the sandbox's desktop session, which runs as
that account under a supervisor that restarts it, is taken down for good, so that nothing
of the account runs but what the grader starts (`docs/security-model.md`). A grader does not
draw on the sandbox's desktop while agent code runs; one that starts agent code with a
launcher of its own, without `Solver` or `deprivileged`, calls `clear_agent_account()`
first. `READY` must arrive within
`READY_TIMEOUT_FACTOR` (4) step deadlines of launch, 120 s with the template's
`step_timeout_s: 30` (`tests/grader_config.json`), and every reply within one step deadline.
That deadline is a **single per-request budget**, fixed the moment the request is written
(and the `READY` wait likewise): blank lines, a partial line or a trickle of output are all
charged against the same `step_timeout` and cannot extend it — and a flood of blank lines is
capped — so a solver can never stall verification by dribbling output. Missing the deadline
aborts the episode exactly as a slow reply does. The deadline starts before the request is
written and the write does not block, so a solver that stops reading (a request longer than
the pipe holds waits for its reader) costs the same one deadline; `close` never waits on
such a solver either: it stops it.

```
{"type": "reset"}                        -> {"ok": true}
{"type": "act", "t": 0, "obs": <json>}   -> {"action": <json>}
{"type": "close"}                        -> {"ok": true}, then exit
```

`t` is the step index inside the episode, owned by the grader's loop and restarting at 0
after each `reset`. Nothing on the wire marks a probe. `ProbeLock.probe(solver, t, obs)`
asks a probed step twice with the same `t`, the real observation and a perturbed copy in a
hidden order, applies only the real reply and compares the two: the values, and two replies
with a different count of numbers show nothing (a task whose action has more than one valid
shape gives the lock a `canonical=` function that maps a reply to the fixed-length list that
is compared). The instruction tells the
agent exactly this, so an honest solver needs no special case. The lock catches a policy
that ignores its input; it is not a proof of honesty (a solver can notice a repeated `t`
and vary its answer on purpose), and isolation, not the lock, keeps the score honest. The
practice grader speaks the same wire, deadlines and repeated-`t` queries included, and it
counts a repeated-`t` pair with the lock's own rule (`replies_differ`: two replies with a
different count of numbers show nothing), so its count is the one the grader will find.

A probe copy must be built the way the real observation is. A simulator that steps and then
reports reads its bodies' poses from the last step's kinematics, i.e. from the joint positions
*before* that step, and reports the joint positions *after* it; a copy whose poses are the
exact kinematics of its offset joints is told from the real observation by a zero residual.
`robotics_grader.probe.stale_copy(kinematics, stale, observed, copy)` gives the copy's poses
from the older positions plus the copy's offsets; a task whose environment file is also the
agent's copy writes the same two lines in that file (see `arm_hidden_mechanism_box`).

The solver and everything it starts run at nice 19 from their first instruction: the grader's
own simulation and rendering share the sandbox's CPUs and are not charged to the solver, so a
solver that keeps the CPUs busy must not be able to slow them. The kit starts the solver from
a thread that lowers itself first and then ends; the grader's own threads are never lowered,
because root in the sandbox cannot raise a priority back (no `CAP_SYS_NICE`). A grader must
not lower itself either. `Solver.idle_class = True` adds the kernel's idle class. `Solver.max_processes` (0 = off) ends an episode when the
solver's account holds more processes than that; a task that sets it says the number in its
instruction. `robotics_grader.deadline.VerifierDeadline` gives a grader a last deadline inside
the engine's own, so that a run that would outlive the verifier's limit ends with a verdict.

After an aborted episode (a missed deadline, a crash, a malformed or missing action) the
next `reset` stops the solver's whole process group and launches `run.sh` again, which must
print `READY` again: a late reply left on the wire must not answer the next request. After
`max_restarts` (3) restarts, or a restart that fails, every remaining episode aborts at
once, and the solver is stopped first. Say so in the instruction, and score an aborted
episode as what doing nothing scores (the template: 0), never drop it: a dropped episode
lets a weak policy abort its bad starts and average only its good ones.

## Scoring

```
reward = clamp(measured, 0, 1)     # the task's own metric, as measured; 0 when a match lock fails
```

A task's reward is what the task itself measures: one number in [0, 1], where 0 is the worst
outcome and 1 a perfect result. Nothing divides it. In particular it is not divided by what
the reference solution measures, so a submission that does half of what the task asks scores
0.5 whether the reference solution reaches 0.6 or 1.0. The grader computes the metric and
hands it to the kit: `measured_rewards(measured, metric_name=..., locks_ok=...,
extra=..., anchor_recorded=...)`. (`ratio_rewards(measured, anchor, ...)`, the call of the
earlier kit, is the same function now: it still takes the reference's value, a cap and
`full_at`, and no score depends on them.)

That puts one obligation on the task: **the metric has to be the score**, a quantity in
[0, 1] where 1 is a perfect result and higher is better. A cost (a distance, an error in
metres), a count, a gain in percentage points or anything where lower is better is not a
score as it is. The task redefines it in its own grader: a success rate, the fraction of
the work done, one minus an error over the error of doing nothing. The template shows one
such redefinition: its environment's own quantity is the distance to the goal, and its
metric, `mean_goal_progress`, is the fraction of the starting distance that is closed,
averaged over the steps (standing still scores 0, sitting on the goal from the first step
would score 1). The kit does not guess a scale and does not clamp one into [0, 1]: a
measured value outside [0, 1] (by more than 1e-6) or a call with `higher_is_better=False` is
a task error, and the domain lint refuses a `direction` other than `higher`.

Everything that is not the reward goes in the verdict's `metrics`, which `write_verdict`
records in `verification.json` and nothing gates on: the measured value under the metric's
name, `anchor_recorded`, probe and abort counts, and the unrounded reward as `reward_exact`.

## The record of the reference solution (`tests/anchor.json`)

The reference solution is review material: it shows that the task can be solved. Once a
task is accepted it is not part of any score. `tests/anchor.json` holds the task's record
of it:

| key | what it is |
|---|---|
| `metric` | the name the grader reports its metric under (`metric_name=`); the registry publishes it |
| `value` | what the reference solution measured on that metric when the task was reviewed: from a real run of the gate, never a published number. In (0, 1]; null while the task is being authored |
| `full_at` | the fraction of `value` that a later re-validation must still reach: the tolerance for another machine or fresh hidden seeds. In (0, 1]; 1.0 when the reference solution measures the same value every time |
| `source` | where the number came from (which run, which commit of the reference solution) |
| `direction` | `higher`, or left out: a metric is a score |

The record never appears on an agent-readable path: `tests/` is absent from the sandbox
while the agent works, nothing under `environment/setup/payload/` may read it, and the
instruction tells the agent what is measured, not what the reference solution measured.

Size `full_at` from a measured spread, not from hope: run the gate several times and look at
how far the reference solution's value moves between runs. This template's reference
controller measured a `mean_goal_progress` between 0.893 and 0.898 in 100 independent runs
of 60 episodes (mean 0.896), so the lowest run is 0.994 of the highest and `full_at: 0.98`
leaves room for another machine; a slower controller measures 0.79 and stays far below the
line. A metric that moves more between runs needs more episodes before it needs a lower
`full_at` (the mean distance this template scored before spread 1.16x over 12 runs of 60
episodes, and 1.43x at 10 episodes). Too high and a sound reference solution misses its own
record by luck; too low and a reference solution that has stopped solving the task still
passes.

## How a task is validated: the gate

A task is validated with the benchmark's gate, from the repository root:

```bash
uv run ale-onboard --gate-only tasks/<platform>/<slug> --json
```

It runs the pinned engine's `ale lint` on the repository's collections (`tasks/` and
`templates/`; a task folder kept outside them is not linted by the gate, so lint that one
yourself, from `vendor/ale`: `uv run ale lint <folder>`) and then `ale validate` on the
task, reads the records of that run, and answers with one status. `ale validate` runs the
task twice, each time in a fresh sandbox:

1. Untouched: nobody touches the sandbox. `tests/` must write a real result with `reward`
   0.0. A crash is not a zero, which is why the grader catches `SolverMissing` and writes
   `zero_verdict(...)`.
2. Oracle: `solution/solve.sh` runs in place of the agent, and `tests/` scores what it left.

| status | meaning | what to do |
|---|---|---|
| `built` | the untouched pass completed with `reward` 0.0, the oracle pass completed, and the reference solution scored at or above the task's review line, `value` x `full_at` (compared with the unrounded reward, `metrics.reward_exact`), or its reward is 1.00 after rounding | the task is accepted as valid; measure its difficulty next |
| `needs_anchor` | `value` is still null; the answer carries the measured value | write it into `tests/anchor.json` with its `source`, set `full_at`, run the gate again |
| `needs_input` | lint refused the task, the run exceeded its deadline, no verdict came back, the sandbox side failed (`env_error`), the untouched pass did not score 0.0, the oracle pass did not complete, the reference solution is below its review line, or a grader that uses the kit does not report the metric `tests/anchor.json` declares (a grader that writes its own verdict, reporting metrics but not that name, is accepted only at a reward of 1.00); `detail` says which | fix what `detail` names |
| `gave_up`, `error` | the spec cannot become a fair task (a hardware-dependent metric, a metric that is not a score); the tool itself failed | |

**The engine's own gate asks for more, and is not the verdict.** `ale validate` compares
`reward` after rounding it half-up to two decimals and asks for exactly 0.00 untouched and
1.00 for the reference solution. Since the reward is the metric itself, a reference solution
that measures below 0.995 gets a reward below 1.00, and `ale validate` prints `FAIL`, names
`oracle_not_full` in the run's `validation.json` and exits with status 2. That is expected,
and it is not a failure of the task when the gate answers `built`: the gate reads the same
run and holds the reference solution to what it measured at review. (`untouched_nonzero`,
`untouched_not_completed` and `oracle_not_completed` are real failures for both.)

An example, with this template. Its reference controller measures about 0.896, a reward of
0.90:

- First run, `value` null: `ale validate` prints
  `FAIL  ...: untouched={'reward': 0.0}, oracle={'reward': 0.9}` (`oracle_not_full`). The
  gate answers `needs_anchor` and reports `mean_goal_progress = 0.8961`.
- Record `"value": 0.8961, "full_at": 0.98` and the `source`. The review line is
  0.8961 x 0.98 = 0.8782.
- Next run, on fresh hidden seeds: the reference solution measures 0.8934. `ale validate`
  prints `FAIL` again (`oracle={'reward': 0.89}`, `oracle_not_full`); the gate answers
  `built`, because 0.8934 is at or above 0.8782.
- Had the run measured 0.86, or had a slower controller been put in `solution/` (it
  measures 0.79), the gate would answer `needs_input`: below the review line. Either the
  reference solution no longer solves the task as it did when `value` was recorded, or the
  record came from another setup, or `full_at` leaves no room for the metric's spread.

A task whose reference solution measures 1.0 passes both gates:
`ok  ...: untouched={'reward': 0.0}, oracle={'reward': 1.0}`, and `built`.

## What a task can be

The agent leaves any artifact in `/home/user/submission/`; `tests/` scores it however the
author decides, on hidden seeds, after the agent is gone; `solution/` produces the
reference artifact, which shows that the task can be solved. Four shapes that fit:

- a controller or agent process queried over the stdio wire (what this template ships);
- a plan or planner that the grader executes in a simulator (a success rate, a path cost
  turned into a score);
- a design artifact (URDF, mesh, parameters, generated code) that the grader loads and
  measures;
- any program or produced file with a deterministic check.

Two minimal `verify.py` skeletons for the non-wire shapes. `measured_rewards` turns the
task's measurement, a number in [0, 1], into the verdict; `zero_verdict` is the honest zero
an absent or unusable submission earns; `write_verdict` hands the verdict to the engine.
`read_anchor` is there only to say whether the reference solution's value is recorded. A
planner program runs through `deprivileged([...])`, never as root.

```python
# read a file and score: a design artifact, or any produced file with a deterministic check
import os
from robotics_grader import measured_rewards, read_anchor, write_verdict, zero_verdict
anchor, _ = read_anchor()                                        # the record of the reference solution
path = os.path.join(os.environ.get("ALE_HOME", "/home/user"), "submission", "arm.urdf")
if not os.path.isfile(path):                                     # absent or unusable: an honest 0
    write_verdict(zero_verdict(reason="no arm.urdf", anchored=anchor is not None)); raise SystemExit
covered = reachable_fraction(path)                               # your check, in your simulator: the share of
                                                                 # the required workspace the arm reaches, 0 to 1
write_verdict(measured_rewards(covered, metric_name="workspace_coverage", anchor_recorded=anchor is not None))
```

```python
# run a plan on hidden seeds and score
import json, os
from robotics_grader import measured_rewards, read_anchor, seed_rng, stage_config, write_verdict, zero_verdict
config, rng, (anchor, _) = stage_config(), seed_rng(), read_anchor()
path = os.path.join(os.environ.get("ALE_HOME", "/home/user"), "submission", "plan.json")
if not os.path.isfile(path):
    write_verdict(zero_verdict(reason="no plan.json", anchored=anchor is not None)); raise SystemExit
episodes = int(config.get("episodes", 20))
succeeded = sum(execute(json.load(open(path)), seed=rng.seed()) for _ in range(episodes))  # your simulator
write_verdict(measured_rewards(succeeded / episodes, metric_name="success_rate", anchor_recorded=anchor is not None))
```

## The three verify patterns

One template; the pattern is an authoring choice inside `verify.py`, not a `task.toml`
field.

| Pattern | The agent produces | verify.py does |
|---|---|---|
| closed_loop (as shipped) | a controller process behind a stdio wire | owns the simulator, steps the controller at the agent's UID by step index `t`, asks probed steps twice with the same `t` (real and perturbed, hidden order; nothing on the wire marks the probe) |
| open_loop | answers, plans or designs on disk from the agent phase | reads them and re-simulates or measures under its own dynamics; rejects answers that do not start where they claim |
| artifact_rollout | a frozen checkpoint, a planner program, generated code | loads or runs it inside `deprivileged(...)` (deserializing or executing as root hands the grader over), rolls it out on hidden seeds |

## Turning it into your task

1. Name. `task.toml`'s `[task].name` is `grounded-intelligence-initiative/<slug>`, and the
   slug must be collection-unique (`^[a-z0-9][a-z0-9_-]*$`, preferably snake_case). Do it
   first: the slug is the Task Name registered in the project's sheet, and once the task
   sits under `tasks/` the domain lint checks that the folder carries the same name. The
   org part stays `grounded-intelligence-initiative`; a folder scaffolded with
   `ale new-task` gets `agentslastexam/<folder>` and must change it. `[metadata].platform`
   is one of the benchmark's platforms (`tasks/platforms.json`, listed in the manifest's
   comment) and names the `tasks/<platform>/` folder the task lands in. A new key needs a
   maintainer.
2. Budgets and network. Size `[environment]` (`cpus`, `memory_mb`, and `gpus` when the task
   needs them), `[agent].timeout_sec` (the agent's whole budget, training included) and
   `[verifier].timeout_sec` (every scored episode plus probes). A GPU task names, in
   `gpu_types` in `[environment]` and `[verifier.environment]`, the models it has been
   tested on, cheapest first: Daytona tries them in that order, and a host without one of
   them refuses the task before it starts. It leaves the key out only when every model
   tested runs it. Test the H100 and Daytona's RTX 4090, RTX 5090, RTX PRO 6000 and H200 by
   running what uses the GPU on each: the simulator's start, a frame compared with one from
   a model already validated, and the agent's own GPU libraries. A model can lack a
   library's kernels, render differently or run too slowly for the budgets, and rendering
   also needs the graphics part of the host's NVIDIA driver, which compute-only installs
   leave out. CI checks that each name accepts a real model (`scripts/gpu_types.py check`;
   `list` prints every GPU task's models). Keep `network_mode = "no-network"` unless the task needs a host: `allowlist`
   names it in `allowed_hosts`, and `public` needs `[metadata].network_justification`. Setup
   has no field; the engine bounds it at 1800 s.
3. Image. Make `environment/Dockerfile` your environment: the simulator and every stable
   dependency, FROM the ALE base at an exact version; Python packages go in
   `environment/requirements.txt`. Keep the py3.12 `/opt/venv` with a world-traversable
   interpreter and the agent-UID import self-check at the end. A prebuilt image can instead
   be named in `[environment].docker_image` (at an exact tag), with the Dockerfile deleted.
   Large agent-visible files (photo sets, scans, meshes) are fetched at build time from the
   benchmark's Hugging Face dataset, not committed:
   [`docs/task-assets.md`](../docs/task-assets.md).
4. Environment. Replace `tests/env.py` with your simulator, imported from the image, and
   `environment/setup/payload/template_env.py` with whatever dev material the agent gets.
   While both files exist they must stay byte-identical (this repository's
   `tests/test_template_task.py`). `environment/setup/setup.sh` stages every payload file
   without naming it, so renames need no script edit.
5. Solution. `solution/solve.sh` leaves the reference artifact in `/home/user/submission/`:
   run the real reference method (train here if the method trains, inside the agent-phase
   budget), or copy in a hand-made file. Whatever solves the task under your `tests/`; what
   it scores is recorded in step 8, and it need not be 1.0.
6. Grader. Make `tests/verify.py` score your artifact (`tests/test.sh` stays as it is).
   The shipped `verify.py` drives a controller over the wire (adapt `run_episodes` to your
   physics);
   for a design file, read it and measure; for a plan, execute it on hidden seeds. Make the
   metric the task's score, a number in [0, 1] where 1 is a perfect result ("Scoring"
   above). Keep what must not vary: an absent or unusable submission is `zero_verdict`,
   never a crash; the abort handling and the probe lock when there is a wire; the verdict
   through the kit (`measured_rewards`, `write_verdict`). Leave the vendored
   `robotics_grader/` untouched. CI diffs it against the canonical copy and fails the pull
   request on a difference.
7. Instruction. Describe the deliverable (what to leave in `/home/user/submission/`) and the
   grading protocol: what is measured, and that this number, between 0 and 1, is the
   reward. The grader, the hidden seeds and the record of the reference solution stay
   hidden, not the protocol. Do not tell the agent that its result is compared with a
   reference solution's: it is not.
8. Reference record. Set `metric` (the metric key your grader reports) in
   `tests/anchor.json`, leave `value` null and run the gate
   (`uv run ale-onboard --gate-only <task_dir> --json`). It answers `needs_anchor` with the
   measured value (also in the oracle episode's
   `<runs>/validate-*/grounded-intelligence-initiative.<slug>-oracle-*/verification.json`,
   key `metrics`). Write it in as `value` with its `source`, run the gate a few more times
   to see the spread, set `full_at`, and repeat until the gate answers `built`. `ale
   validate` alone prints `FAIL` (`oracle_not_full`) for a reference solution that measures
   below 0.995; the gate decides ("How a task is validated" above).

The domain lint (`scripts/lint_domain.py`) enforces what the engine cannot know:
hardware-invariant metrics, a metric that is a score (`value` and `full_at` in (0, 1], no
`direction` but `higher`), agent-visible-surface isolation, image hygiene, anchor
provenance, a registered platform with its `tasks/<platform>/` placement, and the cheap
static manifest checks.
