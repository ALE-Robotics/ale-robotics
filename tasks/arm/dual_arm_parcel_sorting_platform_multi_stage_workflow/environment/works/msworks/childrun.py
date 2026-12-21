"""The confined child: a program that parses agent files, run with no hidden data, no network and resource limits.

The supervisor (root) prepares a job folder for each child: `in/` (a copy of the frozen hand-in, owned by the child
account), `out/` (where the child may write result files), `tmp/` (its home and temporary folder). It then starts

    <python> -I -B <this file> -

as root, with the launch spec (JSON) in the environment variable MSWORKS_LAUNCH_SPEC (not on the command line, which
other accounts can read); this launcher drops to the child account (setgroups, setgid, setuid; the real regime only),
sets the limits
(address space, CPU time, open files, file size, processes, no core files), moves into the job folder, confines its
writes to the job folder (a Landlock rule set: the child can create, change or remove files below the job folder only,
so nothing it writes lands where another account reads; `confine_writes` "required" refuses to run without it),
installs a seccomp filter under which no socket of any family can be made, checks that the program (and, for an
interpreter, its script) can be read by the child account, and runs the program with a minimal environment: it forks
once and the fork execs the program, so that the program's peak memory is its own (the launcher waits for it, reports
that peak on the status pipe, "R<kB>", and ends with its exit status or signal).
The launcher tells the supervisor on a status pipe whether it started the program: one byte "X" just before the
exec, or "E<code> <reason>" when it could not start it (the launcher's own exit codes: 93 launcher_failed, 94
program_missing / exec_failed, 95 program_unreadable, 96 privileges, 97 confinement). A child whose launcher never
wrote "X" did not start: what follows is the works' business, never the hand-in's. For a declared entry
(`spec["prelude"]`: the program is the works' prelude, module prelude) the pipe stays open across the exec (its number
in MSWORKS_STATUS_FD) and the prelude writes "P" once the parser's own code has loaded and its declared works files are
open, "F<reason>" when that failed, and "M" when the program later ended by a MemoryError; for any other program the
exec closes it. The prelude's own spec, the argument after the prelude's path in the call, leaves the command line
here too: the launcher puts it into the program's environment (MSWORKS_PRELUDE_SPEC) and passes "-" in its place.
The child is the leader of its own process group; the supervisor kills the group when the wall limit passes and, in
the real regime, every process of the child account afterwards. The supervisor copies the child's regular files from
`out/` back into the stage's state folder and removes the job folder.

`run_confined` is the supervisor's side: it starts the launcher, feeds stdin, reads stdout and stderr under caps and
enforces the wall limit.
"""

import json
import os
import resource
import select
import signal
import socket
import subprocess
import sys
import time

__all__ = ["run_confined", "launcher_argv", "launcher_env", "LAUNCH_CODES", "prelude_status", "prelude_spec_off_argv",
           "PRELUDE_SPEC_ENV", "LAUNCH_SPEC_ENV"]


LAUNCH_CODES = {93: "launcher_failed", 94: "program_missing", 95: "program_unreadable", 96: "privileges",
                97: "confinement"}


def _script_of(argv):
    """The script an interpreter argv runs (python [options] script ...), or None (-c, -m, another program)."""
    if not argv or not os.path.basename(str(argv[0])).startswith("python"):
        return None
    i = 1
    while i < len(argv):
        a = str(argv[i])
        if a in ("-c", "-m") or a == "-":
            return None
        if a in ("-W", "-X"):
            i += 2
            continue
        if a.startswith("-"):
            i += 1
            continue
        return a
    return None


