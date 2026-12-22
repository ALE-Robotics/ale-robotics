"""The facilities' polls of a configuration, for the integration build.

    python -m msworks.polls <works.json>

prints, as JSON: every poll of a facility of the configuration (FACILITY["polls"] beyond the works' own
worker.FACILITY_POLLS) that the facility neither declares printable (FACILITY["printable_polls"]) nor is a request of
the works' side (WORKS_SIDE_POLLS), every request of the works' side that a facility declares printable, every
facility module that does not import (with the reason: a placeholder of the configuration, or the import's error),
and the polls each facility's row of the works' manual prints. Exit code 0 when the first three lists are empty, 1
otherwise; 2 when the configuration cannot be read.

A poll of the works' side is a request that asks the facility for nothing and serves the works, never the engineer
(the site's privileged reading of the reference chain): it stays a poll for the worker and is never printed.
"""

import importlib
import json
import os
import sys

__all__ = ["WORKS_SIDE_POLLS", "facility_declaration", "printed_polls", "report", "main"]

# {facility: the polls of the works' side}: never declared printable, never printed in the manual
WORKS_SIDE_POLLS = {"site": ("get_state_privileged",)}
MISSING = "MISSING:"


def _strs(v):
    return set(x for x in (v or []) if isinstance(x, str) and x)


def _put_path(plugin_path):
    for p in plugin_path or []:
        if p not in sys.path:
            sys.path.insert(0, p)


def facility_declaration(f, plugin_path=None):
    """(FACILITY of facility `f`'s module as a dict, None) or (None, the reason it could not be read)."""
    mod = f.get("module")
    if not isinstance(mod, str) or not mod:
        return None, "the facility names no module"
    if mod.startswith(MISSING):
        return None, "a placeholder of the configuration: the module %s is not under the plugin roots" % \
            mod[len(MISSING):]
    _put_path(plugin_path)
    try:
        decl = getattr(importlib.import_module(mod), "FACILITY", None)
    except BaseException as exc:  # noqa: BLE001 - any failure of the import is the reason (SystemExit included)
        if isinstance(exc, KeyboardInterrupt):
            raise
        return None, "%s: %s" % (type(exc).__name__, str(exc)[:300])
    return (decl if isinstance(decl, dict) else {}), None


def printed_polls(decl):
    """The polls the manual prints for a facility of declaration `decl` (None: the works' own four alone)."""
    from .worker import FACILITY_POLLS
    if not decl:
        return list(FACILITY_POLLS)
    extra = (_strs(decl.get("polls")) & _strs(decl.get("printable_polls"))) - set(FACILITY_POLLS)
    return list(FACILITY_POLLS) + sorted(extra)


def report(cfg):
    """The report of a configuration (a dict as make_config writes it, its plugin_path absolute)."""
    from .worker import FACILITY_POLLS
    out = {"undeclared_polls": [], "works_side_printable": [], "not_importable": [], "printed": {},
           "works_side": {k: list(v) for k, v in sorted(WORKS_SIDE_POLLS.items())}}
    for f in cfg.get("facilities") or []:
        name = f.get("name")
        decl, why = facility_declaration(f, cfg.get("plugin_path"))
        out["printed"][name] = printed_polls(decl)
        if decl is None:
            out["not_importable"].append({"facility": name, "module": f.get("module"), "reason": why})
            continue
        polls = _strs(decl.get("polls")) - set(FACILITY_POLLS)
        printable = _strs(decl.get("printable_polls"))
        side = set(WORKS_SIDE_POLLS.get(name, ()))
        for p in sorted(polls - printable - side):
            out["undeclared_polls"].append({"facility": name, "module": f["module"], "poll": p})
        for p in sorted(printable & side):
            out["works_side_printable"].append({"facility": name, "module": f["module"], "poll": p})
    return out


def _read(path):
    with open(path, "r", encoding="utf-8") as fh:
        cfg = json.load(fh)
    base = os.path.dirname(os.path.abspath(path))
    cfg["plugin_path"] = [p if os.path.isabs(p) else os.path.normpath(os.path.join(base, p))
                          for p in cfg.get("plugin_path") or []]
    return cfg


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(prog="msworks.polls", description="the facilities' polls of a configuration")
    ap.add_argument("config", help="a works.json as make_config writes it")
    a = ap.parse_args(argv)
    try:
        cfg = _read(a.config)
    except (OSError, ValueError) as exc:
        sys.stderr.write("msworks.polls: the configuration cannot be read: %s\n" % exc)
        return 2
    rep = report(cfg)
    rep["config"] = os.path.basename(a.config)
    print(json.dumps(rep, indent=1, sort_keys=True))
    return 1 if rep["undeclared_polls"] or rep["works_side_printable"] or rep["not_importable"] else 0


if __name__ == "__main__":
    sys.exit(main())
