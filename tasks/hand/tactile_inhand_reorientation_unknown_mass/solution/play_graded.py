
"""Play with the very controller copied into the program submission."""
import os
import sys
from pathlib import Path

home = Path(os.environ.get("ALE_HOME", "/home/user"))
submission = home / "submission"
sys.path[:0] = [str(submission), str(home)]
os.environ["INHAND_LEAP_DIR"] = str(submission / "leap_hand")

from graded_hand import connect_graded  # noqa: E402
from oracle_ctrl import Oracle  # noqa: E402


def main():
    oracle = Oracle()
    token = (submission / ".oracle_token").read_text().strip()
    with connect_graded() as session:
        started = session._call("start", oracle_token=token)
        if started["program_frozen"]["status"] != "ok":
            raise RuntimeError("could not freeze reorientation program")
        result = session.observe()
        while not result["ended"]:
            obs = result["observation"]
            if "_gt" not in obs:
                raise RuntimeError("missing reference privilege")
            action = oracle.act(result["t"], obs)
            result = session.step(action)
        print("Reference reorientation completed in %d steps" % result["t"], flush=True)


if __name__ == "__main__":
    main()
