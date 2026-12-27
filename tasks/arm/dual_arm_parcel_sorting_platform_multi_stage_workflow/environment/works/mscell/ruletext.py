"""The text of the cell's assembly rule for the standard (the design review's rule on the cell's standard moves), as
data of the cell's package:

    from mscell.ruletext import rule_text, TABLES
    text = rule_text()            # one block, every number read from the cell's tables

The text is one block: it names no level of the review and no planning name. Each number in it is printed by a field
`{key}` of the template from one of the cell's three tables (`TABLES`: reach.REACH_LIMITS, benchplan.LIMITS,
kitdata.CELL_STANDARD), followed by the key's name in brackets, so that a reader can find it in the tables and a test
can check that every number of the text is the table's; the template holds no digit of its own. A key's unit follows
its name: `_m` printed in mm, `_mm` in mm, `_deg` in deg, `_m_s2` in m/s2, `_m_s` in m/s, `_kg` in kg, `_s` in s,
others as they are.
"""
import re

__all__ = ["rule_text", "TABLES", "TEMPLATE", "fields", "template_digits", "MARK", "UNNAMED", "RANGES", "write_block"]

# the cell's tables the text prints from: (the standard's name, module, attribute)
TABLES = (("grasp", "mscell.reach", "REACH_LIMITS"), ("bench", "mscell.benchplan", "LIMITS"), ("cell", "mscell.kitdata", "CELL_STANDARD"))
# words of a key's name that the text does not print: such a field prints its value only
UNNAMED = ("construct", "record")
# the keys whose list the text prints as its range (the least to the largest)
RANGES = ("depths_m", "width_preferred_m", "reach_annulus_m", "fixture_board_y_m")
# the one line before the block when it is written to a file (the design package reads the block after it)
MARK = "RULE TEXT"

