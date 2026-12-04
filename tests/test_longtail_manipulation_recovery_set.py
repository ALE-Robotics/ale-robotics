"""longtail_manipulation_recovery: the hidden set, its time limits, the sensor seeds and the shared simulator files.

1. The simulator files the grader runs and the agent's copies are byte-identical (kitchen_sim.py with its sensor layer,
   sim_worker.py, wire_rules.py).
2. Every file of the frozen record (tests/hidden/selection.json frozen_files_sha256) has its recorded sha256, and the
   record names exactly the hidden files and rescues that exist.
3. Each job's time limit is the length of the recorded action prefix of its states (hidden and practice), read from
   the .npy header inside each .npz; each job of the hidden set has at least 3 states (A2); the instruction's counts
   and limits are the hidden set's.
4. Sensor seeds are distinct 64-bit integers, one per state, and no hidden one appears in an agent-visible file.

The sensor layer's statistics need numpy and run in the verifier image (tests/review/sensor_layer_checks.py).
Standard library only: the task's files are read as text or as zip members, never imported.
"""
import ast
import hashlib
import json
import re
import unittest
import zipfile
from pathlib import Path

TASK = Path(__file__).resolve().parents[1] / "tasks/arm/longtail_manipulation_recovery"
HIDDEN = TASK / "tests/hidden"
PAYLOAD = TASK / "environment/setup/payload"
STATES = json.loads((HIDDEN / "states.json").read_text())
SELECTION = json.loads((HIDDEN / "selection.json").read_text())
PRACTICE = json.loads((PAYLOAD / "practice_states/index.json").read_text())
INSTRUCTION = (TASK / "instruction.md").read_text()


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def prefix_length(path):
    """Rows of the 'action' array in an .npz, from its .npy header."""
    with zipfile.ZipFile(path) as z:
        with z.open("action.npy") as f:
            head = f.read(10)
            assert head[:6] == b"\x93NUMPY", path
            major = head[6]
            if major == 1:
                n = int.from_bytes(head[8:10], "little")
                header = f.read(n)
            else:
                n = int.from_bytes(head[8:10] + f.read(2), "little")
                header = f.read(n)
    return ast.literal_eval(header.decode("latin1"))["shape"][0]


class SharedFiles(unittest.TestCase):
    def test_copies_are_byte_identical(self):
        for name in ("kitchen_sim.py", "sim_worker.py", "wire_rules.py"):
            self.assertEqual(sha256(TASK / "tests" / name), sha256(PAYLOAD / name), name)


class FrozenRecord(unittest.TestCase):
    def test_frozen_files_have_their_hashes(self):
        frozen = SELECTION["frozen_files_sha256"]
        for name, digest in frozen.items():
            path = TASK / name if name.startswith("solution/") else HIDDEN / name
            self.assertEqual(sha256(path), digest, name)

    def test_record_names_every_hidden_file_and_rescue(self):
        frozen = set(SELECTION["frozen_files_sha256"])
        on_disk = {p.name for p in HIDDEN.iterdir() if p.name != "selection.json"}
        on_disk |= {"solution/rescues/" + p.name for p in (TASK / "solution/rescues").iterdir()}
        self.assertEqual(frozen, on_disk)

    def test_states_are_the_kept_candidates(self):
        kept = sorted(c["hidden_id"] for c in SELECTION["candidates"] if c.get("verdict") == "keep")
        self.assertEqual(kept, sorted(s["id"] for s in STATES["states"]))
        for s in STATES["states"]:
            for k in ("prefix", "qpos", "card"):
                self.assertTrue((HIDDEN / s[k]).is_file(), s[k])
            self.assertTrue((TASK / "solution/rescues" / (s["id"] + ".npz")).is_file(), s["id"])


class TimeLimits(unittest.TestCase):
    def test_hidden_set_format_and_limits(self):
        self.assertEqual(STATES["format"], "longtail_manipulation_recovery hidden set 2")
        budgets = STATES["step_budget"]
        self.assertIsInstance(budgets, dict)
        for s in STATES["states"]:
            self.assertIn(s["task"], budgets)
            self.assertEqual(prefix_length(HIDDEN / s["prefix"]), budgets[s["task"]], s["id"])

    def test_practice_limits_are_their_prefix_lengths(self):
        for s in PRACTICE["states"]:
            path = PAYLOAD / "practice_states" / s["prefix"]
            self.assertEqual(prefix_length(path), s["step_budget"], s["id"])

    def test_every_job_has_three_states(self):
        counts = {}
        for s in STATES["states"]:
            counts[s["task"]] = counts.get(s["task"], 0) + 1
        self.assertGreaterEqual(min(counts.values()), 3, counts)

    def test_instruction_states_the_set(self):
        counts = {}
        for s in STATES["states"]:
            counts[s["task"]] = counts.get(s["task"], 0) + 1
        n = len(STATES["states"])
        self.assertIn("**{} hidden failure states**".format(n), INSTRUCTION)
        self.assertIn("Each of the {} hidden states".format(n), INSTRUCTION)
        for job, k in counts.items():
            self.assertIn("**{}** ({} of the {} states)".format(job, k, n), INSTRUCTION)
            self.assertIn("{}: {} states".format(job, k), INSTRUCTION)
        self.assertNotIn("1500", INSTRUCTION)
        budgets = STATES["step_budget"]
        stated = {}
        for m in re.finditer(r"(\d+)\s+\(([\d.]+)\s+s\)\s+for\s+([A-Za-z]+)(?:\s+and\s+([A-Za-z]+))?", INSTRUCTION):
            for job in filter(None, m.group(3, 4)):
                stated[job] = int(m.group(1))
                self.assertAlmostEqual(float(m.group(2)), int(m.group(1)) / 20.0)
        self.assertEqual(stated, budgets)


class SensorSeeds(unittest.TestCase):
    def test_seeds_are_distinct_64_bit(self):
        seeds = [s["sensor_seed"] for s in STATES["states"]] + [s["sensor_seed"] for s in PRACTICE["states"]]
        for v in seeds:
            self.assertIsInstance(v, int)
            self.assertTrue(0 <= v < 2 ** 64)
        self.assertEqual(len(seeds), len(set(seeds)))

    def test_no_hidden_seed_in_an_agent_visible_file(self):
        hidden = {str(s["sensor_seed"]) for s in STATES["states"]} | {str(s["seed"]) for s in STATES["states"]}
        texts = [INSTRUCTION]
        # Dual mode (experiment, branch exp/dual-mode-scoring): environment/setup/online/ holds the graded episode's
        # state for its service; the setup stage is root-only while the agent works (/opt/ale/setup) and setup.sh
        # leaves that folder root's alone, so it is not agent-visible (tests/test_longtail_manipulation_recovery_dual.py
        # checks the rest of environment/ for the graded state's seeds as well).
        online = TASK / "environment/setup/online"
        for p in (TASK / "environment").rglob("*"):
            if online in p.parents:
                continue
            if p.is_file() and p.suffix in (".py", ".json", ".md", ".txt", ".sh", ".toml", ""):
                try:
                    texts.append(p.read_text())
                except UnicodeDecodeError:
                    continue
        blob = "\n".join(texts)
        for v in hidden:
            self.assertNotIn(v, blob)


if __name__ == "__main__":
    unittest.main()
