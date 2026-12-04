"""The oracle of the dual mode's graded episode (experiment): the task's privileged reference (oracle/wire_world.py's
Oracle, the same object that answers the grading wire in oracle_main.py) played on the graded episode through the
agent-side client (~/graded/client.py), as the agent account, then finished. solution/solve.sh runs it after it has
left main's reference submission in the submission folder, which the start then freezes as the program item.

The start carries the reference's token (solution/oracle_token); the graded episode's service compares its sha256 with
the one it holds and, on a match, adds `truth` (door_env.DoorEnv.truth: the unit, the seed and the world's state) to
every observation, as the offline grader does for the token-holding submission. The Oracle builds its shadow of the
world from that truth and runs the reference on it, exactly as over the grading wire (which also asks a few steps
twice; the graded episode never does). Once the reference is done it answers holds until the episode's own end.
"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "oracle"))
sys.path.insert(0, os.path.join(os.environ.get("ALE_HOME", "/home/user"), "graded"))

from client import connect_graded  # noqa: E402
from wire_world import Oracle  # noqa: E402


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
        oracle.stop()
        g.close()
    print("[oracle] graded episode played: %d steps, ended %s (%s), images %d" % (
        steps, st["ended"], st["end"], st["images_requested"]), file=sys.stderr)


if __name__ == "__main__":
    main()
