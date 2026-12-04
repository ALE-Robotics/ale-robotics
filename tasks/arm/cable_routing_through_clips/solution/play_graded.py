"""The oracle of the dual mode's graded episode (experiment): the task's privileged reference (oracle/oracle_main.py's
Oracle, the same object that answers the grading wire, driving the fitter's program) played on the graded board
through the agent-side client (~/commission/client.py), as the agent account; it hands the job over at its end.
solution/solve.sh runs it after it has left main's reference submission in the submission folder, which the start then
freezes as the program item.

The start carries the reference's token (solution/oracle_token); the graded episode's service compares its sha256 with
the one it holds and, on a match, adds `truth` (harness_sim.Cell.truth: the fixtures as mounted, the cable's points,
the connector's pull, and the real observation's numbers) to every observation, as the offline grader does for the
token-holding submission. The Oracle acts on that truth exactly as over the grading wire (which also asks a few steps
twice; the graded episode never does).
"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "oracle"))
sys.path.insert(0, os.environ.get("ALE_HOME", "/home/user"))

from commission.client import connect_graded  # noqa: E402
from oracle_main import Oracle  # noqa: E402


def main():
    with open(os.path.join(HERE, "oracle_token")) as f:
        token = f.read().strip()
    g = connect_graded()
    if g.status()["started"]:
        sys.exit("[oracle] the graded episode was started already")
    obs = g._call("start", {"token": token})["obs"]     # the client's start() has no token: the reference speaks the wire
    oracle = Oracle()
    oracle.reset()
    steps = 0
    try:
        while obs is not None and not g.done:
            obs = g.step(oracle.act(int(obs["t"]), obs))
            steps += 1
        g.finish()
        st = g.status()
    finally:
        g.close()
    print("[oracle] graded episode played: %d steps, ended %s (%s), images %d" % (
        steps, st["ended"], st["end"], st["images_requested"]), file=sys.stderr)


if __name__ == "__main__":
    main()
