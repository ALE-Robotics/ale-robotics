"""Panel protocol, 2026-12-19.

The earlier panel and its measurements are preserved in the parent history.
The original rule and results arrived together, so chronological provenance
requires a new independent selection. Before either draw, retire the old set
and commit this protocol and the frozen inputs. Use the same procedure in a
separate rehearsal checkout, then the scored checkout. Commit new units and
their derivation before drawing the episode pool, commit the entire pool
before running it. Supply the unit commit as the first argument and the
retired task directory and (for scoring) rehearsal task directory thereafter.

The select_set protocol applies with a ceiling of 80 candidates per unit.
The previous panel filled six cells with 12 selected from 68 trials. The
ceiling allows for unequal success rates across independently drawn units.
Stop on a collision, an incomplete cell, insufficient place coverage, or an
invisible target in the final reset audit. Never replace a single episode
or reuse the opened pool after a rule change. Keep infrastructure failures
in the run log and resume incomplete batches in the same pool. Audit target
visibility by requiring each bowl, dish, piece, knob, pot and ladle to have
at least one segmented pixel in a delivered camera at reset. Report the
places and order sizes of the selected and discarded sets before freezing.
"""
import ast
import os
import sys
from pathlib import Path

import select_set as s


def identities(key):
    return [s.candidate_seed(key, u, i) for u in sorted(s._units()) for i in range(s.MAX_CANDIDATES)]


def main(commit, *prior):
    assert len(prior) in (1, 2) and len(commit) == 40
    task = Path(s.TASK)
    public = task / "environment/setup/payload"
    tree = ast.parse((public / "practice_grader/grade.py").read_text())
    seeds = next(ast.literal_eval(n.value) for n in tree.body
                 if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "PRACTICE_SEEDS")
    excluded = {1000, 1008, *seeds}
    units = list(s.load(public / "units.json")["units"].values())
    for old in map(Path, prior):
        units.extend(s.load(old / "tests/units.json")["units"].values())
        previous = old / "tests/hidden"
        excluded.update(s.load(previous / "units_selection.json")["seeds"].values())
        for draw in s.load(previous / "episode_selection.json")["draws"]:
            excluded.update(identities(draw["key"]))
    new = list(s._units().values())
    assert len(new) == 6 and all(x not in units + new[:i] for i, x in enumerate(new))
    dest = str(task / "tests/hidden/episode_selection.json")
    assert not os.path.exists(dest)
    key = os.urandom(32).hex()
    pool = identities(key)
    all_seeds = pool + list(s.load(s.UNITS_RECORD)["seeds"].values())
    assert len(set(all_seeds)) == len(all_seeds) and excluded.isdisjoint(all_seeds)
    s.save(dest, dict(format=s.FORMAT, rule="tests/review/panel.py and tests/review/select_set.py",
                      frozen=s.frozen_hashes(), frozen_commit=commit, candidates=[],
                      draws=[dict(draw=1, drawn_utc=s.utc_now(), key=key, source="os.urandom(32)",
                                  frozen_commit=commit, status="open", pool_by_unit_then_index=pool)]))


if __name__ == "__main__":
    main(*sys.argv[1:])
