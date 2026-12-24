"""The commissioning service's development units d0, d1, d2 and its window (a maintainer's tool; the grader never runs
it).

The benches are other batches of the same fittings and pipe as the scored units: drawn over the instruction's
documented ranges (spool_sim.UNIT_RANGES), none of them a scored unit, spread so that together they hold a low, a
middle and a high value of every property (a Latin hypercube over the three units). The rule, fixed and committed
before the key was drawn:

1. Key. `draw` takes a key from os.urandom(32) (hex) and writes it with this rule and the time to the record
   (tests/hidden/dev_units.json) before any value is computed from it; it refuses when the record exists. In the
   rules below h(m) = int.from_bytes(blake2b(m, key=key, digest_size=8).digest(), "little"), frac(m) = h(m) / 2**64,
   and r is the draw's round (0 at first).
2. Units, a Latin hypercube over the six properties (f_ins, stop, torque, clear, elbow_mass, pipe_kg_m): per property
   p the range is cut into three equal strata; perm_p is the strata 0, 1, 2 sorted by h("lhs|<p>|perm|<s>|<r>"); unit
   d<i> (i = 0, 1, 2) takes stratum perm_p[i] at the place frac("lhs|<p>|pos|<i>|<r>") inside it, rounded as
   spool_sim.draw_unit rounds (2, 5, 3, 5, 3 and 3 decimals).
3. A workable bench. `check` runs the privileged reference over the real wire, as tests/review/select_set.py runs it
   (spool_grade.run_episodes, the oracle submission, the token truth, the probe lock), once on each of development
   episodes 0..N_CHECK - 1 of each unit, at the episode limit in force (tests/episode.py). A run is complete when its
   credit is 1.0 and it ended by the reference's own "done" (its end state: reference.Reference.finished), never by
   the step limit. A unit with no complete run of its N_CHECK, or fewer than MIN_COMPLETE complete runs over the three
   units, sends the whole draw to round r + 1 (rule 2 again); a draw that has failed MAX_ROUNDS rounds stops for the
   maintainers. Every run is recorded: credit, steps, how it ended, the reference's failure flag, the step it said
   done at, its phase events.
4. No separation rule: the hidden properties are continuous, and the observation's unit label says nothing of a
   unit's values.
5. Development episodes. Development episode n (0..EPISODES - 1) of unit u has the 64-bit seed
   int.from_bytes(blake2b(b"pipe_spool_push_fit_assembly commissioning|<u>|<n>", digest_size=8).digest(), "little")
   (commissiond.episode_seed). The repository test checks every one against the hidden set's seeds, every candidate
   of every draw of the selection, the numerics check's seed, the render self-test's seed and the retired practice
   grader's eight seeds.
6. The window (the commissioning window's size, the sibling tasks' line), from the complete runs of the passed check:
   - a whole run at the reference's pace on the slowest unit: per unit the mean steps of its complete runs (to the end
     of the HOLD steps after "done"), plus RESET_STEPS for staging; RUN is the largest of the three;
   - a phase tried once, from the reference's phase events of each complete run: each of the three joints (the events
     `b:fit`, `a:fit`, `e2:fit`, each the step its joint came home) ends in a locked joint, which cannot be undone, so
     it is tried once per staging and costs RESET_STEPS plus every step from step 0 to its end; PHASE is the largest
     of these phases' means over the complete runs (the last joint's, as everything precedes it);
   - the window is the smallest multiple of the cycle time (tests/episode.py EPISODE_STEPS) that holds at least
     WHOLE_RUNS whole runs (W >= WHOLE_RUNS x RUN) and in half of which any phase can be tried PHASE_TRIES times
     (W / 2 >= PHASE_TRIES x PHASE).
7. Write. `write` refuses unless the latest round passed `check`; it computes the window (rule 6) at the cycle time
   as it then stands and writes the units, the window and the service's other numbers into
   environment/commission_service/bench.json, and the units' six measured properties alone into
   environment/setup/payload/bench_units.json (what the agent is told about the benches).

    python3 -B tests/review/dev_units.py draw  --record tests/hidden/dev_units.json
    python3 -B tests/review/dev_units.py check --record tests/hidden/dev_units.json [--workers 5] [--work DIR]  (image)
    python3 -B tests/review/dev_units.py write --record tests/hidden/dev_units.json
"""

import argparse
import ast
import datetime
import hashlib
import json
import math
import multiprocessing
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
TESTS = os.path.dirname(HERE)
TASK = os.path.dirname(TESTS)
BENCH = os.path.join(TASK, "environment", "commission_service", "bench.json")
BENCH_UNITS = os.path.join(TASK, "environment", "setup", "payload", "bench_units.json")
sys.dont_write_bytecode = True

