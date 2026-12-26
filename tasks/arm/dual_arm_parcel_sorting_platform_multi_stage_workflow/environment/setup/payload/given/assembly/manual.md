# The works' assembly cell

The cell builds your robot from the kit the works made of your released design (`kit.json` and its files, delivered
when your design release passed). Two Panda arms do the work; you drive them through the cell's socket
`cell.sock` (its calls: `given/assembly/api.md`). Nothing reports a fastening while you work a graded kit: at `finish`
the works inspect the robot. The practice cell (`practice.sock`: the same calls, and `inspect()`) runs your released
design on the same code without costing a kit (the section "Practice" below).

## Frame, bench, robots

* **Cell frame**: origin at the centre of the bench top, z up. The bench top (1.6 x 1.4 m, x -0.8..0.8,
  y -0.7..0.7, oak) is z = 0, 0.994 m above the hall floor.
* **Robots**: two 7-joint Panda arms (their model: `given/assembly/panda/`), bolted to surveyed datums (exact):
  * `left`: base at (-0.275, -0.476, 0) m, turned 60 deg about z; joint names `pl/joint1..7`;
    it builds the left arm of your robot;
  * `right`: base at (-0.275, 0.476, 0) m, turned -60 deg about z; joint names `pr/joint1..7`;
    it builds the right arm.
  A turn about z by a positive angle is counter-clockwise seen from above (the right-hand rule about +z): the `left`
  base's x axis points along (cos 60 deg, sin 60 deg) of the cell's x and y. Either Panda may help the other; they
  collide with each other like with anything else. Home postures and joint ranges are in `describe()`, which answers
  once a run is started (before `start` it is refused `not_started`); a practice run's `describe()` (`practice.sock`;
  a practice run costs no kit) gives the same robots, postures and ranges.
* **The given model** (`given/assembly/panda/panda.xml`) is the cell's Panda for its kinematics, its link and collision
  shapes, its joint ranges and its seven arm servos (`actuator1` .. `actuator7`, their gains as given). Its gripper
  actuator (`actuator8`) and its pads' friction are not the cell's: the cell drives the fingers by its own law and gives
  the pads its own friction ("Grippers" below), so a grasp rehearsed with the given model's gripper is not the cell's.
  The cell compensates the Pandas' own weight.
* **Tool point** `tcp`: `tcp_pos` and `tcp_quat` of `get_state` are the pose of the point 0.1034 m along the z axis of the
  body `hand` of the given model from that body's origin, with the axes of `hand`: z the approach (from the hand towards
  the fingertips), y the line along which the fingers close, x = y x z. `q`, `dq`, `cmd_q`, `gripper_width`, `tcp_pos`
  and `tcp_quat` are exact (no noise, no bias); only `wrench` carries an error (below).
