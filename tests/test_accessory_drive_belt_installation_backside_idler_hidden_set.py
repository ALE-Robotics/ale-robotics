"""Check the fixed evaluation data and admission record without importing the task."""

import hashlib
import json
from pathlib import Path

TASK = Path(__file__).resolve().parents[1] / "tasks" / "arm/accessory_drive_belt_installation_backside_idler"
PINS = {
    "tests/hidden/seeds.json": "2ff1e32d4ed86f72ad6f647e3e2edc5039d2d7651482696c7bb3cd36fde96477",
    "tests/hidden/selection.json": "51d5686a474aae3b75a7fd35deb37c8b17c7cef9b201ca7f858b10d5e38e6e4b",
}


def _check_panel(task):
    for name, expected in PINS.items():
        path = task / name
        assert not path.is_symlink(), name
        assert hashlib.sha256(path.read_bytes()).hexdigest() == expected, name

    record = json.loads((task / "tests/hidden/selection.json").read_text())
    last = record["amendments"][-1]
    approved = [row["seed"] for row in last["runs"] if row["start_ok"]]
    assert [row["seed"] for row in last["runs"]] == record["candidates"]
    assert len(last["kept"]) == 6
    assert approved[:6] == last["kept"] == json.loads((task / "tests/hidden/seeds.json").read_text())["seeds"]
    for name, expected in record["frozen"].items():
        assert hashlib.sha256((task / name).read_bytes()).hexdigest() == expected, name


def test_fixed_evaluation_set():
    _check_panel(TASK)
