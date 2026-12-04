"""cable_routing_through_clips, dual mode (experimental branch; never merged into main): the graded episode's service,
the freeze of the program, practice closing at the start, the call log, and how the verifier uses them.

tests/verify.py runs main's grading of the program (tests/offline_verify.py, main's tests/verify.py byte for byte; its
own test is test_cable_routing_through_clips.py) and judges the graded board by replaying the service's call log in the
grader's cell. What is tested here, host-side and stdlib only (the service's freeze and its cell on stand-ins, the
verifier's record, freeze and call-log functions; commissiond.py and the instruction as text):
  * the pins: the service runs the grader's cell (the image's commissioning copies setup.sh installs, digests of
    tests/); its board is a member of the hidden set; its windows and freeze caps are main's numbers; the anchors;
    scores as measured; the service and the verifier fingerprint the cell alike; the agent's client;
  * practice closing at the start: the commissioning service watches the flag the graded start writes and answers
    practice_closed; setup.sh starts the graded service first;
  * the freeze on temporary folders; the cell on stand-ins; the verifier's record, freeze, installed copy, call log
    and graded board;
  * the instruction: both items, the freeze, the graded episode, main's sentences kept.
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

TASK = Path(__file__).resolve().parents[1] / "tasks/arm/cable_routing_through_clips"
ONLINE_DIR = TASK / "environment/setup/online"
SERVICE = json.loads((ONLINE_DIR / "service.json").read_text())
EPISODE = json.loads((ONLINE_DIR / "episode.json").read_text())
ONLINE = json.loads((TASK / "tests/online.json").read_text())
EPISODES = json.loads((TASK / "tests/hidden/episodes.json").read_text())["episodes"]
CELL = ("harness_env.py", "harness_geom.py", "harness_look.json", "harness_looks.py", "harness_parts.py",
        "harness_render.py", "harness_scene.py", "harness_sim.py")
COMMISSIOND = TASK / "environment/commission_service/commissiond.py"


def _module(name, path):
    spec = importlib.util.spec_from_file_location(name, str(path))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


GS = _module("cable_routing_graded_service", ONLINE_DIR / "graded_service.py")
V = _module("cable_routing_dual_verify", TASK / "tests/verify.py")


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def function_body(path, name):
    src = Path(path).read_text()
    fn = [n for n in ast.parse(src).body if isinstance(n, ast.FunctionDef) and n.name == name]
    assert len(fn) == 1, (path, name)
    return ast.get_source_segment(src, fn[0]).split('"""')[-1]       # the code after the docstring


