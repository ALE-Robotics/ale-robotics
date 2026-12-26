"""Bound decoding of a wrist response before sending usable commands to the grader."""

import json
import math
import resource
import sys


def parse():
    resource.setrlimit(resource.RLIMIT_AS, (1024**3, 1024**3))
    lengths = json.loads(sys.argv[1])
    payload = json.loads(sys.stdin.buffer.read(200 * 1024**2 + 1))
    items = payload.get("episodes", [])
    if not isinstance(items, list):
        return {}
    out = {}
    for item in items:
        if not isinstance(item, dict):
            continue
        name = item.get("id")
        if not isinstance(name, str) or name not in lengths:
            continue
        # Preserve the last entry for each requested ID, including an invalid last entry.
        out.pop(name, None)
        rows = item.get("motor_cmd")
        if not isinstance(rows, list) or len(rows) != lengths[name]:
            continue
        try:
            if all(isinstance(row, list) and len(row) == 3
                   and all(type(v) in (int, float) and math.isfinite(v) for v in row)
                   for row in rows):
                out[name] = [[float(v) for v in row] for row in rows]
        except OverflowError:
            continue
    return out


if __name__ == "__main__":
    try:
        response = parse()
        print(json.dumps(response, allow_nan=False, separators=(",", ":")))
    except (ValueError, TypeError, AttributeError, OverflowError, RecursionError, MemoryError, SyntaxError):
        sys.exit(2)
