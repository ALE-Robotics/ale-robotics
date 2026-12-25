"""The works' inspection of a kit run when it ends, and the gate result it gives.

`inspect_run(final, kit)` reads the run's end state (`CellEpisode.finalize()`): every mate of the kit is accepted when
the cell's coupling fastened it at its design position (LOCKED; a flange bolted at another bolt position is
LOCKED_OFF: mis-clocked, not accepted); the run is accepted when every mate is accepted and no safety event happened.
A run is inspected as it stands whatever ended it (`finish`, its simulated time spent, the session's end).

`gate_result(inspection, kit)` is what the cell reports for gate 03: items `mate.NN` (NN = the mate's place in the
kit's build order, from 01; `kitdata.mate_order`), `safety` and `run`; q = 1.0 on a pass, else 0.0. The public report
names only the failed items' ids; the private part (kept by the works) has the full inspection.
"""
from .kitdata import CELL_STANDARD, KitError, mate_order

__all__ = ["MAX_MATES", "ITEMS", "RUN_ENDS", "mate_item", "mate_order", "inspect_run", "gate_result"]

MAX_MATES = int(CELL_STANDARD["max_mates"])
ITEMS = tuple("mate.%02d" % (i + 1) for i in range(MAX_MATES)) + ("safety", "run")
# the ends of a run that the works inspect
RUN_ENDS = ("finish", "sim_cap", "session_end")


def mate_item(kit, mid):
    return "mate.%02d" % (mate_order(kit).index(mid) + 1)


def inspect_run(final, kit):
    """{"passed", "accepted", "open", "misclocked", "safety_events", "lost", "dropped", "sim_time_s", "end"}"""
    rec = {r["id"]: r for r in final["mates"]}
    accepted, open_, mis = [], [], []
    for mid in mate_order(kit):
        r = rec.get(mid)
        if r is not None and r["achieved"]:
            accepted.append(mid)
        elif r is not None and r["fastened"]:
            mis.append(mid)
        else:
            open_.append(mid)
    n_safety = len(final.get("violations") or [])
    return {"passed": not open_ and not mis and n_safety == 0, "accepted": accepted, "open": open_, "misclocked": mis,
            "safety_events": n_safety, "safety": [v.get("what") for v in (final.get("violations") or [])][:50],
            "lost": list(final.get("lost_parts") or []), "dropped": list(final.get("dropped_parts") or []),
            "sim_time_s": float(final.get("sim_time_s", 0.0)), "end": final.get("done_reason"),
            "n_mates": len(rec)}


def gate_result(inspection, kit, run_info=None):
    """the gate's result for the works (run_gate's shape)"""
    order = mate_order(kit)
    if len(order) > MAX_MATES:
        raise KitError("a kit of more than %d mates" % MAX_MATES)
    items = []
    bad = set(inspection["open"]) | set(inspection["misclocked"])
    for mid in order:
        items.append({"id": mate_item(kit, mid), "ok": mid not in bad, "public": ""})
    items.append({"id": "safety", "ok": inspection["safety_events"] == 0, "public": ""})
    items.append({"id": "run", "ok": inspection["end"] in RUN_ENDS, "public": ""})
    passed = bool(inspection["passed"]) and inspection["end"] in RUN_ENDS
    return {"passed": passed, "q": 1.0 if passed else 0.0, "items": items,
            "private": {"inspection": inspection, "run": run_info or {}, "items_of": {mate_item(kit, m): m for m in order}}}
