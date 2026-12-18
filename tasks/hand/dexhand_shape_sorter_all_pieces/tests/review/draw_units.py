#!/usr/bin/env python3
"""The draw of the four units per graded scene (the rule: tests/review/units_rule.txt). Maintainers' tool; nothing
runs it at verify.

usage (from the task folder, with any Python 3.8+; standard library only):
  python3 -I tests/review/draw_units.py selftest   the rule's logic on a fixed byte stream (draws nothing real)
  python3 -I tests/review/draw_units.py draw       the real draw, ONCE: reads os.urandom, writes
                                                   tests/ref/units_draw.json and the "units" entry of every scene of
                                                   tests/ref/layouts.json; refuses to run when the record exists
  python3 -I tests/review/draw_units.py check      the frozen units against the rule (every quarter once per scene
                                                   and parameter, unit 0 = "physics" bit for bit, values inside the
                                                   bounds, the record's entropy replays to the same values)
"""
import datetime
import hashlib
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
TESTS = os.path.dirname(HERE)
LAYOUTS = os.path.join(TESTS, "ref", "layouts.json")
RECORD = os.path.join(TESTS, "ref", "units_draw.json")
RULE = os.path.join(HERE, "units_rule.txt")
N_UNITS = 4


def bounds():
    """config.PHYSICS_BOUNDS of the grader's sorter package, read without importing it (config.py is plain Python
    that imports only math)."""
    ns = {}
    with open(os.path.join(TESTS, "sorter", "config.py")) as fh:
        exec(compile(fh.read(), "sorter/config.py", "exec"), ns)
    return ns["PHYSICS_BOUNDS"]


class Entropy:
    def __init__(self, source):
        self.source = source
        self.used = bytearray()

    def take(self, n):
        b = self.source(n)
        assert len(b) == n
        self.used += b
        return b

    def below(self, n):
        """unbiased integer in [0, n) for n <= 256, by rejection from single bytes"""
        limit = 256 - (256 % n)
        while True:
            v = self.take(1)[0]
            if v < limit:
                return v % n

    def unit(self):
        """uniform in [0, 1) from 53 random bits"""
        return (int.from_bytes(self.take(7), "big") >> 3) / float(1 << 53)


def quarter(B, key, value):
    lo, hi = B[key]
    return min(3, int((value - lo) / ((hi - lo) / 4.0)))


def draw_units(B, existing, ent):
    out = {}
    for inst in sorted(existing):
        units = [dict((k, float(existing[inst][k])) for k in B)] + [dict() for _ in range(N_UNITS - 1)]
        for key in B:
            lo, hi = B[key]
            w = (hi - lo) / 4.0
            rest = [b for b in range(4) if b != quarter(B, key, units[0][key])]
            for i in (2, 1):
                j = ent.below(i + 1)
                rest[i], rest[j] = rest[j], rest[i]
            for u in range(1, N_UNITS):
                units[u][key] = lo + (rest[u - 1] + ent.unit()) * w
        out[inst] = units
    return out


def check_units(B, units_by_scene, existing):
    for inst, units in units_by_scene.items():
        assert len(units) == N_UNITS, inst
        for key in B:
            lo, hi = B[key]
            assert units[0][key] == float(existing[inst][key]), "unit 0 must be the existing value, bit for bit"
            assert all(lo <= u[key] <= hi for u in units), (inst, key)
            assert sorted(quarter(B, key, u[key]) for u in units) == [0, 1, 2, 3], (inst, key)
        assert all(sorted(u) == sorted(B) for u in units), inst
    return True


def sha256(path):
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def selftest():
    B = bounds()
    state = {"n": 0}

    def fake(n):   # a fixed byte stream: NOT entropy, the self-test only
        out = bytes(((state["n"] + i) * 197 + 13) % 256 for i in range(n))
        state["n"] += n
        return out

    existing = {"scene_%d" % s: {k: B[k][0] + (0.11 + 0.23 * ((s + i) % 4)) * (B[k][1] - B[k][0])
                                 for i, k in enumerate(B)} for s in range(4)}
    ent = Entropy(fake)
    units = draw_units(B, existing, ent)
    assert check_units(B, units, existing)
    state["n"] = 0
    assert draw_units(B, existing, Entropy(fake)) == units
    assert quarter(B, "finger_gain", B["finger_gain"][1]) == 3 and quarter(B, "finger_gain", B["finger_gain"][0]) == 0
    seen = set()
    for _ in range(300):
        rest = [1, 2, 3]
        for i in (2, 1):
            j = ent.below(i + 1)
            rest[i], rest[j] = rest[j], rest[i]
        seen.add(tuple(rest))
    assert len(seen) == 6, seen
    print("selftest ok: 4 scenes x %d parameters x 4 units, every quarter once, unit 0 kept" % len(B))


def draw():
    if os.path.exists(RECORD):
        sys.exit("%s exists: the units are drawn once" % RECORD)
    B = bounds()
    with open(LAYOUTS) as fh:
        layouts = json.load(fh)
    if any("units" in sc for sc in layouts.values()):
        sys.exit("layouts.json already has units")
    existing = {inst: layouts[inst]["physics"] for inst in layouts}
    ent = Entropy(os.urandom)
    units = draw_units(B, existing, ent)
    check_units(B, units, existing)
    record = {"rule": "tests/review/units_rule.txt", "rule_sha256": sha256(RULE),
              "code": "tests/review/draw_units.py", "code_sha256": sha256(os.path.abspath(__file__)),
              "drawn_utc": datetime.datetime.utcnow().replace(microsecond=0).isoformat() + "Z",
              "entropy_hex": bytes(ent.used).hex(), "units": units}
    with open(RECORD, "w") as fh:
        json.dump(record, fh, indent=1)
        fh.write("\n")
    new = {}
    for inst, sc in layouts.items():
        d = {}
        for k, v in sc.items():
            d[k] = v
            if k == "physics":
                d["units"] = units[inst]
        new[inst] = d
    with open(LAYOUTS, "w") as fh:
        fh.write(json.dumps(new, indent=1))
    print("drew %d units for %d scenes; entropy bytes %d" % (sum(len(v) for v in units.values()), len(units),
                                                              len(ent.used)))


def check():
    B = bounds()
    with open(LAYOUTS) as fh:
        layouts = json.load(fh)
    with open(RECORD) as fh:
        rec = json.load(fh)
    existing = {inst: layouts[inst]["physics"] for inst in layouts}
    units = {inst: layouts[inst]["units"] for inst in layouts}
    check_units(B, units, existing)
    assert units == rec["units"], "layouts.json units differ from the draw record"
    stream = bytes.fromhex(rec["entropy_hex"])
    pos = {"n": 0}

    def replay(n):
        b = stream[pos["n"]:pos["n"] + n]
        pos["n"] += n
        return b

    assert draw_units(B, existing, Entropy(replay)) == units and pos["n"] == len(stream), "the entropy does not replay"
    print("check ok: %d scenes x 4 units, one value per quarter, unit 0 = physics, the record replays" % len(units))


def main():
    cmd = sys.argv[1] if len(sys.argv) == 2 else ""
    if cmd == "selftest":
        return selftest()
    if cmd == "draw":
        return draw()
    if cmd == "check":
        return check()
    sys.exit(__doc__)


if __name__ == "__main__":
    main()
