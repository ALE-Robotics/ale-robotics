# The grader of furniture_assembly_from_drawings (grader-side; never staged to the agent)

`test.sh` builds the root-owned copy of the givens and runs `verify.py`, whose docstring describes every step: the
givens and `describe.json` checks, the gates, the six graded episodes on fresh 63-bit seeds (or the list of
`hidden/seeds.json` when a re-verification pins it), the score and the records. `furniture_cell/` is the cell (the
practice lab runs an identical copy, without `reference.py` and `drawings.py`), `grader_config.json` its budgets and
the placement switch, `anchor.json` the reference's score and the validate run it comes from, `review/` the evidence
records of this version.

## Episode order and the colour renderer

The cell's colour renderer (MuJoCo's Filament module, `furniture_cell/render.py`) is one instance per process, and the
grader runs all six graded episodes in one process. A renderer that lives on carries state from one episode's frames
into the next (measured on a saved camera-only program with the seeds pinned: the same seed scored 9.0 of 9 as the
second episode of one verify and 7.5 of 9 as the fourth). So the camera rig ends the process's renderer when its
episode closes (`reset_renderer`), and every episode's frames start from a fresh one, as a practice episode's do. With
it, the same seed as the second and the fourth episode of one verify gave identical frames and an identical score,
equal to the same seed run first in a fresh process.

Known limitation: independently of the order, a single camera frame can differ between two runs of the same episode
(seen in one of two seeds: one or two of 31 frames in three runs, with every other reply, the program's actions and the
score equal).

## 2026-11-27: the cell manual's `base_goal` sentence was wrong; corrected, the cell's behaviour unchanged

**The defect.** The cell manual (section 5) called `base_goal` "a straight-line approach (proportional, gain 1.2 /s,
within the same limits, no obstacle avoidance)". The controller (`furniture_cell/control.py`, `RobotController.tick`,
the same in the lab's copy) takes the remaining offset in the robot's heading frame, multiplies it by the gain and clips
the forward, sideways and turn parts each on its own (0.5 and 0.3 m/s, 0.8 rad/s; 0.8 and 0.8 m/s^2, 1.5 rad/s^2). A
move that needs forward and sideways motion therefore bows off the straight line: by the controller's rule alone, over
all directions and turns, up to about 1 cm on a 0.25 m move, 3 cm on 0.5 m, 16 cm on 1 m, 52 cm on 2 m and 0.28 of the
length on longer moves (without a turn 13 cm on 1 m, 42 cm on 2 m). The sentence and the controller were those of the
task's first published version.

**The evidence.** A measured episode of the previous revision lost three of its six graded episodes to one safety
violation, `robot_contact:a/left_ankle_roll_link/world` at 188 to 206 N, on one move of the program's survey of the
panel cart: from a stance 0.41 m south of a groove's centre line to a point 0.59 m north of it and 0.14 m further east,
facing the next board on the cart. On that move the commanded path leaves the straight line by 12.5 to 13.2 cm towards
the cart, and robot a's left foot collider meets the south-east corner of the groove's bed block, which the straight
path clears by about 9 cm. Re-graded with the seeds pinned to six layouts that contain the move, in a scratch copy of
this cell that also printed the contacting geometries of every safety event: the violation came on 4 of the 7 such moves
that ran (the six layouts contain eight; the program stops at its first safety event, so one never ran), the other
geometry each time a bed block of the panel cart (`cart_bed0`, `cart_bed1`). In a second scratch copy whose goal
approach scaled the translation's speed and velocity change as one vector (a straight line within the same limits),
every episode ran to its end and none of the eight gave a safety event, nor did any other move of the six episodes. That
the program relied on the sentence cannot be shown from its record; that the sentence was wrong where the safety rule
counts is shown.

