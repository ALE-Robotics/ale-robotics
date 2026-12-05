# Equipment sheets: the counter, the robots, the jars, the numbers

What the manuals and drawings of this counter state. A value given with a range is drawn inside that range, per unit
or per episode as the line says; the actual value is not told, and your controller has to find it or cope with it. A
value without a range is the same on every counter.

## Frames and the robots

- World frame: z up, metres, radians, seconds; quaternions are (w, x, y, z). The counter top is at z = 0.80 and spans
  x from -0.15 to 0.85 and y from -0.80 to 0.80. It is smooth: a jar slides on it with the jar's own friction (the
  unit's, below), a lid with about 1.0, a piece with about 0.8.
- Two Franka Pandas with their bases at (0, 0.28, 0.80) (`l`, the left arm) and (0, -0.28, 0.80) (`r`), both facing
  +x. The robots' model is the Panda of robosuite 1.5.2, whose files are in the image: `robots/panda/robot.xml` and
  `grippers/panda_gripper.xml` under `/opt/venv/lib/python3.12/site-packages/robosuite/models/assets/`. The gripper
  is mounted on the body `right_hand`. `ee_pos` and `ee_quat` are the pose of the gripper model's site `grip_site`
  (between the finger pads).
- Start posture of both arms (joint angles, rad): 0, -0.35, 0, -2.30, 0, 1.95, 0.785 (pi/4).
- Control at 10 Hz; each control step is 50 physics steps of 2 ms. Each arm takes one of the three action shapes in
  the instruction. Joint angles in an action are clipped to the joints' limits.
- **Cartesian step** (7 or 14 numbers): at the start of the step the hand's target is set to its pose now, moved by
  (dx, dy, dz) and turned by the rotation vector (drx, dry, drz), both in the world frame. Steps longer than 0.03 m
  or 0.2 rad are shortened to that length. An operational-space impedance controller (the arm's inertia and gravity
  compensated) pulls the hand toward the target for the step: it commands an acceleration of 400 s^-2 times the
  position error and 200 s^-2 times the orientation error, critically damped. A weak pull in its null space moves
  the joints toward the posture last given (the start posture until one is given). The hand is compliant: under a
  load it lags the target. A joint moving faster than 1.5 rad/s is braked.
- **Joint step** (8 numbers): a gravity-compensated joint position controller (200 N m/rad on the error,
  20 N m s/rad on the velocity) moves toward the given angles; each joint's target is at most 0.1 rad from its angle
  now.
- **Gripper**: `grip` runs from -1 to +1; the fingers' opening is 0.04 x (1 - grip) metres (80 mm at -1, 40 mm at 0,
  closed at +1). The fingers are position-controlled and take a few steps to arrive. The finger pads' friction is
  2.0.
- **Wrist force sensor**: the force (N) and torque (N m) at the gripper model's site `ft_frame`, given in the world
  frame. It carries the gripper's own weight (about 5.1 N, vertical, on an empty hand at rest). Noise 0.3 N and
  0.03 N m per reading. In each episode each hand's sensor has a zero offset, constant for the episode in the hand's
  own frame (the frame of `ee_quat`): up to 1 N on each force axis and 0.05 N m on each torque axis.

## The jars

