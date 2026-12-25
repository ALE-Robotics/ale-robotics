"""The freeze: a copy of a hand-in folder as it is at the moment of a submit, and its digest.

The copy is made by the root supervisor from a fixed source (the stage's hand-in folder) into a fixed target (the
stage's snapshot folder for one attempt). Every path is opened component by component relative to an open directory
descriptor with O_NOFOLLOW, so no link is followed anywhere on the way, and the agent cannot point the copy at another
place by swapping a folder for a link meanwhile. Only regular files and folders owned by the agent's account are
copied; links, sockets, fifos, devices, `__pycache__` folders, names that are not plain UTF-8 text, and entries of
another owner are skipped and counted. Caps: bytes, files, entries and depth; over any cap nothing is kept. The copy
is built under a partial name and renamed into place.

The digest (snapshot_sha256) is the sha256 over the lines `<path>\\0<size>\\0<sha256 of the content>\\n` of every
copied file in the byte order of its relative path (POSIX separators). `tree_digest` recomputes it from a folder.

The record keeps every frozen hand-in as one archive named by its digest (`pack`: a tar of regular files and folders
only, sorted, with fixed owners, modes and times), so the record stays a few files however many files a hand-in has.
`unpack` restores an archive into an empty folder: regular files and folders only, relative names without `..`,
nothing outside the folder, under caps.
"""

import hashlib
import io
import os
import shutil
import stat
import tarfile

__all__ = ["DEFAULT_CAPS", "FreezeError", "digest", "open_dir_nofollow", "snapshot", "tree_digest", "pack", "unpack"]

DEFAULT_CAPS = {"max_bytes": 400 << 20, "max_files": 5000, "max_entries": 20000, "max_depth": 16}


class FreezeError(Exception):
    """The freeze could not be made (code: too_large, exists, error)."""

    def __init__(self, code, detail=""):
        Exception.__init__(self, "%s: %s" % (code, detail))
        self.code, self.detail = code, detail


class _TooLarge(Exception):
    pass


def digest(entries):
    """The snapshot digest of (relpath, size, sha256 hex) entries."""
    total = hashlib.sha256()
    for rel, size, sha in sorted(entries, key=lambda e: e[0].encode("utf-8", "surrogateescape")):
        total.update(rel.encode("utf-8", "surrogateescape") + b"\0" + str(int(size)).encode() + b"\0"
                     + sha.encode("ascii") + b"\n")
    return total.hexdigest()


def _plain_name(name):
    try:
        name.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return name not in (".", "..") and "\n" not in name and "\r" not in name and "\0" not in name


