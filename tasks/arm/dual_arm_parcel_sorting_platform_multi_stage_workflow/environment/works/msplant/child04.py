"""The robot-description gate's parser: evaluates a hand-in (robot.xml + calibration.json) at given readings.

Run as a confined child with no hidden data: `python -I -B child04.py [hand-in folder]` with a JSON object on stdin
  {"handin": <folder, used when no folder is given on the command line>, "public": <answers.public_structure>,
   "readings": {"kin", "grav", "col", "probe"}, "caps": <the hand-in's caps, `mjcf_guard.installed_caps`>}
  (readings of `answers.Description.answers`; "probe" holds points in the links' own frames and no reading)
and one JSON object (plain JSON: no NaN, no infinity) on stdout, exit 0:
  {"ok": bool, "problems": [str], "limit_violations": [[joint, quantity, text]],
   "answers": <answers.Description.answers> or null}
A bad hand-in is an answer with exit 0. An input without a valid table of caps is refused before the hand-in is read
(the parser applies no table of its own): the answer is {"input_refused": text}, exit 0, which the gate takes as a
fault of the works (`gate04.ParserFault`), never as a finding of the hand-in. The limits are the works': the CPU time limit ends the process (a signal); an
allocation of this process refused under its address-space limit ends it with a MemoryError that leaves the program
(the works' prelude, which runs the parser, marks it); any other failure ends it with exit 5; the works name the end
from these (a published limit or the parser's own crash) and run the child once more. The simulator's own arena
running full (a model's `<size memory>` too small) is a problem of the hand-in, reported in the answer.

The process pins what would make its memory need depend on the host before it imports a numeric library: one thread
per numeric pool (OpenMP, OpenBLAS, MKL), at most two malloc arenas, and the simulator's compiler on one thread
(`answers.compile_mjcf`).
The hand-in's XML is checked by `mjcf_guard` before MuJoCo reads it; a model whose numbers are not finite, or whose
answers are not, breaks the contract.
"""
import json
import os
import sys

POOLS = ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS")
MALLOC_ARENAS = 2
M_ARENA_MAX = -8
HERE = os.path.dirname(os.path.abspath(__file__))
if os.path.dirname(HERE) not in sys.path:          # the package's parent (the interpreter runs isolated: -I)
    sys.path.insert(0, os.path.dirname(HERE))


def pin_process():
    """One thread per numeric pool and at most MALLOC_ARENAS malloc arenas for this process (before numpy loads)."""
    for k in POOLS:
        os.environ[k] = "1"
    os.environ["MALLOC_ARENA_MAX"] = str(MALLOC_ARENAS)
    try:
        import ctypes
        ctypes.CDLL(None).mallopt(M_ARENA_MAX, MALLOC_ARENAS)
    except (OSError, AttributeError):
        pass


AT_LIMIT_SHARE = 0.10          # the peak address space within this share of the limit (and at least 64 MiB) ...
AT_LIMIT_MIN_BYTES = 64 << 20  # ... is an address space that ran out: an allocation at the limit was refused


def address_space_ran_out():
    """True when this process's peak address space reached its address-space limit (within AT_LIMIT_SHARE of it, at
    least AT_LIMIT_MIN_BYTES): an allocation of the process itself was refused there."""
    import resource
    soft = resource.getrlimit(resource.RLIMIT_AS)[0]
    if soft == resource.RLIM_INFINITY or soft <= 0:
        return False
    try:
        with open("/proc/self/status", "r") as f:
            for ln in f:
                if ln.startswith("VmPeak:"):
                    peak = int(ln.split()[1]) * 1024
                    return soft - peak <= max(AT_LIMIT_MIN_BYTES, AT_LIMIT_SHARE * soft)
    except (OSError, ValueError, IndexError):
        return False
    return False


ARENA_WORDS = ("mj_stackalloc", "mj_arenaalloc", "stack overflow", "arena")
ALLOC_WORDS = ("could not allocate", "bad_alloc", "cannot allocate memory", "out of memory")


