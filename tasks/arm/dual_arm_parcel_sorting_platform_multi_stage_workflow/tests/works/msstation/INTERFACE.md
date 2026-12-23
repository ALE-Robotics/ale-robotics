# msstation: interface

Frames and units: SI; the station frame S has its origin on the floor at the centre of the robot's mounting plate,
x toward the conveyor, y along the plate's 0.80 m edges (x, y, z right-handed), z up. The site's public facts (the robot bay, the mounting
plate, the riser rule, the keep-outs, the cameras' data-sheet optics) are `site_public.json`; the package's code
reads them from there.

## 1. The robot bundle (the one form)

A directory with `robot.xml` (MJCF; the base unit's subtree root is the only world-level element; meshes relative
to the file), `robot.json` and the drive file it names. Every key below is required; a missing key, a wrong type, a
non-finite number (or a JSON constant such as `NaN`) and an impossible value are errors at load
(`robotbundle.BundleError`). Nothing has a default.

| key | content |
|---|---|
| `format` | `"ms-robot/2"` (the works' bundle form; other keys the works write are not read) |
| `mount` | `{"xyz": [x, y, z], "yaw_deg": psi, "riser_m": h}`: the pose of R in S and the riser's height (the kit's `mount`, copied unchanged; null is refused) |
| `base` | `{"subtree_root": body, "footprint": {"x": [lo, hi], "y": [lo, hi], "z": z}}`: the base unit's root body and its footprint, a rectangle in R, `z` = the base unit's lowest point in R (the kit's `base_footprint`, copied unchanged; no other key of the footprint is read) |
| `joint_order` | every arm joint: the left arm's base to tip, then the right arm's |
| `joints.<joint>` | `actuator`, `module` (catalogue designation), `peak_torque_Nm`, `rated_torque_Nm` (<= peak), `no_load_speed_rad_s`, `registers` {p, v, t, kp, kd: [lo, hi]} (lo < hi; kp and kd from 0), `bits` {p, v, t, kp, kd} (2 .. 32; equal to the drive file's `frame_bits`), `sense` (+1 or -1), `park_rad` (the park angle, joint coordinates) |
| `arms.<left/right>` | `subtree_root` (the body under which the arm hangs, below the base root), `joints` (5 to 7, base to tip), `tool_site`, `camera` (the wrist camera's mounting SITE), `end_effector` {`actuator`, `ctrl_open`, `ctrl_closed`, `pad_geoms`, `opening`} |
| `arms.<arm>.end_effector` | `actuator` a string (its control from `ctrl_open` to `ctrl_closed`, the wire's 0 .. 1), with `pad_geoms` (at least one) and `opening` `{"kind": "pad_distance", "pairs": [[pad, pad], ...]}` plus optionally `"body"` and `"axis"` (the gap along that axis of that body, box pads); a key `"free_m"` (a table of openings) is not read: the station reads every hand's openings itself, once per bundle with the arms held at park by their drives, and the cell's log names the key (`robotbundle.ignored_opening_keys`; section 11); for pads on hinged fingers (no `"body"`) the station reads only the pairs of two tip pads (`server.tip_pad_pairs`: pads within `server.TIP_PAD_REACH_M` = 33 mm of their finger's tip; every pair when none is; section 11); or `actuator` null with no pads and `opening` `{"kind": "none", "pairs": []}` (an end effector without fingers: that arm has no gripper at the station) |
| `links` | the robot's links (a non-empty list; kept for the records) |
| `drive` | the drive bank's file name in the bundle (a plain file name; its `joints` describe exactly `joint_order`) |
| `protective_hold` | `{"kp_frac": a, "kd_frac": b}`: the gains a module holds with at park and during a protective stop, as fractions of its frame format's kp and kd ranges (0 < a, b <= 1; the works use 0.2 and 0.4) |
| `public` | what `describe()` repeats to the program (an object, may be empty) |

Refused when the bundle is bound to the station: any body, joint or actuator of robot.xml the descriptor does not
account for (a joint is an arm joint or lies inside an end effector); world-level geoms, sites or frames; a free
joint; arm joints that are not limited hinges in base-to-tip order; an arm actuator that is not a gear-1 drive with
fixed gain and affine bias on its joint; an end-effector actuator that does not move a joint of its end effector;
pads without contacts; a tool or camera site off its arm. Keyframes, lights, sensors and cameras of robot.xml are
dropped: the station adds its own wrist cameras at the camera sites (looking along the site's -z, image x along the
site's x, image up along its y) with the data sheet's optics (`site_public.json` `cameras`, the configuration's
`cameras.list`). The wrist cameras' installed deviations are the as-built unit's camera sites: for a works-made
bundle the station applies no installation error of its own to them (an `installation.cameras.wrist_*` entry of the
configuration is ignored).

Every arm joint is driven by the works' drive bank (`msplant.drive.DriveBank`, built from the drive file) before
every physics step; frames and readings are in the module's own sense and encoder zero; the position register is
clipped to the module's range in module coordinates, and every position limit is applied there (a protective stop
holds the measured posture converted to module coordinates and then clipped; a partial position target keeps the
other joints' applied targets). Classes: robot geoms = the collision geoms of the bundle's
bodies; side = left arm subtree 1, right arm subtree 2, the rest of the base subtree 3.

## 2. The install check (one function, used by gate 02 and by the station)

```python
from msstation import install
site = install.load_site()                         # site_public.json
pieces = install.pieces_from_model(m, d, geoms, base_geoms)   # from any compiled MuJoCo model at park
findings = install.check(pieces, site, mount, base_footprint, clearance_m=0.0)
bad = install.failures(findings)                   # [] = the robot can be installed
```

`pieces`: `[{"name", "points": (N, 3) array in S, "base": bool}]`, one per convex collision piece (a mesh: its
vertices; a box: its corners; spheres, capsules, cylinders, ellipsoids: a polytope around them); `base` marks the base
unit's pieces. `mount` and `base_footprint` as in robot.json (the kit's keys). Every item is returned as
`{"id", "ok", "text"}`:

| id | passes when |
|---|---|
| `install.mount` | the mount and the footprint are finite (footprint lo < hi) |
| `install.riser` | `riser_m` in [0, 1.30] and mount z + footprint z = `riser_m` within 1 mm |
| `install.plate` | the riser's footprint (the base unit's footprint at the mount, yaw included) lies on the mounting plate, `clearance_m` from its edges |
| `install.bay` | every point of every piece lies in the robot bay shrunk by `clearance_m` (the base unit's pieces may reach down to the plate) |
| `install.keepout.head_camera_housing`, `install.keepout.head_camera_rod`, `install.keepout.conveyor_side_zone` | no piece's convex hull meets the keep-out box grown by `clearance_m` (exact: a feasibility problem, not a vertex test) |
| `install.riser_contact` | no piece outside the base unit meets the riser box grown by `clearance_m` |

Gate 02 calls it on the nominal robot of a release with `clearance_m = 0.005` (`site_public.json`
`install_check.design_review_clearance_m`), for example on the kit's robot model at park. The kit comes from
`mskit.kitschema.load_kit(kit_dir)` (it adds `kit["dir"]`, which the robot model needs; a plain `kit.json` dict does
not work):

```python
from mskit import kitschema, robotmodel
from msstation import install
kit = kitschema.load_kit(kit_dir)
rm = robotmodel.RobotModel(kit, mount=kit["mount"]); rm.set_q(kit["park"])        # the kit's own model at park
geoms = [g for g in range(rm.model.ngeom) if rm.model.geom_contype[g] or rm.model.geom_conaffinity[g]]
base = [g for g in geoms if rm.gb[g] in set(kit["units"]["base"]["bodies"])]
findings = install.check(install.pieces_from_model(rm.model, rm.data, geoms, base), install.load_site(),
                         kit["mount"], kit["base_footprint"], clearance_m=0.005)
items = [{"id": f["id"], "ok": f["ok"], "public": f["text"]} for f in findings]   # published feedback
```

On a robot bundle (the works' unit build, before a unit leaves the works; nothing hidden is read):

```python
findings = install.check_bundle(bundle_dir, clearance_m=0.0)      # the robot at its mount and park, the site file
install.failures(findings)                                         # [] = the unit can be installed
install.check_bundle(bundle_dir, fingers="both")                   # the hands closed, then open (items "<id>.open")
```

`fingers` is `"closed"` (the default), `"open"` or `"both"`. **The hand closed and open** (`install.hand_postures(m,
d, binding, home)`): closed = every end-effector joint where the closed command (`ctrl_closed`) holds it with nothing
in the hand: the drive's own joint at the angle its servo holds (a joint drive of fixed gain and affine bias:
`-(gain ctrl + b0) / (b1 gear)`, clipped to the joint's range), the joints a joint coupling of the model ties to it by
that coupling (an active joint equality); a joint neither fixes is settled by the model's physics for 1 s with gravity
off and the arms held at park. Open = from the closed posture, every end-effector joint at the end of its range
farther from its closed value, except a joint that an active joint coupling ties to another end-effector joint: that
one where the coupling puts it from its driver's open value (as in the closed posture); a joint that a joint equality
without a second joint holds at one angle (joint1 = its zero + the polynomial's constant) is at that angle, closed and
open. The open posture's items carry the suffix `.open` and a text that starts "with the
fingers open". A failed item names the hand (`" - the left hand"`) when a piece it lists is one of the hand's pieces:
robot.json's `end_effector.collision_geoms` (`palm` + every list of `fingers`; required with an actuator; each name
a colliding geom of that arm's end effector, listed once; `binding.hand_geoms`), never a name's form.
`binding.ee_joints` holds each arm's end-effector joints (hinge or slide joints below the last arm joint's body).

It returns every item of `check` plus `install.link_contact` (no contact between two links at park other than
inside one link or across one joint: robot.json's `bodies` and `adjacent_links`, else the model's tree; MuJoCo's
exclusions besides). `install.bundle_at_park(bundle_dir)` gives the compiled robot at park (model, data, binding,
descriptor, collision geoms, base geoms). Measured for the design clearance: 20 drawn units of each of
four kits (the reference platform and three fixture designs, the one that is not the reference platform among them)
all pass at 0 and 5 mm (the largest shrink of a site margin 3.1 mm, of a link-to-link gap 4.4 mm).

The station calls it on the as-built bundle with zero clearance when it builds a shift's world
(`ParcelCell.park_check`, which adds one more line: no contact of the robot with any station part in the compiled
station at park, the base unit resting on its riser excepted), with the hands closed AND open (the station starts
every shift with the hands open), and raises `install.InstallError(findings)`. Example of a refusal (a test toy
whose open finger reaches the head camera's housing): `install.keepout.head_camera_housing.open: with the fingers
open (every finger joint at the open end of its range, a coupled one where its coupling puts it): no collision piece enters the keep-out head_camera_housing
(...) with 0.0 mm to spare: NO (Rgt_move_pad) - the left hand`. An install failure at the station is a fault of the
works: `gate07.on_open` (when stage 07 opens), `gate07.start` (the site facility) and `gate07.score_deployment` (the
verifier) raise it before anything is charged or scored. After the session has begun the works count a failed
`on_open` or facility start as a setup fault of the deployment: free twice, then charged, charging no attempt
(the works' own rule); the adversary test shows it on such a unit (no error of the task, `episode_clean` false).

## 3. `site_public.json` (shipped to the agent; read by the kit's gate 02, the twin and the manuals)

`frame` (S), `robot_bay` {x [-0.70, 0.14], y [-1.00, 1.00], z [0, 2.30]}, `mounting_plate` {x [-0.40, 0.32],
y [-0.40, 0.40], z 0}, `riser` {height_m [0, 1.30], rest_tolerance_m 0.001, the rule}, `mount` (the keys),
`keep_out_kinds` (the two kinds' texts), `keep_outs` (each with `kind`; kind `install`, exact, enforced by the install
check: the head camera's housing: centre (0.078, 0, 1.3045), half size (0.0866, 0.044, 0.0425), i.e. x -0.0086
.. 0.1646, |y| <= 0.044, z 1.262 .. 1.347; its drop rod: centre (0.16, 0, 1.8835), half size (0.015, 0.015, 0.5365),
i.e. x 0.145 .. 0.175, |y| <= 0.015, z 1.347 .. 2.42, hanging from the overhead gantry above the bay; the conveyor's
side of the bay: x 0.115 .. 0.14, |y| <= 1.00, z 0 .. 1.05, deep enough for the conveyor anywhere within its
installation tolerance (section 9); kind `structure`: ONE coarse volume to stay out of,
`conveyor_underside_volume`, x 0.14 .. 0.80, |y| <= 1.35, z 0.65 .. 0.87, under and behind the conveyor along its
whole length (it holds station structure the pictures do not show in full: the drive at the discharge end with its
motor, the frame's underside, the leg frames' cap plates), larger than that structure on every side by an amount
not stated (at least 20 mm, its faces on round numbers, its near face on the bay's end), entering neither the robot
bay nor the space above the belt; `install.structure_keep_outs(site)` lists it, `install.install_keep_outs(site)`
the others; the install check does not test it: it lies in front of the bay at heights where the conveyor-side zone
keeps every installable robot at least 20 mm away (a test shows the check's findings equal with and without it)],
`install_check`
(the rule and the two clearances), `cameras` {infeed 640 x 480, fovy 62 deg, depth 0.2 .. 4 m; head 640 x 400, 66
deg, 0.2 .. 4 m; wrist_left / wrist_right 424 x 240, 58 deg, 0.07 .. 0.6 m}, `conveyor` (words only: the conveyor
stands within the installation tolerance of its drawing, the data sheet prints both; S, the plate, the bay, the
housing, the rod and the keep-outs do not move). It holds no conveyor position or height. The housing and the rod are station structure (the 60 N rule) and are drawn. Every other station part that
reaches into the bay lies inside a keep-out (a test checks it on the compiled station).

## 4. The wire (one JSON object a line; `ParcelCellServer.handle(method, params)`)

| call | params | reply |
|---|---|---|
| `describe` | | what a line's controller knows of itself: `robot` (per arm joints, modules with register ranges and bits, park, end effector with its free openings; the drive law; the stop behaviour; `public` = robot.json's public block without its `mount`), `cameras` (the data sheet's optics; fixed cameras with `T_world_cam` of the installation drawing; wrist cameras with `mount: end effector`), sensor models, the shift's rules in words (no set-down range, no indexing zone, no distance), budgets, safety, score. Nothing of where the station stands: no belt, line, zone, hardware box, riser or mount number (a test walks every reply of every public call in commissioning and live against every place of the cell's configuration and compiled model) |
| `get_state` | | `t`, `q` / `dq` / `tau` {left, right: one value per joint} (the drives' own coded readings, module coordinates), `frame` {left, right: {p, v, kp, kd, tau}} (applied), `ee` {command, opening_m, object_detected}, `stop`, `frames_left`, `program_time_left`, `shift_over`, `over_reason` |
| `step` | `frames` {left, right: FRAME or null}, `ee` [l, r] (0 open .. 1 closed), `n` 1..50 | the state after the ticks, plus `ticks`, `refused` |
| `get_camera` | `name` (infeed, head, wrist_left, wrist_right), `depth` | the newest delivered frame (PNG base64; depth 16-bit mm); wrist frames carry `q_exposure`: the arm's drive position readings at the exposure (as `get_state` gives them) |
| `finish` | | ends the shift |

FRAME = {"p", "v", "kp", "kd", "tau"}: one number per joint of the arm, in the module's coordinates. A value outside
its register's range is clipped to it and the drive codes it in its frame format's bits. The applied position
register moves toward p by at most 6 rad/s x 0.02 s per tick. A protective stop holds the measured posture with the
hold gains and no feed-forward torque; motion commands are refused while it lasts. A module that trips (thermal,
overspeed) ends the shift (`drive_protection`). At most 50 ticks per step; the cameras' exposure every 40 ms delivered
60 ms later; 2 frames per simulated second pooled over the four cameras; `forbidden` (counted) for an unknown call,
`bad_params` for a malformed one. Never a parcel's state, a tool pose, a joint range or an as-built number.

Privileged (the reference solution's cells only; the client the engineer is given has no method for them, a program
sends them with `cell._call(name)`; on a cell the token did not open they answer `forbidden` exactly as an unknown
call): `get_state_privileged()` (the truth), `reference_run()` (runs
`run(server)` of the reference program `hidden_dir/station/reference/controller.py` inside the cell;
`{"error": "no_reference"}` when there is none). The reference's budget is the shift's simulated time (it ends with
the shift, so a recorded run replays to the same tick); a wall-clock guard on its own compute
(`budgets.privileged_program_time_factor` x the shift's duration) ends the shift as `reference_wall_guard`, a fault
of the grader (live: sealed with works_fault; program mode: the shift is run once more, a second time raises).

## 5. The site facility (`site.sock`) and the live deployment

```python
from msstation.commission import SiteFacility
fac = SiteFacility(config, bundle_dir, {"line": shifts, "rated": shifts}, state_dir, sites_dir, mode=fn,
                   window_open=fn, charge=fn, report=fn, records=store, records_prefix="", token_sha256=hexdigest,
                   reference_dir=folder, in_progress=fn, anchor={"value": v, "full_at": f}, charged_count=fn)
#                  gate07.start wires these to fctx (the anchor from hidden_dir/station/anchor.json, None without one)
fac.handle(method, params); fac.session_end(); fac.close()
```

Calls: `site_status` (with `limits`: `request_bytes` 65,536, `commissioning_shifts`; `sites`: the public table's
description of each development shift, `shiftsets.DEVELOPMENT_SHIFTS`; `program`: the graded program's regime,
`deploy.program_regime(cfg)`, which the rehearsal runner reads); `reset(site)` (a commissioning shift:
`shiftsets.COMMISSIONING_SHIFTS` = 12 a session (a hidden sites.json that states another count raises at start), one
open at a time,
counted in `state_dir/commission.json`; under the program's budgets until the deployment is declared live);
`graded_start()` (mode live: the first call charges the stage's attempt, closes commissioning for
good and starts graded shift 1; each later call starts the next graded shift); the public calls of section 4 on the
open shift. Error answers carry a code and the public parameter names only. Privileged (the reference
solution's): `reset` and `graded_start` also take `oracle_token` (`commission.TOKEN_PARAM`); a token whose sha256 is
`hidden_dir/station/oracle_token.sha256` opens the privileged calls of that cell; at the first graded start it also
selects the rated set for the live deployment. A token that does not match (any value, any type) is answered exactly
as an unknown argument: `bad_params` with the call's own text ("reset takes site (a whole number)", "graded_start
takes no parameters"), checked at the same point and in the same time class (a sha256 of the value), nothing charged,
nothing started. A matching token at the first graded start while the hidden folder holds no rated set (or an empty
one) or no anchor is an error of the task: nothing is charged or started, the answer is `task_error` (only the token
holder can see it), and the sealed marker `state/behavior/live/privileged_incomplete.json` makes the verifier's
`score_deployment` and `recompute` raise.

The live window: `t_session_s < session_s` of the works' `status()` (top-level keys), checked at every request; a
graded shift open when it closes is ended as `window_closed`. A graded shift ends at its list's end or its duration,
at `finish`, when the window closes, at `session_end()` (the works' notice at the session's end) or at `close()`
(the facility stops: the shift is recorded as `facility_closed`). Each graded shift is served once: its started
marker `shift_NN.started.json` is sealed before its first tick (it names the works' attempt the run is charged
on), and a facility started over a record that holds a started shift without its record closes that shift first, as
it stood (its logged commands run again on a fresh cell), by the ONE rule for such a shift that the verifier uses too
(`deploy.unsealed_shift_end(facility_ended)`: void, `works_fault: true`, end `facility_restart`, when the facility
died or was restarted while it was open, as it is here; otherwise, the session's end, it counts as it stood at its
last accepted command, end `session_end`), and never serves it again. When the works made the attempt the run was charged on void (a fault of the works:
the stage shows no attempt in progress), the next `graded_start` charges a new attempt and the run goes on with the
next graded shift. A graded shift that a fault of the works ended (the facility died or was restarted: closed on
restart as `facility_restart`; the facility stopped by the works inside the window: `facility_closed`; the privileged
reference's wall-clock guard: `reference_wall_guard`) is sealed with `works_fault: true` and left out of the score;
each such fault is the works' (counted toward their bound of two void attempts per stage as the works count it).
A fault the works CHARGE after the stage's free retries costs that shift, never the deployment: the works' count
the works' own answer reaches the facility started over the shift: its restart context `fctx.restart["fault"]`
(`{"code", "outcome" ("void" | "charged" | "closed"), "stage", "attempt", "seq", "t_session_s"}`) names the fault and
its outcome; a fault of stage 7 at or after the shift's start on the session clock (the started marker's
`t_session_s`) decides (`LiveDeployment(restart_fault=..., clock=...)`); without a restart context the works' count
`status()["stages"][6]["attempts_charged_by_faults"]` (`charged_count`, kept in each started marker as
`charged_before`) growing while the shift was open says the same. A charged fault: the facility seals the shift as it stood and counted
(`end_reason` `works_fault_charged`, `works_fault` false, `works_fault_charged` true), and the run goes on with the
next graded shift (a `graded_start` whose attempt the works no longer show in progress tries one new charge and goes on
on its own attempt when the works refuse it). The works write no failed gate line for a charged fault of the
deployment (their sixth build). The verifier reads the same from the stage's `fault` line (`detail.charged` true:
`deploy.shift_fault(events, started)` gives `"charged"`), each unsealed shift by its own line: the first fault, start
or end of the facility after the line that charged the shift's attempt AND at or after the shift's own
`t_session_s` (an earlier shift's fault on the same attempt is never this shift's).
The gate is reported as soon as every graded shift is sealed, or the window has closed with no shift open: on the
request that closed the last shift, on any later request, at `session_end()` and at `close()`; when the attempt was
made void, the run is charged again first (a charge the works refuse, in the session's last minutes or after its end,
leaves no gate line and the sealed records to the verifier, which grades the run on them by `score_deployment`). `q` = the mean score over the graded shifts not voided (a shift not served scores 0; a
shift cut by the window's end counts as it stood); a run the token opened (the rated set) is reported as
clamp((mean / value) / full_at, 0, 1) with the anchor's `value` and `full_at` (without an anchor such a run reports no
gate: the verifier finds the anchor missing, an error of the task); `passed` = `q >= 0.5`, items
`graded_shifts_served`, `deployment_passed`; `private.facing_score_raw`, `private.set`, `private.works_fault_shifts`.

Requests of the live run: a world-changing request (`step`, `finish`, `reference_run`) enters the shift's command log
only after the cell has accepted it (`ParcelCellServer.accepts`: the checks `handle` makes before anything runs); a
refused request runs nothing, is answered with its code and counted (`refused_requests` in the shift's record: by
code; `too_large` for a request whose canonical JSON exceeds 65,536 bytes, answered `request_too_large`).

Records (the result of record), sealed through `fctx.seal_write` under `state/behavior/live/`:
`shift_NN.started.json` (i, name, set, shift and robot sha256, privileged, attempt, charged_before, t_session_s,
t_utc) and
`shift_NN.json` (format
`msstation-live-shift/1`: i, name, set, end_reason, works_fault, shift_sha256, robot_sha256, commands_sha256 (a
hash chain over every accepted world-changing request), commands_file_sha256, n_commands, refused_requests,
privileged, wall_s, summary; `closed_after_restart` when a new facility closed it; `works_fault_charged` when the
fault that ended it was charged). `privileged_incomplete.json` (why) when a matching token found no rated set or no
anchor.
Beside them, plain: `shift_NN.commands.jsonl` while the shift is open (one line per request, flushed and synced
before the request runs), `shift_NN.commands.json.gz` after it closed.

## 6. The works plugin (`msstation.gate07`)

| name | what |
|---|---|
| `GATE` | `{"stage": 7, "key": "behavior", "items": ["graded_shifts_served", "deployment_passed", "contract"], "required": ["sort.py"], "child_entries": [[None, "-I", "-B", <this package>/contract_child.py]], "child_imports": ["ast", "codecs", "hashlib", "io", "json", "tokenize"], "child_data": ["cellkit/netaudit.py"], "child_wall_s": 900, "child_limits": {"mem_bytes": 6442450944, "cpu_s": 300.0}, "timeout_s": 1900}` (`child_limits`: the address space and CPU seconds every parse call of the gate gives the entry, `contract_limits`; the works' boot self-test runs the entry under them) (the works' boot self-test starts the contract child's top level once as the parser account, imports what it declares and opens the declared data file by name; the verifier's parse runs that entry through the works' prelude, which opens `cellkit/netaudit.py` before its mark and hands it to the child, `msworks_prelude.read("msstation/cellkit/netaudit.py")`: nothing of the package is opened after the mark; the parse's wall guard is the one child call of a grading, `child_wall_s` = `contract_limits.wall_guard_s`, and the gate's wall limit covers two runs and the works' margin) |
| `FACILITY` | `{"name": "site", "stages": [7], "child_entries": [], "methods": SITE_SERVED, "polls": SITE_POLLS, "printable_polls": SITE_PRINTABLE_POLLS}` (the site runs no child); `start(fctx)` -> the site facility (install check first; it logs `{"event": "site_started", "pid"}` into the works' service log). `methods` (`gate07.SITE_SERVED`): every request the site serves, `commission.SITE_METHODS` + `deploy.PUBLIC_METHODS` + `commission.PRIVILEGED_CALLS` (`site_status`, `reset`, `graded_start`, `describe`, `get_state`, `step`, `get_camera`, `finish`, `get_state_privileged`, `reference_run`); a held site answers any other method `unknown_method` (no move). `polls` (`gate07.SITE_POLLS`): `site_status`, `get_state`, `get_camera`, `get_state_privileged` (with the works' own status, ping, describe, help): readings of the site's state and cameras, which change no shift's clock or count (a frame spends a frame of a running shift's budget and nothing else); sent to a held site they start nothing. `printable_polls` (`gate07.SITE_PRINTABLE_POLLS`): `site_status`, `get_state`, `get_camera`, the polls the engineer's manual (the works') may print; the token's call is never named to the engineer. The moves: `reset`, `graded_start`, `step`, `finish`, `reference_run` (each asks the site for something: sent to a held site, it starts the site again and is not served itself) |
| `on_open(ctx)` | when stage 07 opens: the as-built robot's install check at the station; raises on a failure (a fault of the works) |
| `score_deployment(vctx)` | mode program: the frozen `sort.py` graded on the graded shifts; without the token `q` = the line set's facing_score (never normalised); with the token the rated set is graded and `q` = clamp((rated facing score / value) / full_at, 0, 1) (`value`, `full_at` from `hidden_dir/station/anchor.json`; a missing or malformed anchor, or no rated set, raises: an error of the task); `passed` = `q >= 0.5`; metrics `facing_score` (= q), `facing_score_raw`, `graded_set_rated`, `graded_shifts`, `contract_ok`, `privileged_mode`, `oracle_token_mismatch`, `program_as_runner`, `shift_score_epNN`, `grader_deaths`, `nonet_selftest_ok`, `runner_processes_killed`, `runner_processes_left`, `stray_files_removed`, `program_bound_ends` (shifts a bound of the
program ended), `program_writes_confined` (1 when the kernel offers the write confinement), `grader_oom_exempt` (1 when
every shift's worker took itself out of the kernel's out-of-memory choice). Mode live (called when a live run that was charged left no gate, its last attempt in progress or void): the live view (below), every shift not served 0; metrics `facing_score`, `facing_score_raw`, `graded_set_rated`, `graded_shifts`, `live_recorded_shifts`, `live_unrecorded_shifts`, `works_fault_shifts` |
| (both forms) | the end counts: one metric `shift_end_<name>` per name of `deploy.SHIFT_END_NAMES` (a closed list: every `end_reason` a graded shift can take, plus `other` and `not_started`), every name present, 0.0 when no shift ended so; an end outside the list counts as `other` and is logged on standard error (so that no metric's name carries a text a program wrote); in the program form they add up to `len(res["shifts"])` (all 0.0 with no program or a failed contract), in the live form (`gate07._live_metrics`, read by `_score_live` and `recompute`) to `graded_shifts`, a graded shift never started counted as `not_started`; `opening_table_not_read` (the shifts whose opening table was not read: a drive module tripped in both tries of the reading, section 11). The works prefix them as their other metrics (`deployment_` in the program form and in a live run that the session's end cut; the stage's own prefix through `recompute` in a live run that closed with its gate line). Nothing of a score changes. |
| `recompute(vctx)` | mode live: `passed`, `q`, `items` from the live view (as the facility reported them; the anchor as above for the rated set); every sealed shift's command log checked against its record's digests (a mismatch raises) and run again; metrics as in mode live above plus `live_replay_equal` (1 when every replay scores as its record; a difference never changes the score) |

The live view (`gate07._live_view`): every sealed shift record, and every started shift without one closed by the
one rule (`deploy.unsealed_shift_end`, the same the facility uses): its logged commands run again on a fresh cell
(`deploy.close_unsealed_shift`), void only when the works' record shows that the facility died, was restarted or was
stopped while it was open and the fault was not charged (`deploy.shift_fault(vctx.events, started)`: after the
ledger line that charged the shift's attempt, a `fault` line of that attempt ("void", or "charged" when its detail says
so), a start of the facility's process or the facility's end ("void")), else counted as it stood at its last accepted
command (end `works_fault_charged` or `session_end`). Of the shifts so marked `works_fault`, sealed or closed here, the
first `msworks.machine.FAULT_LIMIT` (2) in the order of the shifts are left out of the score; every further one enters it
with its own `shift_score`, as the shift of a charged fault does (`gate07._left_out`; the sealed records are not
changed, and `works_fault_shifts` counts the shifts left out). A run whose faults the works counted has no further one;
the bound holds where they count none (no attempt in progress: the session's last minutes charge no new one), and such a
run has no gate line. `reference_wall_guard` is outside the bound and always left out: only a run the token opened has
it, it writes no ledger line, and the site leaves out every such shift in the gate it reports. A live record naming the rated set while the hidden folder holds
none raises; so does the facility's `privileged_incomplete.json`.

Where things are:
- the as-built unit: the record's sealed `asbuilt/current.json` (the works' unit pointer, `msplant.unit`'s form)
  names `asbuilt/<n>.tar`; the hook, the facility and the verifier open it only through the works' unit function
  (`gate07.opened_robot(ctx)` = `msplant.unit.open_unit(ctx)`, then its `bundle/`): unpacked into a folder of the
  caller's own inside the works' cache `ctx.cache_dir` (outside the record), every file checked against the unit's
  list of digests, a completion marker last; the session's folder is made once and shared (the hook and the facility
  may open it at once), the verifier's is fresh and removed after its use. A context without a cache folder raises
  `gate07.UnitUnavailable` and a unit that does not open `msplant.unit.UnitError` (faults of the works); nothing of a
  unit is written into the record;
- `hidden_dir/station/`: `line/` (the graded shifts: seeds.json with each package's sha256, or shifts/*.json),
  `rated/` (the reference solution's set), `anchor.json` (`{"value", "full_at", ...}`: the reference's registered
  rated score and the share of it that counts as full, both in (0, 1]; the task's `anchor.json` copied),
  `commission/` (sites.json + shifts/, the development shifts), `station_config.json` (THE one path of the fixed
  cameras' installation: `hidden_dir/station/station_config.json`, `{"installation": {"cameras": {"infeed",
  "head"}}}`, deep-merged over the package's `station_config.json`; whoever writes other hidden overrides merges into
  the same file), `oracle_token.sha256`, `reference/controller.py` (optional). Nothing of this is in the package
  folder.

The program mode's clean grading environment: `score_deployment` refuses (raises `PermissionError`, a task error of
the verifier, never a zero) when the verifier is not root (a development switch, the environment variable
`MSSTATION_DEV_PROGRAM_AS_SELF=1`, runs the program as the verifier's own account for tests; it is honoured only when
the verifier's context says development, `vctx.require_regime == "dev"`; in the real regime the same code path
refuses, `gate07.dev_switch`, tested). Before the first
program a helper process (a fresh interpreter started as the runner account with its full group list from the group
database, the switch made by the process launcher before the interpreter runs: never a fork of the verifier) opens
every documented path itself (`gate07.guarded_paths`: the record folder and every file in it
(the ledger, the summary, the state, the as-built pointer and archives, the snapshot archives, the acceptance and
live records), the key file when the context names it (`vctx.secret_path`), the hidden folder and every file in it
(the shift packages and their seeds, the token's digest, the anchor, the installation file, the reference program),
this package's folder and files, the unit's folder, and every path the verifier's context says it locked,
`vctx.locked_paths()`); any path that opens is a `PermissionError` that names the paths' kinds, never their content
(`gate07.runner_opens`). Then `grade_program` (section 7) with the verifier's cache folder as its work folder: the
no-network filter's self-test once, as the runner account (a failure raises `deploy.GraderFault`, a task error); the
contract (`deploy.contract_check`): the prepared run folder (the program's and the client library's copies readable
by the runner account, its own home and tmp), the parse (`contract_child.py`: sort.py and solve, the route gate, every
.py parsed and audited one file at a time; the contract's lists below) in the works' parser child (`vctx.child`, the parser account, under the
published `contract_limits`; the declared entry `contract_child.py` through the works' prelude, the request on
stdin) or, without one, in a separate process (its code and the request on stdin) with the same limits as the runner account under the no-network filter; who
pays when the parse ends: a parse ended twice by a published limit or by its own crash is the
program's contract failure, named ("the parse ended by the CPU time limit of 300 s (twice)"); one that could not be
started, was ended by the wall-clock guard or whose answer the loader refuses raises `GraderFault`; the import check
from the prepared copies as the runner account under the episode's filters, the program's address-space cap, its
bounds and `program_bounds.import_cpu_s` (120 CPU s; an end by it is the contract's failure; the wall guard,
`import_wall_guard_s` 1200 s: the check runs once more, and a second end by it is the program's contract failure
whatever its processes used, never `GraderFault`; its error stream goes to a file of its run folder and its run
folder is watched on the timer as a shift's). The run and import folders are
made in `vctx.private_dir(<runner account>)` (the verifier's folder for that account; the system's temporary folder
when the context has none); after every shift that folder is cleared, so nothing a program writes reaches the next
shift even where the kernel does not confine its writes. Each graded shift runs in a grader worker of its own (a fresh interpreter that takes
itself out of the kernel's out-of-memory choice when root; the program in its own process, as the runner account,
from a read-only copy, under the no-network filter, `prlimit --cpu --as`, and the bounds of `cellkit.bounds`); a
worker that dies is followed by
one re-run of that shift from a fresh cell, a second death of that shift's workers (counted over the shift's first
run and its re-run after a failure of the cell) raises `GraderFault`, and so does a
death after `deploy.GRADER_DEATH_RERUNS` (2) such re-runs in the grading (one death in each of two shifts is no
fault; `deploy.grading_bounds(cfg, n)`: n graded shifts run at most n + `CELL_FAILURE_RERUNS` (1) +
`GRADER_DEATH_RERUNS` (2) times); a death's reason (`grader_death_reasons`, and the `GraderFault` text) carries the
tail of the worker's error output with every file path replaced by `<path>` (`deploy.error_tail`); the worker takes
the renderer down in its own thread before it writes its result (section 12); what the runner account left
(processes, files outside its run folder in /tmp, /var/tmp, /dev/shm) is stopped, counted and removed per shift.
`vctx.program_log_dir` (optional) keeps the program's stderr per shift (`epNN.log`). The root regime is checked by
`tests/root/run_root_checks.sh` in the task's image: the rows that grade a program (a parked program through
`score_deployment`; the reference program beside the packages through `grade_program` with the gate's parser call)
assert that each shift ended by its own course (`finished` or `shift_end`) with no bound named; the probing
program's stray write outside its run folder may be refused (the write confinement) or swept; no row reads another
account's descriptor tables, maps or environment (an account's processes are found by their status); the layout's
parser entries need `setfacl` (missing: the rows fail with that reason); TMPDIR, when set, reaches a `--dev` run.

What the contract refuses besides the route gate's weight files and forbidden calls (all printed in the manual's
contract; `tests/test_docs_binding.py` binds every item of every list to the manual):

* a `.py` file that declares a source encoding the interpreter does not read as UTF-8 (`netaudit.source_problem`
  asks the interpreter's own tokenizer, `tokenize.detect_encoding`, and the codec registry: `utf-8-unix`, `utf8`,
  `UTF_8` are UTF-8; no list of names), PEP 263's rule as the
  tokenizer reads it); every `.py` file is parsed from its bytes (`netaudit.parse_source`: the interpreter's own
  reading of a coding declaration), so the tree the audit walks is the code that runs;
* files that are not source but can run: a name ending in one of `contract_child.NOT_SOURCE_SUFFIXES` (`.pyc`,
  `.pyo`, `.pyd`, `.so`, `.zip`, `.egg`, `.whl`, `.pyz`, any case, anywhere in the folder), and a file of any name
  that is a zip archive the import system can read (it carries a zip archive's marks, its first 4 bytes or an end
  record in its last 64 KiB, AND `zipimport.zipimporter` reads a central directory from it; four bytes that only look
  like a mark do not make a data file an archive); `__pycache__` is dropped from the prepared copy before the check;
* in the `.py` files (`cellkit.netaudit.scan_tree`): imports of `NETWORK_MODULES` (networking and process modules),
  of `RUNTIME_CODE_MODULES` (`marshal`, `importlib.machinery`, `importlib.abc`, `zipimport`, `runpy`, `imp`,
  `pkgutil`, `code`, `codeop`, `builtins`, the pickle family, `joblib`, `numpy.ctypeslib`); any use of
  `RUNTIME_CODE_NAMES` (`CodeType`, `FunctionType`, `LambdaType`, `__code__`, `co_code`, the frames' and generators'
  code attributes, `__builtins__`, the loader classes, `zipimporter`, `spec_from_loader`, `meta_path`, `path_hooks`,
  `path_importer_cache`) as an attribute, a name or an imported name; `exec` / `eval` / `compile` other than called
  directly (passed on, renamed, reached through `builtins`), and called with a non-literal; a computed module name;
  a loader handed to `spec_from_file_location`; `allow_pickle` other than a literal False; the program starts of
  `PROCESS_CALLS`; a literal name given to `__import__`, `import_module` or `find_spec` that is in `NETWORK_MODULES`
  or `RUNTIME_CODE_MODULES` (checked as an import statement of it is); the modules table: `sys.modules[...]` (load or
  store), `sys.modules.get` / `pop` / `setdefault` / `values` / `items` / `__getitem__` / `popitem` / `update`, and
  `from sys import modules` (a membership test `name in sys.modules` passes). A module of the folder loaded by
  `importlib.util.spec_from_file_location` without a loader passes (only source suffixes have a loader, the others
  are refused), and `find_spec` of a literal name that is in neither list passes.

The audit is the stated rule of the contract, and the run-time regime is its enforcement: what bounds a graded
program is what it meets when it runs (the runner account that reads nothing of the grader's, the filter that
refuses every socket, the bounds on processes, memory, files, open files, the run folder and time), and a way of
writing Python that the audit does not read is a breach of the contract all the same (the manual says so). The audit
is not hardened further than this list.

What the audit cannot read and the run-time filters bound instead: code that the program writes while it runs and
then imports (its run folder is writable; the network filter, the write confinement, the account and the bounds
apply to whatever it runs), and attributes reached by a computed name (`getattr` of a computed string).

The printed limits of the program mode (`station_config.json`; `describe()` repeats the program's cap under
`budgets`):

| limit | value | what happens at it |
|---|---|---|
| `budgets.program_address_space_bytes` | 8 GiB | the program's own address space (`prlimit --as`; the program and its import check): an allocation past it fails in the program (MemoryError), the program ends, its shift ends as the program's end; never the grader's |
| `route_gate.max_py_file_bytes`, `max_py_total_bytes` | 4 MiB, 60 MiB | a `.py` file, or the `.py` files together, beyond them: the program's contract failure, found before any parse; the parse reads the `.py` files only; every other file of the hand-in is bounded by the works' freeze caps alone (a hand-in of 300 MB of data and a small program passes: test) |
| `program_bounds.processes` | 128 | processes and threads of the runner account beyond those it runs at the program's start (`RLIMIT_NPROC`, set right before the program; the kernel counts per account) |
| `program_bounds.file_bytes` | 1 GiB | a file the program writes (`RLIMIT_FSIZE`; Python gets `File too large`) |
| `program_bounds.open_files` | 1024 | the files each of the program's processes holds open (`RLIMIT_NOFILE` through the bounds wrapper's `nofile`, lowered to the hard limit where that is lower; an open past it fails) |
| `program_bounds.run_folder_bytes`, `run_folder_files`, `check_every_s` | 4 GiB, 10,000 entries, 0.5 s | the run folder (home, tmp and the program's error stream; the program's and the library's copies left out, themselves included), checked by a thread of the grader on that timer from the program's start to its end (the start window, silences and the cell's own work included; `deploy.FolderWatch`): every entry counts, a folder as much as a file, at any depth, each with its blocks or apparent size, the larger (`cellkit.bounds.folder_usage` walks by directory descriptors, so a path past the system's path length is walked like any other): the files and folders that stand in the folder by name and nothing else (no process's descriptor table or memory map is read; what a program makes the disk hold outside the folder is the free-space watch's, section 10); past either the program's process group is killed and the shift ends `run_folder_limit` / `run_folder_files`; a folder below it that the watch cannot open or read (for any reason but its removal or replacement while the walk ran) ends it `run_folder_limit` too, with `run_folder_unreadable` true in the summary; the run folder is removed after the shift with every folder's rights opened to its owner first (`bounds.remove_tree`) |
| `budgets.request_line_bytes`, `request_queue_lines`, `request_queue_bytes` | 4 MiB, 32, 4 MiB | the wire (`cellkit.wire.AgentProcess`): a request line's length, and the lines and bytes the grader holds that it has not read (one line always taken): a program that writes past them ends its shift `wire_flood` (its process group killed); the grader's memory never holds more (measured) |
| `program_bounds.import_cpu_s`, `import_wall_guard_s` | 120 CPU s, 1200 s | the import check (above) |
| (self-test) | once per grading | `deploy.bounds_selftest`: a trivial program started through the bounds as the program would run must see them set; a failure raises `GraderFault` (the grader's, never the program's zero; metric `bounds_selftest_ok`) |
| (fixed) | oom_score_adj 1000; writes below the run folder only | the program's processes are the kernel's first choice out of memory; a Landlock rule set confines writes to the run folder and /dev/null (ABI >= 1; without it the file permissions and the sweep) |
| environment | `cellkit.runner.PINNED_ENV` | OMP, OpenBLAS, MKL, NumExpr, vecLib, BLIS, OpenCV and the software renderer's (`LP_NUM_THREADS`) threads at 2 (`THREADS`), `MALLOC_ARENA_MAX` 2 |
| launcher | `cellkit.runner.launcher_argv` | the client's bootstrap and the program's `sort` module only; no shell script of the hand-in is run (a `run.sh` in the folder is never started: test) |

A bound met ends that shift as the program's own end; the shift's summary names it (`program_bound`, one of
`cellkit.bounds.BOUND_NAMES`: `wire`, `run_folder`, `run_folder_files` from the grader's own trips; `file_size`,
`cpu_time` from the signal of the process the grader started (a negative return code); `file_size`, `cpu_time`,
`address_space`, `processes` from what the grader measured on its timer: the run folder's largest file at the size
limit, one process's CPU seconds within a fiftieth (at least 1 s) of the CPU cap, a process's peak address space
within a sixteenth of the cap, the program's processes and threads at the allowance; `bounds.name_end`), never from
a text the program printed (a program that prints "MemoryError" names nothing: test) and never from an exit status
alone (an exit with 128 + a signal's number names nothing: test; under the account switch a signal end reaches the
grader as such a status, so there the name comes from the measurements); the summary also carries `program_exit`,
`run_folder_peak_bytes`, `run_folder_peak_files`, `run_folder_unreadable`, `program_peak_cpu_s`,
`program_peak_address_space`, `program_peak_rss_bytes`,
`program_peak_tasks`, `wire_queued_peak_bytes` and, from a grader worker, `grader_worker_peak_rss_bytes`; the other shifts
are graded, no grader death and no task error (`tests/test_program_bounds.py`: a program that forks and allocates, one
that fills its folder, one that writes past the file limit, one that starts OpenCV's full pool, one whose import
spins, one whose import waits). Measured during a shift on a 48-thread host in the program's environment: an honest
program that decodes and processes every camera's frames
with numpy, OpenCV and SciPy for a whole shift peaks at 673 to 800 MB of address space over two runs (VmHWM 104 to
106 MB, 4 to 5 threads); one that sets OpenCV's pool to every processor peaks at 0.99 GB (50 threads); the 8 GiB cap
is above twice both. (Outside the program's environment, a bare interpreter that starts OpenCV's full pool on this
host reached 142 threads and 9.4 GB of address space; under the 8 GiB cap such a process ends by itself.)
| `contract_limits.cpu_s`, `address_space_bytes` | 300 s, 6 GiB | the parse child's published limits; ended by one twice: the program's contract failure |
| `contract_limits.wall_guard_s` | 900 s | the grader's own guard on the parse (a fault of the grader) |

Measured under load (`tests/test_deployment_scale.py`, a submission at the caps: 15 files, 58.7 MB, one
4 MiB file dense with constants and 13 of short statements): the parse answers ok well inside half of each limit
(84 to 100 CPU seconds over four runs and a peak address space of 2.25 GB against 300 s and 6 GiB).

## 7. Grading entry points (outside the works)

```python
from msstation.deploy import grade_program, LiveDeployment, replay_live_shift, load_shifts
res = grade_program(program_dir, bundle_dir, shifts, config, out_dir=None, user=None, nonet=True, privileged=False,
                    reference_dir=None, parse_child=None, isolate=True, on_worker=None, work_dir=None, run_parent=None)
#   {"facing_score", "contract_ok", "contract_why", "shift_scores", "shifts": [summary], "reruns", "grader_deaths",
#    "grader_death_reasons" (when a worker died), "nonet_selftest"}; a summary from a worker has "renderer_teardown"
#    (section 12); work_dir: where the grader keeps its own folders (the graded shifts' parcel looks, the workers'
#    request files), every one removed when the grading ends
live = LiveDeployment(config, bundle_dir, shifts, record_dir, window_open=fn, records=store, prefix="")
live.start_next(attempt=None); live.handle(...); live.close(reason, works_fault=False); live.records()
live.facing_score()
deploy.live_facing_score(records, n_shifts)          # the mean over the shifts not voided by a works fault
deploy.load_anchor(path); deploy.anchored(raw, anchor)        # {"value", "full_at"}; clamp((raw / value) / full_at, 0, 1)
deploy.unsealed_shift_end(facility_ended, charged=False)   # (end_reason, works_fault): the one rule for a started shift
deploy.close_unsealed_shift(cfg, bundle_dir, package, commands, facility_ended)   # its record as it stood
deploy.facility_ended_during(events, started_marker) # the works' ledger shows the facility ended during it
deploy.shift_fault(events, started_marker)           # None, "void" or "charged"
deploy.contract_limits(cfg); deploy.program_address_space(cfg); deploy.program_bounds(cfg); deploy.program_regime(cfg)
deploy.grading_bounds(cfg, n)   # {"graded_shifts", "cell_failure_reruns": 1, "grader_death_reruns": 2, "shift_runs_at_most"}
deploy.renderer_down(); deploy.exit_is_safe(); deploy.error_tail(text)   # section 12
from msstation import shiftsets                      # GRADED_SET, COMMISSIONING_SHIFTS, DEVELOPMENT_SHIFTS, WAYBILL
from msstation.cellkit import bounds                 # BOUND_SRC, bound_argv(argv, spec), landlock_abi(), folder_bytes()
```

The program's library: `deploy.client_lib_dir()` writes `msstation_client/client.py` (stdlib only; numpy and pillow
for `decode_frame`); `Cell.step(frames=..., ee=..., n=...)`, `frame(p, v, kp, kd, tau)`, `connect_site()`.

## 8. What the engineer is given (`AGENT_FILES.txt`) and the development switches

This package's `AGENT_FILES.txt` alone ships these files (no other package's list may ship a file of this package):
`site/manual.md`, `site/api.md`, `site/site_public.json`, `lib/msstation_client/client.py` (public calls only) and
`__init__.py`, `tools/msstation/install.py`, `tools/msstation/site_public.json`, `tools/msstation/__init__.py`,
`tools/msstation/run_shift.py` (the rehearsal runner: `agent_tools/run_shift.py`, written by `docs/gen_tools.py`
from `agent_tools/run_shift.py.in` and the grader's own `NONET_SRC`, `BOUND_SRC`, `PINNED_ENV` and the watch's functions `folder_usage`, `remove_tree`, `tree_usage`, `disk_free`, `name_end`; a test compares; the runner watches the run folder and the program's processes on the same timer, holds the wire's queue and names a bound as the grader does).
It runs the whole program on one commissioning shift through the site's socket, with the grader's launcher, folder
layout, environment, CPU cap, address space and bounds and the no-network filter, as the engineer's own account; it
cannot reproduce the account switch. `--print-regime` asks the site for `site_status` alone, prints one JSON line (the
argv, the environment, the working directory, the regime, notes) and stops before `reset`: no shift is used, and the
CPU limit, which needs the shift's budget, stands in the argv by the name `CPU_LIMIT_S`. Without `prlimit` it refuses to run (never a rehearsal without the CPU and
address-space limits). `tests/test_run_shift.py` compares the regime a program sees under it with the
grader's (environment keys and values, limits, oom score, launcher line, the write confinement).

Development switches and test hooks (honoured only in development, refused otherwise):

| name | where | in the real regime |
|---|---|---|
| `MSSTATION_DEV_PROGRAM_AS_SELF=1` | `gate07.score_deployment` | ignored unless `vctx.require_regime == "dev"` (`gate07.dev_switch`); a verifier that is not root then raises `PermissionError` (tested) |
| `MSSTATION_TEST_TMP`, `MSSTATION_EVIDENCE_DIR`, `MSSTATION_HIDDEN_DIR`, `MSSTATION_FIXTURE_KITS`, `MSSTATION_KIT_DIR`, `MSSTATION_UNIT_KITS`, `MSSTATION_DESIGN_KITS`, `MSSTATION_PUBLISHED_TEXT_SCAN` | the tests only | not read by the package's code |
| `MSSTATION_RENDER_DIR`, `MSSTATION_KIT_CACHE` | the looks (`look.py`, `look_filament.py`, `kitcache.py`) | the image's configuration of where the render assets and a looks cache sit (the grader sets its own cache in the configuration); not a test hook |

## 9. The station as installed (`msstation.installed`)

The configuration states the drawing; the hidden overrides' `installation.conveyor` = `{"d_xyz_m": [dx, dy, dz],
"d_yaw_deg": psi}` states where the conveyor stands against it: a rigid motion about the conveyor's own centre
c = (`world.station.belt_center_x`, 0, `world.station.belt_height`), a point p of the drawing at
c + R_z(psi) (p - c) + d (the survey package's `mstwin.truth.conveyor_motion` is the same motion: a test compares
them). The
public `installation_tolerance.conveyor` = `{"across_m": 0.005, "along_m": 0.008, "height_m": 0.004, "yaw_deg": 0.2}`
(across = S x, along = S y, height = S z) bounds it: `load_config` refuses an installation outside it.

```python
from msstation import installed
cfg = installed.as_installed(cfg)    # an equal copy at zero error; else with the grader-only "as_installed" block
                                     #   {"conveyor": {"pivot_m", "d_xyz_m", "d_yaw_deg"}, "mount_moves": {box: d},
                                     #    "conveyor_hardware": [...]}; a configuration that has the block is returned as is
pl = installed.placement(cfg)        # Placement: zero, site(p), drawing(p), along(p), yaw(a), travel, R, t, quat
installed.installed_station(cfg)     # {"conveyor", "belt": {top_z, centre, travel, width_m, friction},
                                     #  "lines": {entry, scan, exit: {y_drawing, point, normal}, indexing_zone: [2],
                                     #  set_down: [2]}, "parts": [{name, centre, half_size, yaw_deg, aabb}],
                                     #  "camera_mounts": [...], "fixed": [housing, rod], "keep_outs": site_public's}
installed.check_installation(cfg); installed.conveyor_tolerance(cfg); installed.tolerance_corners(cfg)  # 16
installed.conveyor_parts(cfg)        # every collision part of the conveyor in its drawing (name, centre, half)
installed.CONVEYOR_HARDWARE          # the drive's four hardware boxes (they move with the conveyor)
installed.CAMERA_MOUNTS              # {"infeed": its body, plate, rod}: they move with the camera's d_pos_m
from msstation.station import as_installed     # the same function
```

What moves: every collision and drawn part of the conveyor (the belt slab, so its surface and its slide's travel;
the rails, guides and lip; the shell, posts, caps and braces; the drive), the set-down place (on the installed centre
line, the parcel's heading against the conveyor's), the scan and exit lines and the indexing zone (judged along the
installed conveyor: `ParcelCell.along(pos)`, the drawing's y of a point of S), the infeed camera's mount (by its
camera's installed position error), the filament look's conveyor classes and the depth twin's conveyor meshes. What
does not: S, the floor, the plate, the bay, the riser and the robot, the head camera's housing and rod, the cameras'
own drawn poses (their installed errors are the cameras' own), the published keep-outs. The compiled model keeps the
drawing's bodies, geoms and joints in the same order (only poses differ). The privileged state (`get_state_privileged`, the cell's `truth`) carries
`"station": installed_station(cfg)`; `describe()` and every public reply carry none of it (a test walks them).

## 10. The disk a program can hold, the program's filter, the loader, the look as installed

* **The count** (`cellkit.bounds.folder_usage`, `deploy.FolderWatch`): the run folder's bound counts the files and
  folders that stand in the folder, by name, at any depth. Nothing is read from another process's descriptor table,
  memory map or environment: in the task's container the grader's root has no right to read those of another
  account (that needs the tracing capability), and such a count also took memory for disk (a shared anonymous
  mapping, a memory file) and could count a file twice on a layered file system. What the grader reads of the
  program's processes is their status and stat (peak address space, threads, CPU seconds) and their children. The
  shift's trace carries no held-bytes figure.
* **The watch** (the same timer) bounds everything else a program makes the disk hold: a removed file kept by a
  descriptor, by a mapping, or by a descriptor in a message on a socket pair (tests: each of the three ends its
  shift `disk_floor`; a program that holds 96 MiB each of shared anonymous memory, a memory file and a memory-mapped
  temporary file against a 32 MiB folder is not tripped and its shift ends by its own course). `cellkit.bounds.disk_free(path)` (statvfs: blocks free for unprivileged use) of the
  run folder's file system. Below `program_bounds.disk_floor_bytes` (2 GiB) the trip `disk_floor` is recorded, the
  program's processes are ended (every process of the runner account in the root regime; the program's process
  group outside it) and the space is read again for up to 10 s: back, the shift ends `disk_floor` (the program's
  bound, `program_bound` = `disk_floor`); not back, the grading stops with `GraderFault` (the works' failure, never
  the program's; a grader worker passes it back as `{"grader_fault"}`). The trace keeps `disk_free_min_bytes`.
  Why 2 GiB: the grader's own writes for the rest of a grading (shift records, the verdict, logs, a worker's request
  and result files: megabytes) keep three orders of magnitude of room, and the install's requirement (the run
  folder's 4 GiB plus the floor, 6 GiB) is small beside any grading host's disk.
* **Before the first shift** (`deploy.disk_precheck(cfg, run_parent)`): free space of `run_folder_bytes` +
  `disk_floor_bytes` on the run folders' file system, else `GraderFault` naming the free bytes, the run folder's size,
  the floor and their sum; no program is run. `grade_program`'s result keeps `disk_precheck` {`free_bytes`,
  `need_bytes`}.
* **What bounds what, outside named files**: a memory file and shared memory are bounded by the kernel's choice when
  memory runs out (the program's processes are taken first), not by the address-space limit (a memory file filled by
  plain writes is not counted in a process's address space); what a program makes the disk hold outside named files
  (removed files kept open or mapped, files made without a name, descriptors in a message) is bounded by the free
  space above the floor alone, so how much it may hold depends on the host (the install requires only the folder's
  size plus the floor free). The manual says both.
* **A write of the grader that fails for lack of space** (ENOSPC or EDQUOT) while a program runs: in a request of
  the cell (`ParcelCellServer.handle`, its hook `on_no_space` set by `run_program_shift` to the shift's
  `FolderWatch.no_space`) or in the grader's own loop around the wire (`run_program_shift` catches it): the watch's
  own steps first (the trip `disk_floor` recorded, the program's processes ended, the free space read again for up
  to 10 s). It is the program's only when the file system the write targeted is the run folder's (the path the
  error names, `deploy.write_target`, compared by device with `deploy.same_file_system`; an error that names no path
  is judged on the run folder's), that file system was short (a read of the watch in this shift, the one at the
  failure included, below the floor) and the space came back above the floor after the program's processes were
  ended: the shift ends `disk_floor` as the program's (not an internal error of the cell). The space not back ("a
  write of the grader failed for lack of space (...); the run folder's file system stayed below its free-space floor
  ...") and a write to another file system ("... on a file system other than the run folder's") are the works'
  failure, `GraderFault`. A run folder's file system that was never short (every read of the watch found room: "...
  while its file system was not short of space ...", `FolderWatch.cell_disk`, the shift's `cell_disk`) is the works'
  failure as a failure of the cell: the program's processes ended, the shift run again like any failure of the cell
  (`_cell_failed`: `no_space_never_short`, at most `CELL_FAILURE_RERUNS` = 1 re-run a grading), and a shift that meets
  it once more, or after the grading's re-run is used, stands as it ended under an end of its own,
  `deploy.NO_SPACE_NEVER_SHORT` = `no_space_never_short` (the watch's trip and the shift's `end_reason`; never the
  program's `disk_floor`, and not a bound of the program: `program_bound` stays null); `grade_program`'s result names
  such shifts (`not_clean_shifts`, `deploy.not_clean_shifts`: the shifts that stand as `no_space_never_short` AND the
  shifts that were run again for it, `retried_after` naming it, whether or not the second run met it again; the other
  re-runs of `_cell_failed`, for `physics_fault`, `internal_error` and `render_failure`, do not make a deployment
  unclean) and `gate07.score_deployment` marks the deployment not clean (metrics `not_clean_shifts` = their number and `deployment_clean` = 0.0, and its reason says so), so that the
  verdict can say that the episode was not clean (the works' verifier's own clean flag reads that metric once the
  works take it up; what is done with such an episode is not said to the engineer). It is never an error of the
  task: a program that fills the disk and frees it again between two reads of the watch (0.5 s apart) looks to the
  grader exactly like a file system that was never short, so the grader cannot charge it to the program and must not
  let it end the grading (`tests/test_disk_writes_and_root_rows.py`: the failure in every run of two shifts, both
  scored, no `GraderFault`). Any other failed write of the cell stays the cell's internal error (the shift is run
  again once). Tests replace `ParcelCellServer._dispatch` and `cellkit.bounds.disk_free`.
* **The program's filter** (`cellkit.nonet`): besides every socket but AF_UNIX, io_uring and the non-native ABIs, the
  System V calls `shmget`, `msgget` and `semget` and `fallocate` (the call that reserves a file's disk blocks at once,
  which could take the disk to nothing between two looks of the watch; plain writes are not affected) fail with
  EPERM. `nonet.selftest(report=, run_dir=)` runs its probe in the run folder it is given and makes the probe's
  temporary file there (a folder of its own in the system's temporary folder when none is given);
  `deploy.nonet_selftest(user, report, run_parent)` gives it a run folder of its own made where the program's run
  folders are made (`run_parent`), owned by the runner account, removed afterwards. It lists each refusal it saw (`refused`: `fallocate`, `msgget`, `semget`, `shmget`,
  `socket AF_INET`; `allowed`: `socketpair AF_UNIX`); `grade_program`'s result keeps `nonet_refusals`. The
  reference program and a numpy import run under it (tests).
* **The root rows' honest shift** (`tests/root/root_checks.py` `honest_shifts`): every graded shift ended by its own
  course, no bound named, and the program's exit status 0 (a regime refusal that surfaces as an exception in the
  program no longer passes as an honest shift).
* **The account switch and the limits wrapper** (`cellkit.runner.system_tool`, `runner.runuser_argv`,
  `runner.prlimit_argv`): `runuser` and `prlimit` are found on PATH or in `/usr/sbin`, `/sbin`, `/usr/bin`, `/bin`;
  a process meant for another account is never started as root when `runuser` is missing, and a process meant to run
  under its CPU and address-space limits is never started without them when `prlimit` is missing: both raise
  `GraderFault` (`cellkit.runner.GraderFault`, the same class as `deploy.GraderFault`). Every start of a process under
  another account or under limits goes through these two: the program of every graded shift and its import check
  (`wrap_limits`), the bounds' and the filter's self-tests, the separate parse; gate 07's readability probe switches
  accounts in the interpreter's own process launcher (no tool; a failure raises); the bounds wrapper exits 95 when a
  limit cannot be set and the filter 97 when it cannot be installed; the rehearsal runner refuses to run without
  `prlimit`.
* **The parse answer** may carry `uid` (the account the contract child ran as); nothing else beside `ok` and `why`.
* **The bounds' self-test** (`deploy.bounds_selftest`) also reads the open-file bound (`nofile`, at most
  `program_bounds.open_files`) and the account (`uid`).
* **The loader** (`config.load_config`, `installed.check_installation`): a source that carries a resolved
  `as_installed` block is refused (`ValueError`); the installation's keys are known at every level
  (`installed.INSTALLATION_KEYS`: `cameras`, `conveyor`, `seed_hex`; the conveyor's `d_xyz_m`, `d_yaw_deg`; a camera of
  `config.CAMERA_NAMES` with `installed.CAMERA_KEYS`: `d_pos_m`, `d_rotvec_rad`, `focal_scale`), anything else is
  refused; the conveyor is checked against the package's published tolerance (`installed.public_tolerance()` =
  `installed.CONVEYOR_TOLERANCE`) and every camera against the published camera tolerance
  (`installed.public_camera_tolerance()`, from the defaults' `cameras.installation_tolerance`: the position error's
  length within `position_m`, the rotation's angle within `angle_deg`, the focal length's relative error within
  `focal_rel`; a wrist camera takes the `wrist` entry), whatever a loaded file says about either tolerance; a refusal
  names the camera or component and the published tolerance, never the installation's value.
* **The look as installed** (`msstation.look_motion`, used by the Filament engine and by the depth twin of
  `world.ShiftWorld`): a visual of a conveyor class (`CONVEYOR_CLASSES`: `belt`, `conveyor`) moves with the
  conveyor's placement as a whole; of any other visual, every triangle whose three vertices lie within `ON_M` (1 mm)
  of the collision boxes of one moving body (`moving_boxes()`: the conveyor's parts, `installed.conveyor_parts`; each
  fixed camera's mount, `installed.CAMERA_MOUNTS`) moves with that body, whatever its class, and a mount also takes
  the triangles hanging within `HANG_M` (25 mm) of it and nearer to it than to the conveyor (the camera's cable).
  The package's own table `CONVEYOR_PIECES` (rows: material name, bundle class, region low and high corner in the
  drawing frame, m) classes with the conveyor the pieces of four hall-class materials of the static set
  (`cw_factory_Conveyor_Belt_01_Top_line`, `proc_galv`, `proc_paint_graphite`, `cc0_brushed`) that lie wholly inside
  the region x 0.10 .. 0.80, y -1.65 .. 1.65, z 0.70 .. 1.00: the hall line's short stretches (belt top, side rails,
  side guides, rollers) that meet the conveyor at its two ends; the render bundle is untouched. A piece is a set of
  triangles joined through their edges, vertices at one place joined after rounding to `PIECE_DECIMALS` (5) decimals
  of a metre (`table_pieces(name, cls, V, F)`). `static_plan(meta, z)` splits the Filament static set's materials into those parts (the engine makes one
  renderable per part and poses the conveyor's and each mount's per session: `Engine.new_session(..., conveyor_pose,
  mount_moves)`); `moved_vertices(V, F, cls, placement, moves)` gives a depth-twin mesh as installed (the moved
  triangles get copies of their vertices; one geom per mesh as before). `mount_moves(station)` reads the mounts'
  moves from the station as installed. The test (`tests/test_look_as_installed.py`) compares every triangle that lies on
  a physics box of the compiled models (the drawing's and a full-size installation's) with that box's motion; a part
  on no box that comes within 10 mm of a moving body follows a body by rule (the photo-eye with the conveyor, the
  cable with its mount, the table's pieces with the conveyor): each of its triangles within 10 mm of a moving body is
  checked against the nearest moving body's motion in the compiled models. Nothing is left unmatched and nothing is
  held as an expected failure (13,588 triangles on a body, 551 checked by rule, 0 visuals unmatched). A mutant
  without the table loses.

## 11. The end effector's opening on a hand cut from one solid

**One reading for every hand, with the fingers free.** Every hand of every unit is read by one method
(`server.read_free_openings`), on a copy of the cell's state at park with every parcel parked, and on a copy of the
model (`server.fingers_free_model`) in which each hand's finger pieces touch nothing but the other finger of their own
hand: the finger geoms' collision bits are mapped one to one onto spare bits that no other geom uses (one set per
hand, so the fingers of one hand still meet each other exactly as in the shift, and those of the two hands never
meet), the finger bodies' body-level masks follow, and an explicit pair of a finger piece with a geom outside its own
hand is given a margin that no distance reaches; no spare bits left is a `GraderFault`. "The hand's own fingers" are
the bundle's `finger_bodies` (the bodies that carry the end effector's joints and their descendants); the body that
carries the fingers' joints is another body, and the model's parent-child filter already keeps a finger from touching
it. The shift's model, its masks and its physics are not changed (a test reads every mask and the drives' bias before
and after). On that copy the arms are held at park by a drive bank of the reading's own (`server._HeldAtPark`:
`drives.make` on the world, reset to park with the hold gains, its step before every physics step of the copy; the
bias it writes is written on the copy), exactly as every shift starts; no joint's angle is set while the reading runs.
The fingers are commanded to each command in turn and settle `FREE_SETTLE_S` = 1.5 s (0.6 s had not converged: the
closed hand read 2.0 mm; 2.5 s reads within 0.05 mm of 1.5 s). So the table is each unit's FREE stroke: what the
fingers open to when nothing but the other finger stops them. What ends the stroke on both modules: the joint's range
and the drive (the open command is the range's end, 0.7854 rad; the free open fingers settle at 0.7806 to 0.7808 rad
on the left module and 0.7730 to 0.7753 rad on the right one, the servo's droop under the fingers' weight at park);
no finger piece meets its own hand's housing inside the stroke.

**A drive that trips during the reading.** The reading is tried twice (`ParcelCellServer._read_opening_table`). A drive
module that trips while a try holds the arms stops that try (`server.OpeningReadingFault`, carrying the modules'
names). A trip in the first try only is logged ("the opening reading stopped: ...; it is read again", then "the second
opening reading stands") and the second reading is the table. A trip that repeats is the unit's own protection: the
cell sets the world's `protection` to the tripped modules, so the shift ends at its first tick as `drive_protection`
(the summary's `drive_protection` list names them; the program's result stands under the shift's rule); the gripper
status reads no table (`object_detected` false), `describe()`'s `free_opening_m` entries and `max_opening_m` are null,
and the record says that the table was not read: the summary's `opening_table` = {"read": false, "tripped": [...]},
gate 07's metric `opening_table_not_read` (the number of such shifts) and a sentence of its reason. Never a failure of
the works, never a task error, never a table read on a sagging arm. Every path that starts a shift goes through
`reset`: the program form, the live form, the verifier's replays, commissioning and practice. A program that reads the
null table and fails before its first tick ends as the program's own end: the given launcher calls `finish` when
`solve` raises, so the shift ends as `finished` with no tick run and the program's exit status 1
(`tests/test_opening_table_not_read.py`).

A bundle's own table (`opening.free_m` of robot.json, a descriptor's `free_opening_m`) is never read: the key is
ignored and the cell's log names it (`robotbundle.ignored_opening_keys`); ignored rather than refused, so that a bundle
an older writer filled stays loadable and no unit fails for a key the station does not use.

**Between which pieces.** The catalogue names a finger's pads as its collision pieces (`fingers.pads[<finger>]` is
the finger's collision folder: EE-2F-L 12 inner + 13 outer pieces, EE-2F-R 11 + 16): the finger has no separate pad
part. Read between ALL of them, the smallest gap is at the hinges, 10.54 / 6.07 / 2.74 / 0.69 / 0 mm at the five
commands on both hands, which says nothing of what the tips hold; so the named pieces alone cannot carry the
definition, and the station reads them by one geometric rule with a clearance from its limit. A piece's reach is how
far it extends from its finger's tip toward the hinge: the distance of the finger's tip (the point of the finger's
pieces farthest from the hinge line) from that line, less the distance of the piece's nearest point from it
(`server.pad_reaches`, pure geometry of the model: the same on every unit and in every posture). The tip pads are the
pieces that reach at most `server.TIP_PAD_REACH_M` = 33 mm, and the opening is the smallest gap between a tip pad of
one finger and a tip pad of the other (`server.tip_pad_pairs`; every candidate pair when none is, for box pads and for
an arm without a finger drive). On the catalogue's modules every piece reaches either at most 22.3 mm or at least 44.4
mm: no piece lies within `TIP_PAD_CLEARANCE` (a fifth) of the limit on either hand (clearance 0.325 on the left module,
0.336 on the right), and a test fails when a piece comes nearer. EE-2F-L keeps 1 pair (inner 002 / outer 002), EE-2F-R
6 (inner 002, 004 / outer 001, 003, 004), on every unit and in every direction of gravity probed. `describe()`'s
table, `get_state().ee.opening_m` and `object_detected`'s comparison all read these pairs.

**The fixed figures.** `server.CATALOGUE_OPENING_M`: the modules' fingertip opening at the five commands with the
fingers at the angle the command gives and no load, by the same rule on the catalogue's own pieces (a test computes
them from the catalogue alone): EE-2F-L 134.1, 103.1, 69.6, 34.8, 0.0 mm; EE-2F-R 134.8, 103.8, 70.1, 35.0, 0.0 mm. The
left and the right module differ by 0.69, 0.66, 0.46, 0.23 and 0 mm: that is the modules' own solids, not the rule
(the left finger's tip lies 107.5 mm from its hinge line, the right fingers' 105.7 and 105.9 mm, on the collision
pieces). Each module is judged against its own figures; no bound is set between the left and the right module.

**The tolerance.** Every fixture unit's TABLE lies within `server.FREE_OPENING_TOLERANCE_M` = 2 mm of its module's
fixed figures at every command, with no exception: over 400 directions of the model's gravity (a Fibonacci lattice
over the sphere; the reading made again in each, the pairs found again in each) on the four fixture units the table's
reading lies at most 1.316, 1.299, 1.137, 0.958 and 0.812 mm from the figures at the commands 0, 0.25, 0.5, 0.75 and 1,
with no finger piece touching a body outside its hand in any direction and no finger leaving its range; the tolerance
adds a margin of 0.684 mm to the worst. At park, at the model's own gravity, the tables lie 1.28 to 1.29 mm below the
figures at the open command on every unit.

**What the fingers have in a shift.** In a shift the fingers are not free: where an open finger is stopped by another
body, the robot's own links included, the opening is narrower than the table and `object_detected` can be true, as a
gripper reports it (`server.finger_contacts`: the contacts of a finger piece with a body other than the hand's own
fingers; `read_free_openings(with_contacts=True, fingers_free=False)` reads the same settle with the shift's contacts
on). With the shift's contacts on, over the same 400 directions, the open outer finger's tip pad rests on the link that
the arm's first joint carries: on the stock kit's unit on the left hand in 78 of 400 directions (outer piece 002 on the
left link's piece 002; down to 6.34 mm short), on the reference kit's unit on the left hand in 108 (the same pieces;
down to 8.51 mm short) and on its right hand in 35 (outer piece 004 on the right link's piece 116), on the boxy5 and
boxy6 units never; every reading of that settle outside the tolerance is one with such a contact (none without), and
over the directions without a contact it holds the tolerance. At the model's own gravity the stock and the reference
kit's units' left hands rest so at park: in a shift commanded open at park the stock unit's left hand reads about
1.0 mm narrower than its table (not detected: under the 3 mm), the reference kit's unit's left hand about 3.3 mm
narrower (detected: the finger is stopped by the arm's own link). The tests: at park, `get_state`'s opening agrees
with the table within 0.2 mm wherever no finger piece touches another body (`SHIFT_TABLE_M`), a reading with a
contact is asserted narrower than the table with no bound, and `object_detected` follows its rule tick by tick.

**What `object_detected` compares.** `server.GripperStatus`: a hand is detected when, at every tick of the last
`hold_s` = 0.2 s, its opening lay more than `short_m` = 3 mm from the table's opening at its command (narrower or
wider), and it moved less than `still_m` = 0.5 mm over those ticks. With the table the free stroke, a hand is detected
because something stops its fingers, at park and away from it. The test of record (`open_hands_away_from_park`):
both arms moved to seeded postures with each arm joint within 0.4 rad of park, both hands open and empty, on every
fixture unit: a hand that touches nothing is never detected, and a detected hand has a finger piece on a body outside
the hand. The suite uses 8 postures a unit; the evidence run used 30 a unit: on the stock and the reference kit's
units 30 of 30 reached, the left hand detected in 10 and the right in 6, every one with a finger piece on the arm's
own link (l_M2 / l_L2, r_M2), none free and detected (free hands read 0.03 to 0.43 mm above the table); on boxy5 and
boxy6 28 of 30 reached (2 ended as `drive_protection`), nothing touched, nothing detected. A held block is detected on
both hands. The reference routine works with closed hands and never meets such a contact (rated shift 01 on the stock
and the reference kit's units: no tick with a finger piece on the robot's own body, no tick detected, on either hand;
the final digests and the scores equal those on the previous reading's code).

**The switch.** Whether the agent is told that a reading agrees with the sheet within the tolerance is ONE switch,
`server.CATALOGUE_SHEET_PRINTS_OPENING`, now True: the design package's two-finger sheets print the fingertip opening
(`test_the_switch_follows_the_sheets_line` renders them and finds the five figures equal to `CATALOGUE_OPENING_M` to
0.1 mm). With it, `describe()` has `catalogue_tolerance_m` (the tolerance, m) and the sentence `FREE_OPENING_SHEET`
(each reading agrees with the sheet's figure of the module at the same command within the tolerance, the sheet's
figure being the module's, not a unit's), and the manual and the api say the same (`docs/gen_site_docs.py`). Turned
off (a test does so), no agent text refers to the sheet's figure.

The pairs and the openings with nothing held are found once per robot bundle in a process and kept under the
bundle's digest (`robotbundle.bundle_digest`: sha256 over every file of the bundle's folder; read again whenever a
file's name, size, modification time or inode changed; `server._bundle_key`), so two bundles read from one folder in
one process are measured each; the key holds the folder's path too only when the folder has no `robot.xml` (its
digest then names no bundle, and such a folder's measurement is never shared with another folder's).

## 12. How a process that draws ends; the renderers' threads

The Filament renderer of a process (`filament_engine.Engine`) is made, used and shut down by one thread of its own
(`msstation-filament`): every call reaches it as a job (`Engine.call`), the cell's close frees the shift's session
there (`look_filament.FilamentLook.close` -> `free_session`), and its teardown (the job the stop posts, also at the
interpreter's exit) frees every object of the binding before the context: the sessions, the robot's and the static
set's renderables (with the conveyor's and the mounts' lists of them), the lights, the scene, the targets, the
textures; then any attribute still holding an object of the binding is dropped, the context last, and the context's
end is checked in that thread through a weak reference (`filament_engine.teardown_state()`: `context_freed`,
`own_thread`, `thread`, `dropped`, `s`). An object of the binding that outlived the teardown would free the context
later in whatever thread drops it last, and Filament ends the process then (`Engine::shutdown() called from the
wrong thread`, status 134): that is how the grader's worker died at the end of a shift once the conveyor and the
mounts were posed per session.

- `filament_engine.stop_process_renderer()` takes the process's renderer down now and returns {"started",
  "stopped", "broken", "teardown", "kept"}; a renderer whose teardown did not free its context in its own thread,
  or whose thread did not stop, is held referenced for the rest of the process (`kept`:
  `filament_engine.kept_renderers()`), so that nothing of it is freed in another thread;
  `filament_engine.exit_is_safe()`: no renderer started, or its last teardown freed the context in its own thread,
  no renderer runs and none is held.
- The grader's worker (`deploy._worker_main`): one graded shift, then `deploy.renderer_down()` (the summary's
  `renderer_teardown`), then the result file; then `deploy._worker_exit`: the interpreter's own exit when
  `exit_is_safe()`, else (the second line) an immediate exit with the same status after the standard streams are
  flushed and a line on standard error says why ("... (the renderer is held): immediate exit"). Shown on a mutant
  that keeps the static set's renderables past the teardown (`tests/test_worker_exit_and_caches.py`): the worker's status 0,
  the shift graded, the line written; with the renderer dropped after such a teardown (the code before the hold)
  the same mutant ends the worker by SIGABRT twice and the grading by `GraderFault`.
- A site facility in the works' facility host ends by the host's immediate exit after its `close`; in a process that
  ends by the interpreter's exit (the tests' facility process) the renderer's stop at exit runs the same teardown.
- Tests: `tests/test_renderer_teardown.py` (the renderer in a process of its own; a parked program that takes a
  frame of every camera and the reference program on a works-made unit of the stock kit, each graded through
  `grade_program(isolate=True)` with the look on: the worker's exit status 0, its error output without the abort's
  words, the shift ended `shift_end`, no grader death, the teardown clean; a live shift's facility process and a
  site process serving the rehearsal runner: status 0; a death's reason with its error tail; the cap over a
  grading).

The software renderers' threads: Mesa's llvmpipe (behind osmesa: the classic look, the depth renderer, the sensors'
renderer) and lavapipe (behind Filament) start `LP_NUM_THREADS` rasteriser threads each, one per CPU when it is
unset. `look.pin_render_threads()` sets it in the process before each renderer is made: `look.RENDER_THREADS` (8;
the Filament look's `render.lavapipe_threads`, also 8), at most the CPUs of the process's affinity and at most a
positive `LP_NUM_THREADS` the process was given (a host lowers it, never raises it). A process of the cell that draws
therefore holds at most 2 x 8 rasteriser threads (16 llvmpipe threads; measured 4 with `LP_NUM_THREADS=2` given).
The Filament module's own job system starts its pool from the host's ONLINE processors, not from the process's
affinity, and the binding offers no setting (the engine is built inside it): `deploy.filament_job_threads(online)` =
min(online - 2, `FILAMENT_JOB_THREADS_MAX` = 31), Filament's own cap (32 threads with the one it adopts; its log line
on a 48-processor host: "threadPoolCount (46) + adoptableThreadsCount (1) exceeds MAX_THREADS (32), clamping pool count to 31").
So the pool does not grow with the host past 31, and an affinity does not shrink it: measured 31 `JobSystem::loop`
threads under an affinity of 8 and of 12 processors on a 48-processor host (`tests/test_site_methods_and_threads.py`, a process
that draws); the threads wait for jobs when no frame is
drawn. **The hygiene line of a grading worker that draws** (`deploy.grading_worker_threads(online, lp)`): the job
system's pool + the engine's loops (3 + lp) + its two service threads + Mesa's two shader-cache threads + two software
rasterisers of lp threads each + at most 6 of the interpreter's own = min(online - 2, 31) + 3 lp + 13; with lp =
`LP_NUM_THREADS` (the package's 8, or a lower value the host gives). Measured in the grader's isolated worker (a
parked program that takes 8 frames, `grade_program(isolate=True, render=True)`, the worker's tasks read every 0.2 s):
50 threads at most under an affinity of 8 and of 12 processors with lp 2 (31 job, 5 engine, 2 service, 2 cache, 4
rasteriser, 6 interpreter), the formula's 50; with the package's lp 8 the line is 68. Measured again on the graded
configuration (the station's kit parcel looks, prebuilt by the look workers, and the renderer on): 50 threads at most under an affinity of 8 and of 48
processors, by the same names, and no OpenCV pool thread. Bound on any host: 44 + 3 lp
(`deploy.grading_worker_threads`, whose term for OpenCV, `pools.OPENCV_THREADS` - 1, is 0). Every pool the package
can set is set (the numeric pools at 1, the rasterisers at lp, MuJoCo's compiler threads off, OpenCV's pool at 1);
the job system's is the one it cannot. **OpenCV** (`msstation.pools.opencv()`, the only way the package's modules
take the library: `kitcache`, `visuals`, `cameras`, `parcelkit.maps`, `parcelkit.noise`, `parcelkit.waybill`,
`parcelkit.crush`): `OPENCV_FOR_THREADS_NUM` = 1 is set before the library's first import, and
`cv2.setNumThreads(1)` on the library (also right in a process that imported it before, at any pool size); the
look-prebuild workers are started with it in their environment. Before: building one parcel look left 48 threads in
a process under an affinity of 48 processors; now 1 pool thread (`tests/test_opening_reading.py`), whether the station's modules or the
process imported OpenCV first. A program's environment keeps its own value
(`cellkit.runner.PINNED_ENV`: `LP_NUM_THREADS` 2 with the other pools). The rehearsal runner (`agent_tools/run_shift.py`)
pins its own process's pools (`setdefault` to 1) before any other import; the program it starts gets the grader's
environment, never the runner's. MuJoCo's compiler processes meshes on threads of its own (one per mesh, up to the
processor count: 26 threads for a unit of the stock kit's 2,759 meshes, measured); the package's compiles (the
shift's model `cell.py`, the render twin `look_filament.build_twin`, the install check `install.py`) set
`spec.compiler.usethread = False` (the same mesh data and inertias, measured on that unit; 0.34 s instead of 0.28 s).

**The suite's own process.** `tests/conftest.py` sets `OPENCV_FOR_THREADS_NUM`, `OMP_NUM_THREADS`,
`OPENBLAS_NUM_THREADS`, `MKL_NUM_THREADS` and `NUMEXPR_NUM_THREADS` to 1 before its first import of anything but `os`
(`test_the_suites_own_process_pins_opencv_before_any_import`). Measured over one whole run of the suite on a
48-processor host (every process of the run's session sampled every 2 s from /proc, and the test process's threads
after every test): the test process holds at most 30 threads, 23 of them the task pool of SciPy's HiGHS solver,
started at the first `scipy.optimize.linprog` (the install check's items, `install.check_bundle`: half the host's
hardware threads, 24 with the caller on 48, whatever the affinity; `linprog` has no documented setting for it, an
option `threads` = 1 passed through to HiGHS keeps it at 1, with a warning of an unrecognised option); no OpenCV
pool thread and no other pool above 8. The run's other processes above 8 threads are the processes that draw with
Filament (31 `JobSystem::loop` threads each, above).
