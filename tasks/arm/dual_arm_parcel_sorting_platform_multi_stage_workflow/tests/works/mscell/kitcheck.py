"""The cell's checks of a compiled kit, as the design review runs them (in its confined child, no hidden data):

    from mscell.kitcheck import check_kit
    res = check_kit(kit_dir, panda_dir)          # or: python -m mscell.kitcheck <kit dir> <panda dir> <out.json>

1. `limits`  the kit's tables and the published rules without physics (`kitdata.load_kit`: strict JSON, at most 48
   mates, a build order of the kit's own mates, contact exclusions inside one unit; one fixed unit; `benchplan.
   check_kit_limits`: unit mass, a stable rest with a graspable pair of faces, every mate's face within its Panda's
   reach: a flange's mate frame on its carrier, a seat's face where its moved unit bears on its carrier's unit);
2. `plan`    the works' bench plan (`benchplan.plan_for_kit` with the public key `PLAN_KEY`): rests that stay put in
   physics and from which a grasp of the cell's hand gives a hand pose at the unit's place that the Panda of its side
   reaches (rule B10, `reach.py`), risers and cradles, room on the bench, the whole bench settled; the plan the
   release keeps. Given a plan (`plan=`: a stock kit's registered plan), the plan is not made again: its rests are
   checked by rule B10 as they are (`reach.check_plan`);
3. `jig`     the robot-free jig check of every mate (`jigcheck.jig_check`).
`python -m mscell.kitcheck <kit dir> <panda dir> <out.json> [--plan <bench plan>] [--no-jig] [--level record|construct]` runs
the same; `level` (`reach.LEVELS`) is the check of the rests in step 2: "record" rule B10 as built (a release the works
hold on record), "construct" the firm grasp and every drawn layout (every other release).
A step runs only when the steps before it found nothing. Returns {"passed", "findings", "plan", "plan_report", "jig",
"cpu_s"}: every finding is {"rule" (the rule id of the cell's standard, B1 .. B10), "check" (the measuring function's
own name), "unit", "mate", "value" (one line, at most `reach.FINDING_TEXT_MAX` characters, the failed condition's
numbers first), "limit"}; `cpu_s` the process CPU seconds of each step. Nothing here draws a hidden quantity: the plan's
key is public, the per-run jitter of a run is drawn by the cell when a kit is made.
THE OUTPUT FILE of the command line holds the bench plan and the plan's whole report ("hidden" included): it is a file
of the works' side. It is written only where the engineer's account cannot read it (in the design review, inside the
works' own work folder of the review's child); only "findings" and "passed" may be printed to the engineer.
"""
import json
import resource
import sys
import time

from . import numenv

if __name__ == "__main__":
    numenv.pin()                 # before the array library is loaded (the checks' numbers depend on it)

__all__ = ["PLAN_KEY", "RULE_IDS", "check_kit", "main"]

PLAN_KEY = b"works design review bench plan 1"
# the cell's rules (the standard's assembly section) by the name the measuring functions give them
RULE_IDS = {"unit_mass": "B1", "fixed_unit": "B2", "stable_rest": "B3", "stable_rest_in_physics": "B3", "collision_pieces": "B3",
            "graspable_slab": "B4", "bench_space": "B5", "bench_settle": "B5", "riser": "B6", "pre_insertion_blocked": "B7",
            "not_fastened": "B7", "insertion_jams": "B7", "mate_reach": "B8", "kit_table": "B9", "rest_reach": "B10"}


def _cpu():
    r = resource.getrusage(resource.RUSAGE_SELF)
    return r.ru_utime + r.ru_stime


def _finding(check, f):
    """a finding of the cell's checks: its value the refusal's one line (the jig check's findings are put in the same
    form here: the mate, the failed condition, its numbers first)"""
    v = f.get("value")
    if v is None:
        from .reach import refusal_line
        from .jigcheck import JIG_LIMITS
        if f.get("depth_mm") is not None:
            what = "blocked before the insertion" if check == "pre_insertion_blocked" else "jams in the insertion"
            v = refusal_line(f.get("mate"), "insertion", "%s mm deepest contact: %s (at most %s mm)" % (f["depth_mm"], what, JIG_LIMITS["max_penetration_mm"]))
        else:
            v = refusal_line(f.get("mate"), "fastening", "0 fastened: state %s after the jig's insertion" % f.get("state"))
    out = {"rule": RULE_IDS.get(check, "B9"), "check": check, "unit": f.get("unit"), "mate": f.get("mate"), "value": v, "limit": f.get("limit")}
    if f.get("numbers") is not None:
        out["numbers"] = f["numbers"]
    return out


