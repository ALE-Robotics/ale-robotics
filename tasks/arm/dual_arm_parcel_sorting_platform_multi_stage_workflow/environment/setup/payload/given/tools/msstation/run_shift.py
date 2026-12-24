#!/usr/bin/env python3
"""Rehearsal of the graded program's regime on one commissioning shift: runs YOUR whole program (the behavior hand-in
folder) over the site's wire on a development shift, the way the deployment's grader runs it on a graded shift.

    python3 ~/given/tools/msstation/run_shift.py --site 3                     # ~/handin/behavior on development shift 3
    python3 ~/given/tools/msstation/run_shift.py --site 3 --keep ~/runs/s3 --transcript ~/runs/s3/wire.jsonl
    python3 ~/given/tools/msstation/run_shift.py --site 3 --print-regime      # the regime only: no shift is used

What is the grader's here: the launcher line (``python -B -E -s`` through the client's bootstrap, the program's
``sort`` module and nothing else: a ``run.sh`` in the folder is never run), the folder layout (a fresh read-only copy of the program's folder, regular files only,
no symbolic links and no __pycache__; a copy of the client library; an empty HOME and TMPDIR), the environment (only
PATH, HOME, TMPDIR, TMP, TEMP, LANG, MPLBACKEND, PYTHONPATH and ARB_GIVEN_DIR = the client library's copy, MUJOCO_GL,
PYOPENGL_PLATFORM, and the thread pools and the allocator's arenas pinned), the CPU cap (the site's factor times the
shift's program-time budget), the address space per process, the processes and threads the program may add, the size
limit of a file, the run folder's size and number of entries (the files and folders that stand in it by name, at
any depth; a folder the watch cannot read counts as past the size; checked on a timer from the program's start to its
end), the free-space floor of the run folder's disk on the same timer (what else the program makes the disk hold, a
file kept open or mapped after its name was removed or a descriptor in a message between two sockets, is bounded by
the floor alone: below it the program's process group is ended and the space read again: back, the program held it
and its shift ends by that bound), the wire's queue (the request lines and bytes not yet passed on),
the out-of-memory preference (the program's processes first), writes confined to the run folder where the kernel
offers it, and the program's filter (socket() succeeds for AF_UNIX only; the System V calls shmget, msgget and semget
and fallocate are refused). The site applies the shift's budgets itself (the duration, the frames, the program-time budget, the
silence cap, the start window). What it cannot reproduce: the account switch (the grader runs the program as an
account of its own; here it runs as you, so the process limit counts from the processes you run at its start, and
the floor ends only the program's process group, not every process of an account), and the grader's removal of
what the account left behind.

Each run uses one commissioning shift of the session, except with --print-regime, which prints the regime and stops
before a shift is opened. What a rehearsal prints is what the program and the station saw: how
the shift ended, the simulated time, the frames, the stops and refused commands, the bound the program met if one
ended it (named as the grader names it: from how the program's process ended and from what the runner measured of its
processes and its folder, never from what the program printed). There is no score. --keep keeps the run's HOME and TMPDIR, where the program may write its own records.
Keep this script out of the program's folder: it starts a process, which the deployment's checks refuse in the
program's files. Standard library only.
"""

import os

# this process's own thread pools, pinned before anything could import a numeric library (the program it starts gets
# the grader's environment below, never this one's)
for _k in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS",
           "VECLIB_MAXIMUM_THREADS", "BLIS_NUM_THREADS", "OPENCV_FOR_THREADS_NUM", "LP_NUM_THREADS"):
    os.environ.setdefault(_k, "1")

import argparse  # noqa: E402
import json  # noqa: E402
import select  # noqa: E402
import shutil  # noqa: E402
import socket  # noqa: E402
import subprocess  # noqa: E402
import sys  # noqa: E402
import tempfile  # noqa: E402
import threading  # noqa: E402
import time  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
GIVEN = os.path.dirname(os.path.dirname(HERE))
DEFAULT_LIB = os.path.join(GIVEN, "lib")
DEFAULT_SOCKET = "/run/msworks/site.sock"
DEFAULT_PROGRAM = os.path.expanduser("~/handin/behavior")
CPU_LIMIT = "CPU_LIMIT_S"            # stands for the CPU limit while no shift is open (--print-regime)
BOOTSTRAP = ("import sys; sys.path.insert(0, sys.argv[1]); from msstation_client.client import main; "
             "sys.exit(main(sys.argv[2:]))")
