# docs/

The task form itself is documented next to the template, in
[`templates/README.md`](../templates/README.md) (the contract, file by file). The pages here
cover everything around it.

- [`architecture.md`](architecture.md) — how the engine runs a task (stages, stage
  isolation, the UID boundary), the artifact + verdict envelope, the scoring model (the
  reward is the task's metric as measured) and the record of the reference solution, and
  what the repository publishes (the task registry) in one diagram.
- [`security-model.md`](security-model.md) — the threat model, what stage isolation hides
  from the tested agent, and what a verdict can and cannot prove.
- [`contributing-a-task.md`](contributing-a-task.md) — the contributor's path in detail:
  template → local gate → difficulty test → a pull request; metric discipline (the metric
  is the score), the gate and how the reference solution is recorded, what the maintainers
  do. The short version is the repository's
  [`CONTRIBUTING.md`](../CONTRIBUTING.md); sign-up, roles and credit are in the project's
  contribution guidelines (linked from there).
- [`dual-mode-scoring.md`](dual-mode-scoring.md) — static tasks are scored on two items in one
  session: the program the agent leaves, graded offline, and one hidden graded episode it plays
  live; the rules (O1-O13, DM1-DM11), the files of a dual task, and the 28 tasks.
- [`task-assets.md`](task-assets.md) — large agent-visible files (photo sets, scans, meshes): the Hugging Face
  dataset they live in, named once in [`task-assets.toml`](../task-assets.toml); wiring a task, uploading, and
  redirecting every task to a renamed dataset or a mirror.
- [`unreleased-tasks.md`](unreleased-tasks.md) — a task that is not released into this repository yet: the marker
  it carries, the layout of its workspace, running the gate and the lint on it, the overlay tool, unreleased
  asset lists, and the cards of such tasks in [`tasks/held-out.toml`](../tasks/held-out.toml).
- [`evidence/`](evidence/) — real `ale validate` records and the isolation audit, made on the
  engine before the Harbor migration; [`evidence/README.md`](evidence/README.md) lists them
  and says what was re-checked in the code of the current engine on 2026-11-03.
- [`dev/`](dev/) — dated design records
  ([`dev/20260902-engine-run-submission.md`](dev/20260902-engine-run-submission.md) and
  [`dev/20260902-contribute-download-upload.md`](dev/20260902-contribute-download-upload.md);
  their 2026-10-15 notes say what is retired, their 2026-11-03 notes map the old task layout
  to the Harbor one);
  [`dev/registry-export.md`](dev/registry-export.md) documents `scripts/export_registry.py`.
  The pre-ALE task form and the pre-rebrand repositories are archived on GitHub
  (`ale-robotics-benchmark-private`, tag `legacy-harness-final`; `ale-robotics-benchmark`,
  tag `legacy-v0.5-final`).
