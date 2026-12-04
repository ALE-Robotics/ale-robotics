"""pantry_jar_refilling, dual mode (experimental branch; never merged into main): the graded episode's service, the
freeze of the program, the commissioning's close at the graded start, and how the verifier uses both, on version 2
(#242: the simulator closed to the agent behind a commissioning service, each unit's cameras as mounted with their
calibration on file, the declared end, the hidden set drawn again).

tests/verify.py runs main's grading of the program (tests/offline_verify.py, main's tests/verify.py byte for byte; its
own checks are in test_pantry_jar_refilling_commissioning.py and test_numerics_pin_names.py) and scores the graded
episode's record, each item as measured. What is tested here, host-side and stdlib only (the service's freeze and
parts, the verifier's record, freeze and scoring functions and the kit import nothing else):
  * the pins: the service runs the grader's simulator (online/cell/, byte copies of tests/'s), its episode is a member
    of version 2's hidden set on its hidden unit as tests/units.json has it, its windows and freeze caps are main's
    numbers, the anchors are review records, the session clock, the agent's client;
  * the commissioning's close (O13): the flag the service writes at the start is the one the commissioning service
    stats, written before the start is persisted, and the commissioning service answers commissioning_closed;
  * the freeze: environment/setup/online/graded_service.py's snapshot_submission on temporary folders (regular files
    and folders only, no link followed, main's caps; its digest is the one the verifier recomputes);
  * the verifier: the record and the program it grades (the frozen copy, the session-end folder only when nothing was
    frozen, nothing for a copy over the caps; a copy that does not match its record is a task error), and each item
    scored as measured;
  * the cell on stand-ins: how a step ends the episode, the declared end, and the record's part metrics, which are
    tests/jar_grade.py's.
"""

import ast
import hashlib
import importlib.util
import json
import os
import re
import tempfile
import unittest
from pathlib import Path

TASK = Path(__file__).resolve().parents[1] / "tasks/arm/pantry_jar_refilling"
ONLINE_DIR = TASK / "environment/setup/online"
SERVICE = json.loads((ONLINE_DIR / "service.json").read_text())
EPISODE = json.loads((ONLINE_DIR / "episode.json").read_text())
ONLINE = json.loads((TASK / "tests/online.json").read_text())
EPISODES = json.loads((TASK / "tests/hidden/episodes.json").read_text())["episodes"]
UNITS = json.loads((TASK / "tests/units.json").read_text())["units"]
CELL = ("episode.py", "jar_env.py", "jar_look.json", "jar_render.py", "jar_sim.py")
COMMISSIOND = TASK / "environment/commission_service/commissiond.py"


def _module(name, path):
    spec = importlib.util.spec_from_file_location(name, str(path))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


GS = _module("pantry_graded_service", ONLINE_DIR / "graded_service.py")
V = _module("pantry_dual_verify", TASK / "tests/verify.py")


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _function(path, name, namespace):
    """A module-level function of a file the host cannot import (it imports numpy or MuJoCo), run in `namespace`."""
    fn = [n for n in ast.parse(Path(path).read_text()).body if isinstance(n, ast.FunctionDef) and n.name == name]
    assert len(fn) == 1, name
    exec(compile(ast.Module(body=fn, type_ignores=[]), str(path), "exec"), namespace)
    return namespace[name]


def _constant(path, name):
    for node in ast.parse(Path(path).read_text()).body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == name for t in node.targets):
            return ast.literal_eval(node.value)
    raise KeyError(name)


