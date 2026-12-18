"""The commissioning service's development bays d0, d1, d2 and their development episodes (a maintainer's tool; the
grader never runs it).

The benches are other bays of the same series as the scored bays: draws of the same bay generator
(shelf_world.draw_unit), none of them a scored bay, chosen so that together they show the series: every product
class, a bay with one class on two shelves and one without, three lane spacings, three depths and three top-board
heights from the three thirds of their ranges. Each bay has EPISODES development episodes, of the graded kind (the
public filter: the tote alone is not enough, a strategy that reads a unit only once it is out of its lane restocks
every lane) and admitted by the privileged reference over the wire as the scored episodes are. The rule, fixed and
committed before the key was drawn:

1. Key. `draw` takes a key from os.urandom(32) (hex) and writes it with this rule and the time to the record
   (tests/hidden/dev_units.json) before any value is computed from it; it refuses when the record exists. In the
   rules below h(m) = int.from_bytes(blake2b(m, key=key, digest_size=8).digest(), "little"), and r is the draw's
   round (0 at first).
2. Candidates. Candidate j of round r (j = 0 .. N_CANDIDATES - 1) is shelf_world.draw_unit(h("unit|<j>|<r>")): a
   bay as the generator of the scored bays draws it.
3. Coverage. d0, d1, d2 are the candidates a < b < c of the lexicographically smallest index triple for which all
   five hold: (i) every one of the four product classes (shelf_world.KINDS) is carried by at least one of the three;
   (ii) at least one of the three has two shelves of one class and at least one has not; (iii) the three lane
   spacings lie in three different thirds of 0.115 to 0.13 m; (iv) the three usable depths lie in three different
   thirds of 0.24 to 0.28 m; (v) the three top boards' heights (shelf 2's board) lie in three different thirds of the
   range from the lowest to the highest top board among the round's N_CANDIDATES candidates. A value on a third's
   upper edge belongs to the higher third (the range's top to the third third). No triple among the candidates:
   round r + 1.
4. Separation. If a bench has the classes of a scored bay (tests/units.json) on the same shelves and lies within
   SEPARATION of the range of that bay in both lane spacing and depth, the draw goes to round r + 1. Recorded.
5. Candidate episodes. Candidate i (i = 0, 1, 2, ...) of bay u is the i-th seed, in the order j = 0, 1, 2, ..., of
   int.from_bytes(blake2b(b"grocery_shelf_restocking commissioning|<u>|<j>", digest_size=8).digest(), "little")
   whose episode solution/oracle/staging.keep keeps (the public property of the graded episodes, as
   select_set.candidate_seed takes the scored bays' candidates).
6. Admission, and a workable bench. `check` runs the privileged reference over the real wire, as
   select_set.over_wire runs it (verify.run_episodes with that one episode and the oracle submission, the token
   truth, the probe lock with a fresh stream), once on each candidate in order; a candidate is admitted at credit
   1.0. Development episode n (n = 0 .. EPISODES - 1) of a bay is its n-th admitted candidate. Each bay's first
   FIRST candidates run first: a bay with fewer than MIN_FIRST admitted among them sends the whole draw to round r + 1
   at once (before the other candidates run). Then each bay runs on until EPISODES are admitted, at most
   MAX_CANDIDATES candidates a bay; a bay with fewer than EPISODES admitted among MAX_CANDIDATES sends the draw to
   round r + 1. At most MAX_ROUNDS rounds; then the tool stops and reports. Every run is recorded (credit, parts,
   steps, the end's reason, the online plan's moves).
7. The window. From the records of the round that passed, on development episodes 0 .. FIRST - 1 of the three bays
   (3 x FIRST runs): S = the largest step count among those runs; W1 = 6 x (S + RESET_STEPS): six whole runs at the
   reference's pace on its slowest of those episodes, staging included; m = the mean over those runs of
   (steps - 20) / (the number of moves of staging.online_plan); W2 = 20 x (3 x (m + 150) + RESET_STEPS): half the
   window holds ten trials of each of the three kinds of move (tote to lane, lane to tote, lane to lane) with 150
   steps for a date read, and ten surveys of RESET_STEPS steps. W = the smallest multiple of EPISODE_STEPS (one
   restocking allowance) at or above the larger of W1 and W2.
8. Write. `write` refuses unless the latest round passed `check`. It writes the bays, the seeds of their
   development episodes and the window into environment/commission_service/bench.json and, with nothing but what a
   tape and a scale give (board heights, headroom, depth, lane spacing, the top's height; per SKU its class, size and
   mass), into environment/setup/payload/bench_bays.json (what the agent is told about the benches).

    python3 -B tests/review/dev_units.py draw  --record tests/hidden/dev_units.json            (task image)
    python3 -B tests/review/dev_units.py check --record tests/hidden/dev_units.json --work DIR [--workers 5]
                                                                                                (task image)
    python3 -B tests/review/dev_units.py write --record tests/hidden/dev_units.json            (any Python 3)
"""

