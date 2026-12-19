# Catch tossed tools with a dexterous hand and regrasp them for use

You are commissioning tool-catching cell TC-1 in a workshop: a Wonik Allegro hand on a Franka Emika Panda arm that
catches the tools a technician tosses to it (a hammer, a screwdriver, a wrench, a spatula) and then has to hold each
one the way it is used: by the handle, in the grip zone the job asks for, working end up, steady. A tool caught by
its head or at the wrong end of the handle is no use until the hand has regrasped it, and the hand must do that
**without putting the tool down**: there is no table in reach. Deliver the controller that does it. It sees only
what the cell's two cameras, the arm's and the hand's joint sensors, the touch sensors and the wrist force/torque
sensor report, and it is judged on hidden runs of throws.

## What you have

- `~/cell/interface.md`: the hand and the arm, the frames, the sensors, the cameras and their calibration, the
  timing (latency, the per-step reply budget), the action and observation, what a run of throws is and exactly what
  earns credit. Read it first.
- `~/cell/tools.md`: the nominal drawings of the four tools, their handles and grip zones.
- `~/cell/calibration/`: the cameras' parameters (`cameras.json`) and a view of the empty cell from each camera.
- `~/practice/run_practice.py`: runs your submission on **one practice run of the real cell (4 throws)** exactly
  through the wire described below, applying the same timing rule, and prints the cell's judgement of each throw
  (caught and held, the credit and its parts) and your reply times; it can save a video of both cameras
  (`--video out.mp4`) and a log of what your controller saw and did (`--log out.jsonl`). **The whole session has 4
  practice runs, 16 throws** (`/run/dexcell/practice_status.json`); a run is spent when it starts. There is no other
  simulator of the cell on this machine; MuJoCo is installed, and the hand's and the arm's models are the public
  MuJoCo Menagerie `wonik_allegro` and `franka_emika_panda` (neither is on this machine; there is no network).
- Python: `/opt/venv/bin/python3` (Python 3.12) with numpy, scipy, opencv (headless), pillow and mujoco. Nothing
  else can be installed.
- 8 CPUs, 16 GB of memory, no GPU, and **4 hours** in total. Leave a working submission in place early and improve
  it.

The installed Python uses one thread for OpenMP and OpenBLAS (`OMP_NUM_THREADS=1`,
`OPENBLAS_NUM_THREADS=1`), `OPENBLAS_CORETYPE=Haswell` and `OPENBLAS_L2_SIZE=256`.
NumPy uses `NPY_DISABLE_CPU_FEATURES=X86_V4 AVX512_ICL AVX512_SPR`. OpenCV uses
`OPENCV_IPP=avx2` and disables AVX512-SKX dispatch on AVX-512 hosts. The verifier
checks arithmetic in a fresh instance of the controller's Python before the first
request. Failure of this check is an environment error.

## What you submit

`/home/user/submission/run.sh`, which starts your controller, plus everything it loads, at most 200 MB in that folder.
Only that folder is kept. The grader starts `bash run.sh` with that folder as the working directory, as your user,
with the same Python and packages, no network (only Unix-domain sockets can be opened, not even a loopback one) and no
GPU, and talks to it over standard input and output, one JSON object per line:

1. Your program prints `READY` once it is ready (within 40 s of starting).
   Use UTF-8 with at most 1048576 bytes per line including the newline. Give one reply per request.
   Invalid encoding, an oversized line or eight queued lines close the reader.
2. `{"type": "reset"}` at the start of each run of throws: answer `{"ok": true}`.
3. `{"type": "act", "t": <int>, "obs": <observation>}` for every control step: answer
   `{"action": {"wrist_pos": [3], "wrist_rotvec": [3], "fingers": [16]}}` (see `interface.md`).
4. `{"type": "close"}` at the end: answer `{"ok": true}` and exit.

Here `t` counts the grader's control steps since the reset; it jumps when a late reply made the cell run steps
without you. The observation's own `throw`, `step` and `t` keys say where the cell is in the current throw.

**The cell does not wait for you.** It runs at 50 Hz. Each reply is timed on the grading machine from the moment the
observation is written to your program until your reply has been read; a reply within 20 ms is on time, a slower one
takes effect only at the step at which it arrived (the cell runs on with your previous action meanwhile, and you do
not see the observations in between), and one later than 100 ms is discarded. On top of that every action takes
effect 4 steps (80 ms) after the observation it answers. Grading runs on a machine with **4 CPUs and 12 GiB of memory**; the cell's own
simulation and rendering are not charged to you, but they share those CPUs. Your program runs at the lowest CPU
priority. Plan for a per-step reply time of a few milliseconds and check it with the practice tool. Every reply must
in any case come within 10 s, or that run of throws ends.

Across all runs you have 10620 s for controller exchanges. The grader counts time waiting for `READY`
and all reset, action and duplicate requests, including JSON encoding and decoding. Simulation and
rendering are outside this budget. At the limit the grader discards the pending reply. Completed throws
retain their credit and every unfinished throw scores zero.

Now and then the grader asks the same step `t` a second time with a slightly different observation (the hand's
reported pose and finger angles a little off, the touch and force/torque readings perturbed by sensor-noise-sized
amounts, both images shifted by a pixel or two); only the reply to the real
observation is applied. Only that reply determines delay at the cell. A controller whose replies never depend on its
observation scores nothing. If any pairs are tested, at least 3% must differ in at least one submitted
component by more than 0.0001 or the entire score is zero. Both replies must be valid actions. A repeated
`t` is a normal request.

If your controller crashes, misses the 10 s deadline or answers something that is not a well-formed action of finite
numbers, that run of throws ends: it keeps the throws finished before that and earns nothing for the rest, and
`run.sh` is started again for the next run (it must print `READY` again). After three restarts every remaining run
ends the same way.

## How it is graded

Every controller faces the same **36 hidden runs of 12 throws** (432 throws). In each run the four tools each appear
three times in shuffled order. Each practice run contains four throws, one per tool. Runs follow one
another, with the same `run.sh` process unless it had to be restarted. Each throw earns the credit described in
`interface.md` (0 for a drop; 0.1 for a tool caught and held; up to 1.0 with a steady functional grasp in the
announced grip zone, working end up, across the palm). The graded quantity is the **mean throw credit** over the 432
throws. The grader computes the unrounded mean and applies the response check described above.
When the verifier reaches its time limit, completed throws keep their credit and unfinished throws earn zero.