* **Motion**: `cmd_q` of `get_state` is the commanded position: the joint angles the arm's servos drive the joints to.
  A target farther than one tick's reach is approached over the ticks: in joint mode each joint's `cmd_q` moves towards
  its target by at most 1.5 rad/s, each joint by itself (the joints do not arrive together), within the joint's range
  less 0.01 rad; in Cartesian mode the tool point's command moves towards its target pose at most 0.5 m/s and 1.5 rad/s
  (joint speeds within 1.5 rad/s, joint ranges respected); it takes up that speed at once and slows down over the last
  part of the move. `stiffness_scale` (0.2 to 1; 1 keeps the given gains) multiplies both gains of the seven
  arm servos (kp and kv of the given model's `actuator1` .. `actuator7`): a relative scale, no gain of its own.
* **Grippers**: parallel jaw, 0 to 80 mm, rubber pads (the main pad of a finger 17 x 17 mm) with friction:
  sliding 1, torsional 10 mm x the normal force; grip force 2500 N/m x squeeze
  / 4 per finger (at most 70 N per finger), the squeeze being the object's width less the target width; the opening
  moves at most 0.05 m/s.
  Every `command` that carries a `width` starts the opening's command again from the fingers' present opening
  (`gripper_width` of `get_state`), whatever its target was before; from there it moves towards the new width at that
  rate, and the squeeze is counted from that moving command. So a hand that holds a unit and is sent a width again, even
  the same width, grips the unit with almost no squeeze at first, and its grip builds up again over the ticks. A
  `command` without `width` leaves the opening's command as it was.
* **Force / torque sensors** at the origin of each Panda's `hand`, in the hand's axes: noise about 0.3 N / 0.02 N m rms per
  reading, an unknown bias up to about 1 N / 0.05 N m that differs between runs; they read the hand's own weight.

## The base unit in the fixture

The kit's base unit (the one unit of `kit.json` "units" with `free` false) stands in the cell's fixture on the bench:
the robot frame R of your design (the frame of the design poses in `kit.json`) turned 180 deg about the vertical, so
that R's x and y lie along the cell's -x and -y (the robot faces the two Pandas). R's origin stands at (x_f, y_f, h) in the
cell's frame, h = `arm_mount.frame_above_bench_m` of your `kit.json`; nominally x_f = y_f = 0. Each run x_f and y_f are drawn
each by itself, evenly within 10 mm of 0 (so up to about 14.1 mm off along a diagonal); the fixture is never
turned.

## Datum boards (the works' survey; exact)

Checkerboards printed on rigid plates. On a board of C x R squares of side s the inner corner (i, j), i = 1 .. C - 1,
j = 1 .. R - 1, sits at ((i - C / 2) s, (R / 2 - j) s) in the board's own frame
(x along the C squares, y along the R squares, z out of the printed face); corner (1, 1) is the inner corner nearest the
board's (-x, +y) corner, and the square at that corner is black. Positions and axes below are in the cell's frame.

| board | squares | where (exact) |
|---|---|---|
| bench board | 9 x 6 of 20 mm (3 mm plate, 20 mm margin) | flat on the bench, centred at (0.46, 0) m, its x axis turned 90 deg about z from the cell's x: its x along the cell's +y, its y along the cell's -x |
| fixture board | 5 x 4 of 10 mm (2 mm plate, 4 mm margin) | flat on the bench behind the robot standing in the fixture (on the cell's +x side, away from the two Pandas): its centre 79 mm beyond the cell's +x edge of the collision pieces of the whole robot at its design pose in the fixture, 155 mm from the fixture's y towards the cell's +y; it moves with the fixture; its x axis along the cell's +y, its y along the cell's -x |
| hand plates | 5 x 4 of 7 mm (1.5 mm plate, 3 mm margin), one on each Panda hand | on the hand's -x face, printed face facing -x: the centre of its back at (-0.0335, 0.05, 0.02) m in the hand frame, its x axis along the hand's y; mounting tolerance about 1 mm / 0.5 deg |

The fixture board lies further towards the cell's +y than the bench board: the two plates never overlap, whatever the
design and in every run. The boards are drawn only: no collision, no mass. A unit, the base unit or the robot standing in
the fixture can hide a part of the bench board or of the fixture board from a camera; seen from the top camera a robot
standing in the fixture can hide the whole fixture board, which a hand camera above it still sees. How near above it each
Panda can bring its hand camera depends on the design; one of the two may see it from farther away only: the `right` Panda
stands nearer to it. At a run's start, with the base unit alone in the fixture, the top camera may still see it.

## The units on the bench

* Every loose unit of the kit rests on the bench in a stable orientation that the works chose for it (a rest that stays
  put and leaves a pair of faces a gripper can hold), within reach of the Panda of its side (a unit's side is the arm that its root body
  belongs to, else that of the mate that brings it; a unit of neither arm has no side), off the Pandas' bases, the
  robot's footprint and the datum boards (a unit can lie on a part of the bench board's white margin, on none of its
  squares, and never on the fixture board). The works choose each unit's rest (the way it lies) and its bench place (where it lies) once
  for the release: every kit and every practice kit of the release lays its units out in these rests around these bench
  places, each run by a draw of its own: places differ by up to about 30 mm and turns about the vertical by up to about 30 deg,
  the footprints apart (below). A unit weighs at most 2.5 kg.
* **The layout's draw**: each unit, with its riser, is moved from its bench place by a point drawn evenly within a disc of the radius above
  and turned about the vertical within the turn above; these amounts are the largest: a draw in which two footprints would
  meet is drawn again, and so is one in which a footprint enters a box that the plan keeps free (the Pandas' bases, the robot,
  the boards) or leaves the bench's margin. After a series of failed draws the draw goes on with half the amounts (halved
  again after each further series), and after 300 failed draws every unit lies at its bench place unmoved. A footprint is the outline of a unit's collision pieces seen from above with its riser's
  blocks, on a 2 mm grid; each footprint grown by 6 mm meets no other grown footprint, and every footprint stays
  20 mm inside the bench's edge. Before a run's time starts the bench settles for 1.5 s with the Pandas folded back;
  `get_state` then reads `sim_time` 0.
* **Risers**: a unit whose rest is lower than 25 mm lies across a riser under its ends, so that a finger reaches
  under its edges; a unit none of whose rests leaves a pair of faces to grip may stand on its rim on one (a cradle). A riser is two aluminium blocks
  (10 x 40 x 35 mm, 40 g each) joined rigidly into one free body: pushed, it moves as one piece. For the
  safety rules a riser counts as a unit (a Panda link pressing on it, a unit pressed on it, it pressed on the bench); its
  speed is not watched, and it is never counted lost or dropped.
* **Friction**: every surface but the pads has sliding friction 0.8 and torsional friction 5 mm x the normal force: a unit
  on the bench, on a riser or on another unit; where a pad touches, the pads' friction holds.