PINNED_ENV = {
    'BLIS_NUM_THREADS': '{t}',
    'LP_NUM_THREADS': '{t}',
    'MALLOC_ARENA_MAX': '2',
    'MKL_NUM_THREADS': '{t}',
    'NUMEXPR_NUM_THREADS': '{t}',
    'OMP_NUM_THREADS': '{t}',
    'OPENBLAS_NUM_THREADS': '{t}',
    'OPENCV_FOR_THREADS_NUM': '{t}',
    'VECLIB_MAXIMUM_THREADS': '{t}',
}

# the grader's no-network filter (installs a seccomp filter, then execs the program): the grader's own code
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

# the grader's bounds of the program as a whole (process limit, file size limit, out-of-memory preference, writes
# confined to the run folder), set right before the program starts: the grader's own code
BOUND_SRC = r'''
import ctypes, json, os, resource, sys
def landlock(root):
    sc = ctypes.CDLL(None, use_errno=True).syscall
    sc.restype = ctypes.c_long
    abi = sc(ctypes.c_long(444), ctypes.c_void_p(None), ctypes.c_size_t(0), ctypes.c_uint32(1))
    if abi < 1:
        return 0
    write = (1 << 1) | (1 << 4) | (1 << 5) | (1 << 6) | (1 << 7) | (1 << 8) | (1 << 9) | (1 << 10) | (1 << 11) | (1 << 12)
    if abi >= 2:
        write |= 1 << 13
    if abi >= 3:
        write |= 1 << 14
    file_rights = (1 << 1) | ((1 << 14) if abi >= 3 else 0)
    class Attr(ctypes.Structure):
        _fields_ = [("handled_access_fs", ctypes.c_uint64)]
    class Beneath(ctypes.Structure):
        _pack_ = 1
        _fields_ = [("allowed_access", ctypes.c_uint64), ("parent_fd", ctypes.c_int32)]
    attr = Attr(write)
    rfd = sc(ctypes.c_long(444), ctypes.byref(attr), ctypes.c_size_t(ctypes.sizeof(attr)), ctypes.c_uint32(0))
    if rfd < 0:
        return -1
    for path, rights in ((root, write), ("/dev/null", file_rights)):
        if not os.path.exists(path):
            continue
        fd = os.open(path, os.O_PATH | os.O_CLOEXEC)
        pb = Beneath(rights if os.path.isdir(path) else rights & file_rights, fd)
        r = sc(ctypes.c_long(445), ctypes.c_int(rfd), ctypes.c_int(1), ctypes.byref(pb), ctypes.c_uint32(0))
        os.close(fd)
        if r != 0:
            return -1
    if ctypes.CDLL(None, use_errno=True).prctl(38, 1, 0, 0, 0) != 0:
        return -1
    if sc(ctypes.c_long(446), ctypes.c_int(rfd), ctypes.c_uint32(0)) != 0:
        return -1
    os.close(rfd)
    return abi
def main():
    spec = json.loads(sys.argv[1])
    argv = sys.argv[2:]
    if argv and argv[0] == "--":
        argv = argv[1:]
    try:
        if spec.get("nproc") is not None:
            resource.setrlimit(resource.RLIMIT_NPROC, (int(spec["nproc"]), int(spec["nproc"])))
        if spec.get("fsize") is not None:
            resource.setrlimit(resource.RLIMIT_FSIZE, (int(spec["fsize"]), int(spec["fsize"])))
        if spec.get("nofile") is not None:
            hard = resource.getrlimit(resource.RLIMIT_NOFILE)[1]
            n = int(spec["nofile"]) if hard == resource.RLIM_INFINITY else min(int(spec["nofile"]), int(hard))
            resource.setrlimit(resource.RLIMIT_NOFILE, (n, n))
        if spec.get("oom_score_adj") is not None:
            with open("/proc/self/oom_score_adj", "w") as fh:
                fh.write(str(int(spec["oom_score_adj"])))
    except (OSError, ValueError) as e:
        sys.stderr.write("[bounds] a limit could not be set (%s)\n" % e)
        os._exit(95)
    if spec.get("write_root") and landlock(spec["write_root"]) < 0:
        sys.stderr.write("[bounds] the write confinement could not be set\n")
        os._exit(95)
    os.execvp(argv[0], argv)
main()
'''

