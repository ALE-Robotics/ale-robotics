"""Shared pieces of the two review gates: findings grouped into one item per rule, the child-process runner, the
strict JSON loader and the record of what the review was doing when a file made it fail. The review keeps no time
budget of its own: its CPU-second and address-space limits are the works' (the gate's published `cpu_s` and
`mem_bytes`), and its bounds on the work are counts judged before any measuring starts (and one count of a link's
material cells taken after the link is filled and before its narrowest section is cut: over it the grid is coarsened,
never refused)."""
import errno
import json
import math
import os
import re
import resource
import sys

# the numeric environment of every review process (the works set it in a review child's environment before any
# numeric library loads; the review's child sets the same values when it runs by hand)
NUMERIC_PINS = {
    "OPENBLAS_CORETYPE": "Haswell",
    "OPENBLAS_L2_SIZE": "256",
    "NPY_DISABLE_CPU_FEATURES": "AVX512F AVX512CD AVX512_KNL AVX512_KNM AVX512_SKX AVX512_CLX AVX512_CNL AVX512_ICL",
    "OMP_NUM_THREADS": "1",
    "OPENBLAS_NUM_THREADS": "1",
    "MKL_NUM_THREADS": "1",
    "NUMEXPR_NUM_THREADS": "1",
    "VECLIB_MAXIMUM_THREADS": "1",
    "OPENCV_FOR_THREADS_NUM": "1",
    "MALLOC_ARENA_MAX": "2",
}
MAX_TEXT = 3900    # an item's text: below the works' cap of a public text, so that the works never cut one
JSON_MAX_DEPTH = 32
JSON_MAX_BYTES = 8 << 20

RULES01 = ["handin.files", "requirements.duty", "bom.catalogue", "sketch.topology", "sketch.mass_floor", "sketch.park",
           "sizing.reach", "sizing.torque", "sizing.speed", "sizing.bay", "review.limits"]
RULES02 = ["release.valid", "release.names", "release.excludes", "compile", "solids.closed", "solids.min_wall",
           "solids.hardware", "solids.triangles", "solids.one_piece", "units.mass", "units.width", "units.modules", "units.internal_joints",
           "units.loose_cap", "units.base_rigid", "joints.module_axis", "topology.end_effector", "topology.chain", "mates.flange_pad",
           "mates.seat_contact", "interference.zero", "interference.park",
           "interference.sweep", "install.mount", "install.riser", "install.plate", "install.bay", "install.keepout",
           "install.riser_contact", "structure.stress", "structure.deflection", "structure.sections", "structure.module_mount",
           "structure.neck",
           "cell.fixed_unit", "cell.stable_rest", "cell.graspable", "cell.bench_space", "cell.riser", "cell.mate_reach",
           "cell.rest_reach", "cell.jig", "cell.body_frames", "bom.joints", "sizing.reach", "sizing.torque", "sizing.speed",
           "review.limits"]


class Refusal(BaseException):
    """a published count bound of the review (an input size) refuses the hand-in before the measuring starts: a
    finding of rule `rule`. It is not an Exception, so that no handler of ordinary errors can catch it"""

    def __init__(self, rule, text):
        BaseException.__init__(self, text)
        self.rule = rule
        self.text = text


class WorksSideError(Exception):
    """a failure of the works' own side inside a review (another package's code raised where the review calls it on
    the works' own data, or raised an ImportError or an OSError; a model folder of the works cannot be read; a result
    of another package that the review refuses; a development switch in the real regime): never the agent's finding;
    the review's child answers `works_error` and the gate raises a fault of the works. `why` is for the works' log
    only. An ordinary exception that another package raises while it judges the release is not one: see
    `result_or_unjudged`"""

    def __init__(self, why):
        Exception.__init__(self, why)
        self.why = why


# the simulator's own words for an allocation it could not make, at the start of its message (after its function's
# name): its error is not a MemoryError
_ALLOCATION_WORDS = re.compile(r"^(?:[A-Za-z_][A-Za-z0-9_]*: )?(?:could not allocate memory|out of memory)", re.I)


