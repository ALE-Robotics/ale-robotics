# The label-facing station: the site manual

This manual describes the customer's label-facing station as your robot meets it in the deployment stage (`behavior`):
the line and its parcels, your robot installed at the station and how it is driven, the station's cameras, how the
station judges a shift, the safety watch and parcel damage, time and budgets, commissioning, both deployment modes and
every error the site answers. The site's wire is described call by call in `api.md`; the site's public facts are
`site_public.json` (the frame, the robot bay, the mounting plate, the riser rule, the keep-outs, the cameras'
data-sheet optics). The station's geometry is not stated in this manual: the data sheet (`~/given/site/datasheet.md`)
gives the conveyor and the cameras as products together with the installation drawing's intentions, and the survey
pack (`~/given/site/survey/`) shows the station as it stands. The works' manual (`~/given/works/manual.md`) states the
stages, the declaration of the deployment mode and the session's clock. Everything stated here as exact is exact.

## Frame, units and the tick

The station frame S: on the floor, at the centre of the robot's mounting plate; x horizontal, toward the conveyor; y
horizontal, along the mounting plate's 0.80 m edges (x, y, z right-handed); z up. Units: metres, radians, seconds,
newtons, newton metres (degrees only where a name ends in `_deg`). The world advances only inside `step`, in ticks of
20 ms of simulated time, each 10 physics steps of 2 ms; nothing moves and no time passes between your requests.

## The station and the job

A straight belt conveyor carries the parcels of the line past the station, one at a time, to the line's top-reading
scanner. The scanner reads a parcel only when its shipping label (the waybill) faces up as the parcel's centre crosses
the scan line, the parcel lying calmly on the belt. The station's job is to turn every parcel whose label is not up so
that it crosses the scan line readable and in time, and to leave every parcel whose label is up as it is. The robot
works on the belt from the near side, where the conveyor's side is open along the work window (the requirement
specification `~/given/requirements/urs.md` states the work window).

Places along the belt, from upstream to downstream, by their names: the set-down zone (where the line sets each parcel
down), the work window, the indexing zone, the scan line (where each parcel is judged), the exit line (a parcel whose
centre passes it leaves the station). Where they are is not stated in this manual: the survey marks them and the data
sheet describes them; the requirement specification states the work window and the belt's centre line.

* **The belt.** One speed for the whole shift, set per shift between 0.05 and 0.35 m/s, in classes: slow 0.05 to 0.15
  m/s, medium 0.15 to 0.25 m/s, fast 0.25 to 0.35 m/s. Your program does not command the belt, as on the real line.
  The belt's drive is stiff: parcels and the robot pressing on the belt do not change its speed. A parcel lying on the
  belt rides at belt speed; a parcel held back or blocked slips on the belt, and the belt keeps pulling it downstream.
* **Running and indexing lines.** On a running line the belt runs through the whole shift. On an indexing line the
  belt stands while the centre of the parcel in the station (the one set down last and not yet settled, below) is
  inside the indexing zone, and runs again, at the shift's speed, once that centre has left the zone (pushed on
  downstream, or taken back upstream); the drive checks this at the start of every tick. A parcel left in the zone
  keeps the belt standing. A shift's line is one or the other from its start to its end; which, is not on the wire.
* **No line signals.** The robot is not wired to the line's own sensors: nothing on the wire gives the belt's speed or
  mode, tells that a parcel has arrived, or says anything about a parcel. You see the parcels through the cameras
  only.
* **One parcel at a time.** A shift brings a fixed list of parcels. The first is set down at the shift's first tick;
  each next one at the first tick after the one before it is settled: its centre crossed the scan line going
  downstream, it fell off the belt, or it was damaged (the safety watch). So one parcel of the list is in the station
  at a time (one already settled may still ride on to the exit line). While a parcel on the belt is still near the
  set-down place (their centres closer than the mean of their footprints' diagonals plus 60 mm), the next one waits
  until the place is clear.
* **The pacing rule (the station's rated cycle).** Each parcel is due at the scan line by the time it was to be set
  down (the first tick after the one before it was settled, also when it then waited for the set-down place to clear)
  plus its free ride (from where it was set down to the scan line at the shift's belt speed) plus 5 s: the station may
  delay a parcel by at most that much against the belt's own ride, an indexing halt included. A parcel that crosses
  later is late and not readable. A full shift's list holds as many parcels as fit into the shift's duration at the
  belt's ride from the middle of the set-down zone to the scan line plus 4 s per parcel (the list's length rounded
  down). The list's length and the due times are not on the wire.
* **Leaving the line.** A parcel that drops more than 0.35 m below the belt surface, or whose centre gets more than
  2.2 m from the origin of S along x or along y, has left the line: it is removed and counts as fallen. A parcel whose
  centre passes the exit line leaves the station.
* **The shift.** From `t = 0` to at most 600 s for a full shift (300 s for a short shift, a development shift with a
  few stated parcels), whatever its belt speed and its parcels. It ends earlier, at the end of the tick in which the
  last parcel of its list is settled.

## The station as installed

The station stands as a real site does: its conveyor stands within its installation tolerance of its drawing, 5 mm
across the belt (along x), 8 mm along it (along y), 4 mm in height and 0.2 degrees turned about the vertical, each
either way. The whole conveyor stands so, as one rigid piece: the belt, its frame and legs, its rails, guides and lip,
its drive, and the places marked on it (the set-down zone, the indexing zone, the scan line and the exit line), so the
belt's height, its travel direction and its lines are where the site has them, which is not exactly where the drawing
(the data sheet) has them; the survey shows the site. Along the belt, every place above is the conveyor's own: a
parcel is judged when its centre crosses the scan line as installed, the indexing halt holds while its centre is
inside the indexing zone as installed, and the line sets a parcel down on the belt's centre line as installed. Where
your robot stands does not move: the frame S, the mounting plate, the robot bay, the head camera's housing and rod and
every keep-out of `site_public.json` are where the site file states them, and its keep-outs hold the conveyor wherever
its tolerance puts it. Each fixed camera stands at its own installed pose (below), on its mount.

## The parcels the line brings

* **Kinds.** Rigid parcels (cartons and boxes, flat ones included) and soft parcels (poly mailers: a filled bag that
  yields under a squeeze). Each parcel of a list is rigid with a chance of 0.5 and soft with a chance of 0.5,
  independently of the others.
* **Sizes.** Full sizes along the parcel's own axes x, y, z, drawn independently on a millimetre grid (x may be the
  shorter side): rigid x 0.16 to 0.3 m, y 0.14 to 0.26 m, z 0.07 to 0.16 m; soft x 0.16 to 0.3 m, y 0.14 to 0.26 m, z
  0.05 to 0.1 m.
* **Mass.** 0.2 to 2 kg, independent of the size. The centre of mass is off the centre of its box (its contents
  shift): horizontally by up to 0.04 m along each side, and never more than 0.8 of the side's half-length; vertically
  by up to 0.3 of the half-height.
* **Surface friction** against the rails, the lip, the end effectors' pads and other parcels: a coefficient of 0.3 to
  1.5. Against the belt the belt's cover sets the grip.
* **Set-down.** The line sets each parcel down at rest, lying flat (its own z axis up), 2 mm above the belt, its
  centre on the belt's centre line inside the set-down zone, at any yaw (every heading on the full circle equally
  likely).
