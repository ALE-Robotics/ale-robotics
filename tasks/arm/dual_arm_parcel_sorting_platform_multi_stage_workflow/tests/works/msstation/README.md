# msstation: the parcel station with any dual-arm robot bundle

The label-facing station of a parcel sorting line (a belt, a parcel stream fed one at a time, four cameras, a
safety watch, the damage rule, the classes, the credit and the absolute shift score) with the robot of a **robot
bundle** installed: the as-built robot stands on a riser at the mount its design states and is driven at joint
level, one drive frame per joint and tick, through the works' drive bank. The deployment stage of the works (stage
07, `behavior`) is built on it: the commissioning shifts and the live deployment at the site facility, the program
mode in the verifier.

## Contents

| file | what it is |
|---|---|
| `robotbundle.py` | the robot: the bundle form (INTERFACE.md section 1), the robot at its mount with the station's wrist cameras at its camera sites, the binding to the compiled station (classes from the descriptor, never from names) |
| `install.py`, `site_public.json` | the install check (the bay, the plate, the riser rule, the install keep-outs, the riser) over collision pieces, `check_bundle` (the same check on a robot bundle at park, with the link contacts, the hands closed and open: `hand_postures`), and the site's public facts (two kinds of keep-out: `install`, exact; `structure`, volumes larger than unseen structure) |
| `drives.py` | the joint modules: the works' drive bank (envelope, peak, thermal and overspeed protection, sense, encoder zero, frame coding) |
| `cell.py`, `world.py` | the simulator (2 ms physics, 20 ms ticks) and one shift compiled as one model; the head camera on its housing and rod; the riser |
| `station.py`, `stream.py`, `shiftgen.py`, `_geom.py`, `truth.py`, `episode.py` | the belt and its frame, parcels and shifts, the shift packages, the parcels' contact model, the truth bookkeeping, the shift's record and score |
| `safety.py`, `monitor.py` | the safety watch (protective stop, lock-out, parcel damage) and the contact monitor |
| `cameras.py`, `sensors.py`, `look.py`, `look_filament.py`, `filament_engine.py`, `look_depth.py`, `visuals.py`, `kitcache.py`, `parcelkit/`, `look_config/` | the four cameras, their timing and budget, the classic and the filament renderers, the parcels' looks |
| `server.py` | the cell behind the wire (`ParcelCellServer.handle`) |
| `client.py` | the program's side of the wire, public calls only (shipped to the agent as `msstation_client/client.py`) |
| `shiftsets.py` | the public constants about the shift sets: the graded set's count and composition, the commissioning count, the development shifts' table, the waybill's rules |
| `agent_tools/` | `run_shift.py` (shipped to the agent as `tools/msstation/run_shift.py`: the whole program on one commissioning shift in the grader's regime; `--print-regime` prints that regime and stops, no shift used), written by `docs/gen_tools.py` from `run_shift.py.in` and the grader's own sources |
| `docs/` | the site's documents for the agent (`manual.md`, `api.md`), their generators and binding helper, the shipped `__init__.py` files |
| `cellkit/` | the wire loop with its budgets and its bounded queue (`wire.py`: the program's output taken at the grader's pace, a flood ends the program's own shift), the program runner (its pinned environment; the launcher starts the `sort` module only), the bounds of the program as a whole (`bounds.py`: the process limit, a file's size, the out-of-memory choice, writes confined to the run folder, the watch's measurements: the run folder's entries at any depth walked by directory descriptors, a folder it cannot read a trip, and `name_end`, which names a bound from how the program ended and what the grader measured, never from an exit status alone), the no-network filter, the static audit (networking and process modules, computed code, code made or loaded at run time), process controls; the run folder's bound counts the files that stand in it by name (nothing is read from another process's descriptor table or map: what a program holds outside the folder is the free-space watch's), and the bounds set the open-files limit; a missing account switch or limits wrapper raises `GraderFault` (`runner.GraderFault`) |
| `commission.py` | the site facility: commissioning shifts, the live deployment, its gate |
| `deploy.py` | the graded deployment: `grade_program` (mode program: the no-network self-test, the contract from the prepared run folder, each shift in a grader worker of its own), `LiveDeployment` (mode live: accepted requests only in the command log, shifts a works fault ended left out), the command logs and their replay |
| `contract_child.py` | the part of the program's contract that reads the program's files (parse, route gate with the files that are not source, the audit): run only in a parser child (the gate's declared entry, through the works' prelude, or the grader's own limited process with its code on stdin) |
| `gate07.py` | the works plugin of stage 07 (`GATE`, `FACILITY`, `on_open`, `start`, `score_deployment`, `recompute`): the unit opened only through the works' unit function, the rated set's anchor, the live view with the one rule for a started shift without a record |
| `installed.py` | the station as installed (INTERFACE.md section 9): `as_installed(cfg)` resolves the hidden `installation.conveyor` (the conveyor's rigid placement error against its drawing) and the camera mounts' moves; `installed_station(cfg)` the installed belt, lines and parts (the privileged state's `station`); the loader's refusal of an installation outside the published `installation_tolerance.conveyor`; the cell, its truth and its looks take the station from it, and a zero error is the drawing to the last bit |
| `station_config.json` | every public number of the station (deep-merged over `config.DEFAULTS`; the hidden overrides come from `hidden_dir/station/station_config.json`), the conveyor's installation tolerance among them |
| `tests/` | the package's tests: toy bundles (packed as the works keep a unit, `toy.pack_unit`) and a hidden folder written by the tests themselves; `site_double.py` (the site facility with a request that raises and one that ends its process, for the adversary test `test_site_adversary.py`); `stationform.py` (a second descriptor form whose drive law lives in the bundle's actuators, for regressions) and `convert_bundle.py` (an earlier works form rewritten into the form of record) are helpers |
| `tests/root/` | `run_root_checks.sh` + `root_checks.py`: the program mode's clean grading environment as root in the task's image (one PASS / FAIL line per check; `--dev` runs the part that needs no root) |

Nothing hidden is in this folder: the graded, rated and development shifts, the cameras' and the conveyor's
installation errors, the token's digest and the reference program come from `hidden_dir/station/` (INTERFACE.md
section 6). Install the
package where the agent's account cannot read it.

## Recent changes in short

A process that draws with the Filament look ends as cleanly as it grades (INTERFACE section 12): the renderer's
teardown, in the renderer's own thread, frees every object of the binding before the context (the conveyor's and the
mounts' renderables had kept the context alive, so it was freed at the interpreter's exit on the main thread and the
process aborted after its last shift) and checks that the context ended there; the grader's worker takes the
renderer down before it writes its result and ends by the interpreter's own exit (an immediate exit with the same
status is a second line only); a worker's death reason carries the tail of its error output with paths replaced; the
re-runs after a grader's death are capped at two over a whole grading (`deploy.grading_bounds`, the manual's sentence).
The software renderers' threads are pinned by the package (`look.pin_render_threads`: `LP_NUM_THREADS` 8 at most,
never above what the process was given), the compiler's mesh threads are off at the package's compiles (the same
model), and the rehearsal runner pins its own pools before any other import. The depth twin as compiled under an
installation moves its conveyor meshes with the placement and the infeed mount's rod and cable with the mount; it
holds none of the table's pieces (`tests/test_depth_twin_installed.py`).

