"""The graded deployment at the station, in its two modes.

program   a frozen program (``sort.py`` defining ``solve(cell)``) runs on the graded shifts, one after another, each in
          a fresh cell and a fresh process under the station's budgets (``cellkit.wire.serve_episode``: program time
          = the shift's duration x factor + allowance, one silence of at most silence_s, the start window, the CPU
          cap, the after-over caps); the program is started as the runner account, from a read-only copy, with the
          no-network filter (``cellkit.runner``, ``cellkit.nonet``). ``grade_program`` (the verifier's entry point).
live      the program's author drives the same graded shifts itself through the site (``LiveDeployment``, served by
          the site facility, ``commission.py``): each graded shift once, in their order; the world advances only
          inside ``step``; no program-time and no silence budget; a shift ends at its list's end (or its duration),
          at ``finish``, when the live window closes or when the facility stops. A started marker before a shift's
          first tick, a sealed record per shift at its close (the result of record), the shift's command log.

Both modes score a shift exactly as the station always has (``episode.ShiftRecord``: classes, credit, safety,
damage); the deployment's score is ``facing_score`` = the mean of the graded shifts' scores (times the contract gate
in mode program).

    res = grade_program(program_dir, robot_dir, shifts, config, out_dir)         # {"facing_score", "shifts", ...}
    live = LiveDeployment(config, robot_dir, shifts, record_dir, window_open=fn)
    live.start_next(); live.handle("step", {...}); ...; live.facing_score()
"""

from __future__ import annotations

import gzip
import hashlib
import json
import math
import os
import re
import shutil
import sys
import tempfile
import time
import traceback

from .cellkit import runner as _runner_mod

__all__ = ["grade_program", "contract_check", "route_gate", "LiveDeployment", "load_shifts", "facing_score",
           "GraderFault", "ParseLimit", "nonet_selftest", "disk_precheck", "CONTRACT_CHILD", "contract_limits", "program_address_space",
           "program_bounds", "bounds_spec", "FolderWatch", "program_regime", "bounds_selftest", "SHIFT_END_NAMES",
           "shift_end_counts", "table_not_read_shifts",
           "close_unsealed_shift", "unsealed_shift_end", "facility_ended_during", "shift_fault",
           "client_lib_dir", "replay_live_shift", "PUBLIC_METHODS", "RECORD_FORMAT", "atomic_write_json",
           "prebuild_looks", "PlainRecords", "command_chain", "read_commands", "read_command_log",
           "live_facing_score", "LIVE_REQUEST_MAX_BYTES", "WORKS_FAULT_REASONS", "grading_bounds",
           "CELL_FAILURE_RERUNS", "GRADER_DEATH_RERUNS", "NO_SPACE_NEVER_SHORT", "not_clean_shifts", "write_target", "same_file_system",
           "FILAMENT_JOB_THREADS_MAX", "filament_job_threads", "grading_worker_threads"]

HERE = os.path.dirname(os.path.abspath(__file__))
PROGRAM = "sort"
PUBLIC_METHODS = ("describe", "get_state", "step", "get_camera", "finish")
RECORD_FORMAT = "msstation-live-shift/1"
WATCH_ROOTS = ("/tmp", "/var/tmp", "/dev/shm")    # where a program's account can write outside its run folder
OOM_SCORE_ADJ = 1000                              # the program's processes: the kernel's first choice out of memory
CELL_FAILURE_RERUNS = 1      # re-runs of a shift in which the cell failed, over a whole grading
GRADER_DEATH_RERUNS = 2      # re-runs of a shift after its grader worker died, over a whole grading
# The end of a shift in which a write of the grader failed for lack of space while every read of the free space found
# room: a failure of the cell (run again once, ``_cell_failed``); a shift that stands so keeps this end, never the
# program's own ``disk_floor``, and the grading's result marks the deployment not clean (``not_clean_shifts``).
NO_SPACE_NEVER_SHORT = "no_space_never_short"
# The threads of a grading worker that draws with the Filament look. The renderer's job system sizes its pool from the
# host's online processors, not from the process's affinity, and the binding offers no setting: the processors less
# two (the user's thread and the driver's), at most FILAMENT_JOB_THREADS_MAX (Filament's own cap of 32 threads with
# the one it adopts), whatever the host. The rest are fixed or pinned by the package: the engine's loops (3 + the
# rasteriser count), its two service threads, Mesa's two shader-cache threads, two software rasterisers of
# LP_NUM_THREADS threads each (look.pin_render_threads) and at most WORKER_OWN_THREADS of the interpreter's own.
FILAMENT_JOB_THREADS_MAX = 31
FILAMENT_ENGINE_THREADS = 3
FILAMENT_SERVICE_THREADS = 2
MESA_CACHE_THREADS = 2
WORKER_OWN_THREADS = 6
SUMMARY_KEYS = ("shift_score", "credit", "n_W", "n_U", "W_readable", "U_not_readable", "lost", "lost_by",
                "done_reason", "t_end", "ticks", "frames", "safety", "program_time_s", "calls", "step_calls",
                "illegal_calls", "bad_params", "refused_calls", "internal_errors", "internal_errors_live",
                "not_done", "done", "late", "list_done_t", "belt_halts", "spawned", "parcels", "shift", "robot",
                "drive_protection", "opening_table")


def atomic_write_json(path, obj, gz=False):
    """Write JSON atomically (temp file in the same folder, fsync, rename)."""
    d = os.path.dirname(os.path.abspath(path))
    os.makedirs(d, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".tmp-", dir=d)
    try:
        data = json.dumps(obj, sort_keys=True, allow_nan=False).encode("utf-8")
        if gz:
            data = gzip.compress(data, mtime=0)
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def load_shifts(folder):
    """The graded shifts of a set folder: [(name, package)] in their order, from ``seeds.json`` (each package's
    sha256 checked) when it is there, else every ``shifts/*.json`` sorted by name."""
    from .shiftgen import package_sha256
    seeds = os.path.join(folder, "seeds.json")
    out = []
    if os.path.isfile(seeds):
        with open(seeds) as fh:
            sd = json.load(fh)
        rows = sd.get("shifts") or sd.get("packages") or []
        for r in rows:
            rel = r.get("package") or r.get("file")
            p = os.path.join(folder, rel)
            with open(p) as fh:
                pkg = json.load(fh)
            want = r.get("sha256") or r.get("package_sha256")
            if want and package_sha256(pkg) != want:
                raise ValueError("shift package %s does not match its sha256" % rel)
            out.append((os.path.splitext(os.path.basename(rel))[0], pkg))
        if out:
            return out
    sdir = os.path.join(folder, "shifts")
    for fn in sorted(os.listdir(sdir)):
        if fn.endswith(".json"):
            with open(os.path.join(sdir, fn)) as fh:
                out.append((fn[:-5], json.load(fh)))
    return out


ANCHOR_FILE = "anchor.json"


class AnchorError(RuntimeError):
    """The rated set is graded but its anchor is missing or malformed: an error of the task, never a score."""


def load_anchor(path):
    """{"value", "full_at"} of an anchor file (the reference's registered rated score and the share of it that counts
    as full); raises ``AnchorError`` when the file is missing or a number is not finite or out of range."""
    try:
        with open(path, encoding="utf-8") as fh:
            a = json.load(fh, parse_constant=_no_constant)
    except (OSError, ValueError) as e:
        raise AnchorError("the rated set's anchor cannot be read (%s)" % type(e).__name__)
    try:
        value, full_at = float(a["value"]), float(a["full_at"])
    except (KeyError, TypeError, ValueError):
        raise AnchorError("the rated set's anchor has no value / full_at numbers")
    if not (math.isfinite(value) and 0.0 < value <= 1.0 and math.isfinite(full_at) and 0.0 < full_at <= 1.0):
        raise AnchorError("the rated set's anchor holds a value or full_at outside (0, 1]")
    return {"value": value, "full_at": full_at}


def anchored(raw, anchor):
    """The rated set's q: clamp((raw / value) / full_at, 0, 1)."""
    raw = float(raw)
    if not math.isfinite(raw):
        return 0.0
    return float(min(1.0, max(0.0, (raw / anchor["value"]) / anchor["full_at"])))


def facing_score(scores, contract_ok=True):
    """The deployment's score: the contract gate times the mean of the shifts' scores (0 for no shift)."""
    s = [float(x) for x in scores]
    if not s or not contract_ok:
        return 0.0
    return float(sum(s) / len(s))


def client_lib_dir(dst=None):
    """A folder holding the program's client library (``msstation_client``: this package's ``client.py``)."""
    d = dst or tempfile.mkdtemp(prefix="msstation-lib-")
    pk = os.path.join(d, "msstation_client")
    os.makedirs(pk, exist_ok=True)
    shutil.copyfile(os.path.join(HERE, "client.py"), os.path.join(pk, "client.py"))
    with open(os.path.join(pk, "__init__.py"), "w") as fh:
        fh.write('"""The station\'s client library (see client.py)."""\n')
    return d


def prebuild_looks(cfg, packages, cache_dir=None, workers=4, log=None):
    """Every shift's parcel looks made once into a private cache folder (worker processes, ``kitcache.prebuild``);
    the configuration then points the cells at it. Returns the cache folder, or None when the looks are not the
    parcel kit's or the prebuild failed (each cell then makes its own: the same bytes)."""
    from . import kitcache
    look = cfg.setdefault("look", {})
    if (look.get("parcel_visuals") or "kit").split(":")[0] != "kit":
        return None
    try:
        cdir = cache_dir or tempfile.mkdtemp(prefix="msstation-looks-")
        os.makedirs(cdir, exist_ok=True)
        os.chmod(cdir, 0o700)
        kitcache.prebuild(list(packages), cdir, workers=int(workers), log=log)
        look["kit_cache_dir"] = cdir
        return cdir
    except Exception as e:  # noqa: BLE001 - the cells make their looks themselves then
        (log or (lambda s: None))("[looks] not prebuilt (%s: %s)" % (type(e).__name__, e))
        return None


# ------------------------------------------------------------------------------------------------ the contract
CONTRACT_CHILD = os.path.join(HERE, "contract_child.py")


def contract_limits(cfg):
    """The parse child's published limits: {"cpu_s", "address_space_bytes", "wall_guard_s"} (the configuration's
    ``contract_limits``). The wall guard is the grader's own; an end by it is a fault of the grader."""
    from .config import DEFAULTS
    lim = dict(DEFAULTS["contract_limits"])
    lim.update(cfg.get("contract_limits") or {})
    return {"cpu_s": int(lim["cpu_s"]), "address_space_bytes": int(lim["address_space_bytes"]),
            "wall_guard_s": float(lim["wall_guard_s"])}


def grading_bounds(cfg, graded_shifts):
    """How many shift runs a grading of ``graded_shifts`` shifts makes at most: every graded shift once, plus
    ``CELL_FAILURE_RERUNS`` re-runs after a failure of the cell and ``GRADER_DEATH_RERUNS`` re-runs after a death of a
    grader worker, over the whole grading (a second death in one shift, or a death past that number, ends the grading
    as a fault of the grader)."""
    n = int(graded_shifts)
    return {"graded_shifts": n, "cell_failure_reruns": CELL_FAILURE_RERUNS,
            "grader_death_reruns": GRADER_DEATH_RERUNS,
            "shift_runs_at_most": n + CELL_FAILURE_RERUNS + GRADER_DEATH_RERUNS}


