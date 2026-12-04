"""pipe_spool_push_fit_assembly: the commissioning service, what the agent holds, the end rule, and what the
instruction says about the session clock, the episodes, the pictures and the numerics pin.

Since version 2 the agent has no simulator of the cell. Its sandbox runs a commissioning service
(environment/commission_service/) under another account: the grader's own simulator (byte copies) on three
development units that are not scored units, on development episodes that are not scored episodes, for a stated
window of bench time, answering the public observation only: no ground truth, no credit, no word on how a spool came
out. The agent's home holds the equipment sheets, the benches' measured values, the service's client and a runner.
An episode ends when the controller says done, at the cycle time, or at an unstable simulation; the observation names
a unit by an opaque label. The simulator and what the cameras draw live in three byte-identical copies: tests/ (the
grader), environment/commission_service/ (the service) and solution/oracle/ (the reference).

Standard library only (the host-side suite has no numpy): the task's files are read as text and syntax trees; the
maintainer tool that draws the benches is imported for its hash rules only (it imports nothing else at load time).

DUAL MODE (experimental branch): main's program item and one live graded episode in one session and one verify (their
own tests: test_pipe_spool_push_fit_assembly_dual_mode.py). Main's tests/verify.py lives on byte for byte as
tests/offline_verify.py (the dual verify.py runs it for the program item): the checks of main's grader read it there
(MAIN_VERIFY). Of the files frozen by the hidden set's selection only solution/solve.sh changed (DUAL_CHANGED: main's
reference, then the play of the graded episode appended); the part before the appended block is main's file. The
commissioning service closes when the graded episode starts (its status file gains `commissioning_closed`), the agent's
home gains commission/run_graded.py, and the session is the 3-hour preparation window and the 3-hour graded window.
"""

import ast
import hashlib
import importlib.util
import io
import json
import os
import re
import socket
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TASK = ROOT / "tasks/arm/pipe_spool_push_fit_assembly"
SERVICE = TASK / "environment/commission_service"
PAYLOAD = TASK / "environment/setup/payload"
HIDDEN = TASK / "tests/hidden"
BENCH = json.loads((SERVICE / "bench.json").read_text())
INSTRUCTION = (TASK / "instruction.md").read_text()
SHEETS = (PAYLOAD / "task_card.md").read_text()
SIMULATOR = ("spool_sim.py", "spool_env.py", "spool_render.py", "spool_scene.py", "spool_parts.py", "spool_geom.py",
             "spool_looks.py", "spool_look.json")
PIN = {"OPENBLAS_CORETYPE": "Haswell", "OPENBLAS_L2_SIZE": "256",
       "NPY_DISABLE_CPU_FEATURES": "X86_V4 AVX512_ICL AVX512_SPR",
       "OPENBLAS_NUM_THREADS": "1", "OMP_NUM_THREADS": "1", "OPENCV_IPP": "avx2"}
#: the eight seeds of version 1's practice grader (environment/setup/payload/practice_grader/grade.py, retired)
PRACTICE_SEEDS = [0x9E3779B97F4A7C15, 0xBF58476D1CE4E5B9, 0x94D049BB133111EB, 0x2545F4914F6CDD1D,
                  0xD1B54A32D192ED03, 0x8CB92BA72F3D8DD7, 0xA0761D6478BD642F, 0xE7037ED1A0B428DB]
#: the lock's pairs (tests/test_kit_priority_lock_probe.py PAIRS, the flat ones)
PAIRS = [([0.0, 1.0], [0.0, 1.0], False), ([0.0, 1.0], [0.0, 1.0 + 5e-5], False),
         ([0.0, 1.0], [0.0, 1.0 + 2e-4], True), ([0.0, 1.0], [0.0, 1.0, 2.0], False),
         ([0.0] * 9, [0.0] * 8 + [0.5], True), ([0.0] * 9, [0.0] * 7 + [0.5], False), ([], [], False)]


#: main's verifier: tests/verify.py on main; in the dual mode it lives on byte for byte as tests/offline_verify.py
MAIN_VERIFY = TASK / "tests/offline_verify.py"
#: the frozen files the dual mode changed, and where its own part of each begins (the part before it is main's file)
DUAL_CHANGED = {"solution/solve.sh": b"# Dual mode (experiment, never merged into main)"}


def constants(path, names):
    """Module-level literal constants of a Python file (also from tuple assignments)."""
    out = {}
    for node in ast.parse(path.read_text()).body:
        if not isinstance(node, ast.Assign):
            continue
        for target in node.targets:
            if isinstance(target, ast.Name) and target.id in names:
                try:
                    out[target.id] = ast.literal_eval(node.value)
                except ValueError:
                    pass
            elif isinstance(target, ast.Tuple) and isinstance(node.value, ast.Tuple):
                for t, v in zip(target.elts, node.value.elts):
                    if isinstance(t, ast.Name) and t.id in names:
                        out[t.id] = ast.literal_eval(v)
    return out


def flat(text):
    return " ".join(text.split())


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def toml_int(text, table, key):
    body = text[text.index("[{}]".format(table)):]
    return int(re.search(r"^{}\s*=\s*(\d+)".format(key), body, re.M).group(1))


def tool(name):
    spec = importlib.util.spec_from_file_location("spool_" + name, TASK / "tests/review" / (name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def functions(path, names, scope=None):
    """Top-level functions of a Python file, executed alone in `scope`."""
    tree = ast.parse(path.read_text())
    fns = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in names]
    assert sorted(f.name for f in fns) == sorted(names), (path, names)
    ns = dict(scope or {})
    exec(compile(ast.Module(body=fns, type_ignores=[]), str(path), "exec"), ns)  # noqa: S102 - repository code
    return ns


def world_method(name):
    """A method of spool_sim.World, executed alone with the module's constants (no MuJoCo)."""
    path = TASK / "tests/spool_sim.py"
    tree = ast.parse(path.read_text())
    world = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "World")
    fn = next(n for n in world.body if isinstance(n, ast.FunctionDef) and n.name == name)
    ns = constants(path, {"HOME_TOL", "LOCK_BACK"})
    exec(compile(ast.Module(body=[fn], type_ignores=[]), str(path), "exec"), ns)  # noqa: S102 - repository code
    return ns[name], ns


class CellLock(unittest.TestCase):
    """The sheets say that a home joint locks: its pipe cannot come out, the lock gives a little, and a locked joint
    counts as home wherever its pipe rests. The lock is the slide's lower limit, a soft constraint, set at most
    LOCK_BACK inside the home window; a locked pipe under a load or at rest can sit short of where it locked (up to
    about 1.4 mm after pulls of 20-26 N, as measured). A locked joint therefore counts as home whatever its depth
    (version 2; on version 1 such a joint could drop out of the window and stop counting)."""

    class Stand:
        def __init__(self, engaged, locked, depth, stop=0.022):
            self.engaged, self.locked, self._depth, self.unit = [engaged], [locked], depth, {"stop": stop}

        def depth(self, k):
            return self._depth

    def test_a_locked_joint_stays_home(self):
        home, ns = world_method("home")
        tol, back = ns["HOME_TOL"], ns["LOCK_BACK"]
        self.assertLess(back, tol)
        stop = 0.022
        lock = stop - back
        joined = ("A", 1)
        # an unlocked joint is read by its depth, as before (this is also when World._joints locks it)
        self.assertFalse(home(self.Stand(joined, False, stop - tol - 1e-4), 0))
        self.assertTrue(home(self.Stand(joined, False, stop - tol + 1e-5), 0))
        # a locked joint drawn back below the window by a load, or crept at rest, is still home
        self.assertTrue(home(self.Stand(joined, lock, stop - tol - 5e-4), 0))
        self.assertTrue(home(self.Stand(joined, lock, stop), 0))
        # a socket with no pipe in it is never home
        self.assertFalse(home(self.Stand(None, False, stop), 0))
        self.assertFalse(home(self.Stand(None, lock, stop), 0))

    def test_the_lock_is_set_on_the_depth_rule(self):
        src = (TASK / "tests/spool_sim.py").read_text()
        self.assertIn("elif self.engaged[k] is not None and self.locked[k] is False and self.home(k):", src,
                      "World._joints locks a joint the first time it is home by its depth (an unlocked joint's "
                      "home is its depth): the dynamics of version 1")