**What changed.** The manual's section 5 states the goal approach as the controller runs it, with bounds on the
departure (below); section 3's sentence on an obstructed robot says that its servos keep pushing (with at most their
force limits), where it said the robot stops, and section 6 says that `get_state()`'s `base_moving` tells whether the
controller is moving the base (its commanded velocity is not zero) and that it is no arrival or contact signal, where
it said whether the base is moving. The step reply's `safety:<what>` text no longer names a part by the cell's internal key (`part` in
place of `part_<key>` in a contact, `part_speed` without the key), as the manual and the instruction say the cell never
reports part identities (`cell.py` `public_event`, the same in both copies); the safety record that the scoring and the
grader's log read keeps the full names. The docstring of `control.py` says what the code does. The physics, the
controller, the scoring and every threshold are unchanged: the only code that changed is the reply's text and two
docstrings (`control.py`'s and the client's `command`).

**The correction reviewed, and corrected again (documents only).** An independent review of the corrected text found
sentences that were still not true in every case, and a second review of that correction found three more (the robots'
colliders, the figure for a goal sent while the base moves, an arm's line move) and two loose phrases (the limit's
thresholds, how far a goal's path differs from the rule's). Each was measured or read from the code and corrected in
this same revision; nothing of the cell, the lab's copy, the reference, the scoring or `describe()` changed:

- *The figures as bounds.* By the rule alone the departure is at most 0.80 cm on 0.25 m, 3.06 cm on 0.5 m, 15.88 cm on
  1 m, 52.24 cm on 2 m and 0.2815 of the length (7.8 m, the room's diagonal); without a turn 13.38 cm on 1 m and
  41.56 cm on 2 m. The pelvis, measured in free motion (below) at the worst cells of a full search of directions, turns
  (to 180 deg) and start headings, refined around them, reaches 0.91 cm, 3.29 cm, 16.14 cm, 48.89 cm and 0.260 of the
  length at 5 m; without a turn 13.57 cm on 1 m and 39.89 cm on 2 m. The manual now states bounds over both, rounded up,
  for moves up to each length: 1 / 3.5 / 17 / 53 cm and 0.29 of the length; without a turn 14 / 42 cm.
- *A goal sent while the base moves* starts from the present commanded velocity, which changes only at the acceleration
  limits. By the rule alone this adds at most 0.224 m (at 0.5 m; 0.166 m on a 5 cm move, 0.194 m on 7.8 m) over v0 on
  the corners and edges of the limits' box. The cell adds more where the 5 cm limit just does not act, not at the box's
  corners (where the limit slows the base): with the base at 0.53 to 0.55 m/s along x (forward 0.5 m/s and sideways
  0.185 to 0.23 m/s, held from rest or raised gradually) and its pelvis 4.3 to 4.4 cm behind its target, a goal 0.5 m
  from the pelvis at 140 deg from the heading with a turn of 25 to 40 deg takes the pelvis up to 0.291 m off the
  straight line, 0.256 m more than the bound from rest (the second review's search, and 4 320 moves of 0.25 to 0.5 m
  around that case measured again; 0.234 m on 0.25 m). The manual says: up to 0.3 m more.
- *The 5 cm wind-up limit acts on an unobstructed robot at speed.* `RobotController.tick` keeps the pelvis target at
  most 5 cm ahead of the measured pelvis and halves the commanded forward and sideways velocity whenever it has to pull
  the target back. The base servos are `set_to_position(kp, dampratio=1.0)` (`robot.py`); MuJoCo resolves `dampratio`
  when the model is compiled, and under the pinned MuJoCo 3.16.0 the damping is 516.38 N s/m (`base_x`), 575.16 N s/m
  (`base_y`) and 23.03 N m s/rad (`base_yaw`), that is 2 sqrt(kp m) with m the axis' reflected inertia (11.11 kg,
  13.78 kg, 0.088 kg m^2), not the robot's 34.39 kg. In steady motion the pelvis trails its target by damping / kp x
  speed (0.086 s x v along x, 0.096 s x v along y), and the controller compares the target, advanced one tick, with the
  pelvis before the step. Measured on one cell robot alone in empty space (this cell's `robot.py`, `control.py` and
  solver options, 5 x 2 ms per tick): under a held velocity command without a turn the limit acts from 0.49 m/s along y
  (not at 0.48 m/s) and at 0.54 m/s in all of 12 headings after a start from rest; with the command raised by 0.01 m/s
  every 0.5 s it first acts at 0.50 m/s along y and 0.555 m/s along x; (0.5, 0.3, 0) gives 24 to 27 actions in 8 s and a
  mean of 0.43 to 0.46 m/s instead of 0.583 m/s, 0.5 m/s forward along y gives 0.40 m/s, and every held command it acted
  on kept 0.40 to 0.46 m/s; on goal moves from rest it did not act on the 0.5 m moves measured and acted 1 to 19 times
  on moves of 1 to 3 m, and the measured paths stay within the bounds above. Where it acts, a goal's pelvis path lies up
  to 6.4 cm from the rule's path on 1 m, 17.5 cm on 2 m, 24.8 cm on 3 m and 41.9 cm on 5 m (36 directions, five turns,
  two headings per length; two replays of the controller found up to 7, 18 and 31 cm on 1, 2 and 3 m). The manual's
  section 5 says so (section 3 points to it).
