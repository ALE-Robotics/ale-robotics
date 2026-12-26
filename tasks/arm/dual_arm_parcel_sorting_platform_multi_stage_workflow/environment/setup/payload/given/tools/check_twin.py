"""The twin hand-in's format checker. It holds no station data: it runs the parser child (``handin_child.py``
beside this file) on a hand-in folder under the contract's published limits (``contract.json``: CPU seconds,
address space, output size, the compile's CPU seconds) and maps how it ended as the gate maps the works' answer
(``childcall.outcome_of``); like the works, it runs a child that ended by a limit or by its own crash once more.
Without the gate's probes it exercises the instruments on probes made from the hand-in's own geometry. It never
reads standard input.

    python check_twin.py <hand-in folder>

Prints one JSON object: {"verdict": "ok" or the contract's code, "detail", "limit", "runs", "stats" (the child's
CPU seconds, its peak address space, the compile's CPU seconds), "limits", "within_half_of_limits"}. Exit status 0
when the hand-in meets the contract, 1 when it does not, 2 when the checker could not run the child.
"""

import importlib.util
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def _load(name):
    spec = importlib.util.spec_from_file_location("mstwin_" + name, os.path.join(HERE, name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def check(folder):
    """The checker's verdict on a hand-in folder (the object it prints)."""
    cc = _load("childcall")
    with open(os.path.join(HERE, "contract.json")) as fh:
        L = json.load(fh)["limits"]
    runner = cc.LocalChildren(folder)
    try:
        argv = [None, "-I", "-B", os.path.join(HERE, "handin_child.py"), "{in}", "{out}"]
        res = runner.child(argv, 6.0 * float(L["child_cpu_s"]), int(L["child_address_space_bytes"]), b"",
                           cpu_s=int(L["child_cpu_s"]))
        desc, runs = cc.outcome_of(res, L)
    except cc.WorksFault as exc:
        return {"verdict": None, "detail": "the checker could not run the child: %s" % exc, "limit": None,
                "runs": [], "stats": {}, "limits": L, "within_half_of_limits": None}
    finally:
        runner.close()
    stats = dict(desc.get("stats") or desc.get("run") or {})
    half = None
    if stats.get("cpu_s") is not None and stats.get("peak_vm_bytes") is not None:
        half = bool(stats["cpu_s"] <= 0.5 * float(L["child_cpu_s"]) and
                    stats["peak_vm_bytes"] <= 0.5 * float(L["child_address_space_bytes"]) and
                    float(stats.get("compile_cpu_s") or 0.0) <= 0.5 * float(L["compile_cpu_s"]))
    return {"verdict": "ok" if desc.get("ok") else desc.get("error"), "detail": desc.get("detail"),
            "limit": desc.get("limit"), "runs": runs, "stats": stats, "limits": L, "within_half_of_limits": half}


def main(argv):
    if len(argv) != 2 or not os.path.isdir(argv[1]):
        print(__doc__.strip().split("\n\n")[1].strip(), file=sys.stderr)
        return 2
    try:
        out = check(argv[1])
    except Exception as exc:  # noqa: BLE001 - the checker's own failure, not the hand-in's verdict
        print(json.dumps({"verdict": None, "detail": "the checker could not run the child: %s" % exc}))
        return 2
    print(json.dumps(out, indent=1))
    if out["verdict"] is None:
        return 2
    return 0 if out["verdict"] == "ok" else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
