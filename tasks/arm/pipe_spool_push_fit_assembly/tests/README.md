# pipe_spool_push_fit_assembly: how version 2's commissioning window and cycle time, and version 2.1's repairs and hidden set, were made

Maintainers only (tests/ is never in the agent's sandbox). Version 2 takes the simulator out of the agent's home and
gives it equipment sheets and a commissioning service instead; the controller declares the end of an episode; an
episode has a cycle time. Version 2.1 is version 2 with three repairs: a finished joint is not marked made on a support
(at the set-down, for instance); the documents say what the cell does (read sentence by sentence against the code);
the controller has no process limit. The numbers below were set by rules committed before their inputs existed; the
records are in `hidden/`.

## The commissioning benches (`review/dev_units.py`, record `hidden/dev_units.json`)

Three development units d0, d1, d2, a Latin hypercube over the six documented ranges (each property's three values
in three different thirds of its range), from a key written before any value. The reference over the real wire on
development episodes 0-7 of each, at the step limit then in force (6000): round 0 passed with 17 of 24 complete
(credit 1.0, ended by its own done): d0 2, d1 8, d2 7. d0 is the high-force, tight-bore corner of the range, where
the reference often makes a joint on a support: a bench that is hard for the reference too.

## The window (`dev_units.py` rule 6)

The sibling tasks' line: at least six whole runs at the reference's pace on the slowest bench, staging included, and
any phase tried ten times in half of the window. A joint that is home is locked and cannot be undone, so a try of a
joint costs a staging and every step from the start to that joint. From the 17 complete runs:

| quantity | steps |
|---|---|
| a whole run on the slowest bench (d0), with staging | 2,438 |
| six whole runs | 14,628 |
| one try of the first joint (`b:fit`), with staging | 683.6 |
| one try of the second joint (`a:fit`) | 848.3 |
| one try of the last joint (`e2:fit`) | 1,033.2 |
| ten tries of the last joint, in half of the window | 20,664 |
| **the window: the next multiple of the cycle time (2,400)** | **21,600** (36 minutes at 10 Hz) |

## The cycle time (`review/twins.py`, record `hidden/cycle_time.json`)

The cycle time L = 2,400 control steps (4 simulated minutes) was the one candidate; it ships because all four
registered lines held:

| line | measured | bound |
|---|---|---|
| (a) the saved camera program of the published GPT-6.2-Astra episode, cut at L on version 1's twelve (credit as the cell stood at the cut) | reward 0.8163 | inside [0.680, 0.935] and below 0.85 |
| (b) the reference's development completions slower than the pace bound 0.85 L - D = 1,540 | 1 of 17 | at most a quarter |
| (c) the camera-pace twin (the reference with D = 500 steps of waits: 25 steps of looking after each of up to 8 events, 50 of measuring in the hand before each fit, 50 of proving home after each fit) on the reference's 16 completions within the bound | 13 complete, the slowest 1,535 | at least four fifths and 10, each within 0.85 L = 2,040 |
| (d) one part taken again at the reference's pace (T_redo, the largest mean from a part's pick to its joint home) | 185 | at most L - 0.85 L = 360 |

Line (a) is read on the reward of the rule in force until 2026-12-03, `mean_episode_credit` over the anchor (1.0) and
over `full_at` (0.98): its 0.8163 is a mean credit of 0.800, and the band's 0.935 was the published episode's reward
then (a mean credit of 0.917). Since 2026-12-03 the reward is `mean_episode_credit` itself; the line stands as it
was registered and read.

The admission bound is absolute: `select_set.py` keeps a candidate only when each of its three wire runs ends by the
reference's own done within 1,540 steps (the hold included).

After each draw the twin runs once on the twelve scored episodes (`twins.py run --hidden`). On draw 7 (version 2.1):
10 of 12 complete, in 1,227-1,662 steps (none above 2,040). The other two ended by the twin's own doing, neither cut by
the cycle time: one said done at step 2,306 (its end state held only then) with three joints home and none counted;
one failed in its script (its first fit did not finish in 900 steps) and was held to the limit. On version 2's draw 5
it completed 9 of 12, which fired the design's report line (fewer than 10 of 12); the set and the cycle time were kept.

## A locked joint stays home (version 2)