# the grader's watch of the run folder and the program's processes, and its naming of the bound that ended a program:
# the grader's own code
BOUND_NAMES = {'file_size': 'the size limit of a file', 'address_space': 'the address-space limit of a process', 'processes': 'the process limit of the runner account', 'run_folder': "the run folder's size limit", 'run_folder_files': "the run folder's limit on its entries (files and folders)", 'wire': "the wire's queue (lines and bytes the grader has not read)", 'cpu_time': 'the CPU-time limit of a process', 'disk_floor': "the free-space floor of the run folder's disk (the space came back when the program's processes ended)"}


TRIP_BOUNDS = {'run_folder_limit': 'run_folder', 'run_folder_files': 'run_folder_files', 'wire_flood': 'wire', 'disk_floor': 'disk_floor'}


def folder_usage(root, skip=(), cap_bytes=None, cap_files=None):
    """(bytes, entries, largest file, unreadable) of everything below ``root`` at any depth: every entry counts, a
    folder as much as a file, and its bytes are its allocated blocks or its apparent size, the larger (a folder's
    blocks included). The walk goes by directory descriptors (each folder opened relative to its parent's
    descriptor), so a depth past the system's path length is walked like any other. ``unreadable`` is True when a
    folder or an entry below ``root`` could not be opened or read for any reason but its removal or replacement
    while the walk ran: the watch then cannot know what the folder holds, and the caller treats it as past its
    size. Folders in ``skip`` (the grader's own copies) are left out, themselves included. Stops counting once past a
    cap."""
    import errno
    import stat as _stat
    gone = (errno.ENOENT, errno.ENOTDIR, errno.ELOOP)
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
    skip_ids = set()
    for s in skip:
        try:
            st = os.stat(s, follow_symlinks=False)
            skip_ids.add((st.st_dev, st.st_ino))
        except OSError:
            continue
    acc = {"bytes": 0, "entries": 0, "largest": 0}

    def over():
        return ((cap_bytes is not None and acc["bytes"] > cap_bytes)
                or (cap_files is not None and acc["entries"] > cap_files))

    def listing(fd):
        subs = []
        with os.scandir(fd) as it:
            for e in it:
                try:
                    st = os.stat(e.name, dir_fd=fd, follow_symlinks=False)
                except OSError as x:
                    if x.errno in gone:
                        continue
                    raise
                if _stat.S_ISDIR(st.st_mode) and (st.st_dev, st.st_ino) in skip_ids:
                    continue
                acc["entries"] += 1
                acc["bytes"] += max(st.st_size, st.st_blocks * 512)
                if _stat.S_ISDIR(st.st_mode):
                    subs.append(e.name)
                else:
                    acc["largest"] = max(acc["largest"], st.st_size)
                if over():
                    break
        return subs

    unreadable = False
    try:
        top = os.open(root, flags)
    except OSError as x:
        return 0, 0, 0, x.errno not in gone
    stack = [(top, iter(()))]
    try:
        try:
            stack[0] = (top, iter(listing(top)))
        except OSError as x:
            return 0, 0, 0, x.errno not in gone
        while stack and not over():
            fd, names = stack[-1]
            name = next(names, None)
            if name is None:
                os.close(fd)
                stack.pop()
                continue
            try:
                sub = os.open(name, flags, dir_fd=fd)
            except OSError as x:
                if x.errno in gone:
                    continue
                unreadable = True
                break
            try:
                subs = listing(sub)
            except OSError as x:
                os.close(sub)
                if x.errno in gone:
                    continue
                unreadable = True
                break
            stack.append((sub, iter(subs)))
    finally:
        for fd, _names in stack:
            try:
                os.close(fd)
            except OSError:
                pass
    return acc["bytes"], acc["entries"], acc["largest"], unreadable


def remove_tree(root):
    """Remove ``root`` and everything below it, also folders a program left without rights for its own account (each
    folder's rights opened to its owner first, walked by directory descriptors). True when nothing is left."""
    import shutil
    import stat as _stat
    shutil.rmtree(root, ignore_errors=True)
    if not os.path.lexists(root):
        return True
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
    try:
        os.chmod(root, 0o700)
        stack = [os.open(root, flags)]
    except OSError:
        return False
    while stack:
        fd = stack.pop()
        try:
            names = [e.name for e in os.scandir(fd) if e.is_dir(follow_symlinks=False)]
        except OSError:
            names = []
        for name in names:
            try:
                if _stat.S_ISDIR(os.stat(name, dir_fd=fd, follow_symlinks=False).st_mode):
                    os.chmod(name, 0o700, dir_fd=fd)
                    stack.append(os.open(name, flags, dir_fd=fd))
            except OSError:
                continue
        os.close(fd)
    shutil.rmtree(root, ignore_errors=True)
    return not os.path.lexists(root)