def _launch(spec):
    sfd = spec.get("status_fd")
    keep = bool(spec.get("prelude"))                  # the works' prelude writes its mark on the same pipe
    if isinstance(sfd, int):
        try:
            os.set_inheritable(sfd, keep)             # otherwise closed by the exec: the program cannot write to it
        except OSError:
            sfd = None
    else:
        sfd = None

    def refuse(code, why):
        if sfd is not None:
            try:
                os.write(sfd, ("E%d %s\n" % (code, why)).encode("ascii", "replace")[:200])
            except OSError:
                pass
        os._exit(code)

    try:
        pkg_parent = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        sys.path.insert(0, pkg_parent)
        from msworks import harden                    # noqa: E402 - the package next to this file
    except Exception:  # noqa: BLE001
        refuse(93, "launcher_failed")
    if spec.get("uid") is not None:
        try:
            os.setgroups([])
            os.setgid(int(spec["gid"]))
            os.setuid(int(spec["uid"]))
        except OSError:
            refuse(96, "privileges")
        try:
            os.setuid(0)
            refuse(96, "privileges")
        except PermissionError:
            pass
    lim = [(resource.RLIMIT_CORE, 0)]
    if spec.get("mem_bytes"):
        lim.append((resource.RLIMIT_AS, int(spec["mem_bytes"])))
    if spec.get("cpu_s"):
        lim.append((resource.RLIMIT_CPU, int(spec["cpu_s"])))
    if spec.get("nofile"):
        lim.append((resource.RLIMIT_NOFILE, int(spec["nofile"])))
    if spec.get("fsize_bytes"):
        lim.append((resource.RLIMIT_FSIZE, int(spec["fsize_bytes"])))
    if spec.get("nproc"):
        lim.append((resource.RLIMIT_NPROC, int(spec["nproc"])))
    try:
        for which, value in lim:
            resource.setrlimit(which, (value, value))
        os.chdir(spec["cwd"])
    except (OSError, ValueError):
        refuse(93, "launcher_failed")
    os.umask(0o077)
    mode = spec.get("confine_writes", "best_effort")
    if mode in ("best_effort", "required"):
        try:
            confined = harden.confine_writes(spec["cwd"])
        except OSError:
            confined = False
        if not confined and mode == "required":
            refuse(97, "confinement")                 # no write confinement: the child is not run
    try:
        harden.install_no_socket_seccomp()
    except OSError:
        refuse(93, "launcher_failed")
    argv = [str(a) for a in spec["argv"]]
    env = {str(k): str(v) for k, v in (spec.get("env") or {}).items()}
    env.pop("MSWORKS_STATUS_FD", None)
    env.pop(PRELUDE_SPEC_ENV, None)
    if keep and sfd is not None:
        env["MSWORKS_STATUS_FD"] = str(sfd)
    if keep:
        argv, pspec = prelude_spec_off_argv(argv)
        if pspec is not None:
            env[PRELUDE_SPEC_ENV] = pspec
    if not argv or not os.path.isfile(argv[0]) or not os.access(argv[0], os.X_OK):
        refuse(94, "program_missing")
    script = _script_of(argv)
    if script is not None:
        try:
            with open(script, "rb") as fh:            # as the child account: the program it will run
                fh.read(1)
        except OSError:
            refuse(95, "program_unreadable")
    # The program runs in a process forked from this launcher, a fresh interpreter of small resident size: its peak
    # memory (wait4's ru_maxrss) is then its own as a program. Exec'd from the process that started the launcher it
    # would carry that process's high-water mark (the kernel keeps it across an exec). The launcher waits for it,
    # writes its peak on the status pipe ("R<kB>", after everything the program wrote there) and ends as it ended.
    try:
        pid = os.fork()
    except OSError:
        refuse(93, "launcher_failed")
    if pid == 0:
        if sfd is not None:
            try:
                os.write(sfd, b"X")
            except OSError:
                pass
        try:
            os.execve(argv[0], argv, env)
        except OSError:
            refuse(94, "exec_failed")
    _wait_program(pid, sfd)


def _wait_program(pid, sfd):
    """The launcher's side after the fork: wait for the program, tell its own peak memory, end as it ended (its exit
    status, or the same signal)."""
    for fd in (0, 1, 2):                              # the program alone holds the child's stdin, stdout and stderr
        try:
            os.close(fd)
        except OSError:
            pass
    while True:
        try:
            _p, status, ru = os.wait4(pid, 0)
            break
        except InterruptedError:
            continue
        except ChildProcessError:
            os._exit(93)
    if sfd is not None:
        try:
            os.set_blocking(sfd, False)
            os.write(sfd, b"\nR%d\n" % max(0, int(ru.ru_maxrss)))
        except OSError:
            pass
    if os.WIFSIGNALED(status):
        sig = os.WTERMSIG(status)
        try:
            signal.signal(sig, signal.SIG_DFL)
            signal.pthread_sigmask(signal.SIG_UNBLOCK, [sig])
        except (OSError, ValueError, RuntimeError):
            pass
        os.kill(os.getpid(), sig)
        os._exit(128 + sig)
    os._exit(os.WEXITSTATUS(status) if os.WIFEXITED(status) else 93)


PRELUDE_SPEC_ENV = "MSWORKS_PRELUDE_SPEC"
LAUNCH_SPEC_ENV = "MSWORKS_LAUNCH_SPEC"


def prelude_spec_off_argv(argv):
    """(argv, spec) of a prelude call: the JSON spec that follows the prelude's path taken out ("-" in its place), or
    (argv, None) when the call carries none."""
    for i, a in enumerate(argv[:-1]):
        if os.path.basename(a) == "prelude.py" and argv[i + 1].startswith("{"):
            return argv[:i + 1] + ["-"] + argv[i + 2:], argv[i + 1]
    return argv, None


