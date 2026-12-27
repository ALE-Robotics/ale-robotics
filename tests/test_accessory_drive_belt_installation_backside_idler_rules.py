"""accessory_drive_belt_installation_backside_idler: the protective stop judges the load between two bodies (the normal forces of all
their contact points summed, over 30 N for 3 ticks running), with the finger pads excepted against everything but the
other arm, and a pair of bodies of the two arms counted once whichever of their geoms MuJoCo lists first; the
refused-module list of instruction.md is netaudit's exact set; the program gets the grader's numerics pin.

The safety watch (`Rules._safety_tick`) is taken from tests/beltcell/rules.py by name and run against a stand-in for
the MuJoCo model and data (contacts with given normal forces). Stdlib only: rules.py imports mujoco and numpy, which the
host venv does not have.
"""
import ast
import re
import types
import unittest
from pathlib import Path

TASK = Path(__file__).resolve().parents[1] / "tasks/arm/accessory_drive_belt_installation_backside_idler"
RULES = TASK / "tests/beltcell/rules.py"
PHYSICS = TASK / "tests/beltcell/physics.py"
NETAUDIT = TASK / "tests/cellkit/netaudit.py"
RUNNER = TASK / "tests/cellkit/runner.py"
TEST_SH = TASK / "tests/test.sh"
INSTRUCTION = TASK / "instruction.md"


def _module_constant(path, name):
    for node in ast.parse(path.read_text()).body:
        if isinstance(node, ast.Assign):
            for t in node.targets:
                if isinstance(t, ast.Name) and t.id == name:
                    return ast.literal_eval(node.value)
                if isinstance(t, ast.Tuple) and name in [e.id for e in t.elts if isinstance(e, ast.Name)]:
                    vals = ast.literal_eval(node.value)
                    return vals[[e.id for e in t.elts].index(name)]
    raise KeyError(name)


def _safety_tick():
    tree = ast.parse(RULES.read_text())
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "Rules")
    fn = next(n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name == "_safety_tick")
    mod = ast.Module(body=[fn], type_ignores=[])
    cls_ids = {k: _module_constant(PHYSICS, k) for k in ("CLS_LINK", "CLS_PAD", "CLS_BELT", "CLS_WORLD")}

    def mj_contact_force(m, d, i, f6):
        f6[0] = d.contact[i].fn

    g = dict(cls_ids, SAFETY=_module_constant(RULES, "SAFETY"),
             np=types.SimpleNamespace(zeros=lambda n: [0.0] * n),
             mujoco=types.SimpleNamespace(mj_contactForce=mj_contact_force))
    exec(compile(mod, str(RULES), "exec"), g)
    return g["_safety_tick"], cls_ids


class _Cell:
    """geoms: name -> (body, class, arm); a tick = a list of (geom a, geom b, normal force)."""

    def __init__(self, cls):
        C = cls
        self.geoms = {"L/link6": ("L/link6", C["CLS_LINK"], 1), "L/hand": ("L/hand", C["CLS_LINK"], 1),
                      "L/pad": ("L/left_finger", C["CLS_PAD"], 1), "R/pad": ("R/left_finger", C["CLS_PAD"], 2),
                      "L/finger": ("L/left_finger", C["CLS_LINK"], 1),
                      "R/link4": ("R/link4", C["CLS_LINK"], 2), "eng/face": ("engine", C["CLS_WORLD"], 0),
                      "C/groove": ("C", C["CLS_WORLD"], 0), "belt/7": ("belt/7", C["CLS_BELT"], 0)}
        names = list(self.geoms)
        bodies = sorted({b for b, _, _ in self.geoms.values()})
        self.gid = {n: i for i, n in enumerate(names)}
        model = types.SimpleNamespace(geom_bodyid=[bodies.index(self.geoms[n][0]) for n in names],
                                      body=lambda i: types.SimpleNamespace(name=bodies[int(i)]))
        self.data = types.SimpleNamespace(ncon=0, contact=[], time=0.0)
        self.rules = types.SimpleNamespace(
            sc=types.SimpleNamespace(model=model, data=self.data, geom_class=[self.geoms[n][1] for n in names],
                                     geom_arm=[self.geoms[n][2] for n in names]),
            _press={}, stopped=False, stop_what=None, events=[])
        self.rules._ev = lambda e: self.rules.events.append(e)

    def tick(self, tick_fn, contacts):
        self.data.contact = [types.SimpleNamespace(geom1=self.gid[a], geom2=self.gid[b], fn=f) for a, b, f in contacts]
        self.data.ncon = len(contacts)
        self.data.time += 0.01
        tick_fn(self.rules)
        return self.rules.stopped


