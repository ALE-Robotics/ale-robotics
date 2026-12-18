# grocery_shelf_restocking: maintainers' notes for version 2 (verify side; never shown to the agent)

Version 2 (`NOTICE.md`, v10) takes the grader's simulator, its renderer, the credit code, the generators, the
practice units and the practice grader out of the agent's home. The agent gets the equipment sheets
(`environment/setup/payload/task_card.md`), the three commissioning bays' measured values (`bench_bays.json`) and a
commissioning service with three development bays (`environment/commission_service/`). The grader, the hidden set
and the anchor are those of v9: no frozen file of `review/select_set.py` changed when version 2 was built. (What
changed in frozen files since, without a new draw, is in `hidden/episode_selection.json`, `frozen_notes`.)

## 1. The development bays and episodes (`review/dev_units.py`, record `hidden/dev_units.json`)

The rule is the tool's docstring, committed before the key was drawn (key from `os.urandom(32)`, drawn
2026-11-29T05:31:28Z). Round 0 passed: no round was skipped by the coverage or the separation rule; the chosen
candidates are 0, 25 and 28 of sixty. The three bays: d0 tall box / box / can (lane spacing 0.1239 m, depth
0.2631 m, top board 1.3273 m), d1 tall box / tall box / bottle (0.1254, 0.2533, 1.4572), d2 box / box / can
(0.1193, 0.2765, 1.3123). Admission (rule 6), the reference once over the wire per candidate: 6 of the first 8
on each bay; then to 24 admitted, d0 after 27 candidates, d1 after 32, d2 after 28 (87 runs, 72 admitted, 15
lost: three at 0.9, the kept part only; twelve at 0, a lane lost). The record keeps every run (credit, parts,
steps, the end's reason, the online plan's moves).

## 2. The window

Rule 7 of `review/dev_units.py`, on the reference's runs of development episodes 0-7 of the three bays (24
runs): S = 7433 steps (d2's episode 0), W1 = 6 x (S + 300) = 46,398; m = 337.6 steps a move, W2 = 20 x (3 x (m +
150) + 300) = 35,259; W = the next multiple of 9000 = **54,000** (`bench.json` `window_steps`). That is 6.98 whole
runs at the reference's pace on the slowest of those 24 episodes (staging included), 8.1 at its slowest kept
scored episode (6,333 steps). The rule gives 45,000 for S up to 7,200.

## 3. The sheets' audit (S1): every constant of the simulator files, and every constant the saved programs took

Verdicts: **stated** (the sentence is in `task_card.md` or `instruction.md`), **visible** (in the observation a bench
or a graded run gives), **not the role's** (the solver, the generators' internals, the credit code, a choice of the
reference's own, or a file of another task that this cell does not use), with the reason.

