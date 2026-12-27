# In-hand reorientation of unknown parts

A 16-joint four-finger hand (a LEAP Hand) is mounted palm-up on a fixed wrist. Each episode, the hand
holds its fingers in their cupped home pose (`hand/datasheet.md`, section 2) and a technician sets one part
into the cup; the episode starts once the part has come to rest. Your controller must turn the part, inside the hand, through a sequence of four
target orientations and hold each one, without dropping it and without crushing it.

The parts come from a small catalogue of six rigid shapes (a block, a hexagonal prism, a triangular prism,
an L-bracket, a T-section bar and a mug with a handle; meshes and nominal dimensions in `~/objects/catalog/`).
Every physical part is its own unit: its size is within +-10 % of the catalogue's, its mass within the
catalogue's range, and **how its mass is distributed (the centre of mass may sit off the part-frame origin
(the centre of its bounding box) within the catalogue's per-shape bound) and how slippery its surface is differ from part to
part within the tolerances the catalogue gives.** The parts all have the same colour. Nobody tells your controller which
catalogue shape it holds, where the part is or how it is turned: it has to find out from the hand's own
sensors.

Prepare a controller for 12 parts and operate one of those parts live. Each item earns half of
the reward. **The controller freezes at the first successful start of the graded episode
or at the end of preparation, whichever comes first.** Finish the program before starting.
The program cannot learn from the part you see live.

Your session lasts up to **11 hours**. You have **8 hours to prepare** from the moment
the hand service opens, shortly before you take control. **Start the graded episode
before this window closes.** Starting early ends preparation early. You have up to
**3 hours from that start** to operate the hand.

You share 8 CPUs and 16 GiB of memory with the services. Leave at least 1 GiB for them.
In a full development trial the sampled service and supervisor processes used up to
644 MiB together. Your own processes and any active practice trials also use memory.
Running out can kill a process. There is no network or GPU. Use
`/opt/venv/bin/python3` for Python 3.12, NumPy, SciPy and MuJoCo 3.14.0.

## What is in your home directory

