# mskit: catalogue, build standard, design format, compiler, gates 01 and 02, the kit store

The works' side of the first two stages of the dual-arm platform workflow:

- `catalogue/`: the bought modules (six joint-module editions with their makers' designations and published
  figures, the drive's speed-torque envelope and protection settings, two gripper parts with their fingers and the
  palm's own collision pieces), their meshes in module frames, convex collision pieces, `sheets.py` (data sheets).
- `standard.json` / `standard.md`: the build standard (topology, frames, names, materials and walls, hardware, files
  and the compiled kit's cap, units, mates, exclusions, derived physics, collision pieces and their cover rule,
  interference and the gap at park, joints, installation at the site, structure, the BOM, the reviews' own limits,
  assembly by the cell: rules B1 to B10, what the assembly part of the review shows and what it does not, the
  form of the assembly notes where the cell gives notes, the cap of a kit's loose units, what the engineer's checker
  has). `standard.md` is generated.
- `urs.json` / `urs.md`: the station's requirement specification (its rated duty, the derivations, 22 tool poses on an
  envelope of round heights) and the acceptance procedure (`sizing.py`). `urs.md` is generated.
- `design.py` (`ms-design/1`), `compile.py` (release -> kit, deterministic, every kit mesh in canonical form; the solid-modelling
  library's worker pool held to one thread wherever its first call is made, `compile.solid_library`),
  `kitschema.py` (the kit format), `geometry.py` (strict mesh reading, STEP in its own unit, sealed cavities,
  canonical STL, measurements, the cover measure).
- `requirements_review.py`, `design_review.py`: the two reviews (what the works' child runs and the checker runs);
  `handin01.py`, `checks02.py`, `structure.py`, `robotmodel.py`: their rules (among them rule B2, the base unit's rigidity,
  the arms' serial chains and the cap of loose units: `checks02.check_fixed_unit`, `check_base_unit`, `check_chain`,
  `check_loose_cap`, no simulator needed; the four rules on the solids as material, one piece, a module's mount, a seat's contact and the narrowest section: `check_one_piece`, `check_module_mount`, `check_seat_contact`, `check_neck`, measured in `structure.py`, no simulator needed either). `child_main.py`: the confined child's
  entry (one thread, the works' limits only: a CPU end or a refused allocation ends the program; every other
  agent-caused fault a finding, a works-side failure `works_error`). `cellrules.py`: the cell's blocking conditions,
  one set for every release (the door to the cell, the asset `cell_arm_model`, the bench-plan key, a refusal printed
  by its fixed keys, the assembly notes by their fixed keys, rule B10's generation from the cell's package; works
  only, never delivered). `gateutil.py`: rules, strict JSON, the answer check. `review01.py`, `review02.py`: the works' gate
  plugins; `gateside.py`: their works-side helpers (one child call under the published limits, the works' outcome, the
  regime of a session or a verifier context, the BOM seal, the input, the works' digest of the frozen hand-in, the
  review's public report `review_report.json`).
- `check_design.py`: the engineer's checker (the same reviews, without the three rules the assembly cell judges; it
  sets the gates' numeric pins itself before any numeric import).
  `AGENT_FILES.txt`: what the engineer receives (given and delivered). `FORMATS.md`: the format note; `KIT_FORMAT.md`:
  the kit's keys (delivered with the checker).
- `build_store.py`: the kit store (stock kits by the works' digest of the release as a frozen hand-in, the proof that
  a stock kit is the kit of its release in the source kit's own order, part by part; the record in a fixed order).
  Gate 02 takes a stock kit only for the works' own digest of the frozen hand-in, never for a digest the child
  reports. `oracle_source/`: the reference platform's release derived from its kit (works
  side only).

Interfaces: `INTERFACE.md`.

## Tests

    cd pkg && PYTHONDONTWRITEBYTECODE=1 OPENBLAS_CORETYPE=Haswell OPENBLAS_L2_SIZE=256 OPENBLAS_NUM_THREADS=1 \
        python -B -m pytest -q -p no:cacheprovider mskit/tests

- `test_limits.py`, `test_gates.py`: both gates as the works run them (`tests/limitctx.py`: the works' confined-child
  launcher, the works' outcome and second run, archives, the development regime): 21 malformed or non-finite
  releases and 16 hand-ins give findings; the works' outcome decides (killed -> a fault of the works; a crash twice ->
  `review.limits`; no answer -> a fault).
- `test_review_soundness.py`: an error raised at chosen points inside every measuring helper and inside the library
  calls it makes (the shells' graph engine, the face adjacency, the ray kernel, the voxel filler, the distance
  transform's kernel, the hull library) leaves it (ten times);
  the cover distance is the package's own exact distance; a CPU end and a memory end inside a helper arrive as the
  works' `limit` (twice) through the works' launcher and prelude; the published limits are the standard's; a STEP solid in either unit;
  a sealed hollow beam; a works-side failure and an unreadable cell model folder are the works'; the BOM rule fails
  closed; digests as paths are hex; development switches refused in the real regime; the cover rule both ways.
- `test_verify_context.py`: both recomputes through the works' real verifier context on a kept pass and failure
  (gate 02's pass with `MSKIT_SLOW`). `test_declarations.py`: both gates through the works' real-regime declaration
  check, with the asset `cell_arm_model` configured (and refused without it). `test_hand.py`: the catalogue's hand
  (palm + fingers = the hand body; fingers against their masses and hinges; looks on the pieces; the open hand; the
  printed opening; the sheets' one line of fingertip openings by command, its five figures recomputed on the pieces
  by the tip-pad rule (`tests/fingertip.py`); the stock kit's stated bound with `MSKIT_STOCK_KIT`). `test_open_hand_rule.py`: the install
  check and the park gap with the hands open. `test_catalogue_standard.py`: rule B10 bound to the cell's package (its
  guards, its tables, the text the package exports), the generator's refusals, the notes' keys the cell's own list
  (bound in B10; no other name), each note key's meaning printed once and only where the cell gives notes, the
  standard's words on what the assembly part shows; the kit's byte cap at the cap. `test_cell_figures.py`: every
  number of the cell the standard prints is a field of the cell's printed tables or bound to the cell's constant it
  comes from; the derived figures; the standard's own figures equal the cell's; R's height and a bearing's range; the
  retired wording gone. `test_loose_cap.py`: the cap of loose units is the cell's printed cap and printed with its item;
  a kit at the cap passes and one unit more is refused by exactly `units.loose_cap` (the test design's structure; the
  reference's compiled kit with `MSKIT_FRESH_KIT`). `test_kit_format.py`: `KIT_FORMAT.md` names every key of the
  reference's compiled kit (`MSKIT_FRESH_KIT`) and of the test design's (`MSKIT_FIXTURE_KIT`, or compiled with
  `MSKIT_SLOW`) and no key that neither has; its files and their frames; it is no part of a kit. `test_cell_door.py`: no level anywhere, the door by the entry
  point's signature, a refusal printed whole by its fixed keys, many refusals never cut, the notes by their fixed keys
  through a double of the entry point, a note at its worst never changes a verdict, the cell's own refusal forms carry
  nothing of a plan. `test_release_not_judged.py`: an ordinary exception the cell's code (its assembly part, its bench
  planner, its jig check) or the site's installation check raises while it judges a release is the rule's failed item
  (`cell.rest_reach`, `cell.bench_space`, `cell.jig`, `install.mount`) that says the release could not be judged, the
  cell's `KitError` shown with its message through the filter and any other exception by its type name; an ImportError
  or OSError inside the call, a refused allocation, the unreadable model folder and a refused result stay the works';
  an OSError whose errno is ENOMEM leaves the program as a refused allocation at each door and inside `works_call`;
  `works_call` is left in cellrules.py and checks02.py for the site's public sheet only (shown on a copy with one put
  back); a kit body named as a body of the cell's own scene is the assembly part's failed item with the cell's message
  (the real door, `MSCELL_PANDA_DIR`); with `MSKIT_SLOW` the test design reviewed in full with an assembly part that
  raises. `test_bodies_on_bearings_and_hanging_links.py`: `topology.chain` refuses a body on a bearing that no mate's
  co-welds name and a link that hangs on no joint (the reference's cases: the plate's co-weld removed, with and
  without the seat it carries moved; two plates co-welded only to each other; the compiler's own structure); with
  `MSKIT_SLOW` the cases compiled and reviewed (the review's item and the checker's the same) and the plant's reader
  (beside the design package in the run tree) refusing exactly the compiled kits whose chain fails, among the
  reference, the test design, the joint forms and the cases. `test_works_own_names.py`: a body name of the works' own
  models (`design.WORKS_BODY_NAMES`, `design.WORKS_BODY_NAME_CLASSES`) is refused by `release.names`, by the review
  and by the checker; the test design's and the reference's names pass. `test_review_on_joint_forms.py`
  (`MSKIT_SLOW`, `MSCELL_PANDA_DIR`; the reference's form with `MSKIT_REFERENCE_RELEASE`): the review of the releases of
  `tests/jointforms.py` (a joint's proximal body named as its module's case; the reference's second joints named by their
  seated case; joint 1's module on a new unit seated on the base) gives every item's id and verdict of the design each
  was made from (the last: every rule both reviews hold, its seat's own contact item passed, and the cell's refusal
  of its two seats by reach). `test_kit_files.py`: a link anywhere in a child's kit (kit.json and links.json too) or a linked
  plan is a fault of the works. `test_base_unit.py`: the base unit is rigid and each arm is one serial chain: the printed
  sentences (topology, rule B2, standard.md) against the judged items; a hinge body, a body on an output flange, a
  bearing plate (refused; without its co-weld its arm's chain fails too) and a body on it, every joint inside the base unit, a second joint on the base link, a joint whose
  bodies are not its hinge's links (the compiler's own structure, no mesh read; the reference with
  `MSKIT_REFERENCE_RELEASE`); with `MSKIT_SLOW` that structure equals the compiled kit's and the checker refuses a hinge
  body in the base unit, and the reference with a bearing plate on its base is refused by exactly `units.base_rigid` by
  the checker and at gate 02 (the cell not run, no fault of the works; also `MSKIT_REFERENCE_HANDIN01`,
  `MSCELL_PANDA_DIR`). `test_moving_bodies_have_mass.py`: no body that a joint, a bearing or the cell moves has mass 0
  in the compiled kits (the reference's, the test design's, the second fixture's; the compile test and the second
  fixture's gate test check theirs too). `test_selftest_loading.py`: the boot self-test of both entries through the works'
  prelude loads every catalogue module model and the cell arm's model. `test_numeric_pins.py`: the works' numeric pins
  read inside a review child the works' launcher started; the checker's pins equal the works'; the checker in a hostile
  environment on two hand-ins at the torque limit gives gate 01's verdict and texts; the solid-modelling library's pool
  is one thread in a process that compiles, whether its first call is made on the main thread or in another thread
  (and the process keeps its processors).
- `test_works_limits.py` (`MSWORKS_TEST_TMP`): through the works' own service, a CPU end and a memory end inside a
  measuring helper of the requirements review (tests/limit_gate.py, tests/limit_child.py: small published limits) are
  the works' limits, run twice, recorded on the gate line (`child_limit`) and not re-computed by the verifier.
- `test_agent_files.py`: the manifest's one form; gate 01's `on_open` delivers its `deliver` lines; the checker runs
  from a home folder holding only the given and delivered files; the payload says "pivot"; the hygiene scan when the
  development tool is beside the package.
- `test_store.py` (set `MSKIT_REFERENCE_RELEASE`, `MSKIT_STOCK_KIT`, `MSKIT_KIT_PLAN`, optionally `MSKIT_FRESH_KIT`):
  the stock kit is the kit of its release, in the record's order, file by file; the record's bytes equal in two other
  processes under other hash seeds; the store key is the works' digest, and a context without it is a fault of the works
  before any child runs; with `MSKIT_SLOW`, `MSCELL_PANDA_DIR` and `MSKIT_REFERENCE_HANDIN01` gate
  02 delivers it and keeps its release tree with the registered plan, and a child that reviews the fixture and reports
  the reference's digest gets no stock kit and no registered plan.
- `test_works_release.py` (`MSKIT_SLOW`, `MSCELL_PANDA_DIR`, `MSWORKS_TEST_TMP`; for the stock kit also
  `MSKIT_REFERENCE_RELEASE`, `MSKIT_REFERENCE_HANDIN01`, `MSKIT_STORE_HIDDEN`): gates 01 and 02 and the cell's gate 03
  inside the works' development service (the asset `cell_arm_model` configured): the release pointer sealed,
  `kit/kit_1.json` sealed by the cell's `on_kit`, stage 03 open, no plan delivered (by name and by content); then the
  works' verifier on the record: gates 01 and 02 re-computed, equal to the ledger; the boot log's self-test loads; the
  pointer's digest is the ledger's. The works' harness is imported by name (`msworks.testing.harness`). `MSCELL_PANDA_DIR` is only the
  tests' way to name the model folder they configure as the asset; an outer `prlimit --as` must admit 140 GB (the
  verifier's ten times).
- `test_refusal_content.py` (`MSKIT_SLOW`, `MSCELL_PANDA_DIR`): two refused releases (the bench planner's B8, the
  jig's B7): the works' own reply, the ledger's line and the delivered texts hold nothing of the cell's hidden report
  of the same kit (its plan search's, and the report of its one entry point of the assembly part where the cell offers
  it). `test_second_fixture.py` (`MSKIT_SLOW`, `MSKIT_SECOND_FIXTURE_RELEASE`, `..._HANDIN01`): a design
  of another generator passes gates 01 and 02, the four rules on its solids with their figures; with `MSKIT_SECOND_FIXTURE_LOOSE_ELBOWS_RELEASE` and `..._HANDIN01`, a design of that generator whose elbow modules lie 0.88 mm from every made solid of their link is refused at gate 02 by `structure.module_mount` alone, on exactly its two elbow cases.
- `test_solids_as_material.py`: the four rules among gate 02's rules and not in the list the cell's rules wait for; every new item id maps to its rule alone whatever the names; no item id the review gave before changes its rule (`tests/data/item_rule_map.json`); the standard's numbers and texts (the contact band is the pad's); each rule on small kits built in the test; the minimum cut on blocks of cells; the cap on the narrowest section's cells on both sides (blocks of 12 triangles and blocks with their faces split); the narrowest section's branches on small arms: two bodies that clamp one layer (its area, its plane, a layer that carries the loads and one too small for them), more than two module bodies on a link, a measurement that raises (the link's item and `structure.all.neck`), and a module case on a link without a made structural solid (0 mm^2). `test_fill_steps.py`: the review's fillers (`structure.Voxels`, `geometry.solid_grid`) take up to `geometry.VOXEL_SUBDIVISION_STEPS` rounds of the voxeliser's edge bisection: solids of long triangles (blocks of 12 triangles, a tube and a round bar of few sides, a square tube) filled at the stations' pitch with cells that are the solid's; on solids the library's default fills, the same cells; a link that is one block of 12 triangles judged by the stations and the narrowest section as the same link with split faces is, a thick block that passes and a thin one that fails the narrowest section with its figures (about 4 CPU minutes). `test_surface_cells_in_chunks.py`: the package's one voxeliser, `geometry.surface_voxel_grid` (the library's edge bisection run on chunks of faces, at most `geometry.VOXEL_CHUNK_FACES` estimated faces a chunk): its filled grid is the library's (matrix, translation, points) on blocks, an icosphere, a round bar and tube of 32 sides, a plate, a solid smaller than the pitch, one face over the chunk constant, a vertex that no face names, vertices without a face and faces without area, also with the chunk constant patched so small that every face is a chunk; a face that needs more rounds raises in the helper, the three fillers and the library alike; a mesh without a vertex raises; with `MSKIT_SLOW`, round tubes of 126 and 64 sides and a hollow rounded section of long slender facets filled by the stations' filler and the pieces' grid in a fresh interpreter under the design review's address-space limit (peak under 8 GB; about 6 minutes); no use of the library's voxeliser in the package's source outside the helper. `test_inside_test_second_look.py`: the library's inside test with one fixed second look (`geometry.fixed_second_look`, `geometry.points_inside`): on a sealed hollow solid whose cavity meets the grid's cell centres (the library's own test draws a direction there), the inside test, the stations' filler, the pieces' grid and the contact measure give the same answer twice and put the library's shared generator back; no call of `contains`, `contains_points` or `signed_distance` in the package's source outside the helper; with `MSKIT_SLOW`, the design with a sealed hollow tube judged in two fresh processes, bit for bit. `test_material_rules_on_designs.py` (`MSKIT_SLOW`: each design is compiled and judged, about 16 minutes for the ten on the test design): the test design with one thing changed (air in the tube, a slit, loose plates, a thread, a module in the air, a bowed upper arm, a spine with plates: refused by exactly the named rules; 3 % short and a sealed hollow tube: passed) and unchanged; with `MSKIT_REFERENCE_RELEASE` as well the reference (passed, with its figures; `MSKIT_FRESH_KIT` when set), its upper arm cut through and its elbow cover drawn out of its seat (refused), and one kit judged twice in fresh processes, bit for bit.
- `MSKIT_SLOW=1` adds the tests that compile and review designs (minutes). The mutant sets (one change per rule, each
  must fail exactly its rule, run through the limited child): `MSCELL_PANDA_DIR=<panda> python -m mskit.tests.mutants
  <work dir> --jobs 3` (gate 02, with the cover rule's both directions) and `python -m mskit.tests.mutants01 <work dir>`
  (gate 01).

Test data (`tests/data/`): `yaw6_release` + `yaw6_handin01` (a six-joint design that passes gates 01 and 02 against
the station's own specification and the whole standard), `boxy6_release` + `boxy6_handin01` (a plain design for the
malformed-input family; it does not meet the station's pose list), `urs_fixture.json` (a specification of poses
the plain design takes), `yaw6_handin01_torque_at_limit` / `yaw6_handin01_torque_over_limit` (the six-joint hand-in
with its link masses scaled to either side of the torque limit).