def open_dir_nofollow(path):
    """An O_DIRECTORY descriptor of an absolute path, every component opened with O_NOFOLLOW (FileNotFoundError when a
    component is missing; OSError when one is a link or not a folder)."""
    if not os.path.isabs(path):
        raise ValueError("an absolute path is needed")
    fd = os.open("/", os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
    try:
        for comp in [c for c in path.split("/") if c]:
            if comp in (".", ".."):
                raise ValueError("no . or .. in the path")
            nfd = os.open(comp, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC, dir_fd=fd)
            os.close(fd)
            fd = nfd
        return fd
    except BaseException:
        os.close(fd)
        raise


def _remove(path):
    if os.path.islink(path) or (os.path.lexists(path) and not os.path.isdir(path)):
        os.unlink(path)
    elif os.path.isdir(path):
        shutil.rmtree(path)


def _copy_tree(sfd, dfd, rel, acc, caps, owner_uid, depth, dst_ids):
    with os.scandir(sfd) as it:
        names = sorted((e.name for e in it), key=lambda n: n.encode("utf-8", "surrogateescape"))
    for name in names:
        if not _plain_name(name):
            acc["skipped"] += 1
            continue
        acc["entries"] += 1
        if acc["entries"] > caps["max_entries"]:
            raise _TooLarge("entries")
        try:
            st = os.stat(name, dir_fd=sfd, follow_symlinks=False)
        except OSError:
            acc["skipped"] += 1
            continue
        r = name if not rel else rel + "/" + name
        if owner_uid is not None and st.st_uid != owner_uid:
            acc["skipped"] += 1
            acc["foreign"] += 1
            continue
        if stat.S_ISDIR(st.st_mode):
            if name == "__pycache__":
                acc["skipped"] += 1
                continue
            if depth + 1 > caps["max_depth"]:
                raise _TooLarge("depth")
            try:
                cfd = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC, dir_fd=sfd)
            except OSError:
                acc["skipped"] += 1                     # replaced by a link or a file meanwhile
                continue
            try:
                if owner_uid is not None and os.fstat(cfd).st_uid != owner_uid:
                    acc["skipped"] += 1
                    acc["foreign"] += 1
                    continue
                os.mkdir(name, 0o700, dir_fd=dfd)
                cdfd = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC, dir_fd=dfd)
                try:
                    if dst_ids is not None:
                        os.fchown(cdfd, dst_ids[0], dst_ids[1])
                    _copy_tree(cfd, cdfd, r, acc, caps, owner_uid, depth + 1, dst_ids)
                finally:
                    os.close(cdfd)
            finally:
                os.close(cfd)
        elif stat.S_ISREG(st.st_mode):
            try:
                ffd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC, dir_fd=sfd)
            except OSError:
                acc["skipped"] += 1
                continue
            try:
                fst = os.fstat(ffd)
                if not stat.S_ISREG(fst.st_mode) or (owner_uid is not None and fst.st_uid != owner_uid):
                    acc["skipped"] += 1
                    continue
                if len(acc["files"]) + 1 > caps["max_files"]:
                    raise _TooLarge("files")
                out = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600,
                              dir_fd=dfd)
                h, size = hashlib.sha256(), 0
                try:
                    if dst_ids is not None:
                        os.fchown(out, dst_ids[0], dst_ids[1])
                    while True:
                        b = os.read(ffd, 1 << 20)
                        if not b:
                            break
                        size += len(b)
                        acc["bytes"] += len(b)
                        if acc["bytes"] > caps["max_bytes"]:
                            raise _TooLarge("bytes")
                        h.update(b)
                        view = memoryview(b)
                        while len(view):
                            view = view[os.write(out, view):]
                finally:
                    os.close(out)
                acc["files"].append((r, size, h.hexdigest()))
            finally:
                os.close(ffd)
        else:
            acc["skipped"] += 1                         # a link, a socket, a fifo, a device: never followed


