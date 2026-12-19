"""Check the fixed evaluation data and admission record without importing the task."""

import hashlib
import json
from pathlib import Path

TASK = Path(__file__).resolve().parents[1] / "tasks" / "arm/accessory_drive_belt_installation"
PINS = {
    "tests/hidden/seeds.json": "d314914037818434d74240229762b8afd52ff138d61be9c34622c9b356f953f1",
    "tests/hidden/selection.json": "e42bfbd2d73fca04e04fa12f4a6f7bcb7a6fdc8d41143d47215479411aaede8b",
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
