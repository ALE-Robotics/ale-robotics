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
  turns false when the commanded velocity reaches zero, while the pelvis still closes the last millimetres to its
  target (1.7 and 2.3 mm in the two run-ups measured then; up to 8.5 mm over the stops of 2026-12-04, below). A
  goal sent then is, as far as a program can tell, a move that starts at rest; on 0.25 m its pelvis left the straight
  line by up to 10.9 mm, over the manual's 1 cm (8.9 mm from true rest). The bound for moves up to 0.25 m is now
  1.5 cm. Measured again for this revision with the third review's script in the task's image (MuJoCo 3.16.0, numpy
  2.5.3; directions by 10 deg, turns by 30 deg): on 0.25 m 10.9 mm just after that stop, 10.8 mm five ticks later and
  8.9 mm from rest, on 0.5 m 33.9, 33.9 and 32.2 mm (the manual: 3.5 cm), the third review's figures under numpy 2.5.4
  to the digit. These are figures of a grid and of that stop: 1.5 cm keeps 4.1 mm of room over the largest of them,
  and is not proved for every direction and turn. Since 2026-12-04 the manual says that its bounds hold for a goal sent
  while the pelvis rests on its target, on a robot that nothing obstructs, that stands in the posture every episode
  starts in and that moves nothing but its base (no stand-height, waist or arm move), what a goal sent before that can
  add, and that on such a robot one sent after one second in which `base_moving` has read false, no base command was
  sent and the stand height, the waist and the arms were at rest stays within them (the section of that date, below).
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

**The defect.** `base_moving` (`cell.py`: the commanded velocity's norm above 1e-4) reads the controller's commanded
velocity, not the pelvis. When the commanded target comes within 5 mm / 0.01 rad of a goal, `control.py` puts it on the
goal and zeroes the commanded velocity in the same tick, whatever the target's speed (the only place where it is set to
zero outright); after a velocity command is replaced by zero, or a goal is cancelled (`base_goal: null`, or a velocity
command, which cancels a goal), the commanded velocity comes down within its acceleration limits. Either way the flag
turns false while the pelvis, which trails its target, is still off it, by an amount that depends on the history: up to
the controller's 5 cm limit (section 5) when a goal sent while the base still moves is entered by the moving target.
Section 5's bounds were measured from rest. The review of the change of 2026-12-03 found that a goal sent at the end of
a goal move can leave its line by more than the printed 3.5 cm on a 0.5 m move. The reviews of the passage's first two
forms found that each stated for every stop what had been measured for some kinds: the first gave a figure for a
velocity stop ("about 3 mm, over the next 0.3 s") measured on commands held 2 s only; the second said "the last
millimetres" and "up to 6 mm" of every goal that is reached, measured on goals sent at rest, while a goal sent while the
base still moves, a few centimetres ahead on its line, is reached at speed with the pelvis centimetres from its target.
The review of the third form found that its one-second rule, measured on a robot in free motion, was stated for every
robot, while a robot that something holds off its commanded target reads `base_moving` false for as long as it is held
(section 6); the rule now names its scope, and clause (1) below names the parts of the commanded velocity that the 5 cm
limit halves. The review of the fourth form found that the bounds' condition and the rule, so scoped, still covered two
kinds of state that no run had held, on a robot that nothing obstructs: goals within the reach tolerance of the
commanded target, which move the target while `base_moving` stays false, and the robot's own arm, waist and stand-height
moves, which push the pelvis off its target; the condition and the rule now leave both out (Known limits, below). Read
again, the fifth form left the stand height open: section 5 names `stand_height` in the base's bullet, so "moves nothing
but its base" could be read to allow a stand-height move, and the rule ("no base command was sent and nothing else of
the robot has moved") then asked only that no stand-height command be sent in the second, while a stand-height move goes
on after its command (`control.py`: the stand target moves towards the commanded height at 0.15 m/s). The condition now
names the moves it leaves out, and the rule the rest of the stand height, the waist and the arms, which a run in the
task's image measured ("After posture moves", below). The review of the sixth form found that the condition named no
posture, while the bounds are the start posture's: in the task's own `Cell`, a robot at rest on its target that nothing
touched and that moved nothing but its base, with a panel in each hand at arm's length and the waist turned and bent,
left the line of a 0.5 m goal by more than the printed 3.5 cm. By the code nothing makes the pelvis' path independent of
the posture and the load: every body of the robot is gravity-compensated and what it holds is not (`robot.py`), a grip
welds the board to the hand at its pose (`physics.py`, `Grips`), so the board's weight and inertia load the arm and
through it the base servos, and the controller moves the commanded target by the same rule whatever the robot carries
and however it stands (`control.py`). The condition now names the start posture, and one sentence gives an example of
another posture with a figure measured in the task's image ("Posture and load", below).