* **Rotors, joints, bearings** start every run at their design angles (those of the design poses in `kit.json`):
  * a module's rotor (its output flange: the body of `kit.json` "bodies" that has a `disc`) turns on an unpowered hinge
    against the module's friction (`kit.json` "joints": "hinge") with no range until a unit is fastened onto it; it
    turns only when something presses on its own collision pieces (`kit.json` "bodies": its "collision"; the disc is
    drawn only), and a rotor without collision pieces (as the works compile every rotor) is touched by nothing: it stays
    at its angle against the module's friction until a unit is fastened onto it (the unit being mated onto it does not
    collide with it, and the capture leaves the rotation about the axis free); once a unit is fastened onto it, the
    joint turns within its design range (`kit.json` "joints": "range") in the design's own angles (the joint's angle
    read from its two links, as in the design poses; the range widened to hold the angle it was fastened at if that
    lies outside it) and the rotor turns with that unit;
  * a joint whose two links come in one unit turns against its friction within its design range;
  * a plate on a bearing (`kit.json` "bearings") has no range: only contact stops it.
* **The index mark**: the disc of every rotor carries a yellow tick on its face, along a radius from 58 % to 98 %
  of the disc's radius out from its centre, 5 mm wide and 1 mm thick, at the body's `mark_deg` about the disc's normal from
  the disc's x axis (the body's z axis crossed with the disc's normal; for a disc that faces along the body's z, the normal
  crossed with the body's x axis). Only a rotor's disc carries a mark: the body bolted onto a rotor carries none, whichever
  of the two is the mate's `carrier` and which its `part` in `kit.json` (a mate's part is the rotor when the module sits in
  the moved unit).
* **What they look like in the cameras**: `alu` a light grey metal, `steel` a darker grey metal, `dark` near black and not
  metallic; a rotor's disc a grey metal, its mark matte yellow; the risers' blocks aluminium.

## Cameras

| name | type | resolution | nominal horizontal field of view | mount (approximate, not surveyed) |
|---|---|---|---|---|
| `top` | RGB-D | 1280 x 960 | about 70 deg | overhead, roughly 1.55 m above the bench near (-0.05, 0) m, looking straight down at the whole bench |
| `wrist_left`, `wrist_right` | RGB-D | 640 x 480 | about 80 deg | on the left / right Panda's hand, a few centimetres off the flange axis, tilted towards the fingertips |

The cameras are NOT calibrated: optics with radial and tangential distortion; focal length and principal point off
their nominal values by up to about 3 % and 2 %; mounts known only as described; units swapped and
re-mounted between runs. Their conventions:
* A camera's optical frame has z along the optical axis into the scene, x to the right of the image and y down the image.
  The top camera's image has its x along the cell's +x and its y along the cell's -y (the top of the image towards +y), up to
  its mount's error. A hand camera's image has its x along the hand's y (the line along which the fingers close).
* The nominal field of view is measured across the image's width: the nominal focal length in pixels is the width / (2 tan
  (field of view / 2)). The two focal lengths (along x and along y) are drawn each by itself, and so is the principal
  point. The distortion follows the Brown-Conrady model with two radial terms (`k1`, `k2`) and two tangential terms (`p1`, `p2`).
* Depth is registered to the colour pixels as distorted: the depth image has the colour image's pixels and its distortion.
* A frame shows the cell at the current simulated time. One call costs one of the run's camera frames, with or without
  depth, when it was rendered (a frame the cell failed to render costs nothing).

Depth runs along the optical axis, in 1 mm steps, range 0.1 to 4 m; there is no reading on depth edges
and on about 3 % of the pixels, drawn anew in every frame. Its error, z the depth in m:
* new in every frame, independent from pixel to pixel: a normal error of standard deviation 0.5 mm + 4 mm per square
  metre x z squared for the top camera, 0.2 mm + 3 mm per square metre x z squared for the wrist cameras;
* kept by a camera unit for the whole run: a smooth field over the image, varying over about 32 pixels, of standard
  deviation 0.5 mm + 1.5 mm per square metre x z squared for the top camera (about 4.1 mm at the bench) and 0.1 mm + 1.5 mm per
  square metre x z squared for the wrist cameras; a ripple with the range of 1 mm (top) and 0.2 mm (wrist) amplitude and a
  period of 0.5 m; a fixed offset of each pixel of standard deviation 0.4 mm (top) and 0.1 mm (wrist).
  Averaging frames removes only the first part.
The hall's brightness varies by up to about 20 % between runs; each camera unit has its own slight colour response;
image noise is new in every frame.

## Fastening, joints, collisions