def allocation_refused(e):
    """True when an exception is a refused allocation that is not a MemoryError: an OSError whose errno is ENOMEM (a
    fork or a map refused under the review's address-space limit), or the simulator's refusal of an allocation, its
    message beginning with those words (a message that only holds them elsewhere, a file name a hand-in gave for one,
    is not one)"""
    if isinstance(e, OSError) and e.errno == errno.ENOMEM:
        return True
    return bool(_ALLOCATION_WORDS.match(str(e).strip()))


def works_call(what, fn, *args, **kwargs):
    """call another package's code from the review where it takes no part of the release (a public sheet of the
    works): its result, or WorksSideError (with `what` and the exception) for any ordinary exception it raises; a
    refused allocation (MemoryError, an OSError whose errno is ENOMEM or the simulator's own 'could not allocate', the
    last two raised as MemoryError) leaves the program, so that the works classify it as their memory limit"""
    try:
        return fn(*args, **kwargs)
    except MemoryError:
        raise
    except Exception as e:  # noqa: BLE001 - another package's failure is the works'
        if allocation_refused(e):
            raise MemoryError(str(e)[:200])
        raise WorksSideError("%s raised %s: %s" % (what, type(e).__name__, str(e).replace("\n", " ")[:600]))


SHOWN_MESSAGE_MAX = 300      # the longest message of an exception an item may show


class Unjudged(object):
    """an ordinary exception as an item may show it: its type name, and its message where the message may be shown (else
    None). Two uses: what `result_or_unjudged` gives when another package's code raised while it judged the release, and
    the text of an error of the review's own code (`own_error_text`)"""

    __slots__ = ("type_name", "message")

    def __init__(self, type_name, message=None):
        self.type_name = str(type_name)
        self.message = message

    def record(self):
        return {"type": self.type_name, "message": self.message}

    def shown(self):
        """the exception as an item shows it: "<type>: <message>", or the type name alone"""
        return "%s: %s" % (self.type_name, self.message) if self.message else self.type_name


def shown_message(text):
    """the text when an item may show it (printable ASCII, no "/" and no "\\", at most SHOWN_MESSAGE_MAX
    characters), else None"""
    s = str(text)
    if not s or len(s) > SHOWN_MESSAGE_MAX or "/" in s or "\\" in s:
        return None
    if any(not (32 <= ord(c) < 127) for c in s):
        return None
    return s


def own_error_text(e, limit=SHOWN_MESSAGE_MAX):
    """an exception of the review's own code as a finding shows it: "<type>: <message>" with the message's first `limit`
    characters on one line, or the type name alone where these do not pass `shown_message` (they hold a path)"""
    return Unjudged(type(e).__name__, shown_message(str(e).replace("\n", " ")[:limit])).shown()


def result_or_unjudged(what, shown, fn, *args, **kwargs):
    """call another package's code ON THE RELEASE (it judges the release or a model built from it): its result, or an
    `Unjudged` record for an ordinary exception the callee raised while it judged the release (the rule whose
    measurement did not complete fails and says so; the caller writes that item). The message is kept only when the
    exception is one of the classes in `shown` (a package's declared class for a release it cannot take) and passes
    `shown_message`; any other exception gives its type name alone. Stays the works' (WorksSideError, with `what`):
    an ImportError or an OSError raised inside the call (the callee's own modules and files), except an OSError whose
    errno is ENOMEM, which is a refused allocation. A refused allocation leaves the program, as in `works_call`."""
    try:
        return fn(*args, **kwargs)
    except MemoryError:
        raise
    except (ImportError, OSError) as e:
        if allocation_refused(e):
            raise MemoryError(str(e)[:200])
        raise WorksSideError("%s raised %s: %s" % (what, type(e).__name__, str(e).replace("\n", " ")[:600]))
    except Exception as e:  # noqa: BLE001 - the release could not be judged: a failed item, never a default
        if allocation_refused(e):
            raise MemoryError(str(e)[:200])
        msg = shown_message(e) if (shown and isinstance(e, tuple(shown))) else None
        return Unjudged(type(e).__name__, msg)


def unjudged_text(who, unjudged):
    """an item's one sentence for a release that `who` could not judge"""
    return "%s could not judge this release (%s); this item was not measured" % (who, unjudged.shown())


# ------------------------------------------------------------------ where the review is (for findings)
_WHERE = {"phase": "start", "file": None}


