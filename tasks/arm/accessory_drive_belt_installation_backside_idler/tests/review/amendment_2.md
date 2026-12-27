# Amendment (corrections to the validation review, 2026-11-19; cell belt-station/0.3.2; registered before any evaluation on it)

Base: the package of cell 0.3.1 (amendment_1.md; frozen task_frozen_e7f7b589476e, manifest sha256
e7f7b589476ef41008fe34502628d67afe9b3123935b6915ec6500148ffb922d).
Registered on 2026-12-11, before the honest program, any probe, any baseline or the misroute probe has run on this
package's bytes on any engine (fresh, hidden or development). The geometric figures below were computed from
tests/beltcell/drive.py's own functions (`loop_path`, `joint_radius`, `_tangent`); the stop-key check below ran random
arm postures through the station's contact model (no program, no episode).

## What changes

1. **Protective stop (rules.py, shared with the accessory_drive_belt_installation package).** Between the two arms the
   pair of bodies is now unordered. A finger body carries a link mesh and box pads, and MuJoCo puts the box first in a
   box-mesh contact, so one press of a finger on the other arm (or pad on pad) could be split between the keys
   (finger, other) and (other, finger), each judged against 30 N on its own. A probe on this station (20000 random
   postures of both arms, mj_forward) found such a split in 169 of the 1540 postures with a contact between the arms.
   Against the world and the belt the key was already one-sided (the arm's body first); threshold (30 N), duration
   (3 ticks) and the pad rule are unchanged. The documents already said "between the same two bodies". Regression
   case: the repository test tests/test_accessory_drive_belt_installation_backside_idler_rules.py (fails on 0.3.1's
   rules.py, passes on this one).
2. **Documents (agent-visible).**
   - catalog.md: the four-pulley path C-ALT-I-WP of 1166.5 mm is its length at the belt's joint line (the circle
     through the chain's joint points), as describe() already said; at the middle line it is 1164.7 mm. The label read
     "middle line". The 37-50 mm slack is unchanged (it is against the joint line). The other "middle line" in
     catalog.md (the run-in ratio) is correct: tests/beltcell/episode.py uses r + t/2.
   - catalog.md, describe() (server.py) and describe_example.json: at the install stop (theta = -114 deg) the
     tensioner pulley's face stands 13.9 mm (its flanges 9.9 mm) clear of the back of the straight belt line from WP
     to C (T's centre 58.95 mm from the line of the belt's back, r + t; face radius 45 mm, flanges 4 mm higher). It
     read 13.5 / 9.5 mm, which matches no line of the belt (to the middle line: 16.2 / 12.2; to the rib face:
     18.4 / 14.4).
   - instruction.md: the route gate refuses exactly the listed file name endings (in any letter case); the words
     "no weight or data files" were wider than the check.
3. **Version.** CELL_VERSION belt-station/0.3.2 (describe() and describe_example.json), payload mirror re-synced,
   given_hashes.json recomputed.

No other byte of the cell, the grader, the hidden set or the honest program changes.

## Re-evaluation (the registered rule, applied again to this package)

The rule of tests/review/full_at_rule.md (registered 2026-11-12 18:33Z), applied once to this package exactly as in
amendment_1.md:

- the honest program: solution/honest/ (byte-identical to tests/review/honest/), unchanged from 0.3.1; its files'
  sha256 are recorded in tests/hidden/selection.json's amendment of this date;
- the engines: the same sealed fresh set, tests/review/fresh_seeds.json (16 seeds, sha256
  19f7d77e63b2529412bdf2afc96a1949180809c8dd978eba6578019184425da5), plus the 6 hidden engines: 22 engines, one
  single-episode verify per engine;
- where: in the task image (cold build of environment/, `tests/test.sh` as root, the program as `nobody` under the
  no-network filter, 1 CPU per episode) and, as a second record, on the development host (the cell in-process,
  software EGL rendering). The lower p of the two stands (rule 6).
- each engine's score and simulated time are compared with the 0.3.1 evaluation (amendment_1.md); a difference is
  explained before the result is used, and the new evaluation's result stands;
- if p < 0.85 the honest program goes back to development (public API only) and a new fresh set is drawn before the
  next evaluation.
