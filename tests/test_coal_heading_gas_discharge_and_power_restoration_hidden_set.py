"""Keep the fixed shifts and grading inputs tied to their reviewed versions."""

import hashlib
import json
from pathlib import Path

TASK = Path(__file__).resolve().parents[1] / "tasks" / "humanoid" / "coal_heading_gas_discharge_and_power_restoration"
PINS = {
    "tests/anchor.json": "2c20c934c8f04372eba58c112298f47c10876f71cfc358f868aa71c98a18a2ff",
    "tests/given_hashes.json": "5e2940439fe481e306ba6d2ac13928689dae88cb3b9b1fe5a8c90c9457b40e99",
    "tests/grader_config.json": "b1d80095a760c48596a6de96b2b32ae8413ab8ce86103feba6fd9d6cd27cce09",
    "tests/hidden/seeds.json": "6e799d8e7173029aa19dc329ca2326eb3cc1df4ff6b5fa05e73e74689874fcf4",
    "tests/mine_cell/__init__.py": "29a201b8b7dfa1a4eb3f2f77069b32a5e8ebbd39b6d1ac816eaf9cb7acfcc62d",
    "tests/mine_cell/cell.py": "f78c9c93b390b6793bf6793b974e7ce7d7044ffb6c433d21622b9ebf966ec709",
    "tests/mine_cell/control.py": "93c5fe04359da5f95d2f14c46d85021b5b4328263a3ebbfa75099d6bf1693734",
    "tests/mine_cell/equip.py": "abb85e12541ce39da17c6be1c0104864bea75037336845c25b1d588d4a52bbb0",
    "tests/mine_cell/grips.py": "bf8e3f40dc64121cb1516b9ac12aec661e406582cadbc52ea634107246e7f842",
    "tests/mine_cell/ibl.py": "cdba4843a8bd3fbf93f41552de5c4d96b4d78ec862f2f49f07c3cd22b7aa208f",
    "tests/mine_cell/look.py": "fcd21ea8486a62f087249e430d3374c387173e0dafdc5a44d24e3e952951fc37",
    "tests/mine_cell/mech.py": "0776eb0a48cda43764980cba6de2689218c7dfabf134a7ae80059c36aee0b703",
    "tests/mine_cell/meshes.py": "fb7972a8794fa9782ca8c57e8271666dfd4cff53d51e8b0cd7a6f20ca5cf7d30",
    "tests/mine_cell/mine.py": "40d3eec25dcb8f60b72e2cf47eaf3157b38f7362c9f9f050e84d9e85d496133e",
    "tests/mine_cell/nav.py": "2f815ca61e70eb390ec831c5cedef23f11fe9487a6ee900d5211175ef97a29ab",
    "tests/mine_cell/reference.py": "65f79efd9df6428ceae9bde177e97a55dff0785e98841c11c3c350bd7bae415f",
    "tests/mine_cell/refskills.py": "65d86711d360d4d4ab5ae9da1f66ccfb582b7342bb549949e490408e8e967759",
    "tests/mine_cell/robot.py": "cdf7cdc1fd0678cb02619981a9ec84736b0eda0c248bafe0dd95b37584133d1f",
    "tests/mine_cell/scene.py": "254f8777aff92283c2ff25329f0fc5127c25e8ef95c8b8c79f67d3b71f77aea4",
    "tests/mine_cell/scoring.py": "b5c5cf3e41b011d70a159adead9ce925f1d86e9b91778f089524b53fccad9b1a",
    "tests/mine_cell/server.py": "f69573140e91872e13e32e8f6349c3a6b6058f98e5165d61336b45ac6fd64f56",
    "tests/mine_cell/site.py": "c4d0823dae67f8c1891ccf9ddf1451bda5dbc225d01dc492d337480bd8172da0",
    "tests/mine_cell/textures.py": "edf5f07ec6b3436c4b3165751cc5745969189aa01c9294ecc675ffb4f1e37a42",
    "tests/mine_cell/walk_core.py": "dbac8d1a656f5d93bc0354d8748091aab64b7167ed4d85d08b6f4968d5c1f729",
    "tests/review/hidden_set.md": "4471052668bd74407ee95af7c68dc25fcf218e745bd7a4df56d31e547baa6bc9",
    "tests/verify.py": "edfa19e59a729f854bc6508db0f7b3f9671ef9a020696c537c048d717143351c"
}


def _check_panel(task):
    for name, expected in PINS.items():
        path = task / name
        assert not path.is_symlink(), name
        assert hashlib.sha256(path.read_bytes()).hexdigest() == expected, name

    data = json.loads((task / "tests/hidden/seeds.json").read_bytes())
    options = json.loads((task / "tests/grader_config.json").read_bytes())
    seeds = data["seeds"]
    assert all(type(seed) is int and seed >= 0 for seed in seeds)
    assert len(seeds) == len(set(seeds)) == options["episodes"] == 3

    files = json.loads((task / "tests/given_hashes.json").read_bytes())
    for name, expected in files.items():
        if name.startswith("given/cell/survey/"):
            path = task / "environment/survey" / name.removeprefix("given/cell/survey/")
            assert hashlib.sha256(path.read_bytes()).hexdigest() == expected, name


def test_fixed_evaluation_set():
    _check_panel(TASK)