* **On its feature** (the capture): a mate's unit comes within these limits of its home, its design pose on its carrier
  (`kit.json` "mates"): a flange: the two mate frames' axes within 8 deg, the axis lines within 4 mm of each other
  (across its feature: on the module's axis within 4 mm), the faces within 4 mm along the axis; a seat: within 8 deg
  of its design orientation, within 4 mm across the mate's insertion direction (`insertion_in_carrier`; across its
  feature), and along it from at most 3 mm short of home to 4 mm beyond it. The unit is then held there by the cell,
  its rotation about a flange's axis left free: while the unit is held and not yet fastened nothing but the hand (and
  the module's friction on the rotor) resists that turn where the mate's two bodies do not collide, so a unit let go
  before it has fastened can turn about the axis under its own weight. The hold PULLS the unit to its place (it does not keep it where it was
  caught): a seat to its home, a flange onto the axis and against the face; it acts as a critically damped spring that
  closes the gap in about 40 ms, a soft hold that a Panda can still push against. The cell lets the unit go again
  when it leaves 2 times the capture's limits. A mate that lists `co_welds` is held only while each co-weld's part is
  within the capture's limits of its own design pose as well, and those parts are held with it.
* **Fastened**: when the unit rests within its tolerance (1.5 mm / 3 deg; a flange's faces within 1.5 mm along
  the axis; every co-weld's part within the same tolerance) for 50 consecutive ticks, moving slower than 5 mm/s and turning
  slower than 2 deg/s relative to its carrier (it may still be held). A flange fastens only within 3 deg of a bolt
  position (one every 60 deg of its rotation about the axis), never from anywhere between: between two bolt positions it
  stays held and does not fasten. The rotation is the turn of the part's mate frame (`frame_in_part`) about the z axis
  of the carrier's mate frame (`frame_in_carrier`), from that frame's x axis; the design bolt position is the multiple of
  `bolt_pitch_deg` nearest to the mate's `design_clock_deg` (`T_part_in_carrier` is read for a seat only). A flange
  fastened at another bolt position stays fastened for the rest of the run but counts as not mounted: the practice
  cell's report calls it `fastened_off_position`, the inspection fails its mate. A fastened unit stays where it was
  fastened and cannot be mounted again; units fastened together move as one body.
* **Order**: only `requires` is enforced: a mate is judged by its unit's pose against its carrier's whenever its
  prerequisites are fastened at their design positions, wherever the carrier is (on the robot, or still on the bench or
  a riser: a sub-assembly can be built off the robot); a mate whose prerequisites are not all fastened at their design
  positions is never captured or held, and a prerequisite fastened at another bolt position keeps its dependants from being held for
  the rest of the run. The kit's "order" only numbers the inspection's items; a mate's `weight` changes nothing of the
  inspection, which needs every mate.
* **Joints while the robot is built**: the first 3 joints of each arm counted from the base hold the angle they
  were fastened at under power (joint 1 from the base: kp 40 N m/rad, kd 1.5 N m s/rad, at most 10 N m; joint 2 from the base: kp 40 N m/rad, kd 1.5 N m s/rad, at most 10 N m; joint 3 from the base: kp 25 N m/rad, kd 1 N m s/rad, at most 5 N m); the others are unpowered and back-drive against their friction
  (`kit.json` "joints").
* **Collisions**: every unit collides as its convex pieces (the kit's collision meshes); its looks are drawn only.
  Contacts are off only between the two bodies of a mate whose `exclude_pair` (`kit.json` "mates") is true or absent,
  and the pairs the kit lists inside one unit (`extra_excludes`). A mate whose `exclude_pair` is false (every seat, as
  the works compile a seat) keeps its two bodies colliding like any two units: until it is fastened, a unit pressed
  onto its carrier counts under the safety rule below. The risers are boxes, the bench top a box, the Pandas their
  model's collision shapes.
* **Safety**, one rule, watched at every tick; a safety event is any of:
  * a Panda link pressing more than 30 N in one contact on the bench, the fixture, the base unit, a unit, a riser
    or the other Panda. A Panda link is every collision shape of a Panda but its pads. Only the fingertip pads (the box shapes of
    each finger in the given Panda model, `fingertip_pad_collision_1` .. `fingertip_pad_collision_5`; the main one
    17 x 17 mm on its face) may press on a unit, the unit the same hand holds included, with any force; every other
    surface of a finger counts as a Panda link. A link's touch at or below 30 N is no event;
  * a unit faster than 3 m/s;
  * a unit or a riser pressed on the bench, the fixture, another unit or a riser with more than 150 N in all for 0.2 s
    on end (two units fastened together at their interface do not press on each other).
  A link that rests on anything above the limit is a safety event for as long as it rests there (recorded once per pair
  and 0.5 s); a Panda left leaning on the robot after a failed attempt keeps producing them. No safety event ends a
  run: one event scraps a graded kit at the inspection.

## What the cell's hand holds (measured in the cell)

These are measurements, each under the conditions given with it; none is a promise for another unit, seat or move,
and none of it is judged by the design review.
The cell's pad rig: a block of 1 kg, 40 mm across and 60 mm high, held at its centre by the
left Panda 0.45 m in front of its base, the hand pointing down, the fingers closed with the target width 0; each
move one Cartesian target at the controller's speed limits. Only the moves that ended at their goal with no joint at its
range limit are read (the pose the controller commanded at the end; the hand's measured pose was not compared with it): the
lift (0.15 m), the carry (0.2 m) and a quarter turn about the closing line and back.

* **The moment there from the lift on** (the centre of mass moved off the closing line square to the approach): on flat
  faces 30, 50 and 70 mm apart (18.5, 30.9 and 43.2 N per finger as the rig measured them at the
  pads; the gripper's law gives 18.8, 31.2 and 43.8 N at those widths) the block stayed put in those moves up
  to 0.2, at least 0.45 and at least 0.45 N m of the weight's moment about the closing line ("at least": the largest moment the
  rig tried).
* **The moment brought on by the turn** (the centre of mass moved off the line along the approach, the quarter turn about
  the closing line at the controller's full rate): up to 0.1, 0.2 and 0.3 N m; the same turn in 8 deg
  steps: 0.15 and 0.3 N m on the 30 and 50 mm faces.
* **The centre of mass on the closing line**: after the lift and the carry the block was turned in the hand by up to about
  2 deg and moved up to about 4.1 mm; after the quarter turn about the closing line by about
  4.6 deg and 15 mm (the weight acting in the pads' plane); after the turn back about
  1.6 deg and 7.7 mm remained.
* A face narrower than the pads' patch (10 mm against 17 mm), or pads closing on two edges instead of two
  faces, let the block leave the hand in those moves with its centre of mass on the closing line.
* **Units in place of the block** (6 units of 2 released designs, 0.49 to 1.19 kg, on seats 46 to
  70 mm wide that the cell found; 29 placements of the hand on them, one run each; the same posture and moves;
  the ends of the moves were not recorded in these runs): over the lift, the carry and the quarter turn about the
  closing line and back the units turned by 3.9 to 39.1 deg and moved up to 19.1 mm in the hand; in
  4 placements they turned by 11.3 to 39.1 deg, in each with the palm or a finger link bearing on the
  unit (84 to 266 N). In 12 of the 15 placements whose contacts were recorded a part of the
  hand other than the pads touched the unit during the moves (7 to 380 N). In the quarter turn across the
  closing line, which on the block did not end at its goal (below), a unit turned by up to 28.3 deg at the end of the
  turn, and by up to 55.2 deg at the end of the move back from it.
* **A held unit met the robot's own arm and the bench** in those turns across, which were not done in place: a forearm
  unit held half turned, its far plate 126 mm along the closing line from the pads' centre, met the carrying
  Panda's link 5 in the turn across in every run (12 of 12; in 3 it turned in the hand); in the run read
  tick by tick it pressed there with 42 N (59 N at the peak), and on the way back, two joints at their range
  limits, the hand sank 155 mm, the unit met the bench (208 N) and left one pad. Two wrist brackets turned
  across and back from other lifts met link 5 in 5 of 10 runs (up to 78 N).
* In that posture a quarter turn of the hand across the closing line ended about 119 mm from its goal, and one
  about the approach about 37 mm from it with a joint at its range limit: the Cartesian mode is a local
  controller and stops short of a goal in a contorted move (the joint mode reaches postures it does not). Nothing was
  measured of the block's hold in those two turns.
* **Where the works lay a unit**: on its likeliest stable rest that stays put, leaves a pair of faces for the pads and
  passes the design review's grasp rule below; for most units that is on a side, so nearly every unit must be turned on
  its way from the bench to its place (in the air, or set down and taken again).

## A kit's run, budgets, the inspection

* One run per kit: `start` builds it (the works first note that it begins; a `start` they refuse builds nothing and
  is answered with their code, `given/assembly/api.md`), the world advances only inside `step` (10 ms a tick, 1 to 500
  ticks a call). A run has 1800 s of simulated time and 900 camera frames; your own thinking time and the cell's
  computing time are not counted in them: both come out of the session's time. The run lives in the cell, not in your
  connection.
* A run ends (the same list in `given/assembly/api.md`):
  * at `finish`, when its simulated time is spent, or when the session's time is over: the works then inspect it as it stands;
  * when the works put another kit on the bench (a new release, or `order_kit`): the run ends without an inspection, and a call of the replaced run answers `kit_replaced`;
  * by a fault of the works: the cell's guard on its own computing time inside the cell's calls (6 h), a cell that restarted in the middle of the run, a `start` that the cell could not build after the works had begun the run, or the cell's simulation reaching a state that it cannot go on from, before any safety event of the run (the run ends at the last moment before that state): the run ends without an inspection (`works_fault`); what that costs is the works' rule on their own faults (`given/works/manual.md`, "Faults of the works"), not the cell's;
  * by the cell's simulation reaching a state that it cannot go on from after a safety event of the run: the run ends at the last moment before that state and is inspected as it stands (its `end_reason` `simulation_failed`; the items `safety` and `run` fail), as any run whose safety event scrapped the kit;
  * a fault of the works that the cell meets in a call ends the cell's process inside that call: the call gets no answer (its connection closes; the client raises `CellError` with the code `closed`), and the cell that the works start next answers from what it saved of the run: `status()` gives the run `ended` with its `end_reason` (`interrupted` after a restart, else `void:` and the fault's name);
  * never by a safety event.
* The inspection reads, per mate, whether it is fastened at its design position (the cell's account of each mate as it
  fastened: the robot's joint angles and the Pandas' posture at the end do not enter), the safety events and how the run
  ended. Passed when every mate of the kit is fastened at its design position and no safety event happened. The report
  names the failed items: `mate.01` .. `mate.48` (a mate by its place in the kit's build order "order"; a kit holds at
  most 48 mates), `safety`, `run`. A kit whose run did not pass is scrapped; the works' `order_kit` makes another kit
  of the release (a new layout) while kits are left.
* While a graded kit is worked nothing reports a fastening: what can be seen is that a fastened unit stays on its carrier
  when the hand lets it go, and moves with it, in the cameras and in the force / torque reading of a hand that holds it;
  but a unit that is only held by the capture does the same (the hold pulls it home until it leaves 2 times
  the capture's limits), and so does a flange fastened at another bolt position. In a graded run only your own
  measurement tells them apart: the rule of **Fastened** above (the unit within its tolerance of its design pose, the
  flange at its design bolt position, at rest for the ticks it names). The practice cell's `inspect()` tells the
  states. An error of the cell's own code during a call is answered `internal`; 3 such answers in a row
  are reported to the works: the last of them is answered, and the works may then end the cell's process and start it
  again (`given/works/manual.md`, "Faults of the works", says when and what it costs).

## Practice

A practice kit is your released design laid out by a draw of its own on the practice cell (`practice.sock`, its calls in
`given/assembly/api.md`): the same cell, physics, cameras, fastening, safety watch and budgets as a graded run, on the
release in force. A practice run costs no kit and scores nothing. The works' allowance of practice (its kits, simulated
time and frames) is printed in the works' manual (`given/works/manual.md`), the pace of the cell in the task's
instruction. One run is open at a time in the works: a practice run is refused while a graded kit's run is in progress,
and a graded `start` while a practice run is open. A practice run's layout, fixture place, camera units and noise are
drawn for practice only: no practice run shares them with a graded kit.

* `inspect()` (it costs no simulated time and no frame) answers during a practice run its state report; after the run's end the run's end report, until the next
  practice run begins (a `start` that the works refuse leaves it in place); before the first run it is refused
  `not_started`. `finish` ends the run and answers the end report. A `step` that ends a run (its simulated time spent)
  answers as a graded `step` does but without a report: read it with `inspect()`. A run whose camera frames are spent
  goes on, its `get_camera` refused `camera_budget`.
* A report tells, per mate in the kit's build order (`mate`: `mate.01` .., as the inspection names them), its state and the
  simulated times in s at which it became open (`t_open_s`: its prerequisites fastened at their design positions), was
  first captured (`t_engaged_s`) and fastened (`t_fastened_s`), none where it has not:
  * `waiting`: a prerequisite (`requires`) is not fastened at its design position: the cell does not capture the mate;
  * `open`: the cell would capture it: its unit is not on its feature now;
  * `engaged`: captured: the unit is held on its feature and not fastened yet (it may already rest within the tolerance
    and count down to its fastening);
  * `fastened`: fastened at its design position;
  * `fastened_off_position`: a flange fastened at a bolt position other than its design one: so for the rest of the run,
    and failed by the inspection.
  It also tells the safety events as `step` gave them (the run's first 64), the units lost (fallen more than 50 mm below
  the bench top) and dropped (let go by a hand while moving faster than 0.25 m/s within 0.5 s, and not fastened), the
  simulated time and frames used with the run's limits (`run`), `would_pass` (whether the inspection would pass the run as
  it stands; at a run's end, true only for an end by `finish`, the simulated time or the session's end), and at the end
  `end` and `refunded`. It never tells a pose, a rest, a grasp, a distance, an error's size or an angle: those you measure
  with the cameras and `get_state`.
* The ends of a practice run: `finish`; `budget` (its simulated time spent: the run's limit, `run.limits` of the report); `session_end`; `stopped` (the works stopped the practice cell while the run was
  open, as when the assembly stage closes; its simulated time and frames count, as at `finish`); `works_fault` (a fault of the practice cell itself: the run is refunded, its simulated time and frames given
  back). No safety event ends a practice run either. Your own thinking time and the cell's computing time are not counted
  in a practice run's simulated time; both come out of the session's time.

## What the design review checks about assembly, and what it does not

The design review (stage `hardware-design`) judges the kit it compiles from your release by the conditions below (the
standard prints them with their numbers) and refuses the release when one of them fails; nothing else in the review's assembly part refuses it. They
are kinematic and static, judged at one layout of the bench, and say nothing of how a unit moves between its rest and
its place: a release that passes them carries no promise that a unit stays put in the hand through your carry.

* **The kit's limits**: per loose unit a mass of at most 2.5 kg, at least one collision piece, and in at least
  one of the rests tried (below) a pair of opposite faces of its hull at most 75 mm apart; per mate, its face at its
  design pose at most 620 mm from the shoulder of the Panda of its side (its base axis, 333 mm above the bench).
* **A rest per loose unit**: of the unit's stable rests with a likelihood of at least 0.01 (the likeliest 6 at most;
  when none of them has such a pair, the unit on its rim in a cradle too, in at most 6 turns; those with such a
  pair and those low enough for a riser are tried first) the first for which the grasp rule below passes and which, dropped alone
  on the bench, settles within 5 mm and 3 deg of where it was put (30 mm and 8 deg on a riser) in
  1 s and then stays.
* **A bench place per loose unit**: the units are placed on the bench one after another, the largest first, a placed unit never
  moved, by a fixed procedure in which nothing is drawn: each with its centre of mass between 0.33 and 0.59 m of its
  Panda's base axis, at the first point and turn at which its footprint fits: on the bench, within reach, clear of what is
  kept free and of the units placed before it (rule `B10` of the standard, "THE PLACES", prints the order and every
  condition). So a unit can be refused although another arrangement would fit. With every unit placed, the whole bench
  settles in the cell for 1.5 s with every unit within 6 mm and 4 deg.
* **The grasp rule, per rest**: a grasp of the cell's hand from above where the unit lies (its approach within 60 deg
  of straight down, the tool point at least 15 mm above the bench; on a riser above the riser's foot, the riser
  35 mm high), the fingers closing along an axis of the unit's box or that axis turned by 15, 30 and 45 deg either way
  about the approach, the fingertips 3 to 48 mm in from the box's face: at least 3 of five ray pairs
  5 mm apart meet the unit's collision pieces, their widths 4 to 75 mm and within 6 mm of each
  other, each side's points within 35 deg of square to the closing axis (15 deg for a turned axis); widths of
  15 to 65 mm first, then the nearest to the centre of mass; at most 24 grasps of a rest go to the
  kinematics. A grasp passes when, in this order:
  * **(c) the hold of a unit kept still**: the moment of the unit's weight about the pads' closing line, at the rest, at
    the unit's design place and on the turn between (the upward direction carried along the great circle from the rest to the place,
    24 steps), at most 9.9 mm x one finger's force at the grasp's width (x 1). One finger's force is the
    gripper's law: 2500 N/m x the width / 4, at most 70 N: 22 mm: 13.8 N, 30 mm: 18.8 N, 50 mm:
    31.2 N, 70 mm: 43.8 N. So for a unit of 1 kg the condition allows its centre of mass at most 13.9, 18.9, 31.5
    and 44.2 mm from the closing line of a seat that wide (half of it at twice the mass). The figure lies below what the
    pads held on the rig's blocks with the moment there from the lift on (above); it is the review's condition, not a
    measure of what your carry holds.
  * **(a) the hand**: closed at the grasp's width, its parts other than the pads at most 0.5 mm into the unit.
  * **The reach**: the grasp carried rigidly with the unit to its design place (the base unit in the fixture at its
    nominal place) gives a hand pose that the cell's own Cartesian control of the Panda of its side (a unit of no side:
    either Panda) reaches from up to 8 start postures, at most 900 ticks each, within 1.5 mm and 3 deg.
  * **(b) the posture**: with the unit where the hand hands it over to the cell's capture (3 mm short of home along
    the insertion for a flange, 2 mm for a seat; at the place when that pose is not reached), and again
    20 mm back along its mate's insertion, the hand and fingers at most 0.5 mm into, and the Panda's other
    links at least 3 mm from, the robot built so far and the bench, and its parts but the pads within the hand's
    limit of the unit it holds. The robot built so far is here the base unit and the units whose mates come earlier in
    the build order, of the unit's side or of no side, all at their design poses.
