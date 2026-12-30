#!/usr/bin/env python3
"""The hidden data's part store (`kit_store/`), fetched at the session's setup.

setup.sh runs this file as root, after it has closed the setup folder and before it stages anything for the agent:

    hidden_fetch.py --pin <setup folder>/hidden_fetch.json --dest <setup folder>/hidden

The pin (`hidden_fetch.json`, a byte copy of the task's `tests/grader_config.json`, entry `hidden_part_store`)
names ONE archive on the benchmark's asset dataset at a pinned commit, with its sha256, its size, the number of files
it unpacks to and the digest of those files. The archive is downloaded into a new folder beside `--dest` (mode 0700),
its size and sha256 are checked before it is opened, every member is checked before anything is unpacked, the files
are unpacked there, given the modes 0644 (files) and 0755 (folders) and the process's own owner and group, counted
and digested, and only then moved into `--dest` by one rename: `<dest>/kit_store` either does not exist or is
complete. The folder beside `--dest` is removed in every case. On any failure nothing of the store is left, the
last line on the error stream begins `[setup]` and names the class of the failure (pin, place, network, size,
digest, member, count, tree, setup), and the exit status is 1. No line names the address, a redirect's address, a
digest longer than 12 digits or a member's name.

`--archive FILE` reads a local copy of the same archive in place of the download, with every check unchanged (only
the pinned bytes pass); setup.sh never passes it.

tree_sha256: the sha256 of the text made of one line `<sha256 of the file>  <path>` plus a newline per unpacked file,
the path relative to `--dest` (it begins `kit_store/`, parts joined by `/`), the lines sorted by the path's UTF-8
bytes.

The download: one request per try, made as the task's `environment/fetch_assets.py` makes its own (the library's
opener, no header of its own; a redirect is followed); at most 5 tries with waits of 5, 10, 15 and 20 s between them;
each try's socket timeout is 120 s or the time left to the deadline, whichever is less, and a wait is cut to the time
left; one deadline of 600 s from the start, checked before each try and each wait and inside the read loop. The
deadline bounds the waits between tries and each read of the archive's bytes from the answer that carries them (each
such read has 120 s or the time left as its timeout, whichever is less). It bounds no other step of a try. Name
resolution has no timeout (the standard library gives it none). The connection to each of the host's addresses in turn
has the try's timeout, and so has the TLS handshake after it, as a whole. The response headers, the body of a
redirect's answer (the library reads it before it follows the redirect) and the framing lines of a chunked answer (its
size lines and trailer) have the try's or the read's timeout per read only, so a server that sends them slowly is not
stopped by the deadline. Such a server and a slow name resolution are bounded by the engine's limit on the setup, with
the engine's time-out of the setup as the outcome, not this script's one-line failure. No session starts without the
store in any of these cases.
"""

import argparse
import hashlib
import json
import os
import re
import shutil
import stat
import sys
import tarfile
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request

STORE = "kit_store"
PIN_KEY = "hidden_part_store"
PIN_FIELDS = ("url", "sha256", "bytes", "files", "tree_sha256", "note")
# the archive's path on the dataset (under the dataset's resolve/<commit>/)
ARCHIVE_PATH = "tasks/arm/dual_arm_parcel_sorting_platform_multi_stage_workflow/verifier/part_store.tar.xz"
TRIES = 5
WAITS_S = (5.0, 10.0, 15.0, 20.0)
TIMEOUT_S = 120.0
DEADLINE_S = 600.0
BLOCK = 1 << 16
HEX64 = re.compile(r"^[0-9a-f]{64}$")
NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
HOST = re.compile(r"^[A-Za-z0-9]([A-Za-z0-9.-]*[A-Za-z0-9])?$")


class Failure(Exception):
    """a failure of one class (`what`), with a short detail that names no address, digest or member; `final`: a
    failed try that is not tried again"""

    def __init__(self, what, detail, final=False):
        Exception.__init__(self, what, detail)
        self.what, self.detail, self.final = what, detail, final


def note(msg):
    print("part store: " + msg, file=sys.stderr, flush=True)