| file | constants | verdict |
|---|---|---|
| `box_transport_env.py` | `SUBSTEPS` 50, `TIMESTEP` 0.002 (10 Hz control) | stated: "Control runs at 10 Hz"; the physics step is the solver's |
| | `MAX_DPOS` 0.03, `MAX_DROT` 0.2 | stated (instruction: action shapes; sheets: Cartesian step) |
| | `MAX_ARM_SPEED` 8, `MAX_OBJECT_SPEED` 10 | stated (instruction: an unstable simulation) |
| | `WRENCH_NOISE` 0.3, `RGB_NOISE` 2 | stated (instruction: observation; sheets: the wrist sensor, the cameras' noise as a standard deviation) |
| | `HOME_Q` | stated (sheets: the start posture) |
| | `IMPRATIO`, `NOSLIP_ITERATIONS`, `STIFF_NOSLIP_ITERATIONS`, `STIFF_ARENA_BYTES`, `VISUAL_MASS` | not the role's: solver settings and model bookkeeping (the drawn-only geoms carry no mass and meet nothing: sheets, "the date label and the print have no thickness") |
| | `STIFF_TORSION` 0.003 m with condim 4 on the pads and the products | stated as what a hand meets: the sheets' friction line gives the pads-on-product pair, 2.0 sliding and 3 mm torsional (the compiled model's pair as MuJoCo combines it, the larger of each coefficient; measured in the task image on a development bay) |
| | `_osc_torque`: kp 400, ko 200, critically damped; null-space pull 5 / 6; joint damping 0.5; a brake of 30 N m s/rad above 1.5 rad/s; the operational-space inertia's regulariser 1e-2 | stated in words with the gains a control engineer needs (400 s^-2, 200 s^-2, critically damped, a weak null-space pull, a brake above 1.5 rad/s); the null-space, damping and brake gains and the regulariser are the controller's internals |
| | `TABLE_*`, `CONTAINER_XY`, `ITEM_XY`, `TARGET_XY`, `JITTER`, `MIN_LIFT` ... `LOADED_STEPS`, `CAMERAS`, `CAMERA_NAMES` | not the role's: the box-transport task's own; this cell does not use them |
| | `WRIST` (75 deg, 256 x 192) | stated (sheets: the cameras) |
| `shelf_ctl.py` | the lift's PD on the set point plus the joint's gravity load; the target riding with the base; the step's clipping; `gt = 0.04 (1 - grip) / 2` per finger | stated (sheets: "a stiff position drive", "rides with the base", the clipping, the gripper's -1 / +1) |
| | `GRIP_DEPTH` 0.022, `LIFT` 0.028, `servo`, `hold`, `grasped` | not the role's: the reference's scripted helpers |
| `shelf_env.py` | `TORQUE_NOISE` 0.03, `CATALOG_PX` 128, `intrinsics`, `cam_pose` (OpenCV convention), `perturbed_observation` | stated (instruction: observation, probes; sheets: intrinsics) |
| `shelf_sim.py` | `LIFT_RANGE`, `LIFT_STEP`, `BOARD_T`, `LIP_H`, `LIP_T`, `UPRIGHT_T`, `BACK_T`; the plinth, the top cover, the solid neighbours | stated (sheets: the robot, the bay; instruction: the aisle) |
| | `LIFT_KP`, `LIFT_KD` | stated in words ("a stiff position drive") |
| | `BASE_Z` 0.60 (the pedestal without the lift), `BAY_RGBA`, `LIP_RGBA`, the simulator's own light | not the role's: unused with the lift, or the simulator's own colours (the cameras are drawn by the renderer) |
| | the gripper mounted on `right_hand` at its origin, turned as the gripper's file turns it (-90 deg about z); robosuite's Panda files | stated (sheets: the robot; the turn added by S2) |
| | `add_product`: a box or a plain cylinder of the SKU's size; sliding friction 0.6 (boards, lips, back, cart, tote, floor, neighbours 1.0; pads 2.0) | stated (sheets: what a hand meets; the friction line: product on product 0.6, product on the fixture 1.0, pads on a product 2.0) |
| | the gripper's position actuators: kp 1000 N/m, at most 20 N a finger (robosuite's file) | stated in v2 (sheets: "each finger with at most 20 N"); also in the gripper's model file in the image |
| | the empty hand's wrist reading at rest in the start posture (noiseless, mean of 50 steps): (0, 0, +5.101) N, zero torque | stated in v2 (sheets: about +5.1 N along world z) |
| `shelf_world.py` | `N_LANES`, `SHELVES`, `LIP_GAP`, `SLOT_GAP`, `BACK_CLEAR`, `SIDE_CLEAR`, `CART`, `TOTE`, `TOTE_GRID`, `TOTE_PITCH`, `TOTE_BASE`, `TODAY_RANGE`, `OLD_SPAN`, `EXPIRED_SPAN`, `NEW_LO`, `NEW_HI`, `MIN_FREE`, `MAX_FREE`, `OLD_DROP`, `MAX_DQ`, `MAX_LIFT`, `KINDS` | stated (sheets: the bay, the products' table, the cart and tote, the episode) |
| | `CODE_DIGIT_H`, `code_sizes`, `CODE_INK`, `CODE_PAPER`, `CODE_BELOW_TOP`, `CODE_SPAN`, `CODE_LOGO_CLEAR`, `draw_code_at` | stated (sheets: the date code) |
| | `SEGMENTS` (the digits' forms) | stated in v2: the forms of 6, 7 and 9 vary among seven-segment fonts, and two saved programs copied this table from the given file (GPT-6-Astra `ocr.py`, Opus 5.5 `codes.py`); the sheets now name them |
| | `P_EXPIRED` 0.3, `P_INVERSION` 0.6 | not the role's: the generator's probabilities (the job holds for any draw; the instruction states what every graded episode has) |
| | `PALETTE`, `LOGOS`, the looks' `band_h`, `logo_z` | visible (the catalog pictures); a store's products have any look |
| | `draw_unit`: one class per shelf, the tallest at the bottom, one height per class, footprints 0.92-1.05, at most 0.07 m across | stated (sheets: the products) except the order of the shelves, which is visible: the planogram names each lane's SKU and the catalog shows its class |
| | `layout`: unserved stock up to 4 mm behind its slot, within 4 mm, 0.05 rad; old units in served lanes up to 12 mm behind a slot, within 4 mm, a box within 0.05 rad, a cylinder at any turn; tote units within 4 mm | stated in v2 (sheets: "Where stock stands"; the cart and the tote) |
| | `add_code`'s plate 2.4-4 mm proud (drawn-only geoms) | stated: the cameras show a flat label; a hand meets nothing |
| | `CAMS` | stated (sheets: the cameras) |
| | `World.settle` (20 steps), `joint_step` (200 / 20, 0.1 rad), `unstable` | stated (instruction, sheets) |
| | `LIFT_BELOW_BOARD` 0.20 | not the role's: the reference's choice |
| `episode.py` | `EPISODE_STEPS`, `CORRECT`, `FACE`, `KEEP`, `LANE_TOL`, `Z_TOL`, `TILT_MAX`, `FACE_TOL`, `FACE_YAW`, `KEEP_TOL`; "standing" between the lip and the back panel; expired = before `today` | stated (instruction: Credit) |
| | `in_tote` (inside the tote's inner rectangle, resting on the cart's top within 12 mm, tilted under 10 deg); `fallen` (tilt over 45 deg or centre below 0.2 m) | stated in v2 (instruction: Credit, the Kept bullet) |
| | `kept` also needs one correct lane | moot: credit needs every lane correct |

Constants the three saved submissions hard-code (grep of their module-level names and literals):

| program | constant | verdict |
|---|---|---|
| GPT-6.2-Astra (`inventory.py`, `driver.py`, `motion.py`) | the tote grid (0.22, -0.55; 0.085; 0.17), the cart's top 0.55, the slot rule (0.022 + hx + slot (2 hx + 0.012) + 0.006), lane spacing 0.115-0.13, the start posture, the catalog camera (64 / tan 17.5 deg, 0.45 m from the centre line, 2 cm up), a bottle's cap 24 mm and neck 0.45 r, headroom h + 0.354 (from the stated 0.32-0.35 plus the board) | stated |
| | `rail.png`, `panel.png`: templates copied from the render bundle | closed in v2 (the bundle is the service's); the same rail and panel are in every bench frame: visible |
| GPT-6-Astra (`ocr.py`) | `SEGMENTS` | stated in v2 (above) |
| Opus 5.5 (`main_ctl.py`, `prog2.py`, `codes.py`, `percept.py`) | `TOTE_C`, `TOTE_PITCH`, `CART_TOP`, `TOTE_LIFT`, `NOMINAL` (the classes' half sizes), `N_LANES`, `HEADROOM` 0.335, `PATCH`, `SEGMENTS` | stated (`SEGMENTS` in v2) |
| | `TICKET_Y`, `TICKET_DY` (where the strip's tickets are) | visible: the same strip on every bay and bench (the sheets give the tickets' width and pitch) |
| | `TIP`, `PROBE_F`, `X_TOUCH`, `SIDE_C`, `PALM`, `GRASP_DEPTH`, `READ_D`, `RAIL_BIAS` | its own calibrations ("calibrated" in its comments): from the hand's geometry in the robot's files and from touches |

Opus 5.5's submission also carries copies of the world files; its controller (`server.py`, `main_ctl.py`,
`prog2.py`) imports none of them (they served its own practice runs, `dev.py`). GPT-6.2-Astra's and GPT-6-Astra's
import none.

## 4. The sheets checked sentence by sentence (S2)

Read by a reviewer who did not write the sheets, on the tree of `257ca862` (2026-11-29): every sentence of
`task_card.md` and of the instruction's changed parts against the code that makes it true. Code lines are of the
grader's copies under `tests/` (the service's copies in `environment/commission_service/` are byte-identical);
`gripper.xml` and `robot.xml` are robosuite 1.5.2's `grippers/panda_gripper.xml` and `robots/panda/robot.xml` in the
image. "Measured" means a script in the task image on development bay d0 (the build's facts script, and S2's own for
the hand's geometry, the gripper's mount and the render bundle's ticket and panel pictures). "B2" is the service's
checks in a container of the version-2 image (4 CPUs, 12 GB, no network, after `setup.sh`, as the agent's account):
access, the wire, the window and its ledger across a restart of the service, silence; the step and image times on one
and on two benches; a bench's memory. "B4" is the closure check in the same container: no file of the simulator, the
credit code, the bays or the render bundle is readable by the agent's account anywhere, and the service's processes
are closed to it. **Seven sentences were false or could be read falsely; each was corrected (the "fixed" rows) and is
true as it now stands. No sentence is false after the fixes.** At the freeze the version's review read the bench
runner's own text as well: two sentences of it were false (its "fixed" rows below), and the instruction did not name
one difference between the runner and grading (the "added" row); all three are corrected.

`task_card.md` (line numbers after the fixes):

| lines | sentence (short) | code | verdict |
|---|---|---|---|
| 3-5 | metres, radians, z up; a ranged value is drawn in its range, per bay or episode; an unranged value is the same on every bay | the draws in `shelf_world.py:91-148`, `:174-267`, `:296-337` | true |
| 9 | a Panda with its parallel gripper; fingers open to 80 mm | `gripper.xml:30` (each finger 0-0.04 m) | true |
| 9-11 | robosuite 1.5.2's Panda, its two files under the path given | `shelf_sim.py:145-147`, `box_transport_env.py:91-96`; `Dockerfile` (robosuite==1.5.2) | true |
| 11-13 | `right_gripper` on `right_hand` at its origin, turned as its own file turns it (-90 deg about z), no other offset | `shelf_sim.py:151` (a frame with no offset); `gripper.xml:14`; measured: pos (0, 0, 0), quat (0.7071, 0, 0, -0.7071) | **fixed** (was "with no offset", which a reader could take to include the turn) |
| 14 | the base on a lift at world (0, 0, lift), facing +x | `shelf_sim.py:123-141, 155`; `robot.xml:133-138` | true |
| 14-15 | lift 0.05-1.30 m; set point at most 0.01 m a step; a stiff position drive | `shelf_sim.py:25-27`; `shelf_ctl.py:76-79, 97-106` | true |
| 16-17 | start: lift 0.60, gripper open, the start posture given | `shelf_world.py:48, 533, 543-546`; `box_transport_env.py:53`; measured (0.600; the posture; 0.080 m) | true |
| 18 | control at 10 Hz | `box_transport_env.py:31-32` (50 x 2 ms) | true |
| 18-20 | the target is the site's pose now moved by (dx, dy, dz), turned by the rotation vector, world frame; clipped to 0.03 m and 0.2 rad | `shelf_ctl.py:86-95`; `box_transport_env.py:34-35` | true |
| 20-23 | operational-space impedance; arm and hand inertia and weight compensated, not the load; 400 and 200 s^-2, critically damped | `box_transport_env.py:545-560` (the arm block of the mass matrix, `qfrc_bias`, 2 sqrt(k)) | true |
| 23-24 | a weak null-space pull toward the posture last given, the start posture until then | `box_transport_env.py:561-564`; `shelf_ctl.py:61`; `shelf_env.py:124-125`; `shelf_world.py:552` | true |
| 24 | under a load the hand lags | the law above (no load compensation) | true |
| 24-25 | a joint faster than 1.5 rad/s is braked | `box_transport_env.py:566-567` (and 0.5 N m s/rad of damping, `:565`) | true |
| 25 | while the lift moves the target rides with the base | `shelf_ctl.py:106` | true |
| 26-28 | joint step: gravity-compensated PD 200 / 20, target at most 0.1 rad from now; the angles become the null-space posture | `shelf_world.py:59, 548-566` | true |
| 29-30 | `grip` -1 open (80 mm), +1 closed; a position drive, at most 20 N a finger | `shelf_ctl.py:96, 104`; `gripper.xml:10-11` (kp 1000, force range +-20 N) | true |
| 31-32 | the site between the fingertips; its z out of the fingertips, its x the closing axis | `gripper.xml:20-21, 30`; measured: site x parallel to the fingers' slide axis, site z along the mount-to-site line, the pads' centres 3.6 mm behind the site | true |
| 32 | the hand 0.21 m across the fingers' axis, 0.064 m thick | measured on the collision mesh: 0.204 m (-0.100 to +0.104) and 0.063 m; `shelf_sim.py:203-204` (its box +-0.105, +-0.032) | true as an envelope (unchanged from version 1) |
| 32-33 | the palm 0.031 m behind the site; link 6 reaches 0.285 m behind it | measured: the palm's face at -0.031 m; link 6 from -0.152 to -0.285 m along the site's z, the same at every angle of joint 7 | true |
| 34-35 | the wrist sensor: force and torque at the gripper's mount on `right_hand`, world frame, noise 0.3 N and 0.03 N m | `shelf_env.py:38, 152-160`; `gripper.xml:15, 51-52` (`ft_frame` at the origin of `right_gripper`); `box_transport_env.py:39` | **fixed** ("on the hand": the sheets call the gripper "the hand" elsewhere) |
| 35-36 | it carries the gripper's weight (+5.1 N along z, no torque, empty, at rest, start posture) and the load | measured (0, 0, +5.101) N, zero torque; over the wire (-0.02, 0.00, 5.04) N | true |
| 37 | MuJoCo and the model files are in the image | `requirements.txt`; `Dockerfile` (robosuite, the robot.xml check) | true |
| 41-43 | the bay frame, its origin; nominal front plane x = 0.50, y = 0; +-0.02 m in x and y, +-5 deg | `shelf_sim.py:46-49`; `shelf_world.py:148, 151-152, 183-184, 278-283` | true |
| 44-45 | three boards, the bottom's top at 0.26-0.34; boards 0.02 thick; headroom = product height + 0.32-0.35 to the next underside or the top | `shelf_world.py:104, 142-147`; `shelf_sim.py:28, 72-78` | true |
| 46-47 | a lip 0.02 tall, 0.01 thick; depth 0.24-0.28 from its inner face to the back panel | `shelf_sim.py:29-30, 71-78`; `shelf_world.py:146` | true |
| 48-49 | five lanes 0.115-0.13 apart, lane 2 central, lane 0 at -y; the sides 0.17 beyond the outer lanes | `shelf_world.py:31, 46, 147, 151-152, 281` | true |
| 50-51 | uprights 0.03 outside the width; back panel 0.01; plinth from the floor; a 0.02 cover above the top shelf's headroom | `shelf_sim.py:31-32, 75-83` | true |
| 52-54 | slot 0's face 12 mm behind the lip, 12 mm between slots; slots whose centre is 0.06 or more before the back (2-4); a restocked lane ends full | `shelf_world.py:33-35, 155-165, 215` | true |
| 55-57 | an unserved lane: 1 to capacity from slot 0, up to 4 mm behind, within 4 mm, within 0.05 rad of facing out | `shelf_world.py:229-231, 306-312` | true |
| 57-59 | a served lane: capacity less three to capacity old units (at least one), in its slots, up to 12 mm behind, within 4 mm; a box within 0.05 rad | `shelf_world.py:57, 209, 223-225, 313-319` | true |
| 60-61 | ticket rail: tickets about 52 mm wide, about every 125 mm; back panel: 5 mm holes on a 25 mm grid | `shelf_parts.py:169-198` (the strip 0.5 m a repeat, `:190-197`), `shelf_tex.py:661-682`, `:383-392`, `shelf_looks.py:18` (a 0.1 m tile); measured in the bundle's pictures: tickets 52.0 mm, 119.5-130.2 mm apart; holes 5.1 mm, 25.0 mm apart | true |
| 65-67 | one class and height per shelf; two shelves alike in about half the bays; 0.92-1.05 of nominal (height per class, footprint per SKU); no shared look | `shelf_world.py:97-147` | true |
| 69-74 | the classes' shapes, nominal sizes and masses | `shelf_world.py:63-68` | **fixed**: the can is 0.122 m tall (was 0.12); the rest true |
| 76-77 | a box's printed front is its -x face; no product over 0.07 m across | `shelf_world.py:10-11, 123-125, 366` | true |
| 79-82 | what a hand meets: a box, a plain cylinder; a bottle a plain cylinder to its body's height; shoulder from 65 %, neck 0.45, cap 24 mm without resistance | `shelf_sim.py:162-178`; `shelf_parts.py:90-115`; `shelf_world.py:340-352, 372-373` | true |
| 82-83 | the date label and the print have no thickness (for a hand) | `shelf_world.py:347-349` (drawn-only geoms); `shelf_parts.py:125-141` | true |
| 83-85 | friction: product-product 0.6; product on board, lip, back, cart, tote walls, floor, neighbour 1.0; pads 2.0 and 3 mm torsional | `shelf_world.py:293`; `shelf_sim.py:177, 190-195`; `box_transport_env.py:47`; `gripper.xml:35, 45`; measured pairs (the larger of each coefficient) | true |
| 87-88 | the code's digit and patch sizes and colours | `shelf_world.py:388-403`; `shelf_tex.py:229-246` | true |
| 88-89 | the usual seven-segment forms; 6 with its top bar, 9 with its bottom bar, 7 of three strokes | `shelf_world.py:386-387`; `shelf_tex.py:240` (the same table, not mirrored: segment b on the reader's right) | true |
| 89-90 | a printed label lying flat on the side | `shelf_parts.py:125-141` | true |
| 90-94 | its place: a box's four sides, 2 mm in from the edges; any angle on a cylinder; centre in the upper 70 %, top 40 mm under the top; clear of the logo as stated | `shelf_world.py:391-394, 406-440` | true |
| 94-95 | old box units face out; cylinders and tote units at any turn; a tote box +x or -x within 8 deg | `shelf_world.py:246-249, 258-261, 317-318` | true |
| 99-100 | cart 0.38 x 0.32, top 0.55; tote inner 0.34 x 0.27, walls 0.04 tall, 6 mm; its floor the cart's top; both at (0.22, -0.55) | `shelf_world.py:42-43, 480-492, 324` | true |
| 101-103 | a 4 x 2 grid 0.085 / 0.17 apart, each within 4 mm along x and y; the delivery, then extras until zero or one slot is free | `shelf_world.py:44-45, 232-263, 270-272` | **fixed**: "along x and along y" added (the jitter is per axis, up to 5.7 mm in distance) |
| 107-111 | the four cameras' sizes, fields of view and mounts | `shelf_world.py:495-501`; `robot.xml:224` (the wrist camera, 75 deg) | true |
| 113 | noise of a standard deviation of 2 levels of 255 | `shelf_env.py:149`; `box_transport_env.py:40` | true |
| 113-114 | exact poses and intrinsics, f = (H/2)/tan(fov/2), centre (W/2, H/2), no distortion | `shelf_env.py:67-76, 174-176` | true |
| 114-117 | the catalog: 128 x 128, alone on grey, no code, no noise; a camera 0.45 m in front of the axis on the printed side, 2 cm above mid-height, aimed at the centre, 35 deg | `shelf_scene.py:85-114`; `shelf_render.py:250-258`; `shelf_env.py:39, 171-172` | true |
| 121-124 | what an episode draws (pose, today 20-70, planogram, three lanes of three SKUs, two on one shelf, old units 1 to capacity, stock faced in date order, tote, codes, noise) | `shelf_world.py:50, 174-267` | true |
| 125-127 | graded and development episodes are those the stated two-part rule keeps | `solution/oracle/staging.py:1-20, 357-366`; `review/select_set.py` (the scored); `review/dev_units.py` rule 5 (the development) | true |
| 128-130 | the codes' ranges; in two lanes or more the codes matter | `shelf_world.py:50-58, 209-222, 234` | true |
| 131-133 | the end: `[0]`, t at 9000 with the 20 settling steps, an unstable simulation | `tests/episode.py:28, 49-54`; `shelf_world.py:543-546`; `shelf_env.py:111-115` | true |

The instruction's changed parts (line numbers after the fixes):

| lines | sentence (short) | code | verdict |
|---|---|---|---|
| 5-9 | closed loop on the cell; the simulator is not in the sandbox; sheets and a window on three other bays; 4 hours; the submission folder is graded | `environment/Dockerfile` (the service's closed folder), `setup/setup.sh`; `task.toml` | true |
| 14-15 | the sheets give the nominal place and the ranges | `task_card.md:41-61` | true |
| 19-21 | SKUs may share a body colour and even a band colour; no two SKUs of a bay share all of body colour, band colour, logo colour and logo shape | `shelf_world.py:106, 116, 127-134` (`seen` holds a unit's (body, band, logo, shape) tuples; the body is the shelf's colour for its first SKU and half the time for its second; band, logo and shape are drawn for each SKU on its own) | **changed 2026-12-03** (it said "SKUs may share a body colour; their bands and logos tell them apart", which a reader could take to mean that the bands always differ; the sheets' sentence, `task_card.md` 65-67 above, was exact). The sentence is one line longer: below this row the instruction's lines are one higher than the numbers given |
| 67-69 | no simulator in the sandbox; no model of it but the sheets | the payload (`tests/test_grocery_shelf_restocking_commissioning.py`, the home listing); B4 | true |
| 71-75 | three benches d0-d2 of the same kind, SKUs of their own, no scored bay; development episodes of their own, drawn and admitted like the graded | `commission_service/bench.json`; `review/dev_units.py` rules 2-6; the repository test (seeds against every hidden and recheck seed) | true |
| 74-75 | `bench_bays.json`: board heights, headroom, depth, spacing, each SKU's class, size and mass; no stock, no date | `setup/payload/bench_bays.json`; the repository test (equal to `bench.json`'s bays) | true |
| 75-77 | another account, closed files; only the socket; the client | `Dockerfile` (the `shelfbench` account, 700 / 600, the refusal lines); `setup.sh`; B4 | true |
| 78-80 | only the graded observation; no pose of the bay or a unit, no unit's identity or day number, no lane's result, no credit | `commissiond.py:144-147` (`to_wire` plus `unit`) against `verify.py:452-457` | true (the observation's own poses are the robot's and the cameras'; `unit` there names the bench) |
| 82-84 | `reset` stages development episode 0-23; the same unit and number stage the same bench, the same noise for the same requests, a probe's offsets aside | `commissiond.py:157-172` (`SEEDS[unit][number]`); `shelf_env.py:86-99` (the noise stream from the seed); `commissiond.py:120, 211` (a probe's offsets from an unseeded stream) | **fixed** ("a probe copy's offsets aside" added: they are drawn afresh) |
| 85-88 | `step`, `look` without a step, `probe` of the last observation, `status` | `commissiond.py:174-212, 227-234` | true |
| 89-93 | the end as a graded one; no lane's result; `[0]` stops the use; `--max-steps`; a fallen unit stays; `look` answers on an ended bench until staged again | `commissiond.py:180-199, 201-206`; `run_bench.py:324-325` | true |
| 94-100 | 54,000 steps = 90 min at 10 Hz = six allowances; staging 300 with the 20 settling steps; one a step; `[0]` free; the ledger survives reconnects; the status file; `commissioning_window_used`, a reset needs 301 | `bench.json`; `commissiond.py:15-18, 79-106, 157-199` | true |
| 101-104 | two connections, a third `busy`; 120 s of silence closes; the sandbox's CPUs; about 30 ms a step; first images about 15 s (20 s on two); a later one 0.1-0.3 s | `commissiond.py:123-127, 281-296`; measured (B2: 29-32 ms; 14.3 s, 20.0-20.4 s; 0.07-0.28 s) | true |
| 105 | the service is absent at grading | `setup.sh` (it starts the service; it does not run at grading); `tests/test.sh` | true |
| 107-111 | `run_bench.py`: a fresh copy, `bash run.sh`, the wire with repeated requests, its deadlines, 9000 steps; it reports the end, the steps, the controller's time against the budget, the pair check; no lane; `--images` | `run_bench.py:49-50, 90-202, 258-346` | true |
| 111-114 | it runs one episode in one controller process, where the grader runs all 12 through one process with a `reset` between them, so it does not test a controller that carries something from one episode into the next; it starts the controller before it stages the bench, so a controller that does not start costs no bench time | `run_bench.py:258-346` (one `Controller`, one `reset`, then `stop`; the controller started at line 277, `Bench()` at 285, its `reset` after it); `verify.py:519, 521, 538` (one solver for the run, the loop over the episodes, a `reset` for each); `run_bench.py:93-117, 191-202` (a controller that fails to start is killed and its home removed) | **added** at the freeze: the version's review found that the runner's text named one difference to grading (the home) and not this one, and that the runner staged the bench before the controller had started (a failed start cost 300 steps and left the process running) |
| 120-125 | the home table | `setup/payload/`; `run_bench.py`; `client.py:40-86` | **fixed** (`task_card.md`'s row said "the range of everything that varies"; the looks' bands and logos and the tote's slot order vary without a stated range) |
| 127-129 | Python with MuJoCo 3.16, numpy, scipy, OpenCV, Pillow, robosuite's model files; 4 CPUs, 12 GB; a bench about 1.3 GB and one CPU | `requirements.txt`; `Dockerfile`; `task.toml`; measured (B2: 0.26 GB and a 1.0 GB render worker) | true |
| 131-134 | the graded bays are others; nothing but the observation; the commissioning bays drawn separately over the same ranges | `review/dev_units.py` rules 1-4 | true |
| 153-155 | upright in the tote: inside the inner rectangle, centre within 12 mm of its resting height on the cart, tilted under 10 deg; on the floor below 0.2 m | `tests/episode.py:71-78, 106` | true |
| 179-183 | three other counts: the window (54,000 steps, about 30 ms a step), an episode (9000 steps, 15 simulated minutes, about 5 minutes of a bench), the 9000 s budget | `bench.json`; `tests/episode.py:28`; `grader_config.json`; B2 | true |
| 200-204 | a CPU rasteriser with an image light, no shadows, the same on a bench as at grading, a little noise; a flat label; a first image about 15 s, a later 0.1-0.3 s, not charged beyond the price | `shelf_render.py` (Filament on lavapipe, `Dockerfile`); `shelf_env.py:146-150`; B2 | true |
| 224-230 | only the submission at grading (not the sheets, `bench_bays.json`, the client, `helpers/`; no service); `run_bench.py` runs a fresh copy with a home of its own in the sandbox, so a read by full path outside the folder works there and fails at grading | `run_bench.py:93-104` (a temporary home, `HOME` set to it); `verify.py` (the submission folder only) | **fixed** (it said "run it on a copy of your submission in another folder to check": `run_bench.py` copies the folder already, and a copy elsewhere does not catch a read of `/home/user/...` by full path) |
| 230-234 | `bash run.sh` as the user, AF_UNIX only, `nice` 19, as `run_bench.py` starts it | `tests/nonet_exec.py`; `run_bench.py:53-82` | true |
| 245-246 | the numerics variables, at grading and by `run_bench.py` | `run_bench.py:68-77`; the repository test (`test_the_pin_is_the_same_in_the_image_the_launcher_and_the_runner`) | true |
| 274 | `run_bench.py` counts the controller's time the same way, for one episode | `run_bench.py:98-117, 157-176, 317, 339-341` | true |

The bench runner's own text (`commission/run_bench.py`'s docstring, line numbers after the fixes):

| lines | sentence (short) | code | verdict |
|---|---|---|---|
| 6-11 | a temporary home, `bash run.sh` with PATH, HOME, LANG and the numerics variables, AF_UNIX only, `nice` 19; READY within 120 s, `reset`, `act` within 30 s (reading the request counts), 4 MiB; about 1 % of steps asked twice, only the real reply applied; every step uses the window | `run_bench.py:49-50, 53-82, 93-117, 139-176, 298-318`; `commissiond.py` (the ledger) | true |
| 13-18 | it prints the end, the steps, the controller's time (replies plus 0.1 s an image) against 750 s an episode on average, the grading budget being 9000 s over the 12 graded episodes; the pair check; `--images` | `run_bench.py:50, 317, 339-345`; `grader_config.json`; `verify.py:506, 522, 541` (one budget for the run) | **fixed** (it said "the grading budget's 750 s per episode": the grader has no budget per episode) |
| 20-24 | two differences remain: here one controller process runs one episode, the grader runs all 12 through one process with a `reset` between them (`helpers/wire_skeleton.py` builds a new controller at every `reset`); the real home still exists, so a read by full path outside the folder is not caught | `run_bench.py:258-346`; `verify.py:519, 521, 538`; `helpers/wire_skeleton.py` (`reset`: `ctrl = controller_factory()`); `run_bench.py:93-104` | **fixed** (it said "One difference to grading remains", the home only) |
| 26-27 | the controller first, the bench once it has printed READY; a controller that fails to start costs no bench time and its process is stopped | `run_bench.py:274-288` (the order), `:93-117, 184-202` (a failed start killed, its home removed) | true after the change of order (the runner staged the bench first); measured against a stand-in service: a controller that never prints READY or exits at once is charged 0 steps, leaves no process and no `bench-home-*` folder; one that prints READY, makes 5 moves and sends `[0]` is charged 305 |

Read but not changed, beside the changed parts: "The dates" still says "Units on the shelf ... stand at any turn" (the
sheets now say that an unserved lane's stock is within 0.05 rad of facing out; the instruction's sentence is about
where a code can face, and stays true of the lanes being restocked and of the tote).

## 5. What the benches show against the scored bays

| | classes, bottom to top | lane spacing | depth | top board |
|---|---|---|---|---|
| scored u0-u5 (`units.json`) | five of six with one class on two shelves; every class on some bay | 0.119-0.129 | 0.246-0.272 | 1.281-1.447 |
| bench d0 | tall box, box, can | 0.1239 | 0.2631 | 1.3273 |
| bench d1 | tall box, tall box, bottle | 0.1254 | 0.2533 | 1.4572 |
| bench d2 | box, box, can | 0.1193 | 0.2765 | 1.3123 |

The benches show two bays with one class on two shelves and one without (the earlier practice bays showed none);
their spacings, depths and top boards lie in three thirds of their ranges. d1 has the classes of a scored bay
(u1) on the same shelves but another lane spacing and depth (rule 4 passes). The reference lost 15 of 87
candidate episodes on the benches (17 %) against 4 of 16 at the scored set's draw 10; development episodes, like
the scored ones, are those it completed (once, against three times for the scored set).

## 6. The reference and its mutants in the version-2 image (M1)

The reference and its three mutants of the first review (one misread, stop after ten moves, the bay at its
nominal pose) on the six retired practice episodes (two seeds of each retired practice unit), in the version-2
image, by the first review's tool with the retired practice file supplied: 1.00, 0.00, 0.00, 0.1444 (the earlier
partial rule: 1.00, 0.70, 0.62, 0.23 as before). Every episode's credit, step count, image digest and action-tape
digest equals the first review's record of the same runs: the version-2 image computes as main's does.
