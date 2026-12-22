"""The gate plugin interface.

A gate plugin is a module with

    GATE = {"stage": <n>, "key": "<stage-key>", "items": [<every acceptance item id it may report>]}
    def run_gate(ctx) -> {"passed": bool, "q": float, "items": [{"id": str, "ok": bool, "public": str}],
                          "deliver": {relpath: bytes | str | {"file": path}}, "private": <JSON value>}

and optionally

    def on_open(ctx) -> {"deliver": {...}, "private": ...}       when its stage opens
    def on_kit(ctx) -> {"deliver": {...}, "private": ...}        (a stage charged by kits) when a kit is charged
    def recompute(vctx) -> {"passed", "q", "items"}               the verifier's re-computation (module verify)
    def score_deployment(vctx) -> {"q", "passed", "metrics", "reason"}   (the deployment stage, module verify)

A facility plugin is a module with

    FACILITY = {"name": "<name>", "stages": [<n>, ...]}
    def start(fctx) -> an object with handle(method, params) -> result (a JSON value) or
                       {"error": code, "detail": text}; optional close()

run by the service in its own process while one of its stages is open (module facility_host).

Declarations of a gate's (GATE) or a facility's (FACILITY) parser children. In the real regime every gate and every
facility states "child_entries" (an empty list: it runs no child) and, when it runs children, "child_imports",
"child_data" and (a gate) "child_wall_s"; a plugin without them is refused when the service loads it (the development
regime only notes it). Every ctx.child / fctx.child / vctx.child call must then be one of the declared entries (an
undeclared program is the plugin's error, a fault of the works only).

    "child_entries": [argv | {"argv": argv, "imports": [...], "data": [...]}, ...]
                                    every program its children run, as ctx.child's argv starts (argv[0] None: the
                                    configured interpreter; "{in}", "{out}" ... may stand in it): `[None, "-I", "-B",
                                    <script>, ...]`, `[None, "-I", "-B", "-m", <module>, ...]` or `[None, "-I", "-B",
                                    "-c", <code>]`. A call matches the longest declared entry that its argv starts with.
    "child_imports": [module, ...]  modules the works' prelude imports before the entry runs (the imports the entry
                                    makes inside its functions; its top level's imports may be listed too)
    "child_data": [rel | {"package": name, "path": rel} | {"asset": key, "path": rel}, ...]
                                    the works' own files and folders the children open: a path relative to the folder
                                    of the plugin's top-level package (named "<package>/<rel>"), of another top-level
                                    package (named "<name>/<rel>"), or of an asset folder the configuration names
                                    under `assets` (named "asset:<key>/<rel>"; rel "." the whole folder, named
                                    "asset:<key>"); the prelude opens each by name as the parser account before the
                                    entry runs (a folder: every regular file below it) and offers them to the entry
                                    under that name (module prelude). There is no form for the hidden folder: hidden
                                    values reach a child by stdin only.
    "child_limits": {"mem_bytes": n, "cpu_s": s}
                                    the smallest address space and CPU seconds the plugin's calls give a child (an
                                    entry's dict form may state its own "limits"): the boot self-test runs the entry
                                    under them; a call below them is the plugin's error (the development regime notes
                                    it). Without it the self-test runs at the configuration's ceilings (a note).
    "child_wall_s": seconds         (GATE) the sum of the wall guards (timeout_s) of the ctx.child calls one run_gate
                                    makes. The works run a child that ended by a limit or a crash once more, so the
                                    gate's wall limit (GATE["timeout_s"], at most gate_timeout_s) must cover two runs
                                    and the works' own margin: timeout_s >= 2 x child_wall_s + CHILD_WALL_MARGIN_S,
                                    checked when the service loads the gate; a ctx.child call whose wall guard would pass
                                    the declared sum is the plugin's error (a fault of the works only, never the
                                    agent's).

Every declared entry runs through the works' prelude: it checks the program, imports child_imports, opens child_data and
then sets the mark "prepared" on the launcher's status pipe before the entry's own code runs. A child that ends before
the mark ended for the works' reasons (`works`, reason `unprepared:<what failed>`); after the mark its end follows the
published limits (classify_child). Nothing a child prints decides its outcome. At each service start the works start
every declared entry once as the parser account in the prelude's self-test mode (the three steps, the mark, the entry's
top level under another __name__ than "__main__"), before the service reports ready; an entry that fails twice fails
the service's start. An entry's work therefore runs under `if __name__ == "__main__":`.

`check_result` validates what a gate returns; `public_report` is what the agent learns: every item with its
text for a stage with published rules; for a stage judged on hidden truth only passed and the ids of the failed items
(ids from the plugin's declared list).
"""

import importlib
import os
import re
import sys

from .canon import canonical, check_json_value, finite_number, loads_strict
from .draw import Drawer, draw as _draw

__all__ = ["GateError", "GateContext", "load_gate", "load_facility", "check_result", "public_report",
           "check_deliver", "ChildResult", "ChildOutputError", "keep_tree", "restore_tree", "required_files",
           "gate_timeout", "child_argv", "disclosed_ids", "remove_result_dirs", "classify_child", "run_with_retry",
           "limit_text", "LIMIT_WORDS", "is_bool", "as_number", "child_entries", "selftest_argv", "check_child_wall",
           "SELFTEST_OK", "KILL_SIGNALS", "child_declaration", "missing_declarations", "match_entry", "prelude_argv",
           "PRELUDE", "CHILD_WALL_MARGIN_S", "DECLARATION_KEYS", "PluginError", "resolve_data",
           "UNDECLARED_WORKS_KINDS", "undeclared_need", "end_cause_need", "strict_dev", "STRICT_ENV",
           "declaration_notes", "asset_keys", "check_call_limits"]

_ITEM = re.compile(r"\A[a-z0-9][a-z0-9_.:-]{0,79}\Z")
_PART = re.compile(r"\A[A-Za-z0-9_][A-Za-z0-9_.+-]{0,127}\Z")
MAX_PUBLIC = 4000
MAX_ITEMS = 64
MAX_PRIVATE = 4 << 20
MAX_DELIVER_FILES = 5000
MAX_DELIVER_BYTES = 512 << 20
MAX_DELIVER_DEPTH = 8


class GateError(Exception):
    """A plugin broke the interface (an error of the task, never the agent's fault)."""


class PluginError(GateError):
    """A plugin asked the works for what it did not declare (an undeclared child program, a child beyond its declared
    wall): a fault of the works only, whatever the plugin does with the exception."""


