# Exporting the task registry (`ale-robotics-task-registry/v2`)

> **2026-11-03 note.** Since the Harbor migration the task files named below are
> `task.toml` (for `task.yaml`), `tests/anchor.json` and `tests/grader_config.json` (for the
> `verify/` files). A task's `slug` is the part of its `[task] name` after
> `grounded-intelligence-initiative/`, and there are no variants. Where this page and
> `scripts/export_registry.py` disagree, the script wins.
>
> **2026-12-03 note.** A task's score is its metric as measured, a number in [0, 1]. The
> `anchor*` fields are the task's review record of its reference solution, no longer a
> denominator; `score_cap` is 1.0 for every task and `tests/grader_config.json`'s
> `scoring_cap` is not read; `metric_direction` is always `higher_is_better`. The field
> names, the document's layout and its `schema_version` are unchanged.

`scripts/export_registry.py` turns the committed `tasks/` tree into `registry.json`, the
document this repository publishes and the website displays. Its contract is
`schemas/task-registry.schema.json`, owned here; the tests hold the export to it, so change
both in one commit. Task identity — `spec_hash` and `content_digest` — comes from the pinned
engine's own loader, so a run's `lock.json` can be matched against exactly what the engine
computes; nothing here re-implements them.

## Run it

From the repository root, with a clean tree (every file under each task folder committed,
nothing ignored lying around — `content_digest` covers every regular file):

```bash
cd vendor/ale && VIRTUAL_ENV= uv run python ../../scripts/export_registry.py \
    --tasks ../../tasks \
    --history ../../identity-history.json \
    --out /tmp/registry.json
```

`uv run python scripts/export_registry.py ...` from this repo's own venv also works: the
script notices `ale` is not importable and re-executes itself via `uv run --project vendor/ale`.

Then commit `identity-history.json` here. The website installs the export with its own sync
script, validating it against this repository's schema; it only displays what it is given.
The document carries the benchmark's own taxonomy: `platforms` is `tasks/platforms.json`
verbatim and there are no directions.

| flag | meaning |
|---|---|
| `--tasks` | task collection root (default `tasks/`) |
| `--history` | identity history to merge and write back (default `identity-history.json`; with `--allow-dirty` the default file is read but never written) |
| `--release-name` / `--release-version` | release block (defaults `Agentic Robotics Benchmark` / `v0.5`) |
| `--allow-dirty` | skip the clean-tree check — throwaway exports and tests only. The document is stamped `provenance.source_commit: <sha>-dirty` and `provenance.dirty: true`, and the canonical history file is never written (pass `--history <elsewhere>` for a throwaway copy) |
| `--out` | output path (2-space JSON, sorted keys, trailing newline) |

## Where each field comes from

- `task_id` (the engine's `org/name`, required, `grounded-intelligence-initiative/<slug>`),
  `slug` (the part after `/`; two task ids that share a slug are refused), `platform`
  (`[metadata].platform`, refused unless it is a key of `tasks/platforms.json`), `resources`,
  `timeouts`: `task.toml` via the engine's loader. `timeouts.setup` is the engine's fixed
  setup bound (1800 s; `task.toml` has no setup field), `agent` and `verify` are
  `[agent].timeout_sec` and `[verifier].timeout_sec`.
- `metric_name`, `metric_label`: `tests/anchor.json` key `metric` (the label is the metric
  name with underscores as spaces). The metric is the task's score, a number in [0, 1] where
  1 is a perfect result; the reward of a run is its value as measured.
- `metric_direction`: always `higher_is_better`. A `direction` in `tests/anchor.json` must
  say `higher` (or be left out); the export refuses anything else, a null included, as the
  kit refuses to grade a lower-is-better quantity. The field stays for readers of the
  document.
- `platforms` (top level): `tasks/platforms.json`, `[{key, label}]` in file order.
- `title`: first `# ` heading of `instruction.md`, else the title-cased slug.
- `anchor`, `anchor_full_at`, `anchor_source`, `anchor_image_identity`: `tests/anchor.json`
  keys `value`, `full_at`, `source`, `image_identity`: the task's review record of its
  reference solution. `anchor` is what the reference solution measured on the metric when
  the task was reviewed, in `(0, 1]`; `anchor_full_at` (in `(0, 1]`; `full_at` is required,
  as the domain lint requires it) is the fraction of it a later re-validation must still
  reach, so the benchmark's gate accepts the task at `anchor` x `anchor_full_at`. No score
  is computed from either. A `null` value is the authoring state and is passed through.
- `score_cap`: 1.0 for every task, the most a score can be (before 2026-12-03 it was the cap
  of a ratio to the reference solution, 1.5 by default). The field stays for readers of the
  document, and so does `release.aggregation_policy.score_cap`, 1.0 as well.
- `identities`: newest first; `[0]` is the loader's current pair (`spec_hash` of the
  `TaskSpec`, `content_digest` of the folder without the asset roots and `.ale-cache`), older
  entries come from the history file.
- `release.aggregation_policy.task_set`: every exported (active) slug. (Before the
  2026-11-03 move to the Harbor-based engine only the `base` variant was exported; the engine
  has no variants any more.)
- `provenance.engine`: `vendor/ale` commit, `ale-run` package version, and the
  `ale_verify` content hash the engine stamps into every `lock.json`.

## The identity history

`identity-history.json` is a flat, newest-first list of
`{"slug", "spec_hash", "content_digest", "since"}` records. It lives outside every task
folder on purpose: inside one it would feed the very digest it records. On each export, if
either hash of a task differs from its newest record, the new pair is prepended with
`since = generated_at`; a pair appears at most once (a revert drops the older duplicate so the
current identity is always `[0]`), and nothing else is removed automatically. When a change is
genuinely breaking (new grader semantics, a new metric), prune the stale records by hand so that
results recorded against the old task no longer match a registered identity. The file is
validated on load (a JSON list of objects with string `slug`, `spec_hash`, `content_digest`,
`since`, the hashes `sha256:<64 hex>` and `since` an ISO-8601 UTC timestamp, as the schema
requires); a typo made while pruning is reported as `error: ...`, not a traceback.

CI (`engine-lint` job) re-exports the tree into throwaway paths, validates the document against
`schemas/task-registry.schema.json`, and checks that every task the history knows has
`identities[0]` equal to its first committed record, so a tree that drifted from its registered
identity is caught before results are recorded against it. A slug the history does not know yet
is a new task arriving by pull request: CI prints a notice, and the maintainer's export after the
merge records it. `provenance.tasks_repo` is the `origin` remote's `owner/name`: export from a
clone whose `origin` is the canonical repository, not a fork.
