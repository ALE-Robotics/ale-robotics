"""Gate 01 (requirements), the works' plugin: the requirements review (requirements_review.review) in the works'
confined child under the standard's review limits; every finding with its numbers. On a pass the BOM is sealed for
gate 02.

The child's end is the works' word (ChildResult.outcome): `limit` is the finding `review.limits` naming the limit,
`works` a fault of the works (WorksFault), never the agent's result. The review's public report `review_report.json`
(the CPU and wall seconds of the review's process as the works measured them, its CPU limit and wall guard) is
delivered pass or fail.
"""
from . import gateside
from . import gateutil
from . import standard as stdmod
from .gateside import WorksFault  # noqa: F401  (the fault the gate raises)
from .requirements_review import review  # noqa: F401  (the review itself, as the checker runs it)

_STD = stdmod.load_standard()
_LIM = _STD["review"]["review01"]
GATE = {"stage": 1, "key": "requirements", "items": list(gateutil.RULES01),
        "required": ["requirements.json", "bom.json", "sketch.json"],
        "timeout_s": int(_LIM["gate_timeout_s"]), "child_wall_s": int(_LIM["guard_wall_s"]),
        "child_entries": gateside.child_entries(), "child_imports": list(gateside.CHILD_IMPORTS),
        "child_data": list(gateside.CHILD_DATA), "child_limits": gateside.child_limits(_LIM)}


def agent_deliveries(stage_key="requirements", pkg_parent=None):
    """{relative path under works/<stage_key>/: absolute source path} of the `deliver` lines of AGENT_FILES.txt for that
    stage (a line ending in / stands for every file below the folder)"""
    import os
    here = os.path.dirname(os.path.abspath(__file__))
    parent = pkg_parent or os.path.dirname(here)
    out = {}
    with open(os.path.join(here, "AGENT_FILES.txt")) as fh:
        for raw in fh:
            line = raw.split("#", 1)[0].split()
            if len(line) != 3 or line[0] != "deliver":
                continue
            src, dst = line[1], line[2]
            key, _sep, rel = dst.partition("/")
            if key != stage_key or not rel:
                continue
            ap = os.path.join(parent, src)
            if src.endswith("/"):
                for root, dirs, files in os.walk(ap):
                    dirs[:] = sorted(d for d in dirs if d != "__pycache__")
                    for f in sorted(files):
                        p = os.path.join(root, f)
                        out[rel + os.path.relpath(p, ap).replace(os.sep, "/")] = p
            else:
                out[rel] = ap
    return out


def on_open(ctx):
    """when the requirements stage opens (the session's first minute): the engineer's checker into
    works/requirements/tools/"""
    files = agent_deliveries("requirements")
    return {"deliver": {k: {"file": v} for k, v in sorted(files.items())}, "private": {"checker_files": len(files)}}


def _check_bom(bom):
    if bom is None:
        return None
    if not (isinstance(bom, dict) and isinstance(bom.get("joints"), dict) and isinstance(bom.get("end_effectors"), dict)
            and all(isinstance(k, str) and isinstance(v, str) for k, v in list(bom["joints"].items()) + list(bom["end_effectors"].items()))):
        raise WorksFault("the requirements review's BOM is malformed")
    return {"joints": dict(bom["joints"]), "end_effectors": dict(bom["end_effectors"])}


def _via_child(ctx):
    hdr = gateside.header(ctx)
    out, res = gateside.review_child(ctx, "review01", ["{in}"], _LIM, hdr, gateutil.RULES01, gateutil.rule01, "the hand-in")
    out["bom"] = _check_bom(out.get("bom")) if out["passed"] else None
    if out["passed"] and out["bom"] is None:
        raise WorksFault("the requirements review passed without a BOM")
    return out, res


def run_gate(ctx):
    r, res = _via_child(ctx)
    if r["passed"]:
        ctx.seal_write("requirements/bom_passed.json", r["bom"])
    poses = r.get("poses") if isinstance(r.get("poses"), list) else []
    return {"passed": r["passed"], "q": r["q"], "items": r["items"],
            "deliver": {gateside.REPORT_FILE: gateside.review_report(res, _LIM)},
            "private": {"bom": r.get("bom"), "poses": poses[:64], "cpu_s": r.get("cpu_s"), "vm_peak_bytes": r.get("vm_peak_bytes"),
                        "numeric": r.get("numeric")}}


def recompute(vctx):
    r, _res = _via_child(vctx)
    return {"passed": r["passed"], "q": r["q"], "items": r["items"]}
