# Refill the pantry jars

You are a robotics engineer. Two Franka Pandas stand side by side at a kitchen counter with three screw-top jars and
a tray of refill pieces. They see through cameras and feel through wrist force sensors. The job is to refill the jars
on a refill list, on jar sets and counters you have not seen. The counter is simulated, and the simulator is not in
your sandbox: you have the equipment sheets and a commissioning window on three other jar sets of the same series.
You are scored on **two items, equally weighted**:

1. **The controller**: a controller that refills the jars, which you leave in `/home/user/submission/` and which the
   grader runs closed loop on the counter on 12 hidden episodes ("Your controller").
2. **The graded episode**: one of those hidden episodes, which you play yourself, live, through the graded episode's
   service, step by step, with whatever programs you write ("The graded episode").

The controller graded is the one in `/home/user/submission/` at the moment you start the graded episode, or when its
start window closes if you have not started it by then: that folder is frozen at that moment, and nothing you change
in it afterwards counts ("How you are scored"). You have **2 hours** to prepare, shared by both items (writing and
testing the controller, commissioning, getting ready for the graded episode); start the graded episode within them,
with your controller in place. From its start you have up to **3 hours** to play it. The session lasts at most 5 hours
(see "Session time" below for how to read the time left).

**The counter.** World frame: z up, metres; the counter top is at z = 0.80. The left arm's base is at (0, 0.28), the
right arm's at (0, -0.28), both facing +x.
- **Three jars** stand in a row at x = 0.55 (each within 2 cm), one at y = 0.17, one at 0 and one at -0.17 (each
  within 1 cm). Which jar stands where changes every episode.
- **Labels.** Each jar has a coloured label band, and the colour is its kind: white for `sugar`, green for `mint`,
  purple for `berry`. Each unit has one jar of each kind.
- **Lids.** All lids are red and look alike, but their diameters differ by at least 4 mm. A lid catches only on its own
  jar's thread.
- **The tray** is at (0.32, -0.42), with a 6 mm rim. It holds the pieces:
  - `sugar`: 16 mm cubes;
  - `mint` and `berry`: capsules 24 mm long and 14 mm across, in their kinds' colours.
- **What the tray holds.** For each listed kind, the listed count plus one or two spares; one or two pieces of the
  kind not on the list.

`task_card.md`, the equipment sheets, gives every number in one place.

**The job.** Each episode's refill list, `refill` in the observation (for example `{"mint": 3, "sugar": 2}`), names
two of the three jars by kind and how many pieces of that kind each needs (2-4). For each listed jar:
1. open it;
2. put exactly that many pieces of its kind inside;
3. put its own lid back and screw it down until it seats, closing it with a torque between 0.5 and 2.5 N m.

A jar counts only when all three are done: a jar opened and closed again without the right pieces in it, or
refilled and left open, is not a refilled jar. The third jar must end as it started: closed with its own lid and
with nothing added. Keep every jar standing and every piece on the counter.

**The jars and their threads.** A jar stands free on the counter: turn its lid without holding the jar and the jar
turns with it. So one hand holds the jar while the other turns the lid.
- **Opening.** Turning a lid counter-clockwise (seen from above) raises it 5 mm per turn. After the jar's number of
  turns it comes free.
- **Catching again.** A free lid catches again when it rests centred (within 3 mm) and level on its own jar's neck and
  is turned clockwise near the thread's start. A lid that has just come free must first leave the neck (more than
  3 mm off its axis or 4 mm above it) before it can catch.
- **Closing.** Turned clockwise, a caught lid screws down until it seats. The closing torque is the torque the seat
  takes; the largest value since the lid last caught is the one that counts.

**What is hidden per unit.** Each unit's three jars differ in:

