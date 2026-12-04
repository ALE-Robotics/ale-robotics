"""grocery_shelf_restocking: the commissioning service, what the agent holds, and what the instruction says about the
session clock, the controller's time budget, the numerics pin and the credit rule.

The agent has no simulator of the cell. Its sandbox runs a commissioning service (environment/commission_service/)
under another account: the grader's own simulator and renderer (byte copies) on development bays that are not scored
bays, on development episodes that are not scored episodes, for a stated window of bench time, answering the public
observation only: no ground truth, no credit, no word on how a restocking went. The agent's home holds the equipment
sheets, the commissioning bays' measured values, the service's client and a runner; none of them holds the simulator.

The world, the environment, the controller and the renderer live in three byte-identical copies: tests/ (the
grader), environment/commission_service/ (the service) and solution/oracle/ (the reference); episode.py (the credit)
in two: tests/ and solution/oracle/.

Standard library only (the host-side suite has no numpy): nothing of the task is imported, and the only code of the
task that runs is the bench runner's Controller class, on a stand-in controller written in shell (RunnerStart).

DUAL MODE (experimental branch): main's program item and one live graded episode in one session and one verify (their
own tests: test_grocery_shelf_restocking_dual_mode.py). Main's tests/verify.py lives on byte for byte as
tests/offline_verify.py (the dual verify.py runs it for the program item): the checks of main's grader read it there
(MAIN_VERIFY). Of the files frozen by the hidden set's selection, the dual mode changed two (DUAL_CHANGED): the
verifier's entry, which lives on as tests/offline_verify.py, and the oracle's entry, main's text with the play of the
graded episode appended. The commissioning service closes when the graded episode starts (its status file gains
`commissioning_closed`), the agent's home gains commission/run_graded.py, and the session is the 4-hour preparation
window and the 3-hour graded window.
"""

import ast
import hashlib
import json
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TASK = ROOT / "tasks/arm/grocery_shelf_restocking"
SERVICE = TASK / "environment/commission_service"
PAYLOAD = TASK / "environment/setup/payload"
BENCH = json.loads((SERVICE / "bench.json").read_text())
BAYS = json.loads((PAYLOAD / "bench_bays.json").read_text())
INSTRUCTION = (TASK / "instruction.md").read_text()
SHEETS = (PAYLOAD / "task_card.md").read_text()
SIMULATOR = ("box_transport_env.py", "shelf_ctl.py", "shelf_env.py", "shelf_sim.py", "shelf_world.py",
             "shelf_render.py", "shelf_scene.py", "shelf_parts.py", "shelf_geom.py", "shelf_tex.py", "shelf_looks.py",
             "shelf_look.json")
# The practice units' seeds of the earlier version (environment/setup/payload/units.json until version 2; public),
# retired with the practice units: no development episode may be one of them.
RETIRED_PRACTICE_SEEDS = {
    "p0": (12368130578885934766, 17376068943298636923, 8968841335678096420, 4745667335722824879, 14777349590116513986,
           12151421830638351320, 9214132205505370799, 6284997098342759472),
    "p1": (2939702061027493921, 2946461393587560318, 16975803724537102949, 17542207069161826205, 10070903238362811218,
           10384438930110853072, 3201793794775564021, 6959349987849858771),
    "p2": (11145646616088697955, 283764299430799996, 1331925877900775124, 15569417632045866573, 2561736480699642486,
           477708596130117358, 10562370763243785068, 15660684427391449703)}
PIN = {"OPENBLAS_CORETYPE": "Haswell", "OPENBLAS_L2_SIZE": "256",
       "NPY_DISABLE_CPU_FEATURES": "X86_V4 AVX512_ICL AVX512_SPR",
       "OPENBLAS_NUM_THREADS": "1", "OMP_NUM_THREADS": "1", "OPENCV_IPP": "avx2"}


