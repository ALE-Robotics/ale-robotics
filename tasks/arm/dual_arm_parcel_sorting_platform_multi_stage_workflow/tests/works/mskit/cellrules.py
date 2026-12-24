"""The design review's assembly rules (the bench plan, B1, B3 to B6, B8 and B10; the jig check, B7), judged with the works'
assembly cell on the compiled kit, with the cell arm's model.

This module runs only in the works' review child (it is not part of the engineer's checker, which states these rules
as rules it cannot judge). The cell arm's model is a configured asset folder of the works (`cell_arm_model`), which
the review's child declares whole and reads through the works' prelude:

    rules = cell_rules(arm_model_dir())      # a callable (rep, std) -> (items, data), or None without the model
    review(release, kit_out, ..., cell_rules=rules)

One set of conditions blocks a release, the same for every release (the cell's blocking conditions). The cell is
called through the door its package offers (`assembly_door`): its one entry point of the assembly part,
`mscell.assembly_part.review(kit_dir, model_dir, key, on_unit=None)`, when that entry point takes no other argument
of the review; else its bench planner and its jig check with their own defaults (`benchplan.plan_for_kit`,
`jigcheck.jig_check`). No argument that would choose another set of conditions is ever passed.

Nothing of the review's bench plan is drawn: every review of one compiled kit lays it out the same way, in the session
and in a re-computation. The key that the cell's entry points take (BENCH_KEY) is one fixed key.

A refusal of the cell is printed by its fixed keys only (`refusal_text`): its `value` whole (the cell's one line) and
the named numbers of its `numbers` and `limit`; nothing else of the refusal object, and nothing is cut.

The assembly notes (`NOTE_KEYS`, one row a loose unit) are the cell's numbers of geometry and statics about each
unit's grasp and place: advice, never a refusal. They are taken from the entry point's public result only, by the
fixed list of keys (a key the cell adds is not printed until the list has it), and they never change a verdict.

Rule B10 of the standard is generated from the cell's package (`python -m mskit.cellrules --b10`): the text is the
one block the cell's package exports for the standard (`mscell.ruletext.rule_text()`), the tables are the cell's
reach.REACH_LIMITS (the grasp check), benchplan.LIMITS (the bench plan) and kitdata.CELL_STANDARD (mates and
coupling), of which B10 prints every key the text names (`b10_tables`). A text is refused (`rule_text_problems`) when
the package exports none or more than one, when it names a level of the review or a planning id, prints a number or
a name the tables do not hold (the names of the notes' keys, as the cell's package lists them, are bound: the text
says what each note is), leaves out a constant of the blocking conditions, or names a way of holding the review does
not judge. Beside B10 the standard says of the notes only where the review gives them, the form of a row and the
meaning of a key whose meaning B10's text does not give (`NOTES_WHAT`, `NOTE_MEANINGS`).
"""
import json
import os
import re
import sys

from . import gateutil
from .checks02 import _item

ARM_MODEL_ASSET = "cell_arm_model"
ARM_MODEL_FILE = "panda.xml"
CELL_RULES = {"unit_mass": "units.mass", "collision_pieces": "cell.stable_rest", "stable_rest": "cell.stable_rest",
              "stable_rest_in_physics": "cell.stable_rest", "graspable_slab": "cell.graspable", "bench_space": "cell.bench_space",
              "bench_settle": "cell.bench_space", "mate_reach": "cell.mate_reach", "riser": "cell.riser",
              "rest_reach": "cell.rest_reach"}
# the jig check's own findings (rule B7), by the cell's names of them
JIG_RULES = ("pre_insertion_blocked", "not_fastened", "insertion_jams")
BENCH_KEY = b"works design review bench plan 1"
# the assembly notes' keys, in the order they are printed (one row a loose unit)
NOTE_KEYS = ("unit", "seat_width_mm", "seat_flat", "hold_still_share", "hold_turn_share", "weight_friction_share",
             "hand_room_closed_mm", "hand_room_open_mm", "place_clearance_mm", "place_clearance_play_mm",
             "retreat_clearance_mm", "cut")
