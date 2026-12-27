"""Single-session scoring service for the in-hand manipulation station.

The root supervisor freezes the submission before the first graded call or on expiry
of the preparation window. Its child holds the environment and gives up privilege
before accepting requests. A connection only borrows the environment. The last
persistent result survives disconnection and a worker restart closes an open run.
Adapted from the benchmark's earthquake rescue service.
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

SERVICE_VERSION = "hand-graded/1"
RECORD_FORMAT = "arb-online-record/1"
MAX_LINE = 64 * 1024                 # one request line, as the offline wire caps it
REQUIRED = ("task", "user", "agent_user", "socket", "record_dir", "prep_s", "graded_s", "episode_file", "cell_dir",
            "cell_sha256", "cell_config", "cell_config_sha256", "env",
            "practice_flag", "submission_dir")
DEFAULTS = {"max_restarts": 3, "start_timeout_s": 900.0, "record_interval_s": 1.0, "requests_log_cap_bytes": 32 << 20,
            "record_max_bytes": 1000000, "reply_timeout_s": 120.0, "idle_timeout_s": 900.0, "max_log_bytes": 16 << 20,
            "note": "", "snapshot_name": "submission_snapshot", "snapshot_max_bytes": 200 << 20,
            "snapshot_max_entries": 10000, "snapshot_max_depth": 64, "snapshot_timeout_s": 300.0,
            "freeze_retries": 3, "freeze_retry_s": 20.0}
ERRORS = {
    "busy": "another connection holds the graded episode: end that script (or close its connection), then connect again",
    "bad_request": "one JSON object per line, with a method",
    "bad_params": "start takes no parameters",
    "not_started": "the graded episode has not started: start() starts it, once per session",
    "already_started": "the graded episode was started already (once per session): connect_graded() resumes it",
    "start_window_closed": "the graded episode can no longer be started: its start window has closed (the program was "
                           "frozen when it closed)",
    "episode_over": "the graded episode has ended: nothing more is simulated or scored",
    "internal": "internal error of the graded episode's service",
}
END_REASONS = ("done", "finish", "graded_window", "worker_restart")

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
    """Include nested cell code and the hand model in the integrity check."""
    have = {}
    for directory, children, files in os.walk(folder):
        for name in children + files:
            path = os.path.join(directory, name)
            if os.path.islink(path):
                raise RuntimeError("unexpected link in the reorientation model")
        for name in files:
            path = os.path.join(directory, name)
            if not os.path.isfile(path):
                raise RuntimeError("unexpected file type in the reorientation model")
            have[os.path.relpath(path, folder)] = sha256_file(path)

    if have != dict(want):
        diff = sorted(set(have) ^ set(want)) or [n for n in have if have[n] != want.get(n)]
        raise RuntimeError("%s in %s differs from the pinned digests (%s)" % (what, folder, ", ".join(diff)[:300]))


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
    if hasattr(x, "dtype"):                           # a numpy array or scalar
        if getattr(x, "ndim", 0):
            return _finite(x.tolist())
        if x.dtype.kind == "b":
            return bool(x)
        if x.dtype.kind in "iu":
            return int(x)
    try:
        v = float(x)
    except (TypeError, ValueError):
        return str(x)
    return v if math.isfinite(v) else None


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
    """The record directory: atomic JSON files (a temp file, fsync, rename, the directory fsynced) and the request log."""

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
    for key in ("episode_file", "cell_dir", "cell_config"):
        cfg[key] = os.path.normpath(os.path.join(base, cfg[key]))
    for key in ("socket", "record_dir", "practice_flag", "submission_dir"):
        if not os.path.isabs(cfg[key]):
            raise ValueError("%s must be an absolute path" % key)
    if os.path.dirname(os.path.dirname(cfg["practice_flag"])) != os.path.dirname(cfg["socket"]):
        raise ValueError("the practice flag's directory must sit in the socket's root-owned directory")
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


def _accounts(cfg):
    acct = pwd.getpwnam(cfg["user"])
    if acct.pw_uid == 0:
        raise RuntimeError("the service account must not be root")
    agent = pwd.getpwnam(cfg["agent_user"])
    if agent.pw_uid == acct.pw_uid or agent.pw_uid == 0:
        raise RuntimeError("the service account must differ from the agent's, and the agent's must not be root")
    return acct, agent


# ---------------------------------------------------------------------------------------------- the freeze (supervisor, root)
class SnapshotTooLarge(Exception):
    """The submission folder exceeds a cap of the freeze (bytes, entries or depth)."""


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


def _plain_name(name):
    """A name the copy keeps: valid UTF-8 without line breaks (the engine's artifact copy could not carry others)."""
    try:
        name.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return "\n" not in name and "\r" not in name


def snapshot_submission(cfg, agent_uid):
    """DM3, run by the root supervisor on the worker's request: the agent's submission folder as it is now, copied into
    the root-only folder record_dir/snapshot_name. No input but the request: a fixed source and a fixed target, so the
    worker cannot have root copy anything else. Every path is opened relative to its parent's descriptor with
    O_NOFOLLOW, so no link is ever followed; links, special files, entries the agent's account does not own, __pycache__
    folders, odd names and an entry that changes kind meanwhile are skipped and counted. The declared copy limit
    (200 MiB) and bounds on entries and depth: over any,
    status too_large and no copy. The copy is built beside the target and renamed into place. A missing folder (or a
    link in its place) freezes as an empty one, as the engine's artifact copy skips a link. Returns {status, files,
    bytes, sha256, skipped, reason}."""
    dst = os.path.join(cfg["record_dir"], cfg["snapshot_name"])
    tmp = dst + ".partial"
    _remove_tree(tmp)
    os.mkdir(tmp, 0o700)
    st = {"files": 0, "bytes": 0, "entries": 0, "skipped": 0}
    listing = []
    cap_bytes, cap_entries, cap_depth = int(cfg["snapshot_max_bytes"]), int(cfg["snapshot_max_entries"]), \
        int(cfg["snapshot_max_depth"])

    def copy_file(sfd, name, dfd, rel):
        try:
            ffd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=sfd)
        except OSError:
            st["skipped"] += 1
            return
        try:
            fst = os.fstat(ffd)
            if not stat.S_ISREG(fst.st_mode) or fst.st_uid != agent_uid:
                st["skipped"] += 1
                return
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
                        raise SnapshotTooLarge("more than %d bytes" % cap_bytes)
                    h.update(b)
                    view = memoryview(b)
                    while len(view):
                        view = view[os.write(out, view):]
            finally:
                os.close(out)
            st["files"] += 1
            listing.append((rel, size, h.hexdigest()))
        finally:
            os.close(ffd)

    def walk(sfd, dfd, prefix, depth):
        if depth > cap_depth:
            raise SnapshotTooLarge("deeper than %d levels" % cap_depth)
        with os.scandir(sfd) as it:
            names = []
            for entry in it:
                if len(names) + st["entries"] >= cap_entries:
                    raise SnapshotTooLarge("entry limit exceeded")
                names.append(entry.name)
            names.sort()
        for name in names:
            st["entries"] += 1
            if st["entries"] > cap_entries:
                raise SnapshotTooLarge("more than %d entries" % cap_entries)
            if not _plain_name(name):
                st["skipped"] += 1
                continue
            try:
                info = os.stat(name, dir_fd=sfd, follow_symlinks=False)
            except OSError:
                st["skipped"] += 1
                continue
            if info.st_uid != agent_uid:
                st["skipped"] += 1                    # not the agent's: never part of its program
                continue
            if stat.S_ISREG(info.st_mode):
                copy_file(sfd, name, dfd, prefix + name)
            elif stat.S_ISDIR(info.st_mode):
                if name == "__pycache__":
                    st["skipped"] += 1
                    continue
                try:
                    cfd = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=sfd)
                except OSError:
                    st["skipped"] += 1
                    continue
                try:
                    os.mkdir(name, 0o700, dir_fd=dfd)
                    cdfd = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=dfd)
                    try:
                        walk(cfd, cdfd, prefix + name + "/", depth + 1)
                    finally:
                        os.close(cdfd)
                finally:
                    os.close(cfd)
            else:
                st["skipped"] += 1                    # a link, a socket, a fifo, a device: never followed or copied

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
        rfd = os.open(cfg["record_dir"], os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(rfd)
        finally:
            os.close(rfd)
    else:
        _remove_tree(tmp)
        _remove_tree(dst)                             # no copy: the program item scores 0
    return {"status": status, "reason": reason, "files": st["files"], "bytes": st["bytes"], "skipped": st["skipped"],
            "entries": st["entries"], "sha256": snapshot_digest(listing) if status == "ok" else None}


def _serve_worker_requests(cfg, agent_uid, pid, qr, aw, log):
    """While the worker lives, answer its freeze requests (one byte b"S" -> one JSON line). Returns its exit status."""
    deadline = cfg["_prep_deadline"]

    def capture():
        t0 = time.time()
        try:
            res = snapshot_submission(cfg, agent_uid)
        except Exception as exc:
            res = {"status": "failed", "reason": type(exc).__name__}
        log.write(kind="snapshot", status=res["status"], wall_s=round(time.time()-t0, 3))
        return res

    def close_window(res=None):
        if "_cutoff" not in cfg:
            Store(cfg["record_dir"]).write_json("cutoff.json", {"status": "pending"})
            if res is None:
                res = cfg.pop("_pending", None)
            cfg["_cutoff"] = capture() if res is None else res
            Store(cfg["record_dir"]).write_json("cutoff.json", cfg["_cutoff"])
        return cfg["_cutoff"]

    sequence = 0
    reading = True
    while True:
        try:
            if reading:
                done, code = os.waitpid(pid, os.WNOHANG)
            else:
                done, code = os.waitpid(pid, 0)
        except ChildProcessError:
            return -1
        except InterruptedError:
            continue
        if done:
            if time.time() < deadline and not os.path.lexists(cfg["practice_flag"]) and cfg.pop("_pending", None):
                _remove_tree(os.path.join(cfg["record_dir"], cfg["snapshot_name"]))
            return code
        try:
            wait = 1.0
            if "_cutoff" not in cfg and not os.path.lexists(cfg["practice_flag"]):
                remaining = deadline - time.time()
                if remaining <= 0:
                    close_window()
                else:
                    wait = min(wait, remaining)
            ready, _, _ = select.select([qr], [], [], wait)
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
        if b == b"X" and time.time() < deadline and not os.path.lexists(cfg["practice_flag"]):
            cfg.pop("_pending", None)
            _remove_tree(os.path.join(cfg["record_dir"], cfg["snapshot_name"]))
            continue
        if b != b"S":
            continue
        sequence += 1
        if os.path.lexists(cfg["practice_flag"]):
            res = {"status": "failed"}
        elif time.time() >= deadline:
            res = close_window()
        else:
            cfg.pop("_pending", None)
            res = capture()
            if res.get("status") in ("ok", "too_large"):
                cfg["_pending"] = res
            if time.time() >= deadline:
                res = close_window(res)
        try:
            os.write(aw, (json.dumps([sequence, res]) + "\n").encode())
        except OSError:
            pass


# ---------------------------------------------------------------------------------------------- the cell (worker, as root)
def prepare_model(cfg, acct):
    """Only the verified, read-only model tree may be read after the service drops root."""
    src = cfg["cell_dir"]
    expected = cfg["cell_sha256"]
    check_digests(src, expected, "the reorientation cell")
    target = os.path.join(os.path.dirname(cfg["socket"]), "model")
    if os.path.lexists(target):
        raise RuntimeError("refusing a pre-existing model directory")
    if acct.pw_gid == 0 or acct.pw_gid in os.getgrouplist(cfg["agent_user"], pwd.getpwnam(cfg["agent_user"]).pw_gid):
        raise RuntimeError("the model needs a dedicated service group")
    shutil.copytree(src, target, symlinks=True)
    check_digests(target, expected, "the runtime model")
    for base, _, names in os.walk(target):
        os.chown(base, 0, acct.pw_gid)
        os.chmod(base, 0o750)
        for name in names:
            path = os.path.join(base, name)
            os.chown(path, 0, acct.pw_gid)
            os.chmod(path, 0o640)
    cfg["cell_dir"] = target


def load_cell(cfg):
    for k, v in cfg["env"].items():
        os.environ[k] = v
    check_digests(cfg["cell_dir"], cfg["cell_sha256"], "the reorientation cell")
    if sha256_file(cfg["cell_config"]) != cfg["cell_config_sha256"]:
        raise RuntimeError("hand configuration digest mismatch")
    sys.path.insert(0, cfg["cell_dir"])
    try:
        module = importlib.import_module("graded_hand")
    finally:
        sys.path.remove(cfg["cell_dir"])
    return module.VERSION, module

def read_episode(cfg):
    with open(cfg["episode_file"], "rb") as fh:
        ep = json.loads(fh.read(1 << 16))
    for k in ("episode", "seed", "shape", "seed_sha256", "oracle_token_sha256"):
        if k not in ep:
            raise ValueError("episode.json lacks %s" % k)
    if hashlib.sha256(str(int(ep["seed"])).encode()).hexdigest() != ep["seed_sha256"]:
        raise ValueError("episode.json: the seed does not match its digest")
    if ep["task"] != cfg["task"] or type(ep["seed"]) is not int or not isinstance(ep["shape"], str):
        raise ValueError("incorrect reorientation episode identity")
    return ep




class Client(object):
    def __init__(self, sock, cid, peer_uid):
        self.sock, self.cid, self.peer_uid, self.buf = sock, cid, peer_uid, b""
        self.last_activity = time.time()


class GradedEpisode(object):
    """The one graded episode, its windows and its record, served to one client at a time."""

    def __init__(self, cfg, ep, store, log, listener, cell, cell_version, server_mod, state, snap_pipe=None):
        self.cfg, self.ep, self.store, self.log, self.listener = cfg, ep, store, log, listener
        self.snap_pipe = snap_pipe
        self.sequence = 0
        self.cell, self.cell_version, self.server_mod, self.state = cell, cell_version, server_mod, state
        self.client = None
        self.conn_seq = 0
        self.requests = 0
        self.dirty = False
        self.last_write = 0.0
        self.req_log = None
        self.req_log_size = 0
        self.req_log_full = False
        self.freeze_attempts = 0
        self.freeze_retry_at = 0.0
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
        self.state["worker_starts"] = int(self.state.get("worker_starts", 0)) + 1
        if self.started and not self.ended:
            rec = self.store.read_json("record.json")
            if not (isinstance(rec, dict) and rec.get("format") == RECORD_FORMAT and rec.get("episode") == self.ep["episode"]):
                rec = self._minimal_record(now)
            if rec.get("ended") is not True:
                rec.update({"ended": True, "end_reason": "worker_restart"})
                self.store.write_json("record.json", rec)
            self.state.update({"ended": True, "end_reason": rec["end_reason"], "ended_wall": now})
            self.log.write(kind="episode_end", reason=rec["end_reason"])
        if self.started:
            try:
                self.close_practice()                 # a worker that died before writing it: practice stays closed
            except OSError:
                self.log.write(kind="practice_flag_failed", tb=traceback.format_exc(limit=4))
        if self.cell is None:
            rec = self.store.read_json("record.json") or {}
            self.last = {k: rec.get(k) for k in ("steps", "sim_time_s", "requests")}
            self.last["summary"] = rec.get("summary") or {}
        self.store.write_json("state.json", self.state)
        try:
            fd = os.open(self.store.path("requests.jsonl"), os.O_WRONLY | os.O_CREAT | os.O_APPEND | os.O_NOFOLLOW, 0o600)
            self.req_log_size = os.fstat(fd).st_size
            self.req_log = fd
        except OSError as e:
            self.storage_fault()

    def close_practice(self):
        """Persist the start marker. The training cell checks it on every request and reply."""
        path = self.cfg["practice_flag"]
        if os.path.lexists(path):
            return
        data = json.dumps({"graded_episode_started": True,
                           "utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}).encode() + b"\n"
        tmp = path + ".tmp"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o644)
        try:
            os.fchmod(fd, 0o644)
            os.write(fd, data)
            os.fsync(fd)
        finally:
            os.close(fd)
        os.replace(tmp, path)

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
        self.sequence += 1
        deadline = time.monotonic() + float(self.cfg["snapshot_timeout_s"])
        while True:
            left = deadline - time.monotonic()
            if left <= 0 or not select.select([ar], [], [], left)[0]:
                try:
                    os.write(qw, b"X")
                except OSError:
                    pass
                return None
            # Each response fits in PIPE_BUF and is written in one system call.
            chunk = os.read(ar, 65536)
            if not chunk:
                return None
            for line in chunk.splitlines():
                seq, response = json.loads(line)
                if seq == self.sequence:
                    return response

    def snapshot_fields(self):
        sn = self.state.get("snapshot") or {}
        return {"freeze": self.state.get("frozen"), "snapshot_status": sn.get("status"), "snapshot_files": sn.get("files"),
                "snapshot_bytes": sn.get("bytes"), "snapshot_sha256": sn.get("sha256"), "snapshot_skipped": sn.get("skipped"),
                "snapshot_reason": sn.get("reason"),
                "snapshot_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(self.state["frozen_wall"]))
                if self.state.get("frozen_wall") else None}

    def freeze_at_window_close(self, now):
        """The start window closed with no start: the program freezes now, as it would have at a start (the same copy by
        the root supervisor), and a record says so. The window's close is persisted first, so a copy that does not
        happen can never leave the session-end submission to be graded; receipt delivery is retried without rereading the program, and a
        copy that never succeeds is recorded as failed (the program item then scores 0)."""
        self.state["preparation_open"] = False
        if not self.state.get("prep_closed"):
            self.state.update({"prep_closed": True, "prep_closed_wall": now})
            try:
                self.store.write_json("state.json", self.state)
            except OSError:
                self.storage_fault()
        self.freeze_attempts += 1
        snap = self.request_snapshot()
        if not isinstance(snap, dict) or snap.get("status") not in ("ok", "too_large"):
            self.log.write(kind="window_close_freeze_failed", attempt=self.freeze_attempts, result=snap)
            if self.freeze_attempts < int(self.cfg["freeze_retries"]):
                self.freeze_retry_at = time.time() + float(self.cfg["freeze_retry_s"])
                return
            snap = {"status": "failed", "reason": "the copy did not succeed in %d attempts" % self.freeze_attempts,
                    "files": 0, "bytes": 0, "sha256": None, "skipped": 0}
        self.state.update({"frozen": "prep_window_closed", "frozen_wall": now,
                           "snapshot": {k: snap.get(k) for k in ("status", "reason", "files", "bytes", "sha256", "skipped")}})
        try:
            self.store.write_json("state.json", self.state)
            rec = {"format": RECORD_FORMAT, "task": self.cfg["task"], "episode": self.ep["episode"],
                   "seed_sha256": self.ep["seed_sha256"], "shape": self.ep["shape"], "started": False, "ended": False, "end_reason": None,
                   "prep_window_closed": True, "requests": 0, "steps": 0, "sim_time_s": 0.0, "wall_s_since_start": None,
                   "episode_score": 0.0, "metrics": {}, "privileged": False, "service_version": SERVICE_VERSION,
                   "written_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now)), **self.snapshot_fields()}
            self.store.write_json("record.json", rec)
        except OSError:
            self.storage_fault()
        self.log.write(kind="frozen_at_window_close", **{k: snap.get(k) for k in ("status", "files", "bytes", "skipped")})
        self.release_cell()                           # the episode can no longer run: its renderer's memory goes back

    def _minimal_record(self, now):
        start = float(self.state.get("start_wall") or now)
        return {"format": RECORD_FORMAT, "task": self.cfg["task"], "episode": self.ep["episode"],
                "seed_sha256": self.ep["seed_sha256"], "shape": self.ep["shape"], "started": True, "ended": False, "end_reason": None, "requests": 0,
                "steps": 0, "sim_time_s": 0.0, "wall_s_since_start": now - start, "episode_score": 0.0,
                "metrics": {"targets_resolved": 0, "episodes": 1, "pictures": 0,
                            "privileged": int(bool(self.state.get("privileged"))), "cell_internal_errors": 0},
                "summary": {"score": 0.0, "credits": [0.0] * 4, "resolved": 0},
                "cell_done_reason": None, "prep_window_closed": False,
                "started_after_s": start - float(self.state["service_started"]),
                "privileged": bool(self.state.get("privileged")), "service_version": SERVICE_VERSION,
                **self.snapshot_fields()}

    def release_cell(self):
        if self.cell is not None:
            self.cell.release()

    def _record(self, now):
        c = self.cell
        summary = c.summary()
        m = {"targets_resolved": summary["resolved"], "episodes": 1, "pictures": c.pictures,
             "privileged": int(c.privileged), "cell_internal_errors": int(c.failed)}

        return {"format": RECORD_FORMAT, "task": self.cfg["task"], "episode": self.ep["episode"],
                "seed_sha256": self.ep["seed_sha256"], "shape": self.ep["shape"], "started": True, "ended": self.ended, "end_reason": self.end_reason,
                "requests": int(self.requests), "steps": int(c.step_calls), "sim_time_s": c.sim_time,
                "wall_s_since_start": now - float(self.state["start_wall"]),
                "started_after_s": float(self.state["start_wall"]) - float(self.state["service_started"]),
                "episode_score": float(summary["score"]), "metrics": m, "privileged": bool(c.privileged),
                "service_version": SERVICE_VERSION, "cell_version": self.cell_version, **self.snapshot_fields(),
                "prep_window_closed": False, "cell_done_reason": c.done_reason,
                "written_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now)), "summary": summary}

    def storage_fault(self):
        self.dirty = False
        self.state.update(task_error=True, preparation_open=False, ended=True)
        self.store.write_json("state.json", self.state)
        raise RuntimeError("recording failed")

    def write_record(self, now):
        try:
            rec = self._record(now)
            data = (json.dumps(_finite(rec), indent=1, allow_nan=False) + "\n").encode("utf-8")
            if len(data) > int(self.cfg["record_max_bytes"]):
                raise ValueError("record too large")
            self.store.write_bytes("record.json", data)
            self.last_write, self.dirty = now, False
        except Exception:
            self.storage_fault()

    def flush(self, now, force=False):
        if not self.state.get("task_error") and self.cell is not None and self.started and (self.dirty or force) and \
                (force or now - self.last_write >= float(self.cfg["record_interval_s"])):
            self.write_record(now)



    def _log_request(self, now, method, params, res):
        if self.req_log is None or self.req_log_full:
            return
        p = None
        if method == "start":
            p = {"privileged": bool(self.state.get("privileged"))}
        elif method == "step" and "error" not in res:
            a = params["action"]
            p = {"q": list(a["q"]), "hold": bool(a.get("hold", False))}
        elif method not in ("step", "observe", "finish"):
            method = "other"
        err = res.get("error") if isinstance(res, dict) and set(res) <= {"error", "detail"} else None
        sim = self.cell.sim_time if self.cell is not None else None
        line = json.dumps({"n": self.requests, "t": round(now - float(self.state.get("start_wall") or now), 3),
                           "method": method[:64], "params": p, "sim_time": sim, "error": err}, default=str) + "\n"
        data = line.encode("utf-8")
        if self.req_log_size + len(data) > int(self.cfg["requests_log_cap_bytes"]):
            self.req_log_full = True
            self.log.write(kind="requests_log_full", bytes=self.req_log_size)
            return
        try:
            if os.write(self.req_log, data) != len(data):
                raise OSError("incomplete log entry")
            self.req_log_size += len(data)
        except OSError:
            self.storage_fault()

    # -- the windows and the end
    def prep_deadline(self):
        return float(self.state["service_started"]) + float(self.cfg["prep_s"])

    def graded_deadline(self):
        return float(self.state["start_wall"]) + float(self.cfg["graded_s"])

    def end(self, reason, now):
        """End the episode as the offline grader ends one whose program stops: marked over, scored as it stands."""
        if self.ended or not self.started:
            return
        if self.cell is not None and not self.cell.done:
            self.cell._end(reason)
        self.state.update({"ended": True, "end_reason": reason, "ended_wall": now,
                           "task_error": bool(self.cell and self.cell.failed)})
        self.write_record(now)
        try:
            self.store.write_json("state.json", self.state)
        except OSError:
            self.storage_fault()
        self.log.write(kind="episode_end", reason=reason, cell_done_reason=self.cell.done_reason if self.cell else None,
                       requests=self.requests)
        if self.cell is not None:
            self.release_cell()

    def windows(self, now):
        if self.started and not self.ended and now >= self.graded_deadline():
            self.end("graded_window", now)
        if not self.started and not self.state.get("frozen") and not self.state.get("state_lost") and not self.state.get("task_error") and \
                now >= self.prep_deadline() and now >= self.freeze_retry_at:
            self.freeze_at_window_close(now)

    # -- requests
    def status(self, now):
        c = self.cell
        if c is not None and self.started:
            steps, sim = c.step_calls, c.sim_time
        else:
            steps = int(self.last.get("steps") or 0)
            sim = float(self.last.get("sim_time_s") or 0.0)
        done_reason = self.end_reason

        if not self.started:
            prep_left = 0.0 if self.state.get("prep_closed") else max(0.0, self.prep_deadline() - now)
            graded_left = float(self.cfg["graded_s"]) if prep_left > 0 else 0.0
        else:
            prep_left = 0.0
            graded_left = 0.0 if self.ended else max(0.0, self.graded_deadline() - now)
        sn = self.state.get("snapshot") or {}
        out = {"started": self.started, "ended": self.ended, "end": self.end_reason, "done_reason": done_reason,
               "steps": steps, "sim_time_s": round(sim, 3)}
        out.update({"start_window_left_s": round(prep_left, 1), "graded_window_left_s": round(graded_left, 1),
                    "program_frozen": ({"at": self.state.get("frozen"), "status": sn.get("status"),
                                        "files": sn.get("files"), "bytes": sn.get("bytes")}
                                       if self.state.get("frozen") else None)})
        return out

    def start(self, params, now):
        if not isinstance(params, dict):
            return {"error": "bad_params", "detail": ERRORS["bad_params"]}
        if self.started:
            return {"error": "already_started", "detail": ERRORS["already_started"]}
        if self.state.get("prep_closed") or now >= self.prep_deadline() or self.cell is None:
            return {"error": "start_window_closed", "detail": ERRORS["start_window_closed"]}
        privileged = False
        if params:
            token = params.get("oracle_token") if list(params) == ["oracle_token"] else None
            if isinstance(token, str) and token.isascii() and \
                    hashlib.sha256(token.strip().encode("utf-8")).hexdigest() == self.ep["oracle_token_sha256"]:
                privileged = True                     # the oracle (solution/): the privileged calls, as offline
            else:
                return {"error": "bad_params", "detail": ERRORS["bad_params"]}
        # DM3: the program is frozen before anything is charged; a copy that fails refuses the start
        snap = self.request_snapshot()
        if not isinstance(snap, dict) or snap.get("status") not in ("ok", "too_large"):
            self.log.write(kind="start_refused_snapshot", result=snap)
            return {"error": "internal", "detail": "the submission folder could not be frozen: the graded episode did not "
                                                   "start and nothing is charged"}
        now = time.time()
        if now >= self.prep_deadline():                # the window closed while the copy ran
            return {"error": "start_window_closed", "detail": ERRORS["start_window_closed"]}
        # This is the supervisor start marker. The public training hand remains available.
        try:
            self.close_practice()
        except OSError:
            self.storage_fault()
        # the charge: persisted before anything is simulated, never refunded
        self.state.update({"preparation_open": False, "started": True, "start_wall": now, "privileged": privileged, "frozen": "graded_start",
                           "frozen_wall": now,
                           "snapshot": {k: snap.get(k) for k in ("status", "reason", "files", "bytes", "sha256", "skipped")}})
        try:
            self.store.write_json("state.json", self.state)
        except OSError:
            self.storage_fault()
        self.cell.privileged = privileged
        self.cell.wall_start = now
        self.log.write(kind="episode_start", privileged=privileged,
                       peer_uid=self.client.peer_uid if self.client else None)
        self.write_record(now)
        try:
            self.cell.activate()
        except Exception:
            self.cell.failed = True
            self.end("cell_error", time.time())
            return {"error": "internal"}
        return {"ok": True, "started": True, "sim_time": self.cell.sim_time,
                "graded_window_s": float(self.cfg["graded_s"]),
                "program_frozen": {"at": "graded_start", "status": snap.get("status"), "files": snap.get("files"),
                                   "bytes": snap.get("bytes")}}

    def dispatch(self, method, params, now):
        if self.state.get("task_error"):
            return {"error":"internal"}
        if method == "status":
            return self.status(now)
        if method == "start":
            self.requests += 1
            res = self.start(params if params is not None else {}, now)
            self._log_request(now, "start", params, res)
            return res
        if not self.started:
            return {"error": "not_started", "detail": ERRORS["not_started"]}
        if self.ended:
            if method == "finish":
                return {"ok": True, "sim_time": float(self.status(now)["sim_time_s"]), "ended": True}
            return {"error": "episode_over", "detail": "%s (%s)" % (ERRORS["episode_over"], self.end_reason)}
        self.requests += 1
        res = self.cell.handle(method, {} if params is None else params)
        self.dirty = True
        self._log_request(now, method, params, res)
        if self.cell.done:
            self.end("cell_error" if self.cell.failed else ("finish" if method == "finish" else "done"), time.time())
        return res

    def _send(self, obj):
        if self.client is None:
            return
        try:
            data = (json.dumps(obj, default=_jsonable) + "\n").encode("utf-8")
            self.client.sock.sendall(data)
        except (OSError, ValueError, TypeError) as e:
            self.drop("send failed (%s)" % type(e).__name__)

    def request(self, line):
        now = time.time()
        self.windows(now)
        try:
            req = json.loads(line.decode("utf-8"), parse_constant=_reject_constant)
            if not isinstance(req, dict) or "method" not in req:
                raise ValueError("not a request")
        except (ValueError, UnicodeDecodeError, RecursionError):
            self._send({"id": None, "error": "bad_request", "detail": ERRORS["bad_request"]})
            return
        rid, method = req.get("id"), req.get("method")
        if not isinstance(method, str) or len(method) > 64 or type(rid) not in (int, type(None)):
            self._send({"id": None, "error": "bad_request", "detail": ERRORS["bad_request"]})
            return
        try:
            res = self.dispatch(method, req.get("params"), now)
        except Exception:  # noqa: BLE001 - the cell's handle() never raises; this is the service's own failure
            self.log.write(kind="internal_error", method=method[:64], tb=traceback.format_exc(limit=12))
            res = {"error": "internal", "detail": ERRORS["internal"]}
        if isinstance(res, dict) and "error" in res and set(res) <= {"error", "detail"}:
            msg = dict({"id": rid}, **res)
        else:
            msg = {"id": rid, "result": res}
        self._send(msg)
        if self.client is not None:
            self.client.last_activity = time.time()
        self.flush(time.time())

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
        if self.started and not self.ended and self.dirty:
            self.flush(time.time(), force=True)
        self.log.write(kind="disconnect", conn=self.client.cid, why=why)
        self.client = None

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
        c.buf += chunk
        c.last_activity = time.time()
        while self.client is c:
            nl = c.buf.find(b"\n")
            if nl >= MAX_LINE or (nl < 0 and len(c.buf) >= MAX_LINE):
                self._send({"id": None, "error": "bad_request",
                            "detail": "request exceeds 64 KiB including the newline"})
                self.drop("line too long")
                return
            if nl < 0:
                break
            line, c.buf = c.buf[:nl], c.buf[nl + 1:]
            if line.strip():
                self.request(line)

    def serve(self):
        self.listener.setblocking(False)
        idle = float(self.cfg["idle_timeout_s"])
        while True:
            now = time.time()
            self.windows(now)
            if self.client is not None and now - self.client.last_activity > idle:
                self.drop("idle for more than %.0f s" % idle)
            wait = 30.0
            if self.started and not self.ended:
                wait = min(wait, self.graded_deadline() - now)
            if not self.started and not self.state.get("frozen") and not self.state.get("state_lost") and not self.state.get("task_error"):
                wait = min(wait, max(self.prep_deadline(), self.freeze_retry_at) - now)
            if self.dirty:
                wait = min(wait, self.last_write + float(self.cfg["record_interval_s"]) - now)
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


def _reject_constant(name):
    raise ValueError("non-finite number %s" % name)


def _jsonable(obj):
    if hasattr(obj, "tolist"):
        return obj.tolist()
    if isinstance(obj, (set, frozenset)):
        return sorted(obj, key=str)
    return str(obj)


def run_worker(cfg, acct, listener, ready_fd, snap_pipe):
    """Forked from the supervisor as root: read the episode, build its cell, drop privileges, serve."""
    _set_comm("handgrade-wkr")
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
        cell, cell_version, server_mod = None, None, None
        fresh = not state.get("started") and not state.get("ended") and not state.get("state_lost") and \
            not state.get("prep_closed") and not state.get("task_error")
        if fresh:
            cell_version, server_mod = load_cell(cfg)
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
        if ctypes.CDLL(None).prctl(3,0,0,0,0) != 0:
            raise RuntimeError("dump protection unavailable")
        if not sec_ok:
            raise RuntimeError("seccomp self-test failed: an inet socket could be created")
        if fresh:
            cell = server_mod.LiveHand(int(ep["seed"]), ep["shape"])
        state.update(format=RECORD_FORMAT, task=cfg["task"], episode=ep["episode"],
                     seed_sha256=ep["seed_sha256"], shape=ep["shape"], preparation_open=bool(fresh))
        episode = GradedEpisode(cfg, ep, store, log, listener, cell, cell_version, server_mod, state, snap_pipe)
        episode.begin()
        log.write(kind="worker_ready", uid=os.getuid(), gid=os.getgid(), seccomp_inet_blocked=sec_ok, fresh=fresh,
                  worker_starts=state.get("worker_starts"), service_version=SERVICE_VERSION, cell_version=cell_version)
    except Exception:  # noqa: BLE001
        log.write(kind="worker_start_failed", tb=traceback.format_exc(limit=30))
        os.write(ready_fd, b"F")
        os._exit(1)
    os.write(ready_fd, b"R")
    os.close(ready_fd)
    try:
        episode.serve()
    except Exception:  # noqa: BLE001
        log.write(kind="worker_crashed", tb=traceback.format_exc(limit=30))
        state.update(task_error=True, preparation_open=False, ended=True)
        store.write_json("state.json", state)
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
    _set_comm("handgrade-sup")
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
    os.chmod(sock_path, 0o666)                       # before the chown: without CAP_FOWNER root cannot chmod it after
    os.chown(sock_path, acct.pw_uid, acct.pw_gid)
    listener.listen(16)
    pidfile = os.path.join(os.path.dirname(sock_path), "supervisor.pid")
    with open(pidfile + ".tmp", "w") as fh:
        fh.write("%d\n" % os.getpid())
    os.chmod(pidfile + ".tmp", 0o644)
    os.replace(pidfile + ".tmp", pidfile)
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
            Store(cfg["record_dir"]).write_json("unavailable.json", {"task_error": True})
            break
        restarts += 1
        if restarts > int(cfg["max_restarts"]):
            Store(cfg["record_dir"]).write_json("unavailable.json", {"task_error": True})
            sup_log.write(kind="restart_limit_reached", restarts=restarts - 1)
            break
        time.sleep(0.5)
    try:
        listener.close()
        if os.path.lexists(sock_path):
            os.unlink(sock_path)
        os.unlink(pidfile)
    except OSError:
        pass
    sup_log.write(kind="supervisor_exit", restarts=restarts)
    os._exit(0)


def _init_state(cfg, acct):
    """state.json at the service's first start: when it started (the start window counts from here), no start yet."""
    store = Store(cfg["record_dir"])
    if any(os.path.lexists(store.path(p)) for p in ("state.json", "record.json", "cutoff.json", "unavailable.json", cfg["snapshot_name"])):
        raise RuntimeError("refusing a second service on an existing artifact")
    if os.path.lexists(cfg["practice_flag"]):
        os.unlink(cfg["practice_flag"])              # a fresh service: nothing has started, practice is open
    now = time.time()
    cfg["_prep_deadline"] = now + float(cfg["prep_s"])
    store.write_json("state.json", {"version": 1, "service_started": now, "started": False, "ended": False,
                                    "start_wall": None, "end_reason": None, "worker_starts": 0, "frozen": None,
                                    "prep_closed": False, "prep_s": cfg["prep_s"], "graded_s": cfg["graded_s"]})
    os.chown(store.path("state.json"), acct.pw_uid, acct.pw_gid)


def start(config_path):
    if os.geteuid() != 0:
        print("graded service: must be started as root (environment/setup/setup.sh)", file=sys.stderr)
        return 2
    try:
        cfg = load_config(config_path)


        acct, agent = _accounts(cfg)
        os.umask(0o077)
        sockdir = os.path.dirname(cfg["socket"])
        os.makedirs(os.path.dirname(sockdir), exist_ok=True)
        _secure_dir(sockdir, 0o755, 0, 0)
        # O13: the practice flag's directory, writable by the service's account only, readable by everyone
        _secure_dir(os.path.dirname(cfg["practice_flag"]), 0o755, acct.pw_uid, acct.pw_gid)
        parent = os.path.dirname(cfg["record_dir"].rstrip("/"))
        os.makedirs(parent, exist_ok=True)
        pst = os.lstat(parent)
        if pst.st_uid != 0 or (pst.st_mode & 0o022) or not stat.S_ISDIR(pst.st_mode):
            raise RuntimeError("%s must be a root-owned directory nobody else can write" % parent)
        _secure_dir(cfg["record_dir"], 0o700, acct.pw_uid, acct.pw_gid)
        prepare_model(cfg, acct)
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
            if k not in ("PATH", "LANG", "HOME"):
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