class MadeInTheAir(unittest.TestCase):
    """The made-in-the-air rule holds while a joint is being made: a joint is marked as made on a support when its
    pipe engages, or advances in its socket faster than ADVANCE_V, while a part of its group touches something other
    than a gripper or a spool part. A joint that is home and locked is made, and nothing marks it afterwards, though
    its pipe can still advance toward the stop (the set-down that the instruction asks for can push it): version 2.1.
    World._joints runs here alone on a stand-in cell with no contact list (nothing engages), so only the lock and the
    mark are exercised."""

    STOP = 0.022

    class Cell:
        def __init__(self, depth, locked=False, dirty=False, v=0.0, touching=True):
            self.engaged = [("B", 1), None, None, None]
            self.locked = [locked, False, False, False]
            self.dirty = [dirty, False, False, False]
            self._depth = [depth, 0.0, 0.0, 0.0]
            self.unit = {"stop": MadeInTheAir.STOP}
            self.slide_v = [0, 1, 2, 3]
            self.slide_j = [0, 1, 2, 3]

            class D:
                ncon = 0
            self.d = D()
            self.d.qvel = [v, 0.0, 0.0, 0.0]

            class M:
                jnt_range = {}
            self.m = M()
            self.touch = {"B"} if touching else set()

        def depth(self, k):
            return self._depth[k]

        def _touching(self):
            return set(self.touch)

        def _supported(self):
            return set(self.touch)

        def group_of(self, part):
            return {"B", 0}

        def _disengage(self, k):
            raise AssertionError("nothing comes apart here")

    @classmethod
    def setUpClass(cls):
        path = TASK / "tests/spool_sim.py"
        tree = ast.parse(path.read_text())
        world = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "World")
        fns = [n for n in world.body if isinstance(n, ast.FunctionDef) and n.name in ("_joints", "home", "_lock")]
        ns = constants(path, {"HOME_TOL", "LOCK_BACK", "ADVANCE_V", "OUT_DEPTH"})
        ns.update(np=None, mujoco=None, math=None)
        exec(compile(ast.Module(body=fns, type_ignores=[]), str(path), "exec"), ns)  # noqa: S102 - repository code
        for name in ("_joints", "home", "_lock"):
            setattr(cls.Cell, name, ns[name])
        cls.ns = ns

    def test_a_locked_joint_pushed_while_its_group_touches_the_bench_stays_counted(self):
        stop, v = self.STOP, 5.5e-3
        lock = stop - self.ns["LOCK_BACK"]
        for depth in (stop - 1.5e-3, lock, stop):          # drawn back behind its lock, at its lock, at the stop
            cell = self.Cell(depth, locked=lock, v=v)
            cell._joints()
            self.assertFalse(cell.dirty[0], depth)
            self.assertTrue(cell.home(0), depth)

    def test_a_joint_not_yet_home_that_advances_on_a_support_is_marked(self):
        stop, tol, adv = self.STOP, self.ns["HOME_TOL"], self.ns["ADVANCE_V"]
        cell = self.Cell(stop - tol - 3e-3, v=2 * adv)
        cell._joints()
        self.assertTrue(cell.dirty[0])
        self.assertIs(cell.locked[0], False)
        # the substep that brings it home is part of making it: marked, then locked
        cell = self.Cell(stop - tol + 1e-4, v=2 * adv)
        cell._joints()
        self.assertTrue(cell.dirty[0])
        self.assertIsNot(cell.locked[0], False)
        # not marked in the air, nor below ADVANCE_V
        for kw in ({"touching": False, "v": 2 * adv}, {"touching": True, "v": 0.5 * adv}):
            cell = self.Cell(stop - tol - 3e-3, **kw)
            cell._joints()
            self.assertFalse(cell.dirty[0], kw)

    def test_a_joint_marked_before_home_stays_marked_after_it_locks(self):
        stop, tol, adv = self.STOP, self.ns["HOME_TOL"], self.ns["ADVANCE_V"]
        cell = self.Cell(stop - tol - 3e-3, v=2 * adv)
        cell._joints()
        self.assertTrue(cell.dirty[0])
        cell._depth[0] = stop - 2e-4                         # pushed home in the air
        cell.touch = set()
        cell._joints()
        self.assertIsNot(cell.locked[0], False)
        self.assertTrue(cell.dirty[0])
        cell.touch = {"B"}                                   # then pushed on while it touches: still marked, still home
        cell._joints()
        self.assertTrue(cell.dirty[0])
        self.assertTrue(cell.home(0))


