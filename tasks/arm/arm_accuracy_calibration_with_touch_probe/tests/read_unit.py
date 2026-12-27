"""Read one bounded response with the public schema in an isolated interpreter."""

import json
import os
import resource
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import submission_format as sf  # noqa: E402


def main():
    resource.setrlimit(resource.RLIMIT_AS, (256 * 1024**2, 256 * 1024**2))
    n, k, limits = json.loads(sys.argv[1])
    try:
        rows = sf.parse(sys.stdin.buffer.read(sf.MAX_BYTES + 1), n, k, limits)
        print(json.dumps(rows, allow_nan=False, separators=(",", ":")))
    except (ValueError, TypeError, OverflowError, RecursionError, MemoryError, SyntaxError):
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
