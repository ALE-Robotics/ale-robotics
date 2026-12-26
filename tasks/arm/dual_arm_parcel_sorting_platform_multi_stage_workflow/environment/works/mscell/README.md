# mscell: the works' dual-Panda assembly cell for any kit (stage 03, assembly)

The cell builds a robot from its kit: the kit's base unit stands in the cell's fixture, every loose unit rests on the
bench, two Franka Pandas (`left`, `right`) do the work, three uncalibrated RGB-D cameras watch (one over the bench, one
on each hand). The physics decides everything: a unit is fastened only when the cell's coupling rule fastens it (on
its seat, or on a module's output flange at a bolt position), never by an attach call, and nothing tells the program
driving the Pandas that a mate has fastened. At the end of a run the works inspect: every mate fastened at its design
position and no safety event.

## What is here

| module | what it does |
|---|---|
| `kitdata.py` | reads a kit directory strictly (`kit.json`, meshes); the base unit, the robot frame's height, the joints' order from the base, the joints powered while the robot is built, the cell's mate constants (`CELL_STANDARD`) |
| `release.py` | how a kit travels: the release tree and archive, the release pointer, the kit record, the bench plan checked against its kit, strict JSON |
| `cell.py` | `KitCell`: the MuJoCo model of the cell compiled from a kit and a bench layout; one 10 ms control tick; the state watch of a run's cell (`watch_state`: after each tick's steps and in the settle, a state the simulator flags as bad or a position or speed that is not finite raises `SimulationFailed`; off for the review's simulations) |
| `coupling.py` | the mates' state machine (WAITING, FREE, ENGAGED, HOLDING, LOCKED, LOCKED_OFF) |
| `controller.py` | the Pandas' joint / Cartesian controller and gripper |
| `layout.py` | the per-run bench layout around a bench plan (yaw and shift per unit, footprints apart, keep-outs) |
| `cameras.py`, `draws.py` | the per-run draws (camera mounts and optics, lights, F/T bias) from a run seed; the run seed from the caller's key |
| `episode.py` | `CellEpisode`: one run behind the cell's calls, the power hold, the safety watch, the budgets; a failed simulation state ends the run at the last good tick (`FAILED_END`, the state restored, the run's time `run_time()`), a failed state inside the stand check cuts only the stand check |
| `wire.py` | every call's parameters and ranges, the error codes with fixed texts |
| `benchplan.py` | the works' bench plan for any kit: stable rests by drop-and-settle (a rest that passes rule B10 first), risers and cradles, placement in each Panda's reach in a fixed order (nothing is drawn), the whole bench settled once |
| `jigcheck.py` | the robot-free check: every mate inserted along its insertion by a jig and fastened by the cell's own coupling |
| `kitcheck.py` | the cell's checks of a compiled kit for the design review (tables and limits, bench plan with rule B10, jig check; or rule B10 on a given plan), findings by rule id |
| `inspection.py` | the inspection at the end of a run and the gate result (items `mate.NN`, `safety`, `run`) |
| `facility.py` | the live service form behind `cell.sock`: one run per kit, the kit of the works' record only; `start` asks the works to record the run's beginning (`fctx.run_begin`) before anything of the run exists; budgets in simulated time and frames, the wall guard as a fault, session end and close, the record; the faults of the works that void a kit's run (`VOID_WHY`: the wall guard, a simulation state that failed before any safety event, a start that failed after the works began the run; each told to the works under its code of `VOID_CODE` with its sentence), a state that failed after a safety event inspected as it stands; the run's states of `status` (`RUN_STATES`) and the no-run codes (`NO_RUN`); the simulator's warnings to the facility's log (`log_simulator_warnings`); the polls `status`, `ping`, `describe`, `help` never counted; `inspect` answered `graded_run` |
| `practice.py` | the practice cell behind `practice.sock` (its own facility plugin, `FACILITY` name `practice`): practice runs of the release in force on the graded cell's own episode code (`facility.build_episode`, `episode.CellEpisode`), each begun with `fctx.practice_begin` before anything is built and ended with `fctx.practice_end`; an end the works do not take (any refusal but `no_practice_run`, or a failed call) is sent once more as `works_fault` with zero time and frames and answered `works_fault`, and if that fails too the practice cell ends its own process; a report that cannot be built takes the same path; a failed simulation state ends the run as `works_fault` (refunded); a seed drawn only for the purpose `cell/practice`; `inspect()` the state report and the end report (the works' keys only); never privileged, never a report to the gate |
| `gate03.py` | the plugin the works service loads for stage 03 (`GATE`, `FACILITY`, `on_kit`, `start`); `FACILITY` declares its methods, its polls and the polls whose replies may be printed |
| `manual.py` | `python -m mscell.manual <given dir>`: the agent's `assembly/manual.md` and `assembly/api.md`, printed from the code's constants |
| `reach.py` | rule B10: from a unit's rest, a grasp of the cell's hand that holds the unit kept still (its weight's moment about the pads' closing line within `moment_hold_m` x one finger's force, below what the pads held on the pad rig's moves done in place), that the hand can make (no part but the pads more than 0.5 mm into the unit), and whose hand pose at the unit's place the Panda of its side reaches with the cell's own kinematics in a posture clear of the robot built so far and the bench, at the hand-over and at a stand-off (used by the bench planner and `kitcheck`); the search bounded by printed caps; every refusal one short line with the failed condition's numbers first and nothing of a plan; a report keeps what may be printed (`public`) apart from what is hidden (`hidden`). The printed table `REACH_LIMITS` holds only what the blocking set and the notes read; the old entry points' second level (`construct`, reached only through `benchplan.plan_for_kit(level=...)` and `check_plan(level=...)`) reads `SEARCH_LIMITS` too (`LIMITS_ALL`) |
| `assembly_part.py` | the assembly part of the design review behind one entry point, `review(kit_dir, model_dir, key, *, on_unit=None)`: no level; its verdict and refusal lines are those of the bench plan (`benchplan.plan_for_kit`, or a given plan checked as it is) and the jig check; then the notes; what may be printed (`public`) apart from what is hidden (`hidden`); each unit's row to `on_unit` as soon as it is judged |
| `notes.py` | the assembly notes: one row a loose unit in mate order of fixed keys (`NOTE_KEYS`), numbers of geometry and statics about the grasp that serves the unit in the review's plan (the seat's width and flatness, the hold's shares kept still and under a turn, the weight against the pads' friction, the hand's room closed and open, the place's clearance in the jig's world with the fixture nominal and at its play with the base unit moved, the retreat's clearance), inside their own budget of work; never a refusal |
| `ruletext.py` | the text of the cell's rule for the standard as data: `rule_text()`, one block, the blocking conditions and the notes' meanings, every number a field read from the cell's tables and printed with its key, no level's name |
| `reachdiag.py` | `python -m mscell.reachdiag <kit> <panda> <plan or -> <out.json>`: rule B10 on a plan's rests or a fresh plan, with the turn report, under the works' numeric pins from the first import |
| `assets.py` | the works' asset folder a child of the design review reads: the cell arm's model (`cell_arm_model`) |
| `numenv.py` | the numeric environment the cell's numbers are recorded in (the works' list of pins), pinned by the cell's entry points |
| `client.py` | the agent's client of `cell.sock` and `practice.sock` (`connect()`, `connect(practice=True)`, `inspect()`, `set_control` with either setting alone; the Python standard library and numpy, PIL when installed) |
| `view/` | the agent cameras: MuJoCo's Filament renderer in a baked factory hall, MuJoCo's classic renderer as the fall-back, the render layer, the room bundle reader |
| `AGENT_FILES.txt` | what of the cell goes to the agent |

