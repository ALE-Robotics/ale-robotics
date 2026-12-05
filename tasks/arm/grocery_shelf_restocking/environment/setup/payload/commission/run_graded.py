"""Run your controller in the graded episode, over the grading wire.

    /opt/venv/bin/python3 /home/user/commission/run_graded.py [--start] [--steps N] [--finish]
        [--submission /home/user/submission]

It starts your controller as commission/run_bench.py does (a fresh copy of the submission folder in an empty temporary
home, `bash run.sh` with only PATH, HOME, LANG and the numerics variables set, only AF_UNIX sockets, at the lowest
scheduling priority) and, once it has printed READY, connects to the graded episode's service. With --start it first
starts the graded episode (once per session: that freezes the submission folder as it is and ends commissioning);
without it, it continues the episode where it stands, from its latest observation. The controller gets `reset`, then
`act` requests with the graded episode's observations and the request index the grader would send there (the actions
applied so far in the episode: 0 at its start; the observation's own `t` counts the scene's 20 settling steps too).
The wire's deadlines apply (READY within 120 s, each reply within 30 s, a reply line at most 4 MiB): a missed one stops
the run with nothing applied for that step, and the episode stays where it is. There is no controller time budget and
no repeated request. A malformed action stops the run too, with nothing applied (at grading it would score the episode
0). The run stops when the episode is over, after --steps N steps, or at such a stop; with --finish it then ends the
graded episode. It prints the steps it ran and the episode's status, and nothing about the restocking.
"""

import argparse
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from commission.client import GradedError, connect_graded  # noqa: E402
from commission.run_bench import Controller, WireError, images_asked, valid_action  # noqa: E402

SETTLE = 20          # the scene's settling steps: the first observation carries t = 20, the grader's first request t = 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", action="store_true", help="start the graded episode first (once per session)")
    ap.add_argument("--steps", type=int, default=0, help="stop after this many steps (0: run to the episode's end)")
    ap.add_argument("--finish", action="store_true", help="end the graded episode when the run stops")
    ap.add_argument("--submission", default="/home/user/submission")
    a = ap.parse_args()
    if not os.path.isfile(os.path.join(a.submission, "run.sh")):
        print(json.dumps({"error": "no run.sh in {}".format(a.submission)}))
        return 2
    ran = images = 0
    stopped = None
    t_start = time.monotonic()
    # the controller first, the graded episode once it has printed READY
    try:
        ctl = Controller(a.submission)
    except WireError as exc:
        print(json.dumps({"stopped": "the controller did not start: {}".format(exc), "steps_run": 0,
                          "note": "the graded episode was not touched"}, indent=1))
        return 0
    g = None
    try:
        g = connect_graded()
        obs = g.start() if a.start else g.observe()
        ctl.request({"type": "reset"})
        while not g.done and obs is not None and (not a.steps or ran < a.steps):
            act = ctl.act(max(0, int(obs["t"]) - SETTLE), obs)
            if not valid_action(act):
                raise WireError("malformed action (9, 16 or 10 finite numbers, the camera bits an integer 0-15, or "
                                "[0]): nothing was applied")
            obs = g.step(act)
            ran += 1
            images += images_asked(act)
    except WireError as exc:
        stopped = "the controller's wire: {}".format(str(exc)[:200])
    except GradedError as exc:
        stopped = "the graded episode's service refused: {}".format(exc)
    finally:
        ctl.stop()
        st = None
        if g is not None:
            try:
                if a.finish and not g.done:
                    g.finish()
                st = g.status()
            except (GradedError, OSError, ValueError):
                pass
            g.close()
    print(json.dumps({"steps_run": ran, "images_asked": images, "stopped": stopped, "status": st,
                      "wall_s": round(time.monotonic() - t_start, 1),
                      "note": "the graded episode: this says where it stands, never how the restocking went"},
                     indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
