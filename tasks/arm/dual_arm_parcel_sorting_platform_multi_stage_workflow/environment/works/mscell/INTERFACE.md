# mscell interface

## 1. What the cell reads of a kit (`ms-kit/1`)

All frames: the robot frame R (fixed in the base unit). Every body frame is R translated (`T_design_arm` carries a
translation; its rotation is the identity); meshes are in the body frame. SI units.

| key | the cell reads |
|---|---|
| `units` | `{unit: {"bodies", "root", "free"}}`: exactly one unit has `free: false` (the base unit, in the fixture) |
| `loose` | the loose units (each a free body on the bench; its root body has the unit's name) |
| `bodies` | per body: `unit`, `side`, `T_design_arm`, `parent`, `joint` (`name`, `axis`, `range`, `anchor_arm`) for a hinged child, `rotor_of`, `mass_kg`, `com_m`, `inertia_diag`, `inertia_quat`, `visual` (`{material: file}`), `collision` (convex piece files), `disc`, `mark_deg` |
| `mates` | `id`, `kind` (`seat` / `flange`), `carrier`, `part`, `unit`, `side`, `requires`, `co_welds`, `exclude_pair`, `T_part_in_carrier`, `frame_in_carrier`, `frame_in_part`, `insertion_in_carrier`, `joint`, `rotor`, `design_clock_deg`, `weight`; tolerances and bolt pitch are the cell's (`kitdata.CELL_STANDARD["mate"]` written over the kit's) |
| `order` | the build order (each mate at most once; mates it does not list follow in table order: `kitdata.mate_order`); the gate's items `mate.NN` follow it |
| `joints` | `anchor_arm`, `axis_arm`, `range`, `motor`, `hinge` (`frictionloss`, `damping`, `armature`), `side` |
| `bearings` | optional: free plates on bearings |
| `joint_links` | `{joint: [proximal body, distal body]}`: any body of each of the two links the joint's hinge joins (a module's case, a structural body); the bodies the measured joint angle reads |
| `links`, `chains` | optional (every compiled kit holds them): `{link: {"bodies", "parent_joint"}}` and `{arm: [joints from the base]}`; where both are present the joints' order from the base (`kitdata.joint_order`), a joint's sense in the coupling and the exclusion pairs across units are read by links; a kit without them (the stock kit, the tests' block kits) is read by its bodies and units |
| `extra_excludes` | body pairs whose contact is excluded: both bodies of ONE unit; a pair of one rigid link in two units (on a kit with `links`) is loaded and adds no exclusion; any other pair across units is refused |
| `arm_mount` | `frame_above_bench_m` (R's height above the bench with the base unit in the fixture), else `pedestal_top_m` (+ 1 mm) |

The loader (`kitdata.load_kit`) is strict: JSON with finite numbers only (NaN, Infinity and overflowing literals
refused), nesting at most 64 deep, at most `CELL_STANDARD["max_mates"]` = 48 mates with unique ids whose carrier and
part are bodies of the kit, an `order` of the kit's own mates, `extra_excludes` inside one unit or (on a kit with
`links`) one rigid link. A kit that breaks it raises `kitdata.KitError` (at the design review's door to the cell: a
failed item that shows the message through the door's filter, never a fault of the works; see the design package's
`gateutil`). The cell takes contact exclusions from the kit alone: the two bodies of each mate (`exclude_pair`, the
bolted interface) and `extra_excludes` inside one unit.

**The order of the kit's objects is part of the kit.** The cell builds its model in the order of `kit.json`'s tables
(bodies, their collision pieces, mates): two kits equal as tables but written with their keys in another order give
another body and contact order, and so other physics (a long assembly that depends on its last bits can end otherwise:
a privileged program that fastens all 18 mates of an 18-unit kit fastened 17 on the same kit re-written with its keys
sorted). A kit is identified by its
bytes (`benchplan.kit_digest`), never by its parsed tables; whoever re-writes a kit (a store, a shim) keeps its text.

## 2. How a kit travels (release -> kit n -> the cell -> the unit)

1. **The design review's pass** keeps the release (the compiled kit, or the stocked kit, WITH its bench plan) as one
   archive and seals its pointer, in one call:

       from mscell.release import keep_release
       ptr = keep_release(ctx, kit_dir, plan, release_sha256, from_store=<bool>)   # the tree, keep_tree, seal_write
       # then deliver the kit's files from kit_dir (never from the tree)

   Before anything is kept it refuses (`release.ReleaseError`, nothing sealed) a kit folder that holds a file named
   `bench_plan.json` or `bench_plan_report.json` anywhere below it, a kit whose tables do not load (`kitdata.load_kit`;
   a kit without a mate is one), and a plan that does not fit its kit (`validate_plan`: every loose unit a rest, a
   unit quaternion, on the bench of 1.6 x 1.4 m and 5 cm: the rest's origin OR the unit's centre of mass at that rest
   (`kit.json` `com_m`), since a long unit's origin may lie off its pieces; the origin's height within -0.2 to 0.6 m;
   risers and keep-outs well formed); it reads the tree back as the
   cell reads it (`read_release_tree`, the kit's digest and the plan's bytes) before keeping it, and restores the kept
   archive (`ctx.restore_tree`, where the works give it) and reads it back again before the pointer is sealed. Apart
   from these checks it is the same as:

       from mscell.release import write_release_tree, RELEASE_POINTER
       write_release_tree(kit_dir, plan, tree_dir)                       # tree_dir/kit/... + tree_dir/bench_plan.json
       sha = ctx.keep_tree(tree_dir, "kit/release_%d.tar" % ctx.attempt)
       ctx.seal_write(RELEASE_POINTER, {"attempt": ctx.attempt, "release_sha256": <the release's digest>,
                                        "tar": "kit/release_%d.tar" % ctx.attempt, "tar_sha256": sha,
                                        "from_store": <bool>})

   `plan` is the plan the review computed (`kitcheck.check_kit(...)["plan"]`, section 3) or, for a stocked kit, its
   registered plan (`rest`, `risers`, optional `keepouts` and any keys the stock's program reads). **Only the tree
   is read**: an archive with the kit's files at its root (the kit's own folder, with or without `bench_plan.json`
   beside `kit.json`) and a tree whose `kit/` holds a plan are refused (`release.ReleaseError`), because the review
   delivers every file of the kit's folder to the agent and the bench plan never reaches the agent. Deliver from
   `kit_dir`, never from the tree's root. The release tree's digest of the kit is `benchplan.kit_digest(tree_dir/kit)`;
   a plan that names a `kit_sha256` must name that one.
2. **`gate03.on_kit(ctx)`** (a works job when kit n is charged) reads `kit/release.json`, checks the archive's sha256
   and that it restores to a kit the cell loads with a plan that fits it (`gate03.servable`, a few seconds), draws kit
   n's run key (`ctx.draw("cell/run", 8)`) and writes the sealed `kit/kit_<n>.json` (its check of the archive is
   unpacked in a private folder of a random name in `ctx.cache_dir`, else in the stage's state folder, and removed):
   `{"format": "ms-kit-record/1", "n", "release_attempt", "release_sha256", "tar", "tar_sha256", "kit_sha256",
   "from_store", "draws": {"run": "cell/run"}, "run_key_sha256", "made_utc"}`; it delivers `kit-<n>/README.txt`. A missing or
   inconsistent release raises (`release.ReleaseError`: a fault of the works, the kit is void and made again).
3. **The facility** serves the kit of the attempt in progress only: `fctx.seal_read("kit/kit_<a>.json")`, the archive
   it names (sha256 checked), restored into a private work folder in the works' cache (`fctx.cache_dir`; else the
   stage's state folder; never the shared temporary folder), the kit and plan in it (the
   plan checked against the kit: `release.validate_plan`), the run key drawn again and checked against
   `run_key_sha256`. It never computes a plan and never looks at file names.
