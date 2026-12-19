"""Verify the fixed evaluation panel without importing or running submission code."""

import hashlib
import json
from pathlib import Path


TASK = Path(__file__).resolve().parents[1] / "tasks/space/satellite_servicing_refuel"
PINS = {
    "environment/commission_service/sat_sim.py": "c8eb4e2f54a303556d2f3dc6a6ff0fd053eb47d6f2bd2bcae86e1b6839cadfb0",
    "solution/oracle/sat_sim.py": "c8eb4e2f54a303556d2f3dc6a6ff0fd053eb47d6f2bd2bcae86e1b6839cadfb0",
    "tests/clients.json": "18888ef521435fe973521d5a1590cc2be99988e88ed966ec4aac7e11badd5809",
    "tests/episode.py": "c89fcb2b6f3a2f4ba7b57318401958cdce760a9f0bf89dcd5385c5e056cae7d3",
    "tests/grader_config.json": "ab63ed863eaa612d35bb9a911b53b0a8e6c7ee6c4e2292f50e7f6f0a5ce0fbfa",
    "tests/hidden/candidates.json": "f5f3a73114ffa318177e40e55c66e2aab4756898f18b2a088cebc462748dc9ce",
    "tests/hidden/episode_selection.json": "a80fd4624abf90095956a5f6cf85c6cc0687dbad0eae7725192756db04edf45c",
    "tests/hidden/episodes.json": "b609a47e483ff1b6b125ccfd223f9922243e0c54d13bf7741af0f5389fc9cc41",
    "tests/hidden/oracle_token.sha256": "09d148b218a85497d5723e32b41f3f556732d034b96ac5773929c9e961325402",
    "tests/hidden/rehearsal.json": "3bdcb5b59285b72772ecefb386a6c818ccaabbaf2be989c90efe1829059a401b",
    "tests/nonet_exec.py": "793a647065d7f27ee4469e4f0a7cdab9a983f2bd40e646aecfe1403fce3fd7a5",
    "tests/numerics.json": "c4431d550a3f6f3454d4d054f5e3b02bff99c49f33635103807c1a944cdd88af",
    "tests/numerics_check.py": "25da86d64568c0b863d5afe7a72ca7b002ac2539aa0f67887c834b410f87676f",
    "tests/review/cohort.py": "d99d80f2f3f7247978c76c688ac557c266f90e19ec064e1f25d136633294c97a",
    "tests/review/make_sets.py": "86d57ea1f6e0b06c140bbf08ec9d8a5e831cb948d951ba7ab5f0e68e975693e8",
    "tests/review/select_set.py": "f83de6c7914eeeab771f9fedbcd1594578bbbb428d8e9debfa816dedb1aac23d",
    "tests/review/selection_rule.md": "07e0d2ead026f77c8b46912df91dc549008b53f9b07c8de2a4bf31eeb3a44f18",
    "tests/sat_env.py": "bb4fff60355861c017ffa1c2bb0e72991e104e0ca38c733f686956c72a28faea",
    "environment/commission_service/sat_env.py": "bb4fff60355861c017ffa1c2bb0e72991e104e0ca38c733f686956c72a28faea",
    "tests/sat_grade.py": "916c868c643a15ee77d36ef07d648ec7ec0b470f79ca1f11f502d8a2c8d05d01",
    "tests/sat_sim.py": "c8eb4e2f54a303556d2f3dc6a6ff0fd053eb47d6f2bd2bcae86e1b6839cadfb0",
    "tests/verify.py": "f919eb3edf8893bf4d07700b5e283c6571d2ce50580e179afb1c38d250488e58",
}


def _check_panel(task):
    for name, digest in PINS.items():
        p = task / name
        assert not p.is_symlink(), name
        assert hashlib.sha256(p.read_bytes()).hexdigest() == digest, name
    rule = task / "tests/review/selection_rule.md"
    rule_hash = hashlib.sha256(rule.read_bytes()).hexdigest()
    cfg = json.loads((task / "tests/grader_config.json").read_text())
    record = json.loads((task / "tests/hidden/episode_selection.json").read_text())
    assert record["rule_sha256"] == rule_hash
    pool = json.loads((task / "tests/hidden/candidates.json").read_text())
    rehearsal = json.loads((task / "tests/hidden/rehearsal.json").read_text())
    assert pool["rule_sha256"] == rehearsal["rule_sha256"] == rule_hash
    combined = pool["candidates"] + rehearsal["candidates"]
    assert len({r["geometry"] for r in combined}) == len(combined)
    assert len({r[k] for r in combined for k in ("seed", "unit_seed")}) == 2 * len(combined)
    episodes = json.loads((task / "tests/hidden/episodes.json").read_text())["episodes"]
    units = json.loads((task / "tests/clients.json").read_text())["units"]
    assert cfg.get("episodes_per_unit", 1) == 1
    assert len(episodes) == len(units) == record["n"] == 10
    winners = [r["index"] for r in record["candidates"] if r["credit"] == 1][:10]
    assert [r["index"] for r in record["candidates"] if r["kept"]] == winners
    assert sorted(row["candidate"] for row in record["graded_order"]) == winners
    for item, row in zip(episodes, record["graded_order"], strict=True):
        source = pool["candidates"][row["candidate"]]
        assert item["unit"] == row["unit"] and item["seed"] == source["seed"]
        assert units[row["unit"]] == source["values"]


def test_fixed_evaluation_set():
    _check_panel(TASK)
