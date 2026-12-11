"""tensegrity_cad_design_from_photos: the design-recovery aggregate of tests/grade.py (recovery_from) on made-up
per-part tables.

A Body's recovery is the product of its shape, holes and flat-face scores; a factor is 1 where the design has no
graded feature of that kind and 0 when the item raised; each design counts once (unit "design") or every Body counts
(unit "body"); the floor reads the strut's recovery ("strut") or the least module's ("module_min"). The weights are the
task's: 1 + graded hole steps + graded flat faces of the design. Stdlib only.
"""
import importlib.util
import sys
import unittest
from pathlib import Path

sys.dont_write_bytecode = True

SLUG = "tensegrity_cad_design_from_photos"
GRADE = Path(__file__).resolve().parents[1] / "tasks" / "soft" / SLUG / "tests" / "grade.py"

DESIGNS = [["P01"], ["P02"], ["P03"], ["P04", "P05"], ["P06", "P07"], ["P08", "P09"], ["P10", "P11"], ["P12", "P13"]]
WEIGHT = {"P01": 49, "P02": 50, "P03": 7, "P04": 30, "P05": 30, "P06": 12, "P07": 12, "P08": 8, "P09": 8,
          "P10": 23, "P11": 23, "P12": 2, "P13": 2}
HAS_STEPS = {t: t not in ("P12", "P13") for t in WEIGHT}
HAS_PLANES = {t: True for t in WEIGHT}
END = {"P01": None, "P02": None, "P03": None, "P04": "+z", "P05": "-z", "P06": "+z", "P07": "-z", "P08": "+z",
       "P09": "-z", "P10": "+z", "P11": "-z", "P12": "+z", "P13": "-z"}
AG = {"unit": "design", "floor_scope": "strut", "floor": [0.3, 0.8]}


def _load():
    spec = importlib.util.spec_from_file_location("tensegrity_cad_grade_under_test", GRADE)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _items(shape, holes=None, planes=None, errors=()):
    holes = holes or {}
    planes = planes or {}
    out = {"shape": {"per_part": {t: {"score": shape.get(t, 1.0)} for t in WEIGHT}},
           "holes": {"per_part": {t: {"score": (holes.get(t, 1.0) if HAS_STEPS[t] else None)} for t in WEIGHT}},
           "planes": {"per_part": {t: {"score": planes.get(t, 1.0)} for t in WEIGHT}}}
    for k in errors:
        out[k] = {"per_part": {}, "error": "RuntimeError: made up"}
    return out


class RecoveryAggregate(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.g = _load()

    def run_(self, items, **ag):
        a = dict(AG, **ag)
        return self.g.recovery_from(DESIGNS, WEIGHT, HAS_STEPS, HAS_PLANES, END, items, a)

    def test_reference_is_one(self):
        r = self.run_(_items({}))
        self.assertEqual(r["R"], 1.0)
        self.assertEqual(r["phi"], 1.0)
        self.assertEqual(set(r["modules"].values()), {1.0})

    def test_weights_total(self):
        self.assertEqual(sum(WEIGHT[ts[0]] for ts in DESIGNS), 181)
        self.assertEqual(sum(WEIGHT.values()), 256)

    def test_product_per_part(self):
        r = self.run_(_items({"P03": 0.5}, holes={"P03": 0.5}, planes={"P03": 0.5}))
        self.assertAlmostEqual(r["q"]["P03"], 0.125, places=12)
        self.assertAlmostEqual(r["R"], (181 - 7 * 0.875) / 181.0, places=12)

    def test_halves_worthless(self):
        r = self.run_(_items({"P01": 0.0, "P02": 0.0}))
        self.assertAlmostEqual(r["R"], 82.0 / 181.0, places=12)
        rb = self.run_(_items({"P01": 0.0, "P02": 0.0}), unit="body")
        self.assertAlmostEqual(rb["R"], 157.0 / 256.0, places=12)

    def test_design_counts_once(self):
        # one Body of a two-Body design perfect, its twin missing: the design's recovery is the mean
        r = self.run_(_items({"P05": 0.0}))
        self.assertAlmostEqual(r["designs"]["P04"], 0.5, places=12)
        self.assertAlmostEqual(r["R"], (181 - 15) / 181.0, places=12)
        rb = self.run_(_items({"P05": 0.0}), unit="body")
        self.assertAlmostEqual(rb["R"], (256 - 30) / 256.0, places=12)

    def test_no_graded_steps_takes_one_and_item_error_takes_zero(self):
        r = self.run_(_items({}))
        self.assertEqual(r["factors"]["P12"]["holes"], 1.0)
        r = self.run_(_items({}, errors=("holes",)))
        self.assertEqual(r["factors"]["P12"]["holes"], 0.0)
        self.assertEqual(r["R"], 0.0)

    def test_floor_strut_and_module_min(self):
        items = _items({"P02": 0.0})
        r = self.run_(items)
        self.assertAlmostEqual(r["phi"], min(1.0, (131.0 / 181.0 - 0.3) / 0.5), places=12)
        m = self.run_(items, floor_scope="module_min")
        middle = (49 + 7) / 106.0
        self.assertAlmostEqual(m["modules"]["middle"], middle, places=12)
        self.assertAlmostEqual(m["phi"], (middle - 0.3) / 0.5, places=12)
        self.assertEqual(m["R"], r["R"])

    def test_bad_switch_values_raise(self):
        with self.assertRaises(ValueError):
            self.run_(_items({}), unit="part")
        with self.assertRaises(ValueError):
            self.run_(_items({}), floor_scope="weakest")


if __name__ == "__main__":
    unittest.main()