class SupportThroughSpoolParts(unittest.TestCase):
    """A spool part that touches the bench (or anything else that is neither a gripper nor a spool part) is a support
    itself while it does, and so is every spool part joined to it or touching it, directly or through further parts:
    a joint is marked when a part of its group is on a support at its engagement or while its pipe advances faster
    than ADVANCE_V (version 2.2; until then the mark looked at the joined group's own touches only, so a joint could
    be made with the bench taking the push through a loose part). World._touching, _supported, groups, group_of,
    _joints, home, depth and _lock run here alone on a stand-in cell whose contact list holds geom ids: 0 the bench, 1
    an arm link, 2 and 3 a pad of each gripper, 10 pipe A, 11 pipe B, 20 and 21 the elbows. Pipe A is engaged in
    elbow 0 and pushed in at 5 mm/s, held by one pad, elbow 0 by the other. No O-ring is in a list, so nothing engages
    by itself."""

    TABLE, ARM, PAD_L, PAD_R, GA, GB, GE0, GE1 = 0, 1, 2, 3, 10, 11, 20, 21
    STOP = 0.022

    @classmethod
    def setUpClass(cls):
        path = TASK / "tests/spool_sim.py"
        tree = ast.parse(path.read_text())
        world = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "World")
        names = ("_touching", "_supported", "groups", "group_of", "_joints", "home", "depth", "_lock")
        fns = [n for n in world.body if isinstance(n, ast.FunctionDef) and n.name in names]
        assert sorted(f.name for f in fns) == sorted(names)
        ns = constants(path, {"HOME_TOL", "LOCK_BACK", "ADVANCE_V", "OUT_DEPTH"})

        class Np:
            @staticmethod
            def zeros(n):
                return [0.0] * n
        ns.update(np=Np, mujoco=None, math=None)
        exec(compile(ast.Module(body=fns, type_ignores=[]), str(path), "exec"), ns)  # noqa: S102 - repository code
        cls.ns = ns
        outer = cls

        class Cell:
            def __init__(self, contacts, v=0.005, others=(), locked0=False):
                class Contact:
                    geom1 = [a for a, _ in contacts]
                    geom2 = [b for _, b in contacts]

                class D:
                    ncon = len(contacts)
                    contact = Contact()
                self.d = D()
                self.d.qpos = [0.008, 0.0, 0.0, 0.0]
                self.d.qvel = [v, 0.0, 0.0, 0.0]

                class M:
                    jnt_range = {}
                self.m = M()
                self.unit = {"stop": outer.STOP, "f_ins": 15.0}
                self.sockets = [(e, j) for e in (0, 1) for j in (0, 1)]
                self.slide_q = self.slide_v = self.slide_j = [0, 1, 2, 3]
                self.plate_sock, self.pipe_geom = {}, {}
                self.part_of = {outer.GA: "A", outer.GB: "B", outer.GE0: 0, outer.GE1: 1}
                self.hand_geom = {g: g in (outer.PAD_L, outer.PAD_R) for g in (0, 1, 2, 3, 10, 11, 20, 21)}
                self.engaged = [("A", 1), None, None, None]          # pipe A in elbow 0, not home, being pushed in
                self.dirty = [False] * 4
                self.locked = [locked0, False, False, False]
                self.peak_push = [0.0] * 4
                for k, pipe, depth in others:                        # a finished joint elsewhere: home and locked
                    self.engaged[k] = (pipe, 1)
                    self.d.qpos[k] = depth
                    self.locked[k] = float(depth)

            def _disengage(self, k):
                raise AssertionError("nothing comes apart here")

        for name in names:
            setattr(Cell, name, ns[name])
        cls.Cell = Cell
        cls.HANDS = [(cls.GA, cls.PAD_L), (cls.GE0, cls.PAD_R)]

    def marked(self, contacts, **kw):
        cell = self.Cell(self.HANDS + contacts, **kw)
        cell._joints()
        return cell.dirty[0]

    def test_a_part_on_a_loose_part_that_is_on_a_support_is_on_a_support(self):
        t = self
        self.assertTrue(self.marked([(t.GE0, t.GE1), (t.GE1, t.TABLE)]),
                        "the held elbow on an elbow that lies on the bench")
        self.assertTrue(self.marked([(t.GE1, t.GE0), (t.TABLE, t.GE1)]), "the same, the contacts the other way round")
        self.assertTrue(self.marked([(t.GA, t.GB), (t.GB, t.TABLE)]), "pipe A on pipe B, which lies on the bench")
        self.assertTrue(self.marked([(t.GE0, t.GB), (t.GB, t.GE1), (t.GE1, t.TABLE)]), "through two loose parts")
        self.assertTrue(self.marked([(t.GE0, t.GE1), (t.GE1, t.ARM)]),
                        "a loose part against an arm link is a support too")
        # a finished sub-assembly on the bench: pipe B home in elbow 1, elbow 1 on the bench, B touching nothing else
        self.assertTrue(self.marked([(t.GA, t.GB), (t.GE1, t.TABLE)], others=[(2, "B", self.STOP)]),
                        "through a joint of the part that is touched")

    def test_parts_in_the_air_are_no_support(self):
        t = self
        self.assertFalse(self.marked([]))
        self.assertFalse(self.marked([(t.GE0, t.GE1), (t.GE1, t.PAD_L)]),
                         "a loose part held in a hand, clear of all else")
        self.assertFalse(self.marked([(t.GE1, t.TABLE), (t.GB, t.TABLE)]),
                         "loose parts on the bench that nothing touches")

    def test_the_mark_keeps_its_moments(self):
        t = self
        lock = self.STOP - self.ns["LOCK_BACK"]
        stack = [(t.GE0, t.GE1), (t.GE1, t.TABLE)]
        self.assertFalse(self.marked(stack, v=0.5 * self.ns["ADVANCE_V"]),
                         "the mark still needs the joint to engage or its pipe to advance faster than ADVANCE_V")
        self.assertFalse(self.marked(stack, locked0=lock), "a locked joint is never marked")
        self.assertTrue(self.marked(stack))

    def test_the_groups_own_touches_mark_as_before(self):
        t = self
        self.assertTrue(self.marked([(t.GE0, t.TABLE)]))
        self.assertTrue(self.marked([(t.ARM, t.GA)]))

    def test_touching_still_names_only_the_parts_that_touch_a_support_themselves(self):
        """The reference's set-down and the on_bench mutant read World._touching: it is unchanged."""
        t = self
        cell = self.Cell(self.HANDS + [(t.GE0, t.GE1), (t.GE1, t.TABLE)])
        self.assertEqual(cell._touching(), {1})
        self.assertEqual(cell._supported(), {0, 1, "A"})
        self.assertEqual(self.Cell(self.HANDS)._supported(), set())
        sim = (TASK / "tests/spool_sim.py").read_text()
        self.assertIn("self.dirty[k] = bool(self._supported() & self.group_of(p))", sim)
        self.assertIn("touch = self._supported()", sim)
        self.assertIn("lambda: bool(w._touching())", (TASK / "solution/oracle/reference.py").read_text())
        self.assertIn('and "B" in self.w._touching()', (TASK / "tests/review/mutants.py").read_text())


class LockedJointStaysTogether(unittest.TestCase):
    """The sheets say that a home joint cannot come out and that only a pipe that is not home comes out when it is
    drawn back to less than 3.5 mm inside. World._joints lets only a joint that is not locked come apart (version
    2.2; until then a locked pipe drawn back that far, more than 15 mm through its limit, came apart and left the
    socket's lock and raised limit behind, so that a pipe engaged there again would have counted as home at once)."""

    @classmethod
    def setUpClass(cls):
        MadeInTheAir.setUpClass()                     # the stand-in cell with the real _joints, home and _lock

    def cell(self, depth, locked):
        cell = MadeInTheAir.Cell(depth, locked=locked, touching=False)
        cell.apart = []
        cell._disengage = lambda k: cell.apart.append(k)
        return cell

    def test_a_locked_joint_never_comes_apart(self):
        out = MadeInTheAir.ns["OUT_DEPTH"]
        lock = MadeInTheAir.STOP - MadeInTheAir.ns["LOCK_BACK"]
        for depth in (out - 5e-4, 0.0):
            cell = self.cell(depth, lock)
            cell._joints()
            self.assertEqual(cell.apart, [], depth)
            self.assertTrue(cell.home(0), depth)
            self.assertEqual(cell.locked[0], lock)

    def test_a_joint_that_is_not_locked_comes_apart_as_before(self):
        out = MadeInTheAir.ns["OUT_DEPTH"]
        cell = self.cell(out - 5e-4, False)
        cell._joints()
        self.assertEqual(cell.apart, [0])
        cell = self.cell(out + 5e-4, False)
        cell._joints()
        self.assertEqual(cell.apart, [])


