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
| section 5, `base_goal` | "a straight-line approach (proportional, gain 1.2 /s, within the same limits, ...)" | `control.py` `RobotController.tick`: the offset to the goal in the target's heading frame, each of the forward, sideways and turn parts clipped to its own speed and acceleration limit; the turn's direction from the sign of `wrap(goal yaw - target yaw)`; at the end of a goal move the target put on the goal and the commanded velocity zeroed in one tick; after a zero command or a cancel the commanded velocity comes down within its acceleration limits | the rule in words; bounds of its departure from the straight line for a goal sent while the pelvis rests on its target, on a robot that nothing obstructs, that stands in the posture every episode starts in and that moves nothing but its base until the goal's move has ended; that `base_moving` reads false as soon as the commanded velocity is zero, with the pelvis still closing on its target by millimetres, or by up to 5 cm after a goal sent while the base moved is reached at speed, and that a goal sent then can exceed the bounds (by millimetres, or by centimetres), one sent on such a robot after a second in which `base_moving` read false, no base command was sent and the stand height, the waist and the arms were at rest not; that a goal opposite to the robot's heading, exactly or to within a fraction of a degree, can turn either way, and which two headings decide (below); and, beside it, that the commanded velocity is zero at once when a goal is reached, and its forward and sideways parts halved where the 5 cm limit acts |
| section 3 and 5 | (nothing on the 5 cm wind-up limit in free motion) | `control.py`: the target is kept at most 5 cm ahead of the measured pelvis and the commanded forward and sideways velocity is halved whenever it is pulled back; the base servos are `set_to_position(kp, dampratio=1.0)` (`robot.py`) | a "Base speed" bullet: from which speeds it acts, what speeds the base keeps |
| section 3, obstruction | "A robot obstructed by furniture stops; ... up to its servo limit (300 N)" | the servos keep pushing towards a target up to 5 cm / 0.1 rad ahead | held back by it, pushing with up to about 300 N and 150 N m; `base_moving` does not tell when it stopped short |
| section 6 | "whether the base is moving" | `cell.py` `get_state`: `norm(c.vel) > 1e-4`, the controller's commanded velocity | `base_moving` is the commanded velocity's flag, no arrival or contact signal, with its edges, and it can read false for a single tick in mid-move |
| section 3, collision | "body links are capsules (Menagerie's `g1_mjlab.xml` colliders); the robot collides with the furniture and the loose objects" | `robot.py` `_ref_geometry` and `g1_spec`: every colliding geom of `g1_mjlab.xml` but its two hand capsules, whatever its type, and the primitives of `g1_with_hands.xml` (only its collision meshes are deleted); the walls and the fixtures take the robot's bit | the colliders by file and type; the walls and the fixtures named |
| section 5, arms | "a target within 0.12 m / 0.6 rad of the arm's previous target keeps the arm's configuration, a farther one gets a seeded global solve" | `control.py`: near only for a target of the same kind and frame as the previous one, and only if the local solve leaves at most 1 cm / 0.05 rad; a joint target clears the previous target | the rule with its cases |
| section 5, arms | "moves the grasp site on a straight line ... (about 0.25 m/s and 1 rad/s on average ...)"; "Joint targets move at most 1.5 rad/s with 6 rad/s^2" | `control.py`: the duration is at least 1.6 x distance / 0.25 m/s and 1.6 x angle / 1 rad/s; each tick's IK solution passes the joint limiter (`approach(..., per_axis=True)`); a line starts at the previous target of the same frame, reached or not | the commanded pose's line, where it starts, its timing, the limiter, the grasp site trailing it, examples |
| section 5 (new) | (the client's docstring: "notes name clamped values") | `control.py` `command`: notes for `base_velocity` and `stand_height` only | one sentence on which values a note names (the client is left as it is) |
| section 9 | "a robot link ... pressing on anything with more than 150 N for 0.2 s" | `physics.py` `Safety.tick`: one counter over the link that presses hardest at each tick | the 0.2 s counted over whichever link presses hardest |
| introduction, section 9 | "The cell never reports the pose or the state of anything but the robot itself." | `cell.py` `step`: `"safety:" + what` for the violations recorded during that step, which names the robot link and the body it pressed on, or the object thrown or struck; a throw recorded when `command` opens a hand (`physics.py` `Grips.command`, `Safety._released`) is counted before the next step starts, so no reply carries it; `Safety._violate` records at most 50 violations an episode | a safety event names what was involved, and how; which violations a step reply reports (the first 50 of an episode) |
| section 1 | the faucet's spout, the chairs' legs and back, the bookshelf's back panel, plinth, rows of books, bookend and the vase on its top without geometry; the tables' legs "inset" | `scene.py`, `objects.py` | each listed with its box (the spout as its six capsules), and which of them `describe()` does not give; the legs' centres |

## How the figures were measured

On this cell's own code in the task's image (MuJoCo 3.16.0, numpy 2.5.3, the pinned robot model), model-free, render
off: one cell robot alone in empty space (this cell's `robot.g1_spec` and `control.RobotController`, its solver options,
5 x 2 ms per 10 ms tick), and the task's own `Cell` for a robot held by the room, for the colliders and for 30 stops
read through `step` and `get_state`. The robot stands at the nominal height with its arms in the start posture, with
nothing in its hands or, as a sensitivity run, with 3.86 kg on its wrists (more than the job's heaviest load, the broom
and the dustpan together at about 0.97 kg); other postures and the posture's own moves were measured in a fourth run
("The robot's own posture", below), and other postures under load, the start posture at more headings and loads and the
classes beyond 1 m in a fifth ("The posture, the load and the heading", below). A pelvis's departure is its largest
distance from the straight segment between where it was when the goal was sent and the goal. "A goal sent at rest" is
read as the passage's first sentence puts it: sent while the pelvis rests on its commanded target; a goal sent while
`base_moving` reads false and the pelvis still closes on its target is one "sent while the base still moved", and the
runs below are sorted so. Read by the flag instead, the clause "by millimetres after a goal sent at rest is reached"
would not hold: by `control.py` a goal sent in the tick of a reach at speed that lies within 5 mm and 0.01 rad of the
commanded target counts as reached in its first tick, while the pelvis is still centimetres from its target. Two figures
are the code's, not measured: the yaw push (150 N m) and the yaw edge of `base_moving` (0.11 rad); and the bounds on 2 m
and longer moves also cover the rule alone, computed from a copy of `control.py`'s lines (plain Python).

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
- **When a move stops.** A stop set of 39,698 stops, half of them with 3.86 kg on the wrists: velocity commands held
  0.02 to 4 s (single-axis, with equal forward and sideways parts, with a turn, and the three the 5 cm limit acts on;
  four start headings), reversed commands, 1,500 seeded two-command histories, goals of 0.05 to 1.5 m cancelled by
  `base_goal: null` or by a zero velocity command 0.05 to 1.5 s after they were sent, and the ends of first goals of
  6 mm to 1 m (twelve directions, five turns, three headings). A move stops in the tick in which the controller's
  commanded velocity has come down to zero (after a zero command or a cancel it comes down within its acceleration
  limits, in at most 0.63 s; `base_moving` reads true until then) or the target is put on the goal. In every stop
  `base_moving` reads false in that tick and the target does not move after it; in 93 of them (cancelled goals and
  two-command histories) the velocity's norm is then at most 0.0001 but not zero, and the target still takes, in that
  tick, a last step of at most 1e-6 m (the code's bound: 1e-4 times the 10 ms tick; the manual does not mention it,
  below). In that tick the pelvis is at most 8.39 mm from its target (7.47 mm without the load; at a goal's end at most
  5.52 mm, after a cancelled goal 5.87 mm, after a single held command 7.06 mm), and it stays within 0.5 mm of it from
  at most 0.50 s after the stop (within 0.1 mm from 0.75 s). Of these stops, 30 of all kinds were also run in the task's
  own cell: the same stop ticks and gaps, and `get_state()`'s `base_moving` equal to the controller's test in every
  tick.
- **A goal reached at speed** (a third run). Goals sent while the base moves, 103,760 of them: under velocity commands
  of 0.1 to 0.5 m/s forward, sideways, both and with a turn (sent 0.3 and 1.5 s into the command) and under 1 m and 2 m
  goals (sent 0.6 and 1.2 s into the move), at two start headings, with and without 3.86 kg; each written 5 cm behind to
  30 cm ahead of the commanded target along its motion by 1 cm, 0 to 6 mm to either side, with its heading 0 to 0.5 deg
  off the target's; and turn goals 0.3 to 20 deg ahead in a turn. The controller counts a goal as reached as soon as its
  target is within 5 mm and 0.01 rad of it, whatever the speed (`control.py`, the end of the velocity update), so 10,434
  were reached at speed (the commanded speed above 0.02 m/s or 0.02 rad/s in the tick before); in the tick `base_moving`
  turned false the pelvis was up to 45.51 mm from its target (at most 9.01 mm after the reaches that were not at speed),
  against the 5 cm the manual names (the 5 cm limit and half a millimetre for the tick). After 2 of the reaches at speed
  (at 45.0 mm and more) the 5 cm limit pulled the target back and the approach went on: the flag read false for one tick
  and then true again. And under 1,072 of the goals, behind or just ahead of a moving target, the commanded velocity
  passed through zero on the way, so the flag read false for one tick in mid-move there too. Every such false run, 1,074
  of them, was one tick long.
- **A goal sent after a stop.** Two runs, both in the task's image, of the stops of the passage's first case. The
  second: from the two stops of largest gap and the two of longest closing time of each kind the sentence names (a goal
  reached; a goal cancelled; a velocity command replaced by zero, after a held, a reversed or a two-command history), 12
  stops, second goals of 0.25, 0.5 and 1 m on grids of 36 directions (by 10 deg) by 13 turns (by 30 deg, -180 to 180
  deg), each followed for 2.6 s (on 1 m for 6 s), every cell sent 0, 1, 2, 3, 5, 8, 12, 20, 35 and 60 ticks after the
  stop tick and 1.0 and 2.0 s after it, and local searches around the 30 cells of largest departure of each class (the
  direction and the turn within 15 deg by 3 deg, the send tick within 2 ticks): 232,019 moves. The first: from 60 stops
  (the five largest gaps and the five longest closing times of each of six kinds), the earlier run's grids (directions
  by 15 deg and 290, 292, 298, 299 deg; turns by 30 deg and -175, -40, -35 deg; on 1 m turns -90 to 90 deg) sent in the
  stop tick and 1.0 s after it, each stop's cells of largest departure at every tick in between, the whole grids at 0.1,
  0.25 and 0.5 s for one stop of each kind, and local searches: 224,796 moves; and from-rest grids at five headings with
  and without the load. Per printed bound's class, both runs together:

  | class (the manual's bound) | from rest, largest (the first run's grids) | after a stop (sent within the first second), largest | over the bound | sent 1.0 s or 2.0 s after the stop, largest |
  |---|---|---|---|---|
  | up to 0.25 m (1.5 cm) | 9.21 mm | 15.93 mm | 0.93 mm over | 9.25 mm |
  | up to 0.5 m (3.5 cm) | 33.00 mm | 38.45 mm | 3.45 mm over | 33.05 mm |
  | up to 1 m (17 cm) | 156.17 mm | 166.43 mm | 3.57 mm inside | 160.25 mm |
  | up to 1 m, without a turn (14 cm) | 135.78 mm | 139.88 mm | 0.12 mm inside | 135.98 mm |

  The largest departure over its bound after these stops is 3.45 mm (a 0.5 m goal sent in the stop tick): "by
  millimetres in the first case"; sent 1.0 s or more after a stop, or from rest, every departure is inside its bound.
  The earlier run of ten run-ups (eight goal ends after a 0.30 m first goal, two of them with 3.86 kg, and two velocity
  commands held 2 s; each second goal sent in each of the ten ticks after the stop and 2 s later; 120,120 moves) gave
  the same picture: after a stop 13.97, 36.97, 159.19 and 139.07 mm.
