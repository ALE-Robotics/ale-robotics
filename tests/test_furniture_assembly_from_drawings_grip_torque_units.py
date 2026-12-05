"""furniture_assembly_from_drawings: the one-hand hold's torque limit is one number, in N m, in the cell's code, in
describe.json and in the cell manual, and the cell reads the hold's torque in N m.

The cell reads a hold's torque from the grip weld's three rotation rows of efc_force. MuJoCo writes a weld's
orientation error as the vector part of a quaternion, so the norm of those rows is twice the torque the weld transmits
(torquescale 1); physics.py divides it by WELD_ROT_ROWS. The limit times WELD_ROT_ROWS is the number the undivided norm
was compared with when the task's published rows were measured (5.0): changing that product changes where a hold
slips. Both copies of physics.py (the grader's and the practice lab's) must be identical. Stdlib only.
"""
import ast
import json
import unittest
from pathlib import Path

TASK = Path(__file__).resolve().parents[1] / "tasks/humanoid/furniture_assembly_from_drawings"
PHYSICS = TASK / "tests/furniture_cell/physics.py"
LAB_PHYSICS = TASK / "environment/setup/lab/furniture_cell/physics.py"
GIVEN = (TASK / "environment/setup/payload/given/cell", TASK / "tests/setup_payload/given/cell")


def constants(path):
    """Module-level NAME = <number> assignments of a Python file."""
    out = {}
    for node in ast.parse(path.read_text()).body:
        if (isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name)
                and isinstance(node.value, ast.Constant) and isinstance(node.value.value, (int, float))
                and not isinstance(node.value.value, bool)):
            out[node.targets[0].id] = node.value.value
    return out


class GripTorqueUnits(unittest.TestCase):
    def test_physics_copies_identical(self):
        self.assertEqual(PHYSICS.read_bytes(), LAB_PHYSICS.read_bytes())

    def test_reading_is_in_newton_metres(self):
        c = constants(PHYSICS)
        self.assertEqual(c.get("WELD_ROT_ROWS"), 2.0)
        src = PHYSICS.read_text()
        fn = next(n for n in ast.walk(ast.parse(src)) if isinstance(n, ast.FunctionDef) and n.name == "weld_wrench")
        self.assertIn("/ WELD_ROT_ROWS", ast.get_source_segment(src, fn))

    def test_a_hold_slips_where_the_published_rows_were_measured(self):
        c = constants(PHYSICS)
        self.assertEqual(c["GRIP_MAX_TORQUE"] * c["WELD_ROT_ROWS"], 5.0)
        self.assertEqual(c["GRIP_MAX_FORCE"], 30.0)
        self.assertEqual(c["GRIP_SLIP_TICKS"], 5)

    def test_documents_state_the_limits_of_the_code(self):
        c = constants(PHYSICS)
        for folder in GIVEN:
            grip = json.loads((folder / "describe.json").read_text())["grip"]
            self.assertEqual(grip["max_torque_Nm"], c["GRIP_MAX_TORQUE"])
            self.assertEqual(grip["max_force_N"], c["GRIP_MAX_FORCE"])
            manual = " ".join((folder / "cell_manual.md").read_text().split())
            for sentence in ("its torque about the grasp site exceeds **%g N m**" % c["GRIP_MAX_TORQUE"],
                             "the hand's load exceeds **%g N**" % c["GRIP_MAX_FORCE"],
                             "its net load per hand (the weight plus whatever pushes on it, shared by k) exceeds **%g N**"
                             % c["GRIP_MAX_FORCE"]):
                self.assertTrue(sentence in manual, "%s lacks: %s" % (folder.name + "/cell_manual.md", sentence))


if __name__ == "__main__":
    unittest.main()
