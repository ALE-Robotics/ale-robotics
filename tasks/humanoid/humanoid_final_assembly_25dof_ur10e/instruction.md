# Build a humanoid robot from five finished modules on its clamped base with one industrial arm, guided by dimension drawings, a picture manual and the cell's cameras

You are the automation engineer of the last mechanical station of a small-batch line that builds a humanoid robot.
The station receives the robot's base, which is the pelvis and the torso with the battery and the covers fitted,
clamped on a stand, and five finished modules in their racks: a right leg, a left leg, a right arm, a left
arm and the head. A 6-DoF UR10e-class arm with a wide two-finger parallel gripper seats each module on its interface on the base: a leg on a hip output flange,
an arm in a shoulder socket, the head on the neck's output. Wiring, the interface screws themselves and every later
inspection belong to other stations; the cell fastens a module that is held on its seat (`~/given/cell/cell_manual.md`, section
7).

You have what the engineer of such a station has: the base and every module as mesh files with their joints, masses
and the collision pieces the cell simulates, a packing list, seven dimension drawings (images), the
line's picture manual (20 photographs, captions without dimensions), the data pages of the actuators, the
station's manual and its programming manual, the models of the arm and the gripper, the cell's own client and camera
rendering code, and the cell itself, which you see only through its two cameras and only in the graded
run. Your job: program the arm so that it mounts all five modules the way the drawings and the
photographs show the finished robot.

Nothing gives the answer directly: there is no list of which interface takes which module beyond what the pictures
show, no seat pose as numbers, no bolt position, no direction of insertion, no order of work, no way of holding a
module, no camera calibration, no module pose and no "fastened" signal. The facts about where and how each module
sits are on the drawings and in the photographs; `~/given/cell/cell_manual.md`, section 1, says which sheet and which
photograph carries which kind of fact, and no more. In every run the stand, the leg rack, the arm racks and the head's
nest stand slightly differently, the base sits slightly differently in its clamp, and the overhead camera is mounted
and calibrated differently.

## How you are scored: two items, each half of the score

1. **The program.** You write a program that builds the humanoid (`/home/user/submission/assemble.py`); after your
   session the grader runs it on **3 hidden episodes** (below).
2. **The graded episode.** During this session you build the humanoid in **one hidden episode** yourself, through the
   graded episode's service, with whatever programs and scripts you like (below).

Each item is its measured score, a number from 0 to 1: the program's score as the grader measures it on its hidden
episodes, and the graded episode's score as the cell measures it when the episode ends. Your reward is the mean of the
two: (the program's score + the graded episode's score) / 2. Nothing is divided by a reference value.

**The program is frozen when you start the graded episode.** At the moment `start()` succeeds, the contents of
`/home/user/submission/` are copied, and that copy is the program the grader runs; nothing you change in the folder
afterwards counts. If you never start the graded episode, the program is frozen when the preparation window closes
(6 hours after its service started, which is just before your session began; if that copy fails, the program scores
0), or at the end of your session if that comes first. So finish the program before you start the graded episode.

## What you produce (in `/home/user/submission/`)

`assemble.py` exposing `solve(cell)` (plus any helper modules, data files, optional `run.sh`). The grader runs it
once per hidden episode (3 episodes, each on a layout chosen anew at random) in its own physics cell. The program
talks to the cell through its one argument (the API: `~/given/cell/cell_api.md`): the arm's own state, a noisy force and torque
sensor at the flange and two RGB-D cameras (an overhead camera and a wrist camera); no module poses,
nothing about what is fastened. Per episode: 1293 s of simulated time, 8074 s of wall
clock (camera rendering counts), 120 s of silence at most (counted from the program's start or the
cell's reply to a request until the program's next request; any request resets it), 450 camera
frames in total. The wall clock can end an episode before the simulated time does: the wall cap is
built on about 4.2 s of wall clock per simulated second (`~/given/cell/cell_manual.md`, section 11, has it
beside the allowance for a frame). Each process of the program may use at most 32296 s of
CPU time per episode (four times the wall cap); a process that passes it is killed, and when it is
the program's own process the episode ends with what it achieved.

