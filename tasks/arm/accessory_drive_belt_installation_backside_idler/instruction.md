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

## What you produce (in `/home/user/submission/`)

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
`OMP_NUM_THREADS`, `OPENBLAS_NUM_THREADS`, `MKL_NUM_THREADS` and `LP_NUM_THREADS` = `2`, and the numerics pin
`OPENBLAS_CORETYPE=Haswell`, `OPENBLAS_L2_SIZE=256` and `NPY_DISABLE_CPU_FEATURES="X86_V4 AVX512_ICL AVX512_SPR"` (the
grader's own process runs with the same three, so OpenBLAS and numpy take the same kernels on every x86-64 CPU; export them in your shell to
test under the same numerics); the launcher is `python3 -B -E -s -c <bootstrap> <lib> belt` (or `bash run.sh`), with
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
Your submission must be final when your session ends: the submission folder is then copied out of your sandbox and
graded in a fresh sandbox that holds nothing else of yours (no other file, no process you started), and a surviving
process of the run account voids the contract gate.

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
Your sandbox has 4 CPUs and 12 GB of memory, no GPU (system tools inside it, such as `nproc` or `/proc/meminfo`, may
show the host's larger totals); the grader's sandbox has the same, shared at verify between the grader, the cell and
your program. The numerics pin above (`OPENBLAS_CORETYPE`, `OPENBLAS_L2_SIZE`, `NPY_DISABLE_CPU_FEATURES`) is also
set in your session's environment.

## How you are graded (verify runs the hidden engines)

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
(ALT, WP) turned within 3 % of the crank's angle times its ratio) / 5. The reward you are judged on is
`belt_acceptance` itself. Stats (not scored): the items, sim / wall / program time,
frames, illegal calls, stops, peak lever load.

## No rehearsal

Like a cell program deployed to a customer's station without a trial run, your program meets each engine for the first
time in its graded episode: there is no simulator of the station, the drive or the belt in your sandbox. What you know
before the episode is what the documents above say; the rest your program learns on the station through the cameras,
the force/torque sensors and the grippers. The robot's own model (`~/given/panda/`, MuJoCo) is yours to simulate the
arms with, and the client accepts any transport (`Cell(send, recv)`), so you may build test rigs of your own.

## Notes

- Photos and camera frames are meant to be processed programmatically; view only the images you need.
- Do not modify the given files in your home directory; the grader reads its own copies.
- Environment facts (harness limits): a single tool call whose input runs above roughly 25-30k tokens is dropped by the
  harness (it is never executed and no error comes back), and a response that reaches the 64k output-token limit is lost
  and, after at most a few retries, ends the session with whatever is in `/home/user/submission/` at that moment. Write
  large files in several parts (one function group per write), keep every single response well below that limit, write
  a first complete submission early and refine it.
- Session time: this session is stopped after 6 hours of wall-clock time from its start. A session stopped by that limit
  is graded on whatever `/home/user/submission/` holds at that moment, half-written files included (a `belt.py` cut off
  mid-write fails the contract gate and scores 0). Note the start time with `date` when you begin, keep a complete
  submission in place from early on, and end the session yourself (stop working and say that you are done) at least
  15 minutes before the limit.
