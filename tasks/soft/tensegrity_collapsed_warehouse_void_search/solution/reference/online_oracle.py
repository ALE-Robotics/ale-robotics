"""The oracle's graded episode (dual mode): the privileged reference program on THE graded episode, through the
agent-side client.

    python3 -I -B online_oracle.py <the given library folder> <this folder>

It connects to the graded episode's service (voidcell.graded.connect_graded), starts the graded episode with the
oracle token (start's only parameter the service accepts, and only with the token whose sha256 it holds; the agent's
client has no such option), runs this folder's operate.py solve(station) on it (the mission, one camera frame, the
telemetry and the status, then the privileged reference_run: the reference program inside the cell, the same call
sequence as the offline oracle's episodes) and finishes the episode. The connection stays open through reference_run,
which takes several minutes of wall clock."""

import importlib.util
import os
import sys


def main(argv):
    lib, here = argv[1], argv[2]
    sys.path.insert(0, lib)
    from voidcell.graded import connect_graded
    token = open(os.path.join(here, "oracle_token")).read().strip()
    spec = importlib.util.spec_from_file_location("oracle_operate", os.path.join(here, "operate.py"))
    operate = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(operate)
    station = connect_graded()
    print("[oracle] graded episode's service: %s; status %s" % (station.service, station.graded_status()),
          file=sys.stderr)
    res = station._call("start", oracle_token=token)
    print("[oracle] graded episode started: %s" % (res,), file=sys.stderr)
    operate.solve(station)
    print("[oracle] finish: %s" % (station.finish(),), file=sys.stderr)
    print("[oracle] status %s" % (station.graded_status(),), file=sys.stderr)
    station.close()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
