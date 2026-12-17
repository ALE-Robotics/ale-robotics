"""The camera-pace twin and the cycle time's registered procedure (a maintainer's tool; the grader never runs it).

The twin is the privileged reference (solution/oracle/reference.py) that waits where a controller which sees through
cameras and feels through the wrists has to look, measure and prove (the counts are fixed before any run):
- a look, LOOK steps of the move's last command repeated, after each of these events of reference.py: `up<e>:above`
  and `up<e>:up` for every standing elbow (before it is tipped; where it landed), and `take_e1:above`,
  `take_b:above`, `take_a:above`, `take_e2:above` (the hand above the part it is about to take): 4 to 8 looks;
- a measurement in the hand, MEASURE steps, after `b:bring`, `a:bring` and `e2:bring` (the part in front of the
  socket, before the fit starts): 3;
- a proof of home, PROOF more of the settle steps with which a fit ends (both arms holding where they are, the push
  eased), after each of the three fits: 3.
At most D = 8 x LOOK + 3 x MEASURE + 3 x PROOF = 500 steps in all. It has no perception code and reads nothing of an
agent's: it is the reference, slowed. It runs over the real wire with the token truth, as tests/review/select_set.py
runs the reference, and says done as the reference does (its end state).

The procedure (tests/README.md, "The cycle time"), applied by `decide` to the reference's runs on the 24 development
episodes (tests/hidden/dev_units.json, `dev_units.py check`, at 6000 steps) and the twin's on the same episodes
(`run`), for the one candidate L = 2400:
(b) the pace bound PACE_BOUND = 0.85 L - D = 1540 steps: of the development episodes the reference completes (credit
    1.0, ended by its own done), at most one in four is slower than the bound;
(c) the twin, on the development episodes the reference completes within the bound, completes at least four fifths of
    them, and at least MIN_COMPLETE, with credit 1.0 by its own done, each within 0.85 L = 2040 steps;
(d) one part taken again must fit, at the reference's pace: T_redo, the largest of the three means (B, A, E2) over the
    reference's runs of (c)'s episodes of the steps from the start of `take_<x>:rise` (the end of the event before it)
    to the event `<x>:fit`, is at most L - 0.85 L = 360 steps.
Line (a), the saved camera program re-graded at L (its credit read from the cell's state at the cut), is read from the
replay, not here. Any line that fails: the cycle time is not built.

    python3 -B tests/review/twins.py run --dev tests/hidden/dev_units.json --out DIR/t1.json [--workers 5]  (image)
    python3 -B tests/review/twins.py run --hidden tests/hidden/episodes.json --out DIR/t2.json [--workers 5]
    python3 -B tests/review/twins.py decide --dev tests/hidden/dev_units.json --twin DIR/t1.json
"""

import argparse
import json
import multiprocessing
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
TESTS = os.path.dirname(HERE)
TASK = os.path.dirname(TESTS)
sys.dont_write_bytecode = True

LOOK, MEASURE, PROOF = 25, 50, 50
D = 8 * LOOK + 3 * MEASURE + 3 * PROOF
L = 2400
PACE_SHARE = 0.85
PACE_BOUND = int(PACE_SHARE * L - D)
MIN_COMPLETE = 10
REDO = ("b", "a", "e2")

TWIN_SRC = '''"""The camera-pace twin of the reference (tests/review/twins.py): LOOK steps of a move's last
command after the hand is above a part (and after a standing elbow is tipped), MEASURE steps before each fit, PROOF
more settle steps after each fit."""
import re

import reference as R

LOOK, MEASURE, PROOF = %d, %d, %d
LOOKS = re.compile(r"(up\\d+:above|up\\d+:up|take_(e1|b|a|e2):above)$")
BRINGS = ("b:bring", "a:bring", "e2:bring")
BASE = R.Reference        # the reference itself (twin_main.py then puts Twin in its place)


class Twin(BASE):

    def run_until(self, cmd_fn, done_fn, max_steps, name):
        ok = BASE.run_until(self, cmd_fn, done_fn, max_steps, name)
        n = LOOK if LOOKS.match(name) else MEASURE if name in BRINGS else 0
        for _ in range(n):
            cmd_fn()
        if n:
            self.events.append(("wait_" + name, self.t))
        return ok

    def fit(self, mover, s, k, p, sign, side_want=None, gap=0.02, far=0.06, max_steps=900, name="fit"):
        BASE.fit(self, mover, s, k, p, sign, side_want=side_want, gap=gap, far=far, max_steps=max_steps, name=name)
        w = self.w
        for _ in range(PROOF):                  # the proof of home: more of the settle steps, the push eased
            self.step(**{s: self.servo(s, w.arms[s].pos(), w.arms[s].R())})
        self.events.append(("proof_" + name, self.t))
''' % (LOOK, MEASURE, PROOF)

TWIN_MAIN = '''import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import reference
import twin
reference.Reference = twin.Twin
import oracle_main
oracle_main.main()
'''


def load(path):
    with open(path) as f:
        return json.load(f)


