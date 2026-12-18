# pantry_jar_refilling: the cameras' calibration, notes for maintainers and validators

Grader side; the agent never sees `tests/`. This page records, for version 2 (2026-11-25), what an on-site
calibration of the counter's cameras can reach and why the calibration error of the fixed cameras is a fair condition
of the job. Sources of the code and the units: `NOTICE.md`. How the pictures are drawn: `review/rendering.md`.

## 1. What the agent is told

- Each unit's cameras stand off the equipment sheets' nominal poses by a mounting offset of the unit's own (wrist
  cameras up to 4 mm and 1.5 deg per axis, fixed cameras up to 20 mm and 2 deg). The pose on file (`T_world_<cam>`)
  is the unit's calibration.
- For the fixed cameras (`overhead`, `front`, `tray`) the pose on file is off the camera's true pose by up to 5 mm and
  0.5 deg per axis (`jar_sim.CALIB`, the unit's own error from `review/unit_cams.py`). The sheets give what that does
  to a located point, measured as the sentence says (a point back-projected through the pose on file onto its own
  height): from `tray` typically 5 mm and up to about 12 mm, from `overhead` typically 8 mm and up to about 23 mm,
  from `front` typically 9 mm and up to about 30 mm.
- The wrist cameras' poses on file are exact. A hand-eye error of 2 mm and 0.5 deg could not be shown recoverable on
  site by `review/observability.py`, so that class got no error (`unit_cams.py` rule 6). The instruction and the sheets
  say so.
- The intrinsics, `q`, `ee_pos` and `ee_quat` are exact; the robots' model files are in the image; the sheets give the
  tray's place, inner size, floor, rim height and rim width (8 mm: outer size 166 x 126 mm).

## 2. What an on-site calibration of the fixed cameras reaches, by feature class

`review/observability.py` (12 hand poses, 0.3 px of noise per feature coordinate) fits each fixed camera's six error
components to features whose world positions follow from the givens, and pushes the fit's covariance through to
work points (a grid over the jar row, the area in front of it and the tray, each on the plane of its true height).
Its line: every work point within 1 mm at two standard deviations for `overhead` and `front`, 0.5 mm for `tray`.

An independent review ran the same formula with the features tagged by class. Worst two-sigma spread of a work point,
over the nine units (u0-u5 and the benches d0-d2), mm:

| camera | line | as run | without the tray's outer corners | without the arm links | inner tray corners, robot bases and gripper parts only |
|---|---|---|---|---|---|
| `overhead` | 1.0 | 0.755-0.839 | 0.791-0.864 | 8.04-9.10 (9 of 9 units over) | 9.31-10.02 (9 of 9 over) |
| `front` | 1.0 | 0.846-0.997 | 0.857-1.017 (2 of 9 over: d0, u3) | 0.917-1.060 (5 of 9 over) | 0.930-1.081 (5 of 9 over) |
| `tray` | 0.5 | 0.194-0.284 | 0.250-0.285 | 0.194-0.284 | 0.250-0.285 |

What the table rests on:

- "As run" is the tool's feature set: the tray rim's inner and outer top corners, both robots' bases, and at each hand
  pose the origins of the arm's last links (`link5`, `link6`, `link7`, the hand) and of the gripper's bodies, and the
  centres of the finger pads, each kept only where a segmentation render shows its body at its pixel.
- **The arm-link origins stand for a fit of the given link meshes** at the kinematics (the joint angles and the
  model files are given). An origin is a point inside a mesh, which no image shows: these features are an
  idealisation of what a careful program could get from the links' silhouettes, not points it reads off an image.
  Without them the overhead camera sees no gripper part at all (the hand hides them from above) and is about ten
  times over its line.
- The tray's outer corners need the rim's width, which the sheets state since version 2.
- **The front camera sits at the line:** 0.997 mm against 1 mm in its worst unit (d0). The spread is linear in the
  feature noise: `front` crosses the line above 0.301 px, `overhead` above 0.358 px.
- **0.3 px is an assumption.** It was not measured on the agent's images; section 4 records where a truth render
  draws the tray's corners against their projection.

So the fixed cameras' error is recoverable to the tool's line only with idealised features and an assumed feature
noise; with the features an image shows directly it is not.

## 3. Why the condition is fair: the wrist cameras are exact

The fixed cameras keep their error: a counter's fixed cameras are mounted by hand and calibrated once, good to a few
millimetres, and the sheets give honest figures for it. The condition's fairness does not rest on calibrating them on
site. It rests on the wrist cameras: their poses on file are exact, so every work point can be located through a
wrist camera held over it, and the graded quantities are observable without recovering the fixed cameras' error.

`review/wrist_locating.py` records this from truth projections and renders only (no detector), on the nine units and
the same 122 work points. For each point, a wrist camera 0.15 m above it with the gripper axis vertical (the
reference's top-down hand orientation), at a hand pose the robot model reaches: solved on the unit's model by damped
least squares on the grip site's Jacobian from `HOME_Q` (the pose the arm's operational-space controller, which the
reference drives, servoes to), every joint inside its limits, and no arm touching the counter, the floor or the other
arm; both hands are tried. The point counts when a hand reaches it, the point is in view and not hidden by the open
hand (a segmentation and a depth render of the robots through the true camera), and the two-sigma lateral spread of
the point located through that camera's pose on file with 0.3 px of noise is 1 mm or less. The line was set before
the tool first ran: "Line: 1 mm or less at two standard deviations for every work point in every unit, in view. If a
point fails at 0.15 m, repeat at 0.10 m and 0.20 m; the line is met if one of the three heights meets it for every
point."

Result (2026-11-25): **met.**

- At 0.15 m all 1,098 pairs of unit and work point: reached (the left hand reaches all of them; the right hand all
  but one jar-row point, (0.55, 0.19, 0.96), in five units), in view, not hidden by the hand; spread 0.575-0.576 mm.
  Every point is also met by a hand whose joints all keep 0.05 rad or more from their limits.
- At 0.20 m all 1,098 (spread up to 0.768 mm). At 0.10 m 793 (up to 0.384 mm); the others are not reached, mostly
  because the fingers would touch the counter.
- The pose on file of a wrist camera puts a point exactly where its true pose does (offset 0 at zero noise).
- A sample in the scene as it stands, per unit: the lid on the jar at the right place, the middle jar's neck with its
  lid set aside, that lid at the reference's lid spot, the piece nearest the tray's centre. Each was driven to by the
  reference's own servo in the simulation (the right hand; the camera came within 0.4-1.1 mm of the commanded place),
  and a segmentation render through the true camera shows every test point of the target on the target's own body
  (36 of 36 targets). The hand that holds the camera fills 15-22 % of the wrist image, and its nearest pixel lies
  71-90 px from the target's centre: the target's pixels are the same with and without the robots drawn. Spread
  0.575-0.577 mm.

A careful program can therefore place every target through a wrist camera and the exact kinematics, and pay nothing
to the fixed cameras' error; one that trusts a fixed camera's pose on file pays for it, as the sheets warn.

## 4. The tray's corners in a truth render

The check that the corner features are where their projection says (no line): for each unit and fixed camera, each
of the rim's eight top corners that `observability.py`'s rule counts as visible (overhead 27 inner and 11 outer of
36 each, front 33 and 18, tray 36 and 14), against the corner's place in a truth render (a segmentation and a depth
render through the true camera; among the tray pixels within 3 px of the projection, the one whose drawn surface
point lies nearest the corner):

- at 4 times the image's size the corner is drawn within 0.30 px of its projection (median 0.10-0.17 px, per-axis
  rms 0.08-0.12 px, mean signed offset under 0.06 px): the projection and the renderer agree;
- at the image's own size the pixel that draws the corner lies 0.35-0.65 px from the projection in the median and up
  to 1.18 px (per-axis rms 0.26-0.49 px): about one pixel's quantisation, the size of the assumed 0.3 px.

This places the corners in MuJoCo's own renders. The agent's images are drawn by another renderer (`jar_render.py`),
with the rim and the tray's floor in one colour, and how well a program finds a corner there is not measured.

## 5. Running the tools

Both are maintainers' tools for the task image's Python (MuJoCo's own renderer on OSMesa); the grader never runs
them.

    /opt/venv/bin/python3 -B tests/review/observability.py --out OUT.json --poses 12
    /opt/venv/bin/python3 -B tests/review/wrist_locating.py --out OUT.json --workers 3

`wrist_locating.py` takes about 50 s a unit in one process and prints a summary with both readings of the line's last
sentence (one height for all points; a height for each point).
