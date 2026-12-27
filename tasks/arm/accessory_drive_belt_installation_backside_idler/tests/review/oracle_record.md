# Honest program record (drive B)

The honest program (solution/honest/, byte-identical to tests/review/honest/) uses the public API, the given documents,
the given Panda model and the cameras / force-torque sensors only. Records by version, out of sample first.

## Evaluation under full_at_rule.md (2026-11-12)

Pre-registered 18:33Z (fresh_seeds.json sha256 19f7d77e..., full_at_rule.md sha256 157b66d2..., hidden set registered
and drawn 18:33:26Z, selected before the evaluation); honest program hseq.py sha256 6cb09f21..., hrig.py 9c66e50d...,
heyes.py ebf23fd3...; one episode per engine, in-process cell on the development host (the task-image repeat of rule 6
is still to be done).

| set | engines | scored 1.0 | notes |
|---|---|---|---|
| fresh (16) | 16 | 15 | f03 (seed 2017950024322729554): protective stop in the bottom seating pushes at C -- the right hand struck the pallet (467 N), its transit to the push start swept low |
| hidden (4) | 4 | 4 | simulated 410-902 s |

Development host: p = 19/20 = 0.95.

## Rule 6: the same evaluation in the task image (2026-11-12 19:06-19:5xZ)

Cold build of the image (`docker build --no-cache --pull` of a clean copy of environment/, MuJoCo 3.16.0, numpy 2.5.3;
the Panda assets fetched at the pinned commit and checked file by file), then one single-episode verify per engine
(tests/test.sh, the runner account, the no-network filter; a copy of tests/ with that engine as the one hidden episode),
one CPU per episode.

| set | engines | scored 1.0 | notes |
|---|---|---|---|
| fresh (16) | 16 | 14 | f03 as above (identical simulated time, 264.49 s); f01 (seed 8229530716408625650): the C step's carry check read 0.82 N against its 1.00 N threshold, the program judged the grasp lost and let the tensioner back (simulated 325.8 s; 417.4 s and 1.0 on the host: the image's numerics differ in the last bits) |
| hidden (4) | 4 | 4 | simulated 415-907 s; episode walls in the image 227-797 s on one CPU over all 20 |

p = 18/20 = 0.90 (the lower of the two stands): **full_at = floor_to_0.01(0.90 - 1/16) = 0.83**; the anchor value (the
mean on the 4 hidden engines) is 1.0.

## Development (in sample)

Development seeds 1-12 over seven rounds: 6, 9, 6/10, 8, 8/11, 10, 12 of 12 at score 1.0; the final version also 12/12
on seeds 13-24 (never used in development). No stop, damage or physics fault in those 24 episodes; simulated 330-918 s.

## Engine validation on the frozen bytes

`ale validate` (engine 1cdbc02) on the frozen pilot copy (manifest sha256 096096ad32c0...): validate-630aff72 and
validate-7c77e689, both untouched 0.0 / oracle 1.0 (the oracle = this honest program, graded like any submission on
the 4 hidden engines).


## Re-evaluation on cell 0.3.1 (validation review of 2026-11-18; `amendment_1.md`)

Registered before the evaluation (`amendment_1.md`, sha256 b377b885...; frozen hashes in `tests/hidden/selection.json`,
amendment 2026-11-19T17:35:10Z). The honest program is unchanged. What changed under it: the protective stop sums the
normal forces per body pair, the program's numerics pin, the documents (the drive-B spring equation among them), and
the hidden set (6 engines: the first 6 kept candidates of the same draw; h1-h4 are the earlier hidden engines).
Evaluated 2026-11-19 from 17:36Z, one episode per engine, in the task image (cold build, belt-station:r3b, one CPU per
episode, single-episode verifies) and on the development host (in-process cell, software EGL).