def at(phase, file=None):
    """record what the review is doing now (a finding raised from an agent file names it)"""
    _WHERE["phase"] = phase
    _WHERE["file"] = file


def where():
    w = _WHERE
    return ("%s (file %s)" % (w["phase"], w["file"])) if w.get("file") else str(w["phase"])


# ------------------------------------------------------------------ the process's own use (for the record only)
def cpu_used():
    r = resource.getrusage(resource.RUSAGE_SELF)
    return float(r.ru_utime + r.ru_stime)


def peak_vm_bytes():
    """the process's peak virtual memory (VmPeak), for the record of the review's own measurements"""
    try:
        with open("/proc/self/status") as f:
            for line in f:
                if line.startswith("VmPeak:"):
                    return int(line.split()[1]) * 1024
    except OSError:
        pass
    return None


# ------------------------------------------------------------------ strict JSON
def _no_constant(name):
    raise ValueError("non-finite number %s" % name)


def _check_depth(obj, max_depth):
    stack = [(obj, 1)]
    while stack:
        o, d = stack.pop()
        if d > max_depth:
            raise ValueError("nesting deeper than %d levels" % max_depth)
        if isinstance(o, dict):
            stack.extend((v, d + 1) for v in o.values())
        elif isinstance(o, list):
            stack.extend((v, d + 1) for v in o)
        elif isinstance(o, float) and not math.isfinite(o):
            raise ValueError("non-finite number")
        elif isinstance(o, int) and not isinstance(o, bool) and abs(o) > 10 ** 300:
            raise ValueError("an integer too large for a number")


def strict_loads(text, max_depth=JSON_MAX_DEPTH):
    """JSON without NaN or infinities (also as overflowing literals), at most `max_depth` levels deep"""
    if isinstance(text, (bytes, bytearray)):
        text = bytes(text).decode("utf-8")
    # a nesting beyond the cap is refused before the parser recurses into it (brackets inside strings do not count)
    run, in_str, esc = 0, False, False
    for ch in text:
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
        elif ch == '"':
            in_str = True
        elif ch in "[{":
            run += 1
            if run > max_depth:
                raise ValueError("nesting deeper than %d levels" % max_depth)
        elif ch in "]}":
            run -= 1
    obj = json.loads(text, parse_constant=_no_constant)
    _check_depth(obj, max_depth)
    return obj


def load_json_file(path, max_bytes=JSON_MAX_BYTES, max_depth=JSON_MAX_DEPTH):
    """a hand-in's JSON file: a regular file of at most max_bytes, UTF-8, strict JSON (ValueError says why not)"""
    if os.path.islink(path) or not os.path.isfile(path):
        raise ValueError("not a regular file")
    n = os.path.getsize(path)
    if n > max_bytes:
        raise ValueError("%d bytes (the cap is %d)" % (n, max_bytes))
    with open(path, "rb") as f:
        raw = f.read()
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as e:
        raise ValueError("not UTF-8 text (%s)" % e)
    try:
        return strict_loads(text, max_depth)
    except RecursionError:
        raise ValueError("nesting too deep")
    except ValueError as e:
        raise ValueError(str(e))


def finite(x):
    """a real number (not a bool) that is finite"""
    if isinstance(x, bool) or not isinstance(x, (int, float)):
        return False
    try:
        return math.isfinite(float(x))
    except OverflowError:
        return False


# ------------------------------------------------------------------ items
def rule01(iid):
    if iid.startswith("file."):
        return "handin.files"
    if iid.startswith("requirements."):
        return "requirements.duty"
    if iid.startswith("bom."):
        return "bom.catalogue"
    if iid.endswith(".mass_floor"):
        return "sketch.mass_floor"
    if iid.startswith("sketch.park"):
        return "sketch.park"
    if iid.startswith("sketch."):
        return "sketch.topology"
    if iid.startswith("reach."):
        return "sizing.reach"
    if iid.startswith("torque."):
        return "sizing.torque"
    if iid.startswith("speed."):
        return "sizing.speed"
    if iid.startswith("bay."):
        return "sizing.bay"
    if iid in RULES01:
        return iid
    return "handin.files"


