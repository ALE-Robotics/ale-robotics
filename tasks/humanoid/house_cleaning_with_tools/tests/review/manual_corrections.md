# The cell manual corrected (2026-12-04): the base, the arms, the room's colliders (documents only)

`environment/setup/payload/given/cell/cell_manual.md` (the agent's `~/given/cell/cell_manual.md`) and its byte copy
`tests/setup_payload/given/cell/cell_manual.md` changed, and with them the manual's sha256 in `tests/given_hashes.json`
(which `tests/verify.py` checks the grader's root-owned givens against). Nothing else of the task changed but this note:
the cell (`tests/house_cell/`), the reference (`solution/`), the hidden set and its record (`hidden/seeds.json`,
`review/hidden_set.md`), `grader_config.json`, `anchor.json`, `describe.json`, `cell_api.md`, the client, the survey
photos, `instruction.md` and `task.toml`. No score can change, and the spec hash stays.

## Why

The cell's robot, its locomotion controller and its arm controller are furniture_assembly_from_drawings's (the
locomotion lines of `house_cell/control.py`, the line timing and the joint limiter are byte for byte that cell's; this
cell's IK branch rule and its position-only target are its own). The furniture task's manual had the same sentences
on the base and the arms, and #243 corrected them there. This manual still had them, and this task has no practice
cell: the manual is a program's only source for how the base and the arms move. Read against this cell's code, it also
left out where a line starts, when a near target keeps the arm's configuration, what a `safety:` event names and which
violations a step reply reports, how the 0.2 s of the contact rule is counted and which values a `command` note names,
and its survey (section 1) gave no geometry for 24 of the 102 static colliders that the robot or an object can touch.
That a program relied on any of these sentences cannot be shown from the published records.

## What was untrue or missing, and what the manual says now

| where (main's manual) | it said | the code | now |
|---|---|---|---|
| section 5, `base_goal` | "a straight-line approach (proportional, gain 1.2 /s, within the same limits, ...)" | `control.py` `RobotController.tick`: the offset to the goal in the target's heading frame, each of the forward, sideways and turn parts clipped to its own speed and acceleration limit; the turn's direction from the sign of `wrap(goal yaw - target yaw)`; at the end of a goal move the target put on the goal and the commanded velocity zeroed in one tick | the rule in words; bounds of its departure from the straight line for a pelvis at rest on its target; what the end of a goal move and a velocity stop add; which way a goal turns, and that a goal exactly opposite to the held heading can turn either way (below) |
| section 3 and 5 | (nothing on the 5 cm wind-up limit in free motion) | `control.py`: the target is kept at most 5 cm ahead of the measured pelvis and the commanded forward and sideways velocity is halved whenever it is pulled back; the base servos are `set_to_position(kp, dampratio=1.0)` (`robot.py`) | a "Base speed" bullet: from which speeds it acts, what speeds the base keeps |
| section 3, obstruction | "A robot obstructed by furniture stops; ... up to its servo limit (300 N)" | the servos keep pushing towards a target up to 5 cm / 0.1 rad ahead | held back by it, pushing with up to about 300 N and 150 N m; `base_moving` does not tell when it stopped short |
| section 6 | "whether the base is moving" | `cell.py` `get_state`: `norm(c.vel) > 1e-4`, the controller's commanded velocity | `base_moving` is the commanded velocity's flag, no arrival or contact signal, with its edges |
| section 3, collision | "body links are capsules (Menagerie's `g1_mjlab.xml` colliders); the robot collides with the furniture and the loose objects" | `robot.py` `_ref_geometry` and `g1_spec`: every colliding geom of `g1_mjlab.xml` but its two hand capsules, whatever its type, and the primitives of `g1_with_hands.xml` (only its collision meshes are deleted); the walls and the fixtures take the robot's bit | the colliders by file and type; the walls and the fixtures named |
| section 5, arms | "a target within 0.12 m / 0.6 rad of the arm's previous target keeps the arm's configuration, a farther one gets a seeded global solve" | `control.py`: near only for a target of the same kind and frame as the previous one, and only if the local solve leaves at most 1 cm / 0.05 rad; a joint target clears the previous target | the rule with its cases |
| section 5, arms | "moves the grasp site on a straight line ... (about 0.25 m/s and 1 rad/s on average ...)"; "Joint targets move at most 1.5 rad/s with 6 rad/s^2" | `control.py`: the duration is at least 1.6 x distance / 0.25 m/s and 1.6 x angle / 1 rad/s; each tick's IK solution passes the joint limiter (`approach(..., per_axis=True)`); a line starts at the previous target of the same frame, reached or not | the commanded pose's line, where it starts, its timing, the limiter, the grasp site trailing it, examples |
| section 5 (new) | (the client's docstring: "notes name clamped values") | `control.py` `command`: notes for `base_velocity` and `stand_height` only | one sentence on which values a note names (the client is left as it is) |
| section 9 | "a robot link ... pressing on anything with more than 150 N for 0.2 s" | `physics.py` `Safety.tick`: one counter over the link that presses hardest at each tick | the 0.2 s counted over whichever link presses hardest |
| introduction, section 9 | "The cell never reports the pose or the state of anything but the robot itself." | `cell.py` `step`: `"safety:" + what` for the violations recorded during that step, which names the robot link and the body it pressed on, or the object thrown or struck; a throw recorded when `command` opens a hand (`physics.py` `Grips.command`, `Safety._released`) is counted before the next step starts, so no reply carries it | a safety event names what was involved, and how; which violations a step reply reports |
| section 1 | the faucet's spout, the chairs' legs and back, the bookshelf's back panel, plinth, rows of books, bookend and the vase on its top without geometry; the tables' legs "inset" | `scene.py`, `objects.py` | each listed with its box (the spout as its tube), and which of them `describe()` does not give; the legs' centres |

## How the figures were measured

On this cell's own code in the task's image (MuJoCo 3.16.0, numpy 2.5.3, the pinned robot model), model-free, render
off: one cell robot alone in empty space (this cell's `robot.g1_spec` and `control.RobotController`, its solver
options, 5 x 2 ms per 10 ms tick), and the task's own `Cell` for a robot held by the room and for the colliders. A
pelvis's departure is its largest distance from the straight segment between where it was when the goal was sent and
the goal.

- **The base servos**: kp 6000 N/m, 6000 N/m and 1500 N m/rad, force ranges 300 N, 300 N and 150 N m, compiled
  damping 516.38 and 575.16 N s/m and 23.03 N m s/rad: 2 sqrt(kp m) with m the axis' reflected inertia (11.11 kg,
  13.78 kg, 0.0884 kg m^2), not the robot's 34.39 kg; the same in one robot alone and in the task's cell, and the same
  as the furniture task's `tests/README.md` gives for its cell.
- **From rest** (the pelvis on its target): three grids of 864 moves per length (36 directions, turns by 45 deg, three
  start headings) on 0.25, 0.5, 1, 2, 3 and 5 m; the furniture task's worst cells refined by 1 deg in direction and
  2 deg in turn; and the from-rest moves of the stop measurement below (each of its ten run-ups' states 2 s after the
  stop, two of them with 3.86 kg on the wrists; directions by 15 deg and four more, turns by 30 deg and three more). The
  pelvis leaves its straight line by at most 9.26 mm on 0.25 m (9.14 mm without the load), 33.05 mm on 0.5 m (32.73 mm),
  161.4 mm on 1 m and 488.9 mm on 2 m, 0.256 and 0.260 of the length on 3 and 5 m; without a turn 135.99 mm on 1 m
  (135.88 mm) and 398.9 mm on 2 m. By the rule alone (the commanded target, no 5 cm limit; directions by 2 deg, turns by
  5 deg): 8.0, 30.6, 158.7 and 517.7 mm, 0.280 of the length on 7.8 m (the room's diagonal); without a turn 133.8 and
  415.6 mm. The manual's bounds (1.5, 3.5, 17, 53 cm, 0.29 of the length; without a turn 14 and 42 cm) are the furniture
  manual's, and they hold over both.
- **Just after a stop.** At the end of a goal move the controller puts the target on the goal from up to 5 mm away and
  zeroes the commanded velocity in that tick: `base_moving` turns false with the pelvis 5.41 to 5.47 mm from its
  target, below 0.5 mm after 0.18 to 0.37 s and below 0.1 mm after 0.45 to 0.47 s; after a velocity command is
  replaced by zero, 1.75 to 2.27 mm, below 0.1 mm after 0.46 to 0.51 s. Ten run-ups (eight goal ends after a first
  goal of 0.30 m without a turn, from six start headings and directions, two of them also with 3.86 kg on the wrists,
  and two velocity stops) x second goals of 0.25, 0.5 and 1 m (directions by 15 deg and 290, 292, 298, 299 deg; turns
  by 30 deg and -175, -40, -35 deg; on 1 m turns -90 to 90 deg; each followed for 2.6 s, on 1 m for 6 s) x eleven send
  times: in each of the ten ticks after the stop and from rest (2 s later): 120,120 moves. Per printed bound's class:

  | class (the manual's bound) | from rest, largest | after a stop, largest | grid excess (largest within one run-up) | after a stop, against the bound |
  |---|---|---|---|---|
  | up to 0.25 m (1.5 cm) | 9.26 mm | 13.97 mm | 4.72 mm (4.77 mm) | 1.03 mm inside |
  | up to 0.5 m (3.5 cm) | 33.05 mm | 36.97 mm | 3.92 mm (3.95 mm) | 1.97 mm over |
  | up to 1 m (17 cm) | 156.09 mm | 159.19 mm | 3.11 mm (3.17 mm) | 10.81 mm inside |
  | up to 1 m, without a turn (14 cm) | 135.99 mm | 139.07 mm | 3.08 mm (3.19 mm) | 0.93 mm inside |

  Every grid excess is below 6 mm and no departure after a stop is more than 6 mm over its bound: the manual's "can
  exceed these bounds by up to 6 mm". Move by move, a goal sent at a stop leaves its line by at most 6.75 mm more than
  the same goal sent from rest, except at goals turned by exactly half a turn: there the excess reaches 14.55 mm,
  because the two are different moves (next bullet). Over the ten send ticks the goal-end gap falls monotonically (from
  about 5.4 mm to 2.6 to 2.8 mm) and the largest excess falls with it. On 2 m, a goal sent in the tick `base_moving`
  turns false after a goal move (a coarser grid: directions by 10 deg, turns by 45 deg, and no turn by 5 deg) left its
  line by 448.30 mm and, without a turn, 399.58 mm.
- **The half turn.** The turn part of the goal approach is `GOAL_GAIN * wrap(goal yaw - target yaw)` (`control.py`),
  with the commanded target's yaw, not the pelvis's; `wrap` maps into [-pi, pi), so the sign of that difference picks
  the way the base turns. A goal exactly opposite to the held heading lies on that boundary, and which way it turns
  follows a difference of micro-radians. After the goal-end stop of one run-up (a first goal of 0.30 m at 30 deg), the
  same second goal (0.5 m at 315 deg, turned by 180 deg) turned left when sent 0 to 7 ticks after the stop (the target's
  yaw then 0.3 to 6.7 urad above the pelvis's; departures 18.41 to 16.89 mm) and right when sent 8 or 9 ticks after it
  or from rest (3.54, 3.19 and 3.86 mm); both inside the 0.5 m bound. (The departures are the image run's; the direction
  and the yaw difference were read outside the image, with this cell's code and a stand-in copy of the robot model,
  which gave the same departures to the hundredth of a millimetre.)
- **A goal sent while the base moves** (4 320 moves of 0.25 to 0.5 m around the furniture task's worst case, run-ups
  at 0.53 to 0.55 m/s): the pelvis leaves its line by up to 0.291 m on 0.5 m and 0.234 m on 0.25 m, at most 0.256 m
  more than the from-rest bound: "up to 0.3 m more".
- **The 5 cm limit in free motion** (held velocity commands, 8 s; one robot alone): from rest it acts from
  0.485-0.490 m/s along the room's y axis and from 0.535-0.540 m/s along x (raised by 0.01 m/s every 0.5 s: from 0.50
  and 0.56 m/s); the base then keeps 0.40 m/s under 0.5 m/s forward along y, and 0.429 to 0.457 m/s, 3.2 to 5.1 deg
  further sideways, under (0.5, 0.3, 0) and (0.5, -0.3, 0) in three headings. A goal's pelvis path lies up to 7.2,
  19.1, 29.3 and 42.3 cm from the rule's path on 1, 2, 3 and 5 m.
- **A held robot** (the task's cell; the east wall, the couch's arm and the corner of the two): the servos push with
  300.0 N along an axis and 297.7 N into the corner, steady and at their peak; `base_moving` stays false with the
  pelvis held 54.5 mm short of a goal and is true from 55.5 mm (the controller's 5 cm plus its 5 mm goal tolerance).
  The yaw figures (150 N m, 0.11 rad) are the code's (`robot.py`: kp 1500 x the 0.1 rad limit = the 150 N m force
  range); a turn against the wall held no yaw. One robot held 5 cm behind its target: under a velocity command of
  0.00011, 0.00015 or 0.0002 m/s forward, or 0.00015 m/s sideways, `base_moving` reads false; under 0.00025 m/s forward,
  or 0.00015 m/s forward with a turn of 0.00009 rad/s, true.
- **The arms**: the timing formula over distances to 1.5 m and angles to 180 deg: mean speeds at most 0.156 m/s and
  0.625 rad/s, peaks 0.293 m/s and 1.17 rad/s, at least 0.25 s. The left arm's 72 lines of 3, 5, 10 and 20 cm along
  the base frame's six axis directions from three postures (the start posture and the joint postures
  (0, 0.2, 0, -0.4, 0, 0, 0) and (-0.6, 0.3, 0.3, 0, 0, 0, 0)), with the orientation kept: 0.26 to 22.67 mm off the
  line on the 28 in which no IK joint is faster than 1.5 rad/s, 3.5 to 168 mm on the other 44; given as position
  targets: 0.20 to 10.37 mm on 34, 4.5 to 73 mm on 38.
- **The colliders**: the compiled cell's 102 static colliders against the survey's shapes, to 5 mm: 24 were outside
  every shape (the spout's six capsules, the chairs' eight legs, the bookshelf's back panel, plinth, six rows of books,
  bookend and the vase's box); after the change none is. The robot's 43 colliders: 29 capsules and the two spheres of
  `g1_mjlab.xml`, the eight sole spheres (5 mm, up to 8.0 mm out of the foot capsules) and the four shoulder cylinders
  of `g1_with_hands.xml`.

## Known limits, and what was found and not changed

- The base bounds are figures of grids (refined at the worst cells), not proved for every direction and turn, and
  figures of free motion: an obstructed robot's target runs up to 5 cm ahead of it, and a goal sent then starts from
  there. After a stop, goals were sent in the first ten ticks and 2 s later, not between 0.1 and 0.5 s; on 2 m only in
  the first tick, and on longer moves not at all (from rest they stay about 0.03 of the length below the bound).
- The base's speed and lag, the 5 cm limit's action in free motion, the base bounds and the arm examples depend on how
  the pinned MuJoCo resolves `dampratio` (`robot.py`, `set_to_position(kp, dampratio=1.0)`; MuJoCo 3.15 changed it):
  the pin `mujoco==3.16.0` (`environment/requirements.txt`) must not move without measuring them again.
- `house_cell/control.py`'s module docstring still says "straight-line approach", and `robot.py`'s docstrings speak
  of "mjlab capsules" and of boxes around the hands (those boxes carry no contact). Both files are frozen by the
  selection record (`hidden_set.md`), no agent reads them, and they are left. `tests/NOTICE.md` says the cell uses "the
  primitive colliders of Menagerie's `g1_mjlab.xml`" (it also keeps primitives of `g1_with_hands.xml`); left.
- The client's `command` docstring says "(notes name clamped values)"; the manual now says which. The client is
  imported by the graded program from the grader's copy; it is left.
- A `safety:robot_contact` event names the two bodies of one contact of the link that pressed hardest, which need not
  be its hardest contact. A throw by a hand that `command` opens is a violation that no reply reports (`cell.py`
  counts the step's violations from its start); the manual says so, and the cell is left as it is.