NOTE_FLAGS = ("seat_flat", "cut")
NOTES_ABSENT = "not available in this build"
# what the standard says of the notes beside rule B10's text, which is the cell's and says what each of their numbers
# and flags is: where the review gives them and the form of a row (printed only in a build whose cell gives them)
NOTES_WHAT = ("the design review's report gives them, pass or fail, one row a loose unit in the kit's mate order; rule "
              "B10's text above (the cell's own words) says what each number and flag of a row is; a value is a number, "
              "a flag (true or false) or null where no number was computed; a note changes no verdict")
# the meanings the standard prints itself: only those of the keys whose meaning rule B10's text does not give
NOTE_MEANINGS = (
    ("unit", "the loose unit the row is about, by its name"),
)
# the entry point's arguments the review passes or leaves to their defaults: an entry point that requires any other
# argument is not the door of the one set of conditions
DOOR_ARGS = ("kit_dir", "model_dir", "key", "on_unit", "plan", "registered_dir", "log")


def arm_model_dir():
    """the folder of the cell arm's model inside a works child (the path the works' prelude resolved for the declared
    asset `cell_arm_model`), else None"""
    try:
        import msworks_prelude
    except ImportError:
        return None
    try:
        p = msworks_prelude.path("asset:" + ARM_MODEL_ASSET)
    except Exception:  # noqa: BLE001 - the asset is not declared for this child
        return None
    return p or None


def model_readable(model_dir):
    """the works' own model folder of the cell arm: readable, or WorksSideError (a fault of the works)"""
    p = os.path.join(str(model_dir or ""), ARM_MODEL_FILE)
    if not (os.path.isfile(p) and os.access(p, os.R_OK)):
        raise gateutil.WorksSideError("the assembly cell's arm model folder cannot be read")


def _cell_kit_error():
    """the cell's declared class for a kit it cannot build (`mscell.kitdata.KitError`), whose message an item may show;
    the cell's package not importable is the works' (WorksSideError)"""
    try:
        from mscell.kitdata import KitError
    except ImportError:
        raise gateutil.WorksSideError("the assembly cell's package cannot be imported")
    return KitError


# ------------------------------------------------------------------ printing a refusal of the cell

def _num_text(v):
    if isinstance(v, bool):
        return None
    if isinstance(v, int):
        return "%d" % v
    if isinstance(v, float):
        return "%.6g" % v if v == v and abs(v) != float("inf") else None
    if isinstance(v, (list, tuple)) and v and all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in v):
        parts = [_num_text(x) for x in v]
        return None if None in parts else "[" + ", ".join(parts) + "]"
    return None


def named_numbers(obj, prefix="", lists=True):
    """[(name, text)] of every number in a refusal's table (`numbers` or `limit`), walked whole in key order; nested
    tables give dotted names; strings, flags and empty values are not numbers; `lists`: a list of numbers is printed
    (a constant's list of a `limit`), else left out (a list among a refusal's measured numbers could be a pose)"""
    out = []
    if not isinstance(obj, dict):
        return out
    for k in sorted(obj, key=str):
        v = obj[k]
        name = "%s.%s" % (prefix, k) if prefix else str(k)
        if isinstance(v, dict):
            out += named_numbers(v, name, lists)
            continue
        if isinstance(v, (list, tuple)) and not lists:
            continue
        t = _num_text(v)
        if t is not None:
            out.append((name, t))
    return out


def refusal_text(f):
    """a refusal of the cell printed by its fixed keys: the `value` line whole, then the named numbers of `numbers`
    and of `limit` (`named_numbers`); nothing else of the refusal is printed"""
    line = " ".join(str(f.get("value") or "").split())
    nums = named_numbers(f.get("numbers"), lists=False)
    lim = named_numbers(f.get("limit"))
    out = line
    if nums:
        out += "; numbers: " + ", ".join("%s %s" % kv for kv in nums)
    if lim:
        out += "; limits: " + ", ".join("%s %s" % kv for kv in lim)
    return out


