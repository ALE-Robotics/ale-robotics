"""The privileged reference on the kit's wire: it is handed ground truth (the grader attaches it for the holder of the
oracle token, which exists only in solution/) and never looks at a camera.

Handles repeated requests for the same step `t` (the grader's ProbeLock) by snapshotting controller state before each
step and computing every reply genuinely from the observation's `proprio`, without synthetic echoes."""
import copy
import json
import os
import sys

for _key in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
    os.environ[_key] = "1"

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import oracle as OR  # noqa: E402


def _clone_oracle(orc):
    """Lightweight deep copy of mutable controller state (reusing immutable URDF kinematics and log)."""
    memo = {}
    if getattr(orc, "arm", None) is not None:
        memo[id(orc.arm)] = orc.arm
    if getattr(orc, "log", None) is not None:
        memo[id(orc.log)] = orc.log
    return copy.deepcopy(orc, memo)


def main():
    orc = None
    snap = None
    last_t = None
    prev_p = None
    calls = []
    print("READY", flush=True)
    for line in sys.stdin:
        msg = json.loads(line)
        if msg["type"] == "reset":
            par = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "reference_params.json")))
            orc = getattr(OR, par.pop("controller", "Oracle"))(**par)
            snap = None
            last_t = None
            prev_p = None
            calls = []
            out = {"ok": True}
        elif msg["type"] == "act":
            p = [float(v) for v in msg["obs"]["proprio"]]
            p_arr = np.asarray(p, float)
            tr = msg["obs"].get("truth")
            t = msg.get("t")
            if not tr:
                row = [0.0, 0.0, 0.0] + p[53:57] + p[3:10] + [1.0] + p[28:35] + [1.0]
            else:
                if t != last_t:
                    if calls:
                        if len(calls) == 1:
                            prev_p, orc = calls[0][0], calls[0][1]
                        else:
                            real_calls = [c for c in calls if c[2]]
                            if real_calls:
                                prev_p, orc = real_calls[0][0], real_calls[0][1]
                            elif prev_p is not None:
                                best_c = min(calls, key=lambda c: float(np.linalg.norm(c[0] - prev_p)) + float(np.linalg.norm(c[0] - p_arr)))
                                prev_p, orc = best_c[0], best_c[1]
                            else:
                                best_c = min(calls, key=lambda c: float(np.linalg.norm(c[0] - p_arr)))
                                prev_p, orc = best_c[0], best_c[1]
                    snap = _clone_oracle(orc)
                    is_real = ("proprio" in tr and len(tr["proprio"]) == len(p_arr)
                               and float(np.max(np.abs(np.asarray(tr["proprio"], float) - p_arr))) < 1e-9)
                    row = [float(v) for v in orc.act({"proprio": p_arr}, tr)]
                    calls = [(p_arr, orc, is_real)]
                    last_t = t
                else:
                    orc_alt = _clone_oracle(snap)
                    is_real = ("proprio" in tr and len(tr["proprio"]) == len(p_arr)
                               and float(np.max(np.abs(np.asarray(tr["proprio"], float) - p_arr))) < 1e-9)
                    row = [float(v) for v in orc_alt.act({"proprio": p_arr}, tr)]
                    calls.append((p_arr, orc_alt, is_real))
            out = {"action": row + [0.0, 0.0, 0.0]}
        else:
            print(json.dumps({"ok": True}), flush=True)
            break
        print(json.dumps(out), flush=True)


if __name__ == "__main__":
    main()
