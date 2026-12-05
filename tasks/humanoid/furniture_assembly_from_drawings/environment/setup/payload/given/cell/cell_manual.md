# The assembly cell: the customer's room, two Unitree G1 humanoids, the rules

This is the integrator's description of the robot cell your program drives. Everything stated here as exact is exact;
everything else (where each part is, which way it faces, the robots' start poses, sensor noise) must be measured in
each episode. The cell never reports part poses, part identities, joint states of the furniture or any fastening.

## 1. The room (exact survey)

Room frame: origin at the south-west floor corner, **x east, y north, z up**, metres, radians, quaternions `w x y z`.

| item | geometry |
|---|---|
| floor | z = 0, oak planks |
| walls | inner faces at x = 0, x = 6.0, y = 0, y = 5.0; 2.6 m high, plaster, the ceiling at z = 2.6; door opening in the south wall for 4.80 <= x <= 5.70, 2.05 m high, onto a hallway; window in the east wall for 1.60 <= y <= 3.00, 0.90 <= z <= 2.10: a white frame and clear glass set into the wall (6.03 <= x <= 6.10), the street outside |
| drawn only (no obstacles: nothing collides with them or rests on them) | white skirting along the walls, 8 cm high and 1.2 cm deep; a window board under the window, 5.94 <= x <= 6.0, 1.55 <= y <= 3.05, 0.875 <= z <= 0.90, with a small potted plant on it at about (5.98, 2.75) that reaches to x = 5.84 and z = 1.21; framed pictures on the north wall (two, 0.73 x 0.57 m, centred at x = 1.25 and x = 2.15, z = 1.25), on the west wall (centred at y = 4.25, z = 1.05) and on the south wall (centred at x = 2.55, z = 1.10), and a wall clock on the north wall (centred at x = 4.95, z = 1.75), all within 5 cm of their walls; two ceiling light panels, 1 m square, centred at (1.8, 2.0) and (4.0, 2.2) |
| base cabinet (the customer's, fixed) | a box, centre of its footprint (3.40, 3.30), size 0.80 (x) x 0.36 (y) x 0.45 (z): it spans 3.00 <= x <= 3.80, 3.12 <= y <= 3.48, 0 <= z <= 0.45 |
| panel cart (fixed) | three grooves running east-west, centred at y = 1.15, 2.15 and 3.15, each on its own bed block 0.90 (x) x 0.16 (y) x 0.45 (z) centred at x = 1.05; each groove is two rails 0.90 x 0.03 x 0.05 m on the bed, the gap between them = the board's thickness + 4 mm |
| kitting table (fixed) | top centre (4.20, 1.60), 2.50 (x) x 0.50 (y) x 0.03 m, top surface at z = 0.72; four square legs 0.05 x 0.05 m from the floor to the top (0 <= z <= 0.69), centred at x = 3.00 and 5.40, y = 1.40 and 1.80 (5 cm in from the top's edges); two battens along x on the top, 0.04 m wide and 0.05 m high, centred at y = 1.565 and y = 1.635. `describe()` and `describe.json` (`room.kitting_table`) list the top and the battens only |
| couch (the customer's, fixed) | a leather two-seater against the east wall, seat towards the west, within 5.09 <= x <= 5.95, 3.36 <= y <= 4.94 (the drawn couch to within 2 mm); its collision envelope is four boxes on four legs: seat 5.09 <= x <= 5.75, 3.49 <= y <= 4.81, 0.16 <= z <= 0.48; back 5.75 <= x <= 5.95, 3.49 <= y <= 4.81, 0.16 <= z <= 0.94; arms 5.09 <= x <= 5.95, 0.16 <= z <= 0.72, one for 3.36 <= y <= 3.49, one for 4.81 <= y <= 4.94; legs 0.035 x 0.035 x 0.16 m centred at (5.12, 3.39), (5.12, 4.91), (5.93, 3.39) and (5.93, 4.91) |
| plant (the customer's, fixed) | a potted plant with broad leaves in the north-west corner; its collision envelope is two upright cylinders: the pot, radius 0.13, axis at (0.51, 4.51), 0 <= z <= 0.25; the foliage, radius 0.40, axis at (0.45, 4.55), 0.25 <= z <= 1.62 (the drawn leaves reach up to 8 cm beyond it, the pot's rim 2 cm) |
| rug (the customer's) | a grey rug with rounded corners, flat on the floor in front of the couch, 1.27 (x) x 1.52 (y) x 0.01 m centred at (4.85, 4.15): 4.215 <= x <= 5.485, 3.39 <= y <= 4.91; drawn only, it is no obstacle and supports nothing (whatever is put on it rests on the floor) |

The drawings' floor plan shows the bookcase's place.

## 2. The flat-pack as delivered

The bookcase's parts are in the room, unpacked, and apart from the fixed items of section 1 nothing else is: the
**tall boards** stand upright in the panel cart's grooves, one per groove, each on its bottom edge, its long horizontal
side along the groove; which board stands in which groove and which of its faces looks north vary per episode, and a
board may lean slightly in its groove.
The **other boards** lie flat on the kitting table's battens, spread along the table, a front edge towards the north or
the south, positions and headings varying by a few centimetres / degrees per episode.

Materials: particleboard (18 mm boards) 650 kg/m^3 with white melamine faces, raw (light brown) edges except the
white edge banding the drawings mark; hardboard (6 mm) 900 kg/m^3, one white face, one raw (brown) face. Holes show as
dark dots, pre-installed dowels as wooden pegs.

## 3. The robots

Two Unitree G1 humanoids (29 DoF with Dex3-1 hands), named **`a`** and **`b`**, each starting near the south wall
(roughly x 1.9 and 3.2, y 0.55, facing north; the exact start varies per episode). The model is MuJoCo Menagerie's
`unitree_g1/g1_with_hands.xml` (copy in `~/given/robot/unitree_g1/`, BSD-3-Clause) with the cell's modifications:

* **Locomotion controller.** The pelvis rides four base joints: `base_x`, `base_y` (room x / y), `base_yaw` and
  `base_z`, driven by force-limited servos (x / y 300 N, yaw 150 N m) that the robot's own locomotion controller
  commands; the legs are posed from the stand height and do not touch the floor (no balance falls are simulated). You
  command the base by velocity or by a goal pose (section 5). A robot obstructed by furniture is held back by it while
  its servos keep pushing towards their target (with at most the forces above); its controller does not wind up beyond
  5 cm / 0.1 rad (the same 5 cm limit also acts on a fast robot that nothing obstructs: section 5).
* **Legs in the camera images.** The cameras draw each robot's legs stepping while its base travels or turns: a
  walking animation that follows the base (the feet are set down and stay put while the pelvis passes over them,
  rolling heel to toe; a foot the leg cannot reach flat rolls over its heel or toe). Small base moves (a few
  centimetres, a turn of up to about 20 degrees) are taken up by the planted legs without a step, and a robot that
  stops stands on the feet where they last stepped, on the floor (or on the rug). The animation is drawn only, in the
  colour and the depth images alike; nothing above the hips changes in them (the pelvis, the torso, the arms, the head
  and the head camera are where the physics has them). The physics keeps the posed legs: their colliders stay as posed
  and the drawn legs touch nothing (while a robot walks, a drawn foot can be up to about 35 cm from its collider), and
  nothing the program reads changes.
* **Stand height** (pelvis height above the floor) 0.48 - 0.80 m, nominal 0.793 m; lower means a squat (the knees go
  forward).
* Every robot body is gravity-compensated; payloads are not: a held board loads the arms, the waist and the base.
* Joints: waist yaw / roll / pitch, 7 per arm (shoulder pitch, roll, yaw, elbow, wrist roll, pitch, yaw), 7 per hand;
  ranges as in the model (`describe()` lists them). Torque limits as in the model (shoulders / elbow / wrist roll
  25 N m, wrist pitch / yaw 5 N m, waist roll / pitch 50 N m).
* **Collision:** body links carry primitive colliders: those of Menagerie's `g1_mjlab.xml` except its two hand capsules
  (capsules, and a sphere on the pelvis and one on the head) and, kept from `g1_with_hands.xml`, four spheres of 5 mm
  radius near the corners of each sole (they stand up to 8 mm out of the foot's capsules) and a cylinder on each
  `shoulder_pitch_link` and `shoulder_roll_link`; `g1_with_hands.xml`'s collision meshes are not used. Robots collide
  with the furniture, the walls, the parts and each other, never with themselves or the floor.
  **The hands (the `wrist_yaw_link` and the finger links) carry no contact**: grasping is the cell's grip rule
  (section 4), not finger contact.
* **Grasp site** of each hand, `<side>_grasp`: in the `<side>_wrist_yaw_link` frame at (0.150, -0.046, 0) for the left
  hand and (0.150, +0.046, 0) for the right hand, with the link's axes: **x = approach** (along the fingers), **y = pinch
  axis**, z = x cross y. The left hand's fingers lie on its +y side, the right hand's on its -y side; a board edge held in
  a grip sits at the grasp site with the board's thickness along the pinch axis.
* **Head camera** `head`: an RGB-D camera on `torso_link` at (0.0576, 0.0175, 0.4299) with the optical axis along the
  link's +x pitched down by 0.8308 rad (the D435 mount of the Unitree URDF); it moves with the waist.

## 4. Grip rule (hands)

Closing a hand (`"close"`) engages a grip on a board when, at that instant, the hand's grasp site straddles an edge of
that board: the board's thickness direction within 35 deg of the pinch axis, the grasp site within the board's slab
(at most 15 mm outside its faces), and the site inside the board's outline at most 45 mm from one of its edges (and
not within 5 mm of a corner along that edge). The board is then held rigidly at the relative pose of that instant
until the hand opens or the grip slips. A closed hand that straddled nothing holds nothing (open it and close it
again to retry). Grip limits: a board held by **one** hand slips when the hand's load exceeds **30 N** or its torque
about the grasp site exceeds **2.5 N m**; a board held by **k >= 2** hands (of one or both robots) slips from all of them
when its net load per hand (the weight plus whatever pushes on it, shared by k) exceeds **30 N**; an excess must last
50 ms. A slipped board falls. The hand's tactile reading (`get_state()`: `tactile_N`) is its share of the held board's
load (0 when it holds nothing).

## 5. Control (each 10 ms tick)

* Base: `base_velocity` [vx, vy, wz] in the robot's heading frame (x forward, y left; limits 0.5, 0.3 m/s, 0.8 rad/s;
  accelerations 0.8, 0.8 m/s^2, 1.5 rad/s^2), held until replaced; or `base_goal` [x, y, yaw] in the room: a
  proportional approach (gain 1.2 /s, no obstacle avoidance) that stops within 5 mm / 0.01 rad. Each tick the
  remaining offset to the goal is taken in the robot's present heading frame, and its forward, sideways and turn parts,
  each times the gain, are limited separately, each to its own speed and acceleration limit above, so the path is not
  the straight line to the goal unless the limits hold both back in the same proportion (a move along one of the two
  axes without a turn is straight); a turn during the move can bend it further. For a move that starts at rest, over
  all directions and turns, the path (the pelvis and its commanded target alike) leaves the straight line by at most
  1.5 cm on a move of up to 0.25 m, 3.5 cm up to 0.5 m, 17 cm up to 1 m, 53 cm up to 2 m and 0.29 of the length on longer
  moves (without a turn: 14 cm up to 1 m, 42 cm up to 2 m); these figures are bounds. They hold for a goal sent while
  the pelvis rests on its commanded target, on a robot that nothing obstructs, that stands in the posture every episode
  starts in (the stand height, the waist and the arms as at the start) and that moves nothing but its base (no
  stand-height, waist or arm move) until the goal's move has ended. In another posture they can be exceeded (for example
  by about 1 mm on a move of up to 0.5 m with a 2.6 kg board hanging from each hand, the arms held out straight and the
  waist turned a quarter turn and bent forward). `base_moving` reads false as soon as the commanded velocity is zero,
  which can be before the pelvis is at rest: it may still be closing on its target, by millimetres after a goal sent at
  rest is reached, a goal is cancelled or a velocity command is replaced by zero, and by up to 5 cm after a goal that
  was sent while the base still moved is reached (the controller counts a goal as reached as soon as its target is
  within 5 mm and 0.01 rad of the goal, whatever the speed, and sets the commanded velocity to zero in that tick). A
  goal sent then can exceed these bounds, by millimetres in the first case and by centimetres in the second; on such a
  robot, a goal sent after one second in which `base_moving` has read false, no base command was sent and the stand
  height, the waist and the arms were at rest stays within them. A goal whose heading is opposite to the robot's
  heading, exactly or to within a fraction of a degree, can turn either way: the controller turns by the sign of the
  difference between the goal's heading and the heading of the pelvis' commanded target, taken between minus and plus
  half a turn. A goal sent while the base still moves (`base_moving` true) starts from the present commanded velocity,
  which changes only within the acceleration limits, except that it is zero at once when a goal is reached, and its
  forward and sideways parts are halved where the 5 cm limit acts; its path can then leave the straight line by up to
  0.3 m more. `stand_height` moves at 0.15 m/s.
* Base speed: the controller keeps the pelvis' commanded target at most 5 cm ahead of the measured pelvis (section 3),
  and the pelvis trails its target the more the faster it moves, so this limit also acts on a robot that nothing
  obstructs: from a commanded speed of about 0.49 m/s along or near the room's y axis and from about 0.54 m/s in every
  direction after a start from rest (about 0.50 and 0.56 m/s when the speed is reached gradually), under a velocity
  command and a goal alike. Each time the limit acts, the controller halves the forward and sideways parts of the
  commanded velocity together, and they build up again within their acceleration limits. The base then moves slower than
  its limits, and a goal's path differs from the one the rule above gives, by centimetres on a 1 m move and by up to
  about 0.2 m on 2 m and 0.3 m on 3 m (the bounds above hold for it). Under a held velocity command without a turn that
  the limit acts on, the base keeps 0.40 to 0.46 m/s on average: for example about 0.43 to 0.46 m/s, a few degrees
  further sideways, under (0.5, 0.3, 0) or (0.5, -0.3, 0) instead of 0.58 m/s, and 0.40 m/s under 0.5 m/s forward along
  the room's y axis.
* Waist: joint targets [yaw, roll, pitch], at most 0.8 rad/s.
* Arms: either joint targets (`q`, 7 values) or a grasp-site pose target (`pose` [x, y, z, qw, qx, qy, qz]) in the
  robot's **base frame** (origin on the floor under the pelvis, x along the heading, z up; the default) or in the
  **room frame**. A pose target is solved by the cell's damped-least-squares IK over the arm's 7 joints (base, waist and
  legs as they are), with a seeded global solve when the target is new. `path: "line"` (default) moves the commanded
  grasp-site pose on a straight line, from the arm's previous pose target if that was given in the same frame (reached
  or not; a joint target in between clears it), otherwise from the grasp site's present pose, with a minimum-jerk timing
  (on average at most 0.16 m/s and 0.63 rad/s, peaks at most 0.30 m/s and 1.2 rad/s, peak accelerations at most 1 m/s^2
  and 4 rad/s^2, at least 0.25 s); the controller does not match the durations of the two arms' lines, also when both
  arms are commanded in one `command` call; in such a call a line can take a longer duration, never a shorter one, when
  the other arm's present or previous pose target was given with `path: "joint"`. `path: "joint"` moves in joint space
  to the target's IK solution. The arm's servo targets follow every joint target, a line's IK solution too, at most at
  1.5 rad/s and, while they speed up and while they slow down towards their target, with 6 rad/s^2 per joint (each also
  aims for no more than the speed from which it can stop on its target at that rate, and in the tick in which it reaches
  the target it stops at once), so on a line the grasp site itself trails the commanded pose and leaves the straight
  line: wherever the IK solution turns a joint faster than 1.5 rad/s, and by millimetres also at lower joint speeds
  (0.3 to 23 mm on the 28 such lines among the 72 lines of 3 to 20 cm measured from the three postures below). Where the
  IK solution turns a joint faster than 1.5 rad/s, the grasp site's speed can also exceed the figures above, as it can
  when a line starts at a previous target the arm had not reached. How far depends on the posture and the direction. For
  example, for the left arm with the orientation kept: from the posture every episode starts in (left arm joints
  0.30, 0.25, 0, 1.10, 0, 0, 0), a 5 cm line straight up leaves the line by up to 9 cm, the grasp site moving at up to
  about 0.5 m/s, a 20 cm line up by up to 16 cm, a 5 cm line forward by under 1 mm; from the joint posture
  (0, 0.2, 0, -0.4, 0, 0, 0) (the elbow bent, the grasp site 0.33 m in front at z = 1.01 m in the base frame), 10 cm
  lines along the base frame's six axis directions by 3 to 18 mm; from (-0.6, 0.3, 0.3, 0, 0, 0, 0) (the grasp site
  0.40 m in front) a 10 cm line forward by up to 13 cm (its target pose lies 14 mm beyond the arm's reach, so the line
  ends short). An unreachable target leaves the arm where the IK gets closest (`get_state()`: `ik_residual` [position m,
  rotation rad]).
* Hands: `"open"` or `"close"` (the Dex3-1 open / pinch synergies; closing applies the grip rule once).

## 6. Sensors

* `get_state()`: per robot the localised base pose [x, y, yaw] (LiDAR localisation against the surveyed room:
  independent noise of about 3 mm and 0.2 deg per reading), the stand height, whether the controller is moving the base
  (`base_moving`: its commanded base velocity is not zero), all waist, arm and hand joint angles (exact encoders), per
  hand `closed`, `tactile_N`, the grasp site's pose in the robot's base frame (exact kinematics) and the IK residual of
  a pose target. `base_moving` is no arrival or contact signal: under a goal it stays true while an obstructed robot is
  held more than about 5.5 cm or 0.11 rad short of the goal, and it is false while the controller counts the goal as
  reached (its target within 5 mm / 0.01 rad of the goal), also when the robot is held up to that far short of the goal
  and its servos still push (with up to their force limits); under a velocity command other than zero it stays true
  whatever holds the robot (exactly: it is true while the commanded velocity's norm, m/s and rad/s together, is above
  0.0001; so a velocity command of 0.0001 or less reads as zero, and on a robot held 5 cm behind its target, where the
  5 cm limit of section 5 halves the forward and sideways parts of the commanded velocity in every tick, so does a
  command of up to 0.0002 m/s forward and sideways without a turn); the flag is the commanded velocity's, so it can read
  false for a single tick in mid-move when the commanded velocity passes through zero (at a reversal, or under a goal
  sent while the base moved).
* Cameras (`get_camera`): `ceiling_west` and `ceiling_east`, fixed RGB-D cameras 960 x 720 (vertical field of view 72
  deg) whose exact pose and intrinsics `describe()` gives; `a/head` and `b/head`, 640 x 480 (vertical field of view 58
  deg), whose pose in the room at capture time comes with each frame (composed from the localised base pose and the
  exact kinematics). Pinhole, no distortion: fx = fy = (H / 2) / tan(fovy / 2), principal point at the image centre.
  Depth is along the optical axis, registered to the colour pixels, 1 mm quantisation, noise sigma 1.5 mm +
  2.5 mm/m^2 z^2, invalid (0) below 0.28 m (head) / 0.40 m (ceiling), beyond 6 m, on depth discontinuities and on 2 %
  of the pixels at random. Colour is rendered physically based (MuJoCo's Filament renderer) in the room as section 1
  describes it, the same light in every episode: the morning sun shines in through the east window (sharp shadows,
  bright patches on the kitting table and the floor west of the window, which throw a warm light back up into the
  room), the two ceiling panels light the room from above (soft shadows) and the light the room's surfaces reflect
  fills in. Colour carries a per-episode white balance / brightness draw and pixel noise. Colour and depth draw the
  robots' legs as section 3 says (stepping while a base moves).
  **At most 900 frames per episode** over all cameras; rendering is the cell's time, not your program's (section 9).

## 7. How the bookcase holds together (the cell's fastening rules; never reported)

* **Dowel joint.** When every dowel of one end of a board lies within 5 mm of the axis of a distinct hole of a group of
  holes on another board, with axes within 4 deg, and the dowel tips between 3 mm outside the holes and fully in, the
  joint **engages**: the holes pull the board onto the seated pose they define (dowels fully in, faces in contact), the
  way chamfered dowels and a cam fitting would. A joint engaged and seated within 1.5 mm and 1.5 deg, at rest (relative
  speed below 5 mm/s) for 0.3 s, **locks** rigidly. An engaged board pulled 12 mm / 8 deg away is released again. Any
  geometrically matching dowel-hole combination engages, including a wrong one.
* **Back panel.** A back panel lying in a side panel's rabbet within 4 mm across, 8 mm up or down, 3 mm in depth and 3
  deg engages the same way and locks the same way.
* A board may still be held while it engages and locks. A locked board stays where it is when released.

## 8. Safety (a violation makes the episode score 0; the episode goes on)

* a robot link other than the hands pressing on the furniture, the walls or a part with more than 150 N for 0.2 s;
* the two robots touching each other with more than 80 N (the hardest single contact between them counts, not a sum);
* a part's centre moving faster than 3 m/s (for example a thrown board, or one that falls more than about 47 cm);
* a part pressed on another part or the room with more than 400 N for 0.2 s.

Each 0.2 s is counted over whichever robot link (or pair of a part and what it is pressed on) presses hardest at each
tick, so it need not be one link's (or one pair's).

## 9. Budgets per episode

1500 s of simulated time; 3000 s of program time (the episode's wall clock minus the cell's own time inside `step`,
simulating, and inside `get_camera`, rendering: your program's computation and all its other requests count); 120 s
from a reply to the next request (silence) ends the episode; 900 camera frames; at most 500 ticks per `step` call.
