"""How the agent's program is executed during verify (the stage lock and the run regime): the same functions serve
the grader and the review tools.

The engine uploads the verify stage folder world-readable (files 0644, directories 0755, FRAMEWORK identity) and
this task executes agent code DURING verify, so the grader itself must

  * chmod 0700 the stage root and every hidden file for the duration of the runs (`lock_stage`, restored in
    `finally`; stat `stage_locked`),
  * run the program as a dedicated account (`nobody` via `runuser`, fallback the agent account;
    `runner_account`) from a fresh per-run directory that holds a root-owned READ-ONLY copy of the submission
    (regular files only, symbolic links and __pycache__ dropped), a root-owned copy of the cell's client code
    (`lib/`) and an empty writable HOME / TMPDIR (`prepare_run_dir`),
  * give it a minimal environment (`child_env`: PATH, HOME, TMPDIR, LANG, MUJOCO_GL, PYTHONPATH=lib,
    ARB_GIVEN_DIR = the client library's folder, the thread pools of the numeric and image libraries and the
    allocator's arenas pinned (`PINNED_ENV`); nothing of the framework's ALE_* variables or secrets),
  * bound it as a whole (`cellkit.bounds`: the account's process limit, a size limit per file, the kernel's
    out-of-memory choice, writes confined to the run folder where the kernel offers it),
  * start the interpreter with `-B -E -s` (`launcher_argv`: no bytecode, PYTHON* variables ignored, no user
    site) through a bootstrap that puts `lib/` on sys.path, optionally under `prlimit --cpu`,
  * kill every process of the runner account after each run (`kill_uid_processes`; stats
    `runner_processes_killed`, `stray_processes`) and sweep what it wrote under the watched roots
    (`snapshot_tree`, `tree_changes`, `sweep_new_entries`).

The process limit (RLIMIT_NPROC) counts the account's processes and threads together, so the thread pools are pinned
first. stdlib only.
"""

import os
import pwd
import shutil
import signal
import stat
import time

__all__ = ["PYTHON_FLAGS", "BOOTSTRAP", "launcher_argv", "wrap_limits", "prlimit_argv", "GraderFault", "child_env", "runner_account", "PINNED_ENV",
           "prepare_run_dir", "copy_regular_files", "chmod_tree", "lock_stage", "unlock_stage",
           "uid_processes", "kill_uid_processes", "snapshot_tree", "tree_changes", "sweep_new_entries"]

PYTHON_FLAGS = ["-B", "-E", "-s"]
# the default launcher: put the (root-owned) client library first on sys.path, then run the client's main,
# which imports `<module>` from the current directory (the read-only copy of the submission).
BOOTSTRAP = ("import sys; sys.path.insert(0, sys.argv[1]); from msstation_client.client import main; "
             "sys.exit(main(sys.argv[2:]))")


def launcher_argv(python, lib_dir, program_dir, module="sort"):
    """argv of the program: the client launcher `python -B -E -s -c <bootstrap> <lib_dir> <module>`, the program's
    `sort` module and nothing else. No shell script of the hand-in is run (a `run.sh` in the folder is a file like
    any other: never started), so that everything that runs is Python the contract's audit has read.
    ``program_dir`` is kept for the callers' signature."""
    return [python] + PYTHON_FLAGS + ["-c", BOOTSTRAP, lib_dir, module]


SYSTEM_DIRS = ("/usr/sbin", "/sbin", "/usr/bin", "/bin")     # where the system's own tools live, whatever PATH says


class GraderFault(RuntimeError):
    """A fault of the grader (a parser child without a result, the no-network filter's self-test, a process of the
    grader that died twice, a tool the grader starts a program with that is not installed): never the program's
    score; the verifier reports an error of the task."""


def system_tool(name):
    """The absolute path of a system tool (``runuser``, ``prlimit``): found on PATH, else in ``SYSTEM_DIRS`` (a root
    whose PATH leaves out the sbin folders still finds the account switch); None when it is not installed."""
    return shutil.which(name) or shutil.which(name, path=os.pathsep.join(SYSTEM_DIRS))


def runuser_argv(user):
    """The account switch's prefix ``<runuser> -p -u <user> --``. Raises ``GraderFault`` when the tool is not
    installed: a process meant for another account is never started as root."""
    tool = system_tool("runuser")
    if tool is None:
        raise GraderFault("the switch to the account %s cannot be made: runuser is not installed" % user)
    # -p keeps the (minimal) environment the caller built: without it runuser resets HOME to the account's
    # home (/nonexistent for nobody) and the promised writable per-run HOME is lost
    return [tool, "-p", "-u", user, "--"]


def prlimit_argv(cpu_s=None, as_bytes=None):
    """The limits wrapper's prefix ``<prlimit> [--cpu=<s>] [--as=<bytes>] --core=0 --``. Raises ``GraderFault`` when
    the tool is not installed: a process meant to run under its CPU and address-space limits is never started
    without them."""
    tool = system_tool("prlimit")
    if tool is None:
        raise GraderFault("the CPU and address-space limits cannot be set: prlimit is not installed")
    lim = [tool]
    if cpu_s is not None:
        lim.append("--cpu={}".format(int(cpu_s)))
    if as_bytes is not None:
        lim.append("--as={}".format(int(as_bytes)))
    return lim + ["--core=0", "--"]


