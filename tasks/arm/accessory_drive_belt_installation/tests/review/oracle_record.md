# The oracle's record (grader-side; maintainers' evidence for full_at)

The oracle is `solution/honest/` (byte-identical to `tests/review/honest/`): a program that uses only the public API,
the given documents and the given Panda model. Every number below is a single attempt per engine; no engine was
re-run to improve a count. "Version" names the oracle by the hidden-set registration that recorded it
(`tests/hidden/selection.json`).

## Out-of-sample record by version

| oracle version | engines | accepted | where |
|---|---|---|---|
| 2026-11-10 09:18Z (first honest program) | fresh set v1 (12 engines drawn before its evaluation) | 10 / 12 | task image, single-episode verifies |
| 2026-11-10 09:18Z | the 4 hidden engines | 4 / 4 | same |
| **2026-11-10 16:14Z (the shipped oracle)** | development seeds 149-180 (never used in its development; in-process cell, same physics and sensor model) | **29 / 32 = 0.906** | contributor's workstation, one CPU per engine |
| **16:14Z (shipped)** | **fresh set v2: 16 engines (`fresh_v2_seeds.json`, sha256 7df50e2d...b883, drawn 2026-11-10 09:32:51Z, before the rule)** | **16 / 16** | task image, single-episode verifies (the full_at evaluation) |
| **16:14Z (shipped)** | **the 4 hidden engines** | **4 / 4** | same evaluation |
| 16:14Z (shipped) | the 4 hidden engines, `ale validate` x 2 (validate runs 3c76f381, 4e8b21c7) | reward 1.0, 1.0 | the engine's own validate |
| 16:14Z (shipped) | the same 20 engines (fresh v2 + hidden) re-graded on the final package (cell 0.2.2, amendments 1-2b) | 20 / 20, every engine's simulated time identical to the full_at evaluation | task image, single-episode verifies |
| 16:14Z (shipped) | the 4 hidden engines, `ale validate` x 2 on the final package (validate runs 23705e85, c04ee71a) | reward 1.0, 1.0 | the engine's own validate |

Pooled over the shipped version's unseen engines: 49 / 52 = 0.94. Earlier development versions on further unseen
development seeds (each batch new, each version different): 28/32, 27/32, 28/32 (0.86-0.88).

full_at follows the rule registered before the evaluation (`full_at_rule.md`): p = 20/20 on fresh v2 + hidden gives
full_at = floor_to_0.01(1 - 1/16) = 0.93. At the shipped version's measured unseen rate of about 0.91-0.94, a 20/20 run
had a probability of roughly 0.14-0.29: the rule's 1/16 allowance is what keeps full_at below 1.0. On 4 engines a
program at the oracle's level scores 1.0 with 4/4, and 3/4 gives a reward of 0.75 / 0.93 = 0.81.

## The shipped oracle's failures on unseen engines (development seeds 149-180)

| seed | what happened |
|---|---|
| 151 | the C step left the loop's bottom deep after its retakes; the last span then lay off the drive's right side and the span set before the return found no belt at z 0.16 (program error, safe end; score 0) |
| 158 | the span set before the return pulled the held span to 24.5 N (taut); in the guided return the belt came off C, ALT and WP and fell (damage) |
| 179 | the third C take dropped the loop's bottom below C (lowest point z -0.034 m); the program stopped (safe end; score 0) |

Failure classes seen in earlier versions: the C retake leaving the bottom in front of C; the left hand letting go in
the return under rising load (belt off); arm-to-arm clearance on a joint transit; a belt grip judged missed at a
2.38 mm closing width.

## Per-engine results of the full_at evaluation (cell 0.2.1, task image, one CPU per engine)

| engine seed | set | belt_acceptance | simulated s | episode wall s | frames |
|---|---|---|---|---|---|
| 7001416511751741712 | fresh v2 | 1.0 | 868 | 809 | 44 |
| 5619918603710544512 | fresh v2 | 1.0 | 691 | 673 | 44 |
| 6365081185696590101 | fresh v2 | 1.0 | 440 | 369 | 26 |
| 7207704597274426006 | fresh v2 | 1.0 | 677 | 650 | 44 |
| 1373904542696983033 | fresh v2 | 1.0 | 451 | 442 | 32 |
| 1169210542203514312 | fresh v2 | 1.0 | 839 | 758 | 52 |
| 1694044155420608538 | fresh v2 | 1.0 | 440 | 381 | 26 |
| 1429760602571962615 | fresh v2 | 1.0 | 818 | 731 | 44 |
| 618960965062833123 | fresh v2 | 1.0 | 472 | 377 | 30 |
| 8823538061013385858 | fresh v2 | 1.0 | 871 | 812 | 44 |
| 2644449267144930108 | fresh v2 | 1.0 | 593 | 517 | 36 |
| 4222753323446286472 | fresh v2 | 1.0 | 924 | 731 | 47 |
| 1441751303446464541 | fresh v2 | 1.0 | 792 | 716 | 44 |
| 7410585534573944865 | fresh v2 | 1.0 | 490 | 414 | 26 |
| 3253352991761677769 | fresh v2 | 1.0 | 460 | 389 | 30 |
| 1952952379411512801 | fresh v2 | 1.0 | 593 | 508 | 36 |
| 8326556230279516505 | hidden | 1.0 | 486 | 407 | 26 |
| 5445062517772755066 | hidden | 1.0 | 855 | 654 | 44 |
| 1548452981879765867 | hidden | 1.0 | 439 | 365 | 26 |
| 4451312637613931692 | hidden | 1.0 | 866 | 631 | 44 |