def tree_sha256(rows):
    """the digest of the unpacked files: rows (sha256, path) -> sha256 hex (the rule in the module's text)"""
    h = hashlib.sha256()
    for digest, path in sorted(rows, key=lambda r: r[1].encode("utf-8")):
        h.update(("%s  %s\n" % (digest, path)).encode("utf-8"))
    return h.hexdigest()


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for b in iter(lambda: fh.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def read_pin(path):
    """the one entry of the pin, checked: (url, sha256, bytes, files, tree_sha256)"""
    try:
        with open(path, "rb") as fh:
            doc = json.loads(fh.read().decode("utf-8"))
    except (OSError, ValueError) as e:
        raise Failure("pin", "the pin cannot be read (%s)" % type(e).__name__)
    if not isinstance(doc, dict) or set(doc) != {PIN_KEY} or not isinstance(doc[PIN_KEY], dict):
        raise Failure("pin", "the pin is not one entry %s" % PIN_KEY)
    e = doc[PIN_KEY]
    if set(e) != set(PIN_FIELDS):
        raise Failure("pin", "the entry's keys are not %s" % ", ".join(PIN_FIELDS))
    for k in ("sha256", "tree_sha256"):
        if not (isinstance(e[k], str) and HEX64.match(e[k])):
            raise Failure("pin", "the entry's %s is not 64 lowercase hexadecimal digits" % k)
    for k in ("bytes", "files"):
        if isinstance(e[k], bool) or not isinstance(e[k], int) or e[k] <= 0:
            raise Failure("pin", "the entry's %s is not a positive whole number" % k)
    if not isinstance(e["note"], str) or not isinstance(e["url"], str):
        raise Failure("pin", "the entry's url and note are not texts")
    check_url(e["url"])
    return e["url"], e["sha256"], e["bytes"], e["files"], e["tree_sha256"]


def check_url(url):
    """the pinned form: https, no user part, no port, no query, no fragment, the path
    /datasets/<owner>/<name>/resolve/<40 hexadecimal digits>/<ARCHIVE_PATH>"""
    try:
        u = urllib.parse.urlsplit(url)
    except ValueError:
        raise Failure("pin", "the address is not of the pinned form")
    parts = u.path.split("/")
    ok = (u.scheme == "https" and HOST.match(u.netloc or "") is not None and not u.query and not u.fragment
          and "?" not in url and "#" not in url and len(parts) > 6 and parts[0] == "" and parts[1] == "datasets"
          and NAME.match(parts[2]) is not None and NAME.match(parts[3]) is not None and parts[4] == "resolve"
          and re.match(r"^[0-9a-f]{40}$", parts[5]) is not None and "/".join(parts[6:]) == ARCHIVE_PATH)
    if not ok:
        raise Failure("pin", "the address is not of the pinned form")


def _socket_of(r):
    """the socket under a response (to cut its timeout to the time left), or None"""
    return getattr(getattr(getattr(r, "fp", None), "raw", None), "_sock", None)


class _Deadline(OSError):
    pass


def _opener(deadline, timeout_s, clock):
    """the library's default opener, whose redirect handler gives the next request the time left (at most
    timeout_s)"""

    class Redirect(urllib.request.HTTPRedirectHandler):
        def http_error_302(self, req, fp, code, msg, headers):
            left = deadline - clock()
            if left <= 0:
                raise _Deadline("the deadline passed")
            req.timeout = min(timeout_s, left)
            return urllib.request.HTTPRedirectHandler.http_error_302(self, req, fp, code, msg, headers)
        http_error_301 = http_error_303 = http_error_307 = http_error_308 = http_error_302

    return urllib.request.build_opener(Redirect)


def _one_try(url, path, size, deadline, timeout_s, clock):
    left = deadline - clock()
    if left <= 0:
        raise Failure("network", "the deadline passed", final=True)
    opener = _opener(deadline, timeout_s, clock)
    got = 0
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    os.fchmod(fd, 0o600)
    with os.fdopen(fd, "wb") as fh, opener.open(url, timeout=min(timeout_s, left)) as r:
        n = r.headers.get("Content-Length")
        if n is not None and n.strip().isdigit() and int(n) != size:
            raise Failure("size", "the answer's length is not the pinned size", final=True)
        while True:
            left = deadline - clock()
            if left <= 0:
                raise Failure("network", "the deadline passed while reading", final=True)
            sock = _socket_of(r)        # None once the answer is read whole (the response then closes it)
            if sock is not None:
                try:
                    sock.settimeout(min(timeout_s, left))
                except OSError:
                    pass                # closed: nothing is left to read
            block = r.read1(min(BLOCK, size + 1 - got))
            if not block:
                break
            got += len(block)
            if got > size:
                raise Failure("size", "the answer is longer than the pinned size", final=True)
            fh.write(block)
    if got != size:
        raise Failure("size", "the answer is shorter than the pinned size")


def download(url, path, size, deadline, tries=TRIES, waits=WAITS_S, timeout_s=TIMEOUT_S, clock=time.monotonic,
             sleep=time.sleep):
    """the archive at `url` into the new file `path` (mode 0600), at most `size` + 1 bytes read; `deadline` is a
    value of `clock()`; raises Failure"""
    last = Failure("network", "no try was made")
    for k in range(tries):
        if deadline - clock() <= 0:
            raise Failure("network", "the deadline passed before try %d" % (k + 1))
        try:
            _one_try(url, path, size, deadline, timeout_s, clock)
            return
        except Failure as f:
            last = f
        except urllib.error.HTTPError as e:
            last = Failure("network", "HTTPError %s" % e.code)
        except _Deadline:
            last = Failure("network", "the deadline passed at a redirect", final=True)
        except Exception as e:  # noqa: BLE001 - retried, then a failure of the setup
            last = Failure("network", type(e).__name__)
        note("try %d of %d failed (%s: %s)" % (k + 1, tries, last.what, last.detail))
        if os.path.lexists(path):
            os.remove(path)
        if last.final or k == tries - 1:
            break
        wait = min(waits[min(k, len(waits) - 1)], deadline - clock())
        if wait <= 0:
            raise Failure("network", "the deadline passed after try %d" % (k + 1))
        sleep(wait)
    raise last


def copy_local(src, path, size):
    """a local copy of the archive into the new file `path` (mode 0600), at most `size` + 1 bytes read"""
    got = 0
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    os.fchmod(fd, 0o600)
    try:
        with os.fdopen(fd, "wb") as fh, open(src, "rb") as s:
            while True:
                block = s.read(min(BLOCK, size + 1 - got))
                if not block:
                    break
                got += len(block)
                if got > size:
                    raise Failure("size", "the archive is longer than the pinned size")
                fh.write(block)
    except OSError as e:
        raise Failure("network", "the local archive cannot be read (%s)" % type(e).__name__)


def check_members(members):
    """every member a regular file or a folder named kit_store or kit_store/...: no absolute name, no empty, `.` or
    `..` part, no link, no device, no name twice"""
    if not members:
        raise Failure("member", "the archive holds no member")
    seen = set()
    for m in members:
        name = m.name
        parts = name.split("/")
        if not (m.isreg() or m.isdir()):
            raise Failure("member", "a member is neither a regular file nor a folder")
        if name.startswith("/") or any(p in ("", ".", "..") for p in parts):
            raise Failure("member", "a member's name is absolute or holds an empty, . or .. part")
        if parts[0] != STORE or (len(parts) == 1 and not m.isdir()):
            raise Failure("member", "a member lies outside %s/" % STORE)
        if name in seen:
            raise Failure("member", "a member's name stands twice")
        seen.add(name)


def check_place(dest):
    """the folder that takes the store, and its parent: the parent the process's own and not writable by its group
    or by others, the folder itself no link, and no store in it yet"""
    parent = os.path.dirname(dest)
    try:
        sp, sd = os.lstat(parent), os.lstat(dest)
    except OSError as e:
        raise Failure("place", "the folder or its parent cannot be read (%s)" % type(e).__name__)
    if not stat.S_ISDIR(sp.st_mode) or sp.st_uid != os.geteuid() or sp.st_mode & 0o022:
        raise Failure("place", "the parent folder is not the process's own or is writable by its group or others")
    if not stat.S_ISDIR(sd.st_mode):
        raise Failure("place", "the folder is a link or not a folder")
    if os.path.lexists(os.path.join(dest, STORE)):
        raise Failure("place", "the folder holds %s/ already" % STORE)
    return parent


def install(dest, pin, archive=None, deadline_s=DEADLINE_S):
    """the store of the checked pin into dest/kit_store -> (files, archive's sha256, seconds); raises Failure. The
    store appears only by the rename, the last act: no failure leaves a part of it"""
    t0 = time.monotonic()
    url, want_sha, size, nfiles, want_tree = pin
    parent = check_place(dest)
    work = tempfile.mkdtemp(prefix=".part-store-", dir=parent)       # 0700, the process's own
    try:
        tar_p = os.path.join(work, "part_store.tar.xz")
        if archive is not None:
            copy_local(archive, tar_p, size)
        else:
            download(url, tar_p, size, t0 + deadline_s)
        if os.path.getsize(tar_p) != size:
            raise Failure("size", "the archive is not the pinned size")
        got_sha = sha256_file(tar_p)
        if got_sha != want_sha:
            raise Failure("digest", "the archive is not the pinned bytes (sha256 %s)" % got_sha[:12])
        part = os.path.join(work, "unpacked")
        os.mkdir(part, 0o700)
        try:
            with tarfile.open(tar_p, "r:xz") as tf:
                members = tf.getmembers()
                check_members(members)
                tf.extractall(part, filter="data")
        except Failure:
            raise
        except Exception as e:  # noqa: BLE001 - an archive that does not read or unpack
            raise Failure("member", "the archive does not unpack (%s)" % type(e).__name__)
        os.remove(tar_p)
        if sorted(os.listdir(part)) != [STORE]:
            raise Failure("member", "the archive unpacks to more than %s/" % STORE)
        uid, gid = os.geteuid(), os.getegid()
        root = os.path.join(part, STORE)
        rows = []
        for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
            dirnames.sort()
            st = os.lstat(dirpath)
            if not stat.S_ISDIR(st.st_mode):
                raise Failure("member", "an unpacked folder is not a folder")
            os.chown(dirpath, uid, gid, follow_symlinks=False)
            os.chmod(dirpath, 0o755)
            for name in dirnames:
                if not stat.S_ISDIR(os.lstat(os.path.join(dirpath, name)).st_mode):
                    raise Failure("member", "an unpacked entry is neither a regular file nor a folder")
            for name in filenames:
                p = os.path.join(dirpath, name)
                if not stat.S_ISREG(os.lstat(p).st_mode):
                    raise Failure("member", "an unpacked entry is neither a regular file nor a folder")
                os.chown(p, uid, gid, follow_symlinks=False)
                os.chmod(p, 0o644)
                rows.append((sha256_file(p), os.path.relpath(p, part).replace(os.sep, "/")))
        if len(rows) != nfiles:
            raise Failure("count", "the archive unpacks to %d files, the pin names %d" % (len(rows), nfiles))
        if tree_sha256(rows) != want_tree:
            raise Failure("tree", "the unpacked files are not the pinned files")
        target = os.path.join(dest, STORE)
        if os.path.lexists(target):
            raise Failure("place", "the folder holds %s/ already" % STORE)
        os.rename(root, target)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return len(rows), got_sha, time.monotonic() - t0


def main(argv=None):
    ap = argparse.ArgumentParser(description="the hidden data's part store, fetched at the session's setup")
    ap.add_argument("--pin", required=True, help="the pin (hidden_fetch.json)")
    ap.add_argument("--dest", required=True, help="the hidden folder that takes kit_store/")
    ap.add_argument("--archive", default=None, help="a local copy of the pinned archive in place of the download")
    a = ap.parse_args(argv)
    dest = os.path.abspath(a.dest)
    try:
        pin = read_pin(a.pin)
        n, sha, secs = install(dest, pin, archive=a.archive)
    except Failure as f:
        print("[setup] the hidden data's part store was not fetched: %s (%s)" % (f.what, f.detail), file=sys.stderr,
              flush=True)
        return 1
    except Exception as e:  # noqa: BLE001 - any other failure ends the setup too
        print("[setup] the hidden data's part store was not fetched: setup (%s)" % type(e).__name__, file=sys.stderr,
              flush=True)
        return 1
    print("[setup] the hidden data's part store: %d files from the archive %s (%.1f s)" % (n, sha[:12], secs),
          file=sys.stderr, flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