def program_bounds(cfg):
    """The program's bounds as a whole (``program_bounds``): processes, file_bytes, open_files, run_folder_bytes,
    run_folder_files, check_every_s, import_cpu_s, import_wall_guard_s, disk_floor_bytes (the free space the grader
    keeps on the run folder's file system)."""
    from .config import DEFAULTS
    b = dict(DEFAULTS["program_bounds"])
    b.update(cfg.get("program_bounds") or {})
    return {"processes": int(b["processes"]), "file_bytes": int(b["file_bytes"]),
            "open_files": int(b["open_files"]),
            "run_folder_bytes": int(b["run_folder_bytes"]), "run_folder_files": int(b["run_folder_files"]),
            "check_every_s": float(b["check_every_s"]),
            "import_cpu_s": int(b["import_cpu_s"]), "import_wall_guard_s": float(b["import_wall_guard_s"]),
            "disk_floor_bytes": int(b["disk_floor_bytes"])}


def disk_precheck(cfg, run_parent=None):
    """The free space the grading needs before its first program: the run folder's printed size plus the disk's
    free-space floor, on the file system that holds the run folders (``run_parent``, else the system's temporary
    folder), read through ``cellkit.bounds.disk_free``. Without it no program is run: ``GraderFault`` naming the three
    numbers. Returns {"free_bytes", "need_bytes"}."""
    from .cellkit import bounds
    b = program_bounds(cfg)
    where = run_parent or tempfile.gettempdir()
    need = int(b["run_folder_bytes"]) + int(b["disk_floor_bytes"])
    try:
        free = int(bounds.disk_free(where))
    except OSError as e:
        raise GraderFault("the free space of the run folders' file system could not be read (%s)" % type(e).__name__)
    if free < need:
        raise GraderFault("the run folders' file system has %d bytes free; the grading needs the run folder's size "
                          "(%d bytes) plus the free-space floor (%d bytes), %d bytes, before its first program"
                          % (free, int(b["run_folder_bytes"]), int(b["disk_floor_bytes"]), need))
    return {"free_bytes": free, "need_bytes": need}


def program_regime(cfg):
    """The graded program's regime as the site states it (``site_status()["program"]``, the rehearsal runner's
    source): the CPU cap as a factor of the shift's program-time budget, the address space per process, the bounds
    as a whole (the run folder's size and files on the timer, the wire's line cap and queue), the import check's CPU
    seconds, the threads per pool and the allocator's arenas of its environment,
    the launcher's interpreter flags."""
    from .cellkit import runner
    b = program_bounds(cfg)
    from .cellkit import wire
    bud = cfg.get("budgets") or {}
    return {"cpu_factor": float(cfg.get("cpu_cap_factor", 4.0)), "address_space_bytes": program_address_space(cfg),
            "processes": b["processes"], "file_bytes": b["file_bytes"], "open_files": b["open_files"],
            "run_folder_bytes": b["run_folder_bytes"],
            "run_folder_files": b["run_folder_files"], "check_every_s": b["check_every_s"],
            "import_cpu_s": b["import_cpu_s"], "disk_floor_bytes": b["disk_floor_bytes"],
            "request_line_bytes": int(bud.get("request_line_bytes", wire.MAX_LINE)),
            "request_queue_lines": int(bud.get("request_queue_lines", wire.QUEUE_LINES)),
            "request_queue_bytes": int(bud.get("request_queue_bytes", wire.QUEUE_BYTES)),
            "oom_score_adj": OOM_SCORE_ADJ, "threads_per_pool": runner.THREADS, "malloc_arenas": runner.MALLOC_ARENAS,
            "python_flags": list(runner.PYTHON_FLAGS)}


def bounds_spec(cfg, run_root, uid=None):
    """The spec of ``cellkit.bounds.bound_argv`` for one program process: the account's processes and threads now
    plus the printed number, the file size limit, the out-of-memory choice and the run folder as the only place it
    writes."""
    from .cellkit import bounds
    b = program_bounds(cfg)
    base = bounds.nproc_now(os.getuid() if uid is None else uid)
    return {"nproc": base + b["processes"], "fsize": b["file_bytes"], "nofile": b["open_files"],
            "oom_score_adj": OOM_SCORE_ADJ,
            "write_root": run_root}


def filament_job_threads(online=None) -> int:
    """The Filament job system's pool on a host with ``online`` processors (os.cpu_count() when None)."""
    n = int(os.cpu_count() if online is None else online)
    return max(1, min(n - 2, FILAMENT_JOB_THREADS_MAX))


def grading_worker_threads(online=None, lp_threads=None) -> int:
    """The most threads a grading worker that draws holds: the job system's pool, the engine's and Mesa's threads
    with ``lp_threads`` rasteriser threads per software renderer (the package's value when None), OpenCV's pool beyond
    the calling thread (``pools.OPENCV_THREADS`` - 1: none, it is pinned to one), the interpreter's own. That is
    min(online - 2, 31) + 13 + 3 x lp_threads: on a host of 48 processors 50 with 2 rasteriser threads and 68 with 8;
    never more than 44 + 3 x lp_threads on any host."""
    from .look import RENDER_THREADS
    from .pools import OPENCV_THREADS
    lp = int(RENDER_THREADS if lp_threads is None else lp_threads)
    return (filament_job_threads(online) + FILAMENT_ENGINE_THREADS + lp + FILAMENT_SERVICE_THREADS
            + MESA_CACHE_THREADS + 2 * lp + (OPENCV_THREADS - 1) + WORKER_OWN_THREADS)


def write_target(exc):
    """The path a failed write named (``OSError.filename``, else ``filename2``, else a ``target`` the writer set on
    the error); None when it named none."""
    for k in ("filename", "filename2", "target"):
        v = getattr(exc, k, None)
        if isinstance(v, bytes):
            v = os.fsdecode(v)
        if isinstance(v, str) and v:
            return v
    return None


def _device_of(path):
    """The device number of the file system that holds ``path`` (or the nearest folder above it that exists)."""
    p = os.path.abspath(path)
    while True:
        try:
            return os.stat(p).st_dev
        except OSError:
            up = os.path.dirname(p)
            if up == p:
                return None
            p = up


def same_file_system(path, other):
    """True when ``path`` (or the nearest folder above it that exists) is on the file system that holds ``other``."""
    a, b = _device_of(path), _device_of(other)
    return a is not None and a == b


class FolderWatch(object):
    """The program's run folder and processes, watched by a thread of the grader every ``check_every_s`` from the
    program's start to its end (the start window, the silences and the cell's own work included; ``start(proc)``,
    ``stop()``). Past the folder's printed size (``run_folder_bytes``) or number of entries (``run_folder_files``:
    files and folders at any depth) it ends the program (``proc.trip``: ``run_folder_limit`` / ``run_folder_files``);
    the folder's size and entries are the files and folders that stand in it by name (``bounds.folder_usage``), and a
    folder below it that the watch cannot read counts as past the size (``run_folder_limit``, ``unreadable``). Nothing
    is read from another process's descriptor table or memory map: what else the program makes the disk hold (a file
    kept open or mapped after its name was removed, a descriptor in a message between two sockets) is the free-space
    watch's. On the same timer it reads the free space of the run folder's file system
    (``cellkit.bounds.disk_free``): below the printed floor (``disk_floor_bytes``) it ends every process of the
    runner account (root regime; else the program's process group) and reads again, for up to ``settle_s``: the
    space came back, so the program held it: the shift ends ``disk_floor``; it did not: the disk is full for a
    reason outside the program, ``works_disk`` holds the text and the grading stops as the grader's fault. It
    keeps the folder's peak size and entry count, its largest file, and the program's processes' largest peak address
    space, most CPU seconds and most tasks: what the grader measured itself, from which ``bounds.name_end`` names the
    bound that ended the program. The program's copy and the client library's copy are left out of the folder's
    count."""

    def __init__(self, cfg, run_root, skip=(), uid=None):
        b = program_bounds(cfg)
        self.root, self.skip = run_root, tuple(skip)
        self.uid = uid                           # the runner account (root regime): its processes are watched too
        self.cap, self.cap_files = b["run_folder_bytes"], b["run_folder_files"]
        self.every = max(0.05, float(b["check_every_s"]))
        self.peak = self.peak_files = self.largest = 0
        self.vm_peak = self.tasks = 0
        self.rss = {"peak": 0}                   # the largest resident peak of a program's process seen
        self.cpu = {"peak": 0.0}                 # the most CPU seconds of one program's process seen
        self.unreadable = False                  # a folder below the run folder the watch could not read
        self.floor = int(b["disk_floor_bytes"])  # the free space the grader keeps on the run folder's file system
        self.settle_s = 10.0                     # how long the watch waits for the space after ending the processes
        self.free_min = None                     # the least free space seen
        self.works_disk = None                   # the disk stayed below its floor with the program's processes ended
        self.cell_disk = None                    # a write of the grader failed while every read found room
        self.checks = 0
        self.tripped = None
        self._proc = None
        self._stop = None
        self._thread = None

    def sample(self):
        """One check: the folder (and the program's processes when started); the trip's reason or None."""
        from .cellkit import bounds
        n, files, largest, unreadable = bounds.folder_usage(self.root, self.skip, cap_bytes=self.cap,
                                                            cap_files=self.cap_files)
        p = self._proc
        if p is not None and getattr(p, "proc", None) is not None and p.proc.poll() is None:
            vm, tasks = bounds.tree_usage(p.proc.pid, rss=self.rss, cpu=self.cpu)
            self.vm_peak, self.tasks = max(self.vm_peak, vm), max(self.tasks, tasks)
        self.peak, self.peak_files = max(self.peak, n), max(self.peak_files, files)
        self.largest = max(self.largest, largest)
        self.unreadable = self.unreadable or bool(unreadable)
        self.checks += 1
        why = ("run_folder_limit" if n > self.cap or unreadable else
               ("run_folder_files" if files > self.cap_files else None))
        if why is None and self.tripped is None:
            why = self._disk(p)
            if why:
                return why
        if why and self.tripped is None:
            self.tripped = why
            if p is not None and hasattr(p, "trip"):
                p.trip(why)
        return why

    def no_space(self, exc=None):
        """A write of the grader failed for lack of space while the program ran (``exc``). It is the program's only
        when the file system the write targeted is the run folder's, was short of space (below the floor) and the
        space came back after the program's processes were ended: the watch's own steps, as at the floor (the trip
        ``disk_floor`` recorded, the program's processes ended, the free space read again for up to ``settle_s``):
        ``disk_floor`` when the space is back above the floor. When it is not back, or when the write targeted another
        file system than the run folder's (``write_target``), the program's processes are ended as well and
        ``works_disk`` holds the text: the grading stops as the works' failure. When the run folder's file system was
        never short (every read of the watch found room), the processes are ended, ``cell_disk`` holds the text and
        the end is ``NO_SPACE_NEVER_SHORT``: a failure of the cell, whose shift is run again like any other
        (``CELL_FAILURE_RERUNS``), never an error of the task (a program that filled the disk and freed it between two
        reads looks the same to the grader); a shift that stands so marks the grading not clean (``not_clean_shifts``)."""
        return self._disk(self._proc, failed_write=exc if exc is not None else True, target=write_target(exc))

    def _disk(self, p, failed_write=None, target=None):
        """The free-space floor: None when the disk holds it (and no write of the grader failed); else the program's
        processes are ended (the trip ``disk_floor`` recorded first, so that the shift ends by it and not as a crash;
        then every process of the runner account in the root regime, else the program's process group) and the space
        read again for up to ``settle_s``: ``disk_floor`` when it came back; when it did not, ``works_disk`` holds the
        text (the caller stops the grading as the grader's fault). A failed write of the grader (``failed_write``;
        ``target``: the path it wrote, None when the error did not name one: then the run folder's file system is
        read) is the works' failure at once when its file system is not the run folder's, and a failure of the cell
        (``cell_disk``; the trip and the shift's end ``NO_SPACE_NEVER_SHORT``, not the program's ``disk_floor``) when
        it was not short (no read of this watch, this one included, below the floor: a read below it has already
        ended the program by the floor, so a write that fails in the meantime is judged with it)."""
        import signal as _signal
        from .cellkit import bounds
        free = int(bounds.disk_free(self.root))
        self.free_min = free if self.free_min is None else min(self.free_min, free)
        if free >= self.floor and failed_write is None:
            return None
        works = cell = None
        if failed_write is not None:
            what = ("a write of the grader failed for lack of space (%s)" % failed_write
                    if isinstance(failed_write, BaseException) else "a write of the grader failed for lack of space")
            if target is not None and not same_file_system(target, self.root):
                works = "%s on a file system other than the run folder's" % what
            elif self.free_min >= self.floor:          # never below the floor in this shift, this read included
                cell = ("%s while its file system was not short of space (%d bytes free, the floor is %d bytes)"
                        % (what, free, self.floor))
        end = NO_SPACE_NEVER_SHORT if (cell is not None and works is None) else "disk_floor"
        self.tripped = end
        if p is not None and hasattr(p, "trip"):
            p.trip(end)
        elif p is not None and getattr(p, "proc", None) is not None:
            try:
                os.killpg(p.proc.pid, _signal.SIGKILL)
            except OSError:
                pass
        if self.uid is not None:
            from .cellkit import lockdown
            lockdown.stop_and_kill_uid(self.uid, grace_s=2.0)
        if works is not None:
            self.works_disk = works
            return "disk_floor"
        if cell is not None:
            self.cell_disk = cell
            return NO_SPACE_NEVER_SHORT
        deadline = time.time() + self.settle_s
        while True:
            free = int(bounds.disk_free(self.root))
            if free >= self.floor:
                return "disk_floor"
            if time.time() >= deadline:
                break
            time.sleep(0.1)
        self.works_disk = ("%sthe run folder's file system stayed below its free-space floor of %d bytes (%d bytes free) "
                           "after the program's processes were ended"
                           % ("a write of the grader failed for lack of space (%s); " % failed_write
                              if isinstance(failed_write, BaseException) else "", self.floor, free))
        return "disk_floor"

    def _run(self):
        while not self._stop.wait(self.every):
            try:
                self.sample()
            except Exception:  # noqa: BLE001 - a folder that vanished at the shift's end
                pass

    def start(self, proc):
        import threading
        self._proc = proc
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
        return self

    def stop(self):
        """Stop the timer and take the folder's last state (what the ended program left)."""
        if self._stop is not None:
            self._stop.set()
            self._thread.join(timeout=30.0)
        try:
            self.sample()
        except Exception:  # noqa: BLE001
            pass

    def seen(self):
        return {"vm_peak": int(self.vm_peak), "tasks": int(self.tasks), "largest_file": int(self.largest),
                "cpu_s": float(self.cpu["peak"])}

    def __call__(self):
        return self.tripped


