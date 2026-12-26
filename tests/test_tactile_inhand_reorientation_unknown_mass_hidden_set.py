"""Check the fixed evaluation data and admission record without importing the task."""

import hashlib
import json
from pathlib import Path

TASK = Path(__file__).resolve().parents[1] / "tasks" / "hand/tactile_inhand_reorientation_unknown_mass"
PINS = {
    "tests/verify.py": "1fef4e2744699671d6ce42c0795e364a34f2f773cc36a0dda0e5d583e6bf64c3",
    "tests/offline_verify.py": "dda829b2286d1f4870daff10b1e89fc970b7a32be0eabd16d5c91dfd4eb0f8bf",
    "tests/anchor_offline.json": "4a3373c468ba238cfb74d9ced87ef2ab674443bb74dceea4ca8b1a896017a10a",
    "environment/setup/online/graded_service.py": "65732e6f93ef1c452814deacfeb0650fe28938c357a724197f35f4a27a254d91",
    "environment/setup/online/handcell/graded_hand.py": "54aeab8996039bb951ddd848e3e49cc0018f18ea66c2d1361a199674e26f01ef",
    "environment/setup/online/service.json": "b10771cddb98ca08f7118f99ad0f29c8f1b87d2e1a053ba11584ec488616a379",
    "tests/nonet_exec.py": "593d545820eeae2766b1abc8b0cb149e0cca9fb9e306a4e38fe5db3e27cd5c4d",
    "tests/numerics.json": "2b9174f48c6dcd1fde1b6b7b638aba8ae6ce6dc76e9ed72d4ddc36dfc02f21d7",
    "tests/submission_tree.py": "2ed9d6d7d586f24f2fdfb2e7225b64a154a1c74c9fed31aaf3a331bcc4d7847c",
    "environment/setup/payload/practice_grader/submission_tree.py": "2ed9d6d7d586f24f2fdfb2e7225b64a154a1c74c9fed31aaf3a331bcc4d7847c",
    "environment/training_ground/pool.json": "30014bfc597af5aa2fed8e56abd95f18277a514900ed7fa28c74223ff1c1162c",
    "tests/hidden/seeds.json": "509b11f1f3e6b452aab0698a3edd91c8ff4e2cf970d8adc817932ef93ea5ae83",
    "tests/hidden/selection.json": "34b76d8c573b3fe0cf398713d1e93f4a7448d783f046f885b44ee51f08687fba",
    "tests/inhandcell/__init__.py": "0f7c734aa074749979c890aa70753df275da915901e6221c8aa36226166ecf94",
    "tests/inhandcell/catalog.json": "250e0f08fe206fb623c1bf96f6e17ecb7a917b79a574be3bd0ec82e56672b984",
    "tests/inhandcell/catalog.py": "8808301eff429229c625c4dd8a61b2818042915daa14eb7fe861489e9ee8831c",
    "tests/inhandcell/cell.py": "0a011da68afe1ecaccda4bf809cdad5ee52f5b2a45fb146cb5c9311325c99aed",
    "tests/inhandcell/config.py": "1a3b78e54faed49200999ec36713a7fe7566b2b2475d9ffbcd412692140ce37f",
    "tests/inhandcell/massprops.py": "e63fdd53669970650875653e714fd0050879b79a64817c214bd153678689f07e",
    "tests/inhandcell/model.py": "cbf684148e132e2e97d1c1389897d33380adb68879e9d3af14455347650828cf",
    "tests/inhandcell/quat.py": "a745d6bfb7027414910942b012fe0302324f9d5e9989cd6b17f987c11b569fe8",
    "tests/inhandcell/sampling.py": "516253961f50919e07d811027b1505f957efeab8b396eb261ef385eb0c9af1f3",
    "tests/inhandcell/sensors.py": "ae15daed078c3dc124749edb78f2e2794dacb4767fd6f50f5643d923f58e6358",
    "tests/inhandcell/wire.py": "90c1683b90fbc9be409b9e35c88d2c94cce4f3f681f36dadf19438f9d9315751",
    "tests/review/select_set.py": "4db73857c53884d2aec23c81e6fb0e92e61383aa39121410b3ad118ef0909584",
}


def _check_panel(task):
    for name, expected in PINS.items():
        path = task / name
        assert not path.is_symlink(), name
        assert hashlib.sha256(path.read_bytes()).hexdigest() == expected, name

    record = json.loads((task / "tests/hidden/selection.json").read_text())
    seeds = json.loads((task / "tests/hidden/seeds.json").read_text())
    assert record["rule_version"] == 2
    assert len(record["runs"]) == sum(len(v) for group in record["candidates"].values() for v in group.values())
    for group, quota in (("hidden", 2), ("training", 4)):
        for shape, pool in record["candidates"][group].items():
            rows = [r for r in record["runs"] if r["pool"] == group and r["shape"] == shape]
            assert [r["seed"] for r in rows] == pool
            passed = [r["seed"] for r in rows if r["ending"] == "completed" and r["episode_score"] >= 0.95]
            actual = [r["seed"] for r in seeds[group] if r["shape"] == shape]
            assert len(actual) == quota
            assert actual == passed[:quota]
    assert len({r["seed"] for k in ("training", "hidden") for r in seeds[k]}) == 36


def test_fixed_evaluation_set():
    _check_panel(TASK)

def test_submission_limits_agree_and_task_metadata_is_public():
    practice = TASK / "environment/setup/payload/practice_grader"
    assert (practice / "submission_tree.py").read_bytes() == (TASK / "tests/submission_tree.py").read_bytes()
    seeds = json.loads((TASK / "tests/hidden/seeds.json").read_text())
    for name in ("task.toml", "instruction.md"):
        text = (TASK / name).read_text()
        assert all(str(item["seed"]) not in text for item in seeds["hidden"]), name
