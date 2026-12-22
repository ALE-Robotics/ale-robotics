# Build standard of the works for dual-arm platforms

This text is generated from `standard.json` (format `ms-standard/1`); the numbers there are the ones the works apply.
Units: SI (m, kg, s, rad); a key ending in `_deg` is in degrees.

## 1. Robot topology

- Two arms, `left` and `right`; the left arm on the +y of the robot frame.
- 5 to 7 revolute joints per arm, named `<a>_j<i>, a = l (left arm) or r (right arm), i = 1, 2, ... from the base outward`.
- Every joint is driven by one joint module of the catalogue; one end effector per arm, bolted onto the output flange of the arm's last joint module.
- The structural parts are your own solids. One fixed unit named `base` (the base) is pre-assembled by the works.
- The base unit is rigid: no body of it other than a joint module's output flange is carried on a joint or turns on a bearing (a joint whose hinge body lies in the base unit is refused; the base unit holds no bearing plate: a bearing lies in a loose unit) (item `units.base_rigid`).
- Each arm is one serial chain: a joint's two bodies (proximal, distal) lie in the two links its hinge joins, the arm's first joint hangs on the base unit's link, every further joint on the link the joint before it moves, and no joint moves the base unit's link; so the only joint modules the base unit can hold are those of each arm's first joint, whose output flanges carry the arms' first loose units (item `topology.chain`).
- A loose unit holds at most 2 joint modules and, per arm, at most 1 joint inside it (a module driving a hinge of the unit).

## 2. Frames

- **robot frame**: R: fixed in the base unit, z up; the left arm on its +y side, the right arm on its -y side; the design states the pose of R in the station frame (mount).
- **design zero**: every joint at 0: the posture in which every solid, module pose, joint axis and pivot of the release is given, in R.
- **body frames**: parallel to R at the design zero; origin at the pivot of the joint that moves the body's link (the base link's bodies: at the origin of R); a release states no frame origin.
- **station frame**: S: origin on the floor at the centre of the robot's floor plate, x toward the belt, y along the belt's travel (downstream positive), z up.
- **release files**: solids and collision pieces in R at the design zero, in the release's solid_unit.

## 3. Materials, hardware, minimum wall

| material | density (kg/m^3) | class | minimum wall (mm) | yield (MPa) | Young's modulus (GPa) | what |
|---|---|---|---|---|---|---|
| `alu` | 2700 | metal | 1.5 | 240 | 69 | aluminium alloy, machined or sheet |
| `steel` | 7850 | metal | 1.5 | 250 | 200 | steel, machined or sheet; also bought hardware |
| `dark` | 1250 | plastic | 2.5 | 40 | 2.5 | engineering plastic, printed or moulded |

- Hardware: bought standard hardware inside a made body (bearings, fasteners, pins, shafts, gears): a solid marked kind 'hardware'; material `steel`, at most 0.1 kg per solid, exempt from the minimum wall; per link, the mass of the solids marked hardware at most this share of the mass of the link's structural solids, at most 0.4 (set from bought-hardware shares measured on real arm links (the largest about a third)).
- Where hardware counts: the stations and a module's mount take made solids only (a body's hardware counts with them only where it shares its material with a made solid of that body: the works' kit holds a body's solids of one material as one mesh); at a link's narrowest section its hardware counts as material (pins and screws join the made bodies of one link); one piece and a seat's contact take every solid.
- Minimum wall: rays from area-weighted surface samples along the inward normal; the share of samples whose wall (distance to the next surface) is below the material's minimum less the tolerance. A solid passes when at most 0.05 of 2000 samples are thinner than its material's minimum less 0.05 mm.

## 4. Files