- **What a goal sent then exceeds, and the one-second rule** (the third run, first passes and full grids). For each
  length the 40 (direction, turn) cells of largest departure on the second run's grids (and, at 1 m, the 10 of largest
  departure without a turn) were sent in the reach tick of the 400 at-speed reaches of largest distance, and in the stop
  tick of the 400 distinct stops of largest distance of the stop set (102,400 moves). After a reach at speed the largest
  departures were 53.96, 64.07, 185.03, 160.59 mm on 0.25, 0.5, 1 m and 1 m without a turn: up to 38.96 mm over a bound,
  "by centimetres in the second". After the stops the largest exceedance was 3.44 mm, "by millimetres in the first".
  From the 20 reaches and the 12 stops whose goals exceeded most (by that selection the twenty reaches came from six
  run-ups: a 1 m goal at 30 deg, 2 m goals at 30 and 60 deg and `base_velocity` (0.5, 0.3, 0), twelve reaches at heading
  0, and (0.5, 0.3, 0.8) at heading 90 with and without the load, eight; sixteen of them with 3.86 kg; the twelve stops
  all carry 3.86 kg: ten single commands held 0.14 to 0.17 s at heading 30, and two reversed histories), the whole grids
  (36 directions by 13 turns at each length) sent when `base_moving` had read false for 100 consecutive ticks, and the
  fixed cells at 200 (49,024 moves): at most 9.21, 33.00, 160.27, 135.39 mm at 100 ticks and
  9.21, 33.00, 160.27, 135.39 mm at 200, every one inside its bound. With the fourth run below, they are what the
  manual's rule rests on: "on such a robot, a goal sent after one second in which `base_moving` has read false, no base
  command was sent and the stand height, the waist and the arms were at rest stays within them". (The count of false
  readings started again once in the 6 runs from the two reaches after which the approach went on, and never in the
  other 90.) What carries the rule to the other stops of the stop set is their closing time (within 0.5 mm of the target
  from at most 0.50 s after the stop, above); for the reaches at speed this run recorded no closing time. No upper bound
  of the exceedance inside the first second is claimed; the figures above are the largest found.
