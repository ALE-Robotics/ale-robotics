"""The authenticated reference plays once after installing its complete program."""
import json
import os
import sys
from pathlib import Path

home = Path(os.environ.get("ALE_HOME", "/home/user"))
submission = home / "submission"
sys.path[:0] = [str(submission), str(home)]
from graded_lab import connect_graded  # noqa: E402
from controller import Controller  # noqa: E402


def main():
    key = (submission / ".oracle_token").read_text().strip()
    solver = Controller()
    with connect_graded() as lab:
        lab._call("start", oracle_token=key)
        event = lab.observe()
        while not event["ended"]:
            obs = event["observation"]
            if not obs.get("truth", {}).get("vessel_class"):
                raise RuntimeError("reference observation unavailable")
            action = solver.act(event["t"], obs)
            event = lab.step(json.loads(json.dumps(action, allow_nan=False)))
        lab.finish()


if __name__ == "__main__":
    main()