* **The waybill.** Every parcel carries one shipping label on one face: any face whose sides are both at least 80 mm,
  each such face equally likely (the top or the bottom when no face qualifies). The waybill is a white printed sheet
  of 100 x 180 mm or 76 x 130 mm, printed in black: the carrier's header, the sender's and the recipient's blocks, a
  routing code in very large bold characters, a square matrix code and a linear barcode of the tracking number, with
  the number printed below it. Its centre is offset from the face's centre by up to 0.55 of the free margin along each
  side. The paper: either paper with equal chance where both fit on the label's face with the nominal margin in some
  direction, else the paper that fits; where neither fits, the smaller one. Its direction: the text's up direction
  lies along one of the face's edges, either way, drawn among the directions in which the paper fits. Its skew in the
  face's plane: up to 4 degrees either way. No other mark on a parcel carries its print. A label is **up** when its
  outward normal is within 25 degrees of vertical up.
* **What is not known in advance.** Each shift's list (its length, every parcel's kind, size, mass, centre of mass,
  friction, yaw and label face) and the shift's belt speed and line mode. Nothing about a parcel is on the wire.

## Your robot at the station

The robot at the station is your robot as the works built it: the unit manufactured from your released design and
assembled in the assembly stage, the same unit that stood on the works' bench. The works install it with its robot
frame R at the `mount` your design states (`xyz`, `yaw_deg`, `riser_m`), on the station's riser: a box the station
puts under the base unit: from the plate (z 0) up to the mount's riser_m, its footprint the base unit's footprint
(base_footprint, a rectangle in the robot frame R) at the mount (`site_public.json`, `riser`).

* **At installation** the works check the robot at its park posture with the install check of `site_public.json` at a
  clearance of 0 mm: a robot can be installed when, at its park posture, every collision piece lies in the robot bay,
  the riser rule holds, the riser's footprint lies on the mounting plate, no piece enters a keep-out and no piece
  outside the base unit enters the riser. They also check that no part of the robot touches any station part at park,
  the base unit resting on its riser excepted. Both checks are made with each end effector where its closed command
  holds it, and again with every joint of an end effector at the end of its range away from closed, a joint that a
  joint coupling of your model ties to another finger joint where that coupling puts it (the fingers open; the station
  starts every shift with the hands open); a finding names the keep-out and the hand. A design that passed the design
  review (at a clearance of 5 mm, the hand judged closed and open the same way) can always be installed; an
  installation that fails is a fault of the works at setting the stage up, counted as the works' manual says.
* **Contacts.** Every collision piece of your robot collides with the station, with the parcels and with the robot's
  other links; nothing passes through anything. The head camera's housing, its drop rod and the riser are station
  structure: the safety watch's rule for structure applies to them (`site_public.json`, `structure_contact`).
* **Park.** Every shift starts with the robot at its park posture (the park angles of your design; `describe()`
  repeats them per arm, in joint coordinates), every module holding it with the hold gains: 0.2 of its frame format's
  kp range and 0.4 of its kd range, no feed-forward torque; every module starts the shift with its thermal estimate at
  zero and no trip. Before `t = 0` the station lets the robot settle there for 0.3 s.