- **The robot's own posture** (a fourth run, in the task's image: one robot alone, start heading 30 deg, with 0 and
  3.86 kg on the wrists). The stand height, the waist and the arms move their servo targets at their own rates
  (`control.py`: the stand height at 0.15 m/s, which also poses the legs, the waist at 0.8 rad/s, the arms through the
  joint limiter), and the base servos are springs (kp 6000 N/m, `set_to_position(kp, dampratio=1.0)` in `robot.py`), so
  the reactions of the moving links push the pelvis off a standing commanded target while the commanded base velocity,
  and with it `base_moving`, stays zero. Twelve posture histories (a squat to 0.48 m; standing up from 0.48, 0.60 and
  0.70 m; a waist pitch of 0.5 rad and a waist yaw of 1.5 rad; both arms and the left arm forward by joint targets; a
  bend in one command, the waist pitched 0.5 rad, the stand height 0.55 m and both arms forward, and back to the start
  posture; staggered over 0.6 s, down and up: both arms forward, the waist pitched 0.4 rad 0.3 s later and the stand
  height 0.60 m 0.6 s after the start): the pelvis was up to 7.76 mm from its target while or just after
  the posture moved (the bend with 3.86 kg; 7.27 mm without), 4.10 to 4.12 mm after the stand-ups and 5.74 mm after both
  arms forward with 3.86 kg, with `base_moving` false at every tick. Goals were sent, on whole grids (36 directions by
  13 turns at 0.25, 0.5 and 1 m), after a second in which `base_moving` read false, no base command was sent and the
  stand height, the waist and the arms stood still (their commanded targets unchanged): the pelvis was at most 0.0074 mm
  from its target, and every one of 33,696 moves stayed inside its bound (largest 10.53, 34.06, 160.53 and, without a
  turn, 135.49 mm). The rule names the stand height's rest, not only its command, because a stand-height move can
  outlast the second after its command (from 0.48 to 0.793 m it takes 2.09 s): sent in the tick a stand-up ended more
  than a second after its command, with the waist and the arms still, goals started with the pelvis 2.44 mm from its
  target (and 4.10 mm 0.2 s later), and 0.5 m goals went up to 0.31 mm over their bound. In four postures at rest (a
  squat to 0.48 m, both arms forward, the waist pitched 0.5 rad, all three), 3 s after the posture came to rest, every
  one of 11,232 moves stayed inside its bound (largest 10.56, 34.07, 160.54 and 135.49 mm). A goal sent while the bend
  still moved, at its largest gap (3.86 kg), went 3.14 mm over the 0.25 m bound and 7.25 mm over the 0.5 m bound.