**What changed.** After "these figures are bounds." section 5 now says: "They hold for a goal sent while the pelvis
rests on its commanded target, on a robot that nothing obstructs, that stands in the posture every episode starts in
(the stand height, the waist and the arms as at the start) and that moves nothing but its base (no stand-height, waist
or arm move) until the goal's move has ended. In another posture they can be exceeded (for example by about 1 mm on a
move of up to 0.5 m with a 2.6 kg board hanging from each hand, the arms held out straight and the waist turned a
quarter turn and bent forward). `base_moving` reads false as soon as the commanded velocity is zero, which can be before
the pelvis is at rest: it may still be closing on its target, by millimetres after a goal sent at rest is reached, a
goal is cancelled or a velocity command is replaced by zero, and by up to 5 cm after a goal that was sent while the base
still moved is reached (the controller counts a goal as reached as soon as its target is within 5 mm and 0.01 rad of the
goal, whatever the speed, and sets the commanded velocity to zero in that tick). A goal sent then can exceed these
bounds, by millimetres in the first case and by centimetres in the second; on such a robot, a goal sent after one second
in which `base_moving` has read false, no base command was sent and the stand height, the waist and the arms were at
rest stays within them. A goal whose heading is opposite to the robot's heading, exactly or to within a fraction of a
degree, can turn either way: the controller turns by the sign of the difference between the goal's heading and the
heading of the pelvis' commanded target, taken between minus and plus half a turn." (`control.py`: the turn part of a
goal's approach is the gain times `wrap(goal yaw - target yaw)`, a value in [-pi, pi).) Two sentences beside it gained
one clause each, which the passage would otherwise contradict: in section 5 a goal sent while the base still moves
"starts from the present commanded velocity, which changes only within the acceleration limits, except that it is zero
at once when a goal is reached, and its forward and sideways parts are halved where the 5 cm limit acts" (`control.py`:
a reach sets the commanded velocity to zero, and the 5 cm limit halves its forward and sideways parts, not its turn
part, in every tick it acts, as the manual's next bullet says); and section 6's sentence on a velocity command other
than zero now ends "the flag is the commanded velocity's, so it can read false for a single tick in mid-move when the
commanded velocity passes through zero (at a reversal, or under a goal sent while the base moved)" (`control.py`: each
part of the commanded velocity moves towards its wanted value by at most its acceleration step a tick, so all of them
can pass through zero in the same tick and leave it in the next). This passage changes no printed bound. It states what
the controller guarantees (the flag's definition, the reach rule, the 5 cm limit), gives no distance or time for a stop
beyond "millimetres" and that limit, and gives one rule a program can act on; each of its statements that is not the
code's was measured over every kind of stop it names, on a robot in free motion that moves nothing but its base, and its
condition and rule also after the robot's own posture moves and after goals within the reach tolerance; the bounds are
claimed in the start posture, which was measured with loads up to the heaviest that two hands hold; the example of
another posture is a measured figure, not a bound (below).

**How it was measured.** In the task's image (MuJoCo 3.16.0, numpy 2.5.3, the pinned robot model), render off, with one
robot alone in free motion, in the start posture and given base commands only (its arms, waist, stand height and hands
were never commanded; the runs "After posture moves" and "Posture and load" below commanded them, the second also in the
task's own `Cell`), driven by this cell's `robot.g1_spec`, `control.RobotController`, solver options and tick (the third
review's harness: it reproduced the earlier runs' saved figures to the fourth decimal before each run, and every stop or
reach regenerated for a later stage equalled its state bit for bit). The board's mass of these runs (3.86 kg) is added
to the two wrist links, which the robot model compensates for gravity like every body of the robot (`robot.py`), so it
adds the board's mass at the wrists, as inertia: not its weight, and not its extent (a held board hangs from the grip's
weld with its centre away from the hands); with the weight left uncompensated, two states of the run after posture moves
gave largest departures within 0.01 mm of the same states with the inertia alone. Every line below was registered before
its run. "A goal sent at rest" is read as the passage's first sentence puts it: sent while the pelvis rests on its
commanded target; a goal sent while `base_moving` reads false and the pelvis still closes on its target is one "sent
while the base still moved", and the sets below are sorted so. Read by the flag instead, the clause "by millimetres
after a goal sent at rest is reached" would not hold: by `control.py` a goal sent in the tick of a reach at speed that
lies within 5 mm and 0.01 rad of the commanded target counts as reached in its first tick, while the pelvis is still
centimetres from its target. A departure is the largest distance of the pelvis, and of its commanded target, from the
straight segment from where it was when the goal was sent to the goal; an exceedance is a departure minus the printed
bound that applies (15, 35 and 170 mm; 140 mm on 1 m without a turn; 530 mm on 2 m, 420 mm without a turn, and 870 mm,
0.29 of the length, on 3 m).

- *Stops of the first kind* ("`base_moving` reads false as soon as the commanded velocity is zero", "by millimetres
  after a goal sent at rest is reached, a goal is cancelled or a velocity command is replaced by zero"): 25,106 stops,
  each with and without 3.86 kg on the wrists (the heaviest board's mass): velocity commands held from 2 ticks to 4 s
  and replaced by zero (single-axis, with equal forward and sideways parts, other two-axis ones and with a turn; 6,380),
  reversed commands (3,240), two-command histories (3,006), goals of 0.3 to 2 m cancelled by `base_goal: null` and by a
  zero velocity command 0.05 to 1.5 s after they were sent (3,888 each) and goal ends of first goals of 6 mm to 1 m
  (4,704); every goal of the set was sent at rest. In every one `base_moving` read false in the first tick in which the
  commanded target no longer moved (at a goal's end in the tick the target was put on the goal) and stayed false; so did
  `get_state` in the task's own `Cell` for twelve histories of every kind. In that tick the pelvis was up to 8.52 mm
  from its target (a two-command history ending in a reversal, with the board's mass; at most 7.11 mm after a held
  command, 8.08 mm after a reversed one, 7.06 mm after a cancelled goal, 5.52 mm at a goal's end), and it stayed within
  0.5 mm of it from at most 0.51 s after the stop on (0.38 s at a goal's end). Registered: above 12 mm, or later than
  1.0 s, would have stopped the sentence.
- *Goals reached while the base still moves* ("by up to 5 cm after a goal that was sent while the base still moved is
  reached", and the parenthesis): 102,516 goals sent while the base moved, each with and without the mass, at headings
  0, 45 and 90 deg: under velocity commands held 1.5 s (0.1 to 0.5 m/s forward, 0.1 to 0.3 m/s sideways, six with both,
  four with a turn) or still accelerating (two), and under a 1 m and a 2 m goal at speed, the new goal written from the
  pelvis' pose 0 to 30 cm ahead on the line of travel by 1 cm, up to 6 mm to either side and up to 0.5 deg off its
  heading; and turn goals at the pelvis' position, 0.3 to 20 deg ahead, sent while the base turned at 0.2 to 0.8 rad/s.
  Each was watched until the flag had read false for 2 s. 12,502 of them were reached at speed (in a reach tick whose
  commanded speed the tick before was above 0.02 m/s or 0.02 rad/s): the pelvis was then up to 45.13 mm from its target
  (the largest over every false reading of every goal, too). Registered: above 50.5 mm (the 5 cm limit and half a
  millimetre for the tick) would have stopped the passage. After none of the 12,502 goals whose first reach was at speed
  did the flag read true again; in 299 of them the 5 cm limit pulled the target back off the goal in the reach tick, and
  the flag stayed false (by `control.py` it stays false only while the target lies within the reach rule's 5 mm and 0.01
  rad of the goal at each tick's start). Away from a reach the flag read false for a single tick 157 times, in 157 goals
  (each under a velocity command, the new goal 0 to 5 cm ahead of the pelvis: the commanded velocity turned back towards
  it, and every part of it passed through zero in the same tick); no such reading lasted more than one tick.
- *Goals sent in the tick the flag reads false* ("A goal sent then can exceed these bounds, by millimetres in the first
  case and by centimetres in the second"): first passes of 40 directions and turns per length (120 goals: at each length
  the 40 that left their lines furthest, against their bound, when sent in the stop tick in the run from twelve stops
  below), sent in the tick the flag first read false: from the 400 stops of the first kind of largest distance
  (6.60 to 8.52 mm from the target), the largest exceedance was 3.91 mm (registered: 10 mm or more would have stopped
  the passage); from the 400 reaches at speed of largest distance (41.54 to 45.13 mm), 42.47 mm (registered: 10 mm or
  more prints "by centimetres"). Before them, from twelve stops of the first kind (for each kind the passage names, a
  goal reached, a goal cancelled and a velocity command replaced by zero, the two of largest distance and the two of
  longest closing time), second goals of 0.25, 0.5 and 1 m in 36 directions with 13 turns (-180 to 180 deg by 30 deg),
  sent 0, 1, 2, 3, 5, 8, 12, 20, 35 and 60 ticks after the stop, and local searches around the 30 moves of largest
  departure of each class (direction and turn within 15 deg by 3 deg, the send tick within 2 ticks; 1 m without a turn
  also by 1 deg in direction): 201,019 moves, the largest exceedance 2.95 mm (these twelve stops were chosen by their
  distance and closing time, not by the departure they give); and the goal-end run of the same day: second goals on the
  same grid after 56 goal ends and 18 velocity stops held 2 s, sent 0 to 50 ticks after the stop, with the board's mass,
  local searches, 2 m from three run-ups for information.
- *Goals sent after one second* ("on such a robot, a goal sent after one second in which `base_moving` has read false,
  no base command was sent and the stand height, the waist and the arms were at rest stays within them", "They hold for
  a goal sent while the pelvis rests on its commanded target, on a robot that nothing obstructs, that stands in the
  posture every episode starts in (the stand height, the waist and the arms as at the start) and that moves nothing but
  its base (no stand-height, waist or arm move) until the goal's move has ended"): from the 12 stops of the first kind
  and the 20 reaches at speed whose first-pass goals exceeded their bounds most (by that selection the twenty reaches
  all came after one run-up, `base_velocity` (0.5, 0.1, 0) held 1.5 s at heading 0 with the mass and a goal 5 or 6 cm
  ahead, and the twelve stops are all two-command histories with the mass), the full grids above sent in the tick of the
  hundredth consecutive false reading (0.99 s after the first; a true reading would have started the count again, which
  happened for none of the 32) and the 120 first-pass goals at the two-hundredth: every departure within its printed
  bound (at most 9.26 mm, 33.06 mm, 160.27 mm, 135.20 mm against 15, 35, 170 and 140 mm; the pelvis was at most 0.024 mm
  from its target at the hundredth reading). Registered: one departure above its bound would have stopped the passage.
  Before them, from 41 stops of the first kind (for each of the six kinds of the list above the five of largest distance
  and the five of longest closing time), the same grids sent 1.0 and 2.0 s after the stop: every departure within its
  printed bound (at most 9.25, 33.05, 160.27 and 135.20 mm; in the stops of these largest departures the pelvis was
  0.004 to 0.012 mm from its target at 1.0 s). What carries the rule beyond these states, for a robot that moves nothing
  but its base and is given no base command in that second, is the closing time: in each of the 102,516 goals of the
  at-speed set the flag read false from the reach on, and the pelvis was within 0.5 mm of its target from at most 0.66 s
  after the reach (0.43 s where the reach was not at speed).
- *After posture moves, after goals within the reach tolerance, and in other postures* (the condition "that moves
  nothing but its base (no stand-height, waist or arm move)" and the rule's "no base command was sent and the stand
  height, the waist and the arms were at rest"): in the same image and harness, one robot alone in free space (nothing
  touched it), each state reset at the origin at its heading (0, 45 or 90 deg) and left 2 s at rest before its program
  (and 2 s after a first posture where it has one), arm moves given as joint targets, with and without the mass; at each
  send the full grids above (1,404 goals): 54 sends, 75,816 goals, every departure within its printed bound, and
  `base_moving` false at every tick of every program. After posture moves (20 states: the arms forward-up, from there
  back to the start posture, the left arm alone forward-up, the waist pitched 0.5 rad, the waist yawed 1.5 rad with the
  arms to the left, the stand height from 0.793 to 0.48 m and from 0.48 to 0.80 m, three moves of the arms, the waist
  and the stand height together, stand-height moves of 0.15 and 0.075 m timed so that the stand target stood still for
  the last 1 or 51 ticks before the send, and both hands closed in the last ten ticks of the second) the goals were sent
  at the earliest tick each of two readings of the second allows (the hand states ten ticks after the hands' command).
  By the first, the second holds no base or stand-height command, no change of an arm or waist servo target and no true
  reading, while a stand-height move commanded before it may still run in it (20 sends): at one of them, after a
  stand-height move from 0.48 to 0.80 m with the mass whose stand target moved until the send, the pelvis was 2.14 mm
  from its target, moving at 13.5 mm/s, while its goals stayed within their bounds (33.90 mm on 0.5 m, 1.10 mm of room,
  the least of the run); at the others it was at most 0.14 mm from its target. By the second, the stand-height target
  too stands still in the second (14 sends): the pelvis at most 0.014 mm from its target, every goal within its bound
  (at most 10.25, 33.23, 160.38 and 134.82 mm). So the rule names the stand height's rest ("the stand height, the waist
  and the arms were at rest"), not only that no stand-height command was sent in the second. After goals within the
  reach tolerance (16 sequences of 1 to 30 goals of up to 4.9 mm and 0.0099 rad, each written from the commanded target
  as it stood, one every 1 to 10 ticks), sent one second after the last: the pelvis at most 0.026 mm from its target,
  every goal within its bound (at most 9.29, 32.70, 159.66 and 135.28 mm). From rest, 2 s after the last target change,
  in other postures (12 states: a squat at 0.48 m, the arms forward-up, the waist pitched 0.5 rad, all three, the arms
  spread sideways, each with and without the mass, and the hands closed in the goal's own command call from the start
  posture and from all three): every departure within its bound (at most 10.33, 33.60, 158.81 and 134.67 mm). These
  twelve stood at heading 0, none with the waist turned, with at most one board's mass on the wrists; they are not the
  bounds' scope, which names the start posture (the next bullet). Registered: at every send after posture moves and
  after goals within the tolerance the pelvis within 0.5 mm of its target and the flag false, and at every send every
  departure within its bound; the first reading failed the first part once (above), and the second reading and the rest
  held both.
- *Posture and load* (the condition "that stands in the posture every episode starts in (the stand height, the waist and
  the arms as at the start)" and the example sentence): the sixth review found, in the task's own `Cell` outside the
  task's image, a state inside every condition the sixth form named in which a 0.5 m goal left its line by more than
  3.5 cm (from rest, nothing touching the robot or what it holds, nothing but the base moving; a board in each hand, the
  arms held out straight, the waist turned and bent). One run in the task's image, its lines registered before it. The
  harness reproduced the saved figures to the fourth decimal again, and two states of the posture run goal by goal (936
  goals); the task's own `Cell`, with the runs' 3.86 kg added to robot a's wrist links, gave the harness's figure of the
  same state to the fourth decimal (35.3956 mm). Each `Cell` state was set up grader side (robot a's start pose in the
  layout before a reset, the boards put at the hands before the hands closed on them) and driven from there by the
  cell's own calls; a `Cell` goal counts only where nothing touched robot a or its boards from the send to the end of
  the move, no grip slipped and no safety record was written (8,409 of the review's state's 14,040 goals and 5,217 of
  the start posture's 7,020; in the others a hanging board swung into the robot's legs or touched the room or another
  part, the more often the longer the move). *In the start posture*, from rest, at headings 0 to 90 deg by 7.5 deg, with
  no load and with 3.86, 5.22 (two horizontal boards) and 5.845 kg (a side panel with the top locked on, the heaviest
  load of the parts that two hands hold) on the wrist links, full grids at 0.25, 0.5 and 1 m: 73,008 goals, every
  departure within its printed bound (at most 9.37, 33.25, 160.38 and 135.68 mm); at 2 and 3 m from the same states with
  no load and with 5.845 kg at 0, 22.5, 45, 67.5 and 90 deg (9,360 goals, each of them ended): at most 453.00 mm on 2 m,
  396.70 mm without a turn and 749.19 mm on 3 m (against 530, 420 and 870 mm); on 0.5 m at 112.5, 157.5, 202.5 and
  337.5 deg with the four loads (7,488 goals): at most 33.25 mm; in the `Cell` with the top in the left hand and the
  bottom in the right (2.61 kg each, held by the middle of a long edge, hanging), at 0 to 90 deg by 22.5 deg: every
  clean goal within its bound (at most 9.35, 33.34, 158.85 and 134.41 mm). Registered: one departure above its bound in
  these sets would have stopped the sentence (the scope would then have needed a load or a heading as well). *In other
  postures with a load*: the five postures of the review's search that left their lines furthest with the runs' mass
  (the waist turned 1.57 or 1.80 rad, rolled 0.52 and pitched 0.52 rad, both arms straight, raised forward and rolled
  outward, in a squat or at 0.65 m; 3.86 kg on the wrist links), and the review's state in the `Cell` (standing, the
  waist turned 1.57 and pitched 0.52 rad, both arms straight and raised forward, the wrists pitched 1.3 rad; the top in
  the left hand and the bottom in the right) at two places in the room, each at -30, -22.5, -15, 0 and 22.5 deg: 27
  goals over their bound, every one on 0.5 m (15 of the five postures, at -15 to -30 deg, at most 35.40 mm; 12 of the
  review's state, at every heading, at most 35.58 mm at -22.5 deg, the goal at 250 deg with a +30 deg turn, the same at
  both places); the other classes within their bounds. Registered: no exceedance would have left the example out, and
  one above 3.0 mm, or above 1.0 mm in another class, would have stopped it; the example prints the largest, 0.58 mm,
  rounded up to the next millimetre ("by about 1 mm"), and the state it was seen in. In that state the hands are 0.53 m
  to the robot's left and 0.93 m above the floor, the elbows nearly straight (166.5 deg between the shoulder, elbow and
  wrist-roll joint anchors, from the model's kinematics; 159.8 deg by the same measure in the start posture) and the
  wrists pitched 1.3 rad.
- *The half turn* ("exactly or to within a fraction of a degree"): goals at the pelvis' position with a heading 180 + o
  deg from the robot's heading, o from -0.5 to 0.5 deg by 0.1 and at 1, 1.1, 1.5, 2, 5, 10 and 30 deg either side, sent
  in the tick 18 goal moves stopped (17 of them ending with their turn), 2 s later, and after a fresh start at rest.
  Just after a stop, for o from -0.4 to 0.4 deg the goal turned left from about half of the states and right from the
  others; from 0.5 deg on, every goal turned the shorter way. At rest every goal 0.1 deg or more off opposite turned the
  shorter way, and one exactly opposite either way. The pelvis' heading and its target's differed by up to 7.55 mrad
  (0.43 deg) in the stop tick over all the stops (at most 1.49 mrad after a velocity stop or a cancelled goal) and by at
  most 8.29 mrad (0.47 deg) while the base moved, far below the controller's 0.1 rad yaw limit. Registered: a goal more
  than 1 deg off opposite turning the longer way would have stopped the clause.

Per printed bound, over the runs above (the larger of the pelvis' and the target's departure; from rest: the goal-end
run's rest grids and the 2.0 s grids; after a stop of the first kind: the goal-end run, the run from twelve stops and
the first pass from 400 stops; after a reach at speed: the first pass from 400 reaches; after one second: the 1.0 and
2.0 s grids from 41 stops and the grids from the 32 states at the hundredth and two-hundredth false reading):

| bound printed | from rest, largest | after a stop of the first kind, largest | after a reach at speed (first pass), largest | sent after one second of false readings, largest |
|---|---|---|---|---|
| 1.5 cm up to 0.25 m (moves of 0.25 m) | 9.26 mm | 15.89 mm | 57.47 mm | 9.26 mm |
| 3.5 cm up to 0.5 m (0.5 m) | 33.05 mm | 38.91 mm | 65.25 mm | 33.06 mm |
| 17 cm up to 1 m (1 m) | 160.27 mm | 165.55 mm | 186.04 mm | 160.27 mm |
| 14 cm up to 1 m without a turn (1 m) | 135.48 mm | 140.29 mm | 161.80 mm | 135.20 mm |
| 53 cm up to 2 m (2 m, three run-ups of the goal-end run) | 449.96 mm | 454.02 mm | - | - |
| 42 cm up to 2 m without a turn (the same) | 397.10 mm | 400.06 mm | - | - |

In these runs, after a stop of the first kind the 0.25 m bound was exceeded by up to 0.89 mm; the 0.5 m bound was
exceeded by up to 3.91 mm; the 1 m bound without a turn was exceeded by up to 0.29 mm, the others held; after a reach at
speed, sent in the reach tick, the 0.25 m bound was exceeded by up to 42.47 mm; the 0.5 m bound was exceeded by up to
30.25 mm; the 1 m bound was exceeded by up to 16.04 mm; the 1 m bound without a turn was exceeded by up to 21.80 mm; one
second after either, no printed bound was exceeded.

In the posture-and-load run (above), per printed bound (the larger of the pelvis' and the target's departure; in the
`Cell` the clean goals only):

| bound printed | start posture, no load to 5.845 kg on the wrists, 0 to 90 deg | start posture, two horizontal boards in the `Cell`, 0 to 90 deg | five other postures, 3.86 kg on the wrists, -30 to 22.5 deg | the review's state, two horizontal boards in the `Cell`, -30 to 22.5 deg |
|---|---|---|---|---|
| 1.5 cm up to 0.25 m | 9.37 mm | 9.35 mm | 11.53 mm | 10.70 mm |
| 3.5 cm up to 0.5 m | 33.25 mm | 33.34 mm | 35.40 mm | 35.58 mm |
| 17 cm up to 1 m | 160.38 mm | 158.85 mm | 160.82 mm | 160.82 mm |
| 14 cm up to 1 m without a turn | 135.68 mm | 134.41 mm | 135.23 mm | 135.16 mm |
| 53 cm up to 2 m (no load and 5.845 kg, five headings) | 453.00 mm | - | - | - |
| 42 cm up to 2 m without a turn (the same) | 396.70 mm | - | - | - |
| 0.29 of the length on longer moves (3 m: 87 cm; the same) | 749.19 mm | - | - | - |

**What the passage does not say.** It gives no upper bound of the exceedance in the first second, of either case: "by
millimetres" in the first case stands on the runs above (at most 3.91 mm over a printed bound), and "by centimetres" in
the second is what a first pass of 120 goals from 400 reaches at speed found (42.47 mm), not the most a goal sent then
can exceed a bound. It makes no claim per goal. The departure of one and the same goal (the same distance, direction and
turn relative to the pelvis) differs between a start at rest and a start just after a stop: by millimetres always,
because the pelvis starts off its target and closes that distance during the move, and by centimetres in two cases; none
of them took a departure beyond what the table above gives after a stop of the first kind.

- *The lag itself*: in the run from the twelve stops a goal at a turn other than half a turn left its line by up to
  9.3 mm (0.25 m), 8.1 mm (0.5 m) and 8.5 mm (1 m) more than the same goal sent 2 s after the same stop (the goal-end
  run: up to 6.0 and 5.9 mm on 0.25 and 0.5 m); of the 1,141 such goals more than 6 mm above it, 1,139 had the same
  number of ticks of the 5 cm limit as their reference, so the difference is the pelvis closing the distance (up to
  8.5 mm) it had at the send.
- *At half a turn* the goal can turn the other way, and its path bends to the other side. In the goal-end run the
  largest departure after the stop was up to 6.5 mm (0.25 m), 20.7 mm (0.5 m) and 87.9 mm (1 m) above the same goal's
  from rest (on 1 m 107.9 against 20.0 mm); in the run from the twelve stops, against the same goal 2 s after the same
  stop, up to 9.6, 20.1 and 80.8 mm; in other such cells it was the later start that bent further. The side is set by
  the sign of a small heading difference (above), so it can also differ between two starts after the pelvis has closed
  on its target's position (sent 0.4 or 0.5 s against 2 s after the stop: up to 16.4 mm on 0.5 m and 79.4 mm on 1 m).
  The controller's own record showed it on nine such goals, three per length, after goal moves and after velocity stops:
  from one of the two states the commanded turn rate stayed positive over the whole move and the target's heading turned
  by plus half a turn, from the other negative and minus half a turn, each time the sign of the goal's heading minus the
  target's taken between minus and plus half a turn. The controller alone, at six headings, turned a goal at its
  target's heading plus half a turn plus or minus 1e-9 or 1e-6 rad by that sign, and one at exactly that heading plus pi
  clockwise (`wrap` maps pi to -pi), written as that heading plus pi; written another way (for example that heading
  minus pi) the rounding decides.
- *On 1 m moves with large turns* (60 to 175 deg in the goal-end run) the 5 cm limit of section 5 acts in a different
  number of ticks from the two states (0 against 1 or 2, or 2 against 0), and the path moves with it, either way: after
  the stop up to 9.8 mm further on the grid (154.2 against 144.5 mm, a turn of 150 deg) and 22.7 mm in a local search
  (113.1 against 90.4 mm, a turn of 175 deg); from rest up to 9.3 mm further (158.8 against 149.5 mm, a turn of 60 deg,
  with the board's mass); in the run from the twelve stops the later start went up to 17.6 mm further on 1 m (with such
  ticks 1 against 0).
- *A goal sent while the base still turns*: the half-turn clause gives the rule, but the commanded turn rate comes down
  within 1.5 rad/s^2 while the target's heading moves on, so a goal near opposite sent while the base turns goes on the
  way it is turning, the longer way, well beyond opposite: up to about w^2 / (2 x 1.5 rad/s^2) beyond it at a turn rate
  w, about 12 deg at 0.8 rad/s and 3 deg at 0.4 rad/s (arithmetic from the controller's limits, not a measurement of
  this cell).
- *Single-tick false readings*: the flag read false for one tick in mid-move at a reversal in 2,118 of the 25,106
  histories of the stops above (also in the `Cell`), in 157 of the goals sent while the base moved (157 readings, each
  one tick), and after no reach at speed did it read true again (above). A program that takes the first false reading
  for the end of a move meets them; section 6 now says so. A goal sent in such a tick was not measured.

**Known limits.** These are figures of grids, searches and first passes of one robot in free motion, not a proof for
every direction, turn, length and history (each class was measured at its longest length; 2 m after a stop from three
run-ups only, 2 m and 3 m from rest in the start posture on full grids ("Posture and load"), longer moves not after a
stop; the first passes are 40 directions and turns per length). A robot that something holds or touches is outside them,
as before: in the cell, one 1 m goal from rest along which robot a met robot b left its line by 98 mm and had not ended
after 12 s. That includes the one-second rule, and the manual now says so ("on a robot that nothing obstructs"): a robot
that something holds off its commanded target, under a goal the controller counts as reached or after a velocity command
is replaced by zero, reads `base_moving` false for as long as it is held, with the pelvis up to 5 cm from its target
(`control.py`: the reach rule reads the target, and the 5 cm limit lets the target stand that far ahead of a held
pelvis), so a goal sent then starts with the pelvis off its target, as after a reach at speed; this was not measured in
the task's image. Two more mechanisms lie outside the bounds' condition and the rule, which leave them out ("that moves
nothing but its base (no stand-height, waist or arm move)", "no base command was sent and the stand height, the waist
and the arms were at rest"); the run after posture moves (above) measured both. (A) A goal sent while the commanded
velocity is zero that lies within 5 mm and 0.01 rad of the commanded target counts as reached in its first tick:
`control.py` wants zero for it, puts the target on it and keeps the commanded velocity zero, so `base_moving` never
reads true; sent tick after tick, such goals move the target as fast as they are sent, up to the 5 cm limit ahead of the
pelvis, with the flag false at every tick (in the run up to 46.76 mm, under thirty goals of 4.9 mm one a tick; at most
0.026 mm one second after the last). Section 5's speed and acceleration limits are the commanded velocity's
(`control.py`), so such goals also move the base outside them: one goal of up to 5 mm and 0.01 rad a tick moves the
target at up to 0.5 m/s and 1 rad/s (arithmetic; the run measured the lag, not the speed). That is older than the change
of this date, and nothing in the grading reads a base speed. No other run held such a goal: the goal ends of the stops
start at first goals of 6 mm, and every goal of the at-speed set was sent while the base moved. (B) The pelvis rides
servos of 6000 N/m (`robot.py`, `BASE_KP`), and the robot's own arm, waist and stand-height moves push it off its target
while they last, more with a held board's mass (in the run up to 7.85 mm, the arms forward-up, the waist pitched and a
squat at once with the mass; an arm move alone up to 5.81 mm, a stand-height move alone 4.55 mm; the flag false
throughout), and a stand-height move goes on after its command, for up to 2.14 s (0.48 to 0.80 m at 0.15 m/s). The other
runs stood in the start posture and commanded the base only. The postures of the run after posture moves are the start
posture; stand heights of 0.48 m (a squat), 0.555, 0.60, 0.63, 0.643, 0.70, 0.718 and 0.80 m; the arms forward-up (both,
or the left alone), spread sideways, or to the left with the waist yawed 1.5 rad; the waist pitched 0.5 rad; and three
combinations (the arms forward-up, the waist pitched 0.5 rad and a squat; the arms back-down, the waist pitched 0.5 rad
and 0.60 m; the arms forward-up, the waist rolled 0.3 rad and 0.70 m). The bounds are the start posture's ("Posture and
load", above), and three dependences decide how far a path leaves its line, each measured there in the task's image. (i)
*The heading in the room*: the base servos act along the room's x and y and about z, each on its own joint, and the
pinned MuJoCo resolves their damping at the model's reference posture to 516.38 N s/m on `base_x` and 575.16 N s/m on
`base_y`, so a quarter turn of the robot is not a symmetry of the cell: in the start posture the 0.5 m class ranges with
the heading from 30.28 mm (at 90 deg) to 33.25 mm (at 22.5 deg). The room's two reflections and a half turn are
symmetries of the servos and, to within 0.34 mm (the torso's centre of mass off the midline) and 9.0e-5 kg m^2 (the
knees' inertia), of the robot model: at 112.5, 157.5, 202.5 and 337.5 deg every goal departed within 0.0015 mm of the
mirrored goal (at 202.5 deg the same goal) at 67.5 or 22.5 deg, except at half a turn, where a goal can turn the other
way (up to 16.43 mm apart), so 0 to 90 deg stand for the whole turn. (ii) *The load*: in the start posture the largest
0.5 m departure was 32.74 mm with no load, 33.06 mm with 3.86 kg, 33.19 mm with 5.22 kg and 33.25 mm with 5.845 kg on
the wrist links, and 33.34 mm with the two real boards in the `Cell`. (iii) *The posture with a load*: held away from
the body with the waist turned and bent, the same mass and the same two boards took a 0.5 m goal to 35.40 mm (the five
postures, 3.86 kg) and 35.58 mm (the review's state, two boards), against 33.06 and 33.34 mm in the start posture; in
the five postures the bound was exceeded at headings of -15 to -30 deg only, in the review's state at every heading run.
By the code: every body of the robot is gravity-compensated and a held board is not (`robot.py`), a grip welds the board
to the hand at its pose (`physics.py`, `Grips`), so the board's weight and inertia, at its own centre, load the arm and
through it the pelvis' servos, and the controller moves the commanded target by the same rule whatever the posture and
the load (`control.py`). The runs' mass at the wrists stands for a board's mass as inertia (above): in the start posture
the two real boards departed 0.00 to 0.15 mm further on 0.5 m than 5.22 kg on the wrists at the same five headings. A
board that swings into the robot's own legs, or that touches the room or a part, obstructs the robot: such goals (5,631
of the review's state's 14,040 in the `Cell` and 1,803 of the start posture's 7,020) are outside the bounds' condition
and were not counted. "A robot that nothing obstructs" is read for what the robot holds as well: a board in its hands
that touches furniture or a part, or that the other robot holds too, holds the robot through the grip (`physics.py`,
`Grips`: a weld), so such a robot is one that something obstructs (a reading, like the one of "a goal sent at rest"
above; not measured). After a ramp to zero the commanded target takes its last step (below 0.1 mm and 0.2 mrad) in the
tick before the flag turns false; at a goal's end its last change is the snap to the goal, in the tick the flag turns
false. The figures depend on the MuJoCo pin like the others (the maintainers' note above).

**What stays.** Every bound and figure that section 5 printed before; the cell and the lab's copy, the reference, the
grader and the scoring: no score can change. The given documents that changed are `cell_manual.md` and its mirror
(`tests/given_hashes.json` holds its new sha256).

## 2026-12-05: a one-hand hold's torque limit, stated as the 2.5 N m the cell applies

**The defect.** `furniture_cell/physics.py` (the practice lab runs a byte copy) took a hold's torque in
`Grips.weld_wrench` as the norm of the grip weld's three rotation rows of `efc_force`, and `Grips.tick` compared it,
for a board held by one hand, with `GRIP_MAX_TORQUE` 5.0. MuJoCo writes a weld's orientation error as the vector part
of a quaternion, sin(theta/2) times the rotation axis, so the weld's rotation rows carry a Jacobian of one half times
`torquescale`: in MuJoCo 3.16.0, the version the image pins, `mj_instantiateEquality`
(`src/engine/engine_core_constraint.c`, the weld case) builds them as `0.5 * neg(q1) * (jac0-jac1) * q0 * relpose`
and scales them by `torquescale`; the documentation's computation chapter says that the orientation residual "is
defined as sin(theta/2) (x, y, z) ... (modulo a factor of 2)", and the XML reference that `torquescale` is "Notionally
in units of torque/force = length". `set_weld` writes `torquescale` 1, so the norm of the three rows is twice the
torque the weld transmits about its anchor, the grasp site. A board held by one hand therefore slipped when its torque
about the grasp site passed 2.5 N m, while section 4 of the manual said 5 N m and `describe()` (and its given copy
`describe.json`) gave `grip.max_torque_Nm` 5.0. The slip rule's code is the task's first version's.

**Measured in the task's image** (MuJoCo 3.16.0, numpy 2.5.3, render off), with the cell's code before this change and
this revision's in one container. MuJoCo alone (a free 2.61 kg board hanging from one weld written as `set_weld` writes
it, the cell's solver options): the rows' norm was 2.000000 to 2.000001 times the torque MuJoCo applies to the board for
the weld's six rows (`mj_mulJacTVec`), at rest at levers of 3 to 20 cm and while the board still moved. The task's own
`Cell` (robot a in open floor; a board put at one hand and closed in it through `command` while weightless, its weight
then brought on over 1 to 120 s): in 26 holds at rest (25 of the top, the bottom and the shelf at levers of 2.85 to
10.76 cm, three of them with the board tilted, and one hanging plumb) the reading before this change was 2.0000000 to
2.0000037 times the transmitted torque and, in the 25, 2.00000 times the board's weight times its lever; the largest
torque held at rest was 2.4907 N m. In 17 holds whose weight came on over 30 s or more (the top in the left hand, the
bottom in the right, the shelf in either, one of them tilted, and two side panels of 31.74 N let go while part of their
weight was still carried, with 21.42 N and 25.89 N of it on the hand), the five ticks over the limit began at 2.5000 to
2.5007 N m of transmitted torque (2.4989 to 2.4999 N m in the tick before), and the board was let go at the fifth, at
2.5013 to 2.5056 N m. A side panel hanging plumb in one hand was let go by the load rule at 30.04 N. With the weight
coming on in 1 to 3 s the torque went on rising during the five ticks, and the board went at 2.55 to 2.68 N m. A board
held by one hand of each robot was still held at the end of its run with 7.59 N m on one hand (a reading of 15.18 before
this change) while its net load per hand stayed half its weight: for several hands the torque is not compared.

**What changed.** In both copies of `physics.py` (still byte equal): `GRIP_MAX_TORQUE` is 2.5 (N m about the grasp
point), and `weld_wrench` divides the rows' norm by `WELD_ROT_ROWS` (2.0), so the torque it returns, and `tick`
compares, is in N m; the module docstring and `weld_wrench`'s say so, and `Grips.tick` is not touched. Section 4 of
the manual says 2.5 N m. `describe.json` was regenerated from the cell's own `describe()` in the task's image: one
value changes, `grip.max_torque_Nm` 2.5. `tests/given_hashes.json` holds both files' new sha256. The repository test
`tests/test_furniture_assembly_from_drawings_grip_torque_units.py` holds the two `physics.py` equal, the reading in
N m, `GRIP_MAX_TORQUE` x `WELD_ROT_ROWS` at 5.0 (the figure every published row was measured with) and the manual and
both `describe.json` to the code's two limits.

**Every slip decision is the same, bit for bit.** The reading is computed as before; the cell decided `r > 5.0` and now
decides `r / 2.0 > 2.5`, with the same `r`. 2.5 and 5.0 are exact doubles and halving a double is exact (down to
2^-1021; below that both comparisons are false, for an infinite `r` both true, for NaN both false), so in every tick
the two are the same test of the same number and the weld is released in the same ticks. In the task's image all 47
one-hand cases above ended in the same state on both code trees (the sha256 of `qpos`, `qvel`, `act`, `eq_active` and
the time), with the same series of readings (this revision's times 2) and of loads, the same grip events and the same
slip ticks; so did the 7 cases of a board in one hand of each robot (4 in which both hands engaged); the slip rule's
own code, fed scripted constraint rows, gave equal events and per-tick logs in 13 of 13 scenarios (one, two and three
hands; loads and rows' norms at and next to the limits; a hand joining and one opening); and `x / 2.0 > 2.5` equalled
`x > 5.0` for all 2,008,207 doubles tried (8,192 neighbours of 5.0, the special values, random values and random bit
patterns).

**What stays.** What the cell does and how it grades: the load limit (30 N), the five ticks, the rule for several hands
(their net load per hand; no torque is compared), `describe()`'s other fields, the scoring, the reference solution and
`tests/anchor.json` (1.0, `full_at` 1.0). The anchor stands because every slip decision is the same; its `source` says
that #243's revision kept the cell, the reference and the scoring of the revision the anchor was measured on, which
stays true of what the cell does (its code changed here only in the unit of one internal reading). A cell that held the
stated 5 N m (the limit doubled) would have changed the physics every published row was measured on, and was not built.

**Which holds the limit concerns.** Every hold of a board by one hand: hanging free that can only be the top, the
bottom or the shelf (the others weigh more than the 30 N load limit); a board that something else partly carries can
be in one hand too and is let go by the same rule.

**The published rows.** This task has seven published rows, one per agent. All seven were measured on a cell with this
slip rule (its code is the same from the task's first version until this change): the rule let a board held by one
hand go above 2.5 N m, while the manual each of them was given said 5 N m. This change alters neither what the cell
does nor the grading, so the rows keep their values and no agent is run again for this change. The row of this task's
version (the spec hash is unchanged here) is the one episode measured for #243: GPT-6.2-Astra (Codex CLI, reasoning
effort high), 0.82 as measured. #243's text said that a later change to any agent-visible file would need a new
episode; this change does not need one, and no new episode of that agent is planned for it: every hold is decided
exactly as in the measured version (the two code trees compared in the task's image, above; the gate and a re-grade of
the saved submission are in this change's pull request); the measured program uses no torque figure, reads
`describe.json` for the joint names and the grasp site only, and closes and opens both hands of a robot in one command;
and the corrected figure is the limit the cell applied in that episode. The other agents' rows are of versions before
#243 (other spec hashes).

**Known limits, as the code reads; none is changed here.**
- `tactile_N` keeps the hand's last hold's value between a close and the next tick: `Grips._engage` does not reset the
  hand's `load`, and `Grips.tactile` returns it while the hand holds, so right after a close it reads the share of the
  hand's previous hold until the next tick writes the new one.
- "An excess must last 50 ms" is five readings in a row, one per 10 ms tick, each taken after the tick's last 2 ms step
  (the first and the fifth are 40 ms apart), and the count is the hand's, not the limit's: ticks over different limits
  count together.
- `describe()` writes some figures as literals, not from the constants they describe: the four safety thresholds, the
  arm and waist joint rates and the cameras' `depth_min_m`. They equal the constants today; a change of a constant
  would not reach the reply.
- The hold is a weld of finite stiffness: a held board turns in the hand under its load, by up to 0.22 deg (3.9e-3
  rad) in the cases above, so the reading is the torque to the sixth digit.
