"""tensegrity_cad_design_from_photos: the grade child runs on OpenBLAS's Haswell kernels with their own block sizes.

numpy's bundled OpenBLAS reads OPENBLAS_CORETYPE and OPENBLAS_L2_SIZE once, when numpy is first imported. In this task
the grade child (tests/grade.py, started by tests/lockdown_runtime.py's grade_child with a copy of the verify stage's
environment) sets both itself, in strutgrade/detenv.py's early(), before anything of the grader imports numpy: the
kernel OPENBLAS_CORETYPE=Haswell unless the caller set one, and beside it OPENBLAS_L2_SIZE=256 whatever the caller set.
On some AMD CPUs with AVX-512 and 1024 KB of L2 cache per core the OpenBLAS that numpy 2.5 bundles otherwise enlarges
its float64 matrix-product block for every kernel, the forced Haswell one included, beyond what the Haswell kernel's
fixed stack buffer holds (a crash, or a wrong product, once a product's inner dimension passes about 300).

Stdlib only: numpy is never imported here.
  * early() holds the assignment once, unconditionally, beside the kernel pin, and nothing else in detenv.py names the
    variable;
  * the real chain, in fresh interpreters: grade_child's environment (the subprocess call stubbed) is handed to a
    child that runs grade.py's main(); an import hook records the environment at the grader's first import of numpy
    (or scipy, trimesh, manifold3d, OCP) and blocks it. Whatever the verify stage's own values of both variables,
    OPENBLAS_L2_SIZE reads 256 there, and the kernel Haswell where the stage set none;
  * grade.py and the packages it loads before early() import only the standard library at module level, and
    grade_child is the one place that starts grade.py;
  * the same checks reject mutated copies of detenv.py: the assignment removed, another value, a setdefault in its
    place, the assignment moved into pin() (which runs after numpy is loaded).
"""
import ast
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import types
import unittest
from pathlib import Path

sys.dont_write_bytecode = True

TESTS = Path(__file__).resolve().parents[1] / "tasks/soft/tensegrity_cad_design_from_photos/tests"
DETENV = TESTS / "strutgrade" / "detenv.py"
GRADE = TESTS / "grade.py"
RUNTIME = TESTS / "lockdown_runtime.py"
VERIFY = TESTS / "verify.py"

KEYS = ("OPENBLAS_CORETYPE", "OPENBLAS_L2_SIZE")
PIN_STMT = "os.environ['OPENBLAS_L2_SIZE'] = '256'"
KERNEL_STMT = "os.environ.setdefault('OPENBLAS_CORETYPE', CORETYPE)"
PIN_LINE = '    os.environ["OPENBLAS_L2_SIZE"] = "256"\n'
HEAVY = ("numpy", "scipy", "trimesh", "manifold3d", "OCP")

# A child that runs grade.py's main() with the grader's own detenv.py (or a mutated copy on argv[2]) and records the
# environment at the first import of a numerical library, which it blocks; prints that record as JSON.
CHILD = r"""
import importlib.util, json, os, sys, tempfile
grade_path, detenv_path, cfg_path = sys.argv[1:4]
HEAVY = %r
KEYS = %r
seen = []
class Guard:
    def find_spec(self, name, path=None, target=None):
        if name.split(".")[0] in HEAVY:
            if not seen:
                seen.append(dict({k: os.environ.get(k) for k in KEYS}, module=name))
            raise ImportError("blocked by the test: " + name)
        return None
sys.meta_path.insert(0, Guard())
spec = importlib.util.spec_from_file_location("grade", grade_path)
grade = importlib.util.module_from_spec(spec); spec.loader.exec_module(grade)
sys.path.insert(0, grade.HERE)
dspec = importlib.util.spec_from_file_location("strutgrade.detenv", detenv_path)
import strutgrade
detenv = importlib.util.module_from_spec(dspec); dspec.loader.exec_module(detenv)
sys.modules["strutgrade.detenv"] = detenv; strutgrade.detenv = detenv
work = tempfile.mkdtemp(prefix="blas_pin_child_")
out = os.path.join(work, "result.json")
rc = grade.main(["grade.py", os.path.join(work, "extract"), os.path.join(work, "reference"), os.path.join(work, "p"),
                 out, "--config", cfg_path])
res = json.load(open(out))
__import__("shutil").rmtree(work, ignore_errors=True)
print(json.dumps({"seen": seen, "rc": rc, "ok": res.get("ok"), "numpy_loaded": "numpy" in sys.modules}))
""" % (HEAVY, KEYS)