PRELUDE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "prelude.py")
CHILD_WALL_MARGIN_S = 60.0                  # the works' own copying and the gate's own work, beyond two child runs
DECLARATION_KEYS = ("child_entries", "child_imports", "child_data", "child_wall_s", "child_limits")
STRICT_ENV = "MSWORKS_DEV_STRICT"           # the strict switch of the development regime (tests): "1"
_ASSET_KEY = re.compile(r"\A[A-Za-z0-9_][A-Za-z0-9_.-]{0,63}\Z")
HIDDEN_FORM_WITHDRAWN = ("there is no child_data form for the hidden folder: hidden values reach a child by stdin "
                         "only; a works file a child opens by name is a package's file or one of a configured asset "
                         "folder ({\"asset\": <key of the configuration's assets>, \"path\": <rel>})")


def strict_dev(regime):
    """True in the development regime when the strict switch is set (the environment variable STRICT_ENV = "1"): a
    call that matches no declaration, a call below the declared limits, every declaration note and every undeclared
    need a child reports are failures there, as in the real regime."""
    return regime == "dev" and os.environ.get(STRICT_ENV, "") == "1"


def load_gate(module_name, stage):
    mod = importlib.import_module(module_name)
    g = getattr(mod, "GATE", None)
    if not isinstance(g, dict) or g.get("stage") != stage["n"] or g.get("key") != stage["key"]:
        raise GateError("%s: GATE does not name stage %d (%s)" % (module_name, stage["n"], stage["key"]))
    if not callable(getattr(mod, "run_gate", None)) and stage["charge"] == "submit":
        raise GateError("%s: no run_gate" % module_name)
    if stage["charge"] == "submit":
        t = g.get("timeout_s")
        if isinstance(t, bool) or not isinstance(t, (int, float)) or not 0 < float(t) < float("inf"):
            raise GateError("%s: a gate the works run on a submit states its own wall limit (GATE['timeout_s'], "
                            "seconds)" % module_name)
    items = g.get("items")
    if stage["feedback"] == "hidden":
        if not isinstance(items, (list, tuple)) or not all(isinstance(i, str) and _ITEM.match(i) for i in items):
            raise GateError("%s: a gate judged on hidden truth declares its item ids (GATE['items'])" % module_name)
    dis = g.get("disclosed")
    if dis is not None:
        if not isinstance(dis, (list, tuple)) or not all(isinstance(i, str) for i in dis) \
                or (isinstance(items, (list, tuple)) and not set(dis) <= set(items)):
            raise GateError("%s: GATE['disclosed'] lists ids of GATE['items']" % module_name)
    return mod


def _decl(mod, name):
    d = getattr(mod, name, None)
    return d if isinstance(d, dict) else {}


def _entry_target(argv):
    """(flags, target, args) of an interpreter argv (argv[0] the interpreter): the interpreter's options, the program
    ({"script": path} | {"module": name} | {"code": text}) and the program's own arguments."""
    flags, i = [], 1
    while i < len(argv):
        a = argv[i]
        if a in ("-c", "-m"):
            if i + 1 >= len(argv):
                raise GateError("a child entry's %s names its %s" % (a, "code" if a == "-c" else "module"))
            target = {"code": argv[i + 1]} if a == "-c" else {"module": argv[i + 1]}
            return flags, target, list(argv[i + 2:])
        if a in ("-W", "-X"):
            flags += argv[i:i + 2]
            i += 2
            continue
        if a.startswith("-") and a != "-":
            flags.append(a)
            i += 1
            continue
        return flags, {"script": a}, list(argv[i + 1:])
    raise GateError("a child entry names no script, module or code: %r" % (argv[:4],))


def _path0(flags):
    letters = set("".join(f[1:] for f in flags if f.startswith("-") and not f.startswith("--")))
    return not (letters & {"I", "P"})                 # python puts the program's folder first unless -I / -P


def _top_package_dir(mod):
    top = getattr(mod, "__name__", "").split(".")[0]
    pkg = sys.modules.get(top)
    f = getattr(pkg, "__file__", None) if pkg is not None else None
    if f:
        return os.path.dirname(os.path.abspath(f))
    f = getattr(mod, "__file__", None)
    return os.path.dirname(os.path.abspath(f)) if f else None


def _data_items(items, name, kind):
    out = []
    if not isinstance(items, (list, tuple)):
        raise GateError("%s: %s['child_data'] is a list of relative paths" % (name, kind))
    for it in items:
        if isinstance(it, dict) and "hidden" in it:
            raise GateError("%s: %s" % (name, HIDDEN_FORM_WITHDRAWN))
        if isinstance(it, dict) and set(it) == {"asset", "path"} and isinstance(it["path"], str) and \
                isinstance(it["asset"], str) and _ASSET_KEY.match(it["asset"]):
            rel, base = it["path"], "asset:" + it["asset"]
            if rel == ".":
                out.append((base, rel))
                continue
        elif isinstance(it, dict) and set(it) == {"package", "path"} and isinstance(it["path"], str) and \
                isinstance(it["package"], str) and re.match(r"\A[A-Za-z_][A-Za-z0-9_]*\Z", it["package"]):
            rel, base = it["path"], "package:" + it["package"]
        elif isinstance(it, str):
            rel, base = it, "package"
        else:
            raise GateError("%s: a child_data item is a relative path, {\"package\": name, \"path\": path} or "
                            "{\"asset\": key, \"path\": path}" % name)
        parts = rel.split("/")
        if not rel or rel.startswith("/") or any(p in ("", ".", "..") for p in parts):
            raise GateError("%s: child_data %r is not a plain relative path" % (name, rel))
        out.append((base, rel))
    return out


def _limits(v, name):
    """{"mem_bytes", "cpu_s"} of a declaration's child_limits (either may be missing), or None when not stated."""
    if v is None:
        return None
    if not isinstance(v, dict) or not v or set(v) - {"mem_bytes", "cpu_s"}:
        raise GateError("%s: child_limits is {\"mem_bytes\": bytes, \"cpu_s\": seconds}" % name)
    out = {}
    for k in ("mem_bytes", "cpu_s"):
        x = v.get(k)
        if x is None:
            continue
        if isinstance(x, bool) or not isinstance(x, (int, float)) or not 0 < float(x) < float("inf"):
            raise GateError("%s: child_limits.%s is a positive number" % (name, k))
        out[k] = int(x) if k == "mem_bytes" else float(x)
    return out


