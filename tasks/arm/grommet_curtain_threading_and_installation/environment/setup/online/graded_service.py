"""One live curtain installation episode, with a protected call log for mid-episode replay.

The root supervisor accepts no client requests and never reads the graded
instance. It freezes the program at the live start or the preparation deadline.
The service worker drops its privilege before loading the MuJoCo scene and
opening the EGL cameras. Disconnecting a client leaves the scene in place. A
worker restart leaves only the protected record and the ordered calls for replay.
Adapted from the benchmark's graded service pattern.
"""
import argparse
import ctypes
import hashlib
import importlib
import json
import math
import os
import platform
import pwd
import resource
import select
import shutil
import signal
import socket
import stat
import struct
import sys
import time
import traceback

SERVICE_VERSION = "curtain-graded/1"
RECORD_FORMAT = "arb-online-record/1"
MAX_LINE = 1 << 20                         # maximum size of a request line
REQUIRED = ("task", "user", "agent_user", "socket", "record_dir", "work_dir", "prep_s", "graded_s", "episode_file",
            "cell_dir", "cell_sha256", "env", "submission_dir")
DEFAULTS = {"max_restarts": 3, "start_timeout_s": 300.0, "record_interval_s": 1.0, "requests_log_cap_bytes": 32 << 20,
            "calls_log_cap_bytes": 64 << 20, "record_max_bytes": 1000000, "reply_timeout_s": 120.0, "idle_s": 900.0,
            "max_log_bytes": 16 << 20, "note": "", "snapshot_name": "submission_snapshot",
            "snapshot_max_bytes": 200 << 20, "snapshot_max_files": 5000, "snapshot_max_entries": 20000,
            "snapshot_max_depth": 32, "snapshot_timeout_s": 120.0, "window_freeze_tries": 5,
            "window_freeze_retry_s": 30.0, "reserve_bytes": 1 << 20}
ERRORS = {
    "busy": "another connection holds the graded episode: end that script (or close its connection), then connect again",
    "bad_request": "one JSON object per line, with a method",
    "bad_params": "params must be an object",
    "not_started": "the graded episode has not started: start() starts it, once per session",
    "already_started": "the graded episode was started already (once per session): connect_graded() resumes it",
    "prep_window_closed": "the graded episode can no longer be started: its start window has closed",
    "episode_over": "the graded episode has ended: nothing more is simulated or scored",
    "forbidden": "unknown or restricted method",

    "internal": "internal error of the graded episode's service",
}
END_REASONS = ("done", "finish", "call_limit", "graded_window", "worker_restart")


PR_SET_NAME = 15
PR_SET_DUMPABLE = 4
PR_CAPBSET_DROP = 24
PR_SET_NO_NEW_PRIVS = 38
PR_SET_SECCOMP = 22
SECCOMP_MODE_FILTER = 2
SECCOMP_RET_ALLOW = 0x7FFF0000
SECCOMP_RET_ERRNO = 0x00050000
EPERM = 1
# machine -> (AUDIT_ARCH, nr socket, nr socketpair, nr io_uring_setup, x32 syscall bit)
SECCOMP_ARCH = {"x86_64": (0xC000003E, 41, 53, 425, 0x40000000), "aarch64": (0xC00000B7, 198, 199, 425, 0)}
# the capabilities the root supervisor keeps (it forks the worker as root, which then drops them all with its uid):
# CHOWN, DAC_OVERRIDE, KILL, SETGID, SETUID
SUPERVISOR_CAPS = (0, 1, 5, 6, 7)


# ---------------------------------------------------------------------------------------------- small helpers
_libc = []


def _prctl(option, arg2=0, arg3=0, arg4=0, arg5=0):
    if not _libc:
        lib = ctypes.CDLL(None, use_errno=True)
        lib.prctl.argtypes = [ctypes.c_int, ctypes.c_ulong, ctypes.c_ulong, ctypes.c_ulong, ctypes.c_ulong]
        _libc.append(lib)
    if _libc[0].prctl(option, arg2, arg3, arg4, arg5) != 0:
        err = ctypes.get_errno()
        raise OSError(err, os.strerror(err))


def _set_comm(name):
    try:
        buf = ctypes.create_string_buffer(name.encode()[:15])
        _prctl(PR_SET_NAME, ctypes.addressof(buf))
    except OSError:
        pass


