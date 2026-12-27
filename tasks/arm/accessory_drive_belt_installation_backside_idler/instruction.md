# Fit an engine's accessory belt (backside idler, tensioner on the slack side) with two Franka Pandas, by touch, force and camera

You are the automation engineer of a compact-engine dressing line. Its belt station fits the poly-V accessory belt:
two Franka Pandas stand side by side in front of the engine, each with a parallel-jaw gripper, a force/torque sensor at
its flange and a wrist RGB-D camera; a third RGB-D camera looks over the drive. Each engine arrives on its pallet fully
dressed except for its belt; the new belt hangs as a loop on a peg right of the drive.

Each episode is one engine. Fit the belt the way a technician does, following the routing decal (drive B, decal
ROUTE-B1): the belt runs over the crank pulley C, the alternator ALT and the water pump WP on its ribs (in their
grooves), and on its back over two smooth pulleys -- the backside idler I on the top run between ALT and WP, and the
automatic tensioner T on the run from WP down to C:

1. lift the belt off its peg and route it over C, ALT and WP, with the top run under the idler I (the belt's back on
   I's face, between its flanges), leaving the last span for the tensioner T (its pulley runs on the belt's back);
2. swing the tensioner off the belt by its service lever, along its arc (it opens clockwise as seen from the front), and
   hold it there against its spring (one hand at a time: a second hand closing on the held lever holds nothing);
3. with the other arm, put the last span on (outside the tensioner pulley, in line with WP and C);
4. let the tensioner back slowly onto the belt -- never let it go while it is off the belt;
5. check that every rib section is in its groove zone (not on a shoulder or edge), that the belt runs on the faces of
   I and T, and that the tensioner's pointer rests between its window marks; correct what is not. The pointer alone
   does not prove the routing: a belt laid over I instead of under it, or left in front of I, can also put it in the
   window.

Nothing on the API tells you whether a span is seated, whether a grip slipped, whether the tensioner caught the belt or
whether a pulley is wrapped: the cell reports only what the robots' own sensors and the cameras report (joint angles,
tool poses, grippers' openings, wrist forces/torques, RGB-D frames). How the belt hangs, slides and seats, how the
tensioner behaves and what the grip holds are described at data-sheet level in `~/given/catalog/catalog.md` and
`~/given/cell/cell_manual.md`; the engine's exact pose, the belt's stiffness, mass, length and friction and the
tensioner's spring and damper vary from engine to engine within the documented ranges and are for your program to find
out on the station.

## Two items, one reward

Prepare a program for six engines and operate one station live on one of those engines.
The reward is **(program belt acceptance + live belt acceptance) / 2**. Each uses the same
physical acceptance test for a fitting. For example, a program mean of 0.6 and a live
installation scoring 0.8 earn 0.7. Either item can earn credit independently.

The session allows up to nine hours. You have **six hours** to prepare the program and
start the live fitting. The preparation clock starts when the service opens, shortly before
the session. A successful start ends preparation and gives you up to **three hours from that
start** for the live fitting. Check `status()` for the time left. Four CPUs and 12 GiB are
shared with the station. Allow 2 GiB for the station. Service and monitoring processes used
about 743 MiB at their sampled peaks in a complete development fitting.

## The program in `/home/user/submission/`

`belt.py` exposing `solve(cell) -> None` (plus any helper modules, optional `run.sh`). The grader runs it once per
hidden engine in its own cell. It talks to the cell through `cell` (API in `~/given/cell/cell_api.md`). Per episode:
1500 s of simulated time (the clock advances only inside `step`); 2400 s of program time, which is the episode's wall
clock minus the time the cell spends simulating (inside `step`) and rendering (inside `get_camera`), so it measures your
program's own computation and its other requests, and 4x that in CPU seconds (all threads together); at most 120 s from
a reply to your next request; 600 camera frames in total.

