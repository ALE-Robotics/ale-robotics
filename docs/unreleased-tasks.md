# Unreleased tasks

A new task is developed and validated in a private workspace of its own, one repository per task, and enters this
repository when it is released. Until then the task is *unreleased*. Tasks in this repository are whole and public;
an unreleased task is never pushed here, to a branch or a fork either. The one thing this repository holds about
such a task is its held-out card (section 7).

This page says what an unreleased task carries and which tools of this repository work on one. You run them from a
checkout of this repository, set up as [`CONTRIBUTING.md`](../CONTRIBUTING.md) describes, against the workspace next
to it.

## 1. The marker

Every unreleased task carries a marker, so that a copy of it is recognized wherever it turns up:

- the file `solution/UNRELEASED` in the task folder, one line:

  ```text
  ale-robotics-unreleased-v1 T0042 <32 lowercase hex digits>
  ```

  `T0042` is the task's number, the hex digits are a random id of the task. `solution/` is the place because that
  folder reaches a sandbox only when the reference solution runs: the tested agent never sees the file, and it is in
  neither `task.toml` nor `instruction.md`, which make up the task's `spec_hash`;
- the same line as a comment, `# ale-robotics-unreleased-v1 T0042 <id>`, on the **first line** of each companion test
  and of the card. They lie outside the task folder, so they carry their own copy.

The marker comes with the workspace. Keep the file as it is, and put the comment on the first line of every
companion test you add. The marker is removed when the task is released.

[`scripts/unreleased.py`](../scripts/unreleased.py) owns the form (the prefix, the patterns, reading and writing);
the other tools import it.

## 2. A workspace's layout

A workspace has the paths of this repository, for one task:

```text
<workspace>/
  tasks/<platform>/<name>/     exactly one task folder, as it will be in this repository
  tests/test_*.py              the task's companion tests (optional); first line: the marker comment
  card.toml                    the task's card: one table [<name>] in the form of tasks/cards.toml
                               (docs/task-cards.md); first line: the marker comment
  .gitignore                   this repository's ignore rules
  README.md
```

Outside the task folder a workspace holds plain files only: no executable files, no symbolic links, no submodules.
The workspace's root is not the task folder: `ale lint` allows six names at a task's top level, and a `.git` there
would enter the task's content digest.

## 3. Running the gate and the lint on a workspace

From the root of your checkout of this repository, with the workspace cloned beside it:

```bash
uv run ale-onboard --gate-only ../ws-T0042/tasks/<platform>/<name> --repo ../ws-T0042 \
    --runs-dir "$PWD/../runs-T0042" --json
uv run python scripts/lint_domain.py --unreleased ../ws-T0042
```

- `--repo` names the workspace: the gate then runs `ale lint` over the workspace's `tasks/`, not over this
  repository's.
- `--runs-dir` must name a folder **outside** your checkout of this repository. The run records hold the task (the
  instruction, the grader's output, the reference solution's run), and the checkout can push to the public
  repository. The gate makes the path absolute (a relative one is read from the directory you are in), and it
  refuses to run, with status `error`, when `--repo` is outside this repository and the runs folder is inside it;
  the default runs folder is inside it.
- `lint_domain.py --unreleased` is the domain lint for unreleased tasks. Given a workspace, it asks for a
  well-formed marker on the task, for the same marker as a comment on the first line of every companion test and of
  the card, and it accepts unreleased asset lists (section 5). Given a task folder, or a folder of task folders, it
  asks for the marker on every task there. Without `--unreleased`, which is how this repository's CI runs the lint,
  a marker file, a marker comment or an unreleased asset address is a finding.

Never copy the task folder into your checkout of this repository to run a tool on it: use the paths above, or an
overlay (next section).

## 4. The overlay tool

The checks that need the whole repository (the card check, the asset check, the test suite) run on the task laid
over a commit of this repository. [`scripts/compose_overlay.py`](../scripts/compose_overlay.py) builds that tree as
one commit, with git plumbing and a temporary index, without touching a work tree:

