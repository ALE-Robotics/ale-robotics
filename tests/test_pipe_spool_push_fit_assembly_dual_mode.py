"""pipe_spool_push_fit_assembly, dual mode (experimental branch; never merged into main): the graded episode's service,
the freeze of the program, and how the verifier uses both.

tests/verify.py runs main's grading of the program (tests/offline_verify.py, main's tests/verify.py byte for byte; its
own tests are test_pipe_spool_push_fit_assembly_commissioning.py) and scores the graded episode's record, each item as
measured, the reward their mean. What is tested here, host-side and stdlib only (the service's freeze and cell and the
verifier's record, freeze and scoring functions import nothing else):
  * the pins: the service runs byte copies of the grader's cell and credit rule; its episode is a member of the hidden
    set; its windows and freeze caps are main's numbers; main's grader lives on as offline_verify.py; the files the
    hidden set's selection froze are main's, but for the oracle's entry (main's text with the graded episode's play
    appended); the anchors; the agent's client; the commissioning service's close;
  * the freeze: environment/setup/online/graded_service.py's snapshot_submission on temporary folders (regular files
    and folders only, no link followed, main's caps, an empty program for a missing folder; its digest is the one the
    verifier recomputes);
  * the cell: a malformed action is refused (the environment's own check) and simulates nothing, the episode ends as
    the grader's episode ends it (the declared end with its still steps, the cycle time), a simulation failure scores
    0 and a renderer failure is the cell's error;
  * the verifier: the record (missing, foreign, malformed, never started), the program it grades (the copy frozen at the
    start or at the window's close, the session-end folder only when nothing was frozen, nothing for a copy over the
    caps; a copy that does not match its record is a task error), the installed copy, and the reward: the mean of the
    two items as measured, with no anchor in it and no `ratio`.
"""

import ast
import hashlib
import importlib.util
import json
import math
import os
import re
import stat
import sys
import tempfile
import unittest
from pathlib import Path

TASK = Path(__file__).resolve().parents[1] / "tasks/arm/pipe_spool_push_fit_assembly"
ONLINE_DIR = TASK / "environment/setup/online"
SERVICE = json.loads((ONLINE_DIR / "service.json").read_text())
EPISODE = json.loads((ONLINE_DIR / "episode.json").read_text())
ONLINE = json.loads((TASK / "tests/online.json").read_text())
EPISODES = json.loads((TASK / "tests/hidden/episodes.json").read_text())["episodes"]
SELECTION = json.loads((TASK / "tests/hidden/episode_selection.json").read_text())
CELL = ("episode.py", "spool_env.py", "spool_geom.py", "spool_look.json", "spool_looks.py", "spool_parts.py",
        "spool_render.py", "spool_scene.py", "spool_sim.py")
#: the frozen files the dual mode changed, and where its own part of each begins (the part before it is main's file)
DUAL_CHANGED = {"solution/solve.sh": b"# Dual mode (experiment, never merged into main)"}
#: main's tests/verify.py (benchmark main 260dee87), which the dual mode keeps as tests/offline_verify.py
MAIN_VERIFY_SHA256 = "e6a3ef6b2e37e992c3a5ecd72ff37567a605f3e895d342049882f78fc6037206"


def _module(name, path):
    spec = importlib.util.spec_from_file_location(name, str(path))
    mod = importlib.util.module_from_spec(spec)
    sys.dont_write_bytecode, saved = True, sys.dont_write_bytecode
    try:
        spec.loader.exec_module(mod)
    finally:
        sys.dont_write_bytecode = saved
    return mod


GS = _module("pipe_graded_service", ONLINE_DIR / "graded_service.py")
sys.path.insert(0, str(TASK / "tests"))          # the dual verifier imports the kit (stdlib only) from beside it
V = _module("pipe_dual_verify", TASK / "tests/verify.py")


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def flat(text):
    return " ".join(text.split())


class _SpoolSimConstants:
    ALL_CAMS = 31                     # spool_sim.ALL_CAMS, as spool_env.check_action reads it (S.ALL_CAMS)