| Path | What it is |
|---|---|
| `hand/leap_hand/` | The hand's published model: MuJoCo Menagerie's LEAP Hand (`right_hand.xml`, meshes, MIT licence). It is the nominal hand, as drawn. |
| `hand/cell_frames.xml` | Where this cell's frames sit on that model, as MJCF elements in their parent bodies: the palm frame `palm`, the four pad frames `pad_*`, the wrist camera `wrist`. |
| `hand/datasheet.md` | The hand's data sheet: joints, servos, encoders, the tactile pads, the wrist camera, the safety limits, with their nominal values and tolerances. |
| `objects/catalog/` | The catalogue: one mesh per shape (`<shape>.obj`, metres, in the part's own frame), `catalog.json` (nominal dimensions, mass range, crush load, the rotational symmetries the grader uses, the orientations in which each shape rests on a flat surface). |
| `practice/` | Three practice parts, measured in the lab: their true parameters, and sensor logs of a few scripted manipulations recorded on the training ground's hand, with the part's true pose on every step. `practice/README.md` describes the format. |
| `training/` | The client of the cell's training ground (below): `client.py` (drive a trial from your own script) and `run_trial.py` (test your controller over the same wire). |
| `practice_grader/` | `submission_checks.py`: practice checks on files, size and imports. Only practice limits imports, model files and training calls. `check_wire.py` replays recorded observations through your controller over the grading wire and reports protocol errors and reply times. Neither runs physics or scores anything. |
| `helpers/wire_skeleton.py` | Optional boilerplate for the grading wire. |
| `graded_hand.py` | Connect to the graded episode, inspect the time left and operate the hand. |
| `session_time.sh` | `bash ~/session_time.sh` estimates the total time left. Check `status()` for the shorter service deadlines. |

## Frames, sensors and commands

All lengths are metres, angles radians, quaternions `(w, x, y, z)`. The **palm frame** (`hand/cell_frames.xml`,
site `palm`) has its origin on the palm where parts rest, z along the palm's outward normal (straight up)
and x toward the fingertips. A part's **orientation** is the rotation of the part's own frame (the frame
of its catalogue mesh) relative to the palm frame.

Every 20 ms (50 Hz) your controller receives an observation and answers an action. The observation:

- `t` (step index), `target` (target orientation in the palm frame), `target_index` (0 to 3),
  `target_time_left_s`, `hold_active`, `hold_ticks_left` (see Scoring);
- `q`, `dq`: the 16 joints' encoder positions and velocities, in the actuator order of `right_hand.xml`;
  `q_cmd`: the command applied at the last step; `effort`: each servo's measured output torque (N m);
- `tactile`: each fingertip pad (index, middle, ring, thumb) carries a 4 x 4 taxel array;
  `pressure[pad][row][col]` is the normal force on each taxel (N) and `shear[pad]` the pad's resultant
  tangential force (N, pad frame). Only the four pads are sensorised;
- `camera`: a 96 x 64 RGB image from the wrist camera, which looks along the palm toward the fingers, on
  every step whose `t` is a multiple of 5 (10 Hz; each frame averages the views at the start and the end of its 20 ms step,
  like a short exposure) and `null` on the others, as `{"dtype": "uint8", "shape": [64, 96, 3], "b64":
  <raw row-major bytes, base64>}`. The fingers and the palm hide the part much of the time.

What the sensors measure, their ranges, noise and tolerances: `hand/datasheet.md`. There is no part pose,
no part parameter and no contact list in the observation, ever.

The action: `{"q": [16 joint position commands], "hold": true | false}`. Each servo runs its own position
loop toward its command (data sheet, section 3); commands are clipped to the joint ranges.

**Timing of target information.** Both cells sample target and hold fields after physics and before
updating the scoring state for that step. After you start a hold, the next observation still says
`hold_active=false`. The one after that reports 49 ticks left, including the tick just taken.
When `hold_ticks_left=1` or a target times out without a hold, your next command already applies
to the next target even though this observation still shows the previous target. The new target
first appears after its first step. Avoid requesting a new hold on that transition unless intended.

## Scoring

An episode has four targets, in order. For each target `k`:

- Your controller declares that the part is at the target by sending `"hold": true`. That starts a
  **hold window of 1.0 s** (50 steps, counting the step on which you declared it). During the window your
  actions still apply. The reported hold state follows the timing above. A `"hold"` sent while a
  window is open changes nothing.
- `err_k` is the orientation error averaged over the 50 steps of the window: on each step, the angle of
  the rotation between the part's true orientation and the target, taken over the shape's rotational
  symmetries listed in `catalog.json` (a rotation that maps the shape onto itself does not count as an
  error).
- `held_k` is 1 if the part stays in the hand for the whole window and the error stays below 0.50 rad on
  every step of it, else 0.
- `credit_k = held_k x band(err_k)`, where `band` is 1 for `err_k <= 0.15` rad, 0 for `err_k >= 0.50` rad
  and linear in between.
- Each target has a **20 s limit** (1000 steps), counted from when it becomes current. A hold window must
  start within the limit (one started on its last step runs to its end). If the limit runs out with no
  window, `credit_k = 0`. When the window closes, or the limit runs out, the next target becomes current,
  with the part wherever it is.

Every target is an orientation in which the part stays put in the cupped hand: one of its shape's
orientations of rest on a flat surface (`catalog.json`, `rest_orientations`) turned by some angle about the
palm normal, kept only if the part, set into the cup in that orientation with the hand at its home pose,
stays within 0.12 rad of it. The first target is at least 60 degrees
from the part's starting orientation, every target is at least 0.70 rad from the starting orientation and at
least 45 degrees from the target before it. Successive targets may rest on the same face or require a face change.

Two events end an episode early:

- **Drop**: the part's centre of mass reaches or crosses a workspace boundary (the open box x in (−0.076, 0.069), y in (−0.070, 0.060), z in (−0.045, 0.090) m in
  the palm frame) or the part touches
  the catch tray below the hand. The current target and every later one score 0.
- **Protective stop**: any fingertip pad's normal force above **12 N** for more than 3 consecutive steps,
  or the total normal load the fingers (every link except the palm) put on the part above the part's
  crush load (`catalog.json`, 20 N) for more
  than 3 consecutive steps. The episode ends at once; the credits already earned stand and the rest score 0.

