# Excavation site and work-class ROV: manual

All lengths in metres, angles in radians, forces in newtons, time in seconds unless stated. Every pose below is also
in `~/given/geometry.json` (machine-readable, the same numbers). Frames are right-handed.

## 1. Frames

- **World (chart) frame**: x east, y north, z up; the seabed at the grid is near z = 0. The work order's chart puts
  the grid frame's centre at the world origin with its rails along x and y. **The real grid frame is off its
  charted pose**: its centre within +-0.40 m in x and in y, its heading (rotation about z) within +-12 deg. The
  frame stands level, its base on the seabed (z = 0).
- **Grid (frame-local) coordinates**: origin at the grid frame's centre on the seabed, axes along its rails, z up.
  The work order gives every find's survey position in these coordinates.
- **Vehicle frame**: origin at the vehicle's centre of mass, x forward, y to port (left), z up.
- **Tool frames**: each arm's last link (link 6). x along the tool, y across it (for the grab arm: the direction its
  jaws close along), z = x cross y. At zero joint angles every link frame is parallel to the vehicle frame.
- **Camera frames** follow OpenCV: x right, y down in the image, z along the optical axis.

## 2. The grid frame

- Four rails, round tubes of radius 0.03, their centrelines at grid x = +-1.0 and y = +-1.0, 0.35 above the seabed,
  each running between two corner legs (radius 0.04, at the corners (+-1, +-1), tops 0.40 above the seabed).
- **Tape marks**: orange bands round each rail every 0.25 along it, at -0.75 ... +0.75 from the rail's middle.
- **Calibration boards**: one at each corner, outside the square, on a strut from the corner. Board k (geometry.json
  `frame.boards`) is a checkerboard of `squares` (nx along its x axis, ny along its y axis) of 0.040 m on a white
  plate. Its centre is at (sx 1.30, sy 1.30, 0.22) for the corner (sx, sy); its x axis is horizontal, its z axis (the
  normal) points outward along the corner's diagonal and 35 deg up; the pattern's surface lies 0.0065 in front of the
  centre along the normal. Square (i, j), i = 0..nx-1 along x, j = 0..ny-1 along y, has its centre at
  ((i - (nx-1)/2) 0.04, (j - (ny-1)/2) 0.04) in the board's axes and is dark when i + j is even. Boards: corner
  (+,+) 6 x 4, (-,+) 7 x 4, (-,-) 6 x 5, (+,-) 8 x 4 squares.
- The excavation square lies inside the rails. The silt surface is near z = 0 (undulating by a centimetre or two).
  Beneath the silt, a hard layer at z = -0.45 stops the dredge.

## 3. The vehicle

- **Body**: hull box centre (-0.05, 0, 0.05), half sizes (0.75, 0.48, 0.30); skid box centre (-0.05, 0, -0.35), half
  sizes (0.70, 0.45, 0.10) (its bottom at z = -0.45). These boxes are the body's contact envelope; the body you see
  in the images is cut back inside the hull box at the front, round the arms' mounts. Mass about 1300 kg including its
  added mass. Trimmed slightly buoyant (it rises slowly, by 10-20 N net) and self-righting in roll and pitch.
- **Thrusters**: the action's `thr` is a body-frame force and moment setpoint (Fx, Fy, Fz, Mx, My, Mz), clipped to
  +-(700, 550, 550, 120, 120, 260); the thrusters follow it with a lag of about 0.3 s. The water's drag on the
  hull grows with the speed through the water, partly with its square: at 0.2 m/s of relative water about 65 N in
  surge and 95 N in sway and in heave.
- **Frame clamp**: a saddle under the vehicle's nose (box centre (0.85, 0, -0.38), half sizes (0.03, 0.10, 0.02))
  with two hydraulic jaws. With the saddle sitting on a rail, the rail's centreline is at the **clamp point**
  (0.85, 0, -0.43). `clamp: 1` closes the jaws; they take hold, and hold the vehicle rigidly to the frame, only if
  at the moment they close the rail's centreline passes within 0.04 of the clamp point, the vehicle's y axis is
  within 12 deg of the rail's direction, the clamp point is at least 0.30 from the rail's ends (the corners), and the
  vehicle moves at less than 0.10 m/s. Otherwise they close on nothing (open them again with `clamp: 0` before
  the next try). `vehicle.clamp_engaged` reports whether they hold. `clamp: 0` releases.
