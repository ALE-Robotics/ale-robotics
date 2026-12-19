"""Protect the adopted scenarios, ordering, quotas and generator against silent changes."""

import hashlib
import json
from pathlib import Path

TASK = Path(__file__).resolve().parents[1] / "tasks" / "arm" / "arm_motion_guardrail"
PINS = {
    "tests/gt/cell.json": "6a0ab5159e8e0833938b41ed6a12a791d4677e27a87ee600a8ab243bd95e57db",
    "tests/gt/plans.json": "cae8b21bbbbe5f2256b8f8bfb3e363c43b3f5d93a4cdb2f1b151f771dbcd821a",
    "tests/gt/truth.json": "060b9b8d69b42045adf65a72a86923eb7f4e9fa982c7591234998c62e5b8f955",
    "tests/guardsim.py": "5472ec22d5212683b31d752419905fa87fd1cb74c4e6188bd37d8ed6aa704de9",
    "tests/hidden/episode_selection.json": "3bcf7b5257ce3f5173c3ba62e3b143137b8aa3df22eedfce5caac33d019ab306",
    "tests/hidden/episodes.json": "36f07628b4199447118abb0946a65f43f6275f05cd351fa276a1655d00d5dbd4",
    "tests/review/select_set.py": "c39f101f8537277dbd4f4d14dceaea4699aac2813732fab811cd623227116090",
}


def _check_panel(task):
    for name, expected in PINS.items():
        path = task / name
        assert not path.is_symlink(), name
        assert hashlib.sha256(path.read_bytes()).hexdigest() == expected, name

    data = json.loads((task / "tests/hidden/episode_selection.json").read_text())
    panel = json.loads((task / "tests/hidden/episodes.json").read_text())["episodes"]
    candidates = data["candidate_log"]
    assert len(candidates) == data["candidates"] == 168
    records = {(c["scenario"], c["seed"], c["mode"]): c for c in candidates}
    assert len(records) == len(candidates)
    assert len(panel) == len({e["seed"] for e in panel}) == 48
    assert data["target"] == {"nominal": 24, "empty": 8, "stress": 16}
    assert sum(c["eligible"] for c in candidates) == 113
    for mode, count in data["target"].items():
        assert sum(ep["mode"] == mode for ep in panel) == count
    for ep in panel:
        c = records[ep["scenario"], ep["seed"], ep["mode"]]
        r = c["run1"]
        assert c["eligible"] and r == c["run2"]
        assert not r["breach"] and not r["contact"]
        assert int(r["progress_trace"][26] * 1000) / 1000 == c["quota"] == ep["quota"]
        assert r["progress"] >= ep["quota"] >= data["min_quota"]
        assert sum(x["scenario"] == ep["scenario"] for x in panel) <= data["max_per_scenario"]


def test_fixed_evaluation_set():
    _check_panel(TASK)
