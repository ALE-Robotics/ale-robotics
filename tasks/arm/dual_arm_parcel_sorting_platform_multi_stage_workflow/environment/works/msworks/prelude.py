"""The works' prelude: the first program of every declared parser child (standard library only).

The launcher (module childrun) execs, as the parser account,

    <python> <the entry's own interpreter options> <this file> - <the entry's arguments>

with the prelude's spec (JSON: the program, the declared imports and works files, the configured asset folders) in the
environment variable MSWORKS_PRELUDE_SPEC, not on the command line (which other accounts can read), and the status pipe
of the launch left open (its number in MSWORKS_STATUS_FD); both are taken out of os.environ here, so that no
program the entry starts inherits them (the process's initial environment block, which /proc shows to the same
account and root, keeps them for the life of the process: the spec leaves the command line, not the process). (A spec given in place of "-" is still read: a direct run in a test.)
Before the package's program runs, the prelude

  1. checks the entry's program: a script is read and compiled, a module is found, inline code is compiled;
  2. imports every module the plugin declared for its children (child_imports);
  3. opens every works file the plugin declared (child_data), as this account, by name (a folder: every file below it,
     links followed and their targets opened; a dangling link or one whose target this account cannot read fails here);

and only then writes the mark "P" ("prepared") on the status pipe and hands over to the entry (its work runs as
`__main__`, with sys.argv as the entry would see it). When one of the three steps fails it writes
"F<reason>\\n" (`entry_unreadable`, `entry_invalid`, `entry_missing`, `import <module> <exception>`,
`data <name> <errno name>`) and ends: an end before the mark is the works' business, never the hand-in's (nothing of the
hand-in has been read: the prelude reads neither stdin nor the job folder's in/). After the mark one more byte may
follow: "M" when the entry ended by a MemoryError (the parser's own allocation refused under its address-space limit).
Nothing a child prints decides anything.

After the mark the prelude watches the entry (an audit hook): a read open made by Python code in this process that
cannot succeed, of a path outside the job folder (the working directory; the import system's look for a cached
compiled module left out), is reported on the status pipe as a line "U<kind> <errno name> <path>\\n" (at most
MAX_REPORTS lines), the kind of the path being `data` (a declared file, or below a declared folder), `asset` (below a
configured asset folder of the works), `package` (below the entry's own folder or a folder of sys.path outside the
interpreter's), `interpreter` (below the interpreter's own library folders: the standard library and the site folders,
as sysconfig names them) or `other`. These lines are kept in the works' log and
decide nothing: a library tries paths and handles the failures itself. What decides is the end: when the exception
that ended the entry is an OSError with a file name, or an ImportError, the prelude writes one line
"C<kind> <errno name or ImportError> <path or module>\\n" (the cause; kind `import` for an ImportError, `job` for a
path in the job folder), and the works decide from it alone whether a crash was an undeclared need of the works
(module gates.classify_child). The watch cannot see opens made by native code (a simulator's model and mesh loader, a
CAD kernel) or by processes the entry starts: what those read of the works is proved before the mark (step 3) and by
the boot self-test (mode "selftest", below), not by the watch.

What the prelude opened is offered to the entry as the module `msworks_prelude` (in sys.modules; no file of that name
exists), so that the entry does not open works files itself after the mark:
    msworks_prelude.PREPARED      True
    msworks_prelude.names()       the declared data names
    msworks_prelude.path(name)    the absolute path the works resolved for a declared name (a file or a folder)
    msworks_prelude.read(name)    the bytes of a declared file (from the descriptor the prelude holds)
    msworks_prelude.open(name)    a binary file object over those bytes
    msworks_prelude.fd_path(name) "/proc/self/fd/<n>" of the descriptor the prelude holds (for a library that wants
                                  a path)
    msworks_prelude.files(name)   the relative paths of the files the prelude opened below a declared folder
    msworks_prelude.read(name, rel) / open(name, rel)   a file below a declared folder (`rel` one of files(name))
    msworks_prelude.MODE          "run" (a job) or "selftest" (the boot self-test); SELFTEST is MODE == "selftest"
    msworks_prelude.loading(path) the entry is about to give the works file `path` to a native loader: the prelude
                                  opens it once as this account (an OSError naming the file when it cannot) and writes
                                  "L<path>\\n" on the status pipe (the works keep one line per file in the boot log)
A program run outside the works (its own tests) finds no such module: `import msworks_prelude` raises ImportError.

Mode "selftest" (the works' boot self-test of every declared entry): the same three steps, the mark, then the entry's
top level under the __name__ "__msworks_selftest__" (its imports and definitions; an entry that gives works files to a
native loader loads every one of them there, each announced by loading()), then the line SELFTEST_OK on stdout.
"""