def install_unix_only_seccomp():
    """PR_SET_NO_NEW_PRIVS and a filter under which socket()/socketpair() work only for AF_UNIX (io_uring refused)."""
    machine = platform.machine()
    if machine not in SECCOMP_ARCH:
        raise OSError(0, "no seccomp filter for the architecture " + machine)
    audit, nr_socket, nr_socketpair, nr_uring, x32 = SECCOMP_ARCH[machine]
    ld, jeq, jge, ret = 0x20, 0x15, 0x35, 0x06
    deny = SECCOMP_RET_ERRNO | EPERM

    def ins(code, jt, jf, k):
        return struct.pack("HBBI", code, jt, jf, k)

    prog = [ins(ld, 0, 0, 4), ins(jeq, 1, 0, audit), ins(ret, 0, 0, deny), ins(ld, 0, 0, 0)]
    if x32:
        prog += [ins(jge, 0, 1, x32), ins(ret, 0, 0, deny)]
    prog += [ins(jeq, 0, 1, nr_uring), ins(ret, 0, 0, deny),
             ins(jeq, 2, 0, nr_socket), ins(jeq, 1, 0, nr_socketpair), ins(ret, 0, 0, SECCOMP_RET_ALLOW),
             ins(ld, 0, 0, 16),                       # args[0], low word: the address family
             ins(jeq, 0, 1, socket.AF_UNIX), ins(ret, 0, 0, SECCOMP_RET_ALLOW), ins(ret, 0, 0, deny)]
    code = b"".join(prog)
    buf = ctypes.create_string_buffer(code, len(code))

    class SockFprog(ctypes.Structure):
        _fields_ = [("len", ctypes.c_ushort), ("filter", ctypes.c_void_p)]

    fprog = SockFprog(len(code) // 8, ctypes.addressof(buf))
    _prctl(PR_SET_NO_NEW_PRIVS, 1)
    _prctl(PR_SET_SECCOMP, SECCOMP_MODE_FILTER, ctypes.addressof(fprog))


def seccomp_selftest():
    """True when no AF_INET / AF_INET6 socket can be created and an AF_UNIX one can."""
    blocked = True
    for fam in (socket.AF_INET, socket.AF_INET6):
        try:
            socket.socket(fam, socket.SOCK_STREAM).close()
            blocked = False
        except OSError:
            pass
    try:
        socket.socket(socket.AF_UNIX, socket.SOCK_STREAM).close()
    except OSError:
        return False
    return blocked


def trim_capabilities(keep=SUPERVISOR_CAPS):
    """Drop every capability not in `keep` from the bounding, effective, permitted and inheritable sets."""
    for cap in range(64):
        if cap not in keep:
            try:
                _prctl(PR_CAPBSET_DROP, cap)
            except OSError:
                pass                                  # beyond the kernel's last capability

    class Header(ctypes.Structure):
        _fields_ = [("version", ctypes.c_uint32), ("pid", ctypes.c_int)]

    class Data(ctypes.Structure):
        _fields_ = [("effective", ctypes.c_uint32), ("permitted", ctypes.c_uint32), ("inheritable", ctypes.c_uint32)]

    mask = 0
    for cap in keep:
        mask |= 1 << cap
    hdr = Header(0x20080522, 0)
    data = (Data * 2)(Data(mask & 0xFFFFFFFF, mask & 0xFFFFFFFF, 0), Data(mask >> 32, mask >> 32, 0))
    lib = ctypes.CDLL(None, use_errno=True)
    if lib.capset(ctypes.byref(hdr), ctypes.byref(data)) != 0:
        err = ctypes.get_errno()
        raise OSError(err, os.strerror(err))


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def check_digests(folder, want, what):
    """The files of `folder` are exactly `want` (name -> sha256), regular files, or RuntimeError."""
    have = {}
    for name in sorted(os.listdir(folder)):
        p = os.path.join(folder, name)
        if name == "__pycache__":
            continue
        if os.path.islink(p) or not os.path.isfile(p):
            raise RuntimeError("%s: %s is not a regular file" % (what, name))
        have[name] = sha256_file(p)
    if have != dict(want):
        raise RuntimeError("%s in %s differs from the pinned digests (%s)" % (
            what, folder, ", ".join(sorted(set(have) ^ set(want)) or [n for n in have if have[n] != want.get(n)])[:300]))


def _finite(x):
    """The record's values as strict JSON: non-finite numbers become null, numpy scalars plain numbers."""
    if isinstance(x, dict):
        return {str(k): _finite(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_finite(v) for v in x]
    if isinstance(x, bool) or x is None or isinstance(x, str):
        return x
    if isinstance(x, int):
        return x
    if hasattr(x, "dtype") and getattr(x.dtype, "kind", "") in "iub":
        return bool(x) if x.dtype.kind == "b" else int(x)
    try:
        v = float(x)
    except (TypeError, ValueError):
        return str(x)
    return v if math.isfinite(v) else None


def _jsonable(obj):
    if hasattr(obj, "tolist"):
        return obj.tolist()
    if isinstance(obj, (set, frozenset)):
        return sorted(obj, key=str)
    return str(obj)


class Log(object):
    """Append-only JSON lines in the record directory (0600), size-capped."""

    def __init__(self, path, cap):
        self.cap = int(cap)
        self.fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND | os.O_NOFOLLOW, 0o600)
        st = os.fstat(self.fd)
        if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1:
            os.close(self.fd)
            raise RuntimeError("%s is not a plain file" % path)
        self.size = st.st_size

    def write(self, **rec):
        rec = dict({"t": round(time.time(), 3), "pid": os.getpid()}, **rec)
        line = (json.dumps(rec, default=str, separators=(",", ":")) + "\n").encode()
        if self.size + len(line) > self.cap:
            return
        try:
            os.write(self.fd, line)
            self.size += len(line)
        except OSError:
            pass

    def close(self):
        try:
            os.close(self.fd)
        except OSError:
            pass


class Store(object):
    """The record directory: atomic JSON files (a temp file, fsync, rename, the directory fsynced)."""

    def __init__(self, root):
        self.root = root

    def path(self, name):
        return os.path.join(self.root, name)

    def write_bytes(self, name, data):
        tmp = self.path(name + ".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
        try:
            view = memoryview(data)
            while len(view):
                view = view[os.write(fd, view):]
            os.fsync(fd)
        finally:
            os.close(fd)
        os.replace(tmp, self.path(name))
        dfd = os.open(self.root, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(dfd)
        finally:
            os.close(dfd)

    def write_json(self, name, obj):
        self.write_bytes(name, (json.dumps(_finite(obj), indent=1, allow_nan=False) + "\n").encode("utf-8"))

    def read_json(self, name, cap=4 << 20):
        try:
            fd = os.open(self.path(name), os.O_RDONLY | os.O_NOFOLLOW)
        except OSError:
            return None
        try:
            st = os.fstat(fd)
            if not stat.S_ISREG(st.st_mode) or st.st_size > cap:
                return None
            chunks = []
            while True:
                b = os.read(fd, 1 << 20)
                if not b:
                    break
                chunks.append(b)
        finally:
            os.close(fd)
        try:
            return json.loads(b"".join(chunks).decode("utf-8"))
        except ValueError:
            return None




# ---------------------------------------------------------------------------------------------- configuration
def load_config(path):
    path = os.path.abspath(path)
    with open(path, "rb") as fh:
        raw = json.loads(fh.read(1 << 20))
    if not isinstance(raw, dict):
        raise ValueError("the configuration must be a JSON object")
    unknown = set(raw) - set(REQUIRED) - set(DEFAULTS)
    missing = [k for k in REQUIRED if k not in raw]
    if unknown or missing:
        raise ValueError("configuration keys: unknown %s, missing %s" % (sorted(unknown), missing))
    cfg = dict(DEFAULTS)
    cfg.update(raw)
    base = os.path.dirname(path)
    cfg["episode_file"] = os.path.normpath(os.path.join(base, cfg["episode_file"]))
    for key in ("socket", "record_dir", "work_dir", "submission_dir", "cell_dir"):
        if not os.path.isabs(cfg[key]):
            raise ValueError("%s must be an absolute path" % key)
    if os.path.dirname(cfg["work_dir"]) != os.path.dirname(cfg["socket"]):
        raise ValueError("the worker's own directory must sit in the socket's root-owned directory")
    if os.path.dirname(cfg["socket"]) in ("/", "/tmp", "/var/tmp", "/dev/shm", "/run"):
        raise ValueError("the socket must live in its own root-owned directory")
    if os.path.dirname(cfg["record_dir"].rstrip("/")) in ("/", "/tmp", "/var/tmp", "/dev/shm"):
        raise ValueError("the record directory must live in a root-owned parent")
    for key in ("prep_s", "graded_s"):
        cfg[key] = float(cfg[key])
        if not (math.isfinite(cfg[key]) and cfg[key] > 0):
            raise ValueError("%s must be a positive number" % key)
    if "/" in cfg["snapshot_name"] or cfg["snapshot_name"] in ("", ".", ".."):
        raise ValueError("snapshot_name is one folder name")
    if not all(isinstance(k, str) and isinstance(v, str) for k, v in cfg["env"].items()):
        raise ValueError("env maps strings to strings")
    return cfg


def _secure_dir(path, mode, uid, gid):
    """Create (or check) a directory owned by uid:gid with exactly `mode`; refuse links and foreign owners."""
    try:
        os.mkdir(path, mode)
    except FileExistsError:
        pass
    st = os.lstat(path)
    if not stat.S_ISDIR(st.st_mode):
        raise RuntimeError("%s exists and is not a directory" % path)
    if st.st_uid not in (0, uid):
        raise RuntimeError("%s has an unexpected owner" % path)
    os.chown(path, uid, gid)
    os.chmod(path, mode)


def _account(cfg):
    acct = pwd.getpwnam(cfg["user"])
    if acct.pw_uid == 0:
        raise RuntimeError("the service account must not be root")
    agent = pwd.getpwnam(cfg["agent_user"])
    if agent.pw_uid == acct.pw_uid or agent.pw_uid == 0:
        raise RuntimeError("the service account must differ from the agent's, and the agent must not be root")
    return acct, agent


# ---------------------------------------------------------------------------------------------- the freeze (supervisor, root)
class SnapshotTooLarge(Exception):
    """The submission folder exceeds a cap of the freeze (files, bytes, entries or depth)."""


def snapshot_digest(entries):
    """sha256 of the sorted (path, size, content sha256) list: the record's snapshot_sha256, recomputed by the verifier."""
    h = hashlib.sha256()
    for rel, size, sha in sorted(entries):
        h.update(rel.encode("utf-8", "surrogateescape") + b"\0" + str(int(size)).encode() + b"\0" + sha.encode() + b"\n")
    return h.hexdigest()


def _remove_tree(path):
    if os.path.islink(path) or (os.path.lexists(path) and not os.path.isdir(path)):
        os.unlink(path)
    elif os.path.isdir(path):
        shutil.rmtree(path)


def snapshot_submission(cfg, agent_uid):
    """DM3, run by the root supervisor on the worker's request: the agent's submission folder as it is now, copied into
    the root-only folder record_dir/snapshot_name. No input but the request: a fixed source and a fixed target, so the
    worker cannot have root copy anything else. Every path is opened relative to its parent's descriptor with
    O_NOFOLLOW, so no link is ever followed; links, special files, entries the agent's account does not own and an
    entry that changes kind meanwhile are skipped and counted. The configured caps (20,000 entries and 60 MiB) and bounds on entries and depth: over any, status
    too_large and no copy. A file keeps its permission bits (less group and other write), as the engine keeps an
    artifact's mode. The copy is built beside the target and renamed into place. A missing folder (or a link in its
    place) freezes as an empty one, as the engine's artifact copy skips a link. Returns {status, files, bytes, sha256,
    skipped, entries, reason}."""
    dst = os.path.join(cfg["record_dir"], cfg["snapshot_name"])
    tmp = dst + ".partial"
    _remove_tree(tmp)
    os.mkdir(tmp, 0o700)
    st = {"files": 0, "bytes": 0, "entries": 0, "skipped": 0}
    listing = []
    cap_files, cap_bytes = int(cfg["snapshot_max_files"]), int(cfg["snapshot_max_bytes"])
    cap_entries, cap_depth = int(cfg["snapshot_max_entries"]), int(cfg["snapshot_max_depth"])

    def copy_file(sfd, name, dfd, rel):
        try:
            ffd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=sfd)
        except OSError:
            st["skipped"] += 1
            return
        try:
            info = os.fstat(ffd)
            if not stat.S_ISREG(info.st_mode) or info.st_uid != agent_uid:
                st["skipped"] += 1
                return
            st["files"] += 1
            if st["files"] > cap_files:
                raise SnapshotTooLarge("files")
            out = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=dfd)
            h, size = hashlib.sha256(), 0
            try:
                while True:
                    b = os.read(ffd, 1 << 20)
                    if not b:
                        break
                    size += len(b)
                    st["bytes"] += len(b)
                    if st["bytes"] > cap_bytes:
                        raise SnapshotTooLarge("bytes")
                    h.update(b)
                    view = memoryview(b)
                    while len(view):
                        view = view[os.write(out, view):]
                os.fchmod(out, stat.S_IMODE(info.st_mode) & 0o755)
            finally:
                os.close(out)
            listing.append((rel, size, h.hexdigest()))
        finally:
            os.close(ffd)

    def walk(sfd, dfd, prefix, depth):
        if depth > cap_depth:
            raise SnapshotTooLarge("depth")
        with os.scandir(sfd) as it:
            names = sorted(e.name for e in it)
        for name in names:
            st["entries"] += 1
            if st["entries"] > cap_entries:
                raise SnapshotTooLarge("entries")
            try:
                info = os.stat(name, dir_fd=sfd, follow_symlinks=False)
            except OSError:
                st["skipped"] += 1
                continue
            if stat.S_ISREG(info.st_mode):
                copy_file(sfd, name, dfd, prefix + name)
            elif stat.S_ISDIR(info.st_mode) and info.st_uid == agent_uid:
                try:
                    cfd = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=sfd)
                except OSError:
                    st["skipped"] += 1
                    continue
                try:
                    if os.fstat(cfd).st_uid != agent_uid:
                        st["skipped"] += 1
                        continue
                    os.mkdir(name, 0o700, dir_fd=dfd)
                    cdfd = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=dfd)
                    try:
                        walk(cfd, cdfd, prefix + name + "/", depth + 1)
                    finally:
                        os.close(cdfd)
                finally:
                    os.close(cfd)
            else:
                st["skipped"] += 1                    # a link, a socket, a fifo, a device, a foreign folder

    status, reason = "ok", None
    try:
        dfd = os.open(tmp, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            try:
                sfd = os.open(cfg["submission_dir"], os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
            except OSError:
                sfd = None                            # no folder (or a link in its place): an empty program
            if sfd is not None:
                try:
                    if os.fstat(sfd).st_uid == agent_uid:
                        walk(sfd, dfd, "", 0)
                finally:
                    os.close(sfd)
        finally:
            os.close(dfd)
    except SnapshotTooLarge as exc:
        status, reason = "too_large", str(exc)
    if status == "ok":
        _remove_tree(dst)
        os.rename(tmp, dst)
    else:
        _remove_tree(tmp)
        _remove_tree(dst)                             # no copy: the program item scores 0
    return {"status": status, "reason": reason, "files": st["files"] if status == "ok" else None,
            "bytes": st["bytes"] if status == "ok" else None, "skipped": st["skipped"], "entries": st["entries"],
            "sha256": snapshot_digest(listing) if status == "ok" else None}


def _serve_worker_requests(cfg, agent_uid, pid, qr, aw, log):
    """While the worker lives, answer its freeze requests (one byte b"S" -> one JSON line). Returns its exit status."""
    reading = True
    while True:
        try:
            done, code = os.waitpid(pid, os.WNOHANG if reading else 0)
        except ChildProcessError:
            return -1
        except InterruptedError:
            continue
        if done:
            return code
        try:
            ready, _, _ = select.select([qr], [], [], 1.0)
        except InterruptedError:
            continue
        if not ready:
            continue
        try:
            b = os.read(qr, 1)
        except OSError:
            b = b""
        if not b:
            reading = False                           # the worker closed its end: wait for its exit
            continue
        if b != b"S":
            continue
        t0 = time.time()
        try:
            res = snapshot_submission(cfg, agent_uid)
        except Exception as exc:  # noqa: BLE001 - a failed copy refuses the start (the worker's side)
            res = {"status": "failed", "reason": type(exc).__name__}
            log.write(kind="snapshot_failed", tb=traceback.format_exc(limit=8))
        res["wall_s"] = round(time.time() - t0, 3)
        log.write(kind="snapshot", **{k: res.get(k) for k in ("status", "reason", "files", "bytes", "skipped", "wall_s")})
        try:
            os.write(aw, (json.dumps(res) + "\n").encode())
        except OSError:
            pass




# ---------------------------------------------------------------------------------------------- the cell (worker)

class CurtainCell:
    """One live curtain installation episode retained across short-lived connections."""

    def __init__(self, mods, ep):
        self.module = mods
        self.station = mods.fresh(mods.config, ep["layout"], render=True)
        self.error = None
        self.final = None
        self.privileged = False
        self.time_at_stop = None

    @property
    def steps(self):
        return int(self.station.step_count)

    @property
    def images(self):
        return int(self.station.frames_used)

    @property
    def sim_time(self):
        return self.time_at_stop if self.time_at_stop is not None else float(self.station.env.data.time)

    def call(self, method, params):
        self.station.privileged = self.privileged
        return self.module.apply(self.station, method, params)

    def finalize(self):
        if self.final is not None:
            return
        self.time_at_stop = self.sim_time
        self.final = self.station.finalize()

    def score(self):
        if self.final is None or self.error:
            return 0.0
        return self.module.score_of(self.final)

    def metrics(self):
        s = self.station
        out = {
            "images_requested": int(s.frames_used),
            "step_calls": int(s.step_count),
            "aborted": 1.0 if s.aborted else 0.0,
        }
        if self.final is not None:
            out["threading_score"] = float(self.final.get("threading_score", 0.0))
            out["installation_score"] = float(self.final.get("installation_score", 0.0))
            out["correct_eyelets"] = float(len(self.final.get("correct_eyelets") or []))
            out["installed"] = 1.0 if self.final.get("installed") else 0.0
        return out

    def end_text(self):
        return self.station.done_reason or "running"

    def detail(self):
        if self.final is None or self.error:
            return {"status": "replay_required"}
        row = self.final
        return {
            "score": float(row.get("score", 0.0)),
            "threading_score": float(row.get("threading_score", 0.0)),
            "installation_score": float(row.get("installation_score", 0.0)),
            "correct_eyelets": len(row.get("correct_eyelets") or []),
            "rod_on_both_brackets": bool(row.get("rod_on_both_brackets")),
            "installed": bool(row.get("installed")),
            "end": self.station.done_reason,
        }

    def close(self):
        self.module.close(self.station)


def check_cell(cfg):
    check_digests(cfg["cell_dir"], cfg["cell_sha256"], "the curtain cell")


def import_cell(cfg):
    for k, v in cfg["env"].items():
        os.environ[k] = v
    root = cfg["cell_dir"]
    if "/opt/curtain" not in sys.path:
        sys.path.insert(0, "/opt/curtain")
    sys.path.insert(0, root)
    try:
        module = importlib.import_module("curtain_session")
        with open(os.path.join(root, "grader_config.json"), "rb") as stream:
            module.config = json.load(stream)
        if module.LOG_BYTES != cfg["calls_log_cap_bytes"]:
            raise RuntimeError("inconsistent call log bounds")
        return module
    finally:
        if root in sys.path:
            sys.path.remove(root)


def read_episode(cfg):
    with open(cfg["episode_file"], "rb") as fh:
        ep = json.loads(fh.read(1 << 20))
    for k in ("episode", "layout", "seed", "seed_sha256", "oracle_token_sha256"):
        if k not in ep:
            raise ValueError("episode.json lacks %s" % k)
    if hashlib.sha256(str(int(ep["seed"])).encode()).hexdigest() != ep["seed_sha256"]:
        raise ValueError("episode.json: the seed does not match its digest")
    return ep



# ---------------------------------------------------------------------------------------------- the episode (worker)
class Client(object):
    def __init__(self, sock, cid, peer_uid):
        self.sock, self.cid, self.peer_uid, self.buf = sock, cid, peer_uid, b""
        self.last_rx = time.time()


class GradedEpisode(object):
    """The one graded episode, its windows and its record, served to one client at a time."""

    def __init__(self, cfg, ep, store, log, listener, mods, state, snap_pipe=None):
        self.cfg, self.ep, self.store, self.log, self.listener = cfg, ep, store, log, listener
        self.snap_pipe = snap_pipe
        self.mods, self.state = mods, state
        self.cell = None
        self.client = None
        self.conn_seq = 0
        self.requests = 0
        self.dirty = False
        self.last_write = 0.0
        self.token_mismatch = False
        self.req_log = None
        self.req_log_size = 0
        self.req_log_full = False
        self.calls = None
        self.calls_size = 0
        self.calls_lines = 0
        self.calls_full = False
        self.last_digest = None
        self.failed = False
        self.last = {}                                # what the last record said (a restarted worker has no cell)

    # -- state
    @property
    def started(self):
        return bool(self.state.get("started"))

    @property
    def ended(self):
        return bool(self.state.get("ended"))

    @property
    def end_reason(self):
        return self.state.get("end_reason")

    def begin(self):
        """After the privilege drop: count the worker's start, end an episode a dead worker left running."""
        now = time.time()
        identity = {"format": RECORD_FORMAT, "task": self.cfg["task"], "episode": self.ep["episode"],
                    "seed_sha256": self.ep["seed_sha256"]}
        if self.state.get("worker_starts") and any(self.state.get(k) != v for k, v in identity.items()):
            self.state.update(state_lost=True, task_error=True)
        self.state.update(identity)
        if self.state.get("state_lost") or self.state.get("activating"):
            self.state.update(task_error=True, ended=True)
        self.failed = bool(self.state.get("task_error"))
        self.state["preparation_open"] = not (self.started or self.ended or self.failed or self.state.get("frozen"))
        self.state["worker_starts"] = int(self.state.get("worker_starts", 0)) + 1
        if self.started and not self.ended:
            rec = self.store.read_json("record.json")
            if not (isinstance(rec, dict) and all(rec.get(k) == v for k, v in identity.items())):
                self.service_failure()
                return
            rec.update({"ended": True, "end_reason": "worker_restart", "score_final": False})
            self.store.write_json("record.json", rec)
            self.state.update({"ended": True, "end_reason": "worker_restart", "ended_wall": now})
            self.log.write(kind="episode_end", reason="worker_restart", note="the worker restarted: the last record stands")
        if self.started:
            rec = self.store.read_json("record.json") or {}
            self.last = {k: rec.get(k) for k in ("steps", "sim_time_s", "requests")}
            self.last.update({k: (rec.get("metrics") or {}).get(k) for k in ("images_requested",)})
        # A restart cannot take a fresh copy from a directory that is already past its deadline.
        if self.state.get("frozen") and (self.state.get("snapshot") or {}).get("status") == "pending":
            self.state.update(task_error=True, ended=True, preparation_open=False)
            self.failed = True
        self.store.write_json("state.json", self.state)
        try:
            fd = os.open(self.store.path("requests.jsonl"), os.O_WRONLY | os.O_CREAT | os.O_APPEND | os.O_NOFOLLOW, 0o600)
            self.req_log_size = os.fstat(fd).st_size
            self.req_log = fd
        except OSError as e:
            self.log.write(kind="requests_log_unavailable", err=str(e))

    def open_calls(self):
        """The call log, opened once at the start (a fresh file: nothing was applied before)."""
        fd = os.open(self.store.path("calls.jsonl"), os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1:
            os.close(fd)
            raise RuntimeError("calls.jsonl is not a plain file")
        self.calls, self.calls_size, self.calls_lines = fd, 0, 0

    def log_call(self, entry):
        """One applied step, written before the reply (the replay in tests/verify.py needs every one of them)."""
        self.calls_lines += 1
        line = (json.dumps(dict({"n": self.calls_lines}, **entry), separators=(",", ":"), allow_nan=False)
                + "\n").encode("utf-8")
        self.last_digest = entry["state_sha256"]
        if self.calls is None or self.calls_full:
            return
        if self.calls_size + len(line) > int(self.cfg["calls_log_cap_bytes"]):
            self.calls_full = True
            self.log.write(kind="calls_log_full", bytes=self.calls_size)
            return
        view = memoryview(line)
        while len(view):
            view = view[os.write(self.calls, view):]
        self.calls_size += len(line)

    def release_reserve(self):
        try:
            os.unlink(self.store.path("reserve"))
        except OSError:
            pass

    def request_snapshot(self):
        """DM3: ask the root supervisor to freeze the submission folder now. Its result (a dict) or None (no answer)."""
        if not self.snap_pipe:
            return None
        qw, ar = self.snap_pipe
        while select.select([ar], [], [], 0)[0]:     # a late answer to an earlier request that timed out
            if not os.read(ar, 65536):
                return None
        try:
            os.write(qw, b"S")
        except OSError:
            return None
        deadline, buf = time.time() + float(self.cfg["snapshot_timeout_s"]), b""
        while not buf.endswith(b"\n"):
            left = deadline - time.time()
            if left <= 0 or not select.select([ar], [], [], left)[0]:
                return None
            chunk = os.read(ar, 65536)
            if not chunk:
                return None
            buf += chunk
        try:
            return json.loads(buf.decode("utf-8"))
        except ValueError:
            return None

    def snapshot_fields(self):
        sn = self.state.get("snapshot") or {}
        return {"freeze": self.state.get("frozen"), "freeze_wall": self.state.get("frozen_wall"),
                "snapshot_status": sn.get("status"), "snapshot_files": sn.get("files"),
                "snapshot_bytes": sn.get("bytes"), "snapshot_sha256": sn.get("sha256"),
                "snapshot_skipped": sn.get("skipped")}

    def _unstarted_record(self, now):
        return {"format": RECORD_FORMAT, "task": self.cfg["task"], "episode": self.ep["episode"],
                "seed_sha256": self.ep["seed_sha256"], "started": False, "ended": False, "end_reason": None,
                "requests": 0, "steps": 0, "sim_time_s": 0.0, "wall_s_since_start": None, "episode_score": 0.0,
                "score_final": False, "metrics": {}, "privileged": False, "service_version": SERVICE_VERSION,
                "written_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now)), **self.snapshot_fields()}

    def service_failure(self):
        """Preserve a task error independently of either mutable metadata file."""
        self.failed = True
        self.dirty = False
        self.state.update(task_error=True, ended=True, preparation_open=False)
        self.release_reserve()
        for filename, obj in (("service_error.json", {"task_error": True}), ("state.json", self.state)):
            try:
                self.store.write_json(filename, obj)
            except OSError:
                self.log.write(kind="failure_write_error", file=filename)
        try:
            now = time.time()
            record = self._minimal_record(now) if self.started else self._unstarted_record(now)
            record.update(cell_error=True, ended=True)
            self.store.write_json("record.json", record)
        except OSError:
            self.log.write(kind="failure_write_error", file="record.json")
        return {"error": "internal"}

    def freeze_at_window_close(self, now, captured=None):
        """Take a single snapshot. Never re-read a writable folder after the deadline."""
        self.release_reserve()
        self.state.update(frozen="prep_window_closed", frozen_wall=now, preparation_open=False,
                          snapshot={"status": "pending"})
        try:
            self.store.write_json("state.json", self.state)
            self.store.write_json("record.json", self._unstarted_record(now))
            snap = self.request_snapshot() if captured is None else captured
            if not isinstance(snap, dict) or snap.get("status") not in ("ok", "too_large"):
                # A failed capture has no immutable source for a retry.
                return self.service_failure()
            self.state["snapshot"] = snap
            # Publication alone can be retried against the already captured data.
            for attempt in range(int(self.cfg["window_freeze_tries"])):
                try:
                    self.store.write_json("state.json", self.state)
                    self.store.write_json("record.json", self._unstarted_record(time.time()))
                    break
                except OSError:
                    if attempt + 1 >= int(self.cfg["window_freeze_tries"]):
                        raise
                    time.sleep(float(self.cfg["window_freeze_retry_s"]))
        except Exception:
            self.service_failure()
        self.log.write(kind="frozen_at_window_close", status=self.state["snapshot"]["status"])

    def _minimal_record(self, now):
        start = float(self.state.get("start_wall") or now)
        rec = self._unstarted_record(now)
        rec.update({"started": True, "wall_s_since_start": now - start, "privileged": bool(self.state.get("privileged"))})
        return rec

    # -- the record
    def _record(self, now):
        c = self.cell
        m = c.metrics()
        m["oracle_token_mismatch"] = 1.0 if self.token_mismatch else 0.0
        final = c.final is not None and self.ended
        return {"format": RECORD_FORMAT, "task": self.cfg["task"], "episode": self.ep["episode"],
                "seed_sha256": self.ep["seed_sha256"], "started": True, "ended": self.ended, "end_reason": self.end_reason,
                "requests": int(self.requests), "steps": c.steps, "sim_time_s": c.sim_time,
                "wall_s_since_start": now - float(self.state["start_wall"]), "episode_score": c.score(),
                "score_final": bool(final), "metrics": m, "privileged": bool(c.privileged), "cell_error": bool(c.error),
                "started_after_s": float(self.state["start_wall"]) - float(self.state["service_started"]),
                "calls_log": {"file": "calls.jsonl", "lines": int(self.calls_lines), "full": bool(self.calls_full),
                              "last_state_sha256": self.last_digest},
                "service_version": SERVICE_VERSION, **self.snapshot_fields(),
                "written_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now)), "detail": c.detail()}

    def write_record(self, now):
        try:
            if self.calls is not None:
                os.fsync(self.calls)
            rec = self._record(now)
            data = (json.dumps(_finite(rec), indent=1, allow_nan=False) + "\n").encode("utf-8")
            if len(data) > int(self.cfg["record_max_bytes"]):
                rec.pop("detail", None)
                data = (json.dumps(_finite(rec), indent=1, allow_nan=False) + "\n").encode("utf-8")
            if len(data) > int(self.cfg["record_max_bytes"]):
                raise ValueError("record exceeds its size cap")
            self.store.write_bytes("record.json", data)
            self.last_write, self.dirty = now, False
            return True
        except Exception:
            self.service_failure()
            return False

    def flush(self, now, force=False):
        if not self.failed and self.cell is not None and self.started and (self.dirty or force) and \
                (force or now - self.last_write >= float(self.cfg["record_interval_s"])):
            self.write_record(now)

    def _log_request(self, now, method, params, res):
        if self.req_log is None or self.req_log_full:
            return
        try:
            if method == "start":
                p = json.dumps({"token": "<given>" if isinstance(params, dict) and params.get("token") else None})
            else:
                p = json.dumps(params, default=str)[:600]
        except (TypeError, ValueError):
            p = "<unprintable>"
        err = res.get("error") if isinstance(res, dict) else None
        step = self.cell.steps if self.cell is not None and self.started else None
        line = json.dumps({"n": self.requests, "t": round(now - float(self.state.get("start_wall") or now), 3),
                           "method": method[:64], "params": p, "step": step, "error": err}, default=str) + "\n"
        data = line.encode("utf-8")
        if self.req_log_size + len(data) > int(self.cfg["requests_log_cap_bytes"]):
            self.req_log_full = True
            self.log.write(kind="requests_log_full", bytes=self.req_log_size)
            return
        try:
            os.write(self.req_log, data)
            self.req_log_size += len(data)
        except OSError:
            pass

    # -- the windows and the end
    def prep_deadline(self):
        return float(self.state["service_started"]) + float(self.cfg["prep_s"])

    def graded_deadline(self):
        return float(self.state["start_wall"]) + float(self.cfg["graded_s"])

    def end(self, reason, now):
        """Allow one settle and motor test, just as the offline grader does."""

        if self.ended or not self.started:
            return
        if self.cell is not None and not self.cell.error:
            try:
                self.cell.finalize()
            except Exception:  # noqa: BLE001 - the credit could not be computed: the cell's own error
                self.cell.error = "the end's credit failed: %s" % traceback.format_exc(limit=3)[-300:]
        if self.cell is not None and self.cell.error:
            return self.service_failure()
        self.state.update({"ended": True, "end_reason": reason, "ended_wall": now})
        if not self.write_record(time.time()):
            return
        try:
            self.store.write_json("state.json", self.state)
        except OSError:
            return self.service_failure()
        self.log.write(kind="episode_end", reason=reason, cell_end=self.cell.end_text() if self.cell else None,
                       requests=self.requests, steps=self.cell.steps if self.cell else None)
        if self.cell is not None:
            self.cell.close()                         # the cameras' render process

    def windows(self, now):
        if self.started and not self.ended and now >= self.graded_deadline():
            self.end("graded_window", now)
        if not self.failed and not self.started and not self.state.get("frozen") and now >= self.prep_deadline():
            self.freeze_at_window_close(now)

    # -- requests
    def status(self, now):
        c = self.cell
        if c is not None and self.started:
            steps, images = c.steps, int(c.images)
        else:
            steps = int(self.last.get("steps") or 0)
            images = int(self.last.get("images_requested") or 0)
        if not self.started:
            prep_left = max(0.0, self.prep_deadline() - now)
            graded_left = float(self.cfg["graded_s"]) if prep_left > 0 else 0.0
        else:
            prep_left = 0.0
            graded_left = 0.0 if self.ended else max(0.0, self.graded_deadline() - now)
        return {"started": self.started, "ended": self.ended, "end": self.end_reason, "steps": steps,
                "images_requested": images, "prep_window_left_s": round(prep_left, 1),
                "graded_window_left_s": round(graded_left, 1), "program_frozen": bool(self.state.get("frozen"))}

    def start(self, params, now):
        if not isinstance(params, dict):
            return {"error": "bad_params", "detail": ERRORS["bad_params"]}
        if self.started:
            return {"error": "already_started", "detail": ERRORS["already_started"]}
        if now >= self.prep_deadline() or self.mods is None or self.state.get("frozen"):
            return {"error": "prep_window_closed", "detail": ERRORS["prep_window_closed"]}
        if set(params) - {"token"}:
            return {"error": "bad_params"}
        token = params.get("token")
        privileged = False
        if token is not None:
            if not isinstance(token, str) or len(token) > 256:
                return {"error": "bad_params"}
            try:
                got = hashlib.sha256(token.strip().encode("utf-8")).hexdigest()
            except UnicodeEncodeError:
                return {"error": "bad_params"}
            if got != self.ep["oracle_token_sha256"]:
                return {"error": "bad_params"}
            privileged = True

        snapped_at = time.time()
        if snapped_at >= self.prep_deadline():
            self.freeze_at_window_close(snapped_at)
            return {"error": "prep_window_closed"}
        snap = self.request_snapshot()
        now = time.time()
        if snap is None:
            # The supervisor might still be writing. Never confuse that answer with a later request.
            return self.service_failure()
        if now >= self.prep_deadline():
            self.freeze_at_window_close(now, captured=snap)
            return {"error": "prep_window_closed"}
        if not isinstance(snap, dict) or snap.get("status") not in ("ok", "too_large"):
            return {"error": "internal", "detail": "The copy failed. No start was charged."}
        self.release_reserve()
        self.state.update(started=True, start_wall=now, privileged=privileged, frozen="graded_start",
                          frozen_wall=snapped_at, snapshot=snap, activating=True, preparation_open=False)
        try:
            self.store.write_json("state.json", self.state)
            self.open_calls()
            self.store.write_json("record.json", self._minimal_record(now))
            # Even the initial gravity settling is part of the charged attempt.
            self.cell = CurtainCell(self.mods, self.ep)
            self.cell.privileged = privileged
            self.cell.station.privileged = privileged
            if not self.write_record(time.time()):
                return {"error": "internal"}
            self.state.update(activating=False)
            self.store.write_json("state.json", self.state)
        except Exception:
            return self.service_failure()
        self.log.write(kind="episode_start", privileged=privileged)
        return {"ok": True, "program_frozen": {"status": snap["status"], "bytes": snap.get("bytes")},
                "graded_window_s": float(self.cfg["graded_s"])}


    def dispatch(self, method, params, now):
        if self.failed:
            return {"error": "internal"}
        if method == "status":
            return self.status(now)
        if method == "start":
            return self.start(params, now)
        if not self.started:
            return {"error": "not_started", "detail": ERRORS["not_started"]}
        if self.ended:
            if method == "finish":
                return {"ok": True, "ended": True, "steps": int(self.status(now)["steps"])}
            return {"error": "episode_over"}
        if not isinstance(params, dict):
            return {"error": "bad_params"}
        cell = self.cell
        if method not in cell.module.PUBLIC_METHODS:
            return {"error": "forbidden"}
        if "token" in params or "oracle_token" in params:
            return {"error": "bad_params"}
        try:
            size = len(cell.module.encode(params))
        except (ValueError, OverflowError, RecursionError, TypeError):
            return {"error": "bad_params"}
        if size > cell.module.CALL_BYTES:
            return {"error": "bad_params"}
        if method in cell.module.RECORDED and self.calls_size + size + 256 > self.cfg["calls_log_cap_bytes"]:
            self.end("call_limit", now)
            return {"error": "call_limit"}
        self.requests += 1
        try:
            res, entry = cell.call(method, params)
            if entry is not None:
                self.log_call(entry)
                if self.calls_full:
                    raise RuntimeError("incomplete call log")
        except Exception:
            cell.error = "recording or simulation failure"
            self.log.write(kind="cell_error", tb=traceback.format_exc(limit=4))
            self.end("done", time.time())
            return {"error": "internal"}
        self.dirty = True
        self._log_request(now, method, params, res)
        if cell.station.done:
            self.end("finish" if method == "finish" else "done", time.time())
        return {"error": "internal"} if self.failed else res

    def _send(self, obj):
        if self.client is None:
            return
        try:
            data = (json.dumps(obj, default=_jsonable) + "\n").encode("utf-8")
            timeout = float(self.cfg["reply_timeout_s"])
            if not self.started and not self.state.get("frozen"):
                timeout = min(timeout, max(.001, self.prep_deadline() - time.time()))
            self.client.sock.settimeout(timeout)
            self.client.sock.sendall(data)
        except (OSError, ValueError, TypeError) as e:
            self.drop("send failed (%s)" % type(e).__name__)

    def request(self, line):
        now = time.time()
        self.windows(now)
        try:
            req = json.loads(line.decode("utf-8"))
            if not isinstance(req, dict) or "method" not in req:
                raise ValueError("not a request")
        except (ValueError, UnicodeDecodeError, RecursionError):
            self._send({"id": None, "error": "bad_request", "detail": ERRORS["bad_request"]})
            return
        rid, method = req.get("id"), req.get("method")
        if type(rid) not in (int, type(None)) or not isinstance(method, str) or len(method) > 64:
            self._send({"id": None, "error": "bad_request"})
            return
        try:
            res = self.dispatch(method, req.get("params"), now)
        except Exception:  # noqa: BLE001 - the service's own failure: the episode is not over, the request failed
            self.log.write(kind="internal_error", method=method[:64], tb=traceback.format_exc(limit=12))
            res = self.service_failure()
        if isinstance(res, dict) and "error" in res and set(res) <= {"error", "detail"}:
            msg = dict({"id": rid}, **res)
        else:
            msg = {"id": rid, "result": res}
        self.flush(time.time())
        self._send({"id": rid, "error": "internal"} if self.failed else msg)

    # -- connections
    def accept(self):
        try:
            conn, _ = self.listener.accept()
        except (BlockingIOError, InterruptedError):
            return
        except OSError as e:
            self.log.write(kind="accept_error", err=str(e))
            time.sleep(0.05)
            return
        try:
            peer_uid = struct.unpack("3i", conn.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))[1]
        except OSError:
            peer_uid = -1
        if self.client is not None:
            try:
                conn.settimeout(1.0)
                conn.sendall((json.dumps({"id": None, "error": "busy", "detail": ERRORS["busy"]}) + "\n").encode())
            except OSError:
                pass
            conn.close()
            self.log.write(kind="busy", peer_uid=peer_uid)
            return
        self.conn_seq += 1
        conn.settimeout(float(self.cfg["reply_timeout_s"]))
        self.client = Client(conn, self.conn_seq, peer_uid)
        self.log.write(kind="connect", conn=self.conn_seq, peer_uid=peer_uid)

    def drop(self, why):
        if self.client is None:
            return
        try:
            self.client.sock.close()
        except OSError:
            pass
        self.log.write(kind="disconnect", conn=self.client.cid, why=why)
        self.client = None
        self.flush(time.time(), force=self.dirty)

    def readable(self):
        c = self.client
        try:
            chunk = c.sock.recv(1 << 20)
        except (BlockingIOError, InterruptedError, socket.timeout):
            return
        except OSError as e:
            self.drop("recv failed (%s)" % type(e).__name__)
            return
        if not chunk:
            self.drop("eof")
            return
        c.last_rx = time.time()
        c.buf += chunk
        while self.client is c:
            nl = c.buf.find(b"\n")
            if nl < 0:
                if len(c.buf) >= MAX_LINE:
                    self._send({"id": None, "error": "bad_request", "detail": "a request line is longer than 1 MiB"})
                    self.drop("line too long")
                break
            if nl >= MAX_LINE:
                self._send({"id": None, "error": "bad_request"})
                self.drop("line too long")
                break
            line, c.buf = c.buf[:nl], c.buf[nl + 1:]
            if line.strip():
                self.request(line)

    def serve(self):
        self.listener.setblocking(False)
        while True:
            now = time.time()
            self.windows(now)
            if self.client is not None and now - self.client.last_rx > float(self.cfg["idle_s"]):
                self.drop("idle")
            wait = 60.0
            if self.started and not self.ended:
                wait = min(wait, self.graded_deadline() - now)
            if not self.failed and not self.started and not self.state.get("frozen"):
                wait = min(wait, self.prep_deadline() - now)
            if self.dirty:
                wait = min(wait, self.last_write + float(self.cfg["record_interval_s"]) - now)
            if self.client is not None:
                wait = min(wait, self.client.last_rx + float(self.cfg["idle_s"]) - now)
            socks = [self.listener] + ([self.client.sock] if self.client is not None else [])
            try:
                ready, _, _ = select.select(socks, [], [], max(0.0, wait))
            except InterruptedError:
                continue
            if self.listener in ready:
                self.accept()
            if self.client is not None and self.client.sock in ready:
                self.readable()
            self.flush(time.time())


def run_worker(cfg, acct, listener, ready_fd, snap_pipe):
    """Forked from the supervisor as root: read the episode, check the cell, drop privileges, load the modules,
    serve."""
    _set_comm("curtaingrd-wkr")
    os.umask(0o077)
    store = Store(cfg["record_dir"])
    log = Log(store.path("service.log"), cfg["max_log_bytes"])
    os.fchown(log.fd, acct.pw_uid, acct.pw_gid)
    try:
        ep = read_episode(cfg)
        state = store.read_json("state.json")
        if not isinstance(state, dict) or "service_started" not in state:
            # fail closed: without its state the service cannot tell a start from none, so nothing can start
            log.write(kind="state_unreadable")
            state = {"version": 1, "service_started": 0.0, "started": False, "ended": False, "worker_starts": 0,
                     "state_lost": True}
        fresh = not state.get("started") and not state.get("ended") and not state.get("state_lost") \
            and not state.get("frozen")
        check_cell(cfg)
        os.environ["TMPDIR"] = cfg["work_dir"]
        os.environ["HOME"] = cfg["work_dir"]
        # -- the privilege drop (irreversible)
        os.chdir("/")
        os.setgroups([])
        os.setgid(acct.pw_gid)
        os.setuid(acct.pw_uid)
        try:
            os.setuid(0)
            raise RuntimeError("the privilege drop is reversible")
        except PermissionError:
            pass
        _prctl(PR_SET_DUMPABLE, 0)
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
        sec_ok = seccomp_selftest()
        if not sec_ok:
            raise RuntimeError("seccomp self-test failed: an inet socket could be created")
        mods = None
        if fresh:
            mods = import_cell(cfg)
        episode = GradedEpisode(cfg, ep, store, log, listener, mods, state, snap_pipe)
        episode.begin()
        log.write(kind="worker_ready", uid=os.getuid(), gid=os.getgid(), seccomp_inet_blocked=sec_ok, fresh=fresh,
                  worker_starts=state.get("worker_starts"), service_version=SERVICE_VERSION)
    except Exception:  # noqa: BLE001
        log.write(kind="worker_start_failed", tb=traceback.format_exc(limit=30))
        os.write(ready_fd, b"F")
        os._exit(1)
    os.write(ready_fd, b"R")
    os.close(ready_fd)
    try:
        episode.serve()
    except Exception:  # noqa: BLE001
        episode.service_failure()
        log.write(kind="worker_crashed", tb=traceback.format_exc(limit=30))
    os._exit(1)


# ---------------------------------------------------------------------------------------------- supervisor (root)
def _close_fds(keep):
    for fd in range(3, 1024):
        if fd not in keep:
            try:
                os.close(fd)
            except OSError:
                pass


def run_supervisor(cfg, acct, agent, notify_fd):
    """Root, never reads episode.json, never accepts a connection: binds the socket, forks and restarts the worker."""
    _set_comm("curtaingrd-sup")
    os.umask(0o077)
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    sup_log = Log(os.path.join(cfg["record_dir"], "supervisor.log"), cfg["max_log_bytes"])
    try:
        install_unix_only_seccomp()
    except OSError as exc:
        sup_log.write(kind="seccomp_install_failed", err=str(exc))
        os.write(notify_fd, b"F")
        os._exit(1)
    try:
        trim_capabilities()
        caps = True
    except OSError as exc:
        caps = False
        sup_log.write(kind="capability_trim_failed", err=str(exc))
    sock_path = cfg["socket"]
    if os.path.lexists(sock_path):
        os.unlink(sock_path)
    listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    listener.bind(sock_path)
    os.chmod(sock_path, 0o666)
    os.chown(sock_path, acct.pw_uid, acct.pw_gid)
    listener.listen(16)
    sup_log.write(kind="supervisor_start", seccomp=True, caps_trimmed=caps, service_version=SERVICE_VERSION)
    stopping = {"flag": False, "child": None}

    def on_term(signum, frame):
        stopping["flag"] = True
        if stopping["child"]:
            try:
                os.kill(stopping["child"], signal.SIGKILL)
            except ProcessLookupError:
                pass

    signal.signal(signal.SIGTERM, on_term)
    signal.signal(signal.SIGINT, on_term)
    signal.signal(signal.SIGHUP, signal.SIG_IGN)
    restarts, first = 0, True
    while not stopping["flag"]:
        r, w = os.pipe()
        qr, qw = os.pipe()                            # worker -> supervisor: freeze requests (one byte)
        ar, aw = os.pipe()                            # supervisor -> worker: the freeze's result (one JSON line)
        pid = os.fork()
        if pid == 0:
            for fd in (r, qr, aw):
                os.close(fd)
            sup_log.close()
            if notify_fd is not None:
                try:
                    os.close(notify_fd)
                except OSError:
                    pass
            signal.signal(signal.SIGTERM, signal.SIG_DFL)
            signal.signal(signal.SIGINT, signal.SIG_DFL)
            run_worker(cfg, acct, listener, w, (qw, ar))
            os._exit(1)
        for fd in (w, qw, ar):
            os.close(fd)
        stopping["child"] = pid
        status = b""
        try:
            status = os.read(r, 1)
        except OSError:
            pass
        os.close(r)
        if first:
            first = False
            if notify_fd is not None:
                try:
                    os.write(notify_fd, b"R" if status == b"R" else b"F")
                    os.close(notify_fd)
                except OSError:
                    pass
                notify_fd = None
        code = _serve_worker_requests(cfg, agent.pw_uid, pid, qr, aw, sup_log)
        for fd in (qr, aw):
            os.close(fd)
        stopping["child"] = None
        sup_log.write(kind="worker_exit", worker=pid, status=code, ready=status == b"R")
        if stopping["flag"]:
            break
        if status != b"R":
            Store(cfg["record_dir"]).write_json("service_error.json", {"task_error": True})
            break
        restarts += 1
        if restarts > int(cfg["max_restarts"]):
            Store(cfg["record_dir"]).write_json("service_error.json", {"task_error": True})
            sup_log.write(kind="restart_limit_reached", restarts=restarts - 1)
            break
        time.sleep(0.5)
    try:
        listener.close()
        if os.path.lexists(sock_path):
            os.unlink(sock_path)
    except OSError:
        pass
    sup_log.write(kind="supervisor_exit", restarts=restarts)
    os._exit(0)




def _init_state(cfg, acct):
    """state.json at the service's first start: when it started (the start window counts from here), no start yet; and
    the reserve that keeps room for the window-close record."""
    store = Store(cfg["record_dir"])
    if os.path.lexists(store.path("state.json")):
        return
    store.write_json("state.json", {"version": 1, "service_started": time.time(), "started": False, "ended": False,
                                    "start_wall": None, "end_reason": None, "worker_starts": 0,
                                    "prep_s": cfg["prep_s"], "graded_s": cfg["graded_s"]})
    os.chown(store.path("state.json"), acct.pw_uid, acct.pw_gid)
    store.write_bytes("reserve", b"\0" * int(cfg["reserve_bytes"]))
    os.chown(store.path("reserve"), acct.pw_uid, acct.pw_gid)


def start(config_path):
    if os.geteuid() != 0:
        print("graded service: must be started as root (environment/setup/setup.sh)", file=sys.stderr)
        return 2
    try:
        cfg = load_config(config_path)
        acct, agent = _account(cfg)
        os.umask(0o077)
        sockdir = os.path.dirname(cfg["socket"])
        os.makedirs(os.path.dirname(sockdir), exist_ok=True)
        _secure_dir(sockdir, 0o755, 0, 0)
        _secure_dir(cfg["work_dir"], 0o700, acct.pw_uid, acct.pw_gid)    # the worker's HOME and TMPDIR
        parent = os.path.dirname(cfg["record_dir"].rstrip("/"))
        os.makedirs(parent, exist_ok=True)
        pst = os.lstat(parent)
        if pst.st_uid != 0 or (pst.st_mode & 0o022) or not stat.S_ISDIR(pst.st_mode):
            raise RuntimeError("%s must be a root-owned directory nobody else can write" % parent)
        _secure_dir(cfg["record_dir"], 0o700, acct.pw_uid, acct.pw_gid)
        _init_state(cfg, acct)
    except Exception as exc:  # noqa: BLE001
        print("graded service: configuration error: %s: %s" % (type(exc).__name__, exc), file=sys.stderr)
        return 1
    r, w = os.pipe()
    pid = os.fork()
    if pid == 0:
        os.close(r)
        os.setsid()
        if os.fork() > 0:
            os._exit(0)
        devnull = os.open(os.devnull, os.O_RDWR)
        for fd in (0, 1, 2):
            os.dup2(devnull, fd)
        if devnull > 2:
            os.close(devnull)
        _close_fds({w})
        os.chdir("/")
        for k in list(os.environ):
            if k not in ("PATH", "LANG", "HOME", "LD_LIBRARY_PATH", "NVIDIA_DRIVER_CAPABILITIES", "MUJOCO_GL", "VIRTUAL_ENV"):
                del os.environ[k]
        try:
            run_supervisor(cfg, acct, agent, w)
        except Exception:  # noqa: BLE001
            try:
                Log(os.path.join(cfg["record_dir"], "supervisor.log"), cfg["max_log_bytes"]).write(
                    kind="supervisor_crashed", tb=traceback.format_exc(limit=20))
            except Exception:  # noqa: BLE001
                pass
        finally:
            os._exit(1)
    os.close(w)
    os.waitpid(pid, 0)
    deadline = time.monotonic() + float(cfg["start_timeout_s"])
    status = b""
    while time.monotonic() < deadline:
        ready, _, _ = select.select([r], [], [], max(0.0, deadline - time.monotonic()))
        if ready:
            status = os.read(r, 1)
            break
    os.close(r)
    if status == b"R":
        print("graded service: ready (socket %s)" % cfg["socket"], file=sys.stderr)
        return 0
    print("graded service: failed to start (details in %s/service.log)" % cfg["record_dir"], file=sys.stderr)
    return 1


def main(argv=None):
    ap = argparse.ArgumentParser(description="the graded episode's service (start as root from environment/setup/setup.sh)")
    ap.add_argument("--config", required=True)
    args = ap.parse_args(argv)
    return start(args.config)


if __name__ == "__main__":
    sys.exit(main())
