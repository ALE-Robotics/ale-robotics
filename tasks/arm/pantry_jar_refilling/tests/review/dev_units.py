"""The commissioning service's development units d0, d1, d2 (a maintainer's tool; the grader never runs it).

The benches are other jar sets of the same series as the scored units: drawn over the same documented ranges
(jar_sim.UNIT_RANGES, LID_RADII, TURNS), none of them a scored unit, spread so that together they show the series'
corners (a Latin hypercube over their nine jars, as lab_sample_handling's benches are). The rule, fixed and committed
before the key was drawn:

1. Key. `draw` takes a key from os.urandom(32) (hex) and writes it with this rule and the time to the record
   (tests/hidden/dev_units.json) before any value is computed from it; it refuses when the record exists. In the
   rules below h(m) = int.from_bytes(blake2b(m, key=key, digest_size=8).digest(), "little"), frac(m) = h(m) / 2**64,
   and r is the draw's round (0 at first).
2. Jars. Jar n (n = 0..8) is jar j = n % 3 of unit d<n // 3>.
3. Continuous properties (jar_sim.UNIT_RANGES: jar_h, mass, mu, tau, inset), a Latin hypercube over the nine jars: per
   property p the range is cut into nine equal strata; perm_p is the strata 0..8 sorted by h("lhs|<p>|perm|<s>|<r>");
   jar n takes stratum perm_p[n] at its place frac("lhs|<p>|pos|<n>|<r>") inside it. Rounded as jar_sim.draw_unit
   rounds (jar_h 4 decimals; mass, mu, tau 3; jar_r = lid_r - inset, 4).
4. Turns: the same Latin hypercube over [0, 4) (p = "turns"); a jar's turns are jar_sim.TURNS[floor(value)], so each
   of the four values is held by two or three of the nine jars.
5. Lid radii: s = h("lids|start|<r>") mod 5; unit d<k> has the radii LID_RADII[(s + 3k + i) mod 5], i = 0, 1, 2 (three
   different ones; over the three units every radius, the smallest and the largest among them), given to its jars in
   the order of h("lids|<k>|<i>|<r>"). Kinds: unit d<k>'s jars take KIND_NAMES in the order of h("kinds|<k>|<i>|<r>").
6. Separation. A unit is too close to a scored unit (tests/units.json) when each of its jars has the lid radius and
   the turns of that scored unit's jar of the same kind and lies within 2 % of the property's range of it in mass,
   counter friction, running torque and height. If any bench is too close to any scored unit, the whole draw goes to
   round r + 1. Recorded.
7. A workable bench. `check` runs the privileged reference in process (solution/oracle, the environment as the
   service builds it) on development lists 0-7 of every unit. A unit with fewer than 6 of its 8 at credit 1.0 sends
   the whole draw to round r + 1 (then rule 6 again), at most MAX_ROUNDS rounds. Every run is recorded (credit, steps,
   the reference's phase log).
8. Development lists. Development list n (0..EPISODES - 1) of unit u has the 64-bit seed
   int.from_bytes(blake2b(b"pantry_jar_refilling commissioning|<u>|<n>", digest_size=8).digest(), "little")
   (commissiond.episode_seed). The repository test checks every one against the hidden set's seeds, the selection's
   candidates, the numerics check's seed and the render self-test's seed.
9. Write. `write` refuses unless the latest round passed `check`; it writes the units into
   environment/commission_service/bench.json (with the service's numbers) and, without anything but the jars'
   measured properties, into environment/setup/payload/bench_units.json (what the agent is told about the benches).
   The cameras' values are added afterwards by tests/review/unit_cams.py.

    python3 -B tests/review/dev_units.py draw  --record tests/hidden/dev_units.json
    python3 -B tests/review/dev_units.py check --record tests/hidden/dev_units.json [--workers 4]   (task image)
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
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
TESTS = os.path.dirname(HERE)
TASK = os.path.dirname(TESTS)
ORACLE = os.path.join(TASK, "solution", "oracle")
BENCH = os.path.join(TASK, "environment", "commission_service", "bench.json")
BENCH_UNITS = os.path.join(TASK, "environment", "setup", "payload", "bench_units.json")
sys.dont_write_bytecode = True

FORMAT = "pantry_jar_refilling development units 1"
UNITS = ("d0", "d1", "d2")
N_CHECK = 8
MIN_OK = 6
MAX_ROUNDS = 8
SEPARATION = 0.02
EPISODES = 5000
SERVICE = {"window_steps": 48000, "reset_steps": 300, "max_benches": 2, "episodes": EPISODES,
           "episode_steps": 12000, "hold": 20, "silence_s": 120}
CONTINUOUS = ("jar_h", "mass", "mu", "tau", "inset")
ROUND = {"jar_h": 4, "mass": 3, "mu": 3, "tau": 3}
ENV = {"OMP_NUM_THREADS": "1", "OPENBLAS_NUM_THREADS": "1", "MKL_NUM_THREADS": "1", "MUJOCO_GL": "osmesa",
       "PYOPENGL_PLATFORM": "osmesa"}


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
    """jar_sim's ranges, read from its source (no simulator needed to draw)."""
    src = open(os.path.join(TESTS, "jar_sim.py")).read()
    out = {}
    for node in ast.parse(src).body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name) \
                and node.targets[0].id in ("UNIT_RANGES", "LID_RADII", "TURNS", "KIND_NAMES"):
            out[node.targets[0].id] = ast.literal_eval(node.value)
    return out


