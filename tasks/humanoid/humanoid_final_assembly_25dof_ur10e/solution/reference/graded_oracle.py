"""Oracle driver of the graded episode (dual mode): plays it with the privileged reference program through the
agent-side client, as an agent would drive it (connect_graded, start, the cell's calls, finish), except that the start
carries the oracle token (the service then answers the cell's two privileged reads on the graded episode's layout)."""

import argparse
import importlib.util
import os
import sys
import time


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--token", required=True, help="the oracle token file")
    ap.add_argument("--program", required=True, help="the reference program (assemble.py, solve(cell))")
    ap.add_argument("--lib", required=True, help="the given library (~/given/lib)")
    args = ap.parse_args(argv)
    sys.path.insert(0, args.lib)
    from arm.assembly_humanoid.graded import CellError, connect_graded
    with open(args.token) as fh:
        token = fh.read().strip()
    spec = importlib.util.spec_from_file_location("assemble", args.program)
    program = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(program)
    cell = None
    for attempt in range(60):               # the service is up once setup has returned; a busy socket is retried
        try:
            cell = connect_graded()
            break
        except CellError as e:
            print("[oracle] connect: %s (attempt %d)" % (e, attempt + 1), flush=True)
            time.sleep(5.0)
    if cell is None:
        raise SystemExit("[oracle] the graded episode's service could not be reached")
    t0 = time.time()
    try:
        print("[oracle] before the start: %s" % (cell.status(),), flush=True)
        print("[oracle] start: %s" % (cell._call("start", oracle_token=token),), flush=True)
        try:
            program.solve(cell)
        finally:
            try:
                print("[oracle] finish: %s (%.0f s after the start)" % (cell.finish(), time.time() - t0), flush=True)
            except CellError as e:
                print("[oracle] finish: %s" % (e,), flush=True)
            print("[oracle] at the end: %s" % (cell.status(),), flush=True)
    finally:
        cell.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
