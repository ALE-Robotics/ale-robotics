"""Entry point of the works' confined child for the reviews; answers one JSON line on stdout.

    python child_main.py review01 <hand-in dir>
    python child_main.py review02 <release dir> <out dir>

stdin: the works' input (`mskit-review-input/1`: the session's regime, the BOM of the passed requirements review or
null, the development switches, honoured in the development regime only). The child runs single-threaded (the
numerical libraries' thread counts are set to 1 before they load) under the works' limits only: the gate's published
CPU seconds and address space. The review keeps no budget of its own: when the CPU limit ends the child, or an
allocation is refused (a MemoryError, or the simulator's own "could not allocate", raised as one), the program ends
there and the works classify the end (their memory limit, their CPU limit). Whatever else an agent file makes the
review raise becomes a finding that names the file and the fault; a failure of the works' own side (another
package's code, the works' model folder, a switch in the wrong regime) is answered `works_error` (the gate then
raises a fault of the works). On a pass of review02 the kit is in `<out dir>/kit/` and the cell's bench plan in
`<out dir>/bench_plan.json` (beside the kit, never inside it).
The work is done under `if __name__ == "__main__"`. In the works' boot self-test (the prelude's self-test mode) the top
level runs under another name and loads, through the prelude's `loading`, every works file the reviews give the
simulator's native loader (`selftest_models`): each module model of the catalogue and, for gate 02, the cell arm's
model."""
import os
import sys

# the works' numeric pins (the works set them in the child's environment before the prelude imports the array
# library; run by hand, the same values are set here before any numeric import of this program)
_PINS = (("OPENBLAS_CORETYPE", "Haswell"), ("OPENBLAS_L2_SIZE", "256"),
         ("NPY_DISABLE_CPU_FEATURES", "AVX512F AVX512CD AVX512_KNL AVX512_KNM AVX512_SKX AVX512_CLX AVX512_CNL AVX512_ICL"),
         ("OMP_NUM_THREADS", "1"), ("OPENBLAS_NUM_THREADS", "1"), ("MKL_NUM_THREADS", "1"), ("NUMEXPR_NUM_THREADS", "1"),
         ("VECLIB_MAXIMUM_THREADS", "1"), ("OPENCV_FOR_THREADS_NUM", "1"), ("MALLOC_ARENA_MAX", "2"))
for _k, _v in _PINS:
    os.environ.setdefault(_k, _v)

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# the code the reviews run, imported at the top level so that the works' boot self-test proves it can be read
import mskit.gateutil  # noqa: E402,F401
import mskit.standard  # noqa: E402,F401
import mskit.requirements_review  # noqa: E402,F401
import mskit.design_review  # noqa: E402,F401
import mskit.cellrules  # noqa: E402,F401
import mscell.benchplan  # noqa: E402,F401
import mscell.jigcheck  # noqa: E402,F401
import msstation.install  # noqa: E402,F401

INPUT_FORMAT = "mskit-review-input/1"
DEV_KEYS = ("cpu_s", "mem_bytes", "standard", "urs")
CATALOGUE_NAME = "mskit/catalogue"            # the declared name of the catalogue folder (child_data "catalogue")
ARM_MODEL_NAME = "asset:cell_arm_model"       # the declared name of the cell arm's model folder (gate 02 only)


def selftest_models(prelude):
    """the works' boot self-test (the prelude's self-test mode): every works file a review gives the simulator's native
    loader is announced to the prelude (`loading`, which opens it as this account) and loaded once by that loader:
    each module model of the catalogue (the module's folder announced, its mesh files compiled in one simulator model)
    and, where the entry declares it, the cell arm's model (every mesh file below its folder, then panda.xml, which
    loads them). -> the announced paths"""
    import mujoco
    out = []
    root = prelude.path(CATALOGUE_NAME)
    by_module = {}
    for rel in sorted(prelude.files(CATALOGUE_NAME)):
        parts = rel.split("/")
        if len(parts) >= 3 and parts[0] == "meshes" and rel.lower().endswith(".stl"):
            by_module.setdefault(parts[1], []).append(rel)
    for module, rels in sorted(by_module.items()):
        out.append(prelude.loading(os.path.join(root, "meshes", module)))
        spec = mujoco.MjSpec()
        if hasattr(spec.compiler, "usethread"):
            spec.compiler.usethread = False
        body = spec.worldbody.add_body(name="b")
        for i, rel in enumerate(rels):
            spec.add_mesh(name="m%d" % i, file=os.path.join(root, rel), inertia=mujoco.mjtMeshInertia.mjMESH_INERTIA_SHELL)
            body.add_geom(type=mujoco.mjtGeom.mjGEOM_MESH, meshname="m%d" % i, contype=0, conaffinity=0, mass=0.001)
        spec.compile()
    if ARM_MODEL_NAME in set(prelude.names()):
        aroot = prelude.path(ARM_MODEL_NAME)
        for rel in sorted(prelude.files(ARM_MODEL_NAME)):
            if rel.lower().endswith((".stl", ".obj", ".msh")):
                out.append(prelude.loading(os.path.join(aroot, rel)))
        xml = prelude.loading(os.path.join(aroot, "panda.xml"))
        out.append(xml)
        mujoco.MjModel.from_xml_path(xml)
    return out


