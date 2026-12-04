"""cabinet_door_hanging, dual mode (experimental branch; never merged into main): the graded episode's service, the
freeze of the program, the call log, and how the verifier uses them.

tests/verify.py runs main's grading of the program (tests/offline_verify.py, main's tests/verify.py byte for byte; its
own test is test_cabinet_door_hanging.py) and credits the graded episode by replaying the service's call log in the
grader's cell. What is tested here, host-side and stdlib only (the service's freeze, its cell on stand-ins, and the
verifier's record, freeze and call-log functions import nothing else):
  * the pins: the service runs the grader's cell (the payload copies setup.sh installs, digests of tests/); its episode
    is a member of the hidden set; its windows and freeze caps are main's numbers; the anchors; the agent's client;
    the state digest the service writes is the one the verifier recomputes;
  * the freeze: environment/setup/online/graded_service.py's snapshot_submission on temporary folders (regular files
    and folders only, no link followed, main's caps, an empty program for a missing folder; its digest is the one the
    verifier recomputes);
  * the cell on stand-ins: a refused action simulates nothing, a simulator fatal error scores 0, a renderer failure is
    the cell's error, the oracle's observations carry the truth, the call log's entries;
  * the verifier: the record (missing, foreign, malformed, never started), the program it grades (the copy frozen at
    the start or at the window's close, the session-end folder only when nothing was frozen, nothing for a copy over the
    caps; a copy that does not match its record is a task error), the installed copy, and the call log it replays.
"""

import ast
import hashlib
import importlib.util
import json
import os
import re
import stat
import tempfile
import unittest
from pathlib import Path

TASK = Path(__file__).resolve().parents[1] / "tasks/arm/cabinet_door_hanging"
ONLINE_DIR = TASK / "environment/setup/online"
SERVICE = json.loads((ONLINE_DIR / "service.json").read_text())
EPISODE = json.loads((ONLINE_DIR / "episode.json").read_text())
ONLINE = json.loads((TASK / "tests/online.json").read_text())
EPISODES = json.loads((TASK / "tests/hidden/episodes.json").read_text())["episodes"]
UNITS = json.loads((TASK / "tests/units.json").read_text())["units"]
CELL = ("door_env.py", "door_geom.py", "door_look.json", "door_looks.py", "door_parts.py", "door_render.py",
        "door_scene.py", "door_sim.py", "episode.py")


def _module(name, path):
    spec = importlib.util.spec_from_file_location(name, str(path))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


GS = _module("cabinet_door_graded_service", ONLINE_DIR / "graded_service.py")
V = _module("cabinet_door_dual_verify", TASK / "tests/verify.py")


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def function_source(path, name):
    tree = ast.parse(Path(path).read_text())
    fn = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == name]
    assert len(fn) == 1, (path, name)
    body = ast.get_source_segment(Path(path).read_text(), fn[0])
    return body[body.index("\n"):]                 # without the def line's docstring differences


