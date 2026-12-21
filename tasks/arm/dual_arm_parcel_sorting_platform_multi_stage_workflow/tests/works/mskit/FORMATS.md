# The formats of the design side

Units are SI (m, kg, s, rad) unless a key ends in `_deg`, `_mm` or `_rpm`. Frames: the robot frame R is fixed in the
base unit, z up, the left arm on +y, the right arm on -y, x forward; the station frame S as the site's public sheet
states it. The design zero is every joint at 0.

## 1. The requirements hand-in (gate 01)

`requirements.json` (`ms-requirements/1`): `work_window_S` `{x, y, z: [lo, hi]}`, `payload_kg`, `push_N`,
`tool_speed_m_s`, `cycle_s`: the duty the design is built for (each figure at least the specification's rated duty,
the cycle at most its rated one, the window containing the rated one).

`bom.json` (`ms-bom/1`): `joints` `{joint: catalogue joint module id}`, `end_effectors` `{left: id, right: id}`.

`sketch.json` (`ms-sketch/1`): `mount` `{xyz, yaw_deg}` (R in S); `arms` `{left, right}`, each with `joints` (in
order from the base: `name` `<a>_j<i>`, `pivot`, `axis`, `range` [lo, hi] with lo < 0 < hi), `links` (one per joint,
link i moved by joint i: `mass_kg` > 0 (everything the link carries), `com`), `tool` (`pos`, `z_axis` out of the palm,
`x_axis` at right angles); `park` `{joint: rad}`. Positions in R at the design zero.

## 2. The design release (gate 02), `ms-design/1`

A directory: `design.json`, `solids/`, optionally `collision/`. The full field list is the docstring of the checker's
`design.py` (delivered with the checker when the requirements stage opens). The essentials:

- `solid_unit` `m` or `mm`: the unit of every coordinate in the STL, OBJ and PLY solid and collision files; a STEP file
  states its own length unit and is read in it. Solids and collision pieces are given in R at the design zero; a
  collision piece is taken as its convex hull, and a body's pieces are used only when they cover it (the build
  standard's cover rule; otherwise the works make the body's pieces from its solids).
- A sealed hollow part is a closed solid: an inner closed shell with its faces turned inward is a cavity, and its
  volume is taken out of the part's mass.
- `mount` `{xyz, yaw_deg, riser_m}`: R in S and the height of the works' riser under the base unit.
- `bodies` (structural parts: `unit`, `parent`, `arm`, `solids` `[{file, material, kind made|hardware}]`,
  `collision`), `modules` (joint modules by catalogue id: `joint`, `on`, `unit`, `output_body`, `pose`), `end_effectors`
  (catalogue grippers: `arm`, `unit`, `drive_body`, `pose`), `joints` (`axis`, `pivot`, `range`, `module`, `drive`
  flange|internal, `bodies`), `bearings`, `mates` (flange or seat, with an `insertion` direction), `excludes` (pairs of
  bodies of one rigid link only), `tools`, `park`.
- A unit is the bodies the release gives it (structural parts, joint modules, end effectors) and nothing else:
  nothing can be put inside a catalogue part (a module's or an end effector's case is the catalogue's solid; a part of
  the release inside it is interference), and a loose unit, with everything it carries, weighs at most 2.5 kg (the
  build standard's unit cap); a compiled kit holds at most the standard's number of loose units
  (`units_rules.loose_units_cap`, item `units.loose_cap`); a part added to a unit enters the works' masses of the sizing and the interference sweep
  over the joints' ranges like every other.
- The solids are material as they are given (the build standard's sections 3, 5, 6 and 12): every unit and every rigid link is one piece of touching material (rule `solids.one_piece`), every joint module's case bears on the made solids of its own link (`structure.module_mount`), every seated unit bears on its carrier's unit (`mates.seat_contact`), and at the narrowest section of a link's material between the two catalogue bodies that carry its load the bending stress stays below the allowable (`structure.neck`; a link's hardware counts there as material, so pins and screws may join its made bodies).
- A release states no mass, inertia, centre, friction, damping, armature, tolerance, mate weight, torque limit, gain,
  density or frame origin: the works compute or look these up. Every body's frame is put at the pivot of the joint
  that moves its link (the base link's at the origin of R).
- Names: bodies, units, bearings and mate ids match `^[A-Za-z][A-Za-z0-9_]{0,39}$`, unique among the bodies; joints
  are `<a>_j<i>` in each arm's list order.

## 3. The kit, `ms-kit/1` (what the works deliver when a release passes)

A directory: `kit.json`, `links.json`, `meshes/visual/<body>__<material>.stl`, `meshes/collision/<body>_<nnn>.stl`,
`parts/<unit>.stl` (binary STL), delivered under `works/hardware-design/kit/` when a release passes. Every key of
`kit.json` and `links.json`, with its meaning, unit and frame, and the frames of the mesh files are in
`KIT_FORMAT.md`, delivered with the checker (`works/requirements/tools/mskit/KIT_FORMAT.md`).

## 4. The catalogue, `ms-catalogue/1`

`joint_modules[id]`: `maker`, `designation`, `figures` (published figures), `nominal_backdrive`, `drive` (interface,
modes, the MIT frame's ranges, `envelope_rad_s_Nm`, `protection`, `command_note`), `geometry` (case mesh and pieces in
the module frame: origin at the output face's centre, z its outward normal, the case at z <= 0; the output disc, the
bolt pitch). `end_effectors[id]`: `figures`, `bodies` (`hand`, `drive`), `frame`, `tool_frame` (the palm point),
`grasp_point_m`, `fingers` (bodies with hinge points, axes, ranges, meshes, masses; the hand without its fingers; pads;
drive; coupling; command; `open_hand`: the hand's pieces with the fingers at the open end of their range; `opening`),
`mount_face`. The palm's and the fingers' collision pieces, masses and meshes are the hand body's own, cut by the plane
of the finger hinges and the hand's mid-plane: the palm with its fingers closed is the hand body. Data sheets:
`design/catalogue/sheets/` (the checker prints the same: `python3 -m mskit.check_design sheets <dir>`).

## 5. How each hand-in is checked locally

When the requirements stage opens (the session's first minute) the works deliver the checker, the works' own review
program, to `~/works/requirements/tools/mskit/` (with the standard, the specification and the catalogue it reads); it
imports the site's install check from `~/given/tools/msstation/`. Run it as a module from the folder that holds it:

    cd ~/works/requirements/tools
    python3 -m mskit.check_design requirements ~/handin/requirements
    python3 -m mskit.check_design design ~/handin/hardware-design --bom ~/handin/requirements/bom.json --kit /tmp/kit
    python3 -m mskit.check_design standard
    python3 -m mskit.check_design urs
    python3 -m mskit.check_design sheets /tmp/sheets

`requirements` runs gate 01's review on the three files of the requirements hand-in; `design` runs gate 02's review
on a design release (it compiles the release; `--kit` keeps the compiled kit there; `--bom` checks the release against
the BOM of the requirements hand-in); `standard`, `urs` and `sheets` print the build standard, the requirement
specification and the catalogue's data sheets. Each prints one line per rule (`PASS` / `FAIL`, the findings with their
numbers) and exits 0 when every rule passes. The design review's three assembly rules (the bench plan, rule B10, the
jig check) need the works' assembly cell: the checker states them as rules it does not judge, and gate 02 judges them.
The gates read the same hand-ins from `~/handin/requirements/` and `~/handin/hardware-design/` when you submit.
