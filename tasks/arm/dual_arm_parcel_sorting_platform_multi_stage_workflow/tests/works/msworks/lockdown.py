"""The verifier's file system lock: what it makes root's before it reads an agent byte (standard library only).

  lock_private(root)            every folder and file below `root` (no link followed) owned by root, no access for any
                                other account: folders 0700, files 0600 (0700 when the owner could run them); extended
                                ACL entries removed
  lock_code(root, reader_uid)   the same for a tree of code, but the parser account keeps a named read entry (read, and
                                enter / run where the owner may): the code its children run, nothing else
  acl_entries(path)             the access ACL's named entries [(tag, id, perm)] (empty without an extended ACL)
  opens_as(uid, gid, paths)     the kinds of [(kind, path)] that a process of the account (uid, gid) can open (files) or
                                list (folders): a forked process switches to the account and tries each (root only)
  private_folder(parent, uid, gid)  a new folder below `parent` owned by uid:gid, 0700 (a folder prepared for one child)

Every function that changes owners needs root; without root `lock_*(..., chown=False)` only changes modes and ACLs of
the caller's own files (the development regime's tests).
"""

import json
import os
import stat
import struct
import tempfile

__all__ = ["lock_private", "lock_code", "acl_entries", "opens_as", "account_groups", "private_folder", "LockError"]

_ACL_ACCESS = "system.posix_acl_access"
_ACL_DEFAULT = "system.posix_acl_default"
_ACL_VERSION = 2
_USER_OBJ, _USER, _GROUP_OBJ, _GROUP, _MASK, _OTHER = 0x01, 0x02, 0x04, 0x08, 0x10, 0x20
_UNDEFINED = 0xFFFFFFFF


class LockError(OSError):
    """A path could not be locked (an owner or mode could not be set): the verifier stops with an error of the task."""


def _walk(root):
    """(path, lstat) of root and of every entry below it, no link followed (links themselves are listed)."""
    st = os.lstat(root)
    yield root, st
    if not stat.S_ISDIR(st.st_mode):
        return
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        for n in dirnames + filenames:
            p = os.path.join(dirpath, n)
            yield p, os.lstat(p)


def _remove_acls(path, is_dir):
    for name in (_ACL_ACCESS, _ACL_DEFAULT) if is_dir else (_ACL_ACCESS,):
        try:
            os.removexattr(path, name, follow_symlinks=False)
        except OSError as exc:
            if exc.errno not in (61, 95, 22):         # ENODATA (none), EOPNOTSUPP, EINVAL: no ACL to remove
                raise


def _closed(p, st):
    """True when an entry is already root's with no access for other accounts (a read-only file system: nothing to
    change)."""
    return st.st_uid == 0 and not (st.st_mode & 0o007)


def _private_mode(st):
    if stat.S_ISDIR(st.st_mode):
        return 0o700
    return 0o700 if st.st_mode & 0o100 else 0o600


def lock_private(root, chown=True):
    """Every entry below `root` root's (chown) with no access for any other account; returns the number of entries.
    On a read-only file system an entry that is already closed that way is accepted as it is."""
    n = 0
    try:
        for p, st in _walk(root):
            n += 1
            try:
                if stat.S_ISLNK(st.st_mode):
                    if chown:
                        os.lchown(p, 0, 0)
                    continue
                if chown:
                    os.lchown(p, 0, 0)
                _remove_acls(p, stat.S_ISDIR(st.st_mode))
                os.chmod(p, _private_mode(st))
            except OSError as exc:
                if exc.errno != 30 or not _closed(p, st):       # EROFS on an entry that is not closed already
                    raise
    except OSError as exc:
        raise LockError(exc.errno or 1, "%s: %s" % (exc.strerror or exc, getattr(exc, "filename", root) or root))
    return n


def _acl_blob(entries):
    body = struct.pack("<I", _ACL_VERSION)
    for tag, perm, ident in sorted(entries, key=lambda e: (e[0], e[2])):
        body += struct.pack("<HHI", tag, perm, ident)
    return body


