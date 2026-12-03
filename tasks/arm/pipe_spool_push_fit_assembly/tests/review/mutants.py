"""Mutants of the privileged reference and degenerate controllers (a maintainer's tool; the grader never runs it).
They check that the declared end leaks no credit: a controller that stops short and says done scores what the cell
then holds, and nothing tells it more.

    python3 -B tests/review/mutants.py --who joint1_then_done two_then_done twist_turned on_bench never_done \\
        done_in_air hold_still done_at_0 random_steps --out DIR/mutants.json [--workers 5]
        [--episodes tests/hidden/episodes.json] [--limit N]                                        (task image)

Each runs on every episode of the episode file (by default the fixed hidden set) over the real wire, as
tests/review/select_set.py runs the reference (spool_grade.run_episodes, the token truth, the probe lock): the oracle
submission with the mutant in place of the reference (mutant_main.py), so a mutant's motions are the reference's up to
its error. The mutants (the reference with one error of stated kind; each says done when its own job ends, never on
the true state, and never after one of its phases failed):
- joint1_then_done: the first joint (B into the held elbow), then the reference's set-down, then done;
- two_then_done: two joints (B, then A's banded end), then the set-down, then done;
- twist_turned: the whole job with the other elbow turned 180 deg from the order's twist, then the set-down and done;
- on_bench: the whole job, but after the first joint the held elbow is turned TILT about the world's y axis (pipe B,
  in its outlet, then points down) and lowered until B's lower end rests on the bench, and A is pushed home in
  that pose (the second joint is made on a support: B rests on the bench); then the elbow is lifted and turned back,
  the third joint made in the air, the set-down and done;
- never_done: the whole job except the set-down; it holds the finished spool in the air to the step limit and never
  says done;
- done_in_air: the whole job except the set-down; it says done as soon as its third joint is home and the left hand
  has let go, the spool still in the right hand.
Degenerates: hold_still (both arms still to the limit), done_at_0 (done on the first step), random_steps (random
Cartesian steps of at most 1 mm, the grippers random, to the limit).
"""

import argparse
import json
import multiprocessing
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
TESTS = os.path.dirname(HERE)
TASK = os.path.dirname(TESTS)
sys.dont_write_bytecode = True
os.environ.setdefault("MUJOCO_GL", "osmesa")
MUTANTS = ("joint1_then_done", "two_then_done", "twist_turned", "on_bench", "never_done", "done_in_air")
DEGENERATE = ("hold_still", "done_at_0", "random_steps")
TILT = 0.35                                   # on_bench: the held elbow's turn about world y (rad, 20 deg)


class Proxy(object):
    """The world as a mutant believes it: attributes in `over` replace the true ones."""

    def __init__(self, w, over):
        object.__setattr__(self, "_w", w)
        object.__setattr__(self, "_over", over)

    def __getattr__(self, k):
        o = object.__getattribute__(self, "_over")
        if k in o:
            return o[k]
        return getattr(object.__getattribute__(self, "_w"), k)


MAIN_SRC = """import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import json
WHO = os.environ["SPOOL_MUTANT"]
if WHO in %r:
    import random
    rng = random.Random(7)
    print("READY", flush=True)
    for line in sys.stdin:
        m = json.loads(line)
        if m["type"] == "reset":
            print(json.dumps({"ok": True}), flush=True)
        elif m["type"] == "act":
            a = {"l": [0.0] * 6 + [-1.0], "r": [0.0] * 6 + [-1.0], "cams": 0}
            if WHO == "done_at_0":
                a["done"] = True
            elif WHO == "random_steps":
                a = {s: [rng.uniform(-0.00057, 0.00057) for _ in range(3)]
                     + [rng.uniform(-0.005, 0.005) for _ in range(3)] + [rng.uniform(-1, 1)] for s in ("l", "r")}
                a["cams"] = 0
            print(json.dumps({"action": a}), flush=True)
        else:
            print(json.dumps({"ok": True}), flush=True)
            break
    sys.exit(0)
import numpy as np
import spool_sim as S
import reference as R
import mutant
R.Reference = mutant.make(WHO, np, S, R)
import oracle_main
oracle_main.main()
""" % (DEGENERATE,)


