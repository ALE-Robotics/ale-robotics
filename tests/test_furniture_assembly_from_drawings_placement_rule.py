"""furniture_assembly_from_drawings: the instruction's placement bullet states the rule the grader applies.

tests/grader_config.json's `placement_needs_back_panel` (required) decides whether the placement item is paid for the
carcass in place or only for the finished bookcase (the back panel credited too); the instruction prints one of two
sentences. Both copies of the cell's scoring.py must read the key the same way. Stdlib only.
"""
import json
import unittest
from pathlib import Path

TASK = Path(__file__).resolve().parents[1] / "tasks/humanoid/furniture_assembly_from_drawings"
ON = ("* the finished bookcase in its place, 1.5: all six dowel joints and the back panel credited, and the bookcase\n"
      "  standing where the floor plan puts it")
OFF = ("* the bookcase in its place, 1.5: all six dowel joints credited and the carcass standing where the floor plan puts it")


class PlacementRule(unittest.TestCase):
    def test_instruction_matches_config(self):
        cfg = json.loads((TASK / "tests/grader_config.json").read_text())
        self.assertIsInstance(cfg.get("placement_needs_back_panel"), bool)
        text = (TASK / "instruction.md").read_text()
        if cfg["placement_needs_back_panel"]:
            self.assertIn(ON, text)
            self.assertNotIn(OFF, text)
        else:
            self.assertIn(OFF, text)
            self.assertNotIn(ON, text)

    def test_scoring_copies_identical_and_read_the_key(self):
        a = (TASK / "tests/furniture_cell/scoring.py").read_text()
        b = (TASK / "environment/setup/lab/furniture_cell/scoring.py").read_text()
        self.assertEqual(a, b)
        self.assertIn('"placement_needs_back_panel"', a)

    def test_lab_config_does_not_carry_the_key(self):
        lab = json.loads((TASK / "environment/setup/lab/lab_config.json").read_text())
        self.assertNotIn("placement_needs_back_panel", lab)


if __name__ == "__main__":
    unittest.main()