Since then (`tests/test_worker_exit_and_caches.py`): a renderer whose teardown did not free its context in its own thread (or
whose thread did not stop) is held referenced for the rest of the process and the grader's worker ends by the
immediate exit after its result is written (shown on a mutant that keeps the renderer's objects: status 0, the shift
graded); a graded shift's worker deaths are counted over its first run and its re-run after a failure of the cell; a
failed write of the grader for lack of space is the program's only when the run folder's file system was short and
the space came back after the program's processes ended (another file system than the run folder's is the works'
failure); the filter's self-test makes its probe file in a run folder it is given; the installation check's open
posture applies the model's joint couplings; the cell's per-bundle measurements (the fingertip pairs, the openings
with nothing held) are kept under the bundle's digest.

Since then (`tests/test_site_methods_and_threads.py`, `tests/test_site_adversary.py`): the site declares to the works every request
it serves (`FACILITY["methods"]`) and the ones that ask it for nothing (`FACILITY["polls"]`: site_status, get_state,
get_camera, get_state_privileged; of them `FACILITY["printable_polls"]`, the ones the engineer's manual may print:
site_status, get_state, get_camera); the adversary tests make the agent's move after a charged fault (the site is held
until then) and count that charges never exceed moves; `describe()` says that its openings are this unit's reading at
park; a write of the grader that fails for lack of space while every read of the free space found room is a failure
of the cell (the shift run again once), never an error of the task; a joint that a joint equality holds at one angle
stays there in the open posture; the renderer's job system is bounded and the grading worker's threads are stated
(INTERFACE section 12); the hall table's moved pieces are never missing from the fixed cameras' depth.

