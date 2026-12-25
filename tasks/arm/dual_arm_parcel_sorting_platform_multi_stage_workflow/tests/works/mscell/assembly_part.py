"""The assembly part of the design review behind one entry point:

    from mscell.assembly_part import review
    result = review(kit_dir, model_dir, key, on_unit=print_row)

It blocks on one set of conditions for every release, the cell's rule B10 as built:
  1. the bench plan (`benchplan.plan_for_kit` with its default check): per loose unit a rest that stays put, a pair of
     faces the hand can close on, a grasp the hand can make at that rest and that holds the unit kept still, and a
     posture of one cell arm that brings it from that rest to its place clear of the robot and the bench; the kit's
     limits (per unit its mass, a rest, a pair of faces; per mate its reach from the shoulder); the whole bench settled
     once in the cell (a plan registered for the kit is used as it is; a given `plan` is
     checked as it is, `reach.check_plan`);
  2. when a plan stands, the jig build of every mate (`jigcheck.jig_check`): every mate locks.
`public["passed"]` and `public["findings"]` come from these two steps and from nothing else: their verdict and their
refusal lines are those of the two calls. Then, never refusing, the assembly notes (`notes.assembly_notes`): one row a
loose unit in mate order, numbers of geometry and statics about the grasp that serves the unit in that plan, computed
inside the notes' budget of work.

The result keeps what may be printed apart from what stays with the works:
  result["public"] = {"passed", "findings": [{"rule", "rule_id", "unit", "mate", "condition", "value", "numbers",
                      "limit"}], "units": [one row per loose unit in mate order: {"unit", "judged", "passed",
                      "condition", "value", "reason"}], "not_judged": [unit], "jig": {mate: {"state", "locked",
                      "penetration_mm", "pre_contact_mm", "drift_mm", "drift_deg", "earlier_not_fastened" (the mates
                      before it that were not fastened at their design positions when its insertion began), "end_note"
                      (of a mate that did not fasten: what else the end of the jig's wait shows, or None)}},
                      "notes": [row of `notes.NOTE_KEYS`], "cpu_s"}
  result["hidden"] = {"plan", "plan_report", "rests", "world", "cost"}
`on_unit(row)` is called with each unit's row of "units" as soon as the blocking part has judged it.
"""
import time

__all__ = ["review", "PUBLIC_KEYS", "FINDING_KEYS", "UNIT_KEYS", "JIG_KEYS", "HIDDEN_KEYS", "mate_units"]

PUBLIC_KEYS = ("passed", "findings", "units", "not_judged", "jig", "notes", "cpu_s")
FINDING_KEYS = ("rule", "rule_id", "unit", "mate", "condition", "value", "numbers", "limit")
UNIT_KEYS = ("unit", "judged", "passed", "condition", "value", "reason")
JIG_KEYS = ("state", "locked", "penetration_mm", "pre_contact_mm", "drift_mm", "drift_deg", "earlier_not_fastened", "end_note")
HIDDEN_KEYS = ("plan", "plan_report", "rests", "world", "cost")


def _cpu():
    return time.process_time()


def _condition(f):
    n = f.get("numbers") or {}
    if n.get("condition"):
        return n["condition"]
    if f.get("rule") in ("pre_insertion_blocked", "not_fastened", "insertion_jams"):
        return "mate"
    parts = str(f.get("value") or "").split(": ", 2)
    return parts[1] if len(parts) >= 3 else str(f.get("rule"))


def _finding(f, check=None):
    """a finding row (`FINDING_KEYS`) from a refusal of the cell's rules or a jig finding"""
    from .kitcheck import RULE_IDS, _finding as kc_finding
    rule = check or f.get("rule") or f.get("item")
    k = kc_finding(rule, f)
    out = {"rule": rule, "rule_id": RULE_IDS.get(rule, "B9"), "unit": f.get("unit"), "mate": f.get("mate"),
           "condition": _condition(dict(f, rule=rule)), "value": k["value"], "numbers": f.get("numbers"), "limit": f.get("limit")}
    return out


def _unit_row(u, judged, passed, f=None, reason=None):
    row = dict((k, None) for k in UNIT_KEYS)
    row.update(unit=u, judged=bool(judged), passed=bool(passed))
    if f is not None:
        row.update(condition=f["condition"], value=f["value"])
    if reason is not None:
        row["reason"] = reason
    return row


def _jig_public(jr):
    out = {}
    for mid, r in (jr.get("mates") or {}).items():
        dr = r.get("drift_after") or {}
        out[mid] = {"state": r.get("state"), "locked": bool(r.get("achieved")), "penetration_mm": r.get("penetration_mm"),
                    "pre_contact_mm": r.get("pre_contact_mm"), "drift_mm": dr.get("mm"), "drift_deg": dr.get("deg"),
                    "earlier_not_fastened": list(r.get("earlier_not_fastened") or []), "end_note": r.get("end_note")}
    return out


