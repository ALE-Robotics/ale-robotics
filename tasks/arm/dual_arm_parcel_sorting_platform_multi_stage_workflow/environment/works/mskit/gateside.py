"""The works' side of the two review gates (it runs in the worker, and in the verifier for a re-computation): one
confined child per review, the works' outcome of the child taken as given, the answer checked before anything is kept
or delivered.

    answer, res = review_child(ctx, "review02", ["{in}", "{out}"], limits, header, RULES02, rule02)

The child runs under exactly the gate's published limits (`child_limits(lim)`: `cpu_s`, `mem_bytes`, the numbers of
the standard's `review` block); the review keeps no budget of its own. `outcome` of the works' ChildResult: `ok` -> the
child's answer (checked); `limit` -> the finding `review.limits` that names the limit (the works ran the child twice);
`works` -> WorksFault. The gate makes no second run and reads no exit code of its own.

The regime: a session's context says `real` or `dev`; the verifier's context says `verify` and names the session's
regime in `require_regime`, which is then the regime the child is told.
"""
import json
import os
import re

from . import gateutil

HERE = os.path.dirname(os.path.abspath(__file__))
CHILD = os.path.join(HERE, "child_main.py")
INPUT_FORMAT = "mskit-review-input/1"
HEX64 = re.compile(r"^[0-9a-f]{64}$")
# the development switches a test context may set (ctx.mskit_dev); refused in the real regime. cpu_s / mem_bytes
# lower the child's limits (a test of the works' limit ends), standard / urs name other data files
DEV_KEYS = ("cpu_s", "mem_bytes", "standard", "urs")
LIMIT_WORDS = {"cpu_s": "the review's CPU-second limit of %s s", "mem_bytes": "the review's address-space limit of %s",
               "out_bytes": "the review's output limit of %s", "file_size": "the review's file-size limit of %s"}


class WorksFault(RuntimeError):
    """a fault of the works (never the agent's result): the gate raises it and the works void the attempt"""


def child_entries():
    """GATE["child_entries"]: the review child's program as ctx.child's argv (isolated: the child puts the packages'
    folder on its path itself)"""
    return [[None, "-I", "-B", CHILD]]


# the modules the works' prelude imports before the child runs (the package's own modules, the cell's planner and jig
# check and the station's install check are imported by the child's top level, which the works' boot self-test runs)
CHILD_IMPORTS = ["numpy", "scipy.spatial", "scipy.ndimage", "trimesh", "mujoco", "cadquery", "coacd", "rtree",
                 "manifold3d"]
# the works' own files the child opens: the standard, the specification, the catalogue, the site's public sheet
CHILD_DATA = ["standard.json", "urs.json", "catalogue", {"package": "msstation", "path": "site_public.json"}]
# the design review's child also reads the cell arm's model (a configured asset folder of the works, read whole)
ARM_MODEL_ASSET = "cell_arm_model"
CHILD_DATA_02 = CHILD_DATA + [{"asset": ARM_MODEL_ASSET, "path": "."}]


def child_limits(lim):
    """the gate's published limits of its one child (GATE["child_limits"] and the limits of every call): the standard's
    review numbers, one source"""
    return {"mem_bytes": int(lim["memory_bytes"]), "cpu_s": int(lim["max_cpu_seconds"])}


def session_regime(ctx):
    """the regime of the session a context belongs to: `real` or `dev` for a session's context; for the verifier's
    context (regime `verify`) the session's regime it names (`require_regime`); None when it names none"""
    regime = getattr(ctx, "regime", None)
    if regime == "verify":
        regime = getattr(ctx, "require_regime", None)
    return regime if regime in ("real", "dev") else None


