"""Files of the service's state directory: atomic writes, capped reads, sealed files, append-only logs.

Every write is atomic: a temporary file beside the target (O_NOFOLLOW, O_EXCL), fsync, rename, fsync of the
directory. Reads never follow a link and refuse anything but a regular file under a size cap.

A sealed file is canonical JSON {"format": "ms-sealed/1", "name": <its name>, "body": <value>, "mac": <hex>} with
mac = HMAC-SHA256(seal key, canonical JSON of the object without "mac"). The name is part of the MAC, so a sealed
file cannot be passed off under another name.
"""

import hashlib
import hmac
import json
import os
import stat
import threading
import time

from .canon import canonical, loads_strict

__all__ = ["atomic_write", "atomic_write_json", "read_bytes", "read_json", "seal", "unseal", "write_sealed",
           "read_sealed", "SealError", "Log", "secure_dir", "fsync_dir", "makedirs_private"]

SEALED_FORMAT = "ms-sealed/1"


def fsync_dir(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def atomic_write(path, data, mode=0o600):
    """Write `data` (bytes) to `path` atomically."""
    d = os.path.dirname(path) or "."
    tmp = os.path.join(d, ".%s.%d.%d.tmp" % (os.path.basename(path), os.getpid(), threading.get_ident() % 100000))
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, mode)
    try:
        view = memoryview(data)
        while len(view):
            view = view[os.write(fd, view):]
        os.fsync(fd)
    except BaseException:
        os.close(fd)
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    os.close(fd)
    os.replace(tmp, path)
    fsync_dir(d)


def atomic_write_json(path, obj, mode=0o600, pretty=True):
    if pretty:
        data = (json.dumps(obj, indent=1, sort_keys=True, allow_nan=False) + "\n").encode("utf-8")
    else:
        data = canonical(obj) + b"\n"
    atomic_write(path, data, mode)


def read_bytes(path, cap, dir_fd=None):
    """The content of a regular file (no link followed), or None when missing, not regular or larger than `cap`."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC, dir_fd=dir_fd)
    except OSError:
        return None
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_size > cap:
            return None
        chunks, total = [], 0
        while True:
            b = os.read(fd, 1 << 20)
            if not b:
                break
            total += len(b)
            if total > cap:
                return None
            chunks.append(b)
        return b"".join(chunks)
    finally:
        os.close(fd)


def read_json(path, cap=4 << 20):
    """A JSON value from a regular file, or None (missing, not regular, too large, not strict JSON)."""
    data = read_bytes(path, cap)
    if data is None:
        return None
    try:
        return loads_strict(data)
    except (ValueError, UnicodeDecodeError):
        return None


class SealError(Exception):
    """A sealed file is missing, malformed, or its MAC does not match."""


def seal(key, name, body):
    obj = {"format": SEALED_FORMAT, "name": str(name), "body": body}
    obj["mac"] = hmac.new(key, canonical(obj), hashlib.sha256).hexdigest()
    return canonical(obj) + b"\n"


def unseal(key, name, data):
    try:
        obj = loads_strict(data, max_depth=48)
    except (ValueError, UnicodeDecodeError):
        raise SealError("not JSON")
    if not isinstance(obj, dict) or set(obj) != {"format", "name", "body", "mac"}:
        raise SealError("not a sealed file")
    if obj["format"] != SEALED_FORMAT or obj["name"] != str(name):
        raise SealError("a sealed file of another name or format")
    mac = obj.pop("mac")
    if not isinstance(mac, str) or not hmac.compare_digest(mac, hmac.new(key, canonical(obj), hashlib.sha256).hexdigest()):
        raise SealError("the seal does not match")
    return obj["body"]


def write_sealed(key, path, name, body, mode=0o600):
    atomic_write(path, seal(key, name, body), mode)


def read_sealed(key, path, name, cap=16 << 20):
    data = read_bytes(path, cap)
    if data is None:
        raise SealError("missing or unreadable")
    return unseal(key, name, data)


class Log(object):
    """Append-only JSON lines (0600), size-capped; a path that is a link or has a second name is refused."""

    def __init__(self, path, cap=16 << 20):
        self.cap = int(cap)
        self.lock = threading.Lock()
        self.fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
        st = os.fstat(self.fd)
        if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1:
            os.close(self.fd)
            raise RuntimeError("%s is not a plain file" % path)
        self.size = st.st_size

    def write(self, **rec):
        rec = dict({"t": round(time.time(), 3), "pid": os.getpid()}, **rec)
        line = (json.dumps(rec, default=str, separators=(",", ":"), sort_keys=True) + "\n").encode("utf-8")
        with self.lock:
            if self.size + len(line) > self.cap:
                return
            try:
                os.write(self.fd, line)
                self.size += len(line)
            except OSError:
                pass

    def chown(self, uid, gid):
        os.fchown(self.fd, uid, gid)

    def close(self):
        try:
            os.close(self.fd)
        except OSError:
            pass


def secure_dir(path, mode, uid=None, gid=None):
    """Create (or check) a directory with exactly `mode`, owned by uid:gid when given; a link or a directory of a
    foreign owner is refused."""
    try:
        os.mkdir(path, mode)
    except FileExistsError:
        pass
    st = os.lstat(path)
    if not stat.S_ISDIR(st.st_mode):
        raise RuntimeError("%s exists and is not a directory" % path)
    if uid is not None:
        if st.st_uid not in (0, uid, os.geteuid()):
            raise RuntimeError("%s has an unexpected owner" % path)
        os.chown(path, uid, gid if gid is not None else -1)
    os.chmod(path, mode)


def makedirs_private(path, mode=0o700):
    """os.makedirs with every created level at `mode`; an existing level must be a directory, not a link."""
    parts = []
    p = os.path.abspath(path)
    while not os.path.lexists(p):
        parts.append(p)
        p = os.path.dirname(p)
    st = os.lstat(p)
    if not stat.S_ISDIR(st.st_mode):
        raise RuntimeError("%s is not a directory" % p)
    for q in reversed(parts):
        os.mkdir(q, mode)
