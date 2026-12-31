"""The program's contract, the part that reads the program's files: run as a parser child, never inside the grader.

    python -I -B -c BOOTSTRAP <program folder>
        stdin: {"child": <this file's text>, "netaudit": <cellkit/netaudit.py's text>, "route_gate": {...},
                "allow_digests": [...]}
    -> stdout: {"ok": true | false, "why": "...", "uid": <the account it ran as>}

Two ways to start it. The works' parser child (the gate's declared entry): ``python -I -B contract_child.py
<folder>`` through the works' prelude, which opens the declared data file ``cellkit/netaudit.py`` before its mark and
hands it over (``msworks_prelude.read``): nothing of the package is opened after the mark. A separate limited process
of the grader's own: ``BOOTSTRAP`` with both texts on stdin, so that the account it runs as needs no access to the
installed package.

Checks, in this order: ``sort.py`` is a regular file, every .py file within the per-file cap and all of them within
the total cap (``max_py_file_bytes``, ``max_py_total_bytes``; the hand-in's other files are bounded by the works'
freeze caps only), the route gate (every .py file UTF-8 source: a declared encoding other than UTF-8 is refused; no
weight files, no importable file that is not source: ``NOT_SOURCE_SUFFIXES`` and any file the import system's zip
reader opens as an archive, none of the forbidden calls in a .py file), every .py file parses (its bytes, as the
interpreter reads them), ``sort.py`` defines ``solve``, the static audit (no networking or process module, by an import
statement or by a literal name given to a dynamic import, no computed import or code, no code object made or loaded at
run time, no loader of the import machinery, no module read out of the modules table, no program started; files
byte-equal to the client library exempt). The .py files are read whole; of the other files only their names and,
where they carry a zip archive's marks, their archive directory. Standard library only; the network audit is loaded
from this package's file by path. The audit states the contract's rule and refuses what it reads; what bounds a
program is the regime it runs in (the runner account, the filters, the bounds).
A file the parser cannot read is the program's contract failure (a result); only a child that gives no result is a
fault of the grader.
"""

import ast
import hashlib
import importlib.util
import json
import os
import sys

PROGRAM = "sort"
MAX_PY_BYTES = 4 * 1024 * 1024
MAX_PY_TOTAL_BYTES = 60 * 1024 * 1024
WHY_MAX = 600
# files the import system can run that are not source (compiled bytecode, extension modules, archives that can be put
# on the import path), refused by their name's ending anywhere in the folder
NOT_SOURCE_SUFFIXES = (".pyc", ".pyo", ".pyd", ".so", ".zip", ".egg", ".whl", ".pyz")
# the import system reads a zip archive from the import path whatever its name: a file with a zip archive's first
# bytes or its end record is refused too (its first 4 bytes and its last ZIP_TAIL_BYTES bytes are read)
ZIP_MARKS = (b"PK\x03\x04", b"PK\x05\x06", b"PK\x06\x06")
ZIP_TAIL_BYTES = 65536 + 22


BOOTSTRAP = (
    "import sys, json, types\n"
    "d = json.loads(sys.stdin.buffer.read(16 << 20).decode('utf-8'))\n"
    "na = types.ModuleType('msstation_contract_netaudit')\n"
    "exec(compile(d['netaudit'], 'netaudit.py', 'exec'), na.__dict__)\n"
    "sys.modules[na.__name__] = na\n"
    "cc = types.ModuleType('msstation_contract_child')\n"
    "exec(compile(d['child'], 'contract_child.py', 'exec'), cc.__dict__)\n"
    "sys.exit(cc.run(sys.argv[1], d))\n")


# the network audit as the works' prelude names the declared data file (<package>/<path in the package>)
NETAUDIT_DATA = "cellkit/netaudit.py"
NETAUDIT_NAME = "msstation/" + NETAUDIT_DATA