class ProtectiveStop(unittest.TestCase):
    def setUp(self):
        self.tick, self.cls = _safety_tick()

    def run_ticks(self, contacts, n=3):
        cell = _Cell(self.cls)
        out = [cell.tick(self.tick, contacts) for _ in range(n)]
        return out, cell.rules

    def test_two_20N_points_between_the_same_bodies_are_a_40N_press(self):
        out, rules = self.run_ticks([("L/link6", "eng/face", 20.0), ("L/link6", "eng/face", 20.0)])
        self.assertEqual(out, [False, False, True])           # 3 ticks running (30 ms)
        self.assertIn("L/link6:engine:40N", rules.stop_what)

    def test_the_load_is_judged_per_pair_of_bodies(self):
        out, _ = self.run_ticks([("L/link6", "eng/face", 20.0), ("L/link6", "C/groove", 20.0), ("L/hand", "eng/face", 20.0)])
        self.assertEqual(out, [False, False, False])
        out, _ = self.run_ticks([("L/hand", "belt/7", 10.0)] * 3)                   # 30 N is not more than 30 N
        self.assertEqual(out, [False, False, False])
        out, _ = self.run_ticks([("L/hand", "belt/7", 10.0)] * 3 + [("L/hand", "belt/7", 0.5)])
        self.assertEqual(out, [False, False, True])

    def test_a_press_must_last_three_ticks(self):
        cell = _Cell(self.cls)
        press = [("R/link4", "eng/face", 25.0), ("R/link4", "eng/face", 25.0)]
        seq = [cell.tick(self.tick, c) for c in (press, press, [], press, press)]
        self.assertEqual(seq, [False] * 5)

    def test_finger_pads_are_excepted_except_against_the_other_arm(self):
        out, _ = self.run_ticks([("L/pad", "eng/face", 60.0), ("L/pad", "belt/7", 60.0)])
        self.assertEqual(out, [False, False, False])
        out, rules = self.run_ticks([("L/pad", "R/pad", 20.0), ("L/pad", "R/pad", 20.0)])
        self.assertEqual(out, [False, False, True])
        out, _ = self.run_ticks([("R/link4", "L/pad", 31.0)])
        self.assertEqual(out, [False, False, True])

    def test_a_press_between_the_two_arms_is_one_pair_whichever_geom_comes_first(self):
        # a finger body carries a link mesh and box pads; MuJoCo lists the box first in a box-mesh contact, so a
        # finger pressing a link of the other arm gives points with the finger's mesh first and with the other arm's
        # link first: they are one pair of bodies
        out, rules = self.run_ticks([("L/finger", "R/link4", 20.0), ("L/pad", "R/link4", 20.0)])
        self.assertEqual(out, [False, False, True])
        self.assertIn(":40N", rules.stop_what)
        out, _ = self.run_ticks([("L/pad", "R/pad", 16.0), ("R/pad", "L/pad", 16.0)])       # pad on pad, either order
        self.assertEqual(out, [False, False, True])


class Documents(unittest.TestCase):
    def test_the_refused_modules_are_listed_exactly(self):
        mods = _module_constant(NETAUDIT, "NETWORK_MODULES")
        calls = _module_constant(NETAUDIT, "PROCESS_CALLS")
        text = re.sub(r"\s+", " ", INSTRUCTION.read_text())
        listed = text.split("the complete list:", 1)[1].split("(`multiprocessing` and `logging`", 1)[0]
        self.assertEqual(re.findall(r"`([A-Za-z0-9_.]+)`", listed), list(mods))
        named = text.split("no call named", 1)[1].split("as a plain name", 1)[0]
        self.assertEqual(re.findall(r"`([A-Za-z_]+)`", named), list(calls))
        self.assertNotIn(", ...", text)

    def test_the_program_gets_the_graders_numerics_pin(self):
        pin = _module_constant(RUNNER, "NUMERICS_PIN")
        sh = TEST_SH.read_text()
        for k, v in pin.items():
            self.assertRegex(sh, r"%s=(\"%s\"|%s)( |$|\n)" % (k, re.escape(v), re.escape(v)))
            self.assertIn("%s=%s" % (k, v if " " not in v else '"%s"' % v), re.sub(r"`", "", INSTRUCTION.read_text()))
        tree = ast.parse(RUNNER.read_text())
        fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "child_env")
        self.assertIn("env.update(NUMERICS_PIN)", ast.unparse(fn))


