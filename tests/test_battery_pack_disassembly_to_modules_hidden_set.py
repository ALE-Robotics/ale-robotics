"""Detect changes to the registered inputs, selection code and generation rules."""

import hashlib
import json
from pathlib import Path


TASK = Path(__file__).resolve().parents[1] / "tasks" / "arm/battery_pack_disassembly_to_modules"
FROZEN = {
    "tests/review/panel_renewal.md": "4a22b5dbc5b82650e6eb308eeba16e1d915a512ff51e896db1c428fe463c801c",
    "tests/hidden/packs.json": "21b0570ced22f315a5a1348964602ef86209694b0302e901712f89307c2345b3",
    "tests/hidden/selection.json": "4a156eab924a2c3dd5ae329b4deaa639be37209c8348c6842aee5a744b9c30b4",
    "tests/review/select_set.py": "9974fa8cf6e5a182ab2ecce9a9bb2b1280ed2b4ab80655007e41c432a91fc34d",
    # 2d3a824c added a surveyed receiver view outside the randomized CAMERAS
    # table. Keep the pack draws, selection and dev inputs pinned independently.
    "tests/packcell/series.py": "c67b2af4a8cd47f71a3a99d061eecb4807c0d1d803bcdb62e89e2dba3433339f",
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


def test_fixed_live_registration():
    online = json.loads((TASK / "tests/online.json").read_bytes())
    episode = json.loads((TASK / "environment/setup/online/episode.json").read_bytes())
    panel = (TASK / "tests/hidden/packs.json").read_bytes()
    units = json.loads(panel)["packs"]
    assert online["draw"]["source_sha256"] == hashlib.sha256(panel).hexdigest()
    assert online["draw"]["count"] == len(units) == 6
    assert type(online["index"]) is int and 0 <= online["index"] < len(units)
    assert units[online["index"]] == episode["entry"]
    assert episode["entry"]["seed"] == episode["seed"]
    assert episode["seed_sha256"] == hashlib.sha256(str(episode["seed"]).encode("ascii")).hexdigest()
    for key in ("format", "task", "episode", "seed_sha256"):
        assert online[key] == episode[key]