- *`base_moving`* is false while the controller counts the goal as reached (its target within 5 mm / 0.01 rad). With
  the pelvis held short of a goal, the controller puts the target on the goal and then pulls it back to 5 cm / 0.1 rad
  ahead of the pelvis each tick, so the flag is false up to 5.5 cm / 0.11 rad short (measured: false at 5.45 cm and
  0.109 rad, true at 5.55 cm and 0.111 rad) while the servos push with up to 300 N / 150 N m. Section 6 says so.
- *An arm's line move* (`control.py`, the line duration): the mean speed is at most 0.25 / 1.6 = 0.156 m/s and 1 / 1.6 =
  0.625 rad/s (the manual had about 0.25 m/s and 1 rad/s), the peaks 1.875 times that; a line starts at the arm's
  previous pose target when that was given in the same frame, reached or not. The two arms' line durations are not
  matched, also when both arms are commanded in one call: the match is attempted when the second arm's segment is set
  up, but the first arm's segment has by then advanced one tick, so its condition (elapsed time 0) fails (measured: a
  5 cm and a 20 cm move commanded together kept 0.537 s and 1.280 s). The manual said that the two arms of one call
  share one timing; it now says that they do not. The code is the published version's. The line and its speeds are the
  commanded pose's: each tick's IK solution passes the arm's joint limiter (1.5 rad/s, 6 rad/s^2 per joint,
  `approach(..., per_axis=True)` at the end of `RobotController.tick`), so the real grasp site trails the commanded pose
  and leaves the line where the IK turns a joint faster. Measured (left arm, orientation kept): from the start posture,
  its elbow nearly straight (164 deg), 86 mm off on a 5 cm line up with the site at 0.49 m/s, 136 mm on 10 cm up, 154 mm
  on 20 cm up, 0.3 mm on 5 cm forward; from five bent postures (elbow 55 to 101 deg, the hand 0.27 to 0.40 m in front),
  10 cm lines 2.7 to 17.4 mm off in 31 of 35 and 38 to 126 mm in four (forward near the reach's edge from two postures,
  a diagonal, back towards the body from the most bent one); a 25 cm line up from the start posture cut after 0.4 s by a
  line target 5 cm lower: the site at up to 1.10 m/s. The manual now says that the line is the commanded pose's, why the
  site leaves it, that how far depends on the posture and the direction, and gives three examples.
- *Smaller corrections:* the kitting table's four legs (0.05 m square, 0.69 m high, centred 5 cm in from the top's
  corners) and the top's 3 cm in the manual's survey, with a sentence that `describe()` lists the top and the battens
  only; the safety rule's 0.2 s counted over whichever link (or part pair) presses hardest at each tick; the robots'
  colliders: 31 of the 43 per robot are `g1_mjlab.xml`'s (29 capsules, the pelvis and head spheres; that file has no
  cylinder), and 12 are primitives of `g1_with_hands.xml` that `robot.py` keeps (it deletes only collision meshes): four
  spheres of 5 mm radius near each sole's corners, up to 8.0 mm outside the foot capsules, and a cylinder on each
  `shoulder_pitch_link` (no `g1_mjlab.xml` collider there) and `shoulder_roll_link`; the manual also names the walls
  among what a robot collides with; `get_camera` can also answer `camera_unavailable`; the client's `command` docstring
  says which values a note names.

