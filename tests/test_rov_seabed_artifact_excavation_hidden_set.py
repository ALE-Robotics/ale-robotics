"""Verify the fixed evaluation panel without importing or running submission code."""

import hashlib
import json
from pathlib import Path


TASK = Path(__file__).resolve().parents[1] / "tasks/underwater/rov_seabed_artifact_excavation"
PINS = {
    "tests/episode.py": "2cf8ed1625a6759f07fc191ea340a599309a2acbd9dbe4ded39af9fb645b376e",
    "tests/grader_config.json": "b947029dac4b22716cec25221302bc7d86ee76b7fe9bca069e507ef625b75efa",
    "tests/hidden/candidates.json": "77bc59a7f4c4def6bc45fd1a42b15d15925c5b2051bad77d23d5334ca99a2827",
    "tests/hidden/episode_selection.json": "3dfb366a2bc46e30942f51a92bc7502b1ba3d9f186a98476e890a44c6e2a095d",
    "tests/hidden/episodes.json": "cbed547f55237401be41a9ea50c198c525546c7e33a6395abcaa92f12fe41d6a",
    "tests/hidden/oracle_token.sha256": "69ee93103617bb73dc07ccb1e36431d58b316863f83ea7b820fecd8f4f190959",
    "tests/hidden/rehearsal.json": "b408578ad3244f1f6d42b9ac8ee983d39d3a54565988859a71a779dc3068ad98",
    "tests/nonet_exec.py": "793a647065d7f27ee4469e4f0a7cdab9a983f2bd40e646aecfe1403fce3fd7a5",
    "tests/numerics.json": "edfeaf162b609a655d61512a53bd47a901a57a02b2040606009211e5ae8a0ea3",
    "tests/numerics_check.py": "48318b5179e13049db127a9637f41689bb41b6ffd68c1e2dfd98996409a313e4",
    "tests/review/cohort.py": "2d5b814c5aa997e731fabc1299b425204f4fbc7acca2a7e73e2176f40a7de99c",
    "tests/review/make_sets.py": "5d493728b9cbca6991dd2c41330a9ffe5db268b150c45c70ef52e8b922247f34",
    "tests/review/select_set.py": "2a2dd9b766c005915c9f00da8171d6c010c50b4a1d5436b42546c0bd734882fc",
    "tests/review/selection_rule.md": "eee1c08e91b29624bfbe86182edd6efadc8e86239151c28310a034fb3def63a3",
    "tests/rov_env.py": "60d4cf53ea3ed1496434bd2d005130a0ccb8a6d7b12615c74f4c5f32ddf8810f",
    "tests/rov_grade.py": "a4a3a3f865915bac0ca3ccc0bad791b931ecce0794ed0ef9b595b5e501e5d572",
    "tests/rov_sim.py": "59be0c2c93ea38e1b3cb14fa2bf1a3f9d1fb9cd274c6fdbfd199c33d67179fd2",
    "tests/sites.json": "c8a1e44b7a3d7c85bdf187e6fc5c5bf0750da81e1314e846145b06aa8a93795c",
    "tests/verify.py": "e9d4c51b666332a43d3066940715b73a8a779a43a10301d411ac7067e56294da",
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
    units = json.loads((task / "tests/sites.json").read_text())["units"]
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