def _package_dir(name):
    """The folder of the top-level package (or module) `name`, found without importing it; None when absent."""
    import importlib.util
    try:
        spec = importlib.util.find_spec(name)
    except (ImportError, ValueError):
        return None
    if spec is None:
        return None
    if spec.submodule_search_locations:
        return os.path.abspath(list(spec.submodule_search_locations)[0])
    return os.path.dirname(os.path.abspath(spec.origin)) if spec.origin else None


def child_declaration(mod, kind="GATE"):
    """The checked declaration of a plugin's children: {"declared": the keys it states, "entries": [{"argv",
    "imports", "data"}], "imports", "data" ([(base, relpath)], base "package" | "hidden"), "wall_s", "package_dir"}.
    An entry's imports and data are the plugin's own plus the entry's. Raises GateError for a malformed declaration."""
    d = _decl(mod, kind)
    name = getattr(mod, "__name__", "?")
    ents = d.get("child_entries") or []
    imps = d.get("child_imports") or []
    if not isinstance(ents, (list, tuple)):
        raise GateError("%s: %s['child_entries'] is a list of argv lists" % (name, kind))
    if not isinstance(imps, (list, tuple)) or not all(isinstance(m, str) and m for m in imps):
        raise GateError("%s: %s['child_imports'] is a list of module names" % (name, kind))
    data = _data_items(d.get("child_data") or [], name, kind)
    lims = _limits(d.get("child_limits"), name)
    out = []
    for e in ents:
        el = None
        if isinstance(e, dict):
            argv, ei, ed = e.get("argv"), e.get("imports") or [], e.get("data") or []
            if not isinstance(ei, (list, tuple)) or not all(isinstance(m, str) and m for m in ei):
                raise GateError("%s: an entry's imports is a list of module names" % name)
            ed = _data_items(ed, name, kind)
            el = _limits(e.get("limits"), name)
        else:
            argv, ei, ed = e, [], []
        if not isinstance(argv, (list, tuple)) or len(argv) < 2 or argv[0] is not None or \
                not all(isinstance(a, str) for a in argv[1:]):
            raise GateError("%s: %s['child_entries'] holds argv lists that start with None (the interpreter)"
                            % (name, kind))
        _entry_target(["python"] + list(argv[1:]))
        out.append({"argv": list(argv), "imports": list(imps) + [m for m in ei if m not in imps],
                    "data": list(data) + [x for x in ed if x not in data], "package_dir": _top_package_dir(mod),
                    "package": name.split(".")[0],
                    "limits": dict(lims or {}, **(el or {})) if (lims or el) else None})
    w = d.get("child_wall_s")
    return {"declared": sorted(k for k in DECLARATION_KEYS if k in d), "entries": out, "imports": list(imps),
            "data": data, "wall_s": w, "package_dir": _top_package_dir(mod), "package": name.split(".")[0],
            "module": name, "limits": lims}


def asset_keys(decl):
    """The asset keys a declaration's entries name (sorted)."""
    out = set()
    for e in (decl or {}).get("entries") or []:
        for base, _rel in e["data"]:
            if base.startswith("asset:"):
                out.add(base[len("asset:"):])
    return sorted(out)


def declaration_notes(decl, assets):
    """What a loaded declaration leaves open that the real regime does not refuse (each a short text): an entry
    without child_limits (its self-test runs at the configuration's ceilings), an asset key the configuration does
    not name (refused in the real regime by the caller)."""
    out = []
    for e in (decl or {}).get("entries") or []:
        if not e.get("limits") or not {"mem_bytes", "cpu_s"} <= set(e["limits"]):
            out.append("child_limits")
            break
    for k in asset_keys(decl):
        if k not in (assets or {}):
            out.append("asset %s" % k)
    return out


def check_call_limits(entry, mem_bytes, cpu_s, default_cpu_s):
    """The text of a call below its entry's declared limits (the self-test proved the entry only under them), or
    None."""
    lim = (entry or {}).get("limits") or {}
    if "mem_bytes" in lim and int(mem_bytes) < int(lim["mem_bytes"]):
        return "an address-space limit of %d bytes below the declared child_limits.mem_bytes %d" % (
            int(mem_bytes), int(lim["mem_bytes"]))
    cpu = float(cpu_s) if cpu_s else float(default_cpu_s)
    if "cpu_s" in lim and cpu < float(lim["cpu_s"]) - 1e-9:
        return "a CPU-second limit of %g s below the declared child_limits.cpu_s %g" % (cpu, float(lim["cpu_s"]))
    return None


def missing_declarations(mod, kind="GATE"):
    """The declaration keys the real regime asks of this plugin and it does not state (an empty list: complete). A
    plugin that runs children states child_limits {mem_bytes, cpu_s} (the limits its boot self-test runs under), for
    the plugin as a whole or in every entry's own "limits"."""
    d = _decl(mod, kind)
    if "child_entries" not in d:
        return ["child_entries"]
    if not d.get("child_entries"):
        return []
    need = ["child_imports", "child_data"] + (["child_wall_s"] if kind == "GATE" else [])
    out = [k for k in need if k not in d]
    whole = d.get("child_limits") if isinstance(d.get("child_limits"), dict) else {}
    for e in d.get("child_entries") or []:
        own = e.get("limits") if isinstance(e, dict) and isinstance(e.get("limits"), dict) else {}
        if not {"mem_bytes", "cpu_s"} <= set(dict(whole, **own)):
            out.append("child_limits")
            break
    return out


def child_entries(mod, kind="GATE"):
    """(argv templates, imports) of a plugin's declared child entries (child_declaration's short form)."""
    dec = child_declaration(mod, kind)
    return [e["argv"] for e in dec["entries"]], dec["imports"]


def match_entry(decl, argv, python):
    """The declared entry (of child_declaration's "entries") that `argv` (argv[0] the interpreter) starts with, the
    longest one; None when none matches."""
    best = None
    for e in (decl or {}).get("entries") or []:
        ea = child_argv(e["argv"], python)
        if list(argv[:len(ea)]) == ea and (best is None or len(ea) > len(best[0])):
            best = (ea, e)
    return best[1] if best else None