def h(key, msg):
    return int.from_bytes(hashlib.blake2b(msg.encode(), key=bytes.fromhex(key), digest_size=8).digest(), "little")


def frac(key, msg):
    return h(key, msg) / 2.0 ** 64


def episode_seed(unit, number):
    """Rule 8 (the same function as commissiond.episode_seed)."""
    d = hashlib.blake2b(("pantry_jar_refilling commissioning|%s|%d" % (unit, int(number))).encode(), digest_size=8)
    return int.from_bytes(d.digest(), "little")


def lhs(key, prop, r, lo, hi, n=9):
    perm = sorted(range(n), key=lambda s: h(key, "lhs|%s|perm|%d|%d" % (prop, s, r)))
    return [lo + (hi - lo) * (perm[i] + frac(key, "lhs|%s|pos|%d|%d" % (prop, i, r))) / n for i in range(n)]


def draw_units(key, r, c):
    """Rules 2-5: the three units of round r."""
    cont = {p: lhs(key, p, r, *c["UNIT_RANGES"][p]) for p in CONTINUOUS}
    turns = [c["TURNS"][min(3, int(math.floor(v)))] for v in lhs(key, "turns", r, 0.0, 4.0)]
    s = h(key, "lids|start|%d" % r) % 5
    units = {}
    for k, u in enumerate(UNITS):
        radii = [c["LID_RADII"][(s + 3 * k + i) % 5] for i in range(3)]
        lid_order = sorted(range(3), key=lambda i: h(key, "lids|%d|%d|%d" % (k, i, r)))
        kinds = [c["KIND_NAMES"][i] for i in sorted(range(3), key=lambda i: h(key, "kinds|%d|%d|%d" % (k, i, r)))]
        jars = []
        for j in range(3):
            n = 3 * k + j
            lid_r = float(radii[lid_order[j]])
            jars.append({"kind": kinds[j], "lid_r": lid_r,
                         "jar_r": round(lid_r - cont["inset"][n], 4),
                         "jar_h": round(cont["jar_h"][n], ROUND["jar_h"]),
                         "mass": round(cont["mass"][n], ROUND["mass"]),
                         "mu": round(cont["mu"][n], ROUND["mu"]),
                         "tau": round(cont["tau"][n], ROUND["tau"]),
                         "turns": float(turns[n])})
        units[u] = {"jars": jars}
    return units


def too_close(bench, scored, c):
    """Rule 6: (bench, scored unit) pairs that are too close."""
    rg = c["UNIT_RANGES"]
    out = []
    for b, bu in bench.items():
        for s, su in scored.items():
            by_kind = {j["kind"]: j for j in su["jars"]}
            if all(j["lid_r"] == by_kind[j["kind"]]["lid_r"] and j["turns"] == by_kind[j["kind"]]["turns"]
                   and all(abs(j[p] - by_kind[j["kind"]][p]) <= SEPARATION * (rg[p][1] - rg[p][0])
                           for p in ("mass", "mu", "tau", "jar_h"))
                   for j in bu["jars"]):
                out.append([b, s])
    return out


def separated_round(rec, c):
    """The first round from rec["round"] on whose units pass rule 6 (each skipped round is recorded)."""
    scored = load(os.path.join(TESTS, "units.json"))["units"]
    while True:
        units = draw_units(rec["key"], rec["round"], c)
        close = too_close(units, scored, c)
        if not close:
            return units
        rec["rounds"].append({"round": rec["round"], "status": "too close to a scored unit", "pairs": close})
        rec["round"] += 1


