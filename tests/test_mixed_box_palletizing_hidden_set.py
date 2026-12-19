"""Guard the shipped panel and source bytes. This documents continuity, not selection dates."""
import json
from hashlib import sha256
from pathlib import Path

TASK = Path(__file__).resolve().parents[1] / "tasks" / "arm/mixed_box_palletizing"
PINS = {
    "tests/pallet_cell.py": "6d9ec828bd5f49b535a87aac2f8f4f4bcdce6e492fcfdaae2536ae41b2d9cb9f",
    "tests/hidden/catalog.json": "cdfd497f0bdeeb8b0eb75f721300afb6a1402b087cd17632e9b780113f088dab",
    "tests/hidden/episodes.json": "e6581cc76e73aa30ef1e8ae0ebd0f780f8eed606afff4f7e16471fd3690de95a",
    "tests/grader_config.json": "f4b70d407886d93ec99602e16873209e6aad16675f16cb2d2f8792682eec0a03",
    "solution/controller/controller.py": "0debd732f5f1b0137e4560faafc686bc01000cbb715689bf0722702961759f40",
}


def check_panel(task):
    for name, expected in PINS.items():
        assert sha256((task / name).read_bytes()).hexdigest() == expected
    lab = task / "environment/setup/lab"
    hidden = task / "tests/hidden"
    assert (lab / "pallet_cell.py").read_bytes() == (task / "tests/pallet_cell.py").read_bytes()
    episodes = json.loads((hidden / "episodes.json").read_bytes())
    catalog = json.loads((hidden / "catalog.json").read_bytes())
    practice = json.loads((lab / "practice.json").read_bytes())
    assert len(episodes) == len({e["seed"] for e in episodes}) == len({e["name"] for e in episodes}) == 8
    assert all(e["order"] and set(e["order"]) <= catalog.keys() for e in episodes)
    assert not any(e["order"] in practice["orders"].values() for e in episodes)


def test_mixed_box_palletizing_hidden_set():
    check_panel(TASK)
