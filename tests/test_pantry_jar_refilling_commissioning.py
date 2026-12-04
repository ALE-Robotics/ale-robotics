"""pantry_jar_refilling: the commissioning service, what the agent holds, each unit's cameras, and the end rule.

Since version 2 the agent has no simulator of the counter. Its sandbox runs a commissioning service
(environment/commission_service/) under another account: the grader's own simulator (byte copies) on three
development units that are not scored units, on development refill lists that are not scored episodes, for a stated
window of bench time, answering the public observation only: no ground truth, no credit, no word on how a list went.
The agent's home holds the equipment sheets, the benches' measured jar values, the service's client and a runner.
Each unit's cameras stand off their nominal poses and their calibration on file is off their true poses, from two
keys of their own (tests/review/unit_cams.py); an episode ends when the controller says done. The render bundle is a
task asset (docs/task-assets.md): listed in environment/assets.sha256, not in git, read where the image puts it.

Standard library only (the host-side suite has no numpy): the task's files are read as text and syntax trees; the
two maintainer tools that draw the values are imported for their hash rules only (they import nothing else).
"""

import ast
import hashlib
import importlib.util
import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TASK = ROOT / "tasks/arm/pantry_jar_refilling"
SERVICE = TASK / "environment/commission_service"
PAYLOAD = TASK / "environment/setup/payload"
HIDDEN = TASK / "tests/hidden"
BENCH = json.loads((SERVICE / "bench.json").read_text())
INSTRUCTION = (TASK / "instruction.md").read_text()
SHEETS = (PAYLOAD / "task_card.md").read_text()
SIMULATOR = ("jar_sim.py", "jar_render.py", "jar_look.json", "jar_env.py")
BUNDLE = ("render/ibl.ktx", "render/room.json", "render/room.npz")
RENDER_DIR = "/opt/task-assets/payload/render"


def constants(path, names):
    """Module-level literal constants of a Python file."""
    out = {}
    for node in ast.parse(path.read_text()).body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id in names:
                    try:
                        out[target.id] = ast.literal_eval(node.value)
                    except ValueError:
                        pass
    return out


def flat(text):
    return " ".join(text.split())


