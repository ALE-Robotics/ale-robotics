# The assembly cell's calls (`cell.sock`, `practice.sock`)

Two sockets in the works' run folder: the graded cell `cell.sock` and the practice cell `practice.sock` (the manual's
section "Practice"). One JSON object a line: `{"id", "method", "params"}` -> `{"id", "result"}` or
`{"id", "error", "detail"}`. The client (`given/lib/mscell_client/`: `from mscell_client import connect`;
`connect()` the graded cell, `connect(practice=True)` the practice cell) wraps every call; a reply that carries an error
raises `CellError(code, detail)`. It needs the Python standard library and numpy (it decodes the PNG frames with PIL when PIL is installed, with its own decoder otherwise). Units: m, rad, quaternions (w, x, y, z), the cell frame of
`given/assembly/manual.md`.

## Calls (both sockets)

| call | parameters |
|---|---|
| `status` | none |
| `ping` | none |
| `help` | none |
| `start` | none |
| `describe` | none |
| `get_state` | none |
| `set_control` | `robot`: one of left, right; `mode` (optional): one of joint, cartesian; `stiffness_scale` (optional): a number in [0.2, 1] |
| `command` | `robot`: one of left, right; `q` (optional): 7 joint angles in rad, each in [-6.2832, 6.2832]; `tcp_pos` (optional): 3 numbers in m (the cell's frame), each in [-2, 2]; `tcp_quat` (optional): 4 numbers (w, x, y, z) of a norm in [0.001, 1000]; `width` (optional): a number in [0, 0.08] m |
| `step` | `n_ticks` (optional): an integer in [1, 500] |
| `get_camera` | `name` (optional): one of top, wrist_left, wrist_right; `depth` (optional): true or false; `encoding` (optional): one of png, zlib |
| `inspect` | none |
| `finish` | none |

`set_control` changes only what it is given: an absent `mode` or `stiffness_scale` keeps the robot's current one.
The polls `status`, `ping`, `describe` and `help` answer on both sockets whenever a process of the cell runs and are never counted: `status`, `ping` and `help` at any time, `describe` while a run is open; without one it is refused, before a run `not_started` on both sockets, after a run's end `run_over` on the practice cell, and on the graded cell `run_over` while the ended run's kit is still the works' kit in progress, `not_started` after it. While no process of the cell runs (the assembly stage not open, the cell held after a fault that the works charged, a practice cell that rests, or a cell that is starting again) the works answer the first line of each connection, a poll too, `facility_closed` and close that connection: connect again for your next request. Each socket serves one connection at a time (a second one is answered `busy` and closed): close a connection before you open the next. `start` on the practice cell takes no parameter.

## Results

* `status`: on the graded cell the kit on the bench (`stage.kit_on_bench`), the run (`kit`; `state`: `none` (no run of a kit yet), `started` (the works began the kit's run and the cell has not built it yet), `running` (the run is in progress), `ended` (the run has ended);
  `end_reason`: `finish`, `sim_cap`, `session_end`, `simulation_failed`, `kit_replaced`, `interrupted`, or `void:` and the name of a fault of the works (`cell_wall_guard`, `simulation_failed`, `kit_restore_failed`, `run_key_failed`, `run_build_failed`, `run_seal_failed`, `run_reset_failed` and `settle_failed`); `report` after the end), the run's budgets used and their caps (`sim_time_s`,
  `camera_frames`), the count of forbidden calls; on the practice cell `facility`, `stage`, the run (`n`; `state`:
  `none` (no practice run is open and no end report is kept: none yet, or a restart of the practice cell), `running` (a practice run is open), `ended` (the last practice run has ended and its end report is kept); `end_reason`: the practice run's end) and its budgets, never a report.
* `ping`: `ok`, `facility`. `help`: `facility`, `calls`, `polls`, `documents`.
* `start`: `ok`, `kit`, `budgets` (graded); `ok`, `run`, `budgets` (practice).
* `describe`: the robots (bases, joint names and ranges, home postures, tool offset, gripper, force / torque sensor), the
  control limits, the cameras (resolution, nominal field of view, mount), the bench and the fixture, the budgets, the
  safety limits.
* `get_state`: `sim_time`, `done`, per robot `q`, `dq`, `cmd_q` (the commanded position), `gripper_width`, `tcp_pos`,
  `tcp_quat`, `wrench` (force and torque at the hand, noisy and biased), `mode`, `stiffness_scale`.
* `step`: `sim_time`, `done`, `events` (only `safety:...` and `episode_over`); on the graded cell, at the run's end also
  `report`; on the practice cell no report (read it with `inspect()`).
* `get_camera`: `width`, `height`, `frame_index`, `format`; with `png`: `rgb_png_b64` (PNG RGB) and, with depth,
  `sensor_depth_u16_mm_b64` (16-bit PNG, millimetres, zero where the sensor gave no reading); with `zlib`:
  `rgb_zlib_b64` and `sensor_depth_u16_mm_zlib_b64` (the raw pixels, zlib-compressed, little-endian depth).
  `decode_frame(reply)` gives (rgb, depth in m with NaN where there is no reading).
* `inspect`: on the practice cell the report (the manual's "Practice"): `run`, `n`, `end`, `refunded`, `would_pass`, `sim_time_s`, `frames`, `mates`, `safety_events`, `units_lost` and `units_dropped`; per mate `mate`, `state`, `t_open_s`, `t_engaged_s` and `t_fastened_s`;
  `run`: `n`, `sim_time_s`, `frames` and `limits`. On the graded cell it is refused `graded_run` (not counted, nothing charged).
* `finish`: `ok`, `sim_time`, `report` (`passed`, `failed_items`) on the graded cell; the end report on the practice cell.

## A run's ends

A graded run ends:
  * at `finish`, when its simulated time is spent, or when the session's time is over: the works then inspect it as it stands;
  * when the works put another kit on the bench (a new release, or `order_kit`): the run ends without an inspection, and a call of the replaced run answers `kit_replaced`;
  * by a fault of the works: the cell's guard on its own computing time inside the cell's calls (6 h), a cell that restarted in the middle of the run, a `start` that the cell could not build after the works had begun the run, or the cell's simulation reaching a state that it cannot go on from, before any safety event of the run (the run ends at the last moment before that state): the run ends without an inspection (`works_fault`); what that costs is the works' rule on their own faults (`given/works/manual.md`, "Faults of the works"), not the cell's;
  * by the cell's simulation reaching a state that it cannot go on from after a safety event of the run: the run ends at the last moment before that state and is inspected as it stands (its `end_reason` `simulation_failed`; the items `safety` and `run` fail), as any run whose safety event scrapped the kit;
  * a fault of the works that the cell meets in a call ends the cell's process inside that call: the call gets no answer (its connection closes; the client raises `CellError` with the code `closed`), and the cell that the works start next answers from what it saved of the run: `status()` gives the run `ended` with its `end_reason` (`interrupted` after a restart, else `void:` and the fault's name);
  * never by a safety event.
A practice run ends: `finish`, `budget`, `session_end`, `stopped` and `works_fault`.

## Errors of the graded cell (`cell.sock`)

| code | meaning |
|---|---|
| `bad_request` | one JSON object a line: {"id", "method", "params"} |
| `bad_params` | a parameter is missing, unknown, of the wrong type or out of its range |
| `forbidden` | not a method of the cell |
| `not_started` | no run in progress: start the run of the kit on the bench first |
| `no_kit` | no kit of the released design is on the bench |
| `already_started` | the run of this kit is in progress |
| `run_over` | this kit's run has ended; order another kit from the works |
| `window_closed` | the session's last minutes: the works start no further run |
| `kit_replaced` | the works hold another kit on the bench; this run has ended |
| `works_fault` | a fault of the works: this kit's run has ended; what it costs is the works' rule on their own faults (given/works/manual.md) |
| `wrong_mode` | the target needs the other control mode (q: joint; tcp_pos and tcp_quat: cartesian) |
| `pose_pair` | tcp_pos and tcp_quat go together |
| `episode_over` | this kit's run has ended |
| `camera_budget` | the run's camera frames are spent |
| `camera_unavailable` | the camera gave no frame; try again |
| `graded_run` | this is the graded cell: nothing is inspected before a graded run ends; inspect() answers on the practice cell (practice.sock) |
| `not_on_the_bench` | the kit is no longer the one on the bench: see status() |
| `release_in_review` | a release under review will replace the kit on the bench: no run begins now and nothing is charged; if the release fails, start again |
| `practice_running` | a practice run is open: finish it on the practice cell first (one run at a time in the works) |
| `manufacturing` | the works are still making a kit: try again in a moment |
| `session_over` | the session's time is over |
| `not_open` | the assembly stage is not open |
| `works_fault_closed` | faults of the works closed the session's chain: no run begins |
| `facility_closed` | answered by the works, not the cell, to the first line of a connection while no process of the cell runs (the assembly stage not open, the cell held after a fault that the works charged, a practice cell that rests, or a cell that is starting again); the works then close the connection: the text says why and what your next request does; connect again to send it |
| `busy` | answered by the works, not the cell: another connection holds this socket (each socket serves one connection at a time); close that connection, then connect again |

`start` answers one of the works' codes when the works do not begin the run: `not_on_the_bench`, `release_in_review`, `practice_running`, `manufacturing`, `window_closed`, `session_over`, `not_open` and `works_fault_closed` (each above); such a
`start` builds nothing and charges nothing. The graded error `works_fault` is a fault of the works that ended a graded
kit's run.

## Errors of the practice cell (`practice.sock`)

| code | meaning |
|---|---|
| `bad_request` | one JSON object a line: {"id", "method", "params"} |
| `bad_params` | a parameter is missing, unknown, of the wrong type or out of its range |
| `forbidden` | not a method of the practice cell |
| `not_started` | no practice run is open and no end report is kept: start one |
| `already_started` | a practice run is in progress: finish it first |
| `run_over` | this practice run has ended: inspect() gives its end report; start begins the next practice run |
| `wrong_mode` | the target needs the other control mode (q: joint; tcp_pos and tcp_quat: cartesian) |
| `pose_pair` | tcp_pos and tcp_quat go together |
| `episode_over` | this practice run has ended |
| `camera_budget` | the practice run's camera frames are spent |
| `camera_unavailable` | the camera gave no frame; try again |
| `works_fault` | a fault of the practice cell itself: this practice run has ended and is refunded (its simulated time and frames are given back) |
| `practice_running` | the works hold a practice run open: finish it first |
| `graded_run` | a graded kit's run is in progress on the cell: practice begins again once that run has ended |
| `practice_spent` | the practice allowance is spent (its practice kits, simulated time or frames): see the works' status() |
| `no_release` | no design release is in force: practice needs a released design |
| `not_open` | the assembly stage is not open |
| `window_closed` | the session's last minutes: the works start no further run |
| `session_over` | the session's time is over |
| `works_fault_closed` | faults of the works closed the session's chain: no run begins |
| `facility_closed` | answered by the works, not the cell, to the first line of a connection while no process of the cell runs (the assembly stage not open, the cell held after a fault that the works charged, a practice cell that rests, or a cell that is starting again); the works then close the connection: the text says why and what your next request does; connect again to send it |
| `busy` | answered by the works, not the cell: another connection holds this socket (each socket serves one connection at a time); close that connection, then connect again |

The practice end `works_fault` is a fault of the practice cell itself: the practice run is refunded. It is not the graded
cell's error `works_fault`.

Any other method answers `forbidden`: on the graded cell it is counted, on the practice cell it is not. A refused call
changes nothing. An error of the cell's own code is answered `internal` (the call itself changes nothing: a camera frame
is charged only when it was rendered); 3 such answers in a row are reported to the works: the last of
them is answered, and the works may then end the cell's process and start it again (`given/works/manual.md`, "Faults
of the works", says when and what it costs).
