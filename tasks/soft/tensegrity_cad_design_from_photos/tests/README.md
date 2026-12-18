# tensegrity_cad_design_from_photos: notes for maintainers and validators

The agent-facing contract is `instruction.md`. This page records how the task is graded, what every file of `tests/`
is for, how the hidden reference is laid out, what the configuration keys mean, what "frozen" covers and how to check
it, how to grade one document again, what determinism is required and was measured, what the grader's own QC showed,
and what is known to be rough (state of 2026-11-17, frozen before any model episode; one change to the functional
item's cylinder search on 2026-11-18, frozen again: 2.4, 6; a change of text only after that: 6). **Version 2
(2026-11-25)**, after the first measured episodes: the score is design recovery (each part shape x holes x flat faces
in its own fit, each design counted once: 2.1, 2.3), the zero points of surface, hole position and flat faces are
10 L instead of 15 L and the large parts' hole radii on 0.09 / 0.42 mm (2.2), and the hole reader charges guesses (2.2.1);
its freeze is in section 6. Where every piece of geometry comes from, and under which terms, is in `NOTICE.md`. Neither file reaches the agent: `tests/` exists
only in the verifier's sandbox.

Words. "The original" = the robot's own parts as its authors published them (`reference/`). A band `a / b` gives full
credit for an error up to `a`, none from `b`, linear in between; `rising(x; a, b)` is 0 up to `a`, 1 from `b`, linear
in between. L = the normal-resolution limit the photo set was planned for: 0.040 mm for small parts, 0.067 mm for
large ones.

## 1. What the robot of this task is made of

One strut of a three-strut, cable-driven tensegrity rolling robot. The 13 made parts the agent models (tags P01 to
P13, 8 designs) are graded against the authors' own geometry: 8 pieces of their published whole-strut mesh, kept
triangle for triangle (`reference/parts/`). The two purchased component types are the vendor's own STEP of the
gearmotor and the mesh's rod piece converted triangle for triangle into a faceted solid. Nothing of the robot is
modelled, redrawn or completed anywhere in this task, and there is no hidden variant. The photographs the agent gets
are renders of the same mesh. The cables, strain sensors and wires have no geometry in the sources and appear nowhere.

## 2. The grade

### 2.1 Path

`test.sh` (root; closes the stage folder) -> `verify.py`: (0) the lockdown of `lockdown_runtime.py`: stop, kill and
freeze the agent account's processes (in the separate verifier these are the image's own desktop), lock the stage,
snapshot `/home/user/submission` into a root-only folder, zero the score if an entry of the submission was written
after the stage upload began; (1) tool-use statistics from the trajectory (never a gate); (2) `fcstd_extract.py` under
FreeCAD 1.1.4's headless interpreter as `nobody`, with a time limit: every solid of the Assembly in world coordinates
as one BREP each, the labels, the Grounded, Fixed and Revolute joints; (3) `grade.py` in a child process with a time
limit and a CPU limit; (4) `public_model_reuse`; then the verdict through the benchmark kit (`robotics_grader`).
No agent code runs: the document is data that FreeCAD reads, and the assembly is not solved again.

    q_b          = s_b x h_b x k_b                            per Body b, in its own fit: shape, holes, flat faces
    q_d          = mean of q_b over the Bodies of design d    the 8 designs of families.json (one or two Bodies)
    R            = sum_d w_d q_d / sum_d w_d                  design recovery; w_d of 2.3 (total 181)
    design_score = 0.60 R + phi x (0.10 G + 0.15 P + 0.10 C + 0.05 M)
    phi          = rising(R; 0.30, 0.80)                      (the recovery floor; metric shape_floor)
    reward       = design_score x public_model_reuse          (anchor.json: the reference's record, no part of it)

s_b, h_b and k_b are the per-Body scores of the shape, holes and flat-face items (`per_part`). h_b = 1 for a design
with no graded hole step (the cover, F-CO); every design has a graded flat face. Whether a design has graded features
is decided from the reference, never from a missing record: if the holes or the flat-face item raised on a document,
that factor is 0 on every Body. A missing, uncredited or unfitted Body has q_b = 0 and its design keeps its weight.
The strut-level S, H and K of version 1 are still computed and reported (`criterion_shape`, `criterion_holes`,
`criterion_planes`), with version 1's formula on the same item results (`design_score_v1_formula`); they do not enter
the score. `aggregate.mode` `sum` is version 1's formula (a switch for re-grades, reported as such; section 5).

### 2.2 The criteria (every number is `grader_config.json`'s)

Each tagged part is first fitted rigidly on its own onto its design (`strutgrade/fit.py`), wherever it sits in the
document: S, H and K are graded in that fit. Then the whole strut is fitted rigidly onto the original
(`strutgrade/align.py`: no scale, no mirror, no base part; every fitted part and every recognised purchased instance
has a say; identical parts are assigned to installed positions one to one inside their family). P, C and M use that
alignment; G is measured inside the submission and uses it only to know which part plays which role. Size classes:
small = P06 to P13, large = P01 to P05.

| Criterion | Weight | What is measured | Bands | Mean over |
|---|---:|---|---|---|
| R design recovery (`grade.py`) | 0.60 | the per-Body product of S, H and K below, each design once (2.1, 2.3) | - | the 8 designs, weights of 2.3 |
| S shape (`items_shape.py`) | in R | per Body: 0.7 band(e) + 0.3 rising(IoU; 0.40, 0.95); e = the worse of the two one-way 90th percentiles of the tangent-disk surface distance (original -> submission, submission -> original), on the surface the photographs let one locate; IoU on the whole part | e: 0.12 / 0.40 mm small, 0.20 / 0.67 mm large (version 1: 0.60 / 1.00) | per Body; reported: the 13 Bodies with weights per Body |
| H holes (`items_holes.py`) | in R | per hole step: band(axis offset) x band(radius difference) x band(axis angle), after a one-to-one assignment of the original's steps to the concave cylinders found on the submitted part; the rules of 2.2.1 | offset as S; radius 0.08 / 0.35 mm small, 0.09 / 0.42 mm large (the registered correction R2, triggered: with version 1's pair the +2 L document reads 0.8895 under version 2, with R2 0.9144); angle 2 / 10 deg | per Body: its steps plus one per extra cylinder; reported: the strut's 64 steps plus the extras |
| K flat faces (`items_planes.py`) | in R | per graded flat face: the median, over its seen points, of the distance to the nearest submitted surface facing the same way (normals within 30 deg; 5 mm when none within 5 mm; 2.2.2) | as S | per Body: its graded faces; reported: the 179 graded faces |
| G functional geometry (`items_functional.py`) | 0.10 | 11 quantities between the submission's own parts (2.4) | 2.4 | their shares |
| P placement and joints (`items_placement.py`) | 0.15 | 0.5 made parts + 0.3 purchased instances + 0.2 joints (2.5) | 2.5 | - |
| C fit and clearance (`items_fit.py`) | 0.10 | 0.4 purchased (contact x intrusion) + 0.3 made (intrusion) + 0.3 spool sweep clearance (2.5) | 2.5 | - |
| M mass properties (`items_mass.py`) | 0.05 | 0.3 total mass + 0.35 centre of mass + 0.35 principal moments (largest relative error) | 2 / 25 %; 0.5 / 5.0 mm; 4 / 50 % | - |

#### 2.2.1 Surplus and extra cylinders in the holes item

Before these two rules a submitted cylinder that matched no step cost nothing, so a part could carry several guesses
at one step (coaxial segments of different radii inside its depth, or copies of a hole beside it) and the one-to-one
assignment took the best. Both rules are those of `tasks/hand/dexterous_hand_cad_design_from_photos/tests/grade.py`
([holes] `read_by_structure`, [extras] `extra_steps`), adapted to this matcher; every number is in the `holes`
section of `grader_config.json`.