def program_address_space(cfg):
    """The program's address-space cap in bytes (``budgets.program_address_space_bytes``)."""
    from .config import DEFAULTS
    b = cfg.get("budgets") or {}
    return int(b.get("program_address_space_bytes", DEFAULTS["budgets"]["program_address_space_bytes"]))


# a fault of the grader (``cellkit.runner.GraderFault``): never the program's score; the verifier reports an error of
# the task
GraderFault = _runner_mod.GraderFault


def route_gate(cfg, src):
    """The route gate's problems of a folder (the same code the parser child runs)."""
    from . import contract_child
    return contract_child.route_gate(dict(cfg.get("route_gate") or {}), src)


def _lib_digests(lib_dir):
    allow = set()
    for dp, _, fns in os.walk(lib_dir):
        for fn in fns:
            if fn.endswith(".py"):
                with open(os.path.join(dp, fn), "rb") as fh:
                    allow.add(hashlib.sha256(fh.read()).hexdigest())
    return sorted(allow)


def _parse_result(obj):
    """The parser child's answer, checked: {"ok": bool, "why": str, "uid": int (the account it ran as; optional)}."""
    if not isinstance(obj, dict) or not isinstance(obj.get("ok"), bool) or not isinstance(obj.get("why"), str) \
            or not {"ok", "why"} <= set(obj) <= {"ok", "why", "uid"} \
            or ("uid" in obj and (isinstance(obj["uid"], bool) or not isinstance(obj["uid"], int))):
        raise GraderFault("the contract's parser child gave no valid result")
    return obj["ok"], obj["why"][:600]


def _parse_request(cfg, lib_dir, with_code=True):
    """The parser child's stdin: the request (the route gate's settings, the client library's digests) and, for the
    grader's own separate process (``with_code``), its code (contract_child.py and the network audit); the works'
    parser child runs the package's file through the works' prelude instead."""
    req = {"route_gate": dict(cfg.get("route_gate") or {}), "allow_digests": _lib_digests(lib_dir)}
    if with_code:
        with open(CONTRACT_CHILD, encoding="utf-8") as fh:
            req["child"] = fh.read()
        with open(os.path.join(HERE, "cellkit", "netaudit.py"), encoding="utf-8") as fh:
            req["netaudit"] = fh.read()
    return json.dumps(req).encode("utf-8")


class ParseLimit(Exception):
    """The parse child ended twice by one of its published limits or by its own crash: the program's contract
    failure (``kind``: cpu_s, address_space or crash)."""

    def __init__(self, kind, text):
        self.kind = kind
        super().__init__(text)


def _limit_text(kind, lim):
    if kind == "cpu_s":
        what = "the CPU time limit of %d s" % int(lim["cpu_s"])
    elif kind in ("mem_bytes", "address_space"):
        what = "the address-space limit of %d MiB" % (int(lim["address_space_bytes"]) >> 20)
    elif kind in ("out_bytes", "file_size"):
        what = "its output limit"
    else:
        what = "a crash of the parser"
    return "the program's files could not be checked: the parse ended by %s (twice)" % what


def _local_parse_once(argv, stdin, tmp, env, wall_s, cpu_limit_s=None):
    """One run of the separate parse process: ("ok", stdout), ("cpu_s", None) when it ended by its own CPU limit (its
    signal, or a kill with its CPU time at the limit), ("crash", None) when the parser's own code ended otherwise;
    a process that could not be started, was killed from outside (its CPU time below the limit) or passed the
    wall-clock guard raises ``GraderFault``."""
    import resource
    import subprocess
    r0 = resource.getrusage(resource.RUSAGE_CHILDREN)
    try:
        r = subprocess.run(argv, input=stdin, cwd=tmp, env=env, capture_output=True, timeout=wall_s,
                           start_new_session=True)
    except subprocess.TimeoutExpired:
        raise GraderFault("the contract's parser child passed the grader's wall-clock guard")
    except OSError as e:
        raise GraderFault("the contract's parser child could not be started (%s)" % type(e).__name__)
    r1 = resource.getrusage(resource.RUSAGE_CHILDREN)
    cpu = (r1.ru_utime - r0.ru_utime) + (r1.ru_stime - r0.ru_stime)
    err = (r.stderr or b"").decode("utf-8", "replace")
    if r.returncode == 0:
        return "ok", r.stdout
    if r.returncode in (126, 127) or err.lstrip().startswith(("runuser:", "prlimit:")) or "[nonet]" in err:
        raise GraderFault("the contract's parser child could not be started (exit %d)" % r.returncode)
    if r.returncode in (-24, 128 + 24):                           # SIGXCPU: its own CPU limit
        return "cpu_s", None
    if r.returncode in (-9, 128 + 9):
        if cpu_limit_s is not None and cpu >= 0.9 * float(cpu_limit_s):
            return "cpu_s", None                                  # killed at the hard CPU limit
        raise GraderFault("the contract's parser child was killed from outside (%.1f CPU s)" % cpu)
    return "crash", None


def _local_parse(program_dir, stdin, user=None, nonet=True, limits=None):
    """The parse in a separate limited process when the caller has no parser child of its own: the grader's
    interpreter in isolated mode, the published address-space and CPU limits, the runner account (root only), no
    network. A run that ends by a limit or a crash is run once more; ending so twice raises ``ParseLimit`` (the
    program's contract failure); the wall-clock guard, a start that fails or an unreadable answer raise
    ``GraderFault``."""
    from .cellkit import runner
    from .contract_child import BOOTSTRAP
    lim = limits or contract_limits({})
    argv = [sys.executable, "-I", "-B", "-c", BOOTSTRAP, program_dir]
    if nonet:
        from .cellkit.nonet import nonet_argv
        argv = nonet_argv(argv)
    argv = runner.prlimit_argv(cpu_s=lim["cpu_s"], as_bytes=lim["address_space_bytes"]) + argv   # never without them
    if user and os.getuid() == 0:
        argv = runner.runuser_argv(user) + argv                                 # never root instead
    tmp = tempfile.mkdtemp(prefix="msstation-parse-")
    try:
        if user and os.getuid() == 0:
            import pwd
            pw = pwd.getpwnam(user)
            os.chown(tmp, pw.pw_uid, pw.pw_gid)
        env = runner.child_env(tmp, tmp, tmp, tmp, threads=1)
        ends = []
        for _ in range(2):
            kind, out = _local_parse_once(argv, stdin, tmp, env, lim["wall_guard_s"], lim["cpu_s"])
            if kind == "ok":
                try:
                    return json.loads(out.decode("utf-8").strip().splitlines()[-1], parse_constant=_no_constant)
                except (ValueError, IndexError):
                    raise GraderFault("the contract's parser child gave no valid result")
            ends.append(kind)
        raise ParseLimit(ends[-1], _limit_text(ends[-1], lim))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _no_constant(name):
    raise ValueError("%s is not a JSON number" % name)