class Pins(unittest.TestCase):
    def test_the_service_runs_the_graders_cell(self):
        self.assertEqual(sorted(SERVICE["cell_sha256"]), sorted(CELL))
        for name in CELL:
            self.assertEqual(SERVICE["cell_sha256"][name], sha256(TASK / "tests" / name), name)
            self.assertEqual(sha256(TASK / "environment/commission_service" / name), sha256(TASK / "tests" / name), name)
        setup = (TASK / "environment/setup/setup.sh").read_text()
        listed = re.search(r"for f in (harness_sim\.py.*?); do", setup, re.S).group(1).replace("\\\n", " ").split()
        self.assertEqual(sorted(listed), sorted(CELL))
        self.assertIn('install -o root -g cablegrade -m 0640 "/opt/harness-commission/$f" "/opt/arb-online/cell/$f"', setup)
        self.assertIn('install -o root -g cablegrade -m 0640 "$f" "/opt/arb-online/render/$(basename "$f")"', setup)
        self.assertEqual(SERVICE["cell_dir"], "/opt/arb-online/cell")
        self.assertEqual(SERVICE["env"]["HARNESS_RENDER_DIR"], "/opt/arb-online/render")

    def test_the_graded_board_is_a_member_of_the_hidden_set(self):
        self.assertEqual(int(EPISODES[EPISODE["index"]]["seed"]), EPISODE["seed"])
        self.assertEqual(EPISODE["episode"], "hidden-%02d" % EPISODE["index"])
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
        self.assertEqual(int(re.search(r"^timeout_sec\s*=\s*(\d+)", verifier, re.M).group(1)), 13200)   # main's
        self.assertIn('artifacts = ["/home/user/submission", "/var/lib/arb-online"]', toml)
        offline = (TASK / "tests/offline_verify.py").read_text()
        self.assertIn("MAX_SUBMISSION_BYTES = 200 * 1024 * 1024", offline)
        self.assertIn("MAX_SUBMISSION_FILES = 5000", offline)
        self.assertEqual((SERVICE["snapshot_max_bytes"], SERVICE["snapshot_max_files"]), (200 * 1024 * 1024, 5000))
        self.assertEqual(SERVICE["record_dir"], V.ONLINE_DIR)
        self.assertEqual(os.path.join(SERVICE["record_dir"], SERVICE["snapshot_name"]), V.SNAPSHOT)
        self.assertEqual(GS.DEFAULTS["calls_log_cap_bytes"], V.MAX_CALLS_BYTES)
        env = (TASK / "tests/harness_env.py").read_text()
        self.assertIn("MAX_STEPS = %d " % GS.MAX_STEPS, env)

    def test_the_anchors(self):
        offline = json.loads((TASK / "tests/anchor_offline.json").read_text())
        self.assertEqual((offline["metric"], offline["value"], offline["full_at"]), ("mean_route_credit", 1.0, 1.0))
        dual = json.loads((TASK / "tests/anchor.json").read_text())
        self.assertEqual((dual["metric"], dual["direction"], dual["full_at"]),
                         ("dual_mode_score", "higher", offline["full_at"]))
        self.assertTrue(0.0 < dual["value"] <= 1.0)
        online = json.loads((TASK / "tests/anchor_online.json").read_text())
        self.assertEqual((online["metric"], online["direction"], online["full_at"]),
                         ("mean_route_credit", "higher", offline["full_at"]))
        self.assertTrue(0.0 < online["value"] <= 1.0)

    def test_scores_are_as_measured(self):
        src = (TASK / "tests/verify.py").read_text()
        self.assertIn('measured_rewards(combined, metric_name="dual_mode_score"', src)
        self.assertIn("combined = (off_measured + on_measured) / 2.0", src)
        for word in ("ratio_rewards", "full_at", "cap=", '["ratio"]'):
            self.assertNotIn(word, src)

    def test_the_service_and_the_verifier_fingerprint_the_cell_alike(self):
        self.assertEqual(function_body(ONLINE_DIR / "graded_service.py", "cell_fingerprint"),
                         function_body(TASK / "tests/verify.py", "cell_fingerprint"))
        obs = {"t": 3, "q": [0.1] * 7, "dq": [0.0] * 7, "tcp": {"pos": [0.4, 0.0, 0.3], "quat": [1, 0, 0, 0]},
               "gripper_width": 0.08, "wrench": {"force": [1, 2, 3]}, "job": {}}
        truth = {"cable": [[0.1, 0.2, 0.012]] * 41, "tension_mean": 0.3, "boot_stretch": 0.0001, "damaged": False}
        self.assertEqual(GS.cell_fingerprint(obs, truth), V.cell_fingerprint(obs, truth))
        noisier = dict(obs, wrench={"force": [9, 9, 9]})          # the wrench's noise is not in it
        self.assertEqual(GS.cell_fingerprint(noisier, truth), GS.cell_fingerprint(obs, truth))
        moved = dict(truth, cable=[[0.1, 0.2, 0.0120001]] + truth["cable"][1:])
        self.assertNotEqual(GS.cell_fingerprint(obs, moved), GS.cell_fingerprint(obs, truth))

    def test_the_agents_client(self):
        client = (TASK / "environment/setup/payload/commission/client.py").read_text()
        self.assertIn('GRADED_SOCKET = "%s"' % SERVICE["socket"], client)
        self.assertIn("    def start(self):\n", client)            # no token option (the oracle speaks the wire)
        self.assertNotIn("token", client)
        self.assertIn("practice_closed", client)
        bench = (TASK / "environment/setup/payload/commission/run_bench.py").read_text()
        self.assertIn('ap.add_argument("--graded"', bench)
        self.assertIn("useradd --system --user-group --no-create-home --home-dir /nonexistent --shell "
                      "/usr/sbin/nologin " + SERVICE["user"], (TASK / "environment/Dockerfile").read_text())


class PracticeCloses(unittest.TestCase):
    def setUp(self):
        self.src = COMMISSIOND.read_text()

    def test_the_commissioning_service_watches_the_graded_start(self):
        self.assertIn('"HARNESSBENCH_GRADED_FLAG", "%s")' % SERVICE["practice_flag"], self.src)
        self.assertIn('self.send(rid, error="practice_closed", detail=PRACTICE_CLOSED)', self.src)
        self.assertIn('"practice_closed": practice_closed()', self.src)            # the status file says so
        read = self.src[self.src.index("    def read(self):"):self.src.index("    def send(")]
        self.assertIn("min(left, FLAG_POLL_S)", read)                             # at least once a second
        self.assertIn("self.end_practice()", read)
        serve = self.src[self.src.index("    def serve(self):"):self.src.index("def main():")]
        self.assertLess(serve.index("if practice_closed():"), serve.index("if method not in PUBLIC"))
        tree = ast.parse(self.src)
        fn = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "practice_closed"][0]
        ns = {"os": os}
        exec(compile(ast.Module(body=[fn], type_ignores=[]), "practice_closed", "exec"), ns)
        with tempfile.TemporaryDirectory() as tmp:
            ns["GRADED_FLAG"] = os.path.join(tmp, "flags", "started")
            self.assertFalse(ns["practice_closed"]())
            os.mkdir(os.path.join(tmp, "flags"))
            open(ns["GRADED_FLAG"], "w").close()
            self.assertTrue(ns["practice_closed"]())

    def test_setup_starts_the_graded_service_first(self):
        setup = (TASK / "environment/setup/setup.sh").read_text()
        self.assertLess(setup.index("graded_service.py"), setup.index("commissiond.py"))
        self.assertIn("runuser -u harnessbench -- test -d /run/harnesscell-graded/flags", setup)
        self.assertEqual(os.path.dirname(os.path.dirname(SERVICE["practice_flag"])), os.path.dirname(SERVICE["socket"]))