- **Skid basket**: a padded basket outboard on the starboard side of the nose; its inner box spans vehicle x 0.40 ..
  1.00, y -1.02 .. -0.56, z -0.30 (the padded floor) .. -0.12 (the rim).
- **Lamps**: two on the vehicle at (0.50, +-0.40, 0.25), aimed forward and down, and one on the grab arm's wrist;
  `lamp` (0..1) sets their level.
- **Battery**: `vehicle.battery` (1 = full). The hotel load drains it all the time; the thrusters and the dredge pump
  more. Empty, the dive is lost (section 9).
- **Tether**: the vehicle must stay within 18 m of its tether's management system, which hangs 6 m above and 2 m
  behind the vehicle's start position.
- **Touching**: the vehicle or an arm striking the grid frame at a speed into it above 0.25 m/s (vehicle) or
  0.30 m/s (an arm) ends the dive. The vehicle's body (anything but the basket's inside) touching a find breaks the
  find. The skid in the silt raises a large plume.

## 4. The arms

Two six-function arms on the vehicle's front face, the **dredge arm** `d` (port, mount (0.72, 0.30, -0.05)) and
the **grab arm** `g` (starboard, mount (0.72, -0.30, -0.05)). Both have the same kinematics (geometry.json `arms`):

| joint | at (in the previous link's frame, zero pose) | axis | limits |
|---|---|---|---|
| 1 slew | the mount | z | -2.0 .. 2.0 |
| 2 shoulder | (0.10, 0, 0) | y | -2.2 .. 1.9 |
| 3 elbow | (0.60, 0, 0) | y | -0.3 .. 2.9 |
| 4 wrist pitch | (0.55, 0, 0) | y | -2.6 .. 2.6 |
| 5 wrist yaw | (0.10, 0, 0) | z | -1.8 .. 1.8 |
| 6 wrist roll | (0.08, 0, 0) | x | -3.1 .. 3.1 |

The **tool point** is at (0.20, 0, 0) in link 6 on both arms. A positive rotation about y turns the arm down.

- The joints are stiff hydraulic position servos; a loaded tool sits off its target by a few millimetres.
- **Cartesian steps** (`{"cart": [dx, dy, dz, drx, dry, drz]}`): the arm's joint targets move by a damped
  least-squares step that moves the tool point by (dx, dy, dz) and turns the tool by the rotation vector
  (drx, dry, drz), both in the **vehicle frame**, clipped to 0.02 and 0.10 per step; a joint at its limit stops
  taking part. The targets accumulate: an all-zero step holds the arm where it is commanded. No inverse kinematics
  beyond this one local step is provided.
- **Joint commands** (`{"joint": [q1..q6]}`): each joint's target moves toward the given angle by at most 0.10 rad
  per step (from its present angle).
- **Wrist force/torque sensor** at link 6's origin, reported in the tool frame: the force and torque the arm exerts
  on the tool. It includes the tool's own mass (about 26 N on the dredge arm, 31 N on the grab arm, turning with
  the tool's attitude), a bias per site (about 1.5 N, 0.08 N m) and noise (0.6 N, 0.03 N m). A load pulling the
  tool down adds to the force that holds it up.
- **Dredge** (arm `d`): a suction nozzle along the tool's x axis, its mouth (radius 0.045) at the tool point.
  `pump` (0..1) sets the suction. It takes silt from a patch of the bed under the mouth a few centimetres across:
  fastest with the mouth on the bed and pointing down, nothing from 0.20 above the bed. A loose site gives up a few
  centimetres of bed per second at full pump under the mouth; how loose is the site's own (cohesion hidden, a factor
  of 2.5 between the loosest and the firmest). Steep walls slump back toward the silt's angle of repose (hidden,
  45-60 deg). The nozzle cannot take the silt from under a find, nor below the hard layer. The spoil goes up a hose
  to the surface; a little of it escapes as a plume (section 6). An **altimeter** in the mouth reports the range
  along the tool's x axis to the first surface (silt, find, frame), 0.012-2.0 (`d.altimeter`, null beyond), noise
  3 mm.
- **Grab** (arm `g`) has two padded jaws closing along the tool's y axis, symmetric about the tool point.
  A negative `grip` drives the opening to 0.32 x |`grip`| metres. A positive command closes the jaws at
  0.15 m/s. The measured opening is `g.jaw`. The commanded squeeze (`grip` x 150 N) applies on first contact
  and on each step holding the find. Reducing it later cannot undo a break. Zero or negative grip releases
  the find. The pads have some give.