import argparse
import datetime
import hashlib
import json
import math
import multiprocessing
import os
import re
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
TESTS = os.path.dirname(HERE)
TASK = os.path.dirname(TESTS)
ORACLE = os.path.join(TASK, "solution", "oracle")
BENCH = os.path.join(TASK, "environment", "commission_service", "bench.json")
BENCH_BAYS = os.path.join(TASK, "environment", "setup", "payload", "bench_bays.json")
sys.dont_write_bytecode = True

FORMAT = "grocery_shelf_restocking development bays 1"
RULE = "tests/review/dev_units.py (module docstring)"
UNITS = ("d0", "d1", "d2")
N_CANDIDATES = 60
CLASSES = ("box", "can", "bottle", "tallbox")
PITCH_RANGE = (0.115, 0.13)
DEPTH_RANGE = (0.24, 0.28)
SEPARATION = 0.02
EPISODES = 24
FIRST = 8
MIN_FIRST = 6
MAX_CANDIDATES = 48
MAX_ROUNDS = 8
RESET_STEPS = 300
EPISODE_STEPS = 9000
SERVICE = {"reset_steps": RESET_STEPS, "max_benches": 2, "episodes": EPISODES, "episode_steps": EPISODE_STEPS,
           "silence_s": 120}
EPISODE_TAG = "grocery_shelf_restocking commissioning"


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


def h(key, msg):
    return int.from_bytes(hashlib.blake2b(msg.encode(), key=bytes.fromhex(key), digest_size=8).digest(), "little")


def episode_hash(unit, j):
    """Rule 5's j-th hash of bay `unit` (unkeyed; the bay's design is what is hidden)."""
    d = hashlib.blake2b(("%s|%s|%d" % (EPISODE_TAG, unit, int(j))).encode(), digest_size=8)
    return int.from_bytes(d.digest(), "little")


def shelf_classes(unit):
    """The product class of each shelf, bottom to top (a SKU's name is <class><shelf><a|b>)."""
    out = []
    for sh in unit["shelves"]:
        m = re.fullmatch(r"(box|can|bottle|tallbox)\d[ab]", sh["skus"][0])
        out.append(m.group(1))
    return out


def third(x, lo, hi):
    if hi <= lo:
        return 0
    return min(2, max(0, int(math.floor(3.0 * (x - lo) / (hi - lo) + 1e-9))))   # an upper edge: the higher third


def top_board(unit):
    return unit["shelves"][-1]["board"]


def covers(units, top_lo, top_hi):
    """Rule 3 (i)-(v) for three candidate bays."""
    cls = [shelf_classes(u) for u in units]
    if set(CLASSES) - {c for cs in cls for c in cs}:
        return False
    twin = [len(set(cs)) < len(cs) for cs in cls]
    if not (any(twin) and not all(twin)):
        return False
    if len({third(u["pitch"], *PITCH_RANGE) for u in units}) != 3:
        return False
    if len({third(u["depth"], *DEPTH_RANGE) for u in units}) != 3:
        return False
    return len({third(top_board(u), top_lo, top_hi) for u in units}) == 3


def too_close(bench, scored):
    """Rule 4: (bench, scored bay) pairs that are too close."""
    out = []
    for b, bu in bench.items():
        for s, su in scored.items():
            if (shelf_classes(bu) == shelf_classes(su)
                    and abs(bu["pitch"] - su["pitch"]) <= SEPARATION * (PITCH_RANGE[1] - PITCH_RANGE[0])
                    and abs(bu["depth"] - su["depth"]) <= SEPARATION * (DEPTH_RANGE[1] - DEPTH_RANGE[0])):
                out.append([b, s])
    return out