def _functions(path, names):
    tree = ast.parse(path.read_text())
    body = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in names]
    assert {n.name for n in body} == set(names), "%s lacks %s" % (path.name, set(names) - {n.name for n in body})
    return compile(ast.Module(body=body, type_ignores=[]), str(path), "exec")


def pin_problems(src):
    """What is wrong with the block-size pin in a detenv.py source (empty when it holds)."""
    tree = ast.parse(src)
    early = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "early"]
    if len(early) != 1:
        return ["detenv.py defines early() %d times" % len(early)]
    body = [ast.unparse(s) for s in early[0].body]
    problems = []
    if body.count(KERNEL_STMT) != 1:
        problems.append("early() does not set the kernel pin once")
    if body.count(PIN_STMT) != 1:
        problems.append("early() does not set OPENBLAS_L2_SIZE to 256 once, unconditionally")
    elif KERNEL_STMT in body and body.index(PIN_STMT) != body.index(KERNEL_STMT) + 1:
        problems.append("OPENBLAS_L2_SIZE is not set beside the kernel pin")
    named = [n for n in ast.walk(tree) if isinstance(n, ast.Constant) and n.value == "OPENBLAS_L2_SIZE"]
    if len(named) != 1:
        problems.append("detenv.py names OPENBLAS_L2_SIZE %d times" % len(named))
    return problems


def _grade_child_env(parent):
    """The environment lockdown_runtime.grade_child hands grade.py when the verify stage's own environment is
    os.environ updated by `parent` (None = unset); the subprocess call is stubbed."""
    tmp = tempfile.mkdtemp(prefix="blas_pin_gc_")
    seen = []

    def run(argv, cwd=None, env=None, **kwargs):
        seen.append((list(argv), dict(env)))
        Path(argv[6]).write_text(json.dumps({"ok": True}))      # python -B grade.py EXTRACT REF PURCHASED OUT ...
        return types.SimpleNamespace(returncode=0, stderr="")

    ns = {"os": os, "sys": sys, "json": json, "time": time, "STAGE_DIR": str(TESTS),
          "tempfile": types.SimpleNamespace(mkdtemp=lambda prefix="": tmp),
          "subprocess": types.SimpleNamespace(run=run, TimeoutExpired=subprocess.TimeoutExpired)}
    exec(_functions(RUNTIME, ["grade_child"]), ns)
    saved = {k: os.environ.get(k) for k in parent}
    try:
        for k, v in parent.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        res, _tail = ns["grade_child"]("/x/extract", "/x/purchased", {"grader_cpus": 1}, {})
    finally:
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        shutil.rmtree(tmp, ignore_errors=True)
    assert res == {"ok": True} and len(seen) == 1, (res, seen)
    argv, env = seen[0]
    assert argv[2] == str(TESTS / "grade.py"), argv
    return env


