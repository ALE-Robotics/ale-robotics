"""Verify the fixed evaluation panel without importing or running submission code."""

import hashlib
import json
from pathlib import Path


TASK = Path(__file__).resolve().parents[1] / "tasks/arm/toy_car_assembly_from_manual"
PINS = {
    "environment/cell/toycar_env.py": "97b27d3030b020f9a6624b710ca57aaeef626cf5a5f2980082b8ac7589a64901",
    "environment/cell/toycar_manual.py": "8064ae2c6d9817067b103c3e93869e02937b80d3c35f30506cf92a373e880d1f",
    "tests/grader_config.json": "ed429dfd9634b7796be0dbb1dc30a79a88ac2487fbbf58f28affd1e18dee7999",
    "tests/hidden/admission.json": "2d26a53294c234cdc9384bd0e71babd0c0896408bb8a6d0292968965723e329d",
    "tests/hidden/candidates.json": "2a31d0c62cb377b53fd87d994c18186fb2184e1c1aaa504539f900f86051d9f8",
    "tests/hidden/episodes.json": "44de46ec46710c5df72c300e59d14270d53edddb722857a5b15f040af7ee2bfc",
    "tests/hidden/oracle_token.sha256": "bec7dd6031ec9795c43fbf579ba7cb1e9037cc16a4ca0bad3c5b44a4e3cadf99",
    "tests/hidden/rehearsal.json": "b682b7d0d75a91d6da06bdc2ef5d62f2929ebf8219fb377f0deaaadaab04a091",
    "tests/nonet_exec.py": "f959b15c69a01e60a79c6f3c2cf83e8b84e40e061dc038d78b1e1e30746c96fc",
    "tests/numerics.json": "e19a76710fae92d509544387bfc63278c8be3fe8fad70cd9f630c2d876783769",
    "tests/numerics_check.py": "e058bf6721bc72db6fae39fb624a8c8c14903c109b3c50238c5a6f2f3bb1641d",
    "tests/review/selection_rule.md": "e5c27b1b0184b2cdc0f58b93323b30416eee1aaffda869a10b9d4fa516de1e4d",
    "tests/toycar_env.py": "97b27d3030b020f9a6624b710ca57aaeef626cf5a5f2980082b8ac7589a64901",
    "tests/toycar_manual.py": "8064ae2c6d9817067b103c3e93869e02937b80d3c35f30506cf92a373e880d1f",
    "tests/verify.py": "2c16f949608ab20d743bf0cb91a75eb80cbd894199a4551942d45b9d16e75617",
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
    assert len(release) == cfg["episodes"] == admission["n"] == 6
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
        quota = 6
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
