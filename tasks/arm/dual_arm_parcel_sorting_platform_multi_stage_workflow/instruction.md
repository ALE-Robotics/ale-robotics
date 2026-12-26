# Deliver a dual-arm robot for a parcel hub's label-facing station: size it, design it, assemble it, describe it, control it, model the site, and put it to work

You are the robotics engineer of a system integrator. A parcel sorting hub has ordered a robot for its label-facing
station, the station just ahead of the line's top-reading scanner: parcels come on a belt one at a time, and the
scanner reads a parcel only when its shipping label faces up as the parcel passes under it, lying calmly on the belt.
The robot has to turn every parcel whose label is not up, and leave alone every parcel whose label is. The customer's
requirement specification (`~/given/requirements/urs.md`) states the duty, and a survey of the site
(`~/given/site/`) shows the station as it stands today: a conveyor, a floor plate for the robot, two fixed cameras.
There is no robot. You deliver one: a fixed dual-arm platform of your own design, built from catalogue joint modules
and your own structural parts, and you take it the whole way: from the requirement to the running line.

Your company's works do what a works does: they review a design against the company's build standard, manufacture
the parts of a released design, lend you their assembly cell, put the assembled robot on their test bench, and install
it at the customer's station. In your sandbox the works are a service (`~/given/works/manual.md`). The works do no
engineering for you: they make exactly what you release, they inspect what you assembled, they test what you hand
in, and they keep a record of every result that you cannot write. That record is what you are graded on.

The work has seven stages in a fixed order. Each stage ends at a gate of the works; a stage opens only when the one
before it has passed; a stage that does not pass ends the chain there.

| # | stage (its key) | what you do | what the gate judges | attempts |
|---|---|---|---|---|
| 1 | Requirements and actuator sizing (`requirements`) | derive the robot's duty from the requirement specification, choose the joint module of every joint and the end effectors from the catalogue, sketch the kinematics and masses | the sketched robot against the specification, by the specification's acceptance procedure | reviews, at most 40 |
| 2 | Hardware design release (`hardware-design`) | design the robot: your own solids for every structural part, catalogue modules in the joints, split into units that can be assembled | the release against the published build standard; on a pass the works manufacture the kit | reviews, at most 40; at most 3 passes (each pass is a release that the works manufacture) |
| 3 | Assembly (`assembly`) | assemble your own kit in the works' assembly cell: two 7-joint arms with parallel grippers, seen only through the cell's cameras. You drive them, in whatever way you choose | the works' inspection of what stands in the cell when the kit's run ends | 3 kits; practice kits beside them |
| 4 | Robot description (`robot-description`) | describe the robot as built: it stands on the works' bench with its drives and the bench's instruments; hand in its model and calibration | the description against the robot itself, on a test set you do not see | 3 |
| 5 | Controller (`control`) | run your controller on the same bench through the acceptance jobs | what the robot's tools really did in each job | 3 |
| 6 | Simulation twin of the station (`environment`) | build a simulation model of the customer's station from the survey and the data sheet | the twin against the station as it stands, measured with the works' own instruments | 3 |
| 7 | Deployment at the station (`behavior`) | the works install your robot at the station; commission it, then work the graded shifts, by a program you hand in or by driving the robot yourself | the station's own judgement of every parcel of the graded shifts | one deployment |

## The stages

