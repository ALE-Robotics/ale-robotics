# Amendment 2b (the benchmark's scoring rule of main d9a2c1f6; cell belt-station/0.3.2 unchanged; registered before any evaluation on these bytes)

Base: the bytes registered in amendment_2.md (cell 0.3.2). Registered on 2026-12-11, after the evaluation begun under
amendment_2.md had started in the task image and before any evaluation of the bytes below. That evaluation ran the
honest program on the 0.3.2 cell with the earlier kit; it is kept as a record (tests/review/oracle_record.md) but it is
not the one that sets the anchor: the evaluation below, on these bytes, is.

## Why

The repository's main moved from acc6d39 to d9a2c1f6 after amendment_2.md was written. Its pull request #261 ("Graders
score as measured") changed the grading kit: a task's reward is its own metric as measured, clamp(metric, 0, 1), no
longer the metric over the anchor's value and full_at; tests/anchor.json is the record of what the reference solution
measured (`value`) and of the share of it a later validation must reach (`full_at`; the review line is value x
full_at). CI requires every task's tests/robotics_grader/ to be byte-identical to shared/robotics_grader/.

## What changes

1. **tests/robotics_grader/** re-vendored from main d9a2c1f6 (byte-identical to shared/robotics_grader/: deadline.py and
   probe.py new; __init__, scoring, selftest, solver and stage changed; account.py and seeds.py unchanged).
2. **tests/verify.py** `write_verdict`: robotics_grader.measured_rewards (reward = belt_acceptance) in place of
   ratio_rewards (reward = belt_acceptance / value / full_at, capped); a direction other than "higher" is a task error.
   The per-engine scoring, the gates and every other line are unchanged.
3. **instruction.md**: "The reward you are judged on is `belt_acceptance` itself." (it said "relative to a hidden
   reference value").
4. **tests/anchor.json** (not a frozen file) is rewritten after the evaluation below with the new rule's wording.

The cell (tests/beltcell/), the givens, the hidden set and the honest program are byte-identical to amendment_2.md.

## Re-evaluation

As registered in amendment_2.md (the rule of tests/review/full_at_rule.md; the same 16 sealed fresh engines and the 6
hidden engines; one single-episode verify per engine in a cold-built task image, 1 CPU per episode, and the
development host as a second record; the lower p stands), run on these bytes. Under the new rule the anchor's `value`
is still the honest program's mean belt_acceptance on the hidden engines and `full_at` still floor_to_0.01(p - 1/16);
the review line is their product. With this package's honest program below 1.0 on the hidden engines (0.933 at 0.3.1),
`ale validate` reports `oracle_not_full` by design of the engine; the benchmark's gate (`ale-onboard --gate-only`)
decides against the review line.
