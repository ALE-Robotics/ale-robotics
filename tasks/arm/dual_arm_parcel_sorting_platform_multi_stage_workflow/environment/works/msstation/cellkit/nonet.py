"""No network for the agent's program (grader side, stdlib only).

The verify stage runs with open egress (the engine opens it before tests/test.sh), and the namespace-wide counters of
`netaudit.NetCounters` also count loopback connections and other accounts' packets, so a gate on them can charge an
honest program with traffic it did not make. Instead of detecting network use after the fact, every process of the
agent's program (the import check and every episode) is started through `nonet_argv`: a small interpreter, already
running as the runner account, that sets PR_SET_NO_NEW_PRIVS, installs a seccomp filter under which socket() and
socketpair() succeed only for AF_UNIX (every other address family fails with EPERM), io_uring_setup fails, the System
V calls that make memory, queues or semaphores that outlive their process (shmget, msgget, semget) fail with EPERM,
fallocate (the call that reserves a file's disk blocks at once, between two looks of the grader's watch on the free
space) fails with EPERM, any non-native syscall ABI (i386, x32) fails, and then execs the program. The filter is inherited by every descendant and
cannot be removed. The cell's wire is a pipe pair, so no honest program needs an inet socket. `selftest()` proves, once
per verify, that the filter installs on this kernel, denies an inet socket, each System V call and fallocate, and leaves
an AF_UNIX pair working (a failure is a task error, never the agent's zero); its report lists each refusal it saw.
"""

import json
import os
import subprocess
import sys

__all__ = ["NONET_SRC", "nonet_argv", "selftest"]

# Run as `python3 -I -B -c NONET_SRC -- <argv...>`: installs the filter, then execs argv (environment inherited).
NONET_SRC = r'''
import ctypes, os, platform, struct, sys
ARCH = {"x86_64": (0xC000003E, 41, 53, 425, 0x40000000, (29, 68, 64, 285)),
        "aarch64": (0xC00000B7, 198, 199, 425, 0, (194, 186, 190, 47))}
def ins(code, jt, jf, k):
    return struct.pack("HBBI", code, jt, jf, k)
def main():
    audit, nr_socket, nr_socketpair, nr_uring, x32, refused = ARCH[platform.machine()]
    LD, JEQ, JGE, RET = 0x20, 0x15, 0x35, 0x06
    allow, deny = 0x7FFF0000, 0x00050000 | 1
    prog = [ins(LD, 0, 0, 4), ins(JEQ, 1, 0, audit), ins(RET, 0, 0, deny), ins(LD, 0, 0, 0)]
    if x32:
        prog += [ins(JGE, 0, 1, x32), ins(RET, 0, 0, deny)]
    for nr in (nr_uring,) + tuple(refused):
        prog += [ins(JEQ, 0, 1, nr), ins(RET, 0, 0, deny)]
    prog += [ins(JEQ, 2, 0, nr_socket), ins(JEQ, 1, 0, nr_socketpair),
             ins(RET, 0, 0, allow), ins(LD, 0, 0, 16), ins(JEQ, 0, 1, 1), ins(RET, 0, 0, allow), ins(RET, 0, 0, deny)]
    raw = b"".join(prog)
    buf = ctypes.create_string_buffer(raw, len(raw))
    class Fprog(ctypes.Structure):
        _fields_ = [("len", ctypes.c_ushort), ("filter", ctypes.c_void_p)]
    fp = Fprog(len(raw) // 8, ctypes.cast(buf, ctypes.c_void_p))
    libc = ctypes.CDLL(None, use_errno=True)
    if libc.prctl(38, 1, 0, 0, 0) != 0 or libc.prctl(22, 2, ctypes.byref(fp), 0, 0) != 0:
        sys.stderr.write("[nonet] the seccomp filter could not be installed (errno %d)\n" % ctypes.get_errno())
        os._exit(97)
    argv = sys.argv[1:]
    if argv and argv[0] == "--":
        argv = argv[1:]
    os.execvp(argv[0], argv)
main()
'''