def _subject(f):
    return str(f.get("mate") or f.get("unit") or "kit")


def refusal_item(f):
    """the gate's item of a refusal of the cell's bench plan or grasp rule (B1, B3 to B6, B8, B10)"""
    rule = CELL_RULES.get(f.get("rule"), "cell.bench_space")
    return _item("%s.%s" % (rule, gateutil.safe_id(_subject(f))), False, refusal_text(f))


# ------------------------------------------------------------------ the door to the cell

def assembly_door():
    """("assembly_part", review) when the cell's package offers its one entry point of the assembly part with no
    argument beyond `DOOR_ARGS` required (the door of the one set of conditions, with the notes), else
    ("plan_and_jig", None): the bench planner and the jig check with their own defaults"""
    import inspect
    try:
        from mscell import assembly_part
    except ImportError:
        return "plan_and_jig", None
    fn = getattr(assembly_part, "review", None)
    if not callable(fn):
        return "plan_and_jig", None
    try:
        sig = inspect.signature(fn)
    except (TypeError, ValueError):
        return "plan_and_jig", None
    for name, p in sig.parameters.items():
        if name in DOOR_ARGS:
            continue
        if p.kind in (p.VAR_POSITIONAL, p.VAR_KEYWORD):
            continue
        if p.default is p.empty:
            return "plan_and_jig", None
    return "assembly_part", fn


def _jig_items(mates, findings, std_max_pen):
    """the B7 items: one a mate, from the jig's public figures and its findings; a refused mate's text names the coupling's
    state when the mate is judged, the mates before it that were not fastened at their design positions (the first three
    and the count of the rest), then the refusals and what else the end of the jig's wait showed"""
    items = []
    for mid in mates:
        mm = mates[mid] or {}
        fs = [f for f in findings if f.get("mate") == mid]
        pen = float(mm.get("penetration_mm") or 0.0)
        text = "B7 mate %s: %s; deepest contact on the way %.2f mm (max %.1f mm)" % (mid, mm.get("state"), pen, std_max_pen)
        if fs:
            text = "B7 mate %s: refused; coupling state %s when judged; deepest contact on the way in %.2f mm (max %.1f mm)" % (
                mid, mm.get("state"), pen, std_max_pen)
            before = [str(q) for q in (mm.get("earlier_not_fastened") or [])]
            if before:
                more = " and %d more" % (len(before) - 3) if len(before) > 3 else ""
                text += "; mates before it not fastened at their design positions: %s%s" % (", ".join(before[:3]), more)
            text += "; " + "; ".join(refusal_text(f) if f.get("value") else _raw_jig_text(f) for f in fs)
            if mm.get("end_note"):
                text += "; " + str(mm["end_note"])
        items.append(_item("cell.jig.%s" % gateutil.safe_id(mid), not fs, text))
    return items


def _raw_jig_text(f):
    """a jig finding the cell gave without its one line: its name and its named numbers"""
    nums = named_numbers({k: v for k, v in f.items() if k not in ("mate", "item", "rule", "unit")})
    return str(f.get("item") or f.get("rule")) + ("".join(" %s %s" % kv for kv in nums))


def _jig_limit():
    from mscell import jigcheck
    return float(jigcheck.JIG_LIMITS["max_penetration_mm"])


def _passed_items(n_loose):
    return [_item("cell.bench_space", True, "B3 to B6, B8: the works laid out all %d loose units on the bench (rests that stay "
                  "put, graspable pairs of faces, risers, every mate face within the Pandas' reach)" % n_loose),
            _item("cell.rest_reach", True, "B10: every loose unit has a rest on the bench and a grasp that the cell's hand "
                  "can make, whose pads bear the unit's weight with the unit kept still, and from which the cell arm of its side reaches the unit's place "
                  "clear of the robot built so far and of the bench (%d units)" % n_loose)]