#: main's verifier: tests/verify.py on main; in the dual mode it lives on byte for byte as tests/offline_verify.py
MAIN_VERIFY = TASK / "tests/offline_verify.py"
#: the frozen files the dual mode changed: where main's file is now, and where the dual mode's own part of it begins
#: (None: main's file is all of it; the part before the cut is main's file)
DUAL_CHANGED = {"tests/verify.py": ("tests/offline_verify.py", None),
                "solution/solve.sh": ("solution/solve.sh", b"# Dual mode (experiment, never merged into main)")}


def flat(text):
    return " ".join(text.split())


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def toml_int(text, table, key):
    body = text[text.index("[{}]".format(table)):]
    return int(re.search(r"^{}\s*=\s*(\d+)".format(key), body, re.M).group(1))


def constants(path, names):
    out = {}
    for node in ast.parse(path.read_text()).body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id in names:
                    out[target.id] = ast.literal_eval(node.value)
    return out


def dev_record():
    return json.loads((TASK / "tests/hidden/dev_units.json").read_text())


class Copies(unittest.TestCase):
    def test_the_service_and_the_reference_run_the_graders_files(self):
        for name in SIMULATOR:
            grader = sha256(TASK / "tests" / name)
            self.assertEqual(sha256(SERVICE / name), grader, "commission_service/%s differs from tests/" % name)
            self.assertEqual(sha256(TASK / "solution/oracle" / name), grader, "solution/oracle/%s differs" % name)
        self.assertEqual(sha256(TASK / "solution/oracle/episode.py"), sha256(TASK / "tests/episode.py"))
        files = sorted(p.relative_to(SERVICE).as_posix() for p in SERVICE.rglob("*")
                       if p.is_file() and "__pycache__" not in p.parts)
        self.assertEqual(files, sorted(["bench.json", "commissiond.py", "start.sh"] + list(SIMULATOR)),
                         "the service's folder holds the daemon, the simulator and the bays; never the credit")


class SelectionRecord(unittest.TestCase):
    def test_the_frozen_hashes_are_the_files(self):
        rec = json.loads((TASK / "tests/hidden/episode_selection.json").read_text())
        for rel, digest in rec["frozen"].items():
            if rel in DUAL_CHANGED:
                where, cut = DUAL_CHANGED[rel]
                data = (TASK / where).read_bytes()
                if cut is not None:
                    data = data[:data.index(cut)]
                self.assertEqual(hashlib.sha256(data).hexdigest(), digest, rel)
                continue
            self.assertEqual(sha256(TASK / rel), digest, rel)
        self.assertTrue(set(DUAL_CHANGED) <= set(rec["frozen"]))