- **Goals within the reach tolerance** (the same run). By `control.py` a goal that lies within 5 mm and 0.01 rad of the
  commanded target, sent while the commanded velocity is zero, asks for no velocity and is counted as reached in its
  first tick: the target is put on it and the velocity stays zero, so `base_moving` never reads true. Sent tick after
  tick, such goals move the target by up to 5 mm and 0.01 rad a tick, up to the 5 cm limit ahead of the pelvis. Sixteen
  sequences of 1 to 30 such goals (4.9 mm forward or to the left, 3.4 mm forward and to the left with a turn of
  0.0099 rad, or the turn alone; one a tick, every 2 or every 5 ticks; with and without the load; 312 goals):
  `base_moving` read false at every tick, the pelvis was up to 46.7 mm from its target, the target moved at up to
  0.49 m/s (sideways as well) and 0.99 rad/s, and the pelvis at up to 0.52 m/s forward, 0.50 m/s sideways and
  1.08 rad/s, with accelerations over a 10 ms tick of up to 3.2 m/s^2 and 30 rad/s^2, beyond the manual's limits (0.5
  and 0.3 m/s, 0.8 rad/s; 0.8 m/s^2, 1.5 rad/s^2). A goal sent in the tick after thirty of them (the pelvis 43.4 mm from
  its target) left its line by up to 51.3 mm on 0.25 m, 36.3 mm over the bound. After a second with no base command the
  pelvis was at most 0.038 mm from its target, and every one of 22,464 moves stayed inside its bound (largest
  9.23, 33.02, 160.27 and 135.49 mm).
- **The posture, the load and the heading** (a fifth run, in the task's image). How far a goal's path bows depends on
  how the robot's mass is distributed and on its heading in the room: the pelvis rides servos along the room's x and y
  whose damping the pinned MuJoCo resolves at the model's reference posture (516.38 and 575.16 N s/m;
  `set_to_position(kp, dampratio=1.0)` in `robot.py`), the controller moves the commanded target and knows nothing of
  the posture or the load, and a held object's weight and inertia load the arm through the grip's weld (`physics.py`,
  `Grips`). So the manual states the bounds for the posture every episode starts in (`cell.py` `Cell._reset`: the stand
  height 0.793 m, the waist at 0, the arms at `ARM_HOME`; only the base pose differs between episodes), where every
  earlier run of the bounds stood. In that posture, at headings 0 to 90 deg by 7.5 deg (the robot and its base servos
  are mirror-symmetric: at 112.5, 202.5, 247.5 and 337.5 deg the 0.5 m grid gave, with no load and with 3.86 kg on both
  wrists, the figures of 67.5 and 22.5 deg to the printed digit; for the two unequal loads below a mirrored heading is
  the mirrored load, which was not run: at 22.5 deg those loads moved the 0.5 m class's largest departure by 0.06 and
  0.08 mm), with no load, with 3.86 kg on the wrists, with the broom's 0.52 kg in the left hand and with the broom
  and a 0.45 kg object (0.97 kg, this cell's heaviest pair), every one of 73,008 moves stayed inside its bound (largest
  9.30, 33.06, 160.25 and, without a turn, 135.71 mm; the 0.5 m class from 29.56 mm at 90 deg to 32.74 mm at 22.5 deg
  without a load, 33.06 mm with 3.86 kg); on 2 m and 3 m, with no load and with 3.86 kg at five headings (9,360 moves,
  each followed until `base_moving` had read false for 0.5 s), at most 453.0 mm on 2 m (the bound: 53 cm), 396.7 mm
  without a turn (42 cm) and 749.6 mm on 3 m (0.29 of the length: 87 cm). In other postures with this cell's loads the
  bounds held as well: in the task's own `Cell`, the broom in the left hand and the dustpan in the right (held by the
  cell's own grip rule, by the middle of their handles), standing, the waist turned 1.57 rad and bent 0.52 rad and the
  arms stretched, at headings -30 to 22.5 deg, at most 10.05, 33.78, 160.38 and 135.72 mm (5,664 goals; 1,356 others set
  aside because the robot or a tool touched something on the way); and on the harness in five postures with the waist
  turned and bent, the arms stretched and a squat or a stand height of 0.65 m, with 0.52 and 0.45 kg on the wrists, at
  most 10.86, 33.94, 160.55 and 135.73 mm. With the instrument's 3.86 kg in those five postures at -22.5 deg, a load no
  object of this cell has, 0.5 m goals went up to 35.39 mm, 0.39 mm over the bound (the start posture at that heading:
  33.06 mm), the other classes inside. The instrument's mass on the wrist links is gravity-compensated like every robot
  body (`robot.py`): it is a load's inertia, not its weight and not its extent; the tools held in the `Cell` carry both.