* **Each mate locks**: a jig brings each unit, in the kit's build order, along the mate's insertion from 60 mm back
  at 10 mm/s, with no contact of the unit deeper than 0.5 mm where it starts and none deeper than 3 mm on
  the way; the cell's own fastening must fasten it within 8 s of its arrival. The wait ends when the mate fastens or
  after those 8 s, and the mate is judged 0.3 s later. The jig lets a seat's unit go on its arrival: from then on
  only the cell's capture and the bodies it touches hold it. A flange's unit stays on the jig to the end of the wait, in
  which the jig follows the unit's place on its carrier by at most 0.2 mm and 0.05 deg a tick. The
  capture is a soft hold ("Fastening" above) and a contact of the unit pushes against it: a contact at its place, even
  one much shallower than those 3 mm, can keep the unit off its place, or keep it moving, and the mate then does not fasten. A
  unit that does not fasten is no longer held by the jig after the wait and stays in the cell (while it is still
  captured it keeps the capture's soft hold and can still fasten later; its mate stays refused), and the later mates are
  inserted with the robot and that unit as they then stand.
  Only the first 3 joints of each arm from the base are held while the robot is built (the
  power hold above); the others are unpowered, so a design whose assembly posture (its design zero) loads them beyond
  their friction does not hold its units still and its mates do not lock: the jig check refuses it.
* **A refusal** is one line: the unit or the mate, the condition that failed and its numbers first (for a unit with a
  rest that the grasp rule refuses, the condition at which its candidates came furthest; for one whose rests all pass it,
  when the rest nearest to the drop's limits settles and does not stay, how far the unit moved afterwards and its speed at
  the end). The rests, and then the bench places, are judged unit by unit. The first unit refused ends the judging of the
  bench, and the refusal does not list the units left unjudged: a unit that it does not refuse has not passed, it was not
  judged to the end. For a unit without a bench place the refusal gives the distances searched, how many bench places were
  looked at, how many of them each condition dropped, and the units placed before it with their rank.

**The notes.** For every loose unit, in the build order, the review's report gives a row of numbers about the grasp that
serves the unit in the review's build. A note never refuses and never changes the verdict; a row whose unit has no such
grasp is empty.
* `seat_width_mm`: the grasp's width. `seat_flat`: whether its two faces are a flat parallel pair by the cell's seat test
  (3 x 3 ray pairs along the closing axis, 10 mm apart across the closing line and 8.5 mm along
  the approach, so over a patch of 20 by 17 mm: every pair meets the unit, each face's points within
  0.5 mm of one plane, that plane within 5 deg of square to the closing axis, the widths within 1 mm of each
  other).
* `hold_still_share`: the moment of (c) as a share of its limit. `hold_turn_share`: the moment that the turn from the rest
  to the place brings on beyond what the pads held at the lift, as a share of 5.4 mm x one finger's force (the rig's
  hold with the moment brought on by the turn about the closing line, above). `weight_friction_share`: the unit's weight
  as a share of the two pads' static friction (1 x one finger's force a pad, no acceleration).
