# The kit, `ms-kit/1`

This note describes the kits that the works compile from a release that passes the design review: the only kits an
engineer receives. It is not part of any kit (a kit's digest covers the kit's own files only).

**Conventions.** Units are SI (m, kg, s, rad) unless a key's name ends in `_deg` (degrees) or `_mm` (millimetres).
**R** is the robot frame of the build standard (fixed in the base unit, z up, the left arm on +y), at the design zero.
A **body frame** is parallel to R; its origin is the pivot of the joint that moves the body's link (the bodies of the
base link: the origin of R). A 4 x 4 matrix is a list of four rows, the last `[0, 0, 0, 1]`; a direction is a unit
vector. A body frame's axes are R's, so a direction in a body frame has the same numbers as in R. The base unit's name
is `base`; a unit's name is the name of its root body. Mesh files are binary STL in metres.

**Files.**

| file | content | frame |
|---|---|---|
| `kit.json` | the kit's table (below) | |
| `links.json` | `format` (`ms-links/1`) and `links`, the same table as `kit.json`'s `links` | |
| `meshes/visual/<body>__<material>.stl` | the body's solids of one material (`alu`, `steel` or `dark`) as one mesh: what the cameras show | the body frame |
| `meshes/collision/<body>_<nnn>.stl` | the body's convex collision pieces: what touches | the body frame |
| `parts/<unit>.stl` | the solids of every body of a loose unit as one mesh | the unit's root body's frame |

**Top level of `kit.json`.**