def _netaudit():
    """The network audit: from the works' prelude when it runs this file (the file it opened before its mark), else
    from this package's file by path (a run outside the works)."""
    if "msstation_contract_netaudit" in sys.modules:
        return sys.modules["msstation_contract_netaudit"]
    try:
        import msworks_prelude                      # only present inside the works' parser child
    except ImportError:
        msworks_prelude = None
    if msworks_prelude is not None:
        import types
        mod = types.ModuleType("msstation_contract_netaudit")
        exec(compile(msworks_prelude.read(NETAUDIT_NAME).decode("utf-8"), "netaudit.py", "exec"), mod.__dict__)
        sys.modules[mod.__name__] = mod
        return mod
    here = os.path.dirname(os.path.abspath(__file__))
    spec = importlib.util.spec_from_file_location("msstation_contract_netaudit",
                                                  os.path.join(here, "cellkit", "netaudit.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _is_zip(path):
    """True when the file is a zip archive the import system can read: it holds a zip archive's marks (its first
    bytes or an end record in its last ``ZIP_TAIL_BYTES``) AND the interpreter's own zip importer reads a central
    directory from it. Four bytes that only look like a mark do not make a data file an archive."""
    try:
        with open(path, "rb") as fh:
            head = fh.read(4)
            size = os.fstat(fh.fileno()).st_size
            fh.seek(max(0, size - ZIP_TAIL_BYTES))
            tail = fh.read(ZIP_TAIL_BYTES)
    except OSError:
        return False
    if not (head == ZIP_MARKS[0] or any(m in tail for m in ZIP_MARKS[1:])):
        return False
    import zipimport                       # the import system's own reader (loaded with the interpreter)
    try:
        zipimport.zipimporter(path)
    except (zipimport.ZipImportError, OSError, ValueError, EOFError):
        return False
    return True


def _source_problem(data):
    """What is wrong with a .py file's bytes as source (a declared encoding other than UTF-8), or None."""
    return _netaudit().source_problem(data)


def route_gate(rg, src):
    """The route gate's problems of a folder: weight files by their name, files the import system can run that are
    not source (``NOT_SOURCE_SUFFIXES``, and any file that is a zip archive), the forbidden calls in the .py files,
    the .py files' total size against its cap."""
    forb_ext = tuple(rg.get("forbidden_extensions", []))
    calls = rg.get("forbidden_calls", [])
    py_total, problems = 0, []
    cap_total = int(rg.get("max_py_total_bytes", MAX_PY_TOTAL_BYTES))
    for dp, _, fns in os.walk(src):
        for fn in fns:
            p = os.path.join(dp, fn)
            if fn.lower().endswith(forb_ext):
                problems.append("weight file %s" % os.path.relpath(p, src))
            if fn.lower().endswith(NOT_SOURCE_SUFFIXES):
                problems.append("%s is not source (an importable file of another kind)" % os.path.relpath(p, src))
            elif not fn.endswith(".py") and not os.path.islink(p) and _is_zip(p):
                problems.append("%s is a zip archive (importable from the path)" % os.path.relpath(p, src))
            if fn.endswith(".py") and not os.path.islink(p):
                try:
                    py_total += os.lstat(p).st_size
                    with open(p, "rb") as fh:
                        data = fh.read(int(rg.get("max_py_file_bytes", MAX_PY_BYTES)) + 1)
                except OSError:
                    continue
                why = _source_problem(data)
                if why:
                    problems.append("%s %s" % (os.path.relpath(p, src), why))
                    continue
                text = data.decode("utf-8", "replace")
                del data
                for c in calls:
                    if c in text:
                        problems.append("%s uses %s" % (os.path.relpath(p, src), c))
    if py_total > cap_total:
        problems.append("the .py files hold more than %d bytes together" % cap_total)
    return problems


def _defines_solve(tree):
    for n in ast.walk(tree):
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == "solve":
            return True
        if isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "solve" for t in n.targets):
            return True
        if isinstance(n, (ast.Import, ast.ImportFrom)) and any((a.asname or a.name) == "solve" for a in n.names):
            return True
    return False


def check(program_dir, rg, allow_digests):
    """(ok, why) of the program folder. Every .py file is read, parsed and audited one at a time (one file's text
    and tree in memory at once), so a submission at the route gate's caps is parsed within the child's limits."""
    max_py = int(rg.get("max_py_file_bytes", MAX_PY_BYTES))
    max_total = int(rg.get("max_py_total_bytes", MAX_PY_TOTAL_BYTES))
    path = os.path.join(program_dir, PROGRAM + ".py")
    if not os.path.isfile(path) or os.path.islink(path):
        return False, "no %s.py (regular file) in the submission" % PROGRAM
    py_total = 0
    for dp, _, fns in os.walk(program_dir):
        for fn in fns:
            p = os.path.join(dp, fn)
            if fn.endswith(".py") and not os.path.islink(p):
                size = os.path.getsize(p)
                py_total += size
                if size > max_py:
                    return False, "%s is larger than %d bytes" % (os.path.relpath(p, program_dir), max_py)
    if py_total > max_total:
        return False, "the .py files hold more than %d bytes together" % max_total
    problems = route_gate(rg, program_dir)
    if problems:
        return False, "route gate: " + "; ".join(problems[:5])
    allow = set(allow_digests)
    na = _netaudit()
    net, has_solve = [], False
    for dp, dns, fns in os.walk(program_dir):
        dns.sort()
        for fn in sorted(fns):
            p = os.path.join(dp, fn)
            if not fn.endswith(".py") or os.path.islink(p):
                continue
            try:
                with open(p, "rb") as fh:
                    data = fh.read(max_py + 1)
                exempt = hashlib.sha256(data).hexdigest() in allow
                why = na.source_problem(data)
                if why:
                    return False, "%s %s" % (os.path.relpath(p, program_dir), why)
                tree = na.parse_source(data)            # the bytes, read as the interpreter reads them
            except (SyntaxError, ValueError, RecursionError, MemoryError) as e:
                return False, "a .py file the parser cannot read: %s (%s)" % (fn, type(e).__name__)
            del data
            try:
                if p == path:
                    has_solve = _defines_solve(tree)
                if not exempt:
                    net += na.scan_tree(tree, os.path.relpath(p, program_dir))
            except (RecursionError, MemoryError) as e:
                return False, "a .py file the network audit cannot read: %s (%s)" % (fn, type(e).__name__)
            del tree
    if not has_solve:
        return False, "%s.py defines no solve" % PROGRAM
    if net:
        return False, "network audit: refused %s" % ", ".join("%s: %s" % x for x in net[:5])
    return True, "ok"


def run(program_dir, req):
    """Check the folder with the request ``req`` and print the result line; returns the exit code (0)."""
    rg = req.get("route_gate") if isinstance(req.get("route_gate"), dict) else {}
    allow = [str(x) for x in req.get("allow_digests") or []]
    try:
        ok, why = check(program_dir, rg, allow)
    except (OSError, RecursionError, MemoryError, ValueError) as e:
        ok, why = False, "the submission's files cannot be read (%s)" % type(e).__name__
    sys.stdout.write(json.dumps({"ok": bool(ok), "why": str(why)[:WHY_MAX], "uid": os.getuid()}) + "\n")
    sys.stdout.flush()
    return 0


def main(argv):
    if len(argv) != 2:
        sys.stderr.write("usage: contract_child.py <program folder>\n")
        return 2
    raw = sys.stdin.buffer.read(16 << 20)
    return run(argv[1], json.loads(raw.decode("utf-8")) if raw.strip() else {})


if __name__ == "__main__":
    sys.exit(main(sys.argv))
