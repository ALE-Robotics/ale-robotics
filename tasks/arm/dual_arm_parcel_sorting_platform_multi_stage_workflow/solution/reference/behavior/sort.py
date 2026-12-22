"""The reference submission of the deployment stage (frozen with the oracle token as .oracle_token beside it): one
privileged call that runs the reference program inside the cell, sent by ``privileged_calls`` (beside this file) on
the wire the program is handed. The station's facts and one frame of every camera are asked for first, so that every
grading of the reference also exercises the public calls and the render path the agents' programs use; a failed
answer to any of them is noted on stderr and does not stop the privileged call."""

import sys

from privileged_calls import PrivilegedWire

CAMERAS = ("infeed", "head", "wrist_left", "wrist_right")


def _ask(what, fn, *args, **kw):
    try:
        fn(*args, **kw)
        return True
    except Exception as e:  # noqa: BLE001 - an error reply or a decoding fault of one public call
        sys.stderr.write("[reference] %s: %s: %s\n" % (what, type(e).__name__, str(e)[:200]))
        return False


def solve(cell):
    wire = PrivilegedWire.of(cell)
    _ask("describe", cell.describe)
    for name in CAMERAS:
        _ask("camera %s" % name, cell.get_camera, name, depth=True)
    return wire.reference_run()
