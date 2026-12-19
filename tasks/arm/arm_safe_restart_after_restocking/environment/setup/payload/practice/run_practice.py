#!/usr/bin/env python3
"""Drive a submission against the local development cell using the documented JSON protocol."""
import argparse
import json
import os
from pathlib import Path
import random
import select
import signal
import socket
import subprocess
import time

ADDRESS = "/run/restartlab/practice.sock"
READY_TIMEOUT = 8.0
STEP_TIMEOUT = 2.0
MAX_RESTARTS = 3
LIMIT = 1 << 20
BUDGET = 2600.0


def remaining(deadline):
    delay = deadline - time.monotonic()
    if delay <= 0:
        raise TimeoutError("controller deadline")
    return delay


class Reply(dict):
    """The decoded object and its original, bounded UTF-8 line."""

    def __init__(self, fields, line):
        super().__init__(fields)
        self.line = line


class Wire:
    """The controller runs locally, under the caller, with a private process group."""

    def __init__(self, submission):
        self.submission = submission
        self.proc = None
        self.buffer = bytearray()
        self.launches = 0
        self.seconds = 0.0

    def _read(self, deadline):
        while b"\n" not in self.buffer:
            fd = self.proc.stdout.fileno()
            if not select.select([fd], [], [], remaining(deadline))[0]:
                raise TimeoutError("controller read deadline")
            data = os.read(fd, 65536)
            if not data:
                raise RuntimeError("controller output closed")
            self.buffer.extend(data)
            if len(self.buffer) > LIMIT and b"\n" not in self.buffer[:LIMIT]:
                raise RuntimeError("oversized reply")
        if self.buffer.count(b"\n") > 8:
            raise RuntimeError("too many pending replies")
        end = self.buffer.index(10) + 1
        if end > LIMIT:
            raise RuntimeError("oversized reply")
        self.last_line = bytes(self.buffer[:end])
        line = self.last_line.decode("utf-8").strip()
        del self.buffer[:end]
        remaining(deadline)
        return line

    def _write(self, data, deadline):
        fd = self.proc.stdin.fileno()
        while data:
            if not select.select([], [fd], [], remaining(deadline))[1]:
                raise TimeoutError("controller write deadline")
            try:
                data = data[os.write(fd, data):]
            except BlockingIOError:
                continue

    def start(self):
        if self.launches > MAX_RESTARTS or self.seconds >= BUDGET:
            raise RuntimeError("restart or controller time budget exhausted")
        self.launches += 1
        self.buffer.clear()
        then = time.monotonic()
        deadline = then + min(READY_TIMEOUT, BUDGET - self.seconds)
        self.proc = subprocess.Popen(
            ["/usr/bin/nice", "-n", "19", "/bin/bash", "run.sh"],
            cwd=self.submission,
            env={"PATH": "/opt/venv/bin:/usr/local/bin:/usr/bin:/bin", "HOME": "/home/user", "LANG": "C.UTF-8"},
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, bufsize=0, start_new_session=True)
        try:
            os.set_blocking(self.proc.stdin.fileno(), False)
            for _ in range(200):
                if self._read(deadline) == "READY":
                    os.killpg(self.proc.pid, signal.SIGSTOP)
                    return
            raise RuntimeError("expected READY")
        finally:
            self.seconds += time.monotonic() - then

    def reply(self, message):
        then = time.monotonic()
        deadline = then + min(STEP_TIMEOUT, BUDGET - self.seconds)
        os.killpg(self.proc.pid, signal.SIGCONT)
        try:
            self._write(message, deadline)
            for _ in range(1000):
                data = self._read(deadline)
                if data:
                    answer = json.loads(data)
                    if not isinstance(answer, dict):
                        raise RuntimeError("expected an object")
                    remaining(deadline)
                    return Reply(answer, self.last_line)
            raise RuntimeError("too many blank lines")
        finally:
            self.seconds += time.monotonic() - then
            os.killpg(self.proc.pid, signal.SIGSTOP)

    def stop(self, clean=False):
        if self.proc is None:
            return
        proc = self.proc
        self.proc = None
        try:
            if clean:
                os.killpg(proc.pid, signal.SIGCONT)
                os.write(proc.stdin.fileno(), b'{"type": "close"}\n')
                proc.wait(timeout=2)
        except (OSError, subprocess.TimeoutExpired):
            pass
        finally:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            proc.stdin.close()
            proc.stdout.close()
            proc.wait()


def play(index, seed, reply, trace=None):
    """A trace stores exactly the public messages seen by the controller."""
    with socket.socket(socket.AF_UNIX) as s:
        s.settimeout(120)
        s.connect(ADDRESS)
        s.sendall((json.dumps({"episode": index, "seed": seed}) + "\n").encode())
        with s.makefile("rb") as source:
            while True:
                line = source.readline(LIMIT + 1)
                if len(line) > LIMIT or not line.endswith(b"\n"):
                    raise RuntimeError("practice ended without a result")
                msg = json.loads(line)
                if "error" in msg:
                    raise RuntimeError(msg["error"])
                if "transfers" in msg:
                    return msg["transfers"]
                if msg.get("type") not in ("reset", "act"):
                    raise RuntimeError("unexpected practice message")
                answer = reply(line)
                if msg["type"] == "reset":
                    if answer.get("ok") is not True:
                        raise RuntimeError("expected a successful reset acknowledgement")
                else:
                    action = answer.get("action")
                    if type(action) not in (int, float) or not 0 <= action <= 1:
                        raise RuntimeError("expected a speed override in [0, 1]")
                # Reformatting a legal line can take it past the size limit.
                if isinstance(answer, Reply):
                    data = answer.line
                else:
                    data = (json.dumps(answer, allow_nan=False) + "\n").encode()
                if len(data) > LIMIT:
                    raise RuntimeError("oversized reply")
                s.sendall(data)
                if trace is not None:
                    trace.write(line)
                    trace.write(data)


def main():
    ap = argparse.ArgumentParser(description="Local practice, at most ten starts per sandbox.")
    ap.add_argument("--submission", type=Path, default=Path("/home/user/submission"))
    ap.add_argument("--seed", type=int, help="vary plant and sensor draws, with no posted quota")
    ap.add_argument("--start", type=int, default=0, help="first practice index, zero through nine")
    ap.add_argument("--episodes", type=int, default=5)
    ap.add_argument("--trace", type=Path, help="directory for public requests and replies in JSON Lines")
    args = ap.parse_args()
    if args.start < 0 or args.episodes < 1 or args.start + args.episodes > 10:
        ap.error("use a nonempty range within practice indices 0 through 9")
    if not (args.submission / "run.sh").is_file():
        ap.error("missing run.sh in the submission directory")
    if args.trace:
        args.trace.mkdir(parents=True, exist_ok=True)
    wire = Wire(args.submission)
    rng = random.Random(args.seed)
    failed = False
    try:
        for i in range(args.start, args.start + args.episodes):
            before = wire.seconds
            if wire.proc is None:
                wire.start()
            seed = None if args.seed is None else rng.getrandbits(63)
            dest = (args.trace / f"ep{i:02d}.jsonl").open("wb") if args.trace else None
            try:
                total = play(i, seed, wire.reply, dest)
                print(f"ep{i:02d} transfers={total} controller_s={wire.seconds - before:.3f}", flush=True)
            except (RuntimeError, ValueError, OSError, RecursionError) as exc:
                failed = True
                wire.stop()
                print(f"ep{i:02d} interrupted ({exc})", flush=True)
            finally:
                if dest:
                    dest.close()
    finally:
        wire.stop(clean=True)
    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
