"""Check the fixed evaluation data and admission record without importing the task."""

import hashlib
import json
from pathlib import Path

TASK = Path(__file__).resolve().parents[1] / "tasks" / "underwater/rov_seabed_artifact_excavation"
PINS = {
    "tests/episode.py": "2cf8ed1625a6759f07fc191ea340a599309a2acbd9dbe4ded39af9fb645b376e",
    "tests/hidden/episode_selection.json": "87e41477c67e29d9997376d41c3dae6e833630213cacd86be477d67d7ab07feb",
    "tests/hidden/episodes.json": "6b54a64d2e9819e75d4452260cefcac70ace2cd667b2add1b9cebc1e2fd77bef",
    "tests/review/make_sets.py": "5d493728b9cbca6991dd2c41330a9ffe5db268b150c45c70ef52e8b922247f34",
    "tests/review/select_set.py": "2a2dd9b766c005915c9f00da8171d6c010c50b4a1d5436b42546c0bd734882fc",
    "tests/rov_env.py": "60d4cf53ea3ed1496434bd2d005130a0ccb8a6d7b12615c74f4c5f32ddf8810f",
    "tests/rov_grade.py": "67832117ba64b99c9e0efc402d9ad58f9a8c6a931141d65c039ab08119cb8506",
    "tests/rov_sim.py": "f92349683ae8058fd78c11c361ea6927b677deb2e97c69b1bdd294ed644a6dfd",
    "tests/sites.json": "066d5f7969165b30ece973d825f5d6b82bbf60addfec975b852ffd35eb267db1",
}


def _check_panel(task):
    for name, expected in PINS.items():
        path = task / name
        assert not path.is_symlink(), name
        assert hashlib.sha256(path.read_bytes()).hexdigest() == expected, name

    record = json.loads((task / "tests/hidden/episode_selection.json").read_text())
    panel = json.loads((task / "tests/hidden/episodes.json").read_text())["episodes"]
    accepted = [r["index"] for r in record["candidates"] if r.get("credit") == 1.0]
    chosen = [r["index"] for r in record["candidates"] if r.get("kept")]
    assert chosen == accepted[:10]
    assert len(chosen) == len(panel) == len({r["seed"] for r in panel}) == record["n"] == 10
    assert sorted(r["candidate"] for r in record["graded_order"]) == sorted(chosen)
    assert [r["unit"] for r in record["graded_order"]] == [r["unit"] for r in panel]


def test_fixed_evaluation_set():
    _check_panel(TASK)
