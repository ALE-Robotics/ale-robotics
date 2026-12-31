"""Who pays when the parser child ends: the works' answer for one run of the measuring child, mapped in one place.

The works run the child (``ctx.child``) under the contract's published limits and their own wall-clock guard, run it
once more when it ends by a published limit or by its own crash, and say how it ended (the result's ``outcome``):

  ok      the child ran to its end (exit 0): its result is read through the works' loader; a description or a
          contract finding (codes ``CONTRACT_CODES``) is the hand-in's; a result the loader refuses, or one that is
          neither, is a fault of the works
  limit   it ended the same way twice by a published limit (CPU seconds, address space, output size) or by its own
          crash (the child also ends with ``LIMIT_EXIT`` after it wrote a result that names the limit it met: the
          compile's CPU seconds, the address space, the output size, or ``measure`` when the instruments failed on
          this hand-in): the hand-in is refused as one the works cannot process, the contract finding ``limits``
          naming the limit (the child's own name for it when its last result says so, else the works' name)
  works   a fault of the works, never the hand-in's: not started, ended by the wall-clock guard, the launcher's own
          refusal, a kill from outside that the child's own limits do not explain (a SIGKILL, SIGTERM, SIGHUP or
          SIGINT with its CPU time well below its CPU-second limit), no exit status (``WorksFault``)

``outcome_of`` is that mapping; the gate makes one ``ctx.child`` call per parse and never runs a child again itself.
``LocalChildren`` runs the same program as plain subprocesses and answers the same way (it runs a child that ended by
a limit or its own crash once more, as the works do): the agent's format checker and the works' own tooling use it.
"""

from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time

__all__ = ["outcome_of", "limit_finding", "LocalChildren", "WorksFault", "RESULT", "MAX_RESULT_BYTES",
           "MAX_RESULT_DEPTH", "LIMIT_EXIT", "LIMIT_CODE", "CONTRACT_CODES", "WORKS_LIMIT_NAMES", "end_of",
           "cpu_spent", "KILL_SIGNALS"]

RESULT = "desc.json"
FORMAT = "mstwin-desc/1"
MAX_RESULT_BYTES = 64 << 20
MAX_RESULT_DEPTH = 64
# the child's exit status after it wrote a result that names a limit it met (the works then run it once more)
LIMIT_EXIT = 3
# the contract finding of a hand-in the works cannot process within a published limit
LIMIT_CODE = "limits"
CONTRACT_CODES = ("files", "xml", "element", "numbers", "compile", "caps", "names", "site_json")
# the works' names of a limit -> the contract's (contract.json "limits")
WORKS_LIMIT_NAMES = {"cpu_s": "child_cpu_s", "mem_bytes": "child_address_space_bytes", "out_bytes": "output_bytes",
                     "file_size": "output_bytes", "crash": "crash"}
CHILD_LIMIT_NAMES = ("child_cpu_s", "child_address_space_bytes", "compile_cpu_s", "output_bytes", "crash")
# exit codes of the works' own launcher (it could not drop to the child's account, or confine its writes)
LAUNCHER_CODES = (96, 97)


class WorksFault(RuntimeError):
    """A failure of the works' own side during an attempt (the attempt is void, never the agent's)."""


def _reject(name):
    raise ValueError("non-finite number %s" % name)


def _read(res):
    """The child's result through the works' loader (ChildResult.read_json), or, for a local run, read strictly from
    its folder. None when there is none or the loader refuses it."""
    reader = getattr(res, "read_json", None)
    if reader is not None:
        try:
            return reader(RESULT, MAX_RESULT_BYTES, MAX_RESULT_DEPTH)
        except Exception:  # noqa: BLE001 - every loader refusal is the works' side
            return None
    out_dir = getattr(res, "out_dir", None)
    path = os.path.join(out_dir, RESULT) if out_dir else None
    if not path or not os.path.isfile(path) or os.path.islink(path):
        return None
    try:
        with open(path, "rb") as fh:
            raw = fh.read(MAX_RESULT_BYTES + 1)
        if len(raw) > MAX_RESULT_BYTES:
            return None
        return json.loads(raw.decode("utf-8"), parse_constant=_reject)
    except (ValueError, UnicodeDecodeError, RecursionError, OSError):
        return None


def limit_finding(name, limits=None):
    """The contract finding of a hand-in refused by the published limit ``name`` (a contract.json limit or
    ``crash``)."""
    if name == "crash":
        detail = "the hand-in could not be processed: the parser ended by its own crash on it (twice)"
    else:
        v = (limits or {}).get(name)
        detail = "the hand-in could not be processed within the published limit %s%s (twice)" % (
            name, "" if v is None else " = %s" % (("%d" % int(v)) if float(v).is_integer() else "%g" % float(v)))
    return {"format": FORMAT, "ok": False, "error": LIMIT_CODE, "limit": name, "detail": detail}