def check_cell(rep, std, model_dir):
    """B1, B3 to B8 and B10: the assembly cell's blocking conditions on the compiled kit (published rules of the cell),
    through `assembly_door`. -> (items, data); data: {"plan", "plan_units", "door", "notes" (the assembly notes'
    rows, `public_notes`, or None where the door gives none), "jig_sim_s", "jig_wall_s"}. Every call that hands the
    kit to the cell goes through `gateutil.result_or_unjudged`: an ordinary exception the cell raises while it judges
    the kit is a failed item that says the cell could not judge the release (the assembly part's one call:
    cell.rest_reach; the bench planner: cell.bench_space; the jig check: cell.jig, the plan's items kept), with the
    cell's declared class for a kit it cannot build (`mscell.kitdata.KitError`) shown with its message through the
    filter, any other exception by its type name. The works' own side stays a fault of the works (WorksSideError):
    the model folder unreadable, the cell's package not importable, an ImportError or OSError inside the call, a
    result of the cell the door refuses"""
    kit_dir = rep["kit"]["dir"]
    model_readable(model_dir)
    door, fn = assembly_door()
    items = []
    n_loose = len(rep["kit"]["loose"])
    shown = (_cell_kit_error(),)
    if door == "assembly_part":
        gateutil.at("judging the assembly part on the assembly cell (rules B1, B3 to B8, B10)")
        res = gateutil.result_or_unjudged("the assembly cell's assembly part", shown, fn, kit_dir, model_dir, BENCH_KEY,
                                          on_unit=None)
        if isinstance(res, gateutil.Unjudged):
            items.append(_item("cell.rest_reach", False, "B10: " + gateutil.unjudged_text("the assembly cell", res)))
            return items, {"plan": None, "plan_units": 0, "door": door, "notes": None, "jig_sim_s": None,
                           "jig_wall_s": None}
        pub = (res or {}).get("public") if isinstance(res, dict) else None
        if not isinstance(pub, dict) or not isinstance(pub.get("passed"), bool):
            raise gateutil.WorksSideError("the assembly cell's assembly part gave no verdict")
        findings = [f for f in (pub.get("findings") or []) if isinstance(f, dict)]
        cell_f = [f for f in findings if f.get("rule") not in JIG_RULES]
        jig_f = [f for f in findings if f.get("rule") in JIG_RULES]
        for f in cell_f:
            items.append(refusal_item(f))
        plan = ((res.get("hidden") or {}).get("plan")) if pub["passed"] else None
        if not cell_f and not pub.get("not_judged"):
            items += _passed_items(n_loose)
        if pub.get("jig"):
            items += _jig_items(pub["jig"], jig_f, _jig_limit())
        elif jig_f:
            for f in jig_f:
                items.append(_item("cell.jig.%s" % gateutil.safe_id(_subject(f)), False, refusal_text(f)))
        if not pub["passed"] and all(i["ok"] for i in items):
            items.append(_item("cell.rest_reach", False, "B10: the assembly cell's review of the kit did not pass (units not "
                               "judged: %s)" % ", ".join(str(u) for u in (pub.get("not_judged") or [])[:24])))
        if pub["passed"] and plan is None:
            raise gateutil.WorksSideError("the assembly cell's assembly part passed the kit but gave no bench plan")
        return items, {"plan": plan, "plan_units": len((plan or {}).get("rest") or {}), "door": door,
                       "notes": public_notes(pub.get("notes")), "jig_sim_s": None, "jig_wall_s": None}
    from mscell import benchplan, jigcheck
    gateutil.at("laying out the kit on the assembly cell's bench (rules B1, B3 to B6, B8, B10)")
    pr = gateutil.result_or_unjudged("the assembly cell's bench planner", shown, benchplan.plan_for_kit, kit_dir, model_dir,
                                     BENCH_KEY)
    if isinstance(pr, gateutil.Unjudged):
        items.append(_item("cell.bench_space", False, "B3 to B6, B8: " + gateutil.unjudged_text("the assembly cell's bench "
                                                                                                  "planner", pr)))
        return items, {"plan": None, "door": door, "notes": None}
    plan, report = pr
    if plan is None:
        for f in (report or {}).get("refused") or []:
            items.append(refusal_item(f))
        if not items:
            raise gateutil.WorksSideError("the assembly cell's bench planner gave neither a plan nor a refusal")
        return items, {"plan": None, "door": door, "notes": None}
    items += _passed_items(n_loose)
    gateutil.at("inserting every mate by the jig in the assembly cell (rule B7)")
    jr = gateutil.result_or_unjudged("the assembly cell's jig check", shown, jigcheck.jig_check, kit_dir, model_dir)
    if isinstance(jr, gateutil.Unjudged):
        items.append(_item("cell.jig", False, "B7: " + gateutil.unjudged_text("the assembly cell's jig check", jr)))
        return items, {"plan": plan, "plan_units": len(plan.get("rest") or {}), "door": door, "notes": None,
                       "jig_sim_s": None, "jig_wall_s": None}
    items += _jig_items(jr["mates"], jr["findings"], float(jigcheck.JIG_LIMITS["max_penetration_mm"]))
    return items, {"plan": plan, "plan_units": len(plan.get("rest") or {}), "door": door, "notes": None,
                   "jig_sim_s": jr.get("sim_s"), "jig_wall_s": jr.get("wall_s")}


