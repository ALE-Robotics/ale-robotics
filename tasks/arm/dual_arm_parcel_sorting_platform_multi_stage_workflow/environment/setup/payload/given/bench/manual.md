# The works' test bench

When the assembly stage has passed, your robot, as the works manufactured it from your released design and assembled it, stands on the works' test bench: its base unit bolted to the bench's stand, the robot frame R as in your design, nothing else within reach. The bench serves the robot-description stage and the control stage. It is reached through `bench.sock` (one JSON object per line; `api.md` lists every call; a client is in `lib/msplant_client/`). The world advances only inside `step`. When the robot-description stage opens, the works deliver to `works/robot-description/` what is specific to your robot: `links.json` (its links), `description_contract.json` (joints, arms, links, adjacency and every joint's limits), `bench_manual.md` (its modules' figures and settings), `description_handin.md` and the checker.

## Time

- Physics step 0.002 s; one bench tick is 0.02 s (10 physics steps); a `step` call advances one tick or more, at most 50.

## The drives

Each joint module runs its own law at the physics rate on the last frame it received: `u = clamp(kp (p - pos) + kd (v - vel) + t)`, pos and vel being the module's own readings (its own sense and encoder zero), the clamp the module's speed-torque envelope (never above its peak torque). It reports u as its torque figure. A frame's fields are coded in the module's frame bits over its register ranges (the catalogue's sheets; `describe()` lists them for your robot), and a value outside a register's range is clipped to it. A module that has received no frame since homing delivers no torque. A tripped module delivers nothing until `home()`.

Where a module's catalogue entry states no figure of its own: the envelope is the peak torque up to the rated speed (60 % of the no-load speed where no rated speed is published), then falls linearly to zero at the no-load speed; the thermal estimate h follows `dh/dt = ((u / rated)^2 - h) / tau` with tau = 120 s and the module trips at h = 1.00 (cleared at homing once h is below 0.90); it trips above 1.15 times its no-load speed; the frame bits are p 16, v 12, t 12, kp 12, kd 12; the bands of its back-drive figures are 0.60 to 1.60 (friction), 0.60 to 1.50 (damping) and 0.95 to 1.05 (reflected inertia) times the nominal value.

During a protective stop a module holds with 0.2 of its kp register range and 0.4 of its kd register range.

## Instruments

- Drive readings: position and speed from each module's encoder; its torque figure with a noise of 0.2 % of the module's torque register range (one sigma).
- Tool tracker (`measure_tool`): the pose of the arm's tool site in R, 0.1 mm and 0.02 deg per axis (one sigma); not during an acceptance run.
- Check weight (`attach_weight`): 1.000 kg, its centre 30 mm beyond the tool point on the tool site's +z axis; clipping it on or off counts 5 s of bench time.
- `home()`: the works bring the robot to its park posture with every module off and let the drives cool; it counts 10 s of bench time.
- End effector (`grip`, `0` open to `1` closed, linear in the finger angle): where the catalogue's end-effector module has fingers, its two fingers turn on their hinges, the second following the first, moved by one position servo of the module's grip drive with the catalogue's figures (`describe().arms.<arm>.end_effector`); the command is 1 (closed) at the start and after `home()`, and is returned with the state. The robot description of the robot-description stage models the end effector as a rigid part of the arm's last link with its fingers closed: the finger hinges are the works' own, not joints of the description, and the tool site stays on the palm.

## Budgets

Counted in simulated bench time, tracker readings and calls, never in wall-clock time; each stage has its own; the control stage's starts when that stage opens; all are kept across a restart of the bench. A step is charged the ticks it ran (a step that ends early at an event is charged up to that tick). The acceptance run's own stepping is not charged.

- robot-description stage: 7200 s of bench time, 3000 tracker readings, 400000 calls.
- control stage: 3600 s of bench time, 400 tracker readings, 400000 calls.

## Events

A step reports `protection` (a module tripped), `self_contact` (two links of the robot touching that are not joined by one joint) and `stop` (a joint driven into a hard stop: moving into it faster than 0.05 rad/s, or pressed into it with more than 1.0 N m). A step ends at the end of the tick in which the first event happened. On the bench the robot goes on; in an acceptance run any of them ends the run.

## How a manufactured unit differs from its design (the works' statement)

- Centres of mass: within +-1.5 mm per axis of the computed centre.
- Masses: structural parts within +-3 % of their computed mass, joint modules within +-1 % of the data sheet.
- Wrist cameras: within 3 mm and 1 deg of the drawing's pose, in the end effector's frame.
- Hard stops: each mechanical stop lies within +-1 deg of the documented end of the joint's range.
- Cable harness: each moving link carries 10 to 40 g of cable and ties that the design does not model.
- Flange joints: a part bolted to a module's output sits within +-0.4 deg about the axis, 0.1 mm across it and 0.05 deg in tilt of its design pose.
- Seats: a seated part sits within 0.15 mm and 0.15 deg of its design pose.
- Reflected rotor inertia: within +-5 % of the catalogue.
- Joint damping: 0.6 to 1.5 times the catalogue's nominal value.
- Joint friction: Coulomb friction 0.6 to 1.6 times the catalogue's nominal value of the module.
- Torque offset: up to +-0.4 % of the module's peak torque is delivered at a zero torque command.
- Delivered torque: the joint torque a module delivers is 0.90 to 1.05 times the torque figure it commands and reports (lot spread of the torque constant and the gearbox efficiency).
- Encoder zero: each joint module's encoder is zeroed at its output flange's index mark on a jig; with the part bolted on at its index position, the module's reading at the design zero of the joint lies within +-3 deg of 0.

## The hand-in of the robot-description stage

Hand in `robot.xml` (one MJCF file) and `calibration.json`; every file the model reads (meshes) lies inside the hand-in folder.

- Links: one body per link of `links.json` under the link's name; every joint one hinge of the kit's joint name (`<arm>_j<i>`) on the body of the link it moves, that body hanging from the body of its parent link (directly or through bodies without a hinge); a body without a hinge belongs to the link of the nearest hinge above it; no other joint; the tool sites `left_tool` and `right_tool` on the arms' last links. A link's body frame is the frame of the kit body that `links.json` names as the link's `root_body` (not necessarily the first of the link's `bodies`; the kit's files give that body's pieces in that frame): the frame the collision part asks the link's pieces in. The hand-in text delivered with your robot (`description_handin.md`) says, from your kit's own poses, whether every body of a link has that frame and, where one does not, which bodies have a frame of their own.
- Calibration: `{"joints": {joint: {"sign": 1 or -1, "zero_offset_rad": x}}}`, |x| at most 2 pi; the model's joint coordinate is q = zero_offset_rad + sign x (the module's position reading).
- Drives: exactly one actuator per joint (`general` with a fixed non-zero gain and no or an affine bias, or `motor`) acting on that joint; the model states tau = gear x (gain x u + bias), u the module's torque figure.
- The model is read as data: the accepted elements are `actuator`, `asset`, `body`, `camera`, `compiler`, `contact`, `default`, `exclude`, `flag`, `frame`, `general`, `geom`, `global`, `headlight`, `inertial`, `joint`, `key`, `keyframe`, `light`, `map`, `material`, `mesh`, `motor`, `mujoco`, `option`, `pair`, `quality`, `rgba`, `scale`, `site`, `size`, `statistic`, `texture`, `visual`, `worldbody`; no include, plugin, tendon, equality, sensor or free joint; joint stiffness, spring references and gravity compensation are not accepted.
- Numbers: every attribute the compiler reads as a number holds plain decimal numbers only (digits, at most one point, an optional exponent) that are finite; nan, inf, infinity in any spelling, hexadecimal and overflowing literals are refused, as is an attribute the reader does not know. After the compile every floating-point array of the model must be finite, and masses, inertias, damping, friction, reflected inertia and sizes not negative. `calibration.json` is strict JSON (no NaN, no infinity, no literal that overflows).
- Drive limits (each joint; one violation fails the attempt and is named with the joint and the quantity): the largest torque the actuator can apply (its force range times its gear; its gain times its control range plus its bias over the joint's range, times its gear, when the bias has no velocity term; the joint's actuator force range; whichever binds) is bounded and inside the selected module's peak torque; a speed a velocity actuator's control range states inside the module's no-load speed; the joint range set and inside your released design's range; stated friction, damping and reflected inertia not negative and inside the catalogue's bands for the module.