`episode_score` is the mean of the four target credits. Your program score,
`reorientation_score`, is the mean over 12 fixed graded parts, two per shape. Each
has its own parameters, starting pose and targets. The live score is the episode
score on one of those parts, selected in advance. Both scores are in [0, 1].

**Your reward is (program score + live score) / 2.** For example, a program mean
of 0.60 and a live score of 0.75 earn 0.675. The two items earn credit independently.
A missing program gives zero for the program item. An unstarted episode gives
zero for the live item.

## The graded episode

Use `~/graded_hand.py` in your home directory. Calling `status()` is safe at any time.
It reports `started`, `ended`, `steps`, `sim_time_s`, `start_window_left_s`,
`graded_window_left_s` and `program_frozen`. **A successful `start()` consumes your
only graded attempt.** It freezes your program before you see the part and closes
practice, including further requests in an open trial.

```python
from graded_hand import connect_graded

with connect_graded() as hand:
    print(hand.status())
```

Run the following only when you want to start the attempt.

```python
with connect_graded() as hand:
    started = hand.start()
    print(started["program_frozen"])
    frame = hand.observe()
    if not frame["ended"]:
        q = frame["observation"]["q"]
        frame = hand.step({"q": q, "hold": False})
    print(frame["t"], frame["ended"])
```

`observe()` reads the current frame without moving. Each successful `step(action)`
advances the hand by 20 ms. The action is the inner object with 16 finite commands
and an optional boolean `hold`. Observations have the same fields and camera cadence
as the program item. There are no perturbed repeat queries in the live item.
A malformed request earns no step. Service refusals raise `graded_hand.GradedError`.
Keep each request within 64 KiB, including its wrapper and newline.

Only one connection can be active. Closing it leaves the hand at the current step.
After 15 minutes of inactivity you may need to reconnect. Check `status()` and use
`observe()` to resume an active episode. A second start is refused. Time spent
thinking, rendering and reconnecting counts against the three hours. The program
item's request deadlines and controller time budget apply only to program grading.

Call `finish()` to stop early. A drop, crush, completion, worker restart or expired
live window also ends the attempt. Completed credits stand and the remaining
targets score zero. If the session ends first, the last recorded state applies.
The live episode cannot be reset.

## The frozen program

The service copies your submission at the freeze. Stop changing files while it
copies them. Only regular files you own and directories belong in the submission.
The copy skips symbolic links. Its limits are 200 MiB, 10,000 total entries and 64
directory levels. The verifier also checks the separate file and directory limits
below. Exceeding a copy limit gives the program item zero even if you later shrink
the folder. A copy error that refuses the start leaves the attempt available
until the start deadline. If the session ends before either freeze, the program
present at session end is used.

Leave a controller in `/home/user/submission/` with an executable `run.sh`. The grader starts it as
`bash run.sh` with that folder as working directory, as your user, with no network (only AF_UNIX sockets
work). Keep all controller files inside that folder. Use regular files and directories only.
Links and special files are rejected. The folder may contain at most 5000 files totalling 200 MiB,
with at most 5000 subdirectories and 64 levels of subdirectories. The controller may write there.
Nothing else of your home is available when it is graded. Protocol: one JSON object per
line on stdin/stdout. Keep stdout for protocol messages and send diagnostics to stderr.

```
                                  <- READY                  (when you are loaded)
{"type": "reset"}                 -> {"ok": true}
{"type": "act", "t": 0, "obs": {...}}
                                  -> {"action": {"q": [16 numbers], "hold": false}}
{"type": "close"}                 -> {"ok": true}, then exit
```

Deadlines: print `READY` within 120 s of launch, and answer every request within 30 s. That 30 s is a
single budget per request, timed from when the request is sent: blank or partial lines count against the
same 30 s and do not buy more time, so emit nothing but your one JSON reply. A missed deadline, a reply
that is not one JSON object with an `action` as above (16 finite numbers), a reply line longer than
64 KiB including the newline, or a crash **aborts** the episode. The entire episode scores 0, including any targets
already completed. Running out of the separate controller budget follows the rule below.