```bash
python3 scripts/compose_overlay.py compose --base <commit of this repository> \
    --workspace ../ws-T0042 --commit <full sha of the workspace commit> \
    [--into <a clone of this repository>] --json
```

- The tool needs Python 3.11 or newer; in a checkout, `uv run python scripts/compose_overlay.py` has it.
- The commit's parent is `--base`. Its tree is the base's tree plus the task folder (a folder of the same name in
  the base is replaced whole), the companion tests, and the card in `tasks/cards.toml`: under its marker comment,
  among the cards of its platform in slug order, or in place of a card of the same name.
- Author, committer and message are fixed and both dates are the workspace commit's, so the same input gives the
  same commit id. The commit is stored under `refs/overlays/<number>/<first 12 digits of the workspace commit>`, and
  the JSON names `base`, `source`, `source_commit`, `number`, `task`, `tree`, `commit`, `tests` and `card`.
- The clone that receives the commit (`--into`, default: the checkout the script is in) must not be able to push,
  because it now holds an unreleased task: disable every push URL first, `git remote set-url --push origin DISABLED`.
  The tool refuses a clone with a usable push URL.
- It also refuses a workspace with a second task folder, with an executable file, a symbolic link or a submodule
  outside the task folder, without a well-formed marker, with a companion test or a card that lacks the marker
  comment, with a card that breaks the card rules, and with a marker whose number is not the workspace's (read from
  the clone's origin URL or folder name, `ws-T0042`, or stated with `--number`). A companion test of a new task
  must not have the name of a test this repository already has.
- A repository that holds several unreleased tasks is read with `--pool PATH --commit SHA --task NAME` instead of
  `--workspace`: the task's folder under `tasks/`, the `tests/test_*.py` whose first line is the task's marker
  comment, the task's table in a root `cards.toml`, and `manifest/<number>.toml`, whose `name` is the task's. The
  same task composed from its workspace and from such a repository gives the same tree.
- `verify`, with the same options and `--expect-tree <tree id>`, composes again and compares the tree (exit status 1
  when they differ).

To run the remaining checks, check the overlay commit out in that clone (for example
`git worktree add --detach ../overlay <commit>`) and run there what this repository's CI runs, told that the tree
holds an unreleased task:

```bash
uv run python scripts/lint_domain.py --unreleased .
python3 scripts/task_assets.py check --unreleased-config <file>       # section 5
uv run python scripts/task_cards.py check --strict
ARB_UNRELEASED_CONFIG=<file> uv run pytest -q
```

- On such a tree `lint_domain.py --unreleased .` lints each task by what it is: the one that carries the marker as
  an unreleased task, every other as a released one. A tree without any marked task is a finding, and so is a
  marker comment in `tests/` or in `tasks/cards.toml` that is not the marker of a task of the tree.
- `ARB_UNRELEASED_CONFIG` names the same file as `--unreleased-config`. With it, the tests that hold the whole tree
  to this repository's rules (the domain lint, the asset check) run in the unreleased mode, and the two tests that
  hold the checkout to CI's search step (section 6) are skipped. Without it, which is how this repository's CI runs
  the suite, an unreleased task on the tree fails those tests.
- The first step of this repository's CI fails on such a tree by design. It is not part of these checks.

## 5. Unreleased asset lists

A released task's large files are in the public dataset named in `task-assets.toml`
([`task-assets.md`](task-assets.md)). An unreleased task's files are served from another place, and its lists say
so in the same four header lines:

```text
# endpoint: https://<the host that serves unreleased files>
# repo: unreleased/u<40 lowercase hex digits>
# revision: <40 hex digits: the first 40 of the sha256 of the list's sha256 lines, sorted by path>
# prefix: tasks/<platform>/<name>/payload
<sha256>  <relative path>
```

- The 40 hex digits after `unreleased/u` are random, and they are all it takes to download the files: treat such an
  address as a secret. The fetcher and the download URL are the ones of a released task.