class Instruction(unittest.TestCase):
    def test_both_items_the_freeze_and_mains_sentences(self):
        text = " ".join((TASK / "instruction.md").read_text().split())
        for words in ("two items, equally weighted", "**The freeze.**", "prep_window_closed", "practice_closed",
                      "up to 3 hours", "stopped 5 hours", "connect_graded", "run_bench.py --graded --start",
                      "a connection that sends nothing for 900 s is closed", "each its measured score",
                      "no budget of your own time and no price per picture",
                      "it holds its pose when you send zeros"):           # main's sentence, kept as it is
            self.assertIn(words, text)
        for false in ("not graded", "scores nothing", "late finish", "for everything",
                      "when the session ends is graded"):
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
        entries, nfiles, nbytes, problems = V.snapshot_listing(str(snap))
        self.assertEqual(problems, [])
        self.assertEqual((V.snapshot_digest(entries), nfiles, nbytes), (res["sha256"], res["files"], res["bytes"]))

    def test_over_a_cap_nothing_is_copied(self):
        _program(self.root)
        for caps in ({"snapshot_max_files": 2}, {"snapshot_max_bytes": 1000}, {"snapshot_max_entries": 3},
                     {"snapshot_max_depth": 0}):
            cfg = _cfg(self.root, **caps)
            res = GS.snapshot_submission(cfg, os.getuid())
            self.assertEqual(res["status"], "too_large", caps)
            self.assertFalse((Path(cfg["record_dir"]) / "submission_snapshot").exists(), caps)

    def test_a_missing_folder_freezes_an_empty_program(self):
        res = GS.snapshot_submission(_cfg(self.root), os.getuid())
        self.assertEqual((res["status"], res["files"], res["sha256"]), ("ok", 0, V.snapshot_digest([])))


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

    def test_the_record(self):
        p = self.root / "record.json"
        self.assertEqual(V.load_record(str(p)), (None, "missing"))
        p.write_text(json.dumps(_record()))
        rec, why = V.load_record(str(p))
        self.assertIsNone(V.check_record(rec, ONLINE))
        self.assertEqual(V.record_state(rec, why, ONLINE), "started")
        for bad in ({"task": "other"}, {"episode": "hidden-99"}, {"seed_sha256": "0" * 64}, {"format": "x"}):
            self.assertIsNotNone(V.check_record(_record(**bad), ONLINE), bad)
            self.assertEqual(V.record_state(_record(**bad), None, ONLINE), "invalid", bad)
        self.assertIn("never started", V.check_record(_record(started=False), ONLINE))
        p.write_text('{"episode_score": NaN}')
        self.assertEqual(V.load_record(str(p)), (None, "not valid JSON"))

    def test_the_program_graded(self):
        _program(self.root)
        cfg = _cfg(self.root)
        res = GS.snapshot_submission(cfg, os.getuid())
        snap = Path(cfg["record_dir"]) / "submission_snapshot"
        fields = {"snapshot_status": res["status"], "snapshot_files": res["files"], "snapshot_bytes": res["bytes"],
                  "snapshot_sha256": res["sha256"]}
        self.assertEqual(V.freeze_decision(_record(**fields), "started", None, root=str(snap)),
                         ("graded_start", fields, None))
        self.assertEqual(V.freeze_decision(None, "missing", None, root=str(snap)), (None, {}, None))
        for status in ("too_large", "failed", "pending"):
            frozen_by, _f, why = V.freeze_decision(_record(snapshot_status=status), "started", None, root=str(snap))
            self.assertTrue(frozen_by and why, status)
        (snap / "main.py").write_text("changed after the freeze\n")
        with self.assertRaises(SystemExit):
            V.freeze_decision(_record(**fields), "started", None, root=str(snap))

    def test_the_call_log(self):
        p = self.root / "calls.jsonl"
        self.assertEqual(V.read_calls(str(p)), [])
        lines = [json.dumps({"n": k + 1, "a": [0.0, 0.0, -0.001, 0.0, 0.0, 0.0, -1.0, 0], "s": "%064d" % k, "d": False})
                 for k in range(3)]
        p.write_text("\n".join(lines) + "\n")
        self.assertEqual([c["n"] for c in V.read_calls(str(p))], [1, 2, 3])
        p.write_text("\n".join(lines) + '\n{"n": 4, "a": [0.0')              # a last line cut off: left out
        self.assertEqual(len(V.read_calls(str(p))), 3)
        p.write_text(lines[0] + "\n" + lines[2] + "\n")                      # a step missing: a task error
        with self.assertRaises(SystemExit):
            V.read_calls(str(p))

    def test_the_graded_board_is_taken_from_the_graders_file(self):
        self.assertEqual(V.graded_board(ONLINE), EPISODE["seed"])
        with self.assertRaises(SystemExit):
            V.graded_board(dict(ONLINE, draw=dict(ONLINE["draw"], index=(ONLINE["draw"]["index"] + 1) % 20)))