# ------------------------------------------------------------------ the assembly notes

_UNIT_NAME = re.compile(r"^[A-Za-z][A-Za-z0-9_]{0,39}$")      # the standard's names of units


def _note_value(k, v):
    if k == "unit":
        return v if isinstance(v, str) and _UNIT_NAME.match(v) else None
    if k in NOTE_FLAGS:
        return v if isinstance(v, bool) else None
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return None
    v = float(v)
    if v != v or abs(v) == float("inf"):
        return None
    return round(v, 4 if k.endswith("_share") else 2)


def public_notes(rows):
    """the assembly notes as printed: one row a loose unit, exactly `NOTE_KEYS` (a key missing from the cell's row is
    null, a key the cell adds is not printed); a value is a number, a flag (`NOTE_FLAGS`), the unit's name, or null.
    None when the cell gave no notes"""
    if not isinstance(rows, list):
        return None
    out = []
    for r in rows:
        if isinstance(r, dict):
            out.append({k: _note_value(k, r.get(k)) for k in NOTE_KEYS})
    return out


def cell_rules(model_dir):
    """the review's cell-rule step for check_compiled: a callable (rep, std) -> (items, data); None when no model
    folder is given (the review then answers that it ran without the cell's rules, which the gate takes as a fault of
    the works)"""
    if not model_dir:
        return None

    def run(rep, std):
        return check_cell(rep, std, model_dir)
    return run


# ------------------------------------------------------------------ rule B10 of the standard from the cell's package

# the standard's names of the cell's tables -> (module, attribute) in the cell's package
B10_TABLES = (("grasp", "mscell.reach", "REACH_LIMITS"), ("bench", "mscell.benchplan", "LIMITS"),
              ("cell", "mscell.kitdata", "CELL_STANDARD"))
# the cell's printed cap on the loose units of a kit: (module, table, key) in the cell's package
LOOSE_CAP_SOURCE = ("mscell.reach", "REACH_LIMITS", "kit_loose_units_cap")
# the module and function of the cell's package that export the rule text for the standard
RULE_TEXT_SOURCE = ("mscell.ruletext", "rule_text")
# a planning id: capitals followed by digits (the standard's own rule ids B1 to B10 and metric thread sizes excepted)
_PLAN_ID = re.compile(r"\b[A-Z]{1,3}[0-9]{1,4}\b")
_OWN_IDS = re.compile(r"^(?:B(?:[1-9]|10)|M[0-9]+)$")
# the conditions of the cell's blocking grasp rule, by the stage names of its refusals: each refusal's `limit` names
# the constants that condition reads
BLOCKING_STAGES = ("c", "a", "b_place", "b_standoff", "reach", "reach_standoff")


