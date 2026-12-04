# Equipment sheets: the cell, the parts, the numbers

What the manuals and drawings of this cell and of the fittings state. A value given with a range is drawn inside that
range, per unit or per episode as the line says; the actual value is not told, and your controller has to find it or
cope with it. A value without a range is the same on every unit. Where a place is given as nominal, the episode puts
the real one around it.

## Frames and the robots

- World frame: z up, metres, radians, seconds; quaternions are (w, x, y, z). The bench top is at z = 0.80 and spans
  x -0.28 to 0.80, y -0.80 to 0.80.
- Two Franka Pandas with their bases at (0, 0.28, 0.80) (`l`, the left arm) and (0, -0.28, 0.80) (`r`), both facing
  +x. The robots' model is the Panda of robosuite 1.5.2, whose files are in the image: `robots/panda/robot.xml` and
  `grippers/panda_gripper.xml` under `/opt/venv/lib/python3.12/site-packages/robosuite/models/assets/`. Each gripper
  is mounted on its arm's body `right_hand`; the tool frame is the gripper's grip site.
- Start posture of both arms (joint angles, rad): 0, -0.35, 0, -2.30, 0, 1.95, 0.785 (pi/4); both grippers open (the
  hands point down).
- Control: 10 Hz. Each arm takes one of the three action shapes in the instruction:
  - **Cartesian step** (7 or 14 numbers): at the start of the step the tool frame's target is set to its pose now,
    moved by (dx, dy, dz) and turned by the rotation vector (drx, dry, drz), both in the world frame. Steps longer
    than 0.03 m or 0.2 rad are shortened to that length. An operational-space impedance controller (the arm's inertia
    and weight compensated, not what the hand holds or pushes) pulls the tool frame toward the target for the step: it
    commands an acceleration of 400 s^-2 times the position error and 200 s^-2 times the orientation error, critically
    damped. A weak pull in its null space moves the joints toward the posture last given (the start posture until one
    is given). The hand is compliant: under a load it lags the target. A joint moving faster than 1.5 rad/s is
    braked.
  - **Joint step** (8 numbers): a gravity-compensated joint position controller (200 N m/rad on the error, 20 N m s/rad
    on the velocity) moves toward the given angles; each joint's target is at most 0.1 rad from its angle now. The
    angles also become the null-space posture.
- Both arms have the Panda gripper, driven as the Franka Hand grasps: `grip` -1 = fully open (80 mm between the
  fingers) ... +1 = closed. Each finger is a position servo (4000 N/m) limited to 70 N, aimed 30 mm past closed at
  `grip` +1, so a closed hand squeezes what it holds with 70 N per finger; between -1 and +1 the aim moves in
  proportion. The finger pads' friction is 1.0 (torsional 0.01 m). The tool frame (`ee_pos`, `ee_quat`) is the grip
  site between the fingertips; in the start posture its x axis is the world's +y (the fingers close along it) and its
  z axis points down.
- Wrist force sensor (both arms): the force (N) and torque (N m) at the wrist, given in the world frame, with noise of
  0.3 N and 0.03 N m. It carries the gripper's own weight (0.52 kg below the sensor: at rest in the start posture an
  empty, open hand reads (0, 0, +5.10) N and no torque; the sensor sits 97 mm from the grip site, along the tool
  frame's z axis) and whatever the hand holds or pushes.

## The parts

- **Pipes.** Copper, 22 mm outside diameter, the ends chamfered 1.5 mm. Pipe A is 0.22-0.30 m long, pipe B 0.19-0.23 m
  (per episode). Both lie loose on the bench roughly along y (each turned by up to 30 deg about z), their axes 11 mm
  above the bench; nothing holds them, and a pipe that is pushed rolls. Nominal centres: A (0.40, 0.24), B (0.58,
  0.18); each episode moves each by up to 15 mm in x and y. A carries a blue band 12 mm wide whose centre is 25 mm from
  one end, its **banded end**; which end is drawn per episode.
- **Elbows.** Two identical 90 deg push-fit elbows, brass with a dark collar at each socket's mouth, on the bench.
  Nominal corners (seen from above): E0 (0.42, -0.24), E1 (0.62, 0.44); each episode moves each by up to 15 mm in x
  and y and turns it by any angle about z. Each elbow either lies flat (its plane horizontal, the corner's centre
  15 mm above the bench) or stands on one socket's mouth (that socket's axis pointing down, the corner's centre 50 mm
  above the bench, the other socket level along the elbow's turn). Per episode at least one elbow stands: both with
  probability 1/2, otherwise one of the two, either alike; a standing elbow stands on either socket alike. An elbow: a
  corner block (38 x 38 x 30 mm) and two sockets at 90 deg, each a barrel 30 mm across whose mouth is 50 mm from the
  corner's centre; the elbow is 30 mm thick everywhere.
- **A socket.** The bore is 22 mm + twice the unit's clearance across and 30 mm deep from the mouth. 4 mm inside the
  mouth sits the O-ring; deeper, at the unit's stop depth, the stop. Nothing on the outside shows the stop depth.
- Friction, as far as the sheets state it: the pipes 0.4; the elbows 0.5; the bench 0.4; the gripper's pads 1.0
  (torsional 0.01 m).