class CommissioningService(unittest.TestCase):
    def test_development_bays_are_drawn_by_the_rule_and_are_not_scored_bays(self):
        rec = dev_record()
        dev = BENCH["units"]
        scored = json.loads((TASK / "tests/units.json").read_text())["units"]
        self.assertEqual(sorted(dev), ["d0", "d1", "d2"])
        self.assertFalse(set(dev) & set(scored))
        self.assertEqual(dev, rec["units"])
        last = rec["rounds"][-1]
        self.assertEqual((last["status"], last["round"]), ("passed", rec["round"]))
        self.assertEqual(BENCH["draw"]["round"], rec["round"])
        self.assertEqual(BENCH["draw"]["key"], rec["key"])
        for uid, bay in dev.items():
            for sid, s in scored.items():
                self.assertNotEqual(bay, s, "%s is the scored bay %s" % (uid, sid))
            self.assertEqual(sorted(bay), ["depth", "front_x", "pitch", "shelves", "skus", "top_z"])
            self.assertTrue(0.115 <= bay["pitch"] <= 0.13 and 0.24 <= bay["depth"] <= 0.28)
            self.assertTrue(0.26 <= bay["shelves"][0]["board"] <= 0.34)

    def test_development_episodes_are_admitted_and_are_not_scored_episodes(self):
        rec = dev_record()
        seeds = BENCH["seeds"]
        self.assertEqual(sorted(seeds), ["d0", "d1", "d2"])
        self.assertEqual(BENCH["episodes"], 24)
        self.assertEqual(seeds, rec["episodes"])
        runs = rec["rounds"][-1]["runs"]
        for uid, ss in seeds.items():
            self.assertEqual(len(ss), 24)
            admitted = sorted((w for w in runs if w["unit"] == uid and w["credit"] == 1.0),
                              key=lambda w: w["candidate"])
            self.assertEqual([w["seed"] for w in admitted][:24], ss, "%s: not the first 24 admitted" % uid)
        dev = set(int(s) for ss in seeds.values() for s in ss)
        self.assertEqual(len(dev), 72)
        hidden = TASK / "tests/hidden"
        graded = set(int(e["seed"]) for e in json.loads((hidden / "episodes.json").read_text())["episodes"])
        selection = json.loads((hidden / "episode_selection.json").read_text())
        candidates = set(int(c["seed"]) for c in selection["candidates"])
        recheck = json.loads((hidden / "recheck.json").read_text())
        rseeds = set()

        def walk(x):
            if isinstance(x, dict):
                for k, v in x.items():
                    if k in ("seed", "seeds"):
                        for s in (v if isinstance(v, list) else [v]):
                            if isinstance(s, int):
                                rseeds.add(s)
                    walk(v)
            elif isinstance(x, list):
                for v in x:
                    walk(v)
        walk(recheck)
        walk(json.loads((hidden / "selection.json").read_text()))
        numerics = {int(json.loads((TASK / "tests/numerics.json").read_text())["seed"])}
        selftest = {constants(MAIN_VERIFY, ("SELFTEST_SEED",))["SELFTEST_SEED"]}
        retired = set(int(s) for ss in RETIRED_PRACTICE_SEEDS.values() for s in ss)
        self.assertEqual(len(graded), 12)
        self.assertEqual(len(retired), 24)
        self.assertTrue(len(rseeds) >= 240)
        self.assertFalse(dev & graded, "a development episode is a graded episode")
        self.assertFalse(dev & candidates, "a development episode is a candidate of the hidden set's selection")
        self.assertFalse(dev & rseeds, "a development episode is a recheck or selection episode")
        self.assertFalse(dev & (numerics | selftest | retired))

    def test_answers_no_truth_no_credit_no_debrief(self):
        src = (SERVICE / "commissiond.py").read_text()
        tree = ast.parse(src)
        imported = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported |= {a.name for a in node.names}
            elif isinstance(node, ast.ImportFrom):
                imported.add(node.module)
        self.assertEqual(imported, {"fcntl", "json", "math", "os", "resource", "select", "signal", "socket", "sys",
                                    "time", "numpy", "shelf_env"})
        used = {node.attr for node in ast.walk(tree) if isinstance(node, ast.Attribute)}
        for forbidden in ("truth", "score", "meta", "w", "episode", "data", "model", "qpos", "qvel", "bodies",
                          "sku_of", "credit", "lanes", "standing", "in_tote", "bay", "start_pos"):
            self.assertNotIn(forbidden, used, "the commissioning service reads %s" % forbidden)
        for word in ("import episode", "import staging", "staging.keep", "draw_episode", "draw_unit"):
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
                                "max_benches", "benches_open", "units", "episodes", "commissioning_closed"})

    def test_the_observation_carries_no_truth(self):
        tree = ast.parse((TASK / "tests/shelf_env.py").read_text())
        cls = [n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "ShelfEnv"][0]
        for name in ("observation", "perturbed_observation", "step", "reset"):
            fn = [n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name == name][0]
            called = {n.func.attr for n in ast.walk(fn) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)}
            self.assertNotIn("truth", called, "ShelfEnv.%s calls truth()" % name)
        verify = MAIN_VERIFY.read_text()
        self.assertIn('    if truth:\n        w["truth"] = ep.env.truth()', verify)

    def test_window_and_end_rules_are_the_stated_ones(self):
        ep = constants(TASK / "tests/episode.py", ("EPISODE_STEPS",))
        self.assertEqual(BENCH["episode_steps"], ep["EPISODE_STEPS"])
        rec = dev_record()
        win = rec["window"]
        self.assertEqual(BENCH["window_steps"], win["W"])
        self.assertEqual(win["W"] % 9000, 0)
        self.assertGreaterEqual(win["W"], max(win["W1"], win["W2"]))
        self.assertLess(win["W"] - 9000, max(win["W1"], win["W2"]))
        self.assertEqual((BENCH["reset_steps"], BENCH["max_benches"], BENCH["silence_s"]), (300, 2, 120))
        text = flat(INSTRUCTION)
        w = BENCH["window_steps"]
        for words in ("{:,} control steps in all".format(w), "{} minutes of bench time at 10 Hz".format(w // 600),
                      "Staging a bench costs 300 steps", "the scene's 20 settling steps are part of it",
                      "`[0]` runs no step and costs none", "Two connections", "a third is answered `busy`",
                      "silent for 120 s is closed", "`commissioning_window_used`", "units `d0`, `d1` and `d2`",
                      "none of them a scored bay", "no credit, and no word on how a restocking went",
                      "development episode `episode` (0 to 23)", "**At grading** the service is not there",
                      "the commissioning window ({:,} control steps".format(w)):
            self.assertIn(words, text)
        self.assertNotIn("⟦", INSTRUCTION + SHEETS)
        src = (SERVICE / "commissiond.py").read_text()
        self.assertIn("not 0 <= number < EPISODES", src)
        self.assertIn("int(SEEDS[unit][number])", src)
        runner = (PAYLOAD / "commission/run_bench.py").read_text()
        grader = json.loads((TASK / "tests/grader_config.json").read_text())
        self.assertIn("READY_TIMEOUT, STEP_TIMEOUT, MAX_LINE = 120.0, %.1f, 1 << 22" % grader["step_timeout_s"], runner)
        self.assertIn("PROBE_RATE, IMAGE_COST, BUDGET_PER_EPISODE = %s, %s, %.1f / 12" % (
            grader["probe_rate"], grader["image_cost_s"], grader["grader_budget_s"]), runner)

    def test_the_runners_pair_rule_is_the_locks(self):
        """run_bench.py's still() and differ() are the grader's: a pair of motionless replies is not counted, and two
        replies of different lengths do not count as differing (tests/verify.py, the kit's ProbeLock)."""
        tree = ast.parse((PAYLOAD / "commission/run_bench.py").read_text())
        fns = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in ("still", "differ", "valid_action")]
        scope = {"math": __import__("math")}
        exec(compile(ast.Module(body=fns, type_ignores=[]), "run_bench", "exec"), scope)  # noqa: S102
        still, differ, valid = scope["still"], scope["differ"], scope["valid_action"]
        z9 = [0.0] * 6 + [1.0, 0.0, 3]
        self.assertTrue(still([0]) and still(z9))
        self.assertFalse(still([0.0] * 6 + [1.0, 0.01, 0]) or still([0.0] * 10) or still([0.0] * 16))
        self.assertTrue(differ([0.0] * 9, [0.0] * 8 + [0.001]))
        self.assertFalse(differ([0.0] * 9, [0.0] * 10) or differ([0.0] * 9, [0.0] * 8 + [0.00005]))
        self.assertTrue(valid([0]) and valid([0.0] * 8 + [15]) and valid([0.0] * 9 + [4]) and valid([0.0] * 16))
        self.assertFalse(valid([1]) or valid([0.0] * 8 + [16]) or valid([0.0] * 8 + [1.5]) or valid([True] * 9))
        verify = MAIN_VERIFY.read_text()
        self.assertIn("for x in action[:6] + action[7:8]:", verify)

    def test_image_closes_the_service_and_the_render_bundle_to_the_agent(self):
        docker = (TASK / "environment/Dockerfile").read_text()
        self.assertIn("--shell /usr/sbin/nologin shelfbench", docker)
        self.assertIn("COPY commission_service /opt/shelfbench-commission", docker)
        self.assertIn("chmod -R u+rwX,go-rwx /opt/shelfbench-commission", docker)
        self.assertIn("chown -R root:shelfbench /opt/task-assets && chmod -R u=rwX,g=rX,o= /opt/task-assets", docker)
        for probe in ("! runuser -u user -- ls /opt/shelfbench-commission",
                      "! runuser -u user -- cat /opt/shelfbench-commission/bench.json",
                      "! runuser -u user -- cat /opt/shelfbench-commission/shelf_world.py",
                      "! runuser -u user -- ls /opt/task-assets",
                      "! runuser -u user -- cat /opt/task-assets/payload/render/textures.json",
                      '[ -z "$(find /opt/task-assets -perm /007)" ]',
                      '[ -z "$(find /opt/shelfbench-commission ! -user shelfbench)" ]',
                      '[ -z "$(find /opt/shelfbench-commission -perm /077)" ]'):
            self.assertIn(probe, docker)
        self.assertNotIn("runuser -u user -- env -i PATH=/opt/venv/bin:/usr/bin:/bin HOME=/tmp LANG=C.UTF-8 "
                         "MESA_SHADER_CACHE_DISABLE=true", docker)
        instructions = [line.split()[0] for line in docker.splitlines()
                        if re.match(r"^(FROM|RUN|COPY|ADD|ENV|WORKDIR|USER|ENTRYPOINT|CMD)\b", line)]
        self.assertEqual(instructions[-1], "WORKDIR")
        setup = (TASK / "environment/setup/setup.sh").read_text()
        self.assertIn("runuser -u shelfbench --", setup)
        self.assertIn("/usr/bin/env -i", setup)
        self.assertNotIn("cp -a", setup)
        self.assertNotIn("commission", (TASK / "tests/test.sh").read_text())