def launcher_argv(python, spec):
    """The launcher's command line (its spec goes by the environment: launcher_env)."""
    return [python, "-I", "-B", os.path.abspath(__file__), "-"]


def launcher_env(spec):
    return {"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8", LAUNCH_SPEC_ENV: json.dumps(spec, separators=(",", ":"))}


def _wait4(pid, deadline):
    """(returncode, rusage) of the child `pid` once it has ended, or (None, None) when `deadline` (monotonic) passes."""
    while True:
        try:
            p, status, ru = os.wait4(pid, os.WNOHANG)
        except ChildProcessError:
            return None, None
        except InterruptedError:
            continue
        if p == pid:
            return os.waitstatus_to_exitcode(status), ru
        if time.monotonic() >= deadline:
            return None, None
        time.sleep(0.01)


STATUS_CAP = 60 << 10                      # below a pipe's buffer: the prelude never blocks on its status lines


def _read_status(r):
    try:
        data = b""
        while True:
            b = os.read(r, 256)
            if not b:
                return data
            data += b
            if len(data) > STATUS_CAP:
                return data
    except BlockingIOError:
        return data
    except OSError:
        return b""


def run_confined(python, spec, stdin=b"", timeout_s=60.0, stdout_cap=16 << 20, stderr_cap=64 << 10,
                 after_kill=None, on_start=None, cancel_sock=None):
    """Run the launcher for `spec`; returns {returncode, timed_out, stdout (bytes), stderr_tail (bytes), wall_s,
    output_capped, cancelled, started, launch_error, cpu_s_used, maxrss_bytes}. `started`: the launcher reached the
    program's exec; `launch_error`: its reason when it could not start the program. `cpu_s_used` and `maxrss_bytes`
    are the child's own resource usage (its waited-for descendants included); `maxrss_bytes` is the program's own peak
    from its start as a program (`maxrss_of` "program"; "launcher" when the launcher could not tell it, e.g. its
    group was killed). `after_kill(pid)` is called once the
    child's group is gone (the real regime sweeps the child account's processes there); `on_start(pgid)` once it runs
    (so a stop can kill its group); `cancel_sock`: a socket on which nothing arrives while the child runs; when it
    closes (the peer that asked for the child is gone) the child's group is killed and the result is `cancelled`."""
    t0 = time.monotonic()
    ru0 = resource.getrusage(resource.RUSAGE_CHILDREN)
    sr, sw = os.pipe()
    spec = dict(spec, status_fd=sw)
    try:
        proc = subprocess.Popen(launcher_argv(python, spec), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, close_fds=True, start_new_session=True, cwd="/",
                                env=launcher_env(spec), pass_fds=(sw,))
    except OSError as exc:
        os.close(sr)
        os.close(sw)
        return {"returncode": None, "timed_out": False, "output_capped": False, "stdout": b"", "stderr_tail": b"",
                "wall_s": round(time.monotonic() - t0, 3), "cancelled": False, "started": False,
                "launch_error": "spawn_failed", "error": "the launcher could not be started (%s)" % type(exc).__name__,
                "cpu_s_used": 0.0, "maxrss_bytes": 0}
    os.close(sw)
    os.set_blocking(sr, False)
    pgid = proc.pid
    if on_start is not None:
        on_start(pgid)
    out, err = bytearray(), bytearray()
    capped = timed_out = cancelled = False
    rc, ru = None, None
    pending_in = memoryview(stdin or b"")
    fds = {proc.stdout.fileno(): "out", proc.stderr.fileno(): "err"}
    win = proc.stdin.fileno()
    if not len(pending_in):
        proc.stdin.close()
        win = None
    try:
        while fds:
            left = float(timeout_s) - (time.monotonic() - t0)
            if left <= 0:
                timed_out = True
                break
            wl = [win] if win is not None else []
            watch = list(fds) + ([cancel_sock] if cancel_sock is not None else [])
            r, w, _ = select.select(watch, wl, [], min(left, 1.0))
            if cancel_sock is not None and cancel_sock in r:
                try:
                    gone = cancel_sock.recv(1, socket.MSG_PEEK | socket.MSG_DONTWAIT) == b""
                except (BlockingIOError, InterruptedError):
                    gone = False
                except OSError:
                    gone = True
                if gone:
                    cancelled = True
                    break
                r = [x for x in r if x is not cancel_sock]
            if w:
                try:
                    n = os.write(win, pending_in[:1 << 16])
                    pending_in = pending_in[n:]
                except (BrokenPipeError, OSError):
                    pending_in = memoryview(b"")
                if not len(pending_in):
                    proc.stdin.close()
                    win = None
            for fd in r:
                b = os.read(fd, 1 << 16)
                if not b:
                    del fds[fd]
                    continue
                if fds[fd] == "out":
                    if len(out) + len(b) > stdout_cap:
                        capped = True
                        break
                    out += b
                else:
                    err += b
                    if len(err) > stderr_cap:
                        del err[:len(err) - stderr_cap]
            if capped:
                break
        if not timed_out and not capped and not cancelled:
            rc, ru = _wait4(proc.pid, t0 + float(timeout_s))
            if rc is None:
                timed_out = True
    finally:
        if rc is None:
            if isinstance(pgid, int) and pgid > 1:
                try:
                    os.killpg(pgid, signal.SIGKILL)
                except (ProcessLookupError, PermissionError):
                    pass
            rc, ru = _wait4(proc.pid, time.monotonic() + 30.0)
        elif isinstance(pgid, int) and pgid > 1:
            try:
                os.killpg(pgid, signal.SIGKILL)         # what the child left in its group
            except (ProcessLookupError, PermissionError):
                pass
        proc.returncode = rc
        for f in (proc.stdin, proc.stdout, proc.stderr):
            try:
                if f is not None:
                    f.close()
            except (OSError, ValueError):
                pass
        status = _read_status(sr)
        os.close(sr)
        ru1 = resource.getrusage(resource.RUSAGE_CHILDREN)
        if after_kill is not None:
            after_kill(pgid)
    own = None                                        # the program's own peak, as its launcher reported it
    i = status.rfind(b"\nR")
    if status.startswith(b"X") and i >= 0:
        tail = status[i + 2:].split(b"\n", 1)[0]
        if tail.isdigit():
            own = int(tail) * 1024
            status = status[:i]
    if ru is not None:
        used = ru.ru_utime + ru.ru_stime
        maxrss = own if own is not None else int(ru.ru_maxrss) * 1024
    else:
        used = (ru1.ru_utime - ru0.ru_utime) + (ru1.ru_stime - ru0.ru_stime)
        maxrss = own if own is not None else 0
    started = status.startswith(b"X")
    launch_error = None
    if not started:
        m = status.split(b"\n", 1)[0]
        launch_error = m[1:].split(b" ", 1)[-1].decode("ascii", "replace")[:40] if m.startswith(b"E") else \
            "launcher_died"
    res = {"returncode": rc, "timed_out": timed_out, "output_capped": capped, "stdout": bytes(out),
           "stderr_tail": bytes(err[-stderr_cap:]), "wall_s": round(time.monotonic() - t0, 3), "cancelled": cancelled,
           "cpu_s_used": round(max(0.0, used), 3), "maxrss_bytes": maxrss, "started": started,
           "launch_error": launch_error, "maxrss_of": "program" if own is not None else "launcher"}
    if spec.get("prelude"):
        res.update(prelude_status(status[1:] if started else b""))
    return res


