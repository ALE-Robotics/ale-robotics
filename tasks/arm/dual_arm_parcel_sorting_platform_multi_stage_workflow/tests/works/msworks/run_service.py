"""Start the works service from a path (isolated mode ignores PYTHONPATH):

    python -I -B <this file> --config works.json [--dev-root DIR] [--foreground]
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from msworks.service import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