def functions(path, names):
    tree = ast.parse(Path(path).read_text())
    fns = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in names]
    ns = {"math": math, "S": _SpoolSimConstants}
    exec(compile(ast.Module(body=fns, type_ignores=[]), str(path), "exec"), ns)  # noqa: S102 - repository code
    return ns


class Pins(unittest.TestCase):
    def test_the_service_runs_the_graders_cell(self):
        names = sorted(p.name for p in (ONLINE_DIR / "cell").iterdir() if p.name != "__pycache__")
        self.assertEqual(names, sorted(CELL))
        for name in names:
            self.assertEqual(sha256(ONLINE_DIR / "cell" / name), sha256(TASK / "tests" / name), name)
            self.assertEqual(SERVICE["cell_sha256"][name], sha256(TASK / "tests" / name), name)
        self.assertEqual(sorted(SERVICE["cell_sha256"]), names)
        self.assertEqual(SERVICE["cell_src"], "cell")

    def test_the_graded_episode_is_a_member_of_the_hidden_set(self):
        entry = EPISODES[EPISODE["index"]]
        self.assertEqual((entry["unit"], int(entry["seed"]), entry["label"]),
                         (EPISODE["unit_id"], EPISODE["seed"], EPISODE["label"]))
        self.assertEqual(EPISODE["episode"], "ep%02d" % EPISODE["index"])
        units = json.loads((TASK / "tests/units.json").read_text())["units"]
        self.assertEqual(EPISODE["unit"], units[EPISODE["unit_id"]])
        digest = hashlib.sha256(str(int(EPISODE["seed"])).encode()).hexdigest()
        self.assertEqual(EPISODE["seed_sha256"], digest)
        self.assertEqual((ONLINE["episode"], ONLINE["seed_sha256"]), (EPISODE["episode"], digest))
        self.assertEqual(ONLINE["format"], GS.RECORD_FORMAT)
        self.assertEqual(ONLINE["task"], SERVICE["task"])
        self.assertEqual(EPISODE["oracle_token_sha256"], (TASK / "tests/hidden/oracle_token.sha256").read_text().strip())
        self.assertEqual(sha256(TASK / "tests/hidden/episodes.json"), ONLINE["draw"]["from"].split("sha256 ")[1][:64])

    def test_the_windows_and_caps_are_mains(self):
        self.assertEqual((SERVICE["prep_s"], SERVICE["graded_s"]), (10800, 10800))   # main's agent budget, then 3 h
        self.assertEqual((ONLINE["prep_s"], ONLINE["graded_s"]), (SERVICE["prep_s"], SERVICE["graded_s"]))
        ep = (TASK / "tests/episode.py").read_text()
        self.assertIn("EPISODE_STEPS = %d " % SERVICE["episode_steps"], ep)
        toml = (TASK / "task.toml").read_text()
        agent = toml[toml.index("[agent]"):]
        self.assertEqual(int(re.search(r"^timeout_sec\s*=\s*(\d+)", agent, re.M).group(1)),
                         SERVICE["prep_s"] + SERVICE["graded_s"])
        verifier = toml[toml.index("[verifier]"):]
        self.assertEqual(int(re.search(r"^timeout_sec\s*=\s*(\d+)", verifier, re.M).group(1)), 26000)   # main's
        self.assertIn('artifacts = ["/home/user/submission", "/var/lib/arb-online"]', toml)
        offline = (TASK / "tests/offline_verify.py").read_text()
        self.assertIn("MAX_SUBMISSION_BYTES = 200 * 1024 * 1024", offline)
        self.assertIn("MAX_SUBMISSION_FILES = 5000", offline)
        self.assertEqual((SERVICE["snapshot_max_bytes"], SERVICE["snapshot_max_files"]), (200 * 1024 * 1024, 5000))
        self.assertEqual(SERVICE["record_dir"], V.ONLINE_DIR)
        self.assertEqual(os.path.join(SERVICE["record_dir"], SERVICE["snapshot_name"]), V.SNAPSHOT)
        script = (TASK / "environment/setup/payload/session_time.sh").read_text()
        self.assertEqual(int(re.search(r"^PREP_MIN=(\d+)$", script, re.M).group(1)) * 60, SERVICE["prep_s"])

    def test_mains_frozen_files_and_its_grader(self):
        """Main's grader, byte for byte, is offline_verify.py; every file the selection froze is main's, the oracle's
        entry up to the graded episode's appended play."""
        frozen = SELECTION["frozen"]
        self.assertTrue(set(DUAL_CHANGED) <= set(frozen))
        self.assertEqual(sha256(TASK / "tests/offline_verify.py"), MAIN_VERIFY_SHA256)
        self.assertNotIn("tests/verify.py", frozen)
        data = (TASK / "solution/solve.sh").read_bytes()
        cut = data.index(DUAL_CHANGED["solution/solve.sh"])
        self.assertEqual(hashlib.sha256(data[:cut]).hexdigest(), frozen["solution/solve.sh"])
        self.assertIn(b"play_graded.py", data[cut:])
        for rel, digest in frozen.items():
            if rel not in DUAL_CHANGED:
                self.assertEqual(sha256(TASK / rel), digest, rel)

    def test_the_anchors(self):
        dual = json.loads((TASK / "tests/anchor.json").read_text())
        offline = json.loads((TASK / "tests/anchor_offline.json").read_text())
        online = json.loads((TASK / "tests/anchor_online.json").read_text())
        self.assertEqual((dual["metric"], dual["direction"], dual["full_at"]), ("dual_mode_score", "higher",
                                                                               offline["full_at"]))
        self.assertEqual((offline["metric"], offline["value"], offline["full_at"]), ("mean_episode_credit", 1.0, 0.98))
        self.assertEqual((online["metric"], online["direction"], online["full_at"]),
                         ("mean_episode_credit", "higher", offline["full_at"]))
        self.assertAlmostEqual(dual["value"], (offline["value"] + online["value"]) / 2.0)
        for a in (dual, online):
            self.assertTrue(0 < a["value"] <= 1 and 0 < a["full_at"] <= 1)
        self.assertEqual(V.METRIC, offline["metric"])
        self.assertEqual(V.DUAL_METRIC, dual["metric"])

    def test_commissioning_closes_at_the_start(self):
        commission = (TASK / "environment/commission_service/commissiond.py").read_text()
        self.assertIn('GRADED_FLAG = "%s"' % SERVICE["commission_flag"], commission)
        self.assertIn('error="commissioning_closed"', commission)
        setup = (TASK / "environment/setup/setup.sh").read_text()
        self.assertLess(setup.index("graded_service.py"), setup.index("/opt/spoolbench-commission/start.sh"))
        self.assertLess(setup.index("date -u +%s > /run/session/start"), setup.index("graded_service.py"))
        docker = (TASK / "environment/Dockerfile").read_text()
        self.assertIn("useradd --system --user-group --no-create-home --home-dir /nonexistent --shell "
                      "/usr/sbin/nologin -G %s \\\n      %s" % (SERVICE["render_group"], SERVICE["user"]), docker)
        self.assertIn("chown -R root:%s /opt/task-assets" % SERVICE["render_group"], docker)
        self.assertNotEqual(SERVICE["user"], SERVICE["render_group"])

    def test_the_agents_client(self):
        client = (TASK / "environment/setup/payload/commission/client.py").read_text()
        self.assertIn('GRADED_SOCKET = "%s"' % SERVICE["socket"], client)
        self.assertIn("    def start(self):\n", client)            # no token option (the oracle speaks the wire)
        self.assertNotIn("token", client)
        runner = (TASK / "environment/setup/payload/commission/run_graded.py").read_text()
        self.assertIn("from commission.run_bench import Controller, WireError, valid_action", runner)
        self.assertLess(runner.index("ctl = Controller(a.submission)"), runner.index("g = connect_graded()"))

    def test_the_instruction_names_both_items_and_the_freeze(self):
        text = flat((TASK / "instruction.md").read_text())
        for words in ("two items, equally weighted", "**The freeze.**", "prep_window_closed", "commissioning_closed",
                      "**3 hours** to prepare", "up to **3 hours**", "at most 6 hours", "connect_graded",
                      "commission/run_graded.py --start", "a connection that sends nothing for 900 s is closed",
                      "each its measured score", "The reward is that mean itself",
                      "`\"done\": true` ends it as grading does, still steps included"):
            self.assertIn(words, text)
        for false in ("not graded", "scores nothing", "late finish", "when the time ends is graded",
                      "relative to its own hidden reference value"):
            self.assertNotIn(false, text)


