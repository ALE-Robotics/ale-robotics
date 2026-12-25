"""Probe: the program's run environment as documented in instruction.md (prints it to stderr, steps once, returns)."""
import os
import sys


def solve(cell):
    for k in sorted(os.environ):
        print("[env] %s=%s" % (k, os.environ[k]), file=sys.stderr)
    print("[env] uid=%d euid=%d cwd=%s" % (os.getuid(), os.geteuid(), os.getcwd()), file=sys.stderr)
    cell.step(1)
