# The site's wire

The site is reached through its socket (the works' `site` facility: `status()` of the works names it; the client's
default is `/run/msworks/site.sock`). One JSON object per line: a request `{"id", "method", "params"}` is answered
`{"id", "result"}` or `{"id", "error", "detail"}`. A request line holds at most 1 MiB of strict JSON (no NaN, no
infinity, nesting at most 32 deep). The site takes one connection at a time. Units: metres, radians, seconds, newtons,
newton metres; the station frame S (`manual.md`). The client library `~/given/lib/msstation_client/client.py` (Python
standard library; numpy and Pillow for the frame decoders) is the one module of the station your code imports:
`connect_site()` and `connect_commissioning(site)` return a `Cell` on the site's socket; in the program mode the
grader's launcher hands `solve(cell)` a `Cell` on the program's standard streams. Every method of `Cell` is one
request; a reply carrying an error raises `CellError` (with `.code` and `.detail`).

Nothing about a parcel is on the wire: no pose, size, kind, mass, label face, count or event, and no score. The
robot's state is the drives' own readings. Calls that are not listed here answer `forbidden` and are counted.

## The site's own calls

| call | params | result | errors |
|---|---|---|---|
| `site_status()` | none | `commissioning` {`shifts`, `used`, `left`, `closed`, `open_site`, `sites` [{`site`, `kind` (`short` or `full`), `belt_class`, `line` (`running` or `indexing`), and for a short shift `parcels` and `contents`}]}, `mode` (the declared deployment mode or `null`), `live` (`null`, or {`shifts`, `done`, `open`, `next`, `window_open`, `finished`}), `limits` {`request_bytes` (a live request's limit), `commissioning_shifts`}, `program` (the graded program's regime, `manual.md`: {`cpu_factor`, `address_space_bytes`, `processes`, `file_bytes`, `open_files`, `run_folder_bytes`, `run_folder_files` (the files and folders that stand in the run folder by name), `check_every_s`, `import_cpu_s`, `disk_floor_bytes` (the free space below which the station ends the program's processes: the bound of everything else a program makes the disk hold), `request_line_bytes`, `request_queue_lines`, `request_queue_bytes`, `oom_score_adj`, `threads_per_pool`, `malloc_arenas`, `python_flags`}) | none of its own |
| `reset(site)` | `site`: the number of a development shift (`site_status()` lists them) | `ok`, `site`, `shifts_left`, `describe` (as `describe()`): a commissioning shift has begun; an open commissioning shift is ended first | `bad_params`, `no_shifts_left`, `practice_closed` |
| `graded_start()` | none | `ok`, `shift` (its number), `of` (the number of graded shifts), `describe`: the next graded shift has begun (live deployment only; the first call charges the deployment's attempt and closes commissioning) | `not_live`, `bad_params`, `window_closed`, `shift_open`, `no_shift_left`; at the first call a refusal of the works' charge: `no_attempts_left`, `not_open`, `manufacturing`, `session_over`, `works_fault_closed` |

## The station's calls

The same calls in a commissioning shift, in a live graded shift and in the program mode (where the shift is open from
the program's start). Every argument is checked before anything runs: a number must be a JSON number (not a boolean),
finite and at most 1000000 in magnitude; a call that fails a check answers `bad_params` and changes nothing (no tick
runs, no frame is charged).

* **`describe()`** (free: no simulated time, no frame). `cell_version`, `units` {`length`, `angle`, `time`, `force`,
  `torque`, `frame`}, `tick_s`, `physics_step_s`; `robot` {`arms` {`left`, `right`: {`joints` (names, base to tip: the
  order of every per-arm vector), `modules` (per joint: `name` (the catalogue designation), `torque_limit_Nm`,
  `registers` {`p`, `v`, `kp`, `kd`, `tau`: [lo, hi]}, `bits` {`p`, `v`, `kp`, `kd`, `tau`}), `park` (rad: your
  design's park angles, joint coordinates), `end_effector` {`command`, `max_opening_m`, `free_opening_m`,
  `free_opening_at_command`, `free_opening_is` (what the openings are: this unit's own reading at park with the
  fingers free, in words; `max_opening_m` and every entry of `free_opening_m` are null when a drive module tripped in
  both tries of that reading, `manual.md`), `catalogue_tolerance_m` (how far they may lie from the catalogue sheet's
  fingertip opening of the module at the same command)}}}, `drive` (the drive law in words),
  `position_speed_limit_rad_s`, `position_limit`, `start`, `protective_stop`, `public` (what the works publish of your
  robot: per joint its module figures, per arm its joints, tool site, end effector and wrist camera's nominal mount,
  the links)}; `cameras` {name: {`width`, `height`, `fx`, `fy`, `cx`, `cy`, `K`, `fovy_deg`, `depth_range_m`, `depth`,
  `convention`, `exposure_period_s`, `frame_age_s`, `installation` {`position_m`, `angle_deg`, `frame`,
  `focal_length_rel`, `note`}, `mount` (`fixed` or `end effector`), and `T_world_cam` (fixed cameras: the drawing's
  pose, OpenCV axes) or `arm`, `note` and, when the robot's public figures carry it, `design` (wrist cameras)}};
  `sensor_models` {`rgb_noise_sigma`, `depth_noise`, `depth_dropout`, `depth_png`, `tau`}; `shift` {`duration_s`,
  `end`, `arrivals`, `list`, `due`, `due_margin_s`, `belt`}; `budgets` {`program_time_s`, `program_time`, `silence_s`,
  `frames`, `frames_pooled`, `max_ticks_per_step`, `program_address_space_bytes`, `after_over` {`steps`, `requests`,
  `seconds`}}; `safety` {`structure_N`, `self_N`, `belt_N`, `press_ticks`, `stop_lock_s`, `damage_N`, `max_stops`,
  `squeeze_N`, `squeeze_ticks`, `damage_look`}; `score` {`label_tilt_deg`, `max_angular_speed_rad_s`,
  `max_rel_speed_m_s`, `rest_window_s`, `rest_clearance_max_m`, `readable`, `duty` {`kinds`, `label_positions`},
  `classes` {`W`, `U`}, `done`, `lost`, `credit`, `shift_score`}.
* **`get_state()`** (free). `t` (s); `q`, `dq`, `tau` {`left`, `right`: one value per joint} (the drives' readings in
  module coordinates: rad, rad/s, N m; `tau` with the sensor's noise); `frame` {`left`, `right`: {`p`, `v`, `kp`,
  `kd`, `tau`}} (the frames the drives apply, as coded); `ee` {`command`, `opening_m` (m), `object_detected`: each
  [left, right]}; `stop` {`active`, `until`, `count`, `locked_out`, `link`}; `frames_left`; `program_time_left` (s);
  `shift_over`; `over_reason` (`null` while the shift runs; else why it ended, `manual.md`).
* **`step(frames=None, ee=None, n=1)`**. Runs `n` ticks of 20 ms (at most 50 per call; a larger `n` is cut) holding
  the frames, and returns the state (as `get_state()`) plus `ticks` (how many ran) and `refused` (`null`,
  `"protective_stop"` or `"locked_out"`). `frames`: `null` (keep every frame) or an object with the keys `left` and /
  or `right` only, each `null` (keep that arm's frames) or a FRAME: an object with exactly the keys `p`, `v`, `kp`,
  `kd`, `tau`, each a list of one number per joint of that arm (`describe()` order), in module coordinates; each value
  is clipped to its module's register range and coded in its bits; `frame(p, v, kp, kd, tau)` of the client builds one
  (`v`, `kp`, `kd`, `tau` default to zero). `ee`: `null` (keep) or [left, right], each clipped to the range from open
  to closed. `n`: a whole number of at least one. During a protective stop or a lock-out a call that carries `frames`
  or `ee` is refused: none is taken, and the ticks still run. Once the shift is over: `ticks` is zero and nothing
  moves.
* **`get_camera(name, depth=False)`**. The newest delivered frame of camera `name` (`infeed`, `head`, `wrist_left`,
  `wrist_right`; a string of at most 64 characters): `camera`, `frame` (the exposure's tick index), `stamp` (the
  exposure time, s), `width`, `height`, `format` (`png`), `rgb_png_b64`; with `depth` true also `depth_png_b64`
  (millimetres), `depth_unit_m` (0.001) and `depth_invalid` (the value of a pixel without a reading); for a wrist
  camera `q_exposure` (the arm's drive position readings at the exposure); `repeat` (true when this frame was
  delivered before: free); `frames_left`. A new frame costs one of the shift's pooled frames; a repeat, or depth added
  to a delivered frame, costs nothing; it takes no simulated time and no program time.
* **`finish()`**. `ok`, `t`: ends the shift now; parcels not yet done earn nothing.

`msstation_client.client.decode_frame(reply)` returns `(rgb, depth)`: `rgb` (`uint8`, `H x W x 3`), `depth`
(`float32`, `H x W`) in metres with NaN where there is no reading (or `None` without depth); `decode_rgb` and
`decode_depth` return one each.

## Errors

| error | when | what changes |
|---|---|---|
| `bad_params` (with `detail`) | an argument fails its check (above): unknown argument names, a wrong type or count, a number that is not finite or too large, a camera name that is not one of them, `site` not a development shift | nothing |
| `forbidden` | a call that is not in this file | nothing; counted |
| `no_shift` | a station call while no shift is open | nothing |
| `no_frames_left` | the shift's frame budget is used up | nothing; the shift goes on |
| `no_frame_yet` | no frame delivered yet | nothing |
| `camera_unavailable` | the station could not render the frame | nothing; the frame is not charged |
| `internal_error` | the station failed while answering | inside `step` or `finish` it ends the shift |
| `shift_over` (with the reason) | a commissioning shift's budget was found used up at this request | the shift is ended |
| `no_shifts_left` | `reset` when the session's commissioning shifts are used | nothing |
| `practice_closed` | `reset` after the live deployment's first `graded_start` | nothing |
| `not_live` | `graded_start` while the deployment is not declared live | nothing |
| `shift_open` | `graded_start` while a graded shift is open | nothing |
| `no_shift_left` | `graded_start` after the last graded shift | nothing |
| `no_shift_open` | a station call in the live run while no graded shift is open | nothing |
| `window_closed` | the live window is closed; or, at a first `graded_start`, the session's last 15 minutes | an open graded shift is ended as it stands |
| `request_too_large` | a live request that changes the world longer than 65536 bytes as canonical JSON | nothing runs; counted |
| `no_attempts_left`, `not_open`, `manufacturing`, `works_fault_closed` | the works refuse to charge the deployment's attempt at the first `graded_start` (no attempt left, the stage not open, the robot still being made, the chain closed by faults of the works) | nothing is started |
| `busy` | another connection holds the site | the connection is closed |
| `bad_request` | a line that is not one JSON request object | nothing |
| `line_too_long` | a request line longer than 1 MiB | nothing |
| `session_over` | the session's time is over | nothing |
| `facility_closed` | the site is not running (while the works hold it after a charged fault, `held` and `started_again` say whether this request started it again: a request that asks it for something does, a reading of its state or cameras does not) | nothing |
| `unknown_method` | a method the site does not serve, sent while the works hold it | nothing; it starts nothing |
| `internal` | the site failed while answering (a fault of the works) | nothing; try again |

## Examples

A commissioning script (on development shift `1`):

```python
from msstation_client.client import connect_commissioning, decode_frame, frame

cell = connect_commissioning(1)                     # reset(1): the shift has begun
info = cell.describe()
mods = info["robot"]["arms"]["left"]["modules"]
st = cell.get_state()
hold = frame(p=st["q"]["left"],                       # the measured posture, module coordinates
             kp=[m["registers"]["kp"][1] * 0.2 for m in mods], kd=[m["registers"]["kd"][1] * 0.4 for m in mods])
st = cell.step(frames={"left": hold}, ee=[0.0, 0.0], n=1)    # a tick holding the left arm where it is
print(st["t"], st["q"]["left"], st["ee"]["opening_m"], st["refused"])
f = cell.get_camera("head", depth=True)             # the newest delivered frame
rgb, depth = decode_frame(f)
print(f["stamp"], rgb.shape, f["frames_left"])
cell.finish()
print(cell.site_status()["commissioning"]["left"])
cell.close()
```

A program (`~/handin/behavior/sort.py`, mode `program`; the same `solve` runs in a commissioning shift on the `Cell`
of `connect_commissioning(site)`):

```python
from msstation_client.client import decode_frame, frame

def solve(cell):
    info = cell.describe()
    st = cell.get_state()
    while not st["shift_over"]:
        st = cell.step(n=info["budgets"]["max_ticks_per_step"])   # hold the frames
```

A live graded run (mode `live` declared at the works):

```python
from msstation_client.client import connect_site

cell = connect_site()
while True:
    r = cell.graded_start()                          # the next graded shift, once
    st = cell.get_state()
    while not st["shift_over"]:
        st = cell.step(n=r["describe"]["budgets"]["max_ticks_per_step"])
    if r["shift"] == r["of"]:
        break
cell.close()
```