The cell locks a joint the first time its pipe is within 1 mm of the stop (`spool_sim.World._lock`: the slide's lower
limit raised to at most 0.5 mm short of the stop). The limit is a soft constraint, so a locked pipe under a load, or at
rest on the bench, can sit short of where it locked (up to about 1.4 mm after pulls of 20-26 N, measured in the
version-2 episode's replay); in version 1 `World.home` read the depth alone, and such a joint dropped out of the 1 mm
window and stopped counting, although the sheets say that a home joint locks. Version 1's truth-gated early end mostly
hid it. Measured on version 1's twelve at 2,400 steps over the real wire: the reference holding its finished spool in
the air to the end scored 0.4 in 3 of 12 episodes (one joint out of the window) and saying done at once with the spool
held, 0.4 in 1 of 12; the saved GPT-6.2-Astra program, run to 6,000 steps under the declared end, lost a joint on 2 of
its 11 finished spools while they lay on the bench. Version 2's `World.home` reads a locked joint as home (12 of 12 at
1.0 for both reference variants). The lock is still set by the depth rule, so the dynamics are unchanged (the numerics
fingerprint did not move). The benches' check and the twin's first run (above) were made before this change; their
numbers stand: the change moves no part, and the window and the cycle time are the rules' values from those runs.

## A finished joint is not marked (version 2.1)

The made-in-the-air rule marks a joint as made on a support when a part of its connected spool touches something
other than the grippers and the other spool parts while the joint engages, or while its pipe advances in the socket
faster than 1 mm/s. Up to version 2 the rule applied to every engaged joint, locked or not. A home joint keeps some
travel to its stop (its lock sits where its pipe was when it came home, at most 0.5 mm short of the stop, and a pipe
drawn back under a load rests behind it), so the set-down that the instruction asks for could push a finished joint
further in while a part lay on the bench, and mark it, against the instruction's words that the set-down is no part
of the credit. Measured: the reference mutant `two_then_done` lost a joint this way on one episode of draw 5, and the
saved program of version 2's measuring episode, replayed, lost one in 1 of its 6 set-downs of a complete spool on
version 2's twelve and in 3 of 9 on version 1's twelve (no arm, hand or camera block touched, the program not
pushing).

Version 2.1's `World._joints` applies the mark while a joint is being made: the joints that were home and locked
before a physics substep are left out of the moving joints that the substep checks; the substep in which a joint
comes home is still checked, and a joint marked before it came home stays marked. The rule's purpose, that the bench
is not used to make a joint, is unchanged. The instruction and the sheets say so ("until the joint is home ... Once
home, a joint is made"). Repository test `MadeInTheAir`; the numerics fingerprint did not move (the rule changes no
dynamics). On draw 7: the version-2 program replayed with the cell traced had no joint marked at all;
`two_then_done` reads 0.4 on all twelve; the mutant that makes a joint on a support is still marked where it does so
(below).

## The hidden set (`review/select_set.py`, record `hidden/episode_selection.json`)

