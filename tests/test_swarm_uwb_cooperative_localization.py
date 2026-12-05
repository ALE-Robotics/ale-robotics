"""swarm_uwb_cooperative_localization: guard tests for the frozen hidden set, privileged token,
cross-CPU numerics pin, survivor freezing, and hostile CSV handling.

Stdlib only: runs without numpy, scipy, Docker, or network, and writes no `__pycache__` into the
task folder.
"""

import ast
import hashlib
import hmac
import json
import math
import os
import signal
import stat
import subprocess
import tempfile
import time
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TASK = ROOT / "tasks" / "swarm" / "swarm_uwb_cooperative_localization"
TESTS = TASK / "tests"
SOLUTION = TASK / "solution"
ENV_DIR = TASK / "environment"
PAYLOAD = ENV_DIR / "setup" / "payload"

EXPECTED_PIN = {
    "OPENBLAS_CORETYPE": "Haswell",
    "OPENBLAS_L2_SIZE": "256",
    "OPENBLAS_NUM_THREADS": "1",
    "OMP_NUM_THREADS": "1",
    "MKL_NUM_THREADS": "1",
    "NPY_DISABLE_CPU_FEATURES": "AVX512F AVX512CD AVX512_KNL AVX512_KNM AVX512_SKX AVX512_CLX AVX512_CNL AVX512_ICL",
}


class _FakeGrid(object):
    def __init__(self, shape):
        self.shape = shape
        self.data = {}

    def __setitem__(self, key, val):
        self.data[key] = tuple(val)


class _FakeNp(object):
    nan = float("nan")

    @staticmethod
    def full(shape, fill_value):
        return _FakeGrid(shape)


class Failed(Exception):
    pass


def _load_verify_parts(stage_override=None, live_pids=None, kill_fn=None):
    src = (TESTS / "verify.py").read_text(encoding="utf-8")
    tree = ast.parse(src)
    wanted_assigns = {
        "NUMERICS_PIN", "CAP_M", "ZERO_RMSE_M", "MAX_OUTPUT_BYTES", "MAX_FIELD_CHARS",
        "SET_FORMAT", "PAYLOAD_SEEDS", "REHEARSAL_SEED_RANGE",
    }
    wanted_funcs = {
        "child_env", "_proc_state", "_live_uid_pids", "stop_account",
        "oracle_token_ok", "load_hidden_set", "read_estimates",
    }
    body = []
    for node in tree.body:
        if isinstance(node, ast.Assign):
            names = {t.id for t in node.targets if isinstance(t, ast.Name)}
            if names & wanted_assigns:
                body.append(node)
        elif isinstance(node, ast.FunctionDef) and node.name in wanted_funcs:
            body.append(node)

    def _fail(msg):
        raise Failed(msg)

    def _require(cond, msg):
        if not cond:
            raise Failed(msg)

    class _OsProxy(types.ModuleType):
        def __init__(self):
            super().__init__("os")

        def __getattr__(self, name):
            if name == "kill" and kill_fn is not None:
                return kill_fn
            return getattr(os, name)

    ns = {
        "csv": __import__("csv"),
        "errno": __import__("errno"),
        "hashlib": hashlib,
        "hmac": hmac,
        "json": json,
        "math": math,
        "os": _OsProxy(),
        "signal": signal,
        "stat": stat,
        "sys": __import__("sys"),
        "time": time,
        "np": _FakeNp,
        "fail": _fail,
        "require": _require,
        "stage_dir": lambda: str(stage_override or TESTS),
    }
    exec(compile(ast.Module(body=body, type_ignores=[]), str(TESTS / "verify.py"), "exec"), ns)
    if live_pids is not None:
        ns["_live_uid_pids"] = live_pids
    return ns


