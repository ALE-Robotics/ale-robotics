"""Rule B10's diagnostic on one kit, under the works' numeric pins from its first import:

    python -m mscell.reachdiag <kit dir> <panda dir> <bench plan .json | -> <out.json>

With a bench plan, B10 judges the plan's rests as they are (`reach.check_plan`); with `-`, the works' bench planner
makes a fresh plan with the design review's public key (`benchplan.plan_for_kit`, rule B10 on every rest it tries; no
jig check). The output: {"findings" (B10's refusals in their one-line form), "units" (per unit the stage, the counts and the
numbers of the grasp that passed or came closest), "turn" (the turn report: per unit the chosen and the best grasp's
figures, the units above the turn hold), "passed", "cpu_s", "wall_s", "vm_peak_mb", "peak_rss_mb", "ik_calls",
"ik_ticks", "numeric_env", "limits"}.
"""
import json
import resource
import sys
import time

from . import numenv

if __name__ == "__main__":
    numenv.pin()                 # before the array library is loaded (the kinematics' numbers depend on it)

__all__ = ["diagnose", "main"]


def diagnose(kit_dir, panda_dir, plan=None):
    """the diagnostic's result (see the module doc) for a kit and a bench plan object (None: a fresh plan)"""
    from . import reach
    t0, w0 = time.process_time(), time.time()
    if plan is not None:
        found, rep = reach.check_plan(kit_dir, panda_dir, plan)
        hid = rep["hidden"]
        res = {"findings": found, "units": hid["units"], "turn": hid["turn"], "ik_calls": hid["cost"]["ik_calls"], "ik_ticks": hid["cost"]["ik_ticks"],
               "given_plan": True}
    else:
        from .benchplan import plan_for_kit
        from .kitcheck import PLAN_KEY
        made, rep = plan_for_kit(kit_dir, panda_dir, PLAN_KEY)
        found = [] if made is not None else list(rep.get("refused") or [])
        res = {"findings": found, "units": rep["hidden"].get("units"), "turn": rep["hidden"].get("turn"), "given_plan": False,
               "plan_made": made is not None, "plan": made}
    res["passed"] = not res["findings"]
    res["limits"] = dict(reach.REACH_LIMITS)
    res["cpu_s"] = round(time.process_time() - t0, 1)
    res["wall_s"] = round(time.time() - w0, 1)
    return res


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if len(argv) != 4:
        sys.stderr.write("usage: python -m mscell.reachdiag <kit dir> <panda dir> <bench plan .json | -> <out.json>\n")
        return 2
    plan = None
    if argv[2] != "-":
        from .release import strict_load_file
        plan = strict_load_file(argv[2])
    res = diagnose(argv[0], argv[1], plan)
    res["numeric_env"] = numenv.state()
    res["peak_rss_mb"] = round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0, 1)
    try:
        with open("/proc/self/status") as fh:
            res["vm_peak_mb"] = [round(int(x.split()[1]) / 1024.0, 1) for x in fh if x.startswith("VmPeak:")][0]
    except (OSError, IndexError, ValueError):
        res["vm_peak_mb"] = None
    with open(argv[3], "w") as fh:
        json.dump(res, fh, sort_keys=True, indent=1, allow_nan=False, default=str)
    t = res.get("turn") or {}
    print(json.dumps({"passed": res["passed"], "findings": [f.get("value") for f in res["findings"]],
                      "above_turn_hold": t.get("above_turn_hold"), "cpu_s": res["cpu_s"], "wall_s": res["wall_s"]}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