def cell_tables():
    """the cell's three tables as they are in the cell's package (the standard's names -> the tables, walked whole)"""
    import importlib
    out = {}
    for name, mod, attr in B10_TABLES:
        out[name] = json.loads(json.dumps(getattr(importlib.import_module(mod), attr)))
    return out


class RuleTextRefused(ValueError):
    """the cell's package gives no rule text for the standard that B10 may print"""


def package_rule_text():
    """the one block of the cell's rule text for the standard, from the cell's package (`RULE_TEXT_SOURCE`),
    whitespace collapsed; RuleTextRefused when the package exports no such text or more than one"""
    import importlib
    mod_name, fn_name = RULE_TEXT_SOURCE
    try:
        mod = importlib.import_module(mod_name)
    except ImportError:
        raise RuleTextRefused("the cell's package exports no rule text for the standard (no module %s)" % mod_name)
    fn = getattr(mod, fn_name, None)
    if not callable(fn):
        raise RuleTextRefused("the cell's package exports no rule text for the standard (no %s.%s)" % (mod_name, fn_name))
    t = fn()
    if isinstance(t, (list, tuple)):
        raise RuleTextRefused("the cell's package exports %d rule texts for the standard, not one" % len(t))
    if not isinstance(t, str) or not t.strip():
        raise RuleTextRefused("the cell's package exports an empty rule text for the standard")
    if re.search(r"\n\s*\n", t):
        raise RuleTextRefused("the cell's rule text for the standard holds more than one block")
    mark = getattr(mod, "MARK", None)
    if isinstance(mark, str) and mark and mark in t:
        raise RuleTextRefused("the cell's rule text for the standard holds its own block mark (more than one block)")
    return " ".join(t.split())


def _words(text):
    return set(re.findall(r"[A-Za-z][A-Za-z0-9_]*", text))


def blocking_constants():
    """the constants the cell's blocking grasp rule reads (the union of its refusals' `limit` keys, one refusal per
    condition, from the cell's own code); () when the cell's package does not offer its refusal constructor"""
    try:
        from mscell import reach
    except ImportError:
        return ()
    fn = getattr(reach, "finding", None)
    if not callable(fn):
        return ()
    keys = set()
    for st in BLOCKING_STAGES:
        try:
            f = fn("u", {"stage": st, "best": {}})
        except Exception:  # noqa: BLE001 - a stage the cell's constructor does not know names no constant
            continue
        if isinstance(f, dict) and isinstance(f.get("limit"), dict):
            keys |= set(f["limit"])
    return tuple(sorted(keys))


def _unjudged_hold_keys():
    """the keys of a way of holding that the cell's review does not judge (none, or the hanging way's keys)"""
    try:
        from mscell import reach
    except ImportError:
        return ()
    h = getattr(reach, "HANGING", None)
    return tuple((h or {}).get("keys") or ()) if isinstance(h, dict) else ()


def _level_names():
    try:
        from mscell import reach
    except ImportError:
        return ()
    return tuple(str(x) for x in (getattr(reach, "LEVELS", None) or ()))