class RunnerStart(unittest.TestCase):
    """commission/run_bench.py starts the controller before it stages a bench (a controller that does not start costs
    no bench time), a controller that never prints READY is stopped and its temporary home removed, and the runner's
    text and the instruction name the two differences to grading (one episode per controller process here, all 12
    through one process at grading; the real home still there)."""

    def runner_scope(self):
        tree = ast.parse((PAYLOAD / "commission/run_bench.py").read_text())
        keep = [n for n in tree.body if isinstance(n, (ast.Import, ast.Assign, ast.ClassDef))
                or (isinstance(n, ast.ImportFrom) and not n.module.startswith("commission"))]
        scope = {"__name__": "grocery_run_bench"}
        exec(compile(ast.Module(body=keep, type_ignores=[]), "run_bench", "exec"), scope)  # noqa: S102
        return scope

    def test_the_bench_is_staged_after_ready(self):
        src = (PAYLOAD / "commission/run_bench.py").read_text()
        main = src[src.index("def main():"):]
        self.assertLess(main.index("ctl = Controller(a.submission)"), main.index("bench = Bench()"))
        self.assertLess(main.index("bench = Bench()"), main.index("bench.reset(a.unit, a.episode)"))

    @unittest.skipUnless(sys.platform.startswith("linux"), "the runner's launcher installs a Linux socket filter")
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

    def test_the_differences_to_grading_are_stated(self):
        runner = flat(ast.get_docstring(ast.parse((PAYLOAD / "commission/run_bench.py").read_text())))
        for words in ("Two differences to grading remain. (1) Here one controller process runs one episode. The "
                      "grader runs all 12 episodes through one process, with a `reset` between them",
                      "a controller that keeps state from one episode into the next is not tested here",
                      "cannot show a controller that reads a file outside its folder by its full path",
                      "a controller that fails to start costs no bench time, and its process is stopped",
                      "against 750 s an episode on average: the grading budget is 9000 s over the 12 graded episodes"):
            self.assertIn(words, runner)
        self.assertNotIn("One difference to grading remains", runner)
        self.assertNotIn("750 s per episode", runner)
        text = flat(INSTRUCTION)
        for words in ("It runs one episode in one controller process, where the grader runs all 12 episodes through "
                      "one process with a `reset` between them (the last bullet of \"Grading\"), so it does not test "
                      "a controller that carries something from one episode into the next.",
                      "It starts the controller before it stages the bench: a controller that does not start costs no "
                      "bench time.",
                      "Your controller is one process for the whole run"):
            self.assertIn(words, text)
        self.assertTrue(flat(INSTRUCTION.split("**Grading.**")[1]).rstrip().endswith(
            "Your controller is one process for the whole run, so it may carry what it learns about a unit from one "
            "episode to the next."))
        skeleton = (PAYLOAD / "helpers/wire_skeleton.py").read_text()
        self.assertIn('if kind == "reset":\n                ctrl = controller_factory()', skeleton)