def contract_check(cfg, program_dir, lib_dir, user=None, nonet=True, parse_child=None, log=None, run_parent=None):
    """(ok, why) of a frozen program, checked where it will run.

    1. The prepared run folder (``cellkit.runner.prepare_run_dir``, the same layout as an episode's: the program's
       copy and the client library's copy readable by the runner account, its own home and tmp).
    2. The parse (``contract_child.py``: sort.py and solve, the route gate, every .py parses, the static network
       audit) in a parser child: ``parse_child(argv, stdin) -> result`` when the caller has one (the works' verifier
       context: ``{in}`` is the parser account's copy of the frozen hand-in; ``result.json_stdout()`` or a dict),
       else a separate limited process on the prepared copy (the runner account when root, no network). How the
       child ended decides who pays: a child ended twice by one of its published limits (``contract_limits``) or by
       its own crash is the program's contract failure, named; one that could not be started, was ended by the
       wall-clock guard or whose answer the loader refuses is a fault of the grader (``GraderFault``). The works'
       child says which (``outcome`` "ok", "limit" or "works"; the second run is the works').
    3. The import check: ``sort`` imported from the prepared copy, as the runner account, under the same filters and
       bounds as an episode (``runner.wrap_limits``: its CPU-second limit ``program_bounds.import_cpu_s``, the
       program's address-space cap, account switch, no-network filter, the bounds as a whole, its run folder watched
       on the timer as a shift's), in the run folder. An end by the CPU limit is the program's contract failure. The
       wall-clock guard ends a check that has not ended: it is run once more, and a second end by it is the program's
       contract failure whatever its processes used (the import has no wire and no network: nothing of the grader's
       is there for it to wait on).
    ``run_parent``: the folder the run folder is made in (the verifier's folder prepared for the runner account)."""
    import subprocess
    from . import contract_child
    from .cellkit import runner
    log = log or (lambda s: None)
    stdin = _parse_request(cfg, lib_dir, with_code=parse_child is None)
    owner = None
    if user and os.getuid() == 0:
        import pwd
        pw = pwd.getpwnam(user)
        owner = (pw.pw_uid, pw.pw_gid)
    run_root = tempfile.mkdtemp(prefix="msstation-import-", dir=run_parent)
    try:
        dirs = runner.prepare_run_dir(run_root, program_dir, {"msstation_client": os.path.join(lib_dir,
                                                                                               "msstation_client")},
                                      owner=owner)
        lim = contract_limits(cfg)
        if parse_child is not None:
            res = parse_child([None, "-I", "-B", CONTRACT_CHILD, "{in}"], stdin)    # the gate's declared entry
            if not isinstance(res, dict):
                outcome = getattr(res, "outcome", None)
                if outcome == "limit":
                    why = _limit_text(str(getattr(res, "limit", None) or "crash"), lim)
                    log("[contract] %s" % why)
                    return False, why
                if outcome == "works" or not getattr(res, "ok", False):
                    raise GraderFault("the contract's parser child failed: %s" % (
                        getattr(res, "works_reason", None) or getattr(res, "error", None) or "no result"))
                try:
                    res = res.json_stdout(max_bytes=65536, max_depth=4)
                except Exception as e:  # noqa: BLE001 - the works' loader refused the child's output
                    raise GraderFault("the contract's parser child gave no valid result (%s)" % type(e).__name__)
        else:
            try:
                res = _local_parse(dirs["program"], stdin, user=user, nonet=nonet, limits=lim)
            except ParseLimit as e:
                log("[contract] %s" % e)
                return False, str(e)
        ok, why = _parse_result(res)
        if not ok:
            return False, why
        code = ("import sys, importlib; sys.path.insert(0, sys.argv[1]); sys.path.insert(0, sys.argv[2]); "
                "m = importlib.import_module('%s'); assert callable(m.solve)" % PROGRAM)
        pb = program_bounds(cfg)
        uid = owner[0] if owner else None
        for run in (1, 2):
            argv = runner.wrap_limits([sys.executable] + runner.PYTHON_FLAGS + ["-c", code, dirs["lib"],
                                                                                 dirs["program"]],
                                      cpu_s=pb["import_cpu_s"], user=user, nonet=nonet,
                                      as_bytes=program_address_space(cfg),
                                      bounds=bounds_spec(cfg, run_root, uid))
            env = runner.child_env(dirs["home"], dirs["tmp"], dirs["lib"], dirs["lib"])
            watch = FolderWatch(cfg, run_root, skip=(dirs["program"], dirs["lib"]), uid=uid)
            rc, err, cpu, guarded = _run_import(argv, dirs["program"], env, pb["import_wall_guard_s"], watch=watch)
            if owner is not None:
                from .cellkit import lockdown
                lockdown.stop_and_kill_uid(owner[0], grace_s=8.0)
            if watch.works_disk:
                raise GraderFault(watch.works_disk)
            if watch.tripped:
                from .cellkit import bounds as _bounds
                return False, "importing %s.py ended by %s" % (PROGRAM, _bounds.BOUND_NAMES[
                    _bounds.TRIP_BOUNDS[watch.tripped]])
            if not guarded:
                break
            log("[contract] the import check passed the grader's wall-clock guard (run %d, %.1f CPU s)" % (run, cpu))
            if run == 2:
                return False, ("importing %s.py did not end within %d s (twice)"
                               % (PROGRAM, int(pb["import_wall_guard_s"])))
        if rc in (-24, -9, 128 + 24, 128 + 9) and cpu >= 0.9 * pb["import_cpu_s"]:
            return False, "importing %s.py ended by its CPU time limit of %d s" % (PROGRAM, pb["import_cpu_s"])
        if rc != 0:
            return False, "importing %s.py failed: %s" % (PROGRAM, (err.strip().splitlines() or ["?"])[-1][:300])
        return True, "ok"
    finally:
        if owner is not None:
            from .cellkit import lockdown
            lockdown.stop_and_kill_uid(owner[0], grace_s=8.0)
        _remove_run_folder(run_root)


class _ImportProc(object):
    """The import check's process as the run folder's watcher sees it (``proc``, ``trip``)."""

    def __init__(self, p):
        self.proc, self.tripped = p, None

    def trip(self, reason):
        import signal as _signal
        if self.tripped is None:
            self.tripped = reason
        try:
            os.killpg(self.proc.pid, _signal.SIGKILL)
        except OSError:
            pass


def _run_import(argv, cwd, env, wall_s, watch=None):
    """(returncode, stderr text, CPU seconds of the process tree, ended by the wall guard) of the import check; on
    the guard its whole process group is killed. ``watch``: a ``FolderWatch`` of its run folder, run on its timer
    while the check runs (a trip kills the check's process group)."""
    import resource
    import signal as _signal
    import subprocess
    r0 = resource.getrusage(resource.RUSAGE_CHILDREN)
    fd, err_path = tempfile.mkstemp(prefix="import-stderr-", suffix=".log", dir=os.path.dirname(cwd))
    guarded = False
    try:
        with os.fdopen(fd, "wb") as errf:          # its error stream: a file of its run folder (watched), never memory
            p = subprocess.Popen(argv, cwd=cwd, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                 stderr=errf, start_new_session=True)
        if watch is not None:
            watch.start(_ImportProc(p))
        try:
            p.wait(timeout=wall_s)
        except subprocess.TimeoutExpired:
            guarded = True
            try:
                os.killpg(p.pid, _signal.SIGKILL)
            except OSError:
                pass
            p.wait()
        finally:
            if watch is not None:
                watch.stop()
        err = _tail(err_path, 4000).encode("utf-8")
    finally:
        try:
            os.remove(err_path)
        except OSError:
            pass
    r1 = resource.getrusage(resource.RUSAGE_CHILDREN)
    cpu = (r1.ru_utime - r0.ru_utime) + (r1.ru_stime - r0.ru_stime)
    return p.returncode, (err or b"").decode("utf-8", "replace")[-4000:], cpu, guarded


def bounds_selftest(cfg, user=None, run_parent=None):
    """The program's bounds' self-test, as a program would run (the runner account when root): a trivial program
    started through ``cellkit.bounds`` with this grading's spec must run and see its limits set; a failure is a fault
    of the grader (``GraderFault``), never the program's zero. Returns {"nproc", "fsize", "oom", "confined"}."""
    import subprocess
    from .cellkit import bounds, runner
    root = tempfile.mkdtemp(prefix="msstation-bounds-", dir=run_parent)
    try:
        os.chmod(root, 0o755)
        uid = None
        if user and os.getuid() == 0:
            import pwd
            pw = pwd.getpwnam(user)
            uid = pw.pw_uid
            os.chown(root, pw.pw_uid, pw.pw_gid)
        probe = ("import resource, json, os\n"
                 "n = resource.getrlimit(resource.RLIMIT_NPROC)[0]; f = resource.getrlimit(resource.RLIMIT_FSIZE)[0]\n"
                 "o = resource.getrlimit(resource.RLIMIT_NOFILE)[0]\n"
                 "print(json.dumps({'nproc': n, 'fsize': f, 'nofile': o, 'uid': os.getuid(),\n"
                 "                  'oom': open('/proc/self/oom_score_adj').read().strip()}))\n")
        spec = bounds_spec(cfg, root, uid)
        argv = runner.wrap_limits([sys.executable, "-I", "-B", "-c", probe], user=user, bounds=spec)
        try:
            r = subprocess.run(argv, capture_output=True, text=True, timeout=120, cwd=root,
                               env=runner.child_env(root, root, root, root, threads=1))
        except (OSError, subprocess.TimeoutExpired) as e:
            raise GraderFault("the program's bounds' self-test did not run: %s" % type(e).__name__)
        if r.returncode != 0:
            raise GraderFault("the program's bounds' self-test failed (exit %d): %s"
                              % (r.returncode, (r.stderr or "").strip()[-300:]))
        try:
            got = json.loads(r.stdout.strip().splitlines()[-1])
        except (ValueError, IndexError):
            raise GraderFault("the program's bounds' self-test gave no answer")
        if (got["nproc"] != spec["nproc"] or got["fsize"] != spec["fsize"] or got["oom"] != str(OOM_SCORE_ADJ)
                or (spec.get("nofile") is not None and not 0 < got["nofile"] <= spec["nofile"])):
            raise GraderFault("the program's bounds were not set as asked: %s" % json.dumps(got)[:200])
        got["confined"] = bounds.landlock_abi() >= 1
        return got
    finally:
        shutil.rmtree(root, ignore_errors=True)


def nonet_selftest(user=None, report=None, run_parent=None):
    """The program's filter's self-test, as a program would run (the runner account when root) in a run folder of its
    own made where the program's run folders are made (``run_parent``; the system's temporary folder when None), owned
    by the runner account and removed afterwards: the probe runs there and makes its temporary file there, its home
    and temporary folder are that folder. Raises ``GraderFault`` when the filter does not install, an inet socket is
    not denied, a System V segment, queue or semaphore set can be made or fallocate is not refused. ``report``: a dict
    that gets the refusals the self-test saw (``refused``)."""
    from .cellkit import nonet, runner
    kw = {} if report is None else {"report": report}
    root = tempfile.mkdtemp(prefix="msstation-nonet-", dir=run_parent)
    try:
        os.chmod(root, 0o755)
        if user and os.getuid() == 0:
            import pwd
            pw = pwd.getpwnam(user)
            os.chown(root, pw.pw_uid, pw.pw_gid)
        ok, detail = nonet.selftest(wrap=lambda argv: runner.wrap_limits(argv, user=user), env=runner.child_env(
            root, root, root, root, threads=1), run_dir=root, **kw)
    finally:
        shutil.rmtree(root, ignore_errors=True)
    if not ok:
        raise GraderFault(detail)
    return detail


