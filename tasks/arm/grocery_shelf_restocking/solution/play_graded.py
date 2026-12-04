"""The oracle of the dual mode's graded episode (experiment): the task's privileged reference (oracle/wire_world.py's
Oracle: the reference driven over the grading wire on a shadow of the world that the token's truth sets every step)
played on the graded episode through the agent-side client (~/commission/client.py), as the agent account, then
finished. solution/solve.sh runs it after it has left main's reference submission in the submission folder, which the
start then freezes as the program item.

The start carries the reference's token (solution/oracle_token); the graded episode's service compares its sha256 with
the one it holds and, on a match, attaches `truth` (ShelfEnv.truth: the unit, the seed, the full state) to every
observation, as the offline grader does for the token-holding submission. The reference answers each observation as it
answers the grader's `act` requests (Oracle.act, with the request index the grader would send: the actions applied so
far), and the graded episode never asks a step twice. It runs with the numerics pins that the grader's launcher gives a
controller (tests/nonet_exec.py controller_env) and the threads and rendering settings of the reference's run.sh, set
here before numpy loads.
"""

import os
import sys

PIN = {"OPENBLAS_CORETYPE": "Haswell", "OPENBLAS_L2_SIZE": "256",
       "NPY_DISABLE_CPU_FEATURES": "X86_V4 AVX512_ICL AVX512_SPR", "OPENBLAS_NUM_THREADS": "1",
       "OMP_NUM_THREADS": "1", "OPENCV_IPP": "avx2", "MKL_NUM_THREADS": "1", "MUJOCO_GL": "osmesa",
       "PYOPENGL_PLATFORM": "osmesa"}
os.environ.update(PIN)
try:
    with open("/proc/cpuinfo") as _f:
        if "avx512f" in set(_f.read().split()):
            os.environ["OPENCV_CPU_DISABLE"] = "AVX512-SKX"
except OSError:
    pass

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "oracle"))
sys.path.insert(0, os.path.join(os.environ.get("ALE_HOME", "/home/user"), "commission"))

from client import connect_graded  # noqa: E402
from wire_world import Oracle  # noqa: E402

SETTLE = 20          # the scene's settling steps: the first observation carries t = 20, the grader's first request t = 0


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
            action = oracle.act(max(0, int(obs["t"]) - SETTLE), obs)
            obs = g.step([float(a) for a in action])
            steps += 1
    finally:
        oracle.stop()
    g.finish()
    st = g.status()
    g.close()
    print("[oracle] graded episode played: %d actions, %d steps, ended %s (%s)" % (
        steps, st["steps"], st["ended"], st["end"]), file=sys.stderr)


if __name__ == "__main__":
    main()
