"""quadruped_hazardous_plant_inspection: the program under test runs with the numerics pin wherever the task starts
it, the same values everywhere, and a child started with a scored mission's environment runs on the pinned paths.

The grader's own process (the cell, the scorer, the privileged reference inside the cell) has run with
OPENBLAS_CORETYPE=Haswell, OPENBLAS_L2_SIZE=256 and NPY_DISABLE_CPU_FEATURES="X86_V4 AVX512_ICL AVX512_SPR" since
the task's first version (tests/test.sh). The program under test runs in an environment built from scratch
(cellkit.runner.child_env), which carried thread counts only until the task's amendment 4 (2026-12-03): its numpy,
scipy and OpenCV took the code paths of the grading host's processor. Since then the program's environment carries
those three values and OPENCV_IPP=avx2, and OPENCV_CPU_DISABLE=AVX512-SKX on a processor with AVX-512 (OpenCV warns
about a feature the processor lacks, so that one is set only there):

  * the import check and every scored mission: verify.py Runner.env applies child_numerics() (CHILD_NUMERICS and
    the OpenCV switch);
  * the admission's runner (tests/review/cell/run_wire.py) and the practice runner
    (environment/setup/payload/training/run_mission.py, byte-equal to tests/setup_payload/training/run_mission.py)
    set the same values;
  * section 9 of the given robot_api.md (and its copy) names them, and tests/given_hashes.json holds the two changed
    given files.

The stdlib checks run everywhere. The check that starts a child with numpy needs an interpreter with numpy (this one,
or ARB_NUMPY_PYTHON, for instance the task image's /opt/venv/bin/python3; skipped otherwise): a child started with
Runner.env's environment loads every OpenBLAS with the Haswell kernel and dispatches none of the disabled NumPy
targets (and, where OpenCV is there, runs IPP's AVX2 code and, on a processor with AVX-512, has OpenCV's AVX512-SKX
branches off); the same child without the pin shows the processor's own paths on such a processor. Nothing is
downloaded.
"""
import ast
import hashlib
import importlib.util
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

sys.dont_write_bytecode = True

SLUG = "quadruped_hazardous_plant_inspection"
PIN = {"OPENBLAS_CORETYPE": "Haswell", "OPENBLAS_L2_SIZE": "256",
       "NPY_DISABLE_CPU_FEATURES": "X86_V4 AVX512_ICL AVX512_SPR", "OPENCV_IPP": "avx2"}
AVX512_SWITCH = {"OPENCV_CPU_DISABLE": "AVX512-SKX"}
GRADER_PIN = {k: PIN[k] for k in ("OPENBLAS_CORETYPE", "OPENBLAS_L2_SIZE", "NPY_DISABLE_CPU_FEATURES")}
THREADS = {"OMP_NUM_THREADS": "2", "OPENBLAS_NUM_THREADS": "2", "MKL_NUM_THREADS": "2", "LP_NUM_THREADS": "2"}
CPUINFO_AVX2 = "processor\t: 0\nflags\t\t: fpu sse4_2 avx f16c avx2 fma bmi2\n\nprocessor\t: 1\nflags\t\t: fpu avx2 fma\n"
CPUINFO_AVX512 = ("processor\t: 0\nflags\t\t: fpu avx2 fma avx512f avx512dq avx512cd avx512bw avx512vl avx512_vnni\n\n"
                  "processor\t: 1\nflags\t\t: fpu avx2 fma avx512f avx512bw\n")


def _task_dir():
    env = os.environ.get("ARB_TASK_DIR")
    here = Path(__file__).resolve()
    for cand in ([Path(env)] if env else []) + [here.parents[1] / "tasks" / "quadruped" / SLUG]:
        if (cand / "tests" / "verify.py").is_file():
            return cand
    raise unittest.SkipTest("task folder %s not found" % SLUG)


