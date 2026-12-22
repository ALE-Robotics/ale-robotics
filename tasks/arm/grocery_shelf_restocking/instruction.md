# Restock a grocery shelf

You are a retail-automation engineer. A Franka Panda on a vertical lift stands in a store aisle in front of one
gondola bay of three shelves, with a tote of delivered products on a cart beside it. The job is to restock the bay
from the tote, following the store's planogram and rotating the stock by date, on bays you have not seen. The cell is
simulated, and the simulator is not in your sandbox: you have the equipment sheets and a commissioning window on three
other bays of the same kind. You are scored on **two items, equally weighted**:

1. **The controller**: a controller that restocks the bay, which you leave in `/home/user/submission/` and which the
   grader runs closed loop on the cell on 12 hidden episodes ("Deliverable and grading").
2. **The graded episode**: one of those hidden episodes, which you restock yourself, live, through the graded
   episode's service, step by step, with whatever programs you write ("The graded episode").

The controller graded is the one in `/home/user/submission/` at the moment you start the graded episode, or when its
start window closes if you have not started it by then: that folder is frozen at that moment, and nothing you change
in it afterwards counts ("How you are scored"). You have **4 hours** to prepare, shared by both items (the sheets,
commissioning, writing and testing the controller, getting ready for the graded episode); start the graded episode
within them, with your controller in place. From its start you have up to **3 hours** to play it. The session lasts
at most 7 hours (see "Session time").

**The bay.** Three shelves, five lanes each. Shelves are numbered 0-2 from the bottom; lanes 0-4 from the right as
seen from the aisle. Each shelf holds products of one height, and its headroom (from the board to the shelf above) is
that height plus 0.32-0.35 m. Each episode places the bay within a few centimetres of a nominal place, turned by up
to 5 deg, and each bay has its own board heights, depth and lane spacing. `task_card.md`, the equipment sheets, gives
the nominal place and the ranges; your cameras have to find the real ones.

**The products.** Each shelf carries two products (SKUs) of the same size class and height; two shelves of a bay may
carry products of the same class and height too, so a unit's shape does not tell which shelf it belongs to. A
product is known only by its printed look: a body colour, a label band, a logo and, on bottles, a cap colour. SKUs
may share a body colour and even a band colour; no two SKUs of a bay share all of body colour, band colour, logo
colour and logo shape. A box has a printed front, the face with the logo.

**The aisle.** The bay is one bay of a run of shelving: the run goes on to both sides, a second run stands across
the aisle, and all of those bays are stocked with other products. None of them is a product of your catalog (a
neighbouring product of the same shape differs from every catalog product in its body colour or its band), none is
part of the order, and nothing you do to them counts. Each neighbouring bay is solid from its front plane back: a
hand or a unit that goes past the side of your bay meets it. Your cameras see the neighbours beside and around
your bay; the catalog and the planogram say which products are yours.

**The dates.** Every unit carries its best-before date: a two-digit day number in dark seven-segment digits 7 mm
tall on a small light patch, on one side only. The place differs from unit to unit: any one of a box's four sides,
any angle round a can or bottle, at any height in the upper part of the unit (the task card gives the ranges).
You read it facing that side with the unit upright, and from close up: the digits' strokes are 0.8 mm wide. Units on
the shelf and in the tote stand at any turn about their axis (boxes in a lane face out), so a code may face away from
every camera.

**The order.** Every observation carries `order`:
- `planogram`: each lane's SKU, e.g. `{"0:3": "bottle0a", "1:2": "box1b", ...}` (`"<shelf>:<lane>"`);
- `delivery`: how many units the tote holds for each lane to be restocked, e.g. `{"0:3": 2, "1:2": 1}`;
- `today`: today's day number, e.g. `47`.

The first observation also carries `catalog`: one front-view image of each SKU, named as in the planogram.

**The job.** For every lane in `delivery`:
- **remove the expired units:** a unit whose day number is before `today` leaves the bay and ends standing upright
  in the tote;