# ------------------------------------------------------------------------------------------------ mode program
def _new_server(cfg, robot_dir, package, log, render=True, look=None, visuals=None, privileged=False,
                reference_dir=None):
    from .server import ParcelCellServer
    srv = ParcelCellServer(config=cfg, robot=robot_dir, mode="hidden", log=log, render=render, look=look,
                           visuals=visuals, privileged=bool(privileged),
                           reference_dir=reference_dir if privileged else None)
    srv.reset(package)
    return srv


def _summary_of(srv, reason=None):
    if not srv.done:
        srv._end(reason or "finished")
    s = srv.finalize()
    out = {k: s.get(k) for k in SUMMARY_KEYS if k in s}
    out["end_reason"] = reason or s.get("done_reason")
    return out


def run_program_shift(cfg, robot_dir, package, program_dir, lib_dir, log_path, user=None, nonet=True, render=True,
                      look=None, visuals=None, log=None, privileged=False, reference_dir=None, run_parent=None):
    """One graded shift of a program: a fresh cell, the program on the wire under the shift's budgets and the bounds
    as a whole (``program_bounds``: the account's processes, a file's size, the run folder's size checked between
    requests, the out-of-memory choice, writes confined to the run folder where the kernel offers it), the cell's
    record (the per-shift summary; ``program_bound`` names the bound that ended the program, if one did).
    ``privileged``: the reference's cell (its calls, its own time cap added). ``run_parent``: where the run folder is
    made (the verifier's folder for the runner account; the system's temporary folder when None)."""
    from .cellkit import runner, wire
    log = log or (lambda s: None)
    srv = _new_server(cfg, robot_dir, package, log, render=render, look=look, visuals=visuals,
                      privileged=privileged, reference_dir=reference_dir)
    b = srv.cfg["budgets"]
    program_cap = float(srv.program_budget_s)
    if privileged:
        program_cap += float(srv.privileged_budget_s)
    cpu_s = float(cfg.get("cpu_cap_factor", 4.0)) * program_cap
    silence_s = float(b.get("silence_s", 20.0))
    start_s = float(b.get("start_s", wire.START_S))
    after_over = {"steps": int(b.get("after_over_steps", 50)), "requests": int(b.get("after_over_requests", 200)),
                  "seconds": float(b.get("after_over_s", 60.0))}
    max_line = int(b.get("request_line_bytes", wire.MAX_LINE))
    run_root = tempfile.mkdtemp(prefix="msstation-run-", dir=run_parent)
    t0 = time.time()
    proc = None
    reason = None
    owner = uid = None
    before = None
    trace = {"runner_processes_killed": 0, "runner_processes_left": 0, "stray_files_removed": 0,
             "program_bound": None, "program_exit": None, "run_folder_peak_bytes": 0}
    watch = None
    if user and os.getuid() == 0:                # the runner account (root only): its home and tmp, its processes
        import pwd
        pw = pwd.getpwnam(user)
        owner, uid = (pw.pw_uid, pw.pw_gid), pw.pw_uid
        before = {r: runner.snapshot_tree(r, (run_root,)) for r in WATCH_ROOTS}
    try:
        dirs = runner.prepare_run_dir(run_root, program_dir, {"msstation_client": os.path.join(lib_dir,
                                                                                               "msstation_client")},
                                      owner=owner)
        argv = runner.launcher_argv(sys.executable, dirs["lib"], dirs["program"], PROGRAM)
        env = runner.child_env(dirs["home"], dirs["tmp"], dirs["lib"], dirs["lib"])
        err_path = os.path.join(run_root, "stderr.log")          # the program's error stream: in its run folder
        watch = FolderWatch(cfg, run_root, skip=(dirs["program"], dirs["lib"]), uid=uid)
        proc = wire.AgentProcess(argv, cwd=dirs["program"], user=user, env=env, cpu_s=cpu_s,
                                 stderr_path=err_path, nonet=nonet, max_line=max_line,
                                 as_bytes=program_address_space(srv.cfg),
                                 bounds=bounds_spec(cfg, run_root, uid),
                                 queue_lines=int(b.get("request_queue_lines", wire.QUEUE_LINES)),
                                 queue_bytes=int(b.get("request_queue_bytes", wire.QUEUE_BYTES)))
        watch.start(proc)
        srv.on_no_space = watch.no_space         # a write of the cell that fails for lack of space: the watch's steps
        try:
            reason = wire.serve_episode(srv, proc, program_cap, silence_s, log=log, start_s=start_s,
                                        after_over=after_over, check=watch)
        except OSError as exc:                   # a write of the grader's own loop that failed for lack of space
            from .server import no_space
            if not no_space(exc):
                raise
            reason = watch.no_space(exc)
            srv._end(reason)
    finally:
        if proc is not None:
            proc.terminate()
            trace["program_exit"] = proc.proc.poll()
        if watch is not None:
            watch.stop()
            tail = _tail(os.path.join(run_root, "stderr.log"))
            if log_path and log_path != os.devnull:
                try:
                    with open(log_path, "ab") as fh:
                        fh.write(tail.encode("utf-8", "replace"))
                except OSError:
                    pass
            from .cellkit import bounds as _bounds
            pb = program_bounds(cfg)
            trace["program_bound"] = _bounds.name_end(
                trace["program_exit"], tripped=getattr(proc, "tripped", None) or reason,
                seen=watch.seen() if watch is not None else None,
                limits={"address_space": program_address_space(srv.cfg), "processes": pb["processes"],
                        "file_bytes": pb["file_bytes"], "cpu_s": cpu_s})
            trace["wire_queued_peak_bytes"] = int(getattr(proc, "queued_peak", 0))
        if watch is not None:
            trace["run_folder_peak_bytes"] = int(watch.peak)
            trace["run_folder_peak_files"] = int(watch.peak_files)
            trace["run_folder_unreadable"] = bool(watch.unreadable)
            trace["disk_free_min_bytes"] = None if watch.free_min is None else int(watch.free_min)
            if watch.cell_disk:
                trace["cell_disk"] = str(watch.cell_disk)
            trace["program_peak_cpu_s"] = round(float(watch.cpu["peak"]), 3)
            trace["program_peak_address_space"] = int(watch.vm_peak)
            trace["program_peak_tasks"] = int(watch.tasks)
            trace["program_peak_rss_bytes"] = int(watch.rss["peak"])
        if uid is not None:
            from .cellkit import lockdown
            killed, left = lockdown.stop_and_kill_uid(uid, grace_s=8.0)
            trace["runner_processes_killed"], trace["runner_processes_left"] = int(killed), int(left)
            for r in WATCH_ROOTS:                # what the program wrote outside its run folder: counted, removed
                after = runner.snapshot_tree(r, (run_root,))
                new, modified = runner.tree_changes(before[r], after, uid)
                trace["stray_files_removed"] += len(new) + len(modified)
                runner.sweep_new_entries(r, before[r], after, uid, (run_root,))
        _remove_run_folder(run_root)
        if run_parent:                       # the folder made for this grading's runs holds nothing between shifts
            trace["stray_files_removed"] += _clear_folder(run_parent)
    if watch is not None and watch.works_disk:
        srv.close()
        raise GraderFault(watch.works_disk)
    s = _summary_of(srv, reason)
    s.update(trace)
    s["episode_wall_s"] = round(time.time() - t0, 3)
    s["program_cap_s"] = program_cap
    srv.close()
    return s


def _remove_run_folder(path):
    """Remove a run folder after its program (also folders the program left without rights for its own account)."""
    from .cellkit import bounds as _bounds
    _bounds.remove_tree(path)


def _clear_folder(folder):
    """Remove every entry of ``folder`` (the run folders' parent: nothing a program wrote there reaches the next
    shift, whether the kernel confined its writes or not). Returns the number of entries removed."""
    n = 0
    try:
        names = os.listdir(folder)
    except OSError:
        return 0
    for name in names:
        p = os.path.join(folder, name)
        try:
            if os.path.isdir(p) and not os.path.islink(p):
                shutil.rmtree(p, ignore_errors=True)
            else:
                os.remove(p)
            n += 1
        except OSError:
            pass
    return n


def _tail(path, n=16384):
    """The last ``n`` bytes of a file as text ('' when it cannot be read)."""
    try:
        with open(path, "rb") as fh:
            fh.seek(0, 2)
            fh.seek(max(0, fh.tell() - n))
            return fh.read().decode("utf-8", "replace")
    except OSError:
        return ""


def _cell_failed(s):
    out = []
    if s.get("done_reason") == "reference_wall_guard" or s.get("end_reason") == "reference_wall_guard":
        out.append("reference_wall_guard")
    if int(s.get("internal_errors_live") or 0) > 0:
        out.append("internal_error")
    if s.get("done_reason") == "physics_fault" or s.get("end_reason") == "physics_fault":
        out.append("physics_fault")
    if int(((s.get("frames") or {}).get("frames_lost")) or 0) > 0:
        out.append("render_failure")
    if s.get("cell_disk"):
        out.append(NO_SPACE_NEVER_SHORT)
    return out


def not_clean_shifts(result):
    """The names of the graded shifts that met an end no sequence of the program's own actions can be told apart from
    a failure of the host (``NO_SPACE_NEVER_SHORT``), whether the shift stands with it or was run again after it (its
    ``retried_after`` names it, whatever its second run met): the deployment is then not clean (marked so in the
    deployment's record and result); never an error of the task."""
    return [s.get("name") for s in (result or {}).get("shifts") or []
            if s.get("cell_disk") or s.get("end_reason") == NO_SPACE_NEVER_SHORT
            or NO_SPACE_NEVER_SHORT in (s.get("retried_after") or [])]


# Every end that a graded shift's ``end_reason`` can take, in the program form (``_summary_of``: the wire's end, else
# the cell's own) and in the live form (the sealed records and the shifts closed by ``unsealed_shift_end``): the
# station's own names, a closed list. gate 07 counts the graded shifts per name (``shift_end_counts``); an end outside
# the list counts as ``other`` (no metric's name carries a text from elsewhere), and in the live form a graded shift
# that was never started counts as ``not_started``.
SHIFT_END_NAMES = (
    "shift_end", "finished", "physics_fault", "drive_protection", "internal_error", "reference_wall_guard",
    "program_time", "stalled", "crashed", "protocol", "wire_flood", "run_folder_limit", "run_folder_files",
    "disk_floor", NO_SPACE_NEVER_SHORT, "window_closed", "session_end", "facility_closed", "facility_restart",
    "works_fault_charged", "not_started", "other")
SHIFT_END_PREFIX = "shift_end_"


