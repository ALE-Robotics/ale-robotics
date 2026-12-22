# mstwin: interface

## 1. What the task's build puts into `hidden_dir`, and what goes to the agent

`python -m mstwin.build_hidden <secret file> <hidden dir> [--station-config F] [--site-public F] [--datasheet F]
[--installation-variant N --record <hidden dir of record>]` writes, from the station package beside this one (its
`station_config.json` and `site_public.json`) and this package's `datasheet.json`:

| file in `hidden_dir` | what it holds | who reads it |
|---|---|---|
| `twin/station_data.json` (`mstwin-station/2`) | the station's DRAWING: the conveyor block, the hardware boxes, the head camera's bracket, the lines, the two fixed cameras' drawings, sizes, fields and tolerances, the conveyor's installation tolerance (`conveyor_tolerance`, as the station configuration states it), the bay, the floor plate, the published keep-outs with their kind (`keep_outs_published`: `install` boxes and `structure` volumes, taken over from the site description) | gate 06, the survey, the audits |
| `station/station_config.json` | `{"installation": {"cameras": {"infeed": {"d_pos_m", "d_rotvec_rad", "focal_scale"}, "head": {...}}, "conveyor": {"d_xyz_m": [dx, dy, dz], "d_yaw_deg": psi}}}`: the fixed cameras' installed errors against their drawings (keyed draw `station/camera-installation`, counters `["station", <camera>]`; each error at least 0.55 / 0.4 / 0.3 of the angle / position / focal tolerance) and the conveyor's rigid placement error against its drawing about its own centre (the centre of its top run at belt height, c = (belt_center_x, 0, belt_height)): a point p of the conveyor's drawing stands at c + R_z(psi) (p - c) + d (keyed draw `station/conveyor-installation`, counters `["station", "conveyor", k]`, k the first draw with no length within 0.05 mm of a millimetre and no heading within 0.0005 deg of a hundredth; each component of a random sign and a size of its share of the tolerance: across, along and heading 0.4 to 0.95, height 0.5625 to 0.6875 (at 4 mm: 2.25 to 2.75 mm)). The tolerance has ONE source, the station configuration's public `installation_tolerance.conveyor` (`{"across_m", "along_m", "height_m", "yaw_deg"}`, at its top or under `world`): without it the build is refused (exit 3, `truth.MissingTolerance`). Merged into the file when it is there (every other key is kept). | the station cell (`gate07.station_config(hidden_dir)` deep-merges it; the station package's `as_installed` applies the conveyor block), the survey, gate 06 |
| `twin/installation_record.json` (the installation of record only) | the record's digest file: `{"format": "mstwin-installation-record/1", "installation_sha256": sha256 of the installation block (`build_hidden.installation_digest`: its JSON with sorted keys, no spaces), "files_sha256": {the drawing table's, the gate's file's}}` (`build_hidden.RECORD_FORMAT`, `build_hidden.RECORD_FILES`). It marks the folder of record: no variant is written into a folder that holds it, and a variant is made only from a folder that holds it, the installation it names and the two files it names by their sha256; the record's station configuration outside its installation block is not in it. A variant's folder never holds it. | `build_hidden` (the variant route) |
| `twin/gate06.json` | `{"format": "mstwin-gate06/1", "child_wall_guard_s": 1440}`: the works' wall-clock guard on one run of the parser child (a fault of the works when it ends a run; at most `gate06.CHILD_WALL_S`, 1740 s, else the gate refuses the file as a fault of the works). The child's limits are the contract's (`contract.json` `limits`), not this file's. | gate 06 |

**The installation variants (for the build's differential check).** `build_hidden.DIFFERENTIAL_VARIANTS` = (1, 2)
are the variants the build compares with the installation of record (0, the default). The one route: the variant
command makes its own copy of the hidden folder of record (every file, the other packages' included, but the
record's digest file) and writes the variant into it:

    for N in 1 2:  python -m mstwin.build_hidden <secret file> <variant dir N> --installation-variant N \
                       --record <hidden dir>          # <variant dir N> absent or empty

Refused, exit 2 (`build_hidden.NotACopy`), with nothing written anywhere: a `<variant dir N>` that is the record's
folder, lies inside it or holds it; one that holds the record's digest file (a plain `cp -a` copy of the record's
folder does, so such a copy is refused); a non-empty one that is not a copy of the record's (the same
files but the digest file, byte-equal but the station configuration's installation; such a copy, the variant's own
folder made before, is accepted and written again to the same bytes); a `--record` folder without the digest file or
whose installation is not the one the file names; a `--record` folder whose `twin/station_data.json` or
`twin/gate06.json` is not the file the digest file names by its sha256 (edited after the record was written), or
whose digest file is of another format or names other files; a variant without `--record`; `--record` without a
variant. **The variant command holds its own invariant:** before it writes anything it builds, in memory, the drawing
table and the gate's file it would write from its own `--station-config`, `--site-public` and `--datasheet` (the
drawings file `datasheet.json`, not the agent's `site/datasheet.md`; each default the packages' own) and compares
their bytes with the record's `files_sha256`; a difference is exit 2, nothing written, and a message that names the
record's file that would differ (`twin/station_data.json` or `twin/gate06.json`) and the three inputs it was built
from. It also draws the installation of record under its own secret and refuses (exit 2) a record whose
installation is not that one (a secret other than the record's). So a variant is built only from the record's
inputs; pass the variant command the same three files as the record's build (or none of them). N outside
`truth.VARIANTS` = (0, 1, 2) is a usage error (exit 2). Each variant writes the same three files for another
installation of the same station: `station_data.json` and `gate06.json` byte-equal with
the record's, and in `station_config.json` only the keys `build_hidden.INSTALLATION_KEYS`
(`installation.cameras.infeed`, `installation.cameras.head`, `installation.conveyor`) differ, every one of their 18
numbers. The draws are the same keyed draws under the counters `["station", <camera>, "variant", N]` and
`["station", "conveyor", "variant", N, k]`:

| variant | the conveyor's four components | each camera's error | least difference from the record's |
|---|---|---|---|
| 1 | the sign opposite to the record's, the size drawn again in the same share window | the position and angle error vectors in the half space away from the record's, the focal scale on the other side of 1 | each conveyor component 0.8 of its tolerance (the height 1.125 of it, 4.5 mm); each camera vector the root of the sum of the two sizes' squares |
| 2 | the record's sign, the size drawn in the other half of its share window, at least `truth.OTHER_PART_LEAST` = 0.25 of the window's width from the record's (`truth._other_part`) | the record's directions (every coordinate of the record's sign) and side of 1; the three sizes (the position error's length, the angle, the focal scale's distance from 1) each drawn in the other half of its share window, at least 0.25 of the window's width from the record's | across 0.6875 mm, along 1.1 mm, height 0.125 mm, heading 0.0275 deg (0.1375, 0.1375, 0.03125, 0.1375 of the 5 mm / 8 mm / 4 mm / 0.2 deg tolerance); a camera's position length 0.125, its angle 0.1, its focal scale 0.15 of its tolerance |

A size of the record's below its window's middle has variant 2's above it and the other way round: the height's
window (2.25 to 2.75 mm at a 4 mm tolerance) is split at 2.5 mm, so the height rounded to the millimetre differs
between the record and variant 2. `tests/test_differential.py` compares the folders file by file and key by key and
checks both rules.

**A hidden folder without the installation is refused.** `truth.load_truth` (and so gate 06, the survey's command,
the drawn-against-met audit and `docaudit`) raises `truth.MissingInstallation` (a `ValueError`; its text names the
block and the key, never a value) when `station/station_config.json` lacks `installation.conveyor` (or its `d_xyz_m`
/ `d_yaw_deg`) or a camera's `d_pos_m` / `d_rotvec_rad` / `focal_scale`. The real regime and the development regime
do the same: there is no fallback to the drawing (tooling that wants the drawing asks for it: `truth.drawing_truth`,
or `station_truth(data, installation, None)`).

The build is **refused** (exit 3, `build_hidden.NoStructureVolumes`) when the site description holds no keep-out of
kind `structure`. `write_hidden(..., dev_structure_volumes=F)` (a file `{"keep_outs": [...]}`) uses those volumes in
place of the site description's: a development switch for tests, never used by the task's build. A test
configuration may add `"limits_override": {...}` to `twin/gate06.json`: honoured in the development regime only
(section 2, test hooks); the build never writes it.

Given to the agent (`AGENT_FILES.txt`, in the one machine form: `<path in this package> <destination under given/>`,
`generate <module> <folder> <files relative to given/>`, `asset <name> <destination>`):

| line | what the task's build does |
|---|---|
| `contract.md twin/contract.md`, `contract.json twin/contract.json` | copies them |
| `check_twin.py tools/check_twin.py`, `handin_child.py tools/handin_child.py`, `standard.py tools/standard.py`, `childcall.py tools/childcall.py`, `contract.json tools/contract.json` | copies them (the checker and what it imports) |
| `generate mstwin.datasheet . site/datasheet.md` | runs `python -m mstwin.datasheet <given> [--station-config F]` (writes `<given>/site/datasheet.md`, the text of `survey.datasheet_markdown(datasheet.json)` with the tolerance of the station configuration F, default the station package's: give it the F the hidden table's build is given, or neither) |
| `asset survey site/survey/` | copies the survey pack the build's survey step wrote (`python -m mstwin.survey --secret-file <task secret> --hidden <hidden dir> --render-dir <the station's render set> --out <folder>`) |

