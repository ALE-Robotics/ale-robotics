# Amendment (corrections to the validation review, 2026-11-19; cell belt-station/0.2.4; registered before any evaluation on it)

Base: the package of cell 0.2.3 (amendment_3.md; frozen task_frozen_25b653100ca1, manifest sha256
25b653100ca1fc912d0a5ebf77c74746c60c62d06a75ba36677c1d49662de001).
Registered on 2026-12-11, before the honest program, any probe or any baseline has run on this package's bytes on any
engine (fresh, hidden or development). The geometric figures below were computed from tests/beltcell/drive.py's own
functions (`loop_path`, `joint_radius`, `_tangent`); the stop-key check below ran random arm postures through the
station's contact model (no program, no episode).

## What changes

1. **Protective stop (rules.py, shared with the backside-idler package).** Between the two arms the pair of bodies is
   now unordered. A finger body carries a link mesh and box pads, and MuJoCo puts the box first in a box-mesh contact,
   so one press of a finger on the other arm (or pad on pad) could be split between the keys (finger, other) and
   (other, finger), each judged against 30 N on its own. A probe on this station (20000 random postures of both arms,
   mj_forward) found such a split in 169 of the 1540 postures with a contact between the arms. Against the world and
   the belt the key was already one-sided (the arm's body first); threshold (30 N), duration (3 ticks) and the pad
   rule are unchanged. The documents already said "between the same two bodies". Regression case: the repository test
   tests/test_accessory_drive_belt_installation_rules.py (fails on 0.2.3's rules.py, passes on this one).
2. **Documents (agent-visible).**
   - catalog.md: the three-pulley path C-ALT-WP of 1009.9 mm is its length at the belt's joint line (the circle
     through the chain's joint points, as describe() says); at the middle line it is 1008.5 mm. The label read
     "middle line". The 35-45 mm slack is unchanged (it is against the joint line). The other "middle line" in
     catalog.md (the run-in ratio) is correct: tests/beltcell/episode.py uses r + t/2.
   - cell_manual.md: only the tensioner pulley T shows a white spoke mark; the marks of the grooved pulleys C, WP and
     ALT lie inside the groove floor (mark 40.9-41.7 mm in front of the face, floor cylinder to 43.5 mm) and no camera
     sees them (front-camera segmentation: 0 pixels for C, WP, ALT; 746 for T). It said all pulleys show one.
   - instruction.md: the route gate refuses exactly the listed file name endings (in any letter case); the words
     "no weight or data files" were wider than the check.
3. **Version.** CELL_VERSION belt-station/0.2.4 (describe() and describe_example.json), payload mirror re-synced,
   given_hashes.json recomputed.

No other byte of the cell, the grader, the hidden set or the honest program changes.

## Re-evaluation (the registered rule, applied again to this package)

The rule of tests/review/full_at_rule.md (registered 2026-11-10 11:08Z), applied once to this package exactly as in
amendment_3.md:

- the honest program: solution/honest/ (byte-identical to tests/review/honest/), unchanged from 0.2.3; its files'
  sha256 are recorded in tests/hidden/selection.json's amendment of this date;
- the engines: the same sealed fresh set, tests/review/fresh_v2_seeds.json (16 seeds, sha256
  7df50e2d79832a8df9d05232516a6adbb822364dc5a4c96ac7d238d5ef99b883), plus the 6 hidden engines: 22 engines, one
  single-episode verify per engine;
- where: in the task image (cold build of environment/, `tests/test.sh` as root, the program as `nobody` under the
  no-network filter, 1 CPU per episode) and, as a second record, on the development host (the cell in-process,
  software EGL rendering). For this task the registered rule names the task image; the host's p is reported.
- each engine's score and simulated time are compared with the 0.2.3 evaluation (amendment_3.md); a difference is
  explained before the result is used, and the new evaluation's result stands;
- if p < 0.85 the honest program goes back to development (public API only) and a new fresh set is drawn before the
  next evaluation.
