"""Process hardening for the service (Linux, x86_64 and aarch64; standard library and ctypes only).

  install_unix_only_seccomp()  PR_SET_NO_NEW_PRIVS and a filter under which socket() and socketpair() succeed only
                               for AF_UNIX; io_uring_setup and the x32 ABI are refused (inherited by every child)
  install_no_socket_seccomp()  the same, with no socket of any family and no System V or POSIX IPC object (no
                               shared-memory segment, semaphore set or message queue can be made or used: the
                               parser children)
  seccomp_selftest()           True when no inet socket can be made and an AF_UNIX one can
  trim_capabilities(keep)      drop every capability not in `keep` (bounding, effective, permitted, inheritable)
  drop_privileges(uid, gid)    to an account, irreversibly; not dumpable; no core files
  not_dumpable()               not dumpable, no core files (again after every exec)
  install_read_guard(roots)    an audit hook under which this process cannot open or list anything below `roots`
                               (the frozen hand-ins and their archives: agent files are read by parser children
                               only). The real regime enforces the same by file ownership; the hook makes the rule
                               hold in the development regime too and stays as a second line in the real one.
  set_comm(name)               the process name shown by ps
  landlock_abi()               the kernel's Landlock ABI version (0 when the kernel or its filter refuses it)
  confine_writes(root, extra)  a Landlock rule set under which this process and its children create, change or
                               remove files only below `root` (and write the files in `extra`, e.g. /dev/null);
                               returns False (nothing changed) when Landlock is unavailable. Reads stay as the
                               account's permissions allow.
"""

import ctypes
import os
import platform
import resource
import socket
import struct

__all__ = ["install_unix_only_seccomp", "install_no_socket_seccomp", "seccomp_selftest", "no_socket_selftest",
           "trim_capabilities", "drop_privileges", "set_comm", "SUPERVISOR_CAPS", "filter_program", "not_dumpable",
           "install_read_guard", "READ_GUARD_MESSAGE", "landlock_abi", "confine_writes"]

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
# System V IPC (shm*, sem*, msg*) and POSIX message queues (mq_*): refused in the parser children
IPC_SYSCALLS = {"x86_64": (29, 30, 31, 64, 65, 66, 68, 69, 70, 71, 220, 240, 241, 242, 243, 244, 245),
                "aarch64": (180, 181, 182, 183, 184, 185, 186, 187, 188, 189, 190, 191, 192, 193, 194, 195, 196)}
# what the root supervisor keeps: CHOWN, DAC_OVERRIDE, KILL, SETGID, SETUID
SUPERVISOR_CAPS = (0, 1, 5, 6, 7)

_libc = []


def _lib():
    if not _libc:
        lib = ctypes.CDLL(None, use_errno=True)
        lib.prctl.argtypes = [ctypes.c_int, ctypes.c_ulong, ctypes.c_ulong, ctypes.c_ulong, ctypes.c_ulong]
        _libc.append(lib)
    return _libc[0]


def _prctl(option, arg2=0, arg3=0, arg4=0, arg5=0):
    if _lib().prctl(option, arg2, arg3, arg4, arg5) != 0:
        err = ctypes.get_errno()
        raise OSError(err, os.strerror(err))


def set_comm(name):
    try:
        buf = ctypes.create_string_buffer(name.encode()[:15])
        _prctl(PR_SET_NAME, ctypes.addressof(buf))
    except OSError:
        pass


