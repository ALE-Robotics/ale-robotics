
"""The installed reference uses the live cell only with the authenticated engine pose."""
import os
from pathlib import Path
import sys

home = Path(os.environ.get("ALE_HOME", "/home/user"))
program = home / "submission"
sys.path[:0] = [str(home), str(program)]
from graded_belt import connect_graded  # noqa: E402
from belt import solve  # noqa: E402

if __name__ == "__main__":
    os.environ["ARB_GIVEN_DIR"] = str(home / "given")
    with connect_graded() as cell:
        cell._call("start", token=(program / ".oracle_token").read_text().strip())
        if not cell._call("get_state_privileged").get("engine_pos"):
            raise RuntimeError("the authenticated call was unavailable")
        solve(cell)
        if not cell.status()["ended"]:
            cell.finish()