| engine | seed | image: belt_acceptance | simulated s | episode wall s (1 CPU) | host: score | host simulated s |
|---|---|---|---|---|---|---|
| f00 | 3559253090594423298 | 1.0 | 619.3 | 450 | 1.0 | 619.3 |
| f01 | 8229530716408625650 | 0.0 | 325.8 | 181 | 1.0 | 422.7 |
| f02 | 3486737216644268821 | 1.0 | 421.4 | 296 | 1.0 | 421.4 |
| f03 | 2017950024322729554 | 0.0 | 264.5 | 150 | 0.0 | 264.5 |
| f04 | 8356291896199375932 | 1.0 | 546.3 | 366 | 1.0 | 546.3 |
| f05 | 950325251093459409 | 1.0 | 454.9 | 320 | 1.0 | 454.9 |
| f06 | 2454717549633045661 | 1.0 | 420.9 | 307 | 1.0 | 420.9 |
| f07 | 3963602302777166195 | 1.0 | 418.8 | 511 | 1.0 | 418.7 |
| f08 | 8699846902791785697 | 1.0 | 433.3 | 327 | 1.0 | 433.3 |
| f09 | 3312157272056532266 | 1.0 | 576.6 | 734 | 1.0 | 576.3 |
| f10 | 9117430899380061669 | 1.0 | 478.1 | 571 | 1.0 | 478.1 |
| f11 | 9130931365284117863 | 1.0 | 547.3 | 636 | 1.0 | 547.3 |
| f12 | 6689219853406919459 | 1.0 | 464.7 | 326 | 1.0 | 464.7 |
| f13 | 7111874125659168670 | 1.0 | 587.4 | 400 | 1.0 | 587.4 |
| f14 | 3119087549865041506 | 1.0 | 415.9 | 298 | 1.0 | 415.9 |
| f15 | 1952369989023771451 | 1.0 | 420.3 | 306 | 1.0 | 420.3 |
| h1 | 232734869101919960 | 1.0 | 414.8 | 293 | 1.0 | 414.8 |
| h2 | 555945938315199980 | 1.0 | 907.2 | 650 | 1.0 | 907.2 |
| h3 | 6787042526176404840 | 1.0 | 415.8 | 273 | 1.0 | 415.8 |
| h4 | 1673819561893042314 | 1.0 | 886.5 | 623 | 1.0 | 886.5 |
| h5 | 4665173817537660351 | 0.6 | 331.9 | 216 | 0.6 | 331.9 |
| h6 | 8006695435262542507 | 1.0 | 547.9 | 605 | 1.0 | 547.9 |

- f03: the same protective stop as before (right hand against the pallet, 467 N; a stop under either rule), identical
  simulated time 264.49 s.
- f01: the same image-only failure as before (the C step's carry check reads below its threshold; simulated 325.8 s,
  identical to the earlier image evaluation); 1.0 on the host.
- h5 (a new hidden engine): 0.6 in both environments: the program's own clearance guard stopped a right-arm move
  (25.7 mm to the left hand, below its margin), and the program put the tensioner back as its safe end; ALT and the
  slip passed.

Development host p = 20/22 = 0.909; task image p = 19/22 = 0.864; the lower stands (rule 6): **full_at =
floor_to_0.01(0.864 - 1/16) = 0.80**; the anchor value is the mean on the 6 hidden engines, (5 x 1.0 + 0.6) / 6 =
0.933. Per-pair loads (sum over contact points) in the 22 host episodes: f03's stop (467 N, a stop under either
rule); in f13 a transient of 42.2 N, the right hand's finger against T at a single contact point (sum = largest
point) for fewer than 3 ticks, so neither rule stops it; every other episode at most 18.8 N (21.1 N over 24 development
engines). No episode but f03 would have stopped under either rule.

## Re-evaluation on cell 0.3.2 (corrections of 2026-11-19 and main's scoring rule; `amendment_2.md`, `amendment_2b.md`)