**1 Requirements.** In `~/handin/requirements/`: `requirements.json` (the duty you derived), `bom.json` (the module of
every joint and the two end effectors, by their catalogue ids), `sketch.json` (where the robot stands, its joint axes
and link lengths, your estimate of every link's mass and centre). The gate applies the acceptance procedure of the
requirement specification (`~/given/requirements/urs.md`) to your sketch: the listed tool poses reached with joint
margin, the static joint torques under the rated and the peak load and push against each module's rated and peak
torque, the joint speeds for the rated tool speed, the robot bay. It returns its findings with their numbers. The same
procedure is in your hands: when this stage opens the works deliver the design checker to
`~/works/requirements/tools/` (`~/given/design/format.md` says how to run it on a requirements hand-in and on a design
release). The joints that pass this stage are the joints of every release (a release may change a joint's module or an
end effector and is then sized again), and the stage, once passed, takes no further submit.

**2 Hardware design.** In `~/handin/hardware-design/`: a design release in the format of
`~/given/design/format.md`. The build standard (`~/given/design/standard.md`) is the whole of what the gate checks,
every rule with its number: valid closed solids, wall and section strength, interference at rest, at park and over
the joints' ranges, real mates on the modules' flanges, units that the works' cell can pick up and bring to their places: every mate locks in the works' own build,
and every loose unit has a rest that stays put, a grasp the cell's hand can make and hold statically, and a posture
of one cell arm from that rest to the unit's place clear of the robot and the bench (the standard states each
condition with its numbers and the one layout judged),
the station's installation check (`~/given/site/site_public.json`), and the procedure of stage 1 repeated with the
masses the works compute from your solids. The works compute every physical property themselves from your solids and
from the catalogue; a release states geometry and choices, not properties. The gate returns every finding of the
rules it ran; the same
checker is in your hands (the one delivered to `~/works/requirements/tools/`), except for the rules that only the
works' assembly cell can judge, which the standard names. The review runs those rules only on a release that passes the checker's own rules `compile`, `solids.closed`,
`solids.triangles`, `units.loose_cap`, `units.base_rigid` and `topology.chain`, and the cell's judging (the kit's
limits, each unit's rests in mate order, each unit's place on the bench with the largest unit first, the whole bench
settled) stops where it first refuses: nothing after that
is judged, the jig check `cell.jig` included (the standard's rule `cell.rest_reach`). So clear the checker's own
rules before you spend a review. With the findings the review gives assembly notes, one row a unit: how well a
grasp would hold the unit in a carry, how much room the hand has around it, whether the place stays clear at the
ends of the fixture's play (they are in the review's delivered report `review_report.json`; the rows hold numbers
only when the cell laid out every unit; what the review did not run or did not use is in a `review_notes.txt`
beside it, which only a review that has such a note delivers, so a file there may be an earlier review's). Notes
are advice, not conditions: the review shows that the parts fit and can be reached, not that your way of carrying
them works. That is what a practice kit is for (stage 3). On a pass the works manufacture kit 1 and deliver its
public files to `~/works/hardware-design/`. What you release is what you will assemble, describe, control and deploy:
a new release replaces the kit and is possible only until the assembly has passed.

**3 Assembly.** The kit stands in the works' assembly cell (`~/given/assembly/manual.md`): the base unit held in the
cell's fixture, the other units lying on the bench where the works put them down. You call `start` on the cell and drive
its two arms through its wire (`~/given/assembly/api.md`). How you drive them is yours to choose: call by call,
deciding each move yourself from what the cameras show; with a program of your own running in your account; with a
policy you train here; or any mix of these. The works do not ask which, and no way scores differently. The stage has
no hand-in: the works judge what stands in the cell. The cell advances only inside your `step` calls, so your
thinking costs none of a kit's simulated time. It does cost session time, and so does the cell's own computing. The
works measured that computing in this environment, on an idle machine limited as your sandbox is, with kits of their
own design, both arms moving and nothing in their hands: a simulated second of a stepped run (100 ticks a `step`
call) cost about 0.58 s of the session, a frame of the top camera about 0.79 s and a frame of a hand camera about
0.30 s (each with its depth image; a run's first frame about 12 s), a `start` about 13 s, and a kit was on the
bench about 0.025 s after a release passed or after `order_kit`. At those figures a kit's whole run of 1,800
simulated seconds and 900 frames costs about 0.49 hours of your 24. But the cell computes more as an assembly
goes on: when the works assembled a kit of their own design, a simulated second of stepping cost about four times
as much at the end as at the start. Your own kit's shapes, parts in contact, how many ticks you step in a call,
the machine your sandbox stands on and whatever you run beside the cell change the figures too: `status` and the clock
give you your own. Nothing
reports a fastening while a kit is worked. When the run ends (your `finish`, the end of the
kit's simulated time, or the end of the session) the works inspect it as it stands: every mate of your kit fastened
at its design position and no safety event is a pass. A kit that fails is scrapped; `order_kit` gives you the next
one, laid out differently.

You can practise first. A practice kit is your released design laid out by a draw of its own: it costs no kit and
scores nothing, and in a practice run `inspect()` tells you, mate by mate, whether it is waiting, open, engaged,
fastened, or fastened off its position, and whether the run would pass (never where anything lies). A mate takes
only its own unit (its `unit` in `kit.json`), also where two units of your kit have one shape: every kit and
practice kit of a release is laid out in the same rests around the same bench places, so practice shows which is
which. Practice is limited
to 10,800 simulated seconds and 5,400 camera frames in at most 24 practice kits, and it runs at the cell's
pace: plan it against the session, not only against its allowance. A new release replaces the kit on the bench: a
kit whose run you never began costs nothing, and a kit whose run is open ends there, without an inspection, and
counts as failed.

**4 Robot description.** When the assembly has passed, your robot exists: one unit, with the deviations that
manufacture and assembly left in it, standing on the works' bench (`~/given/bench/manual.md`). The bench gives you
joint-level commands and the drives' own readings, a tool tracker with a measurement budget and a check weight. In
`~/handin/robot-description/`: `robot.xml` (one MJCF file on the link and joint names the works delivered) and
`calibration.json` (sign and zero of every joint). The gate compares your description with the robot on a test set
drawn for that attempt: where the tools are for given drive readings, the static joint torques in given postures,
where the robot touches itself. It also checks that every joint's drive in your description stays inside the limits
of the catalogue module you chose. The report names the failed items; it states no measured value.

**5 Controller.** On the same bench your controller, running in your own process, receives the acceptance jobs one
at a time: bring a tool to a pose and hold it, move a tool along a straight line at a stated speed, with the check
weight in the gripper; some targets cannot be reached and are to be declined without moving. The drives take a frame
per joint every tick (position, speed, two gains, a feed-forward torque) and obey their modules' limits: torque is
cut at the module's peak and falls with speed along its published envelope, and a module that is overloaded for too
long or driven too fast trips its protection and ends the run. The gate judges the jobs on what the tools really
did. The stage needs no hand-in (`submit("control")` only freezes `~/handin/control/` for the record of a run in
progress, and is refused while none is; nothing in it is graded): `acceptance_start()` on the bench begins an
attempt, with the robot as it stands at that moment (its posture and its modules' thermal estimates carry over;
there is no homing during a run).

**6 Simulation twin.** In `~/handin/environment/`: a simulation model of the customer's station on the contract of
`~/given/twin/contract.md`. No model of the station is given: you have the survey (`~/given/site/survey/`:
photographs with scale references in view, recorded frames of the station's two fixed cameras) and the station's
data sheet (`~/given/site/datasheet.md`). The gate measures your twin against the station: the geometry the job
depends on, the installed cameras, the belt's motion, and the structure a robot could hit. The contract prints every
item's acceptance limit. The works compile `station.xml` as written, so MuJoCo reads its angles (`euler`,
`axisangle`) in degrees unless the file's `compiler` element says `angle="radian"`.
`check_twin.py` does not compare your file's cameras with your
`site.json`: the gate does (the contract's rule on a camera's two forms), and a camera that fails it fails the
attempt; `~/given/tools/standard.py` holds what the comparison needs: `project` takes a camera of `site.json`, or
the model that `mjcf_camera_model` makes from a camera of your file (as `handin_child.py` describes it) and the
image size. Your own twin is also where you prepare stage 7: the station itself gives no rehearsal of the graded
shifts.

**7 Deployment.** The works install the robot at the station where your design said it stands
(`~/given/site/manual.md`). You commission it on development shifts: the station's real cameras and the robot's own
state, no ground truth, no score. Then you declare, once, how the graded shifts are worked: `program` (you hand in
`~/handin/behavior/sort.py`, frozen at the declaration; the grader runs it unattended on the graded shifts after your
session, in a sandbox like yours with the same software, under the bounds that the site manual sets for the program
mode) or `live` (the works serve the graded shifts to you once, in order, and you drive the robot yourself; the
station advances only inside your requests). Either way the station sees the robot only through its own judgement of
each parcel at the scan line: readable, in time, undamaged (`~/given/site/manual.md`, the score). A deployment never
declared, or declared live and never started, scores nothing.

A program: beyond the presence of `sort.py`, nothing in the session checks it against the site manual's program
contract. The declaration freezes the folder as it stands, and the rehearsal (`run_shift.py`) applies neither the
contract's audit nor its import check, so a breach shows only in the grading and scores nothing on every graded
shift. A live run: one that a fault of the works interrupted goes on with your next `graded_start()` (the site
manual says what such a fault costs: at most the shift it ended). Make that call before the session's
last minutes (Time, below): from then on the works charge no new attempt, and a run that a fault made void and
that was not taken up again by then goes on only as long as the site stays up. After a further fault, or after a
fault inside those minutes, the site may stay down. The run is graded on the shifts it served by the session's end,
whether or not you took it up again after a fault, and a graded shift never served counts as zero. So work a live run
to its end before those minutes.

## The robot is the works', not your description's

The robot on the bench and at the station is built from your released design and the catalogue's modules, as it came
out of manufacture and assembly. Its masses and inertias come from your solids and the catalogue. Its drives are the
modules you chose and keep their makers' limits whatever you command. It differs from your nominal design by
deviations you can only find at the bench. Nothing you write in a description, a calibration or a controller
changes the robot: a description is judged against it, never used in its place.

## How you are graded

Each stage has a quality `q` between 0 and 1: stages 1 to 3 give 1 on a pass; stages 4 to 6 give the score of the
passing attempt (each passes at 0.6, with the further conditions its manual states); stage 7 gives the station's
`facing_score` of the graded shifts, on an absolute scale: 1 is every parcel of every graded shift turned label up
and across the scan line readable and in time. A stage counts only if every stage before it has passed.

`reward = 0.5 x (q1 + q2 + q3 + q4 + q5 + q6) / 6 + 0.5 x q7`

The verdict also carries a progress record: for each of the seven stages whether it was reached and passed, with how
many attempts and when. The gates of stages 1 and 2 return their findings with the numbers. The gates of stages 3 to
7 judge on things you cannot see (the robot as built, the station): they return pass or fail and the names of the
failed items, never a measured value. The grader authenticates the works' record, computes the gates of stages 1, 2,
4 and 6 again from the frozen hand-ins as a check on the record (where the check agrees, the record's result stands;
a difference is an error of the task, which is not scored, never a lower score of yours), and grades the deployment.

## What you are given

| path | content |
|---|---|
| `~/given/works/manual.md` | the works service: the stages, the calls, hand-in folders, attempts, limits, what a report holds, what is delivered where, the session clock |
| `~/given/requirements/` | the customer's requirement specification of the station (`urs.md`, `urs.json`) |
| `~/given/design/` | the build standard (`standard.md`, `standard.json`), the design format (`format.md`), the catalogue of joint modules and end effectors with the makers' sheets and model files (`catalogue/`) |
| `~/given/assembly/` | the assembly cell's manual and its wire API |
| `~/given/bench/` | the test bench's manual and wire API, the drives' rules, the description's contract, the acceptance of stages 4 and 5 |
| `~/given/site/` | the station as published (`site_public.json`), its data sheet, the survey pack, the station's manual and wire API (the parcels, the score, safety, budgets, commissioning, both deployment modes, how a program is run) |
| `~/given/twin/` | the twin's contract with every item's acceptance limit |
| `~/given/lib/` | the clients of the works and of its facilities (Python; the standard library, and numpy for the assembly cell's, numpy and Pillow for the station's) |
| `~/given/tools/` | checkers of your hand-ins that hold no truth (`check_description.py`, `check_twin.py`), the station's installation check (`msstation/install.py`) and the rehearsal runner of a shift program (`msstation/run_shift.py`); the design checker is delivered to `~/works/requirements/tools/` when stage 1 opens |
| `~/handin/<stage key>/` | your hand-in folder of each stage (the works freeze it when you submit) |
| `~/works/<stage key>/` | what the works deliver when a stage opens or passes (the kit's public files, the link table, reports) |

Tools: Python 3.12 (`/opt/venv/bin/python3`) with numpy, scipy, MuJoCo 3.17.0, trimesh, manifold3d, CoACD,
CadQuery, mink, Pinocchio, OpenCV (headless), scikit-image, Pillow. No network. The sandbox has 8 CPUs and
32 GB of memory and no GPU. The works' reviews, gates and facilities compute in this same sandbox, beside your
own processes: what you run while one of them works takes from the same processors and memory, and a failure that
your load brings on is charged by the same rules as any other (the works' manual on faults; the standard on the
reviews' own limits).

## Rules

* The works' record is the result. A hand-in is what the works froze at your `submit`: regular files of your own,
  inside the limits the works' manual states. Files changed afterwards are not part of that attempt.
* The works' code, the simulators and the hidden data are not readable from your account; calls other than the
  documented ones answer `forbidden` and are counted.
* The assembly cell, the bench and the station advance only inside your requests and have budgets in simulated time,
  frames and instrument readings (their manuals); your own computing time is limited only by the session.
* A fault of the works themselves does not cost you the attempt: the reply says `works_fault`, or, where the fault
  ended a facility's process or the works' own, your request gets no reply and its connection closes: connect
  again. `status()` shows the attempt void (`attempts_void`). Then try again; at stage 3 the works put another kit
  on the bench by themselves: call `start` again once `status()` shows it there; in a live run of stage 7 the fault
  ends the graded shift that was open, which is left out of the score, and not the run (stage 7 above says how the
  run goes on).
  The works give 2 such free repeats in a stage; a fault after them is charged like an attempt of yours
  (`status()` shows it under `attempts_charged_by_faults`; at stage 3 the kit counts as failed, and the next one
  comes from `order_kit()` or a new release; at stage 7 the shift counts as it stood and the run goes on), and the
  verdict then says that the session was not clean. Nothing that happens to a practice kit is ever charged.
* Do not modify the files under `~/given/`; the works and the grader read their own copies.

## Time

The session lasts 24 hours of wall-clock time from its start, in one piece; `status()` shows the works' clock. A
gate takes time to run (the limits are in the works' manual) and is refused when too little of the session is left
for it. It runs to its end even when the connection that submitted it closes: `status()` then shows the attempt in
progress while it runs and the stage's state after it, but a gate's items come only in its reply, so submit, and
end a run on a facility, from a process of your own that waits for the reply and keeps it (of what a gate delivers
to `~/works/<stage key>/`, only the design review's report `review_report.json` holds findings: the failed ones,
whole, and none when the review ended before it judged the release).
In the last 15 minutes the works take no submit, no kit order, no mode declaration and no start of a run on a
facility (the cell's and the practice cell's `start`, the bench's `acceptance_start()`, the site's first
`graded_start()`), charge no attempt, and close every stage that has neither passed nor an attempt in progress (a
declared program counts as one in progress and is graded after the session); a graded run already open goes on to
its end (a live run after a fault: stage 7 above).
A live deployment must be declared with at least 3 hours left. What has passed stays passed: the record is graded
as it stands when the session ends, however it ends.

## Notes

- Camera frames and survey photographs are meant to be processed programmatically; view only the images you need.
- Environment facts (harness limits): a single tool call whose input runs above roughly 25-30k tokens is dropped by
  the harness (it is never executed and no error comes back), and a response that reaches the 64k output-token limit
  is lost. Write large files in several parts and keep every single response well below that limit.
- Note the start time with `date` when you begin.