def filter_program(machine, unix_ok, deny_ipc=False):
    """The BPF program: refuse io_uring_setup and foreign ABIs; socket()/socketpair() only for AF_UNIX (unix_ok) or
    never; with deny_ipc every System V IPC and POSIX message-queue call."""
    audit, nr_socket, nr_socketpair, nr_uring, x32 = SECCOMP_ARCH[machine]
    ld, jeq, jge, ret = 0x20, 0x15, 0x35, 0x06
    deny = SECCOMP_RET_ERRNO | EPERM

    def ins(code, jt, jf, k):
        return struct.pack("HBBI", code, jt, jf, k)

    prog = [ins(ld, 0, 0, 4), ins(jeq, 1, 0, audit), ins(ret, 0, 0, deny), ins(ld, 0, 0, 0)]
    if x32:
        prog += [ins(jge, 0, 1, x32), ins(ret, 0, 0, deny)]
    prog += [ins(jeq, 0, 1, nr_uring), ins(ret, 0, 0, deny)]
    if deny_ipc:
        for nr in IPC_SYSCALLS[machine]:
            prog += [ins(jeq, 0, 1, nr), ins(ret, 0, 0, deny)]
    if unix_ok:
        prog += [ins(jeq, 2, 0, nr_socket), ins(jeq, 1, 0, nr_socketpair), ins(ret, 0, 0, SECCOMP_RET_ALLOW),
                 ins(ld, 0, 0, 16),                   # args[0], low word: the address family
                 ins(jeq, 0, 1, socket.AF_UNIX), ins(ret, 0, 0, SECCOMP_RET_ALLOW), ins(ret, 0, 0, deny)]
    else:
        prog += [ins(jeq, 1, 0, nr_socket), ins(jeq, 0, 1, nr_socketpair), ins(ret, 0, 0, deny),
                 ins(ret, 0, 0, SECCOMP_RET_ALLOW)]
    return b"".join(prog)


def _install(unix_ok, deny_ipc=False):
    machine = platform.machine()
    if machine not in SECCOMP_ARCH:
        raise OSError(0, "no seccomp filter for the architecture " + machine)
    code = filter_program(machine, unix_ok, deny_ipc)
    buf = ctypes.create_string_buffer(code, len(code))

    class SockFprog(ctypes.Structure):
        _fields_ = [("len", ctypes.c_ushort), ("filter", ctypes.c_void_p)]

    fprog = SockFprog(len(code) // 8, ctypes.addressof(buf))
    _prctl(PR_SET_NO_NEW_PRIVS, 1)
    _prctl(PR_SET_SECCOMP, SECCOMP_MODE_FILTER, ctypes.addressof(fprog))


def install_unix_only_seccomp():
    _install(True)


def install_no_socket_seccomp():
    _install(False, deny_ipc=True)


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


def no_socket_selftest():
    """True when no socket of any family can be created."""
    for fam in (socket.AF_INET, socket.AF_INET6, socket.AF_UNIX):
        try:
            socket.socket(fam, socket.SOCK_STREAM).close()
            return False
        except OSError:
            pass
    return True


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


def drop_privileges(uid, gid):
    """To uid:gid irreversibly (no supplementary groups); then not dumpable and no core files."""
    os.chdir("/")
    os.setgroups([])
    os.setgid(gid)
    os.setuid(uid)
    try:
        os.setuid(0)
        raise RuntimeError("the privilege drop is reversible")
    except PermissionError:
        pass
    _prctl(PR_SET_DUMPABLE, 0)
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))


def not_dumpable():
    _prctl(PR_SET_DUMPABLE, 0)
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))


READ_GUARD_MESSAGE = ("the works' service account cannot read agent files: parse them in a confined child (ctx.child) "
                      "and load the child's result files")
_GUARD_EVENTS = ("open", "os.listdir", "os.scandir", "shutil.copytree", "shutil.copyfile", "os.chdir")


def install_read_guard(roots):
    """Refuse (PermissionError) every open, listing or copy of a path under one of `roots` in this process."""
    import sys
    prefixes = tuple(os.path.abspath(r).rstrip("/") + "/" for r in roots if r)
    exact = tuple(p[:-1] for p in prefixes)
    if not prefixes:
        return

    def hook(event, args):
        if event not in _GUARD_EVENTS or not args:
            return
        p = args[0]
        if isinstance(p, int) or p is None:
            return
        try:
            p = os.path.abspath(os.fsdecode(p))
        except (TypeError, ValueError):
            return
        if p in exact or p.startswith(prefixes):
            raise PermissionError(13, READ_GUARD_MESSAGE, p)

    sys.addaudithook(hook)


