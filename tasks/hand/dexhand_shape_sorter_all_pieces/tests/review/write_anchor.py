#!/usr/bin/env python3
"""Write tests/anchor.json from one fresh full verify of the privileged oracle (never by hand). Maintainers' tool;
nothing runs it at verify. Standard library only.

usage (from the task folder):
  python3 -I tests/review/write_anchor.py <verification.json> <verifier stderr> <run id> <YYYY-MM-DD> <where>
      the oracle's verify of record: refuses unless it ran the rated profile with a matching token, four valid plans,
      no non-finite run and no failed run, every rated item passed, and the four unit-0 end-state digests of the log
      equal tests/ref/rated_items.json's; <where> is a short public description of the machine (for the source note)
  python3 -I tests/review/write_anchor.py --pending
      the interim record before that verify (value 1.0 by construction)

The note and the source are public text (the registry export's anchor_source): they name no rated item, no unit and
no hidden value.
"""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
TESTS = os.path.dirname(HERE)
INSTANCES = ["inst_a", "inst_b", "inst_c", "inst_d"]
FULL_AT = 0.98

NOTE = ("fraction_pieces_counted is the fraction of the 44 pieces (four scenes x 11) that count: a piece counts when it "
        "passed through its own hole into the cube on every one of its scene's four hidden units. The privileged "
        "oracle is graded on its rated items (the pieces its stored plans pass on unit 0, the scene's original hidden "
        "physics): fraction = rated items passed / their number, ratio = fraction / value, reward = clamp(ratio / "
        "full_at, 0, 1). Every other submission is graded on the absolute scale (block 'graded': value 1.0, full_at "
        "1.0; 1.0 = every piece of every scene posted on every unit); nothing is normalised by the reference.")
GRADED = {"value": 1.0, "full_at": 1.0,
          "note": "the graded profile's scale is absolute: the reward is fraction_pieces_counted itself"}


def write(value, source):
    rec = {"metric": "fraction_pieces_counted", "direction": "higher", "value": value, "full_at": FULL_AT,
           "note": NOTE, "source": source, "graded": GRADED}
    with open(os.path.join(TESTS, "anchor.json"), "w") as fh:
        json.dump(rec, fh, indent=1)
        fh.write("\n")
    print("anchor.json written: value %r, full_at %r" % (value, FULL_AT))


def main():
    a = sys.argv[1:]
    if a == ["--pending"]:
        return write(1.0, "Interim: the value 1.0 holds by construction (the rated items are the pieces the stored "
                          "plans pass on unit 0); to be re-written by tests/review/write_anchor.py from the oracle's "
                          "fresh full verify of this version.")
    if len(a) != 5:
        sys.exit(__doc__)
    ver_path, err_path, run_id, day, where = a
    m = json.load(open(ver_path))["metrics"]
    rated = json.load(open(os.path.join(TESTS, "ref", "rated_items.json")))
    total = sum(len(rated["items"][i]) for i in INSTANCES)
    why = []
    if m.get("profile_rated") != 1.0 or m.get("oracle_token_mismatch") != 0.0:
        why.append("not the rated profile with a matching token")
    if m.get("plans_valid") != 4.0:
        why.append("plans_valid %r" % m.get("plans_valid"))
    if m.get("rated_items_total") != float(total) or m.get("rated_items_passed") != float(total):
        why.append("rated items %r/%r, want %d/%d" % (m.get("rated_items_passed"), m.get("rated_items_total"), total, total))
    for i in INSTANCES:
        if m.get("%s_u0_nonfinite" % i) != 0.0:
            why.append("%s unit 0 non-finite or missing" % i)
        if "%s_u0_sim_error" % i in m:
            why.append("%s unit 0 failed" % i)
    digests = {}
    for line in open(err_path, errors="replace"):
        g = re.search(r"\[verify\] (inst_\w) u0: passed \d+/11 .* state ([0-9a-f]{16})", line)
        if g:
            digests[g.group(1)] = g.group(2)
    if digests != rated["state_sha256_16"]:
        why.append("unit-0 end-state digests %r differ from rated_items.json's" % digests)
    if why:
        sys.exit("refused: " + "; ".join(why))
    write(m["rated_items_passed"] / m["rated_items_total"],
          "Measured on %s: one fresh full verify of the oracle (solution/: the stored privileged plans, round r7 of the "
          "GT-state planner, and the oracle token) in %s (ale validate) with tests/test.sh in the task image on %s, "
          "with the pinned numerics of sorter/numerics.py: the rated profile, %d of its %d rated items passed on unit "
          "0, the four end-state digests equal to the maintainers' replay of 2026-10-31 (validate-bfa0e62c), verify "
          "%.0f s. The reference's plans post 26 of the 44 pieces on unit 0 only and were not built for the four "
          "units; the graded profile's scale is absolute and leaves room above the reference."
          % (day, run_id, where, int(m["rated_items_passed"]), int(m["rated_items_total"]), m.get("grading_wall_s", 0.0)))


if __name__ == "__main__":
    main()