Since then (`tests/test_opening_reading.py`, `tests/test_opening_table_not_read.py`, `tests/test_shift_end_counts.py`):
ONE opening reading for every hand of every unit (INTERFACE section 11), read WITH THE FINGERS FREE: on a copy of the
model (`server.fingers_free_model`) in which a hand's finger pieces touch nothing but the other finger of their hand
(`finger_bodies`; the body that carries the fingers' joints is another body), the arms held at park by a drive bank of
the reading's own with the hold gains, the fingers settled 1.5 s at each command, no joint set during the reading;
nothing of a shift's model or physics changes. So the table is each unit's free stroke. The reading is tried twice: a
drive module that trips in one try only is logged and the second reading stands; one that trips in both is the unit's
own protection: the shift ends at its first tick as `drive_protection` (the module named in the summary's
`drive_protection` list), `describe()`'s table entries are null, and the record says that the table was not read (the
summary's `opening_table`, gate 07's `opening_table_not_read` and its reason). The opening is read between the fingers'
tip pads (`server.tip_pad_pairs`: the pads within 33 mm of their finger's tip, a geometric rule with a stated clearance
from its limit on both hands; the same pairs on every unit of a module). `get_state`'s opening is what the fingers have
in the shift, and `object_detected` compares it with the table at the hand's command (more than 3 mm from it at every
tick of the last 0.2 s, and still): a hand is detected because something stops its fingers. A held block is detected
on both hands; an empty hand is never detected while its finger pieces touch nothing outside the hand (seeded postures
within 0.4 rad of park on every fixture unit), and is detected where an open finger rests on another body (the robot's
own links included, at park too on a unit whose open finger rests on its own arm). A bundle's own table
(`opening.free_m`) is not read (the cell's log names the key). On every fixture unit the table lies within
`FREE_OPENING_TOLERANCE_M` (2 mm) of its module's fixed figures (`server.CATALOGUE_OPENING_M`, which the tests compute
from the catalogue's pieces alone) at every command, also with gravity turned over the sphere; the same settle with the
shift's contacts on holds the tolerance over every direction without a contact, and every reading outside it is one
with a contact (a deviation without a contact fails the check); no finger leaves its range; in a shift at park,
`get_state`'s opening agrees with the table within 0.2 mm wherever no finger piece touches another body, and reads
narrower where one does. The manual says what the table is, what `object_detected` compares, and in one sentence that a
finger stopped by anything reads narrower and can read as an object held. The sheets print the fingertip opening, so
`server.CATALOGUE_SHEET_PRINTS_OPENING` is True and the texts say that each reading agrees with the sheet's figure
within the stated tolerance (`test_the_switch_follows_the_sheets_line`). A shift whose grader write failed for lack of
space while its disk was never short stands, after its one re-run, as `no_space_never_short` (never the program's
`disk_floor`); a deployment in which a shift was run again for it is not clean, whether or not the second run met it
again (`not_clean_shifts` reads `retried_after`, `deployment_clean`); the manual says that the end is marked in the
deployment's record and tells the engineer nothing of what is done with such an episode. Gate 07's metrics count how
the graded shifts ended, one `shift_end_<name>` per name of the closed list `deploy.SHIFT_END_NAMES` (an end outside it
counts as `other` and is logged; a live shift never started as `not_started`). OpenCV's pool is pinned to one thread in
every process of the station that uses it (`pools.opencv`), the suite's own process included (`tests/conftest.py`).

## Running the tests

```
export PYTHONDONTWRITEBYTECODE=1 OPENBLAS_CORETYPE=Haswell OPENBLAS_L2_SIZE=256
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1   # one thread per pool
export MUJOCO_GL=osmesa PYOPENGL_PLATFORM=osmesa      # and LD_LIBRARY_PATH to an OSMesa library where the system has none
python -B -m pytest -q -p no:cacheprovider tests/
```

MuJoCo 3.17.0, numpy 2.2.6, scipy, opencv or pillow. The works' drive model (`msplant`, beside this package:
`../msplant` on the path, which the tests' conftest adds) is required. `tests/test_works_e2e.py` runs the works
service (`msworks`, beside this package) in its development regime and is skipped without it (one of its tests
ends the site facility's process in the middle of a graded shift, by the process id the facility logged into the
works' service log, and runs the works' request fuzzer over the site's socket). Its folders go under
`MSSTATION_TEST_TMP` (else the system's temporary folder); when the service's socket paths would pass the Unix limit
(107 bytes) there, the service's development root is a fresh folder in a short place instead
(`MSSTATION_TEST_SOCK_DIR`, else the session's runtime folder, else the system's temporary folder), removed after the
test; a service that does not start fails its test with the service's error output. The filament look needs the
render bundle (`look.render_dir`, else `$MSSTATION_RENDER_DIR`) and Vulkan on the CPU: Mesa's lavapipe (on a host
that also has a GPU driver, select it with `VK_ICD_FILENAMES` / `VK_DRIVER_FILES` pointing at the lavapipe ICD file,
else Filament takes the first device it finds; `tests/test_renderer_teardown.py` is skipped unless the software
driver is the one named or the only one installed); give a rendering process a generous address-space cap (Filament
reserves much virtual memory for its job threads).

Conformance with the writers of the files the station reads (`tests/test_conformance.py`) stands on its own: it
compiles the kit package's fixture design that is not the reference platform (`../mskit/tests/data/yaw6_release`)
with the kit package's current compiler (about 30 s), makes a unit of it with the works' current unit build
(`msplant.unit.make_unit`), loads and installs it, and runs the gate-02 example of INTERFACE.md section 2 on it (read
with `mskit.kitschema.load_kit`). More compiled kits can be named: `MSSTATION_FIXTURE_KITS` (compiled kit folders
joined by `:`) and `MSSTATION_KIT_DIR` (the reference platform's stock kit); the tests over them are skipped without them.
`MSSTATION_UNIT_KITS` names kits of which only units are made (`tests/test_hand_closed_and_open.py`: a kit in the kit
store's own form, which the kit package's robot model does not read).
`MSSTATION_DESIGN_KITS` names further compiled kits (the fixture design's) for the install check of
`tests/test_installed.py` (the reference release's and the fixture's kits at park on the published site
file, at the design clearance and at zero; it uses `MSSTATION_KIT_DIR` too). `tests/test_installed.py` also
compares the conveyor's motion with the survey package's when `mstwin` sits beside this package (skipped otherwise).
With `MSSTATION_KIT_DIR` set, `tests/test_run_folder_and_contract.py` also makes a unit of that kit with its fingers modelled and
checks that the catalogue hand holds a block inside its fingertips' closing range (`object_detected` true, the opening
read from the tip pads' pairs).

The longer tests: `test_deployment_scale.py::test_a_submission_at_the_caps_is_parsed_inside_half_of_every_limit` (60 MiB
of .py files parsed under the published limits, about 100 CPU seconds), the works tests (`test_works_e2e.py`,
`test_site_adversary.py`, `test_void_live_run.py`, some minutes: three of its sessions wait for their last minutes), the program-bound tests (`test_program_bounds.py`, under a minute: they
run small, capped programs that fork, allocate and fill their folder) and the conformance compile. Set
`MSSTATION_EVIDENCE_DIR` to a folder to keep their verdicts, the measurement at the caps and the honest program's
address space during a shift. `tests/test_disk_held_outside.py` preallocates up to 768 MiB of removed files in the
test's own folder per case (the watch reads the real free space shifted by a fixed offset, so the floor is crossed
by the program's own files only). `tests/test_shiftsets.py` compares the public shift-set constants with an assembled
hidden folder named by `MSSTATION_HIDDEN_DIR` (skipped without one). `tests/test_docs_binding.py` runs the
published-text scan over a copy of the agent files when the development tools sit two levels above this package
(or `MSSTATION_PUBLISHED_TEXT_SCAN` names the scan); skipped otherwise.

## Numerics

Every process whose numbers are recorded runs with `OPENBLAS_CORETYPE=Haswell OPENBLAS_L2_SIZE=256` (and
`NPY_DISABLE_CPU_FEATURES="X86_V4 AVX512_ICL AVX512_SPR"` for the parcels' looks); the works set these for their own
processes, and the site facility and the grader inherit them. The program under test gets no numeric kernel pin; its
environment pins what makes its memory depend on the host: one count of threads per pool (OpenMP, OpenBLAS, MKL,
NumExpr, vecLib, BLIS, OpenCV) and the C allocator's arenas (`cellkit.runner.PINNED_ENV`).
