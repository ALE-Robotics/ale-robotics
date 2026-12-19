"""Verify the fixed evaluation panel without importing or running submission code."""

import hashlib
import json
from pathlib import Path


TASK = Path(__file__).resolve().parents[1] / "tasks/humanoid/g1_sonic_visual_navigation"
PINS = {
    "environment/navigation_io.py": "c5616c425648a1829af5eeaa2851b2d3be8ac82926c740818589032acd8839e8",
    "environment/sonic_loco/__init__.py": "edadd3c8ace266f2272b802b39a5d8660fe97eda832e9aa3b4df8852fb5d3eb7",
    "environment/sonic_loco/check.py": "255bff93ab6f30d37bbc909d9f86d5a298a2c97984c9ab0a8db78d888fbe0aae",
    "environment/sonic_loco/model.py": "9f5982c748e00320fc9f6512322fd9c994d6de5047acdb53f8bbc3b12e8b1408",
    "environment/sonic_loco/obstacles.py": "36bf4fcec8274a5aeaba16c30d2548ae0331cf5b80d358eee5d959550b45af8a",
    "environment/sonic_loco/rack_score.py": "da5badb98bf31a4e4dcf270fdaf49c983c9ac94aad86c1e91e9c4b319415da4b",
    "environment/sonic_loco/racks.py": "0964d491168c4b9bd1287993247a1d1336fbd7537419d56c93639503627b27e5",
    "environment/sonic_loco/score.py": "a03f66e60948273b006fc103f02d6cd5d4f288770b7963964c3ac7ed29b97d95",
    "tests/grader_config.json": "5e32d2a9f8e0cbb14c29d0346f4494766e93bc63714a11f7351faba9f9d6df3a",
    "tests/hidden/admission.json": "db23df532c07cfa2ab703b83d83cb55ce339f658ce9fdbe8a04899e0985d2b66",
    "tests/hidden/candidates.json": "6d47e5664d7a739065279f9ba01e70b19956f280bd06ddba1387520301c798a6",
    "tests/hidden/oracle_token.sha256": "72d43fc870a9dfef1de8efff55a9ec4603adf3fdb8f51f448e0e7b2b1fd7ff29",
    "tests/hidden/panel.json": "6d1b81aaa3b5f977a580d21f5452d8593909146678e8e80cc4a3a58462e8ea19",
    "tests/hidden/rehearsal.json": "41d2c3034eb978743d730c1f604839953cec49e58a298556bd84a6a5e576cbd8",
    "tests/offline_exec.py": "41dd444561ab008d51d2c976baabd4e41af3f6f0bf7d2439f9e3705efcad819d",
    "tests/review/fixed_panel.md": "b6c2bcd6d90e4e9e484b9231d98c3e8096ceb868f9ed8db61c4736a0cc7447b5",
    "tests/review/select_panel.py": "64b413f68df9562830c8b92f52a8aa5a42cb2a1fb9eeedbb49bd79e26299ef50",
    "tests/solver_host.py": "76d37722e34c04365aeb2058a2562c74b5efd8f4561bde70755c1916fe5d0ebd",
    "tests/verify.py": "e73248ff3ecab1843624b5e0ef5d08abe9f4b0e4502b29be1b68e19358edb8ef",
}


def _check_panel(task):
    for name, digest in PINS.items():
        p = task / name
        assert not p.is_symlink(), name
        assert hashlib.sha256(p.read_bytes()).hexdigest() == digest, name
    rule = task / "tests/review/fixed_panel.md"
    rule_hash = hashlib.sha256(rule.read_bytes()).hexdigest()
    cfg = json.loads((task / "tests/grader_config.json").read_text())
    panel = json.loads((task / "tests/hidden/panel.json").read_text())
    assert panel["rule"] == rule_hash
    assert panel["phase"] == "official" and panel["schema"] == 1
    selected = panel["records"]
    assert len(selected) == cfg["episodes"] == 16
    assert len({r["geometry"] for r in selected}) == 16
    assert len({seed for r in selected for seed in r["seeds"]}) == 64
    for sign in (1, -1):
        rows = [r for r in selected if sign * r["course"]["turn_deg"] > 0]
        assert len(rows) == 8
        for arm in ("left", "right"):
            assert sorted(r[arm] for r in rows) == sorted(
                ["low-right"] * 3 + ["low-left"] * 3 + ["high-left", "high-right"])
    admission = json.loads((task / "tests/hidden/admission.json").read_text())
    candidates = json.loads((task / "tests/hidden/candidates.json").read_text())["rows"]
    assert len(candidates) == len(admission["outcomes"]) == 32
    for i, row in enumerate(selected):
        k = i if admission["outcomes"][i]["successful"] else i + 16
        assert admission["outcomes"][k]["successful"] and row == candidates[k]


def test_fixed_evaluation_set():
    _check_panel(TASK)