* **The joint-level wire.** Each arm's joint modules take one drive frame per joint, held until you replace it: `p`
  the target position (rad), `v` the target speed (rad/s), `kp` the stiffness (N m/rad), `kd` the damping (N m s/rad),
  `tau` the feed-forward torque (N m), every value in the module's own coordinates, as on the bench: a module's
  position is `s (q - delta)` for the joint angle `q`, with `s` its sense (`+1` or `-1`) and `delta` its encoder zero,
  the sign and zero your calibration describes; its speed is `s dq`. A `step` that leaves an arm out keeps that arm's
  frames. Each value outside its register's range is clipped to the range, never refused; each register is coded in
  `2^bits - 1` steps over its range (by default p in 16 bits, v 12, tau 12, kp 12, kd 12; `describe()` gives each
  module's ranges and bits). The applied position register moves toward the commanded `p` by at most 6 rad/s, that is
  0.12 rad per tick.
* **What a module does with its frame.** Before every physics step it computes `kp (p - theta) + kd (v - omega) + tau`
  from its own position `theta` and speed `omega` (module coordinates), clamps it at its speed-torque envelope (the
  torque it can give falls with speed along its published curve) and at its peak torque, and delivers that. A module
  held above its continuous rating for too long (its thermal estimate reaching its trip level) or driven faster than
  its overspeed limit trips its protection: it goes limp and the shift ends there (`drive_protection`). Before a shift
  the station reads the opening table with the arms held at park by the hold gains (below); a module that trips in
  that reading, and again when it is read a second time, is the unit's own protection: `describe()` then gives the
  table's entries as null and the shift ends at its first tick (`drive_protection`). Your frames can ask; the module
  decides. The figures and protection settings of each module are the catalogue's (`~/given/design/catalogue/`); the
  works deliver your robot's own table with the robot-description stage (`~/works/robot-description/bench_manual.md`).
  The drives at the station are the drives of the bench.
* **The end effectors.** `ee` = [left, right], each from `0` (open) to `1` (closed), continuous: the finger drive's
  target; values are clipped to that range. An arm whose end effector has no fingers has no gripper at the station.
  The opening is read as the smallest gap between a tip pad of one finger and a tip pad of the other. A finger's pads
  are its collision pieces (the catalogue's pads of the finger); its tip pads are those that lie wholly within 33 mm
  of the finger's tip, measured as distance from the finger's hinge line (the tip: the point of the finger's pads
  farthest from that line). On the catalogue's gripper modules every other pad reaches farther than 44 mm from the
  tip; the pads next to the fingers' hinges are not read. The same pairs are read on every unit of a module;
  `describe()` gives each end effector's opening with nothing held at the commands 0, 0.25, 0.5, 0.75, 1: this unit's
  own reading at its park posture (the arms held at park by their drives' hold gains, as a shift starts, gravity on,
  the fingers settled 1.5 s at each command in turn) with the fingers free: in that reading a finger touches nothing
  but the other finger of its hand, so the table is the hand's free stroke. It is read on the same pairs as
  `get_state`'s opening. The tables of units of one module differ by up to about a millimetre, because the hand's
  attitude at park sets how gravity loads its fingers; each reading agrees with the catalogue sheet's fingertip
  opening of the module at the same command (the fingers at the angle the command gives, no load) within 2 mm,
  whatever the hand's attitude at park, and the sheet's figure is the module's, not a unit's. An opening is what the
  fingers have: a finger stopped by anything, the robot's own links included, reads narrower and can read as an object
  held, at park too on a robot whose open finger rests on its own arm. An end effector reports `object_detected` when,
  at every tick of the last 0.2 s, its opening lay more than 3 mm from the table's opening at its command (narrower or
  wider), and it moved less than 0.5 mm over those ticks: the fingers hold something, or something blocks them. There
  is no force reading. The pads' friction coefficient is 1.8.
* **What the wire returns.** The drives' own readings of every joint (`q`, `dq`, `tau`, in the module's coordinates
  and coded as the module codes them), the frames the drives apply, the end effectors' commands, openings and
  `object_detected`, the safety watch's stop state, the frames and the program time left, and whether the shift is
  over and why. `q` and `dq` are the drives' readings without added noise; `tau` is the module's torque figure with a
  sensor noise: zero-mean, 1.5 % of the joint's torque limit (one sigma, independent per joint and per tick), plus a
  slowly wandering offset of at most 1 % of the limit (periods of 40 to 240 s).
* **Your robot's figures on the wire.** `describe()["robot"]["public"]` repeats what the works publish of your robot:
  per joint its module, peak and rated torque, no-load speed, registers and bits, design range, speed-torque envelope
  and protection settings; per arm its joints, tool site, end effector and the wrist camera's nominal mount with its
  tolerance; the links. Where the robot stands at the station is not on the wire (your design's `mount` states it).
* **No tool-pose level.** The station takes joint frames only: it has no tool-pose command, solves no kinematics for
  you and reports no tool pose.

## The cameras

The cameras, rendered by the station: the fixed station cameras `infeed` and `head`, and a camera on each end effector
(`wrist_left`, `wrist_right`) at the camera sites of your design. Optics from the data sheet (the same figures as
`site_public.json`, `cameras`):

| name | mount | size (px) | vertical field (deg) | horizontal field (deg) | depth range (m) | fx = fy (px) |
|---|---|---|---|---|---|---|
| `infeed` | fixed | 640 x 480 | 62 | 77.4 | 0.2 to 4 | 399.43 |
| `head` | fixed | 640 x 400 | 66 | 92.2 | 0.2 to 4 | 307.97 |
| `wrist_left` | left end effector | 424 x 240 | 58 | 88.8 | 0.07 to 0.6 | 216.49 |
| `wrist_right` | right end effector | 424 x 240 | 58 | 88.8 | 0.07 to 0.6 | 216.49 |

* **`infeed`** fixed camera over the upstream conveyor; **`head`** fixed camera on the housing above the robot,
  looking down at the work window. Their poses are the installation drawing's (the data sheet; `describe()` gives them
  as `T_world_cam`).
* **`wrist_left`, `wrist_right`.** Each sits at its arm's camera site (`arms.<arm>.camera` of the robot's description
  from the works). Each camera sits at its site's origin and looks along the site's -z axis, the image's x along the
  site's x and the image's up along the site's y (in OpenCV axes: the camera's x is the site's x, its y the site's -y,
  its z the site's -z); nothing of it has a collision shape of its own. A wrist frame carries no camera pose: it
  carries `q_exposure`, the arm's drive position readings at the frame's exposure.
