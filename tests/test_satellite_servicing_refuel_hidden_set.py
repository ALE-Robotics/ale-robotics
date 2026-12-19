"""Check the fixed evaluation data and admission record without importing the task."""

import hashlib
import json
from pathlib import Path

TASK = Path(__file__).resolve().parents[1] / "tasks" / "space/satellite_servicing_refuel"
PINS = {
    "tests/clients.json": "b8f796c51d84be1a17776b46fd5494118add4d4ee8c1021c006aac45d74a3927",
    "tests/episode.py": "c89fcb2b6f3a2f4ba7b57318401958cdce760a9f0bf89dcd5385c5e056cae7d3",
    "tests/hidden/episode_selection.json": "f8b2c576121749fc282a1500c4a1b83818388b1a59ecfb23af3b8980959b623f",
    "tests/hidden/episodes.json": "68d64c77079d8980a25e1ea7797ba5088cf6d3623508d3340c1a3278e8ea8ee2",
    "tests/review/make_sets.py": "86d57ea1f6e0b06c140bbf08ec9d8a5e831cb948d951ba7ab5f0e68e975693e8",
    "tests/review/select_set.py": "f83de6c7914eeeab771f9fedbcd1594578bbbb428d8e9debfa816dedb1aac23d",
    "tests/sat_env.py": "c827e78bc6656dca249b4f755092d274ff842e94650eb2f34ef3034dce0a4287",
    "tests/sat_grade.py": "ab1177d55de39316c4eb7d3a47af7d1e7d8a3a6c7974562020206ec935436d93",
    "tests/sat_sim.py": "069d9389ac38f743a4b38b3c0e0c2cf6b0094072976d188cbfbe604becec8f64",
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