class Pins(unittest.TestCase):
    def test_the_service_runs_the_graders_cell(self):
        self.assertEqual(sorted(SERVICE["cell_sha256"]), sorted(CELL))
        for name in CELL:
            self.assertEqual(SERVICE["cell_sha256"][name], sha256(TASK / "tests" / name), name)
            self.assertEqual(sha256(TASK / "environment/setup/payload" / name), sha256(TASK / "tests" / name), name)
        setup = (TASK / "environment/setup/setup.sh").read_text()
        listed = re.search(r"for f in (.*?); do", setup, re.S).group(1).replace("\\\n", " ").split()
        self.assertEqual(sorted(listed), sorted(CELL))
        self.assertIn('install -o root -g doorgrade -m 0640 "payload/$f" "/opt/arb-online/cell/$f"', setup)
        self.assertEqual(SERVICE["cell_dir"], "/opt/arb-online/cell")

    def test_the_graded_episode_is_a_member_of_the_hidden_set(self):
        entry = EPISODES[EPISODE["index"]]
        self.assertEqual((entry["unit"], int(entry["seed"])), (EPISODE["episode"], EPISODE["seed"]))
        self.assertEqual(EPISODE["unit"], UNITS[EPISODE["episode"]])
        digest = hashlib.sha256(str(int(EPISODE["seed"])).encode()).hexdigest()
        self.assertEqual(EPISODE["seed_sha256"], digest)
        self.assertEqual((ONLINE["episode"], ONLINE["seed_sha256"], ONLINE["draw"]["index"]),
                         (EPISODE["episode"], digest, EPISODE["index"]))
        self.assertEqual(ONLINE["format"], GS.RECORD_FORMAT)
        self.assertEqual(ONLINE["task"], SERVICE["task"])
        self.assertEqual(EPISODE["oracle_token_sha256"], (TASK / "tests/hidden/oracle_token.sha256").read_text().strip())
        self.assertEqual(sha256(TASK / "tests/hidden/episodes.json"), ONLINE["draw"]["from"].split("sha256 ")[1][:64])
        self.assertNotIn(str(EPISODE["seed"]), (TASK / "tests/online.json").read_text())

    def test_the_windows_and_caps_are_mains(self):
        self.assertEqual((SERVICE["prep_s"], SERVICE["graded_s"]), (7200, 10800))   # main's agent budget, then 3 h
        self.assertEqual((ONLINE["prep_s"], ONLINE["graded_s"]), (SERVICE["prep_s"], SERVICE["graded_s"]))
        toml = (TASK / "task.toml").read_text()
        agent = toml[toml.index("[agent]"):]
        self.assertEqual(int(re.search(r"^timeout_sec\s*=\s*(\d+)", agent, re.M).group(1)),
                         SERVICE["prep_s"] + SERVICE["graded_s"])
        verifier = toml[toml.index("[verifier]"):]
        self.assertEqual(int(re.search(r"^timeout_sec\s*=\s*(\d+)", verifier, re.M).group(1)), 33100)   # main's
        self.assertIn('artifacts = ["/home/user/submission", "/var/lib/arb-online"]', toml)
        offline = (TASK / "tests/offline_verify.py").read_text()
        self.assertIn("MAX_SUBMISSION_BYTES = 200 * 1024 * 1024", offline)
        self.assertIn("MAX_SUBMISSION_FILES = 5000", offline)
        self.assertEqual((SERVICE["snapshot_max_bytes"], SERVICE["snapshot_max_files"]), (200 * 1024 * 1024, 5000))
        self.assertEqual(SERVICE["record_dir"], V.ONLINE_DIR)
        self.assertEqual(os.path.join(SERVICE["record_dir"], SERVICE["snapshot_name"]), V.SNAPSHOT)
        self.assertEqual(GS.DEFAULTS["calls_log_cap_bytes"], V.MAX_CALLS_BYTES)

    def test_the_anchors(self):
        offline = json.loads((TASK / "tests/anchor_offline.json").read_text())
        self.assertEqual((offline["metric"], offline["value"], offline["full_at"]), ("mean_episode_credit", 1.0, 0.98))
        dual = json.loads((TASK / "tests/anchor.json").read_text())
        self.assertEqual((dual["metric"], dual["direction"], dual["full_at"]),
                         ("dual_mode_score", "higher", offline["full_at"]))
        self.assertTrue(0.0 < dual["value"] <= 1.0)
        online = json.loads((TASK / "tests/anchor_online.json").read_text())
        self.assertEqual((online["metric"], online["direction"], online["full_at"]),
                         ("mean_episode_credit", "higher", offline["full_at"]))
        self.assertTrue(0.0 < online["value"] <= 1.0)

    def test_scores_are_as_measured(self):
        src = (TASK / "tests/verify.py").read_text()
        self.assertIn('measured_rewards(combined, metric_name="dual_mode_score"', src)
        self.assertIn("combined = (off_measured + on_measured) / 2.0", src)
        for word in ("ratio_rewards", "full_at", "cap=", '["ratio"]'):
            self.assertNotIn(word, src)

    def test_the_service_and_the_verifier_digest_the_world_alike(self):
        self.assertEqual(function_source(ONLINE_DIR / "graded_service.py", "state_digest").split('"""')[-1],
                         function_source(TASK / "tests/verify.py", "state_digest").split('"""')[-1])

    def test_the_agents_client(self):
        client = (TASK / "environment/setup/payload/graded/client.py").read_text()
        self.assertIn('GRADED_SOCKET = "%s"' % SERVICE["socket"], client)
        self.assertIn("    def start(self):\n", client)            # no token option (the oracle speaks the wire)
        self.assertNotIn("token", client)
        self.assertIn("useradd --system --user-group --no-create-home --home-dir /nonexistent --shell "
                      "/usr/sbin/nologin " + SERVICE["user"], (TASK / "environment/Dockerfile").read_text())

    def test_the_instruction_names_both_items_and_the_freeze(self):
        text = " ".join((TASK / "instruction.md").read_text().split())
        for words in ("two items, equally weighted", "**The freeze.**", "prep_window_closed", "**2 hours** of wall time",
                      "up to **3 hours**", "stopped 5 hours", "connect_graded", "run_graded.py --start",
                      "a connection that sends nothing for 900 s is closed", "each its measured score",
                      "no budget of your own time and no price per image"):
            self.assertIn(words, text)
        for false in ("not graded", "scores nothing", "late finish", "when the time ends is graded"):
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