- put the delivered units of the lane's SKU from the tote into the lane, together with its unexpired old units;
- **rotate the stock by date:** from the front of the lane to the back, each unit's day number is no earlier than
  the one in front of it (the earliest sells first; equal numbers in either order). A delivered unit is not always
  later than the old ones;
- leave the lane faced: its front unit within 15 mm of the shelf's front lip and, for a box, its printed front
  facing the aisle.

A lane to be restocked holds one or more old units, anywhere in its depth, not faced. Units behind the front one
are in view from the aisle, over and beside the unit in front of them, but no date code can be read from there: a
unit in a lane is 0.45 m or more from the carriage cameras, where a code's digits are at most 4 px tall and their
strokes under half a pixel. The delivery fills every
restocked lane: once its expired units are gone, the lane holds exactly as many units as fit (`task_card.md`). The
tote holds the delivery and extras: units of SKUs that no lane in `delivery` carries, which are not part of the
delivery and stay standing in the tote. At most one of its eight slots is free, often none. Only the unit at the
front of a lane can be taken out, and a unit can only be set down in front of the others, so plan where units wait:
in the tote, or in a lane being restocked (any SKU while it waits). In every graded episode the tote's free slots
alone are not enough: some unit has to be set down in a lane and taken out again before it reaches its place. Do
not disturb the lanes that are not being restocked.

## Commissioning

There is no simulator of the cell in your sandbox, and no model of it other than what `task_card.md` states. What
you can do before you hand in is what an integrator can do before a controller goes live: work on spare bays for
a limited time.

- **The benches.** A commissioning service holds three development benches, units `d0`, `d1` and `d2`: other
  bays of the same kind in the same cell (above), with SKUs of their own, none of them a scored bay, each with
  development episodes of its own (none of them a scored episode; drawn like the graded ones: the tote alone is
  not enough). `bench_bays.json` gives what was measured on these three bays: board heights, headroom, depth
  and lane spacing, and each SKU's class, size and mass. It gives no episode's stock and no unit's date. The
  service runs under another account, and its files are closed to yours. You reach it through its socket only,
  `/run/shelfbench/commission.sock`; `commission/client.py` is a client for it.
- **What it gives.** The observation a controller gets when it is graded (below), and nothing else: no pose of
  anything, no unit's identity or day number, no lane's result, no credit, and no word on how a restocking went.
  What happened on the bench you judge as your controller must: from the cameras, the hand and the wrist.
- **Its requests.**
  - `reset(unit, episode)` stages a bench: development episode `episode` (0 to 23) of that unit. The same unit
    and number stage the same bench again: the same bay pose, planogram, delivery, stock and dates, and the same
    noise for the same sequence of requests (the offsets of a `probe` copy aside).
  - `step(action)` runs one control step and returns the observation.
  - `look(cams)` returns the cameras' images now, without a step.
  - `probe()` returns a perturbed copy of the last observation, as the grader's repeated requests carry (below).
  - `status()` returns the window's count.
- **How an episode ends there.** As a graded one does: when your controller sends `[0]`, when the step count
  reaches 9000, or at an unstable simulation. The service does not say whether a lane is correct. An episode your
  controller ends with `[0]` stops using the window there (`run_bench.py --max-steps N` stops a run earlier). A
  unit that fell stays where it landed until the bench is staged again. `look` still answers on a bench whose
  episode is over, until it is staged again.