The rule is in `review/select_set.py`'s docstring; version 2 added step 4's pace bound (each of the three wire runs
of a candidate ends by the reference's own done within 1,540 steps, the 20 hold steps included) and the labels of
step 6. Version 2 changed frozen files (the declared end, the cycle time, the wire's unit label, a locked joint read
as home), so draw 4 was voided with `--refreeze` and draw 5 drawn from a new key. Version 2.1 changed frozen files
again (a finished joint is not marked, in the cell's three copies; no process limit in `grader_config.json`): draw 5
was voided and draw 6 drawn; the grader's own notes on home, the lock and the mark (docstrings and comments of frozen
files) were then corrected before draw 6 was used, so draw 6 was voided too and draw 7 drawn. Every key was committed
before any candidate ran.

Draw 7 (2026-11-29): 30 candidates (two per unit, then two more on u0 and four more on u6), 21 kept, 9 rejected;
every unit kept at least one, so the draw stands. All 9 rejections are the reference's own: four ran to the cycle
time after the reference's script failed (credit 0, 0, 0 and 0.4), five said done with three joints home and one or
two of them made on a support (0.4 four times, 0.2 once). The pace bound rejected none of the 21 candidates that
scored credit 1.0 in all three runs (the registered line: more than a quarter would have stopped the build). In the
kept twelve the reference takes 792-1,422 steps (median 979), the same number in each of its three runs, and 1.6-3.1 s
of its own time an episode. The selection run was made twice from the committed key (the first run's record, whose
supervising process had stopped before the run ended, was set aside): the two records agree in every candidate's
credit, steps and end.

The admission leans the scored set: the reference completes about seven of ten plain layouts, and only layouts it
completes are scored. In draw 7 the candidates with pipe A's band at its "+1" end were rejected 4 times in 12 and
those at "-1" 5 times in 18; the kept twelve hold 6 and 6. Two of the three units with the highest insertion force
and the lightest elbows (u0, u6) have 7 of the 9 rejections, as the high-force units had 3 of 7 in draw 5. The rule
was not changed for this; the commissioning benches are plain draws and so, if anything, harder for the reference than
the scored set.

## Mutants and degenerate submissions (`review/mutants.py`)

Over the real wire on the twelve of draw 7 (2026-11-29), each mutant saying done when its own job ends, never on the
true state and never after one of its phases failed:

| who | expected an episode | measured on the twelve |
|---|---|---|
| `hold_still`, `done_at_0`, `random_steps` | 0 | 0 in all 36 runs |
| `joint1_then_done` | 0.2 | 0.2 x 12 |
| `two_then_done` | 0.4 | 0.4 x 12 |
| `twist_turned` | 0.6 | 0.6 x 11; 1 run where the mutant's script failed (0.4: two joints) |
| `on_bench` | 0.4 | 0.4 in the 4 runs where the script ran (three joints home, the second made on a support); 8 runs where it failed (the tilt or the next fit did not finish: 0.2) |
| `never_done` (the finished spool held in the air to the cycle time) | 1.0 | 1.0 x 12 |
| `done_in_air` (done with the spool still in the right hand) | 1.0 | 1.0 x 12 |

On version 2's draw 5 one `two_then_done` episode read 0.2: its set-down landed the two-joint spool on the end of pipe
B and pushed B's home, locked joint 0.6 mm further in while B touched the bench, which version 2's rule marked. Since
version 2.1 a home, locked joint is not marked (above).

## The controller's process limit (`grader_config.json` `solver_nproc_limit`): none since version 2.1

Version 1 and version 2 started the controller through `nonet_exec.py` with `RLIMIT_NPROC` at 4096 for the agent's
uid, and the instruction said "at most 4096 processes for your user". The kernel counts that limit over every process
and thread of the uid on the host, not over the controller's alone: where the container runtime maps no user
namespace, the sandbox's uid 1000 is the host's uid 1000, and every other container or host session of that uid
counts too (the launcher's own help text says so). Measured in a container of version 2's task image as uid 1000,
with one thread of that uid inside the container: a limit of 1,500 refused a new thread and a child while the host
held 2,811 threads of uid 1000; limits of 3,211, 4,096 and 100,000 allowed both. So on a busy host a controller could
fail to start a thread or a child for a reason outside it. The reference starts one thread at the first observation
of each episode; one validate of version 2 (`validate-6c1cc264`) lost one episode with `aborted: solver closed its
stdout` at its first step, which is what that failure gives, and the same validate again (`validate-311d0249`) read
1.0 (the likely cause, not a proven one: the host's count at that moment was not recorded).

Version 2.1 sets `solver_nproc_limit` to 0 (`nonet_exec.py` leaves the limit as it is, as on the other tasks of the
repository) and the instruction's clause is gone. `grader_config.json` is a frozen file of the selection, so the
change voided draw 5 (above). `commission/run_bench.py` never set a limit. The other guards of the launcher (the
seccomp filter, nice 19, the agent's uid, the environment) are unchanged.

## The documents read against the code (version 2.1)

Since version 2 the simulator is not in the agent's home, so the instruction, the equipment sheets and the commissioning
files are the only description of the cell an agent has. Version 2.1 read every sentence of `instruction.md`,
`environment/setup/payload/task_card.md`, `bench_units.json`, `NOTICE.md`, the docstrings of `commission/client.py`,
`commission/run_bench.py` and `helpers/wire_skeleton.py`, and `session_time.sh`, version 1's unchanged sentences
included, against `spool_sim.py`, `episode.py`, `spool_env.py`, `spool_grade.py`, `verify.py`, the kit's
`robotics_grader/solver.py` and `probe.py`, `environment/commission_service/commissiond.py` and `bench.json`,
`environment/setup/setup.sh` and the runner's code. What it found and what changed:

| where | what the text said | what the code does | change |
|---|---|---|---|
| instruction "A push-fit socket"; sheets "Home" | a home joint locks: "the pipe cannot be drawn back any more" | `World._lock` raises the slide's lower limit to where the pipe is (at most 0.5 mm short of the stop); the limit is compliant, so a locked pipe pulled on or loaded comes to rest behind it (up to about 1.4 mm after pulls of 20-26 N, measured), never out; it can still advance to the stop; `World.home` counts a locked joint as home wherever its pipe rests | "the pipe cannot come out any more; it can still go further in up to the stop ... The lock gives a little: a locked pipe that is pulled on or loaded can come to rest a little short of where it locked, and its joint counts as home wherever its pipe rests" |
| instruction "In free space"; sheets "Made in the air" | a joint is made on a support if a connected part touches something else "at any moment while its pipe is pushed further in" | version 2.1's `World._joints`: the mark applies while the joint is being made (engagement, and every advance faster than 1 mm/s until the substep in which it comes home); a home, locked joint is never marked afterwards; a mark made before home stays | "... while its pipe is pushed further in until the joint is home ... Once home, a joint is made: nothing that happens to it afterwards marks it, also when its pipe is pushed further in (as when the spool is set down on the bench)" |
| instruction step 4 and "Setting the spool down ... are not part of the credit" | the set-down is neutral for the credit; a spool held in the air at the end scores the same | true since version 2.1 (before it, a set-down that pushed a home joint the rest of its travel while a part touched the bench marked it: 4 of 15 set-downs of a complete spool by the saved program of the version-2 episode); what a set-down can still change is physical and printed (a joint turns against its torque; a spool on the floor scores 0) | none |
| instruction "Pipes", "Elbows"; sheets "Elbows" | each part "moved by up to 15 mm" | `draw_episode`'s jitter is drawn in x and in y separately, up to 15 mm each (the sheets said so for the pipes) | "by up to 15 mm in x and y" in all three places |
| instruction "An episode ends"; sheets "The work order and the credit" | after `"done": true` both arms are held "for 20 steps" | `Episode.step` holds `min(HOLD, EPISODE_STEPS - t)` steps: the hold is cut at the cycle time | "for 20 steps (fewer if the cycle time comes first)" |
| instruction "Failures" | "After a failure the next episode restarts the controller" | the kit restarts the controller only after its own wire failed (`Solver._broken`: a crash, a late, oversize or unreadable reply); a malformed action, a simulator fatal error or an unstable simulation is raised by the grader outside the solver, and the next episode sends `reset` to the same process | "After a crash or a late, oversize or unreadable reply the next episode restarts the controller (after 3 restarts the remaining episodes score 0); after a malformed action, a simulator fatal error or an unstable simulation the next episode starts with a `reset` to the controller as it runs." |

Read and found as the code has it (no change): the cell's frame, the bench top and its extent, the bases, the
grippers' 70 N and 80 mm, the pipes' sizes, lengths, places, yaw and band, the elbows' sizes, poses and the rates of
their poses, the socket's bore, O-ring depth and its pass condition (push above the insertion force, axis within 1 deg
and 0.5 mm), the sliding friction and turning torque, coming apart at 3.5 mm, the units' six ranges, the work order and
the twist's definition, the credit's parts and its examples, the unstable-simulation limits, the observation's keys
and noise, the cameras' poses, sizes and intrinsics, the image mask and its 0.1 s price, the three action shapes, their
clipping and the null-space posture, the control laws and gains of the sheets (400 and 200 s^-2 critically damped,
200 N m/rad and 20 N m s/rad, 0.1 rad a joint step, braking above 1.5 rad/s), the finger servo (4000 N/m, 70 N, 30 mm
past closed), the frictions the sheets state, the wrist sensor's frame and empty-hand reading, the rig's contact boxes
and the wrist block, the probe pairs (rate, perturbation, the idle rule, the count rule, the 10 % line), the wire
(READY within 120 s, 30 s a reply, 4 MiB a line), the budget (9000 s; READY, resets, replies and 0.1 s an image; the
abort and the rest not run), the leftover-process and internet-socket rules, the render test, the fixed hidden set and
its labels, the session clock, the numerics pin, the commissioning service's requests, replies, ends, window, staging
cost, the 301-step and 0-step refusals, two connections and `busy`, the 120 s silence, the development episodes 0 to
4999, the runner's wire, deadlines, cycle-time stop, budget per episode and outputs, and the wire helper's `done`.

One property of the cell that no document states: `World._disengage` clears neither a socket's lock nor its raised
limit. So if a locked joint came apart, a pipe engaged again in that socket would count as home at once, at any
depth (`World.home` reads a socket whose lock is set as home as soon as a pipe is engaged in it; `_engage` does not
touch the lock), its advance would never be marked afterwards (`_joints` leaves a locked socket out of the moving
joints; only the engagement itself could be marked), and the raised limit would drive it toward the stop. No run on
record comes near it: coming apart needs a pipe's end drawn back to 3.5 mm inside, more than 15 mm behind any lock,
and locked pipes came to rest at most about 1.4 mm behind their locks under the 20-26 N pulls measured. The repair is
left for the next opening of the frozen files: `_disengage` clears the socket's lock (`locked[k] = False`) and puts
the slide's lower limit back to 0.