def wrap_limits(argv, cpu_s=None, user=None, nonet=False, as_bytes=None, bounds=None):
    """`prlimit --cpu=<s> [--as=<bytes>] --core=0` (when cpu_s or as_bytes is given; ``prlimit_argv``: never without
    them) and
    `runuser -p -u <user> --` (when a user is given and the caller is root; ``runuser_argv``: never root instead); nonet=True runs argv under the no-network
    seccomp filter (cellkit.nonet), inside the account switch and the limits. `as_bytes`: the process's address-space
    cap (a program that allocates past it gets MemoryError or ends: its own end, never the grader's). `bounds`: the
    program's bounds as a whole (``cellkit.bounds.bound_argv``'s spec), set innermost, right before the program."""
    wrapped = list(argv)
    if bounds is not None:
        from .bounds import bound_argv
        wrapped = bound_argv(wrapped, bounds)
    if nonet:
        from .nonet import nonet_argv
        wrapped = nonet_argv(wrapped)
    if cpu_s is not None or as_bytes is not None:
        wrapped = prlimit_argv(cpu_s, as_bytes) + wrapped
    if user and os.getuid() == 0:
        wrapped = runuser_argv(user) + wrapped
    return wrapped


THREADS = 2              # threads per pool of the numeric and image libraries in a program's environment
MALLOC_ARENAS = 2        # the C allocator's arenas in a program's environment (its memory does not grow with the CPUs)
# what makes a program's memory depend on the host, pinned in its environment ("{t}": the threads per pool)
# LP_NUM_THREADS: the software renderer's (llvmpipe's) rasteriser threads, one per CPU otherwise
PINNED_ENV = {"OMP_NUM_THREADS": "{t}", "OPENBLAS_NUM_THREADS": "{t}", "MKL_NUM_THREADS": "{t}",
              "NUMEXPR_NUM_THREADS": "{t}", "VECLIB_MAXIMUM_THREADS": "{t}", "BLIS_NUM_THREADS": "{t}",
              "OPENCV_FOR_THREADS_NUM": "{t}", "LP_NUM_THREADS": "{t}", "MALLOC_ARENA_MAX": str(MALLOC_ARENAS)}


def child_env(home, tmpdir, lib_dir, given_dir, threads=THREADS, mujoco_gl=None, extra=None):
    """A minimal environment: fresh HOME / TMPDIR, PYTHONPATH = the client library, ARB_GIVEN_DIR = the client
    library's folder, the pools and the allocator pinned (``PINNED_ENV``); nothing of the caller's environment except
    PATH."""
    env = {"PATH": os.environ.get("PATH", "/opt/venv/bin:/usr/local/bin:/usr/bin:/bin"),
           "HOME": home, "TMPDIR": tmpdir, "TMP": tmpdir, "TEMP": tmpdir, "LANG": "C.UTF-8", "MPLBACKEND": "Agg",
           "PYTHONPATH": lib_dir, "ARB_GIVEN_DIR": given_dir,
           "MUJOCO_GL": mujoco_gl or os.environ.get("MUJOCO_GL", "osmesa"), "PYOPENGL_PLATFORM": "osmesa"}
    env.update({k: v.format(t=int(threads)) for k, v in PINNED_ENV.items()})
    if extra:
        env.update(extra)
    return env


def runner_account(preferred="nobody", fallback=None):
    """(name, uid, gid) of the account the program runs as: `preferred` when it exists and the caller is root,
    else `fallback` (the agent account); None when not root (authoring runs: run as self)."""
    if os.getuid() != 0:
        return None
    for name in [n for n in (preferred, fallback) if n]:
        try:
            pw = pwd.getpwnam(name)
            return name, pw.pw_uid, pw.pw_gid
        except KeyError:
            continue
    return None


def copy_regular_files(src, dst):
    """Copy the tree `src` to `dst` keeping regular files and directories only (symbolic links, special files
    and __pycache__ skipped). Returns the number of skipped entries."""
    skipped = 0
    os.makedirs(dst, exist_ok=True)
    for dirpath, dirnames, filenames in os.walk(src, followlinks=False):
        rel = os.path.relpath(dirpath, src)
        target = dst if rel == "." else os.path.join(dst, rel)
        keep = []
        for d in dirnames:
            p = os.path.join(dirpath, d)
            if d == "__pycache__" or os.path.islink(p):
                skipped += 1 if os.path.islink(p) else 0
                continue
            os.makedirs(os.path.join(target, d), exist_ok=True)
            keep.append(d)
        dirnames[:] = keep
        for f in filenames:
            p = os.path.join(dirpath, f)
            if os.path.islink(p) or not stat.S_ISREG(os.lstat(p).st_mode):
                skipped += 1
                continue
            shutil.copyfile(p, os.path.join(target, f))
    return skipped