def mate_units(kit):
    """the loose units in the order their first mate comes in the build (`kitdata.mate_order`), then any other"""
    from .kitdata import mate_order
    by = {mm["id"]: mm for mm in kit["mates"]}
    out = []
    for mid in mate_order(kit):
        u = by[mid]["unit"]
        if u in kit["loose"] and u not in out:
            out.append(u)
    out += [u for u in kit["loose"] if u not in out]
    return out


_mate_units = mate_units


def review(kit_dir, model_dir, key, *, on_unit=None, plan=None, registered_dir=None, log=None):
    """the assembly part of the design review of the compiled kit at `kit_dir` with the cell arm's model at `model_dir`
    and the bench plan's key `key` (see the module doc); `plan` a given bench plan (checked as it is), `registered_dir`
    the works' registered plans"""
    from .benchplan import plan_for_kit
    from .cell import load_kit
    from .jigcheck import jig_check
    from .notes import assembly_notes, empty_row, serving_of
    from .reach import check_plan
    emit = on_unit or (lambda row: None)
    t0 = _cpu()
    kit = load_kit(kit_dir)
    order = mate_units(kit)
    # 1. the bench plan
    if plan is not None:
        found, rep = check_plan(kit_dir, model_dir, plan, log=log)
        plan_used = None if found else plan
    else:
        plan_used, rep = plan_for_kit(kit_dir, model_dir, key, registered_dir=registered_dir, log=log)
    refused = list((rep or {}).get("refused") or [])
    findings = [_finding(f) for f in refused]
    rows = {}
    for f in findings:
        if f["unit"] in kit["loose"] and f["unit"] not in rows:
            rows[f["unit"]] = _unit_row(f["unit"], True, False, f)
            emit(rows[f["unit"]])
    t_plan = _cpu() - t0
    # 2. the jig build, when a plan stands (its world serves the notes)
    jig, jr = {}, None
    if plan_used is not None:
        jr = jig_check(kit_dir, model_dir, log=log, world=True)
        jig = _jig_public(jr)
        for f in jr["findings"]:
            ff = _finding(f, check=f["item"])
            ff["unit"] = (jr["mates"].get(f.get("mate")) or {}).get("unit")
            findings.append(ff)
            if ff["unit"] in kit["loose"] and ff["unit"] not in rows:
                rows[ff["unit"]] = _unit_row(ff["unit"], True, False, ff)
                emit(rows[ff["unit"]])
    t_jig = _cpu() - t0 - t_plan
    not_judged = []
    for u in order:
        if u in rows:
            continue
        if plan_used is None:
            # a refusal ended the bench plan before this unit was judged (or the plan as a whole did not stand)
            rows[u] = _unit_row(u, False, False, reason="the bench plan ended at an earlier refusal")
            not_judged.append(u)
            continue
        rows[u] = _unit_row(u, True, True)
        emit(rows[u])
    units = [rows[u] for u in order]
    passed = bool(plan_used is not None and not findings and not not_judged and all(r["passed"] for r in units)
                  and len(units) == len(kit["loose"]))
    # 3. the notes: never a refusal, never read by the verdict above
    serving = {u: serving_of(rep, u) for u in order} if plan_used is not None else {}
    try:
        notes, ncost = assembly_notes(kit, model_dir, plan_used, serving, (jr or {}).get("world"))
    except Exception:  # noqa: BLE001 -- the notes are advisory: a fault of theirs leaves the verdict and empty rows
        notes = [empty_row(u) for u in order]
        ncost = {"cpu_s": None, "work": {}, "cut": [], "ik_ticks": 0}
    public = {"passed": passed, "findings": findings, "units": units, "not_judged": not_judged, "jig": jig, "notes": notes,
              "cpu_s": round(_cpu() - t0, 2)}
    hidden = {"plan": plan_used, "plan_report": rep, "rests": (plan_used or {}).get("rest"), "world": (jr or {}).get("world"),
              "cost": {"plan_cpu_s": round(t_plan, 2), "jig_cpu_s": round(t_jig, 2) if jr else None,
                       "blocking_cpu_s": round(t_plan + t_jig, 2), "notes_cpu_s": ncost["cpu_s"], "notes_work": ncost["work"],
                       "notes_cut": ncost["cut"], "notes_ik_ticks": ncost["ik_ticks"], "cpu_s": round(_cpu() - t0, 2)}}
    return {"public": public, "hidden": hidden}
