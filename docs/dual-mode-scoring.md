# Static tasks: two scoring items (the dual mode)

A **static** task is scored on two items, in one session and one verify stage:

- **the offline item:** the program the agent leaves in `/home/user/submission/`, scored on the hidden set exactly as an
  offline-only task scores it (the same hidden episodes, budgets, probe lock and gates);
- **the online item:** one hidden graded episode that the agent plays itself, live, through a graded service it can
  neither read nor write.

The reward is the mean of the two measured scores, written once as the metric `dual_mode_score`; nothing in it is divided
by what the reference solution measured. The two items ride beside it in `verification.json`'s metrics
(`offline_measured`, `online_measured`, and each item's own sub-metrics).

**Every static task carries both items.** That holds for the 28 static tasks on `main` (listed at the end) and for every
new static task: a contribution that adds one carries the dual form, or it is converted during validation, before the
merge. A
dynamic task, and a task with no live episode, stays offline only.

It is still one task: one folder, one slug, one card, one session, one verify stage. The engine and the website see one
reward.

## Which tasks are static

A task is static when the robot can hold still safely and the world does not change by itself while the robot waits:
fixed-base manipulation, assembly cells, and mobile robots that can stop and stand, hover or keep station. An agent's
latency of seconds is then compatible with the job.

A task is **dynamic** when the system must be controlled continuously at its own rate (flight, vehicles at speed,
joint-level gait or control loops), or when the world moves by itself (a conveyor, opponents, traffic). A task has **no
live episode** when the agent does not act on a robot or a cell at all (a detection, identification, calibration,
design or requirements task scored on files).

For a mobile robot, or whenever it is in doubt, measure it before deciding:

1. With no command, and after the task's own constant or zero command, does the robot hold still (standing, hovering,
   station-keeping) within the task's tolerances?
2. Does anything advance on wall-clock time? The same requests at different wall-clock spacing must give the same
   states.

Drift that happens only in simulated time, while the agent's own requests advance the simulation, counts as static: the
world waits for the agent. Record the measurement in the task's `tests/README.md`.

## The rules

The rules have numbers that the tasks' own texts cite: O1-O13 for the graded episode, DM1-DM11 for the two items in one
task. A number is never reused.

### The graded episode (online item)

**O1 The episode.** One graded episode per task, drawn once with OS entropy from the task's hidden set as its offline
grader defines it (an instance, site or unit plus a seed). Where the offline grader draws seeds per run, draw one fixed
seed, in the grader's own seed width. Every model gets the same episode. The episode and its seed live root-only under
`environment/setup/` (the service reads them as root before it drops privileges); `tests/online.json` holds the
episode's id and the sha256 of the seed's decimal text for the verifier's cross-check, and says how the episode was
drawn. Where the task's difficulty is unseen instances and practice covers the hidden instances, draw from a fixed
random order the first entry the agent's practice did not use (the unseen-instance draw); otherwise the plain draw.

**O2 The same episode rules as offline.** The graded episode is the offline grader's hidden episode, unchanged: the same
simulator, scene, episode logic, per-episode limits (horizon, step cap, camera-frame budget, safety rules, deadlines in
simulated time) and per-episode score. Not carried over: the program's per-call, program-time and wall-clock budgets
(the simulation advances only inside the agent's requests), the probe lock, and the program-contract gates (imports,
exec, network, submission size). A malformed action may be refused instead of zeroing the episode; the instruction then
says so.

**O3 The service.** `environment/setup/setup.sh` starts it as root before the agent phase. A root supervisor that never
reads hidden data starts a worker; the worker loads the hidden episode, then drops privileges irreversibly to a
dedicated non-root account that is not the agent's, is not dumpable, and serves through a Unix socket in its own
root-owned directory with no internet sockets (an AF_UNIX-only seccomp filter). Restarts are bounded. Reuse the task's
own lab, practice or commissioning service code where there is one; where the cell runs only in the verifier, copy the
verifier's cell code byte for byte into `environment/setup/online/` (root-only at `/opt/ale/setup` while the agent
works).

**O4 One shot, persistent, one client.** The start is charged and persisted (fsync) before anything is simulated, and it
is never refunded. The episode lives in the service, not in a connection: a disconnect leaves it where it is, and a new
connection resumes it. One client at a time (a second gets `busy`). A worker that dies ends the episode with its last
record (`worker_restart`).

**O5 Two windows.** `prep_s` is the offline version's agent budget: the graded episode must start within `prep_s` of the
service's start (a later start is refused). It then has `graded_s`, 10800 s (3 h) by default, more only where the
simulation itself needs it. `[agent] timeout_sec = prep_s + graded_s`. The service enforces both windows; its status
reports the time left in each.

**O6 How the episode ends and is scored.** The offline per-episode score is applied when the episode ends: on the
agent's finish, when `graded_s` runs out, or at the episode's own end, the service ends it exactly as the offline grader
ends an episode whose program stops at that moment. If the session ends first, the last record applies: the episode as
it stood after the agent's last request. The instruction says this in the task's own terms.