def _world():
    os.environ.update(SEL_ENV)
    for p in (ORACLE, TESTS):
        if p not in sys.path:
            sys.path.insert(0, p)
    import shelf_world as W  # noqa: E402
    return W


SEL_ENV = {"OMP_NUM_THREADS": "1", "OPENBLAS_NUM_THREADS": "1", "MKL_NUM_THREADS": "1", "MUJOCO_GL": "osmesa",
           "PYOPENGL_PLATFORM": "osmesa"}


def draw_round(key, r):
    """Rules 2-3 for round r: (candidates' seeds, the chosen triple's indices or None, the three bays)."""
    W = _world()
    seeds = [h(key, "unit|%d|%d" % (j, r)) for j in range(N_CANDIDATES)]
    cands = [W.draw_unit(s) for s in seeds]
    tops = [top_board(u) for u in cands]
    lo, hi = min(tops), max(tops)
    for a in range(N_CANDIDATES):
        for b in range(a + 1, N_CANDIDATES):
            for c in range(b + 1, N_CANDIDATES):
                if covers((cands[a], cands[b], cands[c]), lo, hi):
                    return seeds, (a, b, c), {u: cands[i] for u, i in zip(UNITS, (a, b, c))}, (lo, hi)
    return seeds, None, None, (lo, hi)


def next_round(rec):
    """From rec["round"] on, the first round whose triple exists (rule 3) and passes rule 4; skipped rounds are
    recorded. Sets rec["units"]."""
    scored = load(os.path.join(TESTS, "units.json"))["units"]
    while True:
        if rec["round"] >= MAX_ROUNDS:
            raise SystemExit("%d rounds without a workable set of benches: report" % MAX_ROUNDS)
        r = rec["round"]
        seeds, triple, units, (lo, hi) = draw_round(rec["key"], r)
        if triple is None:
            rec["rounds"].append({"round": r, "status": "no triple covers the series", "top_range": [lo, hi]})
            rec["round"] += 1
            continue
        close = too_close(units, scored)
        if close:
            rec["rounds"].append({"round": r, "status": "too close to a scored bay", "pairs": close,
                                  "triple": list(triple)})
            rec["round"] += 1
            continue
        rec["units"] = units
        rec["drawn"] = {"round": r, "triple": list(triple), "unit_seeds": [seeds[i] for i in triple],
                        "top_range": [lo, hi],
                        "coverage": {u: {"classes": shelf_classes(units[u]), "pitch": units[u]["pitch"],
                                         "depth": units[u]["depth"], "top_board": top_board(units[u])}
                                     for u in UNITS}}
        return units


# ------------------------------------------------------------------------------------------- check (task image)
def _keep(args):
    unit_id, unit, j = args
    W = _world()
    import staging as G  # noqa: E402
    seed = episode_hash(unit_id, j)
    ok, detail = G.keep(unit, W.draw_episode(seed, unit))
    return unit_id, j, seed, bool(ok), detail


def _wire(args):
    unit_id, unit, i, seed, moves, work_root = args
    if HERE not in sys.path:
        sys.path.insert(0, HERE)
    import select_set as SEL  # noqa: E402
    S, V = SEL._modules()
    work = os.path.join(work_root, "%s_%d" % (unit_id, i))
    try:
        w = SEL.over_wire(V, {unit_id: unit}, unit_id, seed, SEL.submission(work))
    finally:
        shutil.rmtree(work, ignore_errors=True)
    w.update({"unit": unit_id, "candidate": i, "seed": seed, "moves": moves})
    return w


def pool(workers, per_child=None):
    return multiprocessing.get_context("spawn").Pool(workers, maxtasksperchild=per_child)