4. **The unit** (built when stage 03 passes with kit n) finds the kit of n the same way:
   `rec = seal_read("kit/kit_%d.json" % n)`; `release.extract_tar(works_dir/rec["tar"], dest, rec["tar_sha256"])`;
   `kit_dir, plan_path = release.read_release_tree(dest)`.

## 3a. The assembly part of the design review: one entry point

    from mscell.assembly_part import review
    result = review(kit_dir, model_dir, key, *, on_unit=None, plan=None, registered_dir=None, log=None)

- No level: the entry point has one blocking set, rule B10 as built (a `level=` argument is a TypeError). Its verdict
  and refusal lines are, for every kit, those of the old entry points called at their default:
  `benchplan.plan_for_kit(kit_dir, model_dir, key, registered_dir=...)` (a given `plan`: `reach.check_plan` on it as it
  is), then, when a plan stands, `jigcheck.jig_check(kit_dir, model_dir, world=True)` (its world only records the
  robot's state before each mate; the verdict is the same). The test over the kits: `tests/test_assembly_part.py`
  (`old_doors` against `new_door`) and the works' tables of the kits measured.
- Nothing of the old entry points' second level (`level="construct"`: the firm grasp, the seat-and-layout search, the
  drawn layouts) is reached from here (`tests/test_assembly_part.py`: with every function of that level made to raise,
  `review` gives the same result); its code stays only behind `benchplan.plan_for_kit(level="construct")` and
  `reach.check_plan(level="construct")`, whose signatures are kept for their callers.
- `on_unit(row)` is called with each unit's row as soon as the blocking part has judged it.