- **Move by move** a goal's departure can differ by centimetres between a start just after a stop and a start at rest,
  for two reasons, so the manual states only the bounds. At goals turned by half a turn the two starts can turn
  different ways (next bullet): the earlier run's grid found 14.55 mm per move on 0.5 m (its 1 m goals had turns of
  -90 to 90 deg only), and the second run found 22.65 mm on 0.5 m and 78.70 mm on 1 m (a goal sent in the stop tick
  against the same goal sent 2.0 s later, half turns included). And the 5 cm limit's halving can act a different number
  of ticks: without half turns, a goal sent in the stop tick departs up to 19.13 mm (on 1 m) more than the same goal
  sent 2.0 s later.
- **The half turn.** The turn part of the goal approach is `GOAL_GAIN * wrap(goal yaw - target yaw)` (`control.py`),
  with the commanded target's yaw, not the pelvis's; `wrap` maps into [-pi, pi), so the sign of that difference picks
  the way the base turns. Just after a goal move that ends with its turn the target's heading is up to 7.60 mrad
  (0.44 deg) from the pelvis's (after other stops up to 1.41 mrad). In the stop tick of 60 such goal ends (6 mm, 0.1 and
  0.3 m goals with turns of 30 to 150 deg either way, three headings, with and without the load), pure-turn goals
  179.5 to 180.5 deg from the pelvis's heading (by 0.1 deg) turned both ways, 468 of them the longer way at up to
  0.4 deg from opposite; from rest only the goal exactly opposite did. For goals 1 to 5 deg from opposite (by 0.1 deg)
  and at 1 to 179 deg either way the controller's commanded turn rate was the shorter way every time, after a stop and
  from rest, or zero for the goals within its 0.01 rad goal tolerance of the target's heading, onto which it puts the
  target at once. A goal written as the commanded target's heading plus pi turns clockwise at every heading; written as
  that heading minus pi it turns counter-clockwise at 6.5 % of headings (`control.py`'s `wrap` alone, 100,000 headings).
  The earlier run's record: the same second goal (0.5 m at 315 deg, turned by 180 deg) turned left when sent 0 to 7
  ticks after one stop (16.89 to 18.41 mm) and right when sent 8 or 9 ticks after it or from rest (3.19 to 3.86 mm),
  both inside the 0.5 m bound.
- **A goal sent while the base still turns** goes on the way it is turning: sent 1.0 s into a turn at 0.4 rad/s, goals
  up to 2 deg beyond opposite (150 to 210 deg ahead in the turn) were reached by turning on, and at 0.8 rad/s up to
  10 deg beyond (the commanded turn rate first comes down within its acceleration limit, and the target turns past
  opposite before the sign of the difference changes).
- **Single-tick false readings.** `base_moving` is the commanded velocity's flag, so it reads false in any tick in which
  that velocity is zero, also in mid-move. Reversals (a command v held 0.05 to 2 s, then -v; eight commands, two
  headings, both payloads; 224 runs): in 124 of them the flag read false for one tick while -v was commanded (where
  every part of the commanded velocity came down to zero in the same tick), never for two ticks in a row; after a goal
  sent while the base moved and reached at speed, as above.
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
  there. That includes the one-second rule, and the manual says so ("on a robot that nothing obstructs"): a robot that
  something holds off its commanded target, under a goal the controller counts as reached or after a velocity command is
  replaced by zero, reads `base_moving` false for as long as it is held, with the pelvis up to 5 cm from its target
  (`control.py` counts a goal as reached on the target, and its 5 cm limit lets the target stand that far ahead of a
  held pelvis), so a goal sent then starts with the pelvis off its target, as after a reach at speed; this was not
  measured in the task's image. "Nothing obstructs" is read to include what the robot holds: a tool or an object in a
  hand that touches anything (the floor, furniture, a fixture), or a fixture's moving part held in the hand, obstructs
  it, because the grip is a soft weld (`physics.py`, `Grips`) that passes such a contact to the robot up to the grip's
  limits (30 N a hand, 60 N for a fixture's part held at a point); 30 N on the base servos is 5 mm at 6000 N/m. After a
  stop the whole grids were sent at the ticks listed above; on 2 m a goal was sent after a stop only in the earlier run
  (in the tick a goal move ended: 448.30 mm and, without a turn, 399.58 mm), and on longer moves not at all (from rest
  they stay about 0.03 of the length below the bound). After a reach at speed goals were sent in the reach tick (40
  cells a length) and after 100 and 200 ticks of false readings, not in between. The base bounds are stated for the
  start posture, where every run of them stood but the fourth and the fifth; the fourth run's four postures at rest and
  twelve histories and the fifth run's six postures under load stand in for the postures and moves a program uses (a
  squat, the arms forward or stretched, the waist bent, or turned and bent, all three; stand-height, waist and arm moves
  alone and combined, the arms by joint targets); arm pose targets (whose IK writes new servo targets every tick, so
  that "at rest" would need a threshold) and hand moves were not in them, and the real tools were held in one
  arrangement. The half turn's window ("to within a fraction of a degree") is a free robot's figure as well: the
  controller compares the goal's heading with the commanded target's (`control.py`), and on a robot that something holds
  in yaw the target's heading can stand up to 0.1 rad (5.7 deg) from the pelvis's (the 0.1 rad limit); the manual's
  clause names the two headings.
- A goal sent within the second in which an obstruction through what the robot holds ends (a hand lets go of a tool
  that was pressed on something, or such a force leaves the arm) is outside the one-second rule's conditions: the
  robot was obstructed in that second, and its arm springs back in it. Not measured in the task's image; a probe
  on a host (a host figure, not of record): a steady level force of 30 N, the grip's limit, on the left wrist at the
  grasp site, held 2 s in the start posture at rest and then taken away at once: 0.5 m goals sent 0.01 to 0.1 s
  after the release went up to 0.97 mm over their bound (the arm's joints up to 0.35 rad off their servo targets at
  the release, springing back for 0.26 s); sent 0.2 s or more after it, and with 10 N at any time, every goal stayed
  inside, and on 0.25 m none went over.
- Through goals within the reach tolerance a program can move the base outside the manual's speed and acceleration
  limits with `base_moving` false at every tick (the fourth run's figures above). That is the cell's behaviour before
  this change as well; this change, documents only, changes no score.
- The base's speed and lag, the 5 cm limit's action in free motion, the base bounds and the arm examples depend on how
  the pinned MuJoCo resolves `dampratio` (`robot.py`, `set_to_position(kp, dampratio=1.0)`; MuJoCo 3.15 changed it):
  the pin `mujoco==3.16.0` (`environment/requirements.txt`) must not move without measuring them again.
- `house_cell/control.py`'s module docstring still says "straight-line approach", and `robot.py`'s docstrings speak
  of "mjlab capsules" and of boxes around the hands (those boxes carry no contact). Both files are frozen by the
  selection record (`hidden_set.md`), no agent reads them, and they are left. `tests/NOTICE.md` says the cell uses "the
  primitive colliders of Menagerie's `g1_mjlab.xml`" (it also keeps primitives of `g1_with_hands.xml`); left.
- The client's `command` docstring says "(notes name clamped values)"; the manual now says which. The client is
  imported by the graded program from the grader's copy; it is left.
- A `safety:robot_contact` event names the two bodies of one contact of the link that pressed hardest, which need not be
  its hardest contact. A throw by a hand that `command` opens is a violation that no reply reports (`cell.py` counts the
  step's violations from its start), and from the 51st violation of an episode none is recorded (`physics.py`
  `Safety._violate`); the manual says both, and the cell is left as it is.
- When a cancelled goal's or a two-command history's velocity parts do not come down to zero in the same tick,
  `base_moving` can read false in a tick in which the velocity's norm is at most 0.0001 but not yet zero: the commanded
  target then takes one last step of at most a micrometre (1e-4 times the 10 ms tick) and stands still from the next
  tick (93 of the 39,698 stops above). The manual does not mention it: a micrometre decides no plan.

## 2026-12-05: a hold's torque limits are stated as the cell applies them, and a hold is not rigid

`environment/setup/payload/given/cell/cell_manual.md` (section 4, the grip rule) and its byte copy changed again, and
with them the manual's sha256 in `tests/given_hashes.json`; this section, a few corrections of the sections above and
one known limit added there (the last part below) are this note's change. Nothing else of the task changed: not the cell
(`tests/house_cell/`), the reference, the hidden set and its record, `grader_config.json`, `anchor.json`,
`describe.json`, `cell_api.md`, the client, the survey photos, `instruction.md` or `task.toml`. No score can change, and
the spec hash stays.

### What was untrue

Section 4 said that an object held by one hand slips when "its torque about the grasp site exceeds **5 N m** (**12 N m**
when the hand holds it by a bar or cylinder feature: a power grasp)", and that a loose object "is then held rigidly at
the relative pose of that instant"; `describe()` and its byte copy `describe.json` give the two thresholds as
`grip.max_torque_Nm` 5.0 and `grip.max_torque_bar_Nm` 12.0.

- **The reading.** `house_cell/physics.py`, `weld_wrench`, takes the hold's torque as the norm of the grip weld's three
  rotation rows of `efc_force`; `Grips.tick` compares it with `GRIP_MAX_TORQUE` 5.0, or with `GRIP_MAX_TORQUE_BAR` 12.0
  when the hand took the object by a `cyl` feature (a loose object held by one hand; a two-hand hold and a fixture's
  part held at a point have no torque term). The grip weld is made with `torquescale` 1 (`_set_weld`: `eq_data[10] =
  1.0`) and `GRIP_SOLREF` (0.02, 1.0).
- **Why that norm is not newton metres.** In MuJoCo at the pinned version (`mujoco==3.16.0`;
  `src/engine/engine_core_constraint.c`, `mj_instantiateEquality`, the weld case, lines 506 to 526: the angular residual
  is the error quaternion's vector part times `torquescale`, and the rotational Jacobian is "0.5 * neg(q1) * (jac0-jac1)
  * q0 * relpose", scaled by `torquescale`; `doc/XMLreference.rst`, `equality/weld/torquescale`), a weld's rotation rows
  carry one half of the angular Jacobian. The couple they put on the held object is therefore 0.5 x rho x the norm of
  their force, rho = sqrt(cos^2(a/2) + sin^2(a/2) sin^2(phi)), between cos(a/2) and 1 (a: the object's turn in the hand,
  the weld's rotation error; phi: the angle between the error's axis and the rows' force; at rest rho = cos(a/2)). So
  the reading is twice the torque in N m for an object that sits in the hand as it was taken, and more than twice for
  one that a torque has turned: 5.0 and 12.0 mean 2.5 N m and 6 N m, and for a turned object a torque between cos(a/2)
  times those and those.
- **Why a held object turns, and why the light things turn far.** The weld is soft. Its rotation rows' regulariser is
  (1 - d) / d times the two bodies' rotational inverse weights (`body_invweight0`), with d = 0.99 (the weld's `solimp`),
  and its reference stiffness comes from `GRIP_SOLREF`; held still under a steady torque T, an object stands turned by a
  with sin(a) = T / T_max, T_max = k d^2 / (4 (1 - d) (w_hand + w_object)), k = 1 / (d^2 x 0.02^2 x 1^2), one constant
  per object, whatever the axis and wherever it is held. The heavy things' T_max lies far above their limit, so they
  turn a degree or two at it; the glass's (12.4 N m) is about twice its 6 N m, so at its limit it stands turned by
  about 28 deg; the light things' lies below their limit, and under a larger steady torque no rest exists (the weld's
  torque falls again beyond 90 deg): the thing turns right round in the hand. Under a force a hold shifts as well (its
  translation rows are as soft).

### What the manual says now

Section 4, both copies (everything else of the manual is as it was):

- "A loose object is then held at the relative pose of that instant (not rigidly: see the limits below) until the hand
  opens or the grip slips";
- "... or its torque about the grasp site exceeds **2.5 N m** (**6 N m** when the hand holds it by a bar or cylinder
  feature: a power grasp)";
