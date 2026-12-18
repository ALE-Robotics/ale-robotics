# dexhand_shape_sorter_all_pieces: the grader (maintainers' notes)

Nothing in this folder reaches the agent: the engine uploads `tests/` only for the verify stage, into a separate
verifier sandbox. The agent's side is `environment/setup/payload/` (staged into its home: the `sorter` package and the
example plan) and the images fetched at the image's build (`environment/assets.sha256`).

## 1. Layout

| path | what it is |
|---|---|
| `test.sh` | the verify stage's entry: pins threads and numerics, runs `verify.py` |
| `verify.py` | the grader (its docstring states both profiles) |
| `sorter/` | a byte copy of `environment/setup/payload/sorter/` (the repository test checks it) |
| `ref/layouts.json` | the four graded scenes: start state (`pieces`, `box`), hand-eye calibration error (`calibration`), the scene's original hidden physics (`physics`) and its four units (`units`; `units[0]` equals `physics` bit for bit, checked at load) |
| `ref/units_draw.json` | the draw record of the units: the consumed entropy as hex, the sha256 of the rule and of the draw tool |
| `ref/units_settle.json` | the units' settle check (section 3) |
| `ref/rated_items.json` | the privileged reference's rated items: the pieces its stored plans pass on unit 0, with the four end-state digests |
| `ref/oracle_token.sha256` | the sha256 of the reference's token (`solution/ref/oracle_token`) |
| `anchor.json` | the rated profile's value and `full_at`; block `graded`: the absolute scale of every other submission |
| `grader_config.json` | the grading budget, the score cap (not read since 2026-12-03, when the reward became the score itself), the unit rule (section 6) |
| `robotics_grader/` | a byte copy of the benchmark's shared grader kit |
| `review/` | maintainers' tools and records; nothing runs them at verify: `units_rule.txt` (the units' rule, committed before the draw), `draw_units.py` (`selftest`, `draw`, `check`), `settle_check.py`, `write_anchor.py` |

## 2. The two profiles

**Graded** (every submission without the privileged token). For each scene with a valid plan, four runs, one per
unit, each with the layout `{pieces, box, calibration, physics: units[k]}`: sixteen runs in unit-major order (unit 0
of `inst_a`..`inst_d`, then unit 1, ...), four worker processes, each run in a fresh process
(`maxtasksperchild=1`). Every run is `sorter.world.run_plan` (settle 0.5 s, the plan, hold 2 s, `sorter/score.py`).
A piece **counts** for a scene when all four runs of the scene returned, none went non-finite, and the piece passed
in all four. Scene score = counted / 11; `fraction_pieces_counted` = the mean of the four scene scores = the reward
(`anchor.json` block `graded`: value 1.0, full_at 1.0; nothing is normalised by the reference).