FORMAT = "pipe_spool_push_fit_assembly development units 1"
UNITS = ("d0", "d1", "d2")
N_CHECK = 8
MIN_COMPLETE = 12
MAX_ROUNDS = 2
EPISODES = 5000
RESET_STEPS = 300
WHOLE_RUNS = 6
PHASE_TRIES = 10
JOINT_PHASES = ("b:fit", "a:fit", "e2:fit")
SERVICE = {"reset_steps": RESET_STEPS, "max_benches": 2, "episodes": EPISODES, "hold": 20, "silence_s": 120}
PROPS = (("f_ins", 2), ("stop", 5), ("torque", 3), ("clear", 5), ("elbow_mass", 3), ("pipe_kg_m", 3))


def load(path):
    with open(path) as f:
        return json.load(f)


def dump(path, obj):
    with open(path + ".tmp", "w") as f:
        json.dump(obj, f, indent=1)
        f.write("\n")
    os.replace(path + ".tmp", path)


def utc_now():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def constants():
    """spool_sim's ranges, read from its source (no simulator needed to draw)."""
    src = open(os.path.join(TESTS, "spool_sim.py")).read()
    for node in ast.parse(src).body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name) \
                and node.targets[0].id == "UNIT_RANGES":
            return {"UNIT_RANGES": ast.literal_eval(node.value)}
    raise SystemExit("spool_sim.UNIT_RANGES not found")


def cycle_steps():
    src = open(os.path.join(TESTS, "episode.py")).read()
    return int(re.search(r"^EPISODE_STEPS\s*=\s*(\d+)", src, re.M).group(1))


def h(key, msg):
    return int.from_bytes(hashlib.blake2b(msg.encode(), key=bytes.fromhex(key), digest_size=8).digest(), "little")


def frac(key, msg):
    return h(key, msg) / 2.0 ** 64


def episode_seed(unit, number):
    """Rule 5 (the same function as commissiond.episode_seed)."""
    d = hashlib.blake2b(("pipe_spool_push_fit_assembly commissioning|%s|%d" % (unit, int(number))).encode(),
                        digest_size=8)
    return int.from_bytes(d.digest(), "little")


def draw_units(key, r, c):
    """Rule 2: the three units of round r."""
    units = {u: {} for u in UNITS}
    for p, nd in PROPS:
        lo, hi = c["UNIT_RANGES"][p]
        perm = sorted(range(3), key=lambda s: h(key, "lhs|%s|perm|%d|%d" % (p, s, r)))
        for i, u in enumerate(UNITS):
            units[u][p] = round(lo + (hi - lo) * (perm[i] + frac(key, "lhs|%s|pos|%d|%d" % (p, i, r))) / 3.0, nd)
    return units


# ------------------------------------------------------------------------------------------- check (task image)
def _episode(args):
    unit_id, unit, number, work = args
    sys.path.insert(0, HERE)
    import select_set as SS
    _S, G = SS._modules()
    seed = episode_seed(unit_id, number)
    w = SS.over_wire(G, {unit_id: unit}, unit_id, seed, SS.submission(work))
    return dict(w, unit=unit_id, episode=number)


def complete(run):
    return run["credit"] == 1.0 and run.get("end") == "done"


def phases(run):
    """Rule 6's phases of one run from the reference's events: {phase: steps of one try}."""
    end = {}
    for e in run.get("ref_events") or []:
        end.setdefault(str(e[0]), int(e[1]))
    return {p: RESET_STEPS + end[p] for p in JOINT_PHASES if p in end}


def window(runs, cycle):
    """Rule 6: the window from the complete runs."""
    done = [r for r in runs if complete(r)]
    per_unit = {}
    for u in UNITS:
        steps = [r["steps"] for r in done if r["unit"] == u]
        if steps:
            per_unit[u] = sum(steps) / len(steps) + RESET_STEPS
    run = max(per_unit.values())
    costs = {}
    for r in done:
        for p, v in phases(r).items():
            costs.setdefault(p, []).append(v)
    mean_cost = {p: sum(v) / len(v) for p, v in costs.items()}
    phase = max(mean_cost.values())
    need = max(WHOLE_RUNS * run, 2 * PHASE_TRIES * phase)
    w = int(math.ceil(need / cycle)) * cycle
    return {"run_per_unit": {u: round(v, 1) for u, v in per_unit.items()}, "run": round(run, 1),
            "phase_mean_cost": {p: round(v, 1) for p, v in mean_cost.items()}, "phase": round(phase, 1),
            "cycle_steps": cycle, "need": round(need, 1), "window_steps": w,
            "whole_runs_in_window": round(w / run, 2), "phase_tries_in_half": round(w / 2 / phase, 2)}


