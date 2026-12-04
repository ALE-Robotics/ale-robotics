# tests/ of cable_routing_through_clips

The verify stage's folder: root-only at verify time, absent from the agent's sandbox while the agent works.

## Dual mode (experiment, never merged into main)

One session, one verify, two scoring items, the reward their mean, each its own measured score (the kit of benchmark
#261):

- **The program**: main's grading, unchanged. `offline_verify.py` is main's `verify.py` byte for byte (the 20 fixed
  hidden boards of `hidden/episodes.json`, the kit wire with its probe lock, the seccomp launcher, the process count,
  the 3600 s controller budget, the numerics check, the render self-test, the re-run rule); `verify.py` captures its
  verdict and gives it `anchor_offline.json`, main's `anchor.json` byte for byte. It grades the program frozen when the
  agent started the graded episode, or when the start window closed without a start
  (`/var/lib/arb-online/submission_snapshot/`, its digest checked against the record), and the session-end submission
  only when the session ended before the window closed.
- **The graded episode**: one hidden board, `hidden-05` (entry 5 of `hidden/episodes.json`, drawn once on 2026-12-03
  with `secrets.randbelow(20)`; `online.json` holds its seed's sha256), routed live through
  `environment/setup/online/graded_service.py` under its own account `cablegrade`. The service writes a record and a
  call log (every applied action with the cell's fingerprint after it, written before the reply) to
  `/var/lib/arb-online`, a declared artifact. `verify.py` replays the call log in the grader's own cell
  (`harness_sim.EpisodeProcess` without pictures, the board's seed from `hidden/episodes.json`), checks every
  fingerprint, and judges the replayed episode at its end (`harness_sim.Cell.finish`: the hand opens and lifts, the
  cable settles, the settled cable is judged): that is the episode as it stood after the agent's last step when the
  session ended first, and a cross-check of the service's own judgment when the service ended it.
- `anchor.json` (`dual_mode_score`) and `anchor_online.json` are the reference's review records on the combined metric
  and on the graded board; no score is computed from them.
- Practice closes at the graded start (O13): the start writes `/run/harnesscell-graded/flags/started`, and
  `environment/commission_service/commissiond.py` ends its open boards and answers every request `practice_closed`.

### The static check: the hold and the creep (measured 2026-12-03)

Measured in main's task image (main `260dee87`), in process (`harness_env.HarnessEnv`), on development board 0 (the
commissioning service's `board_seed(0)`, three fixtures), with the privileged fitter (`solution/oracle/fitter.py`)
stopped at the states named below; 600 control steps (60 s simulated) after each stop.

- **Lockstep.** One fixed 80-step action sequence gives the same state digest (qpos, qvel, time) with and without
  0.4 s wall-clock pauses between steps, and a pause with no step changes nothing. The simulation advances only inside
  the agent's steps.
- **Zero actions** `[0, 0, 0, 0, 0, 0, grip, 0]`:
  - at the start posture, nothing held: the hand still to 0.0 mm over 60 s;
  - away from it (60 steps of motion first), nothing held: the hand drifts 1.9 mm in 1 s, 19 mm in 10 s, 35 mm in
    20 s and 78 mm in 60 s, its joints 0.26 rad: the controller's null space pulls the arm toward the start posture,
    and each step's target starts from the measured pose;
  - the cable gripped, its span taut toward the first clip (the fitter stopped at step 69): the hand drifts 2.3 mm in
    1 s, 7.3 mm in 10 s and 54 mm (turning 17 deg) in 60 s, dragging the cable up to 80 mm; the connector's 0.1 s mean
    pull, above 2.5 N at the stop, is 1.47 N after the first step and 0.34 N at 60 s.
- **A closed-loop hold** (each step a move toward the pose at the stop from the observed pose; the action has no joint
  or posture form): the hand stays within 0.33 mm (nothing held) and 0.58-0.76 mm (the cable gripped) for 60 s.
- **The cable with nothing commanded:**
  - lying free on the board, the hand at its start posture: it creeps 0.03 mm in 1 s, 0.30 mm in 10 s and 1.58 mm in
    60 s, 0.002-0.004 mm per step throughout, not slowing down;
  - gripped, the hand held by the closed-loop hold: 4.1 mm in the first second (the span relaxes once the fitter's
    pull stops), then from 4.1 to 6.6 mm over the next 59 s (0.005-0.017 mm per step), the pull draining from 0.43 N
    to 0.16 N;
  - after the first clip is made and the hand has let go (zero actions): 5.3 mm in 1 s and 8.4 mm at 60 s, still
    0.003 mm per step.
- **Ruling** (the coordinator of the experiment, 2026-12-03): static, by the precedent of the mobile tasks (a drift
  that happens only in simulated time is static: the lockstep holds, nothing moves while the agent thinks, and the
  robot can be held by a closed-loop step; the earthquake robot's slope creep of 0.4 mm per simulated second and the
  free-flyer's drift in a dark module were accepted the same way).
- The instruction's sentence "it holds its pose when you send zeros" is main's and is kept as it is; it holds at the
  start posture (above), not away from it.