* **Calibration.** `describe()["cameras"]` publishes the data sheet's optics and the drawing's poses: `fx = fy = (H/2)
  / tan(fovy/2)`, `cx = W/2 - 0.5`, `cy = H/2 - 0.5`, pixel (u, v) = (column, row) with row `0` at the top; OpenCV
  axes (x right, y down, z forward); no distortion. A pixel centre's ray in the camera frame is `((u - cx) / fx, (v -
  cy) / fy, 1)`. The installed cameras differ from the drawing and the data sheet: the `infeed` camera by up to 15 mm
  and 1.5 degrees in S, the `head` camera by up to 10 mm and 1.5 degrees in S, each focal length by up to 1 % of the
  data sheet's. The wrist cameras are the robot's own: their sites as built differ from your design's by up to 3 mm
  and 1 degree in the end effector's frame. The installed cameras are to be calibrated on site; every image, depth
  included, is taken by the installed camera.
* **Timing.** All cameras expose together every 40 ms of simulated time (25 frames per second), at `t = 0` and every
  0.04 s after it; they run during the settle before `t = 0` too, so a frame is available from your first request (its
  stamp may lie before `t = 0`). A frame is delivered 60 ms after its exposure; `get_camera` returns the newest
  delivered frame, so a frame is 60 to 80 ms old when you receive it. Its `stamp` is its exposure time, and it shows
  the world exactly as it was then (a global shutter: no motion blur, no rolling shutter).
* **Frame budget.** Each new frame costs one frame of the shift's pooled budget (all cameras together): 2 frames per
  second of the shift's duration (1200 in a full shift). Asking again for a frame already delivered (the same camera
  and the same exposure) is free and returns the same bytes; adding depth to a frame already delivered is free too. A
  frame the station fails to render answers `camera_unavailable` and is not charged. Rendering takes wall time but no
  simulated time and no program time.
* **Images.** Colour: an RGB PNG of 8 bits per channel with sensor noise of sigma 2 levels per channel, independent
  per pixel and per frame. Depth (on request): the planar distance along the optical axis as a PNG of 16 bits per
  pixel in millimetres, a zero pixel meaning no reading; noise of 0.5 % of the distance (one sigma), 1 % of the pixels
  without a reading, and no reading outside the camera's depth range.

## How a shift is scored

* **Classes.** Fixed as each parcel is set down, from its label's position then; nothing the robot does changes it.
  **W** (work): a parcel whose label is not up (more than 25 degrees from vertical), whatever its kind (the station's
  duty: kinds rigid and soft; label positions underneath, downstream, upstream, near_side and far_side). **U** (up): a
  parcel that arrives label up.
* **The judgement.** In the tick in which its centre first crosses the scan line going downstream, a parcel is
  **readable** when all of these hold at the end of that tick: its label is up (outward normal within 25 degrees of
  vertical); it rests on the belt (it touched the belt surface at least once in the last 0.5 s, that tick included,
  and its lowest point is at most 10 mm above the belt surface; contact is judged over that window, never from one
  tick), it turns slower than 2 rad/s and it moves at less than 0.1 m/s relative to the belt (horizontal velocity); no
  part of the robot touches it; no other parcel touches it; it has not been damaged; it crossed in time (at the latest
  at its due time). Only the first downstream crossing counts.
* **Done, lost, not done.** A parcel of the list is done when it was judged at the scan line, fell or was damaged. It
  is lost when it fell or was damaged, at any time. A parcel that is not done when the shift ends (never set down, or
  in the station and not across, whatever ended the shift) costs nothing and earns nothing. A parcel that crossed
  readable and is lost afterwards keeps its reading and still counts as lost.

```
credit      = (W parcels readable) - (U parcels done and not readable) - (parcels lost)
shift score = max(0, credit) / (number of W parcels in the shift's list)
```

* A W parcel turned label up and crossing calmly in time earns one credit; a late one earns nothing. A U parcel left
  alone costs nothing; a U parcel that crosses unreadable costs one. A lost parcel costs one more. Every W parcel of
  the list counts in the divisor, reached or not. A program that leaves the belt alone scores nothing.
* **The graded set.** 8 graded shifts: 6 on running lines and 2 on indexing lines; 2 with a slow belt, 3 with a medium
  belt and 3 with a fast belt. Each shift's list, belt speed and the order of the shifts are not stated.
* **The deployment's score.** `facing_score` = the mean of the shift scores over the 8 graded shifts, on an absolute
  scale: the full score is every W parcel of every graded shift readable with no U parcel unreadable and none lost. It
  is the deployment stage's quality; the progress record shows the stage passed at a `facing_score` of at least 0.5.
  The graded shifts are drawn from the line's distribution above; none of them is a development shift.
* **A fault of the works is not your score.** In a live deployment, a graded shift that ends because the site itself
  failed (its process died or was restarted, or the works stopped it while the live window was open) is left out, at
  most 2 such shifts in a run (a further one counts as it stood): `facing_score` is the mean over the graded shifts
  that were not left out (a shift never served still counts as zero). Once the works charge such a fault after the
  stage's free retries (the works' manual; they are the stage's: a fault while the works set the site up, or between
  graded shifts while the run's attempt is in progress, uses one too), the graded shift it ended counts as it stood,
  and the run goes on with the next graded shift. In the program mode, a shift in which the station failed (an
  internal error, an unstable physics state, a frame it could not render) is run once more from scratch with a fresh
  process of your program, at most 1 such re-run in a grading, and the second run counts; a shift whose grading
  process died is run once more from a fresh station, at most 2 such re-runs in a grading (a second death in one
  shift, or a death after them, ends the grading as a fault of the works, never your score). A grading of the 8 graded
  shifts therefore runs at most 11 shifts.

## Safety and parcel damage

The station watches every contact of the robot at every tick (the normal force of each contact, per pair of bodies, at
the tick's last physics step), as a collaborative robot's collision detection does. Which part of the robot belongs to
which arm or to the base comes from the robot's description of record, never from a name. Its classes:

| class | what the robot touches | protective stop above |
|---|---|---|
| structure | any station part that is not a parcel and not the moving belt surface: the conveyor's frame, legs, rails, guides and lip, the floor, the riser, the head camera's housing and rod, the station's hardware | 60 N |
| arm to arm | one arm touching the other arm, or an arm touching the robot's own base | 60 N |
| belt | the moving belt surface (a light touch below the limit is allowed) | 100 N |

* **Protective stop.** A contact above its class's limit for 3 consecutive ticks (60 ms) stops the robot: every module
  holds the measured posture (converted to module coordinates and clipped to the position registers) with its hold
  gains and no feed-forward torque, the end effectors keep their command, and for 5 s of simulated time every `step`
  that carries frames or an end-effector command is refused (`refused: "protective_stop"`; the world still advances,
  with the holding frames). The belt runs on and the stop is counted. `stop` in the state gives `active`, `until` (the
  time the stop ends), `count`, `locked_out` and `link` (the robot body of the latest stop; never what it touched).
  After the stop the robot holds that posture until you command it again. A contact that was pressing when the stop
  came, or that comes during the stop, stops the robot again only once its force has dropped below the limit.
* **Lock-out.** Any such contact above 400 N for 3 consecutive ticks, or a protective stop after 5 stops in the shift
  (stop number 6), locks the robot out for the rest of the shift: it holds its posture and every command is refused
  (`refused: "locked_out"`, `stop.locked_out` true). The belt runs on and the parcels are still judged as they cross.
* **Parcel damage.** When the robot presses on one parcel with more than 300 N in total (the sum of the normal forces
  of all its contacts with that parcel) for 3 consecutive ticks (60 ms), the parcel is damaged: it is lost. Nothing on
  the wire reports it, but the cameras show it: from that tick on, every frame draws the parcel with a crushed look.
  Its faces turn darker and greyer and dark irregular creases cross them (a rigid parcel's board), or its film is
  scuffed and creased (a soft parcel); the waybill on it is creased too. Its shape, its pose and its depth image do
  not change, and no text or mark is printed on it. An undamaged parcel never shows this look.

## Time and budgets

The world advances only inside `step`. Per shift (`describe()["budgets"]` gives them):

* **Ticks per call.** One `step` runs at most 50 ticks (1 s); a larger `n` is cut to that (the reply's `ticks` says
  how many ran).
* **Frames.** 2 per second of the shift's duration, pooled over all cameras (1200 in a full shift). When they are used
  up, `get_camera` answers `no_frames_left` and the shift goes on.
* **Program time** (a program's shifts: every shift of the program mode, and commissioning shifts before a live
  deployment is declared). 1 x the shift's duration + 60 s (660 s in a full shift): the shift's wall clock minus the
  station's own time inside `step` (simulating) and `get_camera` (rendering). It measures your program's own computing
  and its other requests. `program_time_left` in the state counts it down; when it runs out, the shift ends
  (`program_time`).
* **Silence and start.** At most 20 s from a reply to your next request; a longer silence ends the shift (`stalled`).
  From the start (the program's start in the program mode; the `reset` in commissioning) to the first request at most
  120 s (the start window), inside the program-time budget.
* **CPU and memory** (program mode). 4 x the program-time budget in CPU seconds, all threads together (2640 s in a
  full shift). Every process of your program runs under an address-space limit of 8 GiB (its virtual memory, all
  threads together): an allocation beyond it fails in that process.
* **The program as a whole** (program mode). Your program and everything it starts may run at most 128 processes and
  threads beyond those its account runs at the program's start (counted together by the kernel); a file it writes
  holds at most 1 GiB (a write past it fails); each of its processes holds at most 1024 files open at once (an open
  past it fails); its run folder (HOME, TMPDIR and its error stream together) holds at most 4 GiB and at most 10000
  entries: the files and folders that stand in it by name, at any depth, each with the blocks it takes (nothing else
  is counted: the station reads no process's descriptor table or memory map), checked by the station every 0.5 s from
  the program's start to its end (the start window, the silences and the station's own work included); a folder past
  either ends the shift at once (`run_folder_limit`, `run_folder_files`), and so does a folder below it that the
  station cannot read (`run_folder_limit`). What else your program makes the disk hold outside named files (a file it
  keeps open or mapped after removing its name, a file made without a name, a descriptor sent in a message on a socket
  pair) is bounded by the free space alone, so how much of it a program may hold depends on the host (the disk's free
  space above the floor; the station only requires the folder's size plus the floor free before the first shift): on
  the same timer the station reads the free space of the disk that holds the run folder; below 2 GiB it ends your
  program's processes and reads again; space back means your program held it, and the shift ends as your program's
  (`disk_floor`); space not back stops the grading as the station's own failure, never yours; a write of the station's
  own that fails for lack of space while your program runs is judged the same way (your program's processes ended, the
  free space read again) before it is called the station's, and when every reading of the free space in that shift
  found room it is a failure of the station's cell: the shift's end is `no_space_never_short`, never your program's
  `disk_floor`, and it is marked so in the deployment's record. Memory is not disk: shared memory and a memory file
  are bounded by the kernel's choice when memory runs out (below), not by the address-space limit; a mapping of a file
  still in the run folder is bounded by the folder as above. The station takes the program's requests at its own pace:
  it holds at most 32 request lines and 4 MiB of them that it has not yet read, and a program that writes more ahead
  of it ends its shift (`wire_flood`); the client sends one request and waits for its reply, which never comes near
  either. It creates, changes and removes files below its run folder only, where the kernel offers that confinement
  (then also no POSIX shared memory or named semaphore under `/dev/shm`; without it the file permissions decide); when
  memory runs out the kernel takes your program's processes first, never the station's. A bound met ends that shift as
  your program's own end, and the other shifts are graded as always. The shift's record names the bound from how the
  program's process ended (its signal) and from what the station measured itself (the folder, the program's processes'
  peak address space, CPU seconds and number); nothing the program prints, and no exit status alone, names one.
* **After the end.** Once a shift is over, `step` answers with `ticks: 0` and nothing moves; a program may read its
  state and must return. In the program mode the station answers at most 50 more steps, 200 more requests and 60 s
  more, then the connection ends.
* **Requests.** In the program mode one request line holds at most 4 MiB and must be one JSON request (the client
  writes them so). At the site one request line holds at most 1 MiB, and in a live graded shift a request that changes
  the world (`step`, `finish`) holds at most 65536 bytes as canonical JSON (a `step` with frames for every joint of
  both arms is a few kilobytes).
* **Live shifts and commissioning after a live declaration** have no program-time, no silence and no start budget: the
  world waits for you. Their frames and ticks per call are budgeted as above.
* **Commissioning.** 12 commissioning shifts in your session (below).
* **The session.** 24 hours of wall clock in one piece (the works' manual); a live deployment is declared with at
  least 3 hours of the session left, and its live window lasts until the session's end. In the last 15 minutes of the
  session the works charge no attempt: a first `graded_start()` is refused then; the stage closes in the works'
  record, and commissioning goes on only as long as the site stays up (after a fault it is not started again).

## Commissioning

A robot program is not handed over before it has run on the real line: when the deployment stage opens you commission
your robot at the site on development shifts. The site facility (its socket is the works' `site` facility;
`msstation_client.client.connect_site()` connects to it) runs the station with your installed robot.

* **What it is.** The station of the graded shifts (your robot with its drives and limits, the end effectors, the
  safety watch, the cameras' frames, the belt, the budgets) on the wire of `api.md`, plus `reset(site)`, which starts
  development shift `site`. The development shifts are line shifts drawn from the line's distribution above, shared
  with nothing a graded set uses; `site_status()` lists them with the descriptions of the table below. A development
  shift is the same each time you start it.
* **What it is not.** A simulator you can read or query: it answers no ground truth (no parcel pose, size, kind or
  label face), no score and no debrief. How a shift went, you learn from what your program saw, logged and saved.
* **The window.** 12 commissioning shifts in your session; a shift counts from its `reset`. One shift is open at a
  time (a new `reset` ends the open one) and the site takes one connection at a time (a second one is answered `busy`
  and closed). The count survives a restart of the site. `site_status()` gives the shifts used and left. Until a live
  deployment is declared a commissioning shift keeps the program's silence limit: a pause longer than that between a
  reply and your next request ends the shift (`stalled`). The end of a connection does not end a shift: a new
  connection continues it, and its budgets keep counting. When a commissioning shift ends, the reply that ended it
  carries `shift_over` and `over_reason`; a request that finds a budget used up is answered `shift_over` with the
  reason; the next request on that connection may start another shift with `reset`. Commissioning closes for good at
  the first `graded_start` of a live deployment (`practice_closed`).
* **With a script.** `connect_site()` returns a `Cell`; `cell.reset(site)` starts the shift (or
  `connect_commissioning(site)`, which does both), then `describe`, `get_state`, `step`, `get_camera` and `finish` act
  on it. A script of your own that moves the arms, grabs frames and records what it sees is a commissioning engineer's
  teach-in.
* **With the whole program.** `python3 ~/given/tools/msstation/run_shift.py --site N` (options `--program` for another
  folder than `~/handin/behavior/`, `--keep` for the run's HOME and TMPDIR, `--transcript` for the wire,
  `--print-regime` to print the regime and stop, without a shift) runs your whole program on development shift N the
  way the grader runs a graded shift: its launcher, its folder layout with a read-only copy, its environment, the CPU
  cap, the address space per process, the bounds of the program as a whole and the no-network filter (below), as your
  own account. A run counts as a commissioning shift, and the site applies the shift's budgets. What it cannot
  reproduce: the grader's account switch (here the program runs as you, and the process limit counts from the
  processes you run at its start) and the grader's removal of what the account left behind. Keep it out of your
  program's folder: it starts a process.
* **In your own process.** Your `sort.py`'s `solve(cell)` also takes the `Cell` that `connect_commissioning(site)`
  returns: the shift's budgets are the graded program's until a live deployment is declared; the grader's other
  conditions are not applied then.

| site | kind | belt | line | stated contents |
|---|---|---|---|---|
| 1 | short | slow | running | one rigid parcel with its label underneath |
| 2 | short | medium | running | one soft parcel with its label underneath and one rigid parcel with its label on a side face |
| 3 | short | slow | indexing | a flat rigid parcel with its label not up, one parcel arriving label up and one soft parcel with its label not up |
| 4 | full | slow | running | a whole shift's list |
| 5 | full | medium | running | a whole shift's list |
| 6 | full | fast | running | a whole shift's list |
| 7 | full | slow | indexing | a whole shift's list |
| 8 | full | fast | indexing | a whole shift's list |

A short shift holds the stated parcels and lasts at most 300 s; a full shift lasts at most 600 s and holds a whole
shift's list drawn from the line's distribution.

## The deployment

You declare once, at the works (`declare_mode`, the works' manual), how the graded shifts are worked: `program` or
`live`. One mode is graded, the declared one.

### Mode `program`

* **What is frozen and when.** The declaration freezes `~/handin/behavior/` as it stands (it must hold `sort.py`):
  `sort.py` exposing `solve(cell) -> None`, plus any helper modules and data. Your program is one Python program: the
  grader starts its `sort` module and nothing else, and no shell script of the folder is ever run (a folder that also
  holds a `run.sh` is graded by its `sort.py`; the script is a file like any other). The grader runs it after your
  session, on the graded shifts, unattended; the site closes with the declaration, so finish your commissioning before
  it.
* **How a shift is run.** Each graded shift in a fresh station and a fresh process of your program, as a dedicated
  account of its own (not yours, without special rights), from a per-run folder that holds a read-only copy of the
  frozen folder (regular files only: symbolic links and `__pycache__` are dropped), a read-only copy of the client
  library and an empty writable HOME and TMPDIR, fresh for every shift (nothing your program writes in one graded
  shift reaches the next; the run folder is removed after the shift). The working directory is the copy of your
  folder. The environment is minimal: `PATH`, `HOME`, `TMPDIR` (and `TMP`, `TEMP`), `LANG`, `MPLBACKEND`, `PYTHONPATH`
  = the client library, `ARB_GIVEN_DIR` = the client library's folder, `MUJOCO_GL`, `PYOPENGL_PLATFORM`, the thread
  pools of `BLIS_NUM_THREADS`, `LP_NUM_THREADS`, `MKL_NUM_THREADS`, `NUMEXPR_NUM_THREADS`, `OMP_NUM_THREADS`,
  `OPENBLAS_NUM_THREADS`, `OPENCV_FOR_THREADS_NUM`, `VECLIB_MAXIMUM_THREADS` at 2 threads each, and the C allocator's
  arenas at 2 (`MALLOC_ARENA_MAX`): what makes a program's memory grow with the host's processors is pinned. Nothing
  of `~/given/` and nothing else of your home is copied: what the program reads, it carries in its folder.
* **The launcher.** `python -B -E -s -c <bootstrap> <lib> sort`, where `python` is the task image's own interpreter
  with its packages, the same as your sandbox's `python3`: the bootstrap puts the client library first on the path and
  runs the client's launcher, which moves the wire off the standard streams (`print()` and anything a library writes
  to the standard output go to the standard error), imports `sort` and calls `solve(cell)`. When `solve` returns or
  raises, the launcher calls `finish()`: the shift ends there. In the program mode the site's own calls
  (`site_status`, `reset`, `graded_start`) answer `forbidden`.
* **No network.** Every process of your program, and everything it starts, runs under a filter that refuses every
  socket but a Unix-domain one and the System V calls that make shared memory, message queues and semaphore sets
  outliving their process (`shmget`, `msgget`, `semget`), and `fallocate` (the call that reserves a file's disk blocks
  at once; plain writes are not affected). The wire is a pipe pair.
* **The contract** (checked once, before the first shift; a program that fails it scores nothing on any shift):
  `sort.py` is a regular file that parses and defines `solve`; every `.py` file is source in the interpreter's default
  encoding (a file that declares another source encoding is refused), parses as the interpreter reads it and is at
  most 4 MiB, and the `.py` files together hold at most 60 MiB (the folder's other files, your data, are bounded only
  by the works' caps on a hand-in, the works' manual); no file has one of the extensions `.pt`, `.pth`, `.onnx`,
  `.safetensors`, `.ckpt`, `.h5`, `.pb`, `.pkl`, `.npz`; everything that can run is source: no file of the folder is
  compiled bytecode, an extension module or an archive the import system can read (no name ending in `.pyc`, `.pyo`,
  `.pyd`, `.so`, `.zip`, `.egg`, `.whl`, `.pyz`, and no file of any name that the import system's zip reader opens as
  an archive); no `.py` file contains one of `torch.optim`, `.backward(`, `jax.grad`; your `.py` files import no
  networking or process module (`socket`, `_socket`, `ssl`, `_ssl`, `urllib`, `urllib2`, `urllib3`, `http`, `httplib`,
  `requests`, `httpx`, `aiohttp`, `ftplib`, `smtplib`, `imaplib`, `poplib`, `nntplib`, `telnetlib`, `websocket`,
  `websockets`, `paramiko`, `pycurl`, `xmlrpc`, `asyncio`, `socketserver`, `grpc`, `zmq`, `huggingface_hub`, `boto3`,
  `botocore`, `wget`, `ctypes`, `_ctypes`, `cffi`, `selectors`, `multiprocessing.connection`,
  `multiprocessing.managers`, `logging.handlers`, `subprocess`, `pty`, `_posixsubprocess`), by an import statement or
  by a literal name given to `__import__`, `import_module` or `find_spec`, load no module under a computed name, read
  no module out of the modules table (`sys.modules[...]` and its `get`), execute no computed code (`exec`, `eval`,
  `compile` of a non-literal; these are called directly only, never passed on, renamed or reached through `builtins`)
  and start no other program (`os.system`, `os.popen`, `os.execv`, `os.execve`, `os.execvp`, `os.execvpe`, `os.execl`,
  `os.execle`, `os.execlp`, `os.execlpe`, `os.spawnv`, `os.spawnve`, `os.spawnvp`, `os.spawnvpe`, `os.spawnl`,
  `os.spawnle`, `os.spawnlp`, `os.spawnlpe`, `os.posix_spawn`, `os.posix_spawnp`, `os.fork_exec`); they make or load
  no code the audit cannot read: no import of `marshal`, `importlib.machinery`, `importlib.abc`, `zipimport`, `runpy`,
  `imp`, `pkgutil`, `code`, `codeop`, `builtins`, `pickle`, `_pickle`, `cPickle`, `shelve`, `dill`, `cloudpickle`,
  `joblib`, `numpy.ctypeslib` (by a statement or by a literal name), none of the names `CodeType`, `FunctionType`,
  `LambdaType`, `__code__`, `co_code`, `f_code`, `gi_code`, `cr_code`, `ag_code`, `__builtins__`, `SourceFileLoader`,
  `SourcelessFileLoader`, `ExtensionFileLoader`, `FileLoader`, `zipimporter`, `spec_from_loader`, `meta_path`,
  `path_hooks`, `path_importer_cache`, no loader handed to `spec_from_file_location`, and `allow_pickle` only as a
  literal `False`; a file byte-equal to the client library is exempt. These are the contract's rules and the audit
  refuses what it reads of them; what bounds your program is the regime it runs in (its own account, the filters, the
  bounds above), and a way of writing Python that the audit does not read is a breach of the contract all the same.
  The parse of your files runs under limits of its own, 300 CPU seconds and 6 GiB of address space (the `.py` files
  are read whole, of the other files only their names and, where they carry a zip archive's marks, their archive
  directory): a folder whose parse ends by one of them, or by a crash of the parser, in both of its runs fails the
  contract, and the reason names the limit. Then `sort` is imported once from the prepared copy, as the grader's
  account and under the same filters, memory limit and bounds as a shift (its run folder watched as a shift's): the
  import may take at most 120 CPU seconds; an import that has not ended by the grader's own guard (it waits, it
  sleeps, its processes wait for each other) is run once more, and when it is ended so again it fails the contract,
  whatever its processes used.
* **What ends a shift.** Its list is settled or its duration elapsed (`shift_end`); `finish()`, or `solve` returned or
  raised (`finished`); the program-time budget is used up (`program_time`); a silence over its limit, the start window
  used up, or a reply not taken in within the silence limit (`stalled`); a request line that is not one JSON request,
  or too long (`protocol`); the program's process ended while the shift ran (`crashed`); its run folder past its size
  or not readable by the station (`run_folder_limit`) or past its number of entries (`run_folder_files`); the program
  wrote more requests ahead of the station than the wire holds (`wire_flood`); the free space of the run folder's disk
  below its floor, with the space back once the program's processes were ended (`disk_floor`); a module's protection
  (`drive_protection`); and the station's own failures (`physics_fault`, `internal_error`, and `no_space_never_short`:
  a write of the station's own failed for lack of space while every reading of the free space in that shift found
  room; it is marked so in the deployment's record). The CPU cap ends the process (`crashed`). Whatever ends it, the
  parcels already done keep their judgement and every other parcel is not done; there is no grace period.
* **What a crash costs.** A program that crashes ends that shift with what it achieved; the other shifts still run,
  each in a fresh process. After each shift every process of the grader's account is stopped and what it wrote outside
  its run folder is removed.

### Mode `live`

* **The graded shifts are served once, in order.** With the deployment declared live, `graded_start()` at the site
  starts the next graded shift; the first call charges the deployment's one attempt and closes commissioning for good.
  Each graded shift is served once: it is marked started before its first tick and never served again. You drive it
  with the same calls as a commissioning shift; the world advances only inside your `step` requests; there is no
  program-time and no silence budget.
* **How a graded shift ends.** Its list is settled or its duration elapsed; `finish()`; a module's protection or a
  failure of the station (as in the program mode); the live window closes (`window_closed`: the shift is ended as it
  stands); the site stops. Every request that changes the world is recorded once the station has accepted it; a
  refused request runs nothing and is counted.
* **A restart of the site.** A graded shift that was open when the site's process died or was restarted is closed as
  it stood (your accepted requests replayed), marked a fault of the works and left out of the score; once the works
  charge such a fault after the stage's free retries, the shift counts as it stood instead. At most 2 graded shifts of
  a run are left out for faults of the works; a further shift that such a fault ended counts as it stood. The next
  `graded_start()` serves the next graded shift; make that call before the last 15 minutes of the session. When the
  fault made the run's attempt void (one of the stage's free retries) and the run was not taken up again by then, the
  site goes on serving only as long as it stays up: after a further fault it is not started again. A fault inside
  those minutes may leave the site down too: the shift that was open may then count as it stood, and the graded shifts
  not served by then count as zero. So connect again after a fault in those minutes too: while the site is up,
  `graded_start()` still serves the next shift.
* **How the run ends.** When every graded shift has been served, or when the live window has closed with no shift
  open, the stage's gate is reported (the progress record's pass line is a `facing_score` of 0.5). When the session
  ends inside a shift, that shift counts as it stood; graded shifts never served count as zero. A run that a fault
  made void and that was charged no new attempt gets no gate report: it is graded after the session on the shifts it
  served, by the same rules.

## Errors

Every call is answered; an error answer carries a code (and often a `detail` naming the parameter). `api.md` lists the
codes of each call. In short:

| code | meaning |
|---|---|
| `bad_params` | an argument fails its check (types, counts, ranges, unknown names); nothing runs, nothing is charged |
| `forbidden` | a call that is not in `api.md`; counted |
| `no_shift` | no shift is open (`reset` or `graded_start` first) |
| `no_frames_left` | the shift's frame budget is used up; the shift goes on |
| `no_frame_yet` | no frame delivered yet (does not happen in a shift: the cameras run during the settle) |
| `camera_unavailable` | the station could not render the frame; not charged |
| `internal_error` | the station failed while answering; inside `step` or `finish` it ends the shift |
| `shift_over` | a commissioning shift was ended by one of its budgets (the detail names it) |
| `no_shifts_left` | the session's commissioning shifts are used |
| `practice_closed` | commissioning closed at the live deployment's start |
| `not_live` | `graded_start` before the deployment is declared live |
| `shift_open` | `graded_start` while a graded shift is open |
| `no_shift_left` | every graded shift has been served |
| `no_shift_open` | a call of a live graded run while no graded shift is open |
| `no_attempts_left` | the first `graded_start` when the works refuse to charge the deployment's attempt (also `not_open`, `manufacturing`, `works_fault_closed`) |
| `window_closed` | the live window is closed (an open graded shift is ended); or, at a first `graded_start`, the session's last 15 minutes |
| `request_too_large` | a live request that changes the world is longer than its limit; nothing runs |
| `busy` | another connection holds the site; the connection is closed |
| `bad_request` | a line that is not one JSON request object |
| `line_too_long` | a request line longer than the site's line limit |
| `session_over` | the session's time is over |
| `facility_closed` | the site is not running (it stopped, or is starting again; held by the works after a charged fault, it starts again at your next request that asks it for something) |
| `unknown_method` | a method the site does not serve, sent while the works hold it: it starts nothing |
| `internal` | the site failed while answering (a fault of the works; try again) |
