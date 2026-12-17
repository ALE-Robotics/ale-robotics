"""The reference solution (token-privileged): the fitting program, with the engine's pose read from the cell's
privileged call instead of estimated from the front camera. Without its token the cell refuses that call and the
program ends at once, before any step (it then scores 0)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import hseq  # noqa: E402
from beltcell.client import CellError  # noqa: E402


def solve(cell):
    try:
        truth = cell._call("get_state_privileged")
    except CellError as e:
        print("[oracle] no privileged truth (%s): nothing done" % e, file=sys.stderr)
        return
    given = os.environ.get("ARB_GIVEN_DIR", os.path.expanduser("~/given"))
    s = hseq.Seq(cell, given)
    s.truth = truth
    err = s.run()
    print("[belt] end:", err, file=sys.stderr)
    for row in s.log:
        print("[belt]", str(row)[:400], file=sys.stderr)