class AgentSide(unittest.TestCase):
    def test_agent_has_no_simulator(self):
        files = sorted(p.relative_to(PAYLOAD).as_posix() for p in PAYLOAD.rglob("*")
                       if p.is_file() and "__pycache__" not in p.parts)
        self.assertEqual(files, ["NOTICE.md", "bench_bays.json", "commission/__init__.py", "commission/client.py",
                                 "commission/run_bench.py", "commission/run_graded.py", "helpers/wire_skeleton.py",
                                 "session_time.sh", "task_card.md"])
        for rel in files:
            text = (PAYLOAD / rel).read_text()
            for word in ("import mujoco", "MjSpec", "MjModel", "mj_step", "ShelfEnv", "shelf_world", "shelf_env",
                         "shelf_sim", "shelf_ctl", "box_transport", "episode.py", "_osc_torque", "condim", "solref",
                         "units.json", "practice", "bench.json", "draw_code_at", "code_decal", "slot_x", "capacity(",
                         "textures.npz"):
                self.assertNotIn(word, text, "%s holds %s" % (rel, word))

    def test_instruction_names_only_what_the_agent_has(self):
        for name in ("task_card.md", "bench_bays.json", "commission/client.py", "commission/run_bench.py",
                     "helpers/wire_skeleton.py", "session_time.sh"):
            self.assertIn(name, INSTRUCTION)
            self.assertTrue((PAYLOAD / name).is_file(), name)
        for gone in ("shelf_env.py", "shelf_world.py", "shelf_render.py", "episode.py", "units.json", "practice",
                     "box_transport_env.py", "The grader runs this exact file", "/opt/task-assets"):
            self.assertNotIn(gone, INSTRUCTION)

    def test_the_bays_told_are_the_benches_and_nothing_more(self):
        self.assertEqual(sorted(BAYS["units"]), sorted(BENCH["units"]))
        for uid, told in BAYS["units"].items():
            bay = BENCH["units"][uid]
            self.assertEqual(sorted(told), ["depth", "lane_spacing", "shelves", "skus", "top"])
            self.assertEqual((told["depth"], told["lane_spacing"], told["top"]), (bay["depth"], bay["pitch"], bay["top_z"]))
            self.assertEqual(told["shelves"], [{"board": s["board"], "headroom": s["headroom"], "skus": s["skus"]}
                                               for s in bay["shelves"]])
            self.assertEqual(sorted(told["skus"]), sorted(bay["skus"]))
            for name, k in bay["skus"].items():
                t = told["skus"][name]
                self.assertEqual(t["mass"], k["mass"])
                if k["kind"] == "box":
                    self.assertEqual(sorted(t), ["class", "depth", "height", "mass", "width"])
                    self.assertAlmostEqual(t["depth"], 2 * k["size"][0], places=4)
                    self.assertAlmostEqual(t["width"], 2 * k["size"][1], places=4)
                    self.assertAlmostEqual(t["height"], 2 * k["size"][2], places=4)
                else:
                    self.assertEqual(sorted(t), ["class", "diameter", "height", "mass"])
                    self.assertAlmostEqual(t["diameter"], 2 * k["size"][0], places=4)
                    self.assertAlmostEqual(t["height"], 2 * k["size"][1], places=4)
        self.assertEqual(sorted(BAYS), ["source", "units", "what"])
        text = json.dumps(BAYS["units"])
        for word in ("rgba", "look", "band", "logo", "cap", "seed", "code", "today", "stock", "episode"):
            self.assertNotIn(word, text)

    def test_session_time_is_the_engines_limit(self):
        script = (PAYLOAD / "session_time.sh").read_text()
        self.assertEqual(int(re.search(r"^LIMIT_MIN=(\d+)", script, re.M).group(1)) * 60,
                         toml_int((TASK / "task.toml").read_text(), "agent", "timeout_sec"))
        self.assertIn("## Session time", INSTRUCTION)
        self.assertIn("bash /home/user/session_time.sh", INSTRUCTION)
        self.assertIn("stopped 7 hours of wall-clock time after it started: the 4-hour preparation window", flat(INSTRUCTION))
        self.assertNotIn("2 hours", INSTRUCTION)
        setup = (TASK / "environment/setup/setup.sh").read_text()
        self.assertIn("install -d -o root -g root -m 755 /run/session", setup)
        self.assertIn("chmod 0444 /run/session/start", setup)
        self.assertIn("STAMP=/run/session/start", script)

    def test_payload_states_equipment_not_a_method(self):
        texts = {"instruction.md": INSTRUCTION}
        for p in sorted(PAYLOAD.rglob("*")):
            if p.is_file() and "__pycache__" not in p.parts and p.name != "wire_skeleton.py":
                texts[p.relative_to(PAYLOAD).as_posix()] = p.read_text()
        for name, text in texts.items():
            low = flat(text).lower()
            for words in ("you should", "we recommend", "recommended", "a good way", "best way", "strategy:",
                          "spend the window", "spend your window", "tip:", "hint", "step 1", "tune",
                          "calibrate your"):
                self.assertFalse(re.search(r"(?<![a-z])%s(?![a-z])" % re.escape(words), low),
                                 "%s says %r" % (name, words))