## The push-fit joint

- **Engaging.** A pipe end pressed against a socket's O-ring goes past it only when the end's axial push on the
  O-ring is above the unit's insertion force and the pipe's axis is within 1 deg and 0.5 mm of the socket's axis.
  Otherwise it rests on the O-ring however hard it is pushed.
- **Sliding.** Past the O-ring the pipe moves in the socket only along the socket's axis, against a friction equal to
  the insertion force, up to the stop, and turns about the axis against the unit's turning torque.
- **Home.** The pipe's end within 1 mm of the stop. A home joint locks (the fitting's grip ring): the pipe cannot come
  out any more; it can still advance up to the stop, and it still turns against the turning torque. The grip ring
  gives a little: a locked pipe that is pulled on or loaded can come to rest a little short of where it locked. A
  locked joint counts as home wherever its pipe rests.
- **Coming apart.** A pipe that is not home and is drawn back until its end is less than 3.5 mm inside comes out.
- **Made in the air.** A joint is marked as made on a support if, at the moment its pipe goes past the O-ring or at
  any moment while its pipe advances in the socket (faster than 1 mm/s) until the joint is home, any part connected
  to it (through joints) touches anything other than the two grippers and the other spool parts: the bench, a robot's
  arm links, the hand's body and its wrist camera block, the camera rig. A spool part that touches one of these is
  itself a support for as long as it does, and so is every spool part joined to it or touching it, directly or
  through further spool parts: a connected part that touches such a part marks the joint too (a part that rests on a
  pipe lying on the bench is on the bench). A joint made on a support does not count.
  Once home, a joint is made: nothing that happens to it afterwards marks it, also when its pipe advances further
  (as when the spool is set down on the bench). The mark goes only when the joint comes apart, which a home joint
  cannot.

## What is hidden per unit

| Property | Range |
|---|---|
| Insertion force | 10-25 N |
| Stop depth (from the mouth) | 20-28 mm |
| Turning torque of a joint | 0.5-1.2 N m |
| Bore clearance (radial) | 0.2-0.4 mm |
| Elbow mass | 0.08-0.16 kg |
| Pipe mass per metre | 0.45-0.75 kg/m |

`bench_units.json` gives the three commissioning batches' values. The scored units' are not given.

## The work order and the credit

- The observation's `order` is `{"twist_deg": phi}`, phi 0 or 180.
- The spool: an elbow on A's banded end (call it the B-elbow), B's one end in the B-elbow's other socket, the other
  elbow on A's other end, its free socket turned phi from the B-elbow's B-socket about A's axis pointing from the
  B-elbow to the other elbow (both sockets' outward axes projected on the plane normal to A; the angle runs
  counter-clockwise from the B-socket's to the free socket's when A's axis points at you; 0: the same way, 180:
  opposite ways).
- Credit: 0.2 per joint that is home, made in the air, with every spool part's centre of mass above the bench top
  (at most three); 0.4 more when the spool has the order's shape (the three joints count, the B-elbow on A's banded
  end, the twist within 5 deg).
- The episode ends after 2400 control steps (4 simulated minutes: the cell's cycle time for one spool); or when the
  controller's action says `"done": true` (then both arms are commanded still, their hands as they are, for 20 steps,
  fewer if the cycle time comes first, and the cell is read as it then stands); or at an unstable simulation (an arm
  joint faster than 8 rad/s or a part faster than 5 m/s), which scores 0.

## Cameras

| Camera | Size | Where |
|---|---|---|
| `overhead` | 640 x 480, 62 deg | at (0.30, 0, 2.10) looking at (0.48, 0, 0.80) |
| `front` | 640 x 480, 50 deg | at (-0.35, 0, 1.60) looking at (0.55, 0, 0.90) |
| `side` | 640 x 480, 50 deg | at (0.45, -0.95, 1.25) looking at (0.47, 0, 0.95) |
| `wrist_l`, `wrist_r` | 320 x 240, 75 deg | on each hand, looking along the fingers |

The camera rig can be touched; its boxes (x, y, z in m, from the floor up):
- the mast, 40 mm square at (-0.47, 0), up to z = 2.27;
- the boom, 40 mm square at z = 2.25 (2.23-2.27), from the mast to x = 0.36;
- the overhead camera's body, x 0.272-0.317, y -0.017-0.017, z 2.097-2.167, on a stem 12 mm square at x = 0.274 from
  z 2.155 to the boom;
- the front camera's body, x -0.413 to -0.340, y -0.017-0.017, z 1.585-1.653, on an arm from the mast (x -0.45 to
  -0.401, y -0.028-0.028, z 1.576-1.621);
- the side camera's body, x 0.432-0.467, y -1.018 to -0.945, z 1.232-1.286, on a stand 40 mm square at (0.449, -1.000)
  up to z = 1.234;
- on each hand, a small block at its wrist camera: 24 x 26 x 26 mm, from 6 to 30 mm behind the wrist camera's centre
  along its viewing axis (part of the hand, not of the gripper).

Every observation gives each camera's exact pose and intrinsics (f = (H / 2) / tan(fov / 2), principal point
(W / 2, H / 2)); the images only when the previous action asked for them (the first observation has all five).
Images carry noise of 2 levels (of 255). No depth.