class Pins(unittest.TestCase):
    def test_the_service_runs_the_graders_simulator(self):
        self.assertEqual(SERVICE["cell_dir"], "cell")
        self.assertEqual(sorted(SERVICE["cell_sha256"]), sorted(CELL))
        cell = sorted(p.name for p in (ONLINE_DIR / "cell").iterdir() if p.is_file())
        self.assertEqual(cell, sorted(CELL))
        for name in CELL:
            self.assertEqual(SERVICE["cell_sha256"][name], sha256(TASK / "tests" / name), name)
            self.assertEqual(sha256(ONLINE_DIR / "cell" / name), sha256(TASK / "tests" / name), name)
        setup = (TASK / "environment/setup/setup.sh").read_text()
        self.assertIn('chown -R root:root "$GRADED"', setup)
        self.assertIn('chmod -R go-rwx "$GRADED"', setup)
        self.assertLess(setup.index("date -u +%s > /run/session/start"), setup.index("graded_service.py"))
        self.assertNotIn("useradd", setup, "the image creates the service's account (environment/Dockerfile)")
        docker = (TASK / "environment/Dockerfile").read_text()
        self.assertIn("useradd --system --user-group --no-create-home --home-dir /nonexistent --shell /usr/sbin/nologin "
                      + SERVICE["user"], docker)
        self.assertNotIn("online", [p.name for p in (TASK / "environment/setup/payload").iterdir()],
                         "nothing of the graded episode is staged into the agent's home")

    def test_the_graded_episode_is_a_member_of_the_hidden_set(self):
        entry = EPISODES[EPISODE["index"]]
        self.assertEqual((entry["unit"], entry["seed"]), (EPISODE["unit_id"], EPISODE["seed"]))
        self.assertEqual(EPISODE["unit"], UNITS[EPISODE["unit_id"]], "the unit as the grader has it, cameras included")
        self.assertEqual(sorted(EPISODE["unit"]), ["calib", "jars", "offset"])
        digest = hashlib.sha256(str(int(EPISODE["seed"])).encode()).hexdigest()
        self.assertEqual(EPISODE["seed_sha256"], digest)
        self.assertEqual((ONLINE["episode"], ONLINE["seed_sha256"]), (EPISODE["episode"], digest))
        self.assertEqual(EPISODE["episode"], "ep%02d" % EPISODE["index"])
        self.assertEqual((ONLINE["format"], ONLINE["task"]), (GS.RECORD_FORMAT, SERVICE["task"]))
        self.assertEqual(EPISODE["oracle_token_sha256"], (TASK / "tests/hidden/oracle_token.sha256").read_text().strip())
        self.assertEqual(sha256(TASK / "tests/hidden/episodes.json"), ONLINE["draw"]["from"].split("sha256 ")[1][:64])

    def test_the_draw_is_of_version_2s_set(self):
        """Main's #242 drew the hidden set again: the graded episode is redrawn from it (pitfall 30)."""
        selection = json.loads((TASK / "tests/hidden/episode_selection.json").read_text())
        made = [d for d in selection["draws"] if d["status"] == "made"]
        self.assertEqual([d["draw"] for d in made], [3])
        self.assertIn("draw 3", ONLINE["draw"]["from"])
        kept = [c for c in selection["candidates"] if c.get("draw") == 3 and int(c["seed"]) == EPISODE["seed"]]
        self.assertEqual(len(kept), 1)
        self.assertEqual((kept[0]["unit"], kept[0]["status"]), (EPISODE["unit_id"], "kept"))
        self.assertTrue(all(w["credit"] == 1.0 for w in kept[0]["wire"]), "the reference completes the episode")

    def test_the_windows_and_caps_are_mains(self):
        self.assertEqual((SERVICE["prep_s"], SERVICE["graded_s"]), (7200, 10800))     # main's agent budget, then 3 h
        self.assertEqual((ONLINE["prep_s"], ONLINE["graded_s"]), (SERVICE["prep_s"], SERVICE["graded_s"]))
        toml = (TASK / "task.toml").read_text()
        agent = toml[toml.index("[agent]"):]
        self.assertEqual(int(re.search(r"^timeout_sec\s*=\s*(\d+)", agent, re.M).group(1)),
                         SERVICE["prep_s"] + SERVICE["graded_s"])
        verifier = toml[toml.index("[verifier]"):]
        self.assertEqual(int(re.search(r"^timeout_sec\s*=\s*(\d+)", verifier, re.M).group(1)), 21600)   # main's
        self.assertIn('artifacts = ["/home/user/submission", "/var/lib/arb-online"]', toml)
        offline = (TASK / "tests/offline_verify.py").read_text()
        self.assertIn("MAX_SUBMISSION_BYTES = 200 * 1024 * 1024", offline)
        self.assertIn("MAX_SUBMISSION_FILES = 5000", offline)
        self.assertEqual((SERVICE["snapshot_max_bytes"], SERVICE["snapshot_max_files"]), (200 * 1024 * 1024, 5000))
        self.assertEqual(os.path.join(SERVICE["record_dir"], SERVICE["snapshot_name"]), V.SNAPSHOT)
        docker = (TASK / "environment/Dockerfile").read_text()
        for line in docker.splitlines():
            if line.startswith("ENV ") and ("OPENBLAS_CORETYPE" in line or "MUJOCO_GL" in line or "JAR_RENDER_DIR" in line):
                for kv in line[4:].split():
                    k, v = kv.split("=")
                    self.assertEqual(SERVICE["env"][k], v, k)         # the grader's numerics pins and render settings
        self.assertIn("MESA_SHADER_CACHE_DISABLE=true", (TASK / "tests/test.sh").read_text())
        self.assertEqual(SERVICE["env"]["MESA_SHADER_CACHE_DISABLE"], "true")

    def test_the_session_clock(self):
        script = (TASK / "environment/setup/payload/session_time.sh").read_text()
        self.assertEqual(int(re.search(r"^PREP_MIN=(\d+)$", script, re.M).group(1)) * 60, SERVICE["prep_s"])
        self.assertEqual(int(re.search(r"^LIMIT_MIN=(\d+)$", script, re.M).group(1)) * 60,
                         SERVICE["prep_s"] + SERVICE["graded_s"])

    def test_the_anchors_are_review_records(self):
        dual = json.loads((TASK / "tests/anchor.json").read_text())
        offline = json.loads((TASK / "tests/anchor_offline.json").read_text())
        online = json.loads((TASK / "tests/anchor_online.json").read_text())
        self.assertEqual((dual["metric"], dual["direction"]), ("dual_mode_score", "higher"))
        self.assertEqual((offline["metric"], offline["direction"], offline["value"], offline["full_at"]),
                         ("mean_episode_credit", "higher", 1.0, 0.98))
        self.assertIn("validate-eff50ed7", offline["source"], "main's record of version 2")
        self.assertEqual((online["metric"], online["direction"]), ("mean_episode_credit", "higher"))
        for a in (dual, online):
            self.assertTrue(0 < a["value"] <= 1 and 0 < a["full_at"] <= 1)
        self.assertEqual(dual["full_at"], offline["full_at"])
        self.assertEqual(online["full_at"], offline["full_at"])
        self.assertAlmostEqual(dual["value"], (offline["value"] + online["value"]) / 2)
        src = (TASK / "tests/verify.py").read_text()
        self.assertNotIn("ratio_rewards", src)
        self.assertNotIn('["ratio"]', src)
        self.assertNotIn("full_at", src.split('"""', 2)[2], "no score uses full_at")

    def test_the_agents_client(self):
        client = (TASK / "environment/setup/payload/graded/client.py").read_text()
        self.assertIn('GRADED_SOCKET = "%s"' % SERVICE["socket"], client)
        self.assertIn("    def start(self):\n", client)            # no token option (the oracle speaks the wire)
        self.assertNotIn("token", client)
        bridge = (TASK / "environment/setup/payload/graded/run_graded.py").read_text()
        self.assertNotIn("token", bridge)
        runner = (TASK / "environment/setup/payload/commission/run_bench.py").read_text()
        for line in ("READY_TIMEOUT, STEP_TIMEOUT, MAX_LINE = 120.0, 30.0, 1 << 22",):
            self.assertIn(line, runner)
            self.assertIn(line, bridge)
        filt = lambda text: text[text.index("_FILTER_SRC = r'''"):text.index("'''", text.index("_FILTER_SRC = r'''") + 20)]
        self.assertEqual(filt(bridge).replace("[graded]", "[bench]"), filt(runner), "the grader's filter, as on a bench")

    def test_the_instruction_names_both_items_and_the_freeze(self):
        text = " ".join((TASK / "instruction.md").read_text().split())
        for words in ("two items, equally weighted", "**The freeze.**", "prep_window_closed", "**2 hours** to prepare",
                      "up to **3 hours**", "at most 5 hours", "connect_graded", "run_graded.py --start",
                      "a connection that sends nothing for 900 s is closed", "bash /home/user/session_time.sh",
                      "each as measured", "`commissioning_closed`", "It closes when the graded episode starts",
                      '`"done": true`', "none of the commissioning window"):
            self.assertIn(words, text)
        for false in ("not graded", "scores nothing", "late finish", "when the time ends is graded",
                      "Your session is stopped 2 hours after it started", "relative to", "reference value",
                      "[MEASURED"):
            self.assertNotIn(false, text)