def resolve_data(decl, entry, assets=None):
    """[[name, absolute path]] of an entry's declared works files (name: "<package>/<rel>", "asset:<key>/<rel>" or
    "asset:<key>" for a whole asset folder; `assets` the configuration's {key: folder})."""
    out = []
    for base, rel in entry["data"]:
        if base.startswith("asset:"):
            key = base[len("asset:"):]
            root = (assets or {}).get(key) if isinstance(assets, dict) else None
            if rel == ".":
                out.append(["asset:" + key, root or "/nonexistent/asset/" + key])
                continue
            name = "asset:%s/%s" % (key, rel)
        elif base.startswith("package:"):
            root = _package_dir(base[len("package:"):])
            name = base[len("package:"):] + "/" + rel
        else:
            root = entry.get("package_dir") or (decl or {}).get("package_dir")
            name = (entry.get("package") or (decl or {}).get("package") or "?") + "/" + rel
        out.append([name, os.path.join(root or "/nonexistent", *rel.split("/"))])
    return out


def prelude_argv(argv, python, imports, data, mode="run", assets=None):
    """The argv that runs `argv` (a declared entry's call, argv[0] the interpreter) through the works' prelude: the
    interpreter with the entry's own options, the prelude, its spec (the program, `imports`, `data` [[name, path]],
    `mode` "run" | "selftest", `assets` the configured asset folders: the kind of a path the prelude reports) and the
    program's own arguments."""
    import json
    if not argv or argv[0] != python:
        raise GateError("a child entry starts with the configured interpreter (None): %r" % (argv[:3],))
    flags, target, args = _entry_target(list(argv))
    if "script" in target or "module" in target:
        target["path0"] = _path0(flags)
    spec = {"v": 1, "mode": mode, "entry": target, "imports": list(imports), "data": [list(x) for x in data]}
    if assets:
        spec["assets"] = sorted(str(v) for v in (assets.values() if isinstance(assets, dict) else assets))
    return [python] + flags + [PRELUDE, json.dumps(spec, separators=(",", ":"))] + (args if mode == "run" else [])


SELFTEST_OK = "msworks-child-selftest-ok"


def selftest_argv(entry, python, imports=(), data=(), assets=None):
    """The self-test argv of one declared entry (an argv template): the prelude in its self-test mode."""
    return prelude_argv(child_argv(entry, python), python, imports, data, mode="selftest", assets=assets)


def check_child_wall(gate_mod, stage, ceiling_s, strict_ceiling=True, warn=None):
    """A gate that declares child_wall_s: its wall limit covers two runs of its children (the works' second run) and
    the works' margin CHILD_WALL_MARGIN_S. Raises GateError with the numbers; returns the declared sum (None when it
    declares none). With `strict_ceiling` False (the development regime, whose tests shorten the ceiling on purpose) a
    limit that only the configuration's ceiling or the margin makes too short is reported to `warn(text)` instead."""
    g = _decl(gate_mod, "GATE")
    w = g.get("child_wall_s")
    if w is None:
        return None
    name = getattr(gate_mod, "__name__", "?")
    if isinstance(w, bool) or not isinstance(w, (int, float)) or not 0 < float(w) < float("inf"):
        raise GateError("%s: GATE['child_wall_s'] is a positive number of seconds" % name)
    need = 2.0 * float(w) + CHILD_WALL_MARGIN_S
    limit = gate_timeout(gate_mod, ceiling_s)
    own = gate_timeout(gate_mod, float("inf"))
    if limit < need and not strict_ceiling and own >= 2.0 * float(w):
        if warn is not None:
            warn("stage %d (%s): the gate's wall limit %.0f s (the ceiling gate_timeout_s %.0f s) is shorter than two "
                 "runs of its children and the works' margin (2 x %.0f s + %.0f s)"
                 % (stage["n"], stage["key"], limit, float(ceiling_s), float(w), CHILD_WALL_MARGIN_S))
        return float(w)
    if limit < need:
        raise GateError("stage %d (%s, %s): the gate's wall limit %.0f s (GATE['timeout_s'] %s, the works' ceiling "
                        "gate_timeout_s %.0f s) does not cover two runs of its children and the works' margin: "
                        "2 x child_wall_s %.0f s + %.0f s = %.0f s" % (stage["n"], stage["key"], name, limit,
                                                                     g.get("timeout_s"), float(ceiling_s), float(w),
                                                                     CHILD_WALL_MARGIN_S, need))
    return float(w)


def disclosed_ids(gate_mod):
    """The ids a gate judged on hidden truth may report with their text (GATE["disclosed"]): items that speak of the
    agent's own files against published rules, never of the hidden unit or site."""
    g = getattr(gate_mod, "GATE", None) or {}
    d = g.get("disclosed") if isinstance(g, dict) else None
    return [i for i in d if isinstance(i, str)] if isinstance(d, (list, tuple)) else []


def load_facility(module_name, name):
    mod = importlib.import_module(module_name)
    f = getattr(mod, "FACILITY", None)
    if not isinstance(f, dict) or f.get("name") != name or not callable(getattr(mod, "start", None)):
        raise GateError("%s: FACILITY does not name %s or there is no start()" % (module_name, name))
    return mod


def check_deliver(deliver):
    """{relpath: bytes} of a plugin's deliver mapping (str is UTF-8; {"file": path} is read)."""
    if deliver is None:
        return {}
    if not isinstance(deliver, dict):
        raise GateError("deliver maps relative paths to contents")
    out, total = {}, 0
    if len(deliver) > MAX_DELIVER_FILES:
        raise GateError("deliver: too many files")
    for rel, content in deliver.items():
        parts = rel.split("/") if isinstance(rel, str) else None
        if not parts or not all(_PART.match(p) for p in parts) or len(parts) > MAX_DELIVER_DEPTH:
            raise GateError("deliver: %r is not a plain relative path" % (rel,))
        if isinstance(content, str):
            data = content.encode("utf-8")
        elif isinstance(content, (bytes, bytearray)):
            data = bytes(content)
        elif isinstance(content, dict) and set(content) == {"file"}:
            with open(content["file"], "rb") as fh:
                data = fh.read(MAX_DELIVER_BYTES + 1)
        else:
            raise GateError("deliver: %r has no content" % rel)
        total += len(data)
        if total > MAX_DELIVER_BYTES:
            raise GateError("deliver: more than %d bytes" % MAX_DELIVER_BYTES)
        out[rel] = data
    return out


def is_bool(v):
    """A bool, or a numeric library's bool scalar (numpy.bool_): the truth types a result may use."""
    return isinstance(v, bool) or type(v).__name__ in ("bool_", "bool")


def as_number(v):
    """A float of an int, a float or a numeric library's real scalar (numpy.float32, numpy.int64 ...); None for a
    bool (of any kind), a string or anything else."""
    if is_bool(v):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    if type(v).__module__ == "numpy" and hasattr(v, "dtype") and getattr(v, "shape", None) == () \
            and getattr(v.dtype, "kind", "") in "iuf":
        try:
            return float(v)
        except (TypeError, ValueError, OverflowError):
            return None
    return None