def rule_text_problems(text, tables):
    """why a rule text may not be printed as B10 ([] when it may): a level's name of the cell's review, a planning
    id, a number or a name the tables do not hold (`b10_unbound`), a constant of the blocking conditions it does not
    print (`blocking_constants`), a key of a way of holding the review does not judge"""
    out = []
    words = _words(text)
    low = set(w.lower() for w in words)
    lv = [n for n in _level_names() if n.lower() in low]
    if lv:
        out.append("it names the review's level(s) %s" % ", ".join(lv))
    ids = sorted(set(x for x in _PLAN_ID.findall(text) if not _OWN_IDS.match(x)))
    if ids:
        out.append("it names planning ids %s" % ", ".join(ids))
    nums, names = b10_unbound(text, tables)
    if nums or names:
        out.append("it prints what the cell's tables do not hold: numbers %s, names %s" % (nums, names))
    missing = [k for k in blocking_constants() if k not in words]
    if missing:
        out.append("it does not print the blocking conditions' constants %s" % ", ".join(missing))
    hang = [k for k in _unjudged_hold_keys() if k in words]
    if hang:
        out.append("it names a way of holding the review does not judge (%s)" % ", ".join(hang))
    return out


def b10_tables(text, tables):
    """the tables B10 prints: of each of the cell's tables, every key the text names (a key holding a table is
    printed whole when the text names it or one of its keys)"""
    words = _words(text)
    out = {}
    for name, t in tables.items():
        keep = {}
        for k, v in t.items():
            if k in words or (isinstance(v, dict) and (set(_keys(v)) & words)):
                keep[k] = v
        out[name] = keep
    return out


def _leaves(v, key=None):
    """(key, number) of every number in a table, lists and nested tables walked; booleans are not numbers"""
    if isinstance(v, dict):
        for k in v:
            yield from _leaves(v[k], k)
    elif isinstance(v, (list, tuple)):
        for x in v:
            yield from _leaves(x, key)
    elif isinstance(v, (int, float)) and not isinstance(v, bool):
        yield key, float(v)


def _keys(v):
    out = set()
    if isinstance(v, dict):
        for k in v:
            out.add(k)
            out |= _keys(v[k])
    return out


def cell_note_keys():
    """the notes' keys as the cell's package lists them (`mscell.notes.NOTE_KEYS`), () when the package has none"""
    import importlib
    try:
        mod = importlib.import_module("mscell.notes")
    except ImportError:
        return ()
    keys = getattr(mod, "NOTE_KEYS", None)
    if not isinstance(keys, (list, tuple)) or not all(isinstance(k, str) for k in keys):
        return ()
    return tuple(keys)


def b10_unbound(rule_text, tables):
    """what the rule's text prints that the cell's tables do not hold: (numbers that are no table's number, in m, mm
    (x 1000), or as a magnitude; names with an underscore, outside the refusal's and report's forms in braces, that are
    no key of the tables, no name of the notes' keys as the cell's package lists them (`cell_note_keys`) and no name
    of the cell's check modules)"""
    import importlib
    vals = set()
    for _k, v in (kv for t in tables.values() for kv in _leaves(t)):
        for x in (v, abs(v), v * 1000.0, abs(v) * 1000.0):
            vals.add(round(x, 9))
    nums = [float(x) for x in re.findall(r"(?<![\w.])[-+]?\d+(?:\.\d+)?(?!\w)", rule_text)]
    bad_nums = sorted(set(x for x in nums if round(x, 9) not in vals and round(abs(x), 9) not in vals))
    outside = re.sub(r"\{[^{}]*\}", " ", rule_text)
    while re.search(r"\{[^{}]*\}", outside):
        outside = re.sub(r"\{[^{}]*\}", " ", outside)
    keys = set().union(*[_keys(t) for t in tables.values()])
    mods = [importlib.import_module(m) for _n, m, _a in B10_TABLES]
    names = sorted(set(re.findall(r"\b[A-Za-z][A-Za-z0-9]*(?:_[A-Za-z0-9]+)+\b", outside)))
    note_keys = set(cell_note_keys())
    bad_names = [n for n in names if n not in keys and n not in note_keys and not any(hasattr(m, n) for m in mods)]
    return bad_nums, bad_names