class CommissioningCloses(unittest.TestCase):
    """O13: the commissioning service closes when the graded episode starts."""

    def test_the_flag_is_the_one_the_commissioning_service_stats(self):
        self.assertEqual(SERVICE["commission_flag"], _constant(COMMISSIOND, "GRADED_FLAG"))
        self.assertEqual(os.path.dirname(os.path.dirname(SERVICE["commission_flag"])),
                         os.path.dirname(SERVICE["socket"]))
        src = COMMISSIOND.read_text()
        self.assertIn('self.send(rid, error="commissioning_closed", detail=CLOSED)', src)
        self.assertIn('"commissioning_closed": commissioning_closed()', src)
        self.assertIn('"error": "commissioning_closed"', src)          # a new connection's first request

    def test_the_flag_is_written_before_the_start_is_persisted(self):
        src = (ONLINE_DIR / "graded_service.py").read_text()
        body = src[src.index("    def start(self, params, now):"):src.index("    def dispatch(self, method, params, now):")]
        self.assertLess(body.index("snap = self.request_snapshot()"), body.index("self.close_commissioning()"))
        self.assertLess(body.index("self.close_commissioning()"), body.index('self.state.update({"started": True'))

    def test_commissioning_closed_reads_the_flag(self):
        with tempfile.TemporaryDirectory() as tmp:
            flag = os.path.join(tmp, "flags", "started")
            closed = _function(COMMISSIOND, "commissioning_closed", {"os": os, "GRADED_FLAG": flag})
            self.assertFalse(closed())
            os.makedirs(os.path.dirname(flag))
            self.assertFalse(closed())
            with open(flag, "w") as f:
                f.write("{}\n")
            self.assertTrue(closed())

    def test_the_service_writes_the_flag_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            flag = os.path.join(tmp, "started")
            ep = GS.GradedEpisode.__new__(GS.GradedEpisode)
            ep.cfg = {"commission_flag": flag}
            ep.close_commissioning()
            first = Path(flag).read_text()
            self.assertTrue(json.loads(first)["graded_episode_started"])
            self.assertEqual(os.stat(flag).st_mode & 0o777, 0o644)
            ep.close_commissioning()
            self.assertEqual(Path(flag).read_text(), first)