The keep-outs (install boxes and structure volumes) reach the agent in the station's `site_public.json`. Nothing else
of this package goes to the agent. None of it depends on the station's installation: every file the lines above give
(the copies, the generated data sheet, the survey pack's two text files) is byte-equal under the hidden folder of
record and under each installation variant; only the pack's pictures differ (`tests/test_differential.py`, with
`MSTWIN_RENDER=1` and `MSTWIN_RENDER_DIR` for the pictures). The data sheet is made from `datasheet.json` and the
station configuration's tolerance only. Its generation makes the text before it writes anything: without the
configuration or its tolerance it fails and leaves no file (no data sheet, no temporary file, no folder).

**One reader of the tolerance, and the build's comparison.** The hidden table's build
(`build_hidden.write_hidden(station_config=F)`, `--station-config F`) and the data sheet
(`survey.load_datasheet(station_config=F)`, `datasheet.write(folder, station_config=F)`, `python -m mstwin.datasheet
<folder> --station-config F`) read the station configuration through `truth.read_station_config(F)` (`F` None: the
station package's `station_config.json`) and its tolerance through `truth.conveyor_tolerance`. **The task build's step**
(one command, after the payload is made):

    python -m mstwin.datasheet --compare <hidden dir> <given>/site/datasheet.md

reads the tolerances the data sheet PRINTS (the conveyor's four figures; each fixed camera's position and angle
tolerance and the focal tolerance, which the data sheet prints as product data) and compares each with the hidden
table's (`twin/station_data.json`: `conveyor_tolerance`, `cameras.<name>.tolerance`, `focal_rel`): exit 0 when every
one is printed once and states the table's value exactly; 1 on a difference or a tolerance not printed (one
`DIFFERENCE ...` line each on stderr; a JSON summary on stdout); 2 on a usage error or a file that cannot be read.
`tests/test_datasheet_compare.py` holds it: equal under the package's configuration and under another one given to
both; a wider conveyor tolerance given to the hidden build only (two figures named), a camera's tolerance changed
for the hidden build only, a row missing or printed twice: exit 1. `tests/test_differential.py` checks the readers
through the Python interface.

