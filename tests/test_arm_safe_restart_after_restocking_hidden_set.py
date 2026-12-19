"""Protect the adopted scenarios, ordering, quotas and generator against silent changes."""

import hashlib
import json
from pathlib import Path

TASK = Path(__file__).resolve().parents[1] / "tasks" / "arm" / "arm_safe_restart_after_restocking"
PINS = {
    "tests/grader_config.json": "712569481f020dddb42f5d2dfb1dd9442aad88fe102e2777bf941198043b0259",
    "tests/restartsim.py": "376a86797262125437372839df03451255860a632af9fb79fb5feef163c2c154",
    "tests/review/gen_hidden.py": "6bef25ebfbc692da2f9d09523a5d0ac8edc3963bb6e643aa0d5112080e934d7b",
    "tests/review/make_quotas.py": "736e5ef4a8e80b6d38ad12a983fc2b6d3989a8df1e7521081d3c38f81b15ea4a",
    "tests/scenes/clear.json": "5be2efa6911af2720551010e29c1c1bd0c10c2542164340475ee58bd47fb65cc",
    "tests/scenes/hidden.json": "63edea4456551b937667fe4ff9f0e37b506e8d94c3757c4233ff84c851b95188",
}


def _check_panel(task):
    for name, expected in PINS.items():
        path = task / name
        assert not path.is_symlink(), name
        assert hashlib.sha256(path.read_bytes()).hexdigest() == expected, name

    panel = json.loads((task / "tests/scenes/hidden.json").read_text())
    config = json.loads((task / "tests/grader_config.json").read_text())
    assert len(panel["episodes"]) == len(panel["scenes"]) == config["n_episodes"] == 15
    assert panel["salt"] == config["scene_salt"]
    families = ["A_blocked", "B_blocked", "clear", "low_only", "mixed"]
    for i, (episode, scene) in enumerate(zip(panel["episodes"], panel["scenes"])):
        raw = f'{panel["salt"]}:seed:{i}'.encode()
        assert episode["seed"] == int.from_bytes(hashlib.sha256(raw).digest()[:8], "little") >> 1
        assert not scene.get("_dev_person_truth")
        assert scene["_family"] == episode["family"] == families[i % 5]
        assert type(episode["quota"]) is int and episode["quota"] > 0


def test_fixed_evaluation_set():
    _check_panel(TASK)