**Maintainers' note.** The base's speed and lag in this cell, and with them the wind-up limit's action in free motion,
the manual's departure bounds and its speeds, depend on how the pinned MuJoCo resolves `dampratio`. MuJoCo 3.15 changed
that rule (before it, the same code gives about 908 N s/m on `base_x` and `base_y`, from the whole robot's mass, and a
base that the limit holds to about 0.3 m/s). The pin `mujoco==3.16.0` (`environment/requirements.txt`) must not move
without re-measuring them: one robot alone in free motion under held velocity commands and goal moves. The arm servos
are built the same way (`robot.py`, `set_to_position(kp, dampratio=1.0)`), so the manual's arm examples (section 5)
depend on the pin as well, with 0.7 to 6 mm of room over what was measured: re-measure them too (added 2026-12-03).

**Known limits of the documents, left for a later revision (2026-11-27).** The second review also found three places
where the manual and the cell differ in a way that matters neither for safety nor for planning a move. They are known,
harmless and not changed in this revision:

- *The robot-robot rule.* Section 8 says "the two robots touching each other with more than 80 N", which can be read as
  a sum over their contact points. The code (`physics.py`, `Safety.tick`) takes the largest single contact between the
  two robots, so with several contact points it is more lenient than that reading.
- *`base_moving` under a tiny command.* Section 6 says the flag stays true under any velocity command other than zero.
  The flag is true when the commanded base velocity's norm (m/s and rad/s together) is above 1e-4 (`cell.py`), so it
  reads false under a velocity command below that. No practical program sends one.
- *Two cases in which a line takes longer than its own timing.* When one call gives one arm a pose target by
  `path: "joint"` and the other a line, the line can take the longer of the two targets' durations (measured 1.28 s
  where its own is 0.537 s). When one call gives both arms a line and one of them last had a pose target by
  `path: "joint"`, the other arm's line can take that old target's duration (measured 1.92 s where its own is
  0.537 s). Both only lengthen a line, so every "at most" and "at least" of the manual's line timing holds.

Since 2026-12-03 the manual states all three (below).

The measurements behind this revision's figures ran under numpy 2.5.4, where the image pins 2.5.3 (MuJoCo 3.16.0 in
both); the manual states its figures with margins over what was measured.

## 2026-12-03: the part-speed sentence and nine known limits of the manual (documents only)