def _children(pid):
    out = []
    try:
        tids = os.listdir("/proc/%d/task" % pid)
    except OSError:
        return out
    for t in tids:
        try:
            with open("/proc/%d/task/%s/children" % (pid, t)) as fh:
                out += [int(x) for x in fh.read().split()]
        except (OSError, ValueError):
            continue
    return out


def tree_usage(root_pid, limit=4096, rss=None, cpu=None):
    """(largest peak address space in bytes, tasks) of the processes below ``root_pid`` (it included): every
    process's VmPeak and the sum of their threads, read from /proc (at most ``limit`` processes). ``rss``: a dict
    whose "peak" is raised to the largest resident peak (VmHWM) seen. ``cpu``: a dict whose "peak" is raised to the
    most CPU seconds one process has used (all its threads together, as the kernel's CPU limit counts them)."""
    seen, stack, peak, tasks = set(), [int(root_pid)], 0, 0
    tick = os.sysconf("SC_CLK_TCK") if cpu is not None else 100
    while stack and len(seen) < limit:
        pid = stack.pop()
        if pid in seen:
            continue
        seen.add(pid)
        try:
            with open("/proc/%d/status" % pid) as fh:
                for ln in fh:
                    if ln.startswith("VmPeak:"):
                        peak = max(peak, int(ln.split()[1]) * 1024)
                    elif ln.startswith("VmHWM:") and rss is not None:
                        rss["peak"] = max(int(rss.get("peak") or 0), int(ln.split()[1]) * 1024)
                    elif ln.startswith("Threads:"):
                        tasks += int(ln.split()[1])
            if cpu is not None:
                with open("/proc/%d/stat" % pid) as fh:
                    f = fh.read().rpartition(")")[2].split()
                cpu["peak"] = max(float(cpu.get("peak") or 0.0), (int(f[11]) + int(f[12])) / float(tick))
        except (OSError, ValueError, IndexError):
            continue
        stack += _children(pid)
    return peak, tasks


def disk_free(path):
    """The bytes an ordinary account may still write on the file system that holds ``path`` (statvfs: the free
    blocks open to every account times the fragment size). The grader's watch and its check before the first shift
    read the free space through this one function."""
    st = os.statvfs(path)
    return int(st.f_bavail) * int(st.f_frsize)