def snapshot(src, dst_parent, name, caps=None, owner_uid=None, dst_ids=None, replace=False):
    """Freeze the folder `src` into `dst_parent/name`. Returns {status: "ok", files, bytes, entries, skipped,
    foreign, sha256, source_missing}; raises FreezeError(too_large | exists | error)."""
    c = dict(DEFAULT_CAPS)
    c.update(caps or {})
    if "/" in name or name in ("", ".", ".."):
        raise FreezeError("error", "the snapshot's name is one folder name")
    dst = os.path.join(dst_parent, name)
    tmp = os.path.join(dst_parent, "." + name + ".partial")
    if os.path.lexists(dst) and not replace:
        raise FreezeError("exists", "this attempt was frozen already")
    acc = {"files": [], "bytes": 0, "entries": 0, "skipped": 0, "foreign": 0}
    old = os.umask(0o077)
    try:
        _remove(tmp)
        os.mkdir(tmp, 0o700)
        if dst_ids is not None:
            os.chown(tmp, dst_ids[0], dst_ids[1])
        missing = False
        try:
            sfd = open_dir_nofollow(src)
        except FileNotFoundError:
            sfd, missing = None, True                  # no hand-in folder: an empty hand-in
        except (OSError, ValueError) as exc:
            _remove(tmp)
            raise FreezeError("error", "the hand-in folder cannot be opened without following a link (%s)"
                              % type(exc).__name__)
        try:
            if sfd is not None:
                if owner_uid is not None and os.fstat(sfd).st_uid != owner_uid:
                    raise FreezeError("error", "the hand-in folder is not the agent's own")
                dfd = os.open(tmp, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC)
                try:
                    _copy_tree(sfd, dfd, "", acc, c, owner_uid, 0, dst_ids)
                finally:
                    os.close(dfd)
        except _TooLarge as exc:
            _remove(tmp)
            raise FreezeError("too_large", str(exc))
        except FreezeError:
            _remove(tmp)
            raise
        except OSError as exc:
            _remove(tmp)
            raise FreezeError("error", type(exc).__name__)
        finally:
            if sfd is not None:
                os.close(sfd)
        if os.path.lexists(dst):
            _remove(dst)
        os.rename(tmp, dst)
        fd = os.open(dst_parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    finally:
        os.umask(old)
    return {"status": "ok", "files": len(acc["files"]), "bytes": int(acc["bytes"]), "entries": int(acc["entries"]),
            "skipped": int(acc["skipped"]), "foreign": int(acc["foreign"]), "sha256": digest(acc["files"]),
            "source_missing": missing}


def tree_digest(root):
    """(files, bytes, sha256) of the regular files under `root` (links and special files are not part of it)."""
    entries = []
    if os.path.isdir(root) and not os.path.islink(root):
        for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
            dirnames.sort()
            for fn in filenames:
                p = os.path.join(dirpath, fn)
                st = os.lstat(p)
                if not stat.S_ISREG(st.st_mode):
                    continue
                h = hashlib.sha256()
                with open(p, "rb") as fh:
                    for chunk in iter(lambda: fh.read(1 << 20), b""):
                        h.update(chunk)
                rel = os.path.relpath(p, root).replace(os.sep, "/")
                entries.append((rel, st.st_size, h.hexdigest()))
    return len(entries), sum(e[1] for e in entries), digest(entries)


def pack(root, out_path):
    """Write the regular files and folders under `root` as a tar archive at `out_path` (atomically)."""
    entries = []
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        dirnames.sort()
        rel_dir = os.path.relpath(dirpath, root).replace(os.sep, "/")
        if rel_dir != ".":
            entries.append((rel_dir, None))
        for fn in sorted(filenames):
            p = os.path.join(dirpath, fn)
            if stat.S_ISREG(os.lstat(p).st_mode):
                entries.append(((fn if rel_dir == "." else rel_dir + "/" + fn), p))
    entries.sort(key=lambda e: e[0].encode("utf-8", "surrogateescape"))
    tmp = out_path + ".partial"
    with open(tmp, "wb") as raw:
        with tarfile.open(fileobj=raw, mode="w", format=tarfile.PAX_FORMAT) as tf:
            for rel, p in entries:
                ti = tarfile.TarInfo(rel)
                ti.mtime, ti.uid, ti.gid, ti.uname, ti.gname = 0, 0, 0, "", ""
                if p is None:
                    ti.type, ti.mode = tarfile.DIRTYPE, 0o755
                    tf.addfile(ti)
                else:
                    ti.type, ti.mode = tarfile.REGTYPE, 0o644
                    with open(p, "rb") as fh:
                        fh.seek(0, io.SEEK_END)
                        ti.size = fh.tell()
                        fh.seek(0)
                        tf.addfile(ti, fh)
        raw.flush()
        os.fsync(raw.fileno())
    os.replace(tmp, out_path)


def unpack(archive, dest, max_bytes=DEFAULT_CAPS["max_bytes"] * 2, max_entries=DEFAULT_CAPS["max_entries"]):
    """Restore `archive` into the new folder `dest` (it must not exist). Raises FreezeError("error") for an entry that
    is not a plain file or folder, a name that leaves the folder, or an archive over the caps."""
    os.mkdir(dest, 0o700)
    total = 0
    try:
        with tarfile.open(archive, mode="r:") as tf:
            for n, ti in enumerate(tf):
                if n >= max_entries:
                    raise FreezeError("error", "too many entries")
                name = ti.name
                parts = name.split("/")
                if name.startswith("/") or not all(_plain_name(x) for x in parts) or "" in parts:
                    raise FreezeError("error", "an entry name leaves the folder")
                target = os.path.join(dest, *parts)
                if ti.isdir():
                    os.makedirs(target, mode=0o700, exist_ok=True)
                elif ti.isreg():
                    total += ti.size
                    if total > max_bytes:
                        raise FreezeError("error", "too large")
                    os.makedirs(os.path.dirname(target), mode=0o700, exist_ok=True)
                    src = tf.extractfile(ti)
                    fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
                    try:
                        while True:
                            b = src.read(1 << 20)
                            if not b:
                                break
                            view = memoryview(b)
                            while len(view):
                                view = view[os.write(fd, view):]
                    finally:
                        os.close(fd)
                else:
                    raise FreezeError("error", "an entry that is not a plain file or folder")
    except (tarfile.TarError, OSError) as exc:
        shutil.rmtree(dest, ignore_errors=True)
        raise FreezeError("error", type(exc).__name__)
    except FreezeError:
        shutil.rmtree(dest, ignore_errors=True)
        raise
