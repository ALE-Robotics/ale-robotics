"""Writes the engineer's rehearsal runner (``agent_tools/run_shift.py``) from its template and the grader's own code:
the no-network filter's source, the bounds' source, the watch's functions (the run folder, the program's processes,
the naming of a bound) and the program environment's pinned variables, so that the
runner's regime is the grader's by construction (a test regenerates it and compares).

    python -B -m msstation.docs.gen_tools [--check]
"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.dirname(HERE)
TEMPLATE = os.path.join(PKG, "agent_tools", "run_shift.py.in")
OUT = os.path.join(PKG, "agent_tools", "run_shift.py")


def render():
    from msstation.cellkit import bounds, nonet, runner
    with open(TEMPLATE, encoding="utf-8") as fh:
        text = fh.read()
    pins = "{\n" + "".join("    %r: %r,\n" % (k, v) for k, v in sorted(runner.PINNED_ENV.items())) + "}"
    text = text.replace("@PINNED_ENV@", pins)
    text = text.replace("@NONET_SRC@", "r'''" + nonet.NONET_SRC + "'''")
    text = text.replace("@BOUND_SRC@", "r'''" + bounds.BOUND_SRC + "'''")
    text = text.replace("@WATCH_SRC@", watch_src())
    return text


def watch_src():
    """The grader's own functions the runner's watch uses (their source, as they are in ``cellkit.bounds``)."""
    import inspect
    from msstation.cellkit import bounds
    parts = ["BOUND_NAMES = %r" % (bounds.BOUND_NAMES,), "TRIP_BOUNDS = %r" % (bounds.TRIP_BOUNDS,)]
    for fn in (bounds.folder_usage, bounds.remove_tree, bounds._children, bounds.tree_usage,
               bounds.disk_free, bounds.name_end):
        parts.append(inspect.getsource(fn).rstrip())
    return "\n\n\n".join(parts) + "\n"


def main(argv):
    text = render()
    if "--check" in argv:
        with open(OUT, encoding="utf-8") as fh:
            return 0 if fh.read() == text else 1
    with open(OUT, "w", encoding="utf-8") as fh:
        fh.write(text)
    return 0


if __name__ == "__main__":
    sys.path.insert(0, os.path.dirname(PKG))
    sys.exit(main(sys.argv[1:]))