## 2. The gate plugin (for the works)

Stage table row: `{"n": 6, "key": "environment", "module": "mstwin.gate06", "feedback": "hidden", "attempts": 3,
"charge": "submit"}`.

* `GATE = {"stage": 6, "key": "environment", "items": [...], "required": ["station.xml", "site.json"],
  "timeout_s": 3600, "disclosed": ["contract", "limits"], "child_wall_s": 1740, "child_entries": [[None, "-I", "-B",
  "<package>/handin_child.py", "{in}", "{out}"]], "child_imports": ["numpy", "mujoco"], "child_data": ["contract.json",
  "standard.py"], "child_limits": {"mem_bytes": 4294967296, "cpu_s": 240}}` (the files the child reads beside it,
  relative to the package folder; `child_limits` = `gate06.CHILD_LIMITS`, the smallest address space and CPU seconds
  a call gives the child: the contract's published limits, which the session's calls pass and a re-computation asks
  for before the works' verifier widens them): one `ctx.child` call per
  run of the gate, whose wall guard (the hidden file's `child_wall_guard_s`, 1440 s) lies within `child_wall_s`; the
  works' load check finds `timeout_s` 3600 >= 2 x 1740 + 60 (two runs of the child and the works' margin
  `CHILD_WALL_MARGIN_S`); the boot self-test starts the entry's
  top level and imports `child_imports` as the parser account. The item ids `contract`, `limits`, `identity`,
  `geometry.belt`, `geometry.guides`, `geometry.frame`, `geometry.mounts`, `geometry.lines`, `cameras.infeed`,
  `cameras.head`, `belt_motion`, `structure`, `total`. The `contract` and `limits` items are disclosed: their text
  names the contract's code (or the limit) and the reason (what the agent's own checker prints), never a station
  value. A failed geometry group's text is built from `ITEM_WORDS` of its members only (`GROUP_TEXT`).