UNDECLARED_KINDS = ("data", "asset", "package", "interpreter", "import", "other")


CAUSE_KINDS = UNDECLARED_KINDS + ("job",)


def prelude_status(data):
    """What the prelude wrote after the launcher's "X": {"prepared": bool, "prelude_error": reason or None,
    "mem_error": bool, "undeclared": [{"kind", "why", "path"}] (the failed opens the watch saw after the mark: kept in
    the log, deciding nothing), "cause": {"kind", "why", "path"} or None (the OSError or ImportError that ended the
    entry, its "C" line), "loaded": [path] (the works files the entry announced to a native loader, its "L" lines)}."""
    prepared = data.startswith(b"P")
    why = None
    if data.startswith(b"F"):
        why = data[1:].split(b"\n", 1)[0].decode("ascii", "replace")[:200] or "prelude_failed"
    mem, und, cause, loaded = False, [], None, []
    if prepared:
        for line in data[1:].split(b"\n"):
            if line.startswith(b"U") or line.startswith(b"C"):
                parts = line[1:].decode("utf-8", "replace").split(" ", 2)
                if len(parts) == 3 and parts[0] in (UNDECLARED_KINDS if line.startswith(b"U") else CAUSE_KINDS):
                    u = {"kind": parts[0], "why": parts[1][:40], "path": parts[2][:240]}
                    if line.startswith(b"U"):
                        und.append(u)
                    elif cause is None:
                        cause = u
            elif line.startswith(b"L"):
                loaded.append(line[1:].decode("utf-8", "replace")[:240])
            elif line.startswith(b"M"):
                mem = True
    return {"prepared": prepared, "prelude_error": why, "mem_error": mem, "undeclared": und[:8], "cause": cause,
            "loaded": loaded[:512]}


if __name__ == "__main__":
    _launch(json.loads(os.environ.pop(LAUNCH_SPEC_ENV, "") if sys.argv[1] == "-" else sys.argv[1]))