def cmd_draw(a):
    if os.path.exists(a.record):
        raise SystemExit("the development units are drawn already (%s)" % a.record)
    rec = {"format": FORMAT, "rule": "tests/review/dev_units.py (module docstring)", "drawn_utc": utc_now(),
           "key": os.urandom(32).hex(), "source": "os.urandom(32)", "round": 0, "rounds": []}
    dump(a.record, rec)                   # the key is on disk before any value is computed from it
    print("drawn: round 0", flush=True)


def cmd_check(a):
    rec = load(a.record)
    c = constants()
    while True:
        last = rec["rounds"][-1] if rec["rounds"] else None
        if last is not None and last["round"] == rec["round"] and last["status"] == "passed":
            raise SystemExit("round %d has passed already" % rec["round"])
        units = draw_units(rec["key"], rec["round"], c)
        os.makedirs(a.work, exist_ok=True)
        jobs = [(u, units[u], n, os.path.join(a.work, "%s_%d_r%d" % (u, n, rec["round"]))) for u in UNITS
                for n in range(N_CHECK)]
        with multiprocessing.get_context("spawn").Pool(a.workers, maxtasksperchild=1) as pool:
            runs = pool.map(_episode, jobs, chunksize=1)
        per_unit = {u: sum(1 for r in runs if r["unit"] == u and complete(r)) for u in UNITS}
        passed = all(v >= 1 for v in per_unit.values()) and sum(per_unit.values()) >= MIN_COMPLETE
        rec["rounds"].append({"round": rec["round"], "checked_utc": utc_now(), "units": units,
                              "episode_steps": cycle_steps(), "complete": per_unit,
                              "status": "passed" if passed else "not workable", "runs": runs})
        dump(a.record, rec)
        print("[check] round %d: complete %s: %s" % (rec["round"], per_unit, "passed" if passed else "not workable"),
              flush=True)
        if passed:
            print("[check] the window at the cycle time now (%d steps): %s" % (
                cycle_steps(), json.dumps(window(runs, cycle_steps()))), flush=True)
            return
        if rec["round"] + 1 >= MAX_ROUNDS:
            raise SystemExit("%d rounds without a workable set: the maintainers decide" % MAX_ROUNDS)
        rec["round"] += 1
        dump(a.record, rec)


def cmd_write(a):
    rec = load(a.record)
    last = rec["rounds"][-1] if rec["rounds"] else None
    if not last or last["status"] != "passed" or last["round"] != rec["round"]:
        raise SystemExit("the latest round has not passed check")
    c = constants()
    units = draw_units(rec["key"], rec["round"], c)
    assert units == last["units"]
    last["window"] = window(last["runs"], cycle_steps())       # rule 6, at the cycle time as it stands
    bench = {"units": units, "window_steps": last["window"]["window_steps"], "cycle_steps": cycle_steps()}
    bench.update(SERVICE)
    bench["draw"] = {"rule": "tests/review/dev_units.py (module docstring)", "drawn_utc": rec["drawn_utc"],
                     "round": rec["round"], "ranges": {p: list(c["UNIT_RANGES"][p]) for p, _nd in PROPS}}
    os.makedirs(os.path.dirname(BENCH), exist_ok=True)
    dump(BENCH, bench)
    told = {"what": "The three batches of the commissioning benches (units d0, d1, d2), as measured: insertion force "
                    "(f_ins, N: the O-ring's push to pass, and the friction after it), stop depth from the mouth "
                    "(stop, m), turning torque of a joint (torque, N m), radial bore clearance (clear, m), elbow mass "
                    "(elbow_mass, kg), pipe mass per metre (pipe_kg_m, kg/m).",
            "source": "measured on the three commissioning batches",
            "units": units}
    os.makedirs(os.path.dirname(BENCH_UNITS), exist_ok=True)
    dump(BENCH_UNITS, told)
    last["written_utc"] = utc_now()
    dump(a.record, rec)
    print("written: %s, %s; window %s" % (os.path.relpath(BENCH, TASK), os.path.relpath(BENCH_UNITS, TASK),
                                          json.dumps(last["window"])))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name, fn in (("draw", cmd_draw), ("check", cmd_check), ("write", cmd_write)):
        sp = sub.add_parser(name)
        sp.add_argument("--record", required=True)
        sp.add_argument("--workers", type=int, default=5)
        sp.add_argument("--work", default="/tmp/spool_dev_units", help="check: a scratch folder for the oracle runs")
        sp.set_defaults(fn=fn)
    a = ap.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