* The pass rule: `q6 >= PASS_AT` (0.6), the identity rule, and every critical item at `CRITICAL_FLOOR` (0.6) or more
  of its own credit: the geometry items of `CRITICAL`, each camera, the belt motion, the structure (zero when a part
  in reach is absent or a free line is met). The leg item reads the leg frame in reach only (`graded_legs(truth)`:
  the near post's y within `REACH["y"]`), its y face only. Every item is read on the station as installed. The far
  rail, the near guides and the lip are read by their inner faces (their tops follow the graded belt top by the data
  sheet's figures: `NOT_GRADED["tops"]`); the infeed camera's mount by its housing where the camera is fitted (the
  largest error of its face across the belt, its upstream face and its bottom; the drop rod is not graded as a place:
  its pictures do not show its faces as a tool meets them). The zones' ends and the scan line are read on the
  twin's own centre line along its own travel, on the hand-in and on the station's reference twin alike
  (`standard.zone_y`, `standard.line_y`). Exactly: with `top`, `along` the belt surface's top centre and travel
  (`standard.belt_frame`), the site centre's place along the travel is `a = along . (centre - top)`
  (`standard.along_travel`: the site's place across the belt and its height drop out); a zone's ends are
  `a - h` and `a + h`, `h` the site's half size on its own box axis that runs most nearly along the travel; each
  is given as the S y of the centre line's point `top + along s` (`standard.centre_line_y`); the scan line is that
  point's S y at `s = a`. Not read: where the site lies across the belt, its height, its extent across, how it is
  turned or tilted. The contract's zone and scan line rows say this; `tests/test_zones.py` holds a site square to
  the station frame 0.2 m off the centre line on a belt turned 0.2 deg and a site tilted 5 deg and lifted 50 mm
  (both read exactly; the reading before, the faces as planes met by the centre line, put them 0.70 mm and 4.1 to
  4.7 mm off) and the gate's verdict on the reference twin with its line sites so placed (q 1.0, every line item
  at 0 m).
* `run_gate(ctx)` -> `{"passed", "q", "items", "private"}`. It uses:
  * `ctx.hidden_dir`: the truth (`truth.load_truth`; a folder without the station's installation raises
    `WorksFault` before anything runs: in the session the attempt is void, in the verifier an error of the task)
    and the wall guard (`twin/gate06.json`);
  * `ctx.draw("twin/gate06-probes", 32)`: the attempt's probes (counters `[key, attempt, design_digest]`);
  * ONE call per parse (`gate06.parse`): `ctx.child([None, "-I", "-B", "<package>/handin_child.py", "{in}", "{out}",
    "--probes"], child_wall_guard_s, child_address_space_bytes, stdin=<the probes, mstwin-probes/1>,
    cpu_s=child_cpu_s, out_bytes=output_bytes + 1 MiB)`; the works' answer is mapped by `childcall.outcome_of`:
    `outcome "ok"` -> the result through `ChildResult.read_json` (a description, or a contract finding);
    `outcome "limit"` (the works ran it twice, it ended the same way) -> the finding `limits` naming the limit
    (the child's own name when its last result names one: `compile_cpu_s`, `child_address_space_bytes`,
    `output_bytes`, `crash` for `measure`; else the works' `r.limit` mapped by `childcall.WORKS_LIMIT_NAMES`);
    `outcome "works"`, no outcome, or a result the loader refuses -> `childcall.WorksFault` (= `gate06.WorksFault`:
    the attempt is void). The gate never runs a child again itself. The child ends with exit status
    `childcall.LIMIT_EXIT` (3) after it wrote a result that names a limit it met or `measure`, so that the works run
    it once more; a contract finding ends with 0.
  * The worker checks every number of the result against the contract's ranges (`check_numbers`,
    `check_readings`), measures the station's own reference twin (made in memory, never written to a file) with the
    same instruments and compares numbers. It builds no model from agent geometry.
  * `private`: `q`, the group scores and the detail (errors per item, camera pixel errors, box credits, sweep counts,
    Youden's J, the parts found absent, the free lines met, the floors, `child_runs` (the works' list: `"ok"`,
    `"limit:<name>"`, `"works:<why>"`), `child_calls` (1), `child_stats`: the child's CPU seconds, peak address space
    and compile CPU seconds).
  * Time: the reference twin about 1 s in the child, 2.5 s in all at host load 40 to 150; a twin at the contract's
    caps (377 collision geoms, 48 meshes of 4,096 vertices) 15 to 16 CPU s in the child, peak address space 1.5 GB.
* `recompute(vctx)` -> `{"passed", "q", "items"}`. A gate line (`vctx.gate`, the ledger's event) whose failed items
  hold `limits` is NOT re-judged: the ledger's own verdict is returned without a child (the works' verifier also
  skips a line with `detail.child_limit` itself). Otherwise the same computation from the same draws: the gate asks
  `vctx.child` for the SESSION's own CPU seconds (240), address space (4 GiB) and wall guard (the hidden file's
  1440 s), and widens only the child's own compile limit, by the works' CPU factor (`--limit-scale=10`;
  `gate06.recompute_factor()`: the works' `VERIFY_LIMIT_FACTOR`, `RECOMPUTE_LIMIT_FACTOR` where the works are not
  importable; no context attribute changes it). The works' verifier widens the rest ONCE: 10 x the CPU seconds
  (2,400 s); the smaller of 10 x the address space (40 GiB) and the verifier process's own hard address-space limit
  (`verify.recompute_mem_bytes`, never below the session's 4 GiB); `VERIFY_WALL_FACTOR` (4) x the guard (5,760 s).
  Where the works' verifier does not widen the guard itself (`gate06.verifier_scales_wall_guard()` false: no
  `VERIFY_WALL_FACTOR`), the gate widens it by the CPU factor up to its declared wall: `gate06.wall_guard(guard,
  scale) = min(guard x scale, CHILD_WALL_S)` (1440 x 10 -> 1740 s). A gate that widened the guard itself under
  such a verifier would have it widened twice (4 x 1740 = 6,960 s per child). `tests/test_limits_and_regime.py` checks this
  against the works' own `VerifyContext`. **What the gate needs of the verifier's process:** a hard address-space
  limit of at least the works' ceiling `child_limits.max_mem_bytes` (16 GiB; below it the works refuse at the
  verifier's start, `verifier_address_space`); the gate's child itself needs at most its session's 4 GiB (peak about
  1.5 GB at the contract's caps), so any limit the works accept passes the re-computation: the re-computation tests
  pass under a hard limit of 32 GiB (the child gets 32 GiB, rule `hard_limit`) and of 64 GiB (40 GiB, rule
  `factor`).
