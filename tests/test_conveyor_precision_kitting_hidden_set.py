"""Verify the fixed evaluation panel without importing or running submission code."""

import hashlib
import json
from pathlib import Path


TASK = Path(__file__).resolve().parents[1] / "tasks/arm/conveyor_precision_kitting"
PINS = {
    "environment/cell/cpk_env.py": "089f03169ba33c6a1b9824674d72c937f6eac630b385c5e82bb875e66e26cf94",
    "environment/practice_service/practiced.py": "189ca63965296cf154e9b40e659d92aae6284e847718b5bb7178c38964dfd019",
    "environment/setup/payload/practice/run_practice.py": "e0b5e991d3b013e0698b590c19c0f7b87cdd72bd9b0d1bf7bdadc95fcfbe5313",
    "tests/cpk_env.py": "089f03169ba33c6a1b9824674d72c937f6eac630b385c5e82bb875e66e26cf94",
    "tests/grader_config.json": "3d5719a4a86cb5a98d63c6b0501c2846d7e362b9df2299c90abcc7a094bc752a",
    "tests/hidden/admission.json": "354d3c80c84fa01f4b0ab5092116e1c9bcf59978f70f98fedd250d68d66dffc5",
    "tests/hidden/candidates.json": "34f13ca41499326e3351b254e5ab8142fdfc4d5f0eddced6ea198a44a4cc3091",
    "tests/hidden/episodes.json": "8ef6b3ab89868e4d925100dbca5604c0ee7cf0602bdf6fe81d5e256f7d63d2da",
    "tests/hidden/oracle_token.sha256": "bf1d5546b70897673c58ae68747f8d4b6c40845b4864b5316aac2cb151b9e36a",
    "tests/hidden/rehearsal.json": "b0e741b2a08974a330f3784f0fb18c318a90e37212cbd5423d35c2eb9b8f2884",
    "tests/nonet_exec.py": "f959b15c69a01e60a79c6f3c2cf83e8b84e40e061dc038d78b1e1e30746c96fc",
    "tests/numerics.json": "1d4351ff845109360bdb848b6f12068e096929c3eb3c29c677241a5049560d69",
    "tests/numerics_check.py": "460c99b073d8d243f49761ac29a2d28f56ffdbb532e66a46a2761bdf1c9665a6",
    "tests/review/selection_rule.md": "ce3aade8149d85c5c207714fd78813a7a44026496903df2710cc5bdb78b1103a",
    "tests/verify.py": "61aa1c054f5d753f3176cbd9a1a6f6beb67fa0dc33abafadf5d1e3ce9ae4045a",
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
    assert len(release) == cfg["shifts"] == admission["n"] == 12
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
        quota = 2
        take = outcome["admitted"] and counts.get(cell, 0) < quota
        assert take == outcome["kept"]
        if take:
            counts[cell] = counts.get(cell, 0) + 1
            values = [rows[i - 1]["seed"] for i in indices]
            kept.append(values[0])
    assert release == kept
    assert len(counts) == 6 and set(counts.values()) == {quota}


def test_fixed_evaluation_set():
    _check_panel(TASK)