- after "an excess must last 50 ms.": "The two torque limits are those of an object that still sits in the hand as it
  was taken: a torque turns the held object in the hand, and a hold whose object has turned by an angle a slips at a
  torque between cos(a/2) times the limit and the limit. How far it turns depends on the thing. Held still under a
  steady torque, the books, the plates, the broom and the dustpan have turned by a degree or two at their limit and a
  glass by about 30 deg at its; a light thing turns right round in the hand well below its limit: a napkin above about
  0.27 N m, the apple core above about 0.73 N m, the sponge above about 1.2 N m, a can above about 1.8 N m and the
  bottle above about 2.7 N m. `describe()` and `describe.json` give the two torque limits as `grip.max_torque_Nm` 5.0
  and `grip.max_torque_bar_Nm` 12.0: those two values are twice the limits in newton metres (`grip.max_force_N` is in
  newtons)."

### How the figures were measured

Two jobs in the task's image (MuJoCo 3.16.0, numpy 2.5.3, the pinned robot model, the room's decor; render off; the
second, which repeated the first one's seven slip ramps tick for tick, for the broom's ramp about a level axis by a
corrected measure and for a bin lid's tab), on the nominal layout (`Cell(0, nominal=True)`: no graded scene was
loaded) and in the task's own `Cell` throughout: an object put into a hand grader-side and the hand closed through the
cell's `command`, loads put on grader-side (`xfrc_applied`), and the cell's own `_tick` and `Grips.tick` deciding
every grip, slip and release. Every MuJoCo step was watched: no warning and no automatic reset occurred in any run.
The things of each kind are the same in every episode (`objects.py` `LOOSE` and the builders; the layout draws only
poses); in the image their masses, inertias and grasp features were equal in the nominal cell and in another drawn
cell.