class FrozenSet(unittest.TestCase):
    """The fixed hidden set, the givens the grader pins, the reference's token and what the agent may read."""

    def test_the_hidden_seeds_are_the_selection_records_kept_ones(self):
        import json
        sel = json.loads((TASK / "tests/hidden/admission.json").read_text())["draw"]
        seeds = json.loads((TASK / "tests/hidden/seeds.json").read_text())["seeds"]
        sound = [r for r in sel["runs"] if r["start_ok"]]
        self.assertEqual([r["index"] for r in sound[:6]], sel["kept"])
        kept = [r["seed"] for r in sound[:6]]
        self.assertEqual(list(seeds), list(kept))
        self.assertEqual(len(set(seeds)), len(seeds))

    def test_the_payload_copies_and_the_graders_pins_agree(self):
        import hashlib
        import json
        a, b = TASK / "environment/setup/payload", TASK / "tests/setup_payload"
        files_a = sorted(str(p.relative_to(a)) for p in a.rglob("*") if p.is_file())
        files_b = sorted(str(p.relative_to(b)) for p in b.rglob("*") if p.is_file())
        self.assertEqual(files_a, files_b)
        pins = json.loads((TASK / "tests/given_hashes.json").read_text())
        for rel in files_a:
            self.assertEqual((a / rel).read_bytes(), (b / rel).read_bytes(), rel)
            self.assertEqual(pins.get(rel), hashlib.sha256((a / rel).read_bytes()).hexdigest(), rel)

    def test_the_reference_token_matches_the_graders_digest(self):
        import hashlib
        tok = (TASK / "solution/oracle_token").read_text().strip()
        self.assertEqual(len(tok), 64)
        want = (TASK / "tests/hidden/oracle_token.sha256").read_text().strip()
        self.assertEqual(hashlib.sha256(tok.encode()).hexdigest(), want)

    def test_nothing_the_agent_reads_names_a_seed_or_the_token(self):
        import json
        seeds = json.loads((TASK / "tests/hidden/seeds.json").read_text())["seeds"]
        tok = (TASK / "solution/oracle_token").read_text().strip()
        needles = [str(s).encode() for s in seeds] + [tok.encode(), b"oracle_token", b"get_state_privileged"]
        for p in [TASK / "instruction.md"] + sorted((TASK / "environment").rglob("*")):
            if p.is_file():
                self.assertFalse(p.is_symlink())
                data = p.read_bytes()
                private = TASK / "environment/setup/online"
                if (TASK / "tests/offline_verify.py").is_file() and private in p.parents:
                    # Only the root-only station is allowed to implement the private observation.
                    self.assertFalse(private.is_symlink())
                    self.assertIn("chmod -R go-rwx online", (private.parent / "setup.sh").read_text())
                    self.assertTrue(tok.encode() not in data, str(p))
                    if p == private / "episode.json":
                        continue
                    for secret in seeds:
                        self.assertTrue(str(secret).encode() not in data, str(p))
                    if p == private / "graded_service.py" or p == private / "cell/beltcell/server.py":
                        continue
                for n in needles:
                    self.assertTrue(n not in data, str(p))

    def test_the_instruction_states_the_sandbox(self):
        text = re.sub(r"\s+", " ", INSTRUCTION.read_text())
        memory = "12 GiB" if (TASK / "tests/offline_verify.py").is_file() else "12 GB"
        for s in ("4 CPUs", memory, "256 MiB", "4 MiB", "4800 s", "OPENBLAS_L2_SIZE=256"):
            self.assertIn(s, text)


if __name__ == "__main__":
    unittest.main()