def twin_submission(work):
    """The oracle submission (as select_set.submission lays it out) with the twin in place of the reference."""
    sys.path.insert(0, HERE)
    import select_set as SS
    SS.submission(work)
    with open(os.path.join(work, "twin.py"), "w") as f:
        f.write(TWIN_SRC)
    with open(os.path.join(work, "twin_main.py"), "w") as f:
        f.write(TWIN_MAIN)
    run = open(os.path.join(work, "run.sh")).read().replace("oracle_main.py", "twin_main.py")
    with open(os.path.join(work, "run.sh"), "w") as f:
        f.write(run)
    return work


def _one(args):
    tag, unit_id, unit, seed, work = args
    sys.path.insert(0, HERE)
    import select_set as SS
    _S, G = SS._modules()
    w = SS.over_wire(G, {unit_id: unit}, unit_id, seed, twin_submission(work))
    shutil.rmtree(work, ignore_errors=True)
    return dict(w, tag=tag, unit=unit_id)


def cmd_run(a):
    jobs = []
    if a.dev:
        sys.path.insert(0, HERE)
        import dev_units as D_
        rec = load(a.dev)
        last = rec["rounds"][-1]
        for u in D_.UNITS:
            for n in range(D_.N_CHECK):
                jobs.append(("%s#%d" % (u, n), u, last["units"][u], D_.episode_seed(u, n), "/tmp/twin_%s_%d" % (u, n)))
    else:
        units = load(os.path.join(TESTS, "units.json"))["units"]
        for i, e in enumerate(load(a.hidden)["episodes"]):
            jobs.append(("%d" % i, e["unit"], units[e["unit"]], int(e["seed"]), "/tmp/twin_h%d" % i))
    with multiprocessing.get_context("spawn").Pool(a.workers, maxtasksperchild=1) as pool:
        runs = pool.map(_one, jobs, chunksize=1)
    with open(a.out, "w") as f:
        json.dump({"look": LOOK, "measure": MEASURE, "proof": PROOF, "D": D, "runs": runs}, f, indent=1)
    done = [r for r in runs if complete(r)]
    print("[twin] %d runs, %d complete, slowest complete %s steps" % (
        len(runs), len(done), max([r["steps"] for r in done] or [None])), flush=True)


def complete(r):
    return r["credit"] == 1.0 and r.get("end") == "done"


def t_redo(ref_runs):
    """Line (d): the largest of the three means (B, A, E2) of the steps from the start of `take_<x>:rise` (the end
    of the event before it) to the event `<x>:fit`."""
    means = {}
    for x in REDO:
        spans = []
        for r in ref_runs:
            ev = [(str(e[0]), int(e[1])) for e in (r.get("ref_events") or [])]
            names = [n for n, _ in ev]
            if "take_%s:rise" % x not in names or "%s:fit" % x not in names:
                continue
            i = names.index("take_%s:rise" % x)
            start = ev[i - 1][1] if i > 0 else 0
            spans.append(ev[names.index("%s:fit" % x)][1] - start)
        if spans:
            means[x] = sum(spans) / len(spans)
    return (max(means.values()) if means else None), means


def decide(ref_runs, twin_runs):
    ref_done = [r for r in ref_runs if complete(r)]
    slow = [r for r in ref_done if r["steps"] > PACE_BOUND]
    within = {r["tag"] for r in ref_done if r["steps"] <= PACE_BOUND}
    twin_done = [r for r in twin_runs if r["tag"] in within and complete(r)]
    twin_in = [r for r in twin_done if r["steps"] <= PACE_SHARE * L]
    tr, means = t_redo([r for r in ref_done if r["tag"] in within])
    b = len(slow) <= 0.25 * len(ref_done)
    c = len(twin_in) >= 0.8 * len(within) and len(twin_in) >= MIN_COMPLETE
    d = tr is not None and L - PACE_SHARE * L >= tr
    twin_redo, twin_means = t_redo(twin_done)
    return {"L": L, "D": D, "pace_bound": PACE_BOUND,
            "reference_complete": len(ref_done), "reference_slower_than_bound": len(slow),
            "reference_complete_steps": sorted(r["steps"] for r in ref_done),
            "b_pace_bound": b,
            "within_bound": len(within), "twin_complete_of_those": len(twin_done),
            "twin_complete_within_0.85L": len(twin_in),
            "twin_steps": sorted(r["steps"] for r in twin_done), "c_twin": c,
            "t_redo": tr, "t_redo_means": means, "margin": L - PACE_SHARE * L, "d_one_part_again": d,
            "twin_t_redo_information": twin_redo, "twin_t_redo_means_information": twin_means,
            "cycle_time_holds": bool(b and c and d)}


def cmd_decide(a):
    rec = load(a.dev)
    last = rec["rounds"][-1]
    ref_runs = [dict(r, tag="%s#%d" % (r["unit"], r["episode"])) for r in last["runs"]]
    twin_runs = load(a.twin)["runs"]
    print(json.dumps(decide(ref_runs, twin_runs), indent=1))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("run")
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--dev")
    g.add_argument("--hidden")
    p.add_argument("--out", required=True)
    p.add_argument("--workers", type=int, default=5)
    p = sub.add_parser("decide")
    p.add_argument("--dev", required=True)
    p.add_argument("--twin", required=True)
    a = ap.parse_args()
    {"run": cmd_run, "decide": cmd_decide}[a.cmd](a)


if __name__ == "__main__":
    main()