- **At rest** (23 holds of all four feature kinds, 3 s after closing; the red book at 0.04 to 0.106 m from its centre
  of mass, a plate at 0.09 to 0.13 m, the broom at 0.04 to 0.93 m, the blue book, a glass at two points, a can, the
  bottle, the sponge, the apple core at three points, a napkin): the reading over weight x lever 1.9997 to 2.0001 in the
  16 holds of 0.05 N m and more, and over the rotation rows' couple on the object (by the library's own Jacobian)
  2.000000 to 2.000074 in all 23; the hold's force equal to the held thing's weight to 0.02 %, `tactile_N` its rounding.
  One more planned hold (the red book with the grasp site exactly 5 mm from a corner, the grip rule's boundary) did not
  engage.
- **Slowly loaded holds** (a couple growing 0.4 N m/s, or a growing level force on the broom's head, until the cell
  released the hold): by the static torque about the weld's point (the couple plus the weight's moment; no constraint
  data), the red book and a plate about the hand's approach axis and about a level axis slipped at 2.496 to 2.501 N m
  (the last tick held, the first of the five releasing ticks), the broom about the approach axis and under a force on
  its head at 5.997 to 6.002 N m; the rows' couple there 2.4960 to 2.5016 and 5.9981 to 6.0028 N m; every release
  came in the fifth consecutive tick above the limit. About a level axis the broom turned with the arm (the wrist's
  5 N m drives give way under 6 N m) at 0.5 rad/s when it slipped, where the static torque, which leaves out the
  broom's own inertia, is no measure; by the torque from the broom's own motion (Newton and Euler over its two bodies,
  its weight and the applied couple included; no constraint data) it slipped at 5.998 to 6.001 N m, the rows' couple
  5.9975 to 6.0012 N m. That measure equals the rows' couple to 4e-6 N m in every tick of the seven ramps and the
  static torque to 0.0012 N m in the read ticks of the other six; its first form was wrong for the broom (up to
  0.05 N m off), because it added the transfer from a body's frame origin to its centre of mass to an acceleration
  that MuJoCo's `mj_objectAcceleration` already gives at the centre of mass.
- **The turn at the limit** (a couple growing 0.05 N m/s about each of the grasp site's three axes until the release;
  where the arm gave way, or the thing touched something, the run with the hand held still by the opposite couple on it
  was read): in the last tick held at or below the limit the red book had turned 1.54 deg, the blue book 2.33 deg, both
  plates 1.15 deg, the broom 1.22 deg, the dustpan 0.84 deg, and both glasses 28.07 deg (the rows' couple there
  5.820 to 5.821 N m).