def _fault_text(e):
    from mskit import gateutil
    msg = str(e).replace("\n", " ")[:400]
    return "the works could not process the hand-in while %s: %s%s" % (gateutil.where(), type(e).__name__,
                                                                         (": " + msg) if msg else "")


def _read_input():
    """the works' input; a header the verifier wrote for a re-computation names the session's regime (`real` or
    `dev`), as a session's header does"""
    from mskit import gateutil
    raw = sys.stdin.buffer.read() if not sys.stdin.isatty() else b""
    if not raw.strip():
        return {"format": INPUT_FORMAT, "regime": "dev", "bom": None, "dev": {}}
    hdr = gateutil.strict_loads(raw.decode("utf-8"))
    if not (isinstance(hdr, dict) and hdr.get("format") == INPUT_FORMAT):
        raise ValueError("the works' input is not %s" % INPUT_FORMAT)
    if hdr.get("regime") == "verify":
        hdr = dict(hdr, regime=hdr.get("require_regime"))
    if hdr.get("regime") not in ("real", "dev"):
        raise ValueError("the works' input names no regime")
    dev = hdr.get("dev") or {}
    if dev and hdr["regime"] != "dev":
        raise ValueError("a development switch in the real regime")
    if not isinstance(dev, dict) or set(dev) - set(DEV_KEYS):
        raise ValueError("unknown development switches")
    return hdr


def _allocation_refused(e):
    """the simulator's own words for an allocation it could not make, at the start of its message (its error is not a
    MemoryError): gateutil.allocation_refused"""
    from mskit import gateutil
    return gateutil.allocation_refused(e)


def main(argv):
    import json
    from mskit import gateutil
    from mskit import standard as stdmod
    which = argv[1] if len(argv) > 1 else ""
    if which == "review01":
        rules, rule_of, first = gateutil.RULES01, gateutil.rule01, "handin.files"
    elif which == "review02":
        rules, rule_of, first = gateutil.RULES02, gateutil.rule02, "release.valid"
    else:
        gateutil.emit({"works_error": "unknown review %r" % which})
        return 2
    try:
        hdr = _read_input()
        dev = hdr.get("dev") or {}
        std = stdmod.load_standard(dev.get("standard"))
        from mskit import sizing
        urs = sizing.load_urs(dev.get("urs"))
    except (ValueError, OSError, RecursionError) as e:
        gateutil.emit({"works_error": "the review's input: %s" % str(e)[:300]})
        return 0
    plan = None
    try:
        if which == "review01":
            from mskit import requirements_review
            res = requirements_review.review(argv[2], standard=std, urs=urs)
        else:
            from mskit import cellrules
            from mskit import design_review
            rules_fn = cellrules.cell_rules(cellrules.arm_model_dir())
            res = design_review.review(argv[2], os.path.join(argv[3], "kit"), bom=hdr.get("bom"), standard=std, urs=urs,
                                       cell_rules=rules_fn)
            plan = res.pop("bench_plan", None)
        res = gateutil.clean_floats(res)
        res["cpu_s"] = round(gateutil.cpu_used(), 1)
        res["vm_peak_bytes"] = gateutil.peak_vm_bytes()
    except gateutil.Refusal as e:
        res, plan = gateutil.failure_answer(e.rule, e.text, rules, rule_of), None
    except gateutil.WorksSideError as e:
        gateutil.emit({"works_error": "while %s: %s" % (gateutil.where(), e.why)})
        return 0
    except MemoryError:
        raise                       # the works' memory limit: the program ends here and the works classify it
    except RecursionError as e:
        res, plan = gateutil.failure_answer(first, _fault_text(e), rules, rule_of), None
    except Exception as e:  # noqa: BLE001 - every fault an agent file causes in the review's own code is a finding
        if _allocation_refused(e):
            raise MemoryError(str(e)[:200])
        res, plan = gateutil.failure_answer(first, _fault_text(e), rules, rule_of), None
    if plan is not None and res.get("passed"):
        with open(os.path.join(argv[3], "bench_plan.json"), "w") as fh:
            fh.write(json.dumps(plan, sort_keys=True, allow_nan=False) + "\n")
    res["numeric"] = gateutil.numeric_seen()
    gateutil.emit(res)
    return 0


try:
    import msworks_prelude as _prelude
except ImportError:                 # run by hand
    _prelude = None
if _prelude is not None and getattr(_prelude, "SELFTEST", False):
    SELFTEST_LOADED = selftest_models(_prelude)

if __name__ == "__main__":
    sys.exit(main(sys.argv))
