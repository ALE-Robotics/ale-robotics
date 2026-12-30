"""Command line of the works' client: status | submit <stage> | order-kit | declare-mode <mode> | redeliver <stage>."""

import argparse
import json
import sys

from . import Works, WorksError


def main(argv=None):
    ap = argparse.ArgumentParser(prog="msworks_client", description="the works service from the command line")
    ap.add_argument("--socket", default=None, help="the works' control socket")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status")
    s = sub.add_parser("submit")
    s.add_argument("stage", help="the stage's key or number")
    sub.add_parser("order-kit")
    d = sub.add_parser("declare-mode")
    d.add_argument("mode", choices=("program", "live"))
    r = sub.add_parser("redeliver")
    r.add_argument("stage", help="the stage's key or number")
    args = ap.parse_args(argv)
    w = Works(args.socket)
    try:
        if args.cmd == "status":
            out = w.status()
        elif args.cmd == "submit":
            stage = int(args.stage) if args.stage.isdigit() else args.stage
            out = w.submit(stage)
        elif args.cmd == "order-kit":
            out = w.order_kit()
        elif args.cmd == "redeliver":
            out = w.redeliver(int(args.stage) if args.stage.isdigit() else args.stage)
        else:
            out = w.declare_mode(args.mode)
    except WorksError as exc:
        print(json.dumps({"error": exc.code, "detail": exc.detail}, indent=1))
        return 1
    finally:
        w.close()
    print(json.dumps(out, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
