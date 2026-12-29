"""The supervisor: root (the real regime), never reads hidden data, never accepts a connection.

It binds the listening sockets (works.sock and one per facility, 0666), forks the worker and restarts it, and serves
the worker's requests on a socketpair, one at a time. It is a child subreaper (orphans of its children are reparented
to it and reaped) and raises its own soft limit of open files to the hard limit. Requests:

  freeze   {stage_key, attempt, replace, required, budget_left, kept_digests}  the stage's hand-in folder (a fixed
           source) into the gate-side copy <snap_work>/handin/<stage_key>/<attempt>/ (a fixed target, owned by the
           parser account: the service account cannot read it), the agent's regular files only (module freeze); the
           files the stage requires are checked; the archive snapshots/<digest>.tar is written into the record (root's
           in the real regime) unless it would pass the stage's budget
  restore  {stage_key, attempt, digest}  the gate-side copy again from its archive
  drop     {stage_key, attempt, digest, archive}  remove a gate-side copy (and its archive, when the record no longer
           keeps it)
  deliver  {stage_key, box}  the files the worker staged in outbox/<box>/ into the agent's works/<stage_key>/, written
           by forked processes that run as the agent's account with no other descriptor of the supervisor's (one per
           batch of DELIVERY_BATCH files, so a delivery never needs more open files than that), each waited for with a
           wall limit (a link the agent planted can only lead where the agent can write anyway)
  child    {stage_key, attempt, argv, timeout_s, mem_bytes, cpu_s} + stdin  a confined parser (module childrun) in a
           job folder holding a copy of the gate-side copy; the regular files it writes to out/ come back to
           <snap_work>/results/<stage_key>/<job>/ (the service account's, outside the record)
  home     create the agent's hand-in folders (one per stage) and its delivery folder as the agent's account; the
           two roots are 0700 (the service's account never reads the agent's live folders)

In the development regime the same requests are served without changing accounts (reported in the ledger's first
event as skipped steps).
"""

import os
import shutil
import signal
import socket
import stat
import sys
import time
import traceback

from . import chan, childrun, freeze, harden, numeric
from .store import Log

__all__ = ["run_supervisor", "Ids", "handin_root", "results_root", "cache_root", "practice_cache_root", "NOTE_NAME",
           "write_end_note"]


class Ids(object):
    """uid / gid of the three accounts (all the current one in the development regime)."""

    def __init__(self, service, agent, child):
        self.service, self.agent, self.child = service, agent, child


def _tree_files(root, owner_uid, max_files, max_bytes):
    """[relpath] of the regular files under `root` owned by owner_uid (no link followed; each file opened and checked
    once, then closed); ValueError beyond the caps."""
    out, total = [], 0

    def walk(dfd, rel, depth):
        nonlocal total
        if depth > 8:
            return
        with os.scandir(dfd) as it:
            names = sorted(e.name for e in it)
        for name in names:
            st = os.stat(name, dir_fd=dfd, follow_symlinks=False)
            if owner_uid is not None and st.st_uid != owner_uid:
                continue
            r = name if not rel else rel + "/" + name
            if stat.S_ISDIR(st.st_mode):
                cfd = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC, dir_fd=dfd)
                try:
                    walk(cfd, r, depth + 1)
                finally:
                    os.close(cfd)
            elif stat.S_ISREG(st.st_mode):
                total += st.st_size
                if len(out) >= max_files or total > max_bytes:
                    raise ValueError("the delivery is too large")
                out.append(r)

    top = freeze.open_dir_nofollow(root)
    try:
        walk(top, "", 0)
    finally:
        os.close(top)
    return out