def b10_text(keep_text=None):
    """(text, source) of B10: the cell's package's rule text when it may be printed; else, when `keep_text` is given
    (the standard's present B10 text), that text if it may be printed against the cell's tables of today; else
    RuleTextRefused with every reason"""
    tables = cell_tables()
    why = []
    try:
        text = package_rule_text()
        why = rule_text_problems(text, tables)
        if not why:
            return text, "package"
    except RuleTextRefused as e:
        why = [str(e)]
    if keep_text is not None:
        kept = " ".join(str(keep_text).split()).rstrip(".")
        kwhy = rule_text_problems(kept, tables)
        if not kwhy:
            return kept, "kept"
        why += ["the standard's present text: " + w for w in kwhy]
    raise RuleTextRefused("; ".join(why))


def notes_defined_in(text):
    """{note key: how many times the text gives its meaning}: a key named in brackets after the words it names, or a
    key with an underscore (a word of no sentence) followed by its colon, alone or as the first of two keys joined by
    "and" (a key that is a plain word, such as `unit`, gives its meaning only in brackets)"""
    out = {}
    for k in NOTE_KEYS:
        pat = r"\(%s\)" % re.escape(k)
        if "_" in k:
            pat += r"|(?<![A-Za-z0-9_])%s(?=(?: and [a-z][a-z0-9_]*)?:)" % re.escape(k)
        out[k] = len(re.findall(pat, text))
    return out


def cell_loose_cap():
    """the cell's printed cap on a kit's loose units (`LOOSE_CAP_SOURCE`), as a whole number"""
    import importlib
    mod, table, key = LOOSE_CAP_SOURCE
    v = getattr(importlib.import_module(mod), table)[key]
    if isinstance(v, bool) or not isinstance(v, (int, float)) or int(v) != v or v < 1:
        raise RuleTextRefused("the cell's cap on a kit's loose units is not a whole number: %r" % (v,))
    return int(v)


def write_b10(keep=False):
    """standard.json's rule B10 generated from the cell's package (text and tables), the cap on a kit's loose units
    taken from the cell's printed table (`cell_loose_cap`), and standard.md regenerated.
    `keep`: when the package's text is refused, keep the standard's present text (if it may be printed against the
    cell's tables of today) and regenerate the tables it names. -> the text's source ("package" | "kept")"""
    from collections import OrderedDict
    from . import standard as stdmod
    with open(stdmod.PATH) as fh:
        d = json.load(fh, object_pairs_hook=OrderedDict)
    present = d["assembly"]["rules"]["B10"]["rule"] if keep else None
    text, source = b10_text(present)
    tables = cell_tables()
    d["assembly"]["rules"]["B10"] = stdmod.b10_entry(b10_tables(text, tables), text)
    d["units_rules"]["loose_units_cap"] = cell_loose_cap()
    # what the standard says of the notes is printed only where the cell's door gives the notes: their form, and the
    # meaning of a key only where rule B10's text gives none
    d["assembly"].pop("notes", None)
    if assembly_door()[0] == "assembly_part":
        d["assembly"]["notes"] = OrderedDict([("what", NOTES_WHAT), ("keys", OrderedDict(
            (k, v) for k, v in NOTE_MEANINGS if not notes_defined_in(text).get(k)))])
    with open(stdmod.PATH, "w") as fh:
        fh.write(json.dumps(d, indent=1, ensure_ascii=False) + "\n")
    with open(os.path.join(os.path.dirname(stdmod.PATH), "standard.md"), "w") as fh:
        fh.write(stdmod.render_markdown(stdmod.load_standard()))
    return source


def main(argv):
    if "--b10" in argv:
        try:
            src = write_b10(keep="--keep" in argv)
        except RuleTextRefused as e:
            sys.stderr.write("B10 not written: %s\n" % e)
            return 1
        sys.stdout.write("B10 written (text from %s)\n" % ("the cell's package" if src == "package" else "the standard, kept"))
        return 0
    sys.stderr.write("usage: python -m mskit.cellrules --b10 [--keep]\n")
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
