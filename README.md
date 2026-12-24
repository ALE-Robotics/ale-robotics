# Agentic Robotics Benchmark

**A benchmark of agentic robotics tasks for autonomous agents.** Each task drops an autonomous
agent into a sandboxed robotics problem (develop a controller, plan a manipulation sequence,
design a part or a mechanism, write code-as-policy, tune a planner, …) and scores **whatever
artifact it leaves** in `/home/user/submission/` — a controller process, a plan or planner, a
URDF / mesh / parameter design, generated code, a report — with a **hidden grader on hidden
seeds**. `tests/` scores the artifact however the task author decides; `solution/` is the
reference artifact, which shows that the task can be solved. There is one kind of task;
`[metadata].platform` (one of the fixed keys in [`tasks/platforms.json`](tasks/platforms.json))
is the taxonomy axis.

The tasks run on the upstream **ALE engine**
([AgentsLastExam/ale](https://github.com/AgentsLastExam/ale)), pinned as the submodule at
`vendor/ale`; nothing here reimplements it. Upstream's
[task-authoring.md](https://github.com/AgentsLastExam/ale/blob/main/docs/specs/task-authoring.md)
and
[task-quality-standard.md](https://github.com/AgentsLastExam/ale/blob/main/docs/specs/task-quality-standard.md)
are the authority on the task format and the quality bar; this repository documents only what
the robotics domain adds. The website, <https://ale-robotics.org>, displays
the tasks; it takes no uploads and no submissions.

This repository is public and complete: every task folder is here whole, `solution/` and
`tests/` included. The anchor is hidden from the *tested agent* by the engine's stage
isolation while it works, not from people.

*[中文说明](README.zh-CN.md)*

## One task = one folder

A task is a self-contained folder in the engine's Harbor-based format that the engine runs in
three stages (`setup` → `agent` → `verify`); `solution/` stands in for the agent under
`ale validate`. Its `task.toml` (schema `1.4+ale.1`) names it
`grounded-intelligence-initiative/<slug>`, the slug being the folder name. What the robotics
domain adds (the three verify patterns, scoring, the gate, the vendored kit, the probe wire) is in
[`templates/README.md`](templates/README.md), next to the file-by-file tour of the template.

```
tasks/<platform>/<slug>/
├── task.toml         the configuration (strict): name, platform, resources, timeouts, network,
│                     artifacts; invisible to the agent
├── instruction.md    the prompt — the only thing the tested agent is told
├── environment/      the image: Dockerfile, final stage FROM an exact version of an ALE base
│   └── setup/        setup.sh, trusted root, before the agent: stages payload/ into the agent home
├── solution/solve.sh produces the reference artifact; `ale validate` runs it in place of the agent
└── tests/            test.sh -> the grader (verify.py), anchor.json, grader_config.json, and the
                      vendored robotics_grader/ package; ABSENT while the agent works
```

What keeps the grader and the anchor away from the agent is **timing, not a flag**: a
stage's folder reaches the sandbox only when that stage runs (`tests/` at `/opt/ale/tests`
for verification, `solution/` at `~/.ale-solution` in an oracle episode only), `/opt/ale` is
root-only, and the agent's solver runs at the agent's UID. Nothing the agent prints is ever a
scoring input; the grader computes the metric from its own simulator state.

## Scoring

```
reward = clamp(measured, 0, 1)     # the task's own metric, as measured
```

A task's score is what the task itself measures: one number in [0, 1], where 1 is a perfect
result. That number is the `reward`, as it is. It is not divided by what the task's
reference solution measures, so there is no reference value, no tolerance and no cap in a
score: a submission that does half of what the task asks scores 0.5 whether the reference
solution reaches 0.6 or 1.0. A task whose natural quantity is not such a number (a cost, a
count, a gain in points, anything where lower is better) redefines it as one in its own
grader; the kit refuses a metric on another scale instead of clamping it. Metrics are always
outcomes, never wall-clock time or throughput.

The grader hands its verdict to the kit's `write_verdict`, which writes it through the
engine's `ale_verify.write`: `/logs/verifier/reward.json` holds `reward`, rounded half-up to
two decimals, and `verification.json` beside it the complete result (the measured value
under the metric's name, the unrounded `reward_exact`, the grader's diagnostic).

**The reference solution is review material.** `tests/anchor.json` records what it measured
in a real run when the task was reviewed (`value`, never a printed figure from elsewhere)
and the fraction of that value a later re-validation must still reach (`full_at`, the
tolerance for another machine or fresh seeds). The record shows that the task can be
solved; no score is computed from it, and it never appears on a path the agent can read.

## Validation

A task is validated with the benchmark's gate, `uv run ale-onboard --gate-only
tasks/<platform>/<slug> --json`. It runs the engine's `ale lint` over `tasks/` and
`templates/` and `ale validate` on the task's folder, and reads
the records of the run. `ale validate` runs the task twice, in fresh sandboxes: untouched,
and with `solution/solve.sh` in place of the agent. The gate answers:

- `built`: the untouched sandbox scored `reward` 0.0 and the reference solution scored at or
  above the task's review line, `value` x `full_at` (or 1.00 after rounding);
- `needs_anchor`: the reference solution's value is not recorded yet; the answer carries
  the measured value to write into `tests/anchor.json`;
- `needs_input`: something has to be fixed, and the answer says what (lint, no verdict, a
  run past its deadline, a failure on the sandbox side (`env_error`), an untouched sandbox
  above zero, a reference solution that did not finish or is below its review line, a
  grader that uses the kit and does not report the metric `tests/anchor.json` declares;
  a grader that writes its own verdict, reporting metrics but not that name, is accepted
  only at a reward of 1.00).

The engine's own gate is stricter on one point: `ale validate` asks every reference
solution for a `reward` of 1.00 after rounding, so for one that measures below 0.995 it
prints `FAIL`, reports `oracle_not_full` and exits with status 2. That is expected, and it
is not a failure of the task when the benchmark's gate answers `built`. (An untouched
sandbox above zero, `untouched_nonzero`, and an episode that does not complete,
`untouched_not_completed` or `oracle_not_completed`, are failures for both.) The details
and a worked example are in [`templates/README.md`](templates/README.md).

## Contributing a task

A contribution is a pull request into this repository that adds one task folder at
`tasks/<platform>/<name>/`, where `<name>` is the task's registered name (`task.toml` says
`name = "grounded-intelligence-initiative/<name>"`) and `<platform>` its
`[metadata].platform`. The project's contribution guidelines cover
sign-up, roles, the task stages and credit:
[English](https://docs.google.com/document/d/1s1E3ymIBLujWf2l7rhu4g9Nl4orBfooK0aDWOdum7-Y/view) and [中文](https://docs.google.com/document/d/1gX8v-w-idIPLjzoWgRskT0llE7cKXqg9sVLB0cWfZk0/view).

Build the task from `templates/task/`, validate it with the gate (`ale-onboard --gate-only`,
until it answers `built`), measure its
difficulty with frontier models (`ale run`; the target is a score roughly below 0.5), then
open the pull request. CI runs `ale lint`, the domain lint, the kit's selftest and byte
comparison, the asset check, the registry identity cross-check and the test suite on it
(the list is in [`CONTRIBUTING.md`](CONTRIBUTING.md)); a maintainer re-runs the gate,
merges, and exports the registry. The short
version is [`CONTRIBUTING.md`](CONTRIBUTING.md); the whole path, from the template to a merged
task, is [`docs/contributing-a-task.md`](docs/contributing-a-task.md).

## Layout

```
vendor/ale/                     upstream engine (submodule, pinned commit) — do not reimplement it
tasks/<platform>/<slug>/        the tasks, one folder each
tasks/platforms.json            the platform vocabulary: the `[metadata].platform` keys, with labels
tasks/cards.toml                each task's card: title, summary, platforms, stages (docs/task-cards.md)
tasks/held-out.toml             the cards of tasks that are not released (docs/unreleased-tasks.md, section 7)
tasks/README.md                 a note: which task is the worked example
templates/task/                 ONE template, runs as shipped (its reference solution is not
                                recorded yet, by design)
templates/README.md             the task contract, file by file (source of truth for the task form)
identity-history.json           past (spec_hash, content_digest) pairs per task (registry v2)
shared/robotics_grader/         canonical verify-stage kit; each task vendors a byte-identical copy
                                at tests/robotics_grader/
shared/task_assets/             canonical asset fetcher; a task with large files vendors it as
                                environment/fetch_assets.py
task-assets.toml                the Hugging Face dataset that holds the tasks' large files
harness/
  ale_onboard.py                `ale-onboard`: the benchmark's gate (lint, validate, the review
                                line); also instantiates the template
scripts/
  export_registry.py            registry v2 from the engine's own loader (task identity)
  lint_domain.py                domain lint (what `ale lint` cannot know), placement included
  task_assets.py                every task's asset list against task-assets.toml (check / sync)
  unreleased.py                 the marker of an unreleased task and the form of its asset address
  compose_overlay.py            an unreleased task laid over a commit of this repository, as one commit
  trajectories.py               model runs' trajectories: inventory, curate, export, scan, upload, sample
schemas/task-registry.schema.json   the registry's contract (owned here; the export is tested against it)
skills/onboard-*/SKILL.md       agent-facing onboarding skills (router + one per verify pattern)
skills/agent-trajectory-archiving/SKILL.md   recording model runs' trajectories (scripts/trajectories.py)
tests/                          pytest suite
docs/                           architecture, security model, contributing,
                                evidence/ (real verdicts, isolation audit), dev/ (design records)
.github/workflows/pr-checks.yml the checks every pull request gets
```

## Commands

```bash
uv sync                                                    # host-side tooling (py3.11)

# the pinned engine's own venv, once per checkout (what upstream's `just bootstrap` runs)
cd vendor/ale && VIRTUAL_ENV= uv sync --frozen --all-groups
# once per machine while upstream has not published ale-qemu-runner:0.1.1, which the
# docker provider runs to install each sandbox's network rules
cd vendor/ale && DOCKER_HOST=unix:///var/run/docker.sock images/build.sh ale-qemu-runner

# the engine's own gates, from the pinned submodule (clear VIRTUAL_ENV, pin the docker socket)
cd vendor/ale && VIRTUAL_ENV= uv run ale lint ../../tasks && VIRTUAL_ENV= uv run ale lint ../../templates
cd vendor/ale && VIRTUAL_ENV= DOCKER_HOST=unix:///var/run/docker.sock \
    uv run ale validate ../../tasks/<platform>/<slug> --runs-dir /tmp/ale-runs

# the benchmark's gate: lint -> validate -> the run records against the task's review line
# (untouched 0.0; the reference solution at or above tests/anchor.json value x full_at)
uv run ale-onboard <spec>.yaml --json                                      # instantiate + gate
uv run ale-onboard --gate-only tasks/<platform>/<slug> --json
#   built | needs_anchor (measured value reported) | needs_input | gave_up | error
#   (`ale validate` alone reports oracle_not_full for a reference solution below 0.995)

# domain lint (platform and placement, metric discipline, anchor provenance, visible surface, image hygiene)
# + the task asset lists + the shared kit's self-test (no docker)
uv run python scripts/lint_domain.py .
python3 scripts/task_assets.py check
cd shared && python3 -m robotics_grader.selftest

# run a task with a real agent (the difficulty test; the results are in <runs>)
cd vendor/ale && VIRTUAL_ENV= DOCKER_HOST=unix:///var/run/docker.sock \
    uv run ale run ../../tasks/<platform>/<slug> --agent claude-code --model <model> --runs-dir <runs>
# then keep one trajectory per task and agent: skills/agent-trajectory-archiving/SKILL.md
# (the kept record's reward is as measured: the task's own measurement of the submission in [0, 1],
# not divided by the reference solution's score; a verdict of the earlier kit, which was, is converted)
python3 scripts/trajectories.py inventory --runs-dir <runs> --out inventory.jsonl

# the task registry (task identity from the engine loader; refuses a dirty tree; contract in
# schemas/task-registry.schema.json). platforms come from tasks/platforms.json; the website
# installs this export with its own sync script and only displays it
cd vendor/ale && VIRTUAL_ENV= uv run python ../../scripts/export_registry.py \
    --tasks ../../tasks --history ../../identity-history.json --out registry.json

uv run pytest -q
```

The worked example validates in well under a minute once its image is built.

## Access

Running a task needs the **ALE engine** and Docker. The engine repository
([AgentsLastExam/ale](https://github.com/AgentsLastExam/ale)) is public; it is not on PyPI
and has no license file yet, so reference it, never vendor its code into this
repository. Use the pinned submodule: `cd vendor/ale && uv sync --frozen --all-groups` (what
upstream's `just bootstrap` runs; needs `uv`), then `uv run ale --help`. Task images build
`FROM ghcr.io/agentslastexam/container-ubuntu22-base:0.1.1`, which is published and needs no
login. The engine's docker provider also runs `ghcr.io/agentslastexam/ale-qemu-runner:0.1.1`,
which upstream has not published yet: `images/build.sh ale-qemu-runner` in the engine checkout
builds it once per machine (the script pulls a published version and builds one that is not).
A contributor runs the gate (`ale-onboard --gate-only`, which runs `ale lint` over `tasks/`
and `templates/` and `ale validate` on the task's folder) before opening a pull request; a
maintainer re-runs it before merging.

## Docs

- [`docs/architecture.md`](docs/architecture.md) — engine stages, stage isolation, the UID
  boundary, the verdict, and the registry export.
- [`docs/security-model.md`](docs/security-model.md) — what stage isolation hides from the
  tested agent, and what a verdict can and cannot prove.
- [`docs/contributing-a-task.md`](docs/contributing-a-task.md) — the contributor's path from
  the template to a merged task.
- [`docs/dual-mode-scoring.md`](docs/dual-mode-scoring.md) — static tasks: an offline item and
  an online item in one session, scored as their mean.
- [`docs/unreleased-tasks.md`](docs/unreleased-tasks.md) — a task that is not released yet:
  its marker, its workspace's layout, and the tools here that work on one.
- [`docs/dev/`](docs/dev/) — dated design records; their 2026-10-15 notes say what no longer
  holds (the website upload channel and the leaderboard bridge are retired), and the task
  form they describe predates the 2026-11-03 move to `task.toml`.

## History

This repository was created on 2026-09-07 with a fresh history when the project was renamed
from "ALE Robotics" to the Agentic Robotics Benchmark. It replaces two archived repositories:
`ale-robotics-benchmark-private` (the maintainers' task repository; the pre-ALE task form and
its harness are at its tag `legacy-harness-final`) and `ale-robotics-benchmark` (the public
mirror, tag `legacy-v0.5-final`).

Since 2026-12-07 unreleased tasks are developed in private per-task workspaces and enter this
repository when they are released; tasks in this repository stay whole and public
([`docs/unreleased-tasks.md`](docs/unreleased-tasks.md)).

On 2026-11-03 the tasks moved to the engine's Harbor-based format (`vendor/ale` at
`1cdbc02`): `task.yaml` became `task.toml`, `image/` became `environment/`, `setup/` became
`environment/setup/`, `verify/` became `tests/` and `oracle/` became `solution/`. Records from
before that day (`docs/evidence/`, `docs/dev/`) use the old names.

## Conventions

Everything written into this repository — code, comments, docs, task files — is **English**;
it is read by tested agents and benchmark users worldwide. Where a document and the code
disagree, the code wins: say so and fix the document.

## License

Apache-2.0 (see [`LICENSE`](LICENSE) and [`NOTICE`](NOTICE)). The upstream engine under
`vendor/ale` is a separate project with its own terms.