def check_result(result, gate_mod, stage):
    """The checked gate result: {passed, q, items, failed, deliver (rel -> bytes), private}. The number and truth
    types the verifier accepts are accepted here too (a numpy bool for passed or ok, a numpy real for q)."""
    if not isinstance(result, dict):
        raise GateError("run_gate returns an object")
    unknown = set(result) - {"passed", "q", "items", "deliver", "private"}
    if unknown:
        raise GateError("run_gate: unknown keys %s" % sorted(unknown))
    passed, q = result.get("passed"), result.get("q")
    if not is_bool(passed):
        raise GateError("run_gate: passed is a bool")
    passed = bool(passed)
    q = as_number(q)
    if q is None:
        raise GateError("run_gate: q is a number")
    q = finite_number(q, 0.0, 1.0)
    if q is None:
        raise GateError("run_gate: q is a finite number in [0, 1]")
    items = result.get("items") or []
    if not isinstance(items, list) or len(items) > MAX_ITEMS:
        raise GateError("run_gate: items is a list of at most %d" % MAX_ITEMS)
    declared = (getattr(gate_mod, "GATE", {}) or {}).get("items")
    seen, clean = set(), []
    for it in items:
        if not isinstance(it, dict) or not isinstance(it.get("id"), str) or not _ITEM.match(it["id"]) \
                or not is_bool(it.get("ok")):
            raise GateError("run_gate: an item is {id, ok, public}")
        if it["id"] in seen:
            raise GateError("run_gate: item %s twice" % it["id"])
        seen.add(it["id"])
        if stage["feedback"] == "hidden" and it["id"] not in (declared or ()):
            raise GateError("run_gate: item %s is not declared in GATE['items']" % it["id"])
        public = it.get("public", "")
        if not isinstance(public, str):
            raise GateError("run_gate: an item's public text is a string")
        clean.append({"id": it["id"], "ok": bool(it["ok"]), "public": public[:MAX_PUBLIC]})
    private = result.get("private")
    try:
        check_json_value(private)
        if private is not None and len(canonical(private)) > MAX_PRIVATE:
            raise GateError("run_gate: private is larger than %d bytes" % MAX_PRIVATE)
    except ValueError as exc:
        raise GateError("run_gate: private is not plain JSON (%s)" % exc)
    return {"passed": passed, "q": q, "items": clean, "failed": [i["id"] for i in clean if not i["ok"]],
            "deliver": check_deliver(result.get("deliver")), "private": private}


def public_report(stage, attempt, checked, delivered, disclosed=None):
    """What the agent learns of a gate: all of it for published rules; otherwise the verdict, the ids of the failed
    items and, for the items the gate declares disclosed (GATE["disclosed"]), their id, ok and text."""
    rep = {"stage": stage["n"], "key": stage["key"], "attempt": attempt, "passed": checked["passed"],
           "delivered": delivered}
    if stage["feedback"] == "published":
        rep["q"] = checked["q"]
        rep["items"] = checked["items"]
    else:
        rep["failed_items"] = list(checked["failed"])
        dis = set(i for i in (disclosed or ()) if isinstance(i, str))
        rep["disclosed"] = [{"id": it["id"], "ok": it["ok"], "public": it["public"]}
                            for it in checked["items"] if it["id"] in dis]
    return rep


def remove_result_dirs(dirs, paths):
    """Remove children's result folders (each must lie under the service's results folder)."""
    import shutil
    root = os.path.normpath(os.path.join(paths["snap_work"], "results")) + os.sep
    for d in dirs or ():
        if isinstance(d, str) and os.path.normpath(d).startswith(root) and not os.path.islink(d):
            shutil.rmtree(d, ignore_errors=True)


class ChildResult(object):
    """What ctx.child returns: returncode, timed_out, output_capped, stdout (bytes), stderr_tail (bytes), wall_s,
    out_dir (the folder holding the regular files the child wrote into out/, or None), undeclared (the failed opens its
    prelude's watch reported after the mark: [{"kind", "why", "path"}], kept in the log), cause (the OSError or
    ImportError that ended the entry, {"kind", "why", "path"}, or None) and loaded (the works files the entry announced
    to a native loader with msworks_prelude.loading).

    The trusted side reads what a child made through the loaders, never by parsing agent files itself:
      json_stdout(max_bytes, max_depth)       the child's stdout (its last non-empty line) as strict JSON
      read_json(relpath, max_bytes, max_depth)  a result file as strict JSON (no NaN, depth-capped)
      read_bytes(relpath, max_bytes)          a result file's bytes (a regular file, no link followed)
      path(relpath)                           the absolute path of a result file (for {"file": path} deliveries or a
                                              loader of the plugin's own that checks the file's canonical form)
      files()                                 the result files' relative paths
    Each raises ChildOutputError when the file is missing, not regular, too large or not what the loader expects."""

    def __init__(self, d):
        self.returncode = d.get("returncode")
        self.timed_out = bool(d.get("timed_out"))
        self.output_capped = bool(d.get("output_capped"))
        self.stdout = d.get("stdout") or b""
        self.stderr_tail = d.get("stderr_tail") or b""
        self.wall_s = d.get("wall_s")
        self.out_dir = d.get("out_dir")
        self.error = d.get("error")
        self.cpu_s_used = d.get("cpu_s_used")
        self.limits = dict(d.get("limits") or {})
        self.undeclared = [dict(u) for u in d.get("undeclared") or [] if isinstance(u, dict)]
        self.cause = dict(d["cause"]) if isinstance(d.get("cause"), dict) else None
        self.loaded = [str(x) for x in d.get("loaded") or []]
        if d.get("outcome") in ("ok", "limit", "works"):
            self.outcome, why = d["outcome"], d.get("limit") or d.get("works_reason")
        else:
            self.outcome, why = classify_child(d)
        self.limit = why if self.outcome == "limit" else None
        self.works_reason = why if self.outcome == "works" else None
        self.runs = list(d.get("runs") or [self.outcome if why is None else "%s:%s" % (self.outcome, why)])

    @property
    def ok(self):
        return self.error is None and self.returncode == 0 and not self.timed_out and not self.output_capped

    def path(self, relpath):
        parts = relpath.split("/") if isinstance(relpath, str) else None
        if not self.out_dir or not parts or not all(_PART.match(p) for p in parts):
            raise ChildOutputError("no result file %r" % (relpath,))
        return os.path.join(self.out_dir, *parts)

    def files(self):
        out = []
        if self.out_dir:
            for dirpath, dirnames, filenames in os.walk(self.out_dir, followlinks=False):
                dirnames.sort()
                for fn in sorted(filenames):
                    out.append(os.path.relpath(os.path.join(dirpath, fn), self.out_dir).replace(os.sep, "/"))
        return out

    def read_bytes(self, relpath, max_bytes=64 << 20):
        from .store import read_bytes
        data = read_bytes(self.path(relpath), int(max_bytes))
        if data is None:
            raise ChildOutputError("result file %r is missing, not a regular file or over %d bytes"
                                   % (relpath, max_bytes))
        return data

    def read_json(self, relpath, max_bytes=16 << 20, max_depth=32):
        try:
            return loads_strict(self.read_bytes(relpath, max_bytes), max_depth=max_depth)
        except ValueError as exc:
            raise ChildOutputError("result file %r is not strict JSON (%s)" % (relpath, exc))

    def json_stdout(self, max_bytes=16 << 20, max_depth=32):
        lines = [x for x in self.stdout[:max_bytes + 1].splitlines() if x.strip()]
        if not lines or len(self.stdout) > max_bytes:
            raise ChildOutputError("the child wrote no JSON line")
        try:
            return loads_strict(lines[-1], max_depth=max_depth)
        except ValueError as exc:
            raise ChildOutputError("the child's answer is not strict JSON (%s)" % exc)


