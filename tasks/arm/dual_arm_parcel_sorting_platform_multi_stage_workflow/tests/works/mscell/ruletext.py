"""The text of the cell's assembly rule for the standard (the design review's rule on the cell's standard moves), as
data of the cell's package:

    from mscell.ruletext import rule_text, TABLES
    text = rule_text()            # one block, every number read from the cell's tables

The text is one block: it names no level of the review and no planning name. Each number in it is printed by a field
`{key}` of the template from one of the cell's three tables (`TABLES`: reach.REACH_LIMITS, benchplan.LIMITS,
kitdata.CELL_STANDARD), followed by the key's name in brackets, so that a reader can find it in the tables and a test
can check that every number of the text is the table's; the template holds no digit of its own. A key's unit follows
its name: `_m` printed in mm, `_mm` in mm, `_deg` in deg, `_m_s2` in m/s2, `_kg` in kg, `_s` in s, others as they are.
"""
import re

__all__ = ["rule_text", "TABLES", "TEMPLATE", "fields", "template_digits", "MARK", "UNNAMED", "RANGES", "write_block"]

# the cell's tables the text prints from: (the standard's name, module, attribute)
TABLES = (("grasp", "mscell.reach", "REACH_LIMITS"), ("bench", "mscell.benchplan", "LIMITS"), ("cell", "mscell.kitdata", "CELL_STANDARD"))
# words of a key's name that the text does not print: such a field prints its value only
UNNAMED = ("construct", "record")
# the keys whose list the text prints as its range (the least to the largest)
RANGES = ("depths_m", "width_preferred_m", "reach_annulus_m")
# the one line before the block when it is written to a file (the design package reads the block after it)
MARK = "RULE TEXT"

TEMPLATE = (
    "The review judges one build of the robot in the release's own mate order, kinematic and static, and refuses a "
    "release when one of the conditions below fails; nothing else refuses it. It is judged in this order: the kit's "
    "limits; per loose unit its rests on the bench, each judged by the grasp rule before it is dropped on the bench; the "
    "whole bench settled once; then the jig build of every mate. The first unit refused ends the judging: the units after "
    "it are reported as not judged. "
    "THE KIT'S LIMITS. Per loose unit: its mass at most {unit_mass_max_kg}; at least one collision piece; a stable rest of "
    "its hull with a likelihood of at least {min_probability}; in its rests a pair of opposite faces of its hull at most "
    "{grip_width_max_m} apart; per mate, its face at its design pose (the base unit in the fixture at its nominal place) at "
    "most {reach_shoulder_max_m} from the shoulder of the Panda of its side (the base axis, {panda_shoulder_z_m} up). "
    "THE RESTS. The stable rests of the unit's hull on a plane, at most {max_candidates} of them, those with a pair of "
    "faces at most {grip_width_max_m} apart first, then the likeliest; when no rest has such a pair, the unit standing on "
    "its rim in a cradle, at most {cradle_turns} turns. A rest lower than {riser_below_m} lies on a riser. A rest passes "
    "when the grasp rule passes for it and, dropped alone on the bench, it settles within {settle_mm} and {settle_deg} of "
    "where it was put ({settle_riser_mm} and {settle_riser_deg} on a riser) in {settle_s} and then stays; the first rest "
    "that passes is the unit's. Each unit is placed with its centre inside the annulus of {reach_annulus_m} about its Panda's base axis, footprints "
    "{clearance_m} apart, off the Pandas' bases, the robot's footprint in the fixture and the datum boards, "
    "{bench_margin_m} inside the bench's edge; the whole bench, every unit at its rest, settles in the cell for "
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
    "closing line, at the rest, at the place and on the turn between ({turn_samples} steps of the upward direction along "
    "the great circle from the rest to the place), is at most {moment_hold_m} times one finger's force at the grasp's "
    "width times {moment_margin} (one finger's force: the gripper's law as the cell's manual prints it); (a) THE HAND: "
    "closed at the grasp's width, its parts other than the pads at most {hand_clear_mm} from the unit (a negative figure: "
    "that deep into it); THE REACH: the grasp carried rigidly with the unit to its design place gives a hand pose that the "
    "Panda of the unit's side (a unit of no side: either) reaches with the cell's own Cartesian control from up to "
    "{ik_starts} start postures of at most {ik_ticks} ticks each, within {tol_pos_mm} and {tol_ang_deg}; (b) THE "
    "POSTURE: with the unit where the hand hands it over to the capture ({capture_axial_m} less {handover_margin_m} short "
    "of home for a flange, {capture_seat_depth_m} less {handover_margin_m} for a seat; the place itself when that pose is "
    "not reached), and again {standoff_m} back along its insertion (reached as above), the hand and its fingers at least "
    "{hand_robot_clear_mm} from (a negative figure: at most that deep into), and the arm's other links at least "
    "{arm_clear_mm} from, the robot built so far and the bench, its parts but the pads within the hand's limit of the "
    "unit it holds. The robot built so far: the base unit in the fixture at its nominal place and the units whose mates "
    "come earlier, of the unit's side or of no side (for a unit of no side, every one), at their design poses. The work is bounded by these caps: the review refuses no release for its own cost. "
    "THE JIG BUILD. Every mate, in the build order, locks in the works' jig build (the unit brought along its mate's "
    "insertion and held; the cell's own fastening fastens it; only the first {from_base} joints of each arm from the base "
    "are held while the robot is built). "
    "A REFUSAL is one line: the unit or the mate, the condition that failed and its numbers first; for a unit, the "
    "condition at which its candidates came furthest. "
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