TASK = _task_dir()
TESTS = TASK / "tests"
# the task's grader of the program; in the dual mode (the experimental branch) main's grader lives on byte for byte,
# with its two documented hooks, as tests/offline_verify.py, which the dual tests/verify.py runs for the program item
VERIFY = TESTS / "offline_verify.py" if (TESTS / "offline_verify.py").is_file() else TESTS / "verify.py"
RUN_WIRE = TESTS / "review" / "cell" / "run_wire.py"
PAYLOAD = TASK / "environment" / "setup" / "payload"
MIRROR = TESTS / "setup_payload"
RUN_MISSION = PAYLOAD / "training" / "run_mission.py"
API = PAYLOAD / "given" / "robot_api.md"


def _tree(path):
    return ast.parse(path.read_text(encoding="utf-8"))


def _module_dict(path, name):
    """The value of the module-level `name = {...}` of a Python file (a literal)."""
    for node in _tree(path).body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == name for t in node.targets):
            return ast.literal_eval(node.value)
    raise AssertionError("%s defines no %s" % (path, name))


def _function(path, name, cls=None):
    body = _tree(path).body
    if cls:
        body = [n for n in body if isinstance(n, ast.ClassDef) and n.name == cls][0].body
    for node in body:
        if isinstance(node, ast.FunctionDef) and node.name == name:
            return node
    raise AssertionError("%s defines no %s" % (path, name))


def _function_source(path, name, cls=None):
    return ast.get_source_segment(path.read_text(encoding="utf-8"), _function(path, name, cls))


def _calls(node, attr):
    return [n for n in ast.walk(node) if isinstance(n, ast.Call) and isinstance(n.func, (ast.Attribute, ast.Name))
            and getattr(n.func, "attr", getattr(n.func, "id", None)) == attr]


def _env_dict_assignments(fn):
    """The constant entries of each dict display assigned to `env` inside a function (`env = {...}`; entries whose
    key or value is not a constant, such as HOME, are left out)."""
    out = []
    for n in ast.walk(fn):
        if isinstance(n, ast.Assign) and isinstance(n.value, ast.Dict) and any(
                isinstance(t, ast.Name) and t.id == "env" for t in n.targets):
            out.append({k.value: v.value for k, v in zip(n.value.keys, n.value.values)
                        if isinstance(k, ast.Constant) and isinstance(v, ast.Constant)})
    return out


def _avx512_switch(fn):
    """The lines of a function's /proc/cpuinfo read, its `"avx512f" in ...` test and its
    env["OPENCV_CPU_DISABLE"] = "AVX512-SKX" (each None when absent)."""
    reads = [n.lineno for n in _calls(fn, "open") if n.args and isinstance(n.args[0], ast.Constant)
             and n.args[0].value == "/proc/cpuinfo"]
    tests = [n.lineno for n in ast.walk(fn) if isinstance(n, ast.Compare) and isinstance(n.left, ast.Constant)
             and n.left.value == "avx512f" and any(isinstance(o, ast.In) for o in n.ops)]
    sets = [n.lineno for n in ast.walk(fn) if isinstance(n, ast.Assign) and isinstance(n.value, ast.Constant)
            and n.value.value == AVX512_SWITCH["OPENCV_CPU_DISABLE"] and any(
                isinstance(t, ast.Subscript) and isinstance(t.value, ast.Name) and t.value.id == "env"
                and isinstance(t.slice, ast.Constant) and t.slice.value == "OPENCV_CPU_DISABLE" for t in n.targets)]
    return (min(reads) if reads else None, min(tests) if tests else None, min(sets) if sets else None)


def _child_numerics(cpuinfo):
    """verify.py's own child_numerics(), its /proc/cpuinfo replaced by `cpuinfo` (None: the read fails)."""
    def fake_open(path, *args, **kwargs):
        if path != "/proc/cpuinfo":
            raise AssertionError("child_numerics opened %s" % path)
        if cpuinfo is None:
            raise OSError("no /proc/cpuinfo")
        return io.StringIO(cpuinfo)
    ns = {"CHILD_NUMERICS": _module_dict(VERIFY, "CHILD_NUMERICS"), "open": fake_open}
    exec(textwrap.dedent(_function_source(VERIFY, "child_numerics")), ns)
    return ns["child_numerics"]()