**O7 The record.** The service rewrites `/var/lib/arb-online/record.json` atomically (a temporary file, fsync, rename)
at the start, every 0.5-2 s while requests change the episode, and at the end. The directory belongs to the service's
account, mode 0700, in the root-owned `/var/lib`; the agent can neither read nor write it. Its fields: `format`, `task`,
`episode`, `seed_sha256`, `started`, `ended`, `end_reason` (`done`, `finish`, `graded_window`, `worker_restart`, or null
while running), `requests`, `steps`, `sim_time_s`, `wall_s_since_start`, `episode_score` (the per-episode score as if
the episode ended now), `metrics` (the offline grader's per-episode sub-metrics) and `service_version`. Beside it an
append-only `requests.jsonl` (no images, any oracle token redacted, capped at 32 MB). `task.toml` declares the directory
an artifact: `artifacts = ["/home/user/submission", "/var/lib/arb-online"]`; the engine collects artifacts as root
after the agent phase and restores them root-owned in the separate verifier.

**O8 What the agent learns.** Only what a program would have learned in that episode (observations, replies, events),
plus a status call: started or not, ended or not, steps, simulated time, frames, and the time left in each window.
Never the score, the record, or the episode's id or seed beyond what its observations show.

**O9 The online item's check.** The verifier runs no program for the online item. It reads the record: a regular file of
at most 1 MB, strict JSON, with `format`, `task`, `episode` and `seed_sha256` equal to `tests/online.json`, `started`
true and `episode_score` a finite number in [0, 1]. Where the cell can be replayed in the verifier, the task replays the
call log and requires the same states and score. A missing or never-started record scores the online item 0. A record
that says the cell itself failed is a task error, as a failure of the offline grader's simulator or renderer is.

**O10 The oracle.** `solution/solve.sh` runs the task's privileged oracle as the agent account through the agent-side
client and finishes the episode; its privileged truth comes through an oracle token that the service checks and the
record redacts. There is no non-privileged reference solution.

**O11 The instruction.** It keeps the job, the robot, the givens and the practice facilities, and adds the graded
episode: what it is (one episode drawn like the hidden ones, under the same rules), how to start, drive, check and
finish it (exact calls and a short example), the one-shot and persistence rules, the two windows, how it ends and is
scored, that practice closes at the start (O13), and how the two items make the reward.

**O12 Practice facilities and information unchanged** until the graded episode starts (O13).

**O13 Practice ends when the graded episode starts.** Offline, all practice happens before grading. At the graded start
every practice service the task provides that runs hidden code or hidden instances (lab trials, commissioning shifts,
practice cells) ends its open trial and refuses new ones with a fixed reply (`practice_closed`). The agent's own tools
stay (its development simulator, a local cell whose code it was given, anything it wrote).

### Two items in one task

**DM1 One task.** One folder, one slug, one card, one session, one verify stage. The engine reads one `reward`; the two
items ride in `verification.json`'s metrics.

**DM2 The score.** `reward = dual_mode_score = (offline_measured + online_measured) / 2`. Each item is its own measured
score: the offline item is the offline grader's measured value (its unrounded reward, under the metric its record of the
reference names); the online item is the graded episode's measured score on the same scale. No anchor, cap or `full_at`
enters a score.

**DM3 The freeze.** The program is frozen at the earlier of the graded start and the close of the preparation window.
Before the start is charged, or at the moment the window closes with no start, the service's root side copies
`/home/user/submission` into a root-only snapshot inside the record directory. The copy opens every entry relative to
its parent with `O_NOFOLLOW`; it skips links, special files and files the agent does not own; it applies the offline
grader's caps and the engine's artifact limits (over a cap: `too_large`, and the offline item scores 0). A failed copy
at the start refuses the start and charges nothing. A failed copy at the window's close scores the offline item 0 and
never falls back to the submission as the session left it. The record carries the snapshot's status, file count, size
and digest, its trigger and its time; the verifier recomputes the digest (a mismatch is a task error). The offline item
grades the snapshot, and grades the submission as the session left it only when the session ended before the window
closed with no start. So nothing the agent sees in the live episode reaches the program, and the program never gets more
time than offline.

**DM4 Time.** The preparation window is the offline version's agent budget, shared by the program and the agent's
preparation for the live episode; then the graded window (O5). The session is their sum.

**DM5 The verifier.** One `tests/verify.py`: first the offline grading of the snapshot, unchanged (the hidden set,
budgets, probe lock, gates and its own timeout), then the online item (O9). `[verifier] timeout_sec` and the resources
are the offline version's. Three ways keep the offline grader unchanged: imported, with only `write_verdict` and
`read_anchor` redirected; run as its own program in a root-only copy of `tests/` laid out as the offline version's; or
kept as `tests/offline_verify.py` (byte for byte the offline version's `verify.py`, or that file plus documented hooks
only) and called by the dual `verify.py`.