# Landlock (linux/landlock.h): the syscall numbers are the same on x86_64 and aarch64
_LL_CREATE, _LL_ADD, _LL_RESTRICT = 444, 445, 446
_LL_VERSION = 1
_LL_RULE_PATH_BENEATH = 1
_FS_WRITE_FILE, _FS_REMOVE_DIR, _FS_REMOVE_FILE = 1 << 1, 1 << 4, 1 << 5
_FS_MAKE = (1 << 6) | (1 << 7) | (1 << 8) | (1 << 9) | (1 << 10) | (1 << 11) | (1 << 12)
_FS_REFER, _FS_TRUNCATE = 1 << 13, 1 << 14


def _syscall():
    lib = ctypes.CDLL(None, use_errno=True)
    lib.syscall.restype = ctypes.c_long
    return lib.syscall


def landlock_abi():
    """The Landlock ABI version the kernel offers (0: none)."""
    try:
        v = _syscall()(ctypes.c_long(_LL_CREATE), ctypes.c_void_p(None), ctypes.c_size_t(0),
                       ctypes.c_uint32(_LL_VERSION))
    except (OSError, AttributeError):
        return 0
    return int(v) if v > 0 else 0


def confine_writes(root, extra=("/dev/null",)):
    """Restrict this process (and everything it starts) to creating, writing, truncating, renaming and removing files
    below `root` only (plus writing the existing files in `extra`). False when Landlock is unavailable."""
    abi = landlock_abi()
    if abi < 1:
        return False
    write = _FS_WRITE_FILE | _FS_REMOVE_DIR | _FS_REMOVE_FILE | _FS_MAKE
    if abi >= 2:
        write |= _FS_REFER
    if abi >= 3:
        write |= _FS_TRUNCATE
    sc = _syscall()

    class RulesetAttr(ctypes.Structure):
        _fields_ = [("handled_access_fs", ctypes.c_uint64)]

    class PathBeneath(ctypes.Structure):
        _pack_ = 1
        _fields_ = [("allowed_access", ctypes.c_uint64), ("parent_fd", ctypes.c_int32)]

    attr = RulesetAttr(write)
    rfd = sc(ctypes.c_long(_LL_CREATE), ctypes.byref(attr), ctypes.c_size_t(ctypes.sizeof(attr)), ctypes.c_uint32(0))
    if rfd < 0:
        return False
    try:
        rules = [(root, write)]
        file_rights = _FS_WRITE_FILE | (_FS_TRUNCATE if abi >= 3 else 0)
        rules += [(p, file_rights) for p in extra or () if os.path.exists(p)]
        for path, rights in rules:
            fd = os.open(path, os.O_PATH | os.O_CLOEXEC)
            try:
                if os.path.isdir(path):
                    allowed = rights
                else:
                    allowed = rights & file_rights
                pb = PathBeneath(allowed, fd)
                if sc(ctypes.c_long(_LL_ADD), ctypes.c_int(rfd), ctypes.c_int(_LL_RULE_PATH_BENEATH),
                      ctypes.byref(pb), ctypes.c_uint32(0)) != 0:
                    err = ctypes.get_errno()
                    raise OSError(err, "landlock_add_rule: %s" % os.strerror(err))
            finally:
                os.close(fd)
        _prctl(PR_SET_NO_NEW_PRIVS, 1)
        if sc(ctypes.c_long(_LL_RESTRICT), ctypes.c_int(rfd), ctypes.c_uint32(0)) != 0:
            err = ctypes.get_errno()
            raise OSError(err, "landlock_restrict_self: %s" % os.strerror(err))
    finally:
        os.close(rfd)
    return True
