"""The network audit of a program executed at verify (grader side, stdlib only).

Verify runs with open egress (engine), so a program the grader executes could download material or reach a process
that pushed something out before the lock. Every process of the program runs under the no-network seccomp filter
(cellkit.nonet: socket() refused for every family but AF_UNIX). On top of it, as verify.py uses them:
  * static (`scan_imports`), part of the contract gate (contract_ok 0 on any hit; verify.py `contract_check`): the
    submission's own .py files (files byte-identical to a shipped library file exempt, `allow_digests`) import no
    module named in `NETWORK_MODULES` or below one (an `import a.b.c` / `from a.b import c` hits when `a`, `a.b` or
    `a.b.c` is in the list), load no module under a computed name (`__import__` / `import_module` / `find_spec` with a
    non-literal argument), execute no computed code (a plain `exec` / `eval` / `compile` call with a non-literal
    argument) and start no other program (a plain or `os.` / `posix.` / `_posixsubprocess.` call named in
    `PROCESS_CALLS`); every hit is listed. instruction.md lists the same sets.
  * runtime, per process (`SocketSampler`), part of the contract gate: the remote inet sockets (tcp / udp, v4 / v6,
    neither loopback nor unspecified) of every process of the runner account, sampled every `period_s` during each
    episode; any sample > 0 sets contract_ok to 0 (stat `remote_sockets_seen`).
  * runtime, namespace-wide (`NetCounters`), a statistic only (not a gate): the container network namespace's
    counters of outbound activity (TCP active opens, UDP / UDP-Lite datagrams sent, ICMP echo requests sent; v4 and
    v6: /proc/net/snmp, /proc/net/snmp6) before and after every episode (stats `net_*`, `net_outbound_events`); every
    account in the namespace counts there, so they are recorded, not held against the program.
"""

import ast
import hashlib
import os
import stat
import threading
import time

__all__ = ["NETWORK_MODULES", "PROCESS_CALLS", "scan_imports", "source_hits", "tree_hits", "encoding_problem", "SocketSampler", "NetCounters", "net_counters", "count_remote_sockets", "uid_pids"]

NETWORK_MODULES = ("socket", "_socket", "ssl", "_ssl", "urllib", "urllib2", "urllib3", "http", "httplib", "requests", "httpx", "aiohttp", "ftplib",
                   "smtplib", "imaplib", "poplib", "nntplib", "telnetlib", "websocket", "websockets", "paramiko", "pycurl", "xmlrpc", "asyncio",
                   "socketserver", "grpc", "zmq", "huggingface_hub", "boto3", "botocore", "wget", "ctypes", "_ctypes", "cffi", "selectors",
                   "multiprocessing.connection", "multiprocessing.managers", "logging.handlers", "subprocess", "pty", "_posixsubprocess")
# calls that start another program or run computed code (attribute or plain names; `os.` calls by their attribute)
PROCESS_CALLS = ("system", "popen", "execv", "execve", "execvp", "execvpe", "execl", "execle", "execlp", "execlpe", "spawnv", "spawnve",
                 "spawnvp", "spawnvpe", "spawnl", "spawnle", "spawnlp", "spawnlpe", "posix_spawn", "posix_spawnp", "fork_exec")
DYNAMIC_IMPORT_CALLS = ("__import__", "import_module", "find_spec", "spec_from_file_location", "load_module")
CODE_CALLS = ("exec", "eval", "compile")


def _hit(name):
    name = name or ""
    parts = name.split(".")
    return any(".".join(parts[:k]) in NETWORK_MODULES for k in range(1, len(parts) + 1))


def _literal(node):
    return isinstance(node, ast.Constant) and isinstance(node.value, str)


# the most bytes of .py files one scan reads (the route gate's submission cap; verify.py passes its own)
MAX_BYTES = 60 * 1024 * 1024
# the text encodings a .py source may declare (PEP 263): UTF-8 (the default; a BOM is fine), ASCII, Latin-1. Any other
# known codec is refused from the declaration alone, before the bytes are decoded with it (pure-Python codecs such as
# utf-7 or punycode decode in quadratic time, and a source in another encoding would read differently to this audit)
ENCODING_ALLOW = ("utf-8", "utf-8-sig", "ascii", "latin-1", "iso8859-1")
# the argument that names the module or carries the code, by keyword, per call
_NAME_KW = {"__import__": "name", "import_module": "name", "find_spec": "name", "spec_from_file_location": "name",
            "load_module": "fullname", "exec": "source", "eval": "source", "compile": "source"}


def _canon(name):
    import codecs
    try:
        return codecs.lookup(name).name
    except (LookupError, TypeError, ValueError):
        return None


