"""Check that <out_dir>/trajectories.csv is a regular file within the 64 MiB cap and has a
finite row for every drone and every output instant of the flight. It knows nothing about
accuracy.

  python3 ~/tools/check_output.py <flight_dir> <out_dir>
"""

import csv
import json
import math
import os
import sys

MAX_OUTPUT_BYTES = 64 * 1024 * 1024
MAX_FIELD_CHARS = 4096


def main():
    flight, out = sys.argv[1], sys.argv[2]
    with open(os.path.join(flight, "flight.json")) as mf:
        meta = json.load(mf)
    rate = float(meta["output_rate_hz"])
    drones = {int(d) for d in meta["drones"]}
    n = int(round(float(meta["duration_s"]) * rate))
    want = {(d, k) for d in drones for k in range(n)}
    path = os.path.join(out, "trajectories.csv")
    if os.path.islink(out) or not os.path.isdir(out):
        print("out_dir is missing or a symlink")
        print("not ok")
        sys.exit(1)
    if os.path.islink(path) or not os.path.isfile(path):
        print("trajectories.csv is missing or a symlink")
        print("not ok")
        sys.exit(1)
    size = os.path.getsize(path)
    if size > MAX_OUTPUT_BYTES:
        print("trajectories.csv exceeds 64 MiB ({} bytes)".format(size))
        print("not ok")
        sys.exit(1)
    csv.field_size_limit(MAX_FIELD_CHARS)
    seen, bad = set(), 0
    try:
        with open(path, newline="", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                try:
                    t = float(row["t_s"])
                    d_f = float(row["drone"])
                    p = [float(row["x_m"]), float(row["y_m"]), float(row["z_m"])]
                except (KeyError, TypeError, ValueError, OverflowError):
                    bad += 1
                    continue
                if not (math.isfinite(t) and math.isfinite(d_f) and all(math.isfinite(v) for v in p)):
                    bad += 1
                    continue
                if not (-1e6 <= t <= 1e6 and -16.0 <= d_f <= 32.0):
                    bad += 1
                    continue
                d = int(d_f)
                if d_f != d or d not in drones:
                    bad += 1
                    continue
                k = int(round(t * rate))
                if not (0 <= k < n and abs(t * rate - k) < 0.05):
                    bad += 1
                    continue
                seen.add((d, k))
    except (OSError, csv.Error, UnicodeDecodeError) as exc:
        print("trajectories.csv unreadable ({})".format(str(exc)[:100]))
        print("not ok")
        sys.exit(1)
    missing = want - seen
    print("{} rows expected, {} missing, {} malformed".format(len(want), len(missing), bad))
    if missing or bad:
        print("not ok")
        sys.exit(1)
    print("ok")


if __name__ == "__main__":
    main()