TEMPLATE = (
    "The review judges one build of the robot in the release's own mate order, kinematic and static, and refuses a "
    "release when one of the conditions below fails; nothing else in the cell's judging refuses it. It is judged in this order: the kit's "
    "limits; per loose unit its rests on the bench, each judged by the grasp rule before it is dropped on the bench; then, "
    "unit by unit, a bench place for each; the "
    "whole bench settled once; then the jig build of every mate. A step that refuses ends the judging: the rests and the "
    "bench places name the first unit they refuse, the other steps every unit or mate they refuse; when it ends before the jig "
    "build, the refusal does not list the units left unjudged: a unit that it does not refuse has not passed, it was not "
    "judged to the end. "
    "THE KIT'S LIMITS. Per loose unit: its mass at most {unit_mass_max_kg}; at least one collision piece; "
    "in at least one of the rests tried (THE RESTS) a pair of opposite "
    "faces of its hull at most {grip_width_max_m} apart (a face is upright within {slab_side_deg}; the upright facets of the hull within "
    "{slab_face_deg} of it whose planes lie less than {slab_face_m} nearer to or farther from the point of the bench below the "
    "origin of the unit's frame belong to it; the opposite one faces away from it within {slab_opposite_deg}; the heights over "
    "which the two reach share at least {grip_slab_m}; how far apart they are is the width of the whole hull along the horizontal "
    "direction in which the face looks); per mate, its face at its design pose (the base unit in the fixture at its nominal place) at "
    "most {reach_shoulder_max_m} from the shoulder of the Panda of its side (the base axis, {panda_shoulder_z_m} up). A unit's side is the arm that its root body "
    "belongs to, else that of the mate that brings it; a unit of neither arm has no side. "
    "THE RESTS. The stable rests of the unit's hull on a plane with a likelihood of at least {min_probability} each, the "
    "likeliest {max_candidates} of them at most; when none of them has such a pair of faces, or there is none, the unit "
    "standing on its rim in a cradle is tried too, in at most {cradle_turns} turns. A "
    "rest lower than {riser_below_m} lies on a riser, and so does every cradle. The rests with such a pair come first (a low "
    "stable rest on a riser counts as one), and of either kind the likeliest first. A rest passes when the grasp rule passes for it and, dropped "
    "alone at a fixed free spot of the bench from {drop_gap_m} above the bench (above the riser's height when it lies on one), "
    "it settles within {settle_mm} and {settle_deg} of "
    "where it was put ({settle_riser_mm} and {settle_riser_deg} on a riser) in {settle_s} and then stays: in half that time again it "
    "moves less than {stay_mm} and turns less than {stay_deg} more, and it ends slower than {stay_speed_m_s} (all measured at the "
    "origin of the unit's frame); the first rest that passes is the unit's. The riser of a drop: its axis runs through the "
    "unit's centre of mass along the direction in which the corner points of the unit's collision pieces, seen from above, "
    "spread most; its middle is the middle of their extent along that axis; its two blocks (each {riser_block_xy_m} along and "
    "across the axis) stand with their centres half the span to either side; the span is the longest side of the unit's box "
    "along the axes of its own frame less {riser_inset_m}, and at least {riser_span_min_m}; it is put {riser_gap_m} above the bench. "
    "THE PLACES. When every unit has its rest, the units are placed one after another, the largest first by the area of the box "
    "of its collision pieces along the robot frame's x and y at the design pose (to a whole square millimetre; equal ones in the "
    "kit's own order of its loose units, the one in which its list of mates first moves them); a placed unit is never moved, so a "
    "unit can be refused although another arrangement of all of them would fit. Nothing is drawn: a release whose shapes, "
    "masses, joints and mates are unchanged gets the same rests and bench places (each run then draws its "
    "own layout around them). A bench place is a point of the bench for the unit's centre of "
    "mass and a turn about the vertical through it, the unit lying as its drop left it. The points are those of a grid of "
    "{grid_m} from the bench's corner at its least x and least y whose distance from the base axis of the Panda of the unit's side lies "
    "in the annulus of {reach_annulus_m}, at least {centre_inset_m} inside both of its edges (a unit of no side: the points of the "
    "left Panda, then those of the right one). They are tried in the order of how much that distance differs from "
    "{reach_preferred_m}, the least first (to a nanometre; of equal ones the point of smaller x first, then the one of smaller "
    "y). At each point {yaw_steps} turns are tried, evenly round the circle and counter-clockwise seen from above; the first "
    "is the heading in which the rest was dropped (for a stable rest the one in which the cell's x axis runs along the cross "
    "product of the z axis of the unit's frame and the upward direction, or along the x axis of the unit's frame when "
    "these two are parallel; for a cradle the one in which the cell's x axis runs, either way, along the direction in which the "
    "corner points of the unit's collision pieces spread least). The first bench place at which the unit's footprint fits is the unit's; a unit with "
    "none is refused. A FOOTPRINT is counted in squares of a raster of {raster_m} laid from the same corner (a square's centre "
    "on every raster point): the squares whose centres lie in the outline, seen from above, of one of the unit's collision "
    "pieces or of one of its riser's blocks as the drop left them (of an outline without an area, the squares of its box, "
    "the box's limits rounded down to the raster). It fits when "
    "every corner of these outlines lies at least {bench_margin_m} inside the bench's edge; every one lies at most "
    "{footprint_reach_beyond_m} beyond the outer edge of that annulus; none of its squares is taken by a box that is kept free; "
    "and none lies within {clearance_m} along x and also within {clearance_m} along y of a square of a unit placed before it "
    "(from centre to centre). THE BOXES KEPT FREE, along the cell's x and y: {panda_keepout_half_m} to every side of each Panda's base axis; "
    "the robot's: the box over every collision piece of the whole robot at its design pose, the base unit in the fixture at its "
    "nominal place, grown by {fixture_margin_m}; and two for the datum boards, both from the +x edge of the robot's box on: the bench "
    "board's to x = {boards_x_min_m} or to {boards_beyond_m} beyond that edge, whichever is farther, and {boards_half_y_m} to "
    "either side of y = zero; the fixture board's to {fixture_board_beyond_m} beyond that edge, y from {fixture_board_y_m}. "
    "A box takes the squares whose centres lie in it when it is moved by one square towards -x and by one towards -y. The bench "
    "board's box leaves a part of that board's white margin free; the fixture board's covers its whole plate wherever a run draws "
    "the fixture. THE WHOLE BENCH, every unit at its bench place, settles in the cell for "
    "{cell_settle_s} with every unit within {cell_settle_mm} and {cell_settle_deg}. "
    "THE GRASP RULE, per rest. The grasps tried: per closing axis and approach axis of the unit's box, the closing axis "
    "turned about the approach by {turns_deg}, the fingertips {depths_m} in from the box's face; two pads meet flat faces "
    "facing the closing axis (at least {ray_pairs_min} of five ray pairs {ray_spacing_m} apart meet the unit, their widths "
    "within {width_spread_m} of each other, each side's hits within {antipodal_axis_deg} of square to the closing axis, "
    "{antipodal_deg} for a turned axis), a width of {grip_width_min_m} to {grip_width_max_m}; widths within {width_preferred_m} "
    "first, then the nearest to the centre of mass. In the rest a grasp counts when its approach is within "
    "{rest_tilt_max_deg} of straight down and the tool point at least {grip_floor_m} above the bench (on a riser above "
    "the riser's foot, the riser {riser_m} high); at most {ik_grasps_max} grasps of a rest go to the kinematics. A grasp "
    "passes when, in this order: (c) THE HOLD OF A UNIT KEPT STILL: the moment of the unit's weight about the pads' "
    "closing line, at the rest, at the unit's design place and on the turn between ({turn_samples} steps of the upward direction along "
    "the great circle from the rest to the place), is at most {moment_hold_m} times one finger's force at the grasp's "
    "width times {moment_margin} (one finger's force: the gripper's law as the cell's manual prints it); (a) THE HAND: "
    "closed at the grasp's width, its parts other than the pads at least {hand_clear_mm} from the unit (a negative figure: "
    "at most that deep into it); THE REACH: the grasp carried rigidly with the unit to its design place gives a hand pose that the "
    "Panda of the unit's side (a unit of no side: either) reaches with the cell's own Cartesian control from up to "
    "{ik_starts} start postures of at most {ik_ticks} ticks each, within {tol_pos_mm} and {tol_ang_deg}; (b) THE "
    "POSTURE: with the unit where the hand hands it over to the capture ({capture_axial_m} less {handover_margin_m} short "
    "of home for a flange, {capture_seat_depth_m} less {handover_margin_m} for a seat; the place itself when that pose is "
    "not reached), and again {standoff_m} back along its insertion (reached as above), the hand and its fingers at least "
    "{hand_robot_clear_mm} from (a negative figure: at most that deep into), and the arm's other links at least "
    "{arm_clear_mm} from, the robot built so far and the bench, its parts but the pads at least the figure of (a) "
    "from the unit it holds. The robot built so far: the base unit in the fixture at its nominal place and the units whose mates "
    "come earlier, of the unit's side or of no side (for a unit of no side, every one), at their design poses. The work is bounded by these caps: the review refuses no release for its own cost. "
    "THE JIG BUILD. Every mate, in the build order, locks in the works' jig build with no contact deeper than the standard's rule "
    "of the jig allows (the unit brought along its mate's "
    "insertion, then let go at its place (a seat's unit) or held there until it fastens or the wait for it ends (a flange's "
    "unit); the cell's own fastening fastens it; only the first {from_base} joints of each arm from the base "
    "are held while the robot is built; that rule prints the jig's figures and times). "
    "A REFUSAL is one line: the unit or the mate, the condition that failed and its numbers first; for a unit with a rest "
    "that the grasp rule refuses, the condition at which its candidates came furthest; for one whose rests all pass it, when "
    "the rest nearest to the drop's limits settles and does not stay, how far the unit moved afterwards and its speed at the "
    "end. For a unit without a bench place it says "
    "which distances were searched, how many bench places were looked at, how many of them each condition dropped (a bench place counts "
    "under the first that it fails: the bench's edge, the reach, the Pandas' boxes, the robot's, the datum boards', the units "
    "placed before) and which units were placed before it, each with its rank. "
    "THE NOTES never refuse and never change the verdict: one row per loose unit in mate order about the grasp that serves "
    "the unit in the review's build, numbers of geometry and statics. seat_width_mm: the grasp's width. seat_flat: whether "
    "its two faces are a flat parallel pair by the seat test (three by three ray pairs along the closing axis, "
    "{seat_ray_across_m} apart across the closing line and {seat_ray_along_m} apart along the approach, so over a patch "
    "{seat_patch_across_m} by {seat_patch_along_m}; every pair meets the unit, each face's hits within {seat_flat_mm} of "
    "their plane, that plane within {seat_face_deg} of square to the closing axis, the widths within "
    "{seat_width_spread_mm} of each other). hold_still_share: the moment of (c) as a share of its limit. hold_turn_share: "
    "the moment that the turn from the rest to the place brings on beyond what the pads held at the lift, as a share of "
    "{turn_hold_m} times one finger's force (the hold measured while the hand turns about the closing line). "
    "weight_friction_share: the unit's weight as a share of the two pads' static friction ({pad_mu} times one finger's "
    "force a pad). hand_room_closed_mm and hand_room_open_mm: the least distance of the hand's parts other than the pads to the "
    "unit, the fingers at the grasp's width, and open (the width plus {hand_open_side_m} a side, at most "
    "{grip_open_m}). place_clearance_mm: the least distance of the carrying arm (every link but its base, the hand and "
    "pads included) to the robot as the jig build left it before the unit's mate (the base unit and every unit of both "
    "arms fastened before), the bench and the other cell arm parked, at the hand-over (empty, and the two after it, when "
    "neither the hand-over nor the place is reached as the jig left the robot); place_clearance_play_mm: the least "
    "of the same with the fixture at the four corners of its play ({fixture_play_m} along x and y at once; the base unit "
    "and the robot moved with it). retreat_clearance_mm: the open hand at the hand-over and {retreat_back_m} back along its "
    "approach, to the unit just placed, the robot, the bench and the other arm. A distance is reported up to "
    "{notes_room_cap_mm}; each unit's notes have a budget of {notes_unit_work} work (a tick of the kinematics is one, a "
    "clearance {clearance_work}, a distance between two pieces {pair_work}); a row that its budget ended says so "
    "(cut) and its numbers not computed are empty; a row whose unit has no serving grasp is empty. "
    "WHAT IT DOES NOT SHOW: the path between a unit's rest and its place (that path is the engineer's, and a practice kit "
    "is where it is tested); the layout's jitter of each run and the fixture's play (the blocking conditions are judged at "
    "the plan's layout and the fixture's nominal place); the robot where the jig build leaves its unheld joints (the "
    "blocking conditions place the robot at its design poses; the notes place it as the jig left it); a build in another "
    "order; that a held unit stays where the hand took it; any carry other than the unit kept still.")