How the program is run: a fresh process under a dedicated unprivileged account that is not yours, from a per-run
directory with a read-only copy of your submission folder (regular files only), an empty writable home and temporary
folder, a minimal environment (the search path, the home and temporary folders, the locale, the off-screen rendering
setting, the Python path set to a read-only copy of the given library, and `ARB_GIVEN_DIR` set to a read-only copy
of `~/given`) and the launcher of `~/given/cell/cell_api.md`. The process cannot open an Internet socket. Resolve given files
through `ARB_GIVEN_DIR` and write only under the run's home and temporary folders. A program that crashes ends that
episode with what it achieved; the other episodes still run. The program graded is the frozen copy of your submission folder (regular files only: symbolic links are not
copied), in a fresh sandbox that holds nothing else of yours (no other file, no process you started): what you write
into the folder after the freeze is not graded. At verify start every process of your account is stopped and killed,
and a surviving process of yours voids the contract gate. A submission folder over 60 MB at the freeze is not copied,
and the program then scores 0.

## What you are given

| path | content |
|---|---|
| `~/given/kit.json` | the packing list: the base and the five modules, each with its role, quantity, mass, centre of mass, size, the folder of its files and, in the field `presented`, the fixture that presents it (`stand` for the base, `rack:<id>` for a module, with the fixture's id of the given fixtures file). It lists no interface, no seat pose and no direction of insertion |
| `~/given/parts/<unit>/` | per unit a folder: `module.json` (its bodies, each joint's axis, range, actuator type and the angle it is delivered at, each body's mass, centre of mass and inertia, and the frame rule of the unit's files), one mesh file per body in millimetres (`<body>.stl`) and `collision.npz`, the convex pieces the cell's physics uses for that unit (the same pieces as the grader's) |
| `~/given/fixtures/` | the stand, the leg rack, the arm racks, the head's nest, the rack table, the camera portal and the datum boards at their nominal places in the cell frame: one description file and their meshes |
| `~/given/drawings/` | seven dimension drawings as images (`drawing_1.png` to `drawing_7.png`) and a note on how to read them. Their values are exact and are given only as pictures |
| `~/given/manual/` | the picture manual: 20 photographs (`photo_01.jpg` to `photo_20.jpg`) of the cell, the base, the modules, the interfaces close up, states of the build and the finished robot in four views, with `photos.json` (per photograph its caption, its size and the scale references in view) and a note. The camera poses and the lens are not known |
| `~/given/datasheets/` | one data page per actuator type (types A to E), as images: outline, mass, the hole pattern of its output flange where the model has one, and the holding friction, the damping and the reflected inertia of the unpowered actuator that the cell simulates. Read a page from crops at full size, like a drawing |
| `~/given/cell/cell_manual.md` | the integrator's description of the station in twelve sections: scope and where to read what, frames and datum boards, arm and gripper, stand and clamp, racks, modules and their unpowered joints, fastening with every window and what was measured in the cell, the collision model, cameras and the render layer, what varies per episode, safety rules and budgets, what a stopped session gets |
| `~/given/cell/cell_api.md`, `~/given/cell/cell_config.json` | the cell's programming manual (the seven calls, and how to reach the graded episode); the cell's public configuration |
| `~/given/robot/` | the models of the arm and of the gripper, with their licences |
| `~/given/lib/` | the cell's client and helper code: the proxy and the frame decoder (`arm/assembly_humanoid/`, with `arm/assembly_cell/client.py` and `arm/assembly_info/client.py`), the graded episode's client (`arm/assembly_humanoid/graded.py`, `connect_graded`), the cell's own arm model builder, controller and gripper code (`arm/assembly_rov/`), and the render layer of the cell's cameras (`render/`, entered through `arm/assembly_humanoid/agent_render.py`). MuJoCo's own renderer gives a different picture than the cell's cameras (no room, its own lights, flat colours), so image processing tuned on its frames may behave differently on the cell's frames; the given layer is the way to see what the cell's cameras would see (`~/given/cell/cell_api.md`, "Rendering your own frames"). Other folders and files of the library are shared code of other cells. |
| `~/render/` | the scenery of the cell cameras' renderer (the room as meshes and baked textures) and the render twin of the cell; nothing about seats or poses |

Tools: the Python environment on the search path with numpy, scipy, OpenCV (headless), scikit-image, MuJoCo
3.14.0, mink, Pinocchio, CoACD, CadQuery, trimesh, Pillow and matplotlib. No network in your
session.

## How the program is graded (verify runs 3 hidden episodes)

The gate (it multiplies the program's score; a failed gate makes the program score zero): `assemble.py` is a regular file
that parses and defines the entry function; the submission passes the route gate (no weight files, no training calls,
at most 60 MB); your own program files pass the code check (they import no networking module, load no
module under a computed name, execute no computed code and start no other program); the program imports under the run
regime above within 120 s of wall clock and 120 s of CPU time, makes at least one
`step()` call over the episodes and holds no Internet socket during any episode (the run regime refuses such
sockets, the grader checks that this refusal is in force, and during each episode it samples the sockets owned by the
account that runs the program). Both checks of the submission's files work on fixed lists, given here in full. These
rules cover every file in the submission folder: keep the scripts you write to drive the graded episode outside it (for
example in `~/work/`) unless they follow them too.

The route gate reads every file of the submission folder. A weight file is any file whose name ends, in any letter
case, in one of `.pt`, `.pth`, `.onnx`, `.safetensors`, `.ckpt`, `.h5`, `.pb`, `.pkl`, `.npz`, whatever the file holds, a copy of a given file included: the archive format of numpy
and the format of pickle are among them, so data of your own must have another format. A training call is one of the strings `torch.optim`, `.backward(`, `jax.grad` anywhere in the text of a file
whose name ends in one of `.py`, `.sh`: the match is on plain text, so a comment or a string that holds one fails
too. The size is the sum over all files of the folder.

The code check is static: it parses your files whose names end in `.py` and finds imports and calls by
their names, whether or not they would run (`~/given/lib/arm/assembly_info/netaudit.py` is the check; a file that is byte for byte a file of the
given library is not read). It fails on an import of a module of this list, or of anything inside such a module:
`socket`, `_socket`, `ssl`, `_ssl`, `urllib`, `urllib2`, `urllib3`, `http`, `httplib`, `requests`, `httpx`, `aiohttp`, `ftplib`, `smtplib`, `imaplib`, `poplib`, `nntplib`, `telnetlib`, `websocket`, `websockets`, `paramiko`, `pycurl`, `xmlrpc`, `asyncio`, `socketserver`, `grpc`, `zmq`, `huggingface_hub`, `boto3`, `botocore`, `wget`, `ctypes`, `_ctypes`, `cffi`, `selectors`, `multiprocessing.connection`, `multiprocessing.managers`, `logging.handlers`, `subprocess`, `pty`, `_posixsubprocess`; on a call of `__import__`, `import_module`, `find_spec` without a string literal as its leading argument, or a call of
`__import__`, `import_module`, `find_spec`, `spec_from_file_location`, `load_module` whose literal argument names a module of that list; on a call of the built-in `exec`, `eval`, `compile`
by its bare name without a string literal as its leading argument (a method of the same name on an object, such as the
compile method of a MuJoCo model specification, is fine); and on a program started by a call named
`system`, `popen`, `execv`, `execve`, `execvp`, `execvpe`, `execl`, `execle`, `execlp`, `execlpe`, `spawnv`, `spawnve`, `spawnvp`, `spawnvpe`, `spawnl`, `spawnle`, `spawnlp`, `spawnlpe`, `posix_spawn`, `posix_spawnp`, `fork_exec`, made by its bare name or as an attribute of `os`, `posix`, `_posixsubprocess`. A file with a syntax
error is not read by the code check: Python cannot import it either. A file fails the check, whether or not the
program imports it, when it begins with a byte-order mark or when the parser refuses it for another reason: bytes that
are not UTF-8 text, a declared source encoding other than UTF-8, a null byte, or an expression chained
or nested so deeply that the parser runs out of its stack (a nesting of more than 200 brackets is a
syntax error).
`run.sh` is not parsed: it is read for the training-call strings only, and the programs it starts run under the
same account, the same socket refusal and the same socket check.

Per episode the cell counts every mate that it has fastened at the bolt position the drawings and photographs show,
with these weights: a leg 1.5, an arm 1.5, the head 1.0; the total is 7.0. A module that
the cell fastened at another bolt position stays fastened for good and counts nothing. A module of which any body
touches the floor is scrapped: it can no longer be fastened and no longer counts, and the contact is a safety
violation.

Safety violations, per episode: a link of the arm or gripper pressing with more than 150 N
on anything, except the gripper's pads on a module; a module pressed on any single other body with more than
150 N for 0.2 s; a module's centre of mass moving faster than
3 m/s; a module touching the floor. A violation does not end the episode, but an episode with
a violation keeps only 30 % of its score, whether it had a single violation or several.

The program's score is the mean over the episodes of the counted weight over 7.0, kept at 30 % in an
episode with a violation, times the gate. Statistics that are not scored: per-mate rates, modules fastened at another
bolt position, scrapped modules, frames used, simulated and wall time, illegal calls, safety events and the largest
forces.

## The graded episode

The second item is **one hidden episode** of the cell, which you play yourself during this session through the graded
episode's service. It is drawn like the program's hidden episodes (the stand, the leg rack, the arm racks and the
head's nest stand slightly differently, the base sits slightly differently in its clamp, and the overhead camera is
mounted and calibrated differently), and it is the same episode in every session of this task. It runs the same cell
under the same per-episode rules: the same calls and replies (`~/given/cell/cell_api.md`), 1293 s of simulated time,
450 camera frames in total, at most 500 ticks per `step` call, the fastening and the safety rules above. The program's
wall-clock cap (8074 s), silence rule (120 s) and CPU-time limit, which `describe()["budgets"]`,
`~/given/cell/cell_api.md` and `~/given/cell/cell_manual.md` list, and the program's gate do not apply to the graded
episode: nothing moves between your requests (only `step` advances time), so between two requests you may look at
frames, think and write code for as long as the windows below allow.

```python
import sys; sys.path.insert(0, "/home/user/given/lib")
from arm.assembly_humanoid.graded import CellError, connect_graded
from arm.assembly_humanoid.client import decode_frame

cell = connect_graded()     # connects to the graded episode's service; starts nothing
print(cell.status())        # where the episode stands (below)
cell.start()                # freezes the program, then starts THE graded episode: once per session, never undone
info = cell.describe()      # from here on, the same calls as the program's cell
rgb, depth = decode_frame(cell.get_camera("top", depth=True))
cell.set_control("cartesian", 1.0)
state = cell.get_state()
cell.command(tcp_pos=state["robot"]["tcp_pos"], tcp_quat=state["robot"]["tcp_quat"], width=0.1336, force=100)
r = cell.step(50)           # r["sim_time"], r["done"], r["events"]
cell.close()                # closes this connection only: the episode stays exactly where it is
```

A program written as `solve(cell)` runs on it unchanged: `solve(connect_graded())` after `start()`.

* **One start.** `start()` first freezes the program (the copy of `/home/user/submission/` above; if the copy fails,
  `start()` raises `CellError("snapshot_failed: ...")`, nothing is charged and you may try again), then starts the
  graded episode. It works once per session and is never undone or refunded; a second `start()` raises
  `already_started`. Before the start, every call except `status()` and `start()` raises `not_started`.
* **No practice.** There is no practice cell, before or during the graded episode: the graded episode is the only time
  you see this cell. Your own code and tools, and anything you built from the givens, stay available throughout.
* **Persistent, one connection at a time.** The episode lives in the service, not in your connection: closing the
  connection (`close()`, or the end or crash of your script) leaves it exactly where it is, and the next
  `connect_graded()` resumes it, so you can drive it from many short scripts. While one connection is open, another
  `connect_graded()` raises `CellError("busy: ...")`. `finish()` ends the episode for good: do not put it in a `finally:`
  block of a script that you may want to run again.
* **Status.** `status()` answers at any time (before, during and after the episode) with `started`, `ended`, `end`
  (how it ended), `steps` (`step` calls), `sim_time`, `sim_time_max`, `camera_frames_used`, `camera_frames_max`,
  `prep_window_left_s`, `graded_window_left_s` (seconds; `None` where a window does not apply) and `submission_frozen`
  (`"ok"`, or `"too_large"` when the folder was over 60 MB; `None` before the freeze). It never tells you anything
  about the humanoid or the cell.
* **Two windows.** The preparation window, for the program and your preparation of the graded episode: the graded
  episode must be started within 6 hours of the start of its service, which starts just before your session
  (`prep_window_left_s`); a later `start()` raises `prep_window_closed`, and the graded episode then scores 0 (the
  program, frozen when the window closed, is still graded). The graded window: once started, the episode runs for at
  most 3 hours of wall-clock time (`graded_window_left_s`); then the service ends it itself.
* **How it ends.** The episode ends at the first of: your `finish()`; the end of its simulated time, 1293 s (the `step`
  reply that reaches it carries `done: true` and the event `episode_over`); the end of the graded window; an error of
  the cell inside a request (`cell_error`); a failure of the service; the end of your session. From then on the cell's
  calls raise `episode_over`, and `status()` says how it ended. Ending simulates nothing: the cell reads which mates it
  has fastened at that moment (a module that is seated without a lock counts nothing, as when a program stops). If your
  session ends first, the episode is judged as it stood after your last request; if the service fails, as the service
  last recorded it (it records the episode after your requests, at most about a second apart).
* **Memory.** The graded episode's cell runs in this sandbox (24 GB in all), beside your own processes: about 1.1 GB
  before its first camera frame, about 6.6 GB once its camera session is open. A camera view of your own (the given
  render layer) holds about 5.2 GB more; keep the total below the limit while the graded episode runs (a service killed
  for memory ends the episode).

The graded episode's score = the counted weight over 7.0 when it ends, kept at 30 % when the episode had a safety
violation at any time; 0 if you never start it. Nothing else is graded: not your other files or your messages.

## Rules of the cell (details in `~/given/cell/cell_manual.md` and `~/given/cell/cell_api.md`)

* **Fastening.** The cell fastens a module when its interface stays inside the lock window of its seat and moves
  slower than 5 mm/s and 2 degrees per second relative to the seat for
  0.5 s without a break. The windows are a few millimetres and degrees at most, the lock window a
  fraction of a millimetre and of a degree (`~/given/cell/cell_manual.md`, section 7, has each of them and what was
  measured). A module may be held while it is fastened, and
  it need not be at rest. Before that moment the cell applies no force to a module: it does not pull it in, it does
  not hold it, and it does not rescue a module that is let go without being fastened. The cell never tells you about
  a fastening, and nothing can be unfastened.
* **Bolt positions.** A leg's flange fits its output at 6 bolt positions, an arm's ring fits its
  socket at 12, the head's bracket fits the neck's output at 6. The cell
  fastens at whichever position the module is held at; for each module a single position counts.
* **Only its own module.** Each interface takes its own module only. A module presented to the mirrored interface of
  the other side is never fastened there.
* **Nothing is powered.** Every joint of the robot is unpowered and holds by its holding friction only. The modules'
  joints, the output rotors of the hips and the neck and the waist move when they are loaded beyond their holding
  friction and stay where they stop. The torso can turn on its brace under a sideways push and stays where it stops (`~/given/cell/cell_manual.md`, section
  4).
* **The collision shapes are the given pieces.** The cell simulates the convex pieces of `collision.npz`, which
  are exact at the interfaces and can differ from the surfaces of the mesh files elsewhere (`~/given/cell/cell_manual.md`, section
  8, with the sizes).
* Calls other than the documented public calls are refused and counted (`~/given/cell/cell_api.md` says how the proxy reports a
  refused call).

## No practice

There is no practice cell, no answer key and no checker: everything known about this robot and this station is in the
given files. The only runs on the cell are the graded ones: your program's, after your session, and the graded episode
you play.

## Notes

- Photographs, drawings and camera frames are meant to be processed programmatically; view only the images you need.
  A drawing is 4200 by 2970 pixels and its smallest lettering is about
  16 pixels high: read a drawing from crops at full size, because a whole sheet shown reduced does
  not show its smallest text.
- The cell frame and the arm's base pose are exact; the places of the fixed datum boards are exact; everything else
  about the cameras, the fixtures and the modules must be measured in each episode.
- Do not modify the given files in your home directory; the grader and the graded episode's cell read their own
  copies.
- Machine: your session's sandbox has 8 CPUs and 24 GB of memory, no GPU and no network, which you share with the
  graded episode's cell ("Memory" above). The grading machine has the same size, and there your program shares it
  with the cell's physics and its camera renderer (`~/given/cell/cell_api.md`, "Rendering your own frames", has what
  they take).
- Session time: this session is stopped after 9 hours of wall-clock time from its start (the preparation window of 6
  hours, then the graded window of 3 hours). `~/given/cell/cell_manual.md`, section 12, describes a session of 6 hours
  graded on what the submission folder holds at its end: here the program graded is the copy frozen at the start of the
  graded episode, or when the preparation window closes (above), and a program not yet frozen when the session ends is
  taken as the submission folder holds it at that moment, so a file left half-written is what runs. Keep a complete
  program in place from early on. If the session ends while the graded episode is still running, the episode ends
  there, as it stood after your last request. Once the graded episode has ended, end the session yourself (stop
  working and say that you are done).
