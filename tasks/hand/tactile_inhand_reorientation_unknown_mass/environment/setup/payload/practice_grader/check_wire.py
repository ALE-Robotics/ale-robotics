"""Replay recorded observations through your controller over the grading wire.

    /opt/venv/bin/python3 ~/practice_grader/check_wire.py LOG.jsonl [--submission ~/submission]

Pass a bundled practice log, the file from training/run_trial.py --record,
or one {"t": int, "obs": {...}} per line without a header. The first two
formats start with a metadata line. Only the tick and observation are sent.
Both --submission DIR and --submission=DIR select the submission folder.

The checker runs bash run.sh in a fresh copy and sends reset, recorded
observations and close over the practice wire. It checks READY and reply
lines and reports reply times and invalid actions. This is a protocol check.
It does not simulate physics, enforce the total controller budget or score
the actions.
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import submission_checks as SC  # noqa: E402

READY_S = 120.0
STEP_S = 30.0
MAX_LINE = 65536


def observations(path):
    """Read a practice recording or a plain observation stream in order."""
    first = True
    with open(path, encoding="utf-8") as stream:
        for line_no, line in enumerate(stream, 1):
            if not line.strip():
                continue
            row = json.loads(line)
            if not isinstance(row, dict):
                raise ValueError(f"line {line_no} must be an object")
            if first:
                first = False
                if ("t" not in row and "obs" not in row
                        and {"shape", "ending"} <= row.keys()
                        and ("manipulation" in row or "part" in row)):
                    continue
            if type(row.get("t")) is not int or not isinstance(row.get("obs"), dict):
                raise ValueError(f"line {line_no} requires an integer t and an observation object")
            yield row["t"], row["obs"]


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("recording", metavar="LOG.jsonl")
    parser.add_argument("--submission", default=os.path.expanduser("~/submission"))
    args = parser.parse_args()
    sub = args.submission
    try:
        rows = list(observations(args.recording))
        if not rows:
            raise ValueError("log has no observations")
    except (OSError, ValueError) as exc:
        print("Invalid recording:", exc, file=sys.stderr)
        return 2
    ok, why, _ = SC.check_submission(sub)
    if not ok:
        print("REFUSED:", why)
        return 1
    tmp = tempfile.mkdtemp(prefix="checkwire-")
    work = os.path.join(tmp, "submission")
    shutil.copytree(sub, work, symlinks=True)
    env = SC.run_environment(tmp, tmp)
    proc = subprocess.Popen(
        SC.nonet_argv(["bash", "run.sh"]), cwd=work, env=env,
        stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL, universal_newlines=True, bufsize=1)
    errors, slowest = [], []
    try:
        import select
        def read_line(deadline_s, what):
            end = time.monotonic() + deadline_s
            buf = bytearray()
            while time.monotonic() < end:
                r, _, _ = select.select([proc.stdout], [], [],
                                        max(0.05, end - time.monotonic()))
                if not r:
                    continue
                # os.read, not .read(1): the text-mode buffer would prefetch
                # the chunk, drain the fd, and leave select blocking while the
                # rest of the line sits in the buffer.
                b = os.read(proc.stdout.fileno(), 1)
                if not b:
                    raise WireError("closed stdout during " + what)
                buf.extend(b)
                if len(buf) > MAX_LINE:
                    raise WireError("reply line over 64 KiB")
                if b == b"\n":
                    return buf.decode("utf-8")
            raise WireError("deadline exceeded during " + what)
        deadline = time.monotonic() + READY_S
        while time.monotonic() < deadline:
            if read_line(max(0.01, deadline - time.monotonic()),
                         "READY").strip() == "READY":
                break
        else:
            raise WireError("no READY within 120 s")
        proc.stdin.write(json.dumps({"type": "reset"}) + "\n")
        proc.stdin.flush()
        rep = json.loads(read_line(STEP_S, "reset"))
        if not isinstance(rep, dict) or rep.get("ok") is not True:
            raise WireError("reset refused: %r" % rep)
        for tick, obs in rows:
            t0 = time.monotonic()
            proc.stdin.write(json.dumps(
                {"type": "act", "t": tick, "obs": obs}) + "\n")
            proc.stdin.flush()
            rep = json.loads(read_line(STEP_S, "act"))
            dt = time.monotonic() - t0
            slowest.append(dt)
            if not isinstance(rep, dict) or not SC.valid_action(rep.get("action")):
                errors.append((tick, "bad action: %r" % (rep,)[:160]))
        proc.stdin.write(json.dumps({"type": "close"}) + "\n")
        proc.stdin.flush()
        rep = json.loads(read_line(STEP_S, "close"))
        if not isinstance(rep, dict) or rep.get("ok") is not True:
            raise WireError("close refused")
    except WireError as e:
        errors.append((None, str(e)))
    except (ValueError, OSError) as e:
        errors.append((None, "protocol error: %s" % e))
    finally:
        proc.kill()
        proc.wait()
        shutil.rmtree(tmp, ignore_errors=True)
    slowest.sort(reverse=True)
    print(json.dumps({
        "requests": len(rows), "errors": errors[:10],
        "slowest_replies_s": [round(s, 2) for s in slowest[:5]],
        "ok": not errors}, indent=1))
    return 0 if not errors else 1


class WireError(Exception):
    pass


if __name__ == "__main__":
    sys.exit(main())