def _cfg(root, **caps):
    cfg = {"record_dir": str(root / "record"), "snapshot_name": "submission_snapshot",
           "submission_dir": str(root / "submission"), "snapshot_max_files": 5000,
           "snapshot_max_bytes": 200 << 20, "snapshot_max_entries": 20000, "snapshot_max_depth": 32}
    cfg.update(caps)
    os.makedirs(cfg["record_dir"], exist_ok=True)
    return cfg


class FreezeAndVerifier(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        sub = self.root / "submission"
        (sub / "pkg").mkdir(parents=True)
        (sub / "run.sh").write_text("#!/usr/bin/env bash\nexec /opt/venv/bin/python3 -I main.py\n")
        (sub / "main.py").write_text("print('READY')\n")
        (sub / "pkg" / "model.npz").write_bytes(os.urandom(8192))
        os.symlink("/etc/hostname", str(sub / "host"))

    def tearDown(self):
        self.tmp.cleanup()

    def test_the_freeze_and_the_program_graded(self):
        cfg = _cfg(self.root)
        res = GS.snapshot_submission(cfg, os.getuid())
        snap = Path(cfg["record_dir"]) / "submission_snapshot"
        self.assertEqual((res["status"], res["files"], res["skipped"]), ("ok", 3, 1))
        entries, nfiles, nbytes, problems = V.snapshot_listing(str(snap))
        self.assertEqual((V.snapshot_digest(entries), nfiles, nbytes, problems),
                         (res["sha256"], res["files"], res["bytes"], []))
        fields = {"snapshot_status": "ok", "snapshot_files": res["files"], "snapshot_bytes": res["bytes"],
                  "snapshot_sha256": res["sha256"]}
        rec = {"format": ONLINE["format"], "task": ONLINE["task"], "episode": ONLINE["episode"],
               "seed_sha256": ONLINE["seed_sha256"], "started": True, "episode_score": 0.5, "freeze": "graded_start"}
        rec.update(fields)
        self.assertIsNone(V.check_record(rec, ONLINE))
        self.assertEqual(V.freeze_decision(rec, "started", None, root=str(snap))[0::2], ("graded_start", None))
        self.assertEqual(V.freeze_decision(None, "missing", None, root=str(snap)), (None, {}, None))
        too_large = GS.snapshot_submission(_cfg(self.root, snapshot_max_bytes=100), os.getuid())
        self.assertEqual(too_large["status"], "too_large")
        self.assertTrue(V.freeze_decision(dict(rec, snapshot_status="too_large"), "started", None, root=str(snap))[2])
        res = GS.snapshot_submission(cfg, os.getuid())        # a fresh copy (the cap test removed the one above)
        (snap / "main.py").write_text("edited\n")
        with self.assertRaises(SystemExit):
            V.freeze_decision(dict(rec, snapshot_sha256=res["sha256"]), "started", None, root=str(snap))

    def test_the_graded_episode_item_is_its_measured_credit(self):
        rec = {"format": ONLINE["format"], "task": ONLINE["task"], "episode": ONLINE["episode"],
               "seed_sha256": ONLINE["seed_sha256"], "started": True, "ended": True, "end_reason": "done",
               "episode_score": 0.5, "steps": 4100, "metrics": {"mean_episode_credit": 0.5, "part_done": 0.5}}
        old = os.environ.get("ALE_STAGE_DIR")
        os.environ["ALE_STAGE_DIR"] = str(TASK / "tests")
        try:
            on = V.online_component(rec, None)
            zero = V.online_component(None, "no graded-episode record")
        finally:
            if old is None:
                del os.environ["ALE_STAGE_DIR"]
            else:
                os.environ["ALE_STAGE_DIR"] = old
        self.assertEqual(on["rewards"]["reward"], 0.5, "as measured: divided by nothing")
        self.assertEqual((on["metrics"]["mean_episode_credit"], on["metrics"]["anchor_recorded"]), (0.5, 1.0))
        self.assertNotIn("ratio", on["metrics"])
        self.assertEqual(zero["rewards"]["reward"], 0.0)


class _Fatal(Exception):
    pass


class _Mujoco:
    FatalError = _Fatal


class _E:
    """jar_env's check_action and to_wire, as far as the cell uses them."""

    @staticmethod
    def check_action(action):
        if not isinstance(action, dict) or not {"l", "r"} <= set(action):
            raise ValueError("malformed action")
        return {"cams": int(action.get("cams", 0)), "done": action.get("done", False) is True}

    @staticmethod
    def to_wire(obs):
        return dict(obs)


class _EP:
    EPISODE_STEPS = 12000
    TORQUE_WINDOW = (0.5, 2.5)


class _Env:
    def __init__(self):
        self.t, self.bad = 0, False

    def unstable(self):
        return self.bad

    def truth(self):
        return {"t": self.t}


def _jar(**kw):
    j = {"done": False, "filled": False, "sealed": False, "opened": False, "caught": False, "seated": False,
         "pieces_in": 0, "wrong_in": 0, "listed": 2, "seat_peak": 0.0}
    j.update(kw)
    return j


SCORES = [
    {"credit": 0.5, "penalized": False, "fallen": [], "pieces_off_counter": 0, "unlisted_not_restored": [],
     "declared": True,
     "jars": {"mint": _jar(done=True, filled=True, sealed=True, opened=True, caught=True, seated=True, pieces_in=3,
                           listed=3, seat_peak=1.1),
              "sugar": _jar(filled=True, opened=True, caught=True, seated=True, pieces_in=2, seat_peak=0.3)}},
    {"credit": 0.0, "penalized": True, "fallen": ["berry"], "pieces_off_counter": 2, "unlisted_not_restored": ["berry"],
     "declared": False,
     "jars": {"mint": _jar(opened=True, caught=True, seat_peak=2.9, pieces_in=4, listed=3),
              "sugar": _jar(pieces_in=1, wrong_in=1)}},
]


class _Episode:
    def __init__(self, env, outcome):
        self.env, self.outcome = env, outcome
        self.declared = False

    def step(self, action):
        if self.outcome == "fatal":
            raise _Fatal("mj_step: bad state")
        if self.outcome == "render":
            raise RuntimeError("renderer: device lost")
        self.env.t += 1
        self.env.bad = self.outcome == "unstable"
        if action.get("done") is True:
            self.env.t += 20                       # the still steps
            self.declared = True
            return {"t": self.env.t}, True, {}
        return {"t": self.env.t}, False, {}

    def score(self):
        if self.outcome == "fatal":
            raise AssertionError("the state after a fatal error is never read")
        sc = json.loads(json.dumps(SCORES[0]))
        sc["declared"] = self.declared
        if self.env.bad:
            sc["credit"] = 0.0
        return sc


class CellEnds(unittest.TestCase):
    """The service's cell on stand-ins: how a step ends the episode and what the record then says."""

    def _cell(self, outcome):
        env = _Env()
        return GS.Cell(env, _Episode(env, outcome), _E, _EP, _Mujoco, "u0", {"t": 0})

    def test_a_malformed_action_is_refused_and_simulates_nothing(self):
        c = self._cell("ok")
        self.assertEqual(c.step([0] * 8)["error"], "bad_action")
        self.assertEqual((c.steps, c.refused, c.over), (0, 1, False))

    def test_a_step_as_it_stands(self):
        c = self._cell("ok")
        c.privileged = True
        res = c.step({"l": [0] * 7, "r": [0] * 7, "cams": 9})
        self.assertEqual((res["done"], res["obs"]["unit"], res["obs"]["truth"]), (False, "u0", {"t": 1}))
        self.assertEqual((c.score(), c.images, c.metrics()["part_done"]), (0.5, 2, 0.5))
        self.assertIsNone(c.end_text())

    def test_the_declared_end(self):
        c = self._cell("ok")
        res = c.step({"l": [0] * 7, "r": [0] * 7, "cams": 0, "done": True})
        self.assertTrue(res["done"] and c.over)
        self.assertEqual(c.steps, 21)
        self.assertIn("said done", c.end_text())
        self.assertEqual(c.metrics()["part_declared"], 1.0)

    def test_a_fatal_error_scores_0_without_reading_the_state(self):
        c = self._cell("fatal")
        self.assertEqual(c.step({"l": [0] * 7, "r": [0] * 7}), {"obs": None, "done": True})
        self.assertTrue(c.over)
        self.assertEqual((c.score(), c.metrics()["sim_fault"], c.detail()["score"]), (0.0, 1.0, None))
        self.assertNotIn("part_done", c.metrics())
        self.assertIn("fatal", c.end_text())

    def test_an_unstable_simulation_ends_the_episode_at_0(self):
        c = self._cell("unstable")
        self.assertTrue(c.step({"l": [0] * 7, "r": [0] * 7})["done"])
        self.assertEqual((c.over, c.score(), c.metrics()["sim_fault"]), (True, 0.0, 1.0))

    def test_a_renderer_failure_is_the_cells_error(self):
        c = self._cell("render")
        self.assertEqual(c.step({"l": [0] * 7, "r": [0] * 7, "cams": 1})["error"], "internal")
        self.assertTrue(c.over and c.error)
        self.assertEqual(c.metrics()["cell_error"], 1.0)

    def test_the_part_metrics_are_the_graders(self):
        class EP:
            TORQUE_WINDOW = (0.5, 2.5)
        parts = _function(TASK / "tests/jar_grade.py", "parts", {"EP": EP})
        for sc in SCORES:
            want = {"part_" + k: v[0] for k, v in parts([{"scored": True, "score": sc}]).items()}
            self.assertEqual(GS.episode_parts(sc, EP.TORQUE_WINDOW), want)


if __name__ == "__main__":
    unittest.main()