def tool(name):
    spec = importlib.util.spec_from_file_location("pantry_" + name, TASK / "tests/review" / (name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def episode_seed_fn():
    src = (SERVICE / "commissiond.py").read_text()
    fn = [n for n in ast.parse(src).body if isinstance(n, ast.FunctionDef) and n.name == "episode_seed"]
    assert len(fn) == 1
    ns = {"hashlib": hashlib}
    exec(compile(ast.Module(body=fn, type_ignores=[]), "episode_seed", "exec"), ns)
    return ns["episode_seed"]


class CommissioningService(unittest.TestCase):
    def test_runs_the_graders_simulator(self):
        for name in SIMULATOR:
            grader = (TASK / "tests" / name).read_bytes()
            self.assertEqual((SERVICE / name).read_bytes(), grader, "commission_service/%s differs from tests/" % name)
            self.assertEqual((TASK / "solution/oracle" / name).read_bytes(), grader, "solution/oracle/%s differs" % name)
        self.assertEqual((TASK / "solution/oracle/episode.py").read_bytes(), (TASK / "tests/episode.py").read_bytes())
        files = sorted(p.relative_to(SERVICE).as_posix() for p in SERVICE.rglob("*")
                       if p.is_file() and "__pycache__" not in p.parts)
        self.assertEqual(files, ["bench.json", "commissiond.py", "jar_env.py", "jar_look.json", "jar_render.py",
                                 "jar_sim.py", "start.sh"],
                         "the service's folder holds the daemon, its launcher, the simulator and the units; never "
                         "the credit")

    def test_the_frozen_list_holds_the_renderer(self):
        src = (TASK / "tests/review/select_set.py").read_text()
        frozen = src[src.index("ORACLE_MODULES = ("):src.index("PER_UNIT")]
        for name in ("jar_render.py", "jar_look.json", "tests/jar_render.py", "tests/jar_look.json", "tests/jar_grade.py",
                     "tests/units.json"):
            self.assertIn('"{}"'.format(name), frozen)

    def test_development_units_are_the_records_and_not_scored_units(self):
        dev = BENCH["units"]
        scored = json.loads((TASK / "tests/units.json").read_text())["units"]
        self.assertEqual(sorted(dev), ["d0", "d1", "d2"])
        self.assertEqual(sorted(scored), ["u0", "u1", "u2", "u3", "u4", "u5"])
        D = tool("dev_units")
        rec = json.loads((HIDDEN / "dev_units.json").read_text())
        c = D.constants()
        units = D.draw_units(rec["key"], rec["round"], c)
        self.assertEqual({u: units[u]["jars"] for u in units}, {u: dev[u]["jars"] for u in dev},
                         "bench.json's jars are the record's draw")
        self.assertEqual(rec["rounds"][-1]["status"], "passed")
        self.assertEqual(rec["rounds"][-1]["round"], rec["round"])
        self.assertFalse(D.too_close(units, scored, c))
        ranges = c["UNIT_RANGES"]
        jars = [j for u in sorted(dev) for j in dev[u]["jars"]]
        for p in ("jar_h", "mass", "mu", "tau"):
            lo, hi = ranges[p]
            self.assertTrue(all(lo <= j[p] <= hi for j in jars), p)
            strata = sorted(min(8, int(9 * (j[p] - lo) / (hi - lo))) for j in jars)
            self.assertEqual(strata, list(range(9)), "%s: the nine jars cover the nine strata" % p)
        self.assertEqual(set(j["lid_r"] for j in jars), set(c["LID_RADII"]))
        self.assertEqual(set(j["turns"] for j in jars), set(c["TURNS"]))
        for u in dev.values():
            self.assertEqual(len(set(j["lid_r"] for j in u["jars"])), 3)
            self.assertEqual(sorted(j["kind"] for j in u["jars"]), sorted(c["KIND_NAMES"]))
        told = json.loads((PAYLOAD / "bench_units.json").read_text())
        self.assertEqual(told["units"], {u: {"jars": dev[u]["jars"]} for u in dev},
                         "the agent is told the benches' jars and nothing else")

    def test_each_units_cameras_are_the_records_and_within_the_bounds(self):
        U = tool("unit_cams")
        c = U.constants()
        rec = json.loads((HIDDEN / "unit_cams.json").read_text())
        d = rec["draws"][-1]
        self.assertEqual(d["status"], "written")
        self.assertNotEqual(d["key_calib"], d["key_offset"])
        self.assertEqual(c["CALIB"], {"wrist": (0.0, 0.0), "fixed": (5.0, 0.5)})
        self.assertEqual(c["OFFSET"], {"wrist": (4.0, 1.5), "fixed": (20.0, 2.0)})
        scored = json.loads((TASK / "tests/units.json").read_text())["units"]
        self.assertEqual(d["calib_bounds_mm_deg"], {"wrist": [0.0, 0.0], "fixed": [5.0, 0.5]})
        pairs = []
        for uid, props in list(scored.items()) + list(BENCH["units"].items()):
            self.assertEqual(sorted(props), ["calib", "jars", "offset"], uid)
            for what, bound in (("calib", c["CALIB"]), ("offset", c["OFFSET"])):
                self.assertEqual(props[what], U.values(d["key_calib"] if what == "calib" else d["key_offset"],
                                                       what, uid, c), "%s.%s is not the record's" % (uid, what))
                self.assertEqual(sorted(props[what]), sorted(c["CALIB_CAMS"]))
                for cam, v in props[what].items():
                    mm, deg = bound["wrist" if cam.startswith("wrist") else "fixed"]
                    self.assertEqual(len(v), 6)
                    self.assertTrue(all(abs(x) <= deg for x in v[:3]) and all(abs(x) <= mm for x in v[3:]))
            for cam in c["CALIB_CAMS"]:
                kind = "wrist" if cam.startswith("wrist") else "fixed"
                if kind == "wrist":
                    self.assertEqual(props["calib"][cam], [0.0] * 6, "the hand-eye calibration on file is exact")
                    continue
                for j in range(6):
                    b = 1 if j < 3 else 0
                    pairs.append((props["offset"][cam][j] / c["OFFSET"][kind][b],
                                  props["calib"][cam][j] / c["CALIB"][kind][b]))
        # what a controller can compute (the pose on file against the nominal pose: the offset) is independent of
        # the error: over 9 units x 5 cameras x 6 components the two are uncorrelated (0.25: over three std. errors)
        n = len(pairs)
        mx, my = sum(x for x, _ in pairs) / n, sum(y for _, y in pairs) / n
        cov = sum((x - mx) * (y - my) for x, y in pairs)
        r = cov / (sum((x - mx) ** 2 for x, _ in pairs) * sum((y - my) ** 2 for _, y in pairs)) ** 0.5
        self.assertLess(abs(r), 0.25, "offsets and calibration errors correlate (r = %.3f)" % r)

    def test_development_episodes_are_not_scored_episodes(self):
        seed = episode_seed_fn()
        self.assertEqual(seed("d0", 0), int.from_bytes(hashlib.blake2b(
            b"pantry_jar_refilling commissioning|d0|0", digest_size=8).digest(), "little"))
        self.assertEqual(seed("d1", 17), tool("dev_units").episode_seed("d1", 17))
        self.assertEqual(BENCH["episodes"], 5000)
        src = (SERVICE / "commissiond.py").read_text()
        self.assertIn("not 0 <= number < EPISODES", src)             # the service stages no other list
        self.assertIn("(0 to 4999)", flat(INSTRUCTION))
        dev = set(seed(u, n) for u in BENCH["units"] for n in range(BENCH["episodes"]))
        self.assertEqual(len(dev), BENCH["episodes"] * len(BENCH["units"]))
        graded = set(int(e["seed"]) for e in json.loads((HIDDEN / "episodes.json").read_text())["episodes"])
        selection = json.loads((HIDDEN / "episode_selection.json").read_text())
        candidates = set(int(c["seed"]) for c in selection["candidates"])
        numerics = constants(TASK / "tests/numerics_check.py", ("UNIT_SEED", "SEED"))
        selftest = constants(TASK / "tests/jar_grade.py", ("SELFTEST_SEED",))["SELFTEST_SEED"]
        self.assertEqual(len(graded), 12)
        self.assertFalse(dev & graded, "a development episode is a graded episode")
        self.assertFalse(dev & candidates, "a development episode is a candidate of the hidden set's selection")
        self.assertFalse(dev & {int(numerics["SEED"]), int(numerics["UNIT_SEED"]), int(selftest)})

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
                                    "time", "numpy", "jar_env", "jar_sim"})
        used = {node.attr for node in ast.walk(tree) if isinstance(node, ast.Attribute)}
        # what the service touches of a bench: reset, step, the observation and its perturbed copy, the cameras'
        # request, the step count and the fault flag; never the world, its draw, the threads or the credit
        for forbidden in ("truth", "score", "seated", "engaged", "opened", "seat_peak", "episode", "w",
                          "qpos", "qvel", "piece_in_jar", "credit", "finished", "lid_pos", "jar_pos", "turn"):
            self.assertNotIn(forbidden, used, "the commissioning service reads %s" % forbidden)
        for word in ("import episode", "episode.py\")", "TORQUE_WINDOW", "FALLEN", "PENALTY"):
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
        # dual mode (experiment, branch exp/dual-mode-scoring): the status file also says whether the service has
        # closed at the graded start (commissioning_closed, rule O13)
        self.assertEqual(keys, {"id", "result", "error", "detail", "obs", "unit", "episode", "steps_left", "done",
                                "ended", "closed", "window_steps", "steps_used", "resets", "reset_steps",
                                "max_benches", "benches_open", "units", "episodes", "l", "r", "cams",
                                "commissioning_closed"})

    def test_the_observation_carries_no_truth(self):
        tree = ast.parse((TASK / "tests/jar_env.py").read_text())
        cls = [n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "JarEnv"][0]
        for name in ("observation", "perturbed_observation", "step", "reset", "arm_obs", "camera_pose"):
            fn = [n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name == name][0]
            called = {n.func.attr for n in ast.walk(fn) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)}
            self.assertNotIn("truth", called, "JarEnv.%s calls truth()" % name)
        src = (TASK / "tests/jar_grade.py").read_text()
        self.assertIn('    if truth:\n        w["truth"] = env.truth()', src, "truth only in a token run")

    def test_window_and_end_rules_are_the_stated_ones(self):
        ep = constants(TASK / "tests/episode.py", ("EPISODE_STEPS", "HOLD"))
        self.assertEqual((BENCH["episode_steps"], BENCH["hold"]), (ep["EPISODE_STEPS"], ep["HOLD"]))
        self.assertEqual((ep["EPISODE_STEPS"], ep["HOLD"]), (12000, 20))
        self.assertEqual((BENCH["window_steps"], BENCH["reset_steps"], BENCH["max_benches"], BENCH["silence_s"]),
                         (48000, 300, 2, 120))
        text = flat(INSTRUCTION)
        for words in ("48,000 control steps in all", "80 minutes of bench time at 10 Hz", "Staging a bench costs 300 steps",
                      "Two connections", "a third is answered `busy`", "silent for 120 s is closed",
                      "`commissioning_window_used`", "units `d0`, `d1` and `d2`", "none of them a scored unit",
                      "no credit, and no word on how a list went", "The service does not say whether a jar is done",
                      "**At grading** the service is not there",
                      "your action carrying `\"done\": true`", "commanded open and still for 20 steps",
                      "Nothing tells your controller whether a jar is done"):
            self.assertIn(words, text)
        for gone in ("20 consecutive steps in which", "at least 12 cm from every jar", "open at least 70 mm"):
            self.assertNotIn(gone, text)
            self.assertNotIn(gone, flat(SHEETS))
        runner = (PAYLOAD / "commission/run_bench.py").read_text()
        grader = json.loads((TASK / "tests/grader_config.json").read_text())
        self.assertIn("READY_TIMEOUT, STEP_TIMEOUT, MAX_LINE = 120.0, %.1f, 1 << 22" % grader["step_timeout_s"], runner)
        self.assertIn("PROBE_RATE, IMAGE_COST, BUDGET_PER_EPISODE = %s, %s, %.1f / 12" % (
            grader["probe_rate"], grader["image_cost_s"], grader["grader_budget_s"]), runner)
        src = (TASK / "tests/episode.py").read_text()
        self.assertNotIn("def finished", src, "no end gated on the counter's state")
        self.assertIn('action.get("done") is True', src)

    def test_image_closes_the_service_to_the_agent(self):
        docker = (TASK / "environment/Dockerfile").read_text()
        self.assertIn("--shell /usr/sbin/nologin jarbench", docker)
        self.assertIn("COPY commission_service /opt/jarbench-commission", docker)
        self.assertIn("chmod -R u+rwX,go-rwx /opt/jarbench-commission", docker)
        self.assertIn("chown -R root:jarbench /opt/task-assets && chmod -R u=rwX,g=rX,o= /opt/task-assets", docker)
        for probe in ("! runuser -u user -- ls /opt/jarbench-commission",
                      "! runuser -u user -- cat /opt/jarbench-commission/bench.json",
                      "! runuser -u user -- cat /opt/jarbench-commission/jar_sim.py",
                      "! runuser -u user -- ls /opt/task-assets",
                      "! runuser -u user -- cat /opt/task-assets/payload/render/room.json",
                      '[ -z "$(find /opt/task-assets -perm /007)" ]',
                      '[ -z "$(find /opt/jarbench-commission ! -user jarbench)" ]',
                      '[ -z "$(find /opt/jarbench-commission -perm /077)" ]'):
            self.assertIn(probe, docker)
        self.assertNotIn("runuser -u user -- env -i PATH=/opt/venv/bin:/usr/bin:/bin HOME=/tmp LANG=C.UTF-8 "
                         "MESA_SHADER_CACHE_DISABLE=true", docker, "the agent's account no longer reads the bundle")
        setup = (TASK / "environment/setup/setup.sh").read_text()
        self.assertIn("runuser -u jarbench -- /usr/bin/env -i PATH=/usr/bin:/bin /bin/bash /opt/jarbench-commission/start.sh",
                      setup)
        self.assertNotIn("cp -a", setup)
        start = (SERVICE / "start.sh").read_text()
        self.assertIn("/opt/venv/bin/python3 -B -s /opt/jarbench-commission/commissiond.py", start)
        self.assertNotIn("commission", (TASK / "tests/test.sh").read_text())