class HiddenSetTests(unittest.TestCase):
    def test_frozen_set_and_selection_integrity(self):
        flights_path = TESTS / "hidden" / "flights.json"
        sel_path = TESTS / "hidden" / "selection.json"
        prereg_path = TESTS / "review" / "PREREG.md"
        world_path = TESTS / "world.py"

        flights_bytes = flights_path.read_bytes()
        flights_doc = json.loads(flights_bytes.decode("utf-8"))
        sel_doc = json.loads(sel_path.read_text(encoding="utf-8"))
        prereg_sha = hashlib.sha256(prereg_path.read_bytes()).hexdigest()
        world_sha = hashlib.sha256(world_path.read_bytes()).hexdigest()

        self.assertEqual(flights_doc["format"], "swarm_uwb_hidden_flights/1")
        self.assertEqual(flights_doc["prereg_sha256"], prereg_sha)
        self.assertEqual(flights_doc["world_sha256"], world_sha)
        self.assertEqual(sel_doc["format"], "swarm_uwb_selection/1")
        self.assertEqual(sel_doc["mode"], "os_entropy")
        self.assertEqual(sel_doc["prereg_sha256"], prereg_sha)
        self.assertEqual(sel_doc["world_sha256"], world_sha)
        self.assertEqual(sel_doc["flights_sha256"], hashlib.sha256(flights_bytes).hexdigest())

        entries = flights_doc["flights"]
        self.assertEqual(len(entries), 3)
        by_id = {c["id"]: c for c in sel_doc["candidates"]}
        seeds = set()
        fshas = set()
        for idx, item in enumerate(entries):
            self.assertEqual(item["cell"], idx)
            seed = item["seed"]
            self.assertIs(type(seed), int)
            self.assertTrue((1 << 32) <= seed < (1 << 62))
            self.assertNotIn(seed, {11, 22, 33})
            self.assertFalse(1000 <= seed < 1100)
            self.assertRegex(item["flight_sha256"], r"\A[0-9a-f]{64}\Z")
            seeds.add(seed)
            fshas.add(item["flight_sha256"])

            cand = by_id[item["cand_id"]]
            self.assertEqual(cand["selection"], "kept")
            self.assertEqual(cand["cell"], idx)
            self.assertEqual(cand["seed"], seed)
            self.assertEqual(cand["flight_sha256"], item["flight_sha256"])
            self.assertEqual(cand["failed_clauses"], [])
            for prev in sel_doc["candidates"]:
                if prev["draw"] < cand["draw"] and prev["selection"] != "kept":
                    self.assertEqual(prev["selection"], "dropped")
                    self.assertTrue(prev["failed_clauses"])
        self.assertEqual(len(seeds), 3)
        self.assertEqual(len(fshas), 3)

    def test_tampering_with_hidden_set_fails_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            (tdir / "hidden").mkdir()
            (tdir / "world.py").write_bytes((TESTS / "world.py").read_bytes())
            doc = json.loads((TESTS / "hidden" / "flights.json").read_text(encoding="utf-8"))
            (tdir / "hidden" / "flights.json").write_text(json.dumps(doc), encoding="utf-8")
            ns = _load_verify_parts(stage_override=tdir)
            self.assertEqual(len(ns["load_hidden_set"]({"flights": 3})), 3)

            # Corrupt one byte of world.py -> must fail closed
            (tdir / "world.py").write_bytes((TESTS / "world.py").read_bytes() + b"\n")
            with self.assertRaises(Failed):
                ns["load_hidden_set"]({"flights": 3})


class PrivilegeAndIsolationTests(unittest.TestCase):
    def test_oracle_token_and_no_unprivileged_selfcal(self):
        self.assertFalse((SOLUTION / "oracle" / "selfcal.py").exists(),
                         "unprivileged selfcal.py must not exist in solution/")
        tok = (SOLUTION / "oracle_token").read_text(encoding="utf-8").strip()
        self.assertEqual(len(tok), 64)
        expected_sha = (TESTS / "hidden" / "oracle_token.sha256").read_text(encoding="utf-8").strip()
        self.assertEqual(hashlib.sha256(tok.encode("ascii")).hexdigest(), expected_sha)

        ns = _load_verify_parts()
        with tempfile.TemporaryDirectory() as sub:
            sub_p = Path(sub)
            self.assertFalse(ns["oracle_token_ok"](str(sub_p)))
            (sub_p / ".oracle_token").write_text("", encoding="utf-8")
            self.assertFalse(ns["oracle_token_ok"](str(sub_p)))
            (sub_p / ".oracle_token").write_text("0" * 64 + "\n", encoding="utf-8")
            self.assertFalse(ns["oracle_token_ok"](str(sub_p)))
            (sub_p / ".oracle_token").write_text(tok + "\n", encoding="utf-8")
            self.assertTrue(ns["oracle_token_ok"](str(sub_p)))
            (sub_p / ".oracle_token").unlink()
            target = sub_p / "other.txt"
            target.write_text(tok + "\n", encoding="utf-8")
            (sub_p / ".oracle_token").symlink_to(target)
            self.assertFalse(ns["oracle_token_ok"](str(sub_p)))

    def test_no_secret_or_seed_in_visible_files(self):
        tok = (SOLUTION / "oracle_token").read_text(encoding="utf-8").strip()
        flights_doc = json.loads((TESTS / "hidden" / "flights.json").read_text(encoding="utf-8"))
        forbidden = [tok] + [str(f["seed"]) for f in flights_doc["flights"]]
        visible = [TASK / "instruction.md", ENV_DIR / "Dockerfile"] + [
            p for p in PAYLOAD.rglob("*") if p.is_file()
        ]
        for path in visible:
            text = path.read_text(encoding="utf-8", errors="replace")
            for secret in forbidden:
                self.assertNotIn(secret, text, "{} leaked into {}".format(secret[:8], path))


