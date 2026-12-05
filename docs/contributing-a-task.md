# Contributing a task

The path: get the engine, start from the template, build the task locally, validate it,
measure its difficulty with a frontier model, then open a pull request that adds your folder
at `tasks/<platform>/<name>/`. Sign-up, roles, the task stages (expert validation, formal
benchmarking) and how contributions are credited are in the project's contribution guidelines
([English](https://docs.google.com/document/d/1s1E3ymIBLujWf2l7rhu4g9Nl4orBfooK0aDWOdum7-Y/view),
[中文](https://docs.google.com/document/d/1gX8v-w-idIPLjzoWgRskT0llE7cKXqg9sVLB0cWfZk0/view));
the short version of this page is the repository's [`CONTRIBUTING.md`](../CONTRIBUTING.md).

What a task is and the bar it has to clear are the engine's own specs. Read them once:

- Task authoring: https://github.com/AgentsLastExam/ale/blob/main/docs/specs/task-authoring.md
- Task quality standard: https://github.com/AgentsLastExam/ale/blob/main/docs/specs/task-quality-standard.md

What the robotics domain adds, the file-by-file tour of the template and the "Turning it
into your task" checklist are in [`templates/README.md`](../templates/README.md). Where this
page disagrees with it, it wins.

A robotics task here is an agentic problem an autonomous agent solves inside a sealed
sandbox. It is handed an `instruction.md` and an environment image, works however it likes
(train a controller, write a planner, design a part, generate code, tune parameters), and
leaves any artifact in `/home/user/submission/`. A hidden grader scores that artifact on
fresh hidden seeds: the reward is the task's own metric, a number in [0, 1] where 1 is a
perfect result, as measured. Your job is to author the whole package so that it validates:
an untouched sandbox scores reward 0.0, and your reference artifact scores what it scored
when the task was reviewed (section 6).

## 1. Prerequisites

You need Docker and the ALE engine at the commit this repository pins, the `vendor/ale`
submodule; upstream `main` moves on, and a task is gated on the pinned commit. `uv` and
`just` (`uv tool install rust-just`) drive it. Clone this repository with its submodule (or
run `git submodule update --init vendor/ale` in an existing clone) and run every `ale` command
from `vendor/ale`:

```bash
git clone --recurse-submodules https://github.com/Grounded-Intelligence-Initiative/ale-robotics.git
cd ale-robotics/vendor/ale
just bootstrap
uv run ale --help
images/build.sh container-ubuntu22-base ale-qemu-runner   # once; the base takes a while
cd ../.. && uv sync                                       # the repository's own tooling (Python 3.11)
```

The last line installs what runs from the repository root: the benchmark's gate
(`ale-onboard`, section 6), the domain lint and the test suite.

`images/build.sh` pulls each image that ghcr.io already has at the engine's version (`0.1.1`
at the pin) and builds it from the checkout otherwise. Tasks build on
`container-ubuntu22-base:0.1.1`; the engine's Docker provider runs `ale-qemu-runner` to set up
each sandbox's network rules. If your reference method trains, plan for a single GPU of 24 GB
or less; training happens only in the oracle phase, never during scoring.

## 2. Get the template

Copy [`templates/task/`](../templates/task/) from your checkout to wherever you work. The
simplest place is `tasks/<platform>/<name>/` in the checkout, where the pull request needs
the folder: the gate's lint covers it there (section 3). Its
name in the project's sheet, the folder name and the part of `[task] name` in `task.toml`
after `grounded-intelligence-initiative/` are one string that stays the task's identity for
good: preferably a short `snake_case` name (lowercase letters, digits, underscores; the
engine accepts `^[a-z0-9][a-z0-9_-]*$`).

Rename the folder to that name first and set `name = "grounded-intelligence-initiative/<name>"`
under `[task]` in `task.toml`. No file needs an executable bit to run: the engine uploads
every stage file with mode 0644 (directories 0755) and runs `setup.sh`, `test.sh` and
`solve.sh` through `bash`, so a copy that lost its Unix permissions (Windows, some GUI tools)
still runs. A program a stage starts itself must be run through its interpreter, or made
executable by the stage.

The engine admits only `task.toml`, `instruction.md`, `environment/`, `tests/`, `solution/`
and `.ale-cache` at a task's top level; any other entry, `tools/` included, fails lint. Every
file in the folder is part of its identity, except the engine's asset roots
(`environment/assets/`, `tests/assets/`, `solution/assets/`) and `.ale-cache`, so keep notes
and scratch files outside it.

The template runs as shipped; what its reference solution measures is not recorded yet
(section 6). Start from that state and change one thing at a time.

## 3. The build loop

Work through "Turning it into your task" in [`templates/README.md`](../templates/README.md).
The short form:

1. Name: the folder and the slug in `task.toml`'s `[task] name` are the same
   (`^[a-z0-9][a-z0-9_-]*$`).
2. Image: `environment/Dockerfile` is your environment, final stage `FROM` an exact version of
   an official ALE base (`ghcr.io/agentslastexam/container-ubuntu22-base:0.1.1`; lint refuses
   `latest` and an untagged base); Python packages go in `environment/requirements.txt`. Keep
   the py3.12 `/opt/venv` and the agent-UID import self-check. A prebuilt stack can name
   `[environment].docker_image` instead.
3. Environment: `tests/env.py` is the authoritative copy the grader imports;
   `environment/setup/payload/template_env.py` is the dev copy the agent gets.
4. Oracle: `solution/solve.sh` leaves the reference artifact in `/home/user/submission/`, by
   running the real method or by copying in a hand-made file.
5. Grader: `tests/verify.py` scores your artifact. Its metric is the task's score, a number
   in [0, 1] where 1 is a perfect result (section 5), handed to the kit's `measured_rewards`.
   Do not touch `tests/robotics_grader/`; CI compares it byte for byte with the canonical
   `shared/robotics_grader/` and fails the pull request on a difference. An absent or
   unusable submission is `zero_verdict`, never a crash.
6. Instruction: the deliverable and the grading protocol: what is measured, and that this
   number, between 0 and 1, is the reward. For a controller on the wire, keep
   the paragraph about the step index `t`: a step may be queried more than once with the same
   `t`, answer each request from the observation it carries, and repeated queries do not
   advance the episode. Nothing on the wire marks a probe.
7. Reference record: section 6 below.

After each change, from the repository root (`<task_dir>` is your folder, `<runs>` a scratch
directory):

```bash
uv run ale-onboard --gate-only <task_dir> --runs-dir <runs> --json
```

That is the benchmark's gate. It runs the engine's `ale lint` over the repository's `tasks/`
and `templates/`, and then `ale validate` on your folder, which
runs the task twice. Untouched: nobody touches the sandbox, and `tests/` must write a real
result whose `reward` is 0.0. A crash is not a zero, which is why the grader treats an
absent artifact as `zero_verdict(...)`. Oracle: `solution/solve.sh` runs in place of the
agent, and `tests/` scores what it left. The gate then reads the records of the run and
answers `built`, `needs_anchor` or `needs_input`; section 6 says what each means and why the
engine's own `ale validate` reports `oracle_not_full` for a reference solution that measures
below 0.995. (To watch a single stage, the engine's commands also run by themselves, from
`vendor/ale`: `uv run ale lint <task_dir>`, `uv run ale validate <task_dir> --runs-dir
<runs>`.)

The gate's lint reads the repository's two collections, not `<task_dir>`. A folder at
`tasks/<platform>/<name>/` is linted with them. A folder kept anywhere else is not linted by
the gate at all, so for such a folder run the engine's lint yourself before the gate, from
`vendor/ale`:

```bash
uv run ale lint <task_dir>          # an absolute path, or one relative to vendor/ale
```

Nothing you print to stdout is a scoring input. The grader computes the metric under its own
physics and writes the result to `/logs/verifier`, which the engine empties and gives to root
alone before scoring, so your solution can neither pre-create nor overwrite it.

**Verify in a separate sandbox.** Set `[verifier] environment_mode = "separate"` (with a
`[verifier.environment]` giving the verifier its `cpus`/`memory_mb`), as the template and
every task here do. Shared verification runs the grader as root in the agent's own sandbox,
where the base image leaves `/usr/local/bin` agent-writable and ahead of `/usr/bin` on root's
PATH: a program the agent dropped there would run as root before the grader and score itself
1.0. A separate verifier is fresh, with only your declared `artifacts` restored — so stage
anything verify needs in `tests/` or an artifact, because `setup.sh` does not run there. If
your grader drives a solver over the wire (closed_loop), each request has a single deadline
(`step_timeout_s`) fixed when it is sent: blank or partial output is charged against it and
cannot extend it, so a stalling submission aborts its episode instead of running out the
verify budget.

Files too large for git (photo sets, document scans, meshes the agent receives) go to the
benchmark's Hugging Face dataset and are fetched while the image builds, pinned by commit and
sha256: [`task-assets.md`](task-assets.md). Hidden material never goes there.

From the repository root, `uv run python scripts/lint_domain.py <task_dir>` runs the domain
lint the pull request CI runs (section 5, plus placement once the folder sits under
`tasks/`).

## 4. What the agent sees, and what it must not

| Agent sees (during its phase) | Hidden (staged only when its stage runs) |
|---|---|
| `instruction.md`, the built image, `environment/setup/payload/` (dev env, practice grader) | `tests/` (grader, `env.py`, `anchor.json`), `solution/`, and `task.toml` itself |

There is no "hide this" flag. A stage's folder is absent from the sandbox until that stage
runs, and `/opt/ale` is root-only while the solver runs unprivileged. The one thing you
police yourself: the practice grader in `environment/setup/payload/` prints the raw metric
it measured on its practice seeds only. It prints nothing relative to the reference
solution and nothing it labels a score or a reward, never what `tests/anchor.json` records,
and it never imports `tests/`.

The repository is public, so a person can read every anchor. That is fine: the benchmark
measures what the agent does inside a no-network sandbox that does not contain `tests/`, and
the agent is what is being measured.

## 5. Metric discipline

Two mistakes corrupt a task. The engine's `ale lint` and `ale validate` check neither; the
domain lint and the kit catch what can be caught, and the rest is yours. The metric is named
in `tests/anchor.json` and nowhere else: `metric` is the key your grader reports.

- The metric is hardware-invariant. Never score wall-clock time, throughput or FPS; they
  depend on the machine. Use outcome metrics (a success rate, the fraction of the work done,
  an error turned into a score). If the natural headline of your problem is a time, convert
  it to a pass/fail real-time threshold.
- The metric is the task's score: a number in [0, 1] where 1 is a perfect result and higher
  is better. The reward of a run is that number as measured. Nothing rescales it, and it is
  not divided by what your reference solution measures. A quantity that is not such a number
  has to be redefined in your grader:

  | the natural quantity | a score |
  |---|---|
  | a cost in the environment's units (a mean distance, an error in metres) | one minus the cost over the cost of doing nothing, floored at 0; or the fraction of episodes inside a tolerance |
  | a rate in [0, 1] where lower is better (the share of episodes with a collision, an error rate) | one minus the rate |
  | a count (parts placed, sites inspected) | the count over the number there is to do |
  | a gain over a baseline, in points | the gain over the largest possible gain |
  | an unbounded reward sum | the sum over its largest possible value, or the fraction of the goals reached |

  The kit does not guess a scale and does not clamp one: a measured value outside [0, 1]
  (by more than 1e-6) is a task error, and so is a call with `higher_is_better=False`. The
  domain lint refuses a `direction` other than `higher` and a recorded `value` outside
  (0, 1]. What neither can see is a quantity that lies in [0, 1] and runs the wrong way (a
  collision rate reported as it is): it passes every check and scores every submission
  backwards. Read your metric once more with that in mind: the worst outcome must give 0,
  and a perfect result 1.

Hardware invariance also covers the libraries the grader computes with. A Python wheel can bundle its own
OpenBLAS (numpy, scipy, opencv-python and cvxopt each do), each copy picks its kernels by CPU
when it loads, and an old copy can compute wrong products on a newer CPU. If your task has to
carry an old numpy, scipy, opencv-python or cvxopt wheel, check which OpenBLAS each one
bundles, pin `OPENBLAS_CORETYPE` in the image and in every process the grader starts (solver
and scoring alike), and let the verify stage check the products before it scores.
`tasks/arm/novel_object_6dof_grasp_detection` is the worked example (`environment/Dockerfile`,
`tests/verify.py`'s `NUMERICS_ENV`, `tests/numerics_check.py`; `PROGRESS.md` section 12).

When the grader runs a submitted program (a controller, a mission, an assembly program), the program's own
arithmetic has to repeat on every grading host as well, or the same submission gets different scores on
different machines. Three things decide it, and the kernel pin covers only the first:

- OpenBLAS: `OPENBLAS_CORETYPE=Haswell`, and with numpy 2.5.2 to 2.5.5 always together with
  `OPENBLAS_L2_SIZE=256`; one thread (`OPENBLAS_NUM_THREADS=1`, `OMP_NUM_THREADS=1`), because a threaded
  product is split by the host's core count.
- NumPy's own loops: `np.arctan2`, `exp`, `log`, `power`, `arcsin` and others round differently in the last bit
  where NumPy's AVX-512 loops are on. `NPY_DISABLE_CPU_FEATURES` takes them out, by names that depend on the
  numpy version: numpy 2.5 knows `X86_V4 AVX512_ICL AVX512_SPR`; numpy 1.23 and 2.2 know `AVX512F AVX512CD
  AVX512_SKX AVX512_CLX AVX512_CNL AVX512_ICL` (measured; for another version read
  `numpy._core._multiarray_umath.__cpu_dispatch__`). A name the numpy does not know is rejected with an
  `ImportWarning` that nobody sees, and then nothing is disabled. Let the image build fail on that warning
  (`python3 -W error::ImportWarning -c "import numpy"` with the variable set), and check on an AVX-512 host.
  `tests/test_numerics_pin_names.py` checks every literal pin against the task's numpy.
- OpenCV: `OPENCV_IPP=avx2` (its IPP picks code by CPU).

Set them where the program's process gets them: a program started with a scrubbed environment sees no image
`ENV`, so use a `.pth` in the task's Python that sets each as a default, or put them into the environment the
grader starts the program with. State the pin in `instruction.md`, and let the verify stage hash a set of
NumPy, SciPy and OpenCV results from a Python started as the program is and refuse to grade when they differ
from the recorded ones. `tasks/arm/pantry_jar_refilling` is the worked example (`environment/Dockerfile`,
`tests/numerics_check.py`, `tests/numerics.json`).

### Static tasks: an offline item and an online item

A task is static when the robot can hold still safely and the world does not change by itself
while it waits: fixed-base manipulation, assembly cells, a mobile robot that can stop and stand,
hover or keep station (measure it: no drift with no command or after the task's own zero
command, nothing that advances on wall-clock time). **Every static task is scored on two items
in one session and one verify stage**: the program the agent leaves, graded offline on the
hidden set exactly as above, and one hidden graded episode the agent plays itself, live, through
a service it can neither read nor write. The reward is the mean of the two measured scores,
`dual_mode_score`; the program is frozen at the earlier of the graded start and the close of
the preparation window, so it never gets more time than offline. The rules, the files and the
worked examples are in [`dual-mode-scoring.md`](dual-mode-scoring.md). A dynamic task (control
at the system's own rate, or a world that moves by itself) and a task with no live episode stay
offline only.

## 6. Validate: the gate and the record of the reference solution

Your reference solution is review material: it shows that the task can be solved. It need
not score 1.0, and once the task is accepted it is not part of any score. What the review
keeps of it is a record in `tests/anchor.json`:

- `value`: what the reference solution measured on the task's metric in a real run when the
  task was reviewed, never a figure printed elsewhere;
- `full_at`: the fraction of `value` that a later re-validation must still reach, the
  tolerance for another machine or fresh hidden seeds;
- `source`: where the number came from.

The task's **review line** is `value` x `full_at`. The benchmark's gate accepts a task when
an untouched sandbox scores 0.0 and the reference solution scores at or above that line:

```bash
uv run ale-onboard --gate-only <task_dir> --runs-dir <runs> --json
```

| the gate answers | which means |
|---|---|
| `built` | the untouched pass completed with `reward` 0.0, the oracle pass completed, and the reference solution scored at or above the review line (the unrounded reward, `metrics.reward_exact`, is what is compared), or its reward is 1.00 after rounding. The task is valid. (A grader that uses the kit must report the metric `tests/anchor.json` declares. A grader that writes its own verdict, reporting metrics but not that name, is accepted only at a reward of 1.00, and `detail` says that the name is missing) |
| `needs_anchor` | `value` is still null. The answer's `measured` is what the reference solution measured in this run |
| `needs_input` | not valid yet, and `detail` says why: lint refused the task, the run exceeded its deadline, no verdict came back, the sandbox side failed (`env_error`), the untouched pass did not score 0.0, the oracle pass did not complete, the reference solution scored below the review line, a grader that uses the kit does not report the metric `tests/anchor.json` declares, or a grader that writes its own verdict reports metrics but not that name and the reward is below 1.00 |
| `gave_up`, `error` | the task cannot be scored fairly as specified (a hardware-dependent metric, a metric that is not a score); the tool failed |

You cannot know `value` until you run, so:

1. Leave `tests/anchor.json`'s `value` as `null` and run the gate. It answers `needs_anchor`,
   and `measured` is the reference solution's value. The oracle episode's
   `verification.json` carries the same number (`result.json` holds only the rounded
   `reward`):

   ```bash
   python3 -c 'import glob,json; [print(p, json.load(open(p))["metrics"]) for p in
     sorted(glob.glob("<runs>/validate-*/grounded-intelligence-initiative.<slug>-oracle-*/verification.json"))]'
   ```

   The measured value is the key `tests/anchor.json` names as `metric`; `match_lock_ok`,
   `anchor_recorded`, `probes_*`, `episodes_aborted` and `reward_exact` are bookkeeping. The
   grader's own stderr is not printed by `ale validate`; it is in the same folder's
   `trace.execution.jsonl`, in the verify-phase `command_finished` event.
2. Write the value into `anchor.json` as `value`, and say where it came from in `source`.
3. Run the gate several more times and look at how far the value moves between runs. Set
   `full_at` below the lowest run divided by the recorded value, with some margin for
   another machine: 1.0 when the reference solution measures the same value every time,
   0.98 when it moves by half a percent. Too high and a sound reference solution misses its
   own record by luck; too low and a reference solution that has stopped solving the task
   still passes. If the value moves by more than a few percent, raise the number of scored
   episodes first. The template's own spread and method are in `templates/README.md`.
4. Repeat until the gate answers `built`.

**What `ale validate` says, and why the gate decides.** The engine's own gate is not
changed and is stricter on one point: it asks for a `reward` of exactly 0.00 untouched and
1.00 for the reference solution, after rounding `reward` half up to two decimals. The reward
is the metric itself, so a reference solution that measures below 0.995 can never give 1.00:
`ale validate` prints `FAIL  ...: untouched={'reward': 0.0}, oracle={'reward': 0.9}`, names
`oracle_not_full` in the run's `validation.json` and exits with status 2. That is expected.
It is not a failure of your task when the gate answers `built`, and the gate's `detail`
says so. (`untouched_nonzero`, `untouched_not_completed` and `oracle_not_completed` are
failures for the gate as well.) A reference solution that does measure 1.0 gets
`ok  ...: untouched={'reward': 0.0}, oracle={'reward': 1.0}` from the engine and `built`
from the gate.

An example. A task's reference solution measured 0.93 at review, and four more runs lay
between 0.921 and 0.934, so the record says `"value": 0.93, "full_at": 0.97`: a review line
of 0.9021. A maintainer's re-validation on another machine measures 0.915. `ale validate`
reports `oracle_not_full` (a reward of 0.92 is not 1.00); the gate answers `built`, because
0.915 is at or above 0.9021. A re-validation that measured 0.88 would be `needs_input`:
either the reference solution no longer solves the task as it did, or the record came from
another setup, or `full_at` leaves no room for the metric's spread.

## 7. Measure the difficulty

The gate proves that the task runs and scores honestly; it says nothing about difficulty.
Run frontier models on it with the engine's `ale run` (for example
`uv run ale run <task_dir> --agent claude-code --model <model> --runs-dir <runs>`) and read
the verdicts. The task's score is the verdict's `reward` (0 to 1: the task's metric as
measured; `verification.json`'s `metrics` keep it unrounded, as `reward_exact`), and current
frontier models should stay roughly below 0.5 under the agreed configuration and run
budget. When a model saturates the task,
raise the engineering or perception challenge and test again; do not suppress scores with
arbitrary penalties, and keep the task completable by a human expert under the stated
conditions. Before reading a failed run as a model limitation, fix what is not the task:
environment failures, missing dependencies, unclear instructions. Keep the run instructions
and the results for the pull request, and record each run's trajectories as
`skills/agent-trajectory-archiving/SKILL.md` describes (`scripts/trajectories.py`: one trajectory
per task and agent, with the agent's whole session, its score and its cost). The score in those
records is as measured: the task's own measurement of the submission, a number in [0, 1], which
is the verdict's reward. A verdict made with the earlier kit, whose `reward` was relative to the
reference solution, is converted from the measured value it records, and the record keeps that
verdict beside the score (section 7.1 of the skill).

Three limits of the `claude-code` harness and the engine lowered scores without any error
at an earlier pin (`90a7c1c`). Re-checked in the code of `1cdbc02` (2026-11-03) and again of
`bfb7505` (2026-11-09; the current pin, `43abab5`, differs from it only in the Antigravity CLI
adapter and in the Codex CLI harness's web search switch; paths relative to
`vendor/ale/packages/ale-run/src/ale/run/`), the stream cut-off moved from 300 s to 600 s, the
`PATH` limit is gone, and the 30-minute request bound and the CLI's response cap hold. Check
for each before trusting a run:

- **The stream cut-off is 600 s now, not 300 s.** The harness sets
  `BUN_CONFIG_HTTP_IDLE_TIMEOUT=600` and `CLAUDE_STREAM_IDLE_TIMEOUT_MS=600000` itself
  (`harnesses/claude_code/adapter.py:30`, `:173-182`), and the gateway writes an SSE keep-alive
  comment to the CLI after every 15 s of upstream silence (`gateway/server.py:51-63`,
  `:444-453`). A stream on which the CLI sees no byte for 600 s still ends the episode
  (`API Error: Stream idle timeout`). The harness's values win over an image `ENV` or an
  `[environment].env` entry of the same names (`guestd/main.py:124-125`,
  `protocol/episode_protocol.py:1760`), so the earlier workaround, those two variables in an
  evaluation copy of the Dockerfile, no longer changes anything.
- **The agent's `PATH` keeps the image's.** The harness puts its own `~/.local/bin` in front
  of the `PATH` the agent account inherits from the image (`harnesses/_npm.py:83-89`, used at
  `harnesses/claude_code/adapter.py:126`), so an image with `ENV PATH=/opt/venv/bin:$PATH` (the
  template's) gives the agent the venv's `python3`. At `90a7c1c` the harness replaced
  `PATH` with its own directories plus `/usr/local/bin:/usr/bin:/bin`. A `ModuleNotFoundError`
  in the agent's transcript is still the first thing to look for.
- **One model request still ends after 30 minutes, and the response cap is the CLI's.** The
  gateway ends any single model request after 1800 s in total (`gateway/server.py:49`). The
  engine sets no output-token cap: the harness does not set `CLAUDE_CODE_MAX_OUTPUT_TOKENS`
  (`harnesses/claude_code/adapter.py:150-200`) and the gateway forwards the CLI's own
  `max_tokens` unchanged (`gateway/server.py:649-670`). The pinned CLI is still Claude Code
  2.1.227 (`harnesses/claude_code/adapter.py:29`); at `90a7c1c` it capped one response
  at 64k output tokens. A model that thinks for longer than that before acting gets
  back a response with no text and no tool call, and can loop on it until the agent budget
  runs out with nothing in `/home/user/submission/`. Look for `stop_reason: max_tokens` and
  calls with a `latency_ms` near 1800000 in the episode's `trace.transport.jsonl`. An
  `ENV CLAUDE_CODE_MAX_OUTPUT_TOKENS=...` in an evaluation copy of the Dockerfile still
  reaches the CLI, and helps only up to what fits in 30 minutes. On the spacecraft task
  (2026-10-15, at `90a7c1c`), Fable 5.1 and Fable 5 never acted at 64k, 100k or 128k; Opus 5.5
  and Opus 5 did. Treat such a zero as an evaluation failure, not as difficulty.

## 8. Submit

Open a pull request into this repository that adds exactly one folder,
`tasks/<platform>/<name>/`, where `<platform>` is `[metadata].platform` from your `task.toml`
(one of the keys in `tasks/platforms.json`) and `<name>` the slug in its `[task] name`. Push
the branch to this repository (the project initiator grants write access after you sign up
and send your GitHub ID) or to a fork. The pull request
template asks for the gate's answer (`built`, with its `detail`), your frontier-model results
and a few confirmations. Nothing else belongs in the pull request: no notes, no `__pycache__/`, no
`.ale-cache/`, no `assets/`. To revise the task under review, push to the same branch.

## 9. What happens on the pull request

CI (`.github/workflows/pr-checks.yml`) runs `ale lint` over `tasks/` and `templates/`, the
domain lint (metric, anchor, visible surface, image hygiene, placement), the kit comparison,
the registry identity cross-check (a new slug is a notice), the GPU-model check (every
`gpu_types` name accepts a real model), the task-card check and the test suite. Before the merge a maintainer adds the task's card to `tasks/cards.toml`: its readable
title, a one-sentence summary, the platforms it involves and the one stage it is filed under
([`task-cards.md`](task-cards.md)), then labels the pull request `ready-to-merge`, which makes
the card check strict. Suggest a title in the pull request if you like; the card is no part of
the task's identity. It needs no
secrets, so it runs on forks too. It does not build your image or run the gate.

A maintainer then reads `tests/` and `solution/`, re-runs the gate on your branch, corrects
the record in `tests/anchor.json` on the branch if your reference solution solves the task
and still misses its review line there, and merges. The
task is live at its path from that moment and enters the registry at the maintainers' next
export; the website displays the registry once that export is installed there. Expert
validation works from a task version (the pull request's branch and commit); the guidelines
describe that stage and the formal benchmarking runs.

## Common pitfalls

- A venv the agent account cannot traverse fails only at solve time, as a misleading
  `ModuleNotFoundError`. The agent UID must be able to traverse (not merely read) everything
  the venv points at; keep the Dockerfile's agent-UID import self-check.
- `task.toml` is strict: an unknown key fails lint, and it has no parameters. Grader knobs go
  in `tests/grader_config.json`, never in `tests/config.json`, which the engine overwrites
  with its own verification settings at verify time.
- `ale validate` does not print a stage's stderr. It is in `trace.execution.jsonl`.
- `ale validate` printing `FAIL` with `oracle_not_full` is not a verdict on your task: the
  engine asks every reference solution for a reward of 1.00. Run the gate and read its
  answer (section 6).
- A grader that reads `verdict["metrics"]["ratio"]` (the template's log line did, before
  2026-12-03) fails with a `KeyError` after the verdict is written, and the episode then has
  no score: the kit reports no `ratio` any more.
- Do not edit run outputs to make a task pass. Author the inputs; the verdict is computed.
- The folder name, the slug in `task.toml`'s `[task] name` and the `tasks/<platform>/` parent
  (`[metadata].platform`) must agree; the domain lint refuses a pull request where they do
  not.