- **Grasp rule.** The pads meet the find as their opening crosses its width across the axis plus 4 mm.
  They must close within 25 deg of square to the find's axis. The tool point must be within 0.025 m of that
  axis and inside the grip band along it (section 5). Both fingertips need room. Silt beside each contact
  point may extend at most 0.02 m above it. A misplaced closure can pinch the find and break it above
  40 % of its grip limit.
- **Holding.** A find slips if the load on it exceeds twice the squeeze times its friction coefficient for
  three consecutive physics steps of 4 ms each. Load includes weight in water, inertia and the pull of the
  silt. The friction coefficient varies by find from 0.45 to 0.80.
- **Calibration plate on the grab arm**: a checkerboard of 4 x 3 squares of 0.020 on link 5, centred at (0.02, 0,
  0.055) in link 5's frame, its axes those of link 5, its pattern surface 0.0065 above the centre (facing link 5's
  +z). Square (i, j) as on the boards.

## 5. The finds

Generic ceramic finds of three kinds; the work order lists, for each, an id, its kind, its survey position (grid x,
y; within 0.10 of the truth) and its size (within 10 %).

| kind | shape | sizes | mass (kg) | grip band (along the axis, from the centre) |
|---|---|---|---|---|
| jar | a capsule (radius r 0.055-0.075, straight part 0.16-0.26) with a neck (radius 0.032, 0.05 long, a lip) at one end and a small foot at the other; lies on its side, axis 2-20 deg from horizontal | width 2r | 2.5-5.5 | +-0.6 of the straight half-length |
| bowl | a squat cylinder (radius 0.09-0.12, height 0.06-0.09), axis within 15 deg of vertical | width 2r | 1.0-2.5 | +-0.9 of the half-height |
| sherd | a flat disc fragment (radius 0.07-0.10, thickness 0.020-0.032), its face within 30 deg of horizontal | width 2r | 0.4-1.0 | +-0.9 of the half-thickness |

A find's axis: the jar's long axis, the bowl's and the sherd's axis of symmetry. The jars and bowls are filled with
silt and water (overall density 1350-1800 kg/m^3), the sherds solid (1900-2200). A find is buried with 45-108 % of
its height below the silt surface: some show, some are wholly hidden.

Each find has hidden properties of its own, independent of the other finds and of the site:

- **The silt holds it.** A find bedded in the silt comes free only when the pull on it exceeds its breakout force.
  The breakout force has two parts. The suction along its buried sides: 150-500 N on a fully buried find, falling
  off strongly as the silt round it is taken down, near nothing once it stands free to its base. The suction under
  its base: 8-45 N, which seeps away over 15-60 s (a time of its own) once the silt round it is down to near its
  base. A sideways pull counts for about half as much as a pull straight up. A find that falls back onto the silt
  settles and is held again, lightly.
- **Lift limit.** A pull on a bedded find above its lift limit for three consecutive 4 ms physics steps
  breaks it. The initial limit is 45-160 N and at least 3.5 times the find's weight in water.
  **Every pull weakens it.** A pull starts above 15 % of the present limit and ends below 5 % or when
  the jaws let go. The drop in the limit depends on peak force. A pull near the limit can cost up to
  a quarter of it.
- **Grip limit.** A squeeze above the grip limit of 35-90 N breaks the find. Each find has a hairline
  flaw. Look for a dark line along the axis on the side of a jar or bowl, or from the centre to the rim
  on a sherd's face. It can face away from the camera or be covered by silt. If either jaw contacts the
  find less than 30 deg around the axis from the line, the grip limit falls to 25-45 % of its usual value.
- **Knocks**: a find hitting something hard (the frame, any part of an arm, another find, the vehicle's basket walls
  count soft) at a speed above its impact limit, 0.25-0.45 m/s, breaks it; against the basket's padding the limit is
  2.5 times higher, against the silt twice. Any part of either arm (a tool or a link) pressing on a bedded find with a
  contact force of more than 60 % of its grip limit breaks it.
- **The dredge**: the nozzle's mouth closer to a find's surface than its stand-off (0.025-0.045) for 0.3 s with the
  pump above 0.05 pulls it apart. A setting of 0.05 or less or a return to safe range restarts the timer.