class Budget(unittest.TestCase):
    def test_the_numbers_in_the_instruction_are_the_graders(self):
        config = json.loads((TASK / "tests/grader_config.json").read_text())
        self.assertIn("budget of {} s of its own time".format(config["grader_budget_s"]), INSTRUCTION)
        self.assertIn("plus {} s for every image".format(config["image_cost_s"]), INSTRUCTION)
        self.assertIn("within {} s".format(config["step_timeout_s"]), INSTRUCTION)
        runner = (PAYLOAD / "commission/run_bench.py").read_text()
        self.assertIn("IMAGE_COST, BUDGET_PER_EPISODE = {}, {}, {}.0 / 12".format(
            config["probe_rate"], config["image_cost_s"], config["grader_budget_s"]), runner)

    def test_the_verifier_timeout_covers_simulation_and_budget(self):
        config = json.loads((TASK / "tests/grader_config.json").read_text())
        timeout = toml_int((TASK / "task.toml").read_text(), "verifier", "timeout_sec")
        images = config["grader_budget_s"] / config["image_cost_s"]
        worst = 12 * 9000 * 0.060 + config["grader_budget_s"] + images * (0.6 - config["image_cost_s"]) + 12 * 40 + 120
        self.assertGreaterEqual(timeout, worst * 1.3)

    def test_the_grader_charges_the_controllers_own_time(self):
        verify = MAIN_VERIFY.read_text()
        self.assertIn("if clock.s > budget:", verify)
        self.assertNotIn("time.monotonic() - t_start > budget", verify)
        self.assertIn("clock.s += image_cost * images_asked(action)", verify)