def _cfg(root, **caps):
    cfg = {"record_dir": str(root / "record"), "snapshot_name": "submission_snapshot",
           "submission_dir": str(root / "submission"), "snapshot_max_files": 5000,
           "snapshot_max_bytes": 200 << 20, "snapshot_max_entries": 20000, "snapshot_max_depth": 32}
    cfg.update(caps)
    os.makedirs(cfg["record_dir"], exist_ok=True)
    return cfg


def _program(root):
    sub = root / "submission"
    (sub / "lib").mkdir(parents=True)
    (sub / "run.sh").write_text("#!/usr/bin/env bash\nexec python3 main.py\n")
    os.chmod(sub / "run.sh", 0o775)
    (sub / "main.py").write_text("print('READY')\n")
    (sub / "lib" / "data.bin").write_bytes(os.urandom(4096))
    os.symlink("/etc/passwd", str(sub / "passwd"))
    os.symlink(str(sub / "lib"), str(sub / "lib_link"))
    os.mkfifo(str(sub / "fifo"))
    return sub


class Freeze(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_the_copy_holds_the_files_and_folders_and_follows_no_link(self):
        _program(self.root)
        cfg = _cfg(self.root)
        res = GS.snapshot_submission(cfg, os.getuid())
        snap = Path(cfg["record_dir"]) / "submission_snapshot"
        self.assertEqual(res["status"], "ok")
        self.assertEqual(sorted(p.relative_to(snap).as_posix() for p in snap.rglob("*")),
                         ["lib", "lib/data.bin", "main.py", "run.sh"])
        self.assertEqual((res["files"], res["skipped"]), (3, 3))
        self.assertEqual(stat.S_IMODE(os.stat(snap / "run.sh").st_mode), 0o755)    # group and other write dropped
        entries, nfiles, nbytes, problems = V.snapshot_listing(str(snap))
        self.assertEqual(problems, [])
        self.assertEqual((V.snapshot_digest(entries), nfiles, nbytes), (res["sha256"], res["files"], res["bytes"]))
        self.assertEqual(V.snapshot_digest(entries), GS.snapshot_digest(entries))

    def test_over_a_cap_nothing_is_copied(self):
        _program(self.root)
        for caps in ({"snapshot_max_files": 2}, {"snapshot_max_bytes": 1000}, {"snapshot_max_entries": 3},
                     {"snapshot_max_depth": 0}):
            cfg = _cfg(self.root, **caps)
            res = GS.snapshot_submission(cfg, os.getuid())
            self.assertEqual(res["status"], "too_large", caps)
            self.assertFalse((Path(cfg["record_dir"]) / "submission_snapshot").exists(), caps)
            self.assertIsNone(res["sha256"])

    def test_a_missing_folder_freezes_an_empty_program(self):
        cfg = _cfg(self.root)
        res = GS.snapshot_submission(cfg, os.getuid())
        self.assertEqual((res["status"], res["files"], res["bytes"]), ("ok", 0, 0))
        self.assertEqual(res["sha256"], V.snapshot_digest([]))

    def test_files_of_another_account_are_skipped(self):
        _program(self.root)
        cfg = _cfg(self.root)
        res = GS.snapshot_submission(cfg, os.getuid() + 1)     # as if the folder belonged to another account
        self.assertEqual((res["status"], res["files"]), ("ok", 0))


class _RenderError(Exception):
    pass


class _FatalError(Exception):
    pass


CHECK = functions(TASK / "tests/spool_env.py", ("check_action",))["check_action"]


class _E:
    """spool_env's check_action (the real one), to_wire and RenderError, as far as the cell uses them."""
    RenderError = _RenderError
    check_action = staticmethod(CHECK)

    @staticmethod
    def to_wire(obs):
        return dict(obs)


class _EP:
    EPISODE_STEPS = 2400
    HOLD = 20


class _Mujoco:
    FatalError = _FatalError


class _Env:
    def __init__(self, fail=None):
        self.t, self.fail, self.faulted = 0, fail, False

    def step(self, action):
        if self.fail == "render":
            raise _RenderError("renderer: device lost")
        if self.fail == "fatal":
            raise _FatalError("mj_step: bad state")
        self.t += 1
        return {"t": self.t}

    def unstable(self):
        return self.faulted

    def truth(self):
        return {"t": self.t}

    def close(self):
        pass


class _Ep:
    """episode.Episode's step (the end, the still steps after the declared end) and score, as the cell uses them."""

    def __init__(self, env):
        self.env, self.done, self.declared = env, False, False

    def step(self, action):
        CHECK(action)
        obs = self.env.step(action)
        if self.env.unstable():
            self.done = True
        elif action.get("done") is True:
            for _ in range(min(_EP.HOLD, _EP.EPISODE_STEPS - self.env.t)):
                obs = self.env.step({"l": [0.0] * 8, "r": [0.0] * 8, "cams": 0})
            self.done = self.declared = True
        elif self.env.t >= _EP.EPISODE_STEPS:
            self.done = True
        return obs, self.done, {}

    def score(self):
        return {"credit": 0.6, "joints_counted": 3, "joints_home": 3, "shape_ok": False, "on_bench": True,
                "banded": True, "twist_err_deg": 12.0, "unstable": self.env.unstable(), "declared": self.declared}


HOLD = {"l": [0.0] * 6 + [-1.0], "r": [0.0] * 6 + [-1.0], "cams": 0}


class _S:
    pass


class CellEnds(unittest.TestCase):
    """The service's cell on stand-ins: a malformed action is refused by the environment's own check, the end is the
    grader's episode's (the declared end with its still steps, the cycle time), a simulation failure scores 0, a
    renderer failure is the cell's error."""

    def _cell(self, **kw):
        env = _Env(**kw)
        return GS.Cell(_E, _EP, _S, _Mujoco, env, _Ep(env), "s7f05aa", {"t": 0})

    def test_a_malformed_action_is_refused_and_simulates_nothing(self):
        c = self._cell()
        for bad in ({"l": [0.0] * 7}, dict(HOLD, cams=32), dict(HOLD, cams=1.5), dict(HOLD, done=1),
                    dict(HOLD, extra=1), dict(HOLD, l=[0.0] * 9), dict(HOLD, l=[float("nan")] * 7), "x", [0]):
            self.assertEqual(c.step(bad)["error"], "bad_action", bad)
        self.assertEqual((c.env.t, c.refused, c.over), (0, 9, False))

    def test_the_declared_end_runs_the_still_steps(self):
        c = self._cell()
        self.assertEqual(c.step(dict(HOLD, cams=3))["done"], False)
        self.assertEqual(c.images, 2)
        res = c.step(dict(HOLD, done=True))
        self.assertTrue(res["done"] and c.over)
        self.assertEqual(c.env.t, 2 + _EP.HOLD)
        self.assertIn("done declared", c.end_text())
        credit, sc = c.score()
        m = c.metrics(credit, sc)
        self.assertEqual((credit, m["declared"], m["at_limit"], m["joints_counted"]), (0.6, 1.0, 0.0, 3.0))

    def test_the_cycle_time_ends_the_episode(self):
        c = self._cell()
        c.env.t = _EP.EPISODE_STEPS - 1
        self.assertTrue(c.step(HOLD)["done"])
        self.assertIn("cycle time", c.end_text())
        self.assertEqual(c.metrics(*c.score())["at_limit"], 1.0)

    def test_a_simulation_failure_scores_0(self):
        c = self._cell(fail="fatal")
        self.assertEqual(c.step(HOLD), {"obs": None, "done": True})
        self.assertTrue(c.over and c.sim_error)
        self.assertEqual(c.score(), (0.0, None))
        c = self._cell()
        c.env.faulted = True
        self.assertTrue(c.step(HOLD)["done"])
        self.assertEqual(c.score()[0], 0.0)

    def test_a_renderer_failure_is_the_cells_error(self):
        c = self._cell(fail="render")
        self.assertEqual(c.step(dict(HOLD, cams=1))["error"], "internal")
        self.assertTrue(c.over and c.error)
        self.assertEqual(c.metrics(*c.score())["cell_error"], 1.0)

    def test_the_observation_names_the_label_and_the_oracle_gets_the_truth(self):
        c = self._cell()
        c.privileged = True
        self.assertEqual(c.first_observation()["truth"], {"t": 0})
        self.assertEqual(c.last["unit"], "s7f05aa")
        self.assertEqual(c.step(HOLD)["obs"]["truth"], {"t": 1})


def _record(**kw):
    rec = {"format": ONLINE["format"], "task": ONLINE["task"], "episode": ONLINE["episode"],
           "seed_sha256": ONLINE["seed_sha256"], "started": True, "ended": True, "end_reason": "done",
           "episode_score": 1.0, "freeze": "graded_start"}
    rec.update(kw)
    return rec


class Verifier(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def _frozen(self):
        _program(self.root)
        cfg = _cfg(self.root)
        res = GS.snapshot_submission(cfg, os.getuid())
        fields = {"snapshot_status": res["status"], "snapshot_files": res["files"], "snapshot_bytes": res["bytes"],
                  "snapshot_sha256": res["sha256"]}
        return Path(cfg["record_dir"]) / "submission_snapshot", fields

    def test_the_record(self):
        p = self.root / "record.json"
        self.assertEqual(V.load_record(str(p)), (None, "missing"))
        p.write_text(json.dumps(_record()))
        rec, why = V.load_record(str(p))
        self.assertIsNone(why)
        self.assertIsNone(V.check_record(rec, ONLINE))
        self.assertEqual(V.record_state(rec, why, ONLINE), "started")
        for bad in ({"task": "other"}, {"episode": "ep00"}, {"seed_sha256": "0" * 64}, {"format": "x"}):
            self.assertIsNotNone(V.check_record(_record(**bad), ONLINE), bad)
            self.assertEqual(V.record_state(_record(**bad), None, ONLINE), "invalid", bad)
        self.assertIn("never started", V.check_record(_record(started=False), ONLINE))
        for score in (-1.0, "1", True, None):
            self.assertIsNotNone(V.check_record(_record(episode_score=score), ONLINE), score)
        p.write_text('{"episode_score": NaN}')
        self.assertEqual(V.load_record(str(p)), (None, "not valid JSON"))
        p.write_text("[1]")
        self.assertEqual(V.load_record(str(p)), (None, "not a JSON object"))
        p.write_bytes(b" " * ((1 << 20) + 1))
        self.assertEqual(V.load_record(str(p)), (None, "larger than 1 MB"))
        q = self.root / "link.json"
        os.symlink(str(p), str(q))
        self.assertEqual(V.load_record(str(q)), (None, "not a regular file"))

    def test_the_program_graded(self):
        snap, fields = self._frozen()
        rec = _record(**fields)
        self.assertEqual(V.freeze_decision(rec, "started", None, root=str(snap)), ("graded_start", fields, None))
        rec = _record(started=False, freeze="prep_window_closed", **fields)
        self.assertEqual(V.freeze_decision(rec, "not_started", None, root=str(snap))[0::2],
                         ("prep_window_closed", None))
        self.assertEqual(V.freeze_decision(None, "missing", None, root=str(snap)), (None, {}, None))
        self.assertEqual(V.freeze_decision(_record(started=False, freeze=None), "not_started",
                                           {"started": False}, root=str(snap)), (None, {}, None))
        state = {"started": True, "snapshot": {"status": "ok", "files": fields["snapshot_files"],
                                               "bytes": fields["snapshot_bytes"], "sha256": fields["snapshot_sha256"]}}
        self.assertEqual(V.freeze_decision(None, "missing", state, root=str(snap))[0::2], ("graded_start", None))
        for status in ("too_large", "failed", "pending"):
            frozen_by, _f, why = V.freeze_decision(_record(snapshot_status=status), "started", None, root=str(snap))
            self.assertEqual(frozen_by, "graded_start")
            self.assertTrue(why, status)
        (snap / "main.py").write_text("changed after the freeze\n")
        with self.assertRaises(SystemExit):
            V.freeze_decision(_record(**fields), "started", None, root=str(snap))
        with self.assertRaises(SystemExit):
            V.freeze_decision(_record(**fields), "started", None, root=str(self.root / "nowhere"))

    def test_the_frozen_copy_replaces_the_restored_submission(self):
        snap, _fields = self._frozen()
        restored = self.root / "restored"
        restored.mkdir()
        (restored / "run.sh").write_text("#!/usr/bin/env bash\nexit 3\n")       # edited after the freeze
        (restored / "after.txt").write_text("B\n")
        V.install_snapshot(str(snap), str(restored))
        self.assertEqual(sorted(p.relative_to(restored).as_posix() for p in restored.rglob("*")),
                         ["lib", "lib/data.bin", "main.py", "run.sh"])
        self.assertEqual((restored / "run.sh").read_text(), (snap / "run.sh").read_text())
        self.assertEqual(stat.S_IMODE(os.stat(restored / "run.sh").st_mode), 0o755)

    def _main(self, offline_reward, record):
        """V.main() on stand-ins for the agent's account, main's grader and the record directory."""
        snap, fields = self._frozen()
        rec = dict(record, **fields) if record is not None else None
        rp = self.root / "record.json"
        if rec is not None:
            rp.write_text(json.dumps(rec))
        written, installed = [], []
        saved = {k: getattr(V, k) for k in ("RECORD", "STATE", "SNAPSHOT", "_agent_ids", "stop_agent_processes",
                                            "run_offline", "install_snapshot", "write_verdict")}
        stage = os.environ.get("ALE_STAGE_DIR")
        os.environ["ALE_STAGE_DIR"] = str(TASK / "tests")       # where the kit reads the anchors
        try:
            V.RECORD, V.STATE, V.SNAPSHOT = str(rp), str(self.root / "state.json"), str(snap)
            V._agent_ids = lambda: (os.getuid(), os.getgid())
            V.stop_agent_processes = lambda uid: True
            off = V.measured_rewards(offline_reward, metric_name="mean_episode_credit", locks_ok=True,
                                     extra={"probes_passed": 5.0}, anchor_recorded=True)
            V.run_offline = lambda: (off, "main's grader")
            V.install_snapshot = lambda src, dst: installed.append((src, dst))
            V.write_verdict = lambda verdict, path=None, diagnostic=None: written.append(verdict)
            V.main()
        finally:
            for k, v in saved.items():
                setattr(V, k, v)
            if stage is None:
                os.environ.pop("ALE_STAGE_DIR", None)
            else:
                os.environ["ALE_STAGE_DIR"] = stage
        return written[-1], installed

    def test_the_reward_is_the_mean_of_the_items_as_measured(self):
        verdict, installed = self._main(0.25, _record(episode_score=0.9))
        self.assertAlmostEqual(verdict["rewards"]["reward"], (0.25 + 0.9) / 2)
        m = verdict["metrics"]
        self.assertAlmostEqual(m["dual_mode_score"], 0.575)
        self.assertEqual((m["offline_measured"], m["online_measured"]), (0.25, 0.9))
        self.assertEqual((m["offline_mean_episode_credit"], m["online_mean_episode_credit"]), (0.25, 0.9))
        self.assertEqual((m["program_snapshot"], m["frozen_at_graded_start"], m["episode_started"]), (1.0, 1.0, 1.0))
        self.assertEqual(len(installed), 1)
        self.assertFalse([k for k in m if k == "ratio" or k.endswith("_ratio")], "no ratio in the verdict")

    def test_no_record_scores_the_episode_0_and_grades_the_session_end_folder(self):
        verdict, installed = self._main(0.5, None)
        self.assertAlmostEqual(verdict["rewards"]["reward"], 0.25)
        m = verdict["metrics"]
        self.assertEqual((m["online_measured"], m["program_session_end"], m["episode_started"]), (0.0, 1.0, 0.0))
        self.assertEqual(installed, [])


if __name__ == "__main__":
    unittest.main()