def make(who, np, S, R):
    """The reference class with mutant `who`'s error (used inside the oracle submission by mutant_main.py)."""
    Base = R.Reference                            # the reference itself (mutant_main.py then puts Ref in its place)

    class Ref(Base):
        def __init__(self, ep):
            Base.__init__(self, ep)
            if who == "twist_turned":
                w = self.w
                self.w = Proxy(w, {"episode": dict(w.episode, twist_deg=(int(w.episode["twist_deg"]) + 180) % 360)})

        def finished(self):                       # a mutant never reads the end state from the truth
            return False

        def job(self):
            self.upright("r", 0)
            self.upright("l", 1)
            self.take_e1()
            self.keep("r")
            self.fit_b()
            self.let_go("l")
            if who == "joint1_then_done":
                self.set_down()
                return
            if who == "on_bench":                 # B down onto the bench, the elbow held: A goes in on a support
                arm = self.w.arms["r"]
                p0, R0 = arm.pos(), arm.R()
                self.release("r")
                self.move("r", p0, S.axis_angle_mat(np.array([0.0, TILT, 0.0])) @ R0, R.CLOSE, tol=0.01, rtol=0.06,
                          max_steps=300, vmax=0.01, name="r:tilt", rstep=0.02)
                Rt = arm.R()

                def lower():
                    self.step(r=self.servo("r", arm.pos() - np.array([0, 0, 0.004]), Rt, R.CLOSE))
                def b_down():                     # B's lower end rests on the bench (the true pose)
                    zs = [float(self.w.pipe_end("B", sg)[0][2]) for sg in (1, -1)]
                    return min(zs) <= S.TABLE_Z + S.R_PIPE + 0.0005 and "B" in self.w._touching()
                self.run_until(lower, b_down, 120, "r:lower")
                self.keep("r")
            self.fit_a()
            self.let_go("l")
            if who == "on_bench":                 # lift the elbow and turn it back to the station
                arm = self.w.arms["r"]
                self.release("r")
                self.move("r", arm.pos() + np.array([0.0, 0.0, 0.06]), arm.R(), R.CLOSE, tol=0.01, rtol=0.05,
                          max_steps=80, vmax=0.01, name="r:lift")
                self.move("r", p0, R0, R.CLOSE, tol=0.006, rtol=0.04, max_steps=300, vmax=0.01, name="r:untilt",
                          rstep=0.02)
                self.keep("r")
            if who == "two_then_done":
                self.set_down()
                return
            self.fit_e2()
            self.let_go("l")
            if who in ("never_done", "done_in_air"):
                return
            self.set_down()

        def run(self):
            try:
                self.job()
            except R.Failed as exc:
                self.failed = True
                self.events.append(("failed", str(exc), self.t))
            if who != "never_done" and not self.failed:
                self.declared = self.t
                self.events.append(("done", self.t))
                act = {"l": self.holding("l"), "r": self.holding("r"), "cams": 0, "done": True}
                self.ep.step(act)
            while True:
                self.step()

    return Ref


def mutant_submission(work):
    sys.path.insert(0, HERE)
    import select_set as SS
    SS.submission(work)
    src = open(os.path.abspath(__file__)).read()
    with open(os.path.join(work, "mutant.py"), "w") as f:     # this file: Proxy and make()
        f.write(src)
    with open(os.path.join(work, "mutant_main.py"), "w") as f:
        f.write(MAIN_SRC)
    run = open(os.path.join(work, "run.sh")).read().replace("oracle_main.py", "mutant_main.py")
    with open(os.path.join(work, "run.sh"), "w") as f:
        f.write(run)
    return work


def run_one(args):
    who, uid, unit, seed, work = args
    sys.path.insert(0, HERE)
    import select_set as SS
    _S, G = SS._modules()
    os.environ["SPOOL_MUTANT"] = who
    t0 = time.monotonic()
    w = SS.over_wire(G, {uid: unit}, uid, seed, mutant_submission(work))
    keys = ("credit", "steps", "end", "joints_home", "joints_counted", "shape_ok", "twist_err_deg", "reason",
            "ref_failed", "ref_declared", "ref_events")
    out = {k: w.get(k) for k in keys}
    out.update(who=who, unit=uid, declared=w.get("end") == "done", at_limit=w.get("end") == "limit",
               wall_s=round(time.monotonic() - t0, 1))
    out["ref_events"] = (out["ref_events"] or [])[-8:]
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--who", nargs="+", required=True, choices=MUTANTS + DEGENERATE)
    ap.add_argument("--episodes", default=os.path.join(TESTS, "hidden", "episodes.json"))
    ap.add_argument("--out", required=True)
    ap.add_argument("--workers", type=int, default=5)
    ap.add_argument("--limit", type=int, default=0, help="the first N episodes only (a smoke run)")
    a = ap.parse_args()
    units = json.load(open(os.path.join(TESTS, "units.json")))["units"]
    eps = json.load(open(a.episodes))["episodes"]
    if a.limit:
        eps = eps[:a.limit]
    jobs = [(who, e["unit"], units[e["unit"]], int(e["seed"]), "/tmp/mut_%s_%d" % (who, i))
            for who in a.who for i, e in enumerate(eps)]
    with multiprocessing.get_context("spawn").Pool(a.workers, maxtasksperchild=1) as pool:
        runs = pool.map(run_one, jobs, chunksize=1)
    summary = {}
    for who in a.who:
        rs = [r for r in runs if r["who"] == who]
        summary[who] = {"mean": round(sum(r["credit"] for r in rs) / len(rs), 4), "n": len(rs),
                        "credits": [r["credit"] for r in rs],
                        "declared": sum(1 for r in rs if r["declared"]),
                        "at_limit": sum(1 for r in rs if r["at_limit"])}
        print(who, json.dumps(summary[who]), flush=True)
    json.dump({"summary": summary, "runs": runs}, open(a.out, "w"), indent=1)


if __name__ == "__main__":
    main()