def arena_overflow(text):
    """True when a simulator error is its own fixed-size arena running full (the arena's size is the model's
    `<size memory>`): an ordinary problem of the hand-in, reported with its message, never an address-space end."""
    low = str(text).lower()
    return any(w in low for w in ARENA_WORDS)


def process_alloc_failure(text):
    """True when an error text says that this process could not allocate memory (and it is not the arena's)."""
    low = str(text).lower()
    return any(w in low for w in ALLOC_WORDS) and not arena_overflow(text)


_HANDIN_TEXT = []          # the hand-in's own words (its XML text and file names), set by evaluate


def handin_names(text):
    """True when the allocation words of an error text could come from the hand-in itself (its XML or a file name
    holds them): such a text names no allocation failure of this process."""
    low = str(text).lower()
    return any(w in low and w in h for w in ALLOC_WORDS for h in _HANDIN_TEXT)


def compile_failure(problems):
    """How a compile that failed ended: "memory" only when this process's own allocation failed: the simulator says
    that it could not allocate (its own words, not words the hand-in's text or file names hold), or the process's
    peak address space reached its limit (`address_space_ran_out`: a refused allocation inside the compiler or its
    hull library reads as an ordinary error); "crash" (it failed without a message); or None (an ordinary compile
    error of the hand-in, reported as its problem, at any peak below the limit: the simulator's own arena running
    full is one)."""
    for p in problems or []:
        if not p.startswith("the model does not compile"):
            continue
        if arena_overflow(p):
            continue
        if (process_alloc_failure(p) and not handin_names(p)) or address_space_ran_out():
            return "memory"
        if "unknown exception" in p.lower():
            return "crash"
    return None


def file_sha256(path, cap=64 << 20):
    """The sha256 of a regular file (None when it is not one or is larger than cap)."""
    import hashlib
    try:
        if os.path.islink(path) or not os.path.isfile(path) or os.path.getsize(path) > cap:
            return None
        h = hashlib.sha256()
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
        return h.hexdigest()
    except OSError:
        return None


def input_refusal(spec):
    """Why the parser refuses its input before it reads the hand-in, or None: the input must be an object with the
    table of caps the gate reads on the trusted side (`caps`, a valid `mjcf_guard` table); the parser applies no
    table of its own."""
    from msplant import mjcf_guard
    if not isinstance(spec, dict):
        return "the parser's input is not an object"
    if "caps" not in spec:
        return "the parser's input holds no table of caps"
    if mjcf_guard.valid_caps(spec["caps"]) is None:
        return "the parser's input holds a table of caps that is not valid"
    return None


def evaluate(hd, spec):
    from msplant import answers, mjcf_guard
    xml = os.path.join(hd, "robot.xml")
    cal = os.path.join(hd, "calibration.json")
    out = {"ok": False, "problems": [], "limit_violations": [], "answers": None,
           "handin_sha256": {"robot.xml": file_sha256(xml), "calibration.json": file_sha256(cal)}}
    if not os.path.isfile(xml) or os.path.islink(xml):
        out["problems"].append("robot.xml is missing")
    if not os.path.isfile(cal) or os.path.islink(cal):
        out["problems"].append("calibration.json is missing")
    if not out["problems"]:
        out["problems"] = mjcf_guard.check(xml, hd, caps=spec["caps"])
    if not out["problems"]:
        _HANDIN_TEXT[:] = [_lower_text(xml)] + [n.lower() for n in _names_below(hd)]
    if not out["problems"]:
        c = answers.load_calibration(cal)
        if "_error" in c:
            out["problems"].append("calibration.json is not plain JSON (%s)" % c["_error"][:120])
        else:
            d = answers.Description(xml, c, spec["public"],
                                    probes=bool((spec.get("readings") or {}).get("probe")))
            out["problems"] = list(d.problems)
            out["limit_violations"] = [list(v) for v in d.limit_violations]
            if d.ok:
                ans = d.answers(spec["readings"])
                if answers.answers_finite(ans):
                    out["answers"] = ans
                    out["ok"] = True
                else:
                    out["problems"].append("the model's answers hold numbers that are not finite")
    root = os.path.abspath(hd).rstrip(os.sep) + os.sep
    out["problems"] = [str(p).replace(root, "") for p in out["problems"]]
    return out