def _open_rel(root, rel, owner_uid):
    """A descriptor of root/rel, a regular file of owner_uid, opened without following any link."""
    parts = rel.split("/")
    d = freeze.open_dir_nofollow(root)
    try:
        for x in parts[:-1]:
            nd = os.open(x, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC, dir_fd=d)
            os.close(d)
            d = nd
        fd = os.open(parts[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC, dir_fd=d)
    finally:
        os.close(d)
    fst = os.fstat(fd)
    if not stat.S_ISREG(fst.st_mode) or (owner_uid is not None and fst.st_uid != owner_uid):
        os.close(fd)
        raise ValueError("%s is not a regular file of the service" % rel)
    return fd


DELIVERY_BATCH = 256                                   # files a delivery writer holds open at once


def _close_other_fds(keep):
    """Close every descriptor above 2 that is not in `keep` (the delivery writer holds nothing else of the
    supervisor's: no listener, no channel, no log)."""
    try:
        fds = [int(x) for x in os.listdir("/proc/self/fd")]
    except OSError:
        fds = list(range(3, 1024))
    for fd in fds:
        if fd > 2 and fd not in keep:
            try:
                os.close(fd)
            except OSError:
                pass


def _write_as(uid, gid, fn, keep=(), timeout_s=600.0):
    """Run fn() in a forked process as uid:gid (None: unchanged), with every descriptor but `keep` closed; waited for
    at most `timeout_s` (then killed). Its exit status (0 = success; -9 when it was killed at the limit)."""
    pid = os.fork()
    if pid == 0:
        code = 1
        try:
            _close_other_fds(set(keep))
            try:
                harden._prctl(harden.PR_SET_DUMPABLE, 0)
            except OSError:
                pass
            if uid is not None:
                os.setgroups([])
                os.setgid(gid)
                os.setuid(uid)
            os.umask(0o022)
            fn()
            code = 0
        except BaseException:  # noqa: BLE001
            code = 1
        finally:
            os._exit(code)
    deadline = time.monotonic() + float(timeout_s)
    step = 0.002
    while True:
        try:
            done, status = os.waitpid(pid, os.WNOHANG)
        except ChildProcessError:
            return -1
        if done:
            return os.waitstatus_to_exitcode(status)
        if time.monotonic() > deadline:
            try:
                os.kill(pid, signal.SIGKILL)          # the supervisor's own forked writer
            except ProcessLookupError:
                pass
            os.waitpid(pid, 0)
            return -9
        time.sleep(step)
        step = min(0.05, step * 2)


def _mkdirs_at(base_fd, parts, mode):
    """An O_DIRECTORY fd for base/parts..., creating missing levels; no link is followed."""
    fd = os.dup(base_fd)
    for p in parts:
        try:
            os.mkdir(p, mode, dir_fd=fd)
        except FileExistsError:
            pass
        nfd = os.open(p, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC, dir_fd=fd)
        os.close(fd)
        fd = nfd
    return fd


def _chown_tree(root, ids):
    """Every folder and regular file under `root` (no link followed) to ids (uid, gid)."""
    os.lchown(root, ids[0], ids[1])
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        for n in dirnames + filenames:
            os.lchown(os.path.join(dirpath, n), ids[0], ids[1])


def handin_root(paths):
    """The folder of the gate-side copies of frozen hand-ins (one per stage and attempt; the parser account's)."""
    return os.path.join(paths["snap_work"], "handin")


def results_root(paths):
    """The folder of the parser children's result files (the service account's)."""
    return os.path.join(paths["snap_work"], "results")


class SupervisorOps(object):
    def __init__(self, cfg, ids, real, log):
        self.cfg, self.ids, self.real, self.log = cfg, ids, real, log
        self.paths = cfg["paths"]
        self.keys = {s["key"] for s in cfg["table"]}
        self.jobs = 0
        self.child_pgid = None                         # the process group of the parser child running now
        self.chan = None                               # the worker's channel being served
        self.worker_pid = None
        self.notify_fd = None                          # the starter's pipe until the first worker reports its start
        self.boot_failed = None

    def _note_child(self, pgid):
        self.child_pgid = pgid

    def kill_child(self):
        """End the parser child running now (the service stops): its group, then (real regime) its account."""
        pg = self.child_pgid
        if isinstance(pg, int) and pg > 1:
            try:
                os.killpg(pg, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                pass

    def _svc_ids(self):
        return (self.ids.service[0], self.ids.service[1]) if self.real else None

    def _child_ids(self):
        return (self.ids.child[0], self.ids.child[1]) if self.real else None

    def _copy_path(self, key, attempt):
        return os.path.join(handin_root(self.paths), key, str(int(attempt)))

    def _key_dir(self, key):
        p = os.path.join(handin_root(self.paths), key)
        if not os.path.isdir(p):
            os.mkdir(p, 0o711)
            os.chmod(p, 0o711)
        return p

    def _archive(self, digest):
        return os.path.join(self.paths["state_dir"], "snapshots", "%s.tar" % digest)

    @staticmethod
    def _attempt_ok(key, keys, attempt):
        return key in keys and isinstance(attempt, int) and not isinstance(attempt, bool) and 1 <= attempt <= 100000

    def home(self, hdr):
        keys = sorted(self.keys)
        handin, works = self.paths["handin"], self.paths["works"]
        uid, gid = self.ids.agent if self.real else (None, None)

        def make():
            for root in (handin, works):
                parent = freeze.open_dir_nofollow(os.path.dirname(root))
                try:
                    fd = _mkdirs_at(parent, [os.path.basename(root)], 0o700)
                    try:
                        os.fchmod(fd, 0o700)           # the agent's own: the service's account reads neither
                        if root == handin:
                            for k in keys:
                                os.close(_mkdirs_at(fd, [k], 0o755))
                    finally:
                        os.close(fd)
                finally:
                    os.close(parent)

        code = _write_as(uid, gid, make, timeout_s=float(self.cfg["delivery_timeout_s"]))
        return {"status": "ok" if code == 0 else "error"}, None

    def freeze(self, hdr):
        """The hand-in into its gate-side copy (the parser account's), its required files checked, and its archive in
        the record (root's in the real regime), under the stage's budget."""
        key, attempt = hdr.get("stage_key"), hdr.get("attempt")
        if not self._attempt_ok(key, self.keys, attempt):
            return {"status": "error", "code": "error", "detail": "unknown stage or attempt"}, None
        parent = self._key_dir(key)
        try:
            res = freeze.snapshot(os.path.join(self.paths["handin"], key), parent, str(attempt),
                                  caps=self.cfg["freeze_caps"], owner_uid=self.ids.agent[0],
                                  dst_ids=self._child_ids(), replace=bool(hdr.get("replace")))
        except freeze.FreezeError as exc:
            return {"status": "error", "code": exc.code, "detail": exc.detail}, None
        copy = os.path.join(parent, str(attempt))
        missing = []
        for rel in hdr.get("required") or []:
            parts = [x for x in str(rel).split("/") if x]
            try:
                d = freeze.open_dir_nofollow(copy)
                try:
                    for x in parts[:-1]:
                        nd = os.open(x, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC, dir_fd=d)
                        os.close(d)
                        d = nd
                    st = os.stat(parts[-1], dir_fd=d, follow_symlinks=False)
                    if not stat.S_ISREG(st.st_mode):
                        missing.append(rel)
                finally:
                    os.close(d)
            except (OSError, ValueError, IndexError):
                missing.append(rel)
        if missing:
            shutil.rmtree(copy, ignore_errors=True)
            return {"status": "error", "code": "incomplete", "detail": "missing: " + ", ".join(missing)[:400],
                    "missing": missing[:64]}, None
        arch = self._archive(res["sha256"])
        os.makedirs(os.path.dirname(arch), mode=0o700, exist_ok=True)
        new = not os.path.isfile(arch)
        if new:
            tmp = arch + ".new"
            freeze.pack(copy, tmp)
            size = os.path.getsize(tmp)
            left = hdr.get("budget_left")
            if left is not None and res["sha256"] not in (hdr.get("kept_digests") or []) and size > int(left):
                os.unlink(tmp)
                shutil.rmtree(copy, ignore_errors=True)
                return {"status": "error", "code": "budget", "detail": "%d bytes over the stage's %d left"
                        % (size, int(left))}, None
            os.chmod(tmp, 0o600)
            os.replace(tmp, arch)
        res["archive_bytes"] = int(os.path.getsize(arch))
        res["new_archive"] = new
        return res, None

    def restore(self, hdr):
        """The gate-side copy of a frozen hand-in, restored from its archive when it was removed."""
        key, attempt, dig = hdr.get("stage_key"), hdr.get("attempt"), hdr.get("digest")
        if not self._attempt_ok(key, self.keys, attempt) or not isinstance(dig, str) or len(dig) != 64 \
                or not all(c in "0123456789abcdef" for c in dig):
            return {"status": "error", "detail": "unknown stage, attempt or digest"}, None
        copy = self._copy_path(key, attempt)
        if os.path.isdir(copy):
            return {"status": "ok", "path": copy}, None
        arch = self._archive(dig)
        if not os.path.isfile(arch) or os.path.islink(arch):
            return {"status": "error", "detail": "no archive"}, None
        self._key_dir(key)
        try:
            freeze.unpack(arch, copy)
            if freeze.tree_digest(copy)[2] != dig:
                shutil.rmtree(copy, ignore_errors=True)
                return {"status": "error", "detail": "the archive does not restore to its digest"}, None
            if self.real:
                _chown_tree(copy, self._child_ids())
        except freeze.FreezeError as exc:
            return {"status": "error", "detail": exc.code}, None
        return {"status": "ok", "path": copy}, None

    def drop(self, hdr):
        """Remove a gate-side copy and, when asked, its archive (the record no longer keeps that attempt)."""
        key, attempt, dig = hdr.get("stage_key"), hdr.get("attempt"), hdr.get("digest")
        if not self._attempt_ok(key, self.keys, attempt):
            return {"status": "error", "detail": "unknown stage or attempt"}, None
        shutil.rmtree(self._copy_path(key, attempt), ignore_errors=True)
        if hdr.get("archive") and isinstance(dig, str) and len(dig) == 64 and dig.isalnum():
            try:
                os.unlink(self._archive(dig))
            except FileNotFoundError:
                pass
        return {"status": "ok"}, None

    def deliver(self, hdr):
        key, box = hdr.get("stage_key"), hdr.get("box")
        if key not in self.keys or not isinstance(box, str) or not box.isalnum():
            return {"status": "error", "detail": "unknown stage or box"}, None
        src = os.path.join(self.paths["state_dir"], "outbox", box)
        try:
            rels = _tree_files(src, self.ids.service[0], 5000, 1 << 30)
        except (OSError, ValueError) as exc:
            return {"status": "error", "detail": type(exc).__name__}, None
        works = self.paths["works"]
        uid, gid = self.ids.agent if self.real else (None, None)
        for i in range(0, max(1, len(rels)), DELIVERY_BATCH):    # a bounded number of open files, whatever the size
            batch = rels[i:i + DELIVERY_BATCH]
            res = self._deliver_batch(src, key, batch, works, uid, gid)
            if res is not None:
                return res, None
        shutil.rmtree(src, ignore_errors=True)
        return {"status": "ok", "files": sorted(rels)}, None

    def _deliver_batch(self, src, key, rels, works, uid, gid):
        """Write one batch of a delivery as the agent's account; None, or the error reply."""
        files = []
        try:
            for r in rels:
                files.append((r, _open_rel(src, r, self.ids.service[0])))
        except (OSError, ValueError) as exc:
            for _, fd in files:
                os.close(fd)
            return {"status": "error", "detail": type(exc).__name__}

        def write():
            wfd = freeze.open_dir_nofollow(works)
            try:
                kfd = _mkdirs_at(wfd, [key], 0o755)
            finally:
                os.close(wfd)
            try:
                for rel, sfd in files:
                    parts = rel.split("/")
                    dfd = _mkdirs_at(kfd, parts[:-1], 0o755)
                    try:
                        tmp = "." + parts[-1] + ".part"
                        try:
                            os.unlink(tmp, dir_fd=dfd)
                        except FileNotFoundError:
                            pass
                        out = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o644, dir_fd=dfd)
                        try:
                            os.lseek(sfd, 0, os.SEEK_SET)
                            while True:
                                b = os.read(sfd, 1 << 20)
                                if not b:
                                    break
                                view = memoryview(b)
                                while len(view):
                                    view = view[os.write(out, view):]
                        finally:
                            os.close(out)
                        os.rename(tmp, parts[-1], src_dir_fd=dfd, dst_dir_fd=dfd)
                    finally:
                        os.close(dfd)
            finally:
                os.close(kfd)

        try:
            code = _write_as(uid, gid, write, keep=[fd for _, fd in files],
                             timeout_s=float(self.cfg["delivery_timeout_s"]))
        finally:
            for _, fd in files:
                os.close(fd)
        if code != 0:
            return {"status": "error", "detail": "the delivery could not be written (%s)"
                    % ("time limit" if code == -9 else "refused")}
        return None

    def child(self, hdr, stdin):
        lim = self.cfg["child_limits"]
        key, attempt = hdr.get("stage_key"), hdr.get("attempt")
        argv = hdr.get("argv")
        if key not in self.keys or not isinstance(argv, list) or not argv or not all(isinstance(a, str) for a in argv):
            return {"error": "bad child request"}, None
        python = self.cfg["python"] or sys.executable
        allowed = [p if p is not None else python for p in self.cfg["child_programs"]]
        if argv[0] not in allowed:
            return {"error": "the program %s is not one a child may run" % argv[0]}, None
        timeout_s = min(float(hdr.get("timeout_s") or 60.0), float(lim["max_timeout_s"]))
        mem = min(int(hdr.get("mem_bytes") or (2 << 30)), int(lim["max_mem_bytes"]))
        cpu_s = int(hdr.get("cpu_s") or lim["cpu_s"])
        out_bytes = min(int(hdr.get("out_bytes") or lim["out_max_bytes"]), int(lim["out_max_bytes"]))
        self.jobs += 1
        job = "%s-%d-%d" % (key, os.getpid(), self.jobs)
        root = self.paths["child_root"]
        jdir = os.path.join(root, job)
        cuid, cgid = self.ids.child if self.real else (None, None)
        try:
            os.mkdir(jdir, 0o700)
            for sub in ("out", "tmp"):
                os.mkdir(os.path.join(jdir, sub), 0o700)
            if attempt is not None:
                snap = self._copy_path(key, attempt)
                freeze.snapshot(snap, jdir, "in", caps=self.cfg["freeze_caps"],
                                owner_uid=cuid if self.real else None,
                                dst_ids=(cuid, cgid) if self.real else None)
            else:
                os.mkdir(os.path.join(jdir, "in"), 0o700)
            if self.real:
                for sub in ("", "out", "tmp", "in"):
                    os.chown(os.path.join(jdir, sub), cuid, cgid)
            subst = {"{job}": jdir, "{in}": os.path.join(jdir, "in"), "{out}": os.path.join(jdir, "out"),
                     "{tmp}": os.path.join(jdir, "tmp")}
            argv2 = []
            for a in argv:
                for k, v in subst.items():
                    a = a.replace(k, v)
                argv2.append(a)
            env = numeric.child_env({"PATH": "/usr/bin:/bin", "HOME": subst["{tmp}"], "TMPDIR": subst["{tmp}"],
                                     "LANG": "C.UTF-8"}, self.cfg["child_env"])
            spec = {"uid": cuid, "gid": cgid, "cwd": jdir, "mem_bytes": mem,
                    "cpu_s": cpu_s, "nofile": int(lim["nofile"]),
                    "fsize_bytes": int(lim["fsize_bytes"]), "nproc": int(lim["nproc"]) if self.real else None,
                    "confine_writes": self.cfg["child_write_confinement"], "argv": argv2, "env": env,
                    "prelude": bool(hdr.get("prelude"))}
            try:
                res = childrun.run_confined(python, spec, stdin or b"", timeout_s, after_kill=self._sweep,
                                            on_start=self._note_child, cancel_sock=self.chan,
                                            stdout_cap=min(16 << 20, out_bytes))
            finally:
                self.child_pgid = None
            if res.get("cancelled"):
                self.log.write(kind="child_cancelled", stage=key, why="the worker is gone")
            out_parent = os.path.join(results_root(self.paths), key)
            if not os.path.isdir(out_parent):
                os.mkdir(out_parent, 0o700)
                if self.real:
                    os.chown(out_parent, *self.ids.service)
            out_dir = None
            try:
                caps = {"max_bytes": out_bytes, "max_files": int(lim["out_max_files"])}
                r = freeze.snapshot(os.path.join(jdir, "out"), out_parent, job, caps=caps,
                                    owner_uid=cuid if self.real else None, dst_ids=self._svc_ids())
                if r["files"]:
                    out_dir = os.path.join(out_parent, job)
                else:
                    shutil.rmtree(os.path.join(out_parent, job), ignore_errors=True)
            except freeze.FreezeError as exc:
                res["out_error"] = exc.code
            stdout = res.pop("stdout")
            res["stderr_tail"] = res["stderr_tail"].decode("utf-8", "replace")
            res["out_dir"] = out_dir
            res["limits"] = {"cpu_s": cpu_s, "mem_bytes": mem, "out_bytes": out_bytes,
                             "file_size": int(lim["fsize_bytes"]), "wall_guard_s": timeout_s}
            return res, stdout
        except Exception as exc:  # noqa: BLE001
            self.log.write(kind="child_failed", tb=traceback.format_exc(limit=8))
            return {"error": "the child could not be run (%s)" % type(exc).__name__}, None
        finally:
            shutil.rmtree(jdir, ignore_errors=True)

    def boot(self, hdr):
        """The first worker's report of its start (after the boot self-test of the children): the starter is told
        "R" (ready) or "F<why>" (the start failed; the service then ends)."""
        ok = bool(hdr.get("ok"))
        why = str(hdr.get("why") or "")[:400]
        if not ok:
            self.boot_failed = why or "boot failed"
        fd, self.notify_fd = self.notify_fd, None
        if fd is not None:
            try:
                os.write(fd, b"R" if ok else ("F" + why.replace("\n", " ") + "\n").encode("utf-8", "replace"))
                os.close(fd)
            except OSError:
                pass
        self.log.write(kind="boot_reported", ok=ok, why=why)
        return {"status": "ok"}, None

    def _sweep(self, pgid):
        """The real regime: every process of the child account is killed (a child that left its group included);
        then the orphans it leaves (reparented to the supervisor, a subreaper) are reaped."""
        if self.real:
            cuid, cgid = self.ids.child

            def kill_all():
                os.kill(-1, signal.SIGKILL)           # as the child account: its own processes only

            _write_as(cuid, cgid, kill_all, timeout_s=30.0)
        reap_orphans(self.known_pids(), tries=3)

    def known_pids(self):
        """Processes the supervisor waits for itself (never reaped as orphans)."""
        return {p for p in (self.worker_pid, self.child_pgid) if isinstance(p, int)}

    def serve(self, sock):
        self.chan = sock
        while True:
            try:
                hdr, payload = chan.recv(sock)
            except (chan.ChannelClosed, OSError, ValueError):
                return
            op = hdr.get("op")
            t0 = time.time()
            try:
                if op == "freeze":
                    res, out = self.freeze(hdr)
                elif op == "restore":
                    res, out = self.restore(hdr)
                elif op == "drop":
                    res, out = self.drop(hdr)
                elif op == "deliver":
                    res, out = self.deliver(hdr)
                elif op == "child":
                    res, out = self.child(hdr, payload)
                elif op == "home":
                    res, out = self.home(hdr)
                elif op == "boot":
                    res, out = self.boot(hdr)
                else:
                    res, out = {"error": "unknown request"}, None
            except Exception:  # noqa: BLE001
                self.log.write(kind="op_failed", op=str(op)[:32], tb=traceback.format_exc(limit=8))
                res, out = {"status": "error", "error": "internal"}, None
            self.log.write(kind="op", op=str(op)[:32], wall_s=round(time.time() - t0, 3),
                           status=res.get("status") or res.get("error") or res.get("returncode"))
            reap_orphans(self.known_pids())
            try:
                chan.send(sock, res, out)
            except OSError:
                return


WORKER_STOP_S = 8                                     # seconds a stopped worker has to end before it is killed

NOTE_NAME = "service_ended.json"
NOTE_FORMAT = "ms-service-note/1"


def set_subreaper():
    """The supervisor becomes a child subreaper: orphans of its children (a parser's grandchild, a facility of a dead
    worker) are reparented to it and reaped by it, whatever the sandbox's first process does."""
    try:
        harden._prctl(36, 1)                           # PR_SET_CHILD_SUBREAPER
        return True
    except OSError:
        return False


def reap_orphans(known=(), tries=1):
    """Reap the zombies whose parent is this process and that it does not wait for itself (`known`)."""
    me = os.getpid()
    n = 0
    for k in range(tries):
        try:
            pids = [int(x) for x in os.listdir("/proc") if x.isdigit()]
        except OSError:
            return n
        for pid in pids:
            if pid in known:
                continue
            try:
                with open("/proc/%d/stat" % pid, "rb") as fh:
                    st = fh.read().decode("ascii", "replace")
                fields = st[st.rindex(")") + 2:].split()
                if fields[0] != "Z" or int(fields[1]) != me:
                    continue
                if os.waitpid(pid, os.WNOHANG)[0] == pid:
                    n += 1
            except (OSError, ValueError, IndexError, ChildProcessError):
                continue
        if k + 1 < tries:
            time.sleep(0.05)
    return n


def raise_nofile():
    """The soft limit of open files raised to the hard limit (a delivery of thousands of files, many sockets)."""
    import resource
    try:
        soft, hard = resource.getrlimit(resource.RLIMIT_NOFILE)
        if hard == resource.RLIM_INFINITY:
            hard = 1 << 20
        if soft < hard:
            resource.setrlimit(resource.RLIMIT_NOFILE, (hard, hard))
        return resource.getrlimit(resource.RLIMIT_NOFILE)[0]
    except (OSError, ValueError):
        return None


def _served(r):
    """True when the worker's pipe holds the byte it writes once it has served a request."""
    try:
        import fcntl
        fl = fcntl.fcntl(r, fcntl.F_GETFL)
        fcntl.fcntl(r, fcntl.F_SETFL, fl | os.O_NONBLOCK)
        return b"S" in os.read(r, 64)
    except (OSError, ValueError):
        return False


def session_clock(cfg):
    """The session clock (seconds since the service's first start, from state.json's anchor), or None."""
    try:
        import json
        with open(os.path.join(cfg["paths"]["state_dir"], "state.json"), "rb") as fh:
            st = json.loads(fh.read(1 << 16).decode("utf-8"))
        return round(max(0.0, time.monotonic() - float(st["anchor_monotonic"])), 3)
    except (OSError, ValueError, KeyError, TypeError):
        return None


def write_end_note(cfg, ids, reason, restarts, log):
    """The supervisor's note in the record's root when the service ends for good and no worker could write the
    ledger's closing lines: plain JSON, written by the supervisor (it holds no key), root's in the real regime."""
    from .store import atomic_write_json
    p = os.path.join(cfg["paths"]["state_dir"], NOTE_NAME)
    body = {"format": NOTE_FORMAT, "reason": str(reason)[:80], "t_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ",
                                                                                     time.gmtime()),
            "t_session_s": session_clock(cfg), "session_s": float(cfg["session_s"]), "restarts": int(restarts)}
    try:
        atomic_write_json(p, body)
        os.chmod(p, 0o600)
        log.write(kind="end_note_written", reason=reason)
    except OSError as exc:
        log.write(kind="end_note_failed", reason=reason, err=str(exc))