class Numerics(unittest.TestCase):
    def test_the_pin_is_the_same_in_the_image_the_launcher_and_the_runner(self):
        docker = (TASK / "environment/Dockerfile").read_text()
        launcher = (TASK / "tests/nonet_exec.py").read_text()
        runner = (PAYLOAD / "commission/run_bench.py").read_text()
        for key, value in PIN.items():
            self.assertIn('os.environ.setdefault("{}", "{}")'.format(key, value), docker)
            self.assertIn('"{}": "{}"'.format(key, value), launcher)
            self.assertIn('"{}": "{}"'.format(key, value), runner)
            self.assertIn(key, INSTRUCTION)
        self.assertIn("os.execvpe(cmd[0], cmd, controller_env())", launcher)
        self.assertIn("os.nice(19)", runner)

    def test_the_grader_checks_the_fingerprint_before_grading(self):
        verify = MAIN_VERIFY.read_text()
        main = verify[verify.index("def main():"):]
        self.assertLess(main.index("check_numerics()"), main.index("run_episodes("))
        ref = json.loads((TASK / "tests/numerics.json").read_text())
        self.assertEqual(len(ref["fingerprint"]), 64)
        self.assertNotIn("launcher!=pth", ref["math"].values())

    def test_the_reference_has_no_wall_clock_limit_of_its_own(self):
        wire = (TASK / "solution/oracle/wire_world.py").read_text()
        self.assertNotIn("THINK_S", wire)
        self.assertNotIn("timeout=", wire[wire.index("def act("):])