class Assets(unittest.TestCase):
    def test_the_bundle_is_listed_and_fetched(self):
        listed = [line.split("  ", 1)[1] for line in (TASK / "environment/assets.sha256").read_text().splitlines()
                  if line and not line.startswith("#")]
        self.assertEqual(sorted(listed), sorted(BUNDLE))
        docker = (TASK / "environment/Dockerfile").read_text()
        self.assertIn("fetch_assets.py /opt/task-assets/assets.sha256 /opt/task-assets/payload", docker)
        self.assertIn("ENV JAR_RENDER_DIR=" + RENDER_DIR, docker)
        self.assertIn("mesa-vulkan-drivers libvulkan1", docker)
        self.assertIn('RENDER_DIR = os.environ.get("JAR_RENDER_DIR", "{}")'.format(RENDER_DIR),
                      (TASK / "tests/jar_render.py").read_text())
        self.assertEqual(docker.strip().splitlines()[-1], "WORKDIR /")

    def test_the_bundle_is_not_staged_into_the_agent_home(self):
        setup = (TASK / "environment/setup/setup.sh").read_text()
        self.assertNotIn("/opt/task-assets", setup)
        self.assertFalse((PAYLOAD / "render").exists())

    def test_the_look_parses_and_draws_no_shadow(self):
        look = json.loads((TASK / "tests/jar_look.json").read_text())
        for key in ("exposure_scale", "ibl", "lamps", "headlight", "room", "model_materials", "filament_numeric",
                    "filament_text", "render"):
            self.assertIn(key, look)
        self.assertFalse(look["render"]["shadows"])
        self.assertFalse(any(lamp.get("shadow") for lamp in look["lamps"]))
        for part in ("jar", "label", "lid", "tray", "piece_box", "piece_capsule"):
            self.assertNotIn("gain", look["model_materials"][part], "the task's own parts keep the model's colours")
            self.assertNotIn("srgb", look["model_materials"][part], "the task's own parts keep the model's colours")