# items `<kind>.<name>.<what>` (a name of the release has no dot): mapped by their kind and their last part before
# the rule ids' prefixes are tried, so that no name of a joint, a body, a unit or a mate decides the rule
_NAMED02 = {("structure", "stress"): "structure.stress", ("structure", "deflection"): "structure.deflection",
            ("structure", "section"): "structure.sections", ("structure", "mount"): "structure.module_mount",
            ("structure", "neck"): "structure.neck", ("unit", "one_piece"): "solids.one_piece",
            ("link", "one_piece"): "solids.one_piece", ("mate", "contact"): "mates.seat_contact"}


def rule02(iid):
    if iid in RULES02:
        return iid
    parts = iid.split(".")
    if len(parts) == 3 and (parts[0], parts[2]) in _NAMED02:
        return _NAMED02[(parts[0], parts[2])]
    for r in RULES02:
        if iid.startswith(r + "."):
            return r
    if iid.startswith("release.names"):
        return "release.names"
    if iid.startswith("release.excludes"):
        return "release.excludes"
    if iid.startswith("release"):
        return "release.valid"
    if iid.startswith("solid") and iid.endswith(".closed"):
        return "solids.closed"
    if iid.endswith(".min_wall"):
        return "solids.min_wall"
    if iid.endswith(".hardware"):
        return "solids.hardware"
    if iid.endswith(".triangles"):
        return "solids.triangles"
    for k in ("mass", "width", "modules", "internal_joints"):
        if iid.startswith("unit.") and iid.endswith("." + k):
            return "units." + k
    if iid.endswith(".module_axis"):
        return "joints.module_axis"
    if iid.startswith("topology."):
        return "topology.end_effector"
    if iid.endswith(".pad"):
        return "mates.flange_pad"
    if iid == "interference.zero":
        return "interference.zero"
    if iid == "interference.park":
        return "interference.park"
    if iid.startswith("interference."):
        return "interference.sweep"
    if iid.startswith("install.keepout"):
        return "install.keepout"
    if iid.startswith("structure.") and iid.endswith(".stress"):
        return "structure.stress"
    if iid.startswith("structure.") and iid.endswith(".deflection"):
        return "structure.deflection"
    if iid.startswith("structure.") and iid.endswith(".section"):
        return "structure.sections"
    if iid.startswith("cell."):
        for r in RULES02:
            if r.startswith("cell.") and iid.startswith(r):
                return r
    if iid.startswith("bom."):
        return "bom.joints"
    if iid.startswith("sizing.reach."):
        return "sizing.reach"
    if iid.startswith("sizing.torque."):
        return "sizing.torque"
    if iid.startswith("sizing.speed."):
        return "sizing.speed"
    return "compile"


def aggregate(raw, rule_of, rules):
    """one item per rule (in the order of `rules`): ok when every finding of the rule passed; the text lists the
    failed findings with their numbers (or, when all passed, the findings' count and one example)"""
    groups = {r: [] for r in rules}
    for it in raw:
        groups.setdefault(rule_of(it["id"]), []).append(it)
    out = []
    for r, its in groups.items():
        if not its:
            continue
        bad = [i for i in its if not i["ok"]]
        if bad:
            text = _whole_findings("%d of %d failed: " % (len(bad), len(its)), [i["public"] for i in bad])
        else:
            text = "%d checked, all passed (e.g. %s)" % (len(its), its[-1]["public"])
            if len(text) > MAX_TEXT:
                text = "%d checked, all passed" % len(its)
        out.append({"id": r, "ok": not bad, "public": text})
    return out


def _whole_findings(head, texts):
    """the head and as many whole findings as fit in MAX_TEXT (a finding is never cut: those that do not fit are
    counted at the end)"""
    out, used = head, 0
    tail = " | ... and %d more findings of this rule (the checker prints every one; the assembly cell's: review_report.json)"
    for i, t in enumerate(texts):
        sep = "" if i == 0 else " | "
        rest = len(texts) - i - 1
        reserve = len(tail % rest) if rest else 0
        if len(out) + len(sep) + len(t) + reserve > MAX_TEXT and used:
            return out + tail % (len(texts) - i)
        if len(out) + len(sep) + len(t) > MAX_TEXT:
            # a single finding longer than the whole text: its first characters and the count of the rest
            return out + t[:MAX_TEXT - len(out) - 80] + " ... (a finding longer than an item's text)" + (tail % rest if rest else "")
        out += sep + t
        used += 1
    return out


