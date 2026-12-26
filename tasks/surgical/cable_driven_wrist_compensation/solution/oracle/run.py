"""The reference program: calibrate a freshly mounted instrument from its calibration
recording, then compensate the requested trajectories.

  python3 run.py <instrument_dir> <response.json>

The reference requires the token-gated endoscope extrinsics. It still estimates all
joint angles from the recorded images and fits the cable model from the motor log.
"""

import json
import os
import sys


def main():
    folder, resp_path = sys.argv[1], sys.argv[2]
    # Without a valid token the grader supplies only the reported pose.
    with open(os.path.join(folder, "calibration", "endoscope_pose.json")) as f:
        if "oracle_extrinsics" not in json.load(f):
            return
    import compensate
    import fit
    with open(os.path.join(folder, "request.json")) as f:
        req = json.load(f)
    resp = compensate.compensate(fit.identify(folder), req)
    tmp = resp_path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(resp, f)
    os.replace(tmp, resp_path)


if __name__ == "__main__":
    main()