class Rules(unittest.TestCase):
    def test_whole_run_zeros_and_resources_are_stated(self):
        for needle in ("cannot stop every process your submission left running", "internet socket",
                       "4 CPUs and 12 GB", "at most 5000 files and 200 MiB", "prints `READY` within 120 s"):
            self.assertIn(needle, INSTRUCTION)
        task = (TASK / "task.toml").read_text()
        self.assertEqual(toml_int(task, "environment", "cpus"), 4)
        self.assertEqual(toml_int(task, "environment", "memory_mb"), 12288)

    def test_credit_needs_every_served_lane_and_the_instruction_says_so(self):
        src = (TASK / "tests/episode.py").read_text()
        self.assertIn('complete = bool(lanes) and all(v["correct"] for v in lanes.values())', src)
        self.assertIn("credit = CORRECT + FACE * face + KEEP * kept if (complete and not unstable) else 0.0", src)
        self.assertIn("only when **every** lane in `delivery` is correct", INSTRUCTION)
        c = constants(TASK / "tests/episode.py", ("LANE_TOL", "Z_TOL", "TILT_MAX", "FACE_TOL", "KEEP_TOL"))
        self.assertEqual(c, {"LANE_TOL": 0.03, "Z_TOL": 0.012, "TILT_MAX": 10.0, "FACE_TOL": 0.015, "KEEP_TOL": 0.02})
        text = flat(INSTRUCTION)
        for words in ("within 30 mm of the lane's centre line", "within 12 mm of its resting height",
                      "tilted less than 10 deg", "within 15 mm of the lip's inner face", "within 20 mm of where it started",
                      "inside the tote's inner rectangle", "its centre within 12 mm of its resting height",
                      "it is on the floor when its centre is lower than 0.2 m"):
            self.assertIn(words, text)
        self.assertIn("w.pos(n)[2] < 0.2", src)

    def test_the_cameras_renderer_is_pinned_and_described(self):
        lines = (TASK / "environment/assets.sha256").read_text().splitlines()
        files = [ln.split()[1] for ln in lines if ln and not ln.startswith("#")]
        self.assertEqual(sorted(files), ["render/ibl.ktx", "render/props_bay/room.json", "render/props_bay/room.npz",
                                         "render/props_world/room.json", "render/props_world/room.npz",
                                         "render/textures.json", "render/textures.npz"])
        docker = (TASK / "environment/Dockerfile").read_text()
        self.assertIn("fetch_assets.py /opt/task-assets/assets.sha256", docker)
        self.assertIn("render_check.py", docker)
        self.assertIn("SHELF_RENDER_DIR=/opt/task-assets/payload/render", docker)
        self.assertIn("SHELF_RENDER_DIR=/opt/task-assets/payload/render", (SERVICE / "start.sh").read_text())
        self.assertIn("drawn by a rasteriser on the CPU", flat(INSTRUCTION))
        self.assertIn("Each neighbouring bay is solid", INSTRUCTION)


if __name__ == "__main__":
    unittest.main()
