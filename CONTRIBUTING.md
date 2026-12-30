# Contributing a task

A task is one self-contained folder. Contributing one means getting a pull request merged
that adds it at `tasks/<platform>/<name>/`. The project's contribution guidelines, with
sign-up, the three roles (development, validation, benchmarking), the task stages and how
contributions are credited, are two Google Docs with the same content:
[English](https://docs.google.com/document/d/1s1E3ymIBLujWf2l7rhu4g9Nl4orBfooK0aDWOdum7-Y/view)
and [中文](https://docs.google.com/document/d/1gX8v-w-idIPLjzoWgRskT0llE7cKXqg9sVLB0cWfZk0/view).
This page covers what happens in this repository.

## Before you start

1. Sign up in the project's coordination sheet (linked from the guidelines) and tell the
   project initiator your GitHub ID; they give you write access to this repository (the sheet
   alone does not).
2. Register the task in the sheet. Its Task Name is the task's permanent `name`, identical in
   the sheet, in the folder name and after the organization in `task.toml`'s `[task]` table
   (`name = "grounded-intelligence-initiative/<name>"`): preferably a short `snake_case`
   string (lowercase letters, digits, underscores; the engine accepts `^[a-z0-9][a-z0-9_-]*$`).
   A retired task keeps its name; never reuse one.
3. Pick its platform, one of the keys in [`tasks/platforms.json`](tasks/platforms.json):
   `arm`, `hand`, `quadruped`, `humanoid`, `uav`, `ground`, `underwater`, `space`, `soft`,
   `surgical`, `swarm`. The most specific one wins: a legged robot is
   `quadruped` or `humanoid`; any wheeled or tracked ground vehicle or robot is `ground`
   (a car at any scale on a road or a track, as in autonomous driving or racing; an AMR, AGV
   or UGV; a rover). A task that fits none needs a maintainer first. A task is filed under
   one platform: when it uses several kinds of robot, the one its scored work is about (a
   mobile manipulator whose scored work is manipulation is `arm`).

You need Docker and the ALE engine at the commit this repository pins: the `vendor/ale`
submodule (upstream `main` moves on; a task is gated on the pinned commit). Clone with the
submodule (or run `git submodule update --init vendor/ale` in an existing clone):

```bash
git clone --recurse-submodules https://github.com/ALE-Robotics/ale-robotics.git
cd ale-robotics/vendor/ale              # the pinned engine; run every `ale` command from here
uv sync --frozen --all-groups           # the engine's venv (upstream's `just bootstrap`; needs uv)
uv run ale --help
images/build.sh ale-qemu-runner         # once per machine (upstream has not published 0.1.1 yet)
cd ../.. && uv sync                     # the repository's own tooling: the gate, the lints, the tests
```

Task images build `FROM ghcr.io/agentslastexam/container-ubuntu22-base:0.1.1`, which is
published; Docker pulls it on the first build. The engine's docker provider also runs
`ghcr.io/agentslastexam/ale-qemu-runner` at the engine's version to install each sandbox's
network rules. Without that image every episode ends in `env_error` ("could not route the
sandbox's access to the host"); `images/build.sh` pulls a published version and builds one
that is not.

## Build and test it

Copy `templates/task/` from a checkout of this repository, rename the folder to the task's
name and set `name` in `task.toml`'s `[task]` table to `grounded-intelligence-initiative/`
followed by the same string. What each file is for, and what the robotics domain requires
beyond the engine's own specs, is in [`templates/README.md`](templates/README.md). The long
form of the whole path, including how the reference solution is recorded, is
[`docs/contributing-a-task.md`](docs/contributing-a-task.md).

**The score is the task's own metric.** The reward of a run is what your grader measures, a
number in [0, 1] where 1 is a perfect result, as it is: it is not divided by what your
reference solution measures. So the metric has to be such a number. A cost, a count, a gain
in points or anything where lower is better has to be redefined in your grader (a success
rate, the fraction of the work done, one minus an error over the error of doing nothing);
the kit refuses a metric on another scale. Your reference solution (`solution/`) shows that
the task can be solved, and it need not score 1.0: `tests/anchor.json` records what it
measured when the task was reviewed (`value`) and the fraction of that a later
re-validation must still reach (`full_at`). No score is computed from that record, and the
agent never sees it.

**A static task has two scoring items.** When the robot can hold still safely and the world
does not change by itself while it waits (fixed-base manipulation, assembly cells, a mobile
robot that can stop and stand, hover or keep station), the task is scored on the program the
agent leaves, graded offline on the hidden set, and on one hidden graded episode the agent
plays itself, live; the reward is the mean of the two measured scores. Every static task
carries both items. [`docs/dual-mode-scoring.md`](docs/dual-mode-scoring.md) says how to tell
a static task from a dynamic one and what the dual form needs; a dynamic task stays offline
only.

Keep the template's `[verifier] environment_mode = "separate"`: the grader then scores in a
fresh sandbox the agent never touched, with only your declared `artifacts` restored, instead
of as root beside the agent's files (where a program planted on root's PATH would run as root
before the grader). Stage anything verify needs in `tests/` or an artifact — `setup.sh` does
not run in a separate verifier.

Validate it with the benchmark's gate, from the repository root, until it answers `built`:

```bash
uv run ale-onboard --gate-only <task_dir> --json     # `ale lint`, then `ale validate` on your folder; reads the run
```

The gate runs the engine's `ale lint` over this repository's `tasks/` and `templates/`, and
`ale validate` on `<task_dir>`. So keep your folder at `tasks/<platform>/<name>/`, where the
pull request needs it anyway: there the lint covers it. A folder kept anywhere else is not
linted by the gate. Lint it yourself first, from `vendor/ale`:
`uv run ale lint <task_dir>` (an absolute path, or one relative to `vendor/ale`).

- `built`: an untouched sandbox scored `reward` 0.0, and your reference solution scored at
  or above the task's review line, `value` x `full_at` of `tests/anchor.json` (or 1.00 after
  rounding). The task is valid.
- `needs_anchor`: `value` is still null. The answer carries what the reference solution
  measured: write it into `tests/anchor.json` with its `source`, set `full_at`, and run the
  gate again.
- `needs_input`: something has to be fixed; `detail` says what (lint, no verdict, a run
  past its deadline, a failure on the sandbox side (`env_error`), an untouched sandbox
  above zero, a reference solution that did not finish or is below its review line, a
  grader that uses the kit and does not report the metric `tests/anchor.json` declares;
  a grader that writes its own verdict, reporting metrics but not that name, is accepted
  only at a reward of 1.00).

`ale validate` alone is not the verdict. The engine asks every reference solution for a
`reward` of 1.00 after rounding, so for one that measures below 0.995 it prints `FAIL` and
reports `oracle_not_full`, with exit status 2. That is expected, and it is not a failure
when the gate answers `built`: the gate reads the same run and holds your reference
solution to what it measured at review. [`templates/README.md`](templates/README.md) has a
worked example.

Validation shows that the task runs; it says nothing about difficulty. Measure that with a
frontier model (from `vendor/ale`: `uv run ale run <task_dir> --agent <harness> --model
<model>`) and iterate: the task's score is the episode's `reward` (0 to 1; the episode's
`verification.json` keeps it unrounded, with the measured value under the metric's name),
and current frontier models should stay
roughly below 0.5 under the agreed configuration and budget. Raise the engineering or
perception challenge rather than adding arbitrary penalties, and fix environment failures,
missing dependencies and unclear instructions before reading a failed run as a model
limitation. The pinned `claude-code` harness and engine have limits of their own that lower
scores without an error (a model stream silent for 600 s is cut off; the CLI caps a response
at 64k tokens and the gateway a request at 30 minutes, so a model that thinks longer never
acts); see [`docs/contributing-a-task.md`](docs/contributing-a-task.md) §7. Keep the run
instructions and the results of both.

## Open the pull request

1. Push a branch (to this repository, or to a fork) that adds exactly one folder,
   `tasks/<platform>/<name>/`, where `<platform>` is `[metadata].platform` in your
   `task.toml` and `<name>` the part of `[task].name` after the organization. Nothing else
   goes in the pull request.
2. Open the pull request. Its template asks for the gate's answer (`built`, with its
   `detail`), your frontier-model results and a few confirmations.
3. Once CI passes, hand the task version (the branch and its commit) to the task's validator,
   as the guidelines describe.

## What CI checks on every pull request

`.github/workflows/pr-checks.yml`, no secrets needed, so it runs on forks too:

- first, a search of `tasks/` and `tests/` for material of an unreleased task (its marker, an
  unreleased asset address): such a task enters this repository when it is released, not
  before ([`docs/unreleased-tasks.md`](docs/unreleased-tasks.md));
- the pinned engine's `ale lint` over `tasks/` and `templates/`;
- the domain lint (`scripts/lint_domain.py`): a hardware-invariant metric that is a score
  (`metric` in `tests/anchor.json`; a `direction` other than `higher` is refused), a record
  of the reference solution with a `value` in (0, 1], a `full_at` in (0, 1] and a real
  `source`, nothing under
  `environment/setup/payload/` that reaches the grader, image hygiene, the organization
  `grounded-intelligence-initiative` in `[task].name`, a `[metadata].platform` from
  `tasks/platforms.json`, and the placement of the folder at `tasks/<platform>/<name>/`;
- the kit's selftest (`cd shared && python3 -m robotics_grader.selftest`, on the system
  python: the kit is stdlib-only), and `tests/robotics_grader/` byte-identical to
  `shared/robotics_grader/` (copy the canonical kit over yours and run the gate again if
  this fails);
