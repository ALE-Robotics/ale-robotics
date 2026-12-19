# Amendment (validation review of 2026-11-18; cell belt-station/0.3.1; registered before any evaluation on it)

Base: the package of pull request #78 (06b5e05, frozen task_frozen_40cf1154c814, cell 0.3.0).
Registered on 2026-11-19, after a development check on development seeds only (none of the fresh or hidden engines
below), before the honest program has run on any engine of the evaluation below under this package.

## What changes

1. **Protective stop (rules.py, the one grading change).** The load between two bodies is the sum of the normal forces
   of all their contact points in a tick (it was the largest single point). Threshold (30 N), duration (3 ticks) and
   the pad exception (pads count only against the other arm) are unchanged. Regression cases: the repository test
   tests/test_accessory_drive_belt_installation_backside_idler_rules.py.
2. **Documents.** instruction.md: the complete refused-module and refused-call sets of the import audit; the re-run
   wording as verify.py behaves; the program's exact environment; a session stopped at 6 h is graded on what the
   submission folder holds. cell_manual.md / describe(): grip arming (more than 2 mm below the current width, or 1 mm
   or less); the summed stop load and the pad rule; the held-part
   contact exclusion covers the whole holding arm; the belt does not collide with itself; the face plate, block and
   pallet extents. catalog.md
   / describe(): the episode-time bearings (crank holding friction 5 N m; 0.01 N m on the free pulleys).
   - catalog.md (and describe()["tensioner"]["spring"]): the spring equation for this drive is preload + rate x
     (closed stop - theta) (the arm opens clockwise); it read (theta - closed stop), a drive-A leftover.
3. **Program numerics.** cellkit.runner.child_env gives the program OPENBLAS_CORETYPE=Haswell and
   NPY_DISABLE_CPU_FEATURES="X86_V4 AVX512_ICL AVX512_SPR", the values tests/test.sh sets for the grader; verify.py
   refuses to run if the two differ.
4. **Hardening.** No `nobody` account is the grader's task error (no fallback to the agent account); prlimit,
   runuser, ipcrm and rm are started by absolute paths from the system PATH; root's PATH directories are reclaimed
   and the agent account cleared by the kit before the first program runs; belt_acceptance must be finite.
   tests/robotics_grader/ re-vendored from main (acc6d39).
5. **Hidden set: 6 engines (was 4).** The first 6 kept candidates of the same draw of 8, by the same start-state rule
   (`select_set.py amend --n-keep 6`); the 4 earlier hidden engines stay the first 4. No program has been run on
   candidates beyond the first 4. grader_config episodes 6; task.toml [verifier] timeout_sec 36000 (6 episodes + one
   re-run at the bounds, ~30 % margin).

## Re-evaluation (the registered rule, applied again to this package)

The rule of tests/review/full_at_rule.md (registered 2026-11-12 18:33Z): one evaluation; p = engines at 1.0 / engines evaluated; if p >= 0.85, full_at = floor_to_0.01(p - 1/16), the anchor value = the honest program's mean on the hidden engines; else back to development; repeated in the task image before freezing, the lower p stands (rule 6), applied once to this package:

- the honest program: solution/honest/ (byte-identical to tests/review/honest/), unchanged from 0.3.0; its files'
  sha256 are recorded in tests/hidden/selection.json's amendment of this date;
- the engines: the same sealed fresh set, tests/review/fresh_seeds.json (16 seeds, sha256 19f7d77e63b2529412bdf2afc96a1949180809c8dd978eba6578019184425da5), plus the 6 hidden engines: 22 engines, one single-episode verify
  per engine;
- where: in the task image (cold build of environment/, `tests/test.sh` as root, the program as `nobody` under the
  no-network filter, 1 CPU per episode) and, as a second record, on the development host (the cell in-process, software
  EGL rendering). The lower p of the two stands (rule 6).
- if p < 0.85 the honest program goes back to development (public API only) and a new fresh set is drawn before the
  next evaluation.