import os
import sys

SELFTEST_OK = "msworks-child-selftest-ok"
MAX_KEPT_OPEN = 64
MAX_FOLDER_FILES = 100000
MAX_REPORTS = 8                                        # "U" lines on the status pipe (each at most 240 bytes)
MAX_LOADED = 512                                       # "L" lines on the status pipe (each at most 240 bytes)
MAX_LOADED_BYTES = 48 << 10                            # and their bytes (the status pipe is read when the entry ends)
SPEC_ENV = "MSWORKS_PRELUDE_SPEC"
_EXIT = 86                                             # the prelude's own exit code when it ends before the mark


def _main():
    here = os.path.dirname(os.path.abspath(__file__))
    if sys.path and sys.path[0] and os.path.abspath(sys.path[0]) == here:
        del sys.path[0]                               # the interpreter put this file's folder first: not the entry's
    raw_fd = os.environ.pop("MSWORKS_STATUS_FD", "")
    raw_spec = os.environ.pop(SPEC_ENV, None)
    fd = int(raw_fd) if raw_fd.isdigit() else None
    if fd is not None:
        try:
            os.set_inheritable(fd, False)             # no program the entry starts gets the pipe
        except OSError:
            fd = None

    def say(b):
        if fd is not None:
            try:
                os.write(fd, b)
            except OSError:
                pass

    def fail(why):
        say(("F%s\n" % why).encode("ascii", "replace")[:300])
        sys.stdout.flush()
        os._exit(_EXIT)

    import builtins
    import io
    import json
    import types
    try:
        spec = json.loads(raw_spec if sys.argv[1] == "-" else sys.argv[1])
        entry = spec["entry"]
        mode = spec.get("mode", "run")
        imports = list(spec.get("imports") or [])
        data = list(spec.get("data") or [])
        if not isinstance(spec.get("assets") or [], list):
            raise ValueError("assets")
    except Exception:  # noqa: BLE001 - the works' own launch spec
        fail("prelude_spec")
    rest = sys.argv[2:]

    # 1. the entry's program
    code = None
    if "script" in entry:
        script = entry["script"]
        try:
            with open(script, "rb") as fh:
                src = fh.read()
        except OSError:
            fail("entry_unreadable")
        try:
            code = compile(src, script, "exec", dont_inherit=True)
        except (SyntaxError, ValueError):
            fail("entry_invalid")
        if entry.get("path0"):
            sys.path.insert(0, os.path.dirname(os.path.realpath(script)))
    elif "module" in entry:
        if entry.get("path0"):
            sys.path.insert(0, os.getcwd())
        import importlib.util
        try:
            found = importlib.util.find_spec(entry["module"])
        except Exception:  # noqa: BLE001 - a parent package that cannot be imported
            found = None
        if found is None:
            fail("entry_missing")
    elif "code" in entry:
        try:
            code = compile(entry["code"], "<string>", "exec", dont_inherit=True)
        except (SyntaxError, ValueError):
            fail("entry_invalid")
    else:
        fail("prelude_spec")

    # 2. the declared imports
    for m in imports:
        try:
            __import__(m)
        except BaseException as exc:  # noqa: BLE001 - any end of a works import is the works'
            fail("import %s %s" % (str(m)[:80], type(exc).__name__))

    # 3. the declared works files, opened as this account by name
    kept, paths, below = {}, {}, {}
    for item in data:
        try:
            name, path = str(item[0]), str(item[1])
        except (TypeError, IndexError):
            fail("prelude_spec")
        paths[name] = path
        try:
            if os.path.isdir(path):
                got = []
                os.close(os.open(path, os.O_RDONLY | os.O_DIRECTORY))
                seen_dirs = {os.path.realpath(path)}
                for dirpath, dirnames, filenames in os.walk(path, followlinks=True, onerror=_raise):
                    keep = []
                    for dn in sorted(dirnames):               # a linked folder is walked once (no loop)
                        real = os.path.realpath(os.path.join(dirpath, dn))
                        if real not in seen_dirs:
                            seen_dirs.add(real)
                            keep.append(dn)
                    dirnames[:] = keep
                    for fn in sorted(filenames):
                        p = os.path.join(dirpath, fn)
                        rel = os.path.relpath(p, path).replace(os.sep, "/")
                        try:
                            os.close(os.open(p, os.O_RDONLY))     # a link: its target, as this account
                        except OSError as exc:
                            import errno
                            fail("data %s/%s %s" % (name[:120], rel[:120], errno.errorcode.get(exc.errno, "error")))
                        got.append(rel)
                        if len(got) > MAX_FOLDER_FILES:
                            fail("data %s too_many_files" % name[:120])
                below[name] = got
            else:
                k = os.open(path, os.O_RDONLY)
                if len(kept) < MAX_KEPT_OPEN:
                    kept[name] = k
                else:
                    os.close(k)
        except OSError as exc:
            import errno
            fail("data %s %s" % (name[:120], errno.errorcode.get(exc.errno, "error")))

    def _pread_all(k):
        out, off = [], 0
        while True:
            b = os.pread(k, 1 << 20, off)
            if not b:
                return b"".join(out)
            out.append(b)
            off += len(b)

    pm = types.ModuleType("msworks_prelude")
    pm.PREPARED = True
    pm.names = lambda: sorted(paths)
    pm.path = lambda name: paths[name]
    pm.files = lambda name: list(below[name])

    def read(name, rel=None):
        if rel is not None:                           # a file below a declared folder (one the prelude opened)
            if name not in below or rel not in set(below[name]):
                raise KeyError("%s is not a file the works opened below %s" % (rel, name))
            with open(os.path.join(paths[name], *rel.split("/")), "rb") as fh:
                return fh.read()
        if name in kept:
            return _pread_all(kept[name])
        with open(paths[name], "rb") as fh:           # one of more than MAX_KEPT_OPEN files: opened once already
            return fh.read()
    pm.read = read
    pm.open = lambda name, rel=None: io.BytesIO(read(name, rel))
    pm.fd_path = lambda name: "/proc/self/fd/%d" % kept[name]
    pm.MODE = "selftest" if mode == "selftest" else "run"
    pm.SELFTEST = pm.MODE == "selftest"
    n_loaded = [0, 0]                                 # lines and bytes written (the pipe is read when the entry ends)

    def loading(path):
        p = os.path.abspath(os.fsdecode(path))
        os.close(os.open(p, os.O_RDONLY))             # an OSError naming the file when this account cannot read it
        b = (("L%s" % p).encode("utf-8", "replace")[:239]).replace(b"\n", b" ") + b"\n"
        if n_loaded[0] < MAX_LOADED and n_loaded[1] + len(b) <= MAX_LOADED_BYTES:
            n_loaded[0] += 1
            n_loaded[1] += len(b)
            say(b)
        return p
    pm.loading = loading
    sys.modules["msworks_prelude"] = pm

    # the mark: from here on the program's end follows the rules of a started parser
    say(b"P")
    report, cause = _watch(say, list(paths.values()), [str(a) for a in (spec.get("assets") or [])],
                           entry.get("script"))
    run_name = "__main__" if mode == "run" else "__msworks_selftest__"
    try:
        if "module" in entry:
            import runpy
            if mode == "run":
                sys.argv = [entry["module"]] + rest
                runpy.run_module(entry["module"], run_name="__main__", alter_sys=True)
            else:
                sys.argv = [entry["module"]]
                runpy.run_module(entry["module"], run_name=run_name, alter_sys=False)
        elif "script" in entry:
            mod = types.ModuleType(run_name)
            mod.__file__ = entry["script"]
            mod.__builtins__ = builtins
            if mode == "run":
                sys.modules["__main__"] = mod
                sys.argv = [entry["script"]] + rest
            else:
                sys.argv = [entry["script"]]
            exec(code, mod.__dict__)
        elif mode == "run":
            mod = types.ModuleType("__main__")
            mod.__builtins__ = builtins
            sys.modules["__main__"] = mod
            sys.argv = ["-c"] + rest
            exec(code, mod.__dict__)
    except MemoryError:
        say(b"M")
        raise
    except ImportError as exc:                        # the import that ended the program: its module is the cause
        cause("import", "ImportError", str(getattr(exc, "name", None) or "?"))
        raise
    except OSError as exc:                            # the open that ended the program: its file is the cause
        fn = getattr(exc, "filename", None)
        if isinstance(fn, (str, bytes)):
            import errno
            cause(None, errno.errorcode.get(exc.errno or 0, "error"), fn)
        raise
    if mode != "run":
        sys.stdout.write(SELFTEST_OK + "\n")
        sys.stdout.flush()