def cache_root(paths):
    """The works' cache: trees the works unpack for their own use (the service account's, 0700, outside the record;
    removed when the service ends)."""
    return os.path.join(paths["snap_work"], "cache")


def practice_cache_root(paths):
    """The practice facilities' kit caches (one folder per practice facility, keyed by its name): a SIBLING of the
    works' cache, never a folder inside it, so that nothing a practice run writes lands in the graded cell's cache
    (the service account's, 0700, outside the record; removed when the service ends)."""
    return os.path.join(paths["snap_work"], "practice_cache")


def remove_cache(cfg):
    """The caches' content goes when the supervisor ends (the service ends for good or is stopped)."""
    for root in (cache_root(cfg["paths"]), practice_cache_root(cfg["paths"])):
        try:
            names = os.listdir(root)
        except OSError:
            continue
        for n in names:
            p = os.path.join(root, n)
            if os.path.isdir(p) and not os.path.islink(p):
                shutil.rmtree(p, ignore_errors=True)
            else:
                try:
                    os.unlink(p)
                except OSError:
                    pass


def bind_listener(path, ids, real):
    if os.path.lexists(path):
        os.unlink(path)
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.bind(path)
    os.chmod(path, 0o666)                             # before the chown: root keeps no FOWNER
    if real:
        os.chown(path, *ids.service)
    s.listen(16)
    return s