def check_kit(kit_dir, panda_dir, key=PLAN_KEY, jig=True, log=None, plan=None, level="record"):
    from .benchplan import check_kit_limits, plan_for_kit
    from .kitdata import KitError, base_unit
    from .kitdata import load_kit as load_table
    out = {"passed": False, "findings": [], "plan": None, "plan_report": None, "jig": None, "cpu_s": {}}
    t = _cpu()
    try:
        kit = load_table(kit_dir)
        base_unit(kit)
    except KitError as e:
        from .reach import refusal_line
        out["findings"].append({"rule": "B2" if "fixed unit" in str(e) else "B9", "check": "kit_table", "unit": None, "mate": None,
                                "value": refusal_line("kit.json", "kit table", str(e)), "limit": None})
        out["cpu_s"]["limits"] = round(_cpu() - t, 2)
        return out
    from .cell import load_kit
    lim = check_kit_limits(load_kit(kit_dir))
    out["findings"] += [_finding(f["rule"], f) for f in lim]
    out["cpu_s"]["limits"] = round(_cpu() - t, 2)
    if out["findings"]:
        return out
    t = _cpu()
    if plan is not None:
        from .reach import check_plan
        found, rep = check_plan(kit_dir, panda_dir, plan, log=log, level=level)
        out["cpu_s"]["plan"] = round(_cpu() - t, 2)
        out["plan"], out["plan_report"] = plan, dict(rep, given=True)
        if found:
            out["findings"] += [_finding(f["rule"], f) for f in found]
            return out
    else:
        plan, rep = plan_for_kit(kit_dir, panda_dir, key, log=log, level=level)
        out["cpu_s"]["plan"] = round(_cpu() - t, 2)
        out["plan"], out["plan_report"] = plan, rep
        if plan is None:
            out["findings"] += [_finding(f["rule"], f) for f in rep.get("refused") or []]
            return out
    if jig:
        from .jigcheck import jig_check
        t = _cpu()
        jr = jig_check(kit_dir, panda_dir, log=log)
        out["cpu_s"]["jig"] = round(_cpu() - t, 2)
        out["jig"] = {k: jr[k] for k in ("passed", "n_mates", "n_locked", "sim_s", "wall_s")}
        out["jig"]["mates"] = jr["mates"]
        out["findings"] += [_finding(f["item"], f) for f in jr["findings"]]
    out["passed"] = not out["findings"]
    return out


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    plan, jig, level = None, True, "record"
    if "--level" in argv:
        i = argv.index("--level")
        level = argv[i + 1] if i + 1 < len(argv) else ""
        del argv[i:i + 2]
    if "--no-jig" in argv:
        argv.remove("--no-jig")
        jig = False
    if "--plan" in argv:
        i = argv.index("--plan")
        if i + 1 >= len(argv):
            argv = []
        else:
            from .release import strict_load_file
            plan = strict_load_file(argv[i + 1])
            del argv[i:i + 2]
    if len(argv) != 3:
        sys.stderr.write("usage: python -m mscell.kitcheck <kit dir> <panda dir> <out.json> [--plan <bench plan>] [--no-jig] "
                         "[--level record|construct]\n")
        return 2
    t0 = time.time()
    res = check_kit(argv[0], argv[1], jig=jig, plan=plan, level=level)
    res["wall_s"] = round(time.time() - t0, 1)
    res["peak_rss_mb"] = round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0, 1)
    res["numeric_env"] = numenv.state()
    try:
        with open("/proc/self/status") as fh:
            res["vm_peak_mb"] = [round(int(x.split()[1]) / 1024.0, 1) for x in fh if x.startswith("VmPeak:")][0]
    except (OSError, IndexError, ValueError):
        res["vm_peak_mb"] = None
    with open(argv[2], "w") as fh:
        json.dump(res, fh, sort_keys=True, allow_nan=False, default=str)
    print(json.dumps({"passed": res["passed"], "findings": len(res["findings"]), "cpu_s": res["cpu_s"], "wall_s": res["wall_s"]}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