## Running the tests

The tests need a MuJoCo that can open an offscreen context (with the CPU's OSMesa: `MUJOCO_GL=osmesa` and
`PYOPENGL_PLATFORM=osmesa`, with the OSMesa library on `LD_LIBRARY_PATH` when it is not the system's), the Panda model
folder, and a short temporary folder for the unix sockets of the facility tests (a socket path has at most 107
characters):

    export PYTHONDONTWRITEBYTECODE=1 OPENBLAS_CORETYPE=Haswell OPENBLAS_L2_SIZE=256 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
    export MUJOCO_GL=osmesa PYOPENGL_PLATFORM=osmesa LD_LIBRARY_PATH=<folder of libOSMesa>:$LD_LIBRARY_PATH
    export MSCELL_PANDA_DIR=<folder with panda.xml>          # the Panda model (the cell's robots)
    export MSCELL_FULL_KIT=<a kit directory>                 # optional: the checks of a full kit
    export MSWORKS_TEST_TMP=<short folder> TMPDIR=<short folder>
    export VK_ICD_FILENAMES=<lavapipe's lvp_icd.json> VK_DRIVER_FILES=<the same>   # Filament on the CPU only
    cd tests && python -B -m pytest -q -p no:cacheprovider

The numbers the tests and records hold are taken with the works' pins (`numenv.PINS`: OpenBLAS's Haswell kernel, a 256
KiB L2 size, the array library's dispatch below AVX-512, one thread per pool, two allocator arenas): the cell's
arithmetic depends on the BLAS kernel (`numenv.py`); `python -m mscell.kitcheck`, the facility's `start` and the tests'
conftest set them before the array library loads.

Tests that need an input that is not set are skipped and say which. The two-block kit the tests use is written by
`tests/twoblock.py` into a temporary folder; `tests/releasekit.py` releases it the way the design review keeps a
release and stands in for the works. `MSCELL_SLOW=1` adds the full-kit checks (the jig check and the bench plan of
`MSCELL_FULL_KIT`, minutes each; run them under an address-space cap of tens of GB, MuJoCo reserves its arena).
`test_works_integration.py` runs gate 03 inside the works service of the package beside this one (development regime)
with `tests/cell_release02.py` standing in for the design review's pass path (it keeps the release tree and delivers
the kit's files as the review does; a test proves the delivered files hold no bench plan). `test_adversary.py` runs
the same service with a double of the facility (`tests/cell_adversary03.py`) that raises or ends its process on
chosen requests. The short-session test runs the works' dummy gates through `tests/cell_short0N.py` (the same gates
with their whole declaration; the development regime reports that a gate limit of a few seconds is shorter than two
runs of the declared child wall and runs them in a 40 s session). `test_wire_fuzz.py` uses the works'
request fuzzer when that package sits beside this one. `test_b10_checks.py` checks rule B10's conditions (and, slow,
that the accepted grasps of `MSCELL_FULL_KIT` on its plan `MSCELL_FULL_KIT_PLAN` put no part of a Panda into the unit,
the robot or the bench). `test_declarations.py` loads gate 03 and the facility through the works' declaration check of
the real regime. `test_real_review.py` (slow, `MSCELL_SLOW=1`) runs the design package's real gates 01 and 02 on its
fixture (`MSCELL_REVIEW_FIXTURE`, default yaw6, the fixture that passes gate 01 against the station's specification;
or any design that passes both gates: `MSCELL_REVIEW_HANDIN01`, `MSCELL_REVIEW_RELEASE`) into the cell up to `start`
and one camera frame, once with the compiled kit and once with the two-block kit from the works' store, and judges the
delivery by its contents (no plan's tables, plan or grasp keys, or the kept plan's bytes in any delivered file).
`test_b10_turn.py` checks what B10 only reports (the turn figures, never a refusal), the search's bound by
construction and the diagnostic's numeric pins. `test_b10_calibration.py` (slow) holds B10's calibration at the record level: the calibration folder
(`MSCELL_CALIBRATION_DIR`, else the fixtures folder beside the packages' folder: `b10_kit_<name>.tar.xz` for `refused`,
`passing_1`, `passing_2`, listed with their digests in `DIGESTS.txt`; a listed or needed file that is missing fails;
the recorded figures: `tests/data/b10_calibration.json`: the first refused at four units, each by its condition, the
other two passing with their turn figures) and `MSCELL_COMPILED_REF_KIT` (the reference release's compiled kit: it
passes with a fresh plan; under `MSCELL_SLOW=1` a missing calibration folder or input fails, it is not skipped);
`test_firm_calibration.py` holds the old second level's two calibration sets of the same folder (its map was read from
every move of the firm rig, the turn across the closing line among them, which is not done in place: the design
review does not use it): `firm_map.json` (the pad
rig's map the rule is read from: every case that moved is refused at the package's numbers, the held cases refused
counted as stated) and `firm_set.json` (every grasp a privileged script carried: the figures and the seat test
reproduced, the rule's verdicts per carry and outcome as stated, its one miss named); `test_refusals.py` walks every
refusal the old entry points can give at both levels (the one-line form, the numbers first, no plan text) and the design
package's printing of them; `test_firm_construct.py` checks the old entry points' second level (the rule's terms and the gripper law,
the seat test on a box, a round case and a small face, the layouts tried with the corners, the fixture's play, the
pick-up against the blocks under a unit, the bound by construction, the refusal's short form with its numbers first,
a kit that passes in every layout and a kit refused for want of flat seats);
`test_assembly_part.py` checks the one entry point (no level; the same verdict and refusal lines as the old entry
points on the two-block kits, and under `MSCELL_SLOW=1` on the stock kit with its plan and a compiled kit; no
refusal of the old second level reachable from it; the printable object walked for plan contents; the rows to
`on_unit`; the units after a refusal not judged; the notes: their keys only, never changing the verdict, the same in
two processes, cut by their budget saying so; the fixture's play moving the base unit; a grasp through the centre of
mass centred on its seat; a summary naming only seats the hand makes and saying when its count was cut; the seat
candidates the same in two processes); `test_ruletext.py` binds the rule text to the cell's tables (no digit of its
own, every number a table's, every name a key or a note's key, the blocking conditions and the notes as judged,
nothing of the search's table, no level's name); `test_rig_in_place.py` holds the rig's in-place test (`tests/inplace.py`:
a move whose commanded pose ends away from its goal or that commands a joint at its range limit is not in place, and
a case with such a move fails; the pad rig's own program: its turns across the closing line and about the approach
are not in place in its posture, the lift, the carry and the turn about the closing line are).
THE PRACTICE CELL AND THE TEXTS. `test_practice.py` runs the practice cell on the works' double of a practice facility's context (`tests/releasekit.py`: `FakePracticeContext`): `practice_begin` before anything is built and its refusals building nothing, every end given once with `practice_end` (finish, budget, session_end, stopped, works_fault), the run's limits, the purpose `cell/practice` only, no privileged key read, nothing written outside its own folders, and that a graded run and a practice run of the same kit with the same draws give the same states; `test_practice_report.py` the reports' contents (the works' keys only, nothing of a pose or a plan) and the refusals' texts; `test_safety_record.py` the record of a pressing Panda link, once per pair of bodies and window whatever the order the simulator names them in; `test_practice_states.py` a privileged scripted pick on the two-block kit (fastened, and fastened at another bolt position) read through the report; `test_practice_in_the_works.py` (slow) a practice run inside the works service beside a graded kit that calls every practice method (`practice_running`, `graded_run`, neither of the works' two stripped-reply log names in their whole service log; the classic renderer when `MUJOCO_GL` is set, else the cameras off), a practice run whose state fails there (refunded; the files changed outside the practice facility's folders listed) and a practice cell whose end fails twice (it ends its process; the works refund the run as `facility_died`, start it again, the next run starts, the graded facility's folders unchanged), through the facility modules with one fault made on purpose (`tests/practice_with_faults.py`, `tests/cell_with_faults.py`: the environment's `MSCELL_TEST_FAULT`); `test_failed_state.py` a failed simulation state in a running episode of either cell (a speed that is not finite, apart a bad state counted; with the simulator's reset switched off as a run has it and switched on): graded void before a safety event, inspected after one, practice refunded, a failed state in the stand check, the settle, the review's cell without the watch and with the flags of an earlier version of the works, the warning handler; `test_practice_end_refused.py` the ends the works do not take; `test_start_after_run_begin.py` a graded start that fails after `run_begin` (archive, key, build, sealed record, reset, settle); `test_run_states_polls_and_keys.py` the texts on a run's state bound to the two dispatches and the keys in which the practice cell's `start` and `status` differ from the graded cell's; `test_host_answers.py` the works' two answers on a cell's socket that the call reference prints (`facility_closed` to the first line of a connection, then closed; `internal` answers in a row reported to the works after the last is answered), run on the works' own host code when the works package sits beside; `test_works_integration.py` also a graded run whose state fails inside the works (one fault of the instrument, the kit void and replaced); `test_run_begin.py` the graded `start`'s order (the works' `run_begin` before any draw, layout or state; each refusal building nothing), the polls on both cells never counted, what the two facilities declare, and `set_control` changing only what the call gives; `test_graded_replies_unchanged.py` the graded cell's replies, call by call, byte-equal with a recorded earlier run on the two-block kit and on the full kit (`MSCELL_FULL_KIT`, `MSCELL_FULL_KIT_PLAN`) but for the listed differences; `test_manual_answers.py` each answer the manual and the call reference give, against the code that decides it. `test_release.py` holds the bench plan's check against its kit (a rest whose origin lies off the bench while its centre of mass rests on it fits) and the exclusion pairs (a pair across two units loads only inside one rigid link of a kit with link data). `test_joint_bodies_by_links.py` the order of the joints, the power hold and the joint's sense read by the links on a kit that holds `links` and `chains`: compiled kits renamed in the forms the build standard allows (a module's case named as the proximal body, a seated case, another body of the distal link, an exclusion between a seated part and its carrier; with `MSCELL_SLOW=1` the test design with joint 1's module on a new seated unit, compiled by the design package beside) give the tables and the senses of the kit they were made from and the plant reader's, and (slow) the episode's start on the renamed forms, the seated form read by the bench planner without an exception, its two new seats refused by reach at their faces; a true break, a loop and a disagreement with `chains` raise; the block kits keep the rule by bodies; `MSCELL_MORE_KITS` (a folder of kit folders) adds kits whose `chains` and order must agree. `test_seat_face.py` rule B8's face of a seat (`seatface.seat_face`, `benchplan.mate_face`): a seated block's face on the contact, moved 50 mm with the block (and the measured distance with it), a seat on the base far from the origin of R measured at the seat, two crossing faces and a block in a pocket, a piece without volume skipped and counted, a kit without collision pieces at the part's frame origin, the same floats in two processes (the block kit, and the reference's kit with `MSCELL_COMPILED_REF_KIT`), a flange's face its mate frame. `test_joint_angle_held_bodies.py` the joint's angle at a flange's fastening read from a named body only while it is held to its side (`coupling.CouplingStateMachine.reading_bodies`), else from the hinge's own body: the reference's kit with its first joint naming a seated case not yet fastened, and with a joint naming as its proximal body a unit fastened after the flange (the jig check on the listed mates); the reference (its third joint mounted the other way round) and the test design read their named bodies. `test_scene_name_clash.py` a kit body named as a body of the cell's own scene is the cell's `KitError` naming the name. The fixture `episodes_freed` (conftest) collects the garbage after each test of a file of many short runs: an episode holds its simulator's arena, about 1.7 GB of address space, until the collector runs, and the run of record caps the address space.
`test_full_kit_slow.py` checks the stock kit with its registered plan (`MSCELL_FULL_KIT`, `MSCELL_FULL_KIT_PLAN`) and
its turn report. `tests/pad_rig.py` is the rig that measured what
the pads hold, each move's in-place figures recorded (run by hand: `python pad_rig.py <panda dir> <work dir> <out.json> <seat> <axis> <moment> <turn step> ...`);
`tests/firm_rig.py` the rig of the firm grasp's map (`python firm_rig.py <panda dir> <work dir> <out.json> <cases.json>`,
a case: width, weight, offsets across and along the closing line, where the pads meet the faces). `MSCELL_SCRIPTED_KITS` adds kits to the scripted build of
`test_scripted_jitter.py` (':'-separated release trees, `kit/` with `bench_plan.json` beside it, or `<kit dir>@<plan file>`).

THE CALIBRATION INPUTS AND THE RUN OF RECORD. The calibration tests (`test_b10_calibration.py`,
`test_firm_calibration.py`) need the calibration folder, which does not ship with the package: in the default suite
(neither `MSCELL_SLOW=1` nor `MSCELL_CALIBRATION_DIR` set) a missing folder is SKIPPED, and the skip says so; under
`MSCELL_SLOW=1` or with `MSCELL_CALIBRATION_DIR` set it FAILS. The run of record of a package state (the suite figures
of `STATE.json`) is ONE run of the whole suite with `MSCELL_SLOW=1` and `MSCELL_CALIBRATION_DIR`,
`MSCELL_COMPILED_REF_KIT`, `MSCELL_FULL_KIT`, `MSCELL_FULL_KIT_PLAN`, `MSCELL_STOCK_ENTRY` and `MSCELL_COMPILED_KIT` set:
in it a missing calibration input fails and the calibration tests are counted as passed only when they ran.

## A run's ends

A kit's graded run (`facility.py`) ends by the engineer's `finish`, by a budget (`sim_cap`, `camera_budget`), by the
end of the session, by the works replacing its kit (`kit_replaced`), by the facility's restart while it ran
(`interrupted`), or void by a fault of the works (`run.json` `end_reason` `void:<reason>`, `VOID_WHY` and `VOID_CODE`):

| reason | when | the works' code |
|---|---|---|
| `cell_wall_guard` | the cell's wall time of the run passed its guard | `cell_wall_guard` |
| `simulation_failed` | the simulation state failed before any safety event of the run | `facility_instrument` |
| `settle_failed` | the simulation state failed while the bench settled, before the run's time began | `facility_instrument` |
| `kit_restore_failed`, `run_key_failed`, `run_build_failed`, `run_seal_failed`, `run_reset_failed` | a start that failed after the works began the kit's run (`run_begin` accepted): the archive, the run key, the build, the run's sealed record, the layout or compile | `facility_state` |

A void run is told to the works once (`WorksEnv.fault`: the code and the sentence); when they count it the facility's
process ends and the next one answers from `run.json`. Nothing is retried: a second `start` of the same kit answers
`run_over`. A simulation state that fails after a safety event of the run ends the run as `simulation_failed`: it is
inspected as it stands (the items `safety` and `run` fail; no stand check runs). A failed state is the simulator's own
flag of a bad position, speed or acceleration, or a position or speed that is not finite, after a tick's steps; the run's
model has the simulator's automatic reset switched off (`cell.no_autoreset`), so that nothing steps the world again,
and the state of the last good tick is restored. The review's simulations build their cells without the watch and
with the model's flags unchanged.

A practice run (`practice.py`) ends by `finish`, its budget, the end of the session, the works' stop (`stopped`), or a
fault of the practice cell (`works_fault`, refunded: a failed state, a failed build, the wall guard, an end the works
did not take, a report that could not be built).

## The cameras

`MSCELL_RENDER_DIR` names the scenery folder (`room/`: the baked hall bundle, `oak/`: the bench top's maps). With
Filament available and the hall present the cameras render with Filament; otherwise set the cell's configuration
`agent_renderer` to `"mujoco"` for MuJoCo's classic renderer. Filament renders through Vulkan: where it must run on
the CPU, point the Vulkan loader at Mesa's lavapipe driver (`VK_ICD_FILENAMES` / `VK_DRIVER_FILES`) BEFORE anything
opens a render session; without that it may pick a GPU.

Measured on a 48-thread host at a load of 60 to 130 (lavapipe): the first frame of a run 14 s (a one-unit kit) to 62 s
(an 18-unit kit with 3,000 collision pieces; it opens the render session); then 1.2 to 4.4 s per frame (top camera
1280 x 960), 1.2 to 2.5 s (hand cameras 640 x 480). The classic renderer: 0.7 to 3 s per frame. A run with Filament
frames of the 18-unit kit holds about 6.3 GB.

Measured again on the same host at a load of 29 to 33 (one process at a time, one thread, nice 10; Filament on lavapipe with a room bundle other than the image's; the classic renderer on OSMesa), with both arms moving: wall seconds per simulated second 0.84 to 0.98 on the reference's 18-unit compiled kit and 0.42 to 0.45 on a kit of 24 loose units (the cap), the same at 1, 50 and 500 ticks a call; a run's start 9.5 to 10 s (practice), 19 to 20 s (graded, the kit's record and restore included) on the 18-unit kit, 2.3 s for the episode of the 24-unit kit; the first frame (top camera with depth, it opens the render session) 13 to 16 s with Filament, 3.2 to 3.9 s with the classic renderer; then per frame with Filament about 1.05 s (top, depth) / 0.82 s (top, colour only) / 0.44 s and 0.26 s (each hand camera), with the classic renderer 0.61 / 0.51 / 0.29 / 0.19 s. One facility process holds about 1.24 GB after `start` on the 18-unit kit (0.49 GB on the 24-unit kit) and up to 5.9 GB with Filament frames (2.3 GB with the classic renderer): a practice facility beside a graded one, both rendering with Filament, up to about 12 GB.