**DM6 The online draw** comes from the hidden set (O1); the freeze (DM3) keeps the graded episode from reaching the
offline item.

**DM7 The oracle.** `solve.sh` leaves the reference program in the submission, then plays the online episode with the
privileged oracle. Validate: the untouched pass scores 0.0 (no program, no record); the oracle pass is accepted by the
benchmark's gate (`docs/contributing-a-task.md`, section 6) against `tests/anchor.json`.

**DM8 Measuring it.** A dual task's difficulty is measured on the dual form itself, one session per model; offline and
online numbers measured in separate sessions do not add up to it.

**DM9 Nothing of the graded episode before the start.** The graded episode is one of the offline hidden episodes, so
before the start the service refuses every cell call (`not_started`): the mission, maps and documents included. Before
the start it answers only its own status, which names nothing derived from the episode (a step budget or a time limit
that only one hidden job has would name that job). Otherwise the agent could read the episode into its program before
the freeze.

**DM10 The service shares the agent's sandbox.** The graded cell runs inside the agent's sandbox, beside the agent's own
tools and practice. Measure the service's peak (with cameras open and render sessions) together with the agent's own
peak; keep the offline `memory_mb` only if both fit, raise it otherwise, and state the service's share in the
instruction.

**DM11 Changing a dual task.** Keep the offline grader as the offline version would be (byte for byte, plus only the
documented hooks), the kit identical to `shared/robotics_grader/`, and the givens, hashes and payload copies
consistent. When the hidden set is replaced, draw the graded episode again from the new set and record it. Then
validate once.

## The files of a dual task

| file | what it holds |
|---|---|
| `task.toml` | `artifacts = ["/home/user/submission", "/var/lib/arb-online"]`; `[agent] timeout_sec = prep_s + graded_s`; the resources sized by DM10 |
| `instruction.md` | the job and both items (O11), the windows, how the reward is made |
| `environment/setup/setup.sh`, `environment/setup/online/` | the graded service (O3), its hidden episode root-only (O1) |
| `tests/verify.py` | both items (DM5) |
| `tests/offline_verify.py` | the offline grader, where the task keeps it as its own file (DM5) |
| `tests/online.json` | the graded episode's id, seed digest and draw (O1) |
| `tests/anchor.json` | the record of the reference on `dual_mode_score`: `value` (what the oracle measured), `full_at`, `source` |
| `tests/anchor_offline.json`, `tests/anchor_online.json` | the same record for each item (the offline one is the offline version's `anchor.json`) |
| `solution/solve.sh` | the reference program, then the oracle's graded episode (DM7) |

## Worked examples

- `tasks/arm/cabinet_door_hanging`: a fixed-base arm; the offline grader kept as `tests/offline_verify.py`; the graded
  episode replayed from its call log in the verifier.
- `tasks/arm/pump_skid_startup_and_operation`: a commissioning service that closes at the graded start (O13).
- `tasks/quadruped/quadruped_hazardous_plant_inspection`: a mobile robot ruled static by measurement; a training ground
  that closes at the start.
- `tasks/quadruped/quadruped_full_assembly_12dof_ur10e`: an assembly cell; the service's memory share (DM10).

## The tasks

The 28 static tasks on `main`, each with both items:

| platform | tasks |
|---|---|
| arm | `arm_hidden_mechanism_box`, `cabinet_door_hanging`, `cable_routing_through_clips`, `grocery_shelf_restocking`, `keyed_nut_peg_assembly`, `kitchen_appliance_tending`, `lab_sample_handling`, `longtail_manipulation_recovery`, `object_finding_and_organizing_on_messy_desk`, `pantry_jar_refilling`, `pipe_spool_push_fit_assembly`, `pump_skid_startup_and_operation`, `robotic_arm_full_assembly_openarm_panda`, `robotic_arm_full_assembly_so101_panda`, `shoe_lacing_and_boxing` |
| ground | `earthquake_search_and_rescue`, `racecar_full_assembly_tenth_scale_ur10e` |
| hand | `dexterous_hand_full_assembly_16dof_panda` |
| humanoid | `furniture_assembly_from_drawings`, `house_cleaning_with_tools`, `humanoid_final_assembly_25dof_ur10e` |
| quadruped | `quadruped_full_assembly_12dof_ur10e`, `quadruped_hazardous_plant_inspection` |
| soft | `tensegrity_collapsed_warehouse_void_search`, `tensegrity_strut_assembly_3bar_panda` |
| space | `freeflyer_uncrewed_station_caretaking` |
| uav | `uav_assembly_agipix_xarm7` |
| underwater | `rov_final_assembly_and_trim_single_arm` |

Every other task on `main` is dynamic or has no live episode, and stays offline only.