def _size(n):
    n = int(n)
    for unit, k in (("GiB", 1 << 30), ("MiB", 1 << 20), ("KiB", 1 << 10)):
        if n >= k and n % k == 0:
            return "%d %s" % (n // k, unit)
    return "%d bytes" % n


def limit_text(res, what, published=None):
    """the finding's text for a child the works ended by a published limit (twice) or that crashed on the hand-in; the
    CPU-second and address-space limits are named by the gate's published numbers (`published`), the same in the
    session and in a re-computation"""
    name = getattr(res, "limit", None) or "crash"
    lim = dict(getattr(res, "limits", None) or {})
    lim.update(published or {})
    if name == "crash":
        return "the works could not process %s: the review ended without an answer on it (twice)" % what
    v = lim.get(name)
    v = "?" if v is None else (_size(v) if name in ("mem_bytes", "out_bytes", "file_size") else "%g" % float(v))
    return "the works could not process %s within %s (twice): reduce its size" % (what, LIMIT_WORDS.get(name, name + " %s") % v)


def header(ctx, bom=None):
    """the child's input on stdin: the session's regime, the BOM of the passed requirements review, the development
    switches (a test context's `mskit_dev`, honoured in the development regime only; in the real regime it is
    refused)"""
    regime = session_regime(ctx)
    if regime is None:
        raise WorksFault("the works' context names no regime")
    dev = getattr(ctx, "mskit_dev", None)
    if dev:
        if regime != "dev":
            raise WorksFault("a development switch of the reviews (mskit_dev) is set in the real regime")
        if not isinstance(dev, dict) or set(dev) - set(DEV_KEYS):
            raise WorksFault("unknown development switches of the reviews: %r" % (dev,))
    return {"format": INPUT_FORMAT, "regime": regime, "bom": bom, "dev": dict(dev) if dev else {}}


def review_child(ctx, which, args, lim, hdr, rules, rule_of, what, program=None):
    """one confined child for the review `which` under the gate's published limits -> (checked answer, ChildResult);
    `program`: the child's program (the review's child_main.py; another declared entry in the package's tests)"""
    cl = child_limits(lim)
    dev = hdr.get("dev") or {}
    if dev.get("cpu_s"):                    # development regime only (header refuses it elsewhere)
        cl["cpu_s"] = int(dev["cpu_s"])
    if dev.get("mem_bytes"):
        cl["mem_bytes"] = int(dev["mem_bytes"])
    res = ctx.child([None, "-I", "-B", program or CHILD, which] + list(args), lim["guard_wall_s"], cl["mem_bytes"],
                    stdin=json.dumps(hdr, allow_nan=False).encode("utf-8"), cpu_s=cl["cpu_s"])
    outcome = getattr(res, "outcome", None)
    if outcome == "works":
        raise WorksFault("the %s's child could not be run by the works: %s" % (which, getattr(res, "works_reason", None)))
    if outcome == "limit":
        return gateutil.failure_answer("review.limits", limit_text(res, what, cl), rules, rule_of), res
    if outcome != "ok":
        raise WorksFault("the works gave no outcome for the %s's child" % which)
    try:
        lines = [x for x in (res.stdout or b"").decode("utf8", "replace").splitlines() if x.strip()]
        out = gateutil.strict_loads(lines[-1]) if lines else None
    except (ValueError, RecursionError):
        out = None
    if not isinstance(out, dict):
        raise WorksFault("the %s's child gave no answer the works can read" % which)
    if "works_error" in out:
        raise WorksFault("the %s could not run: %s" % (which, str(out["works_error"])[:800]))
    try:
        out = gateutil.check_answer(out, rules)
    except ValueError as e:
        raise WorksFault(str(e))
    return out, res


def read_bom(ctx):
    """the BOM gate 01 sealed when it passed; fails closed: a seal that cannot be read is a fault of the works (stage 02
    opens only after stage 01 passed, so the seal exists). A context without seals (the engineer's checker, a test of
    the review alone) has no BOM rule."""
    if not hasattr(ctx, "seal_read"):
        return None
    try:
        bom = ctx.seal_read("requirements/bom_passed.json")
    except Exception as e:  # noqa: BLE001 - a missing or damaged seal of the works
        raise WorksFault("the sealed BOM of the passed requirements review cannot be read: %s" % type(e).__name__)
    if not (isinstance(bom, dict) and isinstance(bom.get("joints"), dict) and isinstance(bom.get("end_effectors"), dict)):
        raise WorksFault("the sealed BOM of the passed requirements review is malformed")
    return {"joints": dict(bom["joints"]), "end_effectors": dict(bom["end_effectors"])}


def frozen_digest(ctx):
    """the works' digest of this attempt's frozen hand-in, as the works document it on a gate's context
    (`ctx.snapshot_sha256`: the sha256 the works computed over the bytes they froze, the ledger's `snapshot_sha256` of
    the submit), never a value a child reports. Fails closed: a context that gives none, or not a sha256 in hex, is a
    fault of the works (WorksFault)"""
    v = getattr(ctx, "snapshot_sha256", None)
    if not (isinstance(v, str) and HEX64.match(v)):
        raise WorksFault("the works gave no digest of the frozen hand-in for this attempt")
    return v


REPORT_FILE = "review_report.json"
REPORT_FORMAT = "ms-review-report/1"


def _measure(v):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    return round(v, 1) if v == v and v >= 0.0 and v != float("inf") else None


def review_report(res, lim, extra=None):
    """the review's public report (delivered as `REPORT_FILE`): the CPU seconds and the wall seconds the works measured
    of the review's process, beside the review's CPU limit and the works' wall guard of it, and `extra` (the design
    review's assembly notes and its findings listed whole) -> bytes"""
    rep = {"format": REPORT_FORMAT, "cpu_s": _measure(getattr(res, "cpu_s_used", None)),
           "wall_s": _measure(getattr(res, "wall_s", None)), "cpu_limit_s": int(lim["max_cpu_seconds"]),
           "wall_guard_s": int(lim["guard_wall_s"])}
    rep.update(extra or {})
    return (json.dumps(rep, indent=1, sort_keys=False, allow_nan=False) + "\n").encode("utf-8")


def hex64(s, what):
    if not (isinstance(s, str) and HEX64.match(s)):
        raise WorksFault("%s is not a sha256 in hex" % what)
    return s
