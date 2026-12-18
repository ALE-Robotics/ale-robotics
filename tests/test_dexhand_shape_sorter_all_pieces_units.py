"""dexhand_shape_sorter_all_pieces: the four hidden units per graded scene, the two grading profiles and the printed
claims.

What tests/README.md promises, checked here (standard library only; nothing of the simulator is imported or run):

(a) the units of tests/ref/layouts.json: four per scene, unit 0 equal to the scene's "physics" bit for bit, for every
    parameter one value in each quarter of its range, every value inside the bounds that the instruction prints, and
    the draw record (tests/ref/units_draw.json) replays to the same values (tests/review/draw_units.py check);
(b) the instruction's bounds table equals sorter/config.py PHYSICS_BOUNDS, the two copies of the sorter package are
    byte-identical, and the instruction states the four units and the quarter rule;
(c) the settled start states of the 16 units (tests/ref/units_settle.json) stay within the shift the instruction
    prints, and below the registered stop line;
(d) the oracle token: solution/ref/oracle_token hashes to tests/ref/oracle_token.sha256, solve.sh installs it as
    .oracle_token, and neither the token nor its hash is on the agent's side;
(e) the rated items (tests/ref/rated_items.json): 26 pieces of the four scenes; anchor.json: the rated profile's value
    1.0 and full_at 0.98, the graded profile's absolute block, and a public source text that names no piece;
(f) the grading budget and the verifier's limit against the instruction's stated worst case, with at least 30 % margin;
(g) verify.py's counting on synthetic outcomes: a piece counts only when passed on all four units; a non-finite or
    failed run zeroes its scene; the readings beside it (unit 0, the mean over units, at least three of four); the
    rated profile with the token; a wrong token is ignored; the unit-rule switch and the instruction's sentence agree.
"""
import hashlib
import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TASK = Path(os.environ.get("ARB_TASK_DIR") or (ROOT / "tasks/hand/dexhand_shape_sorter_all_pieces"))
INSTANCES = ["inst_a", "inst_b", "inst_c", "inst_d"]
PIECES = ["cross", "triangle", "square", "trapezoid", "rectangle", "pentagon", "parallelogram", "octagon", "hexagon",
          "ellipse", "diamond"]
EVERY_SENTENCE = "A piece **counts** for a scene when it is passed on **every one of the scene's four units**"
MEAN_SENTENCE = "Scene score = the mean over the scene's four units of the pieces passed on that unit / 11"


def config_bounds():
    ns = {}
    exec(compile((TASK / "tests/sorter/config.py").read_text(), "config.py", "exec"), ns)
    return ns["PHYSICS_BOUNDS"]


def layouts():
    return json.loads((TASK / "tests/ref/layouts.json").read_text())


def instruction():
    return (TASK / "instruction.md").read_text(encoding="utf-8")


def printed_bounds():
    out = {}
    for m in re.finditer(r"^\| `(\w+)` \| [^|]+ \| [0-9.]+ \| \[([0-9.]+), ([0-9.]+)\] \|$", instruction(), re.M):
        out[m.group(1)] = (float(m.group(2)), float(m.group(3)))
    return out


def agent_side_files():
    yield "instruction.md", (TASK / "instruction.md").read_bytes()
    for dp, dns, fns in os.walk(TASK / "environment"):
        dns[:] = [d for d in dns if d != "__pycache__"]
        for fn in fns:
            p = Path(dp, fn)
            yield p.relative_to(TASK).as_posix(), p.read_bytes()


