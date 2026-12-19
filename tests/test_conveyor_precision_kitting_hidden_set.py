"""Verify the fixed evaluation panel without importing or running submission code."""

import hashlib
import json
from pathlib import Path


TASK = Path(__file__).resolve().parents[1] / "tasks/arm/conveyor_precision_kitting"
PINS = {
    "environment/cell/cpk_env.py": "6647527edde00a4783ba61dec218e3fb3275797ac5dcecd1a456da1bd683e4f6",
    "tests/cpk_env.py": "6647527edde00a4783ba61dec218e3fb3275797ac5dcecd1a456da1bd683e4f6",
    "tests/grader_config.json": "fe4960694145c0c2a49e85eb0e5ed55fa863cd954de18b92a8d8cd2a730db475",
    "tests/hidden/admission.json": "354d3c80c84fa01f4b0ab5092116e1c9bcf59978f70f98fedd250d68d66dffc5",
    "tests/hidden/candidates.json": "34f13ca41499326e3351b254e5ab8142fdfc4d5f0eddced6ea198a44a4cc3091",
    "tests/hidden/episodes.json": "8ef6b3ab89868e4d925100dbca5604c0ee7cf0602bdf6fe81d5e256f7d63d2da",
    "tests/hidden/oracle_token.sha256": "bf1d5546b70897673c58ae68747f8d4b6c40845b4864b5316aac2cb151b9e36a",
    "tests/hidden/rehearsal.json": "b0e741b2a08974a330f3784f0fb18c318a90e37212cbd5423d35c2eb9b8f2884",
    "tests/nonet_exec.py": "f959b15c69a01e60a79c6f3c2cf83e8b84e40e061dc038d78b1e1e30746c96fc",
    "tests/review/selection_rule.md": "ce3aade8149d85c5c207714fd78813a7a44026496903df2710cc5bdb78b1103a",
    "tests/verify.py": "57ecd7ee094084b5b38ab40e229796e33164f2ca19b6cec44c1781750b4c6fb4",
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