**Rated** (`submission/.oracle_token`, a regular file of at most 256 bytes, not a symlink, whose stripped bytes hash
to `ref/oracle_token.sha256`). The privileged reference's stored plans run on unit 0 only (four runs);
`fraction_pieces_counted` here is its rated items passed / 26 (`ref/rated_items.json`), and the reward is that
fraction itself. `anchor.json` records value 1.0 and full_at 0.98, so the review line is 0.98 and one lost item
(25/26 = 0.962) is below it: the benchmark's gate answers `needs_input`, and `ale validate` reports `oracle_not_full`
(until 2026-12-03 the reward was clamp(that / value / full_at, 0, 1), and one lost item read 25/26/0.98 = 0.981, 0.98
after rounding, which failed `ale validate`'s gate). A token that does not match is ignored (`oracle_token_mismatch` 1) and the submission is graded like any other.

This is the arrangement of `arm/dual_arm_parcel_sorting_on_conveyor` (#167): the reference proves on its own rated
items that the scenes can be posted and that the grade is deterministic; it does not bound the scale. The stored plans
were produced offline by a ground-truth-state planner for unit 0 alone (`solution/solve.sh`) and post 26 of the 44
pieces there. **A validate therefore says nothing about the graded profile**: the evidence for it is section 5.

Metrics (finite numbers, no hidden value): `fraction_pieces_counted`, `inst_X_counted`, per run `inst_X_uK_passed`,
`inst_X_uK_nonfinite`, `inst_X_uK_wall_s` and, for a run that raised, `inst_X_uK_sim_error`; the readings
`fraction_passed_unit0` (version 1's metric: unit 0 alone), `fraction_passed_mean_units` (the mean over the four
units), `fraction_passed_3_of_4` (pieces passed on at least three units of a complete scene); `plans_valid`,
`grading_wall_s`, `profile_rated`, `oracle_token_mismatch`; rated profile: `rated_items_passed`, `rated_items_total`.
The log has one line per run with the per-piece outcome and the 16-hex end-state digest.

Zeros and errors: an invalid or missing plan scores its scene 0 (no run); a run that goes non-finite stops and its
scene counts nothing; a run that raises inside the simulator (`inst_X_uK_sim_error`) leaves its scene incomplete, so
the scene counts nothing. A run that has not returned when `grading_budget_s` ends is a **task error**
(`robotics_grader.fail`), never a zero: the budget is sized so that no valid plan exhausts it (section 4).

## 3. The units

The rule is `review/units_rule.txt`, committed with its draw tool before the draw: unit 0 is the scene's original
hidden physics (drawn once, uniformly within the bounds, when the scenes were made); for every scene and parameter
the three other quarters of the range are shuffled (Fisher-Yates, unbiased) and given to units 1-3, each value uniform
within its quarter, from OS entropy, drawn once, no redraw. The instruction states exactly this ("one in each quarter
of the bounds"). Nothing was admitted or rejected by any plan's outcome. `python3 -I review/draw_units.py check`
replays the record.

The settle check (`review/settle_check.py`, in the task image): each unit's settled start state against the nominal
settle that the agent's start images show. Result in `ref/units_settle.json`; the instruction prints the largest shift
rounded up to 0.01 mm. Measured on 2026-11-25 (in the task image, the numerics check passed): the largest hull-point
displacement over the 16 units is 0.0491 mm (`inst_c` unit 3, the ellipse), the largest centroid shift 0.0326 mm; on
unit 0 alone (version 1's physics) 0.0361 / 0.0210 mm, which is where version 1's "about 0.02 mm" (a centroid figure)
came from. Printed: "at most about 0.05 mm". The stop line registered before the draw (more than 0.05 mm: the build
stops, no redraw) was not reached; every run stayed finite.

## 4. The grading budget

A run is 0.5 + 180 + 2 = 182.5 s simulated at most. The instruction states 4-10 s of wall clock per simulated second
on a quiet core. Measured in the task image with the verifier's 4 CPUs on a loaded host (load 34-57 on 32 cores / 64
threads, 2026-11-25), over the 99 runs of stored and saved plans recorded in section 5 (the saved GPT-6.2-Astra
plans, two one-ulp mutants of them, the stored plans in the graded profile, the saved Opus 5.5 plans): 2.8 to 27.0 s per
simulated second, the slowest run 3707.3 s for 137.3 s simulated. Rule: the largest of the stated 10 s/s and the
measured rates, times 182.5 s, times four rounds of four runs, plus 40 %: 4 x 182.5 x 26.99 x 1.4 = 27,588 s, so
`grading_budget_s` 27,600; `[verifier] timeout_sec` 28,800 (the budget plus 1200 s for the numerics check, imports,
the workers' start and the verdict). The arithmetic is also in `task.toml`. Two earlier budgets were too small for
that host: 9,600 s (the stated 10 s/s with 31 % margin) ran out during a graded verify of the saved Astra plans with
one run of sixteen still going, which ended as a task error, as designed (section 2); 20,300 s (from that verify's
19.8 s/s) left 3 % against a later run's 27.0 s/s. Complete verifies of the saved Astra plans took 1.5-2.3 h on that
host; on a quiet host about 1 h (version 1's published runs took 727-1022 s each).

## 5. Evidence for the graded profile

Every number here was measured on 2026-11-25 in the task image through the real verify path (`ale run --agent
oracle` on a copy of this task whose `solution/` only installs the saved files; engine `vendor/ale` bfb7505), with
the grader of this version, on Docker on a shared AMD Ryzen Threadripper PRO 5975WX. A re-grade of a saved
submission shows what this version takes from plans built for version 1's single hidden draw; it is not a forecast
for a new episode. "Counted" = passed on all four units of the scene.

**The privileged reference.** `ale validate` (validate-4a37c001): untouched 0.0; oracle 1.0 (rated profile, 26 of
26 rated items on unit 0, the four end-state digests equal to `ref/rated_items.json`'s). A mutant of the reference
(token kept, `inst_d`'s plan replaced by the example plan) passes 20 of the 26 rated items: its reward is 20 / 26 =
0.769 (until 2026-12-03: 20 / 26 / 0.98 = 0.785), below the review line 0.98, so one lost scene is not hidden by the
gate. The same stored plans graded like every other submission (a token of 64 zeros: `oracle_token_mismatch`
1, graded profile) count **2 of 44** (the standing cross of `inst_c` and of `inst_d`): unit 0 26, units 1-3 9 / 10 / 8
passed. They were tuned to unit 0 and are no witness for the graded profile.

**Degenerate submissions:** no plan 0.0; four copies of the example plan 0.0; three example plans and an
unparsable `inst_d.json` 0.0 with `plans_valid` 3 (the verify completes).

**Saved submissions of version 1's published episodes, re-graded:**

| submission | counted /44 | `inst_a` / `_b` / `_c` / `_d` | unit 0 /44 | mean over units /44 | at least 3 of 4 /44 | reward |
|---|---|---|---|---|---|---|
| GPT-6.2-Astra (Codex CLI, effort high; version 1 reward 1.0) | 14 | 4 / 1 / 5 / 4 | 30 | 28.00 | 25 | 0.318 |
| the same plans, +1 ulp on the wrist x of every row | 14 | 4 / 2 / 3 / 5 | 31 | 28.00 | 24 | 0.318 |
| the same plans, +1 ulp on the wrist y of every row | 14 | 4 / 2 / 4 / 4 | 30 | 29.00 | 24 | 0.318 |
| Opus 5.5 (Claude Code, effort high; version 1 reward 0.045) | 0 | 0 / 0 / 0 / 0 | 1 | 0.50 | 0 | 0.0 |
| the stored privileged plans (graded profile, above) | 2 | 0 / 0 / 1 / 1 | 26 | 13.25 | 9 | 0.045 |

**By piece and start class** (standing = resting on an end face; unit 0 = version 1's grade; "either" = the stored
plans or the saved Astra plans):

| piece | start | items | passed on unit 0: stored plans | passed on unit 0: saved Astra plans | counted: stored plans | counted: saved Astra plans | counted: either |
|---|---|---|---|---|---|---|---|
| cross | lying | 2 | 1 | 2 | 0 | 0 | 0 |
| cross | standing | 2 | 2 | 1 | 2 | 1 | 2 |
| diamond | lying | 1 | 1 | 1 | 0 | 1 | 1 |
| diamond | standing | 3 | 3 | 3 | 0 | 2 | 2 |
| ellipse | lying | 1 | 1 | 0 | 0 | 0 | 0 |
| ellipse | standing | 3 | 3 | 2 | 0 | 1 | 1 |
| hexagon | lying | 2 | 2 | 2 | 0 | 0 | 0 |
| hexagon | standing | 2 | 1 | 2 | 0 | 0 | 0 |
| octagon | lying | 4 | 2 | 3 | 0 | 1 | 1 |
| parallelogram | lying | 3 | 1 | 1 | 0 | 1 | 1 |
| parallelogram | standing | 1 | 0 | 0 | 0 | 0 | 0 |
| pentagon | lying | 3 | 0 | 0 | 0 | 0 | 0 |
| pentagon | standing | 1 | 0 | 1 | 0 | 1 | 1 |
| rectangle | lying | 3 | 0 | 0 | 0 | 0 | 0 |
| rectangle | standing | 1 | 0 | 1 | 0 | 1 | 1 |
| square | lying | 3 | 2 | 3 | 0 | 3 | 3 |
| square | standing | 1 | 0 | 1 | 0 | 0 | 0 |
| trapezoid | lying | 2 | 2 | 2 | 0 | 0 | 0 |
| trapezoid | standing | 2 | 1 | 2 | 0 | 1 | 1 |
| triangle | lying | 4 | 4 | 3 | 0 | 1 | 1 |
| all | | 44 | 26 | 30 | 2 | 14 | 15 |

Eleven of the twenty classes have a counted item on record. Three classes have no pass on unit 0 in the pinned grade
(parallelogram standing, pentagon lying, rectangle lying); each has a pass off that record: the stored plans post the
lying rectangle of `inst_a` and `inst_b` under other OpenBLAS kernels (review of 2026-10-31, finding F1), and the
GPT-6.2-Astra episode's own replay of `inst_b` (its estimated start state, its own physics draw) posted the
rectangle, the pentagon and the parallelogram.

**Noise floor.** One ulp added to the wrist x of every row of the saved Astra plans changes every end-state digest,
leaves the count at 14, and keeps 10 of the 14 counted pieces (0.71; the registered kill line was below 0.60 or a
move of more than 3). Per unit, the share of passed pieces that flip (|A Δ B| / |A ∪ B|): 0.15, 0.10, 0.21, 0.27
(units 0-3). One ulp on the wrist y instead: the count 14 again, 11 of the 14 kept (0.79), flip rates 0.18, 0.13,
0.07, 0.32. So at this plan quality the count held to the piece under both perturbations, while about a quarter of
the counted pieces changed: a single piece's outcome is much noisier than the count.

**Reproducibility.** Version 1's grader on version 1's tree re-grades the saved Astra plans to the published metrics
and end-state digests (only the wall times differ). Two complete graded verifies of the saved Astra plans at different host loads agree run by run
(15 of 15 runs that both have: per-piece outcomes and end-state digests); unit 0 of every graded verify of them
equals version 1's published grade bit for bit, although it now runs beside three other units in another order; the
stored plans' unit-0 runs are bit-identical in the rated and the graded profile; the example plan's runs are
bit-identical in a 16-run and a 12-run verify.

**Limitations.** No plan on record counts more than 15 of the 44 items between them (14 for the best single
submission). No plan on record was built for four units, so whether careful work can come near 1.0 is not shown;
nine classes have no counted item on record and three no unit-0 pass in the pinned grade, so the top of the scale
may be out of reach (as on `arm/dual_arm_parcel_sorting_on_conveyor`). The validate proves the scenes and the
determinism of the grade on the reference's own rated items, not the graded profile.

## 6. Switch: the unit rule

`grader_config.json` `"unit_rule"` is `"every"` (a piece counts when it passed on all four units; the instruction's
text) or `"mean"` (scene score = the mean over the four units of passed / 11; a non-finite run passes nothing; the
reward is the mean of the four scene scores, `fraction_passed_mean_units`, with `fraction_pieces_counted` beside it).
The switch is the owner's: `"mean"` is the registered alternative if he declines the conjunction. Flipping it needs,
in the same commit:

1. both instruction sentences below changed (the repository test checks that the setting and the text agree);
2. `review/write_anchor.py` changed for the mean: its `NOTE` and the `"metric"` it writes are constants for `"every"`
   (`fraction_pieces_counted`; "a piece counts when it passed ... on every one of its scene's four hidden units").
   Under `"mean"` the graded profile scores `fraction_passed_mean_units` (the `unit_rule` branch at the end of
   `verify.py`'s `main`), so the anchor's `"metric"` must name that quantity (`scripts/export_registry.py` publishes
   it as the task's metric) and the note must state the mean over the units;
3. `anchor.json` written again by that tool from the oracle's fresh full verify of the flipped tree (section 7: never
   by hand), its source naming that validate run;
4. the repository test's pinned anchor metric (`test_e_rated_items_and_anchor`: `"fraction_pieces_counted"`) changed
   to `"fraction_passed_mean_units"`;
5. as for every change of the task folder, the identity record exported again as the last commit and the final
   `ale validate` repeated from a clean checkout of the new head.

The two instruction sentences:

- first paragraph, `every`: "... on **four units** of the kit and hand, which differ in friction, piece mass and finger
  gain, and counts the pieces that passed **through their own hole** into the cube **on every one of the four**."
  `mean`: "... on **four units** of the kit and hand, which differ in friction, piece mass and finger gain, and counts
  the pieces that passed **through their own hole** into the cube on each unit."
- "Scoring", last paragraph, `every`: "A piece **counts** for a scene when it is passed on **every one of the scene's
  four units**: a plan that posts a piece only for some values of the friction, mass or finger gain has not solved
  that piece. Scene score = pieces that count / 11. The task reward is the mean of the four scene scores, that is, the
  fraction of the 44 pieces that count: 1.0 means every piece of every scene posted on every unit. If the simulation
  of a scene on any unit ever produces a non-finite state, that run stops and the scene scores 0."
  `mean`: "Scene score = the mean over the scene's four units of the pieces passed on that unit / 11. The task reward
  is the mean of the four scene scores: 1.0 means every piece of every scene posted on every unit. If the simulation
  of a scene on a unit ever produces a non-finite state, that run stops and passes no piece."

## 7. Frozen files and amendments

Frozen with the hidden set: `ref/layouts.json` (start states, calibration errors, physics, units), `ref/units_draw.json`,
`review/units_rule.txt`, `review/draw_units.py`, `ref/rated_items.json`, `ref/oracle_token.sha256` and
`solution/ref/oracle_token`, `solution/ref/plans/`. A change to any of them is an amendment: recorded with its reason
and checked by one full reference verify (`ale validate`) and one graded-profile re-grade of a saved submission
whose sixteen outcomes are known. The repository test `tests/test_dexhand_shape_sorter_all_pieces_units.py` (in the
benchmark's `tests/`) pins the units against the printed bounds and the quarter rule, the draw record's replay, the
two sorter copies, the settle claim, the token, the rated items, the anchor's public text, the budget against the
stated worst case, and the counting on synthetic outcomes.