- `environment/assets.sha256` is copied into the image, where the agent can read it. So the verifier side
  (`tests/assets.sha256` and a verifier-side archive's URL in `tests/grader_config.json`) names an address with a
  random string of its own.
- `python3 scripts/task_assets.py check --unreleased-config FILE` accepts such lists and URLs when they name the
  endpoint in `FILE`, and fails a verifier side that shares its address with `environment/assets.sha256`.
  `sync --unreleased-config FILE` leaves them alone. `FILE` is kept with the unreleased tasks, not in this
  repository:

  ```toml
  endpoint = "https://<the host that serves unreleased files>"
  repo_pattern = "^unreleased/u[0-9a-f]{40}$"
  ```

  Without the option both commands treat such a list like any list that does not name the dataset: `check` fails it
  (this repository's CI) and `sync` would rewrite it.
- `python3 scripts/task_assets.py release TASK_DIR --revision <dataset commit>` is run when the task is released,
  after its files are in the public dataset: it points the task's unreleased lists and verifier-side URLs at the
  dataset of `task-assets.toml` at that commit, prints every string it rewrote as JSON, and refuses if any sha256
  line would change. `seal TASK_DIR --endpoint URL --random <40 hex> [--revision REV] [--side tests]` is the
  reverse, one side of the task per call.

## 6. What keeps unreleased material out of this repository

- The first step of CI (`.github/workflows/pr-checks.yml`) searches `tasks/` and the root `tests/` for the marker
  prefix and for an unreleased asset address, and fails on either. It runs on what was already pushed: it is an
  alarm, not a lock.
- The domain lint's default mode and `task_assets.py check` without `--unreleased-config` fail on the same
  material.
- The gate refuses to write an outside task's run records into this checkout, and the overlay tool refuses a clone
  that can push.

None of these replaces care: do not push an unreleased task, its run records or its files anywhere public.

## 7. Cards of tasks that are not released

[`tasks/held-out.toml`](../tasks/held-out.toml) holds one card for each task of the benchmark that is not released:
a held-out card. It says that the task exists and what it is about. The website shows these cards with the cards of
the released tasks, marked as held out. Nothing else of such a task is public.

```toml
[T0042]
title = "Sort parts that a camera cannot see"
summary = "One sentence about what the robot has to do."
platforms = ["arm"]
stages = ["behavior"]
credits = ["some-login", "another-login"]
```

- The table is named by the task's number, `T` and four digits, never by the task's folder. The tables stand in
  ascending order of their number.
- `title`, `summary`, `platforms` and `stages` follow the rules of a released task's card
  ([`task-cards.md`](task-cards.md)). All four are required here: there is no brief on the tree for a display to
  fall back on. No two held-out cards share a title.
- `credits` is required: the GitHub logins of the people the task is credited to, each once.
- A table has no other key.

A held-out card is not the task's card of section 2. That card is named by the folder, carries the marker comment
and stays in the workspace until the task is released. A held-out card carries no marker.

A held-out card may say what kind of robot the task is about and, in general words, what the robot has to do. It
must not say:

- the task's folder name, as written or in words;
- the title or the summary of a released task's card (for a variant of a released task that would say which one);
- text of the brief;
- the success criteria;
- numbers or parameters of the task;
- names of assets or of files.

The project's release tooling adds and removes the tables, through pull requests. A task's table is removed in the
pull request that releases the task, the one that adds its folder and its card in `tasks/cards.toml`. Other pull
requests leave the file as it is.

`uv run python scripts/task_cards.py check`, which CI runs, checks the file together with `tasks/cards.toml`: the
form above, the order of the tables, and that neither a table's name nor a title is the name of a task folder on
the tree. The check cannot tell whether a sentence gives a task away: whoever writes or reviews a card holds it to
the list above. On a checkout of an overlay (section 4) the unreleased task's folder is on the tree, so there the
check also holds the title of its held-out card against its folder name.
