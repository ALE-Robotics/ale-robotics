"""Verify the fixed evaluation panel without importing or running submission code."""

import hashlib
import json
from pathlib import Path


TASK = Path(__file__).resolve().parents[1] / "tasks/hand/dexterous_tool_catch_and_regrasp"
PINS = {
    "environment/Dockerfile": "c66b65e2d95bbe6a2400ac07d2e684ab4e13b3c702e748f6d9346743dda69c29",
    "environment/cell/cell.py": "db214547070f4c4b160fd069f4d3ae1f6d779beb478b5b8ea7721099c35a2687",
    "environment/cell/wire.py": "1f75eaa7f661ac15fc9ce128f53f6c9774aec99c583f841e5019c32f00c41ab9",
    "tests/cell.py": "db214547070f4c4b160fd069f4d3ae1f6d779beb478b5b8ea7721099c35a2687",
    "tests/grader_config.json": "dd92535d2fbdcec928e771dd973da7ae1ec60fdb41e6a93815b6b2b130f7733d",
    "tests/hidden/admission.json": "0654796930c4647948a7603939e8fb0c3544706573e753a5e119329ba42e5abc",
    "tests/hidden/candidates.json": "bc829c87b56aed7c83a3b5811d1bddcfda25931f026b3ee8ebb567adc999c85f",
    "tests/hidden/episodes.json": "a2564dc7ff28b758866d4c4cb019d379dc3431ed50de55662f3a81a04f345c7b",
    "tests/hidden/oracle_token.sha256": "dd3630fc5748f9f72a4be216bc6a42f694327721187f482025b1ab9c09cf1216",
    "tests/hidden/rehearsal.json": "d2f56abcfe7bc1a8703b73f05ce3168fd19d5b42fcf8ef2d3df0c417c8ecb262",
    "tests/nonet_exec.py": "f959b15c69a01e60a79c6f3c2cf83e8b84e40e061dc038d78b1e1e30746c96fc",
    "tests/numerics.json": "1d4351ff845109360bdb848b6f12068e096929c3eb3c29c677241a5049560d69",
    "tests/numerics_check.py": "460c99b073d8d243f49761ac29a2d28f56ffdbb532e66a46a2761bdf1c9665a6",
    "tests/review/selection_rule.md": "bddedce3037ce6cedbec202f224715979b18fd6916f4e2207a7066195c06e641",
    "tests/verify.py": "85975b5906db18577eb27fb73f5967003a390b96c07d918342611ac3f47cc3a7",
    "tests/wire.py": "1f75eaa7f661ac15fc9ce128f53f6c9774aec99c583f841e5019c32f00c41ab9",
}


def _check_panel(task):
    for name, digest in PINS.items():
        p = task / name
        assert not p.is_symlink(), name
        assert hashlib.sha256(p.read_bytes()).hexdigest() == digest, name
    rule = task / "tests/review/selection_rule.md"
    rule_hash = hashlib.sha256(rule.read_bytes()).hexdigest()
    cfg = json.loads((task / "tests/grader_config.json").read_text())
    release = json.loads((task / "tests/hidden/episodes.json").read_text())["seeds"]
    admission = json.loads((task / "tests/hidden/admission.json").read_text())
    rehearsal = json.loads((task / "tests/hidden/rehearsal.json").read_text())
    pool = json.loads((task / "tests/hidden/candidates.json").read_text())
    assert pool["rule_sha256"] == rehearsal["rule_sha256"] == admission["rule_sha256"] == rule_hash
    assert pool["rule_commit"] == rehearsal["rule_commit"] == admission["rule_commit"]
    assert len(release) == cfg["episodes"] == admission["n"] == 36
    rows = pool["draws"]
    combined = rows + rehearsal["draws"]
    assert len({r["features"]["geometry"] for r in combined}) == len(combined)
    assert len({r["seed"] for r in combined}) == len(combined)
    eligible = [r["index"] for r in rows if r["reason"] == "within quota"]
    assert eligible == [i for x in admission["outcomes"] for i in x["draws"]]
    kept = []
    counts = {}
    for outcome in admission["outcomes"]:
        indices = outcome["draws"]
        cell = rows[indices[0] - 1]["features"]["count"]
        quota = 36
        take = outcome["admitted"] and counts.get(cell, 0) < quota
        assert take == outcome["kept"]
        if take:
            counts[cell] = counts.get(cell, 0) + 1
            values = [rows[i - 1]["seed"] for i in indices]
            kept.append(values[0])
    assert release == kept
    assert len(counts) == 1 and set(counts.values()) == {quota}


def test_fixed_evaluation_set():
    _check_panel(TASK)