class DocumentsSayWhatTheCellDoes(unittest.TestCase):
    """Version 2.1 read the whole instruction and the sheets against the code (tests/README.md, "The documents read
    against the code"); these are the sentences it changed, each beside the code that bears it out."""

    def test_the_lock_and_the_made_in_the_air_rule(self):
        for name, text in (("instruction.md", flat(INSTRUCTION)), ("task_card.md", flat(SHEETS))):
            self.assertNotIn("drawn back any more", text, name)
            for words in ("cannot come out any more", "a locked pipe that is pulled on or loaded can come to rest a "
                          "little short of where it locked", "wherever its pipe rests", "until the joint is home",
                          "Once home, a joint is made: nothing that happens to it afterwards marks it",
                          "as when the spool is set down on the bench", "fewer if the cycle time comes first",
                          "by up to 15 mm in x and y"):
                self.assertIn(words, text, name)
        sim = (TASK / "tests/spool_sim.py").read_text()
        self.assertIn("made = [self.locked[k] is not False for k in range(4)]", sim)
        self.assertIn("moving = [k for k in range(4) if self.engaged[k] is not None and not made[k]", sim)
        self.assertIn("return self.locked[k] is not False or self.depth(k) >= self.unit[\"stop\"] - HOME_TOL", sim)
        self.assertIn("lo = min(self.depth(k), self.unit[\"stop\"] - LOCK_BACK)", sim)
        self.assertIn("for _ in range(min(HOLD, EPISODE_STEPS - self.env.t)):", (TASK / "tests/episode.py").read_text())
        self.assertIn("PLACE_JITTER", sim)
        self.assertIn("return [float(rng.uniform(-j, j)), float(rng.uniform(-j, j))]", sim)

    def test_the_advance_speed_and_the_parts_that_are_supports(self):
        """Version 2.2: the instruction names the advance speed the sheets name (the cell's ADVANCE_V); both say that
        a spool part on a support is a support (SupportThroughSpoolParts); and a locked joint never comes apart
        (LockedJointStaysTogether)."""
        sim = (TASK / "tests/spool_sim.py").read_text()
        self.assertEqual(constants(TASK / "tests/spool_sim.py", {"ADVANCE_V"})["ADVANCE_V"], 0.001)
        self.assertIn("and d.qvel[self.slide_v[k]] > ADVANCE_V]", sim)
        instruction, sheets = flat(INSTRUCTION), flat(SHEETS)
        self.assertIn("while its pipe is pushed further in (faster than 1 mm/s) until the joint is home", instruction)
        self.assertIn("while its pipe advances in the socket (faster than 1 mm/s) until the joint is home", sheets)
        self.assertIn("A spool part that touches the bench, a robot's arm or anything else of that kind is itself a "
                      "support while it does, and so is every spool part joined to it or touching it: at those moments "
                      "no part connected to the joint may touch such a part either.", instruction)
        self.assertIn("A spool part that touches one of these is itself a support for as long as it does, and so is "
                      "every spool part joined to it or touching it, directly or through further spool parts", sheets)
        self.assertIn("if self.engaged[k] is not None and self.locked[k] is False and self.depth(k) < OUT_DEPTH:", sim)
        for text in (instruction, sheets):
            self.assertIn("cannot come out any more", text)
        self.assertIn("A pipe that is not home and is drawn back until its end is less than 3.5 mm inside comes out",
                      sheets)

    def test_which_failures_restart_the_controller(self):
        text = flat(INSTRUCTION)
        self.assertIn("After a crash or a late, oversize or unreadable reply the next episode restarts the controller "
                      "(after 3 restarts the remaining episodes score 0); after a malformed action, a simulator fatal "
                      "error or an unstable simulation the next episode starts with a `reset` to the controller as it "
                      "runs.", text)
        self.assertNotIn("After a failure the next episode restarts the controller", text)
        # the kit restarts a solver only when its own wire failed (`_broken`); the grader's findings (a malformed
        # action, a fatal error, an unstable simulation) are raised outside it and leave it as it is
        kit = (TASK / "tests/robotics_grader/solver.py").read_text()
        self.assertIn("        if self._broken:\n            self._restart()", kit)
        grade = (TASK / "tests/spool_grade.py").read_text()
        self.assertNotIn("_broken", grade)
        self.assertNotIn("_restart", grade)