class Candidates(object):
    """Rule 5, per bay: the kept seeds in order, found a batch of hashes at a time."""

    def __init__(self, workers, units, batch=40):
        self.workers, self.units, self.batch = workers, units, batch
        self.kept = {u: [] for u in units}
        self.next_j = {u: 0 for u in units}
        self.tried = {u: 0 for u in units}

    def need(self, wanted):
        """Make sure bay u has at least wanted[u] kept seeds."""
        while True:
            jobs = []
            for u, n in wanted.items():
                if len(self.kept[u]) < n:
                    jobs += [(u, self.units[u], self.next_j[u] + k) for k in range(self.batch)]
                    self.next_j[u] += self.batch
            if not jobs:
                return
            with pool(self.workers) as p:
                res = sorted(p.map(_keep, jobs, chunksize=1), key=lambda x: (x[0], x[1]))
            for u, j, seed, ok, detail in res:
                self.tried[u] += 1
                if ok:
                    self.kept[u].append((j, seed, detail))
            for u in self.units:
                self.kept[u].sort()


def cmd_draw(a):
    if os.path.exists(a.record):
        raise SystemExit("%s exists: one draw per record" % a.record)
    rec = {"format": FORMAT, "rule": RULE, "drawn_utc": utc_now(), "key": os.urandom(32).hex(),
           "source": "os.urandom(32)", "round": 0, "rounds": []}
    dump(a.record, rec)                       # the key is on disk before any value is computed from it
    next_round(rec)
    dump(a.record, rec)
    print("drawn: round %d, triple %s (%d rounds skipped by rules 3-4)" % (
        rec["round"], rec["drawn"]["triple"], len(rec["rounds"])))


def admit(workers, cands, units, work, todo):
    """Wire runs of todo = {u: [candidate indices]}, one fresh process per run; returns the runs."""
    jobs = []
    for u, idx in todo.items():
        for i in idx:
            j, seed, detail = cands.kept[u][i]
            jobs.append((u, units[u], i, seed, int(detail["moves"]), work))
    with pool(workers, per_child=1) as p:
        runs = p.map(_wire, jobs, chunksize=1)
    for w in runs:
        print("[check] %s candidate %d: credit %.4f steps %d %s" % (w["unit"], w["candidate"], w["credit"],
                                                                     w["steps"], w["reason"]), flush=True)
    return runs


def cmd_check(a):
    rec = load(a.record)
    os.makedirs(a.work, exist_ok=True)
    while True:
        if "units" not in rec or rec["drawn"]["round"] != rec["round"]:
            next_round(rec)
        units = rec["units"]
        r = rec["round"]
        cands = Candidates(a.workers, units)
        cands.need({u: FIRST for u in UNITS})
        runs = admit(a.workers, cands, units, a.work, {u: list(range(FIRST)) for u in UNITS})
        rnd = {"round": r, "triple": rec["drawn"]["triple"], "started_utc": utc_now(), "runs": runs}
        first_ok = {u: sum(1 for w in runs if w["unit"] == u and w["credit"] == 1.0) for u in UNITS}
        rnd["first_admitted"] = first_ok
        passed = all(v >= MIN_FIRST for v in first_ok.values())
        dump(a.record, dict(rec, rounds=rec["rounds"] + [dict(rnd, status="running")]))
        if passed:
            while True:
                adm = {u: sum(1 for w in runs if w["unit"] == u and w["credit"] == 1.0) for u in UNITS}
                tried = {u: sum(1 for w in runs if w["unit"] == u) for u in UNITS}
                todo = {}
                for u in UNITS:
                    n = min(EPISODES - adm[u], MAX_CANDIDATES - tried[u])
                    if adm[u] < EPISODES and n > 0:
                        todo[u] = list(range(tried[u], tried[u] + n))
                if not todo:
                    break
                cands.need({u: idx[-1] + 1 for u, idx in todo.items()})
                runs += admit(a.workers, cands, units, a.work, todo)
                dump(a.record, dict(rec, rounds=rec["rounds"] + [dict(rnd, runs=runs, status="running")]))
            adm = {u: sum(1 for w in runs if w["unit"] == u and w["credit"] == 1.0) for u in UNITS}
            passed = all(v >= EPISODES for v in adm.values())
            rnd["admitted"] = adm
        rnd["runs"] = runs
        rnd["hashes_tried"] = dict(cands.tried)
        rnd["status"] = "passed" if passed else "not workable"
        rnd["checked_utc"] = utc_now()
        rec["rounds"].append(rnd)
        if passed:
            rec["episodes"] = {}
            for u in UNITS:
                ok = sorted((w for w in runs if w["unit"] == u and w["credit"] == 1.0),
                            key=lambda w: w["candidate"])[:EPISODES]
                rec["episodes"][u] = [w["seed"] for w in ok]
        dump(a.record, rec)
        print("[check] round %d: first %s, %s" % (r, first_ok, rnd["status"]), flush=True)
        if passed:
            return
        rec["round"] += 1
        dump(a.record, rec)