## Re-evaluation on cell 0.2.3 (validation review of 2026-11-18; `amendment_3.md`)

Registered before the evaluation (`amendment_3.md`, sha256 77899e2b...; frozen hashes in `tests/hidden/selection.json`,
amendment 2026-11-19T17:35:10Z). The oracle is unchanged (the 16:14Z version). What changed under it: the protective
stop sums the normal forces per body pair, the program's numerics pin, the documents, and the hidden set (6 engines:
the first 6 kept candidates of the same draw). Evaluated 2026-11-19 from 17:36Z: one single-episode verify per engine in
the task image (cold build of `environment/`, belt-station:r3k), one CPU per episode, the same sealed fresh set v2 (16)
plus the 6 hidden engines (h1-h4 are the earlier hidden engines); as a second record the same 22 engines on the
development host (in-process cell, software EGL).

| engine | seed | image: belt_acceptance | simulated s | episode wall s (1 CPU) | host: score | host simulated s |
|---|---|---|---|---|---|---|
| f00 | 7001416511751741712 | 1.0 | 868.3 | 869 | 1.0 | 868.3 |
| f01 | 5619918603710544512 | 1.0 | 691.3 | 728 | 1.0 | 691.3 |
| f02 | 6365081185696590101 | 1.0 | 440.5 | 413 | 1.0 | 440.7 |
| f03 | 7207704597274426006 | 1.0 | 677.0 | 726 | 1.0 | 677.0 |
| f04 | 1373904542696983033 | 1.0 | 451.0 | 473 | 1.0 | 451.0 |
| f05 | 1169210542203514312 | 1.0 | 838.6 | 820 | 1.0 | 838.6 |
| f06 | 1694044155420608538 | 1.0 | 439.9 | 412 | 1.0 | 439.9 |
| f07 | 1429760602571962615 | 1.0 | 817.7 | 794 | 1.0 | 817.7 |
| f08 | 618960965062833123 | 1.0 | 471.6 | 257 | 1.0 | 471.6 |
| f09 | 8823538061013385858 | 1.0 | 870.7 | 529 | 1.0 | 809.5 |
| f10 | 2644449267144930108 | 1.0 | 593.2 | 342 | 1.0 | 593.2 |
| f11 | 4222753323446286472 | 1.0 | 923.9 | 537 | 1.0 | 923.8 |
| f12 | 1441751303446464541 | 1.0 | 792.0 | 465 | 1.0 | 792.0 |
| f13 | 7410585534573944865 | 1.0 | 489.7 | 277 | 1.0 | 489.6 |
| f14 | 3253352991761677769 | 1.0 | 460.2 | 426 | 1.0 | 460.2 |
| f15 | 1952952379411512801 | 1.0 | 593.4 | 556 | 1.0 | 593.4 |
| h1 | 8326556230279516505 | 1.0 | 486.2 | 457 | 1.0 | 486.2 |
| h2 | 5445062517772755066 | 1.0 | 854.7 | 502 | 1.0 | 854.7 |
| h3 | 1548452981879765867 | 1.0 | 438.7 | 236 | 1.0 | 438.7 |
| h4 | 4451312637613931692 | 1.0 | 865.6 | 514 | 1.0 | 865.6 |
| h5 | 1363577215788947150 | 1.0 | 858.9 | 711 | 1.0 | 858.7 |
| h6 | 917431454179307442 | 1.0 | 765.0 | 752 | 1.0 | 765.0 |

Task image: p = 22/22 -> **full_at = floor_to_0.01(1 - 1/16) = 0.93**, anchor value 1.0 (the 6 hidden engines). The
development host also gave 22/22; 21 of the 22 simulated times are identical in the two environments. No episode came
near the stop threshold: the largest per-pair load (sum over contact points) over these 22 host episodes was 13.6 N,
and 10.8 N over 24 development engines; neither the summed nor the old largest-point rule would have stopped any of
them.