def shift_end_counts(ends, not_started=0, log=None):
    """{"shift_end_<name>": count} over the graded shifts' end names ``ends``, one entry per name of SHIFT_END_NAMES
    (0.0 when no shift ended so); an end outside the list counts as ``other`` and is logged; ``not_started``: graded
    shifts never started (the live form). The counts add up to len(ends) + not_started."""
    out = {SHIFT_END_PREFIX + n: 0.0 for n in SHIFT_END_NAMES}
    for e in ends:
        name = e if isinstance(e, str) and e in SHIFT_END_NAMES and e not in ("other", "not_started") else None
        if name is None:
            name = "other"
            if log is not None:
                log("[gate07] a graded shift's end is not one of the station's end names: counted as other (%r)"
                    % (str(e)[:40],))
        out[SHIFT_END_PREFIX + name] += 1.0
    out[SHIFT_END_PREFIX + "not_started"] += float(int(not_started))
    return out


def table_not_read_shifts(summaries):
    """The graded shifts whose cell could not read the opening table (a drive module tripped in both tries of the
    reading: the unit's own protection, every such shift ended at its first tick as ``drive_protection``)."""
    return [s for s in summaries if ((s or {}).get("opening_table") or {}).get("read") is False]


WORKER_BOOT = ("import json, sys\n"
               "sys.path[:0] = [p for p in json.load(open(sys.argv[2]))['sys_path'] if p not in sys.path]\n"
               "sys.path.insert(0, sys.argv[1])\n"
               "from msstation.deploy import _worker_exit, _worker_main\n"
               "_worker_exit(_worker_main(sys.argv[2], sys.argv[3]))\n")


def renderer_down():
    """The process's Filament renderer taken down in its own thread (``filament_engine.stop_process_renderer``), when
    this process started one; None when it did not (the module never imported: nothing to take down)."""
    fe = sys.modules.get(__package__ + ".filament_engine")
    if fe is None:
        return None
    try:
        return fe.stop_process_renderer()
    except Exception as e:  # noqa: BLE001 - reported in the shift's record, the exit decides by exit_is_safe
        return {"error": "%s: %s" % (type(e).__name__, e)}


def exit_is_safe():
    """True when the interpreter's exit frees nothing of the renderer (``filament_engine.exit_is_safe``)."""
    fe = sys.modules.get(__package__ + ".filament_engine")
    return True if fe is None else bool(fe.exit_is_safe())


def _worker_main(req_path, res_path):
    """The grader's worker process: one graded shift (``run_program_shift``) from the request file, then the
    renderer taken down in its own thread (``renderer_down``: the shift's record names how), then the summary written
    to the result file."""
    from .cellkit import bounds
    exempt = bounds.grader_oom_exempt()                   # the grader's worker and its cell: never the kernel's choice
    with open(req_path) as fh:
        req = json.load(fh)
    try:
        s = run_program_shift(*req["args"], log=lambda t: sys.stderr.write(str(t)[:2000] + "\n"), **req["kwargs"])
    except GraderFault as e:                              # the grading stops: a fault of the grader, never a death
        renderer_down()
        atomic_write_json(res_path, {"grader_fault": str(e)[:2000]})
        return 0
    s["renderer_teardown"] = renderer_down()
    s["grader_oom_exempt"] = bool(exempt)
    s["grader_worker_peak_rss_bytes"] = _own_peak_rss()
    atomic_write_json(res_path, s)
    return 0


def _worker_exit(code):
    """The worker's end once its result is written: the interpreter's own exit when nothing of the renderer is left
    for it to free (``exit_is_safe``); else, as a second line, an immediate exit with the same status (the standard
    streams flushed first): a renderer whose teardown did not free its context in its own thread, or whose thread did
    not stop, is held referenced by ``filament_engine`` (nothing of it is freed in this thread), so that an object of
    the renderer freed late cannot end the worker after its result."""
    for f in (sys.stdout, sys.stderr):
        try:
            f.flush()
        except (AttributeError, OSError, ValueError):
            pass
    if exit_is_safe():
        sys.exit(code)
    try:
        sys.stderr.write("grader worker: the renderer's teardown did not end cleanly in its own thread (the renderer "
                         "is held): immediate exit\n")
        sys.stderr.flush()
    except (AttributeError, OSError, ValueError):
        pass
    os._exit(int(code))


_PATHISH = re.compile(r"(?<![\w.~-])(?:/[^\s/'\"():,;]+)+/?|~/[^\s'\"():,;]*")


def error_tail(text, n=600, lines=8):
    """The last ``lines`` lines (at most ``n`` characters) of a process's error output, every file path in them
    replaced by ``<path>``."""
    rows = [r.rstrip() for r in (text or "").splitlines() if r.strip()]
    tail = " | ".join(_PATHISH.sub("<path>", r) for r in rows[-int(lines):])
    return tail[-int(n):]


def _own_peak_rss():
    """This process's peak resident memory in bytes (VmHWM), 0 when unknown."""
    try:
        with open("/proc/self/status") as fh:
            for ln in fh:
                if ln.startswith("VmHWM:"):
                    return int(ln.split()[1]) * 1024
    except (OSError, ValueError, IndexError):
        pass
    return 0


def _shift_in_worker(args, kwargs, log, on_worker=None, work_dir=None):
    """One graded shift in a grader worker process of its own (a fresh interpreter: the cell is built there): (summary,
    None), or (None, why) when the worker died or ended without its result (a fault of the grader, never the
    program's). ``on_worker(pid)`` is told the worker's process id. The request and result files live in a folder of
    the grader's own (below ``work_dir`` when given), removed afterwards."""
    import signal as _signal
    import subprocess
    tmp = tempfile.mkdtemp(prefix="msstation-worker-", dir=work_dir)
    os.chmod(tmp, 0o700)
    try:
        req_path, res_path = os.path.join(tmp, "request.json"), os.path.join(tmp, "result.json")
        atomic_write_json(req_path, {"args": list(args), "kwargs": kwargs,
                                     "sys_path": [p for p in sys.path if isinstance(p, str) and p]})
        proc = subprocess.Popen([sys.executable, "-I", "-B", "-c", WORKER_BOOT, os.path.dirname(HERE), req_path,
                                 res_path], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                                cwd=tmp)
        if on_worker is not None:
            on_worker(proc.pid)
        _, err = proc.communicate()
        tail = err.decode("utf-8", "replace")[-1500:] if err else ""
        if proc.returncode == 0:
            try:
                with open(res_path) as fh:
                    return json.load(fh, parse_constant=_no_constant), None
            except (OSError, ValueError):
                return None, "the grader's worker left no result"
        said = error_tail(tail)
        if proc.returncode < 0:
            try:
                name = _signal.Signals(-proc.returncode).name
            except ValueError:
                name = str(-proc.returncode)
            return None, "the grader's worker died (signal %s)%s" % (name, (": " + said) if said else "")
        if tail:
            log("[grade] worker: %s" % tail)
        return None, "the grader's worker ended with %d%s" % (proc.returncode, (": " + said) if said else "")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _jsonable_args(args, kw):
    try:
        json.dumps([list(args), kw], allow_nan=False)
        return True
    except (TypeError, ValueError):
        return False


def _after_worker_death(user):
    """What a dead worker leaves: every process of the runner account stopped (root only)."""
    if user and os.getuid() == 0:
        import pwd
        from .cellkit import lockdown
        lockdown.stop_and_kill_uid(pwd.getpwnam(user).pw_uid, grace_s=8.0)


def grade_program(program_dir, robot_dir, shifts, cfg, out_dir=None, user=None, nonet=True, render=True, look=None,
                  visuals=None, log=None, lib_dir=None, contract=True, look_workers=4, privileged=False,
                  reference_dir=None, parse_child=None, isolate=True, on_worker=None, work_dir=None, run_parent=None):
    """Grade a frozen program on the graded shifts: the no-network filter's self-test (once, before the first
    program process), the contract (``contract_check``), then every shift in a fresh cell (a grader worker process of
    its own when ``isolate``: a fresh interpreter, ``on_worker(pid)`` is told its process id) with the program in a
    fresh process.

    Re-runs: a shift in which the cell failed (an internal error, a physics fault, a lost frame, a write of the grader
    that failed for lack of space while every read of the free space found room) is run once more (at
    most ``CELL_FAILURE_RERUNS`` per grading); a shift whose grader worker died is run once more from a fresh cell (at
    most ``GRADER_DEATH_RERUNS`` such re-runs per grading), and a second death of that shift's workers (counted over
    the shift's first run and its re-run after a failure of the cell), or a death past that number, raises
    ``GraderFault`` (an error of the task); a death's reason carries the tail of the worker's error
    output (``error_tail``: file paths replaced). The program runs under its address-space cap
    (``budgets.program_address_space_bytes``): a program that allocates past it ends by itself (its shift ends as the
    program's end, ``crashed``), never the grader. ``work_dir``: where the grader keeps its own folders (the parcels'
    looks of the graded shifts, the workers' request files; a system temporary folder when None); every folder it
    makes is removed when the grading ends. Returns {"facing_score", "contract_ok", "contract_why", "shift_scores",
    "shifts": [summary, ...], "reruns", "grader_deaths", "grader_death_reasons" (when one died), "nonet_selftest",
    "not_clean_shifts" (``not_clean_shifts``: the shifts that stand as ``NO_SPACE_NEVER_SHORT``)}."""
    from .config import load_config
    cfg = load_config(cfg)
    log = log or (lambda s: None)
    own_lib = lib_dir is None
    lib = lib_dir or client_lib_dir()
    out = {"contract_ok": True, "contract_why": "ok", "shift_scores": [], "shifts": [], "reruns": 0,
           "grader_deaths": 0, "nonet_selftest": None, "bounds_selftest": None}
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)
    looks_dir = None
    try:
        out["disk_precheck"] = disk_precheck(cfg, run_parent=run_parent)
        if nonet:
            rep = {}
            out["nonet_selftest"] = nonet_selftest(user=user, report=rep, run_parent=run_parent)
            out["nonet_refusals"] = list(rep.get("refused") or [])
        out["bounds_selftest"] = bounds_selftest(cfg, user=user, run_parent=run_parent)
        if contract:
            ok, why = contract_check(cfg, program_dir, lib, user=user, nonet=nonet, parse_child=parse_child, log=log,
                                     run_parent=run_parent)
            out["contract_ok"], out["contract_why"] = ok, why
            if not ok:
                out["facing_score"] = 0.0
                return out
        if render and visuals is None:
            looks_dir = tempfile.mkdtemp(prefix="msstation-looks-", dir=work_dir)
            os.chmod(looks_dir, 0o700)
            prebuild_looks(cfg, [p for _n, p in shifts], cache_dir=looks_dir, workers=look_workers, log=log)

        def one(package, lp, here):
            """One run of a graded shift; ``here``: [the deaths of this shift's workers so far], counted over the
            shift's first run and its re-run after a failure of the cell."""
            args = (cfg, robot_dir, package, program_dir, lib, lp)
            kw = dict(user=user, nonet=nonet, render=render, look=look, visuals=visuals, privileged=privileged,
                      reference_dir=reference_dir, run_parent=run_parent)
            if not isolate or not _jsonable_args(args, kw):
                return run_program_shift(*args, log=log, **kw)
            while True:
                s, why = _shift_in_worker(args, kw, log, on_worker=on_worker, work_dir=work_dir)
                if s is not None and s.get("grader_fault"):
                    raise GraderFault(str(s["grader_fault"]))
                if s is not None:
                    return s
                _after_worker_death(user)
                out["grader_deaths"] += 1
                out.setdefault("grader_death_reasons", []).append(why)
                here[0] += 1
                log("[grade] %s" % why)
                if here[0] >= 2:
                    raise GraderFault("a process of the grader died twice in one graded shift (%s)" % why)
                if out["grader_deaths"] > GRADER_DEATH_RERUNS:
                    raise GraderFault("a process of the grader died %d times in one grading (at most %d re-runs "
                                      "after a death; %s)" % (out["grader_deaths"], GRADER_DEATH_RERUNS, why))

        for i, (name, package) in enumerate(shifts):
            tag = "ep%02d" % (i + 1)
            lp = os.path.join(out_dir, tag + ".log") if out_dir else os.devnull
            here = [0]                                  # this shift's worker deaths, over its first run and re-run
            s = one(package, lp, here)
            if here[0]:
                s["rerun_after_grader_death"] = True
            why = _cell_failed(s)
            if why and out["reruns"] < CELL_FAILURE_RERUNS:
                out["reruns"] += 1
                deaths = here[0]
                s = one(package, lp, here)
                s["retried_after"] = why
                if here[0] > deaths:
                    s["rerun_after_grader_death"] = True
            if "reference_wall_guard" in _cell_failed(s):
                raise GraderFault("shift %s: the privileged reference passed its wall-clock guard" % name)
            sc = float(s["shift_score"])
            if not (math.isfinite(sc) and 0.0 <= sc <= 1.0):
                raise RuntimeError("shift %s: score %r is not in [0, 1]" % (name, sc))
            s["name"] = name
            out["shifts"].append(s)
            out["shift_scores"].append(sc)
            if out_dir:
                atomic_write_json(os.path.join(out_dir, "%s.json" % tag), s)
        out["facing_score"] = facing_score(out["shift_scores"], out["contract_ok"])
        out["not_clean_shifts"] = not_clean_shifts(out)
        return out
    finally:
        if own_lib:
            shutil.rmtree(lib, ignore_errors=True)
        if looks_dir:                                   # the graded shifts' looks: removed with the grading
            shutil.rmtree(looks_dir, ignore_errors=True)