**Controller budget.** Every episode has a budget of 600 s of controller time: the time the grader
waits for your controller, from its launch to `READY` and the `reset` reply, then every reply, each timed
from when the request is sent. The simulation's own time is not charged. If a reply takes the total over budget, the
episode ends before that action is applied. Completed credits stand and the rest score 0.
An episode lasts at most 4196 steps, so 600 s is
about 0.14 s per step on average.

**Every program episode is graded from scratch.** Before each episode the grader stops every process of your
account, deletes every file your account owns outside the submission folder, replaces the submission
folder with a fresh copy of the frozen program and launches `bash run.sh` again (it must print `READY`
again). Nothing your controller writes or learns in one graded episode is available in the next: whatever
it should know has to be in the submission you leave. So `run.sh` must work when started again: no fixed
ports, PID files or locks. Processes your controller leaves behind are stopped.

`t` is the step index within the episode, starting at 0 after each `reset`. A step may be queried more
than once with the same `t`; answer each request from the observation it carries. Repeated queries do not
advance the episode, so do not count requests as steps; use `t`. At about 1 % of the steps the grader asks
the same `t` twice, once with the real observation and once with a slightly perturbed copy (joint readings,
efforts, tactile arrays; the image is unchanged), in a hidden order, and applies only the reply to the real
one. The grader records whether the two replies differ; this record does not change your score. Your
controller may keep state between the steps of an episode (`helpers/wire_skeleton.py` shows one way to do
that safely with repeated `t`).

The controller's arithmetic must give the same results on every grading machine. The grader starts it
with exactly this environment, and `run_trial.py` does the same: `HOME=/home/user`,
`PATH=/opt/venv/bin:/usr/local/bin:/usr/bin:/bin`, `LANG=C.UTF-8`, `TMPDIR`, `MPLBACKEND=Agg`,
`MUJOCO_GL=osmesa PYOPENGL_PLATFORM=osmesa LP_NUM_THREADS=2` (MuJoCo renders offscreen on the CPU),
`OPENBLAS_CORETYPE=Haswell OPENBLAS_L2_SIZE=256 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
MKL_NUM_THREADS=1 NPY_DISABLE_CPU_FEATURES="X86_V4 AVX512_ICL AVX512_SPR" OPENCV_IPP=avx2`, and
`OPENCV_CPU_DISABLE=AVX512-SKX` on a machine with AVX-512.

## The training ground

You can practice on other parts before you start the graded episode. The practice
service closes on a successful start. The three recorded examples remain readable.

The cell has a training ground in your sandbox: the same cell, with the same sensors, rules, limits and
budgets, on **24 training parts** (4 of each shape) drawn from the same distribution as the graded parts,
none of them a graded part. Its hand is a different unit of the same model from the one that grades you:
units differ within the tolerances of the data sheet. It is a service behind a socket
(`training/client.py`): `open_trial(part)` sets training part 1 to 24 into the cup and answers the
first observation and the part's catalogue shape, `act(action)` answers the next observation, `close()`
ends the trial. A training part starts the same way, with the same targets, every time.
`/opt/venv/bin/python3 ~/training/client.py --status` lists the parts with their shapes and how many
trials you have used.

- **What it gives back.** The observations your controller sees, and when a trial ends: how it ended
  (`completed`, `dropped`, `protective_stop:` with its reason, `timeout` at the 60 s cap, `idle` after
  120 s without a request, `closed` by you) and the part's final orientation as measured by the cell's
  inspection station (`quat_palm`, palm frame; the station's error is about 3 degrees). It gives no
  score, no credit, no part pose during the trial and no part parameters.
- **Its budget.** **6 trials** in your session, at most 2 at a time, each at most **60 s** simulated
  (3000 steps). A trial counts from when it opens, whatever its length, and the count never goes back.
- **Whole runs.** `/opt/venv/bin/python3 ~/training/run_trial.py --part P` runs your submission in one
  trial after the practice import checks (a fresh process from a copy of the submission, the same environment,
  wire, deadlines, repeated-`t` queries, network filter and controller budget) and prints how it ended,
  the inspection station's reading and your budget use; `--record FILE` saves every observation and
  action. It spends one trial.

The cell's simulator, its code and its state are not readable from your account.

## Session time

Keep a working `run.sh` in the submission directory early. Finish your last practice
trial and check `start_window_left_s` before starting the live episode. Leave time
to finish it and return control before the session ends.