`result["public"]` (`assembly_part.PUBLIC_KEYS`) is what may be printed:
- `"passed"`: from the blocking set only (a plan stands, no finding, every unit judged and passed);
- `"findings"`: one row per refusal (`FINDING_KEYS`): `{"rule"` (the measuring rule's name: `rest_reach`, `unit_mass`,
  `stable_rest_in_physics`, `bench_space`, `bench_settle`, `mate_reach`, `not_fastened`, `pre_insertion_blocked`,
  `insertion_jams`, ...), `"rule_id"` (B1 to B10, `kitcheck.RULE_IDS`), `"unit"`, `"mate"` (a jig finding's mate, else
  None), `"condition"` (hold | hand | reach | posture | mate | the bench rules' own), `"value"` (ONE line, at most
  `reach.FINDING_TEXT_MAX` = 200 characters, the condition's numbers first; the same line the old entry points give),
  `"numbers"`, `"limit"`}`;
- `"units"`: one row per loose unit in mate order (`UNIT_KEYS`): `{"unit", "judged", "passed", "condition", "value",
  "reason"}` (a unit after the bench plan's first refusal: judged false, its reason);
- `"not_judged"`: [units];
- `"jig"`: {mate: `{"state", "locked", "penetration_mm", "pre_contact_mm", "drift_mm", "drift_deg",
  "earlier_not_fastened"` (the mates before it that were not fastened at their design positions when its insertion
  began), `"end_note"` (of a mate that did not fasten: the other failed tests and the deepest contact at the end of the
  jig's wait, else None)`}`} when a plan stood;
- `"notes"`: one row per loose unit in mate order (`notes.NOTE_KEYS`, below);
- `"cpu_s"`.
Nothing under "public" holds a pose, a rest, a grasp, an approach or a waiting unit's name or place (the content tests
`tests/test_assembly_part.py::walk_public` and `notes.walk_notes`).

`result["hidden"]` (`HIDDEN_KEYS`) stays with the works: `{"plan"` (the bench plan, or None), `"plan_report"`, `"rests"`,
`"world"` (the jig's robot state before each mate), `"cost"`: {"plan_cpu_s", "jig_cpu_s", "blocking_cpu_s",
"notes_cpu_s", "notes_work" {unit: work}, "notes_cut" [units], "notes_ik_ticks", "cpu_s"}}.

**The notes** (`mscell.notes`, `assembly_notes(kit, model_dir, plan, serving, world)`): advice that never refuses and is
never read by the verdict (`tests/test_assembly_part.py`: with every note at its worst the verdict is the same). A row
is about the grasp that serves the unit in the review's plan (`notes.serving_of(plan_report, unit)`: the passing
candidate of the unit's chosen rest, its grasp pose kept hidden as `grasp_T`; with none, the rest's own check is run
again inside the notes' budget). Exactly these keys:

| key | what it is |
|---|---|
| `unit` | the unit |
| `seat_width_mm` | the serving grasp's width |
| `seat_flat` | its two faces are a flat parallel pair by the seat test (`reach.seat_flatness`, `reach.seat_matches`: 3 x 3 ray pairs `seat_ray_across_m` x `seat_ray_along_m` apart, each face within `seat_flat_mm` of its plane, within `seat_face_deg` of square, the widths within `seat_width_spread_mm`) |
| `hold_still_share` | `reach.weight_moment` (rest, place, the turn between) / `reach.moment_limit(width)`: the blocking condition (c)'s own figure |
| `hold_turn_share` | `reach.turn_moment(...)[2]` (the moment the turn brings on) / `reach.turn_hold(width)` (`turn_hold_m`) |
| `weight_friction_share` | m g / (2 x `pad_mu` x `reach.finger_force_N(width)`), no acceleration |
| `hand_room_closed_mm`, `hand_room_open_mm` | the least distance of the hand's parts but the pads to the unit, fingers at the width, and open (`RestReach.open_width`) |
| `place_clearance_mm` | the least distance of the carrying Panda's links (all but its base, hand and pads included) to the robot as the jig left it before the unit's mate (`RestReach.set_world`: the base unit and every unit of both arms fastened before), the bench and the other Panda, at the hand-over (the place when the hand-over is not reached; None when neither is reached in the jig's world: then the play and the retreat are None too) |
| `place_clearance_play_mm` | the least of the same over the four corners of the fixture's play (`fixture_play_m`, `reach.FIXTURE_CORNERS`; `RestReach._scene(shift=)` moves the base unit and the robot with it), each posture solved from the nominal one; None when no corner is reached |
| `retreat_clearance_mm` | the open hand at the hand-over and `retreat_back_m` back along the approach, to the unit, the robot, the bench and the other Panda |
| `cut` | the unit's notes budget (`notes_unit_work`; `RestReach.begin(u, "notes")`) ended the row; its numbers not yet computed are None |

Distances are capped at `notes_room_cap_mm`. A row whose unit has no serving grasp (no plan stood) has every number
None. The work of the notes is counted apart from the blocking part (`RestReach.notes_work`); the blocking part's
search is bounded by construction (`reach.search_bound`: no kit is refused for the checker's own cost).

**The rule text for the standard** is data of this package: `mscell.ruletext.rule_text()` (one block: the blocking
conditions and the notes' meanings, every number a field read from `reach.REACH_LIMITS`, `benchplan.LIMITS` or
`kitdata.CELL_STANDARD` and printed with its key, the notes' keys by their names; no level's name; nothing of
`reach.SEARCH_LIMITS`; `ruletext.write_block(path)` writes it after the line `ruletext.MARK` for a reader of rule files).
The tables: `reach.REACH_LIMITS` holds only keys that the blocking set or the notes read (printed in the design
package's rule B10); the second level's keys are in `reach.SEARCH_LIMITS`; every reader inside the package reads
`reach.LIMITS_ALL` (both, the printed table first).

## 3. The cell's checks of a kit for the design review

All three run in the review's confined child (no hidden data, no keyed draw; the plan's key is the public
`kitcheck.PLAN_KEY`); input: a kit directory and the Panda model folder (`panda.xml`); output: findings with the
rule id of the cell's standard and the measured value.

    from mscell.kitcheck import check_kit, PLAN_KEY, RULE_IDS
    res = check_kit(kit_dir, panda_dir)            # python -m mscell.kitcheck <kit dir> <panda dir> <out.json> [--no-jig]
    res = check_kit(kit_dir, panda_dir, plan=p)    # a given plan (a stock kit's): not planned again, its rests judged
                                                   # by rule B10 as they are (python -m ... --plan <bench plan>)
    res = check_kit(kit_dir, panda_dir, level="construct")   # the construct level (python -m ... --level construct)
    res = {"passed": bool, "findings": [{"rule": "B1".."B10", "check": "<the measuring function's name>",
                                         "unit": u | None, "mate": m | None, "value": <one line>, "numbers"?: {...},
                                         "limit": limit}],
           "plan": <the bench plan the release keeps> | None, "plan_report": {...}, "jig": {"passed", "n_mates",
           "n_locked", "sim_s", "wall_s", "mates"} | None, "cpu_s": {"limits", "plan", "jig"}}

Steps: (1) the kit's tables (`kitdata.load_kit`, `base_unit`; rule B2 / B9) and `benchplan.check_kit_limits(kit)`
(no physics: B1 unit mass, B3 a stable rest, B4 a graspable pair of faces, B8 every mate's face within 0.62 m of its
Panda's shoulder: a flange's face is its mate frame on the carrier, the output disc's face; a seat's face is where its
moved unit bears on its carrier's unit at the design pose, `benchplan.mate_face`, below); (2) `benchplan.plan_for_kit(kit_dir, panda_dir, PLAN_KEY)` (B10 a rest from which a grasp of the
cell's hand gives a hand pose at the unit's place that the Panda of its side reaches with the cell's own kinematics,
B3 rests that stay put in physics, B5 room on the bench, B6 risers, the whole bench settled); (3)
`jigcheck.jig_check(kit_dir, panda_dir)` (B7, every mate of `kitdata.mate_order`). A step runs only when the steps
before it found nothing. The same functions can be called one by one (their own outputs: `plan_for_kit` -> `(plan,
report)`; `jig_check` -> `{"passed", "mates", "findings": [{mate, item, "condition", "text", "numbers", "limit", ...}],
...}`; the words of a failed fastening are the coupling's own tests, `jigcheck.fastening_tests` and
`jigcheck.capture_tests`).

**Every refusal of the cell's rules, at both levels, is one line** (`reach.refusal_line`, at most
`reach.FINDING_TEXT_MAX` = 200 characters, never cut on the kits measured): `{"unit", "mate"?, "rule", "level"?, "value":
"<unit or mate>: <condition>: <that condition's numbers first> ...", "numbers": {the same as a table}, "limit": {the
condition's own limits}}`. No refusal carries a rest, a riser, a grasp pose, an approach direction, the Panda the plan
chose, a list of rests, or a count of layouts that no layout decided (layouts are drawn and counted at the
construct level only, where a failed pick-up says in how many of them it failed; the record level draws none). The
makers: `reach.finding` (record level, conditions hold | hand | reach | posture),
`reach.construct_finding` (construct level, firm grasp | hand | reach | posture), `benchplan.refusal` (B1 mass, B3
collision pieces and stable rest, B4 graspable pair, B8 a mate's reach at its face), `benchplan.settle_refusal` (B3 a rest that
does not settle or does not stay: the figures of the candidate nearest to the limits, never the rests), `benchplan.space_refusal` (B5 room on the bench: the
band searched, the places looked at with the count that each condition dropped, `benchplan.DROPS`, and the units placed
before with their rank, never a place),
`benchplan.settle_in_cell_refusals` (B5 the whole bench settled), `kitcheck._finding` (B7 the jig's findings).

**Rule B8's face of a seat** (`seatface.seat_face(kit, mate, D)`, through `benchplan.mate_face`; `D` the bodies' poses
at the design pose, `cell.design_world`), from the kit alone, with no random draw (bodies and pieces in the kit's list
order): every collision piece is taken as the convex hull of its vertices (its planes the hull's facets; a piece
without volume is skipped and counted); the points are a barycentric lattice on every hull triangle of every piece of
the moved unit's bodies (`mate["unit"]`), its spacing at most `benchplan.SEAT_FACE["lattice_m"]` = 6 mm, each point
weighted by its triangle's area over the triangle's number of points; a point's distance to the carrier's unit (every
body of the unit of `mate["carrier"]`) is the smallest over that unit's pieces of the largest of its signed distances
to the piece's planes; the face is the area-weighted mean of the points within `benchplan.SEAT_FACE["band_m"]` = 3 mm of
max(the smallest distance, 0). When the moved unit or the carrier's unit gives no piece with volume, the face is the
part's frame origin at its design pose (the carrier's frame @ `T_part_in_carrier`). The kit's mate frame of a seat (the
carrier's body frame) does not move; B8 does not read it for a seat. The refusal's text, numbers and limit are those of
every mate (`check_reach`).

**A report of the cell's check has two objects** (`reach.REPORT_OBJECTS`, made by `reach.report(public, hidden, ...)`),
the report of `benchplan.plan_for_kit` and of `reach.check_plan` alike:
- `report["public"]`: what may be printed to the engineer: `{"level", "refused": [refusals], "units": {unit: {"passed":
  bool} (record level) | projection or refusal (construct level)}, "turn": {"above_turn_hold": [units],
  "turn_hold_m"} (record level), "motion" (construct level)}` (a registered plan says so only at the top and in
  "hidden", never in "public");
- `report["hidden"]`: everything else (never leaves the works): `{"units": {unit: {"tried": [every rest tried with its
  drop, its riser, its candidate], "panda", "yaw_deg", "riser", "probability", ...}}, "turn": reach.turn_summary(...),
  "settled_in_cell", "unsettled", "keepouts", "draws", "serves", "cost": {"ik_calls", "ik_ticks", "rays_cpu_s",
  "clearance_cpu_s", "seat_tests"}}`;
- at the top: `"refused"` (= `public["refused"]`), `"kit_sha256"`, `"level"`, `"cpu_s"` (check_plan), `"registered"`.
The design review prints `report["refused"]`'s values whole (and may print `report["public"]`); it never prints
`report["hidden"]`.

**Rule B10** (`reach.py`, its numbers `reach.REACH_LIMITS`, `reach.IK_STARTS`, `reach.POSTURE_STARTS`, `benchplan.LIMITS`;
the procedure in the module's doc and in plain words in the cell's manual). A grasp of a unit's rest counts only when
(c) it holds the unit kept still: the unit's weight moment about the pads' closing line, at the rest, at the place and
on the turn between, is at most `reach.moment_limit(width)` (`moment_margin` x `moment_hold_m` x
`reach.finger_force_N(width)`, the gripper's law at the target width 0: the hold of a moment that is there from the lift
on); (a) the hand's parts other than its pads, its fingers at the grasp's width, are at most `-hand_clear_mm` mm into
the unit (`RestReach.hand_clearance`); the cell's kinematics reach the hand pose at the place from one of the
`ik_starts` starts; (b) with the unit at the hand-over (`RestReach.handover_m`: the capture's reach less
`handover_margin_m`) and at `standoff_m` back along its mate's insertion, the hand and fingers are at most
`-hand_robot_clear_mm` mm into, and the other links of that Panda (its base excepted) at least `arm_clear_mm` from, the
robot built so far (the base unit and the units of the same arm, or of none, mated earlier, at their design poses; the
other arm's units and the other Panda are not in it) and the bench, and its parts but the pads keep (a) against the
unit (`RestReach.posture_clearance`).

**Reported, never judged: the hold under a turn.** `reach.turn_moment(G, mass, com, up_rest, up_place)` -> (the moment
at the rest, the largest on the turn, the largest the turn brings on: the growth beyond the rest's moment in its sense,
or a moment of the other sense); `reach.turn_hold(width)` = `turn_hold_m` x `finger_force_N(width)`;
`reach.turn_figures(...)` -> `{"moment_rest_Nm", "moment_max_Nm", "turn_moment_Nm", "turn_hold_Nm",
"above_turn_hold"}`. A rest that passes gives `check_rest(...)["turn"]` = `{"chosen": figures + "grasp", "best": figures +
"grasp", "is_chosen", "hand_checks" | None}` (the best: of the grasps that pass (c), taken by their turn figure and checked
by (a) in turn, at most `turn_best_hand_checks`, none past the chosen grasp's figure). `reach.turn_summary(turns)` ->
`{"per_unit", "above_turn_hold": [units, the chosen grasp above the hold], "best_above_turn_hold", "turn_hold_m"}`: the
key `"turn"` of `benchplan.plan_for_kit`'s report (the chosen rests) and of `reach.check_plan`'s report. Every
candidate's numbers (and so a refusal's value) carry `turn_moment_Nm` and `turn_hold_Nm`; none of it refuses.

**The search, bounded by construction** (no kit is refused for the checker's own cost): at most `ik_grasps_max` grasps
that pass (c) and (a) go to the kinematics per rest, each from at most `ik_starts` starts, at most `ik_solves_per_start`
solves of at most `ik_ticks` ticks per reached start; the planner tries at most `benchplan.rests_max()` rests of a unit
(`max_candidates` stable rests and `cradle_turns` cradle turns); the first candidate that passes ends the unit's search.
`reach.search_bound(n_pandas)` = the most kinematics ticks of one unit's search. A unit with no passing candidate is
refused by the condition that stopped the candidates that came furthest (`reach.finding`):
`{"unit", "rule": "rest_reach", "level": "record", "value": <one line>, "numbers": {"condition": "hold" | "hand" |
"reach" | "posture", "moment_Nm", "hold_Nm", "width_mm" | "hand_clear_mm", "part" | "miss_mm", "miss_deg", "at" |
"clear_mm", "link", "meets", "margin_mm", "at"}, "limit": {the condition's limits}}` (`at`: "place", "hand-over",
"stand-off"); the candidate itself (its grasp, its Panda, its postures, its turn figures) is in the hidden report.
`reach.RestReach(kit, panda_dir)` holds one kit's models (its own cell model with the units parked 1 m apart and a probe
copy of the cell's hand far below the bench; the grasps of a unit are computed once, by ray pairs on its collision
pieces); `.check_rest(unit, R, riser)` -> `{"ok", "best": {"ok", "panda", "miss_mm", "miss_deg", "width_m", "grasp",
"approach_deg", "moment_Nm", "moment_limit_Nm", "turn_moment_Nm", "turn_hold_Nm", "hand_clear_mm", "place_clear_mm",
"place_link", "place_meets", "handover_mm", "q_place", "standoff_clear_mm", "q_standoff", ...}, "grasps", "tried",
"stage", "counts", "closest", "rank", "turn"?}`; `reach.check_plan(kit_dir, panda_dir, plan)` -> `(findings, report)`
for the rests of a plan as they are. `approach_deg` is reported, not judged. `reach.PAD_RIG`: what the pads were
measured to hold (the rig `tests/pad_rig.py`). A rest that passes B10 stands even when the hull's coarse slab measure
(B4) is above `benchplan.LIMITS["grip_width_max_m"]`.

**The old entry points' second level** (`reach.LEVELS`; `check_kit(..., level=)`, `benchplan.plan_for_kit(..., level=)`,
`reach.check_plan(..., level=)`; the default is `"record"`, rule B10 as above, the one level of the design review's
entry point). `construct` is kept behind those signatures only for their callers; the design review's entry point
never reaches it, and its limits are `reach.SEARCH_LIMITS` (not printed). Its firm-grasp terms were read from a map
whose cases include a turn the arm does not do in place (`tests/inplace.py`): they stand as no measurement, and no
note, text or check of the one level reads them:
- the firm grasp, read from the pad rig's map (`tests/firm_rig.py`; the map and its cases:
  the calibration folder's `firm_map.json`): the seat, `reach.seat_flatness(m, d, groups, unit_geoms, T_unit, G)` (a
  3 x 3 grid of ray pairs `seat_ray_across_m` apart across the closing line and `seat_ray_along_m` along the approach,
  along G's closing axis: `{"pairs", "width_mm", "width_spread_mm", "flat_mm", "face_deg", "mid_mm", "flat"}`, flat when
  all 9 pairs meet the unit, each side within `seat_flat_mm` of its plane, that plane within `seat_face_deg` of square
  to the closing axis, the widths within `seat_width_spread_mm`; `mid_mm` where the middle between the faces lies along
  the closing axis), and two limits, each times `firm_margin`: `reach.firm_hold(width)` = `firm_margin` x
  `firm_moment_hold_m` x `finger_force_N(width)` (the weight times the distance from the centre of mass to the closing
  line) and `reach.firm_weight_limit_N(width, along)` = `firm_margin` x `firm_pad_mu` x `finger_force_N(width)` / ((1 +
  `firm_carry_accel_m_s2` / g) x (1/2 + along / width)) (the weight, the centre of mass `along` from the middle between
  the faces); `reach.firm_shares(G, width, mass, com, mid_m)` -> ({"moment", "weight"}: the share of each limit used,
  distance, along); `reach.firm_figures(G, width_m, mass, com, seat)` -> `{"weight_N", "com_line_mm", "along_mm",
  "moment_Nm", "finger_force_N", "hold_Nm", "allowed_mm", "weight_limit_N", "shares", "term", "flat", "firm"}` (firm:
  flat and every share at most 1); `reach.com_line_m(G, com)`;
- the grasps: FIRST the unit's own seats, `reach.face_seat_grasps(pieces, com, lo, hi)` (`reach.unit_faces`: the
  flat faces of each collision piece; every pair facing away from each other within `seat_face_deg`, `grip_width_min_m`
  to `grip_width_max_m` apart, whose overlap holds the patch `seat_patch_across_m` x `seat_patch_along_m`; at most
  `face_faces_max` faces, `face_pairs_max` pairs (the largest overlap first), `face_places_per_pair` places a pair and
  approach; the same list in any process), then `unit_grasps` and `reach.com_line_grasps(lo, hi, com)` (closing lines of
  the box's axes through the centre of mass, the pads centred on the seat's middle between the faces it meets, `reach.centre_on_seat`), ordered by the largest share of the two limits they use
  (`RestReach.construct_grasps(u)`); the seat test is the judge and must find the grasp's own faces
  (`reach.seat_matches`: its width within `seat_width_spread_mm` of the grasp's, in the gripper's range); at most
  `firm_seats_max` seat tests per unit for the search and `firm_summary_seats` for a refusal's summary, each book
  counted apart (`RestReach.seat(u, G, book)`: a seat past a book's cap is "not tested", never "not flat"; the
  summary names as nearest only a seat the hand can make (closed and open, `hand_seats`), and its text says when its count was cut (`cut`, `untested`)); `reach.construct_rays_bound()` the most ray pairs of one unit;
