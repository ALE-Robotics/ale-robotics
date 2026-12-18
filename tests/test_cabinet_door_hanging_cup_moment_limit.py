"""cabinet_door_hanging: the vacuum cup's moment limit is stated as the cell applies it.

The cell (door_sim.py, byte-identical in tests/, environment/setup/payload/ and solution/oracle/) holds a door through
a MuJoCo weld written with torquescale 1 and compares CUP_MAX_TORQUE with the norm of the weld's three rotation rows
of efc_force (cup_load()). MuJoCo writes a weld's orientation error as the vector part of a quaternion, so the norm of
those rows is twice the moment the weld transmits about its anchor, the cup's face centre: the seal lets go when that
moment stays above CUP_MAX_TORQUE / 2 N m for CUP_OVERLOAD_SUBSTEPS substeps. instruction.md and task_card.md state
that figure, and the task card says what the simulator's constant and its readings are. CUP_MAX_TORQUE is the number
the task's published rows were measured with (15.0): changing it changes where the seal breaks. Stdlib only.
"""
import ast
import unittest
from pathlib import Path

TASK = Path(__file__).resolve().parents[1] / "tasks/arm/cabinet_door_hanging"
SIM = TASK / "tests/door_sim.py"
WELD_ROT_ROWS = 2.0     # the norm of a weld's rotation rows over the moment it transmits, at torquescale 1


def constants(path):
    """Module-level NAME = <number> assignments of a Python file."""
    out = {}
    for node in ast.parse(path.read_text()).body:
        if (isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name)
                and isinstance(node.value, ast.Constant) and isinstance(node.value.value, (int, float))
                and not isinstance(node.value.value, bool)):
            out[node.targets[0].id] = node.value.value
    return out


def joined(path):
    return " ".join(path.read_text().split())


class CupMomentLimit(unittest.TestCase):
    def test_the_cell_compares_the_rotation_rows_with_the_constant(self):
        c = constants(SIM)
        self.assertEqual(c["CUP_MAX_TORQUE"], 15.0)
        self.assertEqual(c["CUP_MAX_FORCE"], 150.0)
        self.assertEqual(round(c["CUP_OVERLOAD_SUBSTEPS"] * c["TIMESTEP"] * 1000), 20)
        src = SIM.read_text()
        self.assertIn("return float(np.linalg.norm(f[:3])), float(np.linalg.norm(f[3:6]))", src)
        self.assertIn("tl > CUP_MAX_TORQUE", src)
        self.assertIn("m.eq_data[e, 10] = 1.0", src)

    def test_the_documents_state_the_limit_the_cell_applies(self):
        c = constants(SIM)
        limit = "%g N m" % (c["CUP_MAX_TORQUE"] / WELD_ROT_ROWS)
        force = "%g N" % c["CUP_MAX_FORCE"]
        ms = round(c["CUP_OVERLOAD_SUBSTEPS"] * c["TIMESTEP"] * 1000)
        docs = {"instruction.md": joined(TASK / "instruction.md"),
                "task_card.md": joined(TASK / "environment/setup/payload/task_card.md")}
        needed = {"instruction.md": ["stays above %s or %s (the moment about the cup's face centre) for %d ms"
                                     % (force, limit, ms)],
                  "task_card.md": ["stays above %s (force) or %s (moment about the cup face's centre) for %d ms"
                                   % (force, limit, ms),
                                   "this limit is the constant `CUP_MAX_TORQUE = %r`" % c["CUP_MAX_TORQUE"],
                                   "(%r there is %s)" % (c["CUP_MAX_TORQUE"], limit)]}
        for name, text in docs.items():
            for sentence in needed[name]:
                self.assertTrue(sentence in text, "%s lacks: %s" % (name, sentence))
            self.assertFalse("15 N m" in text, "%s still says 15 N m" % name)


if __name__ == "__main__":
    unittest.main()