| Property | Range |
|---|---|
| Turns to free the lid | 1, 1.5, 2 or 2.5 |
| Running torque of the thread | 0.2-0.8 N m |
| Jar mass | 0.25-0.90 kg |
| Counter friction (jar on counter) | 0.4-0.8 |
| Jar height | 10-14 cm |
| Lid radius | 27, 29, 31, 33 or 35 mm (the jar's body 1-3 mm narrower) |
| Offset of each camera's pose on file (`T_world_<cam>`) from the equipment sheets' nominal pose | wrist cameras: up to 4 mm and 1.5 deg per axis; fixed cameras: up to 20 mm and 2 deg per axis |
| Error of each fixed camera's pose on file against the camera's true pose | up to 5 mm and 0.5 deg per axis (the wrist cameras' poses on file are exact) |

No scored unit's values are told: your controller has to find out on site, for example from the wrist forces, how
its jars behave, and where things are. No camera stands where the equipment sheets' nominal pose puts it, and a
point located through a fixed camera's pose on file is still millimetres off (a metre away typically 8 mm): the
offset from the nominal pose is the unit's mounting and does not tell the error. The six
scored units and the three commissioning units were drawn separately over these ranges: a commissioning unit shows
what the series is like, not what a scored unit's values are. In every episode each wrist force sensor also starts
with a zero offset of its own (`task_card.md`, "Frames and the robots").

## Commissioning

There is no simulator of the counter in your sandbox, and no model of it other than what `task_card.md` states. What
you can do before you hand in is what an integrator can do before a controller goes live: work on a spare counter
for a limited time.

- **The benches.** A commissioning service holds three development benches, units `d0`, `d1` and `d2`: other jar
  sets of the same series, each on a counter with cameras mounted and calibrated for it (above), none of them a
  scored unit, with refill lists of their own (none of them a scored episode's). `bench_units.json` gives what was
  measured on these three jar sets (each jar's kind, lid radius, body radius, height, mass, counter friction,
  running torque and turns). It does not give their cameras' offsets or errors. The service runs under another
  account, and its files are closed to yours. You reach it through its socket only, `/run/jarbench/commission.sock`;
  `commission/client.py` is a client for it.
- **What it gives.** The observation a controller gets when it is graded (below), and nothing else: no pose of
  anything, no state of a thread, no closing torque, no count of what is in a jar, no credit, and no word on how a
  list went. What happened on the bench you judge as your controller must: from the cameras and the wrists.
- **Its requests.**
  - `reset(unit, episode)` stages a bench: development list `episode` (0 to 4999) of that unit. The same unit and
    number stage the same bench again: the same jar places, list and tray, and the same noise for the same sequence
    of requests.
  - `step(action)` runs one control step and returns the observation.
  - `look(cams)` returns the cameras' images now, without a step.
  - `probe()` returns a perturbed copy of the last observation, as the grader's repeated requests carry (below).
  - `status()` returns the window's count.
- **How an episode ends there.** As a graded one does: after 12000 steps, when your action says `"done": true`, or
  at an unstable simulation. The service does not say whether a jar is done. A list your controller ends with
  `"done": true` stops using the window there; one it never ends runs all 12000 steps (`run_bench.py --max-steps N`
  stops a run earlier).
- **The window.** 48,000 control steps in all, which is 80 minutes of bench time at 10 Hz (a spare counter for part
  of a morning; a graded episode is at most 12,000 steps and one jar takes a few thousand, so the window holds few
  whole lists: test the parts of the job, and plan what a whole run is spent on). Staging a bench costs 300 steps
  (half a minute to set it up); the 20 still steps after `"done": true` count too. The count is kept by the service
  and survives reconnects; `/run/jarbench/commission_status.json` shows it. Once it is used up, every `reset` and
  `step` answers `commissioning_window_used`. Nothing gives steps back.
- **Benches at a time.** Two connections, each with one bench; a third is answered `busy`. A connection silent for
  120 s is closed. The benches run on your sandbox's CPUs; a control step takes about 45 ms of wall time (more when
  images are drawn), on one bench as on two, and about 55 ms on two benches while four busy processes of your own
  run beside them.
- **At grading** the service is not there: your controller meets the scored counters with what is in its folder.
- **It closes when the graded episode starts.** The moment you start the graded episode (below), the commissioning
  service closes for the rest of the session: an open bench ends at once (also while its connection waits), the next
  request on an open connection and the first request of a new one are answered `commissioning_closed` and the
  connection is closed, and `commission_status.json` says `commissioning_closed`. A controller is never commissioned
  in the middle of its graded run. The graded episode is not on a bench and uses none of the window.

`commission/run_bench.py` runs your submission folder on a development bench the way the grader runs it (a fresh
copy, `bash run.sh`, the grading wire with its repeated requests and its deadlines). It reports how the episode
ended, the steps, your controller's time against the grading budget and the repeated-request check; it cannot say
how the list went. `--images DIR` saves what the cameras show at the start and at the end.

## What is in your home directory

| Path | What it is |
|---|---|
| `task_card.md` | The equipment sheets: the robots and their control, the cameras, the jars, lids and threads, the tray and the pieces; sizes, nominal places, and the range of everything that varies. |
| `bench_units.json` | The three development jar sets (d0, d1, d2): each jar's measured properties. |
| `commission/client.py` | Client of the commissioning service (`Bench`: `status`, `reset`, `step`, `look`, `probe`, `close`). |
| `commission/run_bench.py` | Runs your submission on a development bench over the grading wire. |
| `helpers/wire_skeleton.py` | Optional boilerplate for the wire (no control logic): copy it into your submission. |
| `session_time.sh` | Prints the minutes of your session used and left, and of the 2-hour preparation window (see "Session time"). |
| `graded/client.py` | The client of the graded episode's service: `connect_graded()`, then `start`, `step`, `observe`, `status`, `finish` (see "The graded episode"). |
| `graded/run_graded.py` | Runs your controller (`run.sh`) in the graded episode over the grading wire (see "The graded episode"). |

Python is `/opt/venv/bin/python3` (MuJoCo 3.16, numpy, scipy, OpenCV, Pillow; robosuite 1.5.2's model files, the
Panda's among them). There is no network.

**The sandbox** has 4 CPUs and 12 GB of memory, and so has the sandbox your controller is graded in. A development
bench takes about 1.1 GB of memory and one CPU, a little more while it draws images; an image comes back in 0.1-0.25 s
(all five in about 0.9 s), and staging a bench takes about 10 s of wall time. The graded episode's service holds its
counter in the same sandbox, about 1.0 GB of it ("The graded episode").

**Numerics.** Every `/opt/venv` Python computes the same here and in the graded run, on whatever machine: the image
sets, when the variables are missing, NumPy's linear algebra on one fixed set of kernels (`OPENBLAS_CORETYPE=Haswell`
with `OPENBLAS_L2_SIZE=256`) and on one thread (`OPENBLAS_NUM_THREADS=1`, `OMP_NUM_THREADS=1`), NumPy without its
AVX-512 loops (`NPY_DISABLE_CPU_FEATURES`) and OpenCV's IPP at AVX2 (`OPENCV_IPP=avx2`). Do not unset or change them:
your controller's results (and any simulation of your own) would then depend on the machine's CPU.

## Credit

Each episode's credit (0 to 1) is computed from the simulation when the episode ends, the way a kitchen supervisor
would check the counter against the list.

**A listed jar is done** when both of these hold at the end:
- **Contents:** it holds exactly the pieces listed for it: the listed number of pieces of its own kind, and nothing
  else. A piece is inside when its centre is within the jar's wall and between its floor and its shoulder.
- **Closed:** it was opened during the episode, and its own lid is back in its thread and seated (within 0.02 rad of
  the seat), with the largest closing torque since the lid last caught between 0.5 and 2.5 N m.

The episode's credit is the number of listed jars that are done, over the two listed: 0, 0.5 or 1. There is no
credit for part of a jar:
- a jar opened and closed again with nothing put in, or with one piece too few: not done;
- a jar with one piece too many, or with any piece of another kind in it: not done (wrong contents);
- a jar with the right pieces and its lid left off, lying on the neck without having caught, or closed too loosely or
  too hard: not done (not closed);
- a lid resting on a jar that is not its own closes nothing (it never catches), so neither of the two jars is closed.

Examples, for the list `{"mint": 3, "sugar": 2}`:

| At the end | mint jar | sugar jar | Credit |
|---|---|---|---|
| mint: 3 mint pieces, closed at 0.8 N m; sugar: 2 cubes, closed at 1.1 N m | done | done | 1 |
| mint: as above; sugar: 2 cubes, lid on the neck but not caught | done | not done | 0.5 |
| mint: as above; sugar: 1 cube, closed at 1.1 N m | done | not done | 0.5 |
| mint: 3 mint pieces and 1 berry piece, closed; sugar: 3 cubes, closed | not done | not done | 0 |
| both opened and closed again at 1.0 N m, the tray untouched | not done | not done | 0 |
| both hold the right pieces, both lids on the counter | not done | not done | 0 |

The episode's credit is halved if, at the end, any of these holds:
- the jar that is not on the list is not as it was: something was put into it, or it was opened and is not closed
  again as a listed jar must be (its own lid seated, the closing torque between 0.5 and 2.5 N m). Opening it by
  mistake and closing it again properly costs you time and nothing else;
- a jar is tilted more than 45 deg;
- a piece is off the counter (below its top, or outside x -0.15 to 0.85 or y -0.80 to 0.80).

A controller that does nothing scores 0.

An episode ends at the first of:
- 12000 control steps (20 simulated minutes);
- your action carrying `"done": true`. That step is applied like any other; then both hands are commanded open and
  still for 20 steps, and the counter is read as it then stands. So let go and move clear before you say it: a jar
  or a lid still in a hand is let go where it is. Nothing tells your controller whether a jar is done: it has to
  judge that itself, and what is unfinished when it says done stays unfinished;
- an unstable simulation (an arm joint faster than 8 rad/s, or a jar, lid or piece faster than 5 m/s), which scores 0.

Your controller's result is the mean credit over its 12 graded episodes, and the graded episode's is its credit ("How
you are scored").

## Observation and action

The controller runs at 10 Hz. The observation is a JSON object:

- **Step and list:** `t` (the step), `unit` (the unit's id), `refill` (`{kind: pieces}`).
- **Each arm**, under `l` and `r`:
  - `q` and `dq`: 7 joint angles and velocities;
  - `ee_pos` and `ee_quat`: the gripper site's pose, quaternion wxyz;
  - `gripper`: the fingers' opening, m;
  - `wrench`: the wrist's force and torque in the world frame, with noise of 0.3 N and 0.03 N m and, in each episode
    and for each hand, a zero offset of up to 1 N and 0.05 N m per axis that is constant in the hand's own frame (the
    frame of `ee_quat`).
- **Cameras.** For each camera:
  - `T_world_<cam>`: its 4 x 4 pose, OpenCV convention (x right, y down, z forward): the unit's calibration on
    file, off the equipment sheets' nominal pose by the unit's mounting and, for a fixed camera, off the camera's
    true pose by the unit's fixed error (the table above); a wrist camera's pose on file is exact;
  - `K_<cam>`: its intrinsics (exact);
  - `<cam>`: the image, `{"dtype": "uint8", "shape": [H, W, 3], "b64": ...}`.

  The cameras are `overhead`, `front` and `tray` (640 x 480, fixed) and `wrist_l` and `wrist_r` (320 x 240, on the
  hands). An image is empty (`[0, 0, 3]`) unless the previous action asked for it; the first observation has all five.
  There is no depth image.

  What an image shows: the counter as the island of a home kitchen (an oak top; the kitchen's units, walls and floor
  around it), the two robots, the tray with its pieces, and the jars with their labels and lids, in the sizes,
  places and colours the equipment sheets give. The jars are opaque: looking into an open jar from above you see the
  label's colour, not the pieces under it. The kitchen is scenery: nothing of it can be touched. An image is a
  function of the counter's state and the camera (plus the pixel noise): the same state and camera give the same
  picture on a bench and in the graded run.

The action is a JSON object `{"l": [...], "r": [...], "cams": mask}`; add `"done": true` to the action with which
your controller declares the episode finished (see "Credit"). Each arm's list has one of three shapes:

- **7 numbers** `[dx, dy, dz, drx, dry, drz, grip]`. The operational-space controller moves the hand's target from the
  hand's current pose by (dx, dy, dz) m (clipped to 0.03 m) and turns it by the rotation vector (drx, dry, drz) rad
  (clipped to 0.2 rad), both in the world frame. `grip` runs from -1 (fully open, 80 mm) to +1 (closed).
- **14 numbers:** the same 7, then seven joint angles. These are the posture the controller's null space pulls the arm
  toward from now on (the start posture until you set one).
- **8 numbers** `[q1..q7, grip]`: a joint step. A gravity-compensated joint PD moves toward q, each joint's target at
  most 0.1 rad from its current angle. q also becomes the null-space posture.

Joint angles in an action (a null-space posture, a joint step's q) are clipped to the robot's joint limits.

`cams` is a bitmask of the images the next observation carries: 1 overhead, 2 front, 4 tray, 8 left wrist, 16 right
wrist. Images are large (a 640 x 480 image is about 1.2 MB on the wire) and each one you ask for costs 0.2 s of your
controller's time budget (see "Grading"), so ask for one only when you need it.

## How you are scored

The score is the mean of the two items, each as measured: your controller's (the mean credit over the 12 hidden
episodes, "Your controller") and the graded episode's (its credit, "The graded episode"). The reward is that mean
itself; nothing else enters it.

**The freeze.** The controller graded is the one in `/home/user/submission/` at the earlier of two moments: when you
start the graded episode (before anything of it is simulated), or when its start window closes (2 hours after the
service's start, below) if you have not started it by then. At that moment the graded episode's service copies the
folder out of your reach (regular files and folders only, symbolic links skipped; with more than 5000 files or 200 MB,
or more than 20,000 entries or 32 levels of folders, nothing is copied and the controller scores 0), and the grader
runs that copy. Nothing you change in the folder afterwards counts, so the controller can use neither what you see in
the graded episode nor the time after the window: finish it before you start. Only if your session ends before the
start window closes, without a start, is the controller graded the one in the folder when the session ends.

## Your controller (the first item)

Put your controller in `/home/user/submission/` with a `run.sh`.

**Only the submission exists at grading.** The grader runs in a separate sandbox where only `/home/user/submission/`
is restored. Nothing else from your home directory is there: not the equipment sheets, `bench_units.json`, the
commissioning client, `helpers/` or `graded/`, and the commissioning service does not run. Everything your
controller needs must be inside the submission folder: copy in any of the files above that it uses, and import them
from there. The folder may hold at most 5000 files and 200 MB, and it must be a real folder, not a link.
`commission/run_bench.py` runs in your sandbox, where every file of your home exists, so it cannot show a controller
that reads something outside its folder.

**The wire.** The grader starts your controller with `bash run.sh` in that folder, as your user, with only local
(AF_UNIX) sockets. It speaks one JSON object per line on the controller's stdin and stdout:

- the controller prints `READY` within 120 s of starting; a controller that never prints it scores 0 on every
  episode;
- `{"type": "reset"}` → `{"ok": true}`: an episode starts;
- `{"type": "act", "t": t, "obs": {...}}` → `{"action": {...}}`, within 30 s, on one line of at most 4 MiB;
- `{"type": "close"}` → `{"ok": true}`, then exit.

Stdout carries only these messages; write logs to stderr. `run.sh` starts with only `PATH`, `HOME` and `LANG` set:
export anything else you need there (for MuJoCo's own `mujoco.Renderer`, `MUJOCO_GL=osmesa`; the cameras' images
come over the wire and need nothing exported). The numerics variables need no export: a `/opt/venv` Python sets them
itself.

**Probes.** About 1 % of steps are asked twice with the same `t`, in a hidden order:
- once with the real observation;
- once with a slightly perturbed copy: each arm's joints moved by up to 1 mrad, with the hand poses and the wrist
  cameras' poses recomputed, and each force by up to 0.2 N; images unchanged.

Only the reply to the real observation is applied. A pair is not counted either way when both replies command no
motion: both arms send 7 numbers whose first six are all within 1e-9 of zero. If fewer than 10 % of the counted pairs
get replies that differ (by more than 1e-4 in some number), the whole run scores 0.

A controller fails this check when its replies do not depend on the arms' joints, hand poses or wrist forces. That
includes:
- a replayed action stream;
- a controller that answers a repeated `t` from a cache;
- one that holds a fixed absolute joint target over most of its moving steps;
- one that moves the hands by steps computed only from images.

Cartesian steps toward a target computed from the observed hand pose pass. Which steps are probed depends only on the
episode, not on your replies.

**Grading.**
- **The episodes.** There are 12: 2 for each of 6 hidden units. They are a fixed hidden set: each episode's seed is
  the same for every submission, and so are its jar places, refill list, tray, noise and the wrist sensors' zero
  offsets. They run in a hidden order; the observation names the unit.
- **The render test.** Before the first episode the grader draws one test image of each camera.
- **Failures.** A crash, a late or oversize reply, a malformed action, a simulator fatal error or an unstable
  simulation scores that episode 0, and grading goes on. After a failure of the wire itself (the controller crashed,
  was late, or wrote an oversize or non-JSON line) the next episode restarts the controller, and after 3 restarts
  the remaining episodes score 0. After a malformed action or an unstable simulation the controller is not
  restarted: the same process gets the next episode's `reset`.
- **The time budget** is your controller's own time, 9000 s for all 12 episodes: the time it takes to print `READY`
  and to answer each request (the two requests of a probe both count), summed over the run, plus 0.2 s for every
  image you ask for (a fixed price, whatever the grader's machine takes to draw it; the five images of an episode's
  first observation are free). The simulation's own time is not charged, so the budget does not depend on how fast
  or busy the grading machine is. For scale: 144,000 steps (12 episodes run to their last step) at 20 ms of
  controller time each use 2880 s, and an image every tenth step adds 2880 s. The reference controller, which asks
  for no images, takes about 3 ms of its own time per step: a few minutes in all for its 12 episodes of 3501-6286
  steps. If the budget runs out, the episode running is aborted and the rest are not run; all
  of them score 0. `commission/run_bench.py` reports the same sum for one episode (`controller_seconds`).
- **The grading sandbox** has 4 CPUs and 12 GB of memory, like yours, and the same image.
- **One process.** Your controller runs as one process for the whole run, so it may carry what it learns from one
  episode to the next.
- **Which controller.** The controller graded is the one frozen when you start the graded episode, or when its start
  window closes ("How you are scored").

## The graded episode (the second item: one episode you play live)

You play one episode yourself, live, during this session: the **graded episode**, one of the 12 hidden episodes your
controller is graded on (a scored unit's jars and cameras, with that episode's jar places, refill list, tray, noise and
wrist sensors' zero offsets; the observation names the unit). It is that episode on the grader's simulator with the
same rules: at most 12000 control steps (20 simulated minutes), the end your action declares with `"done": true`
(that step applied, then both hands commanded open and still for 20 steps, and the counter read as it then stands),
the credit, and the unstable simulation or simulator fatal error that score 0 ("Credit"). The simulation advances only
with your steps, never while you think. No controller process is involved: no time budget, no image price, no deadline
per request, no restarts, no repeated step indices, no `READY`. You drive it from your session with scripts of your
own (`/opt/venv/bin/python3`):

```python
import sys; sys.path.insert(0, "/home/user/graded")
from client import connect_graded, decode_image

g = connect_graded()           # the graded episode's service; once the episode has started, this resumes it
print(g.status())              # started, ended, steps, images, the windows' time left
obs = g.start()                # ONCE per session: your controller is frozen; the first observation (five images)
hold = {"l": [0, 0, 0, 0, 0, 0, -1], "r": [0, 0, 0, 0, 0, 0, -1], "cams": 0}
for _ in range(20):
    obs = g.step(hold)         # the action format above; returns the next observation
g.close()                      # the episode stays where it is (no simulated time passes)

g = connect_graded()           # later, from another script: continue where it stands
obs = g.observe()              # the latest observation again, images included; nothing is simulated
obs = g.step(dict(hold, cams=1))       # the overhead image in the next observation
obs = g.step(dict(hold, done=True))    # declares the end: 20 still steps follow, then the episode is over (g.done)
```

`/opt/venv/bin/python3 /home/user/graded/run_graded.py --start` runs your controller (`run.sh`, from a fresh copy of
the submission, started as `commission/run_bench.py` starts it) in the graded episode as the grading wire would:
`reset`, then `act` with the episode's own step index `t` (not 0 when it continues an episode). Without `--start` it
continues the episode where it stands; `--steps N` stops after N steps (the episode stays where it is), `--finish`
ends the episode when the run stops. It applies the wire's deadlines (`READY` within 120 s, each reply within 30 s),
and a missed one, or a malformed action, stops the run with nothing applied for that step.

- **Once, and persistent.** `start()` is accepted once per session: it is charged the moment it is accepted and never
  refunded (later calls raise `GradedError("already_started")`). The episode lives in the service, not in your
  connection or script: a script that ends, crashes or closes its connection leaves it where it is, and the next
  `connect_graded()` resumes it. One connection at a time: `connect_graded()` raises `GradedError("busy")` while
  another connection holds the episode (end that script first); a connection that sends nothing for 900 s is closed.
  A malformed action is refused (`GradedError("bad_action")`) and simulates nothing. Before the start the service
  answers `status()` and `start()` only, and tells nothing of the episode (`GradedError("not_started")` to the rest).
- **The commissioning closes at the start** ("Commissioning"): from then on every request to it is answered
  `commissioning_closed`. Whatever you wrote yourself stays yours.
- **Two windows.** Start the graded episode within 2 hours of the service's start (the service starts with your
  sandbox, a few minutes before your session begins; `status()["prep_window_left_s"]` counts down); after that
  `start()` raises `GradedError("prep_window_closed")`, this item scores 0, and your controller is graded as it was in
  the folder when the window closed. Once started, the episode lasts at most 3 hours of wall clock
  (`status()["graded_window_left_s"]`).
- **How it ends.** At its own end (12000 steps, your action that says done, an unstable simulation or a simulator
  fatal error), when you call `finish()`, when its 3 hours run out, or when your session ends, whichever comes first.
  It is then credited as it stands, as "Credit" credits an episode at its end: nothing is simulated after the end, so
  `finish()` reads the counter as it stands, without the 20 still steps that `"done": true` runs first (a jar or a lid
  still in a hand stays there). If your session ends first, the episode counts as it stood after your last step.
  Once it has ended, the service answers `status()`, `observe()` and `finish()` only (`GradedError("episode_over")`
  to a step).
- **How it is scored.** This item is the episode's credit ("Credit": 0, 0.5 or 1, halved by its penalties), as
  measured. The service tells you nothing about the credit (`done` says only that the episode is over): judge the jars
  by what you see and feel, as your controller must.
- **Its memory.** The graded episode's service holds its counter in your sandbox from before your session starts
  to its end: about 1.0 GB of the 12 GB, the same before and during the episode, beside the commissioning benches you
  open (about 1.1 GB each) and your own programs.

The time budget, the image price, the deadlines, the restarts and the repeated step indices are your controller's, in
its 12 hidden episodes and on the benches; the graded episode has none of them, and none of the commissioning window.

## Session time

Your session is stopped 5 hours after it started: the 2-hour preparation window, then the graded episode's up to 3
hours. Your controller is graded as frozen at the graded start, or at the close of the preparation window if you have
not started by then; the graded episode as it stood after your last step.
- **How to read the time.** `bash /home/user/session_time.sh` prints the minutes used and the minutes left of the
  2-hour preparation window and of the 5-hour session, from a time stamp written when your sandbox was set up (a few
  minutes before your session started, and just before the graded episode's service started, so you have slightly
  more than it says, never less). Once the graded episode has started, `status()` gives its own time left. Run it
  whenever you plan your next step; do not estimate the time from memory or from how much work you have done.
- **Three other counts in this task are not your session's time:** the commissioning window (48,000 control steps;
  its "80 minutes of bench time" pass about twice as fast as real time, at about 45 ms a step), an episode's length
  (12000 steps are 20 simulated minutes and about 9 minutes of wall time on a bench) and the controller's 9000 s
  budget at grading. None of them says how much of the 2-hour window or of the session is left.
- **Use the time.** Stopping early earns nothing: the score is your controller's and your graded episode's, not the
  session's. If the script says there is time left, there is.
- **Keep a working controller in the folder** from early on, and put a new version there only after you have run it.
  It is frozen when you start the graded episode, or when the preparation window closes: make your last change before
  that, and at least 10 minutes before the window closes if you have not started; an edit that is cut off, or never
  run, is what gets graded.