def _own_limit(desc):
    """The limit a child's own result names (None when it names none)."""
    if not isinstance(desc, dict) or desc.get("format") != FORMAT:
        return None
    if desc.get("error") == "limit" and desc.get("limit") in CHILD_LIMIT_NAMES:
        return desc["limit"]
    if desc.get("error") == "measure":
        return "crash"
    return None


def outcome_of(res, limits=None):
    """(the child's result: a description or a contract finding, the works' list of its runs) for one ``ctx.child``
    answer; raises WorksFault for a fault of the works."""
    if res is None:
        raise WorksFault("no child result")
    outcome = getattr(res, "outcome", None)
    runs = [str(r) for r in (getattr(res, "runs", None) or [])]
    if outcome == "works":
        raise WorksFault("the works could not run the child: %s" % str(getattr(res, "works_reason", ""))[:80])
    if outcome == "limit":
        name = _own_limit(_read(res)) or WORKS_LIMIT_NAMES.get(getattr(res, "limit", None), "crash")
        return limit_finding(name, limits), runs
    if outcome != "ok":
        raise WorksFault("the works' answer names no outcome")
    desc = _read(res)
    if not isinstance(desc, dict) or desc.get("format") != FORMAT or not isinstance(desc.get("ok"), bool):
        raise WorksFault("the child left no result the loader takes")
    if desc["ok"] or desc.get("error") in CONTRACT_CODES:
        return desc, runs
    own = _own_limit(desc)
    if own is not None:
        # a result that names its limit but ended with status 0 (it was not run again): the finding all the same
        return limit_finding(own, limits), runs
    raise WorksFault("the child reports %s" % str(desc.get("error"))[:40])


# signals that end a child from outside; a SIGKILL is the CPU limit only when the child's CPU time reached it
KILL_SIGNALS = ("SIGKILL", "SIGTERM", "SIGHUP", "SIGINT")


def cpu_spent(cpu_used, cpu_s):
    """True when a run's own CPU time reached its CPU-second limit (the works' test: at least 90 % of it, less one
    second)."""
    return (isinstance(cpu_used, (int, float)) and isinstance(cpu_s, (int, float)) and
            float(cpu_used) >= 0.9 * float(cpu_s) - 1.0)


def end_of(rc, timed_out=False, error=None, capped=False, cpu_used=None, cpu_s=None):
    """(outcome, name) of one local run, as the works class a run: ok | limit (cpu_s, file_size, crash; out_bytes) |
    works (not_started, wall_guard, launcher_96 / launcher_97, no_status, killed). A SIGXCPU, or a SIGKILL with the
    run's CPU time (``cpu_used``) at its limit (``cpu_s``), is the CPU limit; a SIGKILL, SIGTERM, SIGHUP or SIGINT
    that the run's own limits do not explain (its CPU time well below the limit, or not known) is a kill from outside:
    a failure of the tool, never the hand-in's."""
    if error is not None:
        return "works", "not_started"
    if timed_out:
        return "works", "wall_guard"
    if rc in LAUNCHER_CODES:
        return "works", "launcher_%d" % rc
    if capped:
        return "limit", "out_bytes"
    if rc == 0:
        return "ok", None
    if not isinstance(rc, int):
        return "works", "no_status"
    if rc in (-int(signal.SIGXCPU), 128 + int(signal.SIGXCPU)):
        return "limit", "cpu_s"
    if rc == -int(signal.SIGKILL) and cpu_spent(cpu_used, cpu_s):
        return "limit", "cpu_s"
    if rc in tuple(-int(getattr(signal, n)) for n in KILL_SIGNALS):
        return "works", "killed"
    if rc == -int(signal.SIGXFSZ):
        return "limit", "file_size"
    return "limit", "crash"


class _Ran(object):
    """One local answer, with the fields of the works' ChildResult that ``outcome_of`` reads."""

    def __init__(self, returncode, out_dir, outcome, why, runs, limits, wall_s=None):
        self.returncode, self.out_dir, self.outcome = returncode, out_dir, outcome
        self.limit = why if outcome == "limit" else None
        self.works_reason = why if outcome == "works" else None
        self.runs, self.limits, self.wall_s = runs, limits, wall_s