- Solid formats: .stl, .obj, .ply, .step, .stp; STL, OBJ and PLY coordinates are in the release's solid_unit; a STEP file states its own length unit and is read in it (its solids are tessellated at 0.05 mm).
- Closed solids: open boundary at most 1 mm per solid file, vector area at most 0.0001 of the area, shells enclosing no material at most 0.005 of the volume (the volume (and so the mass) of a solid is defined only for a closed surface; a sealed hollow part is a closed solid: a closed inner shell with its faces turned inward, inside an outer shell, is a cavity, and its volume is taken out of the mass; other shells enclosing no material (inverted normals) may hold at most this share of the solid's volume).
- Caps: 20000000 bytes per file, 200000 triangles per file and per body, 4500 files and 300000000 bytes per release; design.json at most 4000000 bytes, JSON nested at most 32 levels, no NaN or infinity.
- The compiled kit holds at most 4800 files and 280000000 bytes (the compiled kit (kit.json, links.json, looks, collision pieces, parts) is delivered to the engineer after the design review (the works deliver at most 5,000 files and 512 MiB at a time), and a description of the robot built from it must load inside the description's own limits: a kit's collision meshes are what a description's model grows with); a release whose kit would hold more is refused (rule `compile`).
- Mesh files: STL (binary, or ASCII with 'solid' header), OBJ, PLY, STEP; every coordinate finite and within 100 m of the origin; at least one triangle.
- Names: bodies (and so units), output and drive bodies, bearings, mate ids; unique among the bodies match `^[A-Za-z][A-Za-z0-9_]{0,39}$`; joints: <a>_j<i>: a = l (left) or r (right), i = 1, 2, ... in the arm's list from the base outward.

## 5. Units and assembly by the cell

- A loose unit weighs at most 2.5 kg (the works compute it).
- Its smallest width is at most 0.075 m: the smallest width of the unit's collision pieces (at the design zero, convex hull of all their vertices, over its facet normals): it must fit the cell's gripper (opening 0.080 m).
- Every loose unit is moved by exactly one mate, whose carrier lies in another unit; the units form a tree rooted at the base unit.
- A compiled kit holds at most 24 loose units: the assembly cell's cap on the loose units of one kit (its printed table, kit_loose_units_cap): the count up to which the design review's time for a kit was measured; a release whose kit holds more is refused, and the cell does not build such a kit (item `units.loose_cap`).
- Insertion: a straight line: the unit vector along which the moved unit travels into its design pose (in R at the design zero).
- The base unit is held by the assembly cell's fixture (its lowest collision point at the bench top) and the station's riser (its lowest face on the riser's top).
- What a unit can be (the design format's limits): a unit is the bodies the release gives it (structural parts, joint modules, end effectors) and nothing else: nothing can be put inside a catalogue part (a module's or an end effector's case is the catalogue's solid; a part of the release inside it is interference), and everything a loose unit carries counts toward its mass, which is at most the loose unit's cap (the base unit is not carried: the fixture holds it, and what it can hold is bounded by the topology's rules: it is rigid); a part added to a unit enters the works' masses of the sizing and the interference sweep over the joints' ranges like every other.
- A unit's solids are one piece: every unit, with all its bodies, and every rigid link pass the one-piece rule (section 12, rule solids.one_piece).

## 6. Mates

- **flange**: a part bolted onto a joint module's output flange. Frame: on the joint axis, at the output face (the case's extreme point along the axis on the output side), z along the axis toward the part, x the flange reference direction (z_R x z if |z_z| < 0.9, else z x x_R). Tolerances 1.5 mm, 3 deg, axial 1.5 mm; weight 1.5; bolt pitch 60 deg: it fastens only within the angular tolerance of a bolt position and counts as mounted only at the design's bolt position (the multiple of the pitch nearest to the mate's design clock, 0 deg).
  - Pad: samples on the output disc (radius 0.36 x the case diameter): the share whose nearest point of the part lies within the band of the face; inside the disc the part may reach below the face (a centring spigot in the module's output) at most by the penetration limit. At least 0.1 of the disc in contact (band 1 mm), penetration at most 10 mm.
- **seat**: a part placed in its 6-DoF design pose on its carrier. Tolerances 1.5 mm, 3 deg; weight 1 when the moved unit holds a joint module, else 0.5.
  - Contact (rule `mates.seat_contact`, item `mate.<id>.contact`): For every mate of kind seat, at the design pose: points spread over every solid of the moved unit (the mate's unit; hardware and catalogue parts included) as for a module's mount (structure.module_mount's points, per-mesh minimum and seed); a point is in contact when it lies inside a solid of the carrier's unit (the unit of the mate's carrier body; every solid, hardware included) or within the pad's contact band (mates.flange.pad.contact_band_m) of its surface; the mate passes when its points in contact stand for at least min_area_m2. A flange mate has the pad's rule instead; minimum 150 mm^2.
- Requires: a flange onto the output of a joint module that is its own loose unit requires that module's seat; a release may add earlier mates of the same tree branch.
- Order: the release's mate list (each mate after the mate that brings its carrier's unit, and after what it requires); it is the build order of the jig check (B7), and in the cell it only numbers the inspection's items: of the order the cell enforces `requires` alone (a mate whose prerequisites are not all fastened at their design positions is never captured or held).
- Co-weld: a mate may also weld a body that turns on a bearing of the carrier's unit to a body of the moved unit (`co_welds`; that bearing lies in a loose unit, never in the base unit): the mate is captured only while each such body lies within the capture's limits of its design pose, fastens only when each lies within the mate's tolerances, and those bodies are held and fastened with it; a bearing has no range: the cell stops its plate only by contact.

## 7. Contact exclusions

- Automatic: the two bodies of a flange mate; an output flange body and its module's case; a bearing's two bodies.
- Declared: a release may declare further pairs only between two bodies of the same rigid link (never across a joint); a pair across a joint is refused (rule release.excludes).

## 8. Physics the works derive (a release states none of it)

- **masses**: each solid's volume x its material's density (hardware: steel); each joint module's case: the catalogue mass; each end effector: the catalogue's bodies.
- **centres and inertias**: from the solids (divergence theorem), summed per body about the body's centre.
- **output flange body**: a disc on the output face (radius 0.36 x the case's diameter, 2 mm thick, 0.3 mm inside the face); mass 0.02 kg on modules over 80 mm across, else 0.01 kg; inertia diag (2e-6, 2e-6, 4e-6).
- **back drive**: each joint's hinge takes its module's nominal back-drive from the catalogue (Coulomb friction, viscous damping, armature).
- **base unit bodies mass**: the bodies of the fixed base unit carry no mass in the kit (they never move); its output flange bodies do.

## 9. Collision pieces

- Your pieces (optional, `collision/`): at most 256 per body, 2000 vertices each. They are taken for a body only when they cover it: at most 0.08 of the body's surface farther than 3 mm from the pieces, no point of it farther than 30 mm, and no piece reaching more than 8 mm outside the body (each piece is taken as its convex hull; the body's surface is sampled (area-weighted samples and the solids' vertices) and each point's distance to the pieces' union measured (0 inside a piece): at most max_far_share of the points may lie farther than near_m, and none farther than max_cover_m; every point of the pieces (their vertices and volume samples) lies within max_overhang_m of the body's solid (the solid as filled voxels of 1 mm, or of 1/320 of its largest extent when coarser). Pieces that pass are re-written by the works as their convex hulls in the body frame (binary STL); pieces that do not are not used: the works make the body's pieces from its solids (and say so in the review's notes); 6000 surface samples). A part of the robot that no collision piece covers can be touched by nothing: not in the review, the assembly cell, the bench or the station.
- Otherwise the works decompose the body: CoACD 1.0.14, threshold 0.03, at most 24 pieces, seed 0 (inside the design review's own limits, section 14).
- Modules: a catalogue module's case takes the catalogue's pieces unless the release gives pieces for that body (then the designer rule applies against the module's mesh).
- Split: a convex piece the works make or take from the catalogue for a loose unit, whose two larger extents both exceed cell_m, is cut by a box grid of that size into convex pieces (a part that rests on one large convex piece touches the bench in one point and rocks); designer pieces are kept as given (cell 40 mm).

## 10. Interference

- At most 1 mm of penetration between every pair of bodies that are not excluded and do not belong to the same rigid link; adjacent = the two links one joint joins, at: the design zero; park; each joint alone over its range (others at the design zero), in steps of 4 deg. contacts of the collision pieces (MuJoCo 3.17.0, margin 0): the deepest penetration of any pair, per class.
- Between the two links of one joint at most 4 mm (rule interference.*).
- At park, links that are not neighbours keep a gap of at least 3 mm between their collision pieces (at park, links that are not neighbours (not the two links of one joint) keep this gap between their collision pieces: a manufactured unit's parts sit up to a few millimetres away from their nominal places, and a robot that touches itself at park cannot be installed; judged with the fingers closed and again with the catalogue's open hands in place (item interference.park.gap_open)).
- Joint axis and module: at most 10 deg between the joint axis and the module's output axis, the output face centre at most 4 mm from the axis line.
- Joint range: [lo, hi] in rad with lo < hi and hi - lo <= 2 pi; the design zero inside it.

## 11. Installation at the site (the bay, the plate, the riser, the keep-outs)

- The site's install check (the station's own function) on the robot at park over its collision pieces, with the design-review clearance of the site's public sheet (5 mm from every limit and keep-out), twice: with the end effectors' hands as the kit has them (fingers closed) and with the catalogue's open hand in their place (each end effector's fingers.open_hand: the fingers at the open end of their range, placed by the tool frame); an item of the open pass ends in .open; the unit's build and the station judge the same two hands at their own clearance; the site's facts are in site_public.json (robot bay, mounting plate, riser rule, keep-outs).
  - `install.mount`: the mount and the base footprint are finite.
  - `install.riser`: riser_m in [0, 1.30] m and the base unit's lowest face on the riser within 1 mm.
  - `install.plate`: the riser's footprint (the base unit's footprint at the mount) on the mounting plate, the clearance from its edges.
  - `install.bay`: every point of every piece in the robot bay shrunk by the clearance (the base unit may reach down to the plate).
  - `install.keepout`: no piece's convex hull meets a keep-out box (the head camera's housing and its rod, the conveyor's side zone) grown by the clearance.
  - `install.riser_contact`: no piece outside the base unit meets the riser grown by the clearance.

## 12. Structure

- At the stations, for each arm and each joint, the link it moves carries its load along the segment from that joint's pivot to the next joint's pivot (the last link: to the tool point). A link whose load path the works cannot section at the stations (no made structural solid cut by them) fails (rule structure.sections), unless its path is shorter than min_span_m or the link is the catalogue end effector alone.
- At 5 stations evenly spread over the middle 80 % of the segment, the link's made structural solids (at the stations hardware and modules are excluded) are cut by the plane normal to the segment; the section is measured on the solids filled as voxels of 1 mm (or 1/400 of the link's largest extent when coarser): the cells within half a cell of the plane.
- Loads at a station: the weight of everything outboard of it (the works' masses, the design zero) together with the rated payload at the tool point, and together with the rated push at the tool point, each in turn along +-x, +-y, +-z of R (any orientation of the arm).
- Bending stress at a station: the largest over the section's cells (biaxial bending about the section's centroid); it must stay below the material's yield / 2 (the weakest made material of the link) (rule `structure.stress`, items `structure.<joint>.stress`).
- Tool deflection: the static deflection of the tool point under the rated payload (unit-load method over the stations; spans without made structure rigid), the worst of the six directions: at most 6 mm (rule `structure.deflection`, items `structure.<arm>.deflection`).
- **One piece** (rule `solids.one_piece`, items `unit.<unit>.one_piece` and `link.<link>.one_piece`): Every unit (all its bodies) and every rigid link (all bodies of one link) is a group, judged at the design zero; its solids are every solid of its bodies, made solids, hardware, the catalogue's cases, the end effector and its finger drive (a module's output flange has no solid); the works' kit holds a body's solids of one material as one mesh, and each such mesh is filled on its own as voxels (the mesh library's voxeliser with up to 24 subdivision steps; the space a closed surface encloses is filled, a sealed cavity counts as material here), all on one grid of the section pitch (section_pitch_m, or 1/max_cells of the group's largest extent when coarser) whose cells are the whole multiples of the pitch in R; cells that share a face, an edge or a corner are one piece and no gap is closed (two solids less than about a cell apart read as touching); the group passes when its largest piece holds at least min_largest_share of its cells; a group without a solid has no item; min_largest_share 0.99.
- **A joint module is mounted** (rule `structure.module_mount`, item `structure.<case body>.mount`): Every body of role module_case (a joint module's case, at the design zero): `points` points spread evenly by area over the case's solid (each mesh of the case gets max(points_per_mesh_min, points x its area / the case's area) points from the mesh library's even surface sampler with seed `seed`, from its plain sampler with the same seed when the even one returns fewer than half), each point standing for its own mesh's area divided by its points; a point is in contact when it lies inside a made structural solid of the case's own link (the meshes of the link's structure bodies, a material that is hardware only in its body left out) or within the contact band of that solid's surface, the band of a flange's pad (mates.flange.pad.contact_band_m: one notion of contact in this standard); the case passes when its points in contact stand for at least min_area_m2; a link without a made structural solid gives 0; the item gives the area and the smallest distance of the case's points to the link's made material up to distance_reported_up_to_m ('more than' beyond it). The end effector is not a joint module: it is bolted on the last output and has the pad's rule; points 4000, points_per_mesh_min 200, seed 1, the band 1 mm, min_area_m2 0.00015 (150 mm^2), distance_reported_up_to_m 0.01.
- **The narrowest section** (rule `structure.neck`, item `structure.<joint>.neck`): For each arm and each joint k, the link it moves when that link has a made structural solid (whatever the length of its load path: the stations' minimum span does not apply here; a link without a made structural solid has no item). (a) Its two bodies are the catalogue bodies that bring the load in and take it out: of joint k's module the body on this link (its case or its output), and of joint k+1's module likewise (on the arm's last link the end effector instead); a joint that no module names, or whose module has no body on the link, gives none; with fewer than two (a joint that turns on a bearing inside a unit leaves no module body on the link it moves) the item passes and says so, and it passes as well when a flange mate bolts the two to each other (the end effector on the last output): no section of the link's material lies between them. (b) The material is the solids of the link's structure bodies, made and hardware alike (pins and screws join the made bodies of one link), all taken as one mesh and filled as the stations fill a link (sealed cavities left out; a space that several closed surfaces close off together is filled) at max(section_pitch_m, that mesh's largest extent / max_cells) on the grid of whole multiples of the pitch in R; when that gives more than max_material_cells cells, the grid is coarsened by whole multiples of that pitch until the material has no more cells (a coarsening, never a refusal). (c) A case's or the end effector's cells are its solids filled each on its own on the same grid (the filler of the one-piece rule); an output's are the pad's disc (centre: the body's origin plus face_m, normal disc.normal, radius disc.radius_m) as a plate two cells thick centred on the face; a body's patch is the material's cells within one cell of its cells (the 3 x 3 x 3 neighbourhood); an empty patch fails ('bears on no material of the link'). (d) Cells that both patches hold are taken out of both patches (they stay material); when that empties a patch the two bodies clamp one layer of material, and the shared cells are the section (each cell one face of pitch^2; its plane normal to the cells' least-variance direction when there are at least three cells and that variance is under a quarter of the next one, else normal to the line from the first patch's centre to the second's; a patch's centre is the mean of its cells before the shared cells are taken out). (e) Otherwise the narrowest section is the minimum cut of the material's graph (one node a cell; cells that share a face joined both ways with capacity 1; the first patch, the driving joint's, joined to the source and the second to the sink without a bound): its value times pitch^2 is the narrowest area, the figure the item prints; a value of 0 fails ('no material of the link joins them'); the cut taken is the one nearest the first body (the faces between the cells that the source still reaches in the residual graph and the rest). (f) The section's plane runs through the cut faces' centres normal to their least-variance direction (the commonest face axis when there are fewer than three faces, or when the faces' own normals lie on average less than 0.3 along it); each face counts pitch^2 times the cosine between its normal and the plane's; centroid and second moments in the plane, each face's own term added. (g) The loads are the stations' about the section's centroid: the weight of everything outboard (every body with mass on a link further out; of this link the bodies whose centre of mass lies beyond the section's plane on the second body's side) with the rated payload at the tool point, and with the rated push at the tool point, each along +-x, +-y, +-z of R; the moment's part along the section's normal (torsion) left out; the largest bending stress by the stations' flexure formula over the faces, taken half a cell beyond their centres. (h) The link passes when that stress is at most the yield of its weakest made material / safety_factor (hardware sets no allowable); max_material_cells 5000000, section_pitch_m 0.001, max_cells 400, safety_factor 2.

## 13. The requirements review's BOM

- The release has exactly the joints of the requirements review's BOM; a changed joint module or end effector is a re-sizing: accepted, and the requirements procedure is repeated on the release with the works' masses.

## 14. The reviews' own limits

- Requirements review: at most 900 CPU seconds and 4000000000 bytes of address space; the works' wall guard of it 1500 s. Design review: at most 2400 CPU seconds and 14000000000 bytes of address space; the works' wall guard of it 3300 s. These are the gates' own limits of their review process (the same numbers).
- Each review runs in one process, single-threaded, in the engineer's own sandbox beside the engineer's own processes, under the works' two limits of its gate, max_cpu_seconds of CPU time and memory_bytes of address space (the works enforce them and say which one ended a review), and the works' wall guard of it, guard_wall_s of wall time; a review that one of the two limits ends is run once more, and a second end is the finding review.limits naming that limit, every rule failing with it; a review that the wall guard ends is a fault of the works, never a finding on the hand-in (the works' rules on their own faults apply, as the instruction states them); the CPU limit bounds the review's work, and a review shares the sandbox's processors with whatever else runs there, so a busy sandbox makes its wall time longer, never its verdict; the review keeps no time budget of its own: its bounds on the work are counts (file sizes, triangles, pieces per body, files) judged before any measuring starts, and one count taken after a link is filled and before its narrowest section is cut (the material's cells, structure.neck.max_material_cells: over it the grid is coarsened, never refused), so the same hand-in gets the same answer on any host; a rule whose measurement did not complete (a helper's error, a simulator that refused the kit) fails and says so, never passes with a default; every review's public report (review_report.json, delivered pass or fail beside the gate's items) gives the CPU seconds and the wall seconds the works measured of it, with its CPU limit and wall guard. The same hand-in always gives the same answer.
- Where the limits come from: the limits stand at about twice the computing and memory the reviews measured, one thread, on the largest kits they have reviewed with every rule on (a few GB of peak virtual memory, most of it the assembly cell's simulation for the bench plan).

## 15. Assembly by the works' cell (checked at the design review)

- The works' dual-arm assembly cell builds the kit; a kit that breaks one of these rules is refused at the design review, before any robot time.
- The cell's bench: the cell's frame has its origin at the centre of the bench top, z up; the bench top 1.6 x 1.4 m; two Panda arms with their bases on the bench, the left at (-0.275, -0.476) turned +60 deg about the vertical and the right at (-0.275, +0.476) turned -60 deg; each Panda's gripper opens 0 to 80 mm and presses by the cell's gripper law, capped at 70 N a finger (the law, which within the hand's opening gives less, and the pads' friction are in the cell's manual); a finger's pads are the box shapes of the given Panda model, the main one 17 x 17 mm on its face; the cell's Cartesian control moves a hand at most 0.5 m/s.
- The cell's fixture: the base unit stands in the fixture, nominally at the bench centre (each run draws the fixture's place within 10 mm of it along x and along y, each by itself; the fixture is never turned), R turned 180 deg about the vertical (the robot's front toward the Pandas); the cell holds the base unit fixed with R at the kit's arm_mount.frame_above_bench_m above the bench top, which the works' compiler sets so that the base unit's lowest collision point lies on the bench top.
- The cell's power hold: while the robot is built the first three joints of each arm from the base are powered and hold the angle they were fastened at (kp, kd, cap by position from the base: 40 N m/rad, 1.5 N m s/rad, 10 N m; the same; 25, 1.0, 5 N m); the others are unpowered.
- The cell's fastening: a mate is captured within 4 mm / 8 deg / 4 mm axial of its place (a seat from 3 mm short of its place along its insertion), and the capture pulls the unit to its place; the cell lets the unit go again beyond 2 times those limits; it fastens after 50 consecutive ticks of 0.01 s (0.5 s) within 1.5 mm / 3 deg (flange faces within 1.5 mm axially), moving slower than 5 mm/s and 2 deg/s relative to its carrier; a flange fastens only when its rotation about the axis lies within 3 deg of a bolt position (one every 60 deg): between two bolt positions it stays held and does not fasten; fastened at a bolt position other than the design's (the multiple of 60 deg nearest to the mate's design_clock_deg) it stays fastened, and its mate counts as not mounted; the moved part carries no index mark: the cell draws one on each rotor's disc (rule B9).
- **B1** (`units.mass`): Every loose unit at most 2.5 kg.
- **B2** (`cell.fixed_unit`, `units.base_rigid`): Exactly one fixed unit (the base unit); every other unit is loose; the base unit is rigid: no body of it other than a joint module's output flange is carried on a joint or turns on a bearing (a joint whose hinge body lies in the base unit is refused; the base unit holds no bearing plate: a bearing lies in a loose unit).
- **B3** (`cell.stable_rest`): Every loose unit has a rest on the bench (or on the works' riser or in a cradle) that stays put: dropped alone on the bench it settles within 5 mm and 3 deg of where it was put (30 mm and 8 deg on a riser or in a cradle) in 1 s and then stays (the cell's manual and rule B10's text: THE RESTS); candidates: the stable poses of its collision hull on a plane with a likelihood of at least 1 % (at most 6), else the unit on its rim in a cradle (at most 6 turns).
- **B4** (`cell.graspable`): In that rest a pair of opposite faces of the unit's hull at most 75 mm apart that share at least 8 mm of height (on a riser the unit's thickness counts), as THE KIT'S LIMITS of rule B10's text say.
- **B5** (`cell.bench_space`): All loose units fit on the bench as the bench plan places them: each unit's centre 0.30 to 0.62 m from the base axis of the Panda on its side, off the Pandas' bases (squares of 0.26 m), off the robot's footprint in the fixture grown by 40 mm and off the datum boards, 20 mm inside the bench's edge, footprints 30 mm apart in the plan (each run's layout moves the units from the plan's rests and keeps a smaller spacing of its own, which the cell's manual prints); the whole bench, every unit at its rest, then settles in the cell for 1.5 s with every unit within 6 mm and 4 deg.
- **B6** (`cell.riser`): A unit whose rest is lower than 25 mm lies on a riser: two aluminium blocks of 10 x 40 x 35 mm under its two ends along its longest horizontal axis, which the cell builds as one rigid body (pushed, the riser moves as one piece).
- **B7** (`cell.jig`): Every mate, in the kit's build order, inserts by a jig along its insertion from 60 mm back at 10 mm/s (a 1 mm / 2 deg start error closing to zero), the pre-insertion pose free of contact, no contact deeper than 3 mm on the way, and fastens by the cell's coupling within 8 s; while a robot is built only the first three joints of each arm from the base are powered (they hold the angle they were fastened at), the others are unpowered: a design whose assembly posture (its design zero) loads them beyond their friction does not hold its units still, its mates do not lock and it fails this check.
- **B8** (`cell.mate_reach`): Every mate's face at its design pose (the base unit in the fixture at its nominal place) within 0.62 m of the shoulder of the Panda on its side (its base axis, 0.333 m above the bench).
- **B9** (`cell.body_frames`): Every body frame a translation of R (no rotation); collision pieces convex; visual materials from alu, steel, dark, rotor, mark: a compiled kit's visual meshes carry the release's materials (alu, steel, dark), and the cell draws each rotor's disc (the output flange body of a joint module, the body that has a `disc`) in rotor and its index mark in mark, at the body's mark_deg; the part bolted onto a rotor carries no mark.
- **B10** (`cell.rest_reach`): The review judges one build of the robot in the release's own mate order, kinematic and static, and refuses a release when one of the conditions below fails; nothing else refuses it. It is judged in this order: the kit's limits; per loose unit its rests on the bench, each judged by the grasp rule before it is dropped on the bench; the whole bench settled once; then the jig build of every mate. The first unit refused ends the judging: the units after it are reported as not judged. THE KIT'S LIMITS. Per loose unit: its mass at most 2.5 kg (unit_mass_max_kg); at least one collision piece; a stable rest of its hull with a likelihood of at least 0.01 (min_probability); in its rests a pair of opposite faces of its hull at most 75 mm (grip_width_max_m) apart; per mate, its face at its design pose (the base unit in the fixture at its nominal place) at most 620 mm (reach_shoulder_max_m) from the shoulder of the Panda of its side (the base axis, 333 mm (panda_shoulder_z_m) up). THE RESTS. The stable rests of the unit's hull on a plane, at most 6 (max_candidates) of them, those with a pair of faces at most 75 mm (grip_width_max_m) apart first, then the likeliest; when no rest has such a pair, the unit standing on its rim in a cradle, at most 6 (cradle_turns) turns. A rest lower than 25 mm (riser_below_m) lies on a riser. A rest passes when the grasp rule passes for it and, dropped alone on the bench, it settles within 5 mm (settle_mm) and 3 deg (settle_deg) of where it was put (30 mm (settle_riser_mm) and 8 deg (settle_riser_deg) on a riser) in 1 s (settle_s) and then stays; the first rest that passes is the unit's. Each unit is placed with its centre inside the annulus of 300 to 620 mm (reach_annulus_m) about its Panda's base axis, footprints 30 mm (clearance_m) apart, off the Pandas' bases, the robot's footprint in the fixture and the datum boards, 20 mm (bench_margin_m) inside the bench's edge; the whole bench, every unit at its rest, settles in the cell for 1.5 s (cell_settle_s) with every unit within 6 mm (cell_settle_mm) and 4 deg (cell_settle_deg). THE GRASP RULE, per rest. The grasps tried: per closing axis and approach axis of the unit's box, the closing axis turned about the approach by 0 and 15 and -15 and 30 and -30 and 45 and -45 deg (turns_deg), the fingertips 3 to 48 mm (depths_m) in from the box's face; two pads meet flat faces facing the closing axis (at least 3 (ray_pairs_min) of five ray pairs 5 mm (ray_spacing_m) apart meet the unit, their widths within 6 mm (width_spread_m) of each other, each side's hits within 35 deg (antipodal_axis_deg) of square to the closing axis, 15 deg (antipodal_deg) for a turned axis), a width of 4 mm (grip_width_min_m) to 75 mm (grip_width_max_m); widths within 15 to 65 mm (width_preferred_m) first, then the nearest to the centre of mass. In the rest a grasp counts when its approach is within 60 deg (rest_tilt_max_deg) of straight down and the tool point at least 15 mm (grip_floor_m) above the bench (on a riser above the riser's foot, the riser 35 mm (riser_m) high); at most 24 (ik_grasps_max) grasps of a rest go to the kinematics. A grasp passes when, in this order: (c) THE HOLD OF A UNIT KEPT STILL: the moment of the unit's weight about the pads' closing line, at the rest, at the place and on the turn between (24 (turn_samples) steps of the upward direction along the great circle from the rest to the place), is at most 9.9 mm (moment_hold_m) times one finger's force at the grasp's width times 1 (moment_margin) (one finger's force: the gripper's law as the cell's manual prints it); (a) THE HAND: closed at the grasp's width, its parts other than the pads at most -0.5 mm (hand_clear_mm) from the unit (a negative figure: that deep into it); THE REACH: the grasp carried rigidly with the unit to its design place gives a hand pose that the Panda of the unit's side (a unit of no side: either) reaches with the cell's own Cartesian control from up to 8 (ik_starts) start postures of at most 900 (ik_ticks) ticks each, within 1.5 mm (tol_pos_mm) and 3 deg (tol_ang_deg); (b) THE POSTURE: with the unit where the hand hands it over to the capture (4 mm (capture_axial_m) less 1 mm (handover_margin_m) short of home for a flange, 3 mm (capture_seat_depth_m) less 1 mm (handover_margin_m) for a seat; the place itself when that pose is not reached), and again 20 mm (standoff_m) back along its insertion (reached as above), the hand and its fingers at least -0.5 mm (hand_robot_clear_mm) from (a negative figure: at most that deep into), and the arm's other links at least 3 mm (arm_clear_mm) from, the robot built so far and the bench, its parts but the pads within the hand's limit of the unit it holds. The robot built so far: the base unit in the fixture at its nominal place and the units whose mates come earlier, of the unit's side or of no side (for a unit of no side, every one), at their design poses. The work is bounded by these caps: the review refuses no release for its own cost. THE JIG BUILD. Every mate, in the build order, locks in the works' jig build (the unit brought along its mate's insertion and held; the cell's own fastening fastens it; only the first 3 (from_base) joints of each arm from the base are held while the robot is built). A REFUSAL is one line: the unit or the mate, the condition that failed and its numbers first; for a unit, the condition at which its candidates came furthest. THE NOTES never refuse and never change the verdict: one row per loose unit in mate order about the grasp that serves the unit in the review's build, numbers of geometry and statics. seat_width_mm: the grasp's width. seat_flat: whether its two faces are a flat parallel pair by the seat test (three by three ray pairs along the closing axis, 10 mm (seat_ray_across_m) apart across the closing line and 8.5 mm (seat_ray_along_m) apart along the approach, so over a patch 20 mm (seat_patch_across_m) by 17 mm (seat_patch_along_m); every pair meets the unit, each face's hits within 0.5 mm (seat_flat_mm) of their plane, that plane within 5 deg (seat_face_deg) of square to the closing axis, the widths within 1 mm (seat_width_spread_mm) of each other). hold_still_share: the moment of (c) as a share of its limit. hold_turn_share: the moment that the turn from the rest to the place brings on beyond what the pads held at the lift, as a share of 5.4 mm (turn_hold_m) times one finger's force (the hold measured while the hand turns about the closing line). weight_friction_share: the unit's weight as a share of the two pads' static friction (1 (pad_mu) times one finger's force a pad). hand_room_closed_mm and hand_room_open_mm: the least distance of the hand's parts other than the pads to the unit, the fingers at the grasp's width, and open (the width plus 5 mm (hand_open_side_m) a side, at most 80 mm (grip_open_m)). place_clearance_mm: the least distance of the carrying arm (every link but its base, the hand and pads included) to the robot as the jig build left it before the unit's mate (the base unit and every unit of both arms fastened before), the bench and the other cell arm parked, at the hand-over (empty, and the two after it, when neither the hand-over nor the place is reached as the jig left the robot); place_clearance_play_mm: the least of the same with the fixture at the four corners of its play (10 mm (fixture_play_m) along x and y at once; the base unit and the robot moved with it). retreat_clearance_mm: the open hand at the hand-over and 20 mm (retreat_back_m) back along its approach, to the unit just placed, the robot, the bench and the other arm. A distance is reported up to 50 mm (notes_room_cap_mm); each unit's notes have a budget of 60000 (notes_unit_work) work (a tick of the kinematics is one, a clearance 10 (clearance_work), a distance between two pieces 1 (pair_work)); a row that its budget ended says so (cut) and its numbers not computed are empty; a row whose unit has no serving grasp is empty. WHAT IT DOES NOT SHOW: the path between a unit's rest and its place (that path is the engineer's, and a practice kit is where it is tested); the layout's jitter of each run and the fixture's play (the blocking conditions are judged at the plan's layout and the fixture's nominal place); the robot where the jig build leaves its unheld joints (the blocking conditions place the robot at its design poses; the notes place it as the jig left it); a build in another order; that a held unit stays where the hand took it; any carry other than the unit kept still.
  The cell's numbers of rule B10 (every number of the cell's own check that the rule's text names), key by key:
  - `bench` `bench_margin_m`: 0.02
  - `bench` `cell_settle_deg`: 4
  - `bench` `cell_settle_mm`: 6
  - `bench` `cell_settle_s`: 1.5
  - `bench` `clearance_m`: 0.03
  - `bench` `cradle_turns`: 6
  - `bench` `grip_open_m`: 0.08
  - `bench` `grip_width_max_m`: 0.075
  - `bench` `grip_width_min_m`: 0.004
  - `bench` `max_candidates`: 6
  - `bench` `min_probability`: 0.01
  - `bench` `panda_shoulder_z_m`: 0.333
  - `bench` `reach_annulus_m`: [0.3, 0.62]
  - `bench` `reach_shoulder_max_m`: 0.62
  - `bench` `riser_below_m`: 0.025
  - `bench` `settle_deg`: 3
  - `bench` `settle_mm`: 5
  - `bench` `settle_riser_deg`: 8
  - `bench` `settle_riser_mm`: 30
  - `bench` `settle_s`: 1
  - `bench` `unit_mass_max_kg`: 2.5
  - `cell` `coupling.capture_ang_deg`: 8
  - `cell` `coupling.capture_axial_m`: 0.004
  - `cell` `coupling.capture_pos_m`: 0.004
  - `cell` `coupling.capture_seat_depth_m`: 0.003
  - `cell` `coupling.hold_ticks`: 50
  - `cell` `coupling.rel_speed_max_m_s`: 0.005
  - `cell` `coupling.release_factor`: 2
  - `cell` `coupling.rest_ang_speed_max_deg_s`: 2
  - `cell` `coupling.soft_solref`: [0.04, 1]
  - `cell` `fixture.jitter_m`: 0.01
  - `cell` `fixture.yaw_deg`: 180
  - `cell` `mate.axial_tol_mm`: 1.5
  - `cell` `mate.bolt_pitch_deg`: 60
  - `cell` `mate.tol_ang_deg`: 3
  - `cell` `mate.tol_pos_mm`: 1.5
  - `cell` `power_hold.from_base`: 3
  - `cell` `power_hold.gains`: [[40, 1.5, 10], [40, 1.5, 10], [25, 1, 5]]
  - `grasp` `antipodal_axis_deg`: 35
  - `grasp` `antipodal_deg`: 15
  - `grasp` `arm_clear_mm`: 3
  - `grasp` `clearance_work`: 10
  - `grasp` `depths_m`: [0.003, 0.004, 0.006, 0.01, 0.014, 0.02, 0.028, 0.036, 0.048]
  - `grasp` `fixture_play_m`: 0.01
  - `grasp` `grip_floor_m`: 0.015
  - `grasp` `hand_clear_mm`: -0.5
  - `grasp` `hand_open_side_m`: 0.005
  - `grasp` `hand_robot_clear_mm`: -0.5
  - `grasp` `handover_margin_m`: 0.001
  - `grasp` `ik_grasps_max`: 24
  - `grasp` `ik_starts`: 8
  - `grasp` `ik_ticks`: 900
  - `grasp` `moment_hold_m`: 0.0099
  - `grasp` `moment_margin`: 1
  - `grasp` `notes_room_cap_mm`: 50
  - `grasp` `notes_unit_work`: 60000
  - `grasp` `pad_mu`: 1
  - `grasp` `pair_work`: 1
  - `grasp` `ray_pairs_min`: 3
  - `grasp` `ray_spacing_m`: 0.005
  - `grasp` `rest_tilt_max_deg`: 60
  - `grasp` `retreat_back_m`: 0.02
  - `grasp` `riser_m`: 0.035
  - `grasp` `seat_face_deg`: 5
  - `grasp` `seat_flat_mm`: 0.5
  - `grasp` `seat_patch_across_m`: 0.02
  - `grasp` `seat_patch_along_m`: 0.017
  - `grasp` `seat_ray_across_m`: 0.01
  - `grasp` `seat_ray_along_m`: 0.0085
  - `grasp` `seat_width_spread_mm`: 1
  - `grasp` `standoff_m`: 0.02
  - `grasp` `tol_ang_deg`: 3
  - `grasp` `tol_pos_mm`: 1.5
  - `grasp` `turn_hold_m`: 0.0054
  - `grasp` `turn_samples`: 24
  - `grasp` `turns_deg`: [0, 15, -15, 30, -30, 45, -45]
  - `grasp` `width_preferred_m`: [0.015, 0.065]
  - `grasp` `width_spread_m`: 0.006

What the assembly part of the design review shows, and what it does not:

- The assembly part of the design review shows, for every release by the same conditions, that the parts fit and fasten in the works' own build, and that each loose unit can be grasped, lifted and brought to its place statically by one cell arm in the layouts tried:
- (a) Each mate locks when its unit is held at its place: the jig check (B7) brings every unit, in the kit's build order, along its mate's insertion and keeps it there, and the cell's own fastening fastens it.
- (b) Every loose unit has a rest on the bench that stays put, a pair of faces the cell's hand can close on, a grasp at that rest that the hand can make clear of the unit and whose pads bear the unit's weight with the unit kept still, and from that rest the cell arm of its side reaches the unit's place in a posture clear of the robot built so far and of the bench, at the hand-over and at a stand-off (B10).
- (c) While a robot is built only the first three joints of each arm from the base are powered (the power hold); the others are unpowered, so a design whose assembly posture loads them beyond their friction fails the jig check (B7).
- Not shown: it does not show that a way of carrying keeps a unit in the hand, nor a free path from a unit's rest to its place: the cell's grasp is soft (a held unit gives in the pads, shifting and turning a little when the hand turns, and mostly returns; a fast turn of the hand can turn a held unit by ten degrees or more; a held unit can meet the cell arm's own links, the bench or the robot during a turn, and a turn the arm cannot do in place drags the unit), and the robot, the fixture and the other arm are in the way of some paths; none of it is judged by the review; the path and the way of carrying are the engineer's, they are tried in the assembly cell (on a practice kit where the works offer one), and the cell's manual prints what was measured of its grasp with the conditions of each measurement.

The assembly notes (`assembly_notes` in the design review's report): the design review's report gives them, pass or fail, one row a loose unit in the kit's mate order; rule B10's text above (the cell's own words) says what each number and flag of a row is; a value is a number, a flag (true or false) or null where no number was computed; a note changes no verdict.
The key of a row whose meaning rule B10's text does not give:

- `unit`: the loose unit the row is about, by its name.

- The checker: the checker the engineer runs has every rule of both reviews except the three the assembly cell judges with its simulator: the bench plan (B3 to B6, B8), the jig check (B7) and rule B10; the cell's simulator is not the engineer's to run, so these three are judged at a design review (at most 40 reviews), and their findings come back with their numbers like every other.
- Where the numbers come from: the rules are the cell's own limits (its arms' reach, its gripper, its fastening tolerances, its power hold); their numbers were checked on kits the cell builds: every unit with a rest, every mate locked by the jig.