Registered before the evaluation (`amendment_2.md`, sha256 c2119c6b..., 2026-12-11T05:38:39Z; `amendment_2b.md`, sha256
f24f317f..., 05:49:13Z; frozen hashes in `tests/hidden/selection.json`, amendments 05:38:52Z and 05:49:23Z). The honest
program is unchanged. What changed under it: between the two arms the protective stop's pair of bodies is unordered;
document corrections (the 1166.5 mm path's label, the install-stop clearance 13.9 / 9.9 mm, the route gate's wording,
the reward sentence); the kit re-vendored from main d9a2c1f6 and `verify.py` reporting through `measured_rewards`
(reward = belt_acceptance). An evaluation of the amendment_2 bytes (the earlier kit) had started at 05:41:34Z; it was
stopped from taking new engines at 05:49:08Z when main's kit change was found, and its 20 finished engines (scores and
simulated times identical to the 0.3.1 evaluation) are a record only. The evaluation that sets the anchor ran on the
amendment_2b bytes on 2026-12-11 from 06:00:10Z: one single-episode verify per engine in the task image (cold build,
belt-station:r4b, one CPU per episode, one thread per physical core), the same sealed fresh set (16) plus the 6 hidden
engines; then the same 22 engines on the development host (in-process cell, software EGL), 06:16:16Z-06:32:12Z.

| engine | seed | image: belt_acceptance | simulated s | episode wall s (1 CPU) | host: score | host simulated s |
|---|---|---|---|---|---|---|
| f00 | 3559253090594423298 | 1.0 | 619.3 | 430 | 1.0 | 619.3 |
| f01 | 8229530716408625650 | 0.0 | 325.8 | 174 | 1.0 | 422.7 |
| f02 | 3486737216644268821 | 1.0 | 421.4 | 282 | 1.0 | 421.4 |
| f03 | 2017950024322729554 | 0.0 | 264.5 | 141 | 0.0 | 264.5 |
| f04 | 8356291896199375932 | 1.0 | 546.3 | 347 | 1.0 | 546.3 |
| f05 | 950325251093459409 | 1.0 | 454.9 | 306 | 1.0 | 454.9 |
| f06 | 2454717549633045661 | 1.0 | 420.9 | 285 | 1.0 | 420.9 |
| f07 | 3963602302777166195 | 1.0 | 418.8 | 287 | 1.0 | 418.7 |
| f08 | 8699846902791785697 | 1.0 | 433.3 | 304 | 1.0 | 433.3 |
| f09 | 3312157272056532266 | 1.0 | 576.6 | 608 | 1.0 | 576.3 |
| f10 | 9117430899380061669 | 1.0 | 478.1 | 322 | 1.0 | 478.1 |
| f11 | 9130931365284117863 | 1.0 | 547.3 | 358 | 1.0 | 547.3 |
| f12 | 6689219853406919459 | 1.0 | 464.7 | 306 | 1.0 | 464.7 |
| f13 | 7111874125659168670 | 1.0 | 587.4 | 374 | 1.0 | 587.4 |
| f14 | 3119087549865041506 | 1.0 | 415.9 | 281 | 1.0 | 415.9 |
| f15 | 1952369989023771451 | 1.0 | 420.3 | 282 | 1.0 | 420.3 |
| h1 | 232734869101919960 | 1.0 | 414.8 | 275 | 1.0 | 414.8 |
| h2 | 555945938315199980 | 1.0 | 907.2 | 609 | 1.0 | 907.2 |
| h3 | 6787042526176404840 | 1.0 | 415.8 | 260 | 1.0 | 415.8 |
| h4 | 1673819561893042314 | 1.0 | 886.5 | 599 | 1.0 | 886.5 |
| h5 | 4665173817537660351 | 0.6 | 331.9 | 206 | 0.6 | 331.9 |
| h6 | 8006695435262542507 | 1.0 | 547.9 | 346 | 1.0 | 547.9 |

Every engine's score and simulated time, in both environments, is identical to the 0.3.1 evaluation above (f03 the same
467 N stop against the pallet, f01 the same image-only carry-check failure, h5 the same 0.6). Development host p = 20/22
= 0.909; task image p = 19/22 = 0.864; the lower stands (rule 6): **full_at = 0.80**; the anchor value is (5 x 1.0 +
0.6) / 6 = 0.933; under main's rule the review line is 0.933 x 0.80 = 0.747. Per-pair loads in the 22 host episodes:
f03's stop (467 N); f13's 42.2 N single-point transient shorter than 3 ticks; every other episode at most 18.8 N; no
contact between the two arms in any episode.
