"""Verify the fixed evaluation panel without importing or running submission code."""

import hashlib
import json
from pathlib import Path


TASK = Path(__file__).resolve().parents[1] / "tasks/arm/server_hot_swap_maintenance"
PINS = {
    "tests/episode.py": "439f066e83e956ce815ddee8a80caced2900d0c535f769495e6e29380128d890",
    "tests/grader_config.json": "b947029dac4b22716cec25221302bc7d86ee76b7fe9bca069e507ef625b75efa",
    "tests/hidden/candidates.json": "3c8d21eb916bf10d68ab3bf40b08388aaf5f50502d1f0280cc95485fb80d999f",
    "tests/hidden/episode_selection.json": "a1a3b9e8dddd9a68c3755a536ff23ba32def6a931192eb6f27c0fe571d467feb",
    "tests/hidden/episodes.json": "4d6d30abbcbb2ad05cef0f3f2b2dd484787ba4a1423a0c1a207ea0d4bcfd398b",
    "tests/hidden/oracle_token.sha256": "083e9b2503c1617843091855ebd80900d527ae2b30ab9c98b7a63b550edb7746",
    "tests/hidden/previous_rehearsal.json": "99a8215c3292f3d9544c69da8430955f3fb475a51a1f7cbb101d0a59a0ccec0d",
    "tests/hidden/rehearsal.json": "1d21a4a9ed067f7c9f626ccaccedc077c2cb86d5d535bf9ea3047fef87da0501",
    "tests/nonet_exec.py": "793a647065d7f27ee4469e4f0a7cdab9a983f2bd40e646aecfe1403fce3fd7a5",
    "tests/numerics.json": "cefe574ad322d41ca4beddc88a161dde8e9cd566fa0c507274043749de166f95",
    "tests/numerics_check.py": "eb9871739123e229ebbf4bb5ca0e238d03efd9d5516e499af50a9e967b8c9214",
    "tests/review/cohort.py": "155a9d4bf1ccb27fba961927a032cd459421a8040a6689a92ac7d222918009bc",
    "tests/review/make_sets.py": "f0477947da94dcdd753b050284decdbce90aad77074b2515f4e0d955eb775b0a",
    "tests/review/select_set.py": "acf22a82ccad779cc2294ab64112498a36f4e591145210199e29e99ad207a268",
    "tests/review/selection_rule.md": "f6157a838103be702676bce7a18a08f6fbd9b3c2d5ee8afdd1271b83c31a1092",
    "tests/srv_env.py": "503f119535bb2266717918d6e4ab4360dfd54db49be10dd5b5c645c108ef84ee",
    "tests/srv_grade.py": "17d0cc48d583c4e882d4adabe730d58cdc3681dd6355b8c9dec8d903676bc8b2",
    "tests/srv_look.json": "ad23365dc69d68e96c21d2018a618dedf52f374cb9cf5f320cfa3f067cdad8d0",
    "tests/srv_render.py": "484085e7302f2c748e8171d39682ca0838137b77826e7052bb8698ec2fcde200",
    "tests/srv_sim.py": "0fc39d8f77c107d1a04611044a069c5a8da57504c87aa431f9be1ac5482d1838",
    "tests/units.json": "0c22dfa51bdc6e8ba9491561f95abdfe2036007c03bbbdb6d9797667fc8d71bc",
    "tests/verify.py": "982e49cd132d1a194e403f9bd55a09c952786cf0a28ce995a2322088a99c9ff9",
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
    units = json.loads((task / "tests/units.json").read_text())["units"]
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
