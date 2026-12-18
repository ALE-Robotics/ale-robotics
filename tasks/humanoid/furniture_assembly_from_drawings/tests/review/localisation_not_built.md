# Why this version keeps the exact room frame (grader-side record; never staged to the agent)

A change was prepared and measured for this version and then not shipped: each robot's room frame as its own
localisation, good to about 2 cm and 0.15 deg (one standard deviation per axis), the same at the same place for the
whole episode, changing smoothly over about a metre, independent between the two robots, applied to readings and to
commanded room-frame targets alike. Two tests were fixed before any of their numbers existed; both failed, and the
cell, the manual and the API stay as they were (exact room frame for commands, an independent scatter of 3 mm and
0.2 deg per base-pose reading, as `cell_manual.md` section 6 states). The cell code of the change is not in the task.

## 1. Observability at the reference's docking places

Test, fixed before any render: from truth renders (MuJoCo's classic renderer with the cameras' intrinsics, depth range
and the cell's 3 % depth-discontinuity rule, no random dropout) at the privileged reference's own docking places, is
the host board's pose and the held guest board's pose determinable in the docking robot's head-camera frame? A board's
pixel belongs to one of its faces when it is a valid depth pixel within 4 mm of that face; a face counts with at least
400 pixels; an edge counts with at least 60 of the face's pixels within 4 mm of it. A pose is determinable with (a) two
counted faces with non-parallel normals and a counted edge not parallel to their shared line, or (b) one counted face
of at least 2000 pixels with two counted non-parallel edges, or (c) three counted faces with pairwise non-parallel
normals. Hidden hosts (the right side panel's and the back panel's docks, where the held board covers the host) are
tested without the guest in view, as a robot would measure them from the docking place before fetching the guest. The
line: a mate whose host or guest is not determinable on a layout stops the change.

Result over six layouts (the nominal one and five random ones; the reference scored 9 of 9 on each):

| mate | host determinable | held guest determinable |
|---|---|---|
| the left side panel placed on the base cabinet (robot a; the cabinet seen without the panel in hand) | 6 of 6 | left side panel: 0 of 6 (one face, its counted edges parallel) |
| bottom into the left side panel | 0 of 6 (one inner face, one edge) | bottom: 6 of 6 |
| fixed shelf into the left side panel | 0 of 6 | fixed shelf: 6 of 6 |
| top into the left side panel | 0 of 6 (no pixel of the panel within 40 mm of its top hole group) | top: 0 of 6 (held above the head camera's field) |
| right side panel onto the carcass (hidden host) | 6 of 6 (the bottom and the fixed shelf from above) | right side panel: 0 of 6 (one face, two parallel edges) |
| back panel into the rabbets (hidden host) | 0 of 6 (each side panel: inner face and back edge face, every counted edge along their shared line) | back panel: 0 of 6 (one face, two parallel edges) |

Pixel counts in the exact ceiling cameras at the same moments, per board: 395 to 10 712 (the base cabinet about
550 000 to 597 000); by the same rule only the cabinet was determinable from the west ceiling camera.

The rule counts board faces and edges only. It does not count hole and dowel patterns, a second view from the same
standing place, priors such as the left side panel standing on the surveyed cabinet, or a load registered in the hand
through the exact kinematics, so it does not show that the change was unobservable; it shows that the test fixed in
advance did not pass, which was enough to stop the change.

## 2. The noise twin of the reference

Test, fixed before the run: the privileged reference's choreography in a cell with the change on, every room-frame
quantity it reads replaced by what the acting robot could know in its own frame: its own base and grasp sites mapped
through its localisation (averaged readings); every part pose with a camera-level fit error of 1.5 mm and 0.15 deg per
axis, fixed per part, robot and 5 cm standing cell; the floor plan's target measured from robot a's placing place; the
host of a dowel insert measured again from the docking place; the two hidden hosts measured from a place 5 cm from the
docking place before the guest is fetched; the back panel aimed 1.0 mm short of its seat. Still privileged: the joints'
states and which board a hand holds. Random layouts, 24 evidence seeds drawn before the run. The line: six dowel joints
and the carcass in its place in fewer than 16 of 24 episodes stops the change.

| outcome, of 24 episodes | count |
|---|---|
| six dowel joints and the carcass in its place | 4 |
| the back panel locked in both rabbets | 1 (attempted in 5) |
| the three boards locked into the left side panel | 6 |
| nothing locked (the first, squatting insert of the bottom failed: the grip slipped, or the board stayed free at its measured seat) | 16 |
| episodes with a safety violation | 8 (robot b's legs, hips or pelvis on a part or the room; the top dropped in two) |

Host fits from the docking places were 1.3 to 3.1 mm off; the left side panel was placed 1.2 to 6.2 mm from its target.
The line fired (4 of 24). Most losses came at the first insert, where host and guest are measured from one standing
place and the localisation error cancels: the reference's stiff choreography does not survive camera-level part errors
against the dowels' 3 mm axial window, with or without the change. The record therefore shows that the change could
not be proved fair by this test, not that the change itself was the cause.

## 3. What was kept

The saved camera-only program of an earlier episode completed 12 of 12 fresh layouts on this cell (credit 9 of 9 each),
so every graded quantity is observable with the exact room frame and the stated reading scatter; nothing about the
cell's observation changed in this version.