- the hand: closed on the seat (`RestReach.hand_clearance`) and open (`RestReach.open_width`: the width plus
  `hand_open_side_m` a side, at most `grip_open_m`) at the grasp and `hand_back_m` back along its approach
  (`RestReach.hand_open_unit`), at the pick-up against what the unit lies on and the bench (`RestReach.pickup_hand`), at
  the hand-over and `retreat_back_m` back against the unit placed and the robot (`RestReach.retreat`, condition
  `retreat`);
- per rest (`RestReach.construct_rest(u, R, riser)`, independent of the layout; its stages `reach.CONSTRUCT_STAGES`):
  the grasps from above that are firm and that the hand makes, then the place side of each grasp, judged
  once per grasp whatever the rest (`RestReach.place_side(u, g)`, memo `forget_place()`): the reach at the place, (b) at
  the hand-over, the reach at the stand-off and (b) there, the retreat, then the same with the fixture at the four
  corners of its play (`RestReach.fixture_play`: `fixture_play_m` along x and y, `reach.FIXTURE_CORNERS`, the base unit
  and the robot moved with it, the kinematics started from the nominal posture); at most `construct_grasps_max` serving
  grasps (`{"ok", "serving": [{"g", "pc", "q_place", "firm", "way"}], "stage", "closest", "counts", "grasps", "tried",
  "firm_seen", "budget"}`). THE WORLD of the place side: with `RestReach.set_world(jig_result["world"])` (the entry
  point) the unit's place is its mate's target on the robot as the jig left it before that mate, and the robot built
  so far is the base unit and every unit of both arms fastened before it at the jig's joints, with the bench and the
  other cell arm parked (`RestReach.robot_units`, `_scene`); without it (the old entry points) the design poses and the
  units of the unit's side, as before;