def run_supervisor(cfg, ids, notify_fd, worker_main):
    """The supervisor's life: hardening, sockets, the worker's restarts; worker_main(cfg, ids, listeners, ready_fd,
    chan_sock, skipped) runs in the forked worker."""
    real = cfg["regime"] == "real"
    harden.set_comm("msworks-sup")
    os.umask(0o077)
    import resource
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    log = Log(os.path.join(cfg["paths"]["state_dir"], "supervisor.log"), cfg["max_log_bytes"])
    numeric.apply()                                    # the numeric pins: inherited by the worker and its facilities
    skipped = []
    if not set_subreaper():
        skipped.append("subreaper")
    nofile = raise_nofile()
    try:
        harden.install_unix_only_seccomp()
    except OSError as exc:
        log.write(kind="seccomp_install_failed", err=str(exc))
        if real:
            os.write(notify_fd, b"F")
            os._exit(1)
        skipped.append("seccomp")
    if real:
        try:
            harden.trim_capabilities()
        except OSError as exc:
            log.write(kind="capability_trim_failed", err=str(exc))
            skipped.append("capability_trim")
    else:
        skipped += ["capability_trim", "account_separation", "child_account"]
    if cfg.get("child_write_confinement") == "off" or harden.landlock_abi() < 1:
        skipped.append("child_write_confinement")    # the kernel offers no Landlock: children's writes not confined
    run_dir = cfg["paths"]["run_dir"]
    listeners = {"works": bind_listener(os.path.join(run_dir, "works.sock"), ids, real)}
    for f in cfg["facilities"]:
        listeners[f["name"]] = bind_listener(os.path.join(run_dir, f["socket"]), ids, real)
    pidfile = os.path.join(run_dir, "supervisor.pid")
    with open(pidfile + ".tmp", "w") as fh:
        fh.write("%d\n" % os.getpid())
    os.chmod(pidfile + ".tmp", 0o644)
    os.replace(pidfile + ".tmp", pidfile)
    log.write(kind="supervisor_start", regime=cfg["regime"], skipped=skipped, nofile=nofile)
    ops = SupervisorOps(cfg, ids, real, log)
    stopping = {"flag": False, "child": None}

    def on_term(signum, frame):
        first = not stopping["flag"]
        stopping["flag"] = True
        ops.kill_child()                               # a parser child running now ends with the service
        c = stopping["child"]
        if c and first:
            try:
                os.kill(c, signal.SIGTERM)             # the worker ends an open practice run, then itself
            except ProcessLookupError:
                pass
            signal.alarm(WORKER_STOP_S)                # a worker that has not ended by then is killed

    def on_alarm(signum, frame):
        c = stopping["child"]
        if c and stopping["flag"]:
            try:
                os.kill(c, signal.SIGKILL)
            except ProcessLookupError:
                pass

    signal.signal(signal.SIGTERM, on_term)
    signal.signal(signal.SIGALRM, on_alarm)
    signal.signal(signal.SIGINT, on_term)
    signal.signal(signal.SIGHUP, signal.SIG_IGN)
    ops.home({})
    restarts, first, closing, quiet = 0, True, None, 0
    while not stopping["flag"]:
        r, w = os.pipe()
        sup_end, wrk_end = socket.socketpair(socket.AF_UNIX, socket.SOCK_STREAM)
        pid = os.fork()
        if pid == 0:
            os.close(r)
            sup_end.close()
            log.close()
            if notify_fd is not None:
                try:
                    os.close(notify_fd)
                except OSError:
                    pass
            signal.signal(signal.SIGTERM, signal.SIG_DFL)
            signal.signal(signal.SIGINT, signal.SIG_DFL)
            signal.signal(signal.SIGALRM, signal.SIG_DFL)
            try:
                if closing:
                    worker_main(cfg, ids, listeners, w, wrk_end, list(skipped), restarts, closing=closing)
                else:
                    worker_main(cfg, ids, listeners, w, wrk_end, list(skipped), restarts)
            finally:
                os._exit(1)
        os.close(w)
        wrk_end.close()
        stopping["child"] = pid
        ops.worker_pid = pid
        status, why = b"", b""
        try:
            status = os.read(r, 1)
            if status == b"F":
                why = os.read(r, 512).strip()          # the worker's reason, written with its "F"
        except OSError:
            pass
        was_first = first
        if first:
            first = False
            if notify_fd is not None and status == b"R" and not closing:
                ops.notify_fd = notify_fd             # told once the worker reports its boot self-test (op boot)
            elif notify_fd is not None:
                try:
                    os.write(notify_fd, b"F" + (why or b"the worker could not start") + b"\n")
                    os.close(notify_fd)
                except OSError:
                    pass
            notify_fd = None
        if status == b"R":
            ops.serve(sup_end)                        # until the worker closes its end (it exits)
        sup_end.close()
        while True:
            try:
                _, code = os.waitpid(pid, 0)
                break
            except ChildProcessError:
                code = -1
                break
            except InterruptedError:
                continue
        served = _served(r)                           # the worker wrote "S" once it had served a request
        os.close(r)
        stopping["child"] = None
        ops.worker_pid = None
        reap_orphans(ops.known_pids(), tries=3)       # facilities of the worker that died with it
        log.write(kind="worker_exit", worker=pid, status=code, ready=status == b"R", served=served)
        if ops.notify_fd is not None:                 # the first worker ended before it reported its start
            try:
                os.write(ops.notify_fd, b"Fthe worker ended during its start (the boot self-test)\n")
                os.close(ops.notify_fd)
            except OSError:
                pass
            ops.notify_fd = None
            if not stopping["flag"]:
                write_end_note(cfg, ids, "first_boot_failed", restarts, log)
            break
        if ops.boot_failed:                           # the boot self-test failed: the start failed, the service ends
            write_end_note(cfg, ids, "selftest_failed", restarts, log)
            break
        if stopping["flag"]:
            break
        if closing:
            if status != b"R" or code != 0:          # no worker could write the closing lines: the note says so
                write_end_note(cfg, ids, closing, restarts, log)
            break
        if status != b"R":
            if was_first:
                write_end_note(cfg, ids, "first_boot_failed", restarts, log)
                break                                 # the setup reports the failed start
            closing = "boot_failed"                   # a restart that cannot boot: one last worker closes the chain
            log.write(kind="worker_boot_failed", restarts=restarts)
            continue
        restarts += 1
        quiet = 0 if served else quiet + 1
        if quiet > int(cfg["max_restarts"]):
            # workers that die before they serve anything: the service ends for good; one last worker writes the
            # ledger's closing lines (it serves nothing)
            log.write(kind="restart_limit_reached", restarts=restarts, quiet=quiet - 1)
            closing = "restart_limit"
            continue
        time.sleep(0.5 if served else min(30.0, 0.5 * (2 ** min(quiet, 6))))   # paced restarts
    remove_cache(cfg)
    for name, s in listeners.items():
        try:
            s.close()
        except OSError:
            pass
    for f in [{"socket": "works.sock"}] + list(cfg["facilities"]):
        try:
            os.unlink(os.path.join(run_dir, f["socket"]))
        except OSError:
            pass
    try:
        os.unlink(pidfile)
    except OSError:
        pass
    log.write(kind="supervisor_exit", restarts=restarts)
    os._exit(0)