* The regime: `development_regime(ctx)` is true for the session's `ctx.regime == "dev"` and the verifier's
  `vctx.require_regime == "dev"`; a context that names no regime is the real one.
* Test hooks (honoured only in the development regime; the real regime refuses them on the same code path, and the
  refusal is tested): `twin/gate06.json` `limits_override` (a test configuration's limits, recorded in the private
  part): in the real regime a hidden file that names it is refused with `WorksFault` before any child runs (in the
  session a fault of the works; in the verifier an error of the task). The build tool's
  `build_hidden.write_hidden(dev_structure_volumes=...)` is not on the gate's path (the task's build never passes it).
* Tooling: `evaluate_folder(truth, folder, seed, truth_desc=None, lim=None, guard_s=None, scale=1.0)` (a twin
  folder judged as the gate judges it: one call of `childcall.LocalChildren`, the local stand-in of `ctx.child`
  that runs a limit or crash end once more as the works do), `describe_folder(folder)`, `run_child(folder, probes)`
  -> (result, runs, calls; the child's address space is the session's 4 GiB times `scale`, clamped to this
  process's hard address-space limit by `local_child_mem_bytes(session, want, hard)`, the rule of the works'
  verifier: `want`, or the hard limit when smaller, never below the session's own; a hard limit below 4 GiB raises
  `HardLimitTooLow` naming the limit needed; `hard_address_space()` reads it), `parse(ctx, limits, guard_s, stdin, scale)`, `judge(truth, probes, desc, truth_desc)`,
  `make_probes(truth, truth_desc, seed)`, `child_probes(P)`, `attempt_free_lines(truth, seed)`, `reach_parts(truth)`
  (every structure part in reach outside the volumes, the unseen structure inside each published volume, the
  install keep-outs that hold structure), `graded_legs(truth)`, `part_word(name)`, `limits()`, `contract()`.

## 3. The station's truth (for the station cell and the tools)