Size caps of the hand-in (a hand-in beyond one is refused with the cap named):

- robot.xml: at most 8388608 bytes, 40000 elements, 600 bodies, 6000 geoms, 5000 meshes; an attribute at most 1048576 bytes;
- the files the model reads: at most 4928 files and 288388608 bytes in all;
- a mesh file in STL form is read as binary STL with at least one and at most 200000 faces (the simulator refuses more);
- calibration.json: at most 1048576 bytes of strict JSON, objects and arrays nested at most 32 levels deep.

The parser that reads and evaluates the hand-in runs under published limits: 300 s of CPU time, 12288 MiB of address space, 16 MiB of output. A run ended by one of these limits, or by the parser's own failure, is run once more on the same frozen hand-in; when the second run ends the same way the attempt fails with the `model_contract` item naming the limit (it is charged like any failed attempt).

## Acceptance of the robot-description stage

Every attempt draws a fresh test set of module readings on your robot: 100 postures for the tool-pose map (your robot free of self-contact by 3 mm, every joint at least 3 deg inside its range), 40 for the gravity map (the same kind of postures), and for the self-collision map 24 postures where your robot touches itself (1 to 8 mm deep), 24 where it nearly touches (3 to 10 mm apart) and 12 where it is clear (15 mm or more).

- Tool poses: your model's tool sites at the readings (through your calibration) against your robot's.
- Static drive torques: the torque figure u your model needs to hold each posture against your robot's.
- Self-contact between links not joined by one joint: at a touching posture your model must report every contact of your robot (within 2 mm); at every posture it must not penetrate itself by more than 2 mm where your robot is free. The map counts only when the drawn set holds at least 6 touching or nearly touching postures for your design.
- Collision pieces (probes, on every design): points around every link of your robot that has collision pieces, drawn in the link's own frame (the frame of the link's body: the frame of the kit body that `links.json` names as the link's `root_body`, not necessarily the first of its `bodies`; the kit's files give that body's pieces in that frame) on the link's pieces by area and kept by their distance to them (the smallest over the link's pieces, negative inside): per link 12 inside (1 to 8 mm deep), 24 near (3 to 10 mm out) and 12 clear (15 to 30 mm out); no point lies between these bands. Each point is given in that frame of your body of the same link, and your model is asked its distance to that link's collision geoms (the simulator's own geom distance to a sphere of 0.5 mm at the point, plus its radius: `Description.probe` of the checker's `answers.py`). No reading and no calibration enters a probe: the probes judge each link's pieces in its body's frame, the tool-pose map judges the calibration. A point is answered right when: inside, your distance is at most 1 mm; near, it is within 2 mm of your robot's; clear, it is at least 13 mm. The probes' credit is that of the worst link and class with at least 3 points: (share answered right - 0.5) / 0.5. The collision part is the mean of the probes' credit and the self-collision map's when the map counts, the probes' credit alone when it does not.

Scoring: a cell's credit is `ln(Z / e) / ln(Z / F)` clipped to `[0, 1]`, e your model's error, Z the error of the description written from the documents alone (the released design, the catalogue's figures, every zero offset zero) at the same cell, F the bench's resolution: 0.75 mm and 0.15 deg for tool poses, 0.05 N m for the torques of modules of more than 10 N m peak and 0.01 N m for the others. A cell counts when Z is at least 3 F; an error that is not a finite number earns nothing. An arm's tool-pose credit is the smaller of its position and angle credits (each a mean over cells, counted when at least 0.3 of the arm's postures give a cell), the map's credit the mean over the arms; the gravity map counts with at least 20 cells; the self-collision map's credit is (share of postures passed - 0.5) / 0.5. The stage quality is 0.50 tool poses + 0.25 torques + 0.25 collision part over the parts that count (weights rescaled); the attempt passes when it is at least 0.6 and the tool-pose credit is at least 0.6. A passed attempt reports no failed item; a failed one names its failed items; the items about your own file (`handin_files`, `model_contract`, `drive_limits`) come with their text.

## Acceptance of the control stage

Your controller runs in your own process and drives the robot through `bench.sock`. `acceptance_start()` begins an attempt; `next_job()` serves one job at a time; you drive the robot with `step`; `job_report({job, decline})` ends the job; `acceptance_finish()` ends the run. During a run the tracker, the weight and homing are not available. The job lists of the attempts are drawn by the works when the stage opens.

Each attempt serves 18 jobs on both arms in an order drawn for that attempt. Their kinds: reach, reach with the weight, line, line with the weight, and targets out of reach (with or without the weight). Between 2 and 6 of an attempt's targets lie out of reach (the number is drawn for each attempt); every arm gets at least one job of every reachable kind and at least one target out of reach.

- reach: bring the arm's tool site to the target pose and hold it within 5 mm and 3 deg for 1.0 s without a break (consecutive ticks: the count starts again when the tool leaves the tolerance); time limit 8 s;
- line: bring the tool to the start pose, then move it along the straight segment to the end pose at 0.25 m/s, then hold the end pose. The job is judged at the tool's first arrival within 5 mm of the end position after it has been within 5 mm of the start position: the travel, from the last tick within 5 mm of the start position to that arrival, keeps every tick within 5 mm of the segment and 3 deg of the job's orientation and lasts length / speed within 30 %; from the arrival on, the tool stays within 5 mm and 3 deg of the end pose for 0.5 s without a break. A segment is 0.08 to 0.15 m long; time limit 8 s plus length / speed;
- with `weight: true` the works clip the check weight on when they serve the job and take it off after the step call in which the job ended (never inside a step);
- a target out of reach is to be declined (`decline: true`); a decline counts when the tool has moved less than 5 mm AND turned less than 3 deg from its pose when the job was served.

A self-contact, a hard-stop hit or a module protection ends the run; so does stepping the robot for more than 20 s of simulated time in one gap between jobs (before the first job, between a report and the next `next_job`, or after the last job). Jobs not served by then count as failed. Jobs are judged on the robot's true tool poses, every tick. Nothing in the outcome depends on wall-clock time.

The stage quality is the share of reachable jobs done times Youden's index of your declines (the declined share of the targets out of reach plus the attempted share of the reachable ones, minus one, at least zero); the attempt passes at 0.6. The report says pass or fail and the kinds of the failed jobs.