- Three per unit, one of each kind. The label band (36 mm tall, centred at 55 % of the jar's height) has the kind's
  colour: `sugar` white, `mint` green, `berry` purple. The jar's body is pale blue.
- Places: x = 0.55 +- 0.02, y = 0.17, 0 and -0.17, each +- 0.01; which jar stands at which place is drawn per episode.
- A jar is an open container: a 4 mm wall, a 12 mm floor, a shoulder 4 mm deep at the top, and a neck as wide as the
  lid's inside (lid radius - 4 mm outside, lid radius - 8 mm inside: the mouth) and `turns` x 5 mm tall. A jar's
  centre of mass is on its axis at 40 % of its height.
- Per unit (not told for the scored units; `bench_units.json` gives the three commissioning units' jars):

  | Property | Key in `bench_units.json` | Range |
  |---|---|---|
  | Lid radius | `lid_r` | 0.027, 0.029, 0.031, 0.033 or 0.035 m; the unit's three differ |
  | Body radius | `jar_r` | `lid_r` - (0.001-0.003) m |
  | Height (to the shoulder) | `jar_h` | 0.10-0.14 m |
  | Mass (with its contents) | `mass` | 0.25-0.90 kg |
  | Friction of the jar's surface (jar on counter) | `mu` | 0.4-0.8 |
  | The thread's running torque | `tau` | 0.20-0.80 N m |
  | Turns to free the lid | `turns` | 1, 1.5, 2 or 2.5 |
  | Offset of each camera's pose on file from its nominal pose | (not given) | wrist cameras up to 4 mm and 1.5 deg per axis; fixed cameras up to 20 mm and 2 deg per axis ("Cameras", below) |
  | Error of each fixed camera's pose on file against its true pose | (not given) | up to 5 mm and 0.5 deg per axis; the wrist cameras' poses on file are exact ("Cameras", below) |

  Per episode: where each jar stands, the refill list, the tray's pieces, each wrist sensor's zero offset.

## The lids and the thread

- All lids are red, 20 mm tall, 30 g, friction 1.0; they differ only in radius.
- In the thread a lid turns on the jar's axis and rises 5 mm per turn as it turns counter-clockwise (seen from above).
  Turning it takes the running torque `tau`. At the seat (fully closed) it stops; the torque the seat takes is the
  closing torque.
- After `turns` turns counter-clockwise the lid comes free (a free body).
- A free lid catches on its own jar's thread when all of these hold: its centre is within 3 mm of the neck's axis;
  its bottom is between 2 mm below and 4 mm above the neck's top; it is tilted less than 8 deg from the jar's axis; it
  turns clockwise relative to the jar (faster than 0.05 rad/s); it is within 0.3 rad of the thread's start. A lid that
  has just come free must first leave the neck (more than 3 mm off the axis, or its bottom more than 4 mm above the
  neck's top) before it can catch again. A lid never catches on another jar's thread.
- Seated: the lid within 0.02 rad of the seat. Closing torque window: 0.5-2.5 N m (the largest since the lid last
  caught counts).

## The tray and the pieces

- The tray: inner size 150 x 110 mm, centred at (0.32, -0.42), floor 4 mm, rim 6 mm tall and 8 mm wide (outer size
  166 x 126 mm).
- `sugar`: 16 mm cubes, 4 g, friction 0.8. `mint` and `berry`: capsules 24 mm long and 14 mm across, 3 g, friction
  0.8. Each in its kind's colour.
- The pieces lie on a 4 x 3 grid of cells about 36 x 35 mm (each within 4 mm of its cell's centre), capsules
  lengthwise along y (+- 0.3 rad).
- The tray holds, for each listed kind, the listed count plus 1-2 spare pieces, and 1-2 pieces of the unlisted kind.
- A piece is inside a jar when its centre is within the wall (closer to the jar's axis than `jar_r` - 4 mm) and between
  6 mm above the jar's bottom and the shoulder (`jar_h`). It is in the tray when its centre is over the tray's inside
  and below z = 0.83. It is off the counter when its centre is below z = 0.79 or outside x -0.15 to 0.85 or y -0.80 to
  0.80.

## Cameras

| Name | Size | Nominal pose |
|---|---|---|
| `overhead` | 640 x 480, vertical field of view 55 deg | at (0.62, 0, 1.90) looking at (0.50, 0, 0.80) |
| `front` | 640 x 480, 45 deg | at (1.20, 0, 1.30) looking at (0.50, 0, 0.88) |
| `tray` | 640 x 480, 40 deg | at (0.44, -0.42, 1.22) looking at (0.32, -0.42, 0.80) |
| `wrist_l`, `wrist_r` | 320 x 240, 75 deg | on each hand: the camera `eye_in_hand` of the robot's model (`robots/panda/robot.xml`) |

At their nominal poses the fixed cameras' image x axis is horizontal. Every observation carries each camera's pose `T_world_<cam>` (OpenCV
convention: x right, y down, z forward) and intrinsics `K_<cam>` (f = (H / 2) / tan(fov / 2), principal point
(W / 2, H / 2); exact). Images carry pixel noise (standard deviation 2 levels). There is no depth image.

**No unit's cameras stand at their nominal poses.** A counter's cameras are mounted by hand, and the pose on file is
where that unit's calibration found each camera, not the table's pose:

| Camera | Offset of the pose on file from the nominal pose, in the camera's own frame |
|---|---|
| `wrist_l`, `wrist_r` (against the model's camera on the hand) | up to 4 mm along each axis and 1.5 deg about each axis |
| `overhead`, `front`, `tray` (fixed) | up to 20 mm along each axis and 2 deg about each axis |

The offset is the unit's own (the same in every episode on that unit, different from unit to unit and from every
commissioning bench, not told). The nominal poses say where a camera looks, not where things are.

**The poses are the calibration on file, not the cameras' true poses.** Each counter was calibrated once, and
`T_world_<cam>` is that calibration: the camera's true pose with a fixed error that is the unit's own (the same in
every episode on that unit, different from unit to unit and from every commissioning bench, not told):

| Camera | Error of the pose on file, in the camera's own frame |
|---|---|
| `overhead`, `front`, `tray` (fixed) | up to 5 mm along each axis and 0.5 deg about each axis |
| `wrist_l`, `wrist_r` (the hand-eye calibration: the camera's place on the hand) | none: the pose on file is exact |

The error does not show in the numbers: how far a pose on file lies from the nominal pose is the unit's mounting and
says nothing about how far it lies from the true pose. The intrinsics are exact, and so are `ee_pos`, `ee_quat`,
`q` and the wrist cameras' poses on file. A point on the counter's working height located through a fixed camera's
pose on file is therefore off by millimetres: from the `tray` camera typically 5 mm and up to about 12 mm; from
`overhead` typically 8 mm, more than 14 mm in one unit in twenty and up to about 23 mm; from `front` typically 9 mm
and up to about 30 mm.

The pictures show the counter as the island of a home kitchen (an oak top; the kitchen's units, walls and floor around
it; scenery only), the two robots, the tray with its pieces, and the jars with their labels and lids. The jars are
opaque, and a jar's label is a solid band: through an open mouth a camera sees the label's colour, not the pieces
below it. No shadows are drawn; contact shading darkens where parts meet. The same state and camera give the same
picture, before the noise, on a bench and in the graded run.

## The episode

- At most 12000 control steps (20 simulated minutes). It ends earlier after the action that carries `"done": true`:
  that step is applied, then both hands are commanded open and still for 20 steps, and the counter is read as it then
  stands. Nothing tells the controller whether a jar is done.
- Unstable: an arm joint faster than 8 rad/s, or a jar, lid or piece faster than 5 m/s. The episode ends and scores 0.
- The refill list names two of the three jars by kind, 2-4 pieces each.
- Credit: a listed jar is done when it holds exactly the listed pieces of its kind and nothing else, and is closed
  again (opened in the episode, its own lid seated, closing torque 0.5-2.5 N m). The episode's credit is the done jars
  over the listed jars, halved if the unlisted jar is not as it was, a jar is tilted more than 45 deg or a piece is off
  the counter.