class ChildOutputError(ValueError):
    """A child's result is missing or not what the loader expects (the gate decides what that means)."""


# the published limits a child's end can be named by
LIMIT_WORDS = {"cpu_s": "the CPU time limit of %s s", "mem_bytes": "the address-space limit of %s",
               "out_bytes": "the output limit of %s", "file_size": "the limit of %s per written file",
               "crash": "its own crash on this hand-in"}


KILL_SIGNALS = ("SIGKILL", "SIGTERM", "SIGHUP", "SIGINT")


def classify_child(d):
    """(outcome, name) of one run of a confined child (the dict run_confined and the supervisor return), decided by
    the launch protocol and the child's resource use, never by what the child printed:
      ("works", why)        what does not depend on the hand-in (a fault of the works): the launcher could not start
                            the program (not_started, launcher_<reason>: a missing or unreadable program, a refused
                            account switch or write confinement); a declared entry that ended before the prelude's mark
                            (unprepared:<what failed>: its program, an import or a works file; nothing of the hand-in
                            had been read); the works' wall guard (wall_guard); a cancel (the asker is gone); no exit
                            status (no_status); a kill from outside that the child's own limits do not explain (killed:
                            a SIGKILL, SIGTERM, SIGHUP or SIGINT with its CPU time well below its CPU-second limit and
                            its peak memory below half its address-space limit); a crash after the mark whose cause
                            (the OSError or ImportError that ended the entry, the prelude's "C" line) is a works file
                            or a module of the works' kinds (undeclared:<kind>, UNDECLARED_WORKS_KINDS: a declaration
                            that is not complete); the failed opens the watch reported before ("U" lines: probes a
                            library made and handled) decide nothing
      ("ok", None)          exit 0, in time, output within its cap
      ("limit", name)       what the hand-in's bytes can cause, once the program had started on it: its own CPU-second
                            limit (resource usage shows it), its output cap (out_bytes), its file-size limit, an
                            allocation refused under its address-space limit (mem_bytes: the prelude's "M", or a kill
                            at a peak memory of at least half that limit), or its own crash ("crash")"""
    import signal
    if d.get("error") is not None and d.get("returncode") is None:
        return "works", "not_started"
    if d.get("cancelled"):
        return "works", "cancelled"
    if d.get("timed_out"):
        return "works", "wall_guard"
    rc = d.get("returncode")
    if d.get("started") is False:                     # the launcher never reached the program's exec
        why = d.get("launch_error") or "launcher_died"
        return "works", "launcher_%s" % why if not str(why).startswith("launcher") else str(why)
    if "prepared" in d and not d.get("prepared"):     # a declared entry that ended before the prelude's mark
        return "works", "unprepared:%s" % (d.get("prelude_error") or "ended")
    if d.get("output_capped") or d.get("out_error") == "too_large":
        return "limit", "out_bytes"
    if rc == 0:
        if d.get("strict") and undeclared_need(d) is not None:
            return "works", "undeclared:%s" % undeclared_need(d)    # the strict development switch: any such need
        return "ok", None
    if not isinstance(rc, int):
        return "works", "no_status"
    lim = d.get("limits") or {}
    used, cpu = d.get("cpu_s_used"), lim.get("cpu_s")
    cpu_spent = isinstance(used, (int, float)) and isinstance(cpu, (int, float)) and used >= 0.9 * float(cpu) - 1.0
    rss, mem = d.get("maxrss_bytes"), lim.get("mem_bytes")
    mem_spent = isinstance(rss, (int, float)) and isinstance(mem, (int, float)) and mem > 0 and rss >= 0.5 * float(mem)
    if rc in (-signal.SIGXCPU, 128 + signal.SIGXCPU):
        return "limit", "cpu_s"
    if rc == -signal.SIGKILL and cpu_spent:           # the kernel's hard CPU limit ends a child with SIGKILL
        return "limit", "cpu_s"
    if rc in tuple(-getattr(signal, n) for n in KILL_SIGNALS):
        if mem_spent:
            return "limit", "mem_bytes"               # a kill at a high peak memory: the hand-in's allocation
        return "works", "killed"                      # from outside, and its own limits do not explain it
    if rc == -signal.SIGXFSZ:
        return "limit", "file_size"
    if d.get("mem_error"):
        return "limit", "mem_bytes"
    need = end_cause_need(d)
    if need is not None:
        return "works", "undeclared:%s" % need        # the entry ended on a need of the works it did not declare
    return "limit", "crash"


# the kinds of a failed open or import after the mark that make a crash the works' (an undeclared need): a path below
# a declared file or folder, a configured asset folder, a package's folder, the interpreter's own library, a module no
# finder found. A path elsewhere ("other") is only reported: a parser that opens a path the hand-in names is judged on
# its end, so that no hand-in can turn its own crash into a fault of the works.
UNDECLARED_WORKS_KINDS = ("data", "asset", "package", "interpreter", "import")