def window(rec):
    """Rule 7 on the round that passed."""
    rnd = rec["rounds"][-1]
    first = []
    for u in UNITS:
        ok = sorted((w for w in rnd["runs"] if w["unit"] == u and w["credit"] == 1.0),
                    key=lambda w: w["candidate"])[:FIRST]
        first += ok
    S = max(w["steps"] for w in first)
    m = sum((w["steps"] - 20) / float(w["moves"]) for w in first) / len(first)
    w1 = 6 * (S + RESET_STEPS)
    w2 = 20 * (3 * (m + 150) + RESET_STEPS)
    W = EPISODE_STEPS * int(math.ceil(max(w1, w2) / EPISODE_STEPS - 1e-12))
    return {"S": S, "m": round(m, 3), "W1": w1, "W2": round(w2, 1), "W": W, "runs": len(first)}


def told(unit):
    """What a tape and a scale give on a bay (rule 8)."""
    skus = {}
    for name, k in unit["skus"].items():
        cls = re.fullmatch(r"(box|can|bottle|tallbox)\d[ab]", name).group(1)
        s = k["size"]
        if k["kind"] == "box":
            size = {"depth": round(2 * s[0], 4), "width": round(2 * s[1], 4), "height": round(2 * s[2], 4)}
        else:
            size = {"diameter": round(2 * s[0], 4), "height": round(2 * s[1], 4)}
        skus[name] = dict({"class": {"tallbox": "tall box"}.get(cls, cls)}, **size)
        skus[name]["mass"] = k["mass"]
    shelves = [{"board": sh["board"], "headroom": sh["headroom"], "skus": list(sh["skus"])} for sh in unit["shelves"]]
    return {"shelves": shelves, "depth": unit["depth"], "lane_spacing": unit["pitch"], "top": unit["top_z"],
            "skus": skus}


def cmd_write(a):
    rec = load(a.record)
    last = rec["rounds"][-1] if rec["rounds"] else None
    if not last or last.get("status") != "passed" or last["round"] != rec["round"] or "episodes" not in rec:
        raise SystemExit("the latest round has not passed check")
    win = window(rec)
    rec["window"] = win
    units = rec["units"]
    bench = {"units": units, "seeds": rec["episodes"], "window_steps": win["W"]}
    bench.update(SERVICE)
    bench["draw"] = {"rule": RULE, "key": rec["key"], "drawn_utc": rec["drawn_utc"], "round": rec["round"],
                     "triple": rec["drawn"]["triple"], "window": win,
                     "note": "staging a bench is charged reset_steps, the scene's 20 settling steps included"}
    os.makedirs(os.path.dirname(BENCH), exist_ok=True)
    dump(BENCH, bench)
    out = {"what": "The three commissioning bays (units d0, d1, d2) as measured: each shelf's board height (the "
                   "board's top above the floor), its headroom (to the underside of the board above, or of the bay's "
                   "top) and its two SKUs; the usable depth (the lip's inner face to the back panel); the lane "
                   "spacing; the height of the underside of the bay's top; per SKU its class, its size and its mass. "
                   "Metres and kilograms. A bottle's height is its body's, without the cap. Not given: any "
                   "episode's stock, any unit's date, any look.",
           "source": "measured on the three commissioning bays",
           "units": {u: told(units[u]) for u in UNITS}}
    dump(BENCH_BAYS, out)
    rec["written_utc"] = utc_now()
    dump(a.record, rec)
    print("written: %s, %s; window %s" % (os.path.relpath(BENCH, TASK), os.path.relpath(BENCH_BAYS, TASK), win))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name, fn in (("draw", cmd_draw), ("check", cmd_check), ("write", cmd_write)):
        sp = sub.add_parser(name)
        sp.add_argument("--record", required=True)
        sp.add_argument("--workers", type=int, default=5)
        sp.add_argument("--work", default="/tmp/dev_units_work")
        sp.set_defaults(fn=fn)
    a = ap.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
