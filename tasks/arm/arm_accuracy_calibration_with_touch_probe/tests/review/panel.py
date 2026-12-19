"""Unit panel protocol, 2026-12-19.

The previous panel and its results are in the parent history. The original
draw dates cannot be established from that history. This protocol precedes
two independent draws, one rehearsal followed by the scored panel.

Amendment on 2026-12-19. The first rehearsal passed. The first scored draw
failed one serviced job in validate-fb1cb09e. The original planner could
not reach a transit point despite finding a feasible insertion orientation.
It now considers the other feasible orientations if the first path fails.
The first allocation and its measurements remain in the parent history.
No candidate from either previous draw is eligible for the new selection.
Use the same all-six criterion with a new independent rehearsal followed
by a new independent scored pool. Pass the retired, first rehearsal and
first scored task directories, then the new rehearsal when drawing for score.
Keep the original practice unit. Use six independent 53-bit seeds from OS
entropy, in draw order, preserving exact integer representation. Exclude
the small integer range used in calibration studies and all prior units.
Stop on any duplicate seed, repeated arm parameters or repeated plate pose.

Commit the full draw before simulation. Require all eight bores on each of
the six units to show a median edge contrast above ten grey levels in at
least one of three nominal views. Run the authenticated reference once via
full clean validation and require every unit to pass acceptance plus all
cold, warm and serviced jobs. The earlier study reported 63 of 64 successes
before privileged plate registration. There is no thinning or substitution.
If a draw fails, preserve it and stop for investigation. A replacement
requires a prospective amendment and a disjoint new rehearsal and pool.
"""

import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

TASK = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(TASK / "tests"))
import calib_cell


def main(*prior):
    assert len(prior) in (3, 4)
    earlier = [json.loads((Path(t) / "tests/hidden/units.json").read_bytes()) for t in prior]
    practice = earlier[0]["practice"]
    excluded = [*practice.values(), *(x for p in earlier for x in p["graded"].values())]
    drawn = [int.from_bytes(os.urandom(8), "little") % (1 << 53) for _ in range(6)]
    data = dict(practice=practice, graded={f"u{i + 1}": seed for i, seed in enumerate(drawn)})
    hidden = TASK / "tests/hidden"
    with (hidden / "selection.json").open("x") as out:
        json.dump(
            dict(
                utc=datetime.now(timezone.utc).isoformat(),
                rule="tests/review/panel.py",
                source="os.urandom",
                ordered_pool=drawn,
            ),
            out,
            indent=1,
        )
        out.write("\n")
    assert min(drawn) >= 1_000_000 and len(set(excluded + drawn)) == len(excluded) + 6
    units = [calib_cell.draw_unit(seed) for seed in excluded + drawn]
    for get in (lambda u: u["params"], lambda u: u["plate"]["pose"]):
        assert len({np.asarray(get(u)).tobytes() for u in units}) == len(units)
    for root in (hidden, TASK / "environment/setup/lab"):
        with (root / "units.json").open("x") as out:
            json.dump(data, out, indent=1)
            out.write("\n")


if __name__ == "__main__":
    main(*sys.argv[1:])