def _record(**kw):
    rec = {"format": ONLINE["format"], "task": ONLINE["task"], "episode": ONLINE["episode"],
           "seed_sha256": ONLINE["seed_sha256"], "started": True, "ended": True, "end_reason": "done",
           "episode_score": 1.0, "score_final": True, "freeze": "graded_start"}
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
        for bad in ({"task": "other"}, {"episode": "u99"}, {"seed_sha256": "0" * 64}, {"format": "x"}):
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
        self.assertEqual(V.load_record(str(p))[1].startswith("larger than"), True)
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

    def test_the_call_log(self):
        p = self.root / "calls.jsonl"
        self.assertEqual(V.read_calls(str(p)), [])
        a = {"l": [0.0] * 6 + [-1.0], "r": [0.0] * 6 + [1.0], "cams": 0}
        lines = [json.dumps({"n": k + 1, "a": a, "s": "%064d" % k, "d": False}) for k in range(3)]
        p.write_text("\n".join(lines) + "\n")
        self.assertEqual([c["n"] for c in V.read_calls(str(p))], [1, 2, 3])
        p.write_text("\n".join(lines) + '\n{"n": 4, "a": {"l"')            # a last line cut off: left out
        self.assertEqual(len(V.read_calls(str(p))), 3)
        p.write_text(lines[0] + "\n" + lines[2] + "\n")                     # a step missing: a task error
        with self.assertRaises(SystemExit):
            V.read_calls(str(p))
        p.write_text("not json\n" + lines[0] + "\n")
        with self.assertRaises(SystemExit):
            V.read_calls(str(p))

    def test_the_graded_entry_is_taken_from_the_graders_files(self):
        uid, unit, seed = V.graded_entry(ONLINE)
        self.assertEqual((uid, unit, seed), (EPISODE["episode"], EPISODE["unit"], EPISODE["seed"]))
        with self.assertRaises(SystemExit):
            V.graded_entry(dict(ONLINE, draw=dict(ONLINE["draw"], index=(ONLINE["draw"]["index"] + 1) % 12)))


# ---------------------------------------------------------------------------------------------- the cell on stand-ins
class _FatalError(Exception):
    pass


class _RenderError(RuntimeError):
    pass


class _World:
    held, old_fell = None, False

    def door_hung(self):
        return True

    def hinges_pinned(self):
        return [True, False]


class _Env:
    def __init__(self, unit, unit_id, render=True, fail=None):
        self.t, self.w, self.fail, self.closed = 0, _World(), fail, False

    def unstable(self):
        return False

    def truth(self):
        return {"t": self.t}

    def close(self):
        self.closed = True