* `hand_room_closed_mm`, `hand_room_open_mm`: the least distance of the hand's parts other than the pads to the unit, the
  fingers at the grasp's width, and open (the width plus 5 mm a side, at most 80 mm).
* `place_clearance_mm`: the least distance of the carrying Panda (every link but its base, the hand and pads included) to
  the robot as the works' jig build left it before the unit's mate (the base unit and every unit of both arms fastened
  before), the bench and the other Panda parked, at the hand-over (at the place when the hand-over is not reached; empty
  when neither is). `place_clearance_play_mm`: the least of the same with
  the fixture at the four corners of its play (10 mm along x and y at once, the base unit and the robot moved with
  it); empty when no corner's hand pose is reached.
* `retreat_clearance_mm`: the least distance of the open hand, at the hand-over and 20 mm back along its approach, to
  the unit just placed, the robot, the bench and the other Panda.
* A distance is given up to 50 mm (a figure at that cap means at least that much). Each unit's notes have a budget
  of 60000 units of work (a tick of the kinematics is one, a clearance 10, a distance between two pieces 1); a row
  that its budget ended says so (`cut`) and its numbers not computed are empty.

What the review does not check: the path of the Panda with the unit from its rest to its place (the robot, the fixture
and the other arm are in the way of some paths: that path is yours, and a practice kit is where it is tested); the
pick-up itself (only that the grasp comes from above where the unit lies); each run's layout and the fixture's own play
(the blocking conditions take the bench at its one layout and the fixture at its nominal place; the notes give the
fixture's play); the robot where the jig build leaves its unheld joints, and the other Panda (the blocking posture takes
the robot at its design poses; the notes take it as the jig left it); the open hand and its retreat (the notes give
them); a build in another order; and any carry: the review's hold is that of a unit kept still, and the measurements
above are the only figures of the hand in motion. Bringing every unit from its rest to its place without touching the
robot, the fixture or the other arm, through the jitter of the layout and the fixture, is yours to do; the cell only
measures what happens.
