# Equipment sheets: the cell's numbers

What the manuals and drawings of this cell and of the bay series state. Metres, radians unless stated; world z up. A
value given with a range is drawn inside that range, per bay or per episode as the line says; the actual value is
not told, and your controller has to find it or cope with it. A value without a range is the same on every bay.

## The robot

- A Franka Panda with its parallel gripper; fingers open to 80 mm. Its model is the Panda of robosuite 1.5.2, whose
  files are in the image: `robots/panda/robot.xml` and `grippers/panda_gripper.xml` under
  `/opt/venv/lib/python3.12/site-packages/robosuite/models/assets/`. The gripper's body `right_gripper` is mounted
  on the arm's body `right_hand` at that body's origin, turned as the gripper's own file turns it (its `quat`: -90 deg
  about z), with no other offset.
- Its base sits on a vertical lift at world (0, 0, `lift`), facing +x. The lift's height runs 0.05-1.30 m and its
  set point moves at most 0.01 m per control step (0.1 m/s); a stiff position drive keeps the base at the set point.
  An episode starts with the lift at 0.60 m, the gripper open and the arm in its start posture (joint angles, rad):
  0, -0.35, 0, -2.30, 0, 1.95, 0.785 (pi / 4).
- Control runs at 10 Hz. **Cartesian step.** At the start of the step the gripper site's target is set to its pose
  now, moved by (dx, dy, dz) and turned by the rotation vector (drx, dry, drz), both in the world frame; a move
  longer than 0.03 m or a turn larger than 0.2 rad is shortened to that length. For the step an operational-space
  impedance controller (the arm's and the hand's inertia and weight compensated, not what the hand holds) pulls the
  site toward the target: it commands an acceleration of 400 s^-2 times the position error and 200 s^-2 times the
  orientation error, critically damped. A weak pull in its null space moves the joints toward the posture last given
  (the start posture until one is given). The hand is compliant: under a load it lags the target. A joint moving
  faster than 1.5 rad/s is braked. While the lift moves, the hand's target rides with the base.
- **Joint step.** A gravity-compensated joint position controller (200 N m/rad on the error, 20 N m s/rad on the
  velocity) moves toward the given angles; each joint's target is at most 0.1 rad from its angle now. The angles
  also become the null-space posture.
- **Gripper.** `grip` sets the fingers' opening target: -1 fully open (80 mm), +1 closed; a position drive closes
  them on what is between them, each finger with at most 20 N.
- The gripper site (`ee_pos`) is between the fingertips; its z axis points out of the fingertips and its x axis is
  the fingers' closing axis. The hand is 0.21 m across along the fingers' axis and 0.064 m thick; its palm starts
  0.031 m behind the site; link 6 reaches 0.285 m behind it.
- The wrist force sensor reads the force (N) and the torque (N m) at the gripper's mount on `right_hand`, given in the
  world frame, with noise of 0.3 N and 0.03 N m. It carries the gripper's own weight (the empty hand at rest in the
  start posture reads about +5.1 N along world z and no torque) and whatever the hand holds.
- MuJoCo and the robot's model files are in the image for your own kinematics.

## The bay

- Frame: x into the bay, y to the left as seen from the aisle, z up; origin on the floor at the front plane (the
  lips' outer face), centred on the lanes. Nominal: front plane at world x = 0.50, centred on y = 0, facing the
  robot. Per episode: shifted by up to 0.02 m in x and in y, turned by up to 5 deg about z.
- Three boards; the bottom board's top at 0.26-0.34 m. Each board is 0.02 m thick; above board i the headroom (to the
  underside of the next board, or of the bay's top) is the shelf's product height plus 0.32-0.35 m.
- A lip on each board's front: 0.02 m tall, 0.01 m thick. Usable depth (lip's inner face to the back panel):
  0.24-0.28 m.
- Five lanes per shelf, 0.115-0.13 m apart; lane 2 on the bay's centre line, lane 0 on the right (-y). The bay's
  sides stand 0.17 m beyond the outer lanes' centre lines.
- The uprights are 0.03 m thick and stand outside the bay's width; the back panel is 0.01 m thick; a plinth closes
  the bay from the floor to the bottom board, and a cover 0.02 m thick closes it above the top shelf's headroom.
- A lane's slots: slot 0's front face 12 mm behind the lip's inner face, each next slot 12 mm behind the one in front;
  a lane holds as many slots as have their centre at least 0.06 m in front of the back panel (2-4 by the product's
  depth and the bay's depth). A restocked lane ends with every slot full.
- Where stock stands. In a lane that is not restocked: one unit up to the lane's capacity, from slot 0 back without
  gaps, each unit up to 4 mm behind its slot's place and within 4 mm of the lane's centre line, turned by up to
  0.05 rad from facing out. A restocked lane starts with at least its capacity less three old units (at least one);
  each stands in one of the lane's slots, up to 12 mm behind the slot's place and within 4 mm of the centre line; a
  box faces out within 0.05 rad.
- What the cameras see of the fixture: each board's lip carries a ticket rail with price tickets (each about 52 mm
  wide, one about every 125 mm); the back panel is perforated sheet (5 mm holes on a 25 mm grid).

## The products