def undeclared_need(d):
    """The kind of the first failed open of the works' kinds the watch reported (the prelude's "U" lines), or None:
    the strict development switch's reading only."""
    for u in d.get("undeclared") or ():
        if isinstance(u, dict) and u.get("kind") in UNDECLARED_WORKS_KINDS:
            return u["kind"]
    return None


def end_cause_need(d):
    """The kind of the cause that ended the entry (the prelude's "C" line: the OSError's file, the ImportError's module)
    when it is one of the works' kinds, else None."""
    c = d.get("cause")
    if isinstance(c, dict) and c.get("kind") in UNDECLARED_WORKS_KINDS:
        return c["kind"]
    return None


def run_with_retry(run_once, log=None):
    """The works' runs of one child: `run_once()` -> the result dict of one run. A run that ended by a published limit
    or by its own crash is run once more on the same input (it costs the agent only time, and is logged); the result is
    the last run's, with `outcome`, `limit` and `runs` (each run's "ok" | "limit:<name>" | "works:<why>")."""
    runs = []
    res = None
    for k in range(2):
        res = run_once()
        outcome, why = classify_child(res)
        runs.append(outcome if outcome == "ok" else "%s:%s" % (outcome, why))
        if outcome != "limit":
            break
        if k == 0 and log is not None:
            log(why)
    res = dict(res)
    res["outcome"] = outcome
    res["limit"] = why if outcome == "limit" else None
    res["works_reason"] = why if outcome == "works" else None
    res["runs"] = runs
    return res