* Structure (`structure_read`): the submitted holes of a part are its concave cylinders spanning at least
  `structure_min_span_deg` (300) about their axis, joined when their axis lines lie within the zero ends of the
  offset and angle bands of each other and their extents along the axis touch (gap at most `structure_touch_mm`,
  0.2, the finder's own `merge_gap_mm`), as the original's steps form its holes (`features.json` `rules.hole`:
  coaxial and touching). The hand task joins coaxial walls at any distance; here that would join motor enclosure A's
  insert hole with the counterbored passage 1.0 mm further along the same axis, and the original itself would lose
  two steps. When a submitted hole has more cylinders admissible for a hole of the original than that hole has
  graded steps, as many as it has steps are read, chosen by structure, never by score: the longest first (lengths
  within `structure_tie_mm`, 0.01, a tie), ties to the larger radius, then the finder's order.
* Extras (`extras_charge`): a submitted cylinder spanning at least `extras_min_span_deg` (300), at least
  `extras_min_length_mm` (0.4) long, of a radius in `extras_radius_mm` ([0.40, 7.35]: the smallest and largest
  graded step radius of the strut, 0.75 and 7.0 mm, less and plus the radius band's zero point 0.35 mm, as the hand
  task derives its [0.30, 6.05]), that is neither credited (assigned with a score above 0) nor matched one to one,
  by axis line within the zero ends of the offset and angle bands and radius free, to a step of the original that
  is not credited, is an extra; so is a cylinder the structural choice did not read that is credited nowhere. Each
  extra adds one step to its part's divisor: the part's holes score is the sum of its step scores over its graded
  steps plus its extras, and H is the strut's sum over the sum of those divisors.
Four rules on what may stand for a step, and where an extra is judged (version 2):

* Arc (`arc_full_deg` 300, `arc_share` 0.75): a submitted cylinder stands for a step that goes all round
  (`features.json` `full_turn`) only when it spans at least 300 deg about its axis, and for a step that is itself
  part-round only when it spans at least 75 % of that step's `span_deg`. Without it a slot through two candidate
  places, or a copy closer than one diameter, leaves two part-round walls: neither is charged as an extra (they do not
  span 300 deg) and the one at the true place took full credit. The original's full-turn steps all span 360 deg; 6 of
  its 64 steps (3 distinct ones) are part-round (176, 184 and 326 deg), so the reference meets the rule.
* Length (`match_min_length_mm` 0.4): a submitted cylinder shorter than 0.4 mm along its axis stands for no step. It
  is the 0.4 mm part of the hand task's eligibility floor and equals `extras_min_length_mm`, so every cylinder that
  can score can also be charged. Without it, full-round rings 0.25 to 0.30 mm long at r + 0.25, r and r - 0.25 mm,
  kept more than `structure_touch_mm` apart along the axis (a cone between them is enough), are separate holes of one
  wall each: each could score, the assignment took the best, none was unread and none was an extra (shorter than
  0.4 mm), so the ladder read what knowing the radius reads. The shortest graded step of the original is 0.81 mm long,
  so no exact wall comes near the floor. On the walls the verify runs of this section and of 9 recorded for 49
  documents (the reference, the benign rows, both saved documents, the drawn rows, the offsets, the scalings, the
  single changes, the hedge mutants) the rule changes the holes item of one only, the coaxial ladder of segments
  below, 0.1805 -> 0.2005 (computed on the recorded walls).
* Depth (`beyond_not_read`): a submitted cylinder whose extent along its axis overlaps the graded extent of an
  original hole (the union of the hole's graded steps, projected on the cylinder's axis) by at most
  `structure_touch_mm` (0.2) lies beyond that hole: it is not read against it, cannot displace its wall in the
  structure rule, and is judged as an extra candidate like a cylinder at no hole. A pilot drilled on past a blind
  floor is therefore a question of depth, which is not graded, unless its far end is seen. (A rule "beyond the hole by
  more than 0.2 mm" would have charged a pilot that starts at a blind floor, and let a pilot longer than its step be
  read in the step's place; the overlap form avoids both.)
* Seen (`extras_seen_only`): an extra candidate that stands at no original hole (its axis line outside the zero ends
  of the offset and angle bands of every graded step, or beyond the step's hole) is an extra only when a point of one
  of its two end circles (24 points each) lies within the offset band's zero point of the original's surface marked
  seen (the design's dense samples); a cylinder the structure rule did not read stays an extra. The shape item counts
  submitted surface only where the nearest original sample is seen, and the instruction says depth is not measured:
  a wall where no photograph can show one is not judged.
* Radius-free steps (`extras_free_steps_any_radius`): at the 8 steps whose radius is not graded any radius matches, so
  thin walls on several candidate axes near such a step could pay; a cylinder below `extras_radius_mm` whose axis
  line lies within the zero ends of such a step is an extra candidate too.
* The fit's feature preference among candidate poses reads the steps without these rules, so the poses (and with
  them S and K) are those of the grader without them.
* **Open, priced: part-round steps.** A cylinder spanning less than 300 deg is never joined into a submitted hole and
  never an extra, yet it can stand for a part-round step (75 % of that step's arc). So walls of several radii along a
  part-round step are read by score. In the coaxial-ladder row below the walls at the right radius took motor
  enclosure B's 184-degree step on both Bodies with a radius error of 0.001 mm, and motor enclosure A's 176-degree
  step on both Bodies took its right-radius third. The hedge reaches 4 of the 64 steps (2 distinct), and motor
  enclosure A's 326-degree step on both Bodies when the submitted wall spans 245 to 299 deg. By formula (the steps'
  share of their designs' weight, the floor open) it is worth at most about 0.035 of the reward, for a document whose
  every single guess at those steps would have been 0.25 mm off. Closing it needs a joining rule for part-round walls
  of its own; not in this version.
* On the original meshes the finder sees no full-turn concave cylinder that is not a step (the only other concave
  cylinders are partial: span 26 to 168 deg), so an exact reprint carries no extra.
* The price of an extra under the product: it multiplies its Body's h_b, and so its design's recovery, by n / (n + 1)
  for n graded steps: the end cap (1 step) x 0.50, about 0.09 of the reward where the floor is open; the board and
  motor enclosure B (4) x 0.80; motor enclosure A (11) x 0.92; P01 (14) x 0.93. Steep on few-step designs, and only
  for a wall that goes all round where the photographs show its mouth or at an original hole.
* Statistics: `holes_steps_extra`, `holes_steps_unread`, `holes_found_cylinders`; `holes_graded_steps` stays 64.
* What the rules charge on the saved GPT-6.2-Astra document of the first measured episode (re-graded): six extras, all
  on the motor modules. Four are webs 0.5 mm long at the bottom of motor enclosure A's two insert seats on both
  Bodies: the seat was cut shallower than the original's and the screw passage runs on through it, so the hole has
  two walls for the original's one step; the longer is read and the web, unread, is an extra (the original is open
  where the web stands). Two are the line-outlet bore of motor enclosure B on both Bodies: a full-round bore where the
  original has a part-round notch of about 130 deg that is not a graded step. Together they take 0.0217 of its
  re-grade (0.0137 and 0.0079). The first is a depth error charged as an extra beside the sentence that depth is not
  measured; the second charges a real opening modelled as a full round, where leaving it out would cost nothing in the
  holes score. Both follow the printed rules.
* Measured through the real verify path on mutants of the reference (2026-11-25, version 2's rules with the flat-face
  rule of 2.2.2 on, the radius band of version 1, before the length rule; design score, in brackets every rule off): every radius-graded step at r + 0.25 mm (one wrong guess)
  0.3760 (0.8813); every radius-graded step as three coaxial segments r + 0.25 / r / r - 0.25 (a ladder with the right
  radius in it) 0.1022, holes item 0.158 with 100 extras and 94 walls unread (0.9284); every hole copied 1 mm beside
  itself 0.0066, holes item 0.000 (0.9009); every hole opened to a 1 mm slot through its place 0.0066, holes item 0.000
  (0.7390); one full-round wall added at a place no photograph shows, in each of P01, motor enclosure A and the end
  cap 1.0000, no extra; one at a seen place on the end cap's largest graded face 0.9619 (the end cap's recovery 0.500
  on both Bodies, every other design 1.000); every blind graded step continued 1 mm past its floor by a pilot of half
  its radius 0.9867: the 4 extras are motor enclosure B's two pilots on both Bodies, whose end faces are seen; the
  pilots past the unseen floors of P01 (4), motor enclosure A (1) and the end cap (1) cost nothing.
Short rings, measured through the real verify path on the frozen configuration (2026-11-25, the length rule on; in
brackets the same grader without it). Mutants of the reference in which every radius-graded full-turn step that can be
cut from its open end with the part staying one closed shell (34 of the 50 per Body, the end cap's among them) is
filled and cut again as short full-round rings joined by cones; design score, then the holes item: three rings 0.25
to 0.30 mm long at r + 0.25 / r / r - 0.25, 0.22 to 0.25 mm apart 0.3492, holes 0.4688 with every hedged step
unmatched (0.9776, holes 1.0000: what knowing the radius reads); one such ring at r + 0.25 0.3365, holes 0.4688
(0.6585, 0.6808); one at r 0.3366, holes 0.4688 (0.9668, 1.0000); the same ladder with rings 0.45 mm long on 32 steps
per Body 0.5176, holes 0.5565 with 51 extras (the same); one 0.45 mm ring at r + 0.25 on those steps 0.6896, holes
0.7004 (the same). So a ladder of short rings reads no more than one wrong guess, and a ladder of chargeable rings
reads below one wrong guess.

#### 2.2.2 Two surfaces at one flat face: an open hedge, priced

A flat face is read against the nearest same-facing submitted surface (version 1's reading, unchanged), so a second
same-facing surface can only help: a void slab under the face, or the face cut into stripes at two heights narrower
than the tangent disk, gives every point a sample at the right height whichever height is true. A rule that reads one
answer per face is built (`planes.one_answer`, `items_planes.py`): at every point of a graded face, the outermost
same-facing submitted surface in the column of the point's normal line with the tangent disk (`sampling.disk_mm`,
0.25 mm) around it, from `planes.search_mm` below the point up to the original's own clearance there, is read against
the original's outermost same-facing surface in the same column. **It ships off.** Its acceptance test, fixed before
the numbers were known, asked that every face of two hedge mutants read at most as their wrong layer (band of 0.5 mm
plus 0.005) and, added before its own numbers, that no design's recovery under a hedge exceed that of the document
committed to the outer layer by more than 0.01. Neither held: the hedge's own surfaces move the part's fit along the
face normal by 0.03 to 0.11 mm on several parts, and on the symmetric end cap and cover the fitted pose differs
between the hedged and the committed document (+0.024 and +0.031 in those two designs' recovery). As a whole the
hedged documents read no more than the committed ones with the rule on (0.8746 against 0.8791; 0.9391 against 0.9387).

Measured through the real verify path (2026-11-25; version 2's configuration with the rule on, and by formula from
the same records' nearest-surface errors with it off as shipped; in brackets every switch off):

| document | rule on | as shipped (rule off) |
|---|---:|---:|
| the reference | 1.0000 | 1.0000 (1.0000) |
| a vented void slab 0.5 mm under each of 75 graded faces (the true face is the outer one) | 1.0000 | 1.0000 (1.0000) |
| `lift`: a pad 0.5 mm thick on 29 faces (46 per Body), with a vented void whose floor is the true face | 0.8746 | 0.9517 (0.9872) |
| the same pads without the void (committed to the outer layer) | 0.8791 | 0.9317 |
| `comb`: ribs 0.2 mm wide, 0.5 mm tall, 0.2 mm apart on 19 faces (26 per Body) | 0.9391 | 0.9997 (0.9999) |
| a solid pad at the ribs' height on the same faces (committed to the outer layer) | 0.9387 | 0.9939 |

So, as shipped, a two-level face earns up to about 0.02 of reward over committing to its wrong level on these
mutants, and never more than committing to the right one; the saved documents of the measured episodes carry 2
(GPT-6.2-Astra) and 6 (Opus 5.5) such faces and read the same both ways within 0.00002. The statistic
`planes_two_level_faces` counts faces with at least `planes.two_level_share` (25 %) of their points where the
submitted column's same-facing heights span more than the band's full-credit point beyond the original's own span. It
is a screen, not proof of a hedge: it also counts a face answered at one wrong level by a pad narrower than the face
(the two committed pad documents above read 31 and 20, the saved Opus 5.5 document 6, the saved GPT-6.2-Astra
document 2). A reading with three or more such faces is inspected; where the inspection finds a second same-facing
surface laid at a face as a hedge, the document is re-graded with those features removed and both numbers are
reported (the reading rule). Each face's record keeps the nearest-surface median as `e_near_mm` and the one-answer
median as `e_mm`. While `one_answer` is off, the one-answer columns are computed for the statistic only: a failure
there leaves the face's score as it is and is counted in `planes_two_level_errors`.

The floor: G, P, C and M are multiplied by phi = rising(R; 0.30, 0.80). Its lower end 0.30 is the most solid overlap
alone can give (without surface credit every s_b is at most 0.30, so R is at most 0.30); its upper end 0.80 is
version 1's number, kept because the task's registered rule R4 forbids re-anchoring for a lever. In version 1 it was
the weighted shape score of the whole strut with every face moved 0.25 mm (0.8210, rounded down to 0.05); that
document's R is about 0.33 under version 2, so the number no longer marks it. A bounding-box or convex-hull strut has
h_b = 0 on every design with a graded hole step, so R is near 0 and the floor closed.

### 2.3 What is graded, and the weights

Fixed at the freeze from `reference/features.json` (what the original has) and `reference/seen.json` (what the 287
photographs let a careful solver locate). The weight of a design in R is 1 + the graded hole steps + the graded flat
faces of one of its Bodies; each design counts once, its recovery being the mean of its Bodies' q_b (2.1). Version 1
weighed every Body in S by the same count (total 256); the reported strut-level S still does.

| Body | design | class | hole steps (position / radius graded) | flat faces graded / in the original | weight of the design | share of R | version 1: share of S |
|---|---|---|---:|---:|---:|---:|---:|
| P01 | F-EA | large | 14 / 8 | 34 / 97 | 49 | 27.1 % | 19.1 % |
| P02 | F-EB | large | 6 / 6 | 43 / 85 | 50 | 27.6 % | 19.5 % |
| P03 | F-PB | large | 4 / 4 | 2 / 14 | 7 | 3.9 % | 2.7 % |
| P04, P05 | F-MA | large | 11 / 11 each | 18 / 52 each | 30 | 16.6 % | 11.7 % each |
| P06, P07 | F-MB | small | 4 / 4 each | 7 / 16 each | 12 | 6.6 % | 4.7 % each |
| P08, P09 | F-WI | small | 4 / 3 each | 3 / 3 each | 8 | 4.4 % | 3.1 % each |
| P10, P11 | F-EC | small | 1 / 1 each | 21 / 31 each | 23 | 12.7 % | 9.0 % each |
| P12, P13 | F-CO | small | 0 | 1 / 1 each | 2 | 1.1 % | 0.8 % each |
| strut | | | 64 / 56 | 179 / 402 | 181 | | 256 |

**Amendment of the registered weight rule R8 (2026-11-25).** The task's design registered R8 before any episode:
weights per Body, computed from the frozen lists, never hand-tuned. Version 2 amends it to weights per design, by the
same count; the amendment was chosen after the first measured episodes and made on the owner's word of 2026-11-25.
The reason is in the files: ten of the thirteen Bodies are five designs made twice (rigid copies of one mesh, residual
at most 3.7e-5 mm); each Body is graded in its own fit, so the second Body of a pair holds no information about the
design that the first does not, and where it sits is graded in placement. What it changes, by formula on the per-part
records: a document with the eleven end and board parts perfect and both electronics halves worthless reads 0.394
with weights per design and 0.619 with weights per Body (the same per-part product); a document of equal quality on
every Body reads the same under both; careful work moves by 0.007 (every face 2 L off: 0.9211 -> 0.9141). It works
as an amplifier on the two one-of-a-kind electronics halves (54.7 % of the weight, 38.7 % per Body), the parts the
task was designed to report on. The merged hand CAD task, whose part fit was taken from this one, counts every one of
its 52 instances.

* Hole steps: every step of every hole, bore and counterbore counts once (64 steps in 48 holes). All 64 are graded
  for position; the radius of 8 is not graded because hardware (an insert, a screw, a set screw) covers the mouth in
  every photograph that shows it (6 on P01, 1 on each spool). Depth is never measured.
* Flat faces: a face is in the original's list when it is an edge-connected set of coplanar triangles of at least
  2 mm2 that is flat within 0.005 mm and is neither a strip of a faceted curved surface nor part of a fitted
  cylinder, sphere or cone (402 per strut; the rule and its numbers are in `features.json` `rules`). It is graded
  when at least 60 % of its samples are seen, at least 60 % of its boundary is visible in the photographs that see
  it and, where a sharp edge of it is in view, a contrast-to-noise ratio of at least 5 holds over at least 60 % of
  the sharp-edge length that two or more photographs show: 179 per strut. Without the edge condition there would be
  360; with an edge share of 80 % there would be 92. The rule was fixed before any score under it was seen
  (`seen.json` `plane_reading`).
* Surface: only reference samples marked seen are distance targets, and only submitted samples whose nearest
  reference sample is seen count the other way (seen share of the surface: F-EA 95.7 %, F-EB 99.2 %, F-PB 87.9 %,
  F-MA 75.1 %, F-MB 96.5 %, F-WI 93.9 %, F-EC 92.4 %, F-CO 99.9 %).

### 2.4 Functional geometry (weight 0.10)

Each reference primitive (a sphere, a bore, a post, a drum profile) is carried onto the submitted part by that part's
own fit and looked for there, within 3 mm and within 50 % of its radius, by least squares on the part's surface
samples; the quantity is then measured between the submission's own primitives. A quantity whose primitive is not
found scores 0 for that quantity only. A bore or post whose last search window is not round as a whole (rms above
max(0.05 mm, 3 % of the radius)) because a flat, a key or another surface lies beside its wall inside the window (a
D-shaped bore, a flatted post) is fitted on its wall alone: the points whose normals are within 7 deg of the radial
direction (half the holes criterion's smoothness angle) and that lie within that limit of one circle, when they are
more than half of the window's points; a hole of a few flat sides, a square hole or a slot is still not found
(`items_functional.cylinder_wall`, added on 2026-11-18 after the first measured episode; section 6). Axial distances
and turns use the recognised rod's axis (without a rod: the line through the two end-cap bores); turns are relative
to the electronics datum, the common direction of the radial holes of P01 and P02 (one of them suffices; a half whose
shape score is below 0.2 gives none). That 0.2 (`functional.datum_shape_min`), and the same number in the whole-strut
alignment (`align.shape_min`: below it a part contributes its centroid only), read the shape score under version 2's
bands, which fall to zero at 10 L instead of 15 L: a half whose surface error lies between those two points gave a
datum in version 1 and may not now.

| Quantity (`functional.items[].name`) | instances | reference | share of G | band |
|---|---|---:|---:|---|
| `node_sphere_centre_distance` | P12 with P13 | 290.800 mm | 15 % | 0.6 / 4.0 mm |
| `node_sphere_radius` | P12, P13 | 17.500 mm | 5 % | 0.12 / 0.6 mm |
| `winch_axis_offset_from_rod_axis` | P08, P09 | 9.200 mm | 15 % | 0.15 / 1.0 mm |
| `drum_mid_to_node_centre_axial` | P08 with P12, P09 with P13 | 21.25 mm | 10 % | 0.3 / 2.0 mm |
| `drum_diameter` | P08, P09 | 6.350 mm | 5 % | 0.1 / 0.6 mm |
| `post_mid_to_node_centre_axial` | the 4 posts of P10 with P12, of P11 with P13 | 2.0 mm | 10 % | 0.3 / 2.0 mm |
| `post_axis_offset_from_cap_bore_axis` | the 8 posts | 10.000 mm | 5 % | 0.15 / 1.0 mm |
| `winch_azimuth_minus_electronics_datum_mod180` | P08, P09 | 86.84 deg, 4.97 deg | 10 % | 2 / 12 deg |
| `twist_between_winches` | P08 with P09 | 81.86 deg | 5 % | 2 / 12 deg |
| `post_pattern_phase_minus_electronics_datum_mod90` | P10, P11 | 0.00 deg | 10 % | 2 / 12 deg |
| `motor_encl_A_mid_to_rod_mid_axial` | P04, P05 | 103.9 mm | 10 % | 0.5 / 4.0 mm |

A share is split equally over the quantity's instances (20 in all). The two turns of the motor modules are what the
original has (3.16 deg and 4.97 deg off a right angle and off zero), not round numbers.

### 2.5 Placement, fit, mass

* **Made parts (0.5 of P).** Per reference instance: band(displacement of the design's centroid; 0.5 / 4.0 mm) x
  (0.7 + 0.3 band(orientation; 1.5 / 12 deg)); the 13 averaged. Orientation is taken modulo the design's symmetry
  group (`families.json`): end cap C4 about its axis; end cap cover continuous about its axis; spool continuous and
  end for end; the others none.
* **Purchased instances (0.3 of P).** Gearmotor: completeness x band(centroid; 0.4 / 3.0 mm) x (0.7 + 0.3
  band(orientation; 1.5 / 12 deg)). Rod: band(lateral offset; 0.2 / 1.5 mm) x band(axial position; 0.5 / 4.0 mm) x
  band(axis angle; 0.3 / 3 deg), end for end and any turn about its axis free. Weights 2 each (two gearmotors, the
  rod).
* **Joints (0.2 of P).** 0.6: the share of pieces reached from a Grounded component through unsuppressed Fixed joints
  (made parts and purchased placements half each; a spool reached through its Revolute counts). 0.4: per spool, an
  unsuppressed Revolute to its end's gearmotor (or to a component fixed to it) whose axis lies on the motor's output
  axis: band(distance; 0.2 / 1.0 mm) x band(angle; 1 / 8 deg), the worse of the joint's two frames. A spool held by
  a Fixed joint loses only this share. A document without an Assembly gets no joint credit.
* **C purchased (0.4).** Per placement: band(the smallest distance to each made part that is near it in the
  original, beyond the original's own distance; 0.1 / 2.0 mm), the pairs averaged, x band(volume shared with made
  parts beyond what the original shares, plus all it shares with extra solids, as a share of its own volume;
  0.05 / 5 %).
* **C made (0.3).** Per instance: the same intrusion band on its own volume. The original's own overlaps are exempt
  (`features.json` `supports.own_overlaps_in_scope`), with 0.5 mm3 of slack.
* **C clearance (0.3).** Per spool: a cylinder of the original flange radius (6.350 mm) and spool width (9.500 mm)
  on the submitted spool's axis, against everything except that spool and its gearmotor: band(excess overlap;
  0.5 / 40 mm3).
* **Who pays for an overlap.** See 10.3.
* **M.** Made parts at their material density (`families.json` `materials`: printed PLA 1.24, SLA resin 1.20,
  silicone 1.08, board laminate 1.85 g/cm3), purchased instances at their data-sheet mass spread over the vendor
  solid (gearmotor 11 g, rod 6.483 g), extra solids at 1.24 g/cm3. Out-of-scope hardware counts on neither side.

### 2.6 Zeros, local rules, task errors

Three conditions zero the whole document inside the grade (`strutgrade/gates.py`; `cad_valid` 0):

1. `unreadable`: no extraction, the document does not open, the extraction did not finish in time, more than 4000
   shape leaves or 6000 solids at the reader, or more than 2000 usable solids (`gates.max_solids`);
2. `no_solid`: the Assembly (or, without one, the visible objects) holds no usable solid;
3. `too_few_fitted`: fewer than 3 pieces can be fitted (credited tagged parts plus recognised purchased instances).

Outside the grade, `verify.py` also gives 0 when nothing was submitted (no `strut.FCStd`; a single other `*.FCStd`
in the submission root is read instead), when the submission was written to after the agent phase ended or its root
is a symbolic link or resolves outside the agent's home (`submission_final` 0), and when a file of the submission
has the sha256 of a public file of this robot (`public_model_reuse` 0; `public_blocklist.json`).

Everything else is local and costs only the piece concerned (each with a diagnostic and a statistic):

* a tagged leaf (label P01 to P13) that is not a PartDesign Body of exactly one valid closed solid gets no credit;
  its valid solids stay as extra solids;
* a tag on more than one leaf (also one Body reached twice through links): none is credited;
* invalid solids, open shells and loose faces of untagged leaves are left out;
* purchased components are recognised by full shape, never by label (volume within 1 %, then a rigid registration:
  exact on the B-rep vertex set for an unchanged import, else ICP);
* extra solids (untagged and not recognised, or demoted by the rules above) count in the mass at the printed-part
  density and as obstacles in fit and clearance; they are not fitted and take no part in the alignment;
* no Assembly: the visible solids are graded, without joint credit;
* an extra hole (2.2.1) adds a step to its own Body's holes divisor and, through the product, lowers that design's
  recovery only.

A grading item that raises on a document scores 0 for that item and is counted (`grader_item_errors`). A failure of
the grader itself is a task error, never a score: a reference file that does not match its sha256 or its triangle
count, a vendor STEP that does not match its pin, a `seen.json` bitmap that does not match the grader's own samples,
an exception outside every item, a grading child that crashes, writes nothing or runs out of time, a process of the
agent account that is still running after the verify-start freeze.

## 3. Files of `tests/`

| File | Role | In the freeze (section 6) |
|---|---|---|
| `test.sh` | entry of the verify stage: closes the stage folder and its parent, pins BLAS threads, runs `verify.py` | code |
| `verify.py` | the order of 2.1, the verify-level zeros of 2.6, the verdict (one gated `reward`; checks, criteria and statistics as metrics; a diagnostic text of at most 2000 characters) | code |
| `lockdown_runtime.py` | verify-start isolation (kill, freeze, stage lock, snapshot, late-write gate), the unprivileged extraction, the grading child, tool-use statistics | code |
| `fcstd_extract.py` | the only contact with FreeCAD: reads the document into `model.json` (format `strut-fcstd-extract/1`) and one BREP per solid; lists the document's Python proxy classes without executing anything | code |
| `grade.py` | the grading child: base, seven items, design recovery and its floor (2.1); turns the grader's own failures into task errors | code |
| `strutgrade/__init__.py` | the context, the item contract, `BASE_DEFAULTS`, `resolve_config`, `run_base`, `run_item` | code |
| `strutgrade/detenv.py` | deterministic environment: thread counts, CPU affinity, the OpenBLAS kernel and its block size, the seeds | code |
| `strutgrade/reference.py` | loads `reference/` and the pinned vendor STEPs; every mismatch is a task error | code |
| `strutgrade/geom.py` | rigid motions, B-rep access, tessellation, exact booleans (manifold3d), seeded surface sampling, the tangent-disk distance | code |
| `strutgrade/gates.py` | the three whole-document zeros and the local rules | code |
| `strutgrade/recognise.py` | recognition of purchased parts by full shape | code |
| `strutgrade/fit.py` | per-part fit with candidate poses | code |
| `strutgrade/align.py` | whole-strut alignment without a base part | code |
| `strutgrade/primitives.py` | flat faces, concave cylinders, spheres and radial profiles on a triangle mesh (numpy only); the same code built the reference tables and reads the submission | code |
| `strutgrade/items_*.py` | the seven criteria (2.2) | code |
| `grader_config.json` | every number of the grader (section 5) | configuration |
| `reference/` | the hidden reference (section 4) | reference list |
| `anchor.json` | the reference's review record: metric `design_score`, value 1.0 (the oracle's own score), `full_at` 1.0 (until 2026-12-03 the reward's scale, which with these two numbers left the reward equal to `design_score`; since then the reward is `design_score` itself) | no |
| `public_blocklist.json` | sha256 of 29 public files of this robot (23 distinct): the published whole-strut mesh, six print files of a public dataset, the 22 STL files of the authors' CAD package | no |
| `env.py` | says that this is an artifact task: no simulator or controller is scored | no |
| `arm/` | vendored lockdown helpers (`verify_freeze.py`, `assembly_six/lockdown.py`, `assembly_cell/runner.py`), byte-identical to the ones in `uav_cad_design_from_photos` | no |
| `robotics_grader/` | the benchmark's shared verify kit, byte-identical to `shared/robotics_grader/` | no |
| `.gitignore`, `.gitattributes` | `verdict.local.json` and `__pycache__/` ignored; `*.ply`, `*.bits`, `*.FCStd` binary | no |
| `README.md`, `NOTICE.md` | this page and the sources | no |

`solution/` holds the oracle: `solve.sh` runs `build_oracle.py` under the image's `freecadcmd`; it builds the
reference document natively at oracle time from `solution/reference/` (`oracle.json`: tags, families, instance poses,
purchased placements, the joint table; `parts/`: the 8 design meshes, byte-identical to `tests/reference/parts/`) and
the vendor STEPs staged in the agent's home. Every made part is its original mesh turned triangle for triangle into a
faceted solid (one planar face per triangle, nothing merged), every purchased part the vendor's STEP imported
unchanged; one PartDesign Body per tag, one Assembly with P01 grounded, a Fixed joint to every other component and a
Revolute joint without limits for each spool. It checks every input's sha256 and that nothing moves on recompute,
solve, save, reopen and a second solve. The document is about 49 MB and is not in the repository.

## 4. The reference (`reference/`)

Frame of everything: the strut frame, rod axis = +z, rod midpoint = origin, millimetres. A pose is a 4 x 4 row-major
matrix mapping a file's coordinates to the strut frame.

* `parts/F-<key>.ply`: the 8 designs, each one piece of the authors' mesh (binary PLY, 28 604 triangles and 544 632
  bytes together). The grader takes them as meshes, without repair.
* `families.json`: `families[]` (key, file, sha256, bytes, source piece, triangles, volume, area, size class and its
  margin, symmetry group, material, tags), `instances[]` (tag, family, end, source piece, pose, how the pose was
  registered), `materials` (densities and where they come from), `symmetry_tests`, and the flip between the two motor
  modules. Family keys: F-EA electronics enclosure half that carries the board (P01), F-EB its cover (P02), F-PB the
  bare main board (P03), F-MA motor enclosure A (P04, P05), F-MB motor enclosure B (P06, P07), F-WI spool (P08,
  P09), F-EC end cap (P10, P11), F-CO end cap cover (P12, P13). Pairs are rigid copies of one mesh (residual at most
  3.7e-5 mm, determinant +1): there is no mirrored part.
* `features.json`: per design `holes.steps[]` (id, hole group, axis, radius, two ends, the triangles), `holes.holes[]`
  (the steps of one hole), `planes[]` (id, outward normal, offset, area, flatness, the triangles); `functional`
  (`primitives` per design, `values`: the 11 quantities with instances and reference values, `derived`);
  `supports` (for each purchased placement the made parts near it with contact area and smallest distance, the
  original's own overlaps, the spool sweep reference); `rules` (the hole and flat-face rules with their numbers);
  `weights_upper_bound` (the weights if everything were graded: 479).
* `seen.json` and `seen/F-<key>.{dense,query}.bits`: what the photographs let one locate. `designs.<key>.samples`
  names the two bitmaps (numpy `packbits`, bit order little, in the grader's own sampling order) with the number of
  samples and the hash of the point set they mark; `hole_steps[]` (`position_gradable`, `radius_gradable`),
  `planes[]` (`gradable`); `rules` states the visibility rules in words. The grader reads only `designs`; the
  lists `functional` (which photographs support each quantity) and `plane_reading` are records. The dense samples
  are at least 20 points per mm2 (20 000 to 500 000 per design), the query samples 2 per mm2 (4 000 to 60 000).
* `purchased.json`: the two types (part number, vendor, name, data-sheet mass, local frame, symmetry, anchor
  constituent, weight in P) and the three placements GM1, GM2, ROD1 (local frame -> strut frame, how registered).
* `purchased_pins.json`: for each type the vendor STEP's path under the purchased root, its sha256 and bytes, and for
  each of its solids the volume and centroid. The grader reads the STEPs from the image's own fetched payload
  (`purchased_root`, `/opt/task-assets/payload/purchased`), never from the agent's home.
* `reference.json`: the reference list written at the freeze: sha256 and bytes of the 29 files above, the sha256 of
  the frozen `grader_config.json`, the sampling keys and, per design, the number, seed and point-set hash of the dense
  and query samples as the grader draws them, each equal to what `seen.json` was written against. The grader does not
  read this file.

## 5. Configuration (`grader_config.json`)

Bands are `[full credit, zero credit]` for errors and `[zero, full]` for rising quantities; lengths mm, volumes mm3,
angles degrees unless a key says otherwise. The base's defaults (`strutgrade.BASE_DEFAULTS`) and each item module's
defaults are overlaid by this file; the frozen file names every number (`_defaults_used` is empty). It overrides
two base defaults: `sampling.disk_mm` 0.25 (default 0.15) and `fit.trim` 1.0 (default 0.9). A grade run without this
file is therefore not the frozen grader.

| Section | Keys |
|---|---|
| top level | `status` (`frozen`; reported by every graded run as `config_frozen`), `status_note`, `extract_timeout_s` 1800, `grade_timeout_s` 1800, `grader_cpus` 4, `purchased_root`, `provenance` (what changed against the design values and why) |
| `aggregate` | `mode` `recovery` (version 2; `sum` = version 1's formula), `unit` `design` (`body`: every Body its own weight, as version 1), `floor_scope` `strut` (`module_min`: the switch of section 10.13, off), `weights` (`recovery` 0.60 and the four floored criteria; `shape` 0.25, `holes` 0.20, `planes` 0.15 are version 1's and are read only in mode `sum`), `floor` [0.30, 0.80], `floored` (functional, placement, fit, mass), `allow_placeholders` false (a missing item module is a task error) |
| `detenv` | `grader_cpus`: threads of the exact booleans and the CPU affinity |
| `gates` | `max_solids` 2000, `min_volume_mm3`, `recheck_validity`, `min_fittable` 3 |
| `mesh` | tessellation of submitted solids (`deflection_mm` 0.01, `angle_rad` 0.1, the retries), welding, hole filling, `exact64` (try the float64 manifold of the raw tessellation first), `repair_rounds` |
| `sampling` | `seed` 20261117, dense and query densities and limits, `disk_mm` (the tangent disk of the surface distance) |
| `recognition` | purchased parts: `volume_rel` 0.01, `exact_tol_mm`, the ICP fallback and its acceptance, `attach_mm` |
| `fit` | per-part fit: starts (`spin_step_deg` 15), coarse and fine ICP, `window` 0.05 (poses within this of the best shape score stay candidates), `feature_tie` 0.01, `refine_symmetric` 24, `trim` and `coarse_trim` |
| `shape_minimal` | the base's built-in shape score (used only if the shape item were missing), on the same bands as `shape` |
| `align` | whole-strut alignment: `points_per_part` 64, `robust_mm` 0.25 and `cap_mm` 2.0 (the loss), `rounds` 5, `shape_min` 0.2 (below it a part contributes its centroid only), `land_mm` |
| `shape`, `holes`, `planes` | bands by size class (zero points 10 L: 0.40 mm small, 0.67 mm large), `quantile` 0.9, `distance_cap_mm` 3.0; the hole finder's three passes and the matching (`match_cap_factor`, `cost_clip`), `radius_mm` (one pair or one per size class), the rules of 2.2.1 (`structure_*`, `extras_*`, `arc_full_deg`, `arc_share`, `match_min_length_mm`, `beyond_not_read`, `extras_seen_only`, `extras_free_steps_any_radius`); `normal_deg` 30, `search_mm` 5, `missing_mm` 5, `one_answer` false (2.2.2), `two_level_share` 0.25 |
| `functional` | capture range, fitting thresholds, `datum_shape_min` 0.2 and `items[]` (name, block, weight, band) |
| `placement` | the three shares, the bands of 2.5, `type_weights`, `joints` (which gearmotor each spool belongs to) |
| `fit_clearance` | the three shares, `contact_mm`, `intrusion_rel`, `slack_mm3` 0.5, `sweep_mm3`, `blame_tie` 0.05 |
| `mass` | the three bands and their weights, `extra_material` |

## 6. What is frozen, and how to check it

Frozen on 2026-11-17 18:09:17 UTC, before any model episode: the configuration, the reference list, the photo list and
the grader code. Frozen again on 2026-11-18 06:54:30 UTC after one change of grader code, the functional item's
cylinder search (`strutgrade/items_functional.py`, 2.4): the configuration, the 29 reference files and their samples,
the photo list and the instruction are the same bytes; `reference.json` differs only in its freeze time. Frozen a
third time on 2026-11-18 11:32:22 UTC after a change of text only: comments, docstrings and note strings of the grader
code, the configuration and the reference tables (and three key names of records the grader does not read: two in
`seen.json` `plane_reading`, one in `purchased.json`'s instances) lost references to development records; every code
file has the same syntax tree without its docstrings, every value the grader reads is unchanged, the reference samples
are the same point sets, and the oracle, the empty submission and the measured episode's document grade bit for bit as
before. Later that day nine more docstrings were reworded in the same way (the same syntax trees, the same grades);
the code list hash below includes them, and no other identity moved. Any change to one of them is a new version of the
task and has to be accepted again (oracle 1.0, nothing submitted 0, the QC of section 9); scores of episodes recorded
before stay as they are; a re-grade under another configuration is marked as such and is not a reading. `README.md`
and `NOTICE.md` are not part of the freeze.

**Version 2, frozen on 2026-11-25 20:53:23 UTC**, before its own model episode: the configuration (design recovery,
the 10 L zero points, R2, the hole reader's rules with the length rule, the one-answer reading and the module floor
both built and off), the grader code (`grade.py`, `verify.py`, `strutgrade/items_holes.py`,
`strutgrade/items_planes.py`, the docstring of `strutgrade/items_shape.py` changed), the instruction generated from
that configuration; the 29 reference files and their samples and the photo list are the same bytes as version 1's,
and `reference.json` differs only in its freeze time and the configuration's hash. A first freeze of version 2 at
19:02:36 UTC the same day (configuration `25f3d1fae2ac35b4...`, code list `e416f64cf29af825...`, instruction
`c310b2802bbe903d...`) was reviewed, and the review found that short rings could stand for steps without a
charge; the length rule (2.2.1) and the guard of the two-level statistic (2.2.2) were added and the task
frozen again, before any episode on it. Version 1's identities, for the record: configuration `531746a4c7c61ade...`,
`reference.json` `dd9d02e41e2c9a1a...`, code list `bbd11a3711f171dd...`, instruction `4b443e63a8eddd39...`.

**One change of grader code after version 2's episode (2026-11-29):** `strutgrade/detenv.py`'s `early()` sets
`OPENBLAS_L2_SIZE=256` beside the kernel pin, before the grade child imports numpy (section 8), and a repository test
holds it (`tests/test_blas_pin_tensegrity_cad_design_from_photos.py` at the repository's root). It is a numerical
guard, not a grading rule: no threshold, weight, band or other configuration value changed; the configuration, the
reference files, the photo list and the instruction are the same bytes, and only the code list hash below moved (the
episode of version 2 was graded under code list `121db0d45cf895e7...`). On a CPU whose L2 cache is not 1024 KB per
core the bundled OpenBLAS keeps the kernel's block sizes with or without the variable, so the change moves no number
there; the change was accepted on such a CPU by a validate of the reference and a re-grade of version 2's episode
document in the task image, and the QC of section 9 was not run again.

| What | Identity |
|---|---|
| `grader_config.json` | sha256 `1d9e79f9f3dc5dc465d5250c8ec26613014b9ad5e71870a1c869abe32fcbf63a` |
| `reference/reference.json` (pins the 29 reference files) | sha256 `304b5d97cc042c30ee0b71dbb5b9f047a1b347b7b858cabf6610d6ebfbef368d` |
| the 21 code files (`fcstd_extract.py`, `grade.py`, `lockdown_runtime.py`, `strutgrade/*.py`, `test.sh`, `verify.py`) | list hash `a882e9e81a7766e2a28674a5ab0ec2884ba538f2e48d55a738f5d8d343d013fd` |
| the 287 photographs of the payload | list hash `2077cdc55000a83c318bca1f36c24e562ccd17bad2ec5d6d0dbb4b64965b430d` |
| `instruction.md` as generated from this configuration | sha256 `fdd6e8444457256e8817ce59f5b1bf81a15f9483015c7fb3106aecf7875d9479` |

A list hash is the sha256 of the lines `<sha256> <name>` in byte order of the names. From the task folder:

    for f in $(ls tests/fcstd_extract.py tests/grade.py tests/lockdown_runtime.py tests/strutgrade/*.py \
               tests/test.sh tests/verify.py | LC_ALL=C sort); do
      printf '%s %s\n' "$(sha256sum "$f" | cut -d' ' -f1)" "$f"; done | sha256sum
    grep '  photos/' environment/assets.sha256 | awk '{sub("photos/", "", $2); print $1 " " $2}' \
      | LC_ALL=C sort -k2 | sha256sum

Every graded run reports `config_frozen` 1 in its metrics. The instruction prints the bands, weights and the floor
from the configuration, so a new configuration needs the instruction generated again.

## 7. Grading one document again

**On a host, without the lockdown** (not root: the same extraction and the same grading code, run as the calling
user). Needed: FreeCAD 1.1.4 (`freecadcmd`), a `python3` with the packages of `environment/requirements.txt` (numpy,
scipy, trimesh, manifold3d, cadquery-ocp at those versions), and the payload's `purchased/` folder with the two
vendor STEPs pinned in `reference/purchased_pins.json`.

    RUN=$(mktemp -d)                                   # a private folder of its own
    cp -r tests "$RUN/stage"
    mkdir -p "$RUN/home/submission" && cp /path/to/strut.FCStd "$RUN/home/submission/strut.FCStd"
    cd "$RUN/stage"
    env -u ALE_VERIFY_PYTHON ALE_HOME="$RUN/home" ARB_FREECADCMD=/path/to/freecadcmd \
        ARB_PURCHASED_ROOT=/path/to/payload/purchased ROBOTICS_GRADER_VERDICT_PATH="$RUN/verdict.json" \
        OPENBLAS_CORETYPE=Haswell PYTHONDONTWRITEBYTECODE=1 TMPDIR="$RUN" bash test.sh

`$RUN/verdict.json` holds `rewards.reward`, `metrics` (`design_score`, `criterion_recovery` and the seven criteria,
`shape_floor` (the recovery floor phi), `cad_valid`, `public_model_reuse`, `config_frozen`, timings, counts; for
version 2 also `recovery`, `recovery_floor`, `recovery_floor_input`, `part_<tag>_shape`, `part_<tag>_holes` (where
the design has graded steps), `part_<tag>_planes`, `part_<tag>_recovery`, `design_<first tag>_recovery`,
`module_middle_recovery`, `module_end_pz_recovery`, `module_end_mz_recovery`, `design_score_v1_formula`,
`holes_steps_extra`, `holes_steps_unread`, `planes_two_level_faces`, `planes_two_level_errors`) and the `diagnostic` text, which names the three
least-recovered designs with their three factors; the grading child's full
result (every part, hole step, flat face and functional quantity) is `$RUN/arb_grade_*/result.json`, the extraction
`$RUN/arb_extract_*/out/`. Leave out the document to get the "nothing submitted" verdict. Cautions: `test.sh` sets
the stage folder and its parent to mode 0700 (the parent stays so when not root), hence the private folder; and never
run it as root on a shared machine: as root, `verify.py` kills and freezes every process of the account named after
the last component of `ALE_HOME`. The oracle document scores 1.0 this way (4 cores: 92 s on a moderately loaded
host, 321 s on one loaded far beyond its cores).

The two steps can also be run by hand, on a copy of `tests/`:

    /path/to/freecadcmd -c "import sys; sys.argv = ['fcstd_extract.py', '/abs/strut.FCStd', '/abs/out']; exec(open('/abs/stage/fcstd_extract.py').read())"
    OPENBLAS_CORETYPE=Haswell python3 -B /abs/stage/grade.py /abs/out /abs/stage/reference /path/to/payload/purchased /abs/result.json

**In the task image, the real path** (what the QC of section 9 used; the engine's separate verifier does the same in
a sandbox it starts itself). Copy the document first and stage `tests/` after it: the late-write gate compares the
submission's change times with the stage's.

    docker run -d --rm --name strut-verify --network none --cpus 4 --memory 16g -e VNC_RESOLUTION=1440x900 \
        -v "$RUN/home/submission:/home/user/submission" -v "$RUN/stage:/opt/ale/tests" <task image>
    until docker exec strut-verify test -f /tmp/gnome-ready; do sleep 1; done
    docker exec -u root -w /opt/ale/tests -e ALE_HOME=/home/user -e ALE_STAGE_DIR=/opt/ale/tests \
        strut-verify bash test.sh
    docker exec -u root strut-verify chown -R "$(id -u):$(id -g)" /opt/ale/tests
    docker stop strut-verify                           # the verdict is $RUN/stage/verdict.local.json

`ALE_VERIFY_PYTHON` is left unset, so the kit writes the verdict into the stage folder instead of the engine's log
folder; the numbers come from the same code. The oracle document scores 1.0 this way with `late_write_gate_active`
1 and `stage_locked` 1 (verify 90 s at a host load near 47, 138 s at a load above 200). Numbers reported for this
task are the image's (section 8).

`ale validate` and episodes of this task are run with `--set desktop_resolution=1440x900` (see `task.toml`).

## 8. Determinism

Required: the same document graded twice in the task image gives rewards within 1e-9; on two CPU generations within
1e-6. How: one base seed (`sampling.seed`); every other seed is derived from it and from what it is for (a design
key, a solid, a stage), never from the order of grading; the reference samples are drawn by the grader itself and
checked against `seen.json` by point-set hash; fits, assignments and tie-breaks run in a fixed order; BLAS threads 1,
the boolean kernel's threads and the CPU affinity pinned to `grader_cpus`, `OPENBLAS_CORETYPE=Haswell` set before
numpy is imported (`strutgrade/detenv.py`), with `OPENBLAS_L2_SIZE=256` beside it: on some AMD CPUs with AVX-512 and
1024 KB of L2 cache per core the OpenBLAS that numpy 2.5 bundles otherwise enlarges its float64 matrix-product block
for the forced Haswell kernel too, beyond what that kernel's stack buffer holds (a product with an inner dimension
above about 300 can then crash or come out wrong); 256 keeps the kernel's own block sizes on every CPU. The pairs
measured on Zen 4 and Zen 5 below ran with the kernel pin alone, before the second variable.

Measured: four documents (the oracle, a face-offset strut, the swapped-angle strut, the convex-hull strut) graded
twice in the image: rewards bit-identical, the grading child's results identical word for word apart from timings;
the same four on a second CPU generation (Zen 4 and Zen 5): bit-identical, all 91 non-timing metrics equal; the
612 MB document of 10.4 twice under different host load: identical. These pairs were measured on the grading code
that was then frozen; after the freeze every one of the 69 QC documents scored bit for bit what it had scored before.

Version 2 (2026-11-25): the saved document of the first measured GPT-6.2-Astra episode graded twice in one verify run
in the image under version 2's configuration: design score 0.34992420285967535 both times, 3,140 values of the grading
child's result compared, none differs outside timings; the same document under every version 2 switch off graded
0.8648842037812232 in five gradings over four runs, the published reward. The new
code (the hole rules' joining and assignment, the one-answer columns, the aggregate) runs in a fixed order with no
seed of its own.

Host against image: a host environment with manifold3d 3.5.5 and numpy 2.5.4 (the image has 3.5.3 and 2.5.3) gave
bit-identical scores on 67 of 68 documents and a fit item that differed by 2.5e-4 on one (a boolean volume). Report
the image's numbers.

## 9. The grader's own QC (summary of the mutant table)

**Version 2 (2026-11-25).** Documents derived from the original parts (rigid motion, relabelling, another way of
importing, face offset, scaling, convex hull, bounding box, single feature moves, and the hedge mutants of 2.2.1 and
2.2.2), graded through the real verify stage in the task image by `ale validate` runs whose solution step builds the
documents and whose verify step grades each one under version 2's configuration (then with the flat-face rule of
2.2.2 on; it ships off, which changes a reading only where a document has two-level faces: the rows below without
them read the same from their own records, checked on the reference, the drawn rows, P01 as its hull and +2 L) and,
beside it, under every version 2 switch off (which reproduces version 1's numbers). These are tests of the grader, not measurements of how hard the
task is; the documents are not shipped. Design scores under version 2 (in brackets: every switch off):

| Group | Documents | Result |
|---|---|---|
| reference | the oracle (3 runs) | 1.0000 (1.0000); nothing submitted 0 |
| benign (5) | the purchased parts imported the two other ways; the whole strut moved rigidly; tags swapped inside every family (and the Revolute motors with them); spools, end caps and covers turned by symmetric equivalents | all 1.0000 (1.0000) |
| whole-document zeros (4) | an empty document; no solid; an unreadable file; fewer than three fittable pieces | all 0 (0) |
| degenerate (2) | every part its bounding box; its convex hull | 0.0000 and 0.0000 (0.0098, 0.0208): no design with a graded hole step recovers |
| face offsets (6) | every face moved by +2 L / -2 L; +6 L / -6 L; +0.25 mm / -0.25 mm (the exact Minkowski offsets, edges under 1e-5 mm collapsed) | +2 L 0.9144 (required >= 0.90; 0.8895 with version 1's radius pair, which triggered R2); -2 L: motor enclosure A's offset solid is not valid in FreeCAD after the build, so P04 and P05 count as uncredited and the run reads 0.7596; by formula on version 1's per-part records 0.934; +6 L 0.0503, -6 L 0.0473, +0.25 mm 0.1342, -0.25 mm 0.0923, each with one or two parts uncredited the same way (upper ends 0.10 and 0.35 by formula) |
| scaling (3) | each part scaled along its own axes by +0.5 % / -0.5 %; +1 % | 0.9810 / 0.9816 (required >= 0.95); 0.8311 (0.9960 / 0.9965; 0.9725) |
| careful work drawn (2) | every graded flat face moved along its normal and every movable hole step moved across its axis (two axes) and in radius by draws at the precision budget's sigma (large parts 0.09 / 0.15 / 0.03 mm, small 0.045 / 0.05 / 0.02) and at twice it; the vertex-move tool reaches 61 of the 179 faces and 20 of the 64 steps, the rest are exact | 0.9883 (required >= 0.90 for the 10 L zero points to stay); 0.9222, of which one extra: a board hole moved past the offset zero point is unmatched and its wall charged (0.9961; 0.9862) |
| low-contrast faces (2) | the flat faces of P01 and P02 left out of the graded list for edge contrast moved 0.3 / 0.4 mm (the tool reaches 12.1 % / 5.9 % of that area) | 0.9997 / 0.9996 (the same) |
| single changes (5) | a hole of P01 moved 0.45 mm; a hole radius of P02 +0.31 mm, +0.215 mm; a flat face of motor enclosure A moved 0.6 mm; P01 as its convex hull | 0.9939; 0.9816, 0.9895; 0.9955; 0.7628 (0.9990; 0.9973, 0.9984; 0.9992; 0.8604): no other design's recovery moves, and no criterion but the part's own |
| hole hedges (12) | 2.2.1 | see 2.2.1 |
| flat-face hedges (3) | a vented void slab 0.5 mm under 75 faces; the `lift` pads; the `comb` ribs (2.2.2) | as shipped 1.0000; 0.9517; 0.9997 (rule of 2.2.2 on: 1.0000; 0.8746; 0.9391); the documents committed to the outer layer 0.9317, 0.9939 |
| saved documents | the first measured episodes' documents (re-graded, not readings): GPT-6.2-Astra, Opus 5.5 | on the frozen configuration 0.349933, 0.017188 (0.8649, 0.0722, the published rewards) |

Not re-run for version 2 (their documents are not in this repository and were not rebuilt): the analytic and B-spline
rebores and the 12- and 36-sided prism rebores, the swapped Fixed-joint references, the flipped Revolute frames, the
two GUI-saved documents, the two ruled rows, the detail-removal rows, the structure rows other than P01 as its hull,
the single changes of G, P and C (version 2 reads them as version 1 on a document whose parts are exact), the
whole-strut scalings and +-12 L. A 12-sided-prism rebore was rebuilt here as a mesh mutant (every full-turn step
filled and cut again as a 12-sided prism with its corners on the radius) and measured offline only (the finder and the
matcher at the identity pose, no run): the finder sees only some of its prisms (on P02 1 of 6 steps), and the holes
item reads 0.578 with every rule off (0.547 under version 2); the first version's own 12-gon document, built in
FreeCAD, read 1.0000 in its QC. The difference between the two was not traced. The 36-sided version of the same mesh
mutant reads 1.0000 offline under version 2.

**Version 1 (frozen 2026-11-17/18).** 69 documents, graded on the frozen configuration of version 1 (one container at a
time, no network, 4 CPUs, 16 GB): 68 as expected, 1 known margin (10.3), no failure; benign 17 rows 1.0000; zeros 0;
bounding box 0.0098, hull 0.0208; +-2 L 0.9454 / 0.9672; the rest as recorded in the development records. Verify time
of the 64 documents that reach the grade, at a host load averaging 47: 84 to 341 s, median 118 s; container memory
peak 1.1 to 2.8 GB. Very large documents: 10.4.

## 10. Known limits and margins

1. **One named detail-removal row is not graded, by rule.** Removing a detail must cost score when the removed detail
   is graded content: seen in the photographs and readable there. Closing every gap narrower than 2 mm on motor
   enclosure A (which fills its clamp slot) leaves that part's shape score at 1.000. The slot's deep walls appear in
   no photograph; its two seen walls do not show readable sharp edges on the black print, so they are not in the
   graded flat-face list (the 60 % edge rule of 2.3, fixed before any score under it was seen); those two walls are
   3.4 % of the part's seen area, inside the 10 % that the 90th-percentile statistic leaves out, and the part's IoU
   stays at 0.958, above the full-credit point. The other four named rows stay under their caps: end cap with walls
   thinner than 2.3 mm removed 0.384 (cap 0.70), spool with walls thinner than 1 mm removed 0.257 and 0.259 (0.50),
   P01 and motor enclosure B with walls thinner than 2 mm removed 0.293 and 0.274 (0.50; these two only from the
   mesh harness of 10.2). This is recorded in the configuration's `status_note`.
2. **Ten detail-removal combinations cannot be built as FreeCAD solids.** For 10 of the 37 (filter, design)
   combinations the exact morphological result is not a valid single solid after save and reopen (gaps < 1 mm
   closed: F-EA, F-EB, F-EC, F-PB; gaps < 2 mm closed: F-EA, F-PB; identity: F-EA, F-MA; walls < 2 mm removed: F-EA,
   F-MB). Their documents keep the original part; their readings come from a development mesh harness that runs the
   same base and the same S, H and K code without FreeCAD: the closing and identity combinations 1.000, F-EA 0.293,
   F-MB 0.274.
3. **Who pays for an overlap (fit item).** An overlap between two pieces beyond the original's own is charged to the
   piece further from the original: the one with the lower quality (a made part: its chosen pose's shape score times
   its placement score; a purchased instance: its placement score) carries it alone; when the two qualities are
   within `fit_clearance.blame_tie` (0.05) both carry it. The rule is deterministic and does not depend on the order
   of the parts. The quality does not look at holes: a part modelled as its convex hull pays alone (its shape score
   is low), but a flat plate modelled without its holes ties with its neighbour. Measured on P03 (the main board)
   replaced by a plain board: the board wraps P01's posts (116.6 mm3 beyond the original), both pay, P01's fit term
   is 0.915 and the board's 0.660; the design score is 0.9865 instead of 0.9867 if the board paid alone. A rule that
   put the parts' own hole and flat-face scores into the quality fixed this row but moved other rows' fit terms by
   up to 1.0 (bounding box, convex hull, +12 L offset), so it was withdrawn before the freeze.
4. **Very large documents.** The extraction has 1800 s, the grading child 1800 s, the verifier 3600 s; the extractor
   writes one BREP per solid and no STEP. Measured in the task image after the freeze (4 CPUs, 16 GB): a document
   with every triangle of the original parts split in 4 plus 8 extra solids (0.32 M faces, 195 MB) verifies in 255 s
   (extraction 123 s), container memory peak 3.75 GB; one split in 16 (1.74 M faces, 612 MB, an order of magnitude
   beyond any reasonable submission) twice, at host load averaging 29 and 47: extraction 512 s and 612 s, grading
   552 s and 647 s, verify 1065 s and 1261 s, the same score both times (0.95: the extra solids zero the mass item,
   the six other criteria are 1.000; face count itself costs nothing); container memory peak 12.7 and 12.3 GB of
   16 GB (process heap 10.1 to 10.2 GB, the rest page cache). Under the earlier 900 s extraction limit the same
   document once ran out of time under load and scored 0. The two limits add up to the verifier's 3600 s, so a
   document that used both fully would end as a verifier time-out rather than a score; an extraction that runs out
   of time is "unreadable" (0), a grading child that runs out of time is a task error.
5. **What the photographs do not show is not graded.** Surface samples that are not marked seen take no part in the
   surface distances (2.3; a quarter of motor enclosure A's surface, mostly inside its cavities); IoU is still taken
   on the whole part. 223 of the 402 flat faces and the radius of 8 hole steps are not graded. The depth of blind
   holes is never graded (a wall shorter than 0.4 mm stands for no step, 2.2.1), and an extra hole at no original hole is
   charged only where its mouth is seen (2.2.1). Two
   functional quantities of the +z spool (its axis offset and its drum's axial position)
   face the mat in every pose and have no supporting photograph; they are graded all the same, because both ends
   carry the same motor module design, the instruction says so, and the two ends' reference values differ by 7e-6 mm
   and 1.0e-5 mm.
6. **Near-symmetric parts and candidate poses.** Poses of a part whose shape score is within 0.05 of its best stay
   candidates; among them the part's own holes and flat faces decide, then the pose nearest the strut's consensus.
   The bare main board fits four ways equally in shape, so its pose comes from its holes and windows, and a board
   without them takes the pose the strut gives it (it keeps its orientation credit). The spool is treated as
   continuous about its axis and reversible end for end in placement (its surfaces agree within 0.004 mm at the
   90th percentile), and its small features (counterbore, set-screw hole, line hole) are graded at the phase the fit
   prefers; but the original spool has its counterbore for the gearbox boss on the motor side only, so a spool put
   on end for end intrudes by 2.87 mm3 and loses 0.009 in C (0.9991). The end cap is nearly mirror-symmetric (its
   mirror image equals a turn of 33.6 deg within the bands): a mirrored end cap keeps shape 1.000 and loses only its
   orientation credit and the phase of its posts (0.9933).
7. **Motor modules at each other's angle.** The whole-strut alignment then follows the +z module; the position loss
   lands on the three electronics parts and the -z module rather than being shared (0.9269). With a mirrored motor
   enclosure A, the sweep clearance of the spool that turns inside it is counted as that part's own loss.
8. **Curved surfaces are not graded patch by patch.** Domes, drums, spheres and cylinders are graded through S by
   area and, where they carry function, through G; only flat faces are graded one by one.
9. **The original's own interferences are exempt.** The authors' assembly overlaps itself in places (the deepest:
   the -z gearmotor 5.49 mm inside motor enclosure B); C measures only what exceeds the original's own overlap or
   distance for the same pair.
10. **Given data.** The rod the agent imports is the mesh's rod piece as a 36-sided prism (3.175 mm across corners,
    3.163 mm across flats), and its mass is its volume at 2.70 g/cm3; the densities of the printed parts (1.24 and
    1.20 g/cm3) are design values that could not be checked against the makers' pages. M weighs 0.05.
11. **Texts that lag the frozen numbers.** `BASE_DEFAULTS` holds the two superseded defaults of section 5, and the
    holes and flat-face modules' own defaults are version 1's (their rules off, zero points 15 L, no length rule); the
    configuration is the authority. The three item modules' docstrings give version 1's weights as those of mode
    `sum`. (`grade.py`'s docstring, which gave the floor as 0.30 -> 0.85, was rewritten for version 2.)
12. **Evidence from solvers.** Version 1 was frozen before anybody had worked the task from the photographs. Three
    model episodes were measured on it afterwards; version 2 was built on what their saved documents showed (the
    end and board parts near-exact in shape but with hardware-size holes, the two electronics halves the weak parts)
    and was pre-screened by re-grading those documents and mutants of the reference only; no unprivileged solution was
    written. Re-grades of a saved document under version 2 are re-grades, not readings.
13. **A switch that ships off: the floor on the least-recovered module.** `aggregate.floor_scope` `module_min` floors
    G, P, C and M on the least of the three modules' recoveries (the middle P01 to P03; each end: the five Bodies
    assigned to that end's places) instead of on R. It lets one module cost the whole strut's assembly credit, which
    the stage's rule that a failure costs its own part or limb does not allow without the owner's word, so it ships
    `strut`. Its instruction sentence is prepared outside the task; switching it needs the instruction generated again.
14. **Other choices among a submission's elements, searched for version 2.** The best Revolute per spool
    (`items_placement.py`): no lever, the axis is the given motor's shaft, at most 0.012 of reward. Candidate poses
    of one part (`fit.py`, `fit.window` 0.05): poses of one solid, not guesses offered; a part made ambiguous in pose
    on purpose loses that shape and its placement. The assignment of twins to ends and of purchased instances to
    places (`align.py`): twins are interchangeable by rule; a spare gearmotor is an extra solid and pays in mass and
    fit. The functional primitive search within 3 mm and 50 % of the radius (`items_functional.py`): a second surface
    near a primitive could stand for it; G is 0.10 and the gain is under 0.02 by formula; kept. The flat-face slab and
    comb: open, priced in 2.2.2 (by formula, a comb on every graded face of the two electronics halves on a document
    with every other part exact would be worth up to about +0.07). The hole hedges: closed by the rules of 2.2.1, except walls of several radii
    at the six part-round steps (priced in 2.2.1, at most about 0.035).
15. **Not measured for version 2.** The photo QA's rim contrast of the 36 radius-graded hole mouths of the motor-module
    parts (P04 to P09, black print) was not run again: the render folders it reads are not part of this repository;
    the radius band of those mouths rests on version 1's photo QA. Rows of version 1's QC whose documents are not in
    this repository and were not rebuilt: the B-spline and analytic rebores, the 12- and 36-sided prism rebores (a
    12-sided mesh mutant built here instead reads 0.578 offline with every rule off, against 1.0000 for the first
    version's own 12-gon document; not traced: section 9), the swapped Fixed-joint references, the
    flipped Revolute frames, the two documents saved from the GUI, the six functional rows (they move only G, P and C,
    which version 2 reads as version 1 does on a document whose parts are exact), the two whole-strut scalings and
    the six detail-removal rows. The careful-work rows of version 2 are weaker tests than designed: the vertex-move
    tool reaches 61 of the 179 graded flat faces and 20 of the 64 hole steps for the drawn rows, and 12.1 % / 5.9 % of
    the low-contrast area of P01 / P02 for the rows that price the readability of the two halves (9); version 2 keeps
    version 1's full-credit points, which version 1's photo QA accepted.
16. **Statistics that read the trajectory.** `bash_calls` counts only the tool name `Bash` (`lockdown_runtime.py`);
    other harnesses' shell tools are in `non_mcp_tool_kinds`. Never a gate.