- per placement of the rest on the bench: the layouts `reach.jitter_draws(seed)` (`reach.n_layouts()` of them: the
  turn's ends and its middle without a move, each end of the turn with the shift at the edge of its disc along +x, +y,
  -x and -y (`jitter_corner_dirs`), then `jitter_keyed_draws` draws of the episode's law; the planner's seed:
  `benchplan.construct_draws_for(key, kit_sha256, unit)`), each applied by `reach.drawn_rest(T_rest, centre, draw)`
  (= `layout._planar` about `reach.footprint_centre`); `RestReach.construct_draws(u, rc, T_rest, draws, T_riser, span,
  near)` -> `{"passed", "draws", "serves": [{"grasp", "panda", "draws", "yaw_deg"}], "failed"}`, a draw passing when a
  serving grasp's pick-up passes (`RestReach.rest_pickup(u, cand, T_rest, bench)`: the hand pose at the drawn rest
  reached from one of the starts, the posture as (b) and also clear of the blocks under a unit on a riser (moved with
  it) and of the loose units beside it at their planned rests (`RestReach.posture_clearance(..., bench=)`), the parts
  but the pads as (a));
- the planner (`benchplan._plan_construct`): per unit (largest footprint first) its rests in the planner's order
  (`benchplan.rest_candidates`, `benchplan.rest_order`), at most `construct_placements_max`
  placements each, the unit's room on the bench including the hand open at its serving grasps
  (`RestReach.hand_footprint`); the first rest and placement whose every draw passes is kept, else the unit is refused;
  every refused unit is reported; the plan is returned only if its own check passes (every unit's pick-up in every draw
  with every other unit of the plan at its rest, `plan_check_work` a unit); the hull's width (rule B4) refuses nothing
  at the construct level (`benchplan.check_kit_limits(kit, level=)`). The plan keeps (hidden, never delivered)
  `plan["construct"] = {"level", "draws": {unit: [[yaw_deg, dx_m, dy_m], ...]}, "serves": {unit: [...]}, "motion"}`;
  the report gives `report["public"]["units"]` = {unit: projection | refusal} and `report["hidden"]["units"][u]`
  `"cpu_s"`, `"rests_tried"`;