Each shelf has one size class and one height (its two SKUs share it). In about half the bays two shelves have the
same class and the same height. Each dimension is 0.92-1.05 times the nominal, drawn per bay (the height once per
class, the footprint per SKU). No two SKUs of a bay share a look (body colour, band colour, logo colour and shape).

| Class | Shape | Size (nominal) | Mass |
|---|---|---|---|
| box | box | 0.05 deep x 0.07 wide x 0.14 tall | 0.25-0.40 kg |
| can | cylinder | 0.066 diameter x 0.122 tall | 0.33-0.42 kg |
| bottle | cylinder | 0.064 diameter x 0.19 tall, with a cap | 0.45-0.65 kg |
| tall box | box | 0.06 x 0.06 x 0.20 | 0.35-0.55 kg |

A box's printed front (its logo) is its -x face in its own frame: a box faces the aisle when its yaw equals the
bay's. No product is more than 0.07 m wide across a box's width or a cylinder's diameter.

**What a hand meets.** A box is a box and a can a plain cylinder, each of its own size as the table and its ranges
give it. A bottle is a plain cylinder of its own diameter over its own height (0.19 m nominal): its drawn shoulder
(from 65 % of that height) and neck (0.45 of the body's diameter at the top) are slimmer than what the hand meets,
and its drawn cap, the 24 mm above that height, gives no resistance. The date label and the print have no
thickness. Friction, as far as the sheets state it: a product on another product 0.6; a product on a
board, a lip, the back panel, the cart, the tote's walls, the floor or a neighbouring bay 1.0; the gripper's pads
on a product 2.0, and against turning about the axis through the pads a torsional friction of 3 mm.

The date code: two seven-segment digits, each 7 mm tall and 4 mm wide with 0.8 mm strokes, 2 mm apart, dark (0.08,
0.08, 0.10) on a light patch 11.5 x 10 mm (0.96, 0.96, 0.93). The digits have the usual seven-segment forms: a 6 with
its top bar and a 9 with its bottom bar, a 7 of the top bar and the two right-hand strokes. The cameras show the code
as a printed label lying flat on the side. Its place is drawn for each unit: on a box, one of its four sides, the patch at least 2 mm in from the side's
vertical edges; on a can or bottle, any angle about its axis; the patch's centre at a height in the unit's upper 70 %
(a bottle's body, not its cap) and its top at least 40 mm under the unit's top; never over the logo (2 mm clear of
the logo's square on a box's front; on a can or bottle, level with the logo, at least atan((logo half + patch half) /
radius) + 0.15 rad round from it). Old units of a box SKU stand face out; cans, bottles and every unit in the tote
stand at any turn (a tote box faces +x or -x within 8 deg).

## The cart and the tote

- The cart is 0.38 x 0.32 m, its top at 0.55 m. The tote (inner 0.34 x 0.27, walls 0.04 m tall and 6 mm thick;
  its floor is the cart's top) is centred at world (0.22, -0.55), as is the cart.
- The tote's units stand upright in a 4 x 2 grid of slots (0.085 m apart along x, 0.17 m along y), each within 4 mm
  of its slot's place along x and along y: the delivery, then extras (units of the bay's other SKUs, not part of the
  delivery) until zero or one slot is free.

## The cameras

| Camera | Size | Vertical field of view | Mount |
|---|---|---|---|
| `left`, `right` | 400 x 300 | 60 deg | the lift's carriage, at (0.15, ±0.40, 0.42) from the base, looking at (0.66, 0, 0.28) from the base |
| `wrist` | 256 x 192 | 75 deg | the hand |
| `overview` | 640 x 480 | 55 deg | fixed at world (-0.55, 0.55, 1.75), looking at (0.66, 0, 0.85) |

Images carry sensor noise (a standard deviation of 2 levels of 255). Every observation gives each camera's exact pose
and intrinsics (f = (H / 2) / tan(fov / 2), principal point (W / 2, H / 2), no distortion). The catalog image of a
SKU (128 x 128): the unit alone on a grey ground, without a date code and without noise, seen by a camera 0.45 m in
front of the unit's vertical centre line on the side of its printed front, 2 cm above the unit's middle height and
aimed at the unit's centre, with a 35 deg field of view.

## The episode

- A unit is a bay design and its six SKUs; an episode on it draws the bay's pose, `today` (20-70), the planogram
  (each lane's SKU), three lanes to restock of three different SKUs, two of them on one shelf and one on another
  (each with one old unit up to its capacity; the delivery fills it once its expired units are gone), the other
  lanes' stock (faced, in date order), the tote's contents, every unit's code and the noise.
- Graded episodes (and the commissioning bays' development episodes) are those in which the tote alone is not
  enough: with every unit known, no sequence that sets a unit down in a lane only at its final place restocks every
  lane, while a strategy that reads a unit only once it is out of its lane can restock them all.
- Codes: an old unit's day number is today to today + 14, or, expired, today - 9 to today - 1; a delivered unit's
  is mostly today + 2 to today + 24, but may be earlier than an old unit's. In at least two of the three lanes the
  codes matter (an expired unit, or a delivered unit earlier than an old one).
- The episode ends on `[0]`, when the step count reaches 9000 (the restocking time allowance: 15 simulated minutes
  at 10 Hz; 20 of the steps are the scene's settling before the first observation: 8,980 actions), or at an
  unstable simulation.
