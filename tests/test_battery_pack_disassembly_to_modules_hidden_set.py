"""Detect changes to the registered inputs, selection code and generation rules."""

import hashlib
import json
from pathlib import Path


TASK = Path(__file__).resolve().parents[1] / "tasks" / "arm/battery_pack_disassembly_to_modules"
FROZEN = {
    "tests/review/panel_renewal.md": "f9d70773b634f34d9e040261f03e9119edc5f5c1d876c822e9edfe0cc00d69b3",
    "tests/hidden/packs.json": "47c817f242617c8c8c04f08e34049276aeb41edee091fe820773a48fcfd95fe5",
    "tests/hidden/selection.json": "5a63f2152fc55753f6dc2b15e4bc12df303f80cdf11649ada1c2a740a0c81f7e",
    "tests/review/select_set.py": "9974fa8cf6e5a182ab2ecce9a9bb2b1280ed2b4ab80655007e41c432a91fc34d",
    "tests/packcell/series.py": "fd508ef3c89298781a58c4f779828f23a4cdd4d619ef6175a46963e075d8f26c",
    "environment/commission_service/dev_packs.json": "757306cbad6e27e3e73621429a1ebe9c760b8458bdb676b1fbf0ce6ba1e1eee2",
}


def test_frozen_inputs():
    for path, expected in FROZEN.items():
        assert hashlib.sha256((TASK / path).read_bytes()).hexdigest() == expected, path


def test_distinct_instances():
    hidden = json.loads((TASK / "tests/hidden/packs.json").read_bytes())["packs"]
    practice = json.loads((TASK / "environment/commission_service/dev_packs.json").read_bytes())["packs"]
    seeds = {unit["seed"] for unit in hidden}
    assert len(hidden) == len(seeds) == 6
    assert seeds.isdisjoint(unit["seed"] for unit in practice)