## Re-evaluation on cell 0.2.4 (corrections of 2026-11-19 and main's scoring rule; `amendment_4.md`, `amendment_4b.md`)

Registered before the evaluation (`amendment_4.md`, sha256 1252a63c..., 2026-12-11T05:38:39Z; `amendment_4b.md`, sha256
d5528631..., 05:49:13Z; frozen hashes in `tests/hidden/selection.json`, amendments 05:38:52Z and 05:49:23Z). The oracle
is unchanged. What changed under it: between the two arms the protective stop's pair of bodies is unordered; document
corrections (the 1009.9 mm path's label, the spoke marks, the route gate's wording, the reward sentence); the kit
re-vendored from main d9a2c1f6 and `verify.py` reporting through `measured_rewards` (reward = belt_acceptance).
An evaluation of the amendment_4 bytes (the earlier kit) had started at 05:41:34Z; it was stopped from taking new
engines at 05:49:08Z when main's kit change was found, and its 18 finished engines (all 1.0, simulated times identical
to the 0.2.3 evaluation) are a record only. The evaluation that sets the anchor ran on the amendment_4b bytes on
2026-12-11 from 05:58:07Z: one single-episode verify per engine in the task image (cold build of `environment/`,
belt-station:r4k, one CPU per episode, one thread per physical core), the same sealed fresh set v2 (16) plus the 6 hidden
engines; then, as a second record, the same 22 engines on the development host (in-process cell, software EGL),
06:14:41Z-06:30:53Z.

| engine | seed | image: belt_acceptance | simulated s | episode wall s (1 CPU) | host: score | host simulated s |
|---|---|---|---|---|---|---|
| f00 | 7001416511751741712 | 1.0 | 868.3 | 495 | 1.0 | 868.3 |
| f01 | 5619918603710544512 | 1.0 | 691.3 | 408 | 1.0 | 691.3 |
| f02 | 6365081185696590101 | 1.0 | 440.5 | 234 | 1.0 | 440.7 |
| f03 | 7207704597274426006 | 1.0 | 677.0 | 406 | 1.0 | 677.0 |
| f04 | 1373904542696983033 | 1.0 | 451.0 | 269 | 1.0 | 451.0 |
| f05 | 1169210542203514312 | 1.0 | 838.6 | 478 | 1.0 | 838.6 |
| f06 | 1694044155420608538 | 1.0 | 439.9 | 231 | 1.0 | 439.9 |
| f07 | 1429760602571962615 | 1.0 | 817.7 | 464 | 1.0 | 817.7 |
| f08 | 618960965062833123 | 1.0 | 471.6 | 243 | 1.0 | 471.6 |
| f09 | 8823538061013385858 | 1.0 | 870.7 | 507 | 1.0 | 809.5 |
| f10 | 2644449267144930108 | 1.0 | 593.2 | 327 | 1.0 | 593.2 |
| f11 | 4222753323446286472 | 1.0 | 923.9 | 505 | 1.0 | 923.8 |
| f12 | 1441751303446464541 | 1.0 | 792.0 | 444 | 1.0 | 792.0 |
| f13 | 7410585534573944865 | 1.0 | 489.7 | 264 | 1.0 | 489.6 |
| f14 | 3253352991761677769 | 1.0 | 460.2 | 246 | 1.0 | 460.2 |
| f15 | 1952952379411512801 | 1.0 | 593.4 | 319 | 1.0 | 593.4 |
| h1 | 8326556230279516505 | 1.0 | 486.2 | 260 | 1.0 | 486.2 |
| h2 | 5445062517772755066 | 1.0 | 854.7 | 479 | 1.0 | 854.7 |
| h3 | 1548452981879765867 | 1.0 | 438.7 | 227 | 1.0 | 438.7 |
| h4 | 4451312637613931692 | 1.0 | 865.6 | 497 | 1.0 | 865.6 |
| h5 | 1363577215788947150 | 1.0 | 858.9 | 461 | 1.0 | 858.7 |
| h6 | 917431454179307442 | 1.0 | 765.0 | 438 | 1.0 | 765.0 |

Task image: p = 22/22 -> **full_at = floor_to_0.01(1 - 1/16) = 0.93**, anchor value 1.0 (the 6 hidden engines); under
main's rule the review line is 1.0 x 0.93 = 0.93. The development host also gave 22/22. Every engine's score and
simulated time, in both environments, is identical to the 0.2.3 evaluation above. The largest summed per-pair load in
the 22 host episodes was 13.6 N (a finger on a belt link); there was no contact between the two arms in any of them.