class NumericsPinTests(unittest.TestCase):
    def test_pins_match_across_image_and_grader(self):
        ns = _load_verify_parts()
        self.assertEqual(ns["NUMERICS_PIN"], EXPECTED_PIN)
        env = ns["child_env"]("/home/user", "user", "/tmp/work")
        for k, v in EXPECTED_PIN.items():
            self.assertEqual(env[k], v)
        self.assertNotIn("ALE_STAGE_DIR", env)

        dockerfile = (ENV_DIR / "Dockerfile").read_text(encoding="utf-8")
        for k, v in EXPECTED_PIN.items():
            self.assertIn(k, dockerfile)
            self.assertIn(v, dockerfile)
        self.assertIn("numerics_pin.pth", dockerfile)
        self.assertIn("WORKDIR /", dockerfile)

        num = json.loads((TESTS / "numerics.json").read_text(encoding="utf-8"))
        self.assertEqual(num["numpy"], "2.2.6")
        self.assertGreaterEqual(len(num["math"]), 8)


class SurvivorAndReaderTests(unittest.TestCase):
    def test_survivor_frozen_not_fatal(self):
        proc = subprocess.Popen(["sleep", "60"])
        self.addCleanup(lambda: (
            os.kill(proc.pid, signal.SIGCONT) if proc.poll() is None else None,
            proc.kill(),
            proc.wait(),
        ))
        kill_fn = lambda pid, sig: None if sig == signal.SIGKILL else os.kill(pid, sig)
        ns = _load_verify_parts(
            live_pids=lambda uid: [proc.pid] if proc.poll() is None else [],
            kill_fn=kill_fn,
        )
        frozen = ns["stop_account"](99999)
        self.assertEqual(frozen, {proc.pid})

    def test_hostile_csv_never_crashes_reader(self):
        ns = _load_verify_parts()
        with tempfile.TemporaryDirectory() as tmp:
            odir = Path(tmp) / "out"
            odir.mkdir()
            csv_p = odir / "trajectories.csv"
            csv_p.write_text(
                "t_s,drone,x_m,y_m,z_m\n"
                "nan,0,1.0,2.0,3.0\n"
                "inf,0,1.0,2.0,3.0\n"
                "0.0,inf,1.0,2.0,3.0\n"
                "0.0,1e309,1.0,2.0,3.0\n"
                "0.0,0.5,1.0,2.0,3.0\n"
                "0.0,0,nan,2.0,3.0\n"
                "0.10,2,4.0,5.0,1.5\n",
                encoding="utf-8",
            )
            est, status = ns["read_estimates"](str(odir), 1500, 8)
            self.assertEqual(status, "ok")
            self.assertEqual(est.data, {(2, 1): (4.0, 5.0, 1.5)})

            # Symlink trajectories.csv must be refused
            csv_p.unlink()
            other = Path(tmp) / "other.csv"
            other.write_text("t_s,drone,x_m,y_m,z_m\n0.0,0,1,2,3\n", encoding="utf-8")
            csv_p.symlink_to(other)
            est2, status2 = ns["read_estimates"](str(odir), 1500, 8)
            self.assertNotEqual(status2, "ok")
            self.assertEqual(est2.data, {})

    def test_as_measured_score_and_vendored_kit(self):
        ns = _load_verify_parts()
        self.assertEqual(ns["ZERO_RMSE_M"], 0.20)
        anc = json.loads((TESTS / "anchor.json").read_text(encoding="utf-8"))
        self.assertEqual(anc["metric"], "localization_score")
        self.assertEqual(anc["direction"], "higher")
        self.assertTrue(0.0 < float(anc["value"]) <= 1.0)
        self.assertTrue(0.0 < float(anc["full_at"]) <= 1.0)
        verify_src = (TESTS / "verify.py").read_text(encoding="utf-8")
        self.assertIn("measured_rewards", verify_src)
        self.assertNotIn("ratio_rewards", verify_src)
        self.assertNotIn('["ratio"]', verify_src)
        shared_kit = ROOT / "shared" / "robotics_grader"
        vendored_kit = TESTS / "robotics_grader"
        for src_p in sorted(shared_kit.glob("*.py")):
            self.assertEqual(src_p.read_bytes(), (vendored_kit / src_p.name).read_bytes(), src_p.name)


if __name__ == "__main__":
    unittest.main()
