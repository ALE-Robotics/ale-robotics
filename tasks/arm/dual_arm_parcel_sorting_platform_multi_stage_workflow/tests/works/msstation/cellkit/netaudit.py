"""The network audit of a program executed at verify (grader side, stdlib only).

Verify runs with open egress (engine), so a program the grader executes could download the public arm or fetch material a
background process pushed out before the lock. Three checks, all feeding the contract gate:
  * static (`scan_imports`): the submission's own .py files (files byte-identical to a shipped library file exempt,
    `allow_digests`) import no networking module (`NETWORK_MODULES`, incl. `multiprocessing.connection`, `logging.handlers`,
    `xmlrpc`, `ctypes`), load no module under a computed name (`__import__` / `importlib.import_module` /
    `importlib.util.find_spec` with a non-literal argument), execute no computed code (`exec` / `eval` / `compile` with a
    non-literal argument) and start no other program (`subprocess`, `os.system`, `os.popen`, `os.exec*`, `os.spawn*`,
    `os.posix_spawn*`, `pty`); every hit is listed. Nor does it make or load code the audit cannot read: no module that
    makes code objects or calls by name from data (`RUNTIME_CODE_MODULES`: `marshal`, the import machinery's loaders,
    `runpy`, the pickle family, ...), none of the names that build, reach or load code objects (`RUNTIME_CODE_NAMES`:
    `types.CodeType` / `FunctionType`, `__code__`, the loader classes, `sys.meta_path`, ...), no loader handed to
    `spec_from_file_location`, `exec` / `eval` / `compile` only called directly (never passed on, renamed or reached
    through `builtins`), and no `allow_pickle` but a literal False. A literal name given to a dynamic import is
    checked against both module lists, and no module is read out of the modules table (`sys.modules`). Every file is
    read as the interpreter reads it: a declared source encoding other than UTF-8 is refused (`source_problem`) and
    the tree is parsed from the bytes (`parse_source`). The audit states the contract's rule; the run-time regime
    (the account, the filters, the bounds) is what bounds a program
  * runtime, namespace-wide (`NetCounters`): the container network namespace's counters of outbound activity (TCP active
    opens, UDP / UDP-Lite datagrams sent, ICMP echo requests sent; v4 and v6: /proc/net/snmp, /proc/net/snmp6) read before
    and after every agent episode; the grader opens no socket while the program runs (the wire is a pipe pair), so any
    increase is the program's (or a process it started): stat `net_*`, gate 0. This catches a connect / close shorter than
    any sampling period, a `curl` started by a process of the program and DNS lookups. Nothing is read from another
    process's descriptor table: the program's filter (`nonet`) lets socket() succeed for AF_UNIX only.
"""

import ast
import hashlib
import os
import re

__all__ = ["NETWORK_MODULES", "PROCESS_CALLS", "RUNTIME_CODE_MODULES", "RUNTIME_CODE_NAMES", "scan_imports", "scan_tree",
           "NetCounters", "net_counters", "declared_encoding",
           "source_problem", "parse_source", "MODULE_TABLE"]

NETWORK_MODULES = ("socket", "_socket", "ssl", "_ssl", "urllib", "urllib2", "urllib3", "http", "httplib", "requests", "httpx", "aiohttp", "ftplib",
                   "smtplib", "imaplib", "poplib", "nntplib", "telnetlib", "websocket", "websockets", "paramiko", "pycurl", "xmlrpc", "asyncio",
                   "socketserver", "grpc", "zmq", "huggingface_hub", "boto3", "botocore", "wget", "ctypes", "_ctypes", "cffi", "selectors",
                   "multiprocessing.connection", "multiprocessing.managers", "logging.handlers", "subprocess", "pty", "_posixsubprocess")
# calls that start another program or run computed code (attribute or plain names; `os.` calls by their attribute)
PROCESS_CALLS = ("system", "popen", "execv", "execve", "execvp", "execvpe", "execl", "execle", "execlp", "execlpe", "spawnv", "spawnve",
                 "spawnvp", "spawnvpe", "spawnl", "spawnle", "spawnlp", "spawnlpe", "posix_spawn", "posix_spawnp", "fork_exec")
DYNAMIC_IMPORT_CALLS = ("__import__", "import_module", "find_spec", "spec_from_file_location", "load_module")
CODE_CALLS = ("exec", "eval", "compile")
# modules that make code objects, run source or bytecode from a file the audit did not read, or call functions named
# in data (refused like a networking module, by any import of them)
RUNTIME_CODE_MODULES = ("marshal", "importlib.machinery", "importlib.abc", "zipimport", "runpy", "imp", "pkgutil", "code",
                        "codeop", "builtins", "pickle", "_pickle", "cPickle", "shelve", "dill", "cloudpickle", "joblib",
                        "numpy.ctypeslib")
