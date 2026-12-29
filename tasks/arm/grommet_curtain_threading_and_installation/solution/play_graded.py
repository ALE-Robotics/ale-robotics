"""Play the single live graded curtain episode with the installed privileged reference."""

import json
import os
from pathlib import Path
import sys

home = Path(os.environ.get("ALE_HOME", "/home/user"))
submission = home / "submission"
given = home / "given"
sys.path[:0] = [str(home), str(submission), "/opt/curtain"]

from graded_curtain import connect_graded  # noqa: E402
from mujoco_expert import CurtainOracle  # noqa: E402


def main():
    fixtures = json.loads((given / "scene_calibration.json").read_text())
    oracle = CurtainOracle(given / "mobile_fr3_duo.urdf", given / "calibration.json", fixtures)
    oracle.reset()
    token = (submission / ".oracle_token").read_text().strip()
    with connect_graded() as cell:
        cell._call("start", token=token)
        snap = cell.observe()
        t = int(snap["t"])
        obs = snap["obs"]
        if "privileged" not in obs:
            raise RuntimeError("authenticated privileged observation was unavailable")
        while not snap.get("ended"):
            action = oracle.act(t, obs)
            if oracle.phase == "installed" or oracle.stop_reason is not None:
                break
            snap = cell.act(action)
            if snap.get("ended"):
                break
            t = int(snap["t"])
            obs = snap["obs"]
        if not cell.status()["ended"]:
            cell.finish()


if __name__ == "__main__":
    main()
