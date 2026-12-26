"""The works' published reviews as a checker for the designer: the same code as gates 01 and 02.

    python -m mskit.check_design requirements <hand-in dir>              review of requirements, bom, sketch
    python -m mskit.check_design design <release dir> [--bom <bom.json>] [--kit <dir>]
                                                                          review of a design release (compiles it;
                                                                          --kit keeps the compiled kit there)
    python -m mskit.check_design sheets <dir>                             the catalogue's data sheets as markdown
    python -m mskit.check_design standard | urs                          the build standard / the requirement
                                                                          specification as text
Exit status 0 when every item passes.

The checker runs with the gates' own numeric environment: before any numeric library is imported it sets the
variables the works set in a review's process (`PINS`: one thread in every numeric pool, the linear-algebra kernel
and the array library's dispatch held to the same code path on every processor), whatever the shell had, so that a
hand-in near a rule's limit gets the gate's verdict. It prints a NOTE when a numeric library was imported before it
(as when it is imported from a running Python session): the pins then cannot apply to that process.
"""
import os
import sys

# the works' numeric pins of a review's process (the same values, in the same order, as the gates')
PINS = (("OPENBLAS_CORETYPE", "Haswell"), ("OPENBLAS_L2_SIZE", "256"),
        ("NPY_DISABLE_CPU_FEATURES", "AVX512F AVX512CD AVX512_KNL AVX512_KNM AVX512_SKX AVX512_CLX AVX512_CNL AVX512_ICL"),
        ("OMP_NUM_THREADS", "1"), ("OPENBLAS_NUM_THREADS", "1"), ("MKL_NUM_THREADS", "1"), ("NUMEXPR_NUM_THREADS", "1"),
        ("VECLIB_MAXIMUM_THREADS", "1"), ("OPENCV_FOR_THREADS_NUM", "1"), ("MALLOC_ARENA_MAX", "2"))
# the libraries whose import reads the pins
NUMERIC_MODULES = ("numpy", "scipy", "mujoco", "cv2", "trimesh", "cadquery", "coacd", "manifold3d")
PRELOADED = tuple(m for m in NUMERIC_MODULES if m in sys.modules)
for _k, _v in PINS:
    os.environ[_k] = _v

import json  # noqa: E402
import shutil  # noqa: E402
import tempfile  # noqa: E402


def _station_tools():
    """the site's install check (the station package's tools, given/tools/msstation/): importable as it is, or found
    in a `given/tools` folder above this checker"""
    try:
        import msstation.install  # noqa: F401
        return
    except ImportError:
        pass
    d = os.path.dirname(os.path.abspath(__file__))
    for _ in range(8):
        t = os.path.join(d, "given", "tools")
        if os.path.isfile(os.path.join(t, "msstation", "install.py")):
            sys.path.insert(0, t)
            return
        d = os.path.dirname(d)


def _print(r):
    for i in r["items"]:
        print("%s  %-24s %s" % ("PASS" if i["ok"] else "FAIL", i["id"], i["public"]))
    for n in r.get("notes") or []:
        print("NOTE  %s" % n)
    print("passed: %s" % r["passed"])


def main(argv):
    _station_tools()
    if PRELOADED:
        print("NOTE  %s was imported before the checker set the gates' numeric environment: run it as "
              "`python3 -m mskit.check_design ...` in a fresh process for the gates' verdict near a limit" % ", ".join(PRELOADED))
    if len(argv) < 2 or argv[1] in ("-h", "--help"):
        print(__doc__)
        return 2
    cmd = argv[1]
    if cmd == "requirements":
        from . import requirements_review
        r = requirements_review.review(argv[2])
        _print(r)
        return 0 if r["passed"] else 1
    if cmd == "design":
        from . import design_review
        bom = None
        if "--bom" in argv:
            b = json.load(open(argv[argv.index("--bom") + 1]))
            bom = {"joints": b.get("joints", {}), "end_effectors": b.get("end_effectors", {})}
        keep = argv[argv.index("--kit") + 1] if "--kit" in argv else None
        tmp = tempfile.mkdtemp(prefix="mskit_")
        try:
            out = keep or os.path.join(tmp, "kit")
            r = design_review.review(argv[2], out, bom=bom)
            _print(r)
            if keep:
                print("kit: %s" % keep)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        return 0 if r["passed"] else 1
    if cmd == "sheets":
        from .catalogue import sheets
        return sheets.main(["sheets", argv[2]])
    if cmd == "standard":
        from . import standard
        sys.stdout.write(standard.render_markdown(standard.load_standard()))
        return 0
    if cmd == "urs":
        from . import sizing
        sys.stdout.write(sizing.render_markdown(sizing.load_urs()))
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