def _tables():
    import importlib
    return [getattr(importlib.import_module(mod), attr) for _n, mod, attr in TABLES]


def _find(key):
    """(value, key path) of `key` in the cell's tables: a top-level key, else a key one level down"""
    for t in _tables():
        if key in t:
            return t[key], key
    for t in _tables():
        for k, v in t.items():
            if isinstance(v, dict) and key in v:
                return v[key], "%s.%s" % (k, key)
    raise KeyError(key)


def _num(x):
    if isinstance(x, bool):
        return str(x).lower()
    x = float(x)
    if x.is_integer() and abs(x) < 1e15:
        return "%d" % int(x)
    return ("%.4f" % x).rstrip("0").rstrip(".")


def _unit(key):
    if key.endswith("_m_s2"):
        return 1.0, "m/s2"
    if key.endswith("_m_s"):
        return 1.0, "m/s"
    if key.endswith("_rad_s"):
        return 1.0, "rad/s"
    if key.endswith("_rad"):
        return 1.0, "rad"
    if key.endswith("_deg"):
        return 1.0, "deg"
    if key.endswith("_mm"):
        return 1.0, "mm"
    if key.endswith("_m"):
        return 1000.0, "mm"
    if key.endswith("_kg"):
        return 1.0, "kg"
    if key.endswith("_s"):
        return 1.0, "s"
    return 1.0, ""