* `truth.load_truth(hidden_dir)` -> `StationTruth`, the station AS INSTALLED: `boxes` (structure: name, installed
  centre, half sizes in the part's own frame), `box_rot` / `rot(name)` (a conveyor part's turn R_z(psi); `aabb(name)`
  the axis-aligned box that holds it), `belt` (installed centre, `rot`, travel R_z(psi) y), `lines` (the zones' ends,
  the scan and exit lines along the installed centre line), `cameras` (`drawing` and `installed`: width, height, fx,
  fy, cx, cy, T_S_cam (OpenCV), fovy_deg; `installed_mj`: pos, xmat, fovy_deg), `installation` (the cameras'),
  `conveyor` (`{"d_xyz_m", "d_yaw_deg"}`), `keep_outs` (the install keep-outs), `structure_volumes`; `belt_top`,
  `belt_x(y)`, `belt_edge_x(sign, y)`, `move(p)` (a point of the conveyor's drawing as installed). It refuses a
  hidden folder without the conveyor's installation or a camera's error (`truth.MissingInstallation`, every
  regime). Every conveyor part
  (`belt_*`: rails, guides, lip, frame, legs, drive) and every mark on it moves; the infeed camera's housing, plate
  and rod move with that camera's position error; the frame S, the plate, the bay, the head camera's housing and rod
  and the published keep-outs do not. With a zero placement (`ZERO_CONVEYOR`) and the mount as drawn the truth is the
  drawing to the bit (`tests/test_installed.py`).
* `truth.drawing_truth(tr)`: the station exactly as its documents state it (the conveyor and the infeed mount as
  drawn, the cameras as installed); `truth.conveyor_motion(station, conveyor)` -> (R, apply, pivot, d);
  `truth.conveyor_installation(secret, tol, variant=0)`, `truth.load_conveyor(hidden_dir)` (refuses a missing block),
  `truth.conveyor_tolerance(cfg)` (the configuration's `installation_tolerance.conveyor`; `truth.MissingTolerance`
  without it: no default), `truth.read_station_config(path=None)` (the one reader of the station configuration's
  file), `truth.TOLERANCE_KEYS`, `truth.VARIANT_TAG` (`"variant"`), `truth.VARIANTS`, `truth.OTHER_PART_LEAST`.
* `truth.true_twin_texts(tr, **kw)` -> (MJCF text, site.json object) of the reference twin and its test variants
  (`extra_volumes=True`: the published volumes as solids; `zone_half_across=0.01`: zone sites 20 mm wide;
  `zone_across_offset`: the zone and scan line sites moved across the belt; `line_sites_mat`: those sites written
  with another orientation in S; `line_sites_lift`: lifted); `export_true_twin(tr, folder, **kw)` writes them. The
  reference twin of the station as installed is `export_true_twin(load_truth(hidden_dir), folder)` (a solution-side
  file: it holds the installed truth).
* `truth.load_installation(hidden_dir)` (refuses a camera without its whole error); `truth.camera_installation(secret,
  table, variant=0)` (the build's keyed draw; `variant` 1 or 2: the installation variants above).

## 4. The survey pack (for the task's build)

* `survey.survey_plan(secret, truth)`; `survey.write_pack(plan, truth, render_dir, out, look=None, render=True)`;
  `python -m mstwin.survey` (README). The plan's stated placements do not depend on the installation: the board's
  centres are drawn in S about the DRAWING's centre line (inside the belt's edges for every installation the
  tolerance admits), the carton's start inside the drawing's set-down zone shrunk by the tolerance along; the board
  lies on the belt's top and the carton rides the belt where they stand as installed (neither height nor the
  carton's path across is stated). The pack's two text files, by key (no value of the station as installed):
  * `survey.json` (`mstwin-survey/1`): `format`; `frame` (`name`, `origin`, `x`, `y`, `z`, `units`: words);
    `references` (each reference's note) and `reference_sizes` (the board's, the staff's, the carton's own sizes);
    `focal_classes` (per class `horizontal_field_deg_nominal`, `note`); `photos[]` (`file`, `camera`, `focal_class`,
    `board_on_belt`, `staff_on_datum`, `board` where shown: `centre_x_m`, `centre_y_m`, `long_side_heading_deg`,
    `lying`); `fixed_camera_frames[]` (`file`, `camera`, `what`, `board` as above); `clips[]` (`clip`, `belt`, `what`,
    `carton_at_t0`: `centre_y_m`, `long_side_heading_deg`, `across` (words), `frames[]`: `file`, `camera`, `t_s`);
    `fixed_cameras.note`; `notes[]` (words).
  * `station_datasheet.md`: the data sheet's text (the same bytes as `given/site/datasheet.md`): the conveyor's
    product figures, the installation drawing and the installation tolerance, the fixed cameras' optics and drawing
    poses.
* `survey.datasheet_markdown(datasheet)`: the data sheet's text (`site/datasheet.md`, the pack's
  `station_datasheet.md`).
* **The pictures show the station as installed by the station's own look rule.** The survey's render set is the
  render bundle's static set (`static.json`, `static.npz`) drawn with `survey_scene.installed_parts(truth, meta, z)`:
  which drawn parts move with which body is `msstation.look_motion.static_plan` of the station's package beside this
  one (one table and one rule: the conveyor's classes whole, the station's table `CONVEYOR_PIECES` of the
  conveyor's pieces in the hall's materials, every triangle on the conveyor's collision parts, the triangles on the
  infeed camera's mount or hanging from it); how far they move is this package's truth (`survey_scene.
  installed_motions`: "conveyor" by the placement about the conveyor's centre, "mount:infeed" by the infeed camera's
  installed position error). A part of a material that moves gets its own copy of its vertices; the still triangles
  keep theirs. A key of the rule this survey does not move (`survey_scene.MOVED_KEYS`) is refused (ValueError).
  Without the station's package beside this one the scene is not made (RuntimeError).
  `tests/test_look_as_installed.py` compares, triangle by triangle under a full-size installation (the conveyor at
  a corner of the station's published tolerance, the infeed mount moved by its full position tolerance), the survey's
  render set with where the station's plan puts each triangle under the station's own placement and mount move: no
  difference (all 472,518 triangles of the static set, at most 1e-9 m; measured 2.2e-16 m).

## 5. The agent's documents and checker

* `python -m mstwin.contract_doc [--check]`: writes `contract.md` from `contract.json`, gate 06's constants
  (`ITEM_WORDS`, `PART_WORDS`, `GROUP_TEXT`, the bands, the pass rule) and `study.json` (`mstwin-study/3`, the
  error-budget study's record: draws per class, the pass rule, the model's words (what a class gets exactly from a
  document, what it surveys), each class's noise sizes, per run the passed draws of each class; section 7 prints
  only these, never a target or a sentence not computed from them); `contract_doc.STUDY` holds the study's classes
  (read by the study's script, printed from the record). Every number printed is recorded with
  its constant (`contract_markdown()` -> (text, numbers)); tests bind them, bind `study.json` to the evidence file,
  and tie the contract's words to the gate's code (`tests/test_words.py`). Files are named where the agent finds
  them (`contract_doc.WHERE`, under `given/`).
* `python given/tools/check_twin.py <folder>` (given): one call of `LocalChildren` (twice on a limit or crash end,
  as the works; each run's own CPU seconds from `wait4`: a SIGXCPU, or a SIGKILL with the CPU time at the limit, is
  the CPU limit; a SIGKILL, SIGTERM, SIGHUP or SIGINT with the CPU time well below it is a kill from outside,
  `works` `killed`, a failure of the tool: verdict null, exit 2) mapped by `childcall.outcome_of`, no probes (the instruments run on probes made from the hand-in's
  own geometry, `standard.self_probes`), never reads stdin. Prints `{"verdict", "detail", "limit", "runs", "stats",
  "limits", "within_half_of_limits"}`; exit 0 / 1 / 2. `check_twin.check(folder)` returns the same object. Its
  verdict equals the gate's on the adversarial family (`tests/test_breaches.py`).

## 6. What the build checks, and the audits (works side, with the truth)

* **The build's check of what the agent reads is differential** (the task's assembler runs it; this package gives
  the variant folders and the survey pack's check): build the hidden folder of record, then for each N of
  `build_hidden.DIFFERENTIAL_VARIANTS` (1, 2) its variant folder with `python -m mstwin.build_hidden <secret file>
  <variant dir N> --installation-variant N --record <hidden dir>` (section 1: the command makes the copy); make the
  agent's payload, the instruction and the survey pack (`python -m mstwin.survey ... --hidden <each folder>`) under
  each; every file must be equal byte for byte with the record's except the survey pack's pictures
  (`site/survey/photos/*.jpg`, `site/survey/fixed/*.png`, `site/survey/clips/*/*.png`), and every one of those
  pictures must differ from the record's. **The survey pack's half is one command** (texts equal AND every picture
  different, checked together, never as two steps):

      python -m mstwin.differential compare <record pack> <variant pack 1> <record pack> <variant pack 2>
      python -m mstwin.differential run --secret-file <secret> --record <hidden dir> --render-dir <render set> \
          --work <new folder> [--variants 1,2] [--jobs K]

  `compare`: per pair the same files, every text file (anything but `.png` / `.jpg` / `.jpeg`) equal byte for byte,
  every picture different, at least one picture and one text; exit 0, 1 on any difference (`DIFFERENCE <variant>
  against <record>: <what> <file>` lines on stderr; a JSON report `mstwin-differential/1` on stdout), 2 on a usage
  error or a missing pack. `run`: the variant folders (`<work>/hidden_vN`, by the variant command), each compared
  with the record's (the drawing table and the gate's file byte-equal, the configuration equal outside the
  installation, the installation different), the record's pack (always made by `run` from `--record`: a pack made
  elsewhere is not taken, `--record-pack` is refused with exit 2, since nothing in a pack names the folder it was
  made from) and each variant's pack rendered by
  `python -m mstwin.survey` (K at a time; each about 52 s and 1.3 GB resident, an address space above 12 GB), then
  `compare`; exit 0 / 1, 2 (a usage error, a work folder that is not empty, a refused variant), 3 (a pack not made);
  the report in `<work>/differential.json` (`mstwin-differential-run/1`). A variant written over the record's own
  folder cannot happen (section 1), and one whose pictures equal the record's fails `compare`. For this
  package's own lines the property is a test (`tests/test_differential.py`): the copies, the generated data sheet and
  the pack's two text files (`survey.json`, `station_datasheet.md`) are byte-equal under the record and each variant
  of each of two secrets, the 18 numbers of the installation all differ, and with rendering on a few shots of the
  pack differ from the record's in every picture under each variant.
* `python -m mstwin.drawn --hidden <dir> --render-dir <render set> --out <json>`: the drawn-against-met audit.
* `audit.audit(plan, truth, depth_dir, drawn=None)`: the information audit.
* **The audit of published numbers by value** (`python -m mstwin.docaudit`): a tool of review, NO step of the build,
  and no list of record is kept. It reads every package's `AGENT_FILES.txt` in its own form (what a manifest
  generates is generated into `--given`, a temporary folder when not given, with `MSWORKS_CONFIG=<--works-config>`),
  `--instruction`, the `works/<stage-key>/` files of `--delivered` session folders, `--asset <name>=<folder>` (this
  package's `survey` from `--pack`) and `--extra` files or folders; `--only` reads the `--extra` documents alone.

      python -B -m mstwin.docaudit <hidden dir> <out json> [--given <folder>] [--pack <survey pack>]
          [--works-config <works.json>] [--instruction <instruction.md>] [--delivered <session folder>...]
          [--asset <name>=<folder>...] [--extra <doc or folder>...] [--only]
          [--allow <list> | --make-allow <places> --allow-out <list>] [--allow-missing] [--envelope]

  Exit status: **0** clean; **1** on a hit (a number within a graded quantity's zero band, read as metres, as
  millimetres and where "cm" follows it as centimetres, that stands at no place of the list given, or a quantity
  computable by the estimators); **3** when the audit is not whole (a document that could not be read or generated;
  without `--only`: no `--instruction`, no `--delivered`, a session folder without the `works/<stage-key>/` of a
  stage the manifests deliver to, an `asset` line without `--asset`; unless `--allow-missing`); 3 comes before 1;
  **2** on a usage error (a list or places table that does not load, an entry without a place or a reason, a
  document named by a pattern, a list of the older format `mstwin-audit-allow/1`). One printed line per hit (`HIT
  <document>:<line>: <number as written> read as <m|mm|cm> lies within the zero band of <quantity> | <the line or
  key path>`), per missing document (`MISSING <document> (<status>): <why>`), per list entry that admitted nothing
  (`UNUSED ...`) and a summary line.
  * A list (`docaudit.load_allow`, `mstwin-audit-allow/2`) admits a number only at a place of a named document
    (`{"document", "place": {"line": a regular expression} | {"key": a JSON key path, * any run}, "number",
    "read_as", "quantity", "reason", "finding"?}`); `--make-allow <places>` makes one from a places table
    (`mstwin-audit-places/1`) and this audit. Neither is kept as a record of the task.
  * By value (`docaudit.all_values`, `docaudit.by_value`) and the estimators (`docaudit.numbers`,
    `docaudit.audit`) as before; `docaudit.quantities(truth)` holds every graded quantity with its zero band.
  * Output (`mstwin-published-against-graded/3`): one section per document (`numbers`, `lengths`, `estimates`,
    `value_hits`), `quantities`, `computable`, `by_value` (`numbers`, `hits`, `allowed`, `unused_allow`),
    `value_hits`, `missing_documents`, `assets_not_read`. It holds truths: never given.
  * `tests/test_docaudit.py` tests the tool on documents of this package and fixtures of its own: canaries in 19
    written forms, plants added to copies of `contract.md`, `README.md` and the data sheet, the list's and places'
    forms, the manifests' forms, the files a session's home holds, the exit statuses of the command (`--only` on
    fixtures; 3 for an incomplete whole audit). No test reads another package's documents line by line.

## 7. The hand-in's description (`handin_child.py` output, `mstwin-desc/1`)

`{"ok": true, "geoms": [{"role": "belt" | "floor" | "structure", "name", "type", "size", "pos", "mat" (9, row
major), "mesh": index | null, "body"}], "belt": {"axis", "limited", "range"}, "sites": {name: {"pos", "mat", "size",
"type"}}, "cameras": {name: {"pos", "mat", "fovy_deg", "resolution"}}, "site": {"travel_direction", "cameras": {...}},
"stats": {"cpu_s", "peak_vm_bytes", "compile_cpu_s", ...}, "readings": {"belt", "rays", "lines", "boxes", "sweeps",
"presence", "free"}}` (the readings only with `--probes`; `lines`: `set_down_zone` and `indexing_zone` [lo, hi] in S
y read on the belt's centre line along its travel (`standard.zone_y`), `scan_line` [y] (`standard.line_y`); a reading beyond 1,000 m or
not finite is null, a ray hit
with such a coordinate is a miss) or `{"ok": false, "error": <code>, "detail", "limit"?, "run": {"cpu_s",
"peak_vm_bytes"}}`. Codes: `files`, `xml`, `element`, `numbers`, `compile`, `caps`, `names`, `site_json` (the
contract's), `limit` (a published limit met: `limit` names it; exit status 3), `measure` (the instruments failed on
this hand-in; exit status 3), `internal` (the probes could not be read). `--limit-scale=<k>` (1 to 100) multiplies the
compile's CPU limit (a re-computation). The gate reads no geom name for its judgement.