A broken find is lost (it stays where it is, darker). The finds' masses, sizes and limits are such that each one
can be carried by the jaws without slipping at three quarters of its grip limit (away from its flaw), with room to
spare.

## 6. Water, silt plume and current

- **Current**: uniform over the site and horizontal, 0.02-0.33 m/s, from a direction of the site's own; it swells
  and slackens with the tide over 5-15 min, turns slowly, and gusts (a few cm/s, over 4-15 s).
- **Plume**: silt put into the water (the dredge's spill, thruster wash near the bottom, a tool or the skid in the
  silt, a find coming out) is carried by the current, spreads, and settles back at the site's settling speed
  (hidden, 4-12 mm/s). The dredge spills more when its mouth works high above the bed. The thrusters stir the bed
  when the skid is within about 1.5 m of it, the more the lower and the harder they push.
- **Light**: the water absorbs and scatters (more in red); suspended silt adds attenuation (0.20-0.40 m^2/g of
  silt, hidden per site) and scatters the lamps' light back into the cameras (a bright veil, stronger with the lamp
  level and with the plume close to the camera). Some dim daylight reaches the bottom.

## 7. Cameras

Two colour cameras, 320 x 240, behind flat ports: **main** on the vehicle, nominally at (0.74, 0, 0.10) looking
forward and 45 deg down; **wrist** on the grab arm's link 6, nominally at (0.03, 0, 0.075) in link 6, looking along
the tool's x axis and 18 deg down toward the jaws. geometry.json gives both nominal poses as `position` and `R_cv`
(the camera's OpenCV axes as columns, in the parent's frame) and the nominal intrinsics.

- **Mounts**: each site's main camera sits off its nominal pose by up to 12 mm and 1.5 deg, the wrist camera by up
  to 6 mm and 1.0 deg (independently per axis).
- **Projection**: the OpenCV model with radial distortion only (the flat port's pincushion): x_d = x_u (1 + k1 r^2
  + k2 r^4), r^2 = x_u^2 + y_u^2, then u = f x_d + cx, v = f y_d + cy (pixel indices, a pixel's centre at integer
  coordinates). Nominal: f 216.49 (main), 199.71 (wrist), cx 159.5, cy 119.5. Per site and camera: f within +-3 %
  of nominal, (cx, cy) within +-4 px, k1 0.08-0.20, k2 0.00-0.06.
- The observation carries `K_main`, `K_wrist`: the nominal matrices. Sensor noise: a few grey levels.

## 8. Navigation

- `nav.depth`: the water depth of the vehicle's origin, from the site's water depth at the seabed (in the work order,
  `site_depth`) minus z, with an offset (+-0.05, per site) and 5 mm noise.
- `nav.rpy`: roll, pitch (2 mrad noise) and heading (yaw, from east, positive turning toward north; it carries a bias of up to
  +-4 deg per site that also wanders slowly, plus 3 mrad noise).
- `nav.gyro`: body rates (2 mrad/s noise).
- `nav.dvl`: the vehicle's velocity over the ground, vehicle frame (a scale error within +-1.5 % per site, 4 mm/s
  noise); null when the DVL has no bottom track (fewer than three of the four beams with a range of 0.2-30).
  `nav.dvl_ranges`: the four beams' slant ranges (from (0, 0, -0.46), 30 deg off vertical toward the vehicle's
  front-port, front-starboard, rear-port and rear-starboard; null beyond 30; 1 cm noise).
- Nothing gives the vehicle's position: from the start, at 3.6-4.6 m from the charted grid centre and 1.6-2.2 above
  the seabed, it finds the grid frame with its cameras.

## 9. The dive and its end

A dive is one work order at one site. It ends at the first of: the controller's `done`; an incident (the vehicle or
an arm striking the frame, the tether's reach exceeded, the battery empty); 12000 control steps (20 simulated
minutes, the dive's time limit); an unstable simulation. Only `done` can earn credit: a dive that ends any other way
scores 0. At `done`, every listed find must be intact, free of the seabed and released from the grab arm.
The grader checks the origin of each find in the vehicle frame. The inclusive bounds in metres are x from 0.40
to 1.00, y from −1.02 to −0.56 and z from −0.32 to −0.07. The vertical bounds allow 2 cm below the floor and
5 cm above the rim. There is no separate jaw opening threshold. All finds must pass for the dive to score 1.