- **The light things** (held at their centre of mass; a steady couple about each of the site's three axes, put on at
  once and held 5 s; the largest couple under which the thing comes to rest turned less than 90 deg, to 1 %): see the
  table; at that couple each rests turned about 86 deg. Under 1.15 times the printed figure every one of them turned
  past 180 deg in the hand within 0.17 to 0.20 s, about each axis.
- **The bound** reading x cos(a/2) / 2 <= the rows' couple <= reading / 2 in every tick of every run with the weld's six
  rows (both hands of a two-hand hold included), at rest and spinning (up to about 1,000 rad/s): 497,760 ticks, 42,164
  of them turned more than 45 deg, none outside (to a relative 1e-6).
- **Two hands; a point grip.** Both hands on the broom held a couple across the handle grown to 12 N m and one about it
  grown to 20 N m without a slip (two hands have no torque term); with the left hand opened at 12 N m the right hand's
  hold slipped after 5 ticks. A hand that took a bin lid by its tab (a point grip: a connect constraint of three rows,
  for which `weld_wrench` returns no torque) held it through three lifts of the lid to 0.45 rad, with three rows and a
  torque reading of 0.0 in every one of the 920 held ticks; the hold's force was 3.0 to 4.1 N at the lifts' ends.

| thing (feature) | mass kg | the model's T_max N m | the image's figure |
|---|---|---|---|
| napkin (ball), three alike | 0.012 | 0.274 | rests up to 0.2732 N m about every axis; printed "about 0.27 N m" |
| apple core (ball) | 0.030 | 0.729 | 0.7278 N m; "about 0.73 N m" |
| sponge (slab) | 0.022 | 1.180 | 1.1774 N m; "about 1.2 N m" |
| can (cyl), two alike | 0.030 | 1.777 | 1.7739 N m; "about 1.8 N m" |
| bottle (cyl) | 0.034 | 2.726 | 2.7203 N m; "about 2.7 N m" |
| glass (cyl), two alike | 0.22 | 12.4 | turned 28.07 deg at its limit, slipping at 5.82 N m |
| blue book (slab) | 0.34 | 61.5 | turned 2.33 deg at its limit |
| red book (slab) | 0.45 | 93.2 | turned 1.54 deg at its limit |
| plate (disc), two alike | 0.45 | 124.5 | turned 1.15 deg at its limit |
| broom (cyl) | 0.52 | 281 | turned 1.22 deg at its limit |
| dustpan (cyl) | 0.45 | 409 | turned 0.84 deg at its limit |

How far a held thing shifts in the hand under 20 N through the weld's point (information): a napkin 6.8 mm, the sponge
3.7 mm, a can and the apple core 2.8 mm, the bottle 2.4 mm, a glass 0.46 mm, the red book 0.41 mm, the broom 0.38 mm, a
plate 0.37 mm, the dustpan 0.28 mm. Pressed off its middle on the dining table's top by public arm commands, a light
thing turned in the hand by 19 to 98 deg (the napkin's hold released at the force limit) and slower than 1 rad/s.

### What stays, and why

The cell and the grader, and with them the 21 files the hidden set's record freezes (`review/hidden_set.md`: all 21
sha256 equal). `describe()` and `describe.json` keep their two fields, 5.0 and 12.0, on the reading's scale, and the
manual now says so; the grader-side words keep the reading's scale or the old word: `physics.py` lines 5 to 7 ("holds
that object rigidly ... one hand: 30 N or 5 N m") and 33 to 34 (the constants and the bar's comment), and `scene.py`
lines 589 to 590 ("a loose object rigidly (a weld)"). Those files are among the frozen 21; they move with the task's
next change of the cell (halving the reading in `weld_wrench` and taking 2.5 and 6.0 as the constants would keep every
slip decision bit for bit, and `describe()` would then say what its fields' names say).

The task's published rows keep their values: they were measured on this cell, whose grip rule is unchanged, under a
manual and a `describe()` that gave the two torque limits at twice their value in newton metres and that called a loose
object's hold rigid. No agent is run again for this change.

### Known limits, none changed here

- The cell leaves MuJoCo's automatic reset on and reads no warning (no reader of `d.warning` in `tests/`). In a probe
  outside the task's image (not of record), an artificial pure couple of about 1 to 1.5 N m on a held napkin spun it up
  until MuJoCo reported an unstable simulation and reset the model while the cell's own bookkeeping went on; in the
  task's image no run of this note's measurements, the light things spun up to about 1,000 rad/s under growing couples
  included, gave a warning. Whether a program's own load can cause such a spin-up is not known: a contact's torque
  reverses as the thing turns (the table presses above gave none).
- A hold also shifts under a force (the figures above); the manual's "not rigidly" covers it, and its sentences speak of
  turning only.
- The turns at the limit and the light things' figures were measured with the robot standing in the posture every
  episode starts in and the hand still; the light things' figures are the model's constants (the same about every axis
  and wherever the thing is held, by the formula above), and a moving hand adds the thing's inertia to what the hold
  must pass.

### Corrected above on this date

#274's note had three move counts of its fourth run per goal length where they are totals (now 33,696, 11,232 and
22,464 moves: 24 states, eight postures and sixteen sequences of 1,404 moves each); said "the same staggered" of two
histories whose waist pitch and stand height are 0.4 rad and 0.60 m; and said the mirror check covered the loads,
where it ran with no load and with 3.86 kg on both wrists only. Its known limits gain one item: a goal sent within the
second in which an obstruction through what the robot holds ends.