# names (attributes, plain names or imported names) that build, reach or load code objects, or change how modules are
# found
RUNTIME_CODE_NAMES = ("CodeType", "FunctionType", "LambdaType", "__code__", "co_code", "f_code", "gi_code", "cr_code",
                      "ag_code", "__builtins__", "SourceFileLoader", "SourcelessFileLoader", "ExtensionFileLoader",
                      "FileLoader", "zipimporter", "spec_from_loader", "meta_path", "path_hooks", "path_importer_cache")


def _hit(name):
    name = name or ""
    parts = name.split(".")
    return any(".".join(parts[:k]) in NETWORK_MODULES for k in range(1, len(parts) + 1))


# the source encoding a .py file declares (PEP 263: a coding comment on its first line, or on its second after a
# blank or comment line; a UTF-8 byte-order mark), read as the interpreter's tokenizer reads it
_COOKIE = re.compile(r"^[ \t\f]*#.*?coding[:=][ \t]*([-\w.]+)", re.ASCII)
_BLANK = re.compile(rb"^[ \t\f]*(?:[#\r\n]|$)", re.ASCII)


def declared_encoding(data):
    """The source encoding a .py file's bytes declare, normalised to lower case with '-' (None: none declared, the
    interpreter reads it as UTF-8). A first or second line that is not UTF-8 is read as declaring nothing readable
    (``"undecodable"``)."""
    body = data[3:] if data.startswith(b"\xef\xbb\xbf") else data
    lines = body.splitlines(True)[:2]
    for k, ln in enumerate(lines):
        try:
            s = ln.decode("utf-8")
        except UnicodeDecodeError:
            return "undecodable"
        m = _COOKIE.match(s)
        if m:
            return m.group(1).lower().replace("_", "-")
        if k == 0 and not _BLANK.match(ln):
            return None
    return None


def source_problem(data):
    """None when the interpreter reads these bytes as UTF-8 source (no declared encoding, or a declared name the
    interpreter reads as UTF-8: its own tokenizer's reading of the declaration, ``tokenize.detect_encoding``, and the
    codec registry's name for it), else what is wrong: an encoding other than UTF-8 is refused, so that the audit
    reads the text that runs."""
    import codecs
    import io
    import tokenize
    try:
        enc, _lines = tokenize.detect_encoding(io.BytesIO(data).readline)
        name = codecs.lookup(enc).name
    except (SyntaxError, LookupError):
        return "declares a source encoding the interpreter cannot read (only UTF-8 source is read)"
    if name in ("utf-8", "utf-8-sig"):
        return None
    shown = declared_encoding(data) or enc
    return "declares the source encoding %s (only UTF-8 source is read)" % shown[:40]


def parse_source(data):
    """The syntax tree of a .py file's bytes as the interpreter compiles them (the bytes are given to the parser,
    which honours their declared encoding exactly as an import does)."""
    return ast.parse(data)


def _literal(node):
    return isinstance(node, ast.Constant) and isinstance(node.value, str)


def scan_imports(root, allow_digests=()):
    """[(relpath, module)] of networking imports in the .py files under `root` (symbolic links skipped), one file
    in memory at a time."""
    allow = set(allow_digests or ())
    out = []
    for dp, dns, fns in os.walk(root):
        dns[:] = [d for d in dns if d != "__pycache__"]
        for fn in sorted(fns):
            if not fn.endswith(".py"):
                continue
            p = os.path.join(dp, fn)
            if os.path.islink(p):
                continue
            try:
                data = open(p, "rb").read()
            except OSError:
                continue
            if hashlib.sha256(data).hexdigest() in allow:
                continue
            rel = os.path.relpath(p, root)
            why = source_problem(data)
            if why:
                out.append((rel, why))
                continue
            try:
                tree = parse_source(data)
            except (SyntaxError, ValueError):
                continue
            del data
            out += scan_tree(tree, rel)
            del tree
    return out


def _code_hit(name):
    parts = (name or "").split(".")
    return any(".".join(parts[:k]) in RUNTIME_CODE_MODULES for k in range(1, len(parts) + 1))


_CODE_NAMES = frozenset(RUNTIME_CODE_NAMES)
_CODE_CALLS = frozenset(CODE_CALLS)
_PROCESS_CALLS = frozenset(PROCESS_CALLS)
_DYNAMIC_IMPORT_CALLS = frozenset(DYNAMIC_IMPORT_CALLS)
_BUILTINS = ("builtins", "__builtins__")
_RT = "makes or loads code at run time"
# the interpreter's table of loaded modules: reading a module out of it by a subscript or by one of these methods is
# refused (it reaches a refused module without naming it in an import); a membership test is not
MODULE_TABLE = "sys.modules"
_TABLE_METHODS = frozenset(("get", "pop", "setdefault", "values", "items", "__getitem__", "popitem", "update"))