**The defect.** Section 8 of the cell manual listed "a part moving faster than 3 m/s (a dropped or thrown board)" among
the violations. The rule (`furniture_cell/physics.py`, `Safety.tick`, the same in the lab's copy) reads, once per 10 ms
tick, the speed of each part's centre of mass (`mj_objectVelocity` of its body) and compares it with 3.0 m/s. A free
fall reaches 3 m/s after 45.9 cm, and the cabinet's top and the panel cart's beds are 0.45 m above the floor: a board
that falls from the cabinet's level stays below the limit, so the bracket promised more than the rule does. It showed in
the frontier-model episode of this version: two boards fell (peak part speeds 2.816 and 2.885 m/s) and no violation was
recorded.

**What changed.** The bullet now says what the rule reads and which fall it means: "a part's centre moving faster than
3 m/s (for example a thrown board, or one that falls more than about 47 cm)". The figure was measured in the task's
image with this cell, render off: the left side panel and the back panel upright and the top flat, each put at rest
without a turn over open floor with the lowest point of its collision boxes 44 to 50 cm above it in steps of 1 cm, then
the cell run on through `step`. From 44 to 46 cm nothing was recorded; from 47 cm on, `part_speed` at 3.02 m/s, the
same for the three boards, each time in the tick before the board touched the floor. The cell reads the speed from the
state at which a tick's last 2 ms substep began, so a fall from rest is recorded only once such a reading passes 3.0
m/s before the landing (at 46 cm a free fall ends at 3.004 m/s and nothing is recorded).

**What stays, and what is left.** The rule and its 3 m/s, the cell and the lab's copy, the scoring, `describe()` and
`describe.json` (`part_speed_m_s` 3.0), the reference and the instruction. A board dropped from less than about 47 cm,
from the cabinet's level for example, is not a violation: the episode goes on and the board scores as it lies, as
before. A rule under which such a drop is a violation was designed and checked twice, and left. At 2.0 m/s at a
part's centre it also caught a side panel let go upright on the floor that then topples (measured); the later form
(every corner of the part moving down faster than 2 m/s, watched for one second after the episode's end) would be a
new grading rule rather than a repair of this sentence, and its fairness would rest on a program being able to tell
from its own sensors that something holds a board before its hands let go, which was not measured.

**The manual read against the code again.** A third review of the corrected text of 2026-11-27 found nothing untrue
that matters for safety or for planning a move, and recorded nine points; six were in the notes of the pull request
that merged this version, three in this file (above). Each of the eight that concern the manual is now stated there
(the first two in one bullet):

- *The joint limiter* (section 5; `control.approach`, per axis): each arm servo target also aims for no more than the
  speed from which it can stop on its target at 6 rad/s^2 (after a target change it can be faster for some ticks while
  it slows down at that rate), and in the tick in which it lands on the target its speed is set to zero at once. So the
  grasp site also leaves a line where no joint of the IK solution is faster than 1.5 rad/s: by 0.26 to 22.7 mm on the
  28 such lines among the 72 lines of 3 to 20 cm measured from the manual's three postures (17 from the second, 11 from
  the start posture, none from the third; 3.5 to 168 mm on the other 44, in which a joint of the IK solution was
  faster). The manual said "with 6 rad/s^2" without the landing tick and named only the faster joints as a cause.
- *The third arm example* (section 5): its target pose (the orientation kept) lies 14 mm beyond the arm's reach
  (`ik_residual` 0.0142 m; the point alone is within reach), so the line ends short; the figure (126 mm, "by up to
  13 cm") was right.
- *The start posture* (section 5) is named by its joint angles (left arm 0.30, 0.25, 0, 1.10, 0, 0, 0: `robot.py`,
  `ARM_HOME`), where the manual said "the elbow nearly straight" and `robot.py` says "elbows bent" (the elbow's inner
  angle is 157 or 170 deg by two measures).
- *The first tenth of a second after a stop* (section 5): after a velocity command is replaced by zero, `base_moving`
  turns false when the commanded velocity reaches zero, while the pelvis still closes its last 2 mm to its target. A
  goal sent then is, as far as a program can tell, a move that starts at rest; on 0.25 m its pelvis left the straight
  line by up to 10.9 mm, over the manual's 1 cm (8.9 mm from true rest). The bound for moves up to 0.25 m is now
  1.5 cm. Measured again for this revision with the third review's script in the task's image (MuJoCo 3.16.0, numpy
  2.5.3; directions by 10 deg, turns by 30 deg): on 0.25 m 10.9 mm just after that stop, 10.8 mm five ticks later and
  8.9 mm from rest, on 0.5 m 33.9, 33.9 and 32.2 mm (the manual: 3.5 cm), the third review's figures under numpy 2.5.4
  to the digit. These are figures of a grid and of that stop: 1.5 cm keeps 4.1 mm of room over the largest of them,
  and is not proved for every direction and turn. Since 2026-12-04 the manual says that its bounds hold for a pelvis
  that rests on its target and what a goal sent just after either stop can add (the section of that date, below).
- *The robot-robot rule* (section 8; `physics.py`, `Safety.tick`): the hardest single contact between the two robots
  counts, not a sum.
- *`base_moving` under a tiny command* (section 6; `cell.py`, `get_state`): it is true when the commanded velocity's
  norm (m/s and rad/s together) is above 0.0001, so a velocity command of 0.0001 or less reads as zero; and on a robot
  held 5 cm behind its target, where the 5 cm limit (`control.py`) halves the commanded velocity's forward and sideways
  parts in every tick, so does a command of up to 0.0002 m/s forward and sideways without a turn (the cell's controller
  with a held pelvis: 0.0002, 0.00015 and 0.00011 m/s forward and 0.00015 m/s sideways read false, 0.00025 m/s true;
  the turn part is not halved).
- *Two cases in which a line takes longer* (section 5; `control.py`, the line duration; the third bullet above): in a
  call that commands both arms, a line can take a longer duration, never a shorter one, when the other arm's present
  or previous pose target was given with `path: "joint"`.

The ninth concerns this file. The maintainers' note above now names the arm examples (their servos are built with
`dampratio` too; 0.7 to 6 mm of room). And the figures above of a goal's pelvis path against the rule's path (6.4 cm on
1 m, 17.5 cm on 2 m, 24.8 cm on 3 m) are for turns up to 90 deg and two start headings: with turns up to 180 deg and a
third heading the third review measured 7.2, 19.1 and 29.3 cm, which the manual's wording ("by centimetres on a 1 m move
and by up to about 0.2 m on 2 m and 0.3 m on 3 m") covers.

The given documents that changed are `cell_manual.md` and its mirror (`tests/given_hashes.json` holds its new sha256).
No file of the cell, the lab, the reference, the grader or the scoring changed, and no score can change.

## 2026-12-04: the base bounds just after a stop, and the half turn (documents only)

**The defect.** When the pelvis' commanded target comes within 5 mm / 0.01 rad of a goal, `control.py` puts it on the
goal and zeroes the commanded velocity in the same tick, so `base_moving` (`cell.py`: the commanded velocity's norm
above 1e-4) turns false while the pelvis, which trails its target, is still up to 5.5 mm from it; after a velocity
command is replaced by zero the flag turns false with the pelvis up to 3 mm from its target. Section 5's bounds were
measured from rest. The review of the change of 2026-12-03 found that a goal sent at the end of a goal move can leave
its line by more than the printed 3.5 cm on a 0.5 m move.

**What changed.** After "these figures are bounds." section 5 now says: "They hold for a pelvis that rests on its
commanded target. At the end of a goal move the controller puts the target on the goal from up to 5 mm away and
`base_moving` turns false in that tick, while the pelvis still closes about 5 mm to it over the next 0.4 s (about 3 mm,
over the next 0.3 s, after a velocity command is replaced by zero); a goal sent in that time can exceed these bounds by
up to 6 mm. A goal whose heading is exactly opposite to the robot's heading can turn either way: the controller turns
by the sign of the difference between the goal's heading and the heading of the pelvis' commanded target, taken
between minus and plus half a turn." (`control.py`: the turn part of a goal's approach is the gain times `wrap(goal
yaw - target yaw)`, a value in [-pi, pi).) No printed bound or other figure changed.

**How it was measured.** In the task's image (MuJoCo 3.16.0, numpy 2.5.3, the pinned robot model), render off, with
one robot alone in free motion driven by this cell's `robot.g1_spec`, `control.RobotController`, solver options and
tick (the third review's harness), and checked in the task's own `Cell` through `command`, `step` and `get_state`
(the same figures to the fourth decimal wherever nothing touched the robot).

- The stops: 1,776 goal moves from rest (first goals of 0.02 to 2 m in twelve directions with six turns at four
  headings, 48 of them with 3.86 kg on the wrists, the heaviest board's mass) and 158 velocity commands held for 2 s
  and replaced by zero (18 with the mass). In the tick `base_moving` turned false the pelvis was 0.003 to 5.49 mm from
  its target at the end of a goal move, and within 0.5 mm of it from at most 0.38 s on; after a velocity stop up to
  2.99 mm, within 0.5 mm from at most 0.28 s on. The manual rounds these to "about 5 mm ... over the next 0.4 s" and
  "about 3 mm, over the next 0.3 s".
- The bounds: second goals of 0.25, 0.5 and 1 m in 36 directions with 13 turns (-180 to 180 deg by 30 deg), each sent
  in the tick `base_moving` turned false and again from rest 2 s later, after 56 goal moves and 18 velocity stops; for
  the worst of these also 1 to 50 ticks after the stop, and with the board's mass; local searches around the two worst
  cells of each length (headings and first goals 5 and 10 deg off, second goals 2 and 4 deg off in direction and 5 and
  10 deg in turn); 2 m from three run-ups for information. A departure is the largest distance of the pelvis, and of
  its commanded target, from the straight segment from where it was when the goal was sent to the goal.

Per printed bound, over the grid and the local searches (goals sent up to 0.4 s after either stop count as after a
stop; the larger of the pelvis' and the target's departure):

| bound printed | from rest, largest | after a stop, largest | difference | room of the bound over from rest | room of the bound + 6 mm over after a stop |
|---|---|---|---|---|---|
| 1.5 cm up to 0.25 m (moves of 0.25 m) | 9.26 mm | 13.79 mm | 4.54 mm | 5.74 mm | 7.21 mm |
| 3.5 cm up to 0.5 m (0.5 m) | 33.00 mm | 36.65 mm | 3.65 mm | 2.00 mm | 4.35 mm |
| 17 cm up to 1 m (1 m) | 160.25 mm | 163.43 mm | 3.17 mm | 9.75 mm | 12.57 mm |
| 14 cm up to 1 m without a turn (1 m) | 135.48 mm | 139.06 mm | 3.57 mm | 4.52 mm | 6.94 mm |
| 53 cm up to 2 m (2 m, three run-ups) | 449.96 mm | 454.02 mm | 4.05 mm | 80.04 mm | 81.98 mm |
| 42 cm up to 2 m without a turn (2 m, three run-ups) | 397.10 mm | 400.06 mm | 2.96 mm | 22.90 mm | 25.94 mm |

Only the 0.5 m bound is exceeded after a stop (by up to 1.65 mm). The sentence claims these class figures and no more:
every difference is at or below 6 mm, and every departure after a stop is within its bound plus 6 mm.

**What the sentence does not say.** It makes no claim per goal. The departure of one and the same goal (the same
distance, direction and turn relative to the pelvis) can differ by centimetres between a start at rest and a start
just after a stop, in two cases; in both, every departure stayed inside the bounds as the manual now states them.

- *At half a turn* the goal can turn the other way, and its path bends to the other side. After the stop the largest
  departure was up to 6.5 mm (0.25 m), 20.7 mm (0.5 m) and 87.9 mm (1 m) above the same goal's from rest (on 1 m 107.9
  against 20.0 mm); in other such cells it was the start at rest that bent further. The side is set by the sign of a
  small heading difference (below), so it can also differ between two starts after the pelvis has closed on its target's
  position (sent 0.4 or 0.5 s against 2 s after the stop: up to 16.4 mm on 0.5 m and 79.4 mm on 1 m). The controller's
  own record showed it on nine such goals, three per length, after goal moves and after velocity stops: from one of the
  two states the commanded turn rate stayed positive over the whole move and the target's heading turned by plus half a
  turn, from the other negative and minus half a turn, each time the sign of the goal's heading minus the target's taken
  between minus and plus half a turn. At the send the pelvis' heading and its target's differed, in these nine, by 1.2
  to 439 micro-radians just after the stops and by less than 1e-10 rad at rest, and by up to 7.6 milliradians over all
  1,934 stops of the run-ups. The controller alone, at six headings, turned a goal at its target's heading plus half a
  turn plus or minus 1e-9 or 1e-6 rad by that sign, and one at exactly that heading plus pi clockwise (`wrap` maps pi to
  -pi).
- *On 1 m moves with large turns* (60 to 175 deg here) the 5 cm limit of section 5 acts in a different number of
  ticks from the two states (0 against 1 or 2, or 2 against 0), and the path moves with it, either way: after the stop
  up to 9.8 mm further on the grid (154.2 against 144.5 mm, a turn of 150 deg) and 22.7 mm in a local search (113.1
  against 90.4 mm, a turn of 175 deg); from rest up to 9.3 mm further (158.8 against 149.5 mm, a turn of 60 deg, with
  the board's mass).

Per length, the largest excess of one goal after a stop over the same goal from rest was 6.5, 20.7 and 87.9 mm at
half turns and 6.0, 5.9 and 22.7 mm at other turns (9.8 mm on the grid alone).

**Known limits.** These are figures of grids and searches of one robot in free motion, not a proof for every
direction, turn and length (each class was measured at its longest length; 2 m from three run-ups, longer moves not
after a stop). A robot that something holds or touches is outside them, as before: in the cell, one 1 m goal from rest
along which robot a met robot b left its line by 98 mm and had not ended after 12 s. The figures depend on the MuJoCo
pin like the others (the maintainers' note above).

**What stays.** Every bound and figure that section 5 printed before; the cell and the lab's copy, the reference, the
grader and the scoring: no score can change. The given documents that changed are `cell_manual.md` and its mirror
(`tests/given_hashes.json` holds its new sha256).