def encoding_problem(data):
    """A reason when a .py file declares (PEP 263, first two lines) a known text encoding other than UTF-8 / ASCII /
    Latin-1, else None. Reads the first two lines only; the body is never decoded with the declared codec."""
    import io
    import tokenize
    try:
        enc = tokenize.detect_encoding(io.BytesIO(bytes(data[:8192])).readline)[0]
    except Exception:  # noqa: BLE001 - an unknown codec name: the parser refuses it below
        return None
    canon = _canon(enc)
    if canon is None or canon in set(_canon(x) for x in ENCODING_ALLOW):
        return None
    return "declares the text encoding %s; sources must be UTF-8, ASCII or Latin-1" % enc


def _call_arg(n, fname):
    """The call's name / code argument: the first positional one, else the matching keyword. Returns (node, hidden):
    hidden is True when a *args or **kwargs could carry it (then it is not a literal)."""
    if n.args:
        a = n.args[0]
        return (None, True) if isinstance(a, ast.Starred) else (a, False)
    kw = _NAME_KW.get(fname)
    for k in n.keywords:
        if k.arg == kw:
            return k.value, False
    if any(k.arg is None for k in n.keywords):
        return None, True
    return None, False


def scan_imports(root, allow_digests=(), max_bytes=MAX_BYTES):
    """[(relpath, what)] of the audit's hits in the .py files under `root` (regular files only, by lstat). It fails
    closed: a file that cannot be read or parsed (a syntax error, a null byte, bytes its encoding cannot decode,
    nesting too deep for the parser, too little memory) is the hit `cannot be parsed (<error>)`, a file that declares
    another text encoding is a hit, and once the files' sizes (lstat, before any read) pass `max_bytes` the file that
    passes it is the hit `beyond the audit's size limit` and the scan stops."""
    allow = set(allow_digests or ())
    out = []
    left = None if max_bytes is None else int(max_bytes)
    for dp, dns, fns in os.walk(root):
        dns[:] = [d for d in dns if d != "__pycache__"]
        for fn in sorted(fns):
            if not fn.endswith(".py"):
                continue
            p = os.path.join(dp, fn)
            rel = os.path.relpath(p, root)
            try:
                st = os.lstat(p)
            except OSError:
                continue
            if not stat.S_ISREG(st.st_mode):
                continue
            if left is not None:
                left -= st.st_size
                if left < 0:
                    out.append((rel, "beyond the audit's size limit"))
                    return out
            try:
                with open(p, "rb") as fh:
                    data = fh.read(st.st_size)
            except OSError:
                out.append((rel, "cannot be read"))
                continue
            if hashlib.sha256(data).hexdigest() in allow:
                continue
            out += source_hits(rel, data)
    return out


def source_hits(rel, data):
    """[(rel, what)] of one .py file's bytes (parsed as Python reads them: the declared encoding, else UTF-8)."""
    why = encoding_problem(data)
    if why is not None:
        return [(rel, why)]
    try:
        tree = ast.parse(data)
    except Exception as e:  # noqa: BLE001 - SyntaxError, ValueError, RecursionError, MemoryError, ...: fail closed
        return [(rel, "cannot be parsed (%s)" % type(e).__name__)]
    try:
        return tree_hits(rel, tree)
    except RecursionError:
        return [(rel, "cannot be parsed (RecursionError)")]


def tree_hits(rel, tree):
    out = []
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            out += [(rel, a.name) for a in n.names if _hit(a.name)]
        elif isinstance(n, ast.ImportFrom):
            if n.level == 0 and _hit(n.module):
                out.append((rel, n.module))
            elif n.level == 0 and n.module and any(_hit(n.module + "." + a.name) for a in n.names):
                out.append((rel, n.module + "." + ",".join(a.name for a in n.names)))
        elif isinstance(n, ast.Call):
            f = n.func
            fname = f.id if isinstance(f, ast.Name) else (f.attr if isinstance(f, ast.Attribute) else "")
            owner = f.value.id if isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name) else ""
            if fname in DYNAMIC_IMPORT_CALLS:
                arg, hidden = _call_arg(n, fname)
                if arg is not None and _literal(arg):
                    if _hit(arg.value):
                        out.append((rel, arg.value))
                elif fname not in ("spec_from_file_location", "load_module"):
                    out.append((rel, "%s(<computed name>)" % fname))
            elif fname in CODE_CALLS and isinstance(f, ast.Name):
                arg, hidden = _call_arg(n, fname)
                if hidden or arg is None or not _literal(arg):
                    out.append((rel, "%s(<computed code>)" % fname))
            elif fname in PROCESS_CALLS and (owner in ("os", "posix", "_posixsubprocess") or isinstance(f, ast.Name)):
                out.append((rel, "%s.%s (starts a program)" % (owner or "", fname)))
    return out


# ------------------------------------------------------------------------------------------------ namespace-wide counters
_SNMP_KEYS = {("Tcp", "ActiveOpens"): "tcp_active_opens", ("Udp", "OutDatagrams"): "udp_out", ("UdpLite", "OutDatagrams"): "udplite_out",
              ("Icmp", "OutEchos"): "icmp_echo_out"}