def chmod_tree(root, dir_mode, file_mode):
    os.chmod(root, dir_mode)
    for dirpath, dirnames, filenames in os.walk(root):
        for d in dirnames:
            os.chmod(os.path.join(dirpath, d), dir_mode)
        for f in filenames:
            os.chmod(os.path.join(dirpath, f), file_mode)


def prepare_run_dir(root, program_dir, lib_dirs, owner=None, private=False):
    """Lay out one run under `root` (created 0755): root/program = read-only copy of `program_dir` (world-readable,
    or owner-only when `private`: the grader's own anchor), root/lib/<name> = read-only copies of the client
    library packages (`lib_dirs`: {name: path}), root/home and root/tmp empty and owned by `owner` = (uid, gid).
    Returns {root, program, lib, home, tmp, skipped}."""
    os.makedirs(root, exist_ok=True)
    os.chmod(root, 0o755)
    program = os.path.join(root, "program")
    skipped = copy_regular_files(program_dir, program)
    chmod_tree(program, 0o700 if private else 0o755, 0o600 if private else 0o644)
    lib = os.path.join(root, "lib")
    os.makedirs(lib, exist_ok=True)
    for name, path in lib_dirs.items():
        copy_regular_files(path, os.path.join(lib, name))
    chmod_tree(lib, 0o755, 0o644)
    out = {"root": root, "program": program, "lib": lib, "skipped": skipped}
    for name in ("home", "tmp"):
        d = os.path.join(root, name)
        os.makedirs(d, exist_ok=True)
        os.chmod(d, 0o700)
        if owner is not None:
            os.chown(d, owner[0], owner[1])
        out[name] = d
    return out


def lock_stage(root):
    """chmod 0700 every directory and 0600 every file under `root` (root only). Returns the modes to restore,
    or None when not root."""
    if os.getuid() != 0:
        return None
    saved = []
    for dirpath, dirnames, filenames in os.walk(root):
        for name in [""] + filenames:
            p = os.path.join(dirpath, name) if name else dirpath
            try:
                mode = stat.S_IMODE(os.lstat(p).st_mode)
            except OSError:
                continue
            saved.append((p, mode))
            try:
                os.chmod(p, 0o700 if not name else 0o600)
            except OSError:
                pass
    return saved


def unlock_stage(saved):
    for p, mode in saved or []:
        try:
            os.chmod(p, mode)
        except OSError:
            pass


def uid_processes(uid):
    """PIDs of every live process owned by `uid` (Linux /proc)."""
    pids = []
    for name in os.listdir("/proc"):
        if not name.isdigit():
            continue
        try:
            with open("/proc/{}/status".format(name)) as fh:
                for line in fh:
                    if line.startswith("Uid:"):
                        if int(line.split()[1]) == int(uid):
                            pids.append(int(name))
                        break
        except (OSError, ValueError):
            continue
    return pids


def kill_uid_processes(uid, grace_s=5.0):
    """SIGKILL every process of `uid` until none is left (or grace_s elapses). Returns (killed, remaining)."""
    killed = 0
    seen = set()
    deadline = time.time() + grace_s
    while True:
        pids = uid_processes(uid)
        for pid in pids:
            if pid not in seen:
                seen.add(pid)
                killed += 1
            try:
                os.kill(pid, signal.SIGKILL)
            except OSError:
                pass
        if not pids or time.time() > deadline:
            return killed, len(pids)
        time.sleep(0.1)


def snapshot_tree(root, exclude=()):
    """{relpath: (size, mtime_ns, uid)} of every entry under `root` (paths under `exclude` skipped)."""
    snap = {}
    if not os.path.isdir(root):
        return snap
    ex = tuple(os.path.abspath(e) for e in exclude)
    for dirpath, dirnames, filenames in os.walk(root):
        if any(os.path.abspath(dirpath).startswith(e) for e in ex):
            dirnames[:] = []
            continue
        for name in filenames + dirnames:
            p = os.path.join(dirpath, name)
            try:
                st = os.lstat(p)
            except OSError:
                continue
            snap[os.path.relpath(p, root)] = (st.st_size, st.st_mtime_ns, st.st_uid)
    return snap


def tree_changes(before, after, uid=None):
    """(new, modified) relpath lists; with `uid` only entries owned by that uid count."""
    new = sorted(k for k in after if k not in before and (uid is None or after[k][2] == uid))
    modified = sorted(k for k in after if k in before and before[k][:2] != after[k][:2] and (uid is None or after[k][2] == uid))
    return new, modified


def sweep_new_entries(root, before, after, uid, exclude=()):
    """Remove every entry under `root` that is new since `before` and owned by `uid` (any owner when None)."""
    removed = 0
    ex = tuple(os.path.abspath(e) for e in exclude)
    for rel in sorted((k for k in after if k not in before), key=len, reverse=True):
        p = os.path.join(root, rel)
        if any(os.path.abspath(p).startswith(e) for e in ex):
            continue
        try:
            st = os.lstat(p)
        except OSError:
            continue
        if uid is not None and st.st_uid != uid:
            continue
        try:
            if stat.S_ISDIR(st.st_mode) and not os.path.islink(p):
                shutil.rmtree(p, ignore_errors=True)
            else:
                os.remove(p)
            removed += 1
        except OSError:
            pass
    return removed