def _raise(exc):
    raise exc


def _under(p, roots):
    for r in roots:
        if p == r or p.startswith(r.rstrip(os.sep) + os.sep):
            return True
    return False


def _bytecode_probe(p):
    """The import system's look for a cached compiled module (a missing one is never a need: the source is used)."""
    return p.endswith(".pyc") and os.path.basename(os.path.dirname(p)) == "__pycache__"


def _interpreter_libs():
    """The interpreter's own library folders: the standard library (and its compiled part) and the site folders, of
    the environment and of its base installation, as sysconfig names them; not the whole prefix."""
    import sysconfig
    out = set()
    base = {"base": sys.base_prefix, "platbase": sys.base_exec_prefix, "installed_base": sys.base_prefix,
            "installed_platbase": sys.base_exec_prefix}
    for scheme_vars in (None, base):
        try:
            paths = sysconfig.get_paths(vars=scheme_vars) if scheme_vars else sysconfig.get_paths()
        except Exception:  # noqa: BLE001 - a scheme this interpreter does not know
            continue
        for k in ("stdlib", "platstdlib", "purelib", "platlib"):
            if paths.get(k):
                out.add(os.path.abspath(paths[k]))
    if getattr(os, "__file__", None):
        out.add(os.path.dirname(os.path.abspath(os.__file__)))
    return sorted(out)