# ---------------------------------------------------------------------------------------------- the cell on stand-ins
class _Crashed(Exception):
    pass


class _Proc:
    """harness_sim.EpisodeProcess as far as the service's cell uses it."""

    def __init__(self, render=True, env=None, fail=None):
        self.t, self.fail, self.job, self.closed, self.finished = 0, fail, None, False, False

    def reset(self, value, n_fixtures=None):
        self.job = {"fixtures": []}
        return {"t": 0, "q": [0.0] * 7}

    def step(self, action):
        if self.fail == "crash":
            raise _Crashed("the episode's process ended by itself")
        if len(action) == 9 and action[8] == 1:
            self.finished = True
            return {"t": self.t}, True
        self.t += 1
        return {"t": self.t, "q": [0.0] * 7}, self.t >= 3

    def truth(self):
        return {"cable": [[0.0, 0.0, 0.012]], "tension_mean": 0.1, "boot_stretch": 0.0, "damaged": False}

    def finish(self):
        return {"credit": 1.0, "prefix_credit": 1.0, "routed": 3, "fixtures": 3, "damaged": False, "unstable": False,
                "handed_over": self.finished, "steps": self.t, "checks": []}

    def close(self):
        self.closed = True


def _S(fail=None):
    class S:
        CellCrashed = _Crashed

        @staticmethod
        def EpisodeProcess(render=True, env=None):
            return _Proc(render, env, fail)

        @staticmethod
        def valid_action(a):
            return isinstance(a, list) and len(a) in (8, 9) and all(
                isinstance(x, (int, float)) and not isinstance(x, bool) for x in a) and a[7] in (0, 1, 2, 3)

        @staticmethod
        def images_asked(a):
            return bin(int(a[7])).count("1")
    return S


class CellOnStandIns(unittest.TestCase):
    def test_steps_their_log_entries_and_the_end(self):
        c = GS.CableCell(_S(), 5, {})
        self.assertEqual(c.first_observation()["job"], {"fixtures": []})
        for bad in ([0] * 7, [0] * 7 + [4], "x", [0] * 6 + [True, 0]):
            self.assertIsNone(c.check(bad), bad)
        self.assertEqual(c.refused, 4)
        res, entry = c.step(c.check([0.0, 0.0, -0.001, 0.0, 0.0, 0.0, -1.0, 3]))
        self.assertEqual((res["done"], entry["d"], c.images), (False, False, 2))
        self.assertEqual(entry["s"], GS.cell_fingerprint(res["obs"], c.ep.truth()))
        self.assertEqual(c.score(), 0.0)                              # judged only at the end
        res, entry = c.step(c.check([0.0] * 6 + [-1.0, 0, 1]))       # the hand-over ends it
        self.assertEqual((res["done"], entry["d"]), (True, True))
        self.assertEqual((c.finalize()["credit"], c.score(), c.metrics()["handed_over"]), (1.0, 1.0, 1.0))
        self.assertIn("handed over", c.end_text())

    def test_the_oracles_observations_carry_the_truth(self):
        c = GS.CableCell(_S(), 5, {})
        c.privileged = True
        self.assertIn("cable", c.first_observation()["truth"])
        res, _e = c.step(c.check([0.0] * 6 + [-1.0, 0]))
        self.assertIn("cable", res["obs"]["truth"])
        c.privileged = False
        res, _e = c.step(c.check([0.0] * 6 + [-1.0, 0]))
        self.assertNotIn("truth", res["obs"])

    def test_a_cell_that_ends_by_itself_is_the_cells_error(self):
        c = GS.CableCell(_S("crash"), 5, {})
        res, entry = c.step(c.check([0.0] * 6 + [-1.0, 0]))
        self.assertEqual((res["error"], entry), ("internal", None))
        self.assertTrue(c.error)
        self.assertEqual(c.metrics()["cell_error"], 1.0)


if __name__ == "__main__":
    unittest.main()