class AgentSide(unittest.TestCase):
    def test_agent_has_no_simulator(self):
        files = sorted(p.relative_to(PAYLOAD).as_posix() for p in PAYLOAD.rglob("*")
                       if p.is_file() and "__pycache__" not in p.parts)
        # dual mode (experiment, branch exp/dual-mode-scoring): the graded episode's client and runner as well
        self.assertEqual(files, ["NOTICE.md", "bench_units.json", "commission/__init__.py", "commission/client.py",
                                 "commission/run_bench.py", "graded/client.py", "graded/run_graded.py",
                                 "helpers/wire_skeleton.py", "session_time.sh", "task_card.md"])
        for rel in files:
            text = (PAYLOAD / rel).read_text().replace("bench_units.json", "")
            for word in ("import mujoco", "MjSpec", "MjModel", "mj_step", "JarEnv", "jar_sim", "jar_env", "episode.py",
                         "jar_render", "solref", "solimp", "frictionloss", "units.json", "practice", "bench.json",
                         "draw_episode", "draw_unit", "calib\"", "offset\""):
                self.assertNotIn(word, text, "%s holds %s" % (rel, word))

    def test_instruction_names_only_what_the_agent_has(self):
        for name in ("task_card.md", "bench_units.json", "commission/client.py", "commission/run_bench.py",
                     "helpers/wire_skeleton.py", "session_time.sh"):
            self.assertIn(name, INSTRUCTION)
            self.assertTrue((PAYLOAD / name).is_file(), name)
        for gone in ("jar_sim.py", "jar_env.py", "episode.py", "units.json", "practice", "jar_render.py",
                     "jar_look.json", "The grader runs this exact file"):
            self.assertNotIn(gone, INSTRUCTION.replace("bench_units.json", ""))
            self.assertNotIn(gone, SHEETS.replace("bench_units.json", ""))
        for text in (INSTRUCTION, SHEETS):
            self.assertNotIn("[MEASURED", text, "a figure the build had to measure is still a placeholder")

    def test_session_time_is_the_engines_limit(self):
        """The instruction's session limit, the script's and the engine's agent timeout are one number; the stamp the
        script reads is written by setup.sh into a folder that is root's (the agent's account reads it and can
        neither change nor replace it)."""
        toml = (TASK / "task.toml").read_text()
        agent = toml[toml.index("[agent]"):]
        timeout = int(re.search(r"^timeout_sec\s*=\s*(\d+)", agent, re.M).group(1))
        script = (PAYLOAD / "session_time.sh").read_text()
        limit = int(re.search(r"^LIMIT_MIN=(\d+)$", script, re.M).group(1))
        self.assertEqual(limit * 60, timeout)
        self.assertEqual(re.search(r"^STAMP=(\S+)$", script, re.M).group(1), "/run/session/start")
        setup = (TASK / "environment/setup/setup.sh").read_text()
        for line in ("install -d -o root -g root -m 755 /run/session", "date -u +%s > /run/session/start",
                     "chown root:root /run/session/start && chmod 0444 /run/session/start"):
            self.assertIn(line, setup)
        self.assertNotIn("HOME_DIR/.session", setup, "a stamp in the agent's home could be replaced by the agent")
        instruction = flat(INSTRUCTION)
        self.assertIn("bash /home/user/session_time.sh", instruction)
        self.assertIn("2 hours", instruction)
        self.assertIn("Three other counts in this task are not your session's time", instruction)

    def test_sheets_state_the_series_ranges_and_the_cameras(self):
        c = constants(TASK / "tests/jar_sim.py", ("UNIT_RANGES", "CALIB", "OFFSET", "WRENCH_BIAS", "WRENCH_NOISE"))
        self.assertEqual(c["WRENCH_BIAS"], (1.0, 0.05))
        sheets, instruction = flat(SHEETS), flat(INSTRUCTION)
        for words in ("0.20-0.80 N m", "0.25-0.90 kg", "0.4-0.8", "0.10-0.14 m"):
            self.assertIn(words, sheets)
        for text in (sheets, instruction):
            for words in ("up to 5 mm", "0.5 deg", "up to 4 mm", "up to 20 mm", "1.5 deg", "2 deg", "exact",
                          "nominal pose", "calibration on file", "zero offset", "1 N", "0.05 N m", "frame of `ee_quat`"):
                self.assertIn(words, text)
        for words in ("Start posture", "400 s^-2", "200 s^-2", "200 N m/rad", "grip_site", "ft_frame",
                      "robots/panda/robot.xml", "grippers/panda_gripper.xml", "centre of mass is on its axis at 40 %"):
            self.assertIn(words, sheets)

    def test_sheets_state_the_trays_size(self):
        """The tray's inner and outer sizes and its rim's height in the sheets are the simulator's (each rim wall is
        a box 4 mm in half-width standing on the inner edge)."""
        sim = TASK / "tests/jar_sim.py"
        c = constants(sim, {"TRAY_HALF", "TRAY_RIM"})
        hx, hy = c["TRAY_HALF"]
        self.assertIn("(0.004, hy + 0.008, hx + 0.004, 0)", sim.read_text())
        inner = (round(2000 * hx), round(2000 * hy))
        outer = (inner[0] + 16, inner[1] + 16)
        text = flat(SHEETS)
        self.assertIn("inner size %d x %d mm" % inner, text)
        rim = round(1000 * c["TRAY_RIM"])
        self.assertIn("rim %d mm tall and 8 mm wide (outer size %d x %d mm)" % (rim, outer[0], outer[1]), text)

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
                          "spend the window", "spend your window", "tip:", "hint", "step 1",
                          "tune", "calibrate your", "solvepnp", "pnp",
                          "tells the error", "can be seen and felt", "where `ee_pos` says", "the kinematics give",
                          "felt in `wrench`"):
                self.assertFalse(re.search(r"(?<![a-z])%s(?![a-z])" % re.escape(words), low),
                                 "%s says %r" % (name, words))


class Records(unittest.TestCase):
    def test_the_graders_episode_line_names_no_seed(self):
        """The grader's log is published with a run's records: an episode's line names its index and its unit."""
        src = (TASK / "tests/jar_grade.py").read_text()
        lines = [line for line in src.splitlines() if 'log("episode ' in line]
        self.assertEqual(len(lines), 1)
        self.assertIn('log("episode {} ({}): credit={:.4f} steps={} {} {}".format(n, uid, rec["credit"], rec["steps"], '
                      'rec["reason"],', lines[0])
        tail = src[src.index("def episode_end(rec):"):src.index("def parts(records):")]
        self.assertNotIn("seed", tail)


if __name__ == "__main__":
    unittest.main()