def _lower_text(path, cap=64 << 20):
    try:
        with open(path, "rb") as f:
            return f.read(cap).decode("utf-8", "replace").lower()
    except OSError:
        return ""


def _names_below(hd, cap=20000):
    out = []
    for d, dirs, files in os.walk(hd):
        out += dirs + files
        if len(out) > cap:
            break
    return out


def _say_compile_error(problems):
    """Before an end at the memory limit: the simulator's own compile error (paths of the hand-in already left out)
    as the answer line {"ok": false, "ended_by": "memory", "problems": [...]}, so that the finding the gate makes of
    the limit carries both texts."""
    keep = [str(p)[:300] for p in problems or [] if str(p).startswith(("the model does not compile",
                                                                       "the model cannot be evaluated"))][:1]
    try:
        sys.stdout.write(json.dumps({"ok": False, "ended_by": "memory", "problems": keep, "limit_violations": [],
                                     "answers": None}) + "\n")
        sys.stdout.flush()
    except (OSError, ValueError):
        pass


def _end(code, what, detail=""):
    """End the run by the parser's own failure (a crash of the parser on this hand-in, for the works)."""
    sys.stderr.write("the parser failed: %s %s\n" % (what, detail[:200]))
    sys.stderr.flush()
    os._exit(code)


def main():
    pin_process()
    try:
        from msplant.answers import loads_strict
        spec = loads_strict(sys.stdin.buffer.read() or b"{}")
        why = input_refusal(spec)
        if why is not None:
            sys.stdout.write(json.dumps({"input_refused": why}) + "\n")
            sys.stdout.flush()
            return
        hd = sys.argv[1] if len(sys.argv) > 1 else (spec.get("handin") or "in")
        out = evaluate(hd, spec)
        how = compile_failure(out.get("problems"))
        if how == "memory":
            _say_compile_error(out.get("problems"))
            raise MemoryError("the compiler could not allocate")
        if how == "crash":
            _end(5, "compile", "the compiler failed without a message")
        try:
            text = json.dumps(out, allow_nan=False)
        except ValueError:
            text = json.dumps({"ok": False, "problems": ["the model's answers hold numbers that are not finite"],
                               "limit_violations": [], "answers": None})
    except MemoryError:
        raise                       # out of the program: the works' prelude marks an allocation refused
    except Exception as exc:  # the parser failed on this hand-in: the works run it once more, then a finding
        text = str(exc)
        if type(exc).__name__ == "FatalError" and arena_overflow(text):
            first = (text.splitlines() or [""])[0][:300]
            text = json.dumps({"ok": False, "problems": ["the model cannot be evaluated: %s" % first],
                               "limit_violations": [], "answers": None})
        elif type(exc).__name__ == "FatalError" and process_alloc_failure(text):
            _say_compile_error(["the model cannot be evaluated: %s" % (text.splitlines() or [""])[0][:300]])
            raise MemoryError(text[:200])
        else:
            _end(5, type(exc).__name__, text)
    sys.stdout.write(text + "\n")
    sys.stdout.flush()


if __name__ in ("__main__", "__msworks_selftest__"):
    # run by the works (the prelude names the module so): the pins, and the parser's own modules, so that the works'
    # boot self-test, which runs this top level, proves the parser account can import them
    pin_process()
    from msplant import answers as _answers, mjcf_guard as _guard  # noqa: F401,E402

if __name__ == "__main__":
    main()