_SNMP6_KEYS = {"Udp6OutDatagrams": "udp6_out", "UdpLite6OutDatagrams": "udplite6_out", "Icmp6OutEchos": "icmp6_echo_out"}


def net_counters(snmp="/proc/net/snmp", snmp6="/proc/net/snmp6"):
    """{counter: int} of this network namespace's outbound activity (TCP active opens count v4 and v6)."""
    out = {v: 0 for v in list(_SNMP_KEYS.values()) + list(_SNMP6_KEYS.values())}
    try:
        with open(snmp) as fh:
            lines = [l.split() for l in fh if l.strip()]
        for a, b in zip(lines[0::2], lines[1::2]):
            proto = a[0].rstrip(":")
            for name, val in zip(a[1:], b[1:]):
                k = _SNMP_KEYS.get((proto, name))
                if k:
                    out[k] = int(val)
    except (OSError, ValueError, IndexError):
        out["unreadable"] = 1
    try:
        with open(snmp6) as fh:
            for l in fh:
                f = l.split()
                if len(f) == 2 and f[0] in _SNMP6_KEYS:
                    out[_SNMP6_KEYS[f[0]]] = int(f[1])
    except (OSError, ValueError):
        pass
    return out


class NetCounters(object):
    """`with NetCounters() as nc: <run the program>` -> nc.delta {counter: increase}, nc.total (sum of the increases)."""

    def __init__(self, reader=net_counters):
        self.reader = reader
        self.before = self.after = None
        self.delta = {}
        self.total = 0

    def __enter__(self):
        self.before = self.reader()
        return self

    def __exit__(self, *exc):
        self.after = self.reader()
        self.delta = {k: int(self.after.get(k, 0)) - int(self.before.get(k, 0)) for k in self.before if k != "unreadable"}
        self.total = sum(max(0, v) for v in self.delta.values())
        return False


def _parse_proc_net(path):
    out = {}
    try:
        with open(path) as fh:
            next(fh, None)
            for line in fh:
                f = line.split()
                if len(f) >= 10:
                    out[f[9]] = f[2]
    except OSError:
        pass
    return out


def _is_loopback_or_unspecified(rem):
    ip, _, port = rem.partition(":")
    if port == "0000" or set(ip) <= {"0"}:
        return True
    if len(ip) == 8:
        return ip[-2:].upper() == "7F"
    if len(ip) == 32:
        return ip.upper() == "00000000000000000000000001000000" or (ip[:24].upper() == "0000000000000000FFFF0000" and ip[-2:].upper() == "7F")
    return False


def count_remote_sockets(pids):
    """Remote (non-loopback) inet sockets held by `pids` (the method of `behavior/wire.count_remote_sockets`)."""
    inodes = set()
    for pid in pids:
        fd_dir = "/proc/{}/fd".format(pid)
        try:
            names = os.listdir(fd_dir)
        except OSError:
            continue
        for fd in names:
            try:
                target = os.readlink(os.path.join(fd_dir, fd))
            except OSError:
                continue
            if target.startswith("socket:[") and target.endswith("]"):
                inodes.add(target[8:-1])
    if not inodes:
        return 0
    n = 0
    for name in ("tcp", "tcp6", "udp", "udp6"):
        table = _parse_proc_net("/proc/net/" + name)
        for ino in inodes:
            rem = table.get(ino)
            if rem is not None and not _is_loopback_or_unspecified(rem):
                n += 1
    return n


def uid_pids(uid):
    out = []
    for d in os.listdir("/proc"):
        if not d.isdigit():
            continue
        try:
            if os.stat("/proc/" + d).st_uid == uid:
                out.append(int(d))
        except OSError:
            continue
    return out


class SocketSampler(object):
    """Samples the remote inet sockets of every process of `uid` (or of the `pids_fn()` list) every `period_s`."""

    def __init__(self, uid=None, pids_fn=None, period_s=0.5):
        self.uid, self.pids_fn, self.period_s = uid, pids_fn, float(period_s)
        self.max_seen = 0
        self.samples = 0
        self._stop = threading.Event()
        self._t = None

    def _pids(self):
        if self.pids_fn is not None:
            return list(self.pids_fn())
        return uid_pids(self.uid) if self.uid is not None else []

    def _run(self):
        while not self._stop.is_set():
            try:
                n = count_remote_sockets(self._pids())
            except Exception:  # noqa: BLE001
                n = 0
            self.samples += 1
            self.max_seen = max(self.max_seen, n)
            self._stop.wait(self.period_s)

    def __enter__(self):
        self._t = threading.Thread(target=self._run, daemon=True)
        self._t.start()
        return self

    def __exit__(self, *exc):
        self._stop.set()
        if self._t is not None:
            self._t.join(timeout=5.0)
        return False