class _Episode:
    def __init__(self, env, seed):
        self.env = env

    def reset(self):
        return {"t": 0}

    def step(self, a):
        if self.env.fail == "fatal":
            raise _FatalError("mj_step")
        if self.env.fail == "render":
            raise _RenderError("renderer: device lost")
        self.env.t += 1
        return {"t": self.env.t}, self.env.t >= 3, {}

    def score(self):
        return {"credit": 0.25, "door_hung": True, "pinned": [True, False], "swings": False, "swing": None,
                "steps": self.env.t}


class _E:
    RenderError = _RenderError
    CAMS = ("overhead",)

    @staticmethod
    def check_action(a):
        if not isinstance(a, dict) or set(a) - {"l", "r", "cams"} or len(a.get("l", [])) not in (7, 8, 14):
            raise ValueError("malformed action")
        return {"l": [float(x) for x in a["l"]], "r": [float(x) for x in a["r"]], "cams": int(a.get("cams", 0))}

    @staticmethod
    def to_wire(obs):
        return dict(obs)


def _mods(fail=None):
    class E(_E):
        @staticmethod
        def DoorEnv(unit, unit_id, render=True):
            return _Env(unit, unit_id, render, fail)

    class EP:
        Episode = _Episode
        EPISODE_STEPS = 6000

    class S:
        ALL_CAMS = 31

    class M:
        FatalError = _FatalError

    return {"door_env": E, "episode": EP, "door_sim": S, "mujoco": M}


class CellOnStandIns(unittest.TestCase):
    def setUp(self):
        self._digest = GS.state_digest
        GS.state_digest = lambda world: "d"           # the real one needs numpy (the host suite has none)

    def tearDown(self):
        GS.state_digest = self._digest

    def test_a_refused_action_simulates_nothing(self):
        c = GS.DoorCell(_mods(), {}, "u0", 1)
        for bad in ([0] * 7, {"l": [0] * 6, "r": [0] * 7}, {"l": [0] * 7, "r": [0] * 7, "x": 1}, "x"):
            self.assertIsNone(c.check(bad), bad)
        self.assertEqual((c.steps, c.refused), (0, 4))

    def test_steps_their_log_entries_and_the_end(self):
        c = GS.DoorCell(_mods(), {}, "u0", 1)
        self.assertEqual(c.first_observation(), {"t": 0, "unit": "u0"})
        a = c.check({"l": [0] * 7, "r": [0] * 7, "cams": 31})
        res, entry = c.step(a)
        self.assertEqual((res["done"], entry["d"], entry["s"], entry["a"]), (False, False, "d", a))
        self.assertEqual(c.images, 5)
        self.assertEqual(c.provisional(), (0.25, False))            # the door hung, one hinge pinned
        c.step(a)
        res, entry = c.step(a)
        self.assertEqual((res["done"], entry["d"], c.done), (True, True, True))
        self.assertEqual(c.finalize()["credit"], 0.25)
        self.assertEqual((c.score(), c.metrics()["score_final"]), (0.25, 1.0))

    def test_the_oracles_observations_carry_the_truth(self):
        c = GS.DoorCell(_mods(), {}, "u0", 1)
        c.privileged = True
        self.assertEqual(c.first_observation()["truth"], {"t": 0})
        res, _entry = c.step(c.check({"l": [0] * 7, "r": [0] * 7, "cams": 0}))
        self.assertEqual(res["obs"]["truth"], {"t": 1})

    def test_a_simulator_fatal_error_scores_zero(self):
        c = GS.DoorCell(_mods("fatal"), {}, "u0", 1)
        res, entry = c.step(c.check({"l": [0] * 7, "r": [0] * 7, "cams": 0}))
        self.assertEqual((res, entry["fault"], entry["s"]), ({"obs": None, "done": True}, "fatal", None))
        self.assertEqual((c.finalize()["credit"], c.score()), (0.0, 0.0))

    def test_a_renderer_failure_is_the_cells_error(self):
        c = GS.DoorCell(_mods("render"), {}, "u0", 1)
        res, entry = c.step(c.check({"l": [0] * 7, "r": [0] * 7, "cams": 1}))
        self.assertEqual((res["error"], entry), ("internal", None))
        self.assertTrue(c.error)
        self.assertEqual(c.metrics()["cell_error"], 1.0)


if __name__ == "__main__":
    unittest.main()