def acl_entries(path):
    """[(tag name, id, perm)] of the access ACL's named user and group entries of `path` (no link followed)."""
    try:
        data = os.getxattr(path, _ACL_ACCESS, follow_symlinks=False)
    except OSError:
        return []
    out = []
    for i in range(4, len(data) - 7, 8):
        tag, perm, ident = struct.unpack("<HHI", data[i:i + 8])
        if tag in (_USER, _GROUP):
            out.append(("user" if tag == _USER else "group", ident, perm))
    return out


def lock_code(root, reader_uid, chown=True):
    """A tree of code: root's, closed to every account but `reader_uid`, which keeps read access (and enter / run
    where the owner may) through one named ACL entry; every other named entry and every default ACL removed."""
    n = 0
    try:
        for p, st in _walk(root):
            n += 1
            try:
                if stat.S_ISLNK(st.st_mode):
                    if chown:
                        os.lchown(p, 0, 0)
                    continue
                if chown:
                    os.lchown(p, 0, 0)
                is_dir = stat.S_ISDIR(st.st_mode)
                _remove_acls(p, is_dir)
                mode = _private_mode(st)
                os.chmod(p, mode)
                if reader_uid is None:
                    continue
                owner = (mode >> 6) & 7
                perm = 4 | (1 if (is_dir or owner & 1) else 0)
                blob = _acl_blob([(_USER_OBJ, owner, _UNDEFINED), (_USER, perm, int(reader_uid)),
                                  (_GROUP_OBJ, 0, _UNDEFINED), (_MASK, perm, _UNDEFINED), (_OTHER, 0, _UNDEFINED)])
                os.setxattr(p, _ACL_ACCESS, blob, follow_symlinks=False)
            except OSError as exc:
                if exc.errno != 30 or not _closed(p, st):       # EROFS on an entry that is not closed already
                    raise
    except OSError as exc:
        raise LockError(exc.errno or 1, "%s: %s" % (exc.strerror or exc, getattr(exc, "filename", root) or root))
    return n


def private_folder(parent, uid=None, gid=None, prefix="f"):
    """A new folder below `parent`, 0700, owned by uid:gid (root only; None: the caller's own)."""
    d = tempfile.mkdtemp(prefix=prefix, dir=parent)
    os.chmod(d, 0o700)
    if uid is not None and (uid != os.geteuid() or (gid is not None and gid != os.getegid())):
        os.chown(d, uid, gid if gid is not None else -1)
    return d


def account_groups(uid, gid):
    """The full group list of the account `uid` (its primary group `gid` and every supplementary group of its name in
    the group database), as a login of that account has it."""
    import pwd
    try:
        name = pwd.getpwuid(uid).pw_name
    except KeyError:
        return [gid]
    try:
        return sorted(set(os.getgrouplist(name, gid)))
    except OSError:
        return [gid]


def opens_as(uid, gid, paths, groups=None):
    """The sorted kinds of `paths` ([(kind, path)]) that a process of the account (uid, gid) opens (a file) or lists (a
    folder). A forked process switches to the account with its FULL group list (`groups`, by default the account's
    groups in the group database: what a process of that account started by a login or initgroups has) and tries
    each; nothing of the content is read back. Root only for another account (uid None or the caller's own: the
    caller's account and groups)."""
    if uid is not None and uid != os.geteuid() and groups is None:
        groups = account_groups(uid, gid)
    r, w = os.pipe()
    pid = os.fork()
    if pid == 0:
        code = 0
        try:
            os.close(r)
            if uid is not None and uid != os.geteuid():
                os.setgroups(list(groups or []))
                os.setgid(gid)
                os.setuid(uid)
            opened = set()
            for kind, p in paths:
                try:
                    st = os.lstat(p)
                    if stat.S_ISDIR(st.st_mode):
                        os.listdir(p)
                    else:
                        fd = os.open(p, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
                        os.close(fd)
                    opened.add(kind)
                except OSError:
                    pass
            os.write(w, json.dumps(sorted(opened)).encode("utf-8"))
        except BaseException:  # noqa: BLE001
            code = 2
        os._exit(code)
    os.close(w)
    chunks = []
    while True:
        b = os.read(r, 65536)
        if not b:
            break
        chunks.append(b)
    os.close(r)
    _, status = os.waitpid(pid, 0)
    if not os.WIFEXITED(status) or os.WEXITSTATUS(status) != 0:
        raise RuntimeError("the readability probe did not run as the account")
    return json.loads(b"".join(chunks).decode("utf-8") or "[]")