def fields():
    """{key: the text a field prints} (the value in the key's unit, then the key in brackets)"""
    import string
    out = {}
    for _lit, name, _spec, _conv in string.Formatter().parse(TEMPLATE):
        if not name or name in out:
            continue
        v, _path = _find(name)
        f, un = _unit(name)
        vals = v if isinstance(v, (list, tuple)) else [v]
        if name in RANGES:
            vals = [min(v), max(v)]
            s = "%s to %s" % (_num(vals[0] * f), _num(vals[1] * f))
        else:
            s = " and ".join(_num(float(x) * f) for x in vals)
        tag = "" if any(w in name for w in UNNAMED) else " (%s)" % name
        out[name] = ("%s %s%s" % (s, un, tag)) if un else "%s%s" % (s, tag)
    return out


def rule_text():
    """the one block of the cell's rule for the standard, every number read from the cell's tables"""
    return " ".join(TEMPLATE.format(**fields()).split())


def write_block(path):
    """the block written to a file after its mark line (`MARK`), as the design package reads a rule file"""
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(MARK + " (the cell's rule for the standard; generated from the cell's tables)\n" + rule_text() + "\n\n")
    return path


def template_digits():
    """the digits the template holds outside its fields (must be none)"""
    import string
    return re.findall(r"\d", "".join(t[0] for t in string.Formatter().parse(TEMPLATE)))
