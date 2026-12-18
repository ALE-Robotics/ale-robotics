<!-- Thanks for contributing to the Agentic Robotics Benchmark. Keep what applies. -->

## What this pull request adds

One task folder at `tasks/<platform>/<name>/`, where `<name>` is the Task Name registered in
the project's sheet. One or two sentences on the robotics problem and the artifact the agent
has to leave in `/home/user/submission/`.

## Checklist

- [ ] The folder sits at `tasks/<platform>/<name>/`. `task.toml` has
      `name = "grounded-intelligence-initiative/<name>"` under `[task]`, with `<name>` the
      registered Task Name; `<platform>` equals `[metadata].platform`.
- [ ] The benchmark's gate answers `built` on the engine commit pinned at `vendor/ale`, run
      on the folder at that path (`uv run ale-onboard --gate-only tasks/<platform>/<name>
      --json`; it runs `ale lint` over `tasks/` and `templates/`, which hold the folder
      there, and `ale validate` on the folder). The `status` and `detail` of my run:

  ```
  built: verified: the untouched pass scored reward 0.0 and the reference solution scored reward ...
  ```

  (`ale validate` alone prints `FAIL` with `oracle_not_full` for a reference solution that
  measures below 0.995. That is expected; the gate's answer is what counts.)

- [ ] The metric is the task's score: a number in [0, 1] where 1 is a perfect result. The
      reward is that number as measured, and `instruction.md` says so, without comparing the
      agent's result with a reference solution's.
- [ ] I measured the difficulty with frontier models (`ale run`). Models, agent harness,
      budget and scores are below; the target is a score roughly below 0.5.

- [ ] `tests/anchor.json` records my reference solution: `value` is what it measured in my
      own run of the gate, never a published figure; `source` says where it came from;
      `full_at` (the fraction of `value` a re-validation must still reach) is sized from the
      spread of several runs.
- [ ] `tests/robotics_grader/` is the canonical copy from `shared/robotics_grader/`, unmodified.
- [ ] Nothing under `environment/setup/payload/` reads the anchor or `tests/`; the practice
      grader prints the raw metric only.
- [ ] No `__pycache__`, `.ale-cache`, `assets/` or large binaries in the folder. Large data is
      fetched by `environment/Dockerfile` at build time.
- [ ] `[metadata].platform` is one of the keys in `tasks/platforms.json` (a new platform needs a
      maintainer: say so below), and `tests/anchor.json` declares `metric`;
      the grader reports that metric under the same name (`metric_name=` in `tests/verify.py`).

## Frontier-model results

For each run: the task commit it ran on, model, harness, run budget and `reward` (the task's
metric as measured; `metrics.reward_exact` in the episode's `verification.json` is the
unrounded value).

## Notes for the maintainers

How long the oracle runs, GPU needs, licences of fetched assets, anything else a reviewer
should know before running the gate.