def nonet_argv(argv, python=None):
    """argv run under the no-network filter (the launcher interpreter is the grader's own Python, isolated mode)."""
    return [python or sys.executable, "-I", "-B", "-c", NONET_SRC, "--"] + list(argv)


_PROBE = ("import ctypes, json, socket, sys\n"
          "seen = {}\n"
          "try:\n"
          "    socket.socket(socket.AF_INET, socket.SOCK_STREAM)\n"
          "except PermissionError:\n"
          "    seen['socket AF_INET'] = 'refused'\n"
          "else:\n"
          "    sys.exit(3)\n"
          "a, b = socket.socketpair()\n"
          "seen['socketpair AF_UNIX'] = 'allowed'\n"
          "libc = ctypes.CDLL(None, use_errno=True)\n"
          "made = []\n"
          "for name, args, rm in (('shmget', (0, 4096, 0o1600), 'shmctl'), ('msgget', (0, 0o1600), 'msgctl'),\n"
          "                       ('semget', (0, 1, 0o1600), 'semctl')):\n"
          "    r = getattr(libc, name)(*args)\n"
          "    if r >= 0:\n"
          "        getattr(libc, rm)(r, 0, 0)\n"
          "        made.append(name)\n"
          "    elif ctypes.get_errno() == 1:\n"
          "        seen[name] = 'refused'\n"
          "    else:\n"
          "        made.append(name)\n"
          "import os, tempfile\n"
          "tmp = tempfile.TemporaryFile(dir=sys.argv[1])\n"
          "fd = tmp.fileno()\n"
          "try:\n"
          "    os.posix_fallocate(fd, 0, 4096)\n"
          "except OSError as e:\n"
          "    if e.errno == 1:\n"
          "        seen['fallocate'] = 'refused'\n"
          "    else:\n"
          "        made.append('fallocate')\n"
          "else:\n"
          "    made.append('fallocate')\n"
          "tmp.close()\n"
          "print(json.dumps(seen, sort_keys=True))\n"
          "sys.exit(4 if made else 0)\n")


def selftest(wrap=None, env=None, timeout=60.0, report=None, run_dir=None):
    """(ok, detail): an inet socket is denied, an AF_UNIX pair still works and the System V calls shmget, msgget and
    semget and fallocate (asked for 4 KiB of an empty temporary file) are refused (EPERM) under the filter, as the
    program would run (`wrap`: the caller's prlimit / runuser wrapper of an argv). `run_dir`: the run folder the probe
    runs in and makes its temporary file in (writable by the account the probe runs as; a folder of its own in the
    system's temporary folder, removed afterwards, when None). `report`: a dict that gets what the probe saw
    (``refused``: the calls refused, ``allowed``: the AF_UNIX pair)."""
    if run_dir is None:
        import shutil
        import tempfile
        own = tempfile.mkdtemp(prefix="nonet-selftest-")
        try:
            return selftest(wrap=wrap, env=env, timeout=timeout, report=report, run_dir=own)
        finally:
            shutil.rmtree(own, ignore_errors=True)
    argv = nonet_argv([sys.executable, "-I", "-B", "-c", _PROBE, os.path.abspath(run_dir)])
    if wrap is not None:
        argv = wrap(argv)
    try:
        r = subprocess.run(argv, capture_output=True, text=True, timeout=timeout, env=env, cwd=run_dir)
    except (OSError, subprocess.TimeoutExpired) as e:
        return False, "no-network self-test did not run: %s" % e
    if report is not None:
        try:
            seen = json.loads((r.stdout or "").strip().splitlines()[-1])
        except (ValueError, IndexError):
            seen = {}
        report["refused"] = sorted(k for k, v in seen.items() if v == "refused")
        report["allowed"] = sorted(k for k, v in seen.items() if v == "allowed")
    if r.returncode == 0:
        return True, "ok"
    return False, "no-network self-test failed (exit %d): %s" % (r.returncode, (r.stderr or "").strip()[-300:])


if __name__ == "__main__":
    print(selftest())