# ------------------------------------------------------------------------------------------------ mode live
def _canon(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False)


CHAIN_SEED = hashlib.sha256(b"msstation-live/1").hexdigest()
WORLD_METHODS = ("step", "finish", "reference_run")
LIVE_REQUEST_MAX_BYTES = 65536                   # a live request's canonical JSON (a step of 14 joints: about 1.5 kB)
WORKS_FAULT_REASONS = ("facility_restart", "facility_closed", "reference_wall_guard")


def command_chain(commands):
    """The commands digest of a live shift: a hash chain over the canonical lines of its world-changing requests."""
    h = CHAIN_SEED
    for line in commands:
        h = hashlib.sha256((h + _canon(line)).encode()).hexdigest()
    return h


class PlainRecords(object):
    """Where a live deployment keeps its records outside the works: plain JSON files under a folder (the works' facility
    context seals them instead: ``seal_write`` / ``seal_read`` under the record folder)."""

    def __init__(self, root):
        self.root = root

    def write(self, rel, obj):
        atomic_write_json(os.path.join(self.root, rel), obj)

    def read(self, rel):
        p = os.path.join(self.root, rel)
        if not os.path.isfile(p):
            return None
        with open(p) as fh:
            return json.load(fh)


class LiveDeployment(object):
    """The graded shifts served once each, in their order, to a program driving them live.

    ``start_next()`` opens the next graded shift (refused while one is open, after the last one, or when the window
    is closed); ``handle(method, params)`` serves the cell's public calls on the open shift; the shift closes at its
    end (the cell's: its list settled or its duration), at ``finish``, when the window closes (checked at every
    request; the shift is then ended as ``window_closed``) or when the facility stops (``close``).

    Records (``records``: ``write(rel, obj)`` / ``read(rel)``, sealed in the works; ``rel`` = ``prefix`` +
    ``shift_NN...``): before a shift's first tick its started marker ``shift_NN.started.json``; at its close its
    record ``shift_NN.json`` (the result of record: the shift's summary, the end reason, the commands digest). Every
    request that changes the world is appended to ``record_dir/shift_NN.commands.jsonl`` while the shift is open and
    kept as ``record_dir/shift_NN.commands.json.gz`` at its close (the verifier's replay).

    A started shift is never served again: a deployment created over a record folder with a started shift that has no
    record (the facility stopped without closing it) closes that shift first, as it stood: its commands replayed,
    its record marked ``works_fault``.

    window_open: a callable returning True while the live window is open (None: always open)."""

    def __init__(self, cfg, robot_dir, shifts, record_dir, window_open=None, render=True, look=None, visuals=None,
                 log=None, records=None, prefix="", privileged=False, reference_dir=None, set_name="line",
                 charged_count=None, restart_fault=None, clock=None):
        from .config import load_config
        self.cfg = load_config(cfg)
        # the works' restart context of this facility process: the last fault they counted ({"code", "outcome"
        # ("void" | "charged" | "closed"), "stage", "attempt", "seq", "t_session_s"}) or None; and the session clock
        # (``clock()`` -> t_session_s), kept in every shift's started marker, so that a fault is matched to the shift
        # that was open when it happened
        self.restart_fault = restart_fault if isinstance(restart_fault, dict) else None
        self.clock = clock
        # the works' count of the deployment's faults charged after its free retries (None: the works report none):
        # kept in a shift's started marker, so that a facility started over the shift can tell a charged fault
        # (the shift counts as it stood) from a void one
        self.charged_count = charged_count
        self.robot_dir = robot_dir
        self.shifts = list(shifts)
        self.record_dir = record_dir
        self.window_open = window_open or (lambda: True)
        self.render, self.look, self.visuals = render, look, visuals
        self.log = log or (lambda s: None)
        self.records_store = records or PlainRecords(record_dir)
        self.prefix = prefix
        self.privileged, self.reference_dir, self.set_name = bool(privileged), reference_dir, set_name
        os.makedirs(record_dir, exist_ok=True)
        self.server = None
        self.current = None
        self._cmds = None
        self._refused = {}
        self._log_fh = None
        self.closed_window = False
        self.next_idx = 0
        self.recovered = []
        for i in range(len(self.shifts)):
            started = self._read("shift_%02d.started.json" % (i + 1))
            rec = self._read("shift_%02d.json" % (i + 1))
            if started is None and rec is None:
                break
            if rec is None:
                self._recover(i, started)
            self.next_idx = i + 1

    # ---- records
    def _read(self, name):
        return self.records_store.read(self.prefix + name)

    def _write(self, name, obj):
        self.records_store.write(self.prefix + name, obj)

    def _cmd_path(self, i, gz=False):
        return os.path.join(self.record_dir, "shift_%02d.commands.%s" % (i + 1, "json.gz" if gz else "jsonl"))

    # ---- state
    def status(self):
        return {"shifts": len(self.shifts), "done": len(self.done_indices()),
                "open": None if self.current is None else self.current + 1,
                "next": None if self.next_idx >= len(self.shifts) else self.next_idx + 1,
                "window_open": bool(self.window_open()) and not self.closed_window,
                "finished": self.finished}

    @property
    def finished(self):
        return self.next_idx >= len(self.shifts) and self.current is None

    def done_indices(self):
        return [i for i in range(len(self.shifts)) if self._read("shift_%02d.json" % (i + 1)) is not None]

    def records(self):
        out = []
        for i in range(len(self.shifts)):
            r = self._read("shift_%02d.json" % (i + 1))
            if r is not None:
                out.append(r)
        return out

    def facing_score(self):
        """The mean score over the graded shifts that a fault of the works did not void (a shift never started
        scores 0; a shift cut by the window's end counts as it stood)."""
        return live_facing_score(self.records(), len(self.shifts))

    def works_fault_shifts(self):
        return sum(1 for r in self.records() if r.get("works_fault"))

    # ---- shifts
    def start_next(self, attempt=None):
        """Open the next graded shift; ``attempt``: the works' attempt the run is charged on (kept in the started
        marker: the record that a later reader matches against the works' ledger)."""
        if self.current is not None:
            return {"error": "shift_open", "detail": "graded shift %d is open" % (self.current + 1)}
        if not self.window_open() or self.closed_window:
            self.closed_window = True
            return {"error": "window_closed", "detail": "the live window is closed"}
        if self.next_idx >= len(self.shifts):
            return {"error": "no_shift_left", "detail": "every graded shift has been served"}
        i = self.next_idx
        name, package = self.shifts[i]
        srv = _new_server(self.cfg, self.robot_dir, package, self.log, render=self.render, look=self.look,
                          visuals=self.visuals, privileged=self.privileged, reference_dir=self.reference_dir)
        self._write("shift_%02d.started.json" % (i + 1),
                    {"format": RECORD_FORMAT + "+started", "i": i, "name": name, "set": self.set_name,
                     "shift_sha256": srv.shift_sha256, "robot_sha256": srv.robot_sha256(),
                     "privileged": self.privileged, "attempt": attempt,
                     "charged_before": self._charged_now(), "t_session_s": self._clock_now(),
                     "t_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())})
        self.server = srv
        self.current = i
        self.next_idx = i + 1
        self._cmds = []
        self._refused = {}
        self._log_fh = open(self._cmd_path(i), "w", encoding="utf-8")
        self._t_open = time.time()
        d = srv.describe()
        return {"ok": True, "shift": i + 1, "of": len(self.shifts), "describe": d}

    def handle(self, method, params):
        if self.current is None:
            return {"error": "no_shift_open", "detail": "no graded shift is open (graded_start)"}
        if not self.window_open():
            self.closed_window = True
            self._close("window_closed")
            return {"error": "window_closed", "detail": "the live window closed: the shift was ended"}
        if method not in PUBLIC_METHODS and not (self.privileged and method in ("get_state_privileged",
                                                                                "reference_run")):
            self.server.illegal_calls += 1
            return {"error": "forbidden"}
        params = params if isinstance(params, dict) else {}
        if method in WORLD_METHODS:
            line = {"m": method, "p": params}
            try:
                text = _canon(line)
            except (TypeError, ValueError):
                return self._refuse("bad_params", {"error": "bad_params",
                                                   "detail": "the request holds a value that is not plain JSON"})
            if len(text) > LIVE_REQUEST_MAX_BYTES:
                return self._refuse("too_large", {"error": "request_too_large",
                                                  "detail": "a request holds at most %d bytes" % LIVE_REQUEST_MAX_BYTES})
            err = self.server.accepts(method, params)
            if err is not None:                          # refused by the cell: nothing runs, nothing is logged
                self.server.handle(method, params)       # the cell counts it as it always does
                return self._refuse(str(err.get("error")), err)
            self._cmds.append(json.loads(text))
            self._log_fh.write(text + "\n")
            self._log_fh.flush()
            os.fsync(self._log_fh.fileno())
        res = self.server.handle(method, params)
        if self.server.done:
            self._close(self.server.done_reason or "shift_end")
        return res

    def _refuse(self, kind, answer):
        self._refused[kind] = self._refused.get(kind, 0) + 1
        return answer

    def _finish_record(self, i, srv, reason, cmds, works_fault=False, wall_s=0.0, refused=None, unsealed=False,
                       charged=False):
        s = _summary_of(srv, reason)
        atomic_write_json(self._cmd_path(i, gz=True), {"format": RECORD_FORMAT + "+commands", "i": i,
                                                       "commands": cmds}, gz=True)
        with open(self._cmd_path(i, gz=True), "rb") as fh:
            file_sha = hashlib.sha256(fh.read()).hexdigest()
        rec = {"format": RECORD_FORMAT, "i": i, "name": self.shifts[i][0], "set": self.set_name,
               "end_reason": reason, "works_fault": bool(works_fault),
               "shift_sha256": srv.shift_sha256, "robot_sha256": srv.robot_sha256(),
               "commands_sha256": command_chain(cmds), "commands_file_sha256": file_sha, "n_commands": len(cmds),
               "refused_requests": {str(k): int(v) for k, v in sorted((refused or {}).items())},
               "privileged": self.privileged, "wall_s": round(float(wall_s), 3), "summary": s}
        if unsealed:
            rec["closed_after_restart"] = True
        if charged:
            rec["works_fault_charged"] = True
        self._write("shift_%02d.json" % (i + 1), rec)
        try:
            os.unlink(self._cmd_path(i))
        except OSError:
            pass
        return rec

    def _close(self, reason, works_fault=False):
        srv, i = self.server, self.current
        if srv is None:
            return
        works_fault = bool(works_fault) or reason in WORKS_FAULT_REASONS
        try:
            if self._log_fh is not None:
                self._log_fh.close()
            self._finish_record(i, srv, reason, self._cmds or [], works_fault=works_fault,
                                wall_s=time.time() - self._t_open, refused=self._refused)
        except Exception:  # noqa: BLE001 - finalize does not raise by design; a failure is the station's
            self.log("[live] shift %d could not be recorded\n%s" % (i + 1, traceback.format_exc()))
            raise
        finally:
            srv.close()
            self.server = None
            self.current = None
            self._cmds = None
            self._log_fh = None

    def _charged_now(self):
        if self.charged_count is None:
            return None
        try:
            return int(self.charged_count())
        except Exception:  # noqa: BLE001 - the works' status is unreadable: no count kept
            return None

    def _clock_now(self):
        if self.clock is None:
            return None
        try:
            t = self.clock()
        except Exception:  # noqa: BLE001 - the works' status is unreadable: no clock kept
            return None
        return float(t) if isinstance(t, (int, float)) and not isinstance(t, bool) else None

    def _charged_since(self, started):
        """Whether the works charged the fault that ended the shift: the works' own answer when this process's
        restart context names a fault of the deployment at or after the shift's start (its outcome), else their
        count of charged faults above the marker's."""
        f = self.restart_fault
        if f is not None and f.get("stage") in (7, None) and f.get("outcome") in ("void", "charged", "closed"):
            t0, tf = (started or {}).get("t_session_s"), f.get("t_session_s")
            if not (isinstance(t0, (int, float)) and isinstance(tf, (int, float))) or float(tf) >= float(t0):
                return f.get("outcome") == "charged"
        before = (started or {}).get("charged_before")
        now = self._charged_now()
        return isinstance(before, int) and now is not None and now > before

    def _recover(self, i, started):
        """Close a started shift that has no record: the facility was restarted while it was open (this deployment is
        made by the new facility). By the one rule for such a shift (``replay_unsealed``) its logged commands run
        again on a fresh cell and it is sealed as it stood: void (``works_fault``, left out) when the works voided the
        fault, counted (``works_fault_charged``) when the works charged it after the stage's free retries."""
        cmds = read_command_log(self._cmd_path(i))
        name, package = self.shifts[i]
        charged = self._charged_since(started)
        srv, reason, works_fault = replay_unsealed(self.cfg, self.robot_dir, package, cmds, facility_ended=True,
                                                   privileged=self.privileged, reference_dir=self.reference_dir,
                                                   log=self.log, charged=charged)
        try:
            self._finish_record(i, srv, reason, cmds, works_fault=works_fault, unsealed=True, charged=charged)
        finally:
            srv.close()
        self.recovered.append(i)
        self.log("[live] graded shift %d closed after a restart as it stood (%d commands)" % (i + 1, len(cmds)))

    def close(self, reason="session_end", works_fault=False):
        """End an open shift (the session or the facility ends). ``works_fault``: the shift is ended by the works
        (the facility stopped while the window was open): sealed with works_fault, left out of the score."""
        if self.current is not None:
            self._close(reason, works_fault=works_fault)


def unsealed_shift_end(facility_ended, charged=False):
    """How a started graded shift without a sealed record ends: (end_reason, works_fault). ONE rule for the site
    facility (a facility started over such a shift), ``recompute`` and ``score_deployment``: the shift is void (a
    fault of the works, left out of the score) only when the works' record shows that the facility died or was
    restarted while it was open and the works made that fault void; when the works charged the fault (after the
    stage's free retries) it counts as it stood (``works_fault_charged``), and so does a shift the session's end cut
    (``session_end``), at its last accepted command."""
    if facility_ended and charged:
        return "works_fault_charged", False
    return ("facility_restart", True) if facility_ended else ("session_end", False)


def replay_unsealed(cfg, robot_dir, package, commands, facility_ended, privileged=False, reference_dir=None,
                    log=None, charged=False):
    """A started shift without a sealed record, as it stood: its logged commands run again on a fresh cell (the world
    advances only inside step), ended by ``unsealed_shift_end``. Returns (server, end_reason, works_fault); the
    caller seals or summarises the server and closes it."""
    from .config import load_config
    reason, works_fault = unsealed_shift_end(facility_ended, charged)
    srv = _new_server(load_config(cfg), robot_dir, package, log, render=False, privileged=privileged,
                      reference_dir=reference_dir)
    try:
        for c in commands:
            srv.handle(c["m"], c["p"])
            if srv.done:
                break
    except BaseException:
        srv.close()
        raise
    if srv.done and srv.done_reason and not charged:
        reason = srv.done_reason
    return srv, reason, works_fault


def close_unsealed_shift(cfg, robot_dir, package, commands, facility_ended, privileged=False, reference_dir=None,
                         charged=False):
    """The verifier's record of a started shift without a sealed one: {"summary", "end_reason", "works_fault",
    "unsealed": True} by ``replay_unsealed``."""
    srv, reason, works_fault = replay_unsealed(cfg, robot_dir, package, commands, facility_ended,
                                               privileged=privileged, reference_dir=reference_dir, charged=charged)
    try:
        s = _summary_of(srv, reason)
    finally:
        srv.close()
    out = {"summary": s, "end_reason": reason, "works_fault": bool(works_fault), "unsealed": True}
    if charged:
        out["works_fault_charged"] = True
    return out


FACILITY_END_FAULTS = ("facility_died", "facility_internal", "worker_restart", "service_ended", "works_fault_closed",
                       "facility_unavailable")


def facility_ended_during(events, started):
    """Whether the works' record shows that the site facility ended while the started shift was open (``shift_fault``
    says how)."""
    return shift_fault(events, started) is not None


def shift_fault(events, started):
    """None, "void" or "charged": whether the works' record (the deployment stage's ledger lines, ``events``) shows
    that the site facility died, was restarted or was stopped while THIS started shift was open. The shift's own
    lines are those after the line that charged its attempt (``started["attempt"]``; the last charge when the marker
    names none) AND at or after the shift's own start on the session clock (``started["t_session_s"]``, when the
    marker has it): an earlier shift's fault on the same attempt is never this shift's. The first of them that is a
    fault line of that attempt (void, or charged after the free retries), a start of the facility's process or the
    facility's end decides."""
    a = started.get("attempt") if isinstance(started, dict) else None
    t0 = started.get("t_session_s") if isinstance(started, dict) else None
    t0 = float(t0) if isinstance(t0, (int, float)) and not isinstance(t0, bool) else None
    charge_seq = None
    for e in events or ():
        if e.get("event") == "facility_start" and e.get("attempt") is not None:
            if a is None or e.get("attempt") == a:
                charge_seq = e.get("seq")
    if charge_seq is None:
        return None
    for e in events or ():
        seq = e.get("seq")
        if not isinstance(seq, int) or seq <= charge_seq:
            continue
        te = e.get("t_session_s")
        if t0 is not None and isinstance(te, (int, float)) and float(te) < t0:
            continue
        ev, d = e.get("event"), e.get("detail") or {}
        if ev == "fault":
            att = e.get("attempt") if e.get("attempt") is not None else d.get("attempt")
            if a is None or att == a or att is None:
                return "charged" if d.get("charged") is True else "void"
        if ev in ("facility_start", "facility_end") and e.get("attempt") is None:
            return "void"
    return None


def live_facing_score(records, n_shifts):
    """The live deployment's score: the mean over the graded shifts whose record a fault of the works did not void
    (``works_fault``); a shift without a record scores 0."""
    recs = {int(r["i"]): r for r in records}
    kept = [float(recs[i]["summary"]["shift_score"]) if i in recs else 0.0
            for i in range(int(n_shifts)) if not (i in recs and recs[i].get("works_fault"))]
    return facing_score(kept)


def read_command_log(path):
    """The complete lines of a shift's running command log ([] when there is none)."""
    out = []
    if not os.path.isfile(path):
        return out
    with open(path, "rb") as fh:
        data = fh.read()
    for raw in data.split(b"\n"):
        if not raw.strip():
            continue
        try:
            out.append(json.loads(raw.decode("utf-8")))
        except ValueError:
            break                                   # an unterminated last line was never served
    return out


def read_commands(record_dir, i, record=None):
    """(commands, ok): the closed shift's command log and whether it matches its record's digests."""
    p = os.path.join(record_dir, "shift_%02d.commands.json.gz" % (i + 1))
    with open(p, "rb") as fh:
        raw = fh.read()
    cmds = json.loads(gzip.decompress(raw).decode("utf-8"))["commands"]
    ok = True
    if record is not None:
        ok = (hashlib.sha256(raw).hexdigest() == record.get("commands_file_sha256")
              and command_chain(cmds) == record.get("commands_sha256"))
    return cmds, ok


def replay_live_shift(cfg, robot_dir, package, commands, end_reason, privileged=False, reference_dir=None):
    """Run a live shift again from its command log (the world advances only inside step: the same commands give the
    same world) and return its summary: the verifier's re-computation of a live record."""
    from .config import load_config
    cfg = load_config(cfg)
    srv = _new_server(cfg, robot_dir, package, None, render=False, privileged=privileged,
                      reference_dir=reference_dir)
    for c in commands:
        srv.handle(c["m"], c["p"])
        if srv.done:
            break
    s = _summary_of(srv, srv.done_reason if srv.done else end_reason)
    srv.close()
    return s