- for a task with large files in the Hugging Face dataset, its `environment/assets.sha256`
  naming the dataset in [`task-assets.toml`](task-assets.toml), its
  `environment/fetch_assets.py` identical to `shared/task_assets/fetch_assets.py`, and a
  verifier-side archive's URL in `tests/grader_config.json` naming the same dataset
  (`python3 scripts/task_assets.py check`; [`docs/task-assets.md`](docs/task-assets.md));
- the registry identity cross-check for tasks the registry already knows (a new slug is a
  notice, not a failure);
- the pytest suite.

CI does not build images or run the gate; that stays with you before the pull request
and with a maintainer before the merge.

## What the maintainers do

1. Read `tests/` and `solution/`. This is contributor code, and `tests/` computes every
   future score.
2. Check out the branch and re-run the gate and the domain lint from the repository root:

   ```bash
   uv run ale-onboard --gate-only tasks/<platform>/<name> --runs-dir <runs> --json
   uv run python scripts/lint_domain.py tasks/<platform>/<name>
   ```

   The gate must answer `built`: the reference solution reaches the review line the
   contributor recorded (`value` x `full_at`), on this machine and on fresh seeds. If it
   does not, and the reference solution does solve the task, the record is what is off (a
   `value` from another setup, a `full_at` that leaves no room for the metric's spread):
   push a correction of `tests/anchor.json` to the branch rather than asking the
   contributor to redo it. `ale validate` reporting `oracle_not_full` for a reference
   solution below 0.995 is expected and is not a finding.
3. Merge. The task is live at its path; nothing relocates or rewrites it.
4. Export the registry from a clean checkout of `main` (`scripts/export_registry.py`) and
   commit the updated `identity-history.json`. The website installs that export and only
   displays it.

## Contributing to the tooling

`harness/`, `scripts/`, `shared/`, `skills/` and `tests/` are ordinary Python; `uv sync` and
`uv run pytest -q`. Edit `shared/robotics_grader/` and copy it into every task's
`tests/robotics_grader/`, never the other way round. Everything written into this repository
is English. Where a document and the code disagree, the code wins: fix the document.