def _cellkit_runner():
    spec = importlib.util.spec_from_file_location("plant_blas_pin_cellkit_runner", TESTS / "cellkit" / "runner.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _program_env(home, cpuinfo=None):
    """The environment verify.py gives the program: Runner.env's own source, bound to cellkit.runner and to
    child_numerics (verify.py's own; with `cpuinfo` given, on that /proc/cpuinfo, else on this machine's)."""
    if cpuinfo is None:
        ns_cn = {"CHILD_NUMERICS": _module_dict(VERIFY, "CHILD_NUMERICS")}
        exec(textwrap.dedent(_function_source(VERIFY, "child_numerics")), ns_cn)
        cn = ns_cn["child_numerics"]
    else:
        def cn():
            return _child_numerics(cpuinfo)
    ns = {"runner": _cellkit_runner(), "ROOT_GIVEN": "/opt/arb/given", "child_numerics": cn}
    exec(textwrap.dedent(_function_source(VERIFY, "env", cls="Runner")), ns)
    return ns["env"](object(), {"home": home, "tmp": home, "lib": home})


def _host_has_avx512():
    try:
        with open("/proc/cpuinfo") as fh:
            return "avx512f" in fh.read().split()
    except OSError:
        return False


def _numpy_python():
    for py in (sys.executable, os.environ.get("ARB_NUMPY_PYTHON")):
        if py and os.path.isfile(py):
            r = subprocess.run([py, "-I", "-B", "-c", "import numpy"], capture_output=True, text=True, timeout=120)
            if r.returncode == 0:
                return py
    return None


# the child: numpy (scipy and OpenCV when they are there) loaded as a program would load them, then each mapped
# OpenBLAS's kernel, NumPy's enabled dispatch targets and OpenCV's state read in that process
CHILD = r"""
import ctypes, json, os, re, sys, warnings
with warnings.catch_warnings(record=True) as caught:
    warnings.simplefilter("always")
    import numpy
out = {"numpy": numpy.__version__, "warnings": ["%s: %s" % (type(w.message).__name__, w.message) for w in caught]}
try:
    import scipy.linalg  # noqa: F401
except Exception:
    pass
try:
    import cv2
    out["cv2_avx512_skx"] = bool(cv2.checkHardwareSupport(256))      # CV_CPU_AVX512_SKX of OpenCV's core/cvdef.h
    out["cv2_ipp"] = cv2.ipp.getIppVersion() if cv2.ipp.useIPP() else "off"
except ImportError:
    pass
with open("/proc/self/maps") as fh:
    libs = sorted(set(re.findall(r"(/\S*openblas\S*\.so\S*)", fh.read())))
cores = {}
for lib in libs:
    h = ctypes.CDLL(lib)
    for sym in ("scipy_openblas_get_corename64_", "scipy_openblas_get_corename", "openblas_get_corename64_",
                "openblas_get_corename"):
        f = getattr(h, sym, None)
        if f is not None:
            f.restype = ctypes.c_char_p
            cores[os.path.basename(lib)] = f().decode()
            break
try:
    from numpy._core._multiarray_umath import __cpu_features__ as F, __cpu_dispatch__ as D
except ImportError:
    from numpy.core._multiarray_umath import __cpu_features__ as F, __cpu_dispatch__ as D
out.update(cores=cores, dispatch_enabled=[k for k in D if F.get(k)],
           env={k: os.environ.get(k) for k in sorted(set(json.loads(sys.argv[1])))})
print(json.dumps(out))
"""


class NumericsPin(unittest.TestCase):
    def test_one_value_everywhere(self):
        self.assertEqual(_module_dict(VERIFY, "CHILD_NUMERICS"), PIN)
        wire = [ast.literal_eval(c.args[0]) for c in _calls(_function(RUN_WIRE, "run"), "update")
                if isinstance(c.func, ast.Attribute) and isinstance(c.func.value, ast.Name) and c.func.value.id == "env"
                and c.args and isinstance(c.args[0], ast.Dict)]
        self.assertEqual(wire, [PIN], "run_wire.py: env.update(<the pin>) once")
        envs = _env_dict_assignments(_function(RUN_MISSION, "main"))
        self.assertEqual(len(envs), 1, "run_mission.py: one env = {...}")
        for k, v in dict(PIN, **THREADS).items():
            self.assertEqual(envs[0].get(k), v, "run_mission.py " + k)
        self.assertEqual((MIRROR / "training" / "run_mission.py").read_bytes(), RUN_MISSION.read_bytes())
        # the cell's own pin, which the program's repeats (tests/test.sh, before the interpreter starts)
        text = (TESTS / "test.sh").read_text(encoding="utf-8")
        lines = [ln for ln in text.splitlines() if not ln.lstrip().startswith("#")]
        exp = [ln for ln in lines if ln.startswith("export ") and "OPENBLAS_CORETYPE=" in ln]
        self.assertEqual(len(exp), 1)
        for k, v in GRADER_PIN.items():
            self.assertTrue(("%s=%s" % (k, v)) in exp[0] or ('%s="%s"' % (k, v)) in exp[0], k)

    def test_child_numerics_switches_opencv_avx512_only_where_the_processor_has_it(self):
        self.assertEqual(_child_numerics(CPUINFO_AVX2), PIN)
        self.assertEqual(_child_numerics(CPUINFO_AVX512), dict(PIN, **AVX512_SWITCH))
        self.assertEqual(_child_numerics(None), PIN)
        self.assertEqual(_child_numerics("flags\t\t: fpu avx2 avx512fp16\n"), PIN, "a whole flag, not a prefix")
        ns = {"CHILD_NUMERICS": dict(PIN), "open": lambda *a, **k: io.StringIO(CPUINFO_AVX512)}
        exec(textwrap.dedent(_function_source(VERIFY, "child_numerics")), ns)
        ns["child_numerics"]()
        self.assertEqual(ns["CHILD_NUMERICS"], PIN, "child_numerics leaves CHILD_NUMERICS as it is")

    def test_every_launcher_reads_the_processor_the_same_way(self):
        for path, fn in ((VERIFY, _function(VERIFY, "child_numerics")), (RUN_WIRE, _function(RUN_WIRE, "run")),
                         (RUN_MISSION, _function(RUN_MISSION, "main"))):
            read, test, put = _avx512_switch(fn)
            self.assertTrue(read and test and put, "%s: the /proc/cpuinfo test and the OpenCV switch" % path.name)
            self.assertTrue(read <= test <= put, path.name)

    def test_program_env_carries_the_pin(self):
        for cpuinfo, want in ((CPUINFO_AVX2, PIN), (CPUINFO_AVX512, dict(PIN, **AVX512_SWITCH))):
            env = _program_env("/h", cpuinfo)
            for k, v in dict(want, **THREADS).items():
                self.assertEqual(env.get(k), v, k)
            if "OPENCV_CPU_DISABLE" not in want:
                self.assertNotIn("OPENCV_CPU_DISABLE", env)
        os.environ["PLANT_PIN_PROBE_VARIABLE"] = "x"
        try:
            self.assertNotIn("PLANT_PIN_PROBE_VARIABLE", _program_env("/h", CPUINFO_AVX2))
        finally:
            del os.environ["PLANT_PIN_PROBE_VARIABLE"]
        # every program process verify.py starts takes Runner.env (the import check and the missions)
        src = VERIFY.read_text(encoding="utf-8")
        self.assertEqual(len(re.findall(r"env=rn\.env\(dirs", src)), 2)
        self.assertEqual(len(_calls(_function(VERIFY, "env", cls="Runner"), "child_numerics")), 1)

    def test_the_runners_set_the_pin_before_they_start_the_program(self):
        fn = _function(RUN_WIRE, "run")
        ups = [c.lineno for c in _calls(fn, "update") if isinstance(c.func, ast.Attribute)
               and isinstance(c.func.value, ast.Name) and c.func.value.id == "env"]
        starts = _calls(fn, "GuardedProcess")
        self.assertTrue(ups and starts)
        self.assertTrue(all(any(k.arg == "env" and isinstance(k.value, ast.Name) and k.value.id == "env"
                                for k in s.keywords) for s in starts))
        self.assertLess(max(ups + [_avx512_switch(fn)[2]]), min(s.lineno for s in starts))
        fn = _function(RUN_MISSION, "main")
        envs = [n.lineno for n in ast.walk(fn) if isinstance(n, ast.Assign) and isinstance(n.value, ast.Dict)
                and any(isinstance(t, ast.Name) and t.id == "env" for t in n.targets)]
        pops = _calls(fn, "Popen")
        self.assertTrue(envs and pops)
        self.assertTrue(all(any(k.arg == "env" and isinstance(k.value, ast.Name) and k.value.id == "env"
                                for k in p.keywords) for p in pops))
        self.assertLess(max(envs + [_avx512_switch(fn)[2]]), min(p.lineno for p in pops))

    def test_the_api_names_the_pin_and_the_hashes_hold_the_given_files(self):
        text = API.read_text(encoding="utf-8")
        self.assertEqual((MIRROR / "given" / "robot_api.md").read_bytes(), API.read_bytes())
        sec = text.split("## 9. ", 1)[1].split("\n## 10. ", 1)[0]
        rows = [ln for ln in sec.splitlines() if ln.startswith("| `OPENBLAS_CORETYPE`")]
        self.assertEqual(len(rows), 1, "one row of section 9 names the pin")
        names, values = rows[0].split(" | ")[0], rows[0].split(" | ")[1]
        for k, v in PIN.items():
            self.assertIn("`%s`" % k, names)
            self.assertIn("`%s`" % v, values)
        self.assertIn("`OPENCV_CPU_DISABLE` is `AVX512-SKX`", rows[0])
        hashes = json.loads((TESTS / "given_hashes.json").read_text(encoding="utf-8"))
        for rel in ("given/robot_api.md", "training/run_mission.py"):
            self.assertEqual(hashes[rel], hashlib.sha256((PAYLOAD / rel).read_bytes()).hexdigest(), rel)

    def _child(self, py, env):
        d = tempfile.mkdtemp(prefix="plant_pin_")
        try:
            argv = [py, "-B", "-E", "-s", "-c", CHILD, json.dumps(sorted(set(PIN) | set(AVX512_SWITCH)))]
            r = subprocess.run(argv, cwd=d, env=env, capture_output=True, text=True, timeout=300)
            self.assertEqual(r.returncode, 0, "child ended with %d: %s" % (r.returncode, r.stderr[-2000:]))
            return json.loads(r.stdout.strip().splitlines()[-1])
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def test_child_with_the_program_env_runs_on_the_pinned_paths(self):
        py = _numpy_python()
        if py is None:
            self.skipTest("no interpreter with numpy (set ARB_NUMPY_PYTHON)")
        home = tempfile.mkdtemp(prefix="plant_pin_home_")
        try:
            avx512 = _host_has_avx512()
            env = _program_env(home)
            self.assertEqual("OPENCV_CPU_DISABLE" in env, avx512)
            pinned = self._child(py, env)
            print("\n[numerics pin] pinned child:", json.dumps(pinned, sort_keys=True))
            self.assertEqual([w for w in pinned["warnings"] if w.startswith("ImportWarning")], [])
            self.assertTrue(pinned["cores"], "no OpenBLAS loaded in the child")
            self.assertEqual(set(pinned["cores"].values()), {"Haswell"})
            if int(pinned["numpy"].split(".")[0]) >= 2:      # numpy 2 (the image's) names the AVX2 group X86_V3
                self.assertIn("X86_V3", pinned["dispatch_enabled"])
            for k in PIN["NPY_DISABLE_CPU_FEATURES"].split():
                self.assertNotIn(k, pinned["dispatch_enabled"])
            if "cv2_avx512_skx" in pinned:
                self.assertFalse(pinned["cv2_avx512_skx"])
                if pinned["cv2_ipp"] != "off":
                    self.assertIn("AVX2", pinned["cv2_ipp"])
            # the control: the same environment without the pin follows the processor
            bare = {k: v for k, v in env.items() if k not in PIN and k not in AVX512_SWITCH}
            own = self._child(py, bare)
            print("[numerics pin] child without the pin:", json.dumps(own, sort_keys=True))
            if avx512:
                self.assertIn("X86_V4", own["dispatch_enabled"])
                if "cv2_avx512_skx" in own:
                    self.assertTrue(own["cv2_avx512_skx"])
        finally:
            shutil.rmtree(home, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