class LocalChildren(object):
    """The parser child as plain subprocesses under the given limits (the agent's checker, tooling and tests; the
    works run the same program through ctx.child and answer the same way): ``child`` takes ctx.child's arguments,
    puts the hand-in folder for ``{in}`` and a fresh result folder for ``{out}``, sets the address-space and CPU
    limits, gives the child standard input only when there is some, ends it at the wall-clock guard, and runs it once
    more when it ended by a limit or its own crash. ``calls`` counts the calls, ``close`` removes the result
    folders."""

    def __init__(self, folder, work_dir=None, env=None):
        self.folder = os.path.abspath(folder)
        self.work_dir = tempfile.mkdtemp(prefix="mstwin-run-", dir=work_dir)
        self.env = dict(env or {"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8", "OPENBLAS_NUM_THREADS": "1",
                                "OMP_NUM_THREADS": "1", "MKL_NUM_THREADS": "1"})
        self.calls = 0
        self.pids = []                         # every child started (a test can end one from outside)
        self.last_cpu_s = None

    def _once(self, args, timeout_s, mem_bytes, stdin, cpu):
        import resource
        out = tempfile.mkdtemp(prefix="out-", dir=self.work_dir)
        args = [{"{in}": self.folder, "{out}": out}.get(a, a) for a in args]

        def lim():
            resource.setrlimit(resource.RLIMIT_AS, (int(mem_bytes), int(mem_bytes)))
            resource.setrlimit(resource.RLIMIT_CPU, (cpu, cpu))
            resource.setrlimit(resource.RLIMIT_CORE, (0, 0))

        t0 = time.monotonic()
        self.last_cpu_s = None
        try:
            p = subprocess.Popen(args, env=self.env, preexec_fn=lim,
                                 stdin=subprocess.PIPE if stdin else subprocess.DEVNULL,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        except OSError as exc:
            return None, out, end_of(None, error=type(exc).__name__), round(time.monotonic() - t0, 3)
        self.pids.append(p.pid)
        rc, used = self._wait(p, stdin, float(timeout_s), t0)
        self.last_cpu_s = used
        if rc is None:
            kind = end_of(None, timed_out=True)
        else:
            kind = end_of(rc, cpu_used=used, cpu_s=cpu)
        return rc, out, kind, round(time.monotonic() - t0, 3)

    @staticmethod
    def _wait(p, stdin, timeout_s, t0):
        """(the return code or None at the wall-clock guard, the run's own CPU seconds) of one started child: its
        standard input written by a helper thread while the wall-clock guard is polled (a child that does not read
        its input meets the guard like any other), then waited for with its resource usage (wait4)."""
        import threading

        def feed():
            try:
                if stdin:
                    p.stdin.write(stdin)
            except (BrokenPipeError, OSError, ValueError):
                pass
            try:
                p.stdin.close()
            except (BrokenPipeError, OSError, ValueError):
                pass
        writer = None
        if p.stdin is not None:
            writer = threading.Thread(target=feed, daemon=True)
            writer.start()
        try:
            while True:
                pid, status, ru = os.wait4(p.pid, os.WNOHANG)
                if pid == p.pid:
                    p.returncode = os.waitstatus_to_exitcode(status)
                    return p.returncode, ru.ru_utime + ru.ru_stime
                if time.monotonic() - t0 > timeout_s:
                    # the child runs in a group of its own (its pid): end that group only
                    if isinstance(p.pid, int) and p.pid > 1000:
                        try:
                            os.killpg(p.pid, signal.SIGKILL)
                        except (ProcessLookupError, PermissionError):
                            pass
                    _pid, _status, ru = os.wait4(p.pid, 0)
                    p.returncode = os.waitstatus_to_exitcode(_status)
                    return None, ru.ru_utime + ru.ru_stime
                time.sleep(0.02)
        finally:
            if writer is not None:
                writer.join(5.0)

    def child(self, argv, timeout_s, mem_bytes, stdin=b"", with_snapshot=True, cpu_s=None, snapshot=None,
              out_bytes=None):
        self.calls += 1
        args = [sys.executable if a is None else a for a in argv]
        cpu = int(cpu_s or (timeout_s + 5))
        limits = {"cpu_s": cpu, "mem_bytes": int(mem_bytes), "wall_guard_s": float(timeout_s)}
        runs = []
        for k in range(2):
            rc, out, (outcome, why), wall = self._once(args, timeout_s, mem_bytes, stdin, cpu)
            runs.append(outcome if outcome == "ok" else "%s:%s" % (outcome, why))
            if outcome != "limit":
                break
        return _Ran(rc, out, outcome, why, runs, limits, wall)

    def close(self):
        shutil.rmtree(self.work_dir, ignore_errors=True)
