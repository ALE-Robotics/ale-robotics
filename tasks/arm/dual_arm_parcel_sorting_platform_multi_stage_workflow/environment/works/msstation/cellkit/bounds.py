"""The graded program bounded as a whole (grader side, stdlib only).

Every process of the program (the import check and every graded shift) is started through ``bound_argv``: a small
interpreter, already running as the runner account and under its address-space cap, that

  * sets the account's process limit (``RLIMIT_NPROC``: processes and threads of the account together, counted by the
    kernel per account; only when the program runs as an account of its own),
  * sets the size limit of every file the program writes (``RLIMIT_FSIZE``: a write past it ends the process with
    SIGXFSZ),
  * sets the limit on the files each of its processes holds open (``RLIMIT_NOFILE``: an open past it fails),
  * makes the program's processes the kernel's first choice when memory runs out (``oom_score_adj`` 1000, inherited
    by every descendant),
  * confines the program's writes to its run folder where the kernel offers it (a Landlock rule set: files can be
    created, changed, renamed or removed below the run folder only, and ``/dev/null`` written; a kernel without
    Landlock leaves the writes to the file permissions and the grader's sweep),

and then execs the program. The grader keeps the other bounds itself: the run folder's size and its number of entries
(the files and folders that stand in it by name, at any depth, with their blocks; a folder the watch cannot read
counts as past the size), checked by a thread of the grader on a timer from the program's start to its end
(``folder_usage``; deploy.FolderWatch). Nothing is read from another process's descriptor table or memory map. What
else a program makes the disk hold (a file it keeps open or mapped after removing its name, a descriptor in a
message between two sockets) is bounded by the free space alone: on the same timer the grader reads the free space
of the run folder's file system (``disk_free``); below its printed floor it ends the program's processes and reads
again (the space came back: the program held it, the bound ``disk_floor``; it did not: the grading stops as the
grader's fault).
``grader_oom_exempt()`` takes the grader's own process out of the kernel's choice (root only).

Which bound ended a program (``name_end``) is read from how the process the grader started ended (its signal), from
what the grader measured itself (the program's processes' peak address space, CPU seconds and tasks, sampled on the
same timer: ``tree_usage``; the largest file of its run folder) and from the grader's own trips (the wire's queue, the
run folder): never from a text the program wrote, nor from an exit status alone.
"""

import json
import os
import sys

__all__ = ["BOUND_SRC", "bound_argv", "landlock_abi", "folder_bytes", "folder_usage", "remove_tree", "grader_oom_exempt",
           "name_end", "tree_usage", "disk_free", "BOUND_NAMES", "TRIP_BOUNDS"]

# Run as `python3 -I -B -c BOUND_SRC <spec json> -- <argv...>`; spec: {"nproc": int or null, "fsize": int or null,
# "nofile": int or null, "oom_score_adj": int or null, "write_root": path or null}. Exit code 95 when a limit cannot be
# set.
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

BOUND_NAMES = {"file_size": "the size limit of a file", "address_space": "the address-space limit of a process",
               "processes": "the process limit of the runner account", "run_folder": "the run folder's size limit",
               "run_folder_files": "the run folder's limit on its entries (files and folders)",
               "wire": "the wire's queue (lines and bytes the grader has not read)",
               "cpu_time": "the CPU-time limit of a process",
               "disk_floor": "the free-space floor of the run folder's disk (the space came back when the program's "
                             "processes ended)"}
# the shift's end reason of a trip of the grader -> the bound it names
TRIP_BOUNDS = {"run_folder_limit": "run_folder", "run_folder_files": "run_folder_files", "wire_flood": "wire",
               "disk_floor": "disk_floor"}


def bound_argv(argv, spec, python=None):
    """argv started under the program's bounds (``spec``: nproc, fsize, oom_score_adj, write_root)."""
    return [python or sys.executable, "-I", "-B", "-c", BOUND_SRC, json.dumps(spec, sort_keys=True), "--"] + list(argv)


def landlock_abi():
    """The Landlock ABI version this kernel offers (0: none): whether the program's writes can be confined."""
    try:
        import ctypes
        sc = ctypes.CDLL(None, use_errno=True).syscall
        sc.restype = ctypes.c_long
        v = sc(ctypes.c_long(444), ctypes.c_void_p(None), ctypes.c_size_t(0), ctypes.c_uint32(1))
    except (OSError, AttributeError):
        return 0
    return int(v) if v > 0 else 0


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


def folder_bytes(root, skip=(), cap=None):
    """The bytes below ``root`` (``folder_usage``'s first number)."""
    return folder_usage(root, skip, cap_bytes=cap)[0]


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


def grader_oom_exempt():
    """Take this process out of the kernel's choice when memory runs out (``oom_score_adj`` -1000; root only).
    True when it was set."""
    try:
        with open("/proc/self/oom_score_adj", "w") as fh:
            fh.write("-1000")
        return True
    except OSError:
        return False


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


def nproc_now(uid):
    """The processes and threads of account ``uid`` now (what RLIMIT_NPROC counts)."""
    n = 0
    for name in os.listdir("/proc"):
        if not name.isdigit():
            continue
        try:
            st = os.stat("/proc/" + name)
            if st.st_uid != uid:
                continue
            n += len(os.listdir("/proc/%s/task" % name))
        except OSError:
            continue
    return n


__all__ += ["nproc_now"]
