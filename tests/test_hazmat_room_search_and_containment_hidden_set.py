"""Verify the fixed evaluation panel without importing or running submission code."""

import hashlib
import json
from pathlib import Path


TASK = Path(__file__).resolve().parents[1] / "tasks/arm/hazmat_room_search_and_containment"
PINS = {
    "tests/arm_model.py": "f38f72be20a19cdc031611112fc901ae9b7bf34839c2199bd62274b5e35bc998",
    "tests/cart_model.py": "f89e047bcae773ae8415026d30dcbe516eaccd5ab3985f69ebb3e51b1d2c956e",
    "tests/grader_config.json": "e0820479a362bcacee7bbc1218fc0d5658f4a99f7e92479c5c169948458db066",
    "tests/hidden/admission.json": "c539784225b80e8f7b587f1c2fdfd3a7a92a68bb3c3bd3d1dd7a7e1cb6dedf7d",
    "tests/hidden/candidates.json": "5ef10845756ee7d10fd3947176f47c9b4dbc8f7235137b49f219a102ebf213e9",
    "tests/hidden/episodes.json": "968d391040824433f7d9eea1e8477ef6d9aa7a1df622aca06f7879541e3760e2",
    "tests/hidden/oracle_token.sha256": "d072c5918684616b153edcd91a409f879f2de24b8c784bfcb5eb812db9fbb41c",
    "tests/hidden/rehearsal.json": "75e55c00fe671cd577232d894176675dc87e828a9c7b052e8d52b3cd18aae618",
    "tests/lab_sim.py": "c2520d8b0d2b2359ca9ff7cd65b3513d8aed0370311274be0ee78eeef701a81c",
    "tests/nonet_exec.py": "f959b15c69a01e60a79c6f3c2cf83e8b84e40e061dc038d78b1e1e30746c96fc",
    "tests/numerics.json": "a9aa562007193de809e448fa8fe9914bd9d3d39f7e74784848e03955643f706d",
    "tests/numerics_check.py": "0c96afc555a205acfe752ab1c23fd81385dc0f16696f0110f2f184de8492de6b",
    "tests/review/selection_rule.md": "7048bcbfb792e34818ba7efef23247ccda6452794f0412c42381b816b5f70ee4",
    "tests/verify.py": "b6d7a536e48ceb0591c45a96d64154b6fefc8f1e6ad84395cbe68a771e0048f8",
    "tests/offline_verify.py": "deb3afe36fa2cc0f50da8efade04086f4f4a04e382a6d830313f6f71edaac7af",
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
    assert len(release) == cfg["episodes"] == admission["n"] == 24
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
        quota = 12
        take = outcome["admitted"] and counts.get(cell, 0) < quota
        assert take == outcome["kept"]
        if take:
            counts[cell] = counts.get(cell, 0) + 1
            values = [rows[i - 1]["seed"] for i in indices]
            kept.append(values[0])
    assert release == kept
    assert len(counts) == 2 and set(counts.values()) == {quota}


def test_fixed_evaluation_set():
    _check_panel(TASK)


def test_camera_model_in_all_three_modes():
    """A camera change must reach practice, live service and replay together."""
    setup = TASK / "environment/setup"
    service = json.loads((setup / "online/service.json").read_text())
    expected = PINS["tests/cart_model.py"]
    assert service["cell_dir"] == "labcell"
    assert service["cell_sha256"]["cart_model.py"] == expected
    for path in ("payload/cart_model.py", "online/labcell/cart_model.py"):
        model = setup / path
        assert not model.is_symlink(), path
        assert hashlib.sha256(model.read_bytes()).hexdigest() == expected, path