| key | meaning |
|---|---|
| `kit_version` | the format, `ms-kit/1` |
| `arms` | the arms' names, `left` and `right` |
| `source` | where the kit comes from: `design_sha256` (the release's digest), `compiler` (the compiler's name and version), `catalogue` (the catalogue's format), `standard_sha256` (the digest of the build standard's `standard.json`) |
| `standard` | the build standard the kit was compiled under: `format`, `sha256` (the same digest) |
| `variant` | the build's variant: `{}` (none) in every compiled kit |
| `units` | per unit (below) |
| `loose` | the loose units, in the order of the mates that move them |
| `bodies` | per body (below) |
| `mates` | the mates, a list (below) |
| `order` | the mates' ids in the build order, the order of `mates`: the jig check's order (rule B7); the assembly cell numbers its inspection's items by it and of the order enforces the mates' `requires` alone |
| `joints` | per joint (below) |
| `bearings` | per bearing, a passive hinge inside a loose unit (the base unit holds none), below |
| `joint_links` | per joint, its two bodies: `[proximal, distal]` |
| `hinge` | per joint module type (its catalogue id): the back-drive its hinges take (`frictionloss`, `damping`, `armature`, as for a joint below) |
| `extra_excludes` | pairs of bodies `[a, b]` between which there is no contact: an output flange and its module's case, a bearing's two bodies, the release's declared pairs |
| `arm_mount` | `frame_above_bench_m`: R's height above the assembly cell's bench (m), the depth of the base unit's lowest collision point below R, so that in the cell's fixture that point lies on the bench top; `pedestal_top_m`: the depth of the base unit's lowest solid point below R, less 1 mm (m; the cell reads `frame_above_bench_m`); `note`: that sentence in words |
| `carve` | `pieces`: per body, how its collision pieces were made: `route` (`designer`: the release's own pieces, taken; `catalogue`: the catalogue's pieces of a module or an end effector; `works`: the works' decomposition of its solids; null: the body has none) and `count` (how many) |
| `modules` | per joint module and end effector, by the name of its case body (an end effector's: its hand body), below |
| `tools` | per arm, `<arm>_tool` (below) |
| `park` | per joint, its park angle (rad) |
| `mount` | where the robot stands at the station: `xyz` (R's origin in the station frame S, m), `yaw_deg` (R's turn about S's z), `riser_m` (the riser's height, m) |
| `base_footprint` | the base unit's footprint: `x` and `y` (`[least, largest]` in R, m) of its solids' points within 1 mm of its lowest point, `z` (that lowest point in R, m) |
| `links` | per link: `bodies` (its bodies) and `parent_joint` (the joint that moves it; null for the base unit's link) |
| `chains` | per arm, its joints from the base outward |

**`units.<unit>`.** `bodies` (its bodies), `root` (its root body: the unit's name), `free` (false for the base unit
alone: the works hold it in the fixture; true for every loose unit), `mass_kg` (the sum of its bodies' `mass_kg`, kg).

**`bodies.<body>`.**

| key | meaning | unit, frame |
|---|---|---|
| `unit`, `link` | the body's unit and its link | |
| `side` | the arm the body belongs to, `left` or `right` (absent for a body of no arm) | |
| `role` | `structure` (a body of the release's own solids), `module_case` (a joint module's case), `module_output` (a module's output flange, its rotor), `hand` (an end effector's hand), `hand_drive` (an end effector's finger drive) | |
| `T_design_arm` | the body frame in R at the design zero (a translation) | 4 x 4, m |
| `mass_kg` | the works' mass of the body (0 for the bodies of the base unit, which never move, but its output flanges) | kg |
| `com_m` | the body's centre of mass | m, the body frame |
| `inertia_diag` | the principal moments of inertia about the centre of mass, least first | kg m^2 |
| `inertia_quat` | the principal axes' orientation | quaternion w x y z, the body frame |
| `visual` | per material, the file of its visual mesh | |
| `collision` | the files of its collision pieces | |
| `parent` | the body it is fixed or hinged to in its unit (null for a unit's root) | |
| `joint` | the hinge between the body and its parent: `name` (a joint's or a bearing's), `axis` (direction in R), `range` (`[lo, hi]`, rad; null for a bearing), `anchor_arm` (the hinge's pivot in R, m); null when the body is fixed to its parent | |
| `hardware_only` | the materials whose solids in this body are all marked hardware (present only then) | |
| `rotor_of` | an output flange: its module's catalogue id | |
| `disc` | an output flange: the disc the works model on the output face, `centre_m` (m, the body frame), `normal` (direction), `radius_m`, `thickness_m` (m) | |
| `face_m` | an output flange: the output face's centre | m, the body frame |
| `mark_deg` | an output flange: the index angle the release gives the flange mate onto it (0 when it gives none); the assembly cell draws the index mark on the disc at this angle (the cell's manual) | deg |
| `motor_diameter_m` | an output flange: the module case's diameter across the axis | m |

**`mates[]`.** Every mate fastens its unit's `part` onto `carrier`; what the assembly cell does with each key is in
the cell's manual.

| key | meaning | unit, frame |
|---|---|---|
| `id`, `kind` | the mate's id; `flange` (a part bolted onto a module's output flange) or `seat` (a part set into its carrier) | |
| `side` | the arm of the part or of the carrier (absent for a mate of no arm) | |
| `carrier`, `part`, `unit` | the body the unit is mated onto, the body of the moved unit that the mate places, and the moved unit | |
| `weight` | the standard's weight of the mate (flange 1.5; seat 1 when the moved unit holds a joint module's case, else 0.5): it changes nothing of a verdict, nor of the assembly cell's inspection, which needs every mate | |
| `requires` | the ids of the mates that must be fastened at their design positions before this one can be captured or held (the cell enforces this alone of the order) | |
| `exclude_pair` | true: no contact between `carrier` and `part` (a flange's bolted interface) | |
| `tol_pos_mm`, `tol_ang_deg` | the fastening tolerances of the place | mm, deg |
| `axial_tol_mm` | a flange: the faces' axial tolerance | mm |
| `T_part_in_carrier` | the part's body frame in the carrier's body frame at the design zero (the assembly cell reads it for a seat; a flange's place is its mate frames') | 4 x 4, m |
| `frame_in_carrier`, `frame_in_part` | the mate frame in each body's frame: a flange's on the joint axis at the output face, z along the axis toward the part; a seat's is the carrier's body frame | 4 x 4, m |
| `rotor`, `joint` | a flange: the output flange body it bolts onto, and the joint that module drives | |
| `bolt_pitch_deg` | a flange: one bolt position every this angle of its rotation about the axis (it fastens only within `tol_ang_deg` of one) | deg |
| `design_clock_deg` | a flange: the design's bolt position is the multiple of `bolt_pitch_deg` nearest to it; the rotation is the turn of `frame_in_part` about the z axis of `frame_in_carrier`, from that frame's x axis | deg |
| `axis_joint` | a seat: the joint the release names for it, copied (present only then; no check reads it) | |
| `co_welds` | bodies welded with the mate, each by its `carrier` (a body on a bearing of the carrier's unit), its `part` (a body of the moved unit) and `T_part_in_carrier` (the pose as above): the mate is captured only while each lies within the capture's limits of its design pose and fastens only when each lies within the tolerances | 4 x 4, m |
| `insertion_arm`, `insertion_in_carrier` | the direction along which the unit travels into its place, in R and in the carrier's body frame (the same numbers) | direction |

**`joints.<joint>`.** `anchor_arm` (the pivot in R, m), `axis_arm` (direction in R), `range` (`[lo, hi]`, rad),
`motor` (the module's catalogue id), `hinge` (the catalogue's nominal back-drive: `frictionloss`, the Coulomb friction
in N m; `damping`, the viscous damping in N m s/rad; `armature`, the rotor's reflected inertia in kg m^2), `side`.

**`bearings.<bearing>`.** `anchor_arm`, `axis_arm` (as for a joint), `range` (null: a bearing has no range; the
assembly cell stops its plate only by contact), `hinge` (its back-drive: `frictionloss`, `damping`,
`armature`, as for a joint), `note` (that it is a plate on a bearing of its unit).

**`modules.<body>`.** `catalogue_id`; `joint` (the joint it drives; null for an end effector); `case_body`;
`output_body` (its output flange body; null for an end effector); `drive_body` (an end effector's finger drive body);
`T_module_arm` (the catalogue's module frame in R at the design zero, 4 x 4, m).

**`tools.<arm>_tool`.** `arm`; `body` (the end effector's hand body); `end_effector` (its catalogue id); `pos_m` (the
tool point, m, in the hand body's frame); `z_axis`, `x_axis` (the tool's axes, directions).
