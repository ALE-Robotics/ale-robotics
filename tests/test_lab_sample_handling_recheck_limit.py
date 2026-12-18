"""lab_sample_handling: the maintainers' in-process tools cut an episode at the grader's step limit.

tests/review/unit_fit.py (the units' recheck) and tests/review/mutants.py (the reference's mutants) run the
privileged reference in process: it steps the simulated world itself and never passes `Episode.step`, the one place
that ends a graded episode after EPISODE_STEPS control steps. Both tools therefore put the limit on the world
(`limit_steps`). This test holds that: the limit on a stand-in world, and, read from the syntax tree, that each
tool's `_episode` sets it with the episode's own constant before the reference runs.

Standard library only (the host-side suite has no numpy): the tools are loaded, their simulator imports are not.
"""

import ast
import importlib.util
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TASK = ROOT / "tasks/arm/lab_sample_handling"
TOOLS = ("unit_fit.py", "mutants.py")


def load(name):
    saved_flag = sys.dont_write_bytecode
    sys.dont_write_bytecode = True  # (no __pycache__ in the task folder; each tool also sets the flag itself)
    try:
        spec = importlib.util.spec_from_file_location("lab_review_" + name[:-3], TASK / "tests/review" / name)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod
    finally:
        sys.dont_write_bytecode = saved_flag


class World:
    """lab_sim.World's two stepping methods: each counts one control step."""

    def __init__(self):
        self.t = 0

    def step(self, dp, dr, grip):
        self.t += 1

    def joint_step(self, q, grip):
        self.t += 1

    def home_joints(self, steps):
        for _ in range(steps):
            self.joint_step(None, 0.0)


def reference(p, need):
    while p.t < need:
        try:
            p.step(None, None, 0.0)
            p.home_joints(3)
        except Exception:  # noqa: BLE001 - a handler of the reference must not take the limit for a failed move
            pass
    return {"status": "ok"}


class RecheckLimit(unittest.TestCase):
    def test_the_world_stops_at_the_limit(self):
        for name in TOOLS:
            tool = load(name)
            for need, want in ((100, ("ok", 100)), (20000, ("ok", 20000)), (20001, ("step limit", 20000)),
                               (25000, ("step limit", 20000))):
                p = World()
                tool.limit_steps(p, 20000)
                try:
                    status = reference(p, need)["status"]
                except tool.StepLimit:
                    status = "step limit"
                self.assertEqual((status, p.t), want, name)
            self.assertFalse(issubclass(tool.StepLimit, Exception), name)

    def test_each_tool_sets_the_episodes_own_limit_before_the_reference_runs(self):
        steps = {}
        for node in ast.parse((TASK / "tests/episode.py").read_text()).body:
            if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", None) == "EPISODE_STEPS":
                steps["n"] = ast.literal_eval(node.value)
        self.assertEqual(steps.get("n"), 20000)
        for name in TOOLS:
            tree = ast.parse((TASK / "tests/review" / name).read_text())
            fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "_episode")
            calls = [n for n in ast.walk(fn) if isinstance(n, ast.Call)]
            limit = [n for n in calls if getattr(n.func, "id", None) == "limit_steps"]
            run = [n for n in calls if getattr(n.func, "attr", None) == "run_worklist"]
            self.assertEqual(len(limit), 1, name)
            self.assertEqual(len(run), 1, name)
            self.assertEqual(ast.unparse(limit[0]), "limit_steps(env.p, EP.EPISODE_STEPS)", name)
            self.assertLess(limit[0].lineno, run[0].lineno, name)
            handlers = [h for n in ast.walk(fn) if isinstance(n, ast.Try) for h in n.handlers]
            self.assertTrue(any(getattr(h.type, "id", None) == "StepLimit" for h in handlers), name)


if __name__ == "__main__":
    unittest.main()