class Units(unittest.TestCase):
    def test_a_four_units_one_per_quarter_inside_the_printed_bounds(self):
        B, printed, lay = config_bounds(), printed_bounds(), layouts()
        self.assertEqual(sorted(lay), INSTANCES)
        self.assertEqual(set(printed), set(B))
        for inst in INSTANCES:
            units = lay[inst]["units"]
            self.assertEqual(len(units), 4, inst)
            self.assertEqual(units[0], lay[inst]["physics"], "%s: unit 0 is not the scene's physics" % inst)
            for key, (lo, hi) in B.items():
                plo, phi = printed[key]
                vals = [u[key] for u in units]
                self.assertTrue(all(plo <= v <= phi and lo <= v <= hi for v in vals), (inst, key))
                quarters = sorted(min(3, int((v - lo) / ((hi - lo) / 4.0))) for v in vals)
                self.assertEqual(quarters, [0, 1, 2, 3], (inst, key))

    def test_a_the_draw_record_replays(self):
        r = subprocess.run([sys.executable, "-I", str(TASK / "tests/review/draw_units.py"), "check"],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        rec = json.loads((TASK / "tests/ref/units_draw.json").read_text())
        self.assertEqual(rec["rule_sha256"], hashlib.sha256((TASK / "tests/review/units_rule.txt").read_bytes()).hexdigest(),
                         "the rule changed after the draw")

    def test_b_bounds_table_sorter_copies_and_the_stated_rule(self):
        self.assertEqual(printed_bounds(), {k: tuple(v) for k, v in config_bounds().items()})
        given, graded = TASK / "environment/setup/payload/sorter", TASK / "tests/sorter"
        names = sorted(p.name for p in given.iterdir() if p.is_file())
        self.assertEqual(names, sorted(p.name for p in graded.iterdir() if p.is_file()))
        for n in names:
            self.assertEqual((given / n).read_bytes(), (graded / n).read_bytes(), n)
        text = instruction()
        self.assertIn("**four units**", text)
        self.assertIn("one in each quarter of the bounds", text)
        self.assertNotIn("relative to a reference solution", text)

    def test_c_settle_shift_within_the_printed_claim(self):
        rec = json.loads((TASK / "tests/ref/units_settle.json").read_text())
        m = re.search(r"settled piece positions differ by at most about ([0-9.]+) mm", instruction())
        self.assertIsNotNone(m, "the instruction prints no settle shift")
        worst_mm = rec["worst"]["hull_m"] * 1e3
        self.assertLessEqual(worst_mm, float(m.group(1)))
        self.assertLessEqual(rec["worst"]["hull_m"], rec["stop_line_m"])
        self.assertEqual(sum(len(s["units"]) for s in rec["scenes"].values()), 16)


class Reference(unittest.TestCase):
    def test_d_token(self):
        tok = (TASK / "solution/ref/oracle_token").read_bytes().strip()
        self.assertEqual(len(tok), 64)
        want = (TASK / "tests/ref/oracle_token.sha256").read_text().strip()
        self.assertEqual(hashlib.sha256(tok).hexdigest(), want)
        self.assertIn('ref/oracle_token "$SUB/.oracle_token"', (TASK / "solution/solve.sh").read_text())
        for name, data in agent_side_files():
            self.assertNotIn(tok, data, name)
            self.assertNotIn(want.encode(), data, name)

    def test_e_rated_items_and_anchor(self):
        rated = json.loads((TASK / "tests/ref/rated_items.json").read_text())
        items = rated["items"]
        self.assertEqual(sorted(items), INSTANCES)
        self.assertEqual(sum(len(v) for v in items.values()), 26)
        for inst, names in items.items():
            self.assertTrue(set(names) <= set(PIECES) and len(set(names)) == len(names), inst)
        self.assertEqual(sorted(rated["state_sha256_16"]), INSTANCES)
        anchor = json.loads((TASK / "tests/anchor.json").read_text())
        self.assertEqual((anchor["metric"], anchor["direction"], anchor["value"], anchor["full_at"]),
                         ("fraction_pieces_counted", "higher", 1.0, 0.98))
        self.assertEqual((anchor["graded"]["value"], anchor["graded"]["full_at"]), (1.0, 1.0))
        public = anchor["source"] + " " + anchor["note"]
        for piece in PIECES:
            self.assertNotIn(piece, public, "the anchor's public text names a piece")
        self.assertNotIn("quarter", public)

    def test_f_budget_against_the_stated_worst_case(self):
        cfg = json.loads((TASK / "tests/grader_config.json").read_text())
        toml = (TASK / "task.toml").read_text()
        timeout = int(re.search(r"^\[verifier\]\ntimeout_sec = (\d+)$", toml, re.M).group(1))
        m = re.search(r"about 4.10 s per\s+simulated second", instruction())
        self.assertIsNotNone(m, "the instruction's stated cost moved; re-derive the budget")
        worst = 4 * (0.5 + 180.0 + 2.0) * 10.0            # four rounds of the slowest legal run
        self.assertGreaterEqual(cfg["grading_budget_s"], 1.3 * worst)
        self.assertGreaterEqual(timeout, cfg["grading_budget_s"] + 600)


def load_verify():
    # No __pycache__ in the task folder: its content digest covers ignored files too, so a checkout in which this
    # test ran would otherwise carry another identity than the registered one.
    saved_flag = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(TASK / "tests"))
    try:
        spec = importlib.util.spec_from_file_location("dexhand_verify", TASK / "tests" / "verify.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module
    finally:
        sys.path.remove(str(TASK / "tests"))
        sys.dont_write_bytecode = saved_flag


class Counting(unittest.TestCase):
    """verify.main on synthetic outcomes (no simulator): plans and runs are stand-ins."""

    @classmethod
    def setUpClass(cls):
        # verify.main may import further modules of the grading kit from the task folder: no bytecode there either.
        cls.saved_bytecode_flag = sys.dont_write_bytecode
        sys.dont_write_bytecode = True
        cls.verify = load_verify()

    @classmethod
    def tearDownClass(cls):
        sys.dont_write_bytecode = cls.saved_bytecode_flag

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name, "home")
        (self.home / "submission/plans").mkdir(parents=True)
        self.verdict = Path(self.tmp.name, "verdict.json")
        self.env = {"ALE_HOME": str(self.home), "ALE_STAGE_DIR": str(TASK / "tests"),
                    "ROBOTICS_GRADER_VERDICT_PATH": str(self.verdict)}
        self.saved_env = {k: os.environ.get(k) for k in list(self.env) + ["ALE_VERIFY_PYTHON"]}
        os.environ.update(self.env)
        os.environ.pop("ALE_VERIFY_PYTHON", None)
        fake = types.ModuleType("sorter")
        fake.numerics = types.SimpleNamespace(check=lambda: None)
        self.saved_sorter = sys.modules.get("sorter")
        sys.modules["sorter"] = fake
        self.saved = (self.verify.read_plan, self.verify.simulate, self.verify.stage_config)
        self.config = json.loads((TASK / "tests/grader_config.json").read_text())
        self.verify.stage_config = lambda: dict(self.config)
        self.valid = set(INSTANCES)
        self.verify.read_plan = lambda sub, inst: ([([0.0] * 3, [0.0] * 4, [0.0] * 20)], None) if inst in self.valid \
            else (None, "missing")
        self.jobs = []

    def tearDown(self):
        self.verify.read_plan, self.verify.simulate, self.verify.stage_config = self.saved
        if self.saved_sorter is None:
            sys.modules.pop("sorter", None)
        else:
            sys.modules["sorter"] = self.saved_sorter
        for k, v in self.saved_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        self.tmp.cleanup()

    def run_with(self, passed_by_run, nonfinite=(), failed=()):
        """passed_by_run: (inst, k) -> set of passed pieces."""
        def simulate(jobs, budget, t0):
            self.jobs = [(j[0], j[1]) for j in jobs]
            results, errors = {}, {}
            for inst, k, layout, wps in jobs:
                if (inst, k) in failed:
                    errors[(inst, k)] = "RuntimeError"
                    continue
                ps = passed_by_run.get((inst, k), set())
                nf = (inst, k) in nonfinite
                results[(inst, k)] = {"pieces": {n: {"passed": (n in ps) and not nf, "entry": None} for n in PIECES},
                                      "passed": 0 if nf else len(ps), "nonfinite": nf, "state_sha256": "0" * 64,
                                      "wall_s": 1.0}
            return results, errors
        self.verify.simulate = simulate
        self.verify.main()
        return json.loads(self.verdict.read_text())

    def all_units(self, sets):
        return {(inst, k): set(sets[k]) for inst in INSTANCES for k in range(4)}

    def test_g_a_piece_counts_only_on_every_unit(self):
        sets = [PIECES[:6], PIECES[:5], PIECES[1:7], PIECES[:6]]     # common to all four: PIECES[1:5]
        v = self.run_with(self.all_units(sets))
        m = v["metrics"]
        self.assertEqual(self.jobs[:4], [(i, 0) for i in INSTANCES], "unit-major order")
        self.assertEqual(len(self.jobs), 16)
        self.assertAlmostEqual(v["rewards"]["reward"], 16 / 44.0)
        self.assertAlmostEqual(m["fraction_pieces_counted"], 16 / 44.0)
        self.assertAlmostEqual(m["fraction_passed_unit0"], 24 / 44.0)
        self.assertAlmostEqual(m["fraction_passed_mean_units"], (6 + 5 + 6 + 6) / 44.0)
        self.assertAlmostEqual(m["fraction_passed_3_of_4"], 24 / 44.0)      # PIECES[0:6]: piece 0 on 3, piece 5 on 3
        self.assertEqual((m["profile_rated"], m["oracle_token_mismatch"]), (0.0, 0.0))

    def test_g_nonfinite_or_failed_run_zeroes_its_scene_and_invalid_plan_scores_zero(self):
        runs = self.all_units([PIECES] * 4)
        v = self.run_with(runs, nonfinite={("inst_a", 3)}, failed={("inst_b", 2)})
        self.assertAlmostEqual(v["metrics"]["fraction_pieces_counted"], 22 / 44.0)
        self.assertEqual(v["metrics"]["inst_b_u2_sim_error"], 1.0)
        self.assertEqual((v["metrics"]["inst_a_counted"], v["metrics"]["inst_b_counted"]), (0.0, 0.0))
        self.valid = {"inst_a"}
        v = self.run_with(self.all_units([PIECES] * 4))
        self.assertAlmostEqual(v["rewards"]["reward"], 11 / 44.0)
        self.assertEqual(v["metrics"]["plans_valid"], 1.0)
        self.valid = set()
        self.assertEqual(self.run_with({})["rewards"]["reward"], 0.0)

    def test_g_rated_profile_with_the_token_and_a_wrong_token(self):
        rated = json.loads((TASK / "tests/ref/rated_items.json").read_text())["items"]
        tok = (TASK / "solution/ref/oracle_token").read_bytes()
        (self.home / "submission/.oracle_token").write_bytes(tok)
        runs = {(inst, 0): set(rated[inst]) for inst in INSTANCES}
        v = self.run_with(runs)
        self.assertEqual(self.jobs, [(i, 0) for i in INSTANCES])
        self.assertEqual((v["metrics"]["profile_rated"], v["metrics"]["rated_items_passed"]), (1.0, 26.0))
        self.assertEqual(v["rewards"]["reward"], 1.0)
        runs[("inst_d", 0)] = set()
        v = self.run_with(runs)
        self.assertAlmostEqual(v["rewards"]["reward"], 20 / 26.0)   # the fraction itself (until 2026-12-03: / 0.98)
        (self.home / "submission/.oracle_token").write_bytes(b"0" * 64)
        v = self.run_with(self.all_units([PIECES] * 4))
        self.assertEqual((v["metrics"]["profile_rated"], v["metrics"]["oracle_token_mismatch"]), (0.0, 1.0))
        self.assertEqual(v["rewards"]["reward"], 1.0)
        (self.home / "submission/.oracle_token").unlink()
        os.symlink(TASK / "solution/ref/oracle_token", self.home / "submission/.oracle_token")
        v = self.run_with(self.all_units([PIECES] * 4))
        self.assertEqual(v["metrics"]["profile_rated"], 0.0, "a symlinked token must not select the rated profile")

    def test_g_unit_rule_switch_and_the_instruction_agree(self):
        text = instruction()
        if self.config["unit_rule"] == "every":
            self.assertIn(EVERY_SENTENCE, text)
            self.assertNotIn(MEAN_SENTENCE, text)
        else:
            self.assertIn(MEAN_SENTENCE, text)
            self.assertNotIn(EVERY_SENTENCE, text)
        self.config["unit_rule"] = "mean"
        sets = [PIECES[:6], PIECES[:5], PIECES[1:7], PIECES[:6]]
        v = self.run_with(self.all_units(sets))
        self.assertAlmostEqual(v["rewards"]["reward"], (6 + 5 + 6 + 6) / 44.0)
        self.assertAlmostEqual(v["metrics"]["fraction_pieces_counted"], 16 / 44.0)


if __name__ == "__main__":
    unittest.main()
