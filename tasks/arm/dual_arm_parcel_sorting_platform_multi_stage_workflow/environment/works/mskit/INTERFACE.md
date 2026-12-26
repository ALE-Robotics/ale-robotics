# mskit: interface

What other packages, the works service and the task's verifier may call, and the files they exchange. Units are SI
(m, kg, s, rad) unless a key ends in `_deg`, `_mm` or `_rpm`. The hand-in formats (requirements, design release,
catalogue) are in `FORMATS.md` (the engineer's format note, `given/design/format.md`); the kit's keys in
`KIT_FORMAT.md` (delivered with the checker).

## 1. Python API

| call | what it does |
|---|---|
| `kitschema.load_kit(kit_dir, fill=True)`, `validate_kit(kit)`, `chains(kit)`, `T_world(kit)` | the kit format: loader (fills absent `ms-kit/1` keys of kits in the cell's earlier format), every problem of a kit, each arm's joints, R in S |
| `catalogue.load_catalogue()`, `mesh_path`, `collision_files`, `catalogue.sheets.render_all()` | the catalogue (the one source of module figures), its meshes and pieces, its data sheets (`python -m mskit.catalogue.sheets <dir>` writes them) |
| `standard.load_standard(path=None)`, `render_markdown`, `digest()` | the build standard (`standard.json`) and its text (`standard.md` is generated: `python -m mskit.standard --write`) |
| `sizing.load_urs(path=None)`, `render_markdown`, `acceptance(...)`, `envelope_speed(module, torque)`, `robot_from_sketch`, `robot_from_kit` | the requirement specification (`urs.json`; `urs.md` generated: `python -m mskit.sizing --write`) and its published procedure |
| `design.load_release(dir)`, `design.validate(d, dir)` | the `ms-design/1` loader (strict JSON, names, shapes, every problem at once) |
| `compile.compile_release(release_dir, out_dir)` | release -> kit (`ms-kit/1`), deterministic; raises `design.ReleaseError` with findings for a release or a file the works cannot take |
| `requirements_review.review(handin_dir)` / `design_review.review(release_dir, kit_out_dir, bom=None, panda_dir=None, cell=True)` | the two reviews in one process (what the works' confined child runs; the engineer's checker runs the same); the design review's answer holds `bench_plan` when the cell's rules ran |
| `review02.check_kit_files(kit_dir)`, `review02.kit_files(kit_dir)` | the worker's check of a kit a child wrote (strict kit.json that validates, every mesh in canonical binary STL, the standard's file cap; no mesh parser); the kit's files as delivered |
| `geometry.load_mesh`, `write_stl`, `check_canonical_stl`, `piece_problem`, `piece_cover`, `distance_to_hulls`, `surface_points`, `closure`, `cavities`, `clip_hull_above` | strict mesh reading (STEP in its own unit), the works' canonical mesh form and its parser-free check, a usable convex piece, the cover rule's measure, exact distances to convex pieces, closure with sealed cavities |
| `build_store.build(release, stock_kit, plan, out, fresh_dir=None)`, `compare(stock, fresh)`, `stock_kit(hidden_dir, digest)`, `stock_kit_text`, `order_proof` | the kit store (section 4) |
| `handin01.sketch_from_kit(kit, urs)` | a requirements hand-in written from a compiled kit |
| `robotmodel.RobotModel(kit, mount=None)` | the assembled robot as MuJoCo links with the kit's collision pieces (`penetrations()`, `gaps(margin)`) |
| `oracle_source.derive_release`, `oracle_source.compare_kits` | (works side only) the reference platform's release from its kit; key-by-key kit comparison |

Command lines: `python -m mskit.check_design requirements <dir> | design <dir> [--bom f] [--kit d] | sheets <d> |
standard | urs` (the engineer's checker); `python -m mskit.compile <release> <out>`; `python -m mskit.build_store
<release> <stock kit> <bench plan> <out> [--fresh <compiled kit>]`; `python -m mskit.oracle_source.derive_release
--kit <kit> --out <release> --mount-park <json> [--handin01 <dir>]`.

## 2. Gate plugins (the works service)

`review01` (stage 1, `requirements`) and `review02` (stage 2, `hardware-design`) expose `GATE`, `run_gate(ctx)`,
`recompute(vctx)`, as `msworks/INTERFACE.md` section 2 states; `review01` also `on_open(ctx)`. They are works-only
modules: the reviews themselves live in `requirements_review.py` / `design_review.py` (shipped with the checker) and
the works' side of both gates in `gateside.py`.

- `GATE["items"]`: one item per rule (`gateutil.RULES01`, 11 ids; `gateutil.RULES02`, 48 ids, with `cell.rest_reach`
  for rule B10); an item's text lists every failed finding of its rule with its numbers. Rule B2 has two items, both
  judged by the engineer's checker and by the review with no simulator (`checks02.check_fixed_unit`,
  `checks02.check_base_unit`): `cell.fixed_unit` (exactly one fixed unit) and `units.base_rigid` (the base unit is
  rigid: every body of it lies on the base unit's own link, except a joint module's output flange whose case lies
  on it; it holds no bearing plate, a body on a bearing being refused like every other moving body; a finding names
  the body and the joint or the bearing that moves it). `topology.chain` (`checks02.check_chain`): each arm is one serial chain (a joint's two bodies lie in the two
  links its hinge joins; the first joint hangs on the base unit's link, every further one on the link the joint
  before it moves; no joint moves the base unit's link). A kit that breaks either is not given to the assembly
  cell's rules (`checks02.CELL_NEEDS_SOUND`): its compiled base unit would carry moving bodies, which the compiler
  gives no mass (the base unit's bodies are fixed). `units.loose_cap` (`checks02.check_loose_cap`, in
  `checks02.check_compiled`, judged by the checker and by the review with no simulator): a compiled kit holds at most
  `units_rules.loose_units_cap` loose units (the standard's figure, generated where the standard is built from the
  cell's printed table, `mscell.reach.REACH_LIMITS["kit_loose_units_cap"]`, through `cellrules.LOOSE_CAP_SOURCE`); a kit
  over the cap is not given to the cell's rules either. Four rules read the kit's solids as material (standard.md sections 3, 5, 6 and 12; `checks02.check_one_piece`, `check_module_mount`, `check_seat_contact`, `check_neck`, called from `checks02.check_compiled` after the structural check, judged by the checker and by the review with no simulator and no cell package; their measurements in `structure.py`: `fill_each`, `pieces`, `contact`, `necks`, with one store of a kit's meshes and cells for the four, `structure.Cells`, kept per body, material and pitch and dropped after them): `solids.one_piece` (items `unit.<unit>.one_piece`, `link.<link>.one_piece`), `structure.module_mount` (`structure.<case body>.mount`), `mates.seat_contact` (`mate.<id>.contact`, a seat mate's), `structure.neck` (`structure.<joint>.neck`); `gateutil.rule02` maps an item `<kind>.<name>.<what>` by its kind and its last part before it tries the rule ids' prefixes (`gateutil._NAMED02`), so that no name decides an item's rule. They are not in `checks02.CELL_NEEDS_SOUND`: the cell's rules are judged whether or not one of them fails. Their figures are `data["solids_as_material"]` of `check_compiled`. `GATE["required"]`:
  `requirements.json`, `bom.json`, `sketch.json` / `design.json`.
- `GATE["child_entries"]` = `[[None, "-I", "-B", <mskit/child_main.py>]]` (isolated: the child puts the packages'
  folder on its own path; it does its work under `if __name__ == "__main__"`), `GATE["child_imports"]` (the modules the
  child imports inside its functions), `GATE["child_data"]` (`standard.json`, `urs.json`, `catalogue`, the station's
  `site_public.json`; gate 02 also the works asset `{"asset": "cell_arm_model", "path": "."}`, the cell arm's model,
  read whole), `GATE["child_limits"]` = `{"cpu_s", "mem_bytes"}` = the standard's `review.review0N.max_cpu_seconds` and
  `memory_bytes` (900 s / 4.0 GB for gate 01, 2,400 s / 14 GB for gate 02: one source, printed in standard.md section
  14), `GATE["child_wall_s"]` = the one child call's wall guard (`review.review0N.guard_wall_s`: 1,500 s / 3,300 s),
  `GATE["timeout_s"]` = 3,600 s / 7,200 s (two child runs and the works' margin of 60 s).
- `run_gate` makes ONE `ctx.child([None, "-I", "-B", child_main.py, "review0N", "{in}" (, "{out}")], guard_wall_s,
  mem_bytes, stdin=<input>, cpu_s=cpu_s)` with exactly `GATE["child_limits"]` and takes the works' outcome
  (`ChildResult.outcome`): `ok` -> the child's answer (strict JSON, `gateutil.check_answer`); `limit` -> the finding
  `review.limits` naming the published limit ("... within the review's CPU-second limit of 2400 s (twice)"); `works` ->
  the gate raises `gateside.WorksFault` (a fault of the works). No second run and no exit code are the gate's own.
- The review keeps NO budget of its own: the works' CPU-second limit ends the child (SIGXCPU), a refused allocation
  (a `MemoryError`, or the simulator's "could not allocate", raised as one) leaves the program so that the works'
  prelude marks it (`limit mem_bytes`). The works run such a child twice, the second end is the hand-in's finding, and
  that gate line carries `child_limit` (the verifier does not re-compute it). Bounds on the work are counts judged
  before any measuring (file sizes, triangles, pieces per body, kit files). The works' convex decomposition of a body
  runs in the review's own process. No measuring helper catches a `MemoryError` (tested by raising it at chosen points
  inside every helper and inside the library calls each one makes: the shells' graph search, the face adjacency, the ray
  kernel, the voxel filler, the distance transform's kernel, the hull library); the shells of a solid are found by one
  named engine, scipy's `connected_components` on the face adjacency (`geometry.split_shells`: no library loop that tries
  engines and catches their errors); the cover rule's distances are the package's own exact distance
  (`geometry.distance_to_triangles`).
- The numeric environment: the works set their pins in the child's exec environment before the prelude imports the
  array library (`msworks.numeric.child_env`); the child sets the same values (`gateutil.NUMERIC_PINS`, equal to
  `msworks.numeric.PINS`) when it runs by hand, and every answer carries `numeric` (`gateutil.numeric_seen()`: the pins'
  values in the child and the array library's AVX-512 targets in use; a test reads them from a child the works'
  launcher started); the gates keep it in `private.numeric`.
- The boot self-test: in the prelude's self-test mode the child's top level (`child_main.selftest_models`)
  announces with `msworks_prelude.loading` and loads with the simulator's native loader every works file a review
  gives that loader: each module model of the catalogue (the folder `catalogue/meshes/<id>/` announced, its mesh files
  compiled in one model: 6 folders for the 8 entries of `joint_modules` and `end_effectors`, the versions of a module
  sharing one) for gates 01 and 02, and for gate 02 the cell arm's model (every `.stl` / `.obj` / `.msh` below the asset
  folder, then `panda.xml`, which loads them: 68 files with the cell's model of today). `tests/test_selftest_loading.py`
  runs the entries through the works' prelude in self-test mode and compares the announced files with the catalogue's
  folders and the asset's mesh files; the works' end-to-end test compares the boot log's `child_selftest_loaded` lines
  with the same lists.
- The regime: `gateside.session_regime(ctx)`: `ctx.regime` (`real` / `dev`), or for the verifier's context
  (`regime == "verify"`) its `require_regime`. The child's input on stdin (`mskit-review-input/1`): `regime` (the
  session's), `bom` (gate 02: the BOM gate 01 sealed), `dev` (the development switches, below). The child answers
  `works_error` for a failure of the works' own side (another package's code raised inside the review: the cell's
  planner or jig check, the install check; the cell arm's model folder cannot be read; a switch in the wrong regime):
  the gate raises WorksFault and the text stays in the works' log.
- The cell's rules (the bench plan, rule B10, the jig check) are called from `cellrules.py` (works only, never
  delivered): `cellrules.arm_model_dir()` (the folder the works' prelude resolved for the asset `cell_arm_model`; None
  outside a works child), `cellrules.cell_rules(folder)` (the callable `design_review.review(..., cell_rules=)` takes),
  `cellrules.BENCH_KEY` (the review's fixed bench-plan key). ONE set of blocking conditions for every release: the
  review passes no argument that would choose another. The door (`cellrules.assembly_door()`): the cell's one entry
  point `mscell.assembly_part.review(kit_dir, model_dir, key, on_unit=None)` when it requires no argument beyond
  `cellrules.DOOR_ARGS` (then the verdict, the findings, the jig's figures, the bench plan (`hidden.plan`) and the
  assembly notes (`public.notes`) come from that one call); otherwise `mscell.benchplan.plan_for_kit(kit, model, key)`
  and `mscell.jigcheck.jig_check(kit, model)` with their own defaults (no notes then). The cell of this build offers
  the one entry point, so its notes are in the reports. A refusal of the cell is printed by
  its fixed keys (`cellrules.refusal_text`): its `value` line whole, then the named numbers of `numbers` (no list, no
  text) and of `limit`; nothing else of the refusal object; an item that gathers many refusals keeps every refusal it
  prints whole and counts the rest (`gateutil.aggregate`, items at most `gateutil.MAX_TEXT` = 3,900 characters, below
  the works' cap). The assembly notes: `cellrules.public_notes(rows)`, one row a loose unit, exactly
  `cellrules.NOTE_KEYS` (`unit`, `seat_width_mm`, `seat_flat`, `hold_still_share`, `hold_turn_share`,
  `weight_friction_share`, `hand_room_closed_mm`, `hand_room_open_mm`, `place_clearance_mm`, `place_clearance_play_mm`,
  `retreat_clearance_mm`, `cut`; held equal to the cell's `mscell.notes.NOTE_KEYS` by a test, read through
  `cellrules.cell_note_keys()`): a key missing from the cell's row is null, a key the cell adds is not printed, a value
  is a number, a flag (`seat_flat`, `cut`), the unit's name or null; a note never changes a verdict.
- Rule B10 of the standard: `python -m mskit.cellrules --b10 [--keep]` generates it from the cell's package: the text
  is `mscell.ruletext.rule_text()` (`cellrules.package_rule_text()`: refused when the package exports no such text,
  more than one, an empty one, one of two blocks or one holding its block mark), printed only when
  `cellrules.rule_text_problems(text, tables)` is empty (no level name of the cell's review, no planning id, every
  number and key name the cell's tables' or one of the cell's notes' keys (`cellrules.cell_note_keys()`, the
  cell's own list; any other name is refused), every constant of the blocking conditions printed
  (`cellrules.blocking_constants()`: the union of the cell's own refusals' `limit` keys), no key of a way of holding
  the review does not judge); B10's tables are the keys of the cell's three tables that the text names
  (`cellrules.b10_tables`); with `--keep` the standard's present text is kept when the package's is refused (if it
  passes the same guards against the tables of today), and its tables regenerated. The same call writes the cap
  of loose units (`units_rules.loose_units_cap`). What the standard says of the notes (`assembly.notes`: the
  rows' form, `cellrules.NOTES_WHAT`, and the meaning of each key the cell's text does not define,
  `cellrules.NOTE_MEANINGS`, today `unit` alone) is written only when the door gives notes. The B10 shipped is the
  cell's text of this build, generated without `--keep`. Without `cell_rules` (the engineer's checker) the
  review states the three cell rules as rules it does not judge (`checks02.CELL_RULE_STATEMENT`).
- Gate 01 on a pass: `ctx.seal_write("requirements/bom_passed.json", {"joints", "end_effectors"})`. `on_open` delivers the
  `deliver` lines of `AGENT_FILES.txt` (the engineer's checker) to `works/requirements/tools/`.
- Both gates deliver, pass or fail, the review's public report `review_report.json` (`gateside.review_report`):
  `{"format": "ms-review-report/1", "cpu_s", "wall_s"` (the works' measures of the review's process:
  `ChildResult.cpu_s_used`, `wall_s`), `"cpu_limit_s", "wall_guard_s"` (the standard's numbers) `}`; gate 02 adds
  `"findings"` (every failed finding of the review, whole: `{"id", "public"}`, at most 200) and `"assembly_notes"`
  (the rows above, or the text "not available in this build" when the cell's door gives none).
- Gate 02 needs the works' digest of the frozen hand-in on its context (`ctx.snapshot_sha256`, as the works document
  it): without it, or with a value that is no sha256 in hex, the gate raises WorksFault before any child runs (fails
  closed; no record behind the context is read, never the child's word). It reads the sealed BOM first (fails closed:
  a seal that cannot be read is WorksFault). On a pass:
  1. the child's kit (`{out}/kit`) is checked (`check_kit_files`: no link anywhere in it, `kit.json` and `links.json`
     included as its meshes, only regular files, both JSON files strict, every mesh canonical) and its bench plan
     (`{out}/bench_plan.json`, a regular file: the plan the review's cell rules made with the key
     `cellrules.BENCH_KEY`) loaded against it (`mscell.release.load_plan`);
  2. when `<ctx.hidden_dir>/kit_store/<digest>/` exists for the works' own digest of the frozen hand-in
     (`gateside.frozen_digest(ctx)`), the stock kit and its registered plan (`bench_plan.json` of the store entry) are
     taken instead (checked the same way, without the canonical form);
  3. `mscell.release.keep_release(ctx, kit_dir, plan, release_sha256, from_store)` keeps the release tree (`kit/` and
     `bench_plan.json` beside it) as `kit/release_<a>.tar` and seals `kit/release.json` = `{"attempt",
     "release_sha256", "tar", "tar_sha256", "from_store"}`; `release_sha256` = the works' digest of the frozen hand-in
     (the ledger's submit `snapshot_sha256`, the store's key);
  4. every file of the kit's folder is delivered under `kit/` (never the plan); `review_notes.txt` when there are notes;
     `review_report.json`.
  `private`: `kit_tar`, `kit_tar_sha256`, `release_pointer`, `kit_json_sha256`, `kit_source` (`compiled` | `stock`),
  `compiled_kit_json_sha256`, `design_sha256` (the works' digest), `frozen_sha256`, `child_design_sha256`
  (what the child reported: information only), `plan_units`, `seconds`, `cpu_s`, `vm_peak_bytes`, `numeric`.
- `recompute(vctx)` runs the same child on the restored snapshot through the works' real verifier context
  (`msworks.verify.VerifyContext`, tested on a kept pass and failure of each gate and in the works' end-to-end test):
  `{"passed", "q", "items"}`.
- Development switches (honoured in the development regime only; in the real regime the gate refuses them as a
  fault of the works before any child runs, and the child refuses an input that carries them with `regime: real`):
  `ctx.mskit_dev = {"cpu_s": n, "mem_bytes": n, "standard": path, "urs": path}` (a smaller CPU-second or address-space
  limit of the child, below the declared `child_limits`: a development note of the works; another standard or
  requirement specification file). No environment variable of the product modules replaces anything (a test asserts it). The
  test context `tests/limitctx.py` maps `MSKIT_TEST_CPU_S`, `MSKIT_STANDARD`, `MSKIT_URS` given in its `env` to these.

## 3. What the other packages read

- CELL: the release tree and its pointer (section 2); the kit (`KIT_FORMAT.md`); `arm_mount.frame_above_bench_m`;
  body frames at the pivot of the joint that moves the body's link (base link: R's origin), for EVERY body of a link of
  a kit the works compiled (tested on the compiled fixture kit; the stock kit of the store, made before the compiler, is
  the exception: six of its bodies, of three links, are not at their link's pivot); every mesh a canonical
  binary STL; collision pieces of loose units split into cells of at most 40 mm where the works made them (designer
  pieces as given).
- PLANT: the catalogue: `joint_modules[id].drive.envelope_rad_s_Nm`, `drive.protection`, `command_note`;
  `end_effectors[id].fingers`: ONE HAND FROM ONE SOLID. The hand body's 24 convex pieces cut by the plane of the finger
  hinges (hand z -0.068 m) and, below it, by the mid-plane y = 0: `palm.collision` (13 / 11 pieces, at or above the
  plane), `bodies[i].collision` (each finger's pieces below the plane on its hinge's side: L 12 + 13, R 11 + 16), the
  look meshes cut the same way (`palm.visual`, `bodies[i].visual`: `{material: file}`), the masses by the same region
  rule; palm + closed fingers = the hand body's pieces (0.000 mm both ways). `pads` = `{finger name: its collision
  folder}` (the whole finger; names unchanged). `open_hand` = `{"collision": <folder: palm_*.stl and <finger>_*.stl, the
  fingers turned about their hinges to the open end of the range>, "angle_rad", "what"}` (L +0.7854, R -0.7854 rad).
  `opening` = the figures measured on the pieces, with `opening.fingertip_by_command` = `{"commands": [0, 0.25, 0.5,
  0.75, 1], "opening_m", "what"}`: the fingertip opening at each command with the fingers at the angle the command
  gives and no load: the smallest distance between a tip pad of one finger and a tip pad of the other, a tip pad being
  a collision piece of the finger that reaches at most 33 mm from the finger's tip toward its hinge (the finger's
  largest distance from its hinge line less the piece's smallest): L 134.1, 103.1, 69.6, 34.8, 0.0 mm; R 134.8, 103.8,
  70.1, 35.0, 0.0 mm; tip pads L inner 1 / outer 1, R inner 2 / outer 3; every other piece reaches at least 44.4 mm.
  The sheets print the five figures on one line holding the words "fingertip opening", in command order and in a row
  (`tests/test_hand.py` recomputes them on the pieces with `tests/fingertip.py`). The catalogue's digest:
  `cdc7fea2679d7f48d95dd571ee02a9cf7c8e07c05287a3af7e5d04102dfc7bbb`. The maker's separate finger meshes are gone. The kit's bytes do not
  change: the kit's hand body keeps the hand's 24 pieces (the compiled kits) or the stock kit's own 238 / 239 (its
  bound to the module's pieces: 7.7 mm, stated by `tests/test_hand.py`).
- PLANT (the description's byte cap follows the kit's): a compiled kit holds at most `kit_files.max_bytes` =
  280,000,000 bytes and `max_files` = 4,800 files (`compile.kit_size_problem`: one byte over the cap is the finding of
  rule `compile`; tested at the cap); the largest kit compiled here is the reference's, 44.2 MB in 3,168 files.
- STATION: the kit's `mount` (`xyz`, `yaw_deg`, `riser_m`) and `base_footprint`, unchanged from the release; the
  design review's install check judges the hands closed and open (`checks02.open_hand_kit`: the catalogue's open hand
  placed by the kit's tool site and the module's tool frame) at the design-review clearance.
- WORKS: section 2; the configuration names the asset `cell_arm_model` (the cell arm's model folder:
  `panda.xml` and its meshes), readable by the parser account by name, in the session's and the verifier's
  configuration; the child limits must admit the review limits (`GATE["child_limits"]`: 14 GB, 2,400 CPU s; a 3,300 s
  wall guard); a verifier's outer address-space cap must admit ten times 14 GB.

## 4. The kit store

`build_store.build(release, stock_kit, plan, out)` writes `out/kit_store/<release sha256>/{kit/, bench_plan.json,
store.json}` and `out/cell/plans/<kit digest>.json`; the key is `build_store.frozen_digest(release)`, the digest the
works compute when they freeze the release as a hand-in (`msworks.freeze.tree_digest`), so gate 02 compares it with
the works' digest of the frozen hand-in. `store.json` is written in a fixed order (every table walked by sorted
names: three builds give equal bytes). The stock kit is the stock kit's own files; its kit.json is the
source kit's own text (its objects in their order, json indent 1, no final newline) with the `ms-kit/1` keys it lacks
appended after its own keys (`stock_kit_text`; the cell builds its model in the order of the kit's objects); its
`standard` names the standard the kit was registered under (`REGISTERED_STANDARD`), the other added keys are a fresh
compile's.
`store.json`: `equal` (bodies, units, joints, mates, targets: every part's design pose in R; pieces equal as geometry;
masses within 1 %), `differences` (named: j7 flange frames, centres, inertias, body frames, exclusions across a joint,
body order), `order` (`order_proof`: the record's keys first in its order, every object in the record's order, the text
up to the record's last brace equal), `added_keys`. `build` refuses a stock kit whose `equal` or `order` is not all
true. `stock_kit(hidden_dir, digest)` -> `(kit dir, store record)` or `(None, None)` (a digest that is not 64 hex digits
is never a path).

## 5. Files

`AGENT_FILES.txt` (the one machine form): plain lines (`requirements/urs.md`, `urs.json`, `design/standard.md`,
`standard.json`, `format.md`, `design/catalogue/`), a `generate` line (the data sheets, `design/catalogue/sheets/`), and
`deliver` lines (the checker with the data it reads and `KIT_FORMAT.md`, to `works/requirements/tools/mskit/` when
stage 01 opens). The checker imports the site's install check from `given/tools/msstation/` (the station package's
own line), found by looking for a `given/tools` folder above itself when `msstation` is not importable. Never given:
`review01.py`, `review02.py`, `gateside.py`, `child_main.py`, `build_store.py`, `oracle_source/`, `tests/`, `README.md`,
this file, `STATE.json`.