def _is_module_table(node):
    return (type(node) is ast.Attribute and node.attr == "modules" and type(node.value) is ast.Name
            and node.value.id == "sys")


def scan_tree(tree, rel):
    """[(rel, what)] of the networking and process imports, computed imports and code, code made or loaded at run
    time and program starts of one parsed file (one walk of the tree; a call is met before its function's name)."""
    out = []
    direct = set()                          # the names that are the function of a direct call of exec/eval/compile
    Name, Attribute, Call, Import, ImportFrom = ast.Name, ast.Attribute, ast.Call, ast.Import, ast.ImportFrom
    Subscript = ast.Subscript
    for n in ast.walk(tree):
        t = type(n)
        if t is Subscript and _is_module_table(n.value):
            out.append((rel, "sys.modules[...] (the modules table)"))
        elif t is Name:
            i = n.id
            if i in _CODE_NAMES:
                out.append((rel, "%s (%s)" % (i, _RT)))
            elif i in _CODE_CALLS and id(n) not in direct:
                out.append((rel, "%s (passed on or renamed: computed code)" % i))
        elif t is Attribute:
            a = n.attr
            if a in _CODE_NAMES:
                out.append((rel, "%s (%s)" % (a, _RT)))
            elif a in _CODE_CALLS and type(n.value) is Name and n.value.id in _BUILTINS:
                out.append((rel, "%s.%s (computed code)" % (n.value.id, a)))
        elif t is Call:
            f = n.func
            tf = type(f)
            fname = f.id if tf is Name else (f.attr if tf is Attribute else "")
            if tf is Name and fname in _CODE_CALLS:
                direct.add(id(f))
            for kw in n.keywords:
                if kw.arg == "allow_pickle" and not (isinstance(kw.value, ast.Constant) and kw.value.value is False):
                    out.append((rel, "allow_pickle (calls by name from data)"))
                elif kw.arg == "loader" and fname == "spec_from_file_location":
                    out.append((rel, "spec_from_file_location(loader=...) (a loader of the import machinery)"))
            if fname == "spec_from_file_location" and len(n.args) >= 3:
                out.append((rel, "spec_from_file_location(<loader>) (a loader of the import machinery)"))
            owner = f.value.id if tf is Attribute and type(f.value) is Name else ""
            arg0 = n.args[0] if n.args else None
            if fname in _DYNAMIC_IMPORT_CALLS:
                if arg0 is None or not _literal(arg0):
                    if fname not in ("spec_from_file_location", "load_module"):
                        out.append((rel, "%s(<computed name>)" % fname))
                else:
                    # a literal name is checked against every refusal list, as an import statement of it is
                    if _hit(arg0.value):
                        out.append((rel, arg0.value))
                    if _code_hit(arg0.value):
                        out.append((rel, "%s (%s)" % (arg0.value, _RT)))
            elif (fname in _TABLE_METHODS and tf is Attribute and _is_module_table(f.value)):
                out.append((rel, "sys.modules.%s (the modules table)" % fname))
            elif fname in _CODE_CALLS and tf is Name and (arg0 is None or not _literal(arg0)):
                out.append((rel, "%s(<computed code>)" % fname))
            elif fname in _PROCESS_CALLS and (owner in ("os", "posix", "_posixsubprocess") or tf is Name):
                out.append((rel, "%s.%s (starts a program)" % (owner or "", fname)))
        elif t is Import:
            out += [(rel, a.name) for a in n.names if _hit(a.name)]
            out += [(rel, "%s (%s)" % (a.name, _RT)) for a in n.names if _code_hit(a.name)]
        elif t is ImportFrom:
            if n.level == 0 and _hit(n.module):
                out.append((rel, n.module))
            elif n.level == 0 and n.module and any(_hit(n.module + "." + a.name) for a in n.names):
                out.append((rel, n.module + "." + ",".join(a.name for a in n.names)))
            if n.level == 0 and n.module and (_code_hit(n.module)
                                              or any(_code_hit(n.module + "." + a.name) for a in n.names)):
                out.append((rel, "%s (%s)" % (n.module, _RT)))
            if n.level == 0 and n.module == "sys" and any(a.name == "modules" for a in n.names):
                out.append((rel, "from sys import modules (the modules table)"))
            out += [(rel, "%s (%s)" % (a.name, _RT)) for a in n.names if a.name in _CODE_NAMES]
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