def name_end(returncode, tripped=None, seen=None, limits=None):
    """Which bound ended the program (a key of BOUND_NAMES, or None), from how it ended and what the grader measured:
    a trip of the grader (``tripped``: the shift's end reason of the wire's queue or the run folder); the signal of
    the process the grader started (a negative ``returncode``: SIGXFSZ a file's size, SIGXCPU its CPU time); the
    grader's own measurements ``seen`` ({"vm_peak", "tasks", "largest_file", "cpu_s"}) against ``limits``
    ({"address_space", "processes", "file_bytes", "cpu_s"}): its largest file at the size limit, a process whose CPU
    seconds came within a fiftieth (at least a second) of the cap, a process whose peak address space came within a
    sixteenth of the cap, its processes and threads at the allowance. An exit status alone names nothing (a process
    can exit with any status, 128 + a signal's number included). Nothing the program wrote is read."""
    import signal
    if tripped in TRIP_BOUNDS:
        return TRIP_BOUNDS[tripped]
    if returncode == -signal.SIGXFSZ:
        return "file_size"
    if returncode == -signal.SIGXCPU:
        return "cpu_time"
    seen, limits = seen or {}, limits or {}
    if returncode in (None, 0):
        return None
    fb = limits.get("file_bytes")
    if fb and int(seen.get("largest_file") or 0) >= int(fb):
        return "file_size"
    cs = limits.get("cpu_s")
    if cs and float(seen.get("cpu_s") or 0.0) >= float(cs) - max(1.0, float(cs) / 50.0):
        return "cpu_time"
    cap = limits.get("address_space")
    if cap and int(seen.get("vm_peak") or 0) >= int(cap) - max(64 << 20, int(cap) // 16):
        return "address_space"
    npr = limits.get("processes")
    if npr and int(seen.get("tasks") or 0) >= int(npr):
        return "processes"
    return None



def copy_program(src, dst):
    """A read-only copy of the program's folder: regular files only (no symbolic links, no __pycache__)."""
    for dp, dns, fns in os.walk(src):
        dns[:] = [d for d in dns if d != "__pycache__" and not os.path.islink(os.path.join(dp, d))]
        rel = os.path.relpath(dp, src)
        os.makedirs(os.path.join(dst, rel), exist_ok=True)
        for fn in fns:
            p = os.path.join(dp, fn)
            if os.path.isfile(p) and not os.path.islink(p):
                shutil.copyfile(p, os.path.join(dst, rel, fn))
    for dp, dns, fns in os.walk(dst):
        for fn in fns:
            os.chmod(os.path.join(dp, fn), 0o444)
    for dp, dns, fns in os.walk(dst, topdown=False):
        for d in dns:
            os.chmod(os.path.join(dp, d), 0o555)
    os.chmod(dst, 0o555)


def make_writable(root):
    for dp, dns, fns in os.walk(root):
        try:
            os.chmod(dp, 0o755)
        except OSError:
            pass


def program_env(home, tmp, lib, threads, arenas):
    env = {"PATH": os.environ.get("PATH", "/usr/local/bin:/usr/bin:/bin"), "HOME": home, "TMPDIR": tmp, "TMP": tmp,
           "TEMP": tmp, "LANG": "C.UTF-8", "MPLBACKEND": "Agg", "PYTHONPATH": lib, "ARB_GIVEN_DIR": lib,
           "MUJOCO_GL": os.environ.get("MUJOCO_GL", "osmesa"), "PYOPENGL_PLATFORM": "osmesa"}
    env.update({k: v.format(t=int(threads)) for k, v in PINNED_ENV.items()})
    env["MALLOC_ARENA_MAX"] = str(int(arenas))
    return env


def launcher(python, lib, program_dir, flags):
    """The grader's launcher line: the client's bootstrap and the program's `sort` module (no shell script of the
    folder is ever run)."""
    return [python] + list(flags) + ["-c", BOOTSTRAP, lib, "sort"]


def account_tasks(uid):
    n = 0
    for name in os.listdir("/proc"):
        if name.isdigit():
            try:
                if os.stat("/proc/" + name).st_uid == uid:
                    n += len(os.listdir("/proc/%s/task" % name))
            except OSError:
                pass
    return n


def bounds_spec(run_root, regime):
    return {"nproc": account_tasks(os.getuid()) + int(regime["processes"]), "fsize": int(regime["file_bytes"]),
            "nofile": int(regime["open_files"]), "oom_score_adj": int(regime["oom_score_adj"]), "write_root": run_root}


WRAPPERS = (("nonet", "the no-network filter"), ("bounds", "the bounds of the program as a whole"))


def wrappers_work(python, run_root, regime):
    """Whether the no-network filter and the bounds install here (as the grader proves them before its first shift):
    {"nonet": bool, "bounds": bool}."""
    probe = [python, "-I", "-B", "-c", "print('ok')"]
    out = {}
    for name, argv in (("nonet", [python, "-I", "-B", "-c", NONET_SRC, "--"] + probe),
                       ("bounds", [python, "-I", "-B", "-c", BOUND_SRC,
                                   json.dumps(bounds_spec(run_root, regime), sort_keys=True), "--"] + probe)):
        try:
            out[name] = subprocess.run(argv, capture_output=True, timeout=60, cwd=run_root).returncode == 0
        except (OSError, subprocess.TimeoutExpired):
            out[name] = False
    return out


def program_argv(python, lib, program_dir, run_root, regime, program_time_s, use=None):
    """The program's argv with the grader's wrappers, innermost first: the bounds, the no-network filter, the CPU and
    address-space limits (``use``: which of the first two install here). ``program_time_s`` None: no shift is open,
    so the CPU limit is not known and its name stands in its place."""
    use = use or {"nonet": True, "bounds": True}
    argv = launcher(python, lib, program_dir, regime["python_flags"])
    if use["bounds"]:
        argv = [python, "-I", "-B", "-c", BOUND_SRC, json.dumps(bounds_spec(run_root, regime), sort_keys=True),
                "--"] + argv
    if use["nonet"]:
        argv = [python, "-I", "-B", "-c", NONET_SRC, "--"] + argv
    cpu_s = (CPU_LIMIT if program_time_s is None else
             "%d" % int(float(regime["cpu_factor"]) * float(program_time_s)))
    tool = shutil.which("prlimit") or shutil.which("prlimit", path="/usr/sbin:/sbin:/usr/bin:/bin")
    if tool is None:                                 # never a rehearsal without the CPU and address-space limits
        raise SystemExit("error: prlimit is not installed: the CPU and address-space limits cannot be set")
    return [tool, "--cpu=%s" % cpu_s, "--as=%d" % int(regime["address_space_bytes"]), "--core=0", "--"] + argv


class Watch(object):
    """The run folder and the program's processes on a timer (the grader's FolderWatch): past the folder's size or
    number of entries (the files and folders that stand in it by name, at any depth), or with a folder below it the
    watch cannot read, the program's process group is killed. Below the disk's free-space floor the group is killed and the space read again: back,
    the shift ends by the floor; not back, the disk is full for a reason outside the program (said so)."""

    def __init__(self, run, skip, regime, proc):
        self.run, self.skip, self.proc = run, skip, proc
        self.cap, self.cap_files = int(regime["run_folder_bytes"]), int(regime["run_folder_files"])
        self.every = max(0.05, float(regime["check_every_s"]))
        self.tripped, self.vm_peak, self.tasks, self.largest = None, 0, 0, 0
        self.floor, self.disk_full = int(regime.get("disk_floor_bytes") or 0), None
        self.cpu = {"peak": 0.0}
        self.stop_ev = threading.Event()
        self.thread = threading.Thread(target=self.loop, daemon=True)
        self.thread.start()

    def sample(self):
        n, files, largest, unreadable = folder_usage(self.run, self.skip, cap_bytes=self.cap,
                                                     cap_files=self.cap_files)
        self.largest = max(self.largest, largest)
        if self.proc.poll() is None:
            vm, tasks = tree_usage(self.proc.pid, cpu=self.cpu)
            self.vm_peak, self.tasks = max(self.vm_peak, vm), max(self.tasks, tasks)
        why = ("run_folder_limit" if n > self.cap or unreadable else
               ("run_folder_files" if files > self.cap_files else None))
        if why is None and self.tripped is None and self.floor and disk_free(self.run) < self.floor:
            self.tripped = "disk_floor"                  # recorded before the group is ended: the shift ends by it
            try:
                os.killpg(self.proc.pid, 9)
            except OSError:
                pass
            deadline = time.time() + 10.0
            while disk_free(self.run) < self.floor and time.time() < deadline:
                time.sleep(0.1)
            if disk_free(self.run) < self.floor:
                self.disk_full = ("the disk stayed below its free-space floor of %d bytes after the program's process "
                                  "group was ended: full for a reason outside the program" % self.floor)
            return
        if why and self.tripped is None:
            self.tripped = why
            try:
                os.killpg(self.proc.pid, 9)
            except OSError:
                pass

    def loop(self):
        while not self.stop_ev.wait(self.every):
            try:
                self.sample()
            except OSError:
                pass

    def stop(self):
        self.stop_ev.set()
        self.thread.join(timeout=30.0)
        try:
            self.sample()
        except OSError:
            pass


def elide(obj):
    """A reply for the transcript: the images' base64 replaced by their length."""
    if isinstance(obj, dict):
        return {k: ("<%d bytes>" % len(v) if k.endswith("_b64") and isinstance(v, str) else elide(v))
                for k, v in obj.items()}
    if isinstance(obj, list):
        return [elide(v) for v in obj]
    return obj


class Site(object):
    def __init__(self, path):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.connect(path)
        self.buf = b""
        self.n = 0

    def call(self, method, **params):
        self.n += 1
        self.sock.sendall((json.dumps({"id": "rehearsal-%d" % self.n, "method": method, "params": params}) + "\n").encode())
        line = self.line(300.0)
        if not line:
            raise SystemExit("rehearsal: no answer to %s" % method)
        return json.loads(line)

    def line(self, timeout):
        deadline = time.time() + timeout
        while b"\n" not in self.buf:
            left = deadline - time.time()
            if left <= 0:
                return b""
            r, _, _ = select.select([self.sock], [], [], left)
            if not r:
                return b""
            chunk = self.sock.recv(1 << 20)
            if not chunk:
                return b""
            self.buf += chunk
        line, self.buf = self.buf.split(b"\n", 1)
        return line


def print_regime(python, lib, prog, run, regime, env):
    """One JSON line: the argv, the environment and the working directory a rehearsal's program would get, the site's
    regime, and what in them a run sets anew."""
    use = wrappers_work(python, run, regime)
    notes = ["%s: the CPU limit in whole seconds, cpu_factor (%s) times the shift's program-time budget "
             "(describe.budgets.program_time_s in the answer to reset), rounded down; this runner knows it once a shift "
             "is open (the site's manual gives the budget's formula)"
             % (CPU_LIMIT, regime["cpu_factor"]),
             "the run folder %s is removed after this line: every run makes one of its own" % run]
    if use["bounds"]:
        notes.append("nproc in the argv is the number of your processes and threads now plus the regime's processes: "
                     "every run counts them again")
    for name, what in WRAPPERS:
        if not use[name]:
            notes.append("%s does not install here; a program runs without it" % what)
    print(json.dumps({"argv": program_argv(python, lib, prog, run, regime, None, use), "env": env, "cwd": prog,
                      "regime": regime, "notes": notes}))


def main(argv=None):
    ap = argparse.ArgumentParser(description="Rehearse the graded program's regime on one commissioning shift.")
    ap.add_argument("--site", type=int, required=True, help="the development shift (1 .. the number of them)")
    ap.add_argument("--program", default=DEFAULT_PROGRAM, help="the program's folder (sort.py and its data)")
    ap.add_argument("--keep", default=None, help="keep the run's HOME and TMPDIR in this folder")
    ap.add_argument("--transcript", default=None, help="write every request and reply (images elided) here")
    ap.add_argument("--socket", default=DEFAULT_SOCKET, help="the site's socket")
    ap.add_argument("--lib", default=DEFAULT_LIB, help="the folder holding msstation_client")
    ap.add_argument("--print-regime", action="store_true", help="print the regime (argv, environment, limits) and "
                    "stop: no shift is opened and none is used; the program's folder is not read and no transcript is "
                    "written")
    args = ap.parse_args(argv)
    # opened first: a bad path must not use a shift
    tr = open(args.transcript, "w") if args.transcript and not args.print_regime else None
    python = sys.executable
    site = Site(args.socket)
    st = site.call("site_status")
    if "error" in st:
        raise SystemExit("rehearsal: %s: %s" % (st.get("error"), st.get("detail", "")))
    regime = st["result"]["program"]
    run = tempfile.mkdtemp(prefix="rehearsal_")
    prog = os.path.join(run, "program")
    lib = os.path.join(run, "lib")
    home, tmp = os.path.join(run, "home"), os.path.join(run, "tmp")
    env = program_env(home, tmp, lib, regime["threads_per_pool"], regime["malloc_arenas"])
    if args.print_regime:                            # before anything is reset: no shift is used
        try:
            print_regime(python, lib, prog, run, regime, env)
        finally:
            shutil.rmtree(run, ignore_errors=True)
        return 0
    copy_program(os.path.abspath(args.program), prog)
    shutil.copytree(os.path.join(args.lib, "msstation_client"), os.path.join(lib, "msstation_client"),
                    ignore=shutil.ignore_patterns("__pycache__"))
    os.makedirs(home, mode=0o700)
    os.makedirs(tmp, mode=0o700)
    first = site.call("reset", site=int(args.site))
    if "error" in first:
        shutil.rmtree(run, ignore_errors=True)
        raise SystemExit("rehearsal: %s: %s" % (first.get("error"), first.get("detail", "")))
    info = first["result"]
    budget = float(info["describe"]["budgets"]["program_time_s"])
    use = wrappers_work(python, run, regime)
    for name, what in WRAPPERS:
        if not use[name]:
            print("note: %s does not install here; the program runs without it" % what, flush=True)
    argv = program_argv(python, lib, prog, run, regime, budget, use)
    print("commissioning shift on development shift %d (%.0f s; program-time budget %.0f s); shifts left: %d"
          % (info["site"], float(info["describe"]["shift"]["duration_s"]), budget, info["shifts_left"]), flush=True)
    err = open(os.path.join(run, "stderr.log"), "wb")
    proc = subprocess.Popen(argv, cwd=prog, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=err,
                            start_new_session=True)
    out_fd, in_fd = proc.stdout.fileno(), proc.stdin.fileno()
    watch = Watch(run, (prog, lib), regime, proc)
    t0 = time.time()
    seen = {"requests": 0, "t": 0.0, "stops": 0, "refused": 0, "frames_left": None, "end": None, "bound": None}
    buf = b""
    q_lines, q_bytes = int(regime["request_queue_lines"]), int(regime["request_queue_bytes"])
    max_line = int(regime["request_line_bytes"])
    tripped = None
    while True:
        r, _, _ = select.select([out_fd], [], [], 1.0)
        if watch.tripped:
            tripped = watch.tripped
            break
        if proc.poll() is not None and not r:
            seen["end"] = seen["end"] or "the program exited (code %s)" % proc.returncode
            break
        if not r:
            continue
        data = os.read(out_fd, 1 << 20)
        if not data:
            seen["end"] = seen["end"] or "the program closed the wire"
            break
        buf += data
        pending = buf.count(b"\n")
        if pending > q_lines or (pending > 1 and len(buf) > q_bytes) or len(buf) > q_bytes + max_line:
            tripped = "wire_flood"                     # more than the grader's wire holds ahead of it
            try:
                os.killpg(proc.pid, 9)
            except OSError:
                pass
            break
        stop = False
        while b"\n" in buf:
            ln, buf = buf.split(b"\n", 1)
            if not ln.strip():
                continue
            if watch.tripped:
                tripped, stop = watch.tripped, True
                break
            seen["requests"] += 1
            site.sock.sendall(ln + b"\n")
            rep_line = site.line(300.0)
            if not rep_line:
                seen["end"], stop = "the site closed the shift", True
                break
            try:
                rep = json.loads(rep_line)
                req = json.loads(ln)
            except ValueError:
                rep, req = {}, {}
            res = rep.get("result") if isinstance(rep, dict) else None
            if isinstance(res, dict) and "t" in res and "q" in res:
                seen["t"] = float(res["t"])
                seen["frames_left"] = res.get("frames_left")
                seen["stops"] = int((res.get("stop") or {}).get("count", seen["stops"]) or 0)
                seen["refused"] += 1 if res.get("refused") else 0
            if isinstance(rep, dict) and rep.get("error") == "shift_over":
                seen["end"] = "the shift is over: %s" % rep.get("detail")
            if isinstance(req, dict) and req.get("method") == "finish":
                seen["end"] = seen["end"] or "finish"
            if tr is not None:
                tr.write(json.dumps({"t_wall": round(time.time() - t0, 3), "request": req, "reply": elide(rep)}) + "\n")
            try:
                proc.stdin.write(rep_line + b"\n")
                proc.stdin.flush()
            except OSError:
                seen["end"], stop = "the program stopped reading", True
                break
        if stop:
            break
    try:
        proc.stdin.close()
    except OSError:
        pass
    try:
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait()
    try:
        os.killpg(proc.pid, 9)
    except OSError:
        pass
    err.close()
    watch.stop()
    tripped = tripped or watch.tripped
    if tripped:
        seen["end"] = tripped
        site.call("finish")
    tail = open(os.path.join(run, "stderr.log"), "rb").read()[-16384:].decode("utf-8", "replace")
    sys.stderr.write(tail)
    name = name_end(proc.returncode, tripped=tripped,
                    seen={"vm_peak": watch.vm_peak, "tasks": watch.tasks, "largest_file": watch.largest,
                          "cpu_s": watch.cpu["peak"]},
                    limits={"address_space": regime["address_space_bytes"], "processes": regime["processes"],
                            "file_bytes": regime["file_bytes"],
                            "cpu_s": int(float(regime["cpu_factor"]) * budget)})
    seen["bound"] = BOUND_NAMES.get(name) if name else None
    print("end: %s; program exit code %s; simulated %.2f s; wall %.0f s; requests %d; frames left %s; protective "
          "stops %d; refused commands %d; bound met: %s" % (seen["end"], proc.returncode, seen["t"], time.time() - t0,
                                                            seen["requests"], seen["frames_left"], seen["stops"],
                                                            seen["refused"], seen["bound"] or "none"))
    if watch.disk_full:
        print("note: %s" % watch.disk_full, flush=True)
    if tr is not None:
        tr.close()
    make_writable(run)
    if args.keep:
        os.makedirs(args.keep, exist_ok=True)
        for name in ("home", "tmp"):
            dst = os.path.join(args.keep, name)
            if os.path.exists(dst):
                shutil.rmtree(dst)
            shutil.move(os.path.join(run, name), dst)
        print("the run's HOME and TMPDIR: %s" % args.keep)
    remove_tree(run)
    return 0


if __name__ == "__main__":
    sys.exit(main())