def failure_answer(rule, text, rules, rule_of):
    """the answer of a review that stopped on a finding (an agent file the works could not process, a limit)"""
    items = aggregate([{"id": rule, "ok": False, "public": text}], rule_of, rules)
    return {"passed": False, "q": 0.0, "items": items, "notes": [], "stopped": True}


def safe_id(s):
    s = re.sub(r"[^a-z0-9_.:-]", "_", s.lower())
    return (s if re.match(r"[a-z0-9]", s) else "x" + s)[:80]


# ------------------------------------------------------------------ the child
def run_child_script(ctx, script, args, timeout_s, mem_bytes, stdin=b"", cpu_s=None):
    """run `python -B <script> <args>` as the works' confined child; -> (dict from its last stdout line or None,
    ChildResult)"""
    res = ctx.child([None, "-B", script] + list(args), timeout_s, mem_bytes, stdin=stdin, cpu_s=cpu_s)
    out = None
    try:
        lines = [l for l in res.stdout.decode("utf8", "replace").splitlines() if l.strip()]
        out = strict_loads(lines[-1]) if lines else None
    except (ValueError, AttributeError, RecursionError):
        out = None
    if out is not None and not isinstance(out, dict):
        out = None
    return out, res


def check_answer(out, rules):
    """the trusted side's check of a review child's answer: passed a bool, q 0 or 1 agreeing with it, items a list of
    {id in rules, ok bool, public str}; -> the cleaned answer, or raises ValueError (a fault of the works)"""
    if not isinstance(out, dict):
        raise ValueError("the review's answer is not an object")
    p, q, items = out.get("passed"), out.get("q"), out.get("items")
    if not isinstance(p, bool) or not finite(q) or float(q) not in (0.0, 1.0) or (float(q) == 1.0) != p:
        raise ValueError("the review's answer has no valid passed / q")
    if not isinstance(items, list) or not items or len(items) > 64:
        raise ValueError("the review's answer has no valid items")
    clean = []
    for it in items:
        if not (isinstance(it, dict) and it.get("id") in rules and isinstance(it.get("ok"), bool)
                and isinstance(it.get("public"), str)):
            raise ValueError("the review's answer has an invalid item")
        clean.append({"id": it["id"], "ok": it["ok"], "public": it["public"][:MAX_TEXT]})
    if p != all(i["ok"] for i in clean):
        raise ValueError("the review's passed does not agree with its items")
    out = dict(out)
    out["items"] = clean
    return out


def numeric_seen():
    """the numeric environment this process runs in: the pins' values in its environment and the array library's
    AVX-512 targets its dispatch uses (none when the pin held)"""
    out = {"env": {k: os.environ.get(k) for k in NUMERIC_PINS}}
    try:
        from numpy._core import _multiarray_umath as mu
        feats = getattr(mu, "__cpu_features__", {}) or {}
        out["avx512_dispatch_on"] = sorted(k for k in NUMERIC_PINS["NPY_DISABLE_CPU_FEATURES"].split() if feats.get(k))
    except ImportError:
        out["avx512_dispatch_on"] = None
    return out


def emit(obj):
    """the child's answer: one JSON line on stdout (finite numbers only)"""
    sys.stdout.write(json.dumps(obj, default=_default, allow_nan=False) + "\n")
    sys.stdout.flush()


def _default(o):
    try:
        import numpy as np
        if isinstance(o, np.generic):
            return o.item()
        if isinstance(o, np.ndarray):
            return o.tolist()
    except ImportError:
        pass
    return str(o)


def clean_floats(obj):
    """a copy of obj with every non-finite float replaced by None (an answer always serialises)"""
    if isinstance(obj, dict):
        return {k: clean_floats(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [clean_floats(v) for v in obj]
    if isinstance(obj, float) and not math.isfinite(obj):
        return None
    try:
        import numpy as np
        if isinstance(obj, np.generic):
            v = obj.item()
            return None if isinstance(v, float) and not math.isfinite(v) else v
    except ImportError:
        pass
    return obj