# ------------------------------------------------------------------------------------------- check (task image)
def _episode(args):
    unit_id, unit, number = args
    os.environ.update(ENV)
    if ORACLE not in sys.path:
        sys.path.insert(0, ORACLE)
    import episode as EP
    import jar_env as E
    import reference as REF
    seed = episode_seed(unit_id, number)
    env = E.JarEnv(unit, unit_id, render=False)
    ep = EP.Episode(env, seed)
    ep.reset()
    ref = REF.Reference(ep)
    sc = ref.run()
    return {"unit": unit_id, "episode": number, "credit": sc["credit"], "steps": int(env.t),
            "declared": sc.get("declared"), "penalized": sc["penalized"],
            "jars": {k: {kk: v[kk] for kk in ("done", "pieces_in", "wrong_in", "sealed", "seat_peak")}
                     for k, v in sc["jars"].items()},
            "phases": ref.phase_log}


def cmd_draw(a):
    if os.path.exists(a.record):
        raise SystemExit("%s exists: one draw per record" % a.record)
    rec = {"format": FORMAT, "rule": "tests/review/dev_units.py (module docstring)", "drawn_utc": utc_now(),
           "key": os.urandom(32).hex(), "source": "os.urandom(32)", "round": 0, "rounds": []}
    dump(a.record, rec)                       # the key is on disk before any value is computed from it
    c = constants()
    units = separated_round(rec, c)
    rec["units"] = units
    dump(a.record, rec)
    print("drawn: round %d (%d skipped by rule 6)" % (rec["round"], len(rec["rounds"])))


def cmd_check(a):
    rec = load(a.record)
    c = constants()
    while True:
        units = separated_round(rec, c)
        rec["units"] = units
        jobs = [(u, units[u], n) for u in UNITS for n in range(N_CHECK)]
        with multiprocessing.get_context("spawn").Pool(a.workers, maxtasksperchild=1) as pool:
            runs = pool.map(_episode, jobs, chunksize=1)
        ok = {u: sum(1 for x in runs if x["unit"] == u and x["credit"] == 1.0) for u in UNITS}
        passed = all(v >= MIN_OK for v in ok.values())
        rec["rounds"].append({"round": rec["round"], "status": "passed" if passed else "not workable",
                              "at_1": ok, "checked_utc": utc_now(), "runs": runs})
        dump(a.record, rec)
        print("[check] round %d: %s %s" % (rec["round"], ok, "passed" if passed else "not workable"), flush=True)
        if passed:
            return
        if rec["round"] + 1 >= MAX_ROUNDS:
            raise SystemExit("%d rounds without a workable set: the ranges are too wide for the reference" % MAX_ROUNDS)
        rec["round"] += 1
        dump(a.record, rec)


def cmd_write(a):
    rec = load(a.record)
    last = rec["rounds"][-1] if rec["rounds"] else None
    if not last or last["status"] != "passed" or last["round"] != rec["round"]:
        raise SystemExit("the latest round has not passed check")
    c = constants()
    units = draw_units(rec["key"], rec["round"], c)
    assert units == rec["units"]
    bench = {"units": units}
    bench.update(SERVICE)
    bench["draw"] = {"rule": "tests/review/dev_units.py (module docstring)", "drawn_utc": rec["drawn_utc"],
                     "round": rec["round"], "ranges": {p: list(c["UNIT_RANGES"][p]) for p in CONTINUOUS}}
    os.makedirs(os.path.dirname(BENCH), exist_ok=True)
    dump(BENCH, bench)
    told = {"what": "The three development jar sets of the commissioning benches (units d0, d1, d2): each jar's "
                    "label kind and its measured properties (radii and height in m, mass in kg, counter friction, "
                    "the thread's running torque in N m, turns to free the lid). Not given: where each bench's "
                    "cameras stand and how far their calibration on file is off.",
            "units": units}
    dump(BENCH_UNITS, told)
    rec["written_utc"] = utc_now()
    dump(a.record, rec)
    print("written: %s, %s" % (os.path.relpath(BENCH, TASK), os.path.relpath(BENCH_UNITS, TASK)))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name, fn in (("draw", cmd_draw), ("check", cmd_check), ("write", cmd_write)):
        sp = sub.add_parser(name)
        sp.add_argument("--record", required=True)
        sp.add_argument("--workers", type=int, default=4)
        sp.set_defaults(fn=fn)
    a = ap.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