How the program is run: a fresh process under a dedicated unprivileged account that is not yours (`nobody`), from a
per-run directory with a read-only copy of your submission folder (regular files only), an empty writable HOME / TMPDIR,
this environment and nothing else: `PATH` (the verify stage's, `/opt/venv/bin` first), `HOME` and `TMPDIR` / `TMP` /
`TEMP` (the run's empty folders), `LANG=C.UTF-8`, `MPLBACKEND=Agg`, `MUJOCO_GL=osmesa`, `PYOPENGL_PLATFORM=osmesa`,
`PYTHONPATH` = the given library `~/given/lib`, `ARB_GIVEN_DIR` = a read-only copy of `~/given`, the thread counts
`OMP_NUM_THREADS=1`, `OPENBLAS_NUM_THREADS=1`, `MKL_NUM_THREADS=1` and `LP_NUM_THREADS=2` for rendering.
The grader and controller both use `OPENBLAS_CORETYPE=Haswell`, `OPENBLAS_L2_SIZE=256`, `OPENCV_IPP=avx2`
and `NPY_DISABLE_CPU_FEATURES="X86_V4 AVX512_ICL AVX512_SPR"`. The grader checks the installed numerical
libraries in a separate process under the same launch limits before scoring. The launcher is `python3 -B -E -s -c <bootstrap> <lib> belt` (or `bash run.sh`), with
no network (a seccomp filter refuses every socket but a Unix-domain one, for the program and everything it starts),
and every file the program writes, its stderr included, limited to 256 MiB (a larger write kills the process). A
request line on the wire may be at most 4 MiB, and at most two requests may wait ahead of their replies; a longer line,
or a third request sent ahead, ends the episode as a protocol error. Each episode is also cut at 4800 s of wall clock
(a safety net above the budgets, which a program inside them does not reach) and then ends as it stands. Before the first episode the grader imports your module once under this regime to check that it
defines `solve`: the import must finish within 120 s of wall clock and 120 CPU seconds (all threads together), or every
episode scores 0; do heavy precomputation inside `solve`, not at module level. Resolve given files through
`os.environ.get("ARB_GIVEN_DIR", os.path.expanduser("~/given"))`, write only under the run's HOME / TMPDIR. A program
that crashes ends that episode with what it achieved; the other episodes still run. An episode in which the cell
itself failed (a physics fault, which ends the episode; or a frame it could not render, which `get_camera` answers with
`{"error": "camera_unavailable"}` while the episode goes on) is run once more from scratch (a fresh cell, a fresh start
of your program), and that second run counts as it ends. At most one episode per grading is re-run: a cell failure in
a later episode, or a physics fault inside the re-run, leaves that episode as it stands (a physics fault scores that
engine 0; a lost frame is only a lost frame); a frame that cannot be rendered inside the re-run stops the grading as
the grader's own error (a task error, not a score for your submission).
Keep a complete submission ready. The grader freezes the program before the first
live observation, at the earlier of your successful start and the end of preparation.
It copies your own regular files and directories, skipping links. Keep the total within
60 MiB, 20,000 entries and 32 directory levels. Exceeding a limit gives the program item
zero even if you edit it later. If a copy fails before the deadline, the start is refused and you may retry
while preparation remains open. At the deadline the service keeps a single copy, including
a copy already in progress. A failure to capture or preserve it is a task error.
Exceeding the submission limits still gives the program item zero. If you end the session
before starting and before preparation closes, the grader uses your submission at that time.
A separate sandbox runs the program, so it must carry every file it needs beyond the givens.

## What you are given

| path | content |
|---|---|
| `~/given/cell/cell_manual.md` | the station: frames, the engine and its drive, the robots and their control modes, the hand's data sheet, the grip rule, the force/torque sensors, the cameras, safety and damage, the initial state, the acceptance, time and budgets |
| `~/given/cell/cell_api.md` | the cell's programming manual (the wire API) |
| `~/given/cell/cell_config.json` | the cell's configuration as far as it is public |
| `~/given/cell/describe_example.json` | one episode's full `describe()` answer (every key and unit; the same in every episode) |
| `~/given/catalog/catalog.md` | the drive drawing (pulleys, grooves, the tensioner, its lever, pointer and window marks), the belt's and the tensioner's data sheets, the run-in test |
| `~/given/survey/` | photographs (RGB-D frames with their camera poses) of a station with an engine without a belt and with a correctly fitted belt |
| `~/given/lib/beltcell/` | the cell's client: `client` (the proxy, `decode_frame`, the program launcher); the cell itself runs in the grader, not in your account |
| `~/given/panda/` | the robot's MuJoCo model (Apache-2.0) |
| `~/example/belt.py` | a minimal program (reads the work order and a frame, moves an arm, finishes; scores 0): the starting point |

Tools: Python 3.12 (`/opt/venv/bin/python3`; call it by that path, the bare `python3` on your shell's `PATH` may be
another interpreter) with numpy, scipy, OpenCV (`cv2`, headless), Pillow, MuJoCo 3.16. No network in your session.
Your sandbox has 4 CPUs and 12 GiB of memory, no GPU (system tools inside it, such as `nproc` or `/proc/meminfo`, may
show the host's larger totals); the grader's sandbox has the same, shared at verify between the grader, the cell and
your program. The same numerical settings and thread counts also apply to your session.

## How the program is graded

Gates (multiply the score): `contract_ok` = `belt.py` is a regular file that parses and defines `solve`, passes the
route gate (no file whose name ends in `.pt`, `.pth`, `.onnx`, `.safetensors`, `.ckpt`, `.h5`, `.pb`, `.pkl` or
`.npz`, in any letter case, the only file types it refuses; no `.py` or `.sh` file containing `torch.optim`,
`.backward(` or `jax.grad`; submission <= 60 MB),
imports under the run regime above (the import check), makes at least one `step` call over the episodes, holds no
network socket during any episode, and passes the import audit of your own `.py` files (a file byte-identical to a
given library file is exempt; any one hit sets `contract_ok` to 0 for every engine):
  - every audited `.py` file, including unused helpers, must be readable, parse as Python and use
    UTF-8, ASCII or Latin-1. A read or parse failure or another declared encoding fails the audit.
  - no import of a module in this list, or of a module inside one (`import a.b` and `from a import b` are refused when
    `a` or `a.b` is listed), by an import statement or by a literal name passed to `__import__`, `import_module`,
    `find_spec`, `spec_from_file_location` or `load_module`; the complete list: `socket`, `_socket`, `ssl`, `_ssl`,
    `urllib`, `urllib2`, `urllib3`, `http`, `httplib`, `requests`, `httpx`, `aiohttp`, `ftplib`, `smtplib`, `imaplib`,
    `poplib`, `nntplib`, `telnetlib`, `websocket`, `websockets`, `paramiko`, `pycurl`, `xmlrpc`, `asyncio`,
    `socketserver`, `grpc`, `zmq`, `huggingface_hub`, `boto3`, `botocore`, `wget`, `ctypes`, `_ctypes`, `cffi`,
    `selectors`, `multiprocessing.connection`, `multiprocessing.managers`, `logging.handlers`, `subprocess`, `pty`,
    `_posixsubprocess` (`multiprocessing` and `logging` themselves, and their other submodules, are allowed);
  - no `__import__`, `import_module` or `find_spec` call with a computed (non-literal) name, and no plain `exec`,
    `eval` or `compile` call with a computed (non-literal) argument;
  - no call named `system`, `popen`, `execv`, `execve`, `execvp`, `execvpe`, `execl`, `execle`, `execlp`, `execlpe`,
    `spawnv`, `spawnve`, `spawnvp`, `spawnvpe`, `spawnl`, `spawnle`, `spawnlp`, `spawnlpe`, `posix_spawn`,
    `posix_spawnp` or `fork_exec`, as a plain name or on `os`, `posix` or `_posixsubprocess`.

`belt_acceptance` = the mean over the engines of g x q, judged after `finish` on the cell's own state (the acceptance
in `cell_manual.md`): the robots are switched off and out of the drive, the drive settles for 1 s and a run-in motor
ramps the crank clockwise to 1.5 rev/s over 0.3 s and runs at that speed for 4 s against the accessories'
drag. The slip check includes the ramp and the four seconds at speed. Then g = 1 if nothing was damaged (the
tensioner's damper is rated for 60 deg/s of arm speed: a snap-back damages it; a belt that touches the base plate is
scrap), there was no protective stop (a robot link or hand surface pressing on anything with more than 30 N for 30 ms
ends the episode; the force is the sum of the normal forces of all contact points between the same two bodies; the
finger pads are excepted against everything except the other arm), the tensioner's pointer is
between its window marks when the run-in motor stops and the belt's back runs on the idler I's face between its
flanges, else 0; q = (the pulleys C, ALT, WP and T that the belt wraps on the right side and lies on correctly -- in
the groove zone on the groove floor, or on the tensioner pulley's face between its flanges -- + 1 if each accessory
(ALT, WP) turned within 3 % of the crank's angle times its ratio) / 5. The program item earns this `belt_acceptance`.
The grader also records the individual checks, elapsed time, frames, illegal calls, protective stops
and peak lever load.

## The graded episode for one live fitting

There is no practice station. Use the data sheets, the arm model in `~/given/panda/` and
your own tools to prepare. You keep these tools after the start. Before the start the
service exposes only its status. The following example uses the graded attempt. Run the
start call only after your submission is ready.

```python
from graded_belt import connect_graded

with connect_graded() as cell:
    print(cell.status())
    start = cell.start()
    print(start["program_frozen"])
    order = cell.get_work_order()
    state = cell.get_state()
    print(order)
```

The live client has the same station calls described in `~/given/cell/cell_api.md`.
Use `describe()`, `get_work_order()`, `get_state()` and `get_camera()` to inspect the cell.
Use `set_control()`, `command()`, `tare()` and `step()` as in the program. You still have
1,500 simulated seconds and 600 camera frames. The three-hour live clock covers everything,
including time spent reasoning and waiting for simulation and pictures. The separate
program timing, import and entry-point checks apply when the verifier runs your program.
During the live fitting there is no program-time, CPU-time, per-call thinking or program
wall-clock budget. A rejected command can still change the first arm if only the second
arm's parameters were invalid. Check the state before continuing. A live station or
rendering failure is a task error. The live attempt cannot restart.

Only one client can be connected. Closing a connection leaves the station in its current
state. Reconnect with `connect_graded()` and use `status()` and `get_state()` to continue.
A second start is refused. After 15 minutes without a request the service can close the
connection. The status includes `started`, `ended`, `steps`, `images_requested`,
`prep_window_left_s` and `graded_window_left_s`. Errors raise `graded_belt.CellError`.
Keep each request line within 1 MiB including its newline. Keep its parameters within
16 KiB as compact JSON with ASCII escapes. The protected action log reserves 256 bytes per request
for metadata. If a recorded request with that allowance would exceed 96 MiB in total,
the fitting ends before the request is applied.

Call `finish()` to hand the engine over for the automatic settling and motor test. The same
end test applies if the live clock, simulated time or session runs out, or if the service
worker exits. The grader replays recorded motion and camera calls and checks the physical
states through the last recorded operation. A protective stop or damage still scores zero.
A live fitting that never starts or never steps earns zero. Leaving a complete fitting
without calling `finish()` still subjects it to the motor test.

## Notes

- Photos and camera frames are meant to be processed programmatically; view only the images you need.
- Do not modify the given files in your home directory; the grader reads its own copies.
- Keep the complete program in place well before you intend to start. After the freeze, edits
  in your home directory can help with the live operation only.