def _run_child(env, detenv_path):
    """grade.py's main() in a fresh interpreter with `env`; the record of the first numerical import."""
    env = dict(env, ARB_GRADER_CPUS="1", PYTHONDONTWRITEBYTECODE="1")
    r = subprocess.run([sys.executable, "-I", "-B", "-c", CHILD, str(GRADE), str(detenv_path),
                        str(TESTS / "grader_config.json")],
                       cwd=str(TESTS), env=env, capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr[-2000:]
    out = json.loads(r.stdout.strip().splitlines()[-1])
    assert out["seen"], "the grader imported no numerical library: %s" % out
    assert not out["numpy_loaded"], out
    assert out["ok"] is False, out          # the blocked import ends the grade, as a task error, after early()
    return out["seen"][0]


PARENTS = [(core, l2) for core in (None, "SkylakeX", "") for l2 in (None, "1024", "", "512")]


class GradeChildBlockSize(unittest.TestCase):
    def test_early_sets_the_block_size_beside_the_kernel(self):
        self.assertEqual(pin_problems(DETENV.read_text()), [])

    def test_the_grade_child_reads_the_haswell_kernel_with_its_block_size(self):
        for core, l2 in PARENTS:
            with self.subTest(stage_core=core, stage_l2=l2):
                env = _grade_child_env({"OPENBLAS_CORETYPE": core, "OPENBLAS_L2_SIZE": l2})
                seen = _run_child(env, DETENV)
                self.assertEqual(seen["OPENBLAS_L2_SIZE"], "256", seen)
                self.assertEqual(seen["OPENBLAS_CORETYPE"], "Haswell" if core is None else core, seen)

    def test_nothing_numerical_is_loaded_before_early(self):
        std = set(sys.stdlib_module_names)
        for path in (GRADE, DETENV, TESTS / "strutgrade" / "__init__.py"):
            top = set()
            for n in ast.parse(path.read_text()).body:
                if isinstance(n, ast.Import):
                    top |= {a.name.split(".")[0] for a in n.names}
                elif isinstance(n, ast.ImportFrom):
                    top.add((n.module or "").split(".")[0])
            self.assertTrue(top <= std, (path.name, top - std))
        main = next(n for n in ast.parse(GRADE.read_text()).body if isinstance(n, ast.FunctionDef) and n.name == "main")
        calls = [i for i, s in enumerate(main.body) if isinstance(s, ast.Expr) and isinstance(s.value, ast.Call)
                 and ast.unparse(s.value.func) == "detenv.early"]
        self.assertEqual(len(calls), 1, "grade.py's main() calls detenv.early() once, as a statement of its own")
        before = [n for s in main.body[:calls[0]] for n in ast.walk(s) if isinstance(n, (ast.Import, ast.ImportFrom))]
        names = sorted(ast.unparse(n) for n in before)
        self.assertEqual(names, ["from strutgrade import detenv", "import argparse"], names)

    def test_the_grade_goes_through_grade_child(self):
        main = next(n for n in ast.parse(VERIFY.read_text()).body
                    if isinstance(n, ast.FunctionDef) and n.name == "main")
        calls = [ast.unparse(n.func) for n in ast.walk(main) if isinstance(n, ast.Call)]
        self.assertEqual(calls.count("runtime.grade_child"), 1, calls)
        for path, expected in ((RUNTIME, {"grade_child"}), (VERIFY, set())):
            tree = ast.parse(path.read_text())
            holders = {f.name for f in ast.walk(tree) if isinstance(f, ast.FunctionDef)
                       for c in ast.walk(f) if isinstance(c, ast.Constant) and c.value == "grade.py"}
            self.assertEqual(holders, expected, path.name)

    def test_mutated_copies_fail(self):
        src = DETENV.read_text()
        self.assertEqual(src.count(PIN_LINE), 1)
        mutants = {
            "removed": src.replace(PIN_LINE, ""),
            "value 1024": src.replace(PIN_LINE, PIN_LINE.replace('"256"', '"1024"')),
            "setdefault": src.replace(PIN_LINE, '    os.environ.setdefault("OPENBLAS_L2_SIZE", "256")\n'),
            "moved into pin()": src.replace(PIN_LINE, "").replace(
                '    D = cfg.get("detenv", {})\n', '    D = cfg.get("detenv", {})\n' + PIN_LINE),
        }
        tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        for name, text in mutants.items():
            with self.subTest(mutant=name):
                self.assertNotEqual(text, src)
                self.assertTrue(pin_problems(text), name)
                path = tmp / ("detenv_%s.py" % name.replace(" ", "_").replace("()", ""))
                path.write_text(text)
                reads = set()
                for l2 in (None, "1024"):
                    env = _grade_child_env({"OPENBLAS_CORETYPE": None, "OPENBLAS_L2_SIZE": l2})
                    reads.add(_run_child(env, path)["OPENBLAS_L2_SIZE"])
                self.assertNotEqual(reads, {"256"}, name)


if __name__ == "__main__":
    unittest.main()