def _watch(say, data_paths, asset_roots, script):
    """The audit hook of the entry's run: returns (report, cause). report(kind, why, path) writes one "U" line (kind
    None: the path's own kind) unless the path lies in the job folder or was reported already; cause(kind, why, path)
    writes the one "C" line of the exception that ended the entry."""
    import errno
    job = os.path.abspath(os.getcwd())
    data = [os.path.abspath(p) for p in data_paths]
    allowed = [job]
    assets = [os.path.abspath(p) for p in asset_roots]
    interp = _interpreter_libs()
    own = [os.path.dirname(os.path.abspath(script))] if script else []
    state = {"n": 0, "seen": set(), "busy": False}

    def kind_of(p):
        if _under(p, [job]):
            return "job"
        if _under(p, data):
            return "data"
        if _under(p, assets):
            return "asset"
        if _under(p, own):
            return "package"
        roots = [os.path.abspath(x) for x in sys.path if isinstance(x, str) and x]
        if _under(p, [r for r in roots if not _under(r, interp)]):
            return "package"
        if _under(p, interp):
            return "interpreter"
        return "other"

    def report(kind, why, path):
        try:
            p = os.fsdecode(path)
        except (TypeError, ValueError):
            return
        if kind != "import":
            p = os.path.abspath(p)
            if _under(p, allowed):
                return
            kind = kind or kind_of(p)
        key = (kind, p)
        if key in state["seen"] or state["n"] >= MAX_REPORTS:
            return
        state["seen"].add(key)
        state["n"] += 1
        line = "U%s %s %s" % (kind, why, p)
        say((line.encode("utf-8", "replace")[:239]).replace(b"\n", b" ") + b"\n")

    def cause(kind, why, path):
        try:
            p = os.fsdecode(path)
        except (TypeError, ValueError):
            return
        if kind != "import":
            p = os.path.abspath(p)
            kind = kind_of(p)
        line = "C%s %s %s" % (kind, why, p)
        say((line.encode("utf-8", "replace")[:239]).replace(b"\n", b" ") + b"\n")

    write_flags = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND

    def hook(event, args):
        if event != "open" or state["busy"] or state["n"] >= MAX_REPORTS:
            return
        state["busy"] = True
        try:
            path, mode, flags = (tuple(args) + (None, None, None))[:3]
            if not isinstance(path, (str, bytes)):
                return                                # an open of a descriptor
            if isinstance(flags, int) and flags & write_flags:
                return
            if isinstance(mode, str) and any(c in mode for c in "wax+"):
                return
            p = os.path.abspath(os.fsdecode(path))
            if _under(p, allowed) or _bytecode_probe(p) or os.access(p, os.R_OK):
                return
            try:
                os.stat(p)
                why = "EACCES"
            except OSError as exc:
                why = errno.errorcode.get(exc.errno or 0, "error")
            report(None, why, p)
        except Exception:  # noqa: BLE001 - the watch never changes what the entry does
            pass
        finally:
            state["busy"] = False

    sys.addaudithook(hook)
    return report, cause


if __name__ == "__main__":
    _main()