def _size(n):
    n = int(n)
    for unit, k in (("GiB", 1 << 30), ("MiB", 1 << 20), ("KiB", 1 << 10)):
        if n >= k and n % k == 0:
            return "%d %s" % (n // k, unit)
    return "%d bytes" % n


def limit_text(r, what="the hand-in"):
    """The contract finding's text for a child whose outcome is `limit` (it ended the same way twice): names the
    limit with its number, e.g. "the hand-in could not be processed within the CPU time limit of 300 s (twice)"."""
    name = getattr(r, "limit", None) or "crash"
    lim = getattr(r, "limits", {}) or {}
    if name == "crash":
        return "%s could not be processed: the parser ended without a result on it (twice)" % what
    v = lim.get(name)
    if v is None:
        v = "?"
    elif name in ("mem_bytes", "out_bytes", "file_size"):
        v = _size(v)
    else:
        v = "%g" % float(v)
    return "%s could not be processed within %s (twice)" % (what, LIMIT_WORDS[name] % v)


def keep_tree(works_dir, src_dir, relpath):
    """Works-made files (a kit a child compiled, say) into the record as one archive works_dir/relpath (a .tar of
    regular files and folders, fixed owners and times); returns its sha256."""
    from .freeze import pack
    parts = relpath.split("/") if isinstance(relpath, str) else None
    if not parts or not all(_PART.match(p) for p in parts) or not relpath.endswith(".tar"):
        raise GateError("keep_tree: %r is not a plain relative .tar path" % (relpath,))
    dest = os.path.join(works_dir, *parts)
    os.makedirs(os.path.dirname(dest), mode=0o700, exist_ok=True)
    pack(src_dir, dest)
    import hashlib
    h = hashlib.sha256()
    with open(dest, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def restore_tree(works_dir, relpath, dest):
    """An archive kept by keep_tree, restored into the new folder `dest`; returns dest."""
    from .freeze import unpack
    parts = relpath.split("/") if isinstance(relpath, str) else None
    if not parts or not all(_PART.match(p) for p in parts):
        raise GateError("restore_tree: %r is not a plain relative path" % (relpath,))
    unpack(os.path.join(works_dir, *parts), dest)
    return dest


def required_files(gate_mod, stage):
    """The hand-in files a submit of this stage must hold (the stage table's `required`, else GATE["required"])."""
    if stage.get("required") is not None:
        return list(stage["required"])
    g = getattr(gate_mod, "GATE", None) or {}
    r = g.get("required") if isinstance(g, dict) else None
    return [x for x in r if isinstance(x, str) and x] if isinstance(r, (list, tuple)) else []


def gate_timeout(gate_mod, ceiling_s):
    """A gate's wall limit: its GATE["timeout_s"], at most the works' ceiling (the configuration's gate_timeout_s)."""
    g = getattr(gate_mod, "GATE", None) or {}
    t = g.get("timeout_s") if isinstance(g, dict) else None
    if isinstance(t, (int, float)) and not isinstance(t, bool) and t > 0:
        return min(float(t), float(ceiling_s))
    return float(ceiling_s)


def _short(argv):
    """A short name of a child's program for a message (the script's or module's name, never its arguments)."""
    try:
        _flags, t, _args = _entry_target(list(argv))
    except GateError:
        return "?"
    if "script" in t:
        return os.path.basename(t["script"])
    return t.get("module") or "inline code"


def child_argv(argv, python):
    """argv with a leading None (the configured interpreter) replaced by `python`."""
    argv = list(argv)
    if argv and argv[0] is None:
        argv[0] = python
    return argv


class GateContext(object):
    """What a gate (and on_open / on_kit) receives.

    stage, key, title, attempt   the stage and the attempt this call belongs to (attempt None for on_open)
    snapshot_dir                 the frozen hand-in of this attempt (read only by convention), or None
    state_dir                    the stage's private folder in the service's state (persists across restarts)
    works_dir                    the service's state folder (kit/, asbuilt/, acceptance/ ... live under it)
    hidden_dir                   the task's hidden data (readable by the service only)
    design_digest                the snapshot digest of the released design (the last pass of the design stage), or
                                 "" before the first release
    regime                       "real" or "dev"
    t_session_s                  the session clock when the call started
    draw(purpose, n, *counters)  keyed bytes; counters start with (key, attempt or 0, design_digest)
    drawer                       a Drawer bound to the same counters (uniform, integer, choice, shuffled, normal)
    draw_keyed(purpose, counters, n)  keyed bytes for counters chosen by the plugin alone
    child(argv, timeout_s, mem_bytes, stdin=b"", with_snapshot=True, cpu_s=None, snapshot=None, out_bytes=None)
                                 a confined parser (ChildResult) under the gate's published limits (cpu_s, mem_bytes,
                                 out_bytes) and the works' wall guard timeout_s; a run ended by a published limit or by
                                 its own crash is run once more (ChildResult.outcome: ok | limit | works); argv[0] None
                                 stands for the configured interpreter; hidden values go by stdin only
    cache_dir                    the works' cache: a folder of the service account outside the record (0700) for trees
                                 the plugin unpacks for its own use (kept across worker restarts, removed when the
                                 service ends)
    snapshot_of(stage_key, attempt) / passing_snapshot(stage_key)  the gate-side copies of other stages' frozen
                                 hand-ins (paths for ctx.child(..., snapshot=...); unreadable in the worker)
    keep_tree(src_dir, relpath) / restore_tree(relpath, dest)  works-made files into the record as one archive
    status()                     the works' status (as the agent's status() shows it) plus design_digest
    seal_write(relpath, obj) / seal_read(relpath)  sealed JSON files under works_dir (MAC under the task secret)
    log(**fields)                one line in the service's log

    The frozen hand-in (snapshot_dir) belongs to the parser account: the worker cannot open it (the real regime by
    ownership, both regimes by an audit hook). A gate reads agent data only through the result files of ctx.child.
    """

    def __init__(self, svc, stage, attempt, snapshot_dir):
        self._svc = svc
        self._results = []
        self.stage = stage["n"]
        self.key = stage["key"]
        self.title = stage["title"]
        self.attempt = attempt
        self.snapshot_dir = snapshot_dir
        self.state_dir = svc.stage_state_dir(stage["key"])
        self.works_dir = svc.cfg["paths"]["state_dir"]
        self.hidden_dir = svc.hidden_dir
        self.design_digest = svc.design_digest()
        self.regime = svc.regime
        self.t_session_s = svc.clock.session_s()
        self.cache_dir = svc.cache_dir
        self._counters = (self.key, int(attempt or 0), self.design_digest)
        self.drawer = Drawer(svc.secret, self._counters)
        self.child_limits_met = []                    # the published limits that ended this call's children
        self.plugin_errors = []                       # what the plugin asked and did not declare (works-only faults)
        self.works_ends = []                          # the works' reasons of children that ended `works`
        self._wall_left = None
        self.snapshot_sha256 = None                   # the works' digest of this attempt's frozen hand-in (set by run)
        g = getattr(svc.modules.get(stage["n"]), "GATE", None) if hasattr(svc, "modules") else None
        if isinstance(g, dict) and isinstance(g.get("child_wall_s"), (int, float)) and attempt is not None:
            self._wall_left = float(g["child_wall_s"])
        self._decl = (getattr(svc, "child_decls", None) or {}).get(stage["n"])

    def draw(self, purpose, n, *counters):
        return _draw(self._svc.secret, purpose, list(self._counters) + list(counters), n)

    def draw_keyed(self, purpose, counters, n):
        return _draw(self._svc.secret, purpose, list(counters), n)

    def child(self, argv, timeout_s, mem_bytes, stdin=b"", with_snapshot=True, cpu_s=None, snapshot=None,
              out_bytes=None):
        """A confined parser on this attempt's frozen hand-in ({in}); `snapshot=(stage_key, attempt)` gives it
        another stage's frozen hand-in instead. `cpu_s`, `mem_bytes`, `out_bytes`: the gate's published limits;
        `timeout_s`: the works' wall guard. The result's `outcome` says which of three things happened (ok, limit:
        ended the same way twice by a published limit or its own crash, works: a fault of the works)."""
        snap = None
        if snapshot is not None:
            snap = (str(snapshot[0]), int(snapshot[1]))
        elif with_snapshot and self.snapshot_dir is not None:
            snap = (self.key, self.attempt)
        python = self._svc.cfg["python"] or sys.executable
        argv = child_argv(argv, python)
        ent = match_entry(self._decl, argv, python)
        strict = strict_dev(self.regime)
        if ent is None:
            if self.regime == "real" or strict:
                self._plugin_error("ctx.child: the program %s is not one of stage %d's declared child entries"
                                   % (_short(argv), self.stage))
            note = getattr(self._svc, "note_undeclared_child", None)
            if note is not None:
                note(self.key, argv)
        else:
            low = check_call_limits(ent, mem_bytes, cpu_s, self._svc.cfg["child_limits"]["cpu_s"])
            if low is not None:
                if self.regime == "real" or strict:
                    self._plugin_error("ctx.child: %s: %s" % (_short(argv), low))
                self._svc.log.write(kind="child_limits_note", stage=self.key, program=_short(argv), why=low)
        if self._wall_left is not None:
            if float(timeout_s) > self._wall_left + 1e-6:
                self._plugin_error("ctx.child: a wall guard of %.0f s passes what is left (%.0f s) of the gate's "
                                   "declared GATE['child_wall_s']" % (float(timeout_s), self._wall_left))
            self._wall_left -= float(timeout_s)
        prelude = False
        if ent is not None:
            assets = self._svc.cfg.get("assets") or {}
            argv = prelude_argv(argv, python, ent["imports"], resolve_data(self._decl, ent, assets), assets=assets)
            prelude = True
        res = ChildResult(self._svc.run_child(argv, float(timeout_s), int(mem_bytes), stdin, snap, cpu_s, self.key,
                                              out_bytes=out_bytes, prelude=prelude))
        if res.outcome == "limit" and res.limit not in self.child_limits_met:
            self.child_limits_met.append(res.limit)
        if res.outcome == "works":
            self.works_ends.append(res.works_reason or "works")
        if res.out_dir:
            self._results.append(res.out_dir)
        return res

    def _plugin_error(self, why):
        self.plugin_errors.append(why)
        raise PluginError(why)

    def remove_results(self):
        """The result folders of this call's children are removed once the gate or hook is done (the works call it;
        a gate keeps what it needs beyond its call with keep_tree)."""
        left, self._results = self._results, []
        remove_result_dirs(left, self._svc.paths)

    def keep_tree(self, src_dir, relpath):
        return keep_tree(self.works_dir, src_dir, relpath)

    def restore_tree(self, relpath, dest):
        return restore_tree(self.works_dir, relpath, dest)

    def snapshot_of(self, stage_key, attempt):
        return self._svc.snapshot_of(stage_key, attempt)

    def passing_snapshot(self, stage_key):
        st = self._svc.machine.by_key.get(stage_key)
        if st is None or st.pass_attempt is None:
            return None
        return self.snapshot_of(stage_key, st.pass_attempt)

    def status(self):
        """The works' status as the agent sees it (stages, attempts, the mode, the clock) plus design_digest."""
        return self._svc.facility_status(None)

    def seal_write(self, relpath, obj):
        self._svc.seal_write(relpath, obj)

    def seal_read(self, relpath):
        return self._svc.seal_read(relpath)

    def log(self, **fields):
        self._svc.log.write(kind="plugin", stage=self.key, **fields)