class CommissioningService(unittest.TestCase):
    def test_runs_the_graders_simulator(self):
        for name in SIMULATOR:
            grader = (TASK / "tests" / name).read_bytes()
            self.assertEqual((SERVICE / name).read_bytes(), grader, "commission_service/%s differs from tests/" % name)
            self.assertEqual((TASK / "solution/oracle" / name).read_bytes(), grader, "solution/oracle/%s differs" % name)
        self.assertEqual((TASK / "solution/oracle/episode.py").read_bytes(), (TASK / "tests/episode.py").read_bytes())
        files = sorted(p.relative_to(SERVICE).as_posix() for p in SERVICE.rglob("*")
                       if p.is_file() and "__pycache__" not in p.parts)
        self.assertEqual(files, ["bench.json", "commissiond.py", "spool_env.py", "spool_geom.py", "spool_look.json",
                                 "spool_looks.py", "spool_parts.py", "spool_render.py", "spool_scene.py",
                                 "spool_sim.py", "start.sh"],
                         "the service's folder holds the daemon, its launcher, the simulator and the units; never "
                         "the credit")

    def test_the_frozen_list_holds_the_world_and_the_renderer(self):
        src = (TASK / "tests/review/select_set.py").read_text()
        frozen = src[src.index("ORACLE_MODULES = ("):src.index("PER_UNIT")]
        for name in SIMULATOR + ("episode.py", "reference.py", "wire_world.py", "tests/spool_grade.py",
                                 "tests/units.json", "tests/episode.py"):
            self.assertIn('"{}"'.format(name), frozen)

    def test_development_units_are_the_records_and_not_scored_units(self):
        dev = BENCH["units"]
        scored = json.loads((TASK / "tests/units.json").read_text())["units"]
        self.assertEqual(sorted(dev), ["d0", "d1", "d2"])
        self.assertFalse(set(dev) & set(scored))
        D = tool("dev_units")
        rec = json.loads((HIDDEN / "dev_units.json").read_text())
        c = D.constants()
        self.assertEqual(D.draw_units(rec["key"], rec["round"], c), dev, "bench.json's units are the record's draw")
        last = rec["rounds"][-1]
        self.assertEqual((last["status"], last["round"]), ("passed", rec["round"]))
        self.assertEqual(last["units"], dev)
        for p, _nd in D.PROPS:
            lo, hi = c["UNIT_RANGES"][p]
            strata = sorted(min(2, int(3 * (dev[u][p] - lo) / (hi - lo))) for u in dev)
            self.assertEqual(strata, [0, 1, 2], "%s: the three benches hold a low, a middle and a high value" % p)
            for s in scored.values():
                self.assertTrue(lo <= s[p] <= hi, p)
        for u in dev.values():
            self.assertNotIn(u, list(scored.values()))
        told = json.loads((PAYLOAD / "bench_units.json").read_text())
        self.assertEqual(told["units"], dev, "the agent is told the benches' measured values and nothing else")
        self.assertEqual(sorted(told), ["source", "units", "what"])

    def test_the_window_is_the_records_rule(self):
        D = tool("dev_units")
        rec = json.loads((HIDDEN / "dev_units.json").read_text())
        last = rec["rounds"][-1]
        ep = constants(TASK / "tests/episode.py", ("EPISODE_STEPS",))["EPISODE_STEPS"]
        w = D.window(last["runs"], ep)
        self.assertEqual(w, last["window"], "the record's window is the rule's on its runs")
        self.assertEqual(BENCH["window_steps"], w["window_steps"])
        self.assertEqual(BENCH["window_steps"] % ep, 0)
        self.assertGreaterEqual(BENCH["window_steps"], D.WHOLE_RUNS * w["run"])
        self.assertGreaterEqual(BENCH["window_steps"] / 2, D.PHASE_TRIES * w["phase"])
        self.assertLess(BENCH["window_steps"] - ep, max(D.WHOLE_RUNS * w["run"], 2 * D.PHASE_TRIES * w["phase"]))

    def test_development_episodes_are_not_scored_episodes(self):
        seed = functions(SERVICE / "commissiond.py", ["episode_seed"], {"hashlib": hashlib})["episode_seed"]
        self.assertEqual(seed("d0", 0), int.from_bytes(hashlib.blake2b(
            b"pipe_spool_push_fit_assembly commissioning|d0|0", digest_size=8).digest(), "little"))
        self.assertEqual(seed("d1", 17), tool("dev_units").episode_seed("d1", 17))
        self.assertEqual(BENCH["episodes"], 5000)
        src = (SERVICE / "commissiond.py").read_text()
        self.assertIn("not 0 <= number < EPISODES", src)             # the service stages no other episode
        self.assertIn("(0 to 4999)", flat(INSTRUCTION))
        dev = set(seed(u, n) for u in BENCH["units"] for n in range(BENCH["episodes"]))
        self.assertEqual(len(dev), BENCH["episodes"] * len(BENCH["units"]))
        graded = set(int(e["seed"]) for e in json.loads((HIDDEN / "episodes.json").read_text())["episodes"])
        selection = json.loads((HIDDEN / "episode_selection.json").read_text())
        candidates = set(int(c["seed"]) for c in selection["candidates"])
        numerics = constants(TASK / "tests/numerics_check.py", ("UNIT_SEED", "SEED"))
        selftest = constants(TASK / "tests/spool_grade.py", ("SELFTEST_SEED",))["SELFTEST_SEED"]
        self.assertEqual(len(graded), 12)
        self.assertGreaterEqual(len({c["draw"] for c in selection["candidates"]}), 5)
        self.assertFalse(dev & graded, "a development episode is a graded episode")
        self.assertFalse(dev & candidates, "a development episode is a candidate of the hidden set's selection")
        self.assertFalse(dev & {int(numerics["SEED"]), int(numerics["UNIT_SEED"]), int(selftest)})
        self.assertFalse(dev & set(PRACTICE_SEEDS), "a development episode is one of the retired practice seeds")

    def test_answers_no_truth_no_credit_no_debrief(self):
        src = (SERVICE / "commissiond.py").read_text()
        tree = ast.parse(src)
        imported = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported |= {a.name for a in node.names}
            elif isinstance(node, ast.ImportFrom):
                imported.add(node.module)
        self.assertEqual(imported, {"fcntl", "hashlib", "json", "os", "resource", "select", "signal", "socket", "sys",
                                    "time", "numpy", "spool_env", "spool_sim"})
        used = {node.attr for node in ast.walk(tree) if isinstance(node, ast.Attribute)}
        # what the service touches of a bench: reset, step, the observation and its perturbed copy, the cameras'
        # renderer (the world handed to spool_sim.render), the step count and the fault flag; never the world's
        # state, its draw, the joints or the credit
        for forbidden in ("truth", "score", "joints", "engaged", "home", "dirty", "locked", "depth", "episode",
                          "qpos", "qvel", "twist", "on_bench", "peak_push", "credit", "finished", "state",
                          "set_state", "unit_id", "hand_clearance", "part_speed", "draw_episode", "draw_unit"):
            self.assertNotIn(forbidden, used, "the commissioning service reads %s" % forbidden)
        w_uses = [node for node in ast.walk(tree) if isinstance(node, ast.Attribute) and node.attr == "w"]
        self.assertEqual(len(w_uses), 1, "the world is used once: handed to the renderer")
        self.assertIn("S.render(self.env.w, cam, self.rng, self.env.renderers)", src)
        for word in ("import episode", "episode.py\")", "JOINT", "SHAPE", "TWIST_TOL"):
            self.assertNotIn(word, src)
        public = None
        for node in tree.body:
            if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "PUBLIC" for t in node.targets):
                public = ast.literal_eval(node.value)
        self.assertEqual(public, ("status", "reset", "step", "look", "probe", "close"))
        keys = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Dict):
                keys |= {k.value for k in node.keys if isinstance(k, ast.Constant) and isinstance(k.value, str)}
        self.assertEqual(keys, {"id", "result", "error", "detail", "obs", "unit", "episode", "steps_left", "done",
                                "ended", "closed", "window_steps", "steps_used", "resets", "reset_steps",
                                "max_benches", "benches_open", "units", "episodes", "cams", "cycle_steps",
                                "cycle_time_passed", "commissioning_closed"})

    def test_every_bench_reply_says_whether_the_cycle_time_passed(self):
        """`reset`, `step`, `look` and `probe` answer with `cycle_time_passed`, as the instruction and the client say."""
        tree = ast.parse((SERVICE / "commissiond.py").read_text())
        bench = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "Bench")
        for name in ("reset", "step", "look", "probe"):
            fn = next(n for n in bench.body if isinstance(n, ast.FunctionDef) and n.name == name)
            replies = [r.value.elts[0] for r in ast.walk(fn) if isinstance(r, ast.Return)
                       and isinstance(r.value, ast.Tuple) and isinstance(r.value.elts[0], ast.Dict)]
            self.assertTrue(replies, "Bench.%s has no reply" % name)
            for reply in replies:
                keys = {k.value for k in reply.keys if isinstance(k, ast.Constant)}
                self.assertIn("cycle_time_passed", keys, "Bench.%s's reply" % name)
        client = flat((PAYLOAD / "commission/client.py").read_text())
        self.assertIn('every `step`, `look` and `probe` reply carries "cycle_time_passed": true', client)

    def test_the_observation_carries_no_truth(self):
        tree = ast.parse((TASK / "tests/spool_env.py").read_text())
        cls = [n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "SpoolEnv"][0]
        for name in ("observation", "perturbed_observation", "step", "reset", "arm_obs", "camera_pose"):
            fn = [n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name == name][0]
            called = {n.func.attr for n in ast.walk(fn) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)}
            self.assertNotIn("truth", called, "SpoolEnv.%s calls truth()" % name)
        src = (TASK / "tests/spool_grade.py").read_text()
        self.assertIn('    if truth:\n        w["truth"] = env.truth()', src, "truth only in a token run")

    def test_the_benches_hold_is_a_graded_episodes(self):
        """The service's hold after "done" (commissiond.hold_action, from the observation and the action) is the
        episode's (episode.still_action, from the world): each arm a joint step to its angles, its gripper at the
        last command, clipped as the arm clips it."""
        hold = functions(SERVICE / "commissiond.py", ["hold_action"])["hold_action"]
        still = functions(TASK / "tests/episode.py", ["still_action"])["still_action"]

        class Q(list):
            def __getitem__(self, idx):
                return [list.__getitem__(self, i) for i in idx] if isinstance(idx, list) else list.__getitem__(self, idx)

        class Arm:
            def __init__(self, jq, grip):
                self.jq, self.grip_cmd = jq, grip

        class World:
            pass
        qpos = Q([0.01 * i for i in range(20)])
        for grip_l, grip_r in ((1.0, -1.0), (0.3, 0.7), (2.0, -3.0)):
            w = World()
            w.d = World()
            w.d.qpos = qpos
            w.arms = {"l": Arm(list(range(0, 7)), max(-1.0, min(1.0, grip_l))),
                      "r": Arm(list(range(9, 16)), max(-1.0, min(1.0, grip_r)))}
            obs = {"l": {"q": qpos[list(range(0, 7))]}, "r": {"q": qpos[list(range(9, 16))]}}
            for shape in (7, 8, 14):
                act = {s: [0.0] * shape for s in ("l", "r")}
                act["l"][7 if shape == 8 else 6] = grip_l
                act["r"][7 if shape == 8 else 6] = grip_r
                self.assertEqual(hold(obs, act), still(w), (shape, grip_l, grip_r))

    def test_window_and_end_rules_are_the_stated_ones(self):
        ep = constants(TASK / "tests/episode.py", ("EPISODE_STEPS", "HOLD"))
        self.assertEqual((BENCH["cycle_steps"], BENCH["hold"]), (ep["EPISODE_STEPS"], ep["HOLD"]))
        self.assertEqual(ep["HOLD"], 20)
        self.assertEqual((BENCH["reset_steps"], BENCH["max_benches"], BENCH["silence_s"]), (300, 2, 120))
        L = ep["EPISODE_STEPS"]
        W = BENCH["window_steps"]
        text = flat(INSTRUCTION)
        for words in ("{:,} control steps in all".format(W), "{} minutes of bench time at 10 Hz".format(W // 600),
                      "Staging a bench costs 300 steps", "Two connections", "a third is answered `busy`",
                      "silent for 120 s is closed", "`commissioning_window_used`", "units `d0`, `d1` and `d2`",
                      "none of them a scored unit", "no credit", "The service does not say how the spool came out",
                      "**At grading** the service is not there", "your action carrying `\"done\": true`",
                      "commanded still, their hands as they are, for 20 steps",
                      "- {} control steps (".format(L), "`\"cycle_time_passed\": true`",
                      "Nothing tells your controller whether a pipe has passed an O-ring or a joint is home",
                      "every `step`, `look` and `probe` reply carries",
                      "the 20 still steps after `\"done\": true` count too",
                      "A `reset` is answered `commissioning_window_used` once fewer than {} steps are left".format(
                          BENCH["reset_steps"] + 1), "a `step` once none is left",
                      "It runs one episode in one controller process",
                      "It starts the controller before it stages the bench"):
            self.assertIn(words, text)
        service = (SERVICE / "commissiond.py").read_text()
        self.assertIn("if self.left() < RESET_STEPS + 1:", service)
        self.assertIn("if self.left() < 1:", service)
        self.assertIn("{:,} control steps".format(W), flat(INSTRUCTION[INSTRUCTION.index("## Session time"):]))
        for gone in ("20 consecutive steps in which", "at least 8 cm from every spool part", "open at least 70 mm",
                     "6000 control steps (10 simulated minutes)" if L != 6000 else "practice grader"):
            self.assertNotIn(gone, text)
            self.assertNotIn(gone, flat(SHEETS))
        self.assertIn("{} control steps".format(L), flat(SHEETS))
        runner = (PAYLOAD / "commission/run_bench.py").read_text()
        grader = json.loads((TASK / "tests/grader_config.json").read_text())
        self.assertIn("READY_TIMEOUT, STEP_TIMEOUT, MAX_LINE = 120.0, %.1f, 1 << 22" % grader["step_timeout_s"], runner)
        self.assertIn("PROBE_RATE, IMAGE_COST, BUDGET_PER_EPISODE = %s, %s, %.1f / 12" % (
            grader["probe_rate"], grader["image_cost_s"], grader["grader_budget_s"]), runner)
        self.assertIn('cycle = int(bench.status()["cycle_steps"])', runner)
        src = (TASK / "tests/episode.py").read_text()
        self.assertNotIn("def finished", src, "no end gated on the cell's state")
        self.assertIn('action.get("done") is True', src)
        skeleton = (PAYLOAD / "helpers/wire_skeleton.py").read_text()
        self.assertIn('if bool(action.get("done", False)):\n                    act["done"] = True', skeleton)

    def test_the_cycle_times_pace_bound(self):
        ep = constants(TASK / "tests/episode.py", ("EPISODE_STEPS",))["EPISODE_STEPS"]
        sel = constants(TASK / "tests/review/select_set.py", ("PACE_BOUND",))
        tw = tool("twins")
        if ep == 6000:
            self.assertNotIn("PACE_BOUND", sel, "no pace bound without the cycle time")
            return
        self.assertEqual(ep, tw.L)
        self.assertEqual(sel["PACE_BOUND"], tw.PACE_BOUND)
        self.assertEqual(tw.PACE_BOUND, int(0.85 * ep - tw.D))
        rec = json.loads((HIDDEN / "episode_selection.json").read_text())
        made = rec["draws"][-1]["draw"]
        for c in rec["candidates"]:
            if c["draw"] == made and c["status"] == "kept":
                self.assertTrue(all(w["steps"] <= tw.PACE_BOUND and w["end"] == "done" for w in c["wire"]), c["unit"])
        probe = (TASK / "tests/review/test_probe_schedule.py").read_text()
        self.assertIn("T_MAX = %d" % ep, probe)

    def test_the_runner_counts_pairs_as_the_lock_does(self):
        ns = functions(PAYLOAD / "commission/run_bench.py", ["flat", "differ"])
        for first, second, expected in PAIRS:
            a, b = {"l": first, "r": [], "cams": 0}, {"l": second, "r": [], "cams": 0}
            self.assertIs(bool(ns["differ"](a, b)), expected, (first, second))

    def test_image_closes_the_service_to_the_agent(self):
        docker = (TASK / "environment/Dockerfile").read_text()
        self.assertIn("--shell /usr/sbin/nologin spoolbench", docker)
        self.assertIn("COPY commission_service /opt/spoolbench-commission", docker)
        self.assertIn("chmod -R u+rwX,go-rwx /opt/spoolbench-commission", docker)
        self.assertIn("chown -R root:spoolbench /opt/task-assets && chmod -R u=rwX,g=rX,o= /opt/task-assets", docker)
        for probe in ("! runuser -u user -- ls /opt/spoolbench-commission",
                      "! runuser -u user -- cat /opt/spoolbench-commission/bench.json",
                      "! runuser -u user -- cat /opt/spoolbench-commission/spool_sim.py",
                      "! runuser -u user -- ls /opt/task-assets",
                      "! runuser -u user -- cat /opt/task-assets/payload/render/room.json",
                      "! runuser -u user -- cat /opt/task-assets/render_check.py",
                      '[ -z "$(find /opt/task-assets -perm /007)" ]',
                      '[ -z "$(find /opt/spoolbench-commission ! -user spoolbench)" ]',
                      '[ -z "$(find /opt/spoolbench-commission -perm /077)" ]'):
            self.assertIn(probe, docker)
        self.assertNotIn("runuser -u user -- env -i PATH=/opt/venv/bin:/usr/bin:/bin HOME=/tmp LANG=C.UTF-8 "
                         "MESA_SHADER_CACHE_DISABLE=true", docker, "the agent's account no longer reads the bundle")
        setup = (TASK / "environment/setup/setup.sh").read_text()
        self.assertIn("runuser -u spoolbench -- /usr/bin/env -i PATH=/usr/bin:/bin /bin/bash "
                      "/opt/spoolbench-commission/start.sh", flat(setup))
        self.assertNotIn("cp -a", setup)
        start = (SERVICE / "start.sh").read_text()
        self.assertIn("/opt/venv/bin/python3 -B -s /opt/spoolbench-commission/commissiond.py", start)
        self.assertNotIn("commission", (TASK / "tests/test.sh").read_text())


class HiddenSet(unittest.TestCase):

    def test_twelve_episodes_one_per_hidden_unit_from_the_latest_draw(self):
        eps = json.loads((HIDDEN / "episodes.json").read_text())["episodes"]
        units = json.loads((TASK / "tests/units.json").read_text())["units"]
        self.assertEqual(len(eps), 12)
        self.assertEqual(sorted(e["unit"] for e in eps), sorted(units))
        self.assertEqual(len({int(e["seed"]) for e in eps}), 12)
        rec = json.loads((HIDDEN / "episode_selection.json").read_text())
        last = rec["draws"][-1]
        self.assertEqual(last["status"], "made")
        self.assertTrue(all(d["status"] == "void" and d.get("void_reason") for d in rec["draws"][:-1]))
        kept = {(c["unit"], int(c["seed"])) for c in rec["candidates"]
                if c["draw"] == last["draw"] and c["status"] == "kept"}
        self.assertTrue({(e["unit"], int(e["seed"])) for e in eps} <= kept)

    def test_the_labels_are_opaque_and_distinct(self):
        eps = json.loads((HIDDEN / "episodes.json").read_text())["episodes"]
        labels = [e["label"] for e in eps]
        self.assertEqual(len(set(labels)), 12)
        units = json.loads((TASK / "tests/units.json").read_text())["units"]
        for lab in labels:
            self.assertRegex(lab, r"^s[0-9a-f]{6}$")
            self.assertNotIn(lab, units)
        verify = MAIN_VERIFY.read_text()
        self.assertIn("labels=labels", verify)

    def test_the_frozen_hashes_are_the_files(self):
        rec = json.loads((HIDDEN / "episode_selection.json").read_text())
        for rel, digest in rec["frozen"].items():
            if rel in DUAL_CHANGED:
                data = (TASK / rel).read_bytes()
                self.assertEqual(hashlib.sha256(data[:data.index(DUAL_CHANGED[rel])]).hexdigest(), digest, rel)
                continue
            self.assertEqual(sha256(TASK / rel), digest, rel)
        self.assertTrue(set(DUAL_CHANGED) <= set(rec["frozen"]))


class Assets(unittest.TestCase):

    def test_the_bundle_is_pinned_and_closed(self):
        pin = (TASK / "environment/assets.sha256").read_text()
        self.assertRegex(pin, r"# revision: [0-9a-f]{40}")
        for name in ("ibl.ktx", "room.json", "room.npz", "textures.npz", "props.npz"):
            self.assertIn("render/" + name, pin)
        docker = (TASK / "environment/Dockerfile").read_text()
        self.assertIn("SPOOL_RENDER_DIR=/opt/task-assets/payload/render", docker)
        self.assertIn("mesa-vulkan-drivers", docker)
        self.assertEqual(docker.strip().splitlines()[-1], "WORKDIR /")
        setup = (TASK / "environment/setup/setup.sh").read_text()
        self.assertNotIn("/opt/task-assets", setup)
        self.assertFalse((PAYLOAD / "render").exists())

    def test_the_look_rules_read_no_hidden_property_but_the_bore(self):
        scene = (TASK / "tests/spool_scene.py").read_text()
        parts = (TASK / "tests/spool_parts.py").read_text()
        for key in ("stop", "f_ins", "torque", "elbow_mass", "pipe_kg_m"):
            self.assertNotIn('unit["{}"]'.format(key), scene, key)
            self.assertNotIn('unit["{}"]'.format(key), parts, key)


class Numerics(unittest.TestCase):

    def test_the_image_pins_what_the_launchers_pass(self):
        docker = (TASK / "environment/Dockerfile").read_text()
        launcher = (TASK / "tests/nonet_exec.py").read_text()
        runner = (PAYLOAD / "commission/run_bench.py").read_text()
        for key, value in PIN.items():
            self.assertIn(key, docker)
            self.assertIn(value, docker)
            self.assertIn(key, launcher)
            self.assertIn('"%s": "%s"' % (key, value), runner)


class AgentSide(unittest.TestCase):
    def test_agent_has_no_simulator(self):
        files = sorted(p.relative_to(PAYLOAD).as_posix() for p in PAYLOAD.rglob("*")
                       if p.is_file() and "__pycache__" not in p.parts)
        self.assertEqual(files, ["NOTICE.md", "bench_units.json", "commission/__init__.py", "commission/client.py",
                                 "commission/run_bench.py", "commission/run_graded.py", "helpers/wire_skeleton.py",
                                 "session_time.sh", "task_card.md"])
        for rel in files:
            text = (PAYLOAD / rel).read_text().replace("bench_units.json", "")
            for word in ("import mujoco", "MjSpec", "MjModel", "mj_step", "SpoolEnv", "spool_sim", "spool_env",
                         "episode.py", "spool_render", "solref", "solimp", "frictionloss", "units.json", "practice",
                         "bench.json", "draw_episode", "draw_unit", "HOME_Q", "x_mast", "wcam", "_joints"):
                self.assertNotIn(word, text, "%s holds %s" % (rel, word))

    def test_instruction_names_only_what_the_agent_has(self):
        for name in ("task_card.md", "bench_units.json", "commission/client.py", "commission/run_bench.py",
                     "helpers/wire_skeleton.py", "session_time.sh"):
            self.assertIn(name, INSTRUCTION)
            self.assertTrue((PAYLOAD / name).is_file(), name)
        for gone in SIMULATOR + ("episode.py", "units.json", "practice", "The grader runs this exact file",
                                 "HOME_Q", "`x_*`", "`wcam`", "MUJOCO_GL=osmesa", "863-1056", "2-hour"):
            self.assertNotIn(gone, INSTRUCTION.replace("bench_units.json", ""))
            self.assertNotIn(gone, SHEETS.replace("bench_units.json", ""))
        for text in (INSTRUCTION, SHEETS):
            self.assertNotIn("[MEASURED", text, "a figure the build had to measure is still a placeholder")
            self.assertNotIn("[END_LINE]", text)

    def test_session_time_is_the_engines_limit(self):
        """The instruction's session limit, the script's and the engine's agent timeout are one number; the stamp the
        script reads is written by setup.sh into a folder that is root's."""
        toml = (TASK / "task.toml").read_text()
        timeout = toml_int(toml, "agent", "timeout_sec")
        script = (PAYLOAD / "session_time.sh").read_text()
        limit = int(re.search(r"^LIMIT_MIN=(\d+)$", script, re.M).group(1))
        self.assertEqual(limit * 60, timeout)
        self.assertIn("the 3-hour preparation window", script)
        self.assertIn("the 6-hour session", script)
        self.assertEqual(re.search(r"^STAMP=(\S+)$", script, re.M).group(1), "/run/session/start")
        setup = (TASK / "environment/setup/setup.sh").read_text()
        for line in ("install -d -o root -g root -m 755 /run/session", "date -u +%s > /run/session/start",
                     "chown root:root /run/session/start && chmod 0444 /run/session/start"):
            self.assertIn(line, setup)
        instruction = flat(INSTRUCTION)
        self.assertIn("## Session time", INSTRUCTION)
        self.assertIn("bash /home/user/session_time.sh", instruction)
        self.assertIn("3 hours", instruction)
        self.assertIn("Three other counts in this task are not your session's time", instruction)

    def test_sheets_state_the_cells_control_and_the_rig(self):
        sim = constants(TASK / "tests/spool_sim.py", ("GRIP_KP", "GRIP_FORCE", "PAD_MU", "PAD_TORSION", "PIPE_MU",
                                                       "ELBOW_MU", "WRENCH_NOISE", "MAX_DPOS", "MAX_DROT", "MAX_DQ"))
        self.assertEqual((sim["GRIP_KP"], sim["GRIP_FORCE"], sim["PAD_MU"], sim["PAD_TORSION"]), (4000.0, 70.0, 1.0, 0.01))
        self.assertEqual((sim["PIPE_MU"], sim["ELBOW_MU"], sim["WRENCH_NOISE"]), (0.4, 0.5, 0.3))
        self.assertEqual((sim["MAX_DPOS"], sim["MAX_DROT"], sim["MAX_DQ"]), (0.03, 0.2, 0.1))
        src = (TASK / "tests/spool_sim.py").read_text()
        self.assertIn("kp, ko = 400.0, 200.0", src)
        self.assertIn("tau = 200.0 * (self.q_goal - d.qpos[self.jq]) - 20.0 * d.qvel[self.jv]", src)
        sheets = flat(SHEETS)
        for words in ("400 s^-2", "200 s^-2", "200 N m/rad", "20 N m s/rad", "4000 N/m", "70 N", "robots/panda/robot.xml",
                      "grippers/panda_gripper.xml", "0, -0.35, 0, -2.30, 0, 1.95, 0.785", "the pipes 0.4; the elbows "
                      "0.5; the bench 0.4", "brass with a dark collar", "the hand's body and its wrist camera block, "
                      "the camera rig", "24 x 26 x 26 mm", "noise of 0.3 N and 0.03 N m", "No depth"):
            self.assertIn(words, sheets)
        self.assertNotIn("light grey", sheets)

    def test_payload_states_equipment_not_a_method(self):
        """What the agent is given says what the equipment is and what its sensors read. It does not say how to do
        the job nor how to spend the commissioning window."""
        texts = {"instruction.md": INSTRUCTION}
        for p in sorted(PAYLOAD.rglob("*")):
            if p.is_file() and "__pycache__" not in p.parts and p.name != "wire_skeleton.py":
                texts[p.relative_to(PAYLOAD).as_posix()] = p.read_text()
        for name, text in texts.items():
            low = flat(text).lower()
            for words in ("you should", "we recommend", "recommended", "a good way", "best way", "strategy",
                          "spend the window", "spend your window", "tip:", "hint", "pull test", "spiral"):
                self.assertFalse(re.search(r"(?<![a-z])%s(?![a-z])" % re.escape(words), low),
                                 "%s says %r" % (name, words))


class WireHelper(unittest.TestCase):
    """helpers/wire_skeleton.py, which the agent may copy into its submission, puts `"done": true` on the wire for any
    true value of the action's "done" (a NumPy comparison returns numpy.bool_, not True). The host suite has no NumPy:
    an object that is true and is not True stands in for it."""

    class Truthy(object):
        def __bool__(self):
            return True

    class Falsy(object):
        def __bool__(self):
            return False

    def reply(self, done):
        spec = importlib.util.spec_from_file_location("spool_wire_skeleton", PAYLOAD / "helpers/wire_skeleton.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)

        class Ctl(object):
            def reset(self):
                pass

            def act(self, obs):
                action = {"l": [0.0] * 6 + [-1.0], "r": [0.0] * 6 + [-1.0], "cams": 0}
                if done is not None:
                    action["done"] = done
                return action

        obs = {s: {"ee_pos": [0.0, 0.0, 0.0]} for s in ("l", "r")}
        lines = [{"type": "reset"}, {"type": "act", "t": 0, "obs": obs}, {"type": "close"}]
        stdin = io.StringIO("".join(json.dumps(m) + "\n" for m in lines))
        stdout = io.StringIO()
        saved = sys.stdin, sys.stdout
        sys.stdin, sys.stdout = stdin, stdout
        try:
            mod.serve(Ctl)
        finally:
            sys.stdin, sys.stdout = saved
        out = stdout.getvalue().splitlines()
        self.assertEqual(out[0], "READY")
        self.assertEqual(json.loads(out[1]), {"ok": True})
        return json.loads(out[2])["action"]

    def test_a_true_value_that_is_not_true_itself_ends_the_episode(self):
        self.assertIs(self.reply(self.Truthy())["done"], True)
        self.assertIs(self.reply(True)["done"], True)

    def test_a_false_or_missing_done_is_left_out(self):
        for done in (None, False, self.Falsy()):
            self.assertNotIn("done", self.reply(done), done)


class RunnerStart(unittest.TestCase):
    """commission/run_bench.py starts the controller before it stages a bench (a controller that does not start costs
    no bench time), and a controller that never prints READY is stopped and its temporary home removed."""

    def runner_scope(self):
        tree = ast.parse((PAYLOAD / "commission/run_bench.py").read_text())
        keep = [n for n in tree.body if isinstance(n, (ast.Import, ast.Assign, ast.ClassDef))
                or (isinstance(n, ast.ImportFrom) and not n.module.startswith("commission"))]
        scope = {"__name__": "spool_run_bench"}
        exec(compile(ast.Module(body=keep, type_ignores=[]), "run_bench", "exec"), scope)  # noqa: S102
        return scope

    def test_the_bench_is_staged_after_ready(self):
        src = (PAYLOAD / "commission/run_bench.py").read_text()
        main = src[src.index("def main():"):]
        self.assertLess(main.index("ctl = Controller(a.submission)"), main.index("bench = Bench()"))
        self.assertLess(main.index("bench = Bench()"), main.index("bench.reset(a.unit, a.episode)"))

    def test_a_controller_that_never_prints_ready_is_stopped(self):
        scope = self.runner_scope()
        scope["READY_TIMEOUT"] = 3.0
        with tempfile.TemporaryDirectory() as work:
            sub, homes, pidfile = Path(work) / "sub", Path(work) / "homes", Path(work) / "pid"
            sub.mkdir()
            homes.mkdir()
            (sub / "run.sh").write_text("echo $$ > {}\nexec sleep 60\n".format(pidfile))
            saved = tempfile.tempdir
            tempfile.tempdir = str(homes)
            try:
                with self.assertRaises(scope["WireError"]):
                    scope["Controller"](str(sub))
            finally:
                tempfile.tempdir = saved
            self.assertEqual(list(homes.iterdir()), [], "the controller's temporary home is left behind")
            pid = int(pidfile.read_text())
            with self.assertRaises(ProcessLookupError, msg="the controller that never printed READY still runs"):
                os.kill(pid, 0)


class ClientBusy(unittest.TestCase):
    """The service answers a connection beyond its two benches with `busy` and closes it at once. The client reports
    `busy` however late its first request comes: a request written after the close fails, and the answer that waits on
    the socket is read before the client says `closed`. A stand-in socket plays the service's side."""

    def test_a_third_connection_reads_busy_at_once_or_late(self):
        spec = importlib.util.spec_from_file_location("spool_client", PAYLOAD / "commission/client.py")
        client = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(client)
        delays = (0.0, 0.3)
        with tempfile.TemporaryDirectory() as work:
            path = os.path.join(work, "s.sock")
            srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            srv.bind(path)
            srv.listen(4)

            def serve():
                for _ in delays:
                    conn, _addr = srv.accept()
                    conn.sendall((json.dumps({"id": None, "error": "busy", "detail": "2 benches are in use"})
                                  + "\n").encode("utf-8"))
                    conn.close()
            server = threading.Thread(target=serve, daemon=True)
            server.start()
            try:
                for delay in delays:
                    bench = client.Bench(path, timeout=5.0)
                    time.sleep(delay)
                    with self.assertRaises(client.BenchError) as raised:
                        bench.status()
                    self.assertEqual(raised.exception.code, "busy", "first request %.1f s after connecting" % delay)
                    bench.sock.close()
                server.join(5.0)
            finally:
                srv.close()


class Records(unittest.TestCase):
    def test_the_graders_episode_line_names_no_seed(self):
        """The grader's log is published with a run's records: an episode's line names its index and its unit."""
        src = (TASK / "tests/spool_grade.py").read_text()
        lines = [line for line in src.splitlines() if 'log("episode ' in line]
        self.assertEqual(len(lines), 1)
        self.assertIn('log("episode {} ({}): credit={:.4f} steps={} {} {}".format(n, uid, rec["credit"], rec["steps"],',
                      lines[0])
        self.assertIn('rec["reason"], episode_end(rec)))', src)
        tail = src[src.index("def episode_end(rec):"):src.index("def parts(records):")]
        self.assertNotIn("seed", tail)


if __name__ == "__main__":
    unittest.main()