- a refusal (`reach.construct_finding`): `{"unit", "rule": "rest_reach", "level": "construct", "value": <one line of at
  most reach.FINDING_TEXT_MAX characters, the failed condition's numbers first (reach.finding_text)>, "numbers":
  {"condition": "firm grasp" | "hand" | "posture" | "reach", the condition's numbers ("weight_N", "flat_seats",
  "firm_seats", "term" ("moment" | "weight"), "com_line_mm", "at_width_mm", "allowed_mm", "along_mm", "weight_limit_N",
  "widest_mm", "widest_allows_mm" | "hand_clear_mm", "part" | "clear_mm", "link", "meets", "margin_mm", "at" |
  "miss_mm", "miss_deg", "at"), "draws_failed", "draws" (both None unless the pick-up failed), "motion": "not judged
  yet"}, "limit": <the condition's own limits>}` (`at` is "pick-up", "hand-over", "stand-off" or "place", with "with the
  fixture <n> mm off" when the fixture's play failed it); no rest, no grasp pose, no approach direction. A unit whose
  firm seats exist but none is open to the hand from above where it lies is refused with `firm_seats` > 0. A passing unit's projection (`reach.construct_projection`): `{"unit", "weight_N",
  "com_line_mm", "width_mm", "finger_force_N", "allowed_mm", "draws", "draws_passed", "motion"}`;
- the bound by construction: `reach.construct_search_bound(n_pandas)` (kinematics ticks, the fixture's corners
  included) and `reach.construct_rays_bound()` (ray pairs of the grasps and the seat tests).
The motion of the cell arm with the unit from the rest to the stand-off (the third condition) is not judged yet.

**The diagnostic**: `python -m mscell.reachdiag <kit dir> <panda dir> <bench plan .json | -> <out.json>` (the works'
numeric pins set before the array library loads): B10 on a plan's rests as they are, or a fresh plan of the planner
(`-`, no jig check); out: `{"findings", "units", "turn", "passed", "cpu_s", "wall_s", "vm_peak_mb", "peak_rss_mb",
"numeric_env", "limits", "plan"?}`.

CPU cost of the one entry point (`assembly_part.review`; one thread, the works' numeric pins, nice 10, a 48-thread
machine at a load of about 35; `hidden["cost"]`): the reference's compiled kit (18 loose units, a fresh plan, passes):
the blocking part 476.9 s (the bench plan 253.4 s, the jig of 18 mates 223.4 s), the notes 3.5 s; the reference's kit of
record with its plan given (`check_plan`) 283.3 s (51.1 s, 232.1 s), the notes 3.4 s; the same kit with its plan
registered (used as it is: the plan 0.1 s, the jig 248.0 s) and the notes 55.0 s, because a registered plan carries no
serving grasp and the notes run the rest's grasp check themselves inside their budget (one row of 18 cut); a kit of 24
stepped blocks that passes 120.3 s (51.3 s, 69.0 s), the notes 0.8 s; a kit of 24 blocks in pockets, refused at its
first unit, 44.5 s, the notes 0.2 s; the two-block kit 3.4 s. The notes' work per unit: 3,000 to 9,500 on the
reference's kit with serving grasps, 5,000 to 63,505 with the rest check run in the notes (`notes_unit_work` 60,000;
the budget is read between steps, so a row may end a little past it). A work costs at most about one kinematics tick
(77 us on a kit of blocks, 124 us on the reference's compiled kit at a load of 120 to 170). Address-space caps must be
set well above the peak (MuJoCo reserves its arena).

## 4. Python API

    from mscell import kitdata, benchplan, reach, jigcheck, inspection, kitcheck, release, wire, manual, numenv
    from mscell.cell import KitCell, load_kit, design_world, T_world_arm
    from mscell.episode import CellEpisode, PANDAS, ROBOTS, BENCH_XY, PARK_Q

- `kitdata`: `load_kit(dir)`, `check_tables(kit)`, `base_unit`, `base_root`, `frame_above_bench_m`, `joint_order`,
  `power_hold_table`, `apply_standard`, `mate_order`, `CELL_STANDARD`, `KitError`.
- `KitCell(kit_dir, panda_dir, layout, settle_s, config, panda_q, spec_hook)`; `.tick_one()`, `.body_T(name)`,
  `.live_target(mate)`, `.sm`, `.ctrls`, `.hooks`. A name of the kit that the cell's own scene already holds (the
  simulator's "repeated name" error while the scene is built, its hook included) is raised as `KitError`
  (`cell.scene_name_error`), naming the name and saying that the cell's own scene uses it.
- `coupling.CouplingStateMachine.reading_bodies(joint)`: the two bodies a joint's angle is read from at that moment:
  each side's named body (`joint_links`) where it is rigidly held to that side's own body of the hinge (a fixed parent,
  a fastened mate and its co-welds, the flange fastening now), else that own body (the rotor or its case, by the kit's
  links); `joint_angle` reads them, so the hinge's range and `joint_offset_rad` set at a flange's fastening never read
  a body that still lies loose.
- `CellEpisode(kit_dir, panda_dir, bench_plan, config, privileged, render, log, privileged_program)`: `.reset(seed)`,
  `.handle(method, params)` (every parameter checked by `wire.check_params`), `.finalize()` (mates `fastened` /
  `achieved`, `states` and `sim_time_s` as the inspection saw them, `violations`, budgets used).
  `privileged_program(cell_physics, plan, log)` is what `reference_assemble` runs (registered by the caller).
- `benchplan.plan_for_kit`, `check_kit_limits`, `check_reach`, `mate_face`, `kit_digest`, `LIMITS`, `SEAT_FACE`;
  `seatface.seat_face`, `piece_hull`; `jigcheck.jig_check`,
  `JIG_LIMITS`; `kitcheck.check_kit`.
- `inspection.inspect_run(final, kit)`, `gate_result(inspection, kit, run_info)`, `ITEMS` (`mate.01` .. `mate.48`,
  `safety`, `run`), `RUN_ENDS` (`finish`, `sim_cap`, `session_end`).
- `release`: `keep_release`, `write_release_tree`, `read_release_tree`, `extract_tar`, `validate_plan`, `load_plan`,
  `check_release_pointer`, `strict_loads`, `RELEASE_POINTER`, `kit_record_path(n)`.
- `reach`: `RestReach`, `unit_grasps`, `grasps_in_rest`, `check_plan`, `finding`, `weight_moment`, `turn_moment`,
  `moment_limit`, `turn_hold`, `turn_figures`, `turn_summary`, `search_bound`, `finger_force_N`, `REACH_LIMITS`,
  `IK_STARTS`, `POSTURE_STARTS`, `HAND_BODIES`, `PAD_RIG`, `STAGES`; the construct level: `LEVELS`, `firm_hold`,
  `com_line_m`, `seat_flatness`, `firm_figures`, `com_line_grasps`, `jitter_draws`, `drawn_rest`, `footprint_centre`,
  `construct_finding`, `finding_text`, `construct_projection`, `FINDING_TEXT_MAX`, `construct_search_bound`,
  `construct_rays_bound`, `firm_weight_limit_N`, `firm_shares`, `n_layouts`, `FIXTURE_CORNERS`, `CONSTRUCT_STAGES`; the
  refusals and reports: `refusal_line`, `report`, `REPORT_OBJECTS`; `benchplan.refusal`, `settle_refusal`,
  `space_refusal`, `settle_in_cell_refusals`.
- `reachdiag`: `python -m mscell.reachdiag <kit> <panda> <plan | -> <out.json>`, `diagnose(kit_dir, panda_dir, plan)`.
- `benchplan`: `plan_for_kit`, `check_kit_limits`, `check_reach`, `mate_face`, `stable_rests`, `rests_max()`, `LIMITS`,
  `SEAT_FACE`, `kit_digest`, `unit_mass_props`, `robot_footprint_box`, `PLAN_FORMAT`.
- `assets`: `ARM_MODEL_ASSET` (`"cell_arm_model"`), `ARM_MODEL_DATA` (`{"asset": "cell_arm_model", "path": "."}`: the
  `child_data` item of a works child that runs the cell's planner or jig check), `arm_model_dir()` (inside a works child
  the folder the works' prelude resolved for that asset, else `MSCELL_PANDA_DIR`, else None).

**The asset folder `cell_arm_model`** (for the integration: the works' configuration `assets: {"cell_arm_model":
<folder>}`) holds the cell arm's model as the cell builds it: `panda.xml` (the Panda arm with its hand, the model the
agent is given under `given/assembly/panda/`) and every mesh file it names, below the folder at the relative paths the
model gives (its mesh folder `assets/`: the links', the hand's and the fingers' visual and collision meshes); nothing
else is read. The simulator opens these files itself (by name, below the declared folder), in the design review's
child (the bench planner, B10 and the jig check) and in the facility. The facility takes the same folder from its
hidden configuration's `panda_dir` (default `<hidden_dir>/cell/panda`): configure both to the same files (the works'
facility context of this version gives a facility no asset folder, so the facility cannot read `cell_arm_model`
itself).

**What the facility needs in the works' child environment to render without a display** (the works' `child_env`; the
facility's process renders the cameras): MuJoCo's own renderer on a software GL, `MUJOCO_GL=osmesa` with
`PYOPENGL_PLATFORM=osmesa` and `LD_LIBRARY_PATH` holding the folder of the OSMesa library, or `MUJOCO_GL=egl` on Mesa's
software driver (`__EGL_VENDOR_LIBRARY_FILENAMES` naming Mesa's vendor file, `EGL_PLATFORM=surfaceless`,
`LIBGL_ALWAYS_SOFTWARE=1`, `GALLIUM_DRIVER=llvmpipe`); for the agent's look (`cell.agent_renderer` other than
`mujoco`) the Filament session on Vulkan's software driver: `VK_ICD_FILENAMES` and `VK_DRIVER_FILES` naming the
lavapipe driver file, set before the process starts, and the render assets' folder as the hidden configuration's
`render_dir`. Without them a camera call answers that the frame could not be rendered (it costs no frame); the run
goes on.
- `manual`: `python -m mscell.manual <given dir>` writes `<given dir>/assembly/manual.md` and
  `<given dir>/assembly/api.md` (`manual.DOCS`; every number from `manual.bindings()`).
- `numenv`: `PINS` (the works' list: OpenBLAS's Haswell kernel, a 256 KiB L2 size, the array library's dispatch below
  AVX-512, one thread per pool, two allocator arenas), `pin()` (sets them when the
  array library is not loaded yet), `state()`. The cell's arithmetic depends on the BLAS kernel (the Cartesian
  control's linear solve): measured on the 18-unit kit, 1,500 ticks of Cartesian commands end with other `qpos` bits
  without the kernel pin, the same bits with 8 / 2 threads and the pin. `python -m mscell.kitcheck` and the facility's
  `start` pin before the array library loads; the works set the same for their own processes.

## 5. The works plugin (stage 03)

`mscell.gate03`: `GATE = {"stage": 3, "key": "assembly", "items": ITEMS, "child_entries": []}`, `FACILITY = {"name":
"cell", "stages": [3], "child_entries": [], "methods": wire.PUBLIC_METHODS, "polls": wire.POLLS, "printable_polls":
wire.POLLS}` (the works' declaration of the real regime: neither runs a parser child;
`on_kit` runs in the works' own process because it reads only works-made files, the sealed release pointer and the
archive the design review kept, and the facility reads only those archives and wire calls; `tests/test_declarations.py`
loads both through the works' own declaration check of the real regime),
`on_kit(ctx)` (section 2), `start(fctx)` (the facility). The facility reports the gate of the kit at the end of its
run through `fctx.report(3, attempt, result)`; q = 1.0 on a pass, else 0.0. **The run's beginning**: the agent's
`start` of kit n, once the kit is the record's, the run not begun or ended and the window open, calls
`fctx.run_begin(3, n)` BEFORE anything of the run exists (no draw, layout, episode, state file or sealed run file); a
refusal whose code is one of `wire.RUN_BEGIN_REFUSALS` (`not_on_the_bench`, `release_in_review`, `practice_running`,
`manufacturing`, `window_closed`, `session_over`, `not_open`, `works_fault_closed`) is answered with that code and its
text (`wire.ERRORS`) and builds and charges nothing; any other exception of `run_begin` is a fault of the works (it
propagates). Once `run_begin` was accepted, a failure of `start` before the run runs (the kit's archive, the run key,
the build, the run's sealed record, the layout or compile, the settle) is a fault of the works by the void path below,
with its own reason; kit n's run record is written first, nothing is retried, a second `start` answers `run_over`. The facility's context must offer `run_begin(stage, attempt)` (the works' fifteenth contract); the tests'
double is `tests/releasekit.FakeEnv`. Its object has `handle(method, params)`,
`session_end()` (a run in progress is inspected as it stands and reported) and `close()` (a run still open is
recorded, not inspected).

What the facility reads: the sealed kit record and the release archive (section 2); `<hidden_dir>/cell/config.json`
(optional): `panda_dir` (default `<hidden_dir>/cell/panda`), `render_dir`, `render`, `privileged_program`
(`"module:function"`), `privileged_program_dir` (a folder relative to `hidden_dir` and inside it, put on the path
before the privileged program is imported), `cell` (updates of `episode.DEFAULT_CONFIG`), `budgets` (keys of
`facility.BUDGETS`), `record_interval_s`; `<hidden_dir>/cell/oracle_token.sha256` (optional): the privileged mode's
token digest. All of it is the works' hidden data; nothing the agent sends selects any of it.

What it writes: in the stage's state folder `run.json` (the run's state) and `record.json` (`ms-cell-record/1`:
attempt, kit and release digests, `from_store`, started / ended, end reason, `void`, requests, steps, frames,
simulated time, cell wall time, forbidden calls, privileged, the mates' states, the safety events), atomically; the
sealed `cell/run_<n>.json` at each start (`ms-cell-run/1`: `n`, `privileged`, `kit_sha256`, `release_sha256`,
`from_store`, `started_utc`); the restored kit in a folder the facility makes with a random name in the works' cache
(`<cache_dir>/mscell-*/kit_<n>/`, 0700, outside the record; without a cache the stage's state folder; its path in
`workdir.json`; removed at `close`). `record.json` and the gate's private record carry the process's numeric
environment (`numeric_env`: `numenv.state()` and whether `start` pinned it). The gate's private record
(`acceptance/assembly/<n>.json`) carries `run.privileged` and `run.from_store`.

Limits and ends: the agent's limits are `BUDGETS["sim_cap_s"]` (1,800 s simulated) and
`BUDGETS["camera_budget_frames"]` (900), `max_ticks_per_step` 500. The guard `BUDGETS["wall_guard_s"]` (21,600 s of
the cell's own wall time per run) ends a run as a fault of the works: the run is void, the works are told
(`{"op": "fault", "code": "cell_wall_guard"}` on the facility's channel; counted, the process ends and the works make
a new kit). The same void path (`facility._void`, `run.json` `end_reason` `void:<reason>`) serves every fault of the
works during a kit's run or its start: `facility.VOID_WHY` holds each reason's sentence (the fault's `why`) and
`facility.VOID_CODE` the code the works record (one of their facility codes: `cell_wall_guard`; `facility_instrument`
for a simulation state that failed before any safety event, in the run or in the settle; `facility_state` for a start
that failed after `run_begin`). A simulation state that fails (the state watch of `cell.KitCell(watch_state=True)`, a
run's cell only: after each tick's steps and in the settle, the simulator's flags of a bad position, speed or
acceleration, or a position or speed that is not finite; the run's model has the simulator's automatic reset off)
ends the run at the last good tick, the state of that tick restored and its time the run's: before any safety event
void as above, after one inspected as it stands (`end_reason` `simulation_failed`, the items `safety` and `run` fail,
no stand check). A failed state inside the stand check after a run's end cuts the stand check
(`run.stand_check` = `{"state": "cut", ...}` in the private record) and changes nothing of the end. A facility that
starts again with a run in progress marks it void (`interrupted`) and reports nothing. The facility's entry point
gives the simulator a warning handler that writes its line to the facility's log (`facility.log_simulator_warnings`):
nothing is printed and no simulator log file is written.
`start` is refused with `window_closed` once the works' submit window is over (`status()["submit_window_left_s"]`
<= 0). A kit replaced while its run goes on (`order_kit`) ends the run without a report (`kit_replaced`).

Errors of the cell's own code: once a call's parameters passed `wire.check_params`, an exception of the cell (the
renderer failing included) propagates and the works answer `internal` (counted by the works' rules: three in a row
while a kit is on the bench void it, twice free per stage, then charged). A camera frame is charged only when it was
rendered. `tests/test_adversary.py` drives a double of the facility (`tests/cell_adversary03.py`: the real cell behind
a handler that raises or ends its process on chosen requests) through sequences before a run, inside a run and around
`finish`, and checks the works' bounds (no closed chain, at most two void kits, the third fault charged, nothing
counted while no kit is on the bench, no task error in the verdict).

Test hooks: none on the product path. The cell reads no context attribute that replaces a sealed archive, a kit
record or a check; its configuration is the works' hidden `cell/config.json`. The tests' doubles (`tests/
cell_release02.py`, `tests/cell_adversary03.py`, `tests/cell_short0N.py`) are modules of the tests, loaded only by the
tests' own service configurations.

## 5b. The practice facility (stage 03, `practice.sock`)

`mscell.practice`: `FACILITY = {"name": "practice", "stages": [3], "child_entries": [], "methods":
wire.PRACTICE_METHODS, "polls": wire.POLLS, "printable_polls": wire.POLLS}`, `start(fctx)`, `PracticeFacility`,
`PracticeEnv` (the adapter over the works' facility context). The works' configuration names the module for the
facility `practice` (its socket `practice.sock`), beside the graded `cell` of `mscell.gate03`.

What it asks of the works' context: `practice_begin(detail=None)` (-> `n`, `release_sha256`, `limits`: `sim_s`,
`frames`), `practice_end(n, end, sim_time_s, frames, **counts)` (-> `end`, `over_cap`, `refunded`), `draw_keyed(
"cell/practice", ["run", n], 8)` (the run's seed: the only purpose it draws), `seal_read("kit/release.json")` (the release
pointer the design review sealed), `works_dir` (the kept archives), `cache_dir` (its private restore folder),
`state_dir("assembly")`, `hidden_dir` (`cell/config.json` and the Panda model, read as the graded cell reads them,
without the reference chain's token or program). Never `report`, `run_begin`, `seal_write` or `fault`.

A run: `start` -> `practice_begin` first (a refusal, one of `wire.PRACTICE_BEGIN_REFUSALS`, builds nothing and is
answered with its code and `wire.PRACTICE_ERRORS`' text); then the pointer, the archive restored (its release digest
must equal the one `practice_begin` returned, else the run ends `works_fault`, refunded), `facility.build_episode` with
the graded budgets capped by the run's limits, `episode.CellEpisode.reset(seed)`. The calls are the graded cell's
(`wire.PRACTICE_PARAMS`: the same parameters, `start` takes none) and `inspect()` (the state report during a run, the
end report after it, until the next run begins). Ends (`practice.ENDS`): `finish`, `budget` (the run's simulated time
spent), `session_end`, `stopped` (the works stop the facility while a run is open), `works_fault` (its wall guard, a
release it cannot restore, a build that failed, a simulation state that failed, a report that could not be built:
refunded); each given once through `practice_end`, the simulated time floored to whole ticks and clamped to the run's
limit. Never `safety` (no safety event ends a run), `abandoned` or `over_cap`. An end the works do not take: after the
refusal `no_practice_run` (`practice.NO_RUN_REFUSALS`: the works hold no such run, they ended it themselves) the run
closes as given; after any other refusal or a failed call the cell calls `practice_end` once more for the run with
`works_fault`, 0.0 s and 0 frames and answers `works_fault`; if that call fails too (other than `no_practice_run`) the
practice facility writes one line to its log and ends its process (`PracticeEnv.exit_process`; the works then end the
run refunded as `facility_died` and start the facility again). The works' stop (`close`) never ends the process.

The report (`practice.REPORT_KEYS`): `run`, `n`, `end`, `refunded`, `would_pass` (during a run the inspection's verdict
on the run as it stands: every mate fastened at its design position and no safety event; at an end that verdict
after finish, budget and session_end, false after the others), `sim_time_s`,
`frames`, `mates` (per mate `MATE_KEYS`: `mate`, `state` of `MATE_STATES` = `waiting`, `open`, `engaged`, `fastened`,
`fastened_off_position`, and the simulated times it became open, engaged, fastened), `safety_events`, `units_lost`,
`units_dropped`; lists cut at `LIST_MAX` (64), texts at `TEXT_MAX` (200). Nothing of a pose, a rest, a grasp, a
distance, an error's size or an angle. The works' filter (`facility_host.practice_report`) applies to `inspect` and
`finish` only; a refusal passes unread.

What it writes: `state_dir("assembly")/practice.json` (the open run's number and the last end report) and
`workdir.json`; the restored release under `cache_dir` in a private folder (0700; one folder a release archive, used
again by that release's runs, removed at `close`). Nothing in the graded cell's names, no sealed file. Measured costs: README.md, "The cameras".

## 6. The wire of `cell.sock`

The agent's calls, their parameters and ranges, results and error codes: `wire.PARAMS`, `wire.ERRORS` (the practice
cell's: `wire.PRACTICE_PARAMS`, `wire.PRACTICE_ERRORS`), printed in `given/assembly/api.md` (`python -m mscell.manual
<given dir>`). Error details are fixed texts that name the public parameters only. The polls `wire.POLLS` (`status`,
`ping`, `describe`, `help`) answer on both sockets and are never counted, `describe` while a run is open (without one:
`facility.NO_RUN` and `practice.NO_RUN`, `not_started` before a run, `run_over` after its end; on the graded cell
`not_started` again once the ended run's kit is no longer the kit in progress); `status` gives a run's `state` of
`facility.RUN_STATES` (`none`, `started`, `running`, `ended`) or `practice.RUN_STATES` (`none`, `running`, `ended`); `ping` -> `{"ok": true, "facility": <name>}`, `help` -> the facility's name, calls, polls and the two
documents. `set_control(robot, mode=None, stiffness_scale=None)`: an absent setting keeps the robot's current one.
`inspect` on `cell.sock` answers `graded_run` (not counted).
The works' own: `start(oracle_token=...)` (a token whose sha256 equals the hidden digest starts the run privileged:
the nominal plan without jitter when `cell.oracle_nominal_layout` is true, and the calls `get_state_privileged`
(every loose unit's pose, every mate's state, live target and insertion direction in the world, the fixture's drawn
offset), `describe_privileged`,
`reference_assemble` (the registered program)). Neither the parameter nor these calls appear in the agent's documents
or client.