- **The window.** 54,000 control steps in all, which is 90 minutes of bench time at 10 Hz: six restocking
  allowances. A whole restocking takes several thousand steps, so the window holds few whole runs: test the parts
  of the job, and plan what a whole run is spent on. Staging a bench costs 300 steps (half a minute to set it up;
  the scene's 20 settling steps are part of it), each step after it one; `[0]` runs no step and costs none. The
  count is kept by the service and survives reconnects; `/run/shelfbench/commission_status.json` shows it. Once
  it is used up, every `reset` and `step` answers `commissioning_window_used` (a `reset` needs the 300 steps of its
  staging and one more). Nothing gives steps back.
- **Benches at a time.** Two connections, each with one bench; a third is answered `busy`. A connection silent
  for 120 s is closed. The benches run on your sandbox's CPUs; a control step takes about 30 ms of wall time,
  on one bench as on two; a bench's first images (with the catalog) take about 15 s, 20 s on two benches at once,
  and a later image 0.1 to 0.3 s.
- **At grading** the service is not there: your controller meets the scored bays with what is in its folder.
- **When the graded episode starts**, commissioning ends for the rest of the session: an open bench ends where it
  stands (its steps are counted), and every request but `close`, on an open connection or a new one, is answered
  `commissioning_closed` (`/run/shelfbench/commission_status.json` then says `"commissioning_closed": true`). A
  controller is commissioned before it goes live, not during its graded run, so commission first.

`commission/run_bench.py` runs your submission folder on a development bench the way the grader runs it (a fresh
copy, `bash run.sh`, the grading wire with its repeated requests, its deadlines and the 9000-step allowance). It
reports how the episode ended, the steps, your controller's time against the grading budget and the
repeated-request check; it cannot say whether a lane is correct. `--images DIR` saves what the cameras show at
the start and at the end. It runs one episode in one controller process, where the grader runs all 12 episodes
through one process with a `reset` between them (the last bullet of "Grading"), so it does not test a controller
that carries something from one episode into the next. It starts the controller before it stages the bench: a
controller that does not start costs no bench time.

## What is in your home directory

| Path | What it is |
|---|---|
| `task_card.md` | The equipment sheets: the robot on its lift and its control, the cameras, the bay series, the products and their date codes, what a hand meets, the cart and tote, the episodes; sizes, nominal places and ranges. |
| `bench_bays.json` | The three commissioning bays (d0, d1, d2): what was measured on each. |
| `commission/client.py` | Client of the commissioning service (`Bench`: `status`, `reset`, `step`, `look`, `probe`, `close`); and of the graded episode (`connect_graded`, see "The graded episode"). |
| `commission/run_bench.py` | Runs your submission on a development bench over the grading wire. |
| `commission/run_graded.py` | Runs your submission in the graded episode over the grading wire (see "The graded episode"). |
| `session_time.sh` | Prints the minutes of your session used and left, and of the 4-hour preparation window (see "Session time"). |
| `helpers/wire_skeleton.py` | Optional boilerplate for the wire (no control logic); copy it into your submission to use it. |

Python is `/opt/venv/bin/python3` (MuJoCo 3.16, numpy, scipy, OpenCV, Pillow; robosuite 1.5.2's model files, the
Panda's among them). There is no network. Your sandbox has 4 CPUs and 12 GB of memory; the grading sandbox has
the same. A development bench takes about 1.3 GB and one CPU, more while it draws images. The graded episode's
service runs in your sandbox too: before the graded episode starts it holds about 0.3 GB; once it has started, its
episode takes about 1.3 GB and one CPU, as a bench does (the benches are closed by then).

The graded bays are other bays (their own board heights, depth and lane spacing, within the sheets' ranges) with
other SKUs (other looks), and nothing but the observation is given for them. The three commissioning bays were
drawn separately over the same ranges: a commissioning bay shows what the series is like, not what a scored
bay's values are.

## Credit

Each episode's credit (0 to 1) is computed from the simulation when the episode ends. A unit **stands in a lane**
when its centre is within 30 mm of the lane's centre line, between the lip and the back panel, resting on that
lane's board (its centre within 12 mm of its resting height) and tilted less than 10 deg.

An episode earns credit only when **every** lane in `delivery` is correct. A delivery with a lane left wrong is not
done: that episode's credit is 0, whatever else was achieved in it. In an episode whose lanes are all correct:

- **Correct lanes, 0.7.** A lane is correct when the units standing in it are exactly its unexpired old units and
  the delivered units of its SKU, in date order (above). Anything else is a wrong lane: a unit missing, an expired
  unit or a unit of another SKU in it, two units out of order.
- **Facing, 0.2**, split evenly over the lanes in `delivery`: a lane whose front unit's front face is within
  15 mm of the lip's inner face; for a box, its printed front also faces the aisle (its yaw within 20 deg of the
  bay's).
- **Kept, 0.1**: every unit of the lanes not in `delivery` within 20 mm of where it started, no unit anywhere lying
  down (tilted more than 45 deg) or on the floor, and every expired unit and every extra standing upright in the
  tote. A unit stands upright in the tote when its centre is inside the tote's inner rectangle, it rests on the
  cart's top (its centre within 12 mm of its resting height) and it is tilted less than 10 deg; it is on the floor
  when its centre is lower than 0.2 m.

An episode ends:
- when your controller sends the action `[0]` (finished);
- when the step count `t` reaches 9000: the restocking time allowance, 15 simulated minutes at the 10 Hz control
  rate. The count includes the 20 steps in which the scene settles before your first observation (which carries
  `t` = 20), so a controller has 8,980 actions. An episode that is not finished by then is scored as it stands;
- at an unstable simulation (an arm joint faster than 8 rad/s, or a product faster than 10 m/s), which scores 0.
  A unit that is dropped and falls is not one: it lies where it lands, the episode goes on, and it counts as any
  other unit that is not where it belongs.

Your controller's result is the mean credit over its 12 graded episodes, and the graded episode's is its credit ("How
you are scored"). (The grader also records, beside the controller's, the mean the same episodes would have under the
earlier rule in which each correct lane earned its share; that number is reported, never scored.)

## Session time

- This session is stopped 7 hours of wall-clock time after it started: the 4-hour preparation window, then the
  graded episode's up to 3 hours. Your controller is graded as it is in `/home/user/submission/` when you start the
  graded episode, or when the preparation window closes if you have not started by then (only if the session ends
  before the window closes, as it is then): keep a complete, runnable submission there from early on and replace it
  as you improve it. The graded episode counts as it stood after your last step.
- The only clock for these limits is the wall clock. `bash /home/user/session_time.sh` prints the minutes used, and
  the minutes left of the preparation window and of the session, from a time stamp written when your sandbox was set
  up (moments before your session started, and just before the graded episode's service started, so you have
  slightly more than it says, never less); `date` shows the same clock. Once the graded episode has started, its
  `status()` gives the graded window's own time left. Run the script when you begin, again before every decision
  that depends on the time left, and whenever you pick the work up from notes or from a summary of what was done. Do
  not estimate the time used from how much you have done.
- Three other counts in this task are not your session's time: the commissioning window (54,000 control steps;
  its "90 minutes of bench time" pass at about 30 ms a step, faster than real time), an episode's length
  (9000 control steps, 20 of them the scene's own, are 15 simulated minutes and about 5 minutes of a bench's wall
  time, your controller's own time on top) and the controller's 9000 s budget at grading. None of them says how
  much of the preparation window or of the session is left.

## Observation and action

The controller runs at 10 Hz. The observation is a JSON object:

- **Robot:** `t` (step), `unit` (the unit's id), `q` and `dq` (7 joint angles and velocities), `lift` (the robot
  base's height, m), `ee_pos` and `ee_quat` (the gripper site, wxyz), `gripper` (the fingers' opening, m), `wrench`
  (the wrist's force and torque in the world frame, with noise: 0.3 N, 0.03 N m).
- **Cameras:**
  - `T_world_<cam>`: 4 x 4 pose in the OpenCV convention (x right, y down, z forward);
  - `K_<cam>`: intrinsics, a pixel's centre at its index + 0.5;
  - `<cam>`: the image, `{"dtype": "uint8", "shape": [H, W, 3], "b64": ...}`.

  The four cameras are `left` and `right` (400 x 300, on the lift's carriage beside the robot, looking into the
  shelf in front of it: they ride with the lift), `wrist` (256 x 192, on the hand) and `overview` (640 x 480, fixed,
  behind the robot). An image is empty (`[0, 0, 3]`) unless the previous action asked for it; the first observation
  has all four. There is no depth image. The images are drawn by a rasteriser on the CPU, with an image light and
  no cast shadows, the same on a commissioning bench as in the graded run, each with a little sensor noise. A date
  code is a printed label lying flat on the unit's side. An episode's first image takes the cell about 15 s (the
  scene is built then), a later one 0.1 to 0.3 s; neither is charged to your controller beyond the fixed price per
  image below.
- **The order:** `order` (above); on the first observation only, `catalog` (128 x 128 images, the same encoding).

The action is a JSON list in one of four shapes:

- 9 numbers `[dx, dy, dz, drx, dry, drz, grip, dlift, cams]`: the operational-space controller moves the gripper
  site's target by (dx, dy, dz) m (clipped to 0.03 m) and turns it by the rotation vector (drx, dry, drz) rad
  (clipped to 0.2 rad), both in the world frame. `grip` runs from -1 (fully open, 80 mm) to +1 (closed). `dlift`
  moves the lift's set point by up to 0.01 m (within 0.05-1.30 m); the hand's target rides with the base.
- 16 numbers: the same, then seven joint angles. These are the posture the controller's null space pulls the arm
  toward from now on (the start posture until you set one).
- 10 numbers `[q1..q7, grip, dlift, cams]`: a joint step. A gravity-compensated joint PD moves toward q, each
  joint's target at most 0.1 rad from its current angle. q also becomes the null-space posture.
- `[0]`: finished; the episode ends and is scored.

`cams` is a bitmask of the images the next observation carries: 1 left, 2 right, 4 wrist, 8 overview. Images are
large (the overview alone is about 1.2 MB on the wire), so ask for one only when you need it.

## How you are scored

The score is the mean of the two items, each its measured score: your controller's (the mean credit over the 12
hidden episodes, "Deliverable and grading") and the graded episode's (its credit, "The graded episode"). The reward
is that mean itself.

**The freeze.** The controller graded is the one in `/home/user/submission/` at the earlier of two moments: when you
start the graded episode (before anything of it is shown), or when its start window closes (4 hours after the
service's start, below) if you have not started it by then. At that moment the graded episode's service copies the
folder out of your reach (regular files and folders only, symbolic links skipped; with more than 5000 files or
200 MiB, or more than 20,000 entries or 32 levels of folders, nothing is copied and the controller scores 0), and the
grader runs that copy. Nothing you change in the folder afterwards counts, so the controller can use neither what you
see in the graded episode nor the time after the window: finish it before you start. Only if your session ends
before the start window closes, without a start, is the controller graded the one in the folder when the session
ends.

**Commissioning** (the benches, above) closes when the graded episode starts.

## The graded episode (the second item: one episode you restock live)

You restock one episode yourself, live, during this session: the **graded episode**, one of the 12 hidden episodes
your controller is graded on (a scored bay with its own SKUs, that episode's bay pose, planogram, delivery, stock,
dates and noise; none of the commissioning bays). It is that episode on the grader's cell with the same rules: at
most 9000 steps (the scene's 20 settling steps included), the end at `[0]`, the credit ("Credit"), and an unstable
simulation or a simulator error that scores 0. The observations are the ones your controller gets when it is graded
(the first one with all four images and the catalog; `unit` names the scored bay). The simulation advances only with
your steps, never while you think. No controller process is involved: no time budget of your own time, no image
price, no deadline per request, no restarts, no repeated requests, no `READY`. A malformed action is refused
(`GradedError("bad_action")`) and simulates nothing, where in grading it would score the episode 0. Before the
episode has started the service answers `status()` only, which names no bay. You drive it from your session with
scripts of your own (`/opt/venv/bin/python3`):

```python
import sys; sys.path.insert(0, "/home/user")
from commission.client import connect_graded, decode_image

g = connect_graded()           # the graded episode's service; once the episode has started, this resumes it
print(g.status())              # started, ended, steps, images, the windows' time left
obs = g.start()                # ONCE per session: your controller is frozen, commissioning ends; first observation
for _ in range(20):
    obs = g.step([0, 0, 0.01, 0, 0, 0, -1, 0, 0])   # the action format above; returns the next observation
g.close()                      # the episode stays where it is (no simulated time passes)

g = connect_graded()           # later, from another script: continue where it stands
obs = g.observe()              # the latest observation again, images included; nothing is simulated
obs = g.step([0, 0, 0, 0, 0, 0, -1, 0, 1])          # the left image in the next observation
g.finish()                     # ends the graded episode now
```

`/opt/venv/bin/python3 /home/user/commission/run_graded.py --start` runs your controller (`run.sh`, from a fresh copy
of the submission) in the graded episode as the grading wire would: `reset`, then `act` with the request index the
grader would send there (the actions applied so far in the episode, 0 at its start; the observation's own `t` counts
the 20 settling steps too). Without `--start` it continues the episode where it stands; `--steps N` stops after N
steps (the episode stays where it is), `--finish` ends the episode when the run stops. It applies the wire's
deadlines (`READY` within 120 s, each reply within 30 s), and a missed one stops the run with nothing applied for that
step; so does a malformed action.

- **Once, and persistent.** `start()` is accepted once per session: it is charged the moment it is accepted and never
  refunded (later calls raise `GradedError("already_started")`); building the episode takes about 15 s. The episode
  lives in the service, not in your connection or script: a script that ends, crashes or closes its connection leaves
  it where it is, and the next `connect_graded()` resumes it. One connection at a time: `connect_graded()` raises
  `GradedError("busy")` while another connection holds the episode (end that script first); a connection that sends
  nothing for 900 s is closed.
- **Commissioning ends when the graded episode starts.** The moment `start()` is accepted, the commissioning service
  ends any open bench and refuses every request for the rest of the session (`BenchError("commissioning_closed")`).
  What is yours stays available: the equipment sheets, `bench_bays.json`, your own programs and everything you wrote
  or recorded.
- **Two windows.** Start the graded episode within 4 hours of the service's start (the service starts with your
  sandbox, moments before your session begins; `status()["prep_window_left_s"]` counts down); after that `start()`
  raises `GradedError("prep_window_closed")`, this item scores 0, and your controller is graded as it was in the
  folder when the window closed. Once started, the episode lasts at most 3 hours of wall clock
  (`status()["graded_window_left_s"]`).
- **How it ends.** At its own end (`[0]`, 9000 steps, an unstable simulation or a simulator error), when you call
  `finish()`, when its 3 hours run out, or when your session ends, whichever comes first. It is then credited as it
  stands, as "Credit" credits an episode at its end: nothing is simulated after the end. If your session ends first,
  the episode counts as it stood after your last step. Once it has ended, the service answers `status()`,
  `observe()` and `finish()` only (`GradedError("episode_over")` to a step).
- **How it is scored.** This item is the episode's credit ("Credit": 0 unless every lane in `delivery` is correct,
  then 0.7 to 1). The service tells you nothing about the credit (`done` says only that the episode is over): judge
  the bay by what you see and feel.

The time budget, the image price, the deadlines, the restarts and the repeated requests are your controller's, in its
12 hidden episodes and in a run of `commission/run_bench.py`; the graded episode has none of them.

## Deliverable and grading

Put your controller in `/home/user/submission/` with a `run.sh`. Grading runs in a fresh sandbox that holds only
that folder (at the same path, at most 5000 files and 200 MiB, else the run scores 0) and the image's Python.
Nothing else of your home directory is there: not the equipment sheets, `bench_bays.json`, the commissioning client
or `helpers/`, and the commissioning service does not run. Copy into the submission everything the controller
imports or reads (your own modules, any data). `commission/run_bench.py` runs a fresh copy of your submission with a
home of its own, but in your sandbox, where every file of your home still exists: it cannot show a controller that
reads a file outside its folder by its full path (such as `/home/user/bench_bays.json`), which works there and fails
at grading. The grader starts the controller with `bash run.sh` in that folder, as your user, with only local
(AF_UNIX) sockets and at the lowest scheduling priority (`nice` 19, as `commission/run_bench.py` starts it: the
controller and anything it starts yield to the simulation and the drawing, which run between its replies), and speaks
one JSON object per line on its stdin and stdout:

- your controller prints `READY` within 120 s (a controller that never does scores 0 on every episode);
- `{"type": "reset"}` → `{"ok": true}` (an episode starts);
- `{"type": "act", "t": t, "obs": {...}}` → `{"action": [...]}`, within 30 s;
- `{"type": "close"}` → `{"ok": true}`, then exit.

Stdout carries only these messages (a reply line longer than 4 MiB ends the episode); write logs to stderr. `run.sh`
starts with only `PATH`, `HOME`, `LANG` and the numerics variables below set: export anything else you need there
(to render with MuJoCo, `MUJOCO_GL=osmesa`).

**Numerics.** So that a controller computes the same on every machine, `run.sh` is started, at grading and by
`commission/run_bench.py`, with `OPENBLAS_CORETYPE=Haswell`, `OPENBLAS_L2_SIZE=256`,
`NPY_DISABLE_CPU_FEATURES="X86_V4 AVX512_ICL AVX512_SPR"`, `OPENBLAS_NUM_THREADS=1`, `OMP_NUM_THREADS=1` and
`OPENCV_IPP=avx2` (and `OPENCV_CPU_DISABLE=AVX512-SKX` on a CPU with AVX-512); every `/opt/venv` Python sets the
same defaults by itself when they are missing. Leave them as they are: with other values your controller may act
differently on the grading machine than it did here.

**Probes.** About 1 % of steps are asked twice with the same `t`: the real observation and a slightly perturbed copy
(joints by up to 1 mrad with the poses recomputed, force by up to 0.2 N; images unchanged), in a hidden order. Only
the reply to the real one is applied. A pair in which both replies command no motion (`[0]`, or 9 numbers whose
first six and eighth are all zero, within 1e-9) is not counted either way. If fewer than 10 % of the other pairs
get replies that differ (two replies of the same length, apart by more than 1e-4 in some number; two replies of
different lengths do not count as differing), the whole run scores 0: a controller that ignores its
input, answers a repeated `t` from a cache, or commands a fixed absolute joint target (the same 10 numbers whatever
it is told) fails. Which steps are probed depends only on the episode, not on
your replies.

**Grading.**
- There are 12 episodes: 2 for each of 6 hidden units (bays with their own SKUs), a fixed hidden set (each
  episode's seed is the same for every submission, so are its bay pose, planogram, delivery, old stock and noise),
  in a hidden order (the observation names the unit).
- Before the first episode the grader draws one test image of each camera and the catalog; that is its own time,
  not your controller's.
- A crash, a late reply, a malformed action, an unstable simulation or a simulator error scores the episode 0. After 3 restarts the
  remaining episodes score 0.
- The controller graded is the one frozen when you start the graded episode, or when its start window closes ("How
  you are scored").
- Your controller has a budget of 9000 s of its own time over the whole run: the time the grader waits for `READY`
  (at the first start and after a restart) and for each of your replies, plus 0.1 s for every image an applied
  action asks for (a fixed price, whatever the grading machine takes to draw it). The simulation's own time is not
  counted. An episode still running when the budget runs out is aborted (scores 0), and the episodes after it
  score 0. `commission/run_bench.py` counts the same way for one episode and prints `controller_seconds`.
- The whole run scores 0 if the grader cannot stop every process your submission left running (when it starts
  and when the last episode is over: do not start anything that respawns or detaches itself to survive a kill).
- Your processes cannot open an internet socket (the call fails). On a grading machine where that guard cannot be
  installed, an internet socket of yours scores the whole run 0.
- Your controller is one process for the whole run, so it may carry what it learns about a unit from one episode
  to the next.
